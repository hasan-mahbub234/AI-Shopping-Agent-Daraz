import shutil
from pathlib import Path

import pytest

from app import oschrome
from app.agent import chrome_profiles


@pytest.mark.parametrize(
    ("windows", "macos", "chrome", "agent"),
    [
        (False, False, ".config/google-chrome", ".config/ai-shopping-chrome"),
        (False, True, "Library/Application Support/Google/Chrome",
         "Library/Application Support/ai-shopping-chrome"),
        (True, False, "Google/Chrome/User Data", "ai-shopping-chrome"),
    ],
)  # fmt: skip
def test_chrome_folders_per_os(monkeypatch, tmp_path, windows, macos, chrome, agent):
    monkeypatch.setattr(oschrome, "WINDOWS", windows)
    monkeypatch.setattr(oschrome, "MACOS", macos)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    assert oschrome.default_chrome_dir().as_posix().endswith(chrome)
    assert oschrome.default_agent_dir().as_posix().endswith(agent)


def test_finds_chrome_on_macos(monkeypatch, tmp_path):
    monkeypatch.setattr(oschrome, "MACOS", True)
    monkeypatch.setattr(oschrome.Path, "home", lambda: tmp_path)
    exe = tmp_path / "Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
    exe.parent.mkdir(parents=True)
    exe.touch()
    monkeypatch.setattr(shutil, "which", lambda _n: None)
    assert oschrome.find_chrome() == str(exe)  # ~/Applications (no /Applications copy here)


def test_finds_chrome_on_windows(monkeypatch, tmp_path):
    monkeypatch.setattr(oschrome, "WINDOWS", True)
    for v in ("PROGRAMFILES", "PROGRAMFILES(X86)"):
        monkeypatch.delenv(v, raising=False)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    exe = tmp_path / "Google/Chrome/Application/chrome.exe"
    exe.parent.mkdir(parents=True)
    exe.touch()
    assert oschrome.find_chrome() == str(exe)


def _chrome_dir(tmp_path: Path) -> Path:
    src = tmp_path / "chrome"
    (src / "Profile 1" / "Network").mkdir(parents=True)
    (src / "Profile 1" / "Network" / "Cookies").write_text("cookies")
    (src / "Local State").write_text(
        '{"profile":{"info_cache":{"Profile 1":{"user_name":"A@x.com","name":"A"}}},'
        '"os_crypt":{"encrypted_key":"k"}}'
    )
    return src


def test_windows_copy_keeps_the_login_key(monkeypatch, tmp_path):
    monkeypatch.setattr(chrome_profiles, "WINDOWS", True)
    dest = chrome_profiles.agent_profile_for("a@x.com", _chrome_dir(tmp_path), tmp_path / "acc")
    assert (dest / "Default" / "Network" / "Cookies").read_text() == "cookies"
    assert "encrypted_key" in (dest / "Local State").read_text()


def test_windows_locked_profile_asks_to_close_chrome(monkeypatch, tmp_path):
    monkeypatch.setattr(chrome_profiles, "WINDOWS", True)

    def locked(*_a, **_k):
        raise shutil.Error([("Cookies", "dest", "being used by another process")])

    monkeypatch.setattr(chrome_profiles.shutil, "copytree", locked)
    with pytest.raises(chrome_profiles.AgentError, match="Close every Chrome window once"):
        chrome_profiles.agent_profile_for("a@x.com", _chrome_dir(tmp_path), tmp_path / "acc")
    assert not (tmp_path / "acc" / "a@x.com").exists()
