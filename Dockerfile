# Pages
FROM node:24-slim AS pages
WORKDIR /build
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

# App
FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:0.10 /uv /bin/uv
WORKDIR /app/backend
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --locked --no-dev --no-install-project
COPY backend/src ./src
RUN uv sync --locked --no-dev --no-editable
COPY config /app/config
COPY --from=pages /build/dist /app/static
ENV PATH=/app/backend/.venv/bin:$PATH CANDIDATUS_ENV=docker CANDIDATUS_CONFIG_DIR=/app/config PYTHONUNBUFFERED=1
# Matches the owner of secrets/db_password on the host.
USER 1000:1000
CMD ["sh", "-c", "candidatus migrate && exec candidatus serve"]
