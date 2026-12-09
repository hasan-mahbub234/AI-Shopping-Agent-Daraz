"""Any Shopify storefront (clearlidz.com is one). Uses the store's own JSON endpoints from inside
the browser, so cookies and cart belong to the same session that checks out."""

from __future__ import annotations

import json
import re
from urllib.parse import urlparse

from app.agent.sites.base import SiteAdapter
from app.agent.types import AgentError, Product


class ShopifyAdapter(SiteAdapter):
    key = "shopify"
    name = "Shopify store"
    place_order_text = r"^(pay now|complete order|place order|confirm order)\b"

    def blocker(self) -> str | None:
        if self.b.exists('iframe[src*="challenges.cloudflare.com"], iframe[src*="hcaptcha"]'):
            return "The store is showing a human check. Complete it in the browser window."
        return None

    def search(self, query: str) -> list[Product]:
        self.b.open(self.base_url, settle=4)
        self.ensure_clear()
        data = self.b.js(
            f"""const q = encodeURIComponent({json.dumps(query)});
            const r = await fetch(`/search/suggest.json?q=${{q}}` +
              '&resources[type]=product&resources[limit]=10');
            return r.ok ? await r.json() : null;"""
        )
        items = (((data or {}).get("resources") or {}).get("results") or {}).get("products") or []
        out = []
        for p in items:
            price = float(p["price"]) if p.get("price") not in (None, "") else None
            out.append(
                Product(
                    id=str(p.get("id")),
                    title=p.get("title", ""),
                    url=self.base_url + p.get("url", "").split("?")[0],
                    price=price,
                    price_text=str(p.get("price")),
                    image=(p.get("featured_image") or {}).get("url") or p.get("image"),
                    available=bool(p.get("available", True)),
                    extra={"handle": p.get("handle")},
                )
            )
        return out

    def add_to_cart(self, product: Product) -> Product:
        handle = product.extra.get("handle") or product.url.rstrip("/").split("/")[-1]
        # The JSON endpoints work from any page of the store; loading the product page is slow.
        if urlparse(self.b.url).netloc != urlparse(self.base_url).netloc:
            self.b.open(self.base_url, settle=4)
            self.ensure_clear()
        info = self.b.js(
            f"""const r = await fetch('/products/' + {json.dumps(handle)} + '.js');
            return r.ok ? await r.json() : null;"""
        )
        if not info or not info.get("variants"):
            raise AgentError("Couldn't read the product's variants.")
        variants = info["variants"]
        variant = variants[0]
        if len(variants) > 1:
            options = {
                o["name"]: list(o["values"]) for o in info.get("options", []) if o.get("values")
            }
            choices = self.ctx.brain.choose_options(self.ctx.query, self.ctx.notes, options)
            wanted = [choices.get(o["name"]) for o in info.get("options", [])]

            def score(v: dict) -> tuple[int, int]:
                hits = sum(
                    1 for a, b in zip(v.get("options") or [], wanted, strict=False) if a == b
                )
                return (hits, 1 if v.get("available") else 0)

            variant = max(variants, key=score)
            product.extra["options"] = choices
            self.ctx.log(f"Chose variant: {variant.get('title')}")
        if not variant.get("available", True):
            raise AgentError(f"Variant '{variant.get('title')}' is sold out.")

        product.price = variant["price"] / 100
        product.extra["variant_id"] = variant["id"]
        product.extra["variant_title"] = variant.get("title")
        self.guard_price(product.price)

        res = self.b.js(
            f"""const r = await fetch('/cart/add.js', {{method: 'POST',
              headers: {{'Content-Type': 'application/json', 'Accept': 'application/json'}},
              body: JSON.stringify({{items: [{{id: {int(variant["id"])},
                quantity: {int(self.ctx.quantity)}}}]}})}});
            return {{ok: r.ok, body: await r.text()}};"""
        )
        if not res or not res.get("ok"):
            raise AgentError(f"Store refused add to cart: {(res or {}).get('body', '')[:200]}")
        return product

    def go_to_checkout(self) -> None:
        self.b.open(f"{self.base_url}/checkout", settle=6)
        self.ensure_clear()
        self.wait_checkout_ready(timeout=12)

    def is_order_confirmed(self) -> bool:
        url = self.b.url.lower()
        if "thank_you" in url or "thank-you" in url or "/orders/" in url:
            return True
        return bool(
            re.search(
                r"thank you for your (order|purchase)|your order is confirmed",
                self.b.text(4000),
                re.IGNORECASE,
            )
        )


class ClearlidzAdapter(ShopifyAdapter):
    key = "clearlidz"
    name = "ClearLidz"
