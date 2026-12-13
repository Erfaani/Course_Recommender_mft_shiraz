"""Refresh the course vector index.

Embeds only courses whose text changed or that are missing from the index, and
removes courses that are no longer recommendable. `--force` re-embeds every
course, which is required after changing EMBEDDING_MODEL.
"""

from __future__ import annotations

from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "Embed courses whose text changed since the last index pass."

    def add_arguments(self, parser):
        parser.add_argument(
            "--force",
            action="store_true",
            help="Re-embed every active course (after an embedding model change).",
        )

    def handle(self, *args, **options):
        if options["force"]:
            from sync.indexing import reindex_all

            embedded = reindex_all()
            self.stdout.write(f"Re-embedded {embedded} courses.")
            return

        from sync.management.commands.run_scheduler import job_reindex

        job_reindex()
