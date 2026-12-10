from collections.abc import AsyncIterator

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

from app.config import get_settings


class Base(DeclarativeBase):
    pass


engine = create_async_engine(get_settings().database_url, pool_pre_ping=True)
SessionLocal = async_sessionmaker(engine, expire_on_commit=False)


async def get_session() -> AsyncIterator[AsyncSession]:
    async with SessionLocal() as session:
        yield session


async def init_db() -> None:
    # MVP: create our own tables if missing. Other tables in the database are left alone.
    from sqlalchemy import func, select, text

    from app import models

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        # Lightweight migrations for columns added after the table was first created.
        for ddl in _ADD_COLUMNS:
            await conn.execute(text(ddl))

    async with SessionLocal() as s:
        if not await s.scalar(select(func.count()).select_from(models.Address)):
            s.add(models.Address(**models.DUMMY_ADDRESS))
            await s.commit()


_ADD_COLUMNS = [
    "ALTER TABLE agent_shopping_tasks ADD COLUMN IF NOT EXISTS input_type VARCHAR(16) "
    "NOT NULL DEFAULT 'text'",
    "ALTER TABLE agent_shopping_tasks ADD COLUMN IF NOT EXISTS transcript TEXT",
    "ALTER TABLE agent_shopping_tasks ADD COLUMN IF NOT EXISTS image_path TEXT",
    "ALTER TABLE agent_shopping_tasks ADD COLUMN IF NOT EXISTS image_description TEXT",
    "ALTER TABLE agent_shopping_tasks ADD COLUMN IF NOT EXISTS shipping_address JSONB",
    "ALTER TABLE agent_shopping_tasks ADD COLUMN IF NOT EXISTS payment JSONB",
    "ALTER TABLE agent_addresses ADD COLUMN IF NOT EXISTS area VARCHAR(100)",
    "ALTER TABLE agent_shopping_tasks ADD COLUMN IF NOT EXISTS kind VARCHAR(16) "
    "NOT NULL DEFAULT 'buy'",
    "ALTER TABLE agent_shopping_tasks ADD COLUMN IF NOT EXISTS order_task_id UUID",
    "ALTER TABLE agent_shopping_tasks ADD COLUMN IF NOT EXISTS order_number VARCHAR(64)",
    "ALTER TABLE agent_shopping_tasks ADD COLUMN IF NOT EXISTS order_cancelled_at "
    "TIMESTAMP WITH TIME ZONE",
]
