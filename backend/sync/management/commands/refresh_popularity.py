"""One-shot popularity recomputation, for cron (cPanel) rather than the
in-process `run_scheduler` command (Docker). Wraps the same job body — see
`sync/management/commands/run_scheduler.py`'s `job_refresh_popularity()`.
"""

from __future__ import annotations

from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "Recompute popularity priors from accumulated engagement data."

    def handle(self, *args, **options):
        from sync.management.commands.run_scheduler import job_refresh_popularity

        job_refresh_popularity()
