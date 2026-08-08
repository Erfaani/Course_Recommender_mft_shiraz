"""Identity and session models.

Ported from the previous FastAPI build's `app/models/user.py`. `User` becomes
Django's `AUTH_USER_MODEL` (AbstractBaseUser + PermissionsMixin, email as the
username field) so the app gets Django Admin login, permissions and
`request.user` for free while keeping every field the old schema had —
`public_id` (used in JWTs instead of the row id), `role`, and the
lockout/failed-login-count fields the login view already relied on.

The wizard stays usable without an account: `UserSession`'s primary key is
itself the opaque token handed to an anonymous browser, exactly as before.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from django.contrib.auth.base_user import AbstractBaseUser, BaseUserManager
from django.contrib.auth.models import PermissionsMixin
from django.db import models

from common.enums import UserRole
from common.models import TimestampedModel, UUIDPKModel


class UserManager(BaseUserManager):
    use_in_migrations = True

    def _create_user(self, email: str, password: str | None, **extra_fields):
        if not email:
            raise ValueError("Users must have an email address")
        email = self.normalize_email(email)
        user = self.model(email=email, **extra_fields)
        if password:
            user.set_password(password)
        else:
            user.set_unusable_password()
        user.save(using=self._db)
        return user

    def create_user(self, email: str, password: str | None = None, **extra_fields):
        extra_fields.setdefault("role", UserRole.USER)
        return self._create_user(email, password, **extra_fields)

    def create_superuser(self, email: str, password: str | None = None, **extra_fields):
        extra_fields.setdefault("role", UserRole.ADMIN)
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        return self._create_user(email, password, **extra_fields)


class User(AbstractBaseUser, PermissionsMixin, TimestampedModel):
    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    email = models.EmailField(max_length=320, unique=True, db_index=True)
    full_name = models.CharField(max_length=255, null=True, blank=True)
    phone = models.CharField(max_length=32, unique=True, null=True, blank=True)
    role = models.CharField(
        max_length=16, choices=UserRole.choices, default=UserRole.USER, db_index=True
    )
    is_active = models.BooleanField(default=True)
    is_staff = models.BooleanField(
        default=False,
        help_text="Grants access to the Django Admin site (separate from `role`).",
    )
    is_email_verified = models.BooleanField(default=False)
    locale = models.CharField(max_length=8, default="fa")
    last_login_at = models.DateTimeField(null=True, blank=True)
    failed_login_count = models.PositiveIntegerField(default=0)
    locked_until = models.DateTimeField(null=True, blank=True)

    objects = UserManager()

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS: list[str] = []

    class Meta:
        db_table = "users"

    def __str__(self) -> str:  # pragma: no cover - debugging aid
        return self.email

    @property
    def is_staff_role(self) -> bool:
        """Mirrors the old `User.is_staff` property (role-based, not `is_staff`)."""
        return self.role in (UserRole.ADMIN, UserRole.EDITOR)

    @property
    def is_locked(self) -> bool:
        return self.locked_until is not None and self.locked_until > datetime.now(timezone.utc)


class UserSession(UUIDPKModel, TimestampedModel):
    """A wizard session, anonymous or authenticated.

    The primary key is the opaque token handed to the browser (`X-Session-Id`),
    so a client can resume a partially completed questionnaire with no account.
    """

    user = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.SET_NULL, related_name="sessions"
    )
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.CharField(max_length=500, null=True, blank=True)
    referrer = models.CharField(max_length=500, null=True, blank=True)
    utm = models.JSONField(default=dict, blank=True)

    is_completed = models.BooleanField(default=False)
    completed_at = models.DateTimeField(null=True, blank=True)
    last_activity_at = models.DateTimeField(null=True, blank=True)
    furthest_step = models.PositiveIntegerField(default=0)

    class Meta:
        db_table = "user_sessions"
        indexes = [models.Index(fields=["user", "created_at"], name="ix_user_sessions_user_created")]


class RefreshToken(TimestampedModel):
    """Server-side refresh-token registry enabling immediate revocation.

    Only the SHA-256 of the token is persisted — a database leak must not
    yield usable credentials. `replaced_by` is set on rotation so a replayed
    already-rotated token reveals (and lets the view revoke) the whole chain.
    """

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="refresh_tokens")
    token_hash = models.CharField(max_length=64, unique=True)
    expires_at = models.DateTimeField()
    revoked_at = models.DateTimeField(null=True, blank=True)
    replaced_by = models.ForeignKey(
        "self", null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    user_agent = models.CharField(max_length=500, null=True, blank=True)

    class Meta:
        db_table = "refresh_tokens"
        indexes = [
            models.Index(fields=["user", "revoked_at"], name="ix_refresh_tokens_user_revoked")
        ]

    @property
    def is_active(self) -> bool:
        return self.revoked_at is None and self.expires_at > datetime.now(timezone.utc)
