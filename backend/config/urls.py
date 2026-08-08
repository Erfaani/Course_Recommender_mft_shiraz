"""URL configuration.

`/api/v1/...` mirrors the previous FastAPI build's route prefix exactly, so
`frontend/src/lib/api.ts` needs no path changes — only the validation-error
shape differs (see `common/exceptions.py`).

Django Admin is mounted at `/django-admin/`, not the more conventional
`/admin/`: the Next.js frontend already owns `/admin/*` as its own
client-side route tree (the primary staff dashboard — see
`frontend/src/app/admin/**`), and Django Admin here is only ever the
supplementary tool. Colliding on `/admin/` would mean nginx has to pick one
of the two to actually serve.
"""

from __future__ import annotations

from django.conf import settings
from django.contrib import admin
from django.urls import include, path

from common.views import health

urlpatterns = [
    path("django-admin/", admin.site.urls),
    path("health", health),
    path("api/v1/", include("config.api_urls")),
]

if settings.DEBUG:
    from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

    urlpatterns += [
        path("api/v1/schema", SpectacularAPIView.as_view(), name="schema"),
        path("api/v1/docs", SpectacularSwaggerView.as_view(url_name="schema")),
    ]
