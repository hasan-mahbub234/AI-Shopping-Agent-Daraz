"""The Google account the agent shops as, chosen in the app instead of .env."""

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from app.agent.account import get_chrome_account, set_chrome_account
from app.agent.chrome_profiles import signed_in_profiles
from app.agent.types import AgentError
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
    # The agent's own browser is open on Daraz's sign-in page (own-browser mode only).
    signin_open: bool = False
    # Link to watch the agent's own browser (Docker's viewer), when there is one.
    viewer_url: str | None = None


class ChromeAccountIn(BaseModel):
    email: str | None = Field(default=None, max_length=255)


def _profiles() -> list[ChromeProfile]:
    found = signed_in_profiles(Settings().chrome_user_data_dir.expanduser())
    return [ChromeProfile(email=e, name=n) for e, (_, n) in sorted(found.items())]


@router.get("/settings/chrome-account", response_model=ChromeAccountOut)
async def get_account(request: Request) -> ChromeAccountOut:
    live = Settings()
    return ChromeAccountOut(
        email=await get_chrome_account(),
        profiles=_profiles(),
        uses_your_chrome=bool(live.chrome_debug_port),
        signin_open=request.app.state.runner.signin_open,
        viewer_url=None if live.chrome_debug_port else (live.browser_view_url or None),
    )


@router.put("/settings/chrome-account", response_model=ChromeAccountOut)
async def put_account(body: ChromeAccountIn, request: Request) -> ChromeAccountOut:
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
    return await get_account(request)


@router.post("/settings/signin-browser", response_model=ChromeAccountOut)
async def open_signin_browser(request: Request) -> ChromeAccountOut:
    """Open the agent's own browser on Daraz's sign-in page, so you can sign in before an
    order. Only when the agent uses its own browser (no CHROME_DEBUG_PORT)."""
    if Settings().chrome_debug_port:
        raise HTTPException(409, "The agent uses your own Chrome: sign in to Daraz there.")
    try:
        request.app.state.runner.open_signin()
    except AgentError as e:
        raise HTTPException(409, str(e)) from e
    return await get_account(request)


@router.delete("/settings/signin-browser", response_model=ChromeAccountOut)
async def close_signin_browser(request: Request) -> ChromeAccountOut:
    request.app.state.runner.close_signin()
    return await get_account(request)
