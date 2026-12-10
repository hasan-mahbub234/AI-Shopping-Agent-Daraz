"""Where Google Chrome and its profiles live on Linux, macOS and Windows."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

WINDOWS = sys.platform == "win32"
MACOS = sys.platform == "darwin"


def _local_appdata() -> Path:
    return Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")


def default_chrome_dir() -> Path:
    """Your normal Chrome folder, with one subfolder per profile and "Local State"."""
    if WINDOWS:
        return _local_appdata() / "Google" / "Chrome" / "User Data"
    if MACOS:
        return Path.home() / "Library" / "Application Support" / "Google" / "Chrome"
    return Path.home() / ".config" / "google-chrome"


def default_agent_dir() -> Path:
    """The agent's own Chrome folders (copies of your profiles)."""
    if WINDOWS:
        return _local_appdata() / "ai-shopping-chrome"
    if MACOS:
        return Path.home() / "Library" / "Application Support" / "ai-shopping-chrome"
    return Path.home() / ".config" / "ai-shopping-chrome"


def find_chrome(configured: str | None = None) -> str | None:
    """Path of the Google Chrome program, or None."""
    if configured:
        return configured if Path(configured).exists() else shutil.which(configured)
    if WINDOWS:
        roots = [os.environ.get(v) for v in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA")]
        for root in filter(None, roots):
            exe = Path(root) / "Google" / "Chrome" / "Application" / "chrome.exe"
            if exe.exists():
                return str(exe)
        return shutil.which("chrome")
    if MACOS:
        app = "Google Chrome.app/Contents/MacOS/Google Chrome"
        for root in (Path("/Applications"), Path.home() / "Applications"):
            if (root / app).exists():
                return str(root / app)
    for name in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser"):
        if found := shutil.which(name):
            return found
    return None


def detached() -> dict[str, Any]:
    """Popen options so Chrome keeps running on its own, apart from the backend's console."""
    if WINDOWS:
        return {"creationflags": subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP}
    return {"start_new_session": True}
