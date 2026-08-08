"""URL configuration.

`/api/v1/...` mirrors the previous FastAPI build's route prefix exactly, so
`frontend/src/lib/api.ts` needs no path changes — only the validation-error
shape differs (see `common/exceptions.py`).
"""

from __future__ import annotations

from django.contrib import admin
from django.urls import include, path

from common.views import health

urlpatterns = [
    path("admin/", admin.site.urls),
    path("health", health),
    path("api/v1/", include("config.api_urls")),
]
