# AI Shopping Agent

Describe a product, pick a store (Amazon, Etsy, ClearLidz, Daraz), and an AI agent drives a real Chrome
browser (SeleniumBase CDP mode) to find the best match, choose options, add it to the cart and go
to checkout. **It stops there and waits for you to approve** before placing the order.

```
frontend/  Next.js 16 + Tailwind 4    -> http://localhost:3000
backend/   FastAPI + SQLAlchemy (asyncpg) + SeleniumBase, managed with uv -> http://localhost:8000
```

## Run

Postgres must be reachable at `DATABASE_URL` (in `backend/.env`). Tables are created on startup:
`agent_shopping_tasks`, `agent_shopping_task_events`, `agent_addresses` and `agent_chat_sessions`. Other tables in the database are not
touched.

```bash
# backend
cd backend
uv sync
uv run uvicorn app.main:app --reload --port 8000

# frontend (second terminal)
cd frontend
npm install
npm run dev
```

Open http://localhost:3000.

## First run: sign in once

The agent uses a persistent Chrome profile at `backend/storage/chrome-profile`, so your logins
stick. Keep `HEADLESS=false`. The first time the agent reaches a sign-in page or a "verify you're
human" check, the task shows **Needs you**. Do it in the Chrome window, and the agent continues by
itself (or click **I've done it, continue**). The agent never tries to solve CAPTCHAs.

### Shop with a Google account that's signed in to your Chrome

Set the debug port in `backend/.env`:

```bash
CHROME_DEBUG_PORT=9222
```

Then pick the account on the app's **Account** page (`/account`). It lists the Google accounts
signed in to your Chrome profiles; the choice is saved in the database, not in `.env`. When you
give the agent a task, it opens the Chrome profile signed in with that account, then closes it
again when the task ends. Pick another account and the next task uses it. Your saved addresses
use that account's email too, and switch with it.

Chrome (136 and later) does not allow remote control of profiles in its normal folder, as
protection against cookie theft. So the first time, the agent copies that profile to
`~/.config/ai-shopping-chrome/accounts/<email>` (logins included) and uses the copy from then
on. Logins you make in the agent's window stay in the copy. To refresh it from your normal
profile, delete that folder. While the agent's window is open, other programs on this computer
could control it, so use it only for shopping.

With **None** picked on the Account page, it uses `CHROME_AGENT_PROFILE` (open it with
`backend/scripts/open-chrome.sh`). Without `CHROME_DEBUG_PORT`, the agent uses its own Chrome
profile in `backend/storage/chrome-profile`.

For orders to go through without manual steps, save a default **shipping address and payment
method** in each store account. The agent never types card details.

## Chat with the assistant (home page)

The home page is a chat. Tell the assistant what you want by typing, speaking (mic button) or
sending a photo (camera button, or paste an image). It asks short follow-up questions, one at
a time (model, color, size, budget, store), with tap-to-answer suggestions. As soon as it has
the details, it starts searching by itself (no extra "start" step). Your approval is still
needed before anything is bought. The
chat shows its live progress, and when the order is at checkout, a **Review and approve**
button takes you to the final approval.

- **Voice replies:** the assistant reads its answers aloud (OpenAI TTS, `TTS_MODEL` and
  `TTS_VOICE`, falling back to the browser's voice). When you speak to it, it always answers
  out loud.
- **Talk mode:** hands-free. It listens, stops by itself when you pause, replies out loud, then
  listens again. It turns off after the task starts, or if you stay silent for 8 seconds.
- **Ship to:** pick the saved address in the chat toolbar.

The chat is kept between visits. **New chat** starts over.

## Quick form (/quick)

When you already know exactly what you want, the quick form starts the agent with no
questions. It offers three ways to ask:

- **Type:** write the product name.
- **Speak:** record yourself, e.g. "two black USB-C cables on Amazon under fifteen dollars".
  Whisper (`WHISPER_MODEL`) transcribes it, and the LLM extracts the product, details,
  quantity, max price and store.
- **Photo:** upload or drop a picture. The vision model (`VISION_MODEL`) turns it into search
  words, then compares your photo with the result images to pick the same product or the
  closest one.

Voice and photo need `OPENAI_API_KEY`.

## Addresses and payment

- Save shipping and billing addresses at **/addresses**. A clearly fake dummy address is
  preloaded. The agent types the selected address into the checkout form, using the fields'
  standard `autocomplete` hints. Amazon and Daraz are the exception: they ship to the address
  saved in your Amazon or Daraz account (Daraz: filled once from your address if missing).
- **Payment priority:** Google Pay first, then Stripe. Amazon falls back to your saved account
  payment. If neither is offered, the approval screen says so and lists what the checkout
  does offer.
- **Daraz** has no Google Pay or Stripe. When Daraz shows its sign-in form, the agent clicks
  **Google**; in Chrome's own "Sign in to daraz.com.bd with google.com" dialog it picks the
  account picked on the Account page. It never types a password: if Google asks for one or
  for a check, you finish it. Daraz ships to the address saved in your Daraz account; if there
  is none, the agent fills Daraz's form once from your selected **Bangladesh** address
  (State = Region, City = City, Area = Area, e.g. Chattogram / Chattogram Sadar / GEC) and
  saves it. The agent uses **Buy Now**, so
  only this item is checked out, not other things in your Daraz cart. Daraz orders are paid
  with **Cash on Delivery only**: before asking you, it clicks *Proceed to Pay* (that only
  opens Daraz's payment page) and selects Cash on Delivery.
  Then it clicks *Confirm Order* right away, **without the Approve step** (you pay the courier
  at the door). Set `DARAZ_COD_WITHOUT_APPROVAL=false` in `.env` to approve Daraz orders too. If Cash on Delivery isn't offered, it stops and orders nothing; it never uses bKash,
  cards or other methods. If your selected address isn't in Bangladesh, it uses your Bangladesh
  address. Prices and budgets are in Taka.
- **Daraz product choice:** the agent reads Daraz's best-match and lowest-price results and
  keeps only the product you asked for: the same brand, model and variant when you name them
  (no other models, look-alikes or accessories). Then it compares them like a shopper:
  listings rated badly (below 3.5 stars from 5+ ratings, `DARAZ_BAD_RATING`) and suspiciously
  cheap ones (under half the usual price) are skipped; the rest are weighed by rating, trusted
  more the more people rated it (500 ratings at 4.2 beat 10 at 4.7), number sold, and price
  (10% more costs about 0.1 star). If no listing has ratings yet, it takes the cheapest one.
  The log lists the cheapest matches with their ratings and says why it chose.
- Card numbers are never stored or typed by the agent. After you approve, it clicks Google
  Pay or Stripe, and you confirm in that provider's own window. Its sign-in and confirmation are
  the provider's security step.

## How a task runs

1. **Search** on the chosen site.
2. **Choose:** the LLM picks the best result for your request, details and max price.
3. **Add to cart:** the LLM picks the variant (size, color, model) from your details, and the
   agent checks the real price against your max.
4. **Checkout:** the agent opens checkout, fills your address, finds the payment method
   (Google Pay, then Stripe), and the LLM summarises items, total, address and any problems.
5. **Approval:** you approve or reject in the UI (expires after `APPROVAL_TTL_MINUTES`).
6. **Place order:** only after you approve. If payment or address is missing, it hands over to
   you in the browser.

One order at a time, with no queue: orders share one Chrome window and one store cart. While an order is in progress (including while it waits for your approval), a new request is turned down with a message saying what to finish first. In the chat, your new order stays ready, and you tap **Start** when the first one is done.

> **Your whole cart is ordered.** If your Amazon or Etsy cart already holds other items, they'll
> be in the checkout too. The approval summary lists every item, so check it.

## Configuration (`backend/.env`)

| Key | Default | |
|---|---|---|
| `DATABASE_URL` | – | `postgresql+asyncpg://…` |
| `OPENAI_API_KEY` / `OPENAI_BASE_URL` / `LLM_MODEL` | – / OpenAI / `gpt-4o-mini` | Any OpenAI-compatible API. Blank key = keyword heuristics |
| `WHISPER_MODEL` / `VISION_MODEL` / `TTS_MODEL` / `TTS_VOICE` | `whisper-1` / `gpt-4o-mini` / `tts-1` / `alloy` | Voice in, photos, voice out |
| `CHROME_DEBUG_PORT` / `CHROME_DEBUG_HOST` | – / `127.0.0.1` | Use a Chrome you opened (see above) instead of launching one |
| `CHROME_AGENT_PROFILE` | `~/.config/ai-shopping-chrome` | Folder for the agent's Chrome profiles |
| `HEADLESS` | `false` | Keep false so you can sign in and solve checks |
| `APPROVAL_TTL_MINUTES` | `15` | How long an order waits for approval |
| `HUMAN_WAIT_MINUTES` | `10` | How long the agent waits for you in the browser |
| `AMAZON_BASE_URL`, `ETSY_BASE_URL`, `CLEARLIDZ_BASE_URL`, `DARAZ_BASE_URL` | `.com` sites, `daraz.com.bd` | e.g. `https://www.amazon.co.uk`, `https://www.daraz.pk` |
| `STORAGE_ROOT` | `./storage` | Chrome profile and screenshots |
| `CORS_ORIGINS` | `["http://localhost:3000"]` | |

## API

| | |
|---|---|
| `GET /api/v1/sites` | Supported stores |
| `POST /api/v1/tasks` | `{query, site, quantity, max_price?, notes?, address_id?}` |
| `POST /api/v1/tasks/voice` | multipart: `audio`, `site`, optional `quantity`, `max_price`, `address_id` |
| `POST /api/v1/tasks/image` | multipart: `image`, `site`, optional `notes`, `quantity`, `max_price`, `address_id` |
| `GET/POST /api/v1/addresses`, `PUT/DELETE /api/v1/addresses/{id}`, `POST …/{id}/default` | Address book |
| `POST /api/v1/chats`, `GET /api/v1/chats/{id}` | Start a chat (`{site, address_id?}`), read it |
| `POST /api/v1/chats/{id}/messages` | multipart: `text`, `audio` and/or `image`, optional `site`, `address_id`. Returns the chat with the reply; starts the task when you confirm |
| `POST /api/v1/speech` | `{text}` -> MP3 |
| `GET /api/v1/tasks`, `GET /api/v1/tasks/{id}` | List tasks, or one task with its activity log |
| `POST /api/v1/tasks/{id}/approve` · `reject` · `cancel` · `resume` | Control a running task |
| `DELETE /api/v1/tasks/history` | Delete finished tasks and their screenshots from the app (the **Delete history** button). Running tasks stay; nothing changes on the stores |
| `GET /api/v1/tasks/{id}/screenshot` | Latest browser screenshot |

## Adding a store

Write a `SiteAdapter` in `backend/app/agent/sites/` (`search`, `add_to_cart`, `go_to_checkout`,
`is_order_confirmed`, optional `blocker`) and register it in `sites/__init__.py`. Any other
Shopify store only needs a subclass of `ShopifyAdapter` (see `ClearlidzAdapter`). `daraz.py`
shows a store that needs sign-in and pays with Cash on Delivery.

## Tests

```bash
cd backend && uv run pytest && uv run ruff check app
cd frontend && npm run lint && npx tsc --noEmit
```
