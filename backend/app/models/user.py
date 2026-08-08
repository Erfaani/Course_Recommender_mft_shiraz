"""Identity and session models.

The wizard is deliberately usable without registration: prospective students
should not have to create an account to get a recommendation. Anonymous
progress is tracked on ``UserSession``, which can later be claimed by a real
``User`` when they sign up, preserving their answers and results.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
)
from sqlalchemy.dialects.postgresql import INET, JSONB, UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, IntPKMixin, TimestampMixin, pg_enum
from app.domain.enums import UserRole


class User(Base, IntPKMixin, TimestampMixin):
    __tablename__ = "users"

    public_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), default=uuid.uuid4, unique=True, nullable=False
    )
    email: Mapped[str] = mapped_column(String(320), unique=True, nullable=False, index=True)
    # Argon2id digest. Nullable so that OTP/phone-only accounts remain possible
    # without a schema change.
    hashed_password: Mapped[str | None] = mapped_column(String(255))
    full_name: Mapped[str | None] = mapped_column(String(255))
    phone: Mapped[str | None] = mapped_column(String(32), unique=True)
    role: Mapped[UserRole] = mapped_column(
        pg_enum(UserRole, "user_role"),
        nullable=False,
        server_default=UserRole.USER.value,
    )
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")
    is_email_verified: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default="false"
    )
    locale: Mapped[str] = mapped_column(String(8), nullable=False, server_default="fa")
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    failed_login_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    # Set when repeated failed logins trigger a temporary lockout.
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    sessions: Mapped[list["UserSession"]] = relationship(back_populates="user")

    @property
    def is_staff(self) -> bool:
        return self.role in (UserRole.ADMIN, UserRole.EDITOR)


class UserSession(Base, TimestampMixin):
    """A wizard session, anonymous or authenticated.

    The primary key is the opaque token handed to the browser, so a client can
    resume a partially completed questionnaire with no account and no cookie
    beyond this identifier.
    """

    __tablename__ = "user_sessions"
    __table_args__ = (Index("ix_user_sessions_user_id_created", "user_id", "created_at"),)

    id: Mapped[uuid.UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="SET NULL")
    )
    # Coarse client context for analytics. IPs are truncated before storage by
    # `services/analytics.py` to keep the dataset non-identifying.
    ip_address: Mapped[str | None] = mapped_column(INET)
    user_agent: Mapped[str | None] = mapped_column(String(500))
    referrer: Mapped[str | None] = mapped_column(String(500))
    utm: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default="{}")

    is_completed: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_activity_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Highest questionnaire step reached; powers the drop-off funnel report.
    furthest_step: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")

    user: Mapped["User | None"] = relationship(back_populates="sessions")
    answers: Mapped[list["QuestionnaireAnswer"]] = relationship(
        back_populates="session", cascade="all, delete-orphan"
    )


class RefreshToken(Base, IntPKMixin, TimestampMixin):
    """Server-side refresh-token registry enabling immediate revocation.

    Only the SHA-256 of the token is persisted: a database leak must not yield
    usable credentials.
    """

    __tablename__ = "refresh_tokens"
    __table_args__ = (Index("ix_refresh_tokens_user_id_revoked", "user_id", "revoked_at"),)

    user_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Populated on rotation so a replayed old token reveals the whole chain.
    replaced_by_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("refresh_tokens.id", ondelete="SET NULL")
    )
    user_agent: Mapped[str | None] = mapped_column(String(500))

    @property
    def is_active(self) -> bool:
        return self.revoked_at is None and self.expires_at > datetime.now(UTC)
