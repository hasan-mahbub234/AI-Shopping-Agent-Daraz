"""The shopping assistant's side of the chat: asks follow-up questions, then hands over a task."""

from __future__ import annotations

import json
import logging
import re
from typing import Any

from app.agent.llm import MediaBrain

log = logging.getLogger(__name__)

ACTIONS = ("ask", "confirm", "start")
MAX_HISTORY = 30

_SYSTEM = """You are a friendly shopping assistant inside an app that buys products online for
the user. A browser agent will search the store, pick the product, fill the cart and checkout,
and then the user approves the final purchase in the app.

Your job in this chat: work out exactly what to buy, then hand it to the agent.

- Ask short follow-up questions, exactly ONE question per reply, only about details that
  matter for this kind of product and are still unknown: e.g. color, size, model or device
  it must fit, material, pack size, quantity, budget (max price per item), store.
  Most products need 1 to 3 questions. If the user says "any", "doesn't matter" or
  "you choose", accept it and move on.
- Stores you can use: {sites}. Current store: {site}. If the user names a store (spoken names
  may be misspelled, e.g. "Clear Lids" = clearlidz), switch draft.site to it right away without
  asking. Otherwise keep the current store.
- Never ask about payment or shipping address: the app uses the user's saved address, and pays
  with Google Pay or Stripe after the user approves (on Daraz: the Daraz account's address and
  Cash on Delivery, and the order is placed right away without an approval step).
- Daraz prices are in Bangladeshi Taka. For daraz, max_price is in Taka: if the user gives a
  budget in another currency, ask for it in Taka.
- If the user attached a photo, its description is given in the message. The agent will compare
  the photo with search results, so ask only what the photo can't tell (size, quantity,
  "same color or different?").
- As soon as you know enough, start right away with action "start": say in one sentence what
  you're searching for, e.g. "Searching Amazon for a black iPhone 15 case under $20 now."
  Do NOT ask "Shall I start?": the user approves the final purchase before anything is bought.
- Your replies may be read aloud: 1-2 short sentences, plain words, no markdown, no lists,
  no emoji. Reply in the language the user writes in.
- If the product clearly doesn't fit the current store (e.g. a laptop on a store that sells
  only car parts), suggest a better store from the list.
- If the user asks something unrelated, answer briefly and steer back to shopping.

Keep a draft of the request and update it every turn (the user may change their mind). Fill
draft.query as soon as you know the product type, even before asking questions:
  query: English search words for the store, everything that narrows the search: brand,
         model, the device it must fit, product type, key feature
         (e.g. "iPhone 15 case black", not just "phone case")
  notes: details for choosing options (color, size, model, material...) or null; keep
         color/size here even if they are also in the query
  quantity: integer, default 1
  max_price: number per item or null
  site: one of {sites}

Reply ONLY as JSON:
{{"reply": str, "action": "ask"|"confirm"|"start",
  "quick_replies": [2-4 very short answers the user might tap, e.g. "Black", "White",
                    "Doesn't matter"; for confirm use ["Yes, start", "Change something"]],
  "draft": {{"query": str, "notes": str|null, "quantity": int, "max_price": number|null,
            "site": str}}}}

Current draft: {draft}
{task}"""

GREETING = (
    "Hi! What would you like to buy? Type it, say it, or send me a photo of the product, "
    "and I'll ask a couple of questions to get it right."
)

_YES_WORDS = {
    "yes",
    "yeah",
    "yep",
    "yup",
    "sure",
    "ok",
    "okay",
    "go",
    "ahead",
    "start",
    "do",
    "it",
    "buy",
    "sounds",
    "good",
    "confirm",
    "please",
    "y",
    "great",
    "perfect",
    "now",
    "that's",
    "thats",
    "right",
    "correct",
    "fine",
    "let's",
    "lets",
    "order",
}
_NO_WORDS = {"no", "not", "but", "change", "wait", "instead", "don't", "dont", "stop"}


def is_yes(text: str) -> bool:
    """A short, plain "yes" to "Shall I start?" (not "yes, but in blue")."""
    words = re.findall(r"[a-z']+", text.lower())
    if not words or len(words) > 6 or _NO_WORDS & set(words):
        return False
    return (
        words[0]
        in {
            "yes",
            "yeah",
            "yep",
            "yup",
            "sure",
            "ok",
            "okay",
            "go",
            "start",
            "do",
            "buy",
            "sounds",
            "confirm",
            "please",
            "y",
            "great",
            "perfect",
            "lets",
            "let's",
            "order",
        }
        and set(words) <= _YES_WORDS
    )


def _last(messages: list[dict], role: str) -> dict:
    return next((m for m in reversed(messages) if m.get("role") == role), {})


def clean_draft(raw: Any, old: dict, sites: list[str], default_site: str) -> dict:
    """Validate the LLM's draft; keep old values when the new ones are junk."""
    raw = raw if isinstance(raw, dict) else {}
    out = dict(old)
    q = raw.get("query")
    if isinstance(q, str) and q.strip():
        out["query"] = q.strip()[:500]
    if "notes" in raw:
        n = raw.get("notes")
        out["notes"] = n.strip()[:1000] if isinstance(n, str) and n.strip() else None
    qty = raw.get("quantity")
    if isinstance(qty, int | float) and 1 <= int(qty) <= 20:
        out["quantity"] = int(qty)
    if "max_price" in raw:
        mp = raw.get("max_price")
        out["max_price"] = float(mp) if isinstance(mp, int | float) and mp > 0 else None
    site = raw.get("site")
    out["site"] = site if site in sites else out.get("site") or default_site
    out.setdefault("quantity", 1)
    out.setdefault("notes", None)
    out.setdefault("max_price", None)
    return out


def _history(messages: list[dict], image_description: str | None) -> list[dict[str, str]]:
    turns: list[dict[str, str]] = []
    for m in messages[-MAX_HISTORY:]:
        text = m.get("text") or ""
        if m.get("role") == "user" and m.get("image"):
            text = f"[Attached a photo: {m.get('image_description') or image_description}] {text}"
        turns.append({"role": m.get("role", "user"), "content": text.strip() or "(empty)"})
    return turns


class ChatBrain:
    def __init__(self, brain: MediaBrain):
        self.brain = brain

    def reply(
        self,
        messages: list[dict],
        draft: dict,
        image_description: str | None,
        sites: list[str],
        site: str,
        task_status: str | None = None,
    ) -> dict[str, Any]:
        """-> {reply, action, quick_replies, draft}. Never raises.

        task_status: progress of the task this chat already started, if one is running.
        """
        # "Yes" right after "Shall I start?" starts for sure, without another LLM round.
        user_text = _last(messages, "user").get("text") or ""
        if (
            draft.get("query")
            and _last(messages, "assistant").get("action") == "confirm"
            and is_yes(user_text)
        ):
            return {
                "reply": "Great, I'm on it. I'll find it, fill the cart and checkout, "
                "then ask you to approve the purchase.",
                "action": "start",
                "quick_replies": [],
                "draft": draft,
            }
        client = self.brain.client
        if client is None:
            return self._fallback(messages, draft, site)
        system = _SYSTEM.format(
            sites=", ".join(sites),
            site=site,
            draft=json.dumps(draft or {"site": site}),
            task=(
                "The agent is ALREADY working on this order: "
                + task_status
                + "\nIf the user asks what's happening, explain it from this status in plain "
                "words (e.g. it's waiting for another task to finish, or needs them in the "
                'browser). Never use action "start" for this same order again.'
                if task_status
                else ""
            ),
        )
        try:
            resp = client.chat.completions.create(
                model=self.brain.model,
                temperature=0.3,
                response_format={"type": "json_object"},
                messages=[
                    {"role": "system", "content": system},
                    *_history(messages, image_description),
                ],
            )
            data = json.loads(resp.choices[0].message.content or "{}")
        except Exception:
            log.exception("chat LLM call failed")
            return {
                "reply": "Sorry, I couldn't think that through. Could you say it again?",
                "action": "ask",
                "quick_replies": [],
                "draft": draft,
            }
        new_draft = clean_draft(data.get("draft"), draft, sites, site)
        action = data.get("action") if data.get("action") in ACTIONS else "ask"
        if action in ("confirm", "start") and not new_draft.get("query"):
            action = "ask"
        quick = [str(q)[:40] for q in (data.get("quick_replies") or []) if q][:4]
        reply = str(data.get("reply") or "").strip() or "What would you like to buy?"
        if action == "confirm":
            # No "Shall I start?" step: details are complete, so go. (The final purchase still
            # needs the user's approval; duplicates are blocked by the API.)
            action = "start"
            if reply.endswith("?"):
                reply = f"Searching for {new_draft['query']} now."
        if action == "start":
            quick = []
        return {"reply": reply, "action": action, "quick_replies": quick, "draft": new_draft}

    @staticmethod
    def _fallback(messages: list[dict], draft: dict, site: str) -> dict[str, Any]:
        """No API key: take the message as the product and start."""
        text = (_last(messages, "user").get("text") or "").strip()
        if not text:
            return {
                "reply": "I need an OpenAI API key to understand photos and voice. "
                "Please type what you want to buy.",
                "action": "ask",
                "quick_replies": [],
                "draft": draft,
            }
        new = {**draft, "query": text[:500], "site": draft.get("site") or site}
        new.setdefault("quantity", 1)
        return {
            "reply": f'Searching {new["site"]} for "{text}" now.',
            "action": "start",
            "quick_replies": [],
            "draft": new,
        }
