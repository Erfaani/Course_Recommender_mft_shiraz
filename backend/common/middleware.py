"""Request-context middleware.

Ported from the previous FastAPI build's `request_context` middleware in
`app/main.py`: binds a request id, exposes `X-Request-Id`/`X-Response-Time-Ms`
on the response, and logs slow requests (>2000ms).
"""

from __future__ import annotations

import logging
import time
import uuid

logger = logging.getLogger("request")


class RequestContextMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request_id = request.headers.get("X-Request-Id") or uuid.uuid4().hex
        request.request_id = request_id
        started = time.monotonic()

        response = self.get_response(request)

        elapsed_ms = (time.monotonic() - started) * 1000
        response["X-Request-Id"] = request_id
        response["X-Response-Time-Ms"] = f"{elapsed_ms:.1f}"

        if elapsed_ms > 2000:
            logger.warning(
                "request.slow",
                extra={
                    "request_id": request_id,
                    "path": request.path,
                    "method": request.method,
                    "elapsed_ms": round(elapsed_ms, 1),
                },
            )
        return response
