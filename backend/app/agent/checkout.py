"""Generic checkout helpers: fill the shipping/billing address and find payment options.

Card numbers are never typed or stored. Payment goes through a wallet (Google Pay) or a
provider's own page/fields (Stripe), which you confirm yourself.
"""

from __future__ import annotations

import contextlib
import json
import time
from typing import Any

from app.agent.browser import BrowserSession

COUNTRY_NAMES = {
    "US": "United States",
    "CA": "Canada",
    "GB": "United Kingdom",
    "AU": "Australia",
    "DE": "Germany",
    "FR": "France",
    "IN": "India",
    "BD": "Bangladesh",
    "NL": "Netherlands",
    "IE": "Ireland",
    "NZ": "New Zealand",
}

# Marks every address field on the page with data-agent-field="<key>". Autocomplete hints
# (the standard way checkouts label fields) win; names/ids/labels are the fallback.
_SCAN_JS = r"""
const KEYS = [
  ['email',       /(^|\s)email$/,                      /e-?mail/],
  ['country',     /(^|\s)country(-name)?$/,            /country/],
  ['first_name',  /given-name$/,                       /first.?name|fname|given/],
  ['last_name',   /family-name$/,                      /last.?name|lname|surname|family/],
  ['line2',       /address-line2$/,                    /address.?2|address.?line.?2|apartment|suite|apt/],
  ['line1',       /address-line1$|street-address$/,    /address.?1|address.?line.?1|street|^address$/],
  ['city',        /address-level2$/,                   /city|town|locality/],
  ['state',       /address-level1$/,                   /state|province|region|zone/],
  ['postal_code', /postal-code$/,                      /zip|postal|postcode/],
  ['phone',       /(^|\s)tel(-national)?$/,            /phone|mobile|^tel/],
  ['full_name',   /(^|\s)name$/,                       /^(full.?)?name$/],
];
document.querySelectorAll('[data-agent-field]').forEach(e => e.removeAttribute('data-agent-field'));
const els = [...document.querySelectorAll('input, select')].filter(e =>
  __vis(e) && !e.disabled && !e.readOnly &&
  (e.tagName === 'SELECT' || ['text', 'email', 'tel', 'search', ''].includes(e.type)) &&
  !(e.id || '').startsWith('autofill_') && !(e.name || '').endsWith('_capture'));
const found = {};
for (const e of els) {
  const ac = (e.getAttribute('autocomplete') || '').toLowerCase();
  const label = (e.id && document.querySelector(`label[for="${CSS.escape(e.id)}"]`)?.innerText) ||
    e.getAttribute('aria-label') || e.placeholder || '';
  const words = [e.name, e.id, label].map(x => (x || '').toLowerCase().trim());
  let key = KEYS.find(([k, acRe]) => ac && acRe.test(ac))?.[0];
  if (!key) key = KEYS.find(([k, _, re]) => words.some(w => w && re.test(w)))?.[0];
  if (!key || found[key]) continue;
  e.setAttribute('data-agent-field', key);
  found[key] = {sel: `[data-agent-field="${key}"]`, tag: e.tagName, value: e.value || ''};
}
return found;
"""

_PAYMENT_JS = r"""
document.querySelectorAll('[data-agent-pay]').forEach(e => e.removeAttribute('data-agent-pay'));
const text = e => [e.getAttribute('aria-label'), e.getAttribute('title'), e.innerText]
  .filter(Boolean).join(' ').replace(/\s+/g, ' ').trim();
const labelOf = r => ((r.id && document.querySelector(`label[for="${CSS.escape(r.id)}"]`)?.innerText)
  || r.closest('label')?.innerText || r.getAttribute('aria-label') || r.value || '')
  .replace(/\s+/g, ' ').trim();
const mark = (el, key, kind) => {
  el.setAttribute('data-agent-pay', key);
  return {selector: `[data-agent-pay="${key}"]`, kind, label: (kind === 'radio' ? labelOf(el) : text(el) || el.title || '').slice(0, 60)};
};
const frames = [...document.querySelectorAll('iframe')];
const clickables = [...document.querySelectorAll('button, [role=button], a, gpay-button, .gpay-button')];
const radios = [...document.querySelectorAll('input[type=radio]')];
const out = {google_pay: null, stripe: null, options: []};

// 1) Google Pay: wallet iframe/button (express checkout) or a payment radio option
let el = frames.find(f => __vis(f) && (/google pay/i.test(f.title || '') ||
  /GOOGLE_PAY/i.test(f.name || '') || /pay\.google\.com/.test(f.src || '')));
if (el) out.google_pay = mark(el, 'google_pay', 'iframe');
if (!out.google_pay) {
  el = clickables.find(e => __vis(e) && /google ?pay|\bg ?pay\b/i.test(text(e)));
  if (el) out.google_pay = mark(el, 'google_pay', 'button');
}
if (!out.google_pay) {
  el = radios.find(r => /google ?pay/i.test(labelOf(r)));
  if (el) out.google_pay = mark(el, 'google_pay', 'radio');
}

// 2) Stripe: Stripe Elements / Payment Request / Link / hosted Checkout
el = frames.find(f => __vis(f) && (/js\.stripe\.com|checkout\.stripe\.com/.test(f.src || '') ||
  /__privateStripe/i.test(f.name || '')));
if (el) out.stripe = mark(el, 'stripe', 'iframe');
if (!out.stripe) {
  el = clickables.find(e => __vis(e) && (/pay with link|stripe/i.test(text(e)) ||
    /checkout\.stripe\.com/.test(e.getAttribute('href') || '')));
  if (el) out.stripe = mark(el, 'stripe', 'button');
}
if (!out.stripe) {
  el = radios.find(r => /stripe/i.test(labelOf(r)));
  if (el) out.stripe = mark(el, 'stripe', 'radio');
}

// Everything else on offer, for your information
const seen = new Set();
radios.filter(r => /pay|card|klarna|affirm|afterpay/i.test(labelOf(r) + ' ' + r.name))
  .forEach(r => seen.add(labelOf(r).split(/\n|•/)[0].trim().slice(0, 40)));
frames.filter(f => /^pay with /i.test(f.title || ''))
  .forEach(f => seen.add(f.title.replace(/^pay with /i, '').trim()));
document.querySelectorAll('[aria-label^="Pay with" i]')
  .forEach(e => seen.add(e.getAttribute('aria-label').replace(/^pay with /i, '').trim()));
out.options = [...seen].filter(Boolean);
return out;
"""


def _address_value(addr: dict[str, Any], key: str) -> str:
    if key == "full_name":
        return f"{addr.get('first_name', '')} {addr.get('last_name', '')}".strip()
    if key == "country":
        code = (addr.get("country") or "").upper()
        return COUNTRY_NAMES.get(code, code)
    return str(addr.get(key) or "")


def _set_select(b: BrowserSession, sel: str, wanted: list[str]) -> bool:
    return bool(
        b.js(
            f"""
            const s = document.querySelector({json.dumps(sel)});
            const want = {json.dumps([w.lower() for w in wanted if w])};
            const o = [...s.options].find(o => want.includes(o.value.toLowerCase()) ||
              want.includes(o.text.trim().toLowerCase()));
            if (!o) return false;
            const setter = Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, 'value').set;
            setter.call(s, o.value);
            s.dispatchEvent(new Event('input', {{bubbles: true}}));
            s.dispatchEvent(new Event('change', {{bubbles: true}}));
            return true;
            """
        )
    )


_SET_JS = """
const e = document.querySelector(%s);
if (!e) return null;
const proto = e.tagName === 'TEXTAREA' ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
const setter = Object.getOwnPropertyDescriptor(proto, 'value').set;
e.focus();
setter.call(e, %s);  // native setter, so React/Vue see the change
e.dispatchEvent(new Event('input', {bubbles: true}));
e.dispatchEvent(new Event('change', {bubbles: true}));
e.blur();
await new Promise(r => setTimeout(r, 60));  // let the framework re-render
return document.querySelector(%s)?.value ?? null;
"""


def set_text(b: BrowserSession, sel: str, value: str) -> str:
    """Set the value in one step (fast). If the page rejects it, type it like a person."""
    q = json.dumps(sel)
    current = b.js(_SET_JS % (q, json.dumps(value), q)) or ""
    if current.replace(" ", "") == value.replace(" ", ""):
        return current
    b.js(
        f"""const e = document.querySelector({q}); if (e) {{
        const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set;
        e.focus(); setter.call(e, ''); e.dispatchEvent(new Event('input', {{bubbles: true}})); }}"""
    )
    with contextlib.suppress(Exception):
        b.sb.type(sel, value)
    return (
        b.js(
            f"""const e = document.querySelector({q}); if (!e) return null;
            e.dispatchEvent(new Event('change', {{bubbles: true}})); e.blur(); return e.value;"""
        )
        or ""
    )


ORDER = [
    "email",
    "first_name",
    "last_name",
    "full_name",
    "line1",
    "line2",
    "city",
    "state",
    "postal_code",
    "phone",
]


def fill_address(b: BrowserSession, addr: dict[str, Any]) -> dict[str, Any]:
    """Fill every address field found. Returns {"filled": [...], "not_found": [...]}."""
    fields = b.js(_SCAN_JS) or {}
    filled: list[str] = []
    # Country first: changing it re-renders the form (state list, postal-code label, ...).
    if "country" in fields and addr.get("country"):
        f = fields["country"]
        code = addr["country"].upper()
        ok = (
            _set_select(b, f["sel"], [code, COUNTRY_NAMES.get(code, "")])
            if f["tag"] == "SELECT"
            else bool(set_text(b, f["sel"], _address_value(addr, "country")))
        )
        if ok:
            filled.append("country")
            time.sleep(0.8)  # the form re-renders for the new country (state list, labels)
            fields = b.js(_SCAN_JS) or {}

    for key in ORDER:
        value = _address_value(addr, key)
        f = fields.get(key)
        if not value or not f:
            continue
        if key == "full_name" and ("first_name" in fields or "last_name" in fields):
            continue
        if f["tag"] == "SELECT":
            ok = _set_select(b, f["sel"], [value])
        else:
            ok = bool(set_text(b, f["sel"], value))
        if ok:
            filled.append(key)
        if key == "line1":
            # Close any address-autocomplete pop-up before the next field.
            b.js("document.activeElement && document.activeElement.blur()")
            time.sleep(0.2)

    wanted = {"email", "line1", "city", "postal_code"}
    if "first_name" not in fields and "full_name" not in fields:
        wanted.add("first_name")
    return {"filled": filled, "not_found": sorted(wanted - set(filled))}


def detect_payment(b: BrowserSession) -> dict[str, Any]:
    """{"google_pay": {...}|None, "stripe": {...}|None, "options": [labels]}"""
    return b.js(_PAYMENT_JS) or {"google_pay": None, "stripe": None, "options": []}
