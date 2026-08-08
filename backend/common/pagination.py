"""Pagination envelope matching the previous FastAPI build's `Page[T]` schema.

`{"items": [...], "total": N, "page": N, "page_size": N}` — the shape
`frontend/src/lib/api.ts`'s `Paged<T>` type already expects, so the frontend
needs no change here.
"""

from __future__ import annotations

from rest_framework.pagination import PageNumberPagination as DRFPageNumberPagination
from rest_framework.response import Response


class PageNumberPagination(DRFPageNumberPagination):
    page_size = 20
    page_size_query_param = "page_size"
    max_page_size = 100
    page_query_param = "page"

    def get_paginated_response(self, data):
        return Response(
            {
                "items": data,
                "total": self.page.paginator.count,
                "page": self.page.number,
                "page_size": self.get_page_size(self.request),
            }
        )
