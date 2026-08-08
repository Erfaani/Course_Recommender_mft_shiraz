"""Authentication and authorisation primitives.

Password hashing uses **Argon2id**, the PHC winner and the current OWASP
recommendation, rather than bcrypt: it resists GPU and ASIC attack far better and
has no 72-byte input truncation.

Access tokens are short-lived, stateless JWTs. Refresh tokens are long-lived and
**stateful** — only a SHA-256 digest is stored, and rotation marks the old token
replaced, so a stolen refresh token can be revoked and its replay detected. That
combination is what makes logout meaningful; a purely stateless scheme cannot
revoke anything before expiry.
"""

from __future__ import annotations

import hashlib
import secrets
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError

from app.core.config import settings
from app.domain.enums import UserRole

# Parameters follow the OWASP Password Storage Cheat Sheet's Argon2id profile.
# ~64 MiB and 3 passes is a deliberate cost: it is imperceptible on a login
# request and expensive at scale for an attacker with a stolen database.
_hasher = PasswordHasher(
    time_cost=3, memory_cost=65536, parallelism=4, hash_len=32, salt_len=16
)

TokenType = Literal["access", "refresh"]


class AuthError(Exception):
    """Raised on any credential or token failure."""


def hash_password(password: str) -> str:
    """Hash a plaintext password with Argon2id."""
    return _hasher.hash(password)


def verify_password(password: str, hashed: str | None) -> bool:
    """Verify a password against its digest.

    Returns ``False`` rather than raising on a malformed or absent hash, so that
    a corrupted row cannot turn a failed login into a 500. The comparison is
    constant-time inside argon2.
    """
    if not hashed:
        return False
    try:
        return _hasher.verify(hashed, password)
    except (VerifyMismatchError, InvalidHashError, ValueError):
        return False


def needs_rehash(hashed: str) -> bool:
    """Whether a stored hash uses outdated parameters and should be upgraded.

    Called on successful login so hashes migrate transparently when the cost
    parameters above are raised.
    """
    try:
        return _hasher.check_needs_rehash(hashed)
    except (InvalidHashError, ValueError):
        return False


def create_access_token(
    *,
    subject: str,
    role: UserRole,
    expires_in: timedelta | None = None,
    extra_claims: dict[str, Any] | None = None,
) -> str:
    """Mint a signed access token.

    Args:
        subject: Stable user identifier. The user's public UUID, never the
            database primary key, so tokens leak no row counts.
        role: Role embedded for authorisation without a database round trip.
    """
    now = datetime.now(UTC)
    expiry = now + (
        expires_in or timedelta(minutes=settings.ACCESS_TOKEN_TTL_MINUTES)
    )
    payload: dict[str, Any] = {
        "sub": subject,
        "role": role.value,
        "type": "access",
        "iat": int(now.timestamp()),
        "exp": int(expiry.timestamp()),
        # Unique token id, so an individual access token can be denylisted if
        # that is ever required.
        "jti": str(uuid.uuid4()),
    }
    if extra_claims:
        payload.update(extra_claims)
    return jwt.encode(payload, settings.SECRET_KEY, algorithm=settings.JWT_ALGORITHM)


def decode_token(token: str, *, expected_type: TokenType = "access") -> dict[str, Any]:
    """Verify and decode a token.

    Raises:
        AuthError: If the signature is invalid, the token has expired, or the
            token is of the wrong type. Type checking matters: without it a
            refresh token would be accepted as an access token, silently
            extending its privileges to every endpoint.
    """
    try:
        payload = jwt.decode(
            token,
            settings.SECRET_KEY,
            algorithms=[settings.JWT_ALGORITHM],
            options={"require": ["exp", "sub", "type"]},
        )
    except jwt.ExpiredSignatureError as exc:
        raise AuthError("token expired") from exc
    except jwt.InvalidTokenError as exc:
        raise AuthError("invalid token") from exc

    if payload.get("type") != expected_type:
        raise AuthError(f"expected a {expected_type} token")
    return payload


def generate_refresh_token() -> tuple[str, str]:
    """Create a refresh token.

    Returns:
        ``(plaintext, sha256_digest)``. Only the digest is persisted; the
        plaintext is returned to the client once and never stored server-side.
    """
    plaintext = secrets.token_urlsafe(48)
    return plaintext, hash_refresh_token(plaintext)


def hash_refresh_token(token: str) -> str:
    """Digest a refresh token for storage and lookup.

    Plain SHA-256 is correct here, unlike for passwords: the token is 384 bits of
    cryptographic randomness, so it is not brute-forceable and needs no slow KDF.
    """
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def role_satisfies(actual: UserRole, required: UserRole) -> bool:
    """Whether ``actual`` meets or exceeds ``required`` in the role hierarchy."""
    hierarchy = {
        UserRole.GUEST: 0,
        UserRole.USER: 1,
        UserRole.EDITOR: 2,
        UserRole.ADMIN: 3,
    }
    return hierarchy.get(actual, 0) >= hierarchy.get(required, 0)
