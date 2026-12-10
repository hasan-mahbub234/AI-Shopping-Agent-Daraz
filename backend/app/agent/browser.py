"""Thin wrapper over SeleniumBase CDP mode.

sb_cdp drives Chrome with its own asyncio loop (run_until_complete), so every call here must
happen on the one worker thread that created the session, never on FastAPI's event loop.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import shutil
import subprocess
import threading
import time
import urllib.request
from pathlib import Path
from typing import Any

from mycdp import fed_cm
from mycdp import input_ as cdp_input
from seleniumbase import sb_cdp
from seleniumbase.core.sb_cdp import CDPMethods
from seleniumbase.undetected.cdp_driver import cdp_util

from app.agent.chrome_profiles import close_chrome, running_profile
from app.agent.types import AgentError, BrowserLost

log = logging.getLogger(__name__)

_VISIBLE_JS = """
const __vis = (e) => {
  if (!e) return false;
  const r = e.getBoundingClientRect(); const s = getComputedStyle(e);
  return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none';
};
"""


def port_alive(host: str, port: int, timeout: float = 2) -> bool:
    try:
        with urllib.request.urlopen(f"http://{host}:{port}/json/version", timeout=timeout):
            return True
    except Exception:
        return False


_launch_lock = threading.Lock()


def chrome_binary() -> str | None:
    return next(
        (
            shutil.which(c)
            for c in ("google-chrome", "google-chrome-stable", "chromium")
            if shutil.which(c)
        ),
        None,
    )


def launch_chrome(port: int, profile: Path, host: str = "127.0.0.1") -> subprocess.Popen | None:
    """Open the agent's signed-in Chrome profile (as scripts/open-chrome.sh does).

    Returns the process if this call opened it, None if it was already open or failed.
    """
    with _launch_lock:
        if port_alive(host, port, 1):
            return None
        chrome = chrome_binary()
        if not chrome:
            log.warning("Chrome not found; can't open it automatically")
            return None
        profile.mkdir(parents=True, exist_ok=True)
        log.info("Opening Chrome with profile %s on port %s", profile, port)
        proc = subprocess.Popen(
            [
                chrome,
                f"--remote-debugging-port={port}",
                f"--user-data-dir={profile}",
                "--no-first-run",
                "--no-default-browser-check",
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        for _ in range(30):
            if port_alive(host, port, 1):
                return proc
            time.sleep(0.5)
        return proc


class BrowserSession:
    def __init__(
        self,
        profile_dir: Path,
        headless: bool,
        timeout_ms: int,
        attach_host: str = "127.0.0.1",
        attach_port: int | None = None,
        attach_profile: Path | None = None,
        sandbox: bool = True,
    ):
        self.profile_dir = profile_dir
        self.sandbox = sandbox
        self.headless = headless
        self.timeout = timeout_ms / 1000
        self.attach_host = attach_host
        self.attach_port = attach_port
        self.attach_profile = attach_profile
        self.sb: Any = None
        self.lost = False
        self._opened: subprocess.Popen | None = None  # Chrome we opened for this task
        self.switched_from: str | None = None  # agent window of another account we closed
        self._watch_stop = threading.Event()
        self._fedcm: list[Any] = []  # Chrome's own sign-in dialogs seen (FedCM)
        self._fedcm_on = False

    # ---------------------------------------------------------------- lifecycle
    def start(self) -> None:
        if self.attach_port:
            self._attach()
        else:
            self.profile_dir.mkdir(parents=True, exist_ok=True)
            # A persistent profile keeps your logins (Daraz, Google) between tasks.
            self.sb = sb_cdp.Chrome(
                user_data_dir=str(self.profile_dir),
                headless=self.headless,
                # On Linux SeleniumBase otherwise draws Chrome on a hidden screen of its own:
                # use the real one ($DISPLAY: your desktop, or Docker's viewer) so you can help.
                headed=not self.headless,
                lang="en-US",
                sandbox=self.sandbox,
            )
        threading.Thread(target=self._watch, name="browser-watchdog", daemon=True).start()

    def _watch(self) -> None:
        """If the Chrome window goes away, unblock the agent instead of letting it hang."""
        host, port = self.sb.driver.config.host, self.sb.driver.config.port
        misses = 0
        while not self._watch_stop.wait(3):
            if self.lost or not port_alive(host, port):
                misses += 1
                if misses >= 2:
                    self.lost = True
                    # Stopping the loop makes the blocked run_until_complete call raise.
                    with contextlib.suppress(Exception):
                        self.sb.loop.call_soon_threadsafe(self.sb.loop.stop)
            else:
                misses = 0

    def _check(self) -> None:
        if self.lost:
            raise BrowserLost("The Chrome window was closed or crashed during the task.")

    def _launch_local_chrome(self) -> None:
        if self.attach_port and self.attach_profile:
            self._opened = launch_chrome(self.attach_port, self.attach_profile, self.attach_host)

    def _attach(self) -> None:
        """Connect to a Chrome the user opened, and work in a new tab of it."""
        assert self.attach_port
        local = self.attach_host in ("127.0.0.1", "localhost")
        # Look at the process, not only the port: a busy Chrome can hold the port without
        # answering in time, and launching another one then connects to the wrong account.
        other = running_profile(self.attach_port) if local else None
        if self.attach_profile and other and other.resolve() != self.attach_profile.resolve():
            if other.parent.resolve() == self.attach_profile.parent.resolve():
                # Another of the agent's own account windows (e.g. left over from a task the
                # backend restart interrupted): close it and open the account you chose.
                log.info(
                    "Closing the agent's Chrome for %s to use %s",
                    other.name,
                    self.attach_profile.name,
                )
                if not close_chrome(self.attach_port):
                    raise AgentError(
                        f"The agent's Chrome window for {other.name} didn't close. Close it, "
                        "then try again."
                    )
                self.switched_from = other.name
                other = None
            else:
                raise AgentError(
                    f"A Chrome window for a different account is open (profile {other}). "
                    "Close it and try again, so the agent uses the account chosen on the Account "
                    "page."
                )
        if other is None and local and not port_alive(self.attach_host, self.attach_port):
            self._launch_local_chrome()
            now = running_profile(self.attach_port)
            if self.attach_profile and now and now.resolve() != self.attach_profile.resolve():
                raise AgentError(
                    f"The Chrome on port {self.attach_port} uses profile {now}, not the account "
                    "chosen on the Account page. Close it and try again."
                )
        loop = asyncio.new_event_loop()
        try:
            driver = cdp_util.start_sync(
                host=self.attach_host, port=self.attach_port, loop=loop, lang="en-US"
            )
            page = loop.run_until_complete(driver.get("about:blank", new_tab=True))
        except Exception as e:
            loop.close()
            raise AgentError(
                f"Couldn't connect to your Chrome on port {self.attach_port}. Open it with "
                f"--remote-debugging-port={self.attach_port} (see README), or remove "
                "CHROME_DEBUG_PORT from .env to let the agent open its own Chrome."
            ) from e
        self.sb = CDPMethods(loop, page, driver)

    def stop(self) -> None:
        self._watch_stop.set()
        if self.lost:  # nothing to talk to; CDP calls would hang
            self.sb = None
            self._opened = None
            return
        if self.attach_port:
            if self._opened is not None:
                # We opened this Chrome for the task: close it again (it saves its logins).
                self._opened.terminate()
                with contextlib.suppress(subprocess.TimeoutExpired):
                    self._opened.wait(10)
                self._opened = None
            elif self.sb is not None:
                # You opened it: close only the agent's tab, leave your window alone.
                try:
                    self.sb.loop.run_until_complete(self.sb.page.close())
                except Exception:
                    log.debug("closing agent tab failed", exc_info=True)
            self.sb = None
            return
        if self.sb is not None:
            try:
                self.sb.driver.stop()
            except Exception:
                log.debug("browser stop failed", exc_info=True)
            self.sb = None

    # ---------------------------------------------------------------- navigation / reading
    def open(self, url: str, settle: float = 1.5) -> None:
        """Open a page. `settle` is the most to wait for it to finish loading, not a fixed sleep."""
        self._check()
        self.sb.open(url)
        self.wait_until("document.readyState === 'complete'", timeout=settle)
        time.sleep(0.2)  # let late scripts attach their handlers

    def wait_until(self, condition_js: str, timeout: float = 5, every: float = 0.25) -> bool:
        """Poll a JS expression until it's truthy. Returns False on timeout."""
        end = time.time() + timeout
        while True:
            with contextlib.suppress(Exception):
                if self.js(f"return !!({condition_js})"):
                    return True
            if time.time() >= end:
                return False
            time.sleep(every)

    def wait_url_change(self, old_url: str, timeout: float = 8) -> bool:
        """After a click that navigates: wait for the new page instead of sleeping."""
        end = time.time() + timeout
        while time.time() < end:
            if self.url != old_url:
                self.wait_until(
                    "document.readyState !== 'loading'", timeout=max(0, end - time.time())
                )
                return True
            time.sleep(0.25)
        return False

    @property
    def url(self) -> str:
        return self.sb.get_current_url() or ""

    def title(self) -> str:
        return self.sb.get_title() or ""

    def text(self, limit: int = 20000) -> str:
        t = self.js("return document.body ? document.body.innerText : ''") or ""
        return t[:limit]

    def js(self, body: str) -> Any:
        """Run JS as the body of an async function (so `await` works) and return JSON data."""
        self._check()
        expr = (
            f"(async () => {{ {_VISIBLE_JS}\n const __r = await (async () => {{ {body} }})();"
            " return JSON.stringify(__r === undefined ? null : __r); })()"
        )
        for attempt in range(3):
            try:
                raw = self.sb.loop.run_until_complete(
                    self.sb.page.evaluate(expr, await_promise=True)
                )
                break
            except TypeError as e:
                # Chrome answered nothing: the page navigated or reloaded while the script ran
                # (e.g. a redirect after signing in), so the script's page is gone. Let the new
                # page load and run it again.
                if "unpack" not in str(e):
                    raise
                if attempt == 2:
                    raise AgentError(
                        "The page kept reloading while the agent read it. Try the task again."
                    ) from e
                self._check()
                time.sleep(1.5)
        return json.loads(raw) if isinstance(raw, str) else raw

    def exists(self, selector: str) -> bool:
        return bool(self.js(f"return !!document.querySelector({json.dumps(selector)})"))

    def visible(self, selector: str) -> bool:
        return bool(self.js(f"return __vis(document.querySelector({json.dumps(selector)}))"))

    def wait_for_any(self, selectors: list[str], timeout: float | None = None) -> str | None:
        """First selector that becomes visible (all checked in one round trip), or None."""
        if not selectors:
            return None
        end = time.time() + (timeout or self.timeout)
        js = f"return {json.dumps(selectors)}.find(s => __vis(document.querySelector(s))) || null"
        while True:
            with contextlib.suppress(Exception):
                if found := self.js(js):
                    return found
            if time.time() >= end:
                return None
            time.sleep(0.25)

    # ---------------------------------------------------------------- actions
    def click(self, selector: str) -> bool:
        """Real mouse click on the first visible element matching selector."""
        if not self.visible(selector):
            return False
        try:
            self.sb.scroll_into_view(selector)
            self.sb.mouse_click(selector)
        except Exception:
            self.sb.click(selector)
        return True

    def click_first(self, selectors: list[str]) -> str | None:
        for sel in selectors:
            if self.click(sel):
                return sel
        return None

    def click_text(self, pattern: str, scope: str = "body") -> str | None:
        """Click a visible, enabled button/link whose label matches the regex pattern."""
        label = self.js(
            f"""
            const re = new RegExp({json.dumps(pattern)}, 'i');
            const root = document.querySelector({json.dumps(scope)}) || document.body;
            document.querySelectorAll('[data-agent-target]').forEach(e =>
              e.removeAttribute('data-agent-target'));
            const els = [...root.querySelectorAll(
              'button, input[type=submit], input[type=button], a, [role=button]')];
            const label = e => (e.innerText || e.value || e.getAttribute('aria-label') || '')
              .trim().replace(/\\s+/g, ' ');
            const el = els.find(e => __vis(e) && !e.disabled &&
              e.getAttribute('aria-disabled') !== 'true' && re.test(label(e)) &&
              label(e).length < 80);
            if (!el) return null;
            el.setAttribute('data-agent-target', '1');
            return label(el);
            """
        )
        if not label:
            return None
        self.click('[data-agent-target="1"]')
        return label

    # ---------------------------------------------------------------- Chrome sign-in dialog
    # "Sign in to <site> with google.com" is Chrome's own dialog (FedCM), not part of the page:
    # page clicks can't reach it, the DevTools protocol can.
    def watch_signin_dialogs(self) -> None:
        self._check()
        if self._fedcm_on:
            return
        self.sb.page.add_handler(fed_cm.DialogShown, lambda e: self._fedcm.append(e))
        self.sb.loop.run_until_complete(
            self.sb.page.send(fed_cm.enable(disable_rejection_delay=True))
        )
        self._fedcm_on = True

    def signin_dialog(self) -> Any:
        """The newest Chrome sign-in dialog shown since watching started, or None."""
        self._check()
        self.sb.loop.run_until_complete(asyncio.sleep(0.05))  # let pending events arrive
        return self._fedcm[-1] if self._fedcm else None

    def signin_select(self, dialog_id: str, account_index: int) -> None:
        self._check()
        self._fedcm.clear()
        self.sb.loop.run_until_complete(
            self.sb.page.send(fed_cm.select_account(dialog_id, account_index))
        )

    def signin_continue(self, dialog_id: str) -> None:
        self._check()
        self._fedcm.clear()
        self.sb.loop.run_until_complete(
            self.sb.page.send(
                fed_cm.click_dialog_button(
                    dialog_id, fed_cm.DialogButton.CONFIRM_IDP_LOGIN_CONTINUE
                )
            )
        )

    # ---------------------------------------------------------------- other windows
    # e.g. the "Sign in with Google" window a store opens. Only used to press buttons there;
    # nothing is ever typed into it.
    def popup(self, url_part: str) -> Any:
        """Another open tab/window whose URL contains url_part, or None."""
        self._check()
        with contextlib.suppress(Exception):
            self.sb.loop.run_until_complete(self.sb.driver.update_targets())
        for tab in self.sb.driver.tabs:
            target = tab.target
            if getattr(target, "type_", "page") != "page":  # hidden iframes, workers
                continue
            if tab is not self.sb.page and url_part in (getattr(target, "url", "") or ""):
                return tab
        return None

    def popup_js(self, tab: Any, body: str) -> Any:
        self._check()
        expr = (
            f"(async () => {{ {_VISIBLE_JS}\n const __r = await (async () => {{ {body} }})();"
            " return JSON.stringify(__r === undefined ? null : __r); })()"
        )
        raw = self.sb.loop.run_until_complete(tab.evaluate(expr, await_promise=True))
        return json.loads(raw) if isinstance(raw, str) else raw

    def popup_click(self, tab: Any, selector: str) -> bool:
        """Real mouse click (press + release) on an element in another window."""
        box = self.popup_js(
            tab,
            f"""const e = document.querySelector({json.dumps(selector)});
            if (!e || !__vis(e)) return null;
            e.scrollIntoView({{block: 'center'}});
            const r = e.getBoundingClientRect();
            return [r.left + r.width / 2, r.top + r.height / 2];""",
        )
        if not box:
            return False
        x, y = box
        for kind in ("mousePressed", "mouseReleased"):
            self.sb.loop.run_until_complete(
                tab.send(
                    cdp_input.dispatch_mouse_event(
                        kind, x, y, button=cdp_input.MouseButton.LEFT, click_count=1
                    )
                )
            )
        return True

    def screenshot(self, path: Path) -> Path | None:
        if self.lost or self.sb is None:
            return None
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            self.sb.save_screenshot(path.name, folder=str(path.parent))
            return path
        except Exception:
            log.warning("screenshot failed", exc_info=True)
            return None
