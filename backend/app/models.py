import enum
import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import DateTime, Enum, ForeignKey, Integer, Numeric, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


class TaskStatus(enum.StrEnum):
    queued = "queued"
    searching = "searching"
    selecting = "selecting"
    adding_to_cart = "adding_to_cart"
    checkout = "checkout"
    filling_details = "filling_details"
    awaiting_approval = "awaiting_approval"
    placing_order = "placing_order"
    cancelling_order = "cancelling_order"  # cancelling a placed order on the store
    needs_user = "needs_user"  # CAPTCHA, login or payment details: finish it in the browser window
    completed = "completed"
    rejected = "rejected"
    cancelled = "cancelled"
    failed = "failed"


TERMINAL_STATUSES = {
    TaskStatus.completed,
    TaskStatus.rejected,
    TaskStatus.cancelled,
    TaskStatus.failed,
}


class ShoppingTask(Base):
    # Prefixed names so we never collide with other tables in the same database.
    __tablename__ = "agent_shopping_tasks"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    # "buy" places an order; "cancel" cancels the order of task order_task_id on the store.
    kind: Mapped[str] = mapped_column(String(16), default="buy", server_default="buy")
    order_task_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    query: Mapped[str] = mapped_column(Text)
    site: Mapped[str] = mapped_column(String(32), index=True)
    quantity: Mapped[int] = mapped_column(Integer, default=1)
    max_price: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    # How the request was given: text, voice or image
    input_type: Mapped[str] = mapped_column(String(16), default="text", server_default="text")
    transcript: Mapped[str | None] = mapped_column(Text, nullable=True)
    image_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    image_description: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Snapshot of the address used for this order (so later edits don't change history)
    shipping_address: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    # {"method": "cod" | None, "available": [...], "note": str}
    payment: Mapped[dict | None] = mapped_column(JSONB, nullable=True)

    status: Mapped[TaskStatus] = mapped_column(
        Enum(TaskStatus, name="agent_task_status", native_enum=False, length=32),
        default=TaskStatus.queued,
        index=True,
    )
    status_message: Mapped[str | None] = mapped_column(Text, nullable=True)

    candidates: Mapped[list | None] = mapped_column(JSONB, nullable=True)
    selected_product: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    checkout_summary: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    order_confirmation: Mapped[str | None] = mapped_column(Text, nullable=True)
    # The store's order number, when its confirmation page shows one (used to cancel).
    order_number: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # Set on a placed order once the agent cancelled it on the store.
    order_cancelled_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    screenshot_path: Mapped[str | None] = mapped_column(Text, nullable=True)

    approval_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    events: Mapped[list["TaskEvent"]] = relationship(
        back_populates="task",
        order_by="TaskEvent.id",
        cascade="all, delete-orphan",
        lazy="selectin",
    )


class TaskEvent(Base):
    __tablename__ = "agent_shopping_task_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    task_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("agent_shopping_tasks.id", ondelete="CASCADE"), index=True
    )
    level: Mapped[str] = mapped_column(String(16), default="info")
    message: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    task: Mapped[ShoppingTask] = relationship(back_populates="events")


class Address(Base):
    __tablename__ = "agent_addresses"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    label: Mapped[str] = mapped_column(String(64), default="Home")
    first_name: Mapped[str] = mapped_column(String(100))
    last_name: Mapped[str] = mapped_column(String(100))
    email: Mapped[str] = mapped_column(String(255))
    phone: Mapped[str] = mapped_column(String(40))
    line1: Mapped[str] = mapped_column(String(255))
    line2: Mapped[str | None] = mapped_column(String(255), nullable=True)
    city: Mapped[str] = mapped_column(String(100))
    state: Mapped[str] = mapped_column(String(100))  # code ("CA") or name
    postal_code: Mapped[str] = mapped_column(String(20), default="")
    country: Mapped[str] = mapped_column(String(2), default="US")  # ISO 3166-1 alpha-2
    # Neighbourhood, for stores that ask for it (Daraz: Region = state, City = city, Area = area)
    area: Mapped[str | None] = mapped_column(String(100), nullable=True)
    is_default: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    def snapshot(self) -> dict:
        return {
            "id": str(self.id),
            "label": self.label,
            "first_name": self.first_name,
            "last_name": self.last_name,
            "email": self.email,
            "phone": self.phone,
            "line1": self.line1,
            "line2": self.line2,
            "city": self.city,
            "state": self.state,
            "postal_code": self.postal_code,
            "country": self.country,
            "area": self.area,
        }


class ChatSession(Base):
    """A conversation with the shopping assistant that ends in a ShoppingTask."""

    __tablename__ = "agent_chat_sessions"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    # [{"role": "user"|"assistant", "text", "via": "text"|"voice", "image": bool,
    #   "quick_replies": [...], "action": "ask"|"confirm"|"start", "task_id", "at"}]
    messages: Mapped[list] = mapped_column(JSONB, default=list)
    # What the assistant has worked out so far: {query, notes, quantity, max_price, site}
    draft: Mapped[dict] = mapped_column(JSONB, default=dict)
    site: Mapped[str] = mapped_column(String(32), default="daraz")
    address_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    image_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    image_description: Mapped[str | None] = mapped_column(Text, nullable=True)
    task_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


# Clearly fake test address (555 phone numbers are reserved for fiction).
DUMMY_ADDRESS = {
    "label": "Dummy (testing)",
    "first_name": "Alex",
    "last_name": "Morgan",
    "email": "alex.morgan@example.com",
    "phone": "4155550134",
    "line1": "123 Market Street",
    "line2": "Apt 4B",
    "city": "San Francisco",
    "state": "CA",
    "postal_code": "94103",
    "country": "US",
    "is_default": True,
}


class AppSetting(Base):
    """Settings you change in the app (not in .env), e.g. the Chrome account to shop as."""

    __tablename__ = "agent_settings"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[str | None] = mapped_column(Text, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


CHROME_ACCOUNT = "chrome_account_email"
