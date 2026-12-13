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
        Course.objects.filter(
            status=CourseStatus.ACTIVE, admin_hidden=False, deleted_at__isnull=True
        ).prefetch_related("categories", "skills")
    )
    # The index file is the authority on what is indexed, not the hash column:
    # after a database restore on a new server every hash says "done" while the
    # index is empty.
    indexed = store.ids()

    # First, and even when nothing needs embedding: a course that was archived
    # or hidden must not surface through semantic retrieval.
    stale = indexed - {course.id for course in courses}
    if stale:
        store.delete(sorted(stale))

    pending: list[tuple[Course, CourseEmbeddingInput, str]] = []
    for course in courses:
        payload = build_embedding_input(course)
        digest = payload.content_hash()
        if (
            force
            or course.id not in indexed
            or course.embedding_model != backend.model_name
            or course.embedding_hash != digest
        ):
            pending.append((course, payload, digest))

    if not pending:
        logger.info("indexing.up_to_date", total=len(courses), removed=len(stale))
        return 0

    embedded = 0
    now = datetime.now(timezone.utc)

    for start in range(0, len(pending), batch_size):
        chunk = pending[start : start + batch_size]
        vectors = backend.encode([payload.to_text() for _, payload, _ in chunk], is_query=False)
        if force and start == 0:
            # A model change can alter the vector size, which the existing index
            # could not hold. Emptied only once the new model has worked.
            store.reset()

        store.upsert(
            [course.id for course, _, _ in chunk],
            vectors,
            [_metadata_for(course) for course, _, _ in chunk],
        )
        for course, _, digest in chunk:
            course.embedding_hash = digest
            course.embedding_model = backend.model_name
            course.embedded_at = now
        Course.objects.bulk_update(
            [course for course, _, _ in chunk],
            ["embedding_hash", "embedding_model", "embedded_at"],
        )
        embedded += len(chunk)
        logger.info("indexing.batch", embedded=embedded, total=len(pending))

    logger.info("indexing.completed", embedded=embedded, removed=len(stale))
    return embedded


def reindex_all() -> int:
    """Full re-index, for use as a background task / management command."""
    return index_courses(force=True)
