import uuid
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

from app.models import TaskStatus


class TaskCreate(BaseModel):
    query: str = Field(min_length=2, max_length=500, description="What to buy, in plain words")
    site: str = Field(default="daraz", description="Store key: daraz")
    quantity: int = Field(default=1, ge=1, le=20)
    max_price: Decimal | None = Field(default=None, gt=0, description="Max price per item")
    notes: str | None = Field(default=None, max_length=1000, description="Size, color, etc.")
    address_id: uuid.UUID | None = Field(default=None, description="Defaults to your default")


class TaskEventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    level: str
    message: str
    created_at: datetime


class TaskOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    kind: str = "buy"
    order_task_id: uuid.UUID | None = None
    query: str
    site: str
    quantity: int
    max_price: Decimal | None
    notes: str | None
    input_type: str
    transcript: str | None
    image_description: str | None
    has_image: bool = False
    shipping_address: dict | None
    payment: dict | None
    status: TaskStatus
    status_message: str | None
    candidates: list | None
    selected_product: dict | None
    checkout_summary: dict | None
    order_confirmation: str | None
    order_number: str | None = None
    order_cancelled_at: datetime | None = None
    can_cancel_order: bool = False
    has_screenshot: bool = False
    approval_expires_at: datetime | None
    created_at: datetime
    updated_at: datetime


class TaskDetail(TaskOut):
    events: list[TaskEventOut] = []


class SiteOut(BaseModel):
    key: str
    name: str
    base_url: str


class AddressIn(BaseModel):
    label: str = Field(default="Home", max_length=64)
    first_name: str = Field(min_length=1, max_length=100)
    last_name: str = Field(min_length=1, max_length=100)
    email: str = Field(min_length=3, max_length=255, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    phone: str = Field(min_length=5, max_length=40)
    line1: str = Field(min_length=1, max_length=255)
    line2: str | None = Field(default=None, max_length=255)
    city: str = Field(min_length=1, max_length=100)
    state: str = Field(min_length=1, max_length=100)
    postal_code: str = Field(default="", max_length=20)
    country: str = Field(default="US", min_length=2, max_length=2)
    area: str | None = Field(default=None, max_length=100)
    is_default: bool = False


class AddressOut(AddressIn):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    created_at: datetime
