# The whole product in one container: the interface, the web API and the build worker. See docs/HOSTING.md.
FROM node:22-slim AS web
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY web ./
RUN npm run build

FROM python:3.12-slim

RUN useradd --create-home --uid 10001 anchorty && mkdir /data && chown anchorty /data
WORKDIR /app
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/app/src \
    ANCHORTY_DATA_DIR=/data ANCHORTY_VECTOR_BACKEND=numpy ANCHORTY_FALLBACK_PROVIDER=none

COPY requirements-core.txt requirements-server.txt ./
RUN pip install --no-cache-dir -r requirements-server.txt

ENV HOME=/home/anchorty
USER anchorty
# Fetch the 80 MB embedding model now, so the first visitor does not wait for it and the server needs no access to its host
RUN python -c "from chromadb.utils.embedding_functions import DefaultEmbeddingFunction; DefaultEmbeddingFunction()(['ready'])"
USER root

COPY prompts ./prompts
COPY registry ./registry
COPY demos ./demos
COPY src ./src
COPY --from=web /web/dist ./web/dist

COPY deployment/start.sh ./start.sh

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s CMD python -c "import os, urllib.request as r; r.urlopen('http://127.0.0.1:' + (os.environ.get('PORT') or '8000') + '/api/v1/health', timeout=4)"
# Keep /data on a disk that outlives the container. (No VOLUME line: Railway refuses to build images that have one.)
ENTRYPOINT ["sh", "/app/start.sh"]
CMD ["python", "-m", "anchorty.cli", "serve", "--host", "0.0.0.0"]
