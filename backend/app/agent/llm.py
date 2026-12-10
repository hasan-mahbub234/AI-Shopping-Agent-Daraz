"""LLM decisions the agent makes. Falls back to simple heuristics when no API key is set."""

from __future__ import annotations

import base64
import json
import logging
import math
import mimetypes
import re
import statistics
from pathlib import Path
from typing import Any

from openai import OpenAI

from app.agent.types import Product
from app.config import Settings

log = logging.getLogger(__name__)

_WORD = re.compile(r"[a-z0-9]+")


_STOP = {"the", "and", "for", "with", "of", "to", "in", "on", "a", "an", "by", "or", "buy"}


def _tokens(text: str) -> set[str]:
    return {t for t in _WORD.findall(text.lower()) if len(t) > 1 and t not in _STOP}


class ShoppingBrain:
    def __init__(self, settings: Settings):
        self.model = settings.llm_model
        self.vision_model = settings.vision_model
        self.whisper_model = settings.whisper_model
        self.tts_model = settings.tts_model
        self.tts_voice = settings.tts_voice
        self.client: OpenAI | None = None
        if settings.openai_api_key:
            self.client = OpenAI(
                api_key=settings.openai_api_key, base_url=settings.openai_base_url, timeout=60
            )

    @property
    def enabled(self) -> bool:
        return self.client is not None

    def _json(self, system: str, user: str) -> dict[str, Any] | None:
        if not self.client:
            return None
        try:
            resp = self.client.chat.completions.create(
                model=self.model,
                temperature=0,
                response_format={"type": "json_object"},
                messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
            )
            return json.loads(resp.choices[0].message.content or "{}")
        except Exception:  # LLM trouble must not kill the task: fall back to heuristics
            log.exception("LLM call failed; using heuristic fallback")
            return None

    # ------------------------------------------------------------------ product choice
    def choose_product(
        self, query: str, notes: str | None, max_price: float | None, candidates: list[Product]
    ) -> tuple[int | None, str]:
        """Return (index into candidates or None if nothing fits, reason)."""
        if not candidates:
            return None, "No search results."
        listing = [
            {
                "index": i,
                "title": p.title[:200],
                "price": p.price,
                "rating": p.rating,
                "available": p.available,
                "sponsored": p.sponsored,
            }
            for i, p in enumerate(candidates)
        ]
        data = self._json(
            "You are a careful shopping assistant. Pick the single search result that best "
            "matches what the user wants to buy. Prefer exact matches, available items, good "
            "ratings and non-sponsored results. Never pick an item above the max price. If "
            'nothing reasonably matches, return index null. Reply as JSON: {"index": int|null, '
            '"reason": str}.',
            json.dumps({"want": query, "notes": notes, "max_price": max_price, "results": listing}),
        )
        if data is not None:
            idx = data.get("index")
            reason = str(data.get("reason") or "")
            if idx is None:
                return None, reason or "No result matches the request."
            if isinstance(idx, int) and 0 <= idx < len(candidates):
                p = candidates[idx]
                if max_price is None or p.price is None or p.price <= max_price:
                    return idx, reason
        return self._heuristic_choice(query, notes, max_price, candidates)

    @staticmethod
    def _heuristic_choice(
        query: str, notes: str | None, max_price: float | None, candidates: list[Product]
    ) -> tuple[int | None, str]:
        want = _tokens(f"{query} {notes or ''}")
        best, best_score = None, 0.0
        for i, p in enumerate(candidates):
            if not p.available or (max_price is not None and p.price and p.price > max_price):
                continue
            overlap = len(want & _tokens(p.title)) / max(len(want), 1)
            score = overlap - (0.15 if p.sponsored else 0) - i * 0.01
            if score > best_score:
                best, best_score = i, score
        if best is None or best_score < 0.3:
            return None, "No result matched the request closely enough (heuristic)."
        return best, f"Best keyword match ({best_score:.0%} of words) (heuristic)."

    # ------------------------------------------------------------------ best value choice
    def matching_products(
        self, query: str, notes: str | None, candidates: list[Product]
    ) -> list[int]:
        """Indices of results that are the product wanted (not accessories, parts or other
        products that only share words)."""
        listing = [{"index": i, "title": p.title[:200]} for i, p in enumerate(candidates)]
        # One verdict per result: small models answer an empty list when asked only for the
        # matching indices, but judge each result reliably.
        data = self._json(
            "You check shopping search results. For EACH result, decide whether it IS the "
            "product the user wants to buy. When the user names a brand, model or variant (e.g. "
            "JBL Flip 7, 128GB, 2-pack), only results of that same brand, model and variant "
            "match: not the previous or next model, not 'compatible with' or look-alike "
            "products. When the user names a color or size, results in it or offering it as an "
            "option match. If the user named no brand, any brand that fits matches. Accessories, "
            "spare parts, covers, refills and different products that only share words with "
            "the request don't match. Reply as JSON: "
            '{"results": [{"index": int, "match": bool, "why": "max 8 words"}]}, with every '
            "result.",
            json.dumps({"want": query, "notes": notes, "results": listing}),
        )
        verdicts = data.get("results") if data is not None else None
        if isinstance(verdicts, list) and verdicts:
            return [
                v["index"]
                for v in verdicts
                if isinstance(v, dict)
                and v.get("match") is True
                and isinstance(v.get("index"), int)
                and 0 <= v["index"] < len(candidates)
            ]
        want = _tokens(f"{query} {notes or ''}")
        return [
            i
            for i, p in enumerate(candidates)
            if len(want & _tokens(p.title)) / max(len(want), 1) >= 0.6
        ]

    @staticmethod
    def stars(p: Product) -> tuple[float, int]:
        """(average stars, number of ratings) from the search data; (0, 0) if unrated."""
        e = p.extra or {}
        return float(e.get("stars") or 0), int(e.get("reviews") or 0)

    @staticmethod
    def sold(p: Product) -> int | None:
        """How many were sold, when Daraz shows it (optional signal)."""
        v = (p.extra or {}).get("sold")
        return int(v) if v is not None else None

    @classmethod
    def describe(cls, p: Product) -> str:
        s, n = cls.stars(p)
        parts = [f"{s:.1f} stars from {n} ratings" if n else "no ratings"]
        if cls.sold(p) is not None:
            parts.append(f"{cls.sold(p)} sold")
        return ", ".join(parts)

    # How a shopper weighs a listing: the average rating, trusted more the more people rated
    # it (few ratings count as an "about average" 3.8 from 20 imaginary buyers), a little
    # extra for many sold, minus how much more it costs than the cheapest option.
    PRIOR_STARS = 3.8
    PRIOR_WEIGHT = 20
    UNRATED_RISK = 0.3  # a listing nobody rated yet is a small gamble
    PRICE_WEIGHT = 1.0  # 10% more expensive costs 0.1 star

    @classmethod
    def trusted_stars(cls, p: Product) -> float:
        s, n = cls.stars(p)
        return (n * s + cls.PRIOR_WEIGHT * cls.PRIOR_STARS) / (n + cls.PRIOR_WEIGHT)

    @classmethod
    def value_score(cls, p: Product, cheapest: float) -> float:
        score = cls.trusted_stars(p)
        if cls.stars(p)[1] == 0:
            score -= cls.UNRATED_RISK
        sold = cls.sold(p)
        if sold:
            score += min(0.5, 0.12 * math.log10(1 + sold))
        return score - cls.PRICE_WEIGHT * (p.price / cheapest - 1)

    @classmethod
    def choose_value(
        cls,
        candidates: list[Product],
        matching: list[int],
        max_price: float | None,
        bad_rating: float = 3.5,
    ) -> tuple[int | None, str]:
        """Best value among the matching listings, as a careful shopper would pick:
        - drop listings people rated badly (average below bad_rating from 5+ ratings) and
          suspiciously cheap ones (under half the typical price: often fakes or wrong items);
        - compare the rest by trusted rating (many ratings at 4.2 beat ten at 4.7), number
          sold, and price; with no ratings anywhere, that is simply the cheapest one.
        None only if nothing matching is left within budget."""
        pool = [
            i
            for i in dict.fromkeys(matching)
            if candidates[i].available
            and candidates[i].price
            and (max_price is None or candidates[i].price <= max_price)
        ]
        if not pool:
            budget = f" within {max_price:g}" if max_price is not None else ""
            return None, f"No result that matches the request{budget}."
        notes: list[str] = []
        bad = [
            i
            for i in pool
            if cls.stars(candidates[i])[1] >= 5 and cls.stars(candidates[i])[0] < bad_rating
        ]
        if bad:
            notes.append(f"skipped {len(bad)} rated below {bad_rating:g} stars")
        pool = [i for i in pool if i not in bad]
        if len(pool) >= 3:
            median = statistics.median(candidates[i].price for i in pool)
            cheap = [i for i in pool if candidates[i].price < median / 2]
            if cheap:
                notes.append(
                    f"skipped {len(cheap)} suspiciously cheap (under half the usual price)"
                )
            pool = [i for i in pool if i not in cheap]
        if not pool:
            return None, (
                "Every matching result is rated badly"
                f" (below {bad_rating:g} stars), so nothing was ordered."
            )
        cheapest = min(candidates[i].price for i in pool)
        best = max(
            pool, key=lambda i: (cls.value_score(candidates[i], cheapest), -candidates[i].price)
        )
        p = candidates[best]
        rated = [i for i in pool if cls.stars(candidates[i])[1]]
        if not rated:
            why = "None of the matching listings has ratings yet, so I took the cheapest one."
        elif p.price == cheapest:
            why = f"Cheapest of the trustworthy options: {cls.describe(p)}."
        else:
            low = min(
                (i for i in pool if candidates[i].price == cheapest),
                key=lambda i: -cls.value_score(candidates[i], cheapest),
            )
            extra = p.price - cheapest
            why = (
                f"Best value: {cls.describe(p)}, worth {extra:g} ({extra / cheapest:.0%}) more "
                f"than the cheapest ({cls.describe(candidates[low])})."
            )
        skipped = f" ({'; '.join(notes)})" if notes else ""
        return best, f"{why} Compared {len(pool)} matching listings{skipped}."

    # ------------------------------------------------------------------ variant / option choice
    def choose_options(
        self, query: str, notes: str | None, options: dict[str, list[str]]
    ) -> dict[str, str]:
        """options: {option_name: [values]} -> {option_name: chosen value}."""
        if not options:
            return {}
        data = self._json(
            "Pick product options (size, color, model, etc.) that match what the user asked "
            "for. If the user did not specify, pick the most standard choice. Only use the "
            'exact values given. Reply as JSON: {"choices": {option_name: value}}.',
            json.dumps({"want": query, "notes": notes, "options": options}),
        )
        choices: dict[str, str] = {}
        picked = (data or {}).get("choices") or {}
        q_words, n_words = _tokens(query), _tokens(notes or "")

        def score(value: str) -> int:
            # Notes ("size L", "for JL") say more about options than the product name does.
            t = _tokens(value)
            return 2 * len(n_words & t) + len(q_words & t)

        for name, values in options.items():
            v = picked.get(name)
            if v in values:
                choices[name] = v
                continue
            scored = sorted(values, key=lambda x: -score(x))
            choices[name] = scored[0] if scored else ""
        return choices

    # ------------------------------------------------------------------ checkout reading
    def summarize_checkout(self, page_text: str, query: str) -> dict[str, Any]:
        text = page_text[:12000]
        data = self._json(
            "You read the text of an online-store checkout page and summarise it for the "
            "buyer to approve. Reply as JSON with keys: items (list of {title, quantity, "
            "price}), subtotal (str|null), shipping (str|null), tax (str|null), total "
            "(str|null), shipping_address (str|null), payment_method (str|null), "
            "ready_to_place (bool: true only if address and payment are filled and a place "
            "order/pay button is shown), issues (list of str: anything missing or wrong, e.g. "
            "sign-in needed, no payment method, item does not match the request).",
            json.dumps({"requested": query, "page_text": text}),
        )
        if data is not None:
            return data
        total = None
        m = re.search(
            r"(order total|total)[^\d$€£]{0,20}([$€£]?\s?\d[\d,]*\.?\d{0,2})", text, re.IGNORECASE
        )
        if m:
            total = m.group(2).strip()
        return {
            "items": [],
            "subtotal": None,
            "shipping": None,
            "tax": None,
            "total": total,
            "shipping_address": None,
            "payment_method": None,
            "ready_to_place": None,
            "issues": ["No LLM configured: check the screenshot before approving."],
        }


class LLMRequired(Exception):
    """Voice and photo input need a configured LLM API key."""


def image_data_url(path: Path) -> str:
    mime = mimetypes.guess_type(path.name)[0] or "image/jpeg"
    return f"data:{mime};base64,{base64.b64encode(path.read_bytes()).decode()}"


class MediaBrain(ShoppingBrain):
    """Voice and image understanding. No heuristic fallback: these need the API."""

    def _need(self) -> OpenAI:
        if not self.client:
            raise LLMRequired("Set OPENAI_API_KEY to use voice or photo input.")
        return self.client

    # ------------------------------------------------------------------ voice
    def transcribe(self, audio: bytes, filename: str) -> str:
        resp = self._need().audio.transcriptions.create(
            model=self.whisper_model, file=(filename, audio)
        )
        return (resp.text or "").strip()

    def speak(self, text: str) -> bytes:
        """Text to speech (MP3)."""
        resp = self._need().audio.speech.create(
            model=self.tts_model, voice=self.tts_voice, input=text[:2000], response_format="mp3"
        )
        return resp.content

    def parse_spoken_request(self, transcript: str, sites: list[str]) -> dict[str, Any]:
        """-> {query, notes, quantity, max_price, site} (missing values are null)."""
        self._need()
        data = self._json(
            "Turn a spoken shopping request into search fields. Reply as JSON: "
            '{"query": str (short product search words, in English), "notes": str|null '
            '(size, color, model, other details), "quantity": int|null, "max_price": '
            'number|null (per item), "site": one of ' + json.dumps(sites) + " or null (only "
            "if the user named the store)}. If the request is not about buying a product, "
            'set query to "".',
            transcript,
        )
        if data is None:
            raise LLMRequired("The LLM call failed; try again.")
        return data

    # ------------------------------------------------------------------ image
    def describe_image(self, path: Path, hint: str | None) -> dict[str, Any]:
        """-> {query, notes, description} for searching a store."""
        client = self._need()
        resp = client.chat.completions.create(
            model=self.vision_model,
            temperature=0,
            response_format={"type": "json_object"},
            messages=[
                {
                    "role": "system",
                    "content": "You identify products in photos so they can be found in an "
                    'online store. Reply as JSON: {"query": str (4-10 search keywords: '
                    'brand if visible, product type, key features), "notes": str (color, '
                    'material, size, model if visible), "description": str (one sentence),'
                    ' "is_product": bool}.',
                },
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": f"User's extra details: {hint or 'none'}"},
                        {"type": "image_url", "image_url": {"url": image_data_url(path)}},
                    ],
                },
            ],
        )
        return json.loads(resp.choices[0].message.content or "{}")

    def choose_product_by_image(
        self, ref: Path, query: str, max_price: float | None, candidates: list[Product]
    ) -> tuple[int | None, str] | None:
        """Compare the user's photo with result thumbnails. None -> fall back to text choice."""
        if not self.client:
            return None
        pool = [(i, p) for i, p in enumerate(candidates) if p.image][:8]
        if not pool:
            return None
        content: list[dict[str, Any]] = [
            {
                "type": "text",
                "text": "First image: the product the user wants. Then numbered search results."
                f" Search words: {query}. Max price: {max_price}. Pick the result that is the "
                "same product, or the most similar one. Never pick one above the max price. "
                'Reply as JSON: {"index": int|null, "match": "exact"|"similar"|"none", '
                '"reason": str}.',
            },
            {"type": "image_url", "image_url": {"url": image_data_url(ref), "detail": "low"}},
        ]
        for i, p in pool:
            content.append(
                {"type": "text", "text": f"Result {i}: {p.title[:150]} | price {p.price}"}
            )
            content.append({"type": "image_url", "image_url": {"url": p.image, "detail": "low"}})
        try:
            resp = self.client.chat.completions.create(
                model=self.vision_model,
                temperature=0,
                response_format={"type": "json_object"},
                messages=[{"role": "user", "content": content}],
            )
            data = json.loads(resp.choices[0].message.content or "{}")
        except Exception:
            log.exception("visual comparison failed; falling back to text choice")
            return None
        idx = data.get("index")
        match = (data.get("match") or "").capitalize()
        reason = f"{match} match by photo: {data.get('reason', '')}"
        if data.get("match") == "none" or idx is None:
            return None, reason
        if isinstance(idx, int) and 0 <= idx < len(candidates):
            p = candidates[idx]
            if max_price is None or p.price is None or p.price <= max_price:
                return idx, reason
        return None
