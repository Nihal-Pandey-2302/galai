# Galai hosted demo (row 10a): web app at /, API under /api, scripted demo rig inside.
# Build from the repo root:   docker build -f deploy/Dockerfile -t galai-demo .
# Run:                        docker run -p 7860:7860 galai-demo     ->  http://localhost:7860
# Hugging Face Spaces (Docker SDK) builds a Dockerfile at the Space repo root: deploy/README.md.

# ---- web build
FROM node:24-slim AS web
WORKDIR /src
COPY web/package.json web/package-lock.json web/
RUN cd web && npm ci --no-audit --no-fund
COPY web web
COPY data data
# the API is served from the same origin, under /api
RUN cd web && VITE_API_URL=/api npm run build

# ---- app
FROM python:3.12-slim
# poppler-utils: pdftotext, for the bill PDF reader
RUN apt-get update && apt-get install -y --no-install-recommends poppler-utils \
    && rm -rf /var/lib/apt/lists/*
COPY --from=ghcr.io/astral-sh/uv:0.9.7 /uv /usr/local/bin/uv
# Spaces run the container as UID 1000
RUN useradd -m -u 1000 user
USER user
ENV HOME=/home/user UV_CACHE_DIR=/home/user/.cache/uv UV_PROJECT_ENVIRONMENT=/home/user/app/sim/.venv
WORKDIR /home/user/app
COPY --chown=user sim/pyproject.toml sim/uv.lock sim/README.md sim/
RUN cd sim && uv sync --frozen --no-dev --no-install-project
COPY --chown=user sim/src sim/src
COPY --chown=user data data
RUN cd sim && uv sync --frozen --no-dev
COPY --chown=user --from=web /src/web/dist web/dist

# demo defaults: SQLite in /tmp (the disk is not kept), demo reset on every boot, behind the host's proxy
ENV PORT=7860 DATABASE_URL=sqlite:////tmp/galai.db GALAI_RESET_DEMO=1 GALAI_TRUST_PROXY=1 GALAI_TRUSTED_HOPS=1 \
    GALAI_RIG=1 WEB_DIST=/home/user/app/web/dist PATH=/home/user/app/sim/.venv/bin:$PATH
EXPOSE 7860
CMD ["galai-site"]
