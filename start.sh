#!/usr/bin/env bash
# Run the app with the agent using THIS computer's Chrome (the Google account signed in there).
#   Docker: PostgreSQL + frontend.   This computer: the backend, which opens your Chrome profile.
# Needs: Docker, uv (https://docs.astral.sh/uv/), Google Chrome signed in to Google.
# Stop with Ctrl+C (the database and frontend keep running; `docker compose down` stops them).
set -euo pipefail
cd "$(dirname "$0")"

[[ -f .env ]] || { cp .env.example .env; echo "Created .env: put your OPENAI_API_KEY in it."; }
# The database address below needs these from .env (read without running the file).
env_val() { grep -E "^$1=" .env | tail -1 | cut -d= -f2- | tr -d "\"'\r" || true; }
POSTGRES_USER="$(env_val POSTGRES_USER)"; POSTGRES_PASSWORD="$(env_val POSTGRES_PASSWORD)"
POSTGRES_DB="$(env_val POSTGRES_DB)"; DB_PORT="$(env_val DB_PORT)"

# The Docker backend (agent-in-docker mode) would hold port 8000: stop it.
docker compose --profile agent-in-docker stop backend >/dev/null 2>&1 || true
docker compose up -d --build --wait db frontend

cd backend
uv sync --quiet
# These override .env files, so the backend always uses the Docker database and your Chrome.
export DATABASE_URL="postgresql+asyncpg://${POSTGRES_USER:-shop}:${POSTGRES_PASSWORD:-shop}@localhost:${DB_PORT:-5433}/${POSTGRES_DB:-shop}"
export CHROME_DEBUG_PORT="${CHROME_DEBUG_PORT:-9222}"
export CHROME_SANDBOX=true HEADLESS=false BROWSER_VIEW_URL=
echo
echo "App: http://localhost:3000  (Account page: pick the Google account of your Chrome)"
echo
exec uv run uvicorn app.main:app --host 127.0.0.1 --port 8000
