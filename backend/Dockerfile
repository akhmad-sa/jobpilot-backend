FROM python:3.12-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PYTHONPATH=/app

WORKDIR /app

# Install minimal system dependencies for asyncpg/cryptography
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    libpq-dev \
    && rm -rf /var/lib/apt/lists/*

COPY backend/requirements.txt /app/requirements.txt
RUN pip install --upgrade pip && pip install -r /app/requirements.txt
ENV PLAYWRIGHT_BROWSERS_PATH=/ms-playwright
RUN playwright install --with-deps chromium && \
    chmod -R 755 /ms-playwright

COPY backend/app /app/app
COPY workers /app/workers
COPY integrations /app/integrations

# Non-root user & direktori kerja persisten
RUN useradd -m -u 1000 jobpilot \
    && mkdir -p /app/storage/generated_documents /app/storage/resumes /app/storage/attachments /app/logs \
    && chown -R jobpilot:jobpilot /app

USER jobpilot

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]