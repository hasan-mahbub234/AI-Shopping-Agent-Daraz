import uuid

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.account import get_chrome_account
from app.db import get_session
from app.models import Address
from app.schemas import AddressIn, AddressOut

router = APIRouter(prefix="/addresses", tags=["addresses"])


async def _get(session: AsyncSession, address_id: uuid.UUID) -> Address:
    addr = await session.get(Address, address_id)
    if not addr:
        raise HTTPException(404, "Address not found")
    return addr


async def _clear_default(session: AsyncSession) -> None:
    await session.execute(update(Address).values(is_default=False))


async def _clean(body: AddressIn) -> dict:
    data = body.model_dump()
    # Addresses use the email of the Google account the agent shops as (Account page).
    data["email"] = await get_chrome_account() or data["email"]
    data["country"] = data["country"].upper()
    data["line2"] = (data.get("line2") or "").strip() or None
    return data


@router.get("", response_model=list[AddressOut])
async def list_addresses(session: AsyncSession = Depends(get_session)) -> list[Address]:
    rows = await session.execute(
        select(Address).order_by(Address.is_default.desc(), Address.created_at)
    )
    return list(rows.scalars().all())


@router.post("", response_model=AddressOut, status_code=201)
async def create_address(body: AddressIn, session: AsyncSession = Depends(get_session)) -> Address:
    data = await _clean(body)
    has_any = await session.scalar(select(Address.id).limit(1))
    if data["is_default"] or not has_any:
        await _clear_default(session)
        data["is_default"] = True
    addr = Address(**data)
    session.add(addr)
    await session.commit()
    await session.refresh(addr)
    return addr


@router.put("/{address_id}", response_model=AddressOut)
async def update_address(
    address_id: uuid.UUID, body: AddressIn, session: AsyncSession = Depends(get_session)
) -> Address:
    addr = await _get(session, address_id)
    data = await _clean(body)
    if data["is_default"]:
        await _clear_default(session)
    elif addr.is_default:
        data["is_default"] = True  # keep one default; pick another to change it
    for k, v in data.items():
        setattr(addr, k, v)
    await session.commit()
    await session.refresh(addr)
    return addr


@router.post("/{address_id}/default", response_model=AddressOut)
async def make_default(
    address_id: uuid.UUID, session: AsyncSession = Depends(get_session)
) -> Address:
    addr = await _get(session, address_id)
    await _clear_default(session)
    addr.is_default = True
    await session.commit()
    await session.refresh(addr)
    return addr


@router.delete("/{address_id}", status_code=204)
async def delete_address(address_id: uuid.UUID, session: AsyncSession = Depends(get_session)):
    addr = await _get(session, address_id)
    was_default = addr.is_default
    await session.delete(addr)
    await session.flush()
    if was_default:
        nxt = await session.scalar(select(Address).order_by(Address.created_at).limit(1))
        if nxt:
            nxt.is_default = True
    await session.commit()
    return Response(status_code=204)
