#!/usr/bin/env bash
# Open a Chrome window the shopping agent can use. Sign in to Google, Amazon, Etsy etc. in it
# once; it remembers you. Use it like a normal browser. The agent works in its own tab.
#
# Chrome refuses remote control of your main profile (Chrome 136+), so this uses a separate
# profile folder. Then set CHROME_DEBUG_PORT=9222 in backend/.env.
#
# Already signed in to a profile in your normal Chrome? Copy it instead of signing in again
# (close the agent's Chrome first; replaces the agent profile):
#   scripts/open-chrome.sh --copy-profile "Profile 6"
# Profile folder names are listed in ~/.config/google-chrome/Local State ("info_cache").
set -euo pipefail
COPY=""
if [[ "${1:-}" == "--copy-profile" ]]; then COPY="$2"; shift 2; fi
PORT="${1:-9222}"
PROFILE="${CHROME_AGENT_PROFILE:-$HOME/.config/ai-shopping-chrome}"
CHROME="$(command -v google-chrome || command -v google-chrome-stable || command -v chromium)"
if [[ -n "$COPY" ]]; then
  SRC="$HOME/.config/google-chrome/$COPY"
  [[ -d "$SRC" ]] || { echo "No such profile: $SRC"; exit 1; }
  if curl -s -m 2 "http://127.0.0.1:$PORT/json/version" >/dev/null; then
    echo "Close the agent's Chrome window first."; exit 1
  fi
  rm -rf "$PROFILE" && mkdir -p "$PROFILE/Default"
  rsync -a --exclude 'Cache' --exclude 'Code Cache' --exclude 'GPUCache' \
    --exclude 'Service Worker/CacheStorage' --exclude 'Singleton*' "$SRC/" "$PROFILE/Default/"
  echo "Copied $COPY"
fi
mkdir -p "$PROFILE"
echo "Opening Chrome (profile: $PROFILE, port: $PORT)"
"$CHROME" --remote-debugging-port="$PORT" --user-data-dir="$PROFILE" \
  --no-first-run --no-default-browser-check "https://accounts.google.com" >/dev/null 2>&1 &
disown
