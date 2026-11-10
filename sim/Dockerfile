# Galai API image (row 6). Build from the repo root:
#   docker build -f sim/Dockerfile -t galai-api .
#   docker run -p 8000:8000 -e DATABASE_URL=postgresql+psycopg://... galai-api
# Without DATABASE_URL it uses SQLite inside the container (lost on redeploy).
FROM python:3.12-slim

# poppler-utils: pdftotext, for the bill PDF reader
RUN apt-get update && apt-get install -y --no-install-recommends poppler-utils \
    && rm -rf /var/lib/apt/lists/*
COPY --from=ghcr.io/astral-sh/uv:0.9.7 /uv /usr/local/bin/uv

WORKDIR /app
COPY sim/pyproject.toml sim/uv.lock sim/README.md sim/
RUN cd sim && uv sync --frozen --no-dev --no-install-project
COPY sim/src sim/src
COPY data data
RUN cd sim && uv sync --frozen --no-dev

ENV HOST=0.0.0.0 PORT=8000 DATABASE_URL=sqlite:////app/galai.db
EXPOSE 8000
CMD ["sh", "-c", "cd /app/sim && uv run --no-dev galai-api"]
