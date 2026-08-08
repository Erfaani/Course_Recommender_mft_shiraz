"""SQLAlchemy declarative base and shared column mixins."""

from __future__ import annotations

import uuid
from datetime import datetime
from enum import Enum as PyEnum
from typing import Any

from sqlalchemy import BigInteger, DateTime, Enum as SAEnum, MetaData, func
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import DeclarativeBase, Mapped, declared_attr, mapped_column


def pg_enum(enum_cls: type[PyEnum], name: str, **kwargs: Any) -> SAEnum:
    """Build a PostgreSQL native enum that stores member **values**.

    SQLAlchemy's default is to persist member *names*, which would put
    ``'ACTIVE'`` in the database while the application, its ``server_default``
    declarations and any hand-written SQL all use ``'active'``. That mismatch is
    invisible through the ORM — which translates both ways — but breaks the
    moment raw SQL touches the column, as in the partial index
    ``WHERE status = 'active'`` in migration 0001.

    ``values_callable`` makes the stored labels match ``.value`` exactly, so the
    database, the ORM, migrations and psql all agree.
    """
    return SAEnum(
        enum_cls,
        name=name,
        native_enum=True,
        values_callable=lambda enum: [member.value for member in enum],
        **kwargs,
    )

# Explicit, deterministic constraint names keep Alembic autogenerate stable and
# make production migrations reviewable.
NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


class IntPKMixin:
    """Surrogate integer primary key, used for high-volume internal tables."""

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)


class UUIDPKMixin:
    """Opaque primary key for anything exposed in URLs or to anonymous clients."""

    id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )


class TimestampMixin:
    """Server-side audit timestamps.

    Defaults are computed by PostgreSQL rather than Python so that rows written
    by migrations, bulk loaders, or psql are timestamped consistently.
    """

    @declared_attr
    def created_at(cls) -> Mapped[datetime]:  # noqa: N805
        return mapped_column(
            DateTime(timezone=True), server_default=func.now(), nullable=False, index=True
        )

    @declared_attr
    def updated_at(cls) -> Mapped[datetime]:  # noqa: N805
        return mapped_column(
            DateTime(timezone=True),
            server_default=func.now(),
            onupdate=func.now(),
            nullable=False,
        )
