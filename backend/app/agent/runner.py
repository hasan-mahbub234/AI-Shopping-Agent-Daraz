"""Runs shopping tasks one at a time on a dedicated browser thread.

One worker thread because all tasks share one Chrome profile (that's where your logins live),
and Chrome can't open the same profile twice. Database writes are sent back to FastAPI's event
loop with run_coroutine_threadsafe.
"""

from __future__ import annotations

import asyncio
import logging
import queue
import subprocess
import threading
import time
import traceback
import uuid
from collections.abc import Callable, Coroutine
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import select, update

from app.agent.account import get_chrome_account
from app.agent.browser import BrowserSession, chrome_binary
from app.agent.chrome_profiles import agent_profile_for
from app.agent.llm import MediaBrain
from app.agent.sites import ADAPTERS, base_url_for
from app.agent.types import (
    AgentError,
    ApprovalRejected,
    BrowserLost,
    Product,
    TaskCancelled,
    parse_order_number,
)
from app.config import Settings
from app.db import SessionLocal
from app.models import TERMINAL_STATUSES, Address, ShoppingTask, TaskEvent, TaskStatus
from app.oschrome import detached

log = logging.getLogger(__name__)


# ------------------------------------------------------------------------- DB helpers (async)
async def _update_task(task_id: uuid.UUID, **fields: Any) -> None:
    async with SessionLocal() as s:
        await s.execute(update(ShoppingTask).where(ShoppingTask.id == task_id).values(**fields))
        await s.commit()


async def _add_event(task_id: uuid.UUID, level: str, message: str) -> None:
    async with SessionLocal() as s:
        s.add(TaskEvent(task_id=task_id, level=level, message=message[:4000]))
        await s.commit()


async def _address_in(country: str) -> dict | None:
    """Your default address in that country, else the oldest one there."""
    async with SessionLocal() as s:
        addr = await s.scalar(
            select(Address)
            .where(Address.country == country)
            .order_by(Address.is_default.desc(), Address.created_at)
            .limit(1)
        )
        return addr.snapshot() if addr else None


async def _get_task(task_id: uuid.UUID) -> ShoppingTask | None:
    async with SessionLocal() as s:
        return await s.get(ShoppingTask, task_id)


# ------------------------------------------------------------------------- per-task control
@dataclass
class TaskControl:
    cancel: threading.Event = field(default_factory=threading.Event)
    resume: threading.Event = field(default_factory=threading.Event)
    decided: threading.Event = field(default_factory=threading.Event)
    approved: bool | None = None
    awaiting_approval: bool = False
    waiting_for_user: bool = False


class _Ctx:
    """AgentContext implementation handed to site adapters (runs on the worker thread)."""

    def __init__(self, runner: TaskRunner, task: ShoppingTask, control: TaskControl):
        self.runner = runner
        self.task_id = task.id
        self.query = task.query
        self.notes = task.notes
        self.quantity = task.quantity
        self.max_price = float(task.max_price) if task.max_price is not None else None
        self.brain = runner.brain
        self.control = control
        self.account_email: str | None = None  # the Google account picked on the Account page
        self.browser: BrowserSession | None = None
        self.status = TaskStatus.queued
        self._shot = 0

    # -- DB
    def db(self, coro: Coroutine[Any, Any, Any]) -> Any:
        return self.runner.call(coro)

    def log(self, message: str, level: str = "info") -> None:
        log.info("[task %s] %s", str(self.task_id)[:8], message)
        self.db(_add_event(self.task_id, level, message))

    def update(self, **fields: Any) -> None:
        self.db(_update_task(self.task_id, **fields))

    def set_status(self, status: TaskStatus, message: str | None = None) -> None:
        self.status = status
        self.update(status=status, status_message=message)
        if message:
            self.log(message)

    def check_cancel(self) -> None:
        if self.control.cancel.is_set():
            raise TaskCancelled()

    def snapshot(self, name: str) -> None:
        if not self.browser:
            return
        self._shot += 1
        path = (
            self.runner.settings.screenshots_dir
            / str(self.task_id)
            / f"{self._shot:02d}-{name}.png"
        )
        if self.browser.screenshot(path):
            self.update(screenshot_path=str(path))

    # -- human in the loop
    def wait_for_user(self, reason: str, resolved: Callable[[], bool]) -> None:
        previous = self.status
        if self.runner.settings.headless:
            reason += " (Browser is headless: set HEADLESS=false so you can see it.)"
        self.set_status(TaskStatus.needs_user, reason)
        self.snapshot("needs-you")
        self.control.waiting_for_user = True
        self.control.resume.clear()
        deadline = time.time() + self.runner.settings.human_wait_minutes * 60
        try:
            while time.time() < deadline:
                self.check_cancel()
                if self.control.resume.wait(timeout=3):
                    self.log("You marked it done; continuing.")
                    break
                if self.browser is not None and self.browser.lost:
                    raise BrowserLost("The Chrome window was closed.")
                try:
                    if resolved():
                        self.log("Looks resolved; continuing.")
                        break
                except AgentError:  # e.g. the check turned into a hard block
                    raise
                except Exception:  # page mid-navigation while the user works
                    pass
            else:
                raise AgentError("Timed out waiting for you to finish in the browser.")
        finally:
            self.control.waiting_for_user = False
        self.set_status(previous)

    def wait_for_approval(self) -> None:
        ttl = self.runner.settings.approval_ttl_minutes
        expires = datetime.now(UTC) + timedelta(minutes=ttl)
        self.control.approved = None
        self.control.decided.clear()
        self.control.awaiting_approval = True
        self.update(approval_expires_at=expires)
        self.set_status(
            TaskStatus.awaiting_approval,
            f"Ready to place the order. Waiting for your approval (expires in {ttl} min).",
        )
        try:
            while datetime.now(UTC) < expires:
                self.check_cancel()
                if self.control.decided.wait(timeout=1):
                    break
            else:
                raise ApprovalRejected("Approval expired; no order was placed.")
        finally:
            self.control.awaiting_approval = False
            self.update(approval_expires_at=None)
        if not self.control.approved:
            raise ApprovalRejected("You rejected the order; nothing was bought.")
        self.log("Approved by you.")


# ------------------------------------------------------------------------- runner
_BROWSER_LOST = (
    "The Chrome window was closed or crashed during the task. "
    "Keep it open while tasks run, then try again."
)


class TaskRunner:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.brain = MediaBrain(settings)
        self.loop: asyncio.AbstractEventLoop | None = None
        self.q: queue.Queue[uuid.UUID | None] = queue.Queue()
        self.controls: dict[uuid.UUID, TaskControl] = {}
        self.current: uuid.UUID | None = None
        self._thread: threading.Thread | None = None
        # Set while the backend stops (e.g. a reload): tasks are interrupted, not cancelled by you.
        self.shutting_down = False
        # Chrome opened from the Account page so you can sign in before an order.
        self._signin: subprocess.Popen | None = None
        self._signin_lock = threading.Lock()

    # -- lifecycle (called from FastAPI lifespan)
    async def start(self) -> None:
        self.loop = asyncio.get_running_loop()
        await self._recover()
        self._thread = threading.Thread(target=self._worker, name="browser-agent", daemon=True)
        self._thread.start()

    async def stop(self) -> None:
        self.shutting_down = True
        self.close_signin()
        for c in self.controls.values():
            c.cancel.set()
        self.q.put(None)
        if self._thread:
            await asyncio.to_thread(self._thread.join, 15)

    async def _recover(self) -> None:
        """Tasks interrupted by a restart: restart the one that was waiting to start (one order
        at a time, no queue), fail the rest."""
        async with SessionLocal() as s:
            rows = (
                (
                    await s.execute(
                        select(ShoppingTask).where(ShoppingTask.status.not_in(TERMINAL_STATUSES))
                    )
                )
                .scalars()
                .all()
            )
            started = False
            for t in sorted(rows, key=lambda t: t.created_at):
                if t.status == TaskStatus.queued and not started:
                    self.submit(t.id)
                    started = True
                elif t.status == TaskStatus.queued:
                    t.status = TaskStatus.failed
                    t.status_message = "Not started: one order at a time. Ask for it again."
                else:
                    t.status = TaskStatus.failed
                    t.status_message = "Server restarted while this task was running."
            await s.commit()

    def call(self, coro: Coroutine[Any, Any, Any]) -> Any:
        assert self.loop is not None
        return asyncio.run_coroutine_threadsafe(coro, self.loop).result(timeout=30)

    # -- API-facing controls (called on the event loop)
    def submit(self, task_id: uuid.UUID) -> None:
        self.controls[task_id] = TaskControl()
        self.q.put(task_id)

    def queue_position(self, task_id: uuid.UUID) -> int | None:
        items = list(self.q.queue)
        return items.index(task_id) + 1 if task_id in items else None

    def decide(self, task_id: uuid.UUID, approved: bool) -> bool:
        c = self.controls.get(task_id)
        if not c or not c.awaiting_approval:
            return False
        c.approved = approved
        c.decided.set()
        return True

    def cancel(self, task_id: uuid.UUID) -> bool:
        c = self.controls.get(task_id)
        if not c:
            return False
        c.cancel.set()
        return True

    def resume(self, task_id: uuid.UUID) -> bool:
        c = self.controls.get(task_id)
        if not c or not c.waiting_for_user:
            return False
        c.resume.set()
        return True

    # -- sign-in browser (own-browser mode, e.g. Docker)
    @property
    def signin_open(self) -> bool:
        return self._signin is not None and self._signin.poll() is None

    def open_signin(self) -> None:
        """Open the agent's own Chrome profile on Daraz's sign-in page, outside a task."""
        if self.current is not None or not self.q.empty():
            raise AgentError("An order is running. Sign in from its browser when it asks you to.")
        with self._signin_lock:
            if self.signin_open:
                return
            chrome = chrome_binary()
            if not chrome:
                raise AgentError("Chrome isn't installed where the backend runs.")
            live = Settings()
            profile = self.settings.chrome_profile_dir
            profile.mkdir(parents=True, exist_ok=True)
            base = base_url_for("daraz", self.settings)
            login = (
                base.replace("://www.", "://member.").rstrip("/") + "/user/login"
                if "://www." in base
                else base
            )
            args = [
                chrome,
                f"--user-data-dir={profile}",
                "--no-first-run",
                "--no-default-browser-check",
                "--lang=en-US",
                "--start-maximized",
            ]
            if not live.chrome_sandbox:
                args.append("--no-sandbox")
            self._signin = subprocess.Popen(
                [*args, login],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                **detached(),
            )
            log.info("Opened the sign-in browser on %s", login)

    def close_signin(self) -> None:
        with self._signin_lock:
            proc, self._signin = self._signin, None
            if proc is None or proc.poll() is not None:
                return
            proc.terminate()  # Chrome saves cookies and exits cleanly on SIGTERM
            try:
                proc.wait(10)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(5)
            log.info("Closed the sign-in browser")

    # -- worker thread
    def _worker(self) -> None:
        while True:
            task_id = self.q.get()
            if task_id is None:
                return
            self.current = task_id
            try:
                self._run(task_id)
            except Exception:
                log.exception("runner crashed on task %s", task_id)
            finally:
                self.current = None
                self.controls.pop(task_id, None)

    def _cancel_order(self, ctx: _Ctx, task: ShoppingTask, adapter: Any) -> None:
        """Cancel the order of task.order_task_id on its store (you set it to Cancel)."""
        order = self.call(_get_task(task.order_task_id)) if task.order_task_id else None
        if order is None:
            raise AgentError("The order to cancel isn't in the app any more.")
        if order.order_cancelled_at:
            ctx.set_status(TaskStatus.completed, "This order was already cancelled.")
            return
        title = (order.selected_product or {}).get("title") or order.query
        ctx.set_status(
            TaskStatus.cancelling_order,
            f"Cancelling your {adapter.name} order"
            + (f" #{order.order_number}" if order.order_number else "")
            + f": {title[:80]}.",
        )
        try:
            text = adapter.cancel_order(
                {
                    "order_number": order.order_number,
                    "title": title,
                    "placed_at": order.created_at.isoformat() if order.created_at else None,
                }
            )
        except Exception:
            if not getattr(adapter, "cancel_submitted", False):
                raise
            # SUBMIT went through; only Daraz's confirmation wasn't seen.
            message = (
                f"The cancellation was submitted on {adapter.name}, but the agent couldn't see "
                f"{adapter.name}'s confirmation (the window closed or the page didn't load). "
                f"Check the order on {adapter.name}: if it's cancelled, choose 'Already "
                "cancelled' in the order's status menu."
            )
            self.call(_add_event(order.id, "warning", message))
            ctx.set_status(TaskStatus.failed, message)
            return
        ctx.snapshot("cancelled")
        ctx.update(order_confirmation=text)
        self.call(_update_task(order.id, order_cancelled_at=datetime.now(UTC)))
        self.call(_add_event(order.id, "info", f"Order cancelled on {adapter.name} by the agent."))
        ctx.set_status(TaskStatus.completed, "Order cancelled.")

    def _run(self, task_id: uuid.UUID) -> None:
        task = self.call(_get_task(task_id))
        control = self.controls.get(task_id) or TaskControl()
        if task is None or task.status in TERMINAL_STATUSES:
            return
        ctx = _Ctx(self, task, control)
        if task.site not in ADAPTERS:
            ctx.set_status(TaskStatus.failed, f"{task.site} isn't supported any more.")
            return
        if self.shutting_down:
            return  # stays queued; _recover() queues it again when the backend is back
        if control.cancel.is_set():
            ctx.set_status(TaskStatus.cancelled, "Cancelled before it started.")
            return

        # The sign-in browser holds the same profile: close it so the task can open it.
        self.close_signin()
        # Re-read .env for the browser settings; the account comes from the app's Account page.
        live = Settings()
        account_email = self.call(get_chrome_account())
        ctx.account_email = account_email
        browser = BrowserSession(
            self.settings.chrome_profile_dir,
            self.settings.headless,
            self.settings.browser_timeout_ms,
            attach_host=live.chrome_debug_host,
            attach_port=live.chrome_debug_port,
            attach_profile=live.chrome_agent_profile.expanduser(),
            sandbox=live.chrome_sandbox,
        )
        try:
            ctx.set_status(
                TaskStatus.searching,
                f"Opening {task.site} to cancel your order."
                if task.kind == "cancel"
                else f"Opening {task.site} and searching for '{task.query}'.",
            )
            if not self.brain.enabled:
                ctx.log(
                    "No OPENAI_API_KEY set: using keyword heuristics instead of the LLM.", "warning"
                )
            if live.chrome_debug_port and account_email:
                email = account_email
                browser.attach_profile = agent_profile_for(
                    email,
                    live.chrome_user_data_dir.expanduser(),
                    live.chrome_agent_profile.expanduser() / "accounts",
                )
            browser.start()
            ctx.browser = browser
            if browser.switched_from:
                ctx.log(f"Closed the Chrome window of {browser.switched_from} to shop as {email}.")
            if live.chrome_debug_port and account_email:
                ctx.log(f"Using your Chrome signed in as {email}.")
            adapter = ADAPTERS[task.site](base_url_for(task.site, self.settings), browser, ctx)
            if task.kind == "cancel":
                self._cancel_order(ctx, task, adapter)
                return

            search_q = (
                f"{task.query} {task.notes}".strip()
                if task.notes and len(task.notes) < 60
                else task.query
            )
            candidates = adapter.search(search_q)
            ctx.check_cancel()
            ctx.update(candidates=[p.to_dict() for p in candidates[:15]])
            ctx.snapshot("search")
            if not candidates:
                raise AgentError("Search returned no products.")
            ctx.log(f"Found {len(candidates)} results.")

            ctx.set_status(TaskStatus.selecting, "Choosing the best match.")
            picked = None
            if task.image_path and Path(task.image_path).exists():
                ctx.log("Comparing your photo with the search results.")
                picked = self.brain.choose_product_by_image(
                    Path(task.image_path), task.query, ctx.max_price, candidates[:15]
                )
            if picked is None and adapter.pick_value:
                ctx.log(
                    f"Comparing {len(candidates)} results like a shopper: same product, price, "
                    "rating and how many people rated it."
                )
                matching = self.brain.matching_products(task.query, task.notes, candidates)
                ctx.log(f"{len(matching)} of them are the product you asked for.")
                compared = sorted(
                    (candidates[i] for i in set(matching) if candidates[i].price),
                    key=lambda p: p.price,
                )[:8]
                if compared:
                    ctx.log(
                        "Cheapest matches: "
                        + "; ".join(
                            f"{p.price_text or p.price} {self.brain.describe(p)}" for p in compared
                        )
                    )
                picked = self.brain.choose_value(
                    candidates, matching, ctx.max_price, self.settings.daraz_bad_rating
                )
                if picked[0] is None:  # let the general pick have a look before giving up
                    ctx.log(f"{picked[1]} Looking at all the results again.")
                    picked = None
            idx, reason = picked or self.brain.choose_product(
                task.query, task.notes, ctx.max_price, candidates[:15]
            )
            if idx is None:
                raise AgentError(f"No suitable product: {reason}")
            product: Product = candidates[idx]
            ctx.update(selected_product={**product.to_dict(), "reason": reason})
            ctx.log(
                f"Picked: {product.title[:120]} ({product.price_text or 'price n/a'}). {reason}"
            )

            ctx.check_cancel()
            ctx.set_status(TaskStatus.adding_to_cart, f"Adding {task.quantity} to cart.")
            product = adapter.add_to_cart(product)
            ctx.update(selected_product={**product.to_dict(), "reason": reason})
            ctx.snapshot("added-to-cart")

            ctx.check_cancel()
            ctx.set_status(TaskStatus.checkout, "Going to checkout.")
            adapter.go_to_checkout()
            ctx.snapshot("checkout")

            ctx.check_cancel()
            payment: dict = {}
            want = adapter.address_country
            if want and (task.shipping_address or {}).get("country", "").upper() != want:
                local = self.call(_address_in(want))
                if local:
                    ctx.log(
                        f"{adapter.name} delivers only in {want}: using your address "
                        f"{local.get('label')} instead of "
                        f"{(task.shipping_address or {}).get('label', 'none')}."
                    )
                    task.shipping_address = local
                    ctx.update(shipping_address=local)
            if task.shipping_address:
                a = task.shipping_address
                ctx.set_status(
                    TaskStatus.filling_details,
                    f"Filling in the address ({a.get('label')}: {a.get('line1')}, "
                    f"{a.get('city')}).",
                )
                report = adapter.fill_checkout(task.shipping_address)
                if report.get("filled"):
                    ctx.log(f"Filled: {', '.join(report['filled'])}.")
                if report.get("not_found"):
                    ctx.log(
                        f"Couldn't find fields for: {', '.join(report['not_found'])}.", "warning"
                    )
                ctx.snapshot("address-filled")
            else:
                ctx.log("No saved address: the checkout's own address is used.", "warning")

            payment = adapter.detect_payment()
            ctx.update(payment=payment)
            ctx.log(f"Payment: {payment['note']}", "info" if payment["method"] else "warning")

            summary = adapter.checkout_summary()
            ctx.update(checkout_summary=summary)
            for issue in summary.get("issues") or []:
                ctx.log(f"Checkout note: {issue}", "warning")

            if adapter.place_without_approval(payment):
                total = summary.get("total") or "see the checkout"
                ctx.log(
                    f"Cash on Delivery order on {adapter.name}: placing it without approval, as "
                    f"you set (total {total}, you pay the courier at the door)."
                )
            else:
                ctx.wait_for_approval()  # <-- nothing is bought unless you approve

            ctx.set_status(TaskStatus.placing_order, "Placing the order.")
            confirmation = adapter.place_order(payment)
            ctx.snapshot("confirmation")
            number = parse_order_number(confirmation)
            ctx.update(order_confirmation=confirmation, order_number=number)
            if number:
                ctx.log(f"{adapter.name} order number: {number}.")
            ctx.set_status(TaskStatus.completed, "Order placed.")
        except TaskCancelled:
            if self.shutting_down:
                ctx.set_status(
                    TaskStatus.failed,
                    "The backend restarted during this task, so it stopped. Nothing was "
                    + ("cancelled" if task.kind == "cancel" else "ordered")
                    + ". Start it again.",
                )
            else:
                ctx.set_status(TaskStatus.cancelled, "Cancelled by you.")
        except ApprovalRejected as e:
            ctx.set_status(TaskStatus.rejected, str(e))
        except AgentError as e:
            if browser.lost:
                ctx.set_status(TaskStatus.failed, _BROWSER_LOST)
                return
            ctx.snapshot("failed")
            ctx.set_status(TaskStatus.failed, str(e))
        except Exception as e:
            if browser.lost:  # BrowserLost, or whatever the stopped CDP call raised
                ctx.set_status(TaskStatus.failed, _BROWSER_LOST)
                return
            log.exception("task %s failed", task_id)
            ctx.snapshot("error")
            ctx.log(traceback.format_exc(limit=5), "error")
            ctx.set_status(TaskStatus.failed, f"Unexpected error: {e}")
        finally:
            browser.stop()
