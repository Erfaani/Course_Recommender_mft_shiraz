"""ASGI entrypoint. Not used by the default gunicorn (sync) deployment, kept
for parity / an optional future move to an async server."""

import os

from django.core.asgi import get_asgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

from common.warmup import warm_recommendation_engine  # noqa: E402
from config.settings import validate_runtime  # noqa: E402

validate_runtime()
application = get_asgi_application()
warm_recommendation_engine()
