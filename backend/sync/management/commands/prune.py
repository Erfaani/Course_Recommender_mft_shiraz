"""One-shot retention housekeeping, for cron (cPanel) rather than the
in-process `run_scheduler` command (Docker). Wraps the same job body — see
`sync/management/commands/run_scheduler.py`'s `job_prune()`.
"""

from __future__ import annotations

from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "Expire old refresh tokens/events and release crashed sync runs."

    def handle(self, *args, **options):
        from sync.management.commands.run_scheduler import job_prune

        job_prune()
