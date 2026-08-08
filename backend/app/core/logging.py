"""Structured logging configuration.

JSON in production so logs are queryable by a collector; coloured key-value
output locally, where a human reads them. Context variables bound per request
(request id, path) are merged into every event automatically, which is what makes
a single request traceable across the sync, NLP and recommendation layers.
"""

from __future__ import annotations

import logging
import sys

import structlog

from app.core.config import settings


def configure_logging() -> None:
    """Configure structlog and route stdlib logging through it."""
    level = getattr(logging, settings.LOG_LEVEL.upper(), logging.INFO)

    shared_processors: list[structlog.types.Processor] = [
        structlog.contextvars.merge_contextvars,
        structlog.stdlib.add_log_level,
        structlog.stdlib.add_logger_name,
        structlog.processors.TimeStamper(fmt="iso", utc=True),
        structlog.processors.StackInfoRenderer(),
        structlog.processors.UnicodeDecoder(),
    ]

    if settings.LOG_JSON:
        renderer: structlog.types.Processor = structlog.processors.JSONRenderer(
            # Persian log content must survive as readable text, not \uXXXX.
            ensure_ascii=False
        )
    else:
        renderer = structlog.dev.ConsoleRenderer(colors=True)

    # structlog is routed *through* stdlib logging rather than printing directly.
    # This is what lets `add_logger_name` work and puts application events and
    # third-party output (uvicorn, sqlalchemy) through one formatter, so a log
    # collector sees a single consistent schema.
    structlog.configure(
        processors=[
            *shared_processors,
            # Hands the event dict to ProcessorFormatter, which applies the
            # renderer below. Must be the final processor in this chain.
            structlog.stdlib.ProcessorFormatter.wrap_for_formatter,
        ],
        logger_factory=structlog.stdlib.LoggerFactory(),
        wrapper_class=structlog.stdlib.BoundLogger,
        cache_logger_on_first_use=True,
    )

    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(
        structlog.stdlib.ProcessorFormatter(
            # Applied to records emitted by non-structlog loggers, so their
            # output gains the same timestamp and level fields.
            foreign_pre_chain=[
                *shared_processors,
                structlog.processors.format_exc_info,
            ],
            processors=[
                structlog.stdlib.ProcessorFormatter.remove_processors_meta,
                structlog.processors.format_exc_info,
                renderer,
            ],
        )
    )
    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(level)

    # Access logs duplicate our own request middleware; SQL echo is controlled
    # by DB_ECHO rather than log level.
    logging.getLogger("uvicorn.access").disabled = True
    logging.getLogger("sqlalchemy.engine").setLevel(
        logging.INFO if settings.DB_ECHO else logging.WARNING
    )
