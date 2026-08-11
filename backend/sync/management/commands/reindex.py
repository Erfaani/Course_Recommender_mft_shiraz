"""One-shot embedding reindex, for cron (cPanel) rather than the in-process
`run_scheduler` command (Docker). Wraps the same job body — see
`sync/management/commands/run_scheduler.py`'s `job_reindex()`.
"""

from __future__ import annotations

from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "Embed courses whose text changed since the last index pass."

    def handle(self, *args, **options):
        from sync.management.commands.run_scheduler import job_reindex

        job_reindex()
