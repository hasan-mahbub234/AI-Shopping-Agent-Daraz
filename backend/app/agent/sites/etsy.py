from __future__ import annotations

import json
import re
import time
from urllib.parse import quote_plus

from app.agent.sites.base import SiteAdapter
from app.agent.types import AgentError, Product, parse_price

_SEARCH_JS = r"""
const seen = new Set(), out = [];
document.querySelectorAll('[data-listing-id]').forEach(card => {
  const id = card.getAttribute('data-listing-id'); if (!id || seen.has(id)) return;
  const sel = 'a[href*="/listing/"]';
  const a = card.matches(sel) ? card : card.querySelector(sel);
  if (!a) return;
  const title = (a.getAttribute('title') || card.querySelector('h3, h2')?.innerText || '').trim();
  if (!title) return;
  seen.add(id);
  const val = card.querySelector('.currency-value')?.textContent?.trim();
  const sym = card.querySelector('.currency-symbol')?.textContent?.trim() || '';
  const head = (card.innerText || '').slice(0, 400);
  out.push({
    id, title, url: a.href.split('?')[0],
    price_text: val ? sym + val : null,
    rating: card.querySelector('[aria-label*="star" i]')?.getAttribute('aria-label') || null,
    image: card.querySelector('img')?.src || null,
    sponsored: /(^|\n)\s*Ad( by|\s*$)/m.test(head),
  });
});
return out.slice(0, 20);
"""

_OPTIONS_JS = r"""
const opts = {};
const sels = document.querySelectorAll(
  'select[id^="variation-selector"], [data-selector="listing-page-variations"] select, ' +
  'form[action*="/cart/listing.php"] select:not([name="quantity"])');
sels.forEach((s, i) => {
  if (!s.id) s.id = `agent-variation-${i}`;
  const label = (document.querySelector(`label[for="${s.id}"]`)?.innerText || s.name ||
    `option ${i + 1}`).trim().replace(/\s+/g, ' ');
  const vals = [...s.options].filter(o => o.value && !o.disabled).map(o => o.text.trim());
  if (vals.length) opts[label] = {selector: `#${s.id}`, values: vals};
});
return opts;
"""


class EtsyAdapter(SiteAdapter):
    key = "etsy"
    name = "Etsy"
    place_order_selectors = ['button[data-selector="submit-order-button"]']

    def hard_block(self) -> str | None:
        if re.search(r"access is temporarily restricted", self.b.text(3000), re.IGNORECASE):
            return (
                'Etsy blocked this browser ("Access is temporarily restricted"). It\'s a '
                "temporary block based on your network and browser, not a check you can solve. "
                "Try again later; repeated attempts keep it active."
            )
        return None

    def blocker(self) -> str | None:
        if self.b.exists('iframe[src*="captcha-delivery.com"]') or "captcha" in self.b.url:
            return "Etsy wants you to verify you're human. Do it in the browser window."
        if "/signin" in self.b.url or self.b.visible("#join-neu-form"):
            return "Sign in to Etsy in the browser window (only needed once)."
        return None

    def search(self, query: str) -> list[Product]:
        self.b.open(f"{self.base_url}/search?q={quote_plus(query)}", settle=4)
        self.ensure_clear()
        self.b.wait_for_any(["[data-listing-id]"])
        rows = self.b.js(_SEARCH_JS) or []
        return [Product(**r, price=parse_price(r.get("price_text"))) for r in rows]

    def add_to_cart(self, product: Product) -> Product:
        self.b.open(product.url, settle=4)
        self.ensure_clear()

        found = self.b.js(_OPTIONS_JS) or {}
        if found:
            choices = self.ctx.brain.choose_options(
                self.ctx.query, self.ctx.notes, {k: v["values"] for k, v in found.items()}
            )
            for name, value in choices.items():
                sel = found[name]["selector"]
                self.b.js(
                    f"""const s = document.querySelector({json.dumps(sel)});
                    const o = [...s.options].find(o => o.text.trim() === {json.dumps(value)});
                    if (o) {{ s.value = o.value;
                      s.dispatchEvent(new Event('change', {{bubbles: true}})); }}"""
                )
                self.ctx.log(f"Selected {name}: {value}")
                time.sleep(0.4)
            product.extra["options"] = choices

        if self.b.js(
            "const t = document.querySelector('textarea[name*=\"personalization\" i]');"
            " return !!(t && __vis(t) && (t.required || t.getAttribute('aria-required')"
            " === 'true'));"
        ):
            raise AgentError("This listing needs personalization text; add it by hand.")

        price = (
            parse_price(
                self.b.js(
                    'const e = document.querySelector(\'[data-selector="price-only"] p, '
                    '[data-buy-box-region="price"] p\'); return e ? e.innerText : null;'
                )
            )
            or product.price
        )
        product.price = price
        self.guard_price(price)

        qsel = "select#listing-page-quantity-select, select[name='quantity']"
        if self.ctx.quantity > 1 and self.b.exists(qsel):
            self.b.select_value(qsel, str(self.ctx.quantity))

        if not self.b.click_first(
            [
                'div[data-selector="add-to-cart-button"] button',
                'button[data-selector="add-to-cart-button"]',
                'form[action*="/cart/listing.php"] button[type="submit"]',
            ]
        ) and not self.b.click_text(r"^add to (cart|basket)"):
            raise AgentError("No 'Add to cart' button (sold out or options missing).")
        # Wait for Etsy's "added" overlay or a page change, not a fixed pause.
        url = self.b.url
        self.b.wait_until(
            f"location.href !== {json.dumps(url)} || "
            "/added to (your )?(cart|basket)|item(s)? in your cart|view cart/i"
            ".test(document.body.innerText.slice(0, 20000))",
            timeout=5,
        )
        self.ensure_clear()
        return product

    def go_to_checkout(self) -> None:
        self.b.open(f"{self.base_url}/cart", settle=4)
        self.ensure_clear()
        url = self.b.url
        if not self.b.click_text(r"^(proceed to checkout|check ?out)"):
            raise AgentError("Couldn't find the checkout button in the Etsy cart.")
        self.b.wait_url_change(url, timeout=8)
        self.ensure_clear()
        self.wait_checkout_ready()

    def is_order_confirmed(self) -> bool:
        url = self.b.url.lower()
        if "/your/purchases" in url or "thank" in url or "receipt" in url:
            return True
        return bool(
            re.search(r"thanks for your order|order is confirmed", self.b.text(4000), re.IGNORECASE)
        )
