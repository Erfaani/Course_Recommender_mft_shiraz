"""Shared abstract base models.

Mirrors the SQLAlchemy mixins in the previous FastAPI build
(`app/db/base.py`): every concrete model gets server-side-friendly audit
timestamps, and models that were UUID-keyed stay UUID-keyed. Integer-keyed
models rely on `DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"` in
`config/settings.py` instead of a mixin, which is the Django-idiomatic way to
get a `BigInteger` primary key on every model project-wide.
"""

from __future__ import annotations

import uuid

from django.db import models


class TimestampedModel(models.Model):
    """Server-side audit timestamps, matching `TimestampMixin`."""

    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class UUIDPKModel(models.Model):
    """Opaque primary key for anything exposed in URLs or to anonymous clients."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)

    class Meta:
        abstract = True
