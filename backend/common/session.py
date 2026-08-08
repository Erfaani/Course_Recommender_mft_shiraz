"""Wizard session resolution.

Ported from the previous FastAPI build's `resolve_session` dependency in
`app/api/deps.py`. Anonymous visitors are identified solely by the
`X-Session-Id` header. When absent or unknown, a fresh session is created so
the wizard is usable with no account and no cookie.
"""

from __future__ import annotations

import uuid

from django.contrib.auth.models import AnonymousUser

from accounts.models import UserSession


def resolve_session(request) -> UserSession:
    session_id = request.headers.get("X-Session-Id")
    session = None

    if session_id:
        try:
            session = UserSession.objects.filter(id=uuid.UUID(session_id)).first()
        except ValueError:
            session = None

    user = request.user if not isinstance(request.user, AnonymousUser) else None

    if session is None:
        session = UserSession.objects.create(
            user=user,
            ip_address=_client_ip(request),
            user_agent=(request.headers.get("user-agent") or "")[:500] or None,
            referrer=(request.headers.get("referer") or "")[:500] or None,
        )
    elif user and session.user_id is None:
        # A visitor who signed in mid-wizard: claim the anonymous session so
        # their answers and results survive registration.
        session.user = user
        session.save(update_fields=["user"])

    return session


def _client_ip(request) -> str | None:
    """Best-effort client IP, honouring a single reverse-proxy hop.

    Only the first `X-Forwarded-For` entry is used, and only because nginx
    sets it in this deployment; a client-supplied header is otherwise
    untrustworthy.
    """
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        candidate = forwarded.split(",")[0].strip()
        if candidate:
            return candidate
    return request.META.get("REMOTE_ADDR")
