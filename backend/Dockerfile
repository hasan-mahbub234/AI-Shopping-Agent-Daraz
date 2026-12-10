# Backend: FastAPI + the agent's own Google Chrome on a virtual screen (Xvfb).
# You watch and help the browser at http://localhost:7900 (noVNC).
FROM python:3.12-slim-bookworm

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_COMPILE_BYTECODE=1

# Google Chrome, a virtual display with a window manager, a VNC server and the noVNC web viewer,
# and fonts for Bangla and emoji (Daraz pages use both).
RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      ca-certificates curl \
      xvfb fluxbox x11vnc novnc websockify \
      fonts-noto-core fonts-noto-color-emoji fonts-liberation \
 && curl -fsSL -o /tmp/chrome.deb \
      https://dl.google.com/linux/direct/google-chrome-stable_current_amd64.deb \
 && apt-get install -y --no-install-recommends /tmp/chrome.deb \
 && rm -rf /tmp/chrome.deb /var/lib/apt/lists/*

COPY --from=ghcr.io/astral-sh/uv:0.9 /uv /usr/local/bin/uv

# Run as a normal user; /data holds the Chrome profile (your logins), screenshots and uploads.
RUN useradd --create-home --uid 1000 agent \
 && mkdir -p /app /data \
 && chown agent:agent /app /data
USER agent
WORKDIR /app

COPY --chown=agent:agent pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

COPY --chown=agent:agent app ./app
COPY --chown=agent:agent --chmod=755 docker-entrypoint.sh /usr/local/bin/docker-entrypoint.sh

ENV PATH=/app/.venv/bin:$PATH \
    DISPLAY=:99 \
    STORAGE_ROOT=/data \
    HEADLESS=false

EXPOSE 8000 7900
ENTRYPOINT ["docker-entrypoint.sh"]
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
