"""Query-string parsing shared by the list endpoints."""

from __future__ import annotations

from rest_framework.exceptions import ValidationError


def int_param(request, name: str, *, default: int | None, low: int, high: int) -> int | None:
    """An integer query parameter, clamped to a range. Anything else is a 400."""
    raw = request.query_params.get(name)
    if raw in (None, ""):
        return default
    try:
        value = int(raw)
    except ValueError as exc:
        raise ValidationError({name: "باید عدد صحیح باشد."}) from exc
    return max(low, min(value, high))
