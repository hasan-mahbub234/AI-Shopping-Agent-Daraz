import json

import pytest

from app.agent.chrome_profiles import agent_profile_for, signed_in_profiles
from app.agent.types import AgentError


@pytest.fixture
def chrome(tmp_path):
    src = tmp_path / "chrome"
    (src / "Profile 2" / "Cache").mkdir(parents=True)
    (src / "Profile 2" / "Cookies").write_text("cookies")
    (src / "Profile 2" / "Cache" / "blob").write_text("big")
    state = {
        "profile": {"info_cache": {"Profile 2": {"user_name": "Test@Example.com", "name": "T"}}}
    }
    (src / "Local State").write_text(json.dumps(state))
    return src


def test_finds_profile_by_email(chrome):
    assert signed_in_profiles(chrome) == {"test@example.com": ("Profile 2", "T")}


def test_copies_once_without_caches(chrome, tmp_path):
    p = agent_profile_for("test@example.com", chrome, tmp_path / "accounts")
    assert (p / "Default" / "Cookies").read_text() == "cookies"
    assert not (p / "Default" / "Cache").exists()
    (p / "Default" / "Cookies").write_text("agent logins")  # the copy lives its own life
    assert agent_profile_for("TEST@example.com", chrome, tmp_path / "accounts") == p
    assert (p / "Default" / "Cookies").read_text() == "agent logins"


def test_unknown_email_explains(chrome, tmp_path):
    with pytest.raises(AgentError, match=r"signed in as nobody@example\.com"):
        agent_profile_for("nobody@example.com", chrome, tmp_path / "accounts")
