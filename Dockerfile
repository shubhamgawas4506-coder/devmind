FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

COPY requirements-lock.txt .
RUN pip install --no-cache-dir -r requirements-lock.txt

RUN groupadd --system devmind && \
    useradd --system --gid devmind devmind

COPY --chown=devmind:devmind backend backend
COPY --chown=devmind:devmind frontend frontend
COPY --chown=devmind:devmind migrations migrations
COPY --chown=devmind:devmind alembic.ini .

RUN mkdir -p storage logs && chown devmind:devmind storage logs

USER devmind

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=30s \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=3)"

CMD ["python", "-m", "uvicorn", "backend.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1", "--no-access-log"]
