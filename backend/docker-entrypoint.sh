#!/bin/sh
# Start a virtual screen for the agent's Chrome and make it viewable in your web browser
# (noVNC on port 7900), then run the backend.
set -e

SCREEN_SIZE="${SCREEN_SIZE:-1440x900x24}"

# Leftovers from a previous run of this container would stop Xvfb or Chrome from starting.
rm -f /tmp/.X99-lock /tmp/.X11-unix/X99
rm -f /data/chrome-profile/SingletonLock /data/chrome-profile/SingletonSocket \
      /data/chrome-profile/SingletonCookie

Xvfb :99 -screen 0 "$SCREEN_SIZE" -nolisten tcp >/dev/null 2>&1 &
for _ in 1 2 3 4 5 6 7 8 9 10; do
  [ -e /tmp/.X11-unix/X99 ] && break
  sleep 0.5
done
fluxbox >/dev/null 2>&1 &
x11vnc -display :99 -forever -shared -nopw -quiet -rfbport 5900 >/dev/null 2>&1 &
websockify --web /usr/share/novnc 7900 localhost:5900 >/dev/null 2>&1 &

echo "Agent browser viewer: http://localhost:7900/vnc.html?autoconnect=1&resize=scale"
exec "$@"
