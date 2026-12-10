from types import SimpleNamespace

from app.agent.llm import ShoppingBrain
from app.agent.types import Product, parse_price


def brain() -> ShoppingBrain:
    # No API key -> heuristic mode, deterministic.
    return ShoppingBrain(
        SimpleNamespace(
            llm_model="x",
            vision_model="x",
            whisper_model="x",
            tts_model="x",
            tts_voice="x",
            openai_api_key="",
            openai_base_url="http://unused",
        )
    )


def test_parse_price():
    assert parse_price("$1,299.99") == 1299.99
    assert parse_price("US$ 24.50") == 24.5
    assert parse_price("128.95") == 128.95
    assert parse_price(None) is None
    assert parse_price("free") is None


def test_heuristic_picks_best_match_under_budget():
    items = [
        Product(id="1", title="Sponsored phone case", url="u", price=9, sponsored=True),
        Product(id="2", title="Jeep Wrangler JL sunshade mesh", url="u", price=200),
        Product(id="3", title="Sunshade for Jeep Wrangler JL", url="u", price=120),
    ]
    idx, _ = brain().choose_product("jeep wrangler sunshade", None, 150, items)
    assert idx == 2


def test_heuristic_rejects_when_nothing_matches():
    items = [Product(id="1", title="Garden hose 50ft", url="u", price=20)]
    idx, reason = brain().choose_product("jeep sunshade", None, None, items)
    assert idx is None and reason


def test_heuristic_skips_unavailable():
    items = [
        Product(id="1", title="Blue cotton t-shirt", url="u", available=False),
        Product(id="2", title="Blue cotton t-shirt large", url="u"),
    ]
    idx, _ = brain().choose_product("blue cotton t-shirt", None, None, items)
    assert idx == 1


def test_choose_options_uses_notes():
    picked = brain().choose_options(
        "jeep sunshade", "for JL", {"Model": ["CS-210 Sunshade for JK", "CS-310 for JL & JT"]}
    )
    assert picked == {"Model": "CS-310 for JL & JT"}


def _item(i: str, title: str, price: float, stars: float | None, reviews: int) -> Product:
    return Product(
        id=i, title=title, url="u", price=price, extra={"stars": stars, "reviews": reviews}
    )


def test_value_choice_skips_accessories_and_bad_ratings():
    items = [
        _item("1", "Nebulizer machine compressor", 900, 4.6, 120),
        _item("2", "Nebulizer mask kit", 80, 4.9, 300),  # accessory: not a match
        _item("3", "Portable nebulizer machine", 450, 2.5, 40),  # rated badly
        _item("4", "Mini nebulizer machine", 600, 4.5, 60),
        _item("5", "Nebulizer machine hospital grade", 1500, 4.9, 500),  # over budget
    ]
    matching = brain().matching_products("nebulizer machine", None, items)
    assert 1 not in matching  # the mask kit only shares one word
    idx, reason = ShoppingBrain.choose_value(items, matching, 1000)
    assert idx == 3
    assert "rated below 3.5" in reason


def test_value_choice_with_no_ratings_takes_the_cheapest():
    # JBL Flip 7 on Daraz: nobody rated any listing yet.
    items = [
        _item("1", "JBL Flip 7 Portable Bluetooth Speaker", 15500, None, 0),
        _item("2", "JBL Flip 7 Portable Bluetooth Speaker Global version", 13731, None, 0),
        _item("3", "JBL Flip 7 Black", 14990, None, 0),
    ]
    idx, reason = ShoppingBrain.choose_value(items, [0, 1, 2], None)
    assert idx == 1
    assert "None of the matching listings has ratings" in reason


def test_value_choice_trusts_many_ratings_over_a_few_high_ones():
    items = [
        _item("1", "JBL Flip 7", 14000, 4.2, 500),  # many buyers, decent
        _item("2", "JBL Flip 7", 14000, 4.7, 10),  # few buyers, high
    ]
    idx, _ = ShoppingBrain.choose_value(items, [0, 1], None)
    assert idx == 0


def test_value_choice_pays_a_little_more_for_a_much_more_trusted_listing():
    items = [
        _item("1", "Hoco EQ34 Plus Rima earbuds", 719, None, 0),
        _item("2", "Hoco EQ34 Plus Rima TWS earbuds", 751, 4.8, 56),
        _item("3", "Hoco EQ34 Plus Rima true wireless earbuds", 799, 4.8, 931),
        _item("4", "Hoco EQ34 Plus Rima earbuds original", 1150, 4.8, 2500),  # 60% more
    ]
    idx, reason = ShoppingBrain.choose_value(items, [0, 1, 2, 3], None)
    assert idx == 2
    assert "Best value" in reason


def test_value_choice_skips_suspiciously_cheap_listings():
    items = [
        _item("1", "JBL Flip 7", 3500, None, 0),  # a quarter of the usual price
        _item("2", "JBL Flip 7", 14000, 4.6, 40),
        _item("3", "JBL Flip 7", 14500, 4.5, 30),
    ]
    idx, reason = ShoppingBrain.choose_value(items, [0, 1, 2], None)
    assert idx == 1
    assert "suspiciously cheap" in reason


def test_parse_sold():
    from app.agent.types import parse_sold

    assert parse_sold("1.2K sold") == 1200
    assert parse_sold("500 sold") == 500
    assert parse_sold("10K+ Sold") == 10000
    assert parse_sold(37) == 37
    assert parse_sold(None) is None
    assert parse_sold("") is None


def test_value_choice_counts_sold_when_shown():
    def sold_item(i: str, price: float, stars: float, reviews: int, sold: int | None) -> Product:
        p = _item(i, "Hoco EQ34 Plus Rima earbuds", price, stars, reviews)
        p.extra["sold"] = sold
        return p

    items = [
        sold_item("1", 751, 4.8, 56, 120),
        sold_item("2", 790, 4.7, 60, 3000),  # similar ratings, far more sold, 5% more
        sold_item("3", 1000, 4.9, 80, 9000),  # sold a lot but 33% more
    ]
    idx, reason = ShoppingBrain.choose_value(items, [0, 1, 2], None)
    assert idx == 1
    assert "3000 sold" in reason

    # Unknown sold counts: ratings alone decide, so the cheapest stays.
    for p in items:
        p.extra["sold"] = None
    idx, _ = ShoppingBrain.choose_value(items, [0, 1, 2], None)
    assert idx == 0


def test_parse_order_number():
    from app.agent.types import parse_order_number

    assert parse_order_number("Thank you! Your order number is 612345678901") == "612345678901"
    assert parse_order_number("Order #612345678901 placed") == "612345678901"
    assert parse_order_number("confirm your order number, sender information") is None


def test_page_script_runs_again_when_the_page_reloads_mid_script(monkeypatch):
    import asyncio
    from types import SimpleNamespace

    import pytest

    from app.agent import browser as browser_mod
    from app.agent.types import AgentError

    monkeypatch.setattr(browser_mod.time, "sleep", lambda _s: None)
    reloads = {"left": 1}

    async def evaluate(_expr, await_promise=True):
        if reloads["left"]:
            reloads["left"] -= 1
            # What SeleniumBase raises when Chrome drops the script on navigation.
            raise TypeError("cannot unpack non-iterable NoneType object")
        return '{"ok": true}'

    loop = asyncio.new_event_loop()
    b = object.__new__(browser_mod.BrowserSession)
    b.sb = SimpleNamespace(loop=loop, page=SimpleNamespace(evaluate=evaluate))
    b.lost = False
    try:
        assert b.js("return {ok: true}") == {"ok": True}  # one reload: tried again
        reloads["left"] = 5
        with pytest.raises(AgentError, match="kept reloading"):
            b.js("return 1")
    finally:
        loop.close()
