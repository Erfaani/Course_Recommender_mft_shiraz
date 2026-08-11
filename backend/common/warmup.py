"""Server-boot warmup for the recommendation engine's lazy singletons.

``engine.nlp.embeddings`` and ``engine.nlp.vector_store`` load their model and
index lazily, on first use, so that a process that never recommends anything
(a one-off ``manage.py`` command, a test run) never pays that cost. That is
the right default — but it means the *first* recommendation request after
every server start pays it instead, synchronously, inside the request: with
``sentence-transformers``, loading ``paraphrase-multilingual-MiniLM-L12-v2``
takes 30-60s on a cold CPU cache. A user mid-wizard sees a stalled request
with no explanation, and may retry, piling up several concurrent requests all
blocked on the same model load.

Called once from ``config/wsgi.py``/``config/asgi.py`` — server boot, not
every CLI invocation — so that cost is paid before any request arrives and is
visible in the startup log instead of hiding inside a request.
"""

from __future__ import annotations

import logging
import time

logger = logging.getLogger(__name__)


def warm_recommendation_engine() -> None:
    """Force the embedding model and vector index to load now, not later.

    Never raises: a warmup failure (e.g. the dependency-free hashing backend
    is configured on purpose, or the vector store directory isn't writable
    yet) must not block server boot. The same lazy load simply happens on the
    first real request instead, exactly as it would without this call.
    """
    started = time.perf_counter()
    try:
        from django.conf import settings

        from engine.nlp.embeddings import get_embedding_backend
        from engine.nlp.vector_store import get_vector_store

        backend = get_embedding_backend(settings)
        backend.encode(["گرم کردن مدل"], is_query=True)
        get_vector_store(settings).count()
    except Exception:  # noqa: BLE001 - warmup is best-effort, never fatal
        logger.warning("warmup.recommendation_engine_failed", exc_info=True)
        return

    logger.info(
        "warmup.recommendation_engine_ready",
        extra={"duration_ms": int((time.perf_counter() - started) * 1000)},
    )
