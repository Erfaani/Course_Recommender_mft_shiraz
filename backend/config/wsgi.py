"""WSGI entrypoint — what gunicorn serves in production (see backend/Dockerfile)."""

import os

from django.core.wsgi import get_wsgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

# Fail fast on bad config (weights not summing to 1.0, dev secrets in
# production) at server boot, not on every `manage.py` CLI invocation.
from common.warmup import warm_recommendation_engine  # noqa: E402
from config.settings import validate_runtime  # noqa: E402

validate_runtime()
application = get_wsgi_application()
warm_recommendation_engine()
