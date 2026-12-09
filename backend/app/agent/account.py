"""The Google account (a profile signed in to your Chrome) the agent shops as.

Chosen on the app's Account page and stored in the database, not in .env.
"""

from __future__ import annotations

from sqlalchemy import update

from app.db import SessionLocal
from app.models import CHROME_ACCOUNT, Address, AppSetting


async def get_chrome_account() -> str | None:
    async with SessionLocal() as s:
        row = await s.get(AppSetting, CHROME_ACCOUNT)
        return (row.value or None) if row else None


async def set_chrome_account(email: str | None) -> None:
    """Save the account; every saved address then uses its email too."""
    async with SessionLocal() as s:
        row = await s.get(AppSetting, CHROME_ACCOUNT)
        if row is None:
            s.add(AppSetting(key=CHROME_ACCOUNT, value=email))
        else:
            row.value = email
        if email:
            await s.execute(update(Address).values(email=email))
        await s.commit()
