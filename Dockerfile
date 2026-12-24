# The hosted service: web API and build worker in one container. See docs/HOSTING.md.
FROM python:3.12-slim

RUN useradd --create-home --uid 10001 anchorty && mkdir /data && chown anchorty /data
WORKDIR /app
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/app/src \
    ANCHORTY_DATA_DIR=/data ANCHORTY_VECTOR_BACKEND=numpy ANCHORTY_FALLBACK_PROVIDER=none

COPY requirements-core.txt requirements-server.txt ./
RUN pip install --no-cache-dir -r requirements-server.txt

USER anchorty
# Fetch the 80 MB embedding model now, so the first visitor does not wait for it and the server needs no access to its host
RUN python -c "from chromadb.utils.embedding_functions import DefaultEmbeddingFunction; DefaultEmbeddingFunction()(['ready'])"

COPY prompts ./prompts
COPY registry ./registry
COPY demos ./demos
COPY src ./src

VOLUME /data
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/v1/health', timeout=4)"
CMD ["python", "-m", "anchorty.cli", "serve", "--host", "0.0.0.0", "--port", "8000"]
