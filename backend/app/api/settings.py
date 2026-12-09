"""The Google account the agent shops as, chosen in the app instead of .env."""

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.agent.account import get_chrome_account, set_chrome_account
from app.agent.chrome_profiles import signed_in_profiles
from app.config import Settings

router = APIRouter()


class ChromeProfile(BaseModel):
    email: str
    name: str


class ChromeAccountOut(BaseModel):
    email: str | None
    profiles: list[ChromeProfile]
    # False when no CHROME_DEBUG_PORT is set: the agent then uses its own browser profile.
    uses_your_chrome: bool


class ChromeAccountIn(BaseModel):
    email: str | None = Field(default=None, max_length=255)


def _profiles() -> list[ChromeProfile]:
    found = signed_in_profiles(Settings().chrome_user_data_dir.expanduser())
    return [ChromeProfile(email=e, name=n) for e, (_, n) in sorted(found.items())]


@router.get("/settings/chrome-account", response_model=ChromeAccountOut)
async def get_account() -> ChromeAccountOut:
    return ChromeAccountOut(
        email=await get_chrome_account(),
        profiles=_profiles(),
        uses_your_chrome=bool(Settings().chrome_debug_port),
    )


@router.put("/settings/chrome-account", response_model=ChromeAccountOut)
async def put_account(body: ChromeAccountIn) -> ChromeAccountOut:
    """Pick one of the Google accounts signed in to your Chrome, or none. Applies from the next
    task on."""
    email = (body.email or "").strip().lower() or None
    if email and email not in {p.email for p in _profiles()}:
        raise HTTPException(
            422,
            f"No Chrome profile is signed in as {email}. Sign in to that Google account in "
            "Chrome first.",
        )
    await set_chrome_account(email)
    return await get_account()
