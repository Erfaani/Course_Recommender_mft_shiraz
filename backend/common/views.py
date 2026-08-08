"""Top-level health check.

Ported from the previous FastAPI build's `GET /health`: reports each
dependency separately and never raises, so a degraded vector store (cold
cache, not yet indexed) doesn't fail the Docker healthcheck the way a real
database outage should.
"""

from __future__ import annotations

from django.db import connection
from django.db.utils import OperationalError
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response


@api_view(["GET"])
@permission_classes([AllowAny])
def health(request):
    database_ok = False
    active_courses = None
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
        from catalog.models import Course
        from common.enums import CourseStatus

        active_courses = Course.objects.filter(status=CourseStatus.ACTIVE).count()
        database_ok = True
    except OperationalError:
        database_ok = False

    vector_store_ok = True
    vector_store_count = None
    try:
        from engine.nlp.vector_store import get_vector_store

        store = get_vector_store()
        vector_store_count = store.count()
    except Exception:  # noqa: BLE001 - a cold/missing index must not fail the healthcheck
        vector_store_ok = False

    status_code = 200 if database_ok else 503
    return Response(
        {
            "database": database_ok,
            "active_courses": active_courses,
            "vector_store": vector_store_ok,
            "vector_store_count": vector_store_count,
        },
        status=status_code,
    )


@api_view(["GET"])
@permission_classes([AllowAny])
def labels(request):
    """Every Persian label map, so the frontend can stay in sync at runtime."""
    from common.labels import ALL_LABELS

    return Response(ALL_LABELS)
