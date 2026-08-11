"""One-shot catalogue synchronisation, for cron (cPanel) rather than the
in-process `run_scheduler` command (Docker). Wraps the same job body so the
two deployment shapes share one implementation — see
`sync/management/commands/run_scheduler.py`'s `job_sync()`.
"""

from __future__ import annotations

from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "Run one incremental catalogue synchronisation (+ reindex if anything changed)."

    def handle(self, *args, **options):
        from sync.management.commands.run_scheduler import job_sync

        job_sync()
