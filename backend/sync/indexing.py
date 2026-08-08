"""Embedding index maintenance.

Ported from the previous FastAPI build's `app/services/indexing_service.py`.
Re-embedding is the most expensive step in the whole sync, so it is skipped
aggressively: a course is re-encoded only when the text that *would be*
embedded has actually changed, tracked by `Course.embedding_hash`. A
cosmetic upstream edit therefore costs nothing here.
"""

from __future__ import annotations

from datetime import datetime, timezone

import structlog
from django.db.models import Q

from catalog.models import Course
from common.enums import CourseStatus
from engine.nlp.embeddings import CourseEmbeddingInput, get_embedding_backend
from engine.nlp.vector_store import get_vector_store
from engine.recommender.taxonomy import NON_SUBJECT_CATEGORY_NAMES

logger = structlog.get_logger(__name__)


def build_embedding_input(course: Course) -> CourseEmbeddingInput:
    """Assemble the text that represents a course semantically."""
    return CourseEmbeddingInput(
        title=course.title_fa,
        summary=course.summary,
        description=course.description_text,
        keywords=course.keywords or [],
        objectives=course.learning_objectives or [],
        categories=[
            c.name_fa for c in course.categories.all() if c.name_fa not in NON_SUBJECT_CATEGORY_NAMES
        ],
        skills=[s.name_fa for s in course.skills.all()],
    )


def _metadata_for(course: Course) -> dict[str, object]:
    """Vector-store metadata, kept to filterable scalars only."""
    price = course.effective_price
    return {
        "course_id": course.id,
        "slug": course.slug,
        "status": course.status,
        "difficulty": course.difficulty,
        "delivery_mode": course.delivery_mode,
        "price_toman": int(price) if price is not None else -1,
        "admin_hidden": course.admin_hidden,
        "categories": [c.name_fa for c in course.categories.all()],
    }


def index_courses(*, force: bool = False, batch_size: int = 32) -> int:
    """Embed and index active courses whose embedding is missing or stale.

    Args:
        force: Re-embed everything, ignoring the stored hash. Required after
            an `EMBEDDING_MODEL` change, since vectors from different models
            are not comparable.

    Returns:
        Number of courses embedded.
    """
    backend = get_embedding_backend()
    store = get_vector_store()

    courses = list(
        Course.objects.filter(status=CourseStatus.ACTIVE, deleted_at__isnull=True).prefetch_related(
            "categories", "skills"
        )
    )

    pending: list[tuple[Course, CourseEmbeddingInput, str]] = []
    for course in courses:
        payload = build_embedding_input(course)
        digest = payload.content_hash()
        model_changed = course.embedding_model != backend.model_name
        if force or model_changed or course.embedding_hash != digest:
            pending.append((course, payload, digest))

    if not pending:
        logger.info("indexing.up_to_date", total=len(courses))
        return 0

    embedded = 0
    now = datetime.now(timezone.utc)

    for start in range(0, len(pending), batch_size):
        chunk = pending[start : start + batch_size]
        texts = [payload.to_text() for _, payload, _ in chunk]
        vectors = backend.encode(texts, is_query=False)

        store.upsert(
            [course.id for course, _, _ in chunk],
            vectors,
            [_metadata_for(course) for course, _, _ in chunk],
        )
        updated = []
        for (course, _, digest), _vector in zip(chunk, vectors, strict=True):
            course.embedding_hash = digest
            course.embedding_model = backend.model_name
            course.embedded_at = now
            updated.append(course)
        Course.objects.bulk_update(updated, ["embedding_hash", "embedding_model", "embedded_at"])
        embedded += len(chunk)
        logger.info("indexing.batch", embedded=embedded, total=len(pending))

    # Drop vectors for courses that are no longer recommendable, so a hidden
    # or archived course cannot surface through semantic retrieval.
    stale_ids = _stale_course_ids()
    if stale_ids:
        store.delete(stale_ids)

    logger.info("indexing.completed", embedded=embedded, removed=len(stale_ids))
    return embedded


def _stale_course_ids() -> list[int]:
    return list(
        Course.objects.filter(
            Q(deleted_at__isnull=False) | Q(admin_hidden=True) | ~Q(status=CourseStatus.ACTIVE)
        ).values_list("id", flat=True)
    )


def reindex_all() -> int:
    """Full re-index, for use as a background task / management command."""
    return index_courses(force=True)
