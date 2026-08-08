"""Authentication primitives.

Ported from the previous FastAPI build's `app/core/security.py`. Password
hashing goes through Django's own `check_password`/`make_password` (Argon2id
first in `PASSWORD_HASHERS`) instead of calling `argon2-cffi` directly, but
the JWT access-token and opaque-refresh-token logic is preserved verbatim:
access tokens are short-lived, stateless JWTs; refresh tokens are long-lived
and **stateful** — only a SHA-256 digest is stored, and rotation marks the
old token replaced, so a stolen refresh token can be revoked and its replay
detected. That combination is what makes logout meaningful; a purely
stateless scheme cannot revoke anything before expiry.
"""

from __future__ import annotations

import hashlib
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Literal

import jwt
from django.conf import settings

TokenType = Literal["access", "refresh"]


class AuthError(Exception):
    """Raised on any credential or token failure."""


def create_access_token(
    *,
    subject: str,
    role: str,
    expires_in: timedelta | None = None,
    extra_claims: dict[str, Any] | None = None,
) -> str:
    """Mint a signed access token.

    Args:
        subject: The user's public UUID (never the database primary key), so
            tokens leak no row counts.
        role: Role embedded for authorisation without a database round trip
            (still re-checked against the DB row on every request — see
            `accounts/authentication.py` — so a demotion takes effect
            immediately rather than at token expiry).
    """
    now = datetime.now(timezone.utc)
    expiry = now + (expires_in or timedelta(minutes=settings.ACCESS_TOKEN_TTL_MINUTES))
    payload: dict[str, Any] = {
        "sub": subject,
        "role": role,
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

    Plain SHA-256 is correct here, unlike for passwords: the token is 384
    bits of cryptographic randomness, so it is not brute-forceable and needs
    no slow KDF.
    """
    return hashlib.sha256(token.encode("utf-8")).hexdigest()
