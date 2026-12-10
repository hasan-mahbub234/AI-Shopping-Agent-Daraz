"""Find the Chrome profile signed in with a given Google account, and keep a copy for the agent.

Chrome (136+) refuses remote control of profiles in its normal folder, so the agent uses a copy
of the profile in its own folder. The copy is made once and keeps its own logins afterwards.
Works on Linux, macOS and Windows (see app/oschrome.py for where Chrome lives on each).
"""

from __future__ import annotations

import contextlib
import json
import logging
import re
import shutil
import urllib.request
from pathlib import Path

import psutil
from websockets.sync.client import connect

from app.agent.types import AgentError
from app.oschrome import WINDOWS

log = logging.getLogger(__name__)

# Caches are big and rebuilt by Chrome; Singleton* lock files belong to the running original.
_SKIP = shutil.ignore_patterns(
    "Cache", "Code Cache", "GPUCache", "DawnGraphiteCache", "DawnWebGPUCache",
    "CacheStorage", "ScriptCache", "Singleton*", "LOCK", "*.tmp",
)  # fmt: skip


def signed_in_profiles(chrome_dir: Path) -> dict[str, tuple[str, str]]:
    """{email (lowercase): (profile folder, profile name)} for profiles signed in to Google."""
    try:
        state = json.loads((chrome_dir / "Local State").read_text())
    except (OSError, ValueError):
        return {}
    out: dict[str, tuple[str, str]] = {}
    for folder, info in (state.get("profile", {}).get("info_cache") or {}).items():
        email = (info.get("user_name") or "").strip().lower()
        if email:
            out[email] = (folder, info.get("name") or folder)
    return out


def _safe(email: str) -> str:
    return re.sub(r"[^a-z0-9@._-]", "_", email.lower())


def agent_profile_for(email: str, chrome_dir: Path, accounts_dir: Path) -> Path:
    """The agent's copy of the profile signed in as `email`, copying it the first time."""
    email = email.strip().lower()
    dest = accounts_dir / _safe(email)
    if (dest / "Default").is_dir():
        return dest
    profiles = signed_in_profiles(chrome_dir)
    if email not in profiles:
        names = ", ".join(sorted(name for _, name in profiles.values())) or "none"
        raise AgentError(
            f"No Chrome profile is signed in as {email}. Sign in to that Google account in "
            f"Chrome first (profiles signed in now: {names}), or pick another account on the "
            "Account page."
        )
    folder, name = profiles[email]
    log.info("Copying Chrome profile %r (%s) for the agent", name, folder)
    tmp = dest.with_name(dest.name + ".copying")
    shutil.rmtree(tmp, ignore_errors=True)
    try:
        shutil.copytree(chrome_dir / folder, tmp / "Default", ignore=_SKIP, symlinks=True)
        if WINDOWS:
            # Windows keeps the key that unlocks the saved logins in "Local State", not in the
            # profile folder: without it the copy would be signed out of everything.
            shutil.copy2(chrome_dir / "Local State", tmp / "Local State")
    except (shutil.Error, OSError) as e:
        shutil.rmtree(tmp, ignore_errors=True)
        if WINDOWS:
            raise AgentError(
                f"Chrome has the profile {name!r} open, so its logins can't be copied for the "
                "agent. Close every Chrome window once (check the tray icon too), then start the "
                "order again. This is needed only the first time."
            ) from e
        raise AgentError(f"Couldn't copy the Chrome profile {name!r} for the agent: {e}") from e
    tmp.rename(dest)
    return dest


def _main_chrome(port: int) -> psutil.Process | None:
    """The main Chrome process started with this debug port (Linux, macOS, Windows)."""
    flag = f"--remote-debugging-port={port}"
    for proc in psutil.process_iter(["cmdline"]):
        try:
            args = proc.info["cmdline"] or []
        except (psutil.Error, OSError):
            continue
        if flag in args and not any(a.startswith("--type=") for a in args):
            return proc
    return None


def running_profile(port: int) -> Path | None:
    """--user-data-dir of the Chrome listening on this debug port, if we can tell."""
    proc = _main_chrome(port)
    for a in (proc.info["cmdline"] or []) if proc else []:
        if a.startswith("--user-data-dir="):
            return Path(a.split("=", 1)[1].strip('"')).expanduser()
    return None


def running_chrome_pid(port: int) -> int | None:
    """PID of the main Chrome process listening on this debug port, if any."""
    proc = _main_chrome(port)
    return proc.pid if proc else None


def _close_over_cdp(port: int) -> None:
    """Ask Chrome to quit through its debug port: a normal close, which saves its logins."""
    with urllib.request.urlopen(f"http://127.0.0.1:{port}/json/version", timeout=3) as r:
        url = json.loads(r.read())["webSocketDebuggerUrl"]
    with connect(url, open_timeout=3, close_timeout=1) as ws:
        ws.send(json.dumps({"id": 1, "method": "Browser.close"}))


def close_chrome(port: int, wait: float = 15) -> bool:
    """Close the Chrome on this debug port (it saves its logins on a normal close)."""
    proc = _main_chrome(port)
    if proc is None:
        return True
    try:
        _close_over_cdp(port)
    except Exception:
        with contextlib.suppress(psutil.Error):
            proc.terminate()  # SIGTERM on Linux/macOS: Chrome still closes normally
    try:
        proc.wait(wait)
    except psutil.TimeoutExpired:
        return False
    except psutil.Error:
        pass
    return True
