from types import SimpleNamespace

from app.agent.chat import ChatBrain, clean_draft, is_yes

SITES = ["amazon", "etsy", "clearlidz", "daraz"]


def test_is_yes():
    for t in ["Yes", "yes, start", "Yes, go ahead!", "ok", "sounds good", "let's do it"]:
        assert is_yes(t), t
    for t in ["yes but in blue", "no", "change the color", "I want a red one", "", "wait"]:
        assert not is_yes(t), t


def test_clean_draft_keeps_old_values_on_junk():
    old = {"query": "iphone 15 case", "quantity": 2, "site": "amazon", "max_price": 20.0}
    out = clean_draft({"query": "", "quantity": 99, "site": "ebay"}, old, SITES, "amazon")
    assert out["query"] == "iphone 15 case"
    assert out["quantity"] == 2
    assert out["site"] == "amazon"
    assert out["max_price"] == 20.0
    out = clean_draft({"max_price": None, "site": "etsy", "notes": " red "}, old, SITES, "amazon")
    assert out["max_price"] is None and out["site"] == "etsy" and out["notes"] == "red"


def test_yes_after_confirm_starts_without_llm():
    brain = ChatBrain(SimpleNamespace(client=None))
    msgs = [
        {"role": "assistant", "text": "Black iPhone 15 case. Shall I start?", "action": "confirm"},
        {"role": "user", "text": "Yes, start"},
    ]
    out = brain.reply(msgs, {"query": "iphone 15 case", "site": "amazon"}, None, SITES, "amazon")
    assert out["action"] == "start"


def test_fallback_without_llm_starts_right_away():
    brain = ChatBrain(SimpleNamespace(client=None))
    out = brain.reply([{"role": "user", "text": "usb c cable"}], {}, None, SITES, "amazon")
    assert out["action"] == "start" and out["draft"]["query"] == "usb c cable"


def _fake_llm(payload: dict):
    import json

    msg = SimpleNamespace(content=json.dumps(payload))
    resp = SimpleNamespace(choices=[SimpleNamespace(message=msg)])
    completions = SimpleNamespace(create=lambda **_: resp)
    return SimpleNamespace(
        client=SimpleNamespace(chat=SimpleNamespace(completions=completions)), model="x"
    )


def test_no_shall_i_start_step():
    # Details complete -> start immediately, even if the model asks for permission.
    llm = _fake_llm(
        {"reply": "Black iPhone 15 case. Shall I start?", "action": "confirm",
         "draft": {"query": "iphone 15 case black"}}
    )  # fmt: skip
    msgs = [{"role": "user", "text": "black, under 20"}]
    out = ChatBrain(llm).reply(msgs, {"query": "iphone 15 case"}, None, SITES, "amazon")
    assert out["action"] == "start"
    assert "?" not in out["reply"]
