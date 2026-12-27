# Callback backend: FastAPI + WebSocket voice server
FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:0.11 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy PYTHONUNBUFFERED=1

WORKDIR /app

# Dependencies first, so code changes don't reinstall them
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

COPY app ./app

ENV PATH="/app/.venv/bin:$PATH"
RUN useradd --create-home --uid 1000 callback && mkdir -p /app/data && chown -R callback /app/data
# SQLite files (accounts, notebook, history, cost ledger) live here; mount a volume to keep them
VOLUME ["/app/data"]
EXPOSE 8000

HEALTHCHECK --interval=10s --timeout=3s --start-period=10s --retries=5 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health').status==200 else 1)"

USER callback

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
