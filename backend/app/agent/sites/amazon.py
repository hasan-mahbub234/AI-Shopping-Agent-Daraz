from __future__ import annotations

import json
import re
import time
from urllib.parse import quote_plus

from app.agent.sites.base import SiteAdapter
from app.agent.types import AgentError, Product, parse_price

_SEARCH_JS = r"""
const out = [];
document.querySelectorAll('div[data-component-type="s-search-result"][data-asin]').forEach(el => {
  const asin = el.getAttribute('data-asin'); if (!asin) return;
  const h2 = el.querySelector('h2');
  const title = (h2?.getAttribute('aria-label') || h2?.innerText || '').trim();
  if (!title) return;
  const price = el.querySelector('.a-price:not(.a-text-price) .a-offscreen')?.textContent?.trim();
  const head = (el.innerText || '').slice(0, 300);
  out.push({
    id: asin, title, url: `${location.origin}/dp/${asin}`,
    price_text: price || null,
    rating: el.querySelector('.a-icon-alt')?.textContent?.trim() || null,
    image: el.querySelector('img.s-image')?.src || null,
    sponsored: !!el.querySelector('.puis-sponsored-label-text') || /^Sponsored/m.test(head),
  });
});
return out.slice(0, 20);
"""

# Swatch/dropdown variations on a product page -> {name: {values: [...], kind}}
_OPTIONS_JS = r"""
const opts = {};
document.querySelectorAll('select[name^="dropdown_selected_"]').forEach(s => {
  const vals = [...s.options].filter(o => o.value && o.value !== '-1' && !o.disabled)
    .map(o => o.text.trim());
  if (vals.length > 1) opts[s.name.replace('dropdown_selected_', '')] =
    {kind: 'select', selector: `select[name="${s.name}"]`, values: vals};
});
document.querySelectorAll('div[id^="variation_"] ul').forEach(ul => {
  const name = ul.closest('div[id^="variation_"]').id.replace('variation_', '');
  if (opts[name]) return;
  const vals = [...ul.querySelectorAll('li')].map(li =>
    (li.getAttribute('title') || li.querySelector('img')?.alt || li.innerText || '')
      .replace(/^Click to select /, '').trim()).filter(Boolean);
  if (vals.length > 1) opts[name] = {kind: 'swatch', values: vals};
});
return opts;
"""


class AmazonAdapter(SiteAdapter):
    key = "amazon"
    name = "Amazon"
    account_payment = "the payment method saved in your Amazon account"
    place_order_selectors = [
        'input[name="placeYourOrder1"]',
        "#submitOrderButtonId input",
        "#bottomSubmitOrderButtonId input",
        "#placeOrder",
        "#turbo-checkout-pyo-button",
    ]

    def blocker(self) -> str | None:
        url = self.b.url
        if "validateCaptcha" in url or self.b.exists('form[action*="validateCaptcha"]'):
            return "Amazon is showing a CAPTCHA. Solve it in the browser window."
        if "/ap/signin" in url or "/ap/mfa" in url or "/ax/claim" in url or "/ap/cvf" in url:
            return "Sign in to Amazon in the browser window (only needed once)."
        if self._error_page():
            return "Amazon showed an error page. Reload it or sign in in the browser window."
        return None

    def _error_page(self) -> bool:
        title = self.b.title().lower()
        return "something went wrong" in title or "robot check" in title

    def _open(self, url: str, settle: float = 4) -> None:
        """Open a page, retrying Amazon's transient 'Something went wrong' page twice."""
        self.b.open(url, settle=settle)
        for _ in range(2):
            if not self._error_page():
                break
            time.sleep(1.5)
            self.b.open(url, settle=settle)
        self.ensure_clear()

    def search(self, query: str) -> list[Product]:
        self._open(f"{self.base_url}/s?k={quote_plus(query)}")
        self.b.wait_for_any(['div[data-component-type="s-search-result"]'])
        rows = self.b.js(_SEARCH_JS) or []
        return [Product(**r, price=parse_price(r.get("price_text"))) for r in rows]

    def _page_price(self) -> float | None:
        txt = self.b.js(
            "const e = document.querySelector('#corePrice_feature_div .a-offscreen, "
            "#corePriceDisplay_desktop_feature_div .a-offscreen, #apex_desktop .a-offscreen, "
            "#price_inside_buybox'); return e ? e.textContent.trim() : null;"
        )
        return parse_price(txt)

    def _choose_options(self) -> dict[str, str]:
        found = self.b.js(_OPTIONS_JS) or {}
        if not found:
            return {}
        choices = self.ctx.brain.choose_options(
            self.ctx.query, self.ctx.notes, {k: v["values"] for k, v in found.items()}
        )
        for name, value in choices.items():
            spec = found[name]
            if spec["kind"] == "select":
                idx = spec["values"].index(value)
                self.b.js(
                    f"""const s = document.querySelector({json.dumps(spec["selector"])});
                    const o = [...s.options].filter(o => o.value && o.value !== '-1' &&
                      !o.disabled)[{idx}];
                    s.value = o.value; s.dispatchEvent(new Event('change', {{bubbles: true}}));"""
                )
            else:
                self.b.js(
                    f"""const ul = document.querySelector('#variation_{name} ul');
                    const li = [...ul.querySelectorAll('li')].find(li =>
                      ((li.getAttribute('title') || li.querySelector('img')?.alt ||
                        li.innerText || '').replace(/^Click to select /, '').trim())
                      === {json.dumps(value)});
                    li?.querySelector('button, a, input, span')?.click();"""
                )
            self.ctx.log(f"Selected {name}: {value}")
            time.sleep(2.5)  # Amazon reloads price/availability after each choice
        return choices

    def add_to_cart(self, product: Product) -> Product:
        self._open(product.url, settle=4)
        if self.b.wait_for_any(["#productTitle"]) is None:
            raise AgentError("Product page didn't load.")
        choices = self._choose_options()
        if choices:
            product.extra["options"] = choices
        price = self._page_price() or product.price
        product.price = price
        self.guard_price(price)

        if self.ctx.quantity > 1 and self.b.exists("select#quantity"):
            self.b.select_value("select#quantity", str(self.ctx.quantity))

        if not self.b.click_first(["#add-to-cart-button", 'input[name="submit.add-to-cart"]']):
            raise AgentError(
                "No 'Add to Cart' button (out of stock, options not chosen, or only other "
                "sellers). Try a more specific request."
            )
        added = [
            "#NATC_SMART_WAGON_CONF_MSG_SUCCESS",
            "#sw-atc-confirmation",
            "#attach-added-to-cart-message",
            "#huc-v2-order-row-confirm-text",
            "#sw-gtc",
        ]
        upsell = ["#attachSiNoCoverage input", "#attachSiNoCoverage", "#siNoCoverage-announce"]
        ok = self.b.wait_for_any(added + upsell, timeout=12)
        if ok in upsell:
            # Decline the protection-plan upsell, then wait for the confirmation.
            self.b.click_first(upsell) or self.b.click_text(r"^no,? thanks$")
            ok = self.b.wait_for_any(added, timeout=8)
        if not ok and not re.search(r"added to (cart|basket)", self.b.text(5000), re.IGNORECASE):
            raise AgentError("Couldn't confirm the item was added to the cart.")
        return product

    def go_to_checkout(self) -> None:
        self._open(f"{self.base_url}/gp/cart/view.html", settle=4)
        url = self.b.url
        if not self.b.click_first(
            ['input[name="proceedToRetailCheckout"]', "#sc-buy-box-ptc-button input"]
        ) and not self.b.click_text(r"^proceed to (checkout|retail checkout)"):
            raise AgentError("Couldn't find 'Proceed to checkout' in the cart.")
        self.b.wait_url_change(url, timeout=10)
        self.ensure_clear()  # sign-in page shows up here if you're logged out
        self.b.click_text(r"^no,? thanks|^not now|^continue without")  # Prime upsell, etc.
        self.wait_checkout_ready(timeout=12)

    def fill_checkout(self, address: dict) -> dict:
        # Amazon checkout ships to an address saved in your account; there's no form to fill.
        self.ctx.log(
            "Amazon uses the shipping address saved in your account; check it in the summary.",
            "warning",
        )
        return {"filled": [], "not_found": [], "skipped": "amazon uses account address"}

    def is_order_confirmed(self) -> bool:
        if "thankyou" in self.b.url.lower():
            return True
        return bool(
            re.search(r"order placed|your order has been placed", self.b.text(4000), re.IGNORECASE)
        )
