"""Daraz (daraz.com.bd; also .pk, .lk, .com.np via DARAZ_BASE_URL).

Search uses Daraz's own JSON search endpoint from inside the page (structured data, one fast
request), with the result cards as a fallback. The product goes through "Buy Now", so only this
item is checked out, never other things sitting in your Daraz cart.

Daraz needs you signed in (no guest checkout). When it asks, the agent picks "Google" on the
sign-in form and, in Google's window, the account chosen on the app's Account page (it never
types a password; if Google asks for one, you finish it). It ships to the address saved in your
Daraz account. Orders are paid with Cash on Delivery only: if Daraz doesn't offer it, nothing is
ordered.
"""

from __future__ import annotations

import json
import random
import re
import time
from typing import Any
from urllib.parse import quote_plus

from app.agent.checkout import set_text
from app.agent.sites.base import SiteAdapter
from app.agent.sites.common import CANCEL_DONE as _CANCEL_DONE
from app.agent.sites.common import CLICK_TILE_JS as _CLICK_TILE_JS
from app.agent.sites.common import GOOGLE_WINDOW_JS as _GOOGLE_WINDOW_JS
from app.agent.sites.common import LABEL_JS as _LABEL_JS
from app.agent.sites.common import NATIVE_REASON_JS as _NATIVE_REASON_JS
from app.agent.sites.common import best_option
from app.agent.types import AgentError, Product, parse_price, parse_sold
from app.config import Settings

# Two lists from Daraz's own search data: best match and lowest price first, so cheap
# listings are in the pool too. Stars and review counts are kept as numbers for ranking.
_SEARCH_API_JS = r"""
const q = encodeURIComponent(%s);
const abs = u => !u ? null : u.startsWith('//') ? 'https:' + u : u;
const seen = new Set(), out = [];
for (const sort of ['', '&sort=priceasc']) {
  let data;
  try {
    const res = await fetch(location.origin + '/catalog/?ajax=true&q=' + q + sort,
      {credentials: 'include', headers: {'Accept': 'application/json'}});
    data = await res.json();
  } catch (e) { continue; }
  for (const i of (data?.mods?.listItems || []).slice(0, 30)) {
    const id = String(i.itemId || i.nid);
    if (seen.has(id)) continue;
    seen.add(id);
    const stars = i.ratingScore ? parseFloat(i.ratingScore) : null;
    const reviews = parseInt(i.review || '0', 10) || 0;
    out.push({
      id, title: (i.name || '').trim(),
      url: abs(i.itemUrl)?.split('?')[0],
      price_text: i.priceShow || (i.price ? '৳ ' + i.price : null),
      price: i.price ? parseFloat(i.price) : null,
      rating: stars ? `${stars.toFixed(1)} of 5 (${reviews})` : null,
      image: i.image || null,
      sponsored: !!(i.isSponsored || i.adFlag),
      in_stock: i.inStock !== false,
      extra: {stars, reviews,
        sold_text: i.itemSoldCntShow || i.soldCntShow || i.itemSoldCnt || i.soldCnt || null},
    });
  }
}
const rows = out.filter(i => i.title && i.url && i.in_stock);
return rows.length ? rows : null;
"""

_SEARCH_DOM_JS = r"""
const out = [];
document.querySelectorAll('[data-qa-locator="product-item"]').forEach(card => {
  const a = card.querySelector('a[title]') || card.querySelector('a[href*="/products/"]');
  if (!a) return;
  const title = (a.getAttribute('title') || a.innerText || '').trim();
  const price = [...card.querySelectorAll('span')].map(s => s.innerText.trim())
    .find(t => /^৳|^Rs\.?/.test(t));
  out.push({
    id: card.getAttribute('data-item-id') || a.href, title, url: a.href.split('?')[0],
    price_text: price || null, price: null, rating: null,
    image: card.querySelector('img')?.src || null, sponsored: false,
  });
});
return out.slice(0, 20);
"""

# Options from the page's own data (swatches are unlabeled images in the page itself).
_OPTIONS_JS = r"""
const props = window.__moduleData__?.data?.root?.fields?.productOption?.skuBase?.properties || [];
const opts = {};
props.forEach((p, i) => {
  const vals = (p.values || []).map(v => v.name).filter(Boolean);
  if (vals.length > 1) opts[p.name || `option ${i + 1}`] = {index: i, values: vals};
});
return opts;
"""

_PICK_OPTION_JS = r"""
const [propIndex, valueIndex, want] = %s;
const prop = document.querySelectorAll('.sku-selector .sku-prop')[propIndex];
if (!prop) return false;
// One span per value, whatever its state class (-selected, -disabled).
const items = [...prop.querySelectorAll('.sku-prop-content > span')];
const el = items.find(e => (e.getAttribute('title') || '').trim() === want) || items[valueIndex];
if (!el || /disabled/.test(el.className)) return false;
if (/selected/.test(el.className)) return true;  // clicking again would deselect it
el.click();
await new Promise(r => setTimeout(r, 300));
const shown = prop.querySelector('.sku-name')?.innerText?.trim() || '';
return !shown || shown === want;
"""

# Daraz shows its slider check ("unusual traffic") as a page or an overlay.
_CHECK_JS = r"""
const t = (document.body?.innerText || '').slice(0, 3000);
const sel = '#baxia-punish, #nocaptcha, .nc-container, iframe#baxia-dialog-content';
return /_____tmd_____|\/punish/.test(location.href) ||
  [...document.querySelectorAll(sel)].some(__vis) ||
  /detected unusual traffic|slide to verify|please slide/i.test(t);
"""

_LOGIN_POPUP = ".lzd-login-signup-popup-wrapper, .lzd-member-loginsign-popup"

# The "Google" button under "Or, login with" (popup or login page).
_GOOGLE_BUTTON_JS = r"""
document.querySelectorAll('[data-agent-target]')
  .forEach(e => e.removeAttribute('data-agent-target'));
const label = [...document.querySelectorAll('span, div, a, button')]
  .find(e => __vis(e) && (e.innerText || '').trim().toLowerCase() === 'google');
const el = label &&
  (label.closest('[class*=buttonItem], [class*=third] > div, button, a') || label);
if (!el) return false;
el.setAttribute('data-agent-target', '1');
return true;
"""

# The shipping page shows an address form instead of your address when none is saved.
_NO_ADDRESS_JS = r"""
return [...document.querySelectorAll('input')].some(e => __vis(e) &&
  /full ?name|phone number|house|building|street|landmark/i.test(
    (e.placeholder || '') + ' ' + (e.name || '') + ' ' + (e.getAttribute('aria-label') || '')));
"""

# Daraz's "Delivery Information" form, found by its field wrappers (mod-input-<name>).
_TEXT_FIELDS = {
    "full_name": ".mod-input-name input",
    "phone": ".mod-input-phone input",
    "line1": ".mod-input-detail-address-1 input",
    "line2": ".mod-input-detail-address-2 input",
    "address": ".mod-input-detailAddress input",
}

# Open the Region / City / Area dropdown: the box next to that label in the form.
_OPEN_DROPDOWN_JS = r"""
const name = %s;
document.querySelectorAll('[data-agent-target]')
  .forEach(e => e.removeAttribute('data-agent-target'));
const label = [...document.querySelectorAll('label, span, div, p')]
  .find(e => __vis(e) && e.children.length === 0 && (e.innerText || '').trim() === name);
if (!label) return 'no-label';
let field = label;
for (let i = 0; i < 4 && field; i++) {
  field = field.parentElement;
  if (field && /please choose/i.test(field.innerText || '') || field?.querySelector(
      '[class*=select], [role=combobox]')) break;
}
if (!field) return 'no-field';
const box = field.querySelector('[class*=select-trigger], [class*=next-select], [role=combobox], ' +
  '[class*=select]') || [...field.querySelectorAll('*')].find(e =>
  /please choose/i.test((e.innerText || '').trim()) && e.children.length < 3);
if (!box) return 'no-box';
if (/disabled/.test(String(box.className)) || box.getAttribute('aria-disabled') === 'true')
  return 'disabled';
box.setAttribute('data-agent-target', '1');
return 'ok';
"""

# The open dropdown's choices: short visible texts that appeared after the click.
# mode "before" marks what is already on the page; "after" returns only the new ones.
_DROPDOWN_OPTIONS_JS = r"""
const mode = %s;
const els = [...document.querySelectorAll(
    'li, [role=option], [class*=menu-item], [class*=option], [class*=item]')]
  .filter(e => __vis(e) && e.children.length <= 2 && (e.innerText || '').trim() &&
    (e.innerText || '').trim().length < 60 && !/please choose/i.test(e.innerText));
if (mode === 'before') {
  document.querySelectorAll('[data-agent-pre]').forEach(e => e.removeAttribute('data-agent-pre'));
  els.forEach(e => e.setAttribute('data-agent-pre', '1'));
  return [];
}
document.querySelectorAll('[data-agent-option]')
  .forEach(e => e.removeAttribute('data-agent-option'));
const seen = new Set(), out = [];
els.filter(e => !e.hasAttribute('data-agent-pre')).forEach(e => {
  const t = e.innerText.trim(); if (seen.has(t)) return; seen.add(t);
  e.setAttribute('data-agent-option', String(out.length)); out.push(t); });
return out;
"""

# Daraz shows these courier instructions only while Cash on Delivery is the chosen method.
_COD_SELECTED_JS = (
    "[...document.querySelectorAll('li, p, span, div')].some(e => __vis(e) &&"
    " e.children.length === 0 && /pay in cash to our courier/i.test(e.innerText || ''))"
)


class DarazAdapter(SiteAdapter):
    key = "daraz"
    name = "Daraz"
    address_country = "BD"  # Daraz.com.bd delivers only inside Bangladesh
    _google_chosen = False
    _chosen_dialog: tuple[str, float] | None = None
    _continue_pressed = 0
    pick_value = True  # cheapest item that matches and is well rated (see runner)

    # ---------------------------------------------------------------- human-in-the-loop
    def blocker(self) -> str | None:
        if self.b.js(_CHECK_JS):
            return "Daraz wants you to slide the verification bar. Do it in the browser window."
        url = self.b.url
        if ("member." in url and "/user/login" in url) or self.b.visible(_LOGIN_POPUP):
            return (
                "Sign in to Daraz in the browser window (only needed once). The agent tried "
                "'Google' first; finish it there or sign in another way."
            )
        return None

    def _signed_out(self) -> bool:
        try:
            url = self.b.url
            return ("member." in url and "/user/login" in url) or self.b.visible(_LOGIN_POPUP)
        except Exception:  # page reloading
            return True

    def _wait_signed_in(self, seconds: float) -> bool:
        end = time.time() + seconds
        while time.time() < end:
            self.ctx.check_cancel()
            if not self._signed_out():
                return True
            time.sleep(0.5)
        return False

    def ensure_clear(self) -> None:
        # Daraz asks you to sign in: continue with Google first, then fall back to you.
        if not self.b.js(_CHECK_JS) and self._signed_out():
            self._google_chosen = False
            # Your account was picked: Daraz can take a while to finish signing in.
            signed_in = self._sign_in_with_google()
            if not signed_in and self._google_chosen and self._wait_signed_in(30):
                self.ctx.log("Signed in to Daraz with Google.")
        super().ensure_clear()

    def _sign_in_with_google(self, seconds: float = 45) -> bool:
        # The "Or, login with Google" row loads a moment after the sign-in popup itself.
        wait_button = time.time() + 10
        while not self.b.js(_GOOGLE_BUTTON_JS):
            self.ctx.check_cancel()
            if not self._signed_out():
                return True
            if time.time() > wait_button:
                self.ctx.log("Daraz's sign-in shows no 'Google' button.", "warning")
                return False
            time.sleep(0.5)
        email = getattr(self.ctx, "account_email", None)
        self.b.watch_signin_dialogs()  # must be on before the click opens Chrome's dialog
        self.b.click('[data-agent-target="1"]')
        self.ctx.log(
            "Daraz asked to sign in: continuing with Google" + (f" as {email}." if email else ".")
        )
        pressed: list[str] = []
        start = time.time()
        end = start + seconds
        seen_window = False
        seen_states: set[str] = set()
        self._chosen_dialog = None
        self._continue_pressed = 0
        while time.time() < end:
            self.ctx.check_cancel()
            time.sleep(1)
            dialog = self.b.signin_dialog()
            if dialog is not None:
                done = self._answer_signin_dialog(dialog, email)
                if done is not None:
                    return done
                seen_window = True
                continue
            chosen = self._chosen_dialog
            if (
                chosen
                and not self._continue_pressed
                and time.time() - chosen[1] > 2
                and self._signed_out()
            ):
                self._press_continue(chosen[0])
            google = self.b.popup("accounts.google.com")
            if google is None:
                # Window gone: either signed in, or it never opened (popup blocked).
                if not self._signed_out():
                    self.ctx.log("Signed in to Daraz with Google.")
                    return True
                if seen_window:
                    # Daraz finishes the sign-in and reloads after Google's part is done.
                    if self._wait_signed_in(30):
                        self.ctx.log("Signed in to Daraz with Google.")
                        return True
                    return False
                if time.time() - start > 8:
                    self.ctx.log("Google's sign-in window didn't open.", "warning")
                    return False
                continue
            seen_window = True
            try:
                state = self.b.popup_js(google, _GOOGLE_WINDOW_JS % json.dumps(email))
            except Exception:  # window navigating or just closed
                continue
            if state not in seen_states:
                seen_states.add(state)
                self.ctx.log(f"Google's sign-in window: {state}.")
            if state in ("password", "blocked", "choose"):
                self.ctx.log(
                    "Google needs you in its sign-in window"
                    + (
                        " (it asks for a password or a check)."
                        if state != "choose"
                        else f" (pick your account; {email or 'your email'} isn't listed)."
                    ),
                    "warning",
                )
                return False
            if state in ("account", "continue") and self.b.popup_click(
                google, '[data-agent-target="1"]'
            ):
                pressed.append(state)
                if len(pressed) > 6:
                    self.ctx.log("Google's sign-in window kept asking; over to you.", "warning")
                    return False
        if self._signed_out():
            self.ctx.log("Google sign-in didn't finish in time.", "warning")
            return False
        return True

    def _press_continue(self, dialog_id: str) -> bool:
        """Press 'Continue' in Chrome's Google sign-in dialog."""
        self._continue_pressed += 1
        try:
            self.b.signin_continue(dialog_id)
        except Exception:  # no Continue button on this dialog (already done)
            return False
        self.ctx.log("Pressed 'Continue' in Google's sign-in.")
        return True

    def _answer_signin_dialog(self, dialog: Any, email: str | None) -> bool | None:
        """Chrome's "Sign in to daraz.com.bd with google.com" dialog: pick the account whose
        email matches the Account page's choice. None = keep waiting, False = needs you."""
        kind = dialog.dialog_type.value
        emails = [a.email for a in dialog.accounts]
        self.ctx.log(f"Google's sign-in dialog: {kind} ({', '.join(emails) or 'no accounts'}).")
        if kind == "AccountChooser":
            want = (email or "").lower()
            index = next((i for i, e in enumerate(emails) if e.lower() == want), None)
            if index is None and not want and len(emails) == 1:
                index = 0
            if index is None:
                self.ctx.log(
                    f"Google's sign-in shows {', '.join(emails) or 'no accounts'}, not "
                    f"{email or 'the Account page account'}: pick the account yourself.",
                    "warning",
                )
                return False
            self.b.signin_select(dialog.dialog_id, index)
            self._google_chosen = True
            self._chosen_dialog = (dialog.dialog_id, time.time())
            self.ctx.log(f"Chose {emails[index]} in Google's sign-in and continued.")
            return None
        if kind == "AutoReauthn":
            return None  # Chrome signs you in by itself
        if kind == "ConfirmIdpLogin":
            if self._continue_pressed >= 2:
                self.ctx.log("Google keeps asking to sign in: over to you.", "warning")
                return False
            self._press_continue(dialog.dialog_id)
            return None
        self.ctx.log(f"Google's sign-in showed an error ({dialog.title}).", "warning")
        return False

    def _open(self, url: str, settle: float = 4) -> None:
        self.b.open(url, settle=settle)
        self.ensure_clear()

    # ---------------------------------------------------------------- search
    def search(self, query: str) -> list[Product]:
        self._open(f"{self.base_url}/catalog/?q={quote_plus(query)}")
        rows = self.b.js(_SEARCH_API_JS % json.dumps(query))
        if not rows:  # endpoint changed or answered with a check page: read the cards
            self.ensure_clear()
            self.b.wait_for_any(['[data-qa-locator="product-item"]'], timeout=10)
            rows = self.b.js(_SEARCH_DOM_JS) or []
        products = []
        for r in rows:
            r.pop("in_stock", None)
            price = r.pop("price", None) or parse_price(r.get("price_text"))
            extra = r.pop("extra", None) or {}
            extra["sold"] = parse_sold(extra.get("sold_text"))
            products.append(Product(**r, price=price, extra=extra))
        return products

    # ---------------------------------------------------------------- product page
    def _page_price(self) -> float | None:
        txt = self.b.js(
            "const e = document.querySelector('.pdp-product-price .pdp-price_type_normal, "
            ".pdp-price_type_normal'); return e ? e.innerText : null;"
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
            spec = found.get(name)
            if not spec or value not in spec["values"]:
                continue
            ok = self.b.js(
                _PICK_OPTION_JS % json.dumps([spec["index"], spec["values"].index(value), value])
            )
            if ok:
                self.ctx.log(f"Selected {name}: {value}")
            else:
                self.ctx.log(f"Couldn't select {name}: {value} (not available).", "warning")
        return choices

    def _set_quantity(self, qty: int) -> None:
        if qty <= 1:
            return
        self.b.js(
            f"""const up = document.querySelector('.next-number-picker-handler-up');
            for (let i = 1; i < {qty} && up; i++) {{
              up.click(); await new Promise(r => setTimeout(r, 120)); }}"""
        )
        got = self.b.js(
            "return document.querySelector('.next-number-picker-input input')?.value || null"
        )
        if got != str(qty):
            self.ctx.log(f"Couldn't set quantity to {qty} (got {got}).", "warning")

    def _buy_now(self) -> str:
        """Click Buy Now and wait: 'checkout', 'login' or 'none'."""
        url = self.b.url
        if not self.b.click_first(["button.pdp-button_theme_bluedaraz"]) and not (
            self.b.click_text(r"^buy now$")
        ):
            return "none"
        self.b.wait_until(
            f"location.href !== {json.dumps(url)} || "
            f"[...document.querySelectorAll({json.dumps(_LOGIN_POPUP)})].some(__vis)",
            timeout=10,
        )
        if "checkout." in self.b.url:
            return "checkout"
        return "login" if self.b.visible(_LOGIN_POPUP) else "unknown"

    def add_to_cart(self, product: Product) -> Product:
        for attempt in range(2):
            self._open(product.url)
            if (
                self.b.wait_for_any(["button.pdp-button_theme_bluedaraz", ".pdp-product-price"], 10)
                is None
            ):
                self.ensure_clear()
            choices = self._choose_options()
            if choices:
                product.extra["options"] = choices
            price = self._page_price() or product.price
            product.price = price
            product.price_text = f"৳ {price:,.0f}" if price else product.price_text
            self.guard_price(price)
            self._set_quantity(self.ctx.quantity)

            result = self._buy_now()
            if result == "checkout":
                self.ctx.log("Using Buy Now, so only this item is checked out.")
                return product
            if result == "none":
                raise AgentError(
                    "No 'Buy Now' button: the item is out of stock or the chosen option isn't "
                    "available. Try a more specific request."
                )
            if result == "login" and attempt == 0:
                # Signing in reloads the product page and clears the options: do it all again.
                self.ensure_clear()
                continue
            self.ensure_clear()
        raise AgentError("Daraz didn't open the checkout after 'Buy Now'.")

    # ---------------------------------------------------------------- checkout
    # ---------------------------------------------------------------- address form
    @staticmethod
    def best_option(wanted: str, options: list[str]) -> int | None:
        """Index of the option matching `wanted` (exact, then contained, then most words)."""
        return best_option(wanted, options)

    def _choose(self, label: str, wanted: str) -> bool:
        """Open the Region / City / Area dropdown and click the matching choice."""
        state = "disabled"
        end = time.time() + 6
        while time.time() < end:  # City and Area unlock after the previous choice
            state = self.b.js(_OPEN_DROPDOWN_JS % json.dumps(label))
            if state != "disabled":
                break
            time.sleep(0.4)
        if state != "ok":
            self.ctx.log(f"Daraz form: couldn't open {label} ({state}).", "warning")
            return False
        self.b.js(_DROPDOWN_OPTIONS_JS % json.dumps("before"))
        self.b.click('[data-agent-target="1"]')
        options: list[str] = []
        end = time.time() + 6
        while time.time() < end and not options:
            time.sleep(0.4)
            options = self.b.js(_DROPDOWN_OPTIONS_JS % json.dumps("after")) or []
        index = self.best_option(wanted, options)
        if index is None:
            self.ctx.log(
                f"Daraz form: no {label} matching '{wanted}'. Choices: "
                f"{', '.join(options[:15]) or 'none showed'}.",
                "warning",
            )
            return False
        self.b.click(f'[data-agent-option="{index}"]')
        self.ctx.log(f"Daraz form: {label} = {options[index]}.")
        time.sleep(0.6)
        return True

    def _fill_address_form(self, a: dict[str, Any]) -> list[str]:
        phone = re.sub(r"[^\d]", "", str(a.get("phone") or ""))
        if phone.startswith("880"):
            phone = "0" + phone[3:]
        values = {
            "full_name": f"{a.get('first_name', '')} {a.get('last_name', '')}".strip(),
            "phone": phone,
            "line1": a.get("line1") or "",
            "line2": a.get("line2") or a.get("area") or "",
            "address": a.get("line1") or "",
        }
        filled = []
        for key, sel in _TEXT_FIELDS.items():
            if values[key] and self.b.exists(sel) and set_text(self.b, sel, values[key]):
                filled.append(key)
        for label, value in (
            ("Region", a.get("state")),
            ("City", a.get("city")),
            ("Area", a.get("area")),
        ):
            if value and self._choose(label, value):
                filled.append(label.lower())
        # Delivery label (a tile, not always a button)
        if not self.b.click_text(r"^home$") and self.b.js(_CLICK_TILE_JS % json.dumps(r"^home$")):
            self.b.click('[data-agent-target="1"]')
        return filled

    def go_to_checkout(self) -> None:
        if "checkout." not in self.b.url:
            self.b.wait_until("location.host.startsWith('checkout.')", timeout=8)
        self.ensure_clear()  # login redirect lands here if you're signed out
        if not self.b.wait_until(
            "/proceed to pay|place order/i.test(document.body.innerText)", timeout=12
        ):
            raise AgentError("Daraz's checkout page didn't load.")

    def fill_checkout(self, address: dict[str, Any]) -> dict[str, Any]:
        """Daraz ships to the address saved in your Daraz account. If there is none yet, the
        agent fills Daraz's form once from your selected address (Bangladesh only) and saves."""
        if not self.b.js(_NO_ADDRESS_JS):
            self.ctx.log("Daraz uses the delivery address saved in your Daraz account.")
            return {"filled": [], "not_found": [], "skipped": "daraz account address"}
        if (address.get("country") or "").upper() != "BD":
            self.ctx.log(
                f"Your selected address ({address.get('label')}) isn't in Bangladesh, so it "
                "can't go into Daraz's form.",
                "warning",
            )
            return {"filled": [], "not_found": ["bangladesh address"]}
        self.ctx.log(f"Daraz has no saved address: filling its form with {address.get('label')}.")
        filled = self._fill_address_form(address)
        missing = [
            k
            for k in ("full_name", "phone", "line1", "region", "city", "area")
            if k not in filled and (k != "area" or address.get("area"))
        ]
        if not missing and self._click_label(r"^save$"):
            if self.b.wait_until(f"!(() => {{ {_NO_ADDRESS_JS} }})()", timeout=8):
                self.ctx.log("Saved the address in your Daraz account.")
            else:
                self.ctx.log("Daraz didn't accept the address form yet.", "warning")
        return {"filled": filled, "not_found": missing}

    def detect_payment(self) -> dict[str, Any]:
        if self.b.js(_NO_ADDRESS_JS):  # still no saved address: you finish the form
            self.ctx.wait_for_user(
                "Finish your delivery address in Daraz's form in the browser window and click "
                "SAVE (only needed once).",
                lambda: not self.b.js(_NO_ADDRESS_JS),
            )
        self._to_payment_page()  # Proceed to Pay + Cash on Delivery, so you approve the real total
        return {
            "method": "cod",
            "note": (
                "Daraz orders are paid with Cash on Delivery only. If Daraz doesn't offer it "
                "for this order, nothing is ordered."
            ),
            "available": ["Cash on Delivery"],
        }

    def place_without_approval(self, payment: dict[str, Any]) -> bool:
        # Your choice: Cash on Delivery orders on Daraz go through without the Approve step.
        return payment.get("method") == "cod" and Settings().daraz_cod_without_approval

    def checkout_summary(self) -> dict[str, Any]:
        # After a new address is saved Daraz may jump to its payment page: let it settle.
        self.b.wait_until(
            "document.readyState === 'complete' && /total/i.test(document.body.innerText)",
            timeout=8,
        )
        time.sleep(1)
        summary = super().checkout_summary()
        summary["payment_method"] = "Cash on Delivery"
        if self._on_payment_page():
            # The payment page lists totals, not the item or address: those notes are noise.
            summary["issues"] = [
                i
                for i in summary.get("issues") or []
                if not re.search(r"item|address|payment method|button", i, re.IGNORECASE)
            ]
        return summary

    # ---------------------------------------------------------------- placing the order
    def _click_label(self, pattern: str) -> str | None:
        """Click a button by its visible label, even when Daraz draws it as a div."""
        clicked = self.b.click_text(pattern)
        if clicked:
            return clicked
        label = self.b.js(_LABEL_JS % json.dumps(pattern))
        if label and self.b.click('[data-agent-target="1"]'):
            return label
        return None

    def _on_payment_page(self) -> bool:
        return "payment" in self.b.url or bool(
            self.b.js("return /select payment method/i.test(document.body.innerText)")
        )

    def _choose_cash_on_delivery(self) -> None:
        """On Daraz's payment page: select Cash on Delivery and make sure it's the chosen one.
        Selecting a method places nothing; only 'Confirm Order' does."""
        self.b.wait_until(
            "/cash on delivery|select payment method/i.test(document.body.innerText)", timeout=15
        )
        if self.b.js(f"return !!({_COD_SELECTED_JS})"):
            return
        if not self.b.js(_CLICK_TILE_JS % json.dumps(r"^cash on delivery$")):
            raise AgentError(
                "Cash on Delivery isn't offered for this Daraz order, so nothing was ordered "
                "(Daraz orders are paid with Cash on Delivery only)."
            )
        self.b.click('[data-agent-target="1"]')
        if not self.b.wait_until(_COD_SELECTED_JS, timeout=6):
            raise AgentError("Couldn't select Cash on Delivery on Daraz, so nothing was ordered.")
        self.ctx.log("Chose Cash on Delivery.")

    def _to_payment_page(self) -> None:
        """'Proceed to Pay' only opens Daraz's payment page; the order is placed later by
        'Confirm Order', after you approve."""
        if not self._on_payment_page():
            url = self.b.url
            clicked = self._click_label(r"^proceed to pay$")
            if not clicked:
                raise AgentError("Couldn't find 'Proceed to Pay' on the Daraz checkout.")
            self.ctx.log(f"Clicked '{clicked}' (opens the payment page; nothing is ordered yet).")
            self.b.wait_url_change(url, timeout=12)
            self.ensure_clear()
        self._choose_cash_on_delivery()

    def place_order(self, payment: dict | None = None) -> str:
        """Runs only after you approved. Daraz orders are paid with Cash on Delivery only."""
        if self.is_order_confirmed():
            return self.b.text(1500)
        self._to_payment_page()  # normally done before approval; re-checks Cash on Delivery
        confirm = self._click_label(r"^confirm order$")
        if not confirm:
            raise AgentError("Couldn't find 'Confirm Order' on Daraz, so nothing was ordered.")
        self.ctx.log(f"Clicked '{confirm}' (Cash on Delivery).")
        if not self._wait_confirmed(45):
            self.ctx.wait_for_user(
                "Daraz hasn't shown the order confirmation yet. Check the browser window; the "
                "agent sees when the order is confirmed.",
                self.is_order_confirmed,
            )
        return self.b.text(1500)

    # Daraz's own Cash on Delivery notes on the payment page say "confirm your order
    # number", so plain "order number" is no proof: the page must also have left the
    # payment step (no "Select Payment Method", no Confirm Order button).
    _CONFIRMED_TEXT = re.compile(
        r"thank you for your (order|purchase)|order (has been )?(placed|confirmed)"
        r"( successfully)?\b|your order (number|id) is",
        re.IGNORECASE,
    )

    def is_order_confirmed(self) -> bool:
        text = self.b.text(4000)
        if re.search(r"select payment method", text, re.IGNORECASE) or self.b.js(
            "return [...document.querySelectorAll('button, [role=button], div, span')]"
            ".some(e => e.offsetParent && /^confirm order$/i.test((e.innerText || '').trim()))"
        ):
            return False
        url = self.b.url.lower()
        if "thank" in url or "/success" in url or "ordersuccess" in url:
            return True
        return bool(self._CONFIRMED_TEXT.search(text))

    # ---------------------------------------------------------------- cancel an order
    supports_cancel = True
    orders_url = "https://my.daraz.com.bd/customer/order/index/"

    def _find_order(self, number: str | None, title: str) -> int | None:
        """Index (as marked by _ORDERS_JS) of the order to cancel: by order number when known,
        else the newest order whose items share most words with the product title."""
        orders: list[dict[str, Any]] = []
        end = time.time() + 15
        while time.time() < end and not orders:
            orders = self.b.js(_ORDERS_JS) or []
            if not orders:
                time.sleep(1)
        if not orders:
            return None
        if number:
            hit = next((o for o in orders if o.get("number") == number), None)
            if hit:
                self.ctx.log(f"Found order #{number} on Daraz.")
                return hit["index"]
        want = set(re.findall(r"[a-z0-9]+", title.lower()[:120]))
        best, best_score = None, 0.0
        for o in orders:  # newest first on Daraz
            words = set(re.findall(r"[a-z0-9]+", (o.get("text") or "").lower()))
            score = len(want & words) / max(len(want), 1)
            if score > best_score + 0.05:
                best, best_score = o, score
        if best is None or best_score < 0.5:
            return None
        self.ctx.log(f"Found the order on Daraz: #{best.get('number')} ({best_score:.0%} match).")
        return best["index"]

    # True once SUBMIT on Daraz's cancellation form was clicked (the runner reports it if the
    # window closes before Daraz confirms).
    cancel_submitted = False

    def _cancel_done(self) -> bool:
        return bool(re.search(_CANCEL_DONE, self.b.text(20000), re.IGNORECASE))

    def _cancel_confirmed(self) -> bool:
        """After SUBMIT: Daraz's confirmation text, the order shown as Cancelled, or the
        cancellation form gone from the page (checked twice, so not mid-navigation)."""
        if self._cancel_done():
            return True
        if not self.cancel_submitted:
            return False
        for _ in range(2):
            if not self.b.js(_CANCEL_FORM_GONE_JS):
                return False
            time.sleep(1.5)
        return True

    def _pick_reason(self) -> str | None:
        """Choose a cancellation reason at random from Daraz's list; returns it."""
        picked = self.b.js(_NATIVE_REASON_JS)
        if picked:
            return picked
        if not self.b.js(_OPEN_REASON_JS):
            return None
        self.b.click('[data-agent-target="1"]')
        options: list[str] = []
        end = time.time() + 5
        while time.time() < end and not options:
            time.sleep(0.4)
            options = self.b.js(_REASON_OPTIONS_JS) or []
        if not options:
            return None
        index = random.randrange(len(options))
        self.b.click(f'[data-agent-option="{index}"]')
        time.sleep(0.8)
        return options[index] if self.b.js(_REASON_CHOSEN_JS) else None

    def _tick_policy(self) -> bool:
        state = self.b.js(_POLICY_JS)
        if state == "found":
            self.b.click('[data-agent-policy="1"]')
            time.sleep(0.5)
            state = self.b.js(_POLICY_JS)
        return state == "checked"

    def _submit_ready(self, seconds: float = 6) -> bool:
        end = time.time() + seconds
        while time.time() < end:
            if self.b.js(_SUBMIT_READY_JS):
                return True
            time.sleep(0.5)
        return False

    def cancel_order(self, order: dict[str, Any]) -> str:
        """Cancel an order on Daraz. Runs only after you set the order to Cancel in the app.
        Any step that doesn't look as expected is handed to you in the browser window."""
        number, title = order.get("order_number"), order.get("title") or ""
        self._open(self.orders_url, settle=4)
        index = self._find_order(number, title)
        if index is None:
            if number:
                self._open(f"https://my.daraz.com.bd/customer/order/view/?tradeOrderId={number}", 4)
            else:
                self.ctx.wait_for_user(
                    f"Couldn't find the order for '{title[:60]}' in your Daraz orders. Open it "
                    "in the browser window and click Cancel; the agent continues from there.",
                    lambda: bool(re.search(r"cancellation|reason", self.b.text(6000), re.I)),
                )
        else:
            self.b.click(f'[data-agent-manage="{index}"]')
            time.sleep(3)
            self.ensure_clear()

        page = self.b.text(6000)
        if self._cancel_done():
            return "This order was already cancelled on Daraz."
        if re.search(r"\b(shipped|out for delivery|delivered)\b", page, re.I) and not re.search(
            r"^\s*cancel\s*$", page, re.I | re.M
        ):
            raise AgentError(
                "Daraz shows this order as shipped or delivered, so it can't be cancelled any "
                "more. Refuse the parcel at the door or return it instead."
            )
        if not re.search(r"reason", page, re.I):  # not on the cancel form yet
            clicked = self._click_label(r"^cancel( item| order)?$")
            if not clicked:
                self.ctx.wait_for_user(
                    "Daraz shows no Cancel button for this order (it may already be packed). "
                    "Click Cancel in the browser window if it's there; the agent continues "
                    "from the cancellation form.",
                    lambda: bool(re.search(r"reason", self.b.text(6000), re.I)),
                )
            else:
                self.ctx.log(f"Clicked '{clicked}'.")
                time.sleep(3)

        reason = self._pick_reason()
        if reason:
            self.ctx.log(f"Cancellation reason: {reason}.")
        else:
            self.ctx.log("Couldn't choose a cancellation reason myself.", "warning")
        # Some reasons make "Additional Information" mandatory: always say what and why.
        if self.b.exists("textarea"):
            note = f"Please cancel my order for {title.strip()}."
            if reason:
                note += f" Reason: {reason}."
            if len(note) > 256:
                note = f"Please cancel my order for {title.strip()[:150]}..." + (
                    f" Reason: {reason}." if reason else ""
                )
            set_text(self.b, "textarea", note[:256])
            self.ctx.log(f"Additional information: {note[:256]}")
        if self._tick_policy():
            self.ctx.log("Accepted Daraz's cancellation policy.")
        else:
            self.ctx.log("Couldn't tick the cancellation policy box myself.", "warning")
        if self._submit_ready():
            submit = self._click_label(r"^submit$")
            if submit:
                self.cancel_submitted = True
                self.ctx.log(f"Clicked '{submit}'.")
        else:
            self.ctx.log("Daraz's SUBMIT button stayed disabled.", "warning")
        end = time.time() + 30
        while time.time() < end and not self._cancel_confirmed():
            time.sleep(1.5)
        if not self._cancel_confirmed():
            self.ctx.wait_for_user(
                "Finish the cancellation in the browser window (pick a reason, tick the policy "
                "box, submit). The agent sees when Daraz confirms it.",
                self._cancel_confirmed,
            )
        self.ctx.log("Daraz accepted the cancellation.")
        return self.b.text(1500)


# After SUBMIT: the order shows as Cancelled, or the cancellation form (its SUBMIT button and
# reason picker) has left the page.
_CANCEL_FORM_GONE_JS = r"""
if (document.readyState !== 'complete') return false;
const text = document.body.innerText;
if (/^\s*cancell?ed\s*$/im.test(text) || /cancellation (details|requested)/i.test(text))
  return true;
const submit = [...document.querySelectorAll('button, [role=button], a, div, span')]
  .some(e => __vis(e) && /^submit$/i.test((e.innerText || '').trim()));
return !submit && !/select (a |the )?reason|reason for cancell?ation/i.test(text);
"""

# Orders on "My Orders": each block that shows "Order #<number>", with its Manage link.
_ORDERS_JS = r"""
document.querySelectorAll('[data-agent-manage]')
  .forEach(e => e.removeAttribute('data-agent-manage'));
const heads = [...document.querySelectorAll('body *')].filter(e => __vis(e) &&
  e.children.length <= 2 && /order\s*#?\s*\d{6,}/i.test(e.innerText || '') &&
  (e.innerText || '').length < 80);
const out = [];
const seen = new Set();
heads.forEach(h => {
  const number = (h.innerText.match(/(\d{6,})/) || [])[1];
  if (!number || seen.has(number)) return;
  let box = h;
  for (let i = 0; i < 8 && box.parentElement; i++) {
    const up = box.parentElement;
    const nums = new Set((up.innerText.match(/order\s*#?\s*\d{6,}/gi) || [])
      .map(t => t.replace(/\D/g, '')));
    if (nums.size > 1) break;
    box = up;
  }
  seen.add(number);
  const i = out.length;
  const manage = [...box.querySelectorAll('a, button, [role=button], span, div')].find(e =>
    __vis(e) && /^(manage|view|details?|order details)$/i.test((e.innerText || '').trim()))
    || box.querySelector('a[href*="order/view"], a[href*="tradeOrderId"]') || h;
  manage.setAttribute('data-agent-manage', String(i));
  out.push({index: i, number, text: box.innerText.replace(/\s+/g, ' ').slice(0, 500)});
});
return out;
"""

# Daraz's reason dropdown ("Select a Reason") and its choices.
_OPEN_REASON_JS = r"""
document.querySelectorAll('[data-agent-target]')
  .forEach(e => e.removeAttribute('data-agent-target'));
const s = [...document.querySelectorAll(
  '.next-select.reason, .reason-col .next-select, [class*=reason] [class*=select]')]
  .find(e => __vis(e));
if (!s) return false;
s.setAttribute('data-agent-target', '1');
return true;
"""

_REASON_OPTIONS_JS = r"""
document.querySelectorAll('[data-agent-option]')
  .forEach(e => e.removeAttribute('data-agent-option'));
const opts = [...document.querySelectorAll(
  '[role=option], .next-menu-item, .next-select-menu-item, li')]
  .filter(e => __vis(e) && e.children.length <= 2 && (e.innerText || '').trim() &&
    !/select a reason/i.test(e.innerText) &&
    e.closest('.next-overlay-wrapper, .next-overlay-inner, [class*=menu], [role=listbox]'));
opts.forEach((e, i) => e.setAttribute('data-agent-option', String(i)));
return opts.map(e => e.innerText.trim());
"""

_REASON_CHOSEN_JS = r"""
const s = document.querySelector('.next-select.reason, .reason-col .next-select, select');
if (!s) return false;
return s.tagName === 'SELECT' ? !!s.value : !s.querySelector('.next-select-placeholder');
"""

# "I have read and accepted the Cancellation Policy": the text sits next to the box, not in it.
_POLICY_JS = r"""
document.querySelectorAll('[data-agent-policy]')
  .forEach(e => e.removeAttribute('data-agent-policy'));
for (const b of document.querySelectorAll('input[type=checkbox]')) {
  let el = b, text = '';
  for (let i = 0; i < 5 && el.parentElement; i++) {
    el = el.parentElement;
    text = (el.innerText || '').trim();
    if (text) break;
  }
  if (!/polic|accept/i.test(text)) continue;
  if (b.checked || b.getAttribute('aria-checked') === 'true') return 'checked';
  (b.closest('label') || b).setAttribute('data-agent-policy', '1');
  return 'found';
}
return 'none';
"""

# SUBMIT is greyed out (class "disabled") until reason, comment and policy box are done.
_SUBMIT_READY_JS = r"""
const b = [...document.querySelectorAll('button')]
  .find(e => /^submit$/i.test((e.innerText || '').trim()));
return !!b && !b.disabled && !/disabled/.test(String(b.className));
"""
