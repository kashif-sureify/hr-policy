FROM python:3.11-slim

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8080

COPY requirements.txt .

RUN pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir -r requirements.txt

# Run as a non-root user. UID matches the usual first Linux user so that a
# bind-mounted ./uploads folder stays writable (override with --build-arg UID=...).
ARG UID=1001
RUN useradd --create-home --uid ${UID} app \
    && mkdir -p /app/uploads \
    && chown -R app:app /app

COPY --chown=app:app . .

USER app

EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import os,urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.environ.get(\"PORT\",\"8080\")}/api/health', timeout=4)"

# 'exec' makes uvicorn PID 1 so docker stop / Ctrl+C shut it down cleanly
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8080}"]
