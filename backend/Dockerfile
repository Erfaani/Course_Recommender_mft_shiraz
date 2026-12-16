# Backend image: Django API, scheduler and management commands.
#
# Multi-stage: compilers and build headers stay in the builder. The embedding
# model is downloaded at build time into /opt/model_cache, which is NOT a
# volume, so upgrading the image upgrades the model and a container start never
# downloads anything (HF_OFFLINE=true).

# ---------------------------------------------------------------- build stage
FROM python:3.12-slim AS builder

ENV PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PYTHONDONTWRITEBYTECODE=1

# Optional Debian mirror for hosts where deb.debian.org is slow or blocked
# (e.g. APT_MIRROR=https://repo.abrha.net on ParsPack). Empty = Debian's own.
ARG APT_MIRROR=
RUN if [ -n "$APT_MIRROR" ]; then \
        sed -i "s|http://deb.debian.org|${APT_MIRROR}|g" /etc/apt/sources.list.d/debian.sources; \
    fi

RUN apt-get update && apt-get install --no-install-recommends -y \
        build-essential \
        libpq-dev \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /build
COPY requirements.txt .

# CPU-only torch first: the CUDA build is ~2 GB of libraries this host cannot
# use, and installing it first stops the resolver from choosing it.
RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"
RUN pip install torch --index-url https://download.pytorch.org/whl/cpu \
    && pip install -r requirements.txt

ARG EMBEDDING_MODEL=sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2
ENV EMBEDDING_MODEL=${EMBEDDING_MODEL}
RUN python -c "\
import os; \
from sentence_transformers import SentenceTransformer; \
m = SentenceTransformer(os.environ['EMBEDDING_MODEL'], cache_folder='/opt/model_cache', device='cpu'); \
print('baked model, dim =', m.get_sentence_embedding_dimension())"

# -------------------------------------------------------------- runtime stage
FROM python:3.12-slim AS runtime

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PATH="/opt/venv/bin:$PATH" \
    DJANGO_SETTINGS_MODULE=config.settings \
    MODEL_CACHE_DIR=/opt/model_cache \
    HF_OFFLINE=true \
    VECTOR_STORE_PATH=/app/.vector_store \
    TOKENIZERS_PARALLELISM=false

# Optional Debian mirror for hosts where deb.debian.org is slow or blocked
# (e.g. APT_MIRROR=https://repo.abrha.net on ParsPack). Empty = Debian's own.
ARG APT_MIRROR=
RUN if [ -n "$APT_MIRROR" ]; then \
        sed -i "s|http://deb.debian.org|${APT_MIRROR}|g" /etc/apt/sources.list.d/debian.sources; \
    fi

RUN apt-get update && apt-get install --no-install-recommends -y libpq5 \
    && rm -rf /var/lib/apt/lists/*

RUN groupadd --gid 1001 app \
    && useradd --uid 1001 --gid app --create-home --shell /bin/bash app

COPY --from=builder /opt/venv /opt/venv
COPY --from=builder /opt/model_cache /opt/model_cache

WORKDIR /app
COPY --chown=app:app . .

# A Windows checkout can give the script CRLF line endings, and bash then
# fails with "bad interpreter". Normalised here whatever the checkout did.
RUN sed -i 's/\r$//' docker-entrypoint.sh && chmod +x docker-entrypoint.sh

# Django Admin's assets, served by whitenoise. collectstatic touches neither
# the database nor any secret.
RUN python manage.py collectstatic --noinput \
    && mkdir -p /app/.vector_store \
    && chown -R app:app /app/.vector_store /app/staticfiles

USER app
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=10s --start-period=120s --retries=3 \
    CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://localhost:8000/health', timeout=8).status == 200 else 1)"

ENTRYPOINT ["/app/docker-entrypoint.sh"]
# One worker process with threads: each extra process would load its own copy
# of PyTorch and the model (several hundred MB). Requests mostly wait on the
# database or on one short embedding, which threads share well. No
# --max-requests: with one worker, each recycle would be a gap of several
# seconds while the model loads again.
CMD ["sh", "-c", "exec gunicorn config.wsgi:application --bind 0.0.0.0:8000 --workers ${GUNICORN_WORKERS:-1} --threads ${GUNICORN_THREADS:-4} --timeout ${GUNICORN_TIMEOUT:-120} --access-logfile - --forwarded-allow-ips '*'"]
