# 1. Build the web page
FROM node:22-alpine AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend .
RUN npm run build

# 2. The server. Node.js and the page's source code are not in the final image.
FROM ghcr.io/astral-sh/uv:python3.12-trixie-slim
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy PYTHONUNBUFFERED=1 PATH="/srv/backend/.venv/bin:$PATH"
WORKDIR /srv/backend
# Packages first: they change rarely, so Docker can reuse this step.
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --frozen --no-dev
COPY backend/alembic.ini ./
COPY backend/migrations ./migrations
COPY backend/app ./app
COPY data /srv/data
COPY --from=web /web/dist /srv/frontend/dist

RUN useradd --system twiggy
USER twiggy
# One process on purpose: request limits and "Genie is still answering" live in memory.
# Only Caddy can reach this port, so its X-Forwarded-For header can be trusted.
CMD ["sh", "-c", "alembic upgrade head && python -m app.seed && exec uvicorn app.main:app --host 0.0.0.0 --proxy-headers --forwarded-allow-ips '*' --timeout-keep-alive 75 --timeout-graceful-shutdown 8"]
