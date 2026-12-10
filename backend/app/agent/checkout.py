"""Checkout helper: type a value into a form field the way the page's framework accepts it.

Card numbers are never typed or stored.
"""

from __future__ import annotations

import contextlib
import json

from app.agent.browser import BrowserSession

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
