from types import SimpleNamespace

from app.agent.chat import ChatBrain, clean_draft, is_yes

SITES = ["daraz"]


def test_is_yes():
    for t in ["Yes", "yes, start", "Yes, go ahead!", "ok", "sounds good", "let's do it"]:
        assert is_yes(t), t
    for t in ["yes but in blue", "no", "change the color", "I want a red one", "", "wait"]:
        assert not is_yes(t), t


def test_clean_draft_keeps_old_values_on_junk():
    old = {"query": "iphone 15 case", "quantity": 2, "site": "daraz", "max_price": 2000.0}
    out = clean_draft({"query": "", "quantity": 99, "site": "amazon"}, old, SITES, "daraz")
    assert out["query"] == "iphone 15 case"
    assert out["quantity"] == 2
    assert out["site"] == "daraz"  # removed stores are ignored
    assert out["max_price"] == 2000.0
    out = clean_draft({"max_price": None, "notes": " red "}, old, SITES, "daraz")
    assert out["max_price"] is None and out["notes"] == "red"


def test_yes_after_confirm_starts_without_llm():
    brain = ChatBrain(SimpleNamespace(client=None))
    msgs = [
        {"role": "assistant", "text": "Black iPhone 15 case. Shall I start?", "action": "confirm"},
        {"role": "user", "text": "Yes, start"},
    ]
    out = brain.reply(msgs, {"query": "iphone 15 case", "site": "daraz"}, None, SITES, "daraz")
    assert out["action"] == "start"


def test_fallback_without_llm_starts_right_away():
    brain = ChatBrain(SimpleNamespace(client=None))
    out = brain.reply([{"role": "user", "text": "usb c cable"}], {}, None, SITES, "daraz")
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
    out = ChatBrain(llm).reply(msgs, {"query": "iphone 15 case"}, None, SITES, "daraz")
    assert out["action"] == "start"
    assert "?" not in out["reply"]
