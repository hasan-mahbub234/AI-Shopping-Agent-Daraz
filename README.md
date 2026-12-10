# AI Shopping Agent for Daraz

Tell the app what you want, by typing, speaking or sending a photo, and an AI agent buys it on
**Daraz** (daraz.com.bd). The agent drives a real Chrome browser: it searches Daraz, compares
the listings like a careful shopper, picks the options, checks out and places the order with
**Cash on Delivery**. You follow every step in the app, and you can have the agent cancel an
order later.

```
frontend/  Next.js 16 + React 19 + Tailwind 4                        -> http://localhost:3000
backend/   FastAPI + SQLAlchemy (PostgreSQL) + SeleniumBase (Chrome)  -> http://localhost:8000
           Python 3.12 (uv). OpenAI, or any OpenAI-compatible API, for the AI parts.
```

## Contents

- [Quick start with Docker](#quick-start-with-docker)
- [Run without Docker](#run-without-docker)
- [Using the app](#using-the-app)
- [How an order runs](#how-an-order-runs)
- [How the agent picks a product](#how-the-agent-picks-a-product)
- [Cancelling an order](#cancelling-an-order)
- [What the agent will never do](#what-the-agent-will-never-do)
- [Configuration](#configuration)
- [Docker in detail](#docker-in-detail)
- [Project layout](#project-layout)
- [API and database](#api-and-database)
- [Tests](#tests)
- [Troubleshooting](#troubleshooting)

## Quick start with Docker

Docker runs everything (database, backend with its own Chrome, frontend) with one command.

**You need:** [Docker](https://docs.docker.com/get-docker/) with Docker Compose v2 (Docker
Desktop on Windows and macOS, Docker Engine on Linux), and an
[OpenAI API key](https://platform.openai.com/api-keys).

```bash
git clone <this repository> ai-shopping-agent
cd ai-shopping-agent
cp .env.example .env          # then open .env and set OPENAI_API_KEY=sk-...
docker compose up --build     # the first build takes a few minutes
```

When the logs show `Application startup complete`, open:

| Address | What it is |
|---|---|
| http://localhost:3000 | **The app** |
| http://localhost:7900 | **The agent's browser**: watch it work, and help when it asks (click **Connect**) |
| http://localhost:8000/health | Backend status |

### Your first order

1. Open http://localhost:3000, go to **Addresses** and add your Bangladesh delivery address
   (with Area, City and Region, e.g. GEC / Chattogram Sadar / Chattogram). Make it the default.
2. Sign in to Daraz once: open **Account** and click **Sign in to Daraz**. The agent's browser
   opens on Daraz's login page in a new tab (the viewer). Sign in there with Google or your phone
   number, then click **Done, I'm signed in** on the Account page.
3. In **Chat**, ask for something, e.g. "wireless earbuds under 2000 taka".
4. If you skipped step 2, the first order stops at Daraz's sign-in and shows **Needs you**: open
   the agent's browser (the **Open the agent's browser** button, or http://localhost:7900), sign
   in there, and the agent continues by itself.
5. Your sign-ins are kept in a Docker volume, so this is needed only once.

> With the default settings, Cash on Delivery orders are placed **without asking you first**.
> Set `DARAZ_COD_WITHOUT_APPROVAL=false` in `.env` (then `docker compose up -d`) to approve
> each order in the app before it's placed.

### Everyday commands

```bash
docker compose up -d            # start in the background
docker compose logs -f backend  # follow the agent's log
docker compose stop             # stop (keeps everything)
docker compose up -d --build    # after changing the code
docker compose down             # remove the containers (keeps your data and sign-ins)
docker compose down -v          # remove everything, including orders and Google/Daraz sign-ins
```

## Run without Docker

For development, or to shop with a Google account from **your own Chrome**.

**You need:** Python 3.12 with [uv](https://docs.astral.sh/uv/), Node.js 20 or newer,
PostgreSQL 14 or newer, and Google Chrome.

1. **A database.** Use your own PostgreSQL, or start one in Docker:

   ```bash
   docker run -d --name shop-db -p 5432:5432 \
     -e POSTGRES_USER=shop -e POSTGRES_PASSWORD=shop -e POSTGRES_DB=shop postgres:16-alpine
   ```

2. **Settings.** Copy `.env.example` to `.env` in the project folder, set `OPENAI_API_KEY`, and
   uncomment `DATABASE_URL`:

   ```bash
   DATABASE_URL=postgresql+asyncpg://shop:shop@localhost:5432/shop
   ```

   The tables are created when the backend starts; other tables in the database are left alone.
   (`backend/.env` works too, and wins over `.env` for any setting in both.)

3. **Backend** (first terminal):

   ```bash
   cd backend
   uv sync
   uv run uvicorn app.main:app --reload --port 8000
   ```

4. **Frontend** (second terminal):

   ```bash
   cd frontend
   npm install
   npm run dev
   ```

Open http://localhost:3000. The agent's Chrome opens as a normal window on your desktop when a
task starts. The frontend calls the backend at `NEXT_PUBLIC_API_URL` (default
`http://localhost:8000/api/v1`; set it in `frontend/.env.local` to change it).

> Editing a backend file while it runs with `--reload` restarts it. A running task then stops
> ("The backend restarted during this task"); nothing is ordered or cancelled. Start it again.

### Optional: shop with a Google account from your Chrome

Without this, the agent uses its own Chrome profile (`backend/storage/chrome-profile`) and you
sign in once in its window. To use an account that's already signed in to your Chrome instead:

1. Add `CHROME_DEBUG_PORT=9222` to `.env` and restart the backend.
2. Open **Account** (http://localhost:3000/account). It lists the Google accounts in your Chrome
   profiles. Pick one and press **Save**.

Chrome (136 and later) doesn't allow remote control of your normal profile, so the first time
the agent copies that profile to `~/.config/ai-shopping-chrome/accounts/<email>`, logins
included, and uses the copy from then on. It opens that Chrome window for each task and closes
it afterwards; it never closes your normal Chrome. **None** uses the agent's own profile, which
you can open yourself with `backend/scripts/open-chrome.sh`.

This mode needs Chrome on the same computer as the backend, so it isn't available in Docker.

## Using the app

### Chat (home page)

Type, tap the mic, or send a photo (camera button, or paste an image). Tap one of the starter
ideas to try it out. The assistant asks short follow-up questions (model, color, size, budget in
Taka), shows a **Ready to shop** card, and starts. The chat then shows the order's progress.

- **Voice replies:** answers are read aloud (OpenAI TTS). When you speak, it always answers out
  loud.
- **Talk mode:** hands-free. It listens, stops when you pause, answers and listens again.
- **Ship to:** choose the saved address in the chat toolbar.
- **New chat** starts over. Asking for the same product again needs a "yes", so an order is never
  repeated by accident.

### Quick order (`/quick`)

Start the agent with no questions, from a typed request (with optional details, quantity and
max price), a voice recording ("two black USB-C cables under five hundred taka"), or a photo of
the product.

### Recent purchases and the order page

Every task is listed with its status: Searching, At checkout, Needs you, Ordered, Cancelling
order, Order cancelled, Failed, and so on.

- A placed order's green **Ordered** status opens a menu: **Cancel order** (the agent cancels
  it on Daraz) or **Already cancelled** (you cancelled it yourself; the app just records it).
- **Clear history** removes finished tasks from the app. Nothing changes on Daraz.
- The **order page** shows the chosen product and why, the address, payment, total, order
  number, the latest browser screenshot and the full activity log, with buttons when they apply:
  **I've done it, continue** (Needs you), **Cancel** (stop a running task), **Approve**/**Reject**
  (only when approval is switched on).

### Addresses (`/addresses`)

Add, edit, delete and pick a default address: name, phone, address, landmark, **Area**, City,
Region, postal code (optional) and country. The fields map to Daraz's form as **Region = State,
City = City, Area = Area**. A clearly fake dummy address is preloaded; replace it with yours.

## How an order runs

1. **Search:** the agent reads Daraz's own search data (best match and lowest price, up to about
   60 listings).
2. **Choose:** the AI keeps the listings that really are what you asked for, and the value rule
   picks the best one (see below).
3. **Product page:** picks the options that match your details (color, size, model), sets the
   quantity, checks the price against your budget and clicks **Buy Now**. Buy Now checks out
   only this item, not other things in your Daraz cart.
4. **Sign-in, only when Daraz asks:** clicks **Google**, chooses your account and continues. If
   Google needs a password or a check, the task shows **Needs you**.
5. **Address:** uses the address saved in your Daraz account. If there is none, it fills Daraz's
   form once from your Bangladesh address.
6. **Payment:** opens Daraz's payment page and selects **Cash on Delivery**. If Cash on Delivery
   isn't offered, it stops and orders nothing.
7. **Place order:** clicks **Confirm Order** (or waits for your approval, if switched on) and
   saves the order number.

The app runs **one task at a time**, because tasks share one Chrome window. A new request while
one runs is turned down with a message saying what's running.

## How the agent picks a product

1. **Same product only:** if you name a brand, model or variant ("JBL Flip 7", "128GB",
   "2-pack"), only that one counts: not the next model, look-alikes, "compatible with" items,
   accessories or spare parts.
2. **Skip the obvious bad ones:** listings averaging below 3.5 stars from 5 or more ratings
   (`DARAZ_BAD_RATING`), and listings under half the usual price of the others (often fakes).
3. **Compare like a customer:** a trusted rating (500 ratings at 4.2 beat 10 ratings at 4.7),
   a small extra for many sold, and price (10% more expensive costs about 0.1 star).
4. **No ratings anywhere:** the cheapest matching listing.
5. **Nothing fits your budget:** it stops and orders nothing.

The activity log lists the cheapest matches it compared and why it chose, e.g. "Best value: 4.5
stars from 1681 ratings, 9400 sold, worth 14 (6%) more than the cheapest".

## Cancelling an order

1. Open a placed order's **Ordered** menu and choose **Cancel order**, then confirm.
2. The agent opens Daraz **My Orders**, finds the order (by order number, else by product name),
   clicks **Cancel**, picks a reason, writes a short comment, accepts the cancellation policy and
   submits.
3. Once Daraz confirms, the order shows **Order cancelled**.

If something looks different (for example the order is already packed), the agent hands it to
you in the browser and continues when Daraz confirms. If the window closes after the agent
submitted, the task says so: check the order on Daraz and choose **Already cancelled** if it is.
Shipped orders can't be cancelled; refuse the parcel instead.

## What the agent will never do

- Solve CAPTCHAs or slider checks, or try to get around bot detection: these are handed to you.
- Type or store passwords or card numbers.
- Pay any way other than Cash on Delivery.
- Add paid extras such as protection plans.
- Close your normal Chrome window.

## Configuration

Settings are read from `.env` in the project folder (Docker and local runs) and from
`backend/.env` (local runs). Start from [`.env.example`](.env.example).

| Setting | Default | What it does |
|---|---|---|
| `OPENAI_API_KEY` | empty | Needed for the AI parts. Empty = keyword matching only; voice and photo input don't work |
| `OPENAI_BASE_URL` | `https://api.openai.com/v1` | Any OpenAI-compatible API |
| `LLM_MODEL` / `VISION_MODEL` | `gpt-4o-mini` | Chat, matching and summaries / photos |
| `WHISPER_MODEL` / `TTS_MODEL` / `TTS_VOICE` | `whisper-1` / `tts-1` / `alloy` | Voice in / voice out |
| `DATABASE_URL` | set by Docker | Local runs: `postgresql+asyncpg://user:pass@host:5432/db` |
| `POSTGRES_USER` / `POSTGRES_PASSWORD` / `POSTGRES_DB` | `shop` | Docker: the database it creates |
| `DARAZ_COD_WITHOUT_APPROVAL` | `true` | Place Cash on Delivery orders without the Approve step |
| `APPROVAL_TTL_MINUTES` | `15` | How long an order waits for approval (when approval is on) |
| `DARAZ_BAD_RATING` | `3.5` | Listings averaging below this (from 5+ ratings) are never chosen |
| `DARAZ_BASE_URL` | `https://www.daraz.com.bd` | e.g. `https://www.daraz.pk` |
| `HUMAN_WAIT_MINUTES` | `10` | How long a task waits for you (Needs you) |
| `BROWSER_TIMEOUT_MS` | `15000` | Browser step timeout |
| `HEADLESS` | `false` | Keep `false`, so you can see the browser and help |
| `CHROME_SANDBOX` | `true` (Docker: `false`) | Chrome's own sandbox. Docker turns it off: Chrome's sandbox can't start in a container, which isolates it instead |
| `CHROME_DEBUG_PORT` | unset | Local runs: shop with an account from your Chrome (see above) |
| `CHROME_AGENT_PROFILE` / `CHROME_USER_DATA_DIR` | `~/.config/ai-shopping-chrome` / `~/.config/google-chrome` | Local runs: where profile copies go / where your Chrome keeps its profiles |
| `STORAGE_ROOT` | `./storage` (Docker: `/data`) | Screenshots, uploads, the agent's own Chrome profile |
| `MAX_UPLOAD_SIZE_BYTES` | `10485760` | Largest photo or voice upload |
| `CORS_ORIGINS` | `["http://localhost:3000"]` | Frontend addresses allowed to call the API |
| `NEXT_PUBLIC_API_URL` | `http://localhost:8000/api/v1` | Frontend: where your browser reaches the backend |
| `NEXT_PUBLIC_BROWSER_VIEW_URL` | Docker: the noVNC address | Frontend: link to the agent's browser shown on **Needs you** |
| `LOG_LEVEL` | `INFO` | Backend log level |

`NEXT_PUBLIC_*` values are built into the frontend: in Docker, change them in `.env` and run
`docker compose up -d --build`.

## Docker in detail

| Service | Image | Ports | Data |
|---|---|---|---|
| `db` | `postgres:16-alpine` | not published | volume `db-data` |
| `backend` | `backend/Dockerfile`: Python 3.12, Google Chrome, Xvfb, noVNC | `8000` (API), `127.0.0.1:7900` (browser viewer) | volume `agent-data` at `/data` |
| `frontend` | `frontend/Dockerfile`: Next.js standalone server | `3000` | none |

- The agent's Chrome runs inside the backend container on a virtual screen. noVNC shows that
  screen at http://localhost:7900, published only on your own computer, without a password.
  Chrome opens when a task starts and closes when it ends, so the viewer shows an empty desktop
  in between.
- `agent-data` keeps the Chrome profile (your Google and Daraz sign-ins), screenshots and
  uploads. `db-data` keeps orders, addresses and chats. `docker compose down -v` deletes both.
- `.env` is passed to the backend at run time and never copied into an image.
- Chrome runs without its own sandbox in the container (`CHROME_SANDBOX=false`), because the
  sandbox can't start under Docker's default security settings; the container isolates it. Chrome
  shows a notice bar about the missing sandbox, which you can close.
- The **Account** page shows "The agent's own browser" in Docker: you sign in to Daraz inside
  the agent's browser (**Sign in to Daraz** on that page), not in the Chrome on your computer.
  The viewer at :7900 shows an empty desktop until that browser or a task is open.
- The backend image is for x86-64 (Google Chrome has no Linux ARM build). On Apple Silicon,
  Docker Desktop runs it through emulation, more slowly; add `platform: linux/amd64` under
  `backend:` in `docker-compose.yml` if it doesn't pick that by itself.
- Running on a server? Set `NEXT_PUBLIC_API_URL` and `NEXT_PUBLIC_BROWSER_VIEW_URL` to the
  server's address, add the frontend's address to `CORS_ORIGINS`, and protect port 7900 (for
  example with an SSH tunnel): anyone who can open it can use the agent's browser.

## Project layout

```
docker-compose.yml        db + backend + frontend
.env.example              settings template
backend/
  Dockerfile, docker-entrypoint.sh   image with Chrome + virtual screen + noVNC
  app/
    main.py               FastAPI app, /health
    config.py             settings
    models.py, schemas.py database tables, API models
    db.py                 engine, table creation, small migrations
    api/                  tasks (orders, history, cancel), chat, addresses, settings
    agent/
      runner.py           runs one task at a time on a browser thread
      browser.py          Chrome via SeleniumBase CDP
      chrome_profiles.py  finds and copies your Chrome profiles
      account.py          the shopping account (Account page)
      llm.py              AI decisions: matching, value choice, options, voice, photos
      chat.py             the chat assistant
      checkout.py         typing into form fields the way the page accepts it
      sites/
        base.py           what a store adapter provides
        common.py         page helpers (Google sign-in, buttons, option matching)
        daraz.py          Daraz: search, options, sign-in, address, COD, confirm, cancel
  scripts/open-chrome.sh  open the agent's own Chrome profile with a debug port (local runs)
  tests/                  unit tests
frontend/
  Dockerfile
  src/app/                pages: chat (/), /quick, /addresses, /account, /tasks/[id]
  src/components/         Chat, TaskList, TaskView, OrderStatusMenu, ConfirmDialog,
                          AddressBook, NavBar, ...
  src/lib/api.ts          typed API client
```

To add another store, write a `SiteAdapter` in `backend/app/agent/sites/` and register it in
`sites/__init__.py`; `daraz.py` is the reference.

## API and database

All routes are under `/api/v1` (except `/health`); interactive docs at
http://localhost:8000/docs.

| Route | What it does |
|---|---|
| `POST /chats`, `GET /chats/{id}`, `POST /chats/{id}/messages` | The chat (text, voice and photos) |
| `POST /tasks`, `/tasks/voice`, `/tasks/image` | Start an order directly |
| `GET /tasks`, `GET /tasks/{id}` | Orders, or one with its activity log |
| `POST /tasks/{id}/approve` · `reject` · `resume` · `cancel` | Approve/reject, continue after Needs you, stop a task |
| `POST /tasks/{id}/cancel-order` · `mark-cancelled` | Cancel a placed order on Daraz · record it as cancelled |
| `DELETE /tasks/history` | Remove finished tasks from the app |
| `GET/POST/PUT/DELETE /addresses…` | Address book |
| `GET/PUT /settings/chrome-account` | The Google account to shop as |
| `POST/DELETE /settings/signin-browser` | Open / close the agent's browser on Daraz's sign-in page (own-browser mode) |

Tables (created at startup): `agent_shopping_tasks`, `agent_shopping_task_events` (activity
logs), `agent_addresses`, `agent_chat_sessions`, `agent_settings`.

## Tests

```bash
cd backend && uv sync && uv run pytest && uv run ruff check app tests
cd frontend && npm run lint && npx tsc --noEmit
```

The backend's unit tests cover product matching and the value choice, the Daraz confirmation and
cancellation checks, Region/City/Area matching, Cash on Delivery without approval, order numbers,
the chat assistant, page reloads during a step, and the one-task-at-a-time rule.

## Troubleshooting

| You see | Do this |
|---|---|
| **Needs you**: sign in, slider or verification | Open the agent's browser (Docker: http://localhost:7900) and finish it there; the agent continues by itself |
| The viewer at :7900 shows an empty desktop | Normal between tasks: Chrome opens only while a task runs |
| `bind: address already in use` (Docker) | Something else uses port 3000, 8000 or 7900: stop it, or change the left-hand port in `docker-compose.yml` |
| The app says the backend isn't reachable | Check `docker compose logs backend` (or the backend terminal), and that `NEXT_PUBLIC_API_URL` points to it |
| "No suitable product" | Nothing matched within budget, or every match was rated badly: change the request or budget |
| "Cash on Delivery isn't offered" | Daraz doesn't offer it for this order, so nothing was ordered |
| "The Chrome window was closed or crashed" | Keep the agent's window open while a task runs, then start again |
| "The backend restarted during this task" | Nothing was ordered or cancelled: start it again |
| "A Chrome window for a different account is open" | Local runs: close that Chrome window; the agent opens the account from the Account page |
| The order went to another Daraz account | Daraz uses whoever is signed in inside the agent's Chrome profile; check the Account page |
