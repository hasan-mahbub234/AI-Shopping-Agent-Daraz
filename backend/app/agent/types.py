from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class Product:
    id: str
    title: str
    url: str
    price: float | None = None
    price_text: str | None = None
    rating: str | None = None
    image: str | None = None
    available: bool = True
    sponsored: bool = False
    extra: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class BrowserLost(Exception):
    """The Chrome window closed or crashed during a task."""


class AgentError(Exception):
    """A step failed in a way the agent cannot recover from."""


class TaskCancelled(Exception):
    pass


class ApprovalRejected(Exception):
    pass


# Lakh grouping first ("৳2,03,399", as Daraz writes it), then thousands grouping.
_PRICE_RE = re.compile(
    r"(\d{1,3}(?:,\d{2})*,\d{3}(?:\.\d{1,2})?|\d{1,3}(?:[,\s]\d{3})*(?:\.\d{1,2})?|\d+(?:\.\d{1,2})?)"
)


def parse_price(text: str | None) -> float | None:
    if not text:
        return None
    m = _PRICE_RE.search(text.replace(" ", " "))
    if not m:
        return None
    try:
        return float(m.group(1).replace(",", "").replace(" ", ""))
    except ValueError:
        return None


_SOLD = re.compile(r"(\d+(?:[.,]\d+)?)\s*([kKmM])?")


def parse_sold(text: Any) -> int | None:
    """'1.2K sold' -> 1200, '500 sold' -> 500, 37 -> 37; None when unknown."""
    if text is None or text == "":
        return None
    if isinstance(text, (int, float)):
        return int(text)
    m = _SOLD.search(str(text))
    if not m:
        return None
    n = float(m.group(1).replace(",", ""))
    mult = {"k": 1_000, "m": 1_000_000}.get((m.group(2) or "").lower(), 1)
    return int(n * mult)


_ORDER_NO = re.compile(r"order\s*(?:number|no\.?|id|#)\s*(?:is)?\s*[:#]?\s*(\d{6,})", re.IGNORECASE)


def parse_order_number(text: str | None) -> str | None:
    """'Your order number is 6123456789' -> '6123456789'."""
    m = _ORDER_NO.search(text or "")
    return m.group(1) if m else None
