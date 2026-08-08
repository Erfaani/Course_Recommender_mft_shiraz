# Multi-stage build.
#
# The embedding model is downloaded at *build* time into the image, so a
# container start never blocks on a ~120 MB download and an air-gapped
# deployment works with HF_OFFLINE=true.

# ---------------------------------------------------------------- build stage
FROM python:3.12-slim AS builder

ENV PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PYTHONDONTWRITEBYTECODE=1

# Build toolchain needed by hazm/nltk and the psycopg C extension. Confined to
# this stage so none of it reaches the runtime image.
RUN apt-get update && apt-get install --no-install-recommends -y \
        build-essential \
        libpq-dev \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /build
COPY requirements.txt .

# CPU-only torch: the CUDA build pulls ~2 GB of libraries this workload cannot
# use. Installed from the CPU index first so the resolver cannot pick the
# GPU wheel as a transitive dependency of sentence-transformers.
RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"
RUN pip install --no-cache-dir torch --index-url https://download.pytorch.org/whl/cpu \
    && pip install --no-cache-dir -r requirements.txt

# Bake the embedding model into the image.
ARG EMBEDDING_MODEL=sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2
ENV MODEL_CACHE_DIR=/opt/model_cache
RUN python -c "\
from sentence_transformers import SentenceTransformer; \
import os; \
m = SentenceTransformer(os.environ.get('EMBEDDING_MODEL', '${EMBEDDING_MODEL}'), cache_folder='/opt/model_cache'); \
print('baked model, dim =', m.get_sentence_embedding_dimension())"

# -------------------------------------------------------------- runtime stage
FROM python:3.12-slim AS runtime

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PATH="/opt/venv/bin:$PATH" \
    MODEL_CACHE_DIR=/app/.model_cache \
    VECTOR_STORE_PATH=/app/.vector_store

# libpq5 only — the runtime shared library, not the -dev headers.
RUN apt-get update && apt-get install --no-install-recommends -y \
        libpq5 \
        curl \
    && rm -rf /var/lib/apt/lists/*

# Unprivileged user: a container compromise must not yield root.
RUN groupadd --gid 1001 app \
    && useradd --uid 1001 --gid app --create-home --shell /bin/bash app

COPY --from=builder /opt/venv /opt/venv
COPY --from=builder --chown=app:app /opt/model_cache /app/.model_cache

WORKDIR /app
COPY --chown=app:app . .

RUN mkdir -p /app/.vector_store && chown -R app:app /app/.vector_store /app/.model_cache

USER app

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=10s --start-period=180s --retries=3 \
    CMD curl -fsS http://localhost:8000/health || exit 1

# Migrations run in the entrypoint rather than a separate job: this stack has a
# single API replica, and coupling schema to deploy avoids serving against a
# schema the code does not expect. Split this out before scaling replicas.
ENTRYPOINT ["/app/docker-entrypoint.sh"]
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "2", "--proxy-headers", "--forwarded-allow-ips", "*"]
