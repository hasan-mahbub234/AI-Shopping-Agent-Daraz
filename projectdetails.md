# AI Shopping Agent: project details

You tell an assistant what you want to buy, by typing, speaking or showing a photo. An AI agent
then drives a real Chrome browser on Amazon, Etsy, ClearLidz or Daraz. It finds the product, picks the
right variant, fills the cart and the checkout form, and stops. **It places the order only after
you approve it.**

This document explains what the system does, how it is built and why it is built that way. For
setup and run instructions, see [README.md](README.md).

---

## 1. What it does

| Feature | Details |
|---|---|
| **Chat assistant** (home page) | Asks short follow-up questions one at a time (model, color, size, budget, store) with tap-to-answer suggestions, then starts searching right away once the details are complete. Shows live progress and announces when the order is ready for approval. |
| **Voice** | Speak instead of typing (Whisper speech-to-text). Replies can be read aloud (OpenAI TTS, falling back to the browser's voice). **Talk mode** is hands-free: it listens, stops when you pause, answers aloud and listens again. |
| **Photo search** | Send a product photo. A vision model turns it into search words, then compares your photo with the result thumbnails to pick the same product or the closest match. |
| **Quick form** (`/quick`) | Type, speak or upload a photo and start immediately, with no questions. |
| **Stores** | Amazon, Etsy, ClearLidz (Shopify), Daraz (Bangladesh; Cash on Delivery only, placed without the Approve step). New Shopify stores need only a small subclass. |
| **Smart selection** | The LLM picks the best search result and the right variant (size, color, model) and respects your max price. Keyword heuristics take over when no API key is set. |
| **Checkout autofill** | Fills shipping and billing details from your saved address book using the form fields' standard `autocomplete` hints. |
| **Payment detection** | Looks for **Google Pay first, then Stripe**. Amazon falls back to the account's saved payment method. |
| **Human approval** | The checkout page is summarised by the LLM (items, total, address, problems) with a screenshot. You approve or reject within a time limit. |
| **Your signed-in Chrome** | Optionally shop as a Google account that is already signed in to your Chrome, picked on the **Account** page (`/account`, stored in the database). |
| **Address book** (`/addresses`) | Add, edit and delete addresses, and pick a default. A clearly fake dummy address is preloaded for testing. |

### What it deliberately does **not** do

- **No purchase without you.** The order button is clicked only after you approve in the app,
  and the approval expires after 15 minutes.
- **No card numbers.** The agent never stores or types card details. Wallet payments are
  confirmed by you in the provider's own window (Google Pay or Stripe).
- **No CAPTCHA solving or bot-detection evasion.** When a site shows a check or a sign-in page,
  the task pauses with **Needs you** and continues once you've dealt with it in the browser.
  Hard blocks (e.g. Etsy's "access restricted") fail fast with a clear message.
- **No queue.** One order at a time (see §6).

---

## 2. Technology

| Layer | Stack |
|---|---|
| Frontend | Next.js 16 (App Router), React 19, Tailwind CSS 4, TypeScript |
| Backend API | FastAPI, Pydantic v2, managed with **uv** |
| Database | PostgreSQL via **SQLAlchemy 2 (async) + asyncpg** |
| Browser automation | **SeleniumBase CDP mode** (Chrome DevTools Protocol, no WebDriver) |
| AI | Any OpenAI-compatible API: `gpt-4o-mini` (reasoning and vision), `whisper-1` (speech-to-text), `tts-1` (text-to-speech) |
| Tooling | pytest + pytest-asyncio, ruff, ESLint |

---

## 3. Architecture

### 3.1 Overview

```mermaid
flowchart LR
    subgraph Browser["Your browser"]
        UI["Next.js app<br/>Chat · Quick form · Task page · Addresses"]
    end

    subgraph Backend["FastAPI backend"]
        API["REST API<br/>/chats · /tasks · /addresses · /speech"]
        CHAT["ChatBrain<br/>follow-up questions"]
        RUN["TaskRunner<br/>1 worker thread"]
        BRAIN["ShoppingBrain / MediaBrain<br/>LLM decisions, vision, voice"]
        AD["Site adapters<br/>Amazon · Etsy · Shopify"]
        BS["BrowserSession<br/>SeleniumBase CDP"]
    end

    DB[("PostgreSQL")]
    LLM["OpenAI-compatible API"]
    CH["Chrome<br/>(agent profile or your signed-in copy)"]
    SHOP["Amazon / Etsy / ClearLidz / Daraz"]

    UI -- "HTTP + polling" --> API
    API --> CHAT --> BRAIN
    API -- "submit task" --> RUN
    RUN --> AD --> BS -- "CDP" --> CH -- "HTTPS" --> SHOP
    RUN --> BRAIN
    BRAIN --> LLM
    API <--> DB
    RUN -- "status, events, screenshots" --> DB
```

The system has three parts:

1. **Frontend:** a thin client. It never talks to the stores or the LLM directly. It sends
   requests to the API and polls task state every 2.5–3 seconds.
2. **API layer** (`backend/app/api`): validates input, turns voice and photos into text, runs the
   chat, writes to the database and hands tasks to the runner.
3. **Agent layer** (`backend/app/agent`): a single worker thread that owns the browser and
   performs the shopping steps.

### 3.2 Backend layout

```
backend/app/
├── main.py              FastAPI app, lifespan (DB init, runner start/stop), /health
├── config.py            Settings from backend/.env (pydantic-settings)
├── db.py                Async engine, session, create_all + light column migrations
├── models.py            ShoppingTask, TaskEvent, Address, ChatSession (+ status enum)
├── schemas.py           Request/response models
├── api/
│   ├── tasks.py         Create (text/voice/photo), list, detail, approve/reject/cancel/resume,
│   │                    screenshot, "one order at a time" check
│   ├── chat.py          Chat sessions, messages (text/voice/photo), text-to-speech
│   └── addresses.py     Address book CRUD + default
└── agent/
    ├── runner.py        TaskRunner: worker thread, the task pipeline, approval and human waits
    ├── browser.py       BrowserSession: start/attach Chrome, JS, clicks, screenshots, watchdog
    ├── chrome_profiles.py  Find the Chrome profile for an email, copy it for the agent
    ├── llm.py           ShoppingBrain (choose product/variant, summarise checkout),
    │                    MediaBrain (Whisper, TTS, photo description, visual matching)
    ├── chat.py          ChatBrain: the assistant's questions, draft order, confirm and start
    ├── checkout.py      Generic address autofill + payment-option detection (JS)
    ├── types.py         Product, errors (AgentError, TaskCancelled, BrowserLost, …)
    └── sites/
        ├── base.py      SiteAdapter: shared flow (blockers, price guard, fill, pay, confirm)
        ├── amazon.py    Amazon search, options, add to cart, checkout
        ├── etsy.py      Etsy search, options, personalization check, checkout
        ├── shopify.py   ShopifyAdapter (JSON endpoints) + ClearlidzAdapter
        └── daraz.py     Daraz: JSON search, named options, Buy Now, Cash on Delivery
```

### 3.3 Frontend layout

```
frontend/src/
├── app/
│   ├── page.tsx            Home: Chat + recent purchases
│   ├── quick/page.tsx      Quick form
│   ├── tasks/[id]/page.tsx Task page (progress, approval, screenshot, activity log)
│   └── addresses/page.tsx  Address book
├── components/
│   ├── Chat.tsx            Chat UI, quick replies, confirm card, live task card, voice controls
│   ├── NewTaskForm.tsx     Quick form (Type / Speak / Photo)
│   ├── TaskView.tsx        Task detail + ApprovalPanel
│   ├── TaskList.tsx        Recent purchases (shows why a task is waiting)
│   ├── AddressBook.tsx, PhotoPicker.tsx, VoiceRecorder.tsx, StatusBadge.tsx
└── lib/
    ├── api.ts              Typed API client
    ├── usePoll.ts          Poll until a condition is met
    ├── useVoiceInput.ts    Microphone with silence detection (auto-stop)
    └── speech.ts           Play TTS replies, fall back to the browser's voice
```

---

## 4. How an order flows

### 4.1 From conversation to task

```mermaid
sequenceDiagram
    actor U as You
    participant FE as Chat (Next.js)
    participant API as /chats API
    participant CB as ChatBrain (LLM)
    participant R as TaskRunner

    U->>FE: "I need a phone case" (text / voice / photo)
    FE->>API: POST /chats/{id}/messages
    Note over API: voice → Whisper transcript<br/>photo → vision description
    API->>CB: history + current draft
    CB-->>API: reply, action = ask, draft
    API-->>FE: "Which phone model?" + quick replies
    U->>FE: "iPhone 15, black, under $20"
    FE->>API: message
    API->>CB: …
    CB-->>API: action = start ("Searching Amazon for … now")
    Note over API: no extra confirmation step<br/>refused if another order is in progress<br/>same order never started twice by accident
    API->>R: create ShoppingTask, submit
    API-->>FE: reply + task_id → live task card
```

The assistant keeps a **draft** (`query`, `notes`, `quantity`, `max_price`, `site`) that the LLM
updates every turn. Some rules are enforced **in code, not left to the model**:

- The task starts as soon as the details are complete. Your approval of the final purchase is
  the confirmation step.
- The same order is never started twice by accident (e.g. by asking "what happened?"). Repeating
  an order needs an explicit "yes" to "Want me to order it again?".
- The assistant is told the progress of its running task, so it can explain delays.

### 4.2 The shopping pipeline (worker thread)

```mermaid
flowchart TD
    A[queued] --> B[searching<br/>open store, search]
    B --> C[selecting<br/>LLM or photo match picks a result]
    C --> D[adding_to_cart<br/>LLM picks variant, price guard]
    D --> E[checkout<br/>open checkout]
    E --> F[filling_details<br/>autofill address, detect payment]
    F --> G[awaiting_approval<br/>LLM summary + screenshot]
    G -- you approve --> H[placing_order<br/>Google Pay / Stripe / place button]
    G -- you reject / TTL expires --> X[rejected]
    H --> I[completed]

    B & C & D & E & F & H -. "sign-in, CAPTCHA,<br/>wallet confirmation" .-> N[needs_user<br/>you act in Chrome]
    N -. resolved .-> B
    B & C & D & E & F & H -. error / browser closed .-> Z[failed]
    A & B & C & D & E & F & G -. cancel .-> Y[cancelled]
```

Each step writes its **status, a human-readable message and events** (the activity log) to the
database, and saves screenshots at key points. The UI simply polls these.

**Human-in-the-loop** works through events on a per-task `TaskControl`:

- `needs_user`: the worker waits (up to `HUMAN_WAIT_MINUTES`) and re-checks the page. It
  continues by itself once the blocker is gone, or when you click **I've done it, continue**.
- `awaiting_approval`: the worker blocks until you approve or reject, or until
  `APPROVAL_TTL_MINUTES` runs out.
- Cancellation is checked between steps.

### 4.3 Payment step

```mermaid
flowchart LR
    S[Checkout page] --> G{Google Pay<br/>button/iframe?}
    G -- yes --> GP[After approval: click it,<br/>you confirm in Google's window]
    G -- no --> T{Stripe<br/>js.stripe.com / Link?}
    T -- yes --> SP[After approval: click it,<br/>you confirm in Stripe's window]
    T -- no --> AC{Account payment<br/>e.g. Amazon?}
    AC -- yes --> PB[After approval: click Place order]
    AC -- no --> NU[needs_user: finish payment<br/>yourself in Chrome]
```

---

## 5. Key design decisions

### One worker thread owns the browser

SeleniumBase CDP mode runs its own asyncio loop (`run_until_complete`), which cannot run inside
FastAPI's event loop. So the browser lives on **one dedicated worker thread**, and every browser
call happens there. The worker writes to the database by scheduling coroutines on FastAPI's loop
(`asyncio.run_coroutine_threadsafe`), so there is one database stack and no thread-unsafe
sessions.

### Site adapters

`SiteAdapter` holds the shared flow: blocker detection, price guard, address fill, payment
detection, place order, confirmation wait. Each store implements only what differs: `search`,
`add_to_cart`, `go_to_checkout` and `is_order_confirmed`. The Shopify adapter uses the store's
own JSON endpoints (`/search/suggest.json`, `/products/{handle}.js`, `/cart/add.js`), run
**inside the browser page**, which is faster and sturdier than clicking through the UI. Adding
another Shopify store is a few lines.

### LLM with guard rails

The LLM makes the judgment calls: which result, which variant, what the checkout says, what to
ask next. Hard rules are enforced in code: the max price, valid variant values only, allowed
store keys, quantity limits, start only after confirm. Every LLM call has a fallback: keyword
heuristics, or a safe "ask again" reply. A failing API never crashes a task.

### Generic checkout autofill

`checkout.py` scans the page in JavaScript and tags fields by their HTML `autocomplete`
attribute first (`given-name`, `address-line1`, `postal-code`, …), then by name, id and label.
It fills the country first (which changes the form), then rescans and fills the rest using
native value setters plus input/change events, so React and Vue forms register the values.
Card fields are never touched.

### Using your signed-in Chrome

Chrome 136+ refuses remote control of profiles in its normal folder, which protects against
cookie theft. So for the account picked on the Account page, the agent reads Chrome's `Local State` to find the
profile signed in with that email and **copies it once** to
`~/.config/ai-shopping-chrome/accounts/<email>` (skipping caches). It then opens that copy with
a debugging port and works in its own tab.

- If the agent opened the window, it closes it after the task. A window you opened stays open.
- A watchdog checks the debugging port every 3 seconds. If Chrome is closed or crashes, it
  unblocks the worker and the task fails with a clear message instead of hanging.
- Settings are re-read from `.env` for each task, so switching accounts needs no restart.
- If a Chrome window for a different account is open, the task stops instead of shopping as the
  wrong account.

### One order at a time, no queue

All orders share one Chrome window and one store cart, and stores check out **the whole cart**.
Running two orders at once could mix their items into one checkout. So while an order is in
progress, including while it waits for your approval, new requests are **refused** with a
message saying what to finish first (HTTP 409). In the chat, the new order stays ready with a
**Start** button.

### Speed

The agent waits for real signals, not fixed pauses: the page finishing loading, the URL
changing after a click, the "added to cart" message, the checkout form appearing. Address
fields are set in one step (typing is only a fallback when a site rejects the value). Shopify
stores add to cart through their JSON API without loading the product page. Measured on
clearlidz.com: search to filled checkout in about 18 seconds.

### Restarts are safe

On startup, `_recover()` restarts the one task that was waiting to start and marks interrupted
ones as failed ("Server restarted…"). On shutdown, tasks are not marked "cancelled by you".

---

## 6. Data model

All tables are prefixed `agent_` so they never collide with other tables in the same database.
They are created on startup, and new columns are added with `ADD COLUMN IF NOT EXISTS`.

```mermaid
erDiagram
    agent_shopping_tasks ||--o{ agent_shopping_task_events : has
    agent_chat_sessions |o--o| agent_shopping_tasks : "started (task_id)"
    agent_addresses ||..o{ agent_shopping_tasks : "snapshot copied into"

    agent_shopping_tasks {
        uuid id PK
        text query
        string site
        int quantity
        numeric max_price
        text notes
        string input_type "text|voice|image|chat"
        text transcript
        text image_path
        jsonb shipping_address "snapshot"
        jsonb payment "method, available, note"
        string status
        text status_message
        jsonb candidates
        jsonb selected_product
        jsonb checkout_summary
        text order_confirmation
        text screenshot_path
        timestamptz approval_expires_at
    }
    agent_shopping_task_events {
        int id PK
        uuid task_id FK
        string level
        text message
    }
    agent_chat_sessions {
        uuid id PK
        jsonb messages
        jsonb draft
        string site
        uuid address_id
        text image_path
        uuid task_id
    }
    agent_addresses {
        uuid id PK
        string label
        string first_name
        string last_name
        string email
        string phone
        string line1
        string city
        string state
        string postal_code
        string country
        bool is_default
    }
```

The address is **copied into the task** when the task is created, so editing your address book
later never changes the history of past orders.

---

## 7. API summary

Base path: `/api/v1`

| Method | Path | Purpose |
|---|---|---|
| GET | `/sites` | Supported stores |
| POST | `/chats` · GET `/chats/{id}` | Start or read a chat |
| POST | `/chats/{id}/messages` | Send text, a voice recording and/or a photo; returns the reply and starts the task on confirmation |
| GET | `/chats/{id}/images/{name}` | Photo sent in a chat |
| POST | `/speech` | Text → MP3 |
| POST | `/tasks` · `/tasks/voice` · `/tasks/image` | Start an order directly (quick form) |
| GET | `/tasks` · `/tasks/{id}` | List orders, or one order with its activity log |
| POST | `/tasks/{id}/approve` · `reject` · `cancel` · `resume` | Control an order |
| GET | `/tasks/{id}/screenshot` · `/tasks/{id}/image` | Latest screenshot, your photo |
| GET/POST/PUT/DELETE | `/addresses…` | Address book |
| GET | `/health` | Status, LLM on/off, running task, Chrome account |

---

## 8. Configuration (`backend/.env`)

| Key | Purpose |
|---|---|
| `DATABASE_URL` | `postgresql+asyncpg://…` |
| `OPENAI_API_KEY`, `OPENAI_BASE_URL`, `LLM_MODEL`, `VISION_MODEL`, `WHISPER_MODEL`, `TTS_MODEL`, `TTS_VOICE` | AI provider and models |
| `HEADLESS` | Keep `false` so you can see the browser, sign in and deal with checks |
| `APPROVAL_TTL_MINUTES`, `HUMAN_WAIT_MINUTES` | How long to wait for your approval, or for you in the browser |
| `CHROME_DEBUG_PORT` | Shop with your signed-in Chrome account (the account itself is picked on the Account page) |
| `CHROME_AGENT_PROFILE`, `CHROME_USER_DATA_DIR` | Where profile copies live, and where your Chrome keeps profiles |
| `AMAZON_BASE_URL`, `ETSY_BASE_URL`, `CLEARLIDZ_BASE_URL`, `DARAZ_BASE_URL` | Store domains, e.g. amazon.co.uk, daraz.pk |

---

## 9. Testing

```bash
cd backend && uv run pytest && uv run ruff check app tests
cd frontend && npm run lint && npx tsc --noEmit && npm run build
```

There are 31 backend unit tests. They cover product and variant choice heuristics, payment
priority, address mapping, the chat rules (start as soon as details are complete, yes detection), Chrome profile lookup and copying, and the one-order-at-a-time check.

**Checked against live sites during development:**

- ClearLidz: full flow to approval, guest-checkout address autofill (all 10 fields accepted,
  shipping calculated), Google Pay detected.
- Daraz: search, product choice, named options (colour and phone model), quantity, Buy Now,
  and sign-in with Google through Chrome's own sign-in dialog (account picked by email) up to
  the checkout, and the one-time address-form autofill (Region / City / Area chosen and saved).
  The Cash on Delivery confirm step is tested on a copy of Daraz's payment page, not yet live.
- Voice and photo pipelines.
- Chat conversations.
- Attaching to Chrome, recovering from a closed browser, and auto-opening Chrome.

**Not verified end to end:**

- An actual Google Pay or Stripe confirmation.
- Amazon checkout on every account type.
- Etsy, which often blocks automated browsing with "access restricted"; the agent then fails
  fast by design.

---

## 10. Known limitations and next steps

- **Single user, single browser:** no authentication, one order at a time. A multi-user version
  would need user accounts and one browser profile per user, run by a proper job queue (e.g.
  Celery or Arq with Redis).
- **Store markup changes:** Amazon and Etsy adapters rely on page structure and need upkeep
  when the sites change. Shopify stores are steadier thanks to their JSON endpoints.
- **Whole-cart checkout:** items already in the store cart are included. The approval summary
  lists every item, so check it.
- **Profile copies don't sync:** a copied Chrome profile keeps its own logins. Delete the copy
  to refresh it from your normal profile.
- **Polling instead of push:** the UI polls every few seconds. WebSockets or Server-Sent Events
  would make updates instant.
