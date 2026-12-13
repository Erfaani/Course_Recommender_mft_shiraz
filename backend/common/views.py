"""Top-level health check.

Ported from the previous FastAPI build's `GET /health`: reports each
dependency separately and never raises, so a degraded vector store (cold
cache, not yet indexed) doesn't fail the Docker healthcheck the way a real
database outage should. Response shape matches the old `HealthOut` schema
field-for-field (`status`, `version`, `environment`, `database`,
`vector_store`, `embedding_model`, `llm_provider`, `courses_indexed`) since
`docs/deployment.md`'s troubleshooting guidance and `docker-compose.yml`'s
healthcheck both read specific fields from this response.
"""

from __future__ import annotations

from django.conf import settings
from django.db import connection
from django.db.utils import OperationalError
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

APP_VERSION = "1.0.0"


@api_view(["GET"])
@permission_classes([AllowAny])
def health(request):
    database_ok = False
    courses_active = 0
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
        from recommendations.services import count_active_courses

        database_ok = True
        courses_active = count_active_courses()
    except OperationalError:
        database_ok = False

    vector_ok = False
    courses_indexed = 0
    embedding_model = None
    try:
        from engine.nlp.embeddings import get_embedding_backend
        from engine.nlp.vector_store import get_vector_store

        courses_indexed = get_vector_store().count()
        vector_ok = True
        embedding_model = get_embedding_backend().model_name
    except Exception:  # noqa: BLE001 - a cold/missing index must not fail the healthcheck
        vector_ok = False

    status_code = 200 if database_ok else 503
    return Response(
        {
            "status": "ok" if database_ok else "degraded",
            "version": APP_VERSION,
            "environment": settings.ENVIRONMENT,
            "database": database_ok,
            "vector_store": vector_ok,
            "embedding_model": embedding_model,
            "llm_provider": settings.LLM_PROVIDER,
            # Should be equal. Fewer indexed than active means some courses are
            # invisible to semantic search: run `manage.py reindex`.
            "courses_active": courses_active,
            "courses_indexed": courses_indexed,
        },
        status=status_code,
    )


@api_view(["GET"])
@permission_classes([AllowAny])
def labels(request):
    """Every Persian label map, so the frontend can stay in sync at runtime."""
    from common.labels import ALL_LABELS

    return Response(ALL_LABELS)
