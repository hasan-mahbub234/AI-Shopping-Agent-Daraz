from types import SimpleNamespace


def test_daraz_is_the_store_and_pays_cash_on_delivery():
    from app.agent.sites import ADAPTERS
    from app.agent.sites.daraz import DarazAdapter

    assert {"daraz": DarazAdapter} == ADAPTERS
    page = SimpleNamespace(js=lambda _js: False)  # an address is saved
    adapter = DarazAdapter("https://www.daraz.com.bd", page, None)  # type: ignore[arg-type]
    adapter._to_payment_page = lambda: None  # type: ignore[method-assign]
    pay = adapter.detect_payment()
    assert pay["method"] == "cod"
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


def test_daraz_cash_on_delivery_skips_approval(monkeypatch):
    from app.agent.sites.daraz import DarazAdapter

    monkeypatch.delenv("DARAZ_COD_WITHOUT_APPROVAL", raising=False)
    daraz = DarazAdapter("https://www.daraz.com.bd", None, None)  # type: ignore[arg-type]
    assert daraz.place_without_approval({"method": "cod"})
    assert not daraz.place_without_approval({"method": None})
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


def test_prices_with_lakh_grouping():
    from app.agent.types import parse_price

    assert parse_price("৳2,03,399") == 203399
    assert parse_price("৳ 21,499") == 21499
    assert parse_price("Rs. 1,299") == 1299
    assert parse_price("৳0") == 0


def test_daraz_cancel_counts_as_done_once_the_form_leaves_after_submit(monkeypatch):
    from app.agent.sites import daraz

    monkeypatch.setattr(daraz.time, "sleep", lambda _s: None)
    form_gone = {"yes": False}
    page = SimpleNamespace(
        text=lambda _n=0: "Order #690295735176723 Package 1",
        js=lambda code: form_gone["yes"] if code == daraz._CANCEL_FORM_GONE_JS else None,
    )
    adapter = daraz.DarazAdapter("https://www.daraz.com.bd", page, None)  # type: ignore[arg-type]
    form_gone["yes"] = True
    assert not adapter._cancel_confirmed()  # SUBMIT not clicked yet: never assumed
    adapter.cancel_submitted = True
    assert adapter._cancel_confirmed()
    form_gone["yes"] = False  # still on the form (e.g. an error after SUBMIT)
    assert not adapter._cancel_confirmed()
    page.text = lambda _n=0: "Your cancellation request has been submitted"
    assert adapter._cancel_confirmed()
