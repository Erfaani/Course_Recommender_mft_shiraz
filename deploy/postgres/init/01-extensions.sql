-- Extensions required by the schema.
--
-- Runs once, on first cluster initialisation (docker-entrypoint-initdb.d
-- scripts never re-run against an existing data directory), which is why
-- `docker-compose.yml` already mounts this folder — it referenced it before
-- this file existed, closing a gap where the trigram course-title index
-- would fail to migrate on a truly fresh database.
--
-- pg_trgm  Trigram similarity, backs the GIN index on courses.title_fa used
--          for fuzzy Persian search (catalog.models.Course.Meta.indexes).
-- unaccent Accent/diacritic-insensitive matching. Not load-bearing for any
--          index today, but harmless to enable alongside pg_trgm and
--          expected by a couple of Persian-text code paths that reference
--          it defensively.
CREATE EXTENSION IF NOT EXISTS pg_trgm;
CREATE EXTENSION IF NOT EXISTS unaccent;
