"""Find the Chrome profile signed in with a given Google account, and keep a copy for the agent.

Chrome (136+) refuses remote control of profiles in its normal folder, so the agent uses a copy
of the profile in its own folder. The copy is made once and keeps its own logins afterwards.
"""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import signal
import time
from pathlib import Path

from app.agent.types import AgentError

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
    shutil.copytree(chrome_dir / folder, tmp / "Default", ignore=_SKIP, symlinks=True)
    tmp.rename(dest)
    return dest


def running_profile(port: int) -> Path | None:
    """--user-data-dir of the Chrome listening on this debug port (Linux), if we can tell."""
    flag = f"--remote-debugging-port={port}".encode()
    for cmdline in Path("/proc").glob("[0-9]*/cmdline"):
        try:
            args = cmdline.read_bytes().split(b"\0")
        except OSError:
            continue
        if flag in args and not any(a.startswith(b"--type=") for a in args):
            for a in args:
                if a.startswith(b"--user-data-dir="):
                    return Path(a.split(b"=", 1)[1].decode()).expanduser()
    return None


def running_chrome_pid(port: int) -> int | None:
    """PID of the main Chrome process listening on this debug port (Linux), if any."""
    flag = f"--remote-debugging-port={port}".encode()
    for cmdline in Path("/proc").glob("[0-9]*/cmdline"):
        try:
            args = cmdline.read_bytes().split(b"\0")
        except OSError:
            continue
        if flag in args and not any(a.startswith(b"--type=") for a in args):
            return int(cmdline.parent.name)
    return None


def close_chrome(port: int, wait: float = 15) -> bool:
    """Close the Chrome on this debug port (it saves its logins on a normal close)."""
    pid = running_chrome_pid(port)
    if pid is None:
        return True
    try:
        os.kill(pid, signal.SIGTERM)
    except ProcessLookupError:
        return True
    end = time.time() + wait
    while time.time() < end:
        if running_chrome_pid(port) is None:
            return True
        time.sleep(0.3)
    return False
