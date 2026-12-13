"""Global exception handling.

Ported from the previous FastAPI build's `unhandled_exception_handler` in
`app/main.py`: unexpected errors are logged in full server-side but the
client gets a generic Persian message, never internals. DRF's default
handler already produces a `{"detail": "..."}` shape for APIException
subclasses (auth, permission, validation, throttling), so this only needs to
add the fallback for everything else and keep the response shape consistent.
"""

from __future__ import annotations

import logging

from rest_framework import exceptions as drf_exceptions
from rest_framework.response import Response
from rest_framework.views import exception_handler as drf_exception_handler

logger = logging.getLogger("api")

GENERIC_MESSAGE_FA = "خطایی رخ داد. لطفاً بعداً دوباره تلاش کنید."


def exception_handler(exc, context):
    response = drf_exception_handler(exc, context)

    if response is not None:
        # Normalise DRF's validation-error shape ({"field": [...]}) into a
        # single Persian-friendly `detail` the frontend's `extractMessage()`
        # already knows how to read, while keeping field errors available
        # under `errors` for forms that want per-field detail.
        if isinstance(exc, drf_exceptions.ValidationError):
            response.data = {
                "detail": "اطلاعات ارسال‌شده معتبر نیست. لطفاً پاسخ‌ها را بررسی کنید.",
                "errors": response.data,
            }
        elif isinstance(exc, drf_exceptions.Throttled):
            response.data = {
                "detail": "تعداد درخواست‌ها زیاد بود. لطفاً کمی صبر کنید و دوباره تلاش کنید."
            }
        elif "detail" not in response.data:
            response.data = {"detail": str(response.data)}
        return response

    request = context.get("request")
    logger.exception(
        "unhandled_exception",
        extra={"path": getattr(request, "path", None), "request_id": getattr(request, "request_id", None)},
    )
    return Response({"detail": GENERIC_MESSAGE_FA}, status=500)
