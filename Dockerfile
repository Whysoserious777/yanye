# 镜像构建 · 准备研页服务的运行环境
FROM ghcr.io/astral-sh/uv:0.11.23 AS uv
FROM python:3.12-slim-bookworm AS python-base
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_PYTHON_DOWNLOADS=never UV_NO_CACHE=1 PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
RUN useradd --uid 10001 --create-home app

FROM python-base AS api
WORKDIR /srv/backend
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --locked --no-dev && install -d -o app -g app -m 700 /srv/private
COPY backend/app ./app
COPY backend/alembic.ini ./
COPY backend/migrations ./migrations
USER app
ENV PATH="/srv/backend/.venv/bin:${PATH}"
CMD ["sh","-ec","alembic upgrade head && exec uvicorn app.main:app --host 0.0.0.0 --port 8000 --no-access-log"]

FROM python-base AS agent
# MCP 由 Agent 通过相邻目录的独立虚拟环境启动
WORKDIR /srv/search_mcp
COPY search_mcp/pyproject.toml search_mcp/uv.lock ./
RUN uv sync --locked --no-dev
WORKDIR /srv/search_agent
COPY search_agent/pyproject.toml search_agent/uv.lock ./
RUN uv sync --locked --no-dev
COPY search_mcp/mcp_server /srv/search_mcp/mcp_server
COPY search_agent/agent ./agent
USER app
CMD [".venv/bin/uvicorn","agent.app:app","--host","0.0.0.0","--port","8100","--no-access-log"]

FROM node:22-bookworm-slim AS frontend
WORKDIR /web
COPY web/package*.json ./
RUN npm ci --no-audit --no-fund
COPY web/ ./
RUN npm run build

FROM nginx:alpine AS web
COPY deploy/nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=frontend /web/dist/ /usr/share/nginx/html/
