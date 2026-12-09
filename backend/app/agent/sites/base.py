from __future__ import annotations

import time
from abc import ABC, abstractmethod
from typing import Any, Protocol

from app.agent.browser import BrowserSession
from app.agent.checkout import detect_payment, fill_address
from app.agent.llm import ShoppingBrain
from app.agent.types import AgentError, Product
from app.models import TaskStatus


class AgentContext(Protocol):
    """What a site adapter may use from the running task (implemented by the runner)."""

    query: str
    notes: str | None
    quantity: int
    max_price: float | None
    brain: ShoppingBrain

    def log(self, message: str, level: str = "info") -> None: ...
    def set_status(self, status: TaskStatus, message: str | None = None) -> None: ...
    def check_cancel(self) -> None: ...
    def snapshot(self, name: str) -> None: ...
    def wait_for_user(self, reason: str, resolved: Any) -> None: ...


class SiteAdapter(ABC):
    key: str
    name: str

    # Buttons that finally submit an order. Only ever clicked after you approve.
    place_order_selectors: list[str] = []
    # Checkout is "ready" as soon as its address form shows (the order button often appears
    # only after address and payment are filled).
    checkout_ready_selectors: list[str] = [
        'input[autocomplete~="address-line1"]',
        'input[autocomplete~="email"]',
        'input[autocomplete~="postal-code"]',
        'input[name*="address" i]',
        'input[type="email"]',
    ]
    place_order_text = r"^(place (your )?order|submit order|complete (order|purchase)|pay now)\b"

    def __init__(self, base_url: str, browser: BrowserSession, ctx: AgentContext):
        self.base_url = base_url.rstrip("/")
        self.b = browser
        self.ctx = ctx

    # ---------------------------------------------------------------- human-in-the-loop
    def blocker(self) -> str | None:
        """Return a reason if a CAPTCHA, login wall, etc. needs the user, else None."""
        return None

    def hard_block(self) -> str | None:
        """Return a reason if the site refuses access outright (nothing the user can solve)."""
        return None

    def ensure_clear(self) -> None:
        hard = self.hard_block()
        if hard:
            raise AgentError(hard)
        reason = self.blocker()
        if reason:
            # We never try to solve CAPTCHAs: the user does it in the visible browser window.
            self.ctx.wait_for_user(reason, self._cleared)

    def _cleared(self) -> bool:
        hard = self.hard_block()
        if hard:
            raise AgentError(hard)
        return self.blocker() is None

    def guard_price(self, price: float | None) -> None:
        mp = self.ctx.max_price
        if mp is not None and price is not None and price > mp:
            raise AgentError(f"Price {price:.2f} is above your max price {mp:.2f}; stopped.")

    # ---------------------------------------------------------------- steps
    @abstractmethod
    def search(self, query: str) -> list[Product]: ...

    @abstractmethod
    def add_to_cart(self, product: Product) -> Product:
        """Open the product, choose options/quantity, add to cart. Returns updated product."""

    @abstractmethod
    def go_to_checkout(self) -> None: ...

    def checkout_summary(self) -> dict[str, Any]:
        summary = self.ctx.brain.summarize_checkout(self.b.text(), self.ctx.query)
        summary["page_url"] = self.b.url
        return summary

    @abstractmethod
    def is_order_confirmed(self) -> bool: ...

    # ---------------------------------------------------------------- address & payment
    # Set on stores that deliver to one country only (ISO code): the runner then uses one of
    # your addresses in that country if the selected one is elsewhere.
    address_country: str | None = None

    # True: pick the cheapest matching result that is well rated, not the closest match.
    pick_value: bool = False

    # Set on sites that pay with the method saved in your account (no wallet choice).
    account_payment: str | None = None

    def place_without_approval(self, payment: dict[str, Any]) -> bool:
        """True only where you chose to skip the Approve step (Daraz Cash on Delivery)."""
        return False

    def fill_checkout(self, address: dict[str, Any]) -> dict[str, Any]:
        report = fill_address(self.b, address)
        time.sleep(1)  # shipping rates / payment section load after the address
        return report

    def wait_checkout_ready(self, timeout: float = 10) -> None:
        self.b.wait_for_any(
            self.checkout_ready_selectors + self.place_order_selectors, timeout=timeout
        )

    def detect_payment(self) -> dict[str, Any]:
        """Pick a payment method: Google Pay first, then Stripe, then the account's own."""
        found = detect_payment(self.b)
        options = found.get("options") or []
        if found.get("google_pay"):
            method, note = "google_pay", "Google Pay found."
        elif found.get("stripe"):
            method, note = "stripe", "No Google Pay; Stripe found."
        elif self.account_payment:
            method, note = "account", f"No Google Pay or Stripe; uses {self.account_payment}."
        else:
            method = None
            note = "Neither Google Pay nor Stripe is offered here." + (
                f" Available: {', '.join(options)}." if options else ""
            )
        return {
            "method": method,
            "note": note,
            "available": options,
            "google_pay": bool(found.get("google_pay")),
            "stripe": bool(found.get("stripe")),
        }

    # ---------------------------------------------------------------- placing the order
    def _wait_confirmed(self, seconds: float) -> bool:
        end = time.time() + seconds
        while time.time() < end:
            if self.is_order_confirmed():
                return True
            time.sleep(1.5)
        return False

    def _click_place_button(self) -> str | None:
        return self.b.click_first(self.place_order_selectors) or self.b.click_text(
            self.place_order_text
        )

    def place_order(self, payment: dict[str, Any] | None = None) -> str:
        """Runs only after you approved. Wallet/provider windows are confirmed by you."""
        method = (payment or {}).get("method")
        if method in ("google_pay", "stripe"):
            self._pay_with(method)
        else:
            clicked = self._click_place_button()
            if clicked:
                self.ctx.log(f"Clicked '{clicked}'.")
            if not clicked or not self._wait_confirmed(45):
                self.ctx.wait_for_user(
                    "Finish the payment in the browser window"
                    + ("" if method == "account" else " (no Google Pay or Stripe here)")
                    + ". The agent sees when the order is confirmed.",
                    self.is_order_confirmed,
                )
        return self.b.text(1500)

    def _pay_with(self, method: str) -> None:
        name = "Google Pay" if method == "google_pay" else "Stripe"
        found = detect_payment(self.b).get(method)  # re-find: the page may have re-rendered
        if not found:
            raise AgentError(f"{name} is no longer on the page; nothing was paid.")
        self.b.click(found["selector"])
        self.ctx.log(f"Clicked {name} ({found.get('label') or found['kind']}).")
        if found["kind"] == "radio":
            time.sleep(1.5)
            clicked = self._click_place_button()
            if clicked:
                self.ctx.log(f"Clicked '{clicked}'.")
        if self._wait_confirmed(20):
            return
        # The wallet/provider opens its own window: the final tap there is yours.
        self.ctx.wait_for_user(
            f"Confirm the payment in the {name} window (it may ask you to sign in). "
            "The agent sees when the order is confirmed.",
            self.is_order_confirmed,
        )
