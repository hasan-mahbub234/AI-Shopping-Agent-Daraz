from functools import lru_cache
from pathlib import Path

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.oschrome import default_agent_dir, default_chrome_dir

BACKEND_DIR = Path(__file__).resolve().parent.parent
PROJECT_DIR = BACKEND_DIR.parent


class Settings(BaseSettings):
    """Settings are read from the project-root .env (and backend/.env if present)."""

    model_config = SettingsConfigDict(
        env_file=(PROJECT_DIR / ".env", BACKEND_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "AI Shopping Agent"
    debug: bool = False
    log_level: str = "INFO"
    api_v1_prefix: str = "/api/v1"
    cors_origins: list[str] = ["http://localhost:3000"]

    database_url: str

    storage_root: Path = Path("./storage")

    # Browser
    headless: bool = False
    browser_timeout_ms: int = 15000
    # Use a Chrome you opened yourself (started with --remote-debugging-port) instead of
    # launching one. The agent works in its own tab and never closes your window.
    chrome_debug_port: int | None = None
    chrome_debug_host: str = "127.0.0.1"
    # If that Chrome isn't open when a task starts, open it with this profile folder (and close
    # it again when the task ends).
    chrome_agent_profile: Path = Field(default_factory=default_agent_dir)
    # The Google account to shop as is chosen on the app's Account page (stored in the database).
    # Your normal Chrome folder (found for Linux, macOS and Windows), and the Chrome program.
    chrome_user_data_dir: Path = Field(default_factory=default_chrome_dir)
    chrome_path: str | None = None
    # Chrome's own sandbox. Docker turns it off: the container is the sandbox there, and Chrome's
    # can't start inside Docker's default security profile.
    chrome_sandbox: bool = True
    # Where you watch and help the agent's own browser (Docker's noVNC viewer). Unset when the
    # agent uses your Chrome: its window is then on your desktop.
    browser_view_url: str | None = None
    # How long the agent waits for you to solve a CAPTCHA / log in / finish payment.
    human_wait_minutes: int = 10

    # Store base URLs
    daraz_base_url: str = "https://www.daraz.com.bd"

    # LLM (OpenAI-compatible). Blank key -> deterministic heuristics instead of an LLM.
    openai_api_key: str = ""
    openai_base_url: str = "https://api.openai.com/v1"
    llm_model: str = "gpt-4o-mini"
    vision_model: str = "gpt-4o-mini"
    whisper_model: str = "whisper-1"
    tts_model: str = "tts-1"
    tts_voice: str = "alloy"
    max_upload_size_bytes: int = 10 * 1024 * 1024

    approval_ttl_minutes: int = 15
    # Daraz Cash on Delivery orders are placed without the Approve step (you pay the courier
    # at the door). Set to false to approve them like every other order.
    daraz_cod_without_approval: bool = True
    # Listings averaging below this many stars (from 5+ ratings) are never chosen.
    daraz_bad_rating: float = 3.5

    @field_validator("chrome_debug_port", mode="before")
    @classmethod
    def _blank_port(cls, v: object) -> object:
        return None if isinstance(v, str) and not v.strip() else v  # "" = launch own Chrome

    @field_validator("openai_api_key", mode="before")
    @classmethod
    def _strip_key(cls, v: str | None) -> str:
        return (v or "").strip().strip("'\"").strip()

    @property
    def storage_path(self) -> Path:
        p = self.storage_root
        return p if p.is_absolute() else (BACKEND_DIR / p).resolve()

    @property
    def chrome_profile_dir(self) -> Path:
        return self.storage_path / "chrome-profile"

    @property
    def uploads_dir(self) -> Path:
        return self.storage_path / "uploads"

    @property
    def screenshots_dir(self) -> Path:
        return self.storage_path / "screenshots"


@lru_cache
def get_settings() -> Settings:
    return Settings()
