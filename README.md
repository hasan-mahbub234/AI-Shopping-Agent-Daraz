# AI Shopping Agent for Daraz

Tell the app what you want, by typing, speaking or sending a photo, and an AI agent buys it on
**Daraz** (daraz.com.bd). The agent drives a real Chrome window: it searches Daraz, compares the
listings like a careful shopper, checks out with **Cash on Delivery**, and can cancel the order
later. It shops as the Google account already signed in to your Chrome, so you never type a
password.

```
frontend/  Next.js 16 + React 19 + Tailwind 4                        -> http://localhost:3000
backend/   FastAPI + PostgreSQL + SeleniumBase (Chrome), Python 3.12  -> http://localhost:8000
```

Works on Linux, macOS and Windows.

> By default, Cash on Delivery orders are placed **without asking you first**. Set
> `DARAZ_COD_WITHOUT_APPROVAL=false` in `.env` to approve each order in the app before it's placed.

---

## 1. Run locally (without Docker)

**You need:**
- Python 3.12 with [uv](https://docs.astral.sh/uv/getting-started/installation/)
- Node.js 20+
- PostgreSQL 14+
- Google Chrome, signed in to the Google account you want to shop with
- An [OpenAI API key](https://platform.openai.com/api-keys)

**1. Create a database** in your PostgreSQL:

```bash
createdb shop        # or: psql -c "CREATE DATABASE shop;"
```

**2. Settings.** Copy the template and fill in three lines:

```bash
cp .env.example .env          # Windows: copy .env.example .env
```

```bash
OPENAI_API_KEY=sk-...
DATABASE_URL=postgresql+asyncpg://USER:PASSWORD@localhost:5432/shop
CHROME_DEBUG_PORT=9222        # shop with the Google account from your Chrome
```

**3. Backend** (first terminal):

```bash
cd backend
uv sync
uv run uvicorn app.main:app --port 8000
```

The tables are created on the first start.

**4. Frontend** (second terminal):

```bash
cd frontend
npm install
npm run dev
```

**5. Open http://localhost:3000**:

1. **Account**: pick the Google account from your Chrome and press **Save**.
2. **Addresses**: add your Bangladesh delivery address, with Area, City and Region (for
   example GEC / Chattogram Sadar / Chattogram). Make it the default.
3. **Chat**: ask for something, for example "Logitech wireless keyboard and mouse combo".

A Chrome window opens on your desktop, already signed in, and the agent shops in it.

---

## 2. Run with Docker

You need [Docker](https://docs.docker.com/get-docker/) with Compose v2. On Windows and macOS
that's Docker Desktop, and it must be running. Then copy the settings and add your key:

```bash
cp .env.example .env          # then set OPENAI_API_KEY=sk-...
```

### A. Docker + your Chrome (recommended)

Docker runs the database and the frontend. The backend runs on your computer, so it can use
your signed-in Chrome. This needs [uv](https://docs.astral.sh/uv/) and Chrome as well.

```bash
./start.sh                                              # Linux / macOS
powershell -ExecutionPolicy Bypass -File .\start.ps1    # Windows
```

Open http://localhost:3000 and follow step 5 above. **Ctrl+C** stops the backend, and
`docker compose stop` stops the rest.

### B. Everything in Docker

The agent uses its own Chrome inside Docker instead of yours. You sign in to Daraz once, in that
browser.

```bash
docker compose --profile agent-in-docker up --build
```

| Address | What it is |
|---|---|
| http://localhost:3000 | The app |
| http://localhost:7900 | The agent's browser: watch it, and help when it asks |

To sign in, open **Account**, click **Sign in to Daraz**, sign in in the tab that opens, then
click **Done, I'm signed in**. The sign-in is kept in a Docker volume.

### Docker commands

```bash
docker compose --profile agent-in-docker up -d          # start in the background
docker compose --profile agent-in-docker logs -f        # follow the logs
docker compose --profile agent-in-docker stop           # stop (keeps your data)
docker compose --profile agent-in-docker down -v        # delete everything, sign-ins included
```

> **Why option A?** Chrome encrypts its saved logins with your computer's keyring (Linux),
> Keychain (macOS) or Windows account. A container can't use any of these, so a copy of your
> profile inside Docker would be signed out.

---

## How it works

- **Your Chrome profile:** Chrome doesn't allow remote control of your normal profile, so the
  first order copies the chosen profile, logins included, into the agent's own folder. Your
  Chrome is never changed.
  - Linux: `~/.config/ai-shopping-chrome`
  - macOS: `~/Library/Application Support/ai-shopping-chrome`
  - Windows: `%LOCALAPPDATA%\ai-shopping-chrome`

  On Windows, close Chrome once before the first order, because Chrome locks its login files
  while it runs. On macOS, choose **Always Allow** if asked about "Chrome Safe Storage".
- **Ordering:** search → keep only listings that really match (same brand and model) → pick
  the best value (a trusted rating, number sold, price; no badly rated listings) → choose the
  options → Buy Now → address → **Cash on Delivery** → Confirm Order. If Cash on Delivery isn't
  offered, nothing is ordered.
- **Cancelling:** click a placed order's green **Ordered** status and choose **Cancel order**.
  The agent cancels it in Daraz's My Orders. If you cancelled it yourself, choose **Already
  cancelled** instead.
- **Needs you:** CAPTCHAs, slider checks and Google password prompts are handed to you. Finish
  them in the agent's Chrome window (Docker: http://localhost:7900), and the agent continues by
  itself.
- **One task at a time:** tasks share one Chrome window.
- **It never** types passwords or card numbers, pays any way other than Cash on Delivery, or
  adds paid extras.

## Settings (`.env`)

| Setting | Default | What it does |
|---|---|---|
| `OPENAI_API_KEY` | empty | Needed for the AI parts. Without it: keyword matching only, and no voice or photos |
| `LLM_MODEL` / `VISION_MODEL` | `gpt-4o-mini` | Models for chat and matching / for photos |
| `DATABASE_URL` | set by Docker | Local runs: `postgresql+asyncpg://user:pass@host:5432/db` |
| `CHROME_DEBUG_PORT` | unset | `9222` = use your Chrome's Google account (set by `start.sh`) |
| `DARAZ_COD_WITHOUT_APPROVAL` | `true` | `false` = approve each order in the app |
| `DARAZ_BAD_RATING` | `3.5` | Listings averaging below this (from 5+ ratings) are never chosen |
| `HUMAN_WAIT_MINUTES` | `10` | How long a task waits for you |
| `CHROME_PATH` | found automatically | The Chrome program, if it's installed somewhere unusual |

All settings, with comments, are in [`.env.example`](.env.example).

## Troubleshooting

| Problem | Fix |
|---|---|
| "Couldn't load: Failed to fetch" | The backend isn't running: start it (step 3, or `./start.sh`) |
| The Account page lists no accounts | `CHROME_DEBUG_PORT` isn't set, or Chrome isn't signed in to Google |
| Windows: "Chrome has the profile open" | Close every Chrome window (and the tray icon) once, then start the order again |
| **Needs you** | Finish the sign-in or check in the agent's Chrome window, then click **I've done it, continue** |
| "No suitable product" | Nothing matched within your budget: change the request or the budget |
| Port already in use | Stop whatever uses port 3000, 8000, 5433 or 7900 |

## Development

```bash
cd backend && uv run pytest && uv run ruff check .      # backend tests and lint
cd frontend && npm run lint && npx tsc --noEmit         # frontend lint and type check
```

API docs: http://localhost:8000/docs. The Daraz logic is in `backend/app/agent/sites/daraz.py`.
