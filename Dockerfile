FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:0.7 /uv /uvx /bin/

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    PLAYWRIGHT_BROWSERS_PATH=/ms-playwright \
    HOME=/root \
    PATH="/app/.venv/bin:$PATH"

WORKDIR /app

# Install runtime Python dependencies first for better Docker layer caching.
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-dev --no-install-project --no-cache

# Copy application source, migrations, and operational scripts.
COPY alembic.ini ./
COPY alembic ./alembic
COPY src ./src
COPY scripts ./scripts

RUN uv sync --frozen --no-dev --no-editable --no-cache

# Install Chromium for Playwright news scraping (apt lists cleaned in same layer).
RUN playwright install chromium --with-deps \
    && rm -rf /var/lib/apt/lists/*

# Pre-warm Chroma's ONNX embedder so vector indexing works offline at runtime.
RUN i=0; until python -c "from chromadb.utils.embedding_functions import ONNXMiniLM_L6_V2; ONNXMiniLM_L6_V2()(['finmind warmup'])"; do \
        i=$((i + 1)); [ "$i" -lt 4 ] || exit 1; sleep 5; \
    done \
    && mkdir -p /app/data/chroma

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=10s --start-period=30s --retries=3 \
    CMD python -c "import os, urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.environ.get(\"PORT\", \"8000\")}/health')" || exit 1

CMD ["sh", "-c", "alembic upgrade head && exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips='*'"]
