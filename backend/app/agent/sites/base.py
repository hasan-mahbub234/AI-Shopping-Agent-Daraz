from __future__ import annotations

import time
from abc import ABC, abstractmethod
from typing import Any, Protocol

from app.agent.browser import BrowserSession
from app.agent.llm import ShoppingBrain
from app.agent.types import AgentError, Product
from app.models import TaskStatus


class AgentContext(Protocol):
    """What a site adapter may use from the running task (implemented by the runner)."""

    query: str
    notes: str | None
    quantity: int
    max_price: float | None
    brain: ShoppingBrain

    def log(self, message: str, level: str = "info") -> None: ...
    def set_status(self, status: TaskStatus, message: str | None = None) -> None: ...
    def check_cancel(self) -> None: ...
    def snapshot(self, name: str) -> None: ...
    def wait_for_user(self, reason: str, resolved: Any) -> None: ...


class SiteAdapter(ABC):
    key: str
    name: str

    def __init__(self, base_url: str, browser: BrowserSession, ctx: AgentContext):
        self.base_url = base_url.rstrip("/")
        self.b = browser
        self.ctx = ctx

    # ---------------------------------------------------------------- human-in-the-loop
    def blocker(self) -> str | None:
        """Return a reason if a CAPTCHA, login wall, etc. needs the user, else None."""
        return None

    def ensure_clear(self) -> None:
        reason = self.blocker()
        if reason:
            # We never try to solve CAPTCHAs: the user does it in the visible browser window.
            self.ctx.wait_for_user(reason, self._cleared)

    def _cleared(self) -> bool:
        return self.blocker() is None

    def guard_price(self, price: float | None) -> None:
        mp = self.ctx.max_price
        if mp is not None and price is not None and price > mp:
            raise AgentError(f"Price {price:.2f} is above your max price {mp:.2f}; stopped.")

    # ---------------------------------------------------------------- steps
    @abstractmethod
    def search(self, query: str) -> list[Product]: ...

    @abstractmethod
    def add_to_cart(self, product: Product) -> Product:
        """Open the product, choose options/quantity, add to cart. Returns updated product."""

    @abstractmethod
    def go_to_checkout(self) -> None: ...

    def checkout_summary(self) -> dict[str, Any]:
        summary = self.ctx.brain.summarize_checkout(self.b.text(), self.ctx.query)
        summary["page_url"] = self.b.url
        return summary

    @abstractmethod
    def is_order_confirmed(self) -> bool: ...

    # ---------------------------------------------------------------- address & payment
    # Set on stores that deliver to one country only (ISO code): the runner then uses one of
    # your addresses in that country if the selected one is elsewhere.
    address_country: str | None = None

    # True: pick the cheapest matching result that is well rated, not the closest match.
    pick_value: bool = False

    # Stores where the agent can cancel an order it placed (you pick it in the order history).
    supports_cancel: bool = False

    def cancel_order(self, order: dict[str, Any]) -> str:
        """Cancel a placed order: {"order_number", "title", "placed_at"}. Returns page text."""
        raise AgentError(f"Cancelling orders on {self.name} isn't supported.")

    def place_without_approval(self, payment: dict[str, Any]) -> bool:
        """True only where you chose to skip the Approve step (Daraz Cash on Delivery)."""
        return False

    @abstractmethod
    def fill_checkout(self, address: dict[str, Any]) -> dict[str, Any]:
        """Fill the delivery address: {"filled": [...], "not_found": [...]}."""

    @abstractmethod
    def detect_payment(self) -> dict[str, Any]:
        """The payment method the order uses: {"method", "note", "available"}."""

    # ---------------------------------------------------------------- placing the order
    def _wait_confirmed(self, seconds: float) -> bool:
        end = time.time() + seconds
        while time.time() < end:
            if self.is_order_confirmed():
                return True
            time.sleep(1.5)
        return False

    @abstractmethod
    def place_order(self, payment: dict[str, Any] | None = None) -> str:
        """Place the order; returns the confirmation page text."""
