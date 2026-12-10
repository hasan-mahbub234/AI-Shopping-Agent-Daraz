"""Page helpers shared by the store adapters (Daraz).

Each JS snippet runs as the body of an async function (BrowserSession.js), where `__vis(e)`
tells whether an element is visible. Snippets that find something to click mark it with
data-agent-target="1"; the adapter then clicks '[data-agent-target="1"]'.
"""

from __future__ import annotations

import re

# Inside Google's sign-in page (a popup on Daraz): what to press
# next. Never types anything. Fill in the email to pick with `% json.dumps(email)`.
GOOGLE_WINDOW_JS = r"""
const want = (%s || '').toLowerCase();
const text = (document.body?.innerText || '').slice(0, 4000);
document.querySelectorAll('[data-agent-target]')
  .forEach(e => e.removeAttribute('data-agent-target'));
const mark = e => { e.setAttribute('data-agent-target', '1'); return true; };
if ([...document.querySelectorAll('input[type=password]')].some(__vis)) return 'password';
if (/couldn.t sign you in|may not be secure|verify it.s you|2-step/i.test(text)) return 'blocked';
// A Continue / Allow button (e.g. "You're signing back in to …") comes first: that page also
// shows your email, and clicking the email there does nothing.
const btn = [...document.querySelectorAll('button, [role=button]')].find(b => __vis(b) &&
  /^(continue|allow|confirm|next)\b/i.test((b.innerText || '').trim()) &&
  !/another|different|cancel/i.test(b.innerText || ''));
if (btn) return mark(btn) && 'continue';
const accounts = [...document.querySelectorAll('[data-identifier], [data-email]')].filter(__vis);
let acc = accounts.find(e => ((e.getAttribute('data-identifier') || e.getAttribute('data-email'))
  || '').toLowerCase() === want);
if (!acc && want) acc = [...document.querySelectorAll('div, li')].filter(__vis)
  .find(e => (e.innerText || '').trim().toLowerCase() === want);
if (!acc && accounts.length === 1) acc = accounts[0];
if (acc) return mark(acc.closest('[role=link], li, [jsname]') || acc) && 'account';
if (accounts.length > 1) return 'choose';
return 'waiting';
"""

# Some buttons are styled divs: find the smallest visible element whose label matches the
# regex (`% json.dumps(pattern)`), preferring a clickable ancestor close by. Returns its label.
LABEL_JS = r"""
const re = new RegExp(%s, 'i');
document.querySelectorAll('[data-agent-target]')
  .forEach(e => e.removeAttribute('data-agent-target'));
const els = [...document.querySelectorAll('body *')].filter(e => __vis(e) &&
  re.test((e.innerText || '').trim().replace(/\s+/g, ' ')) && (e.innerText || '').length < 60);
els.sort((a, b) => a.innerText.length - b.innerText.length ||
  a.querySelectorAll('*').length - b.querySelectorAll('*').length);
const el = els[0];
if (!el) return null;
const target = el.closest('button, a, [role=button], [class*=button], [class*=btn]') || el;
if (target.disabled || /disabled/.test(String(target.className))) return null;
target.setAttribute('data-agent-target', '1');
return el.innerText.trim();
"""

# A selectable tile (payment method, address label): mark the nearest clickable box around
# the smallest element whose text matches the regex. Returns the matched text.
CLICK_TILE_JS = r"""
const re = new RegExp(%s, 'i');
document.querySelectorAll('[data-agent-target]')
  .forEach(e => e.removeAttribute('data-agent-target'));
const els = [...document.querySelectorAll('div, li, label, span, button, a')]
  .filter(e => __vis(e) && re.test((e.innerText || '').trim()) && (e.innerText || '').length < 120);
// The smallest matching element is the tile's label; click its nearest clickable box.
els.sort((a, b) => a.innerText.length - b.innerText.length);
const el = els[0];
if (!el) return null;
(el.closest('[class*=item], [class*=method], [class*=channel], li, label, button') || el)
  .setAttribute('data-agent-target', '1');
return el.innerText.trim().slice(0, 60);
"""

# A cancellation form whose reason is a plain <select>: pick a random reason.
NATIVE_REASON_JS = r"""
const sel = [...document.querySelectorAll('select')].find(s => __vis(s));
if (!sel) return null;
const opts = [...sel.options].filter(o => o.value && !/select|choose/i.test(o.text));
const o = opts[Math.floor(Math.random() * opts.length)];
if (!o) return null;
sel.value = o.value;
sel.dispatchEvent(new Event('input', {bubbles: true}));
sel.dispatchEvent(new Event('change', {bubbles: true}));
return o.text.trim();
"""

# Page text that means a cancellation went through.
CANCEL_DONE = (
    r"cancell?ation (request )?(has been |was )?(submitted|successful|received|requested|"
    r"complete)|(order|item) (has been |was )?cancell?ed|cancell?ed successfully|"
    r"status:?\s*cancell?ed|cancellation in progress"
)


def norm(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (text or "").lower())


def best_option(wanted: str, options: list[str]) -> int | None:
    """Index of the option matching `wanted` (exact, then contained, then most words)."""
    w = norm(wanted)
    if not w:
        return None
    normed = [norm(o) for o in options]
    for i, o in enumerate(normed):
        if o == w:
            return i
    for i, o in enumerate(normed):
        if o and (o.startswith(w) or w.startswith(o)):
            return i
    for i, o in enumerate(normed):
        if o and (w in o or o in w):
            return i
    words = set(re.findall(r"[a-z0-9]+", wanted.lower()))
    scored = [
        (len(words & set(re.findall(r"[a-z0-9]+", o.lower()))), i) for i, o in enumerate(options)
    ]
    best = max(scored, default=(0, None))
    return best[1] if best[0] else None
