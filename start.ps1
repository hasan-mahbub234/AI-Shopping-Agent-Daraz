# Run the app on Windows with the agent using THIS computer's Chrome (the Google account signed
# in there). Docker: PostgreSQL + frontend. This computer: the backend, which opens a copy of your
# Chrome profile, already signed in.
# Needs: Docker Desktop, uv (https://docs.astral.sh/uv/), Google Chrome signed in to Google.
#   powershell -ExecutionPolicy Bypass -File .\start.ps1
# Stop with Ctrl+C (the database and frontend keep running; `docker compose down` stops them).
# Native commands report through $LASTEXITCODE; "Stop" would treat docker's progress output as
# errors in Windows PowerShell 5.
$ErrorActionPreference = "Continue"
Set-Location $PSScriptRoot

if (-not (Test-Path .env)) {
    Copy-Item .env.example .env
    Write-Host "Created .env: put your OPENAI_API_KEY in it."
}

# The database address below needs these from .env (read without running the file).
function EnvVal($name, $default) {
    $line = Get-Content .env | Where-Object { $_ -match "^$name=" } | Select-Object -Last 1
    if ($line) { $v = ($line -split "=", 2)[1].Trim().Trim('"', "'") } else { $v = "" }
    if ($v) { $v } else { $default }
}
$user = EnvVal "POSTGRES_USER" "shop"
$pass = EnvVal "POSTGRES_PASSWORD" "shop"
$db = EnvVal "POSTGRES_DB" "shop"
$port = EnvVal "DB_PORT" "5433"

# The Docker backend (agent-in-docker mode) would hold port 8000: stop it.
cmd /c "docker compose --profile agent-in-docker stop backend >nul 2>&1"
docker compose up -d --build --wait db frontend
if ($LASTEXITCODE -ne 0) { throw "docker compose failed. Is Docker Desktop running?" }

Set-Location backend
uv sync --quiet
if ($LASTEXITCODE -ne 0) { throw "uv sync failed. Is uv installed? https://docs.astral.sh/uv/" }
# These override .env files, so the backend always uses the Docker database and your Chrome.
$env:DATABASE_URL = "postgresql+asyncpg://${user}:${pass}@localhost:${port}/${db}"
if (-not $env:CHROME_DEBUG_PORT) { $env:CHROME_DEBUG_PORT = "9222" }
$env:CHROME_SANDBOX = "true"
$env:HEADLESS = "false"
$env:BROWSER_VIEW_URL = ""
Write-Host ""
Write-Host "App: http://localhost:3000  (Account page: pick the Google account of your Chrome)"
Write-Host ""
uv run uvicorn app.main:app --host 127.0.0.1 --port 8000
