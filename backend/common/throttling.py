"""Per-endpoint rate limiting that never takes the site down with it."""

from __future__ import annotations

import logging

from rest_framework.throttling import ScopedRateThrottle

logger = logging.getLogger("api")


class ScopedThrottle(ScopedRateThrottle):
    """DRF's scoped throttle, but a failed cache lets the request through.

    The counters live in Redis. Losing them costs a little protection, which
    nginx still provides; refusing every visitor because of it would be worse.
    """

    def allow_request(self, request, view):
        try:
            return super().allow_request(request, view)
        except Exception:  # noqa: BLE001 - any cache client error
            logger.warning("throttle.cache_unavailable", exc_info=True)
            return True
