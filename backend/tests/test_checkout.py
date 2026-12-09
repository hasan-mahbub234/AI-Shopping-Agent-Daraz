from types import SimpleNamespace

import pytest

from app.agent import checkout
from app.agent.checkout import _address_value
from app.agent.sites.amazon import AmazonAdapter
from app.agent.sites.shopify import ClearlidzAdapter
from app.models import DUMMY_ADDRESS


def test_address_values():
    assert _address_value(DUMMY_ADDRESS, "full_name") == "Alex Morgan"
    assert _address_value(DUMMY_ADDRESS, "country") == "United States"
    assert _address_value(DUMMY_ADDRESS, "postal_code") == "94103"
    assert _address_value({"country": "zz"}, "country") == "ZZ"


@pytest.mark.parametrize(
    ("found", "adapter", "method"),
    [
        (
            {"google_pay": {"kind": "iframe"}, "stripe": {"kind": "iframe"}},
            ClearlidzAdapter,
            "google_pay",
        ),
        ({"google_pay": None, "stripe": {"kind": "button"}}, ClearlidzAdapter, "stripe"),
        ({"google_pay": None, "stripe": None, "options": ["PayPal"]}, ClearlidzAdapter, None),
        ({"google_pay": None, "stripe": None}, AmazonAdapter, "account"),
    ],
)
def test_payment_priority(monkeypatch, found, adapter, method):
    monkeypatch.setattr("app.agent.sites.base.detect_payment", lambda b: found)
    a = adapter("https://example.com", browser=SimpleNamespace(), ctx=SimpleNamespace())
    result = a.detect_payment()
    assert result["method"] == method
    if method is None:
        assert "PayPal" in result["note"]


def test_no_card_fields_are_ever_targeted():
    # The scanner only knows address keys: nothing for card number / CVC / expiry.
    assert "card" not in checkout._SCAN_JS.lower()


def test_daraz_is_registered_and_never_claims_a_wallet():
    from app.agent.sites import ADAPTERS
    from app.agent.sites.daraz import DarazAdapter

    assert ADAPTERS["daraz"] is DarazAdapter
    page = SimpleNamespace(js=lambda _js: False)  # an address is saved
    adapter = DarazAdapter("https://www.daraz.com.bd", page, None)  # type: ignore[arg-type]
    adapter._to_payment_page = lambda: None  # type: ignore[method-assign]
    pay = adapter.detect_payment()
    assert pay["method"] == "cod"
    assert not pay["google_pay"] and not pay["stripe"]
    assert "Cash on Delivery" in pay["note"]


def test_daraz_matches_region_city_area_names():
    from app.agent.sites.daraz import DarazAdapter

    regions = ["Barishal", "Chattogram", "Dhaka", "Khulna", "Rajshahi", "Rangpur", "Sylhet"]
    assert DarazAdapter.best_option("Chattogram", regions) == 1
    assert DarazAdapter.best_option("chattogram ", regions) == 1
    cities = ["Chattogram - Chandgaon", "Chattogram Sadar", "Hathazari", "Patiya"]
    assert DarazAdapter.best_option("Chattogram Sadar", cities) == 1
    areas = ["Agrabad", "Chawkbazar", "GEC", "GEC Circle", "Halishahar"]
    assert DarazAdapter.best_option("GEC", areas) == 2
    assert DarazAdapter.best_option("Mars", areas) is None


def test_only_daraz_cash_on_delivery_skips_approval(monkeypatch):
    from app.agent.sites.daraz import DarazAdapter

    monkeypatch.delenv("DARAZ_COD_WITHOUT_APPROVAL", raising=False)
    daraz = DarazAdapter("https://www.daraz.com.bd", None, None)  # type: ignore[arg-type]
    assert daraz.place_without_approval({"method": "cod"})
    assert not daraz.place_without_approval({"method": None})
    other = ClearlidzAdapter("https://www.clearlidz.com", None, None)  # type: ignore[arg-type]
    assert not other.place_without_approval({"method": "google_pay"})
    monkeypatch.setenv("DARAZ_COD_WITHOUT_APPROVAL", "false")
    assert not daraz.place_without_approval({"method": "cod"})


def test_daraz_payment_page_is_not_an_order_confirmation():
    """Daraz's COD notes say "confirm your order number": that must not count as placed."""
    from app.agent.sites.daraz import DarazAdapter

    payment_text = (
        "Select Payment Method\nCash on Delivery\n- Before you make payment to the courier, "
        "confirm your order number, sender information and tracking number on the parcel\n"
        "Confirm Order"
    )
    page = SimpleNamespace(
        url="https://checkout.daraz.com.bd/payment-cashier?checkoutOrderId=1",
        text=lambda _n=0: payment_text,
        js=lambda _js: True,  # the Confirm Order button is visible
    )
    assert not DarazAdapter("https://www.daraz.com.bd", page, None).is_order_confirmed()

    done = SimpleNamespace(
        url="https://checkout.daraz.com.bd/cashier/result",
        text=lambda _n=0: "Thank you for your purchase! Your order number is 123456789",
        js=lambda _js: False,
    )
    assert DarazAdapter("https://www.daraz.com.bd", done, None).is_order_confirmed()
