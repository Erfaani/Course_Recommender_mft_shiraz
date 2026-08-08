# Developer Guide

## Contents

- [Local setup](#local-setup)
- [Project map](#project-map)
- [Database schema](#database-schema)
- [Testing](#testing)
- [Common tasks](#common-tasks)
- [Working with Persian text](#working-with-persian-text)
- [Conventions](#conventions)
- [Pitfalls](#pitfalls)

---

## Local setup

### Backend

```bash
cd backend
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt

# Postgres for development
docker run -d --name mft-pg -p 5432:5432 \
  -e POSTGRES_USER=mft -e POSTGRES_PASSWORD=mft -e POSTGRES_DB=mft_recommender \
  postgres:17-alpine

cp ../.env.example ../.env          # set POSTGRES_HOST=localhost
alembic upgrade head
python -m app.db.seeds.run
uvicorn app.main:app --reload
```

`http://localhost:8000/docs` for interactive OpenAPI (local environment only).

### Frontend

```bash
cd frontend
npm install
npm run dev                         # copies the font, then starts on :3000
```

`next.config.mjs` proxies `/api/*` to `localhost:8000` in development, so requests
stay same-origin and no CORS configuration is needed.

### Without downloading a model

The first embedding call downloads ~120 MB. To skip it entirely — useful in CI or
on a slow connection:

```dotenv
EMBEDDING_MODEL=hashing-384
```

That selects `HashingBackend`, a deterministic bag-of-tokens projection. It is
**not semantically meaningful** — recommendations will be poor. It exists so the
API and test suite run without a model, and it is never selected silently: a
silent downgrade would make quality collapse with no visible cause.

---

## Project map

```
backend/app/
├── domain/enums.py        Pure domain values. Imports NOTHING — not even SQLAlchemy
├── models/                ORM. 25 tables across 5 modules
├── db/
│   ├── base.py            Declarative base, mixins, pg_enum() helper
│   ├── session.py         Async engine, request-scoped and job-scoped sessions
│   └── seeds/             Idempotent questionnaire, departments, bootstrap admin
├── nlp/
│   ├── persian.py         Digits, ZWNJ, numerals, whole-word matching. START HERE
│   ├── pipeline.py        Payload + HTML → CourseDraft
│   ├── embeddings.py      Local sentence-transformers behind a Protocol
│   └── vector_store.py    Chroma + FAISS behind one interface
├── sync/
│   ├── wordpress_client.py  Polite, retrying, capability-probing REST client
│   ├── extractors.py        Persian prose → structured fields. Read the docstrings
│   └── synchronizer.py      Create/update/delete detection, curation protection
├── recommender/
│   ├── engine.py          Pure hybrid ranking. No I/O
│   ├── rules.py           Hard filters + soft scores + reason codes
│   ├── dedupe.py          Cohort collapsing
│   ├── learning_path.py   Pedagogical ordering
│   ├── profile.py         Answers → UserProfile
│   └── taxonomy.py        Interests ↔ the site's real categories
├── llm/provider.py        Local templates (default) + optional providers
├── services/              Orchestration; owns transactions
├── api/                   HTTP only. No business logic
└── worker/scheduler.py    APScheduler jobs

frontend/src/
├── app/                   App Router. `(admin)` is client-gated, API-enforced
├── components/
│   ├── wizard/            Data-driven, renders whatever the API returns
│   ├── recommendation/    Cards, match ring, learning-path timeline
│   ├── courses/           Browse and detail
│   ├── admin/             Shell, login, stat cards, bar lists
│   └── ui/                Primitives (button, badge, icon registry)
└── lib/
    ├── api.ts             Public client; session persistence
    ├── admin-api.ts       Admin client; token refresh, 401 → login
    └── format.ts          Persian digits, prices, durations
```

**Read `nlp/persian.py` first.** Every text path depends on it, and its behaviour
is not guessable from the outside.

---

## Database schema

25 tables. The groupings and the non-obvious columns:

### Catalogue

| Table | Notes |
|---|---|
| `courses` | 57 columns, **30 nullable**. `content_hash` drives change detection; `curated_fields` protects human edits; `embedding_hash` skips re-embedding |
| `categories` | Mirrors `product_cat`. `is_archive_bucket` marks «دوره های برگزاره شده» |
| `skills`, `tags` | `skills.canonical_id` collapses synonyms |
| `schedules` | Cohort runs. Keeps the original Jalali string verbatim — the conversion is lossy for partial dates |
| `course_media` | Featured image and gallery |
| `departments` | Platform-side grouping over the site's flat taxonomy |

Association tables carry data: `course_skills.confidence` records extraction
certainty, `course_categories.is_primary` picks the card label.

### Questionnaire

`questions` + `question_options` + `questionnaire_answers`. The wizard **is** these
rows. `question_options.signals` (JSONB) connects an answer to the engine.
Answers are append-only with a `revision` counter, and `question_key` is
denormalised onto the answer so history stays readable if a question is removed.

### Recommendations

`recommendation_runs` stores the profile snapshot, the weights in force and the
engine version — that is what makes a six-month-old recommendation
reconstructible. `recommendation_items` stores the per-signal breakdown and
`reason_codes`. `learning_paths` + `learning_path_steps`; a step's `course_id` is
nullable because a stage may describe a competency the institute does not offer.

### Identity and operations

`users`, `user_sessions` (anonymous-capable), `refresh_tokens` (SHA-256 digests
only, with `replaced_by_id` for replay detection), `sync_runs`, `sync_item_logs`,
`system_settings`, `course_view_events`.

### Enum labels

Native PostgreSQL enums storing **member values**, not names:

```sql
CREATE TYPE course_status AS ENUM ('active', 'archived', 'hidden', 'deleted', 'draft');
```

Always build them with `pg_enum()` from `app/db/base.py`. SQLAlchemy's default
persists member *names* (`'ACTIVE'`), which is invisible through the ORM but breaks
the moment raw SQL touches the column — as the partial index
`WHERE status = 'active'` in migration `0001` does.

---

## Testing

```bash
cd backend
python -m pytest tests/ -q                       # 77 tests, <1s
python -m pytest tests/test_extractors.py -v     # extraction only
```

The suite needs no database and no model. Every case in `test_extractors.py` came
from running against the **live** catalogue, and each docstring records the actual
failure mode — the regressions are not obvious from the code.

Two invariants are worth never breaking:

**Unknown is not bad** (`test_recommender.py::TestUnknownIsNotBad`). Missing
upstream data must score `NEUTRAL` and emit no reason code. Duration is
unpublished for 93% of courses; penalising absence would collapse the catalogue.

**Cohort dedupe must not over-merge.** `زبان انگلیسی A1.1` and `B2.1` are different
courses. Only *explicitly labelled* cohort markers may be stripped.

### Validating against the live site

`docs/wordpress-integration.md` records the audit. To re-run it after changing
extraction, write a throwaway script against `wp/v2/product` and measure coverage
per field. Keep concurrency ≤4 and ≥250 ms between requests — this is a live site
serving real students.

---

## Common tasks

### Add a questionnaire question

No deploy needed for content-only changes.

1. Append to `QUESTIONNAIRE` in `backend/app/db/seeds/questionnaire.py`.
2. If it maps to a new scoring dimension, add an enum in `domain/enums.py`, read
   it in `recommender/profile.py`, score it in `recommender/rules.py`, and add a
   Persian label in `api/v1/labels.py`.
3. `python -m app.db.seeds.run` — idempotent; matches by `key` and updates in
   place, so stored answers keep resolving.

The frontend needs no change: the wizard renders whatever the API returns, driven
by `type`, `min_selections` and `max_selections`.

### Add a reason code

1. Define the constant and emit a `Reason` in `recommender/rules.py`.
2. Add a Persian template to `REASON_TEMPLATES_FA` in `llm/provider.py`.

An unknown code renders as nothing rather than a broken placeholder, so step 2 is
required for it to appear — but forgetting it cannot break a response.

### Improve an extractor

1. Add a failing case to `tests/test_extractors.py` with a docstring explaining
   the real-world failure.
2. Fix `sync/extractors.py`.
3. Re-run the suite, then re-measure coverage against the live site.
4. `POST /admin/sync {"full": true}` — a normal sync skips unchanged courses by
   content hash, so improved logic would not be applied without `full`.

### Add an API endpoint

Router in `api/v1/routers/`, schema in `api/v1/schemas.py`, logic in `services/`.
Handlers must not contain business logic — that is what keeps the engine testable
without HTTP.

### Change the embedding model

Set `EMBEDDING_MODEL` and `EMBEDDING_DIMENSIONS`, then **`POST /admin/reindex`**.
Vectors from different models are not comparable; skipping the reindex degrades
every recommendation silently.

---

## Working with Persian text

The details that cause real bugs:

| Issue | Rule |
|---|---|
| **Digits** | Three scripts occur: ASCII, Persian `۰-۹` (U+06F0), Arabic-Indic `٠-٩` (U+0660). Always `normalize()` before comparing or parsing |
| **ZWNJ** (U+200C) | Semantically meaningful — «می‌روم» is one word. `normalize()` preserves it and strips other zero-width characters |
| **Arabic letter forms** | `ي`/`ك` must fold to `ی`/`ک`, or a word fails to match itself |
| **Word boundaries** | `\b` is unreliable for Persian. Use `contains_term()`, never `in` — a substring test matched «کالی» (Kali Linux) inside Persian tax vocabulary |
| **Decimal separators** | `٫` (U+066B) normalises to `.`. `parse_persian_decimal` keeps decimals intact |
| **Numerals as words** | «۲ میلیون و ۵۰۰ هزار» = 2,500,000. Handled by `parse_persian_decimal` |
| **Rial vs Toman** | 1 Toman = 10 Rial. `extract_price` converts; getting it wrong inflates prices tenfold |

### RTL in the frontend

`dir="rtl"` is set once on `<html>`. Use **logical** properties everywhere —
`ps-*`/`pe-*`, `ms-*`/`me-*`, `start-*`/`end-*` — never `pl-*`/`pr-*`. The layout
then mirrors with no RTL-specific overrides.

Two exceptions need explicit isolation:

```tsx
<span className="latin">MS Project</span>   {/* dir:ltr + unicode-bidi:isolate */}
<input dir="ltr" />                          {/* emails, cron, numbers */}
```

Without that, «دوره C#» renders with the `#` on the wrong side.

Persian numerals are display-only: `toPersianDigits()` at the render boundary, and
never on a value being sent back to the API.

---

## Conventions

**English code, Persian content.** Persian appears in exactly three places: the
questionnaire rows, `REASON_TEMPLATES_FA` (coupled to the codes that produce it),
and the frontend. Never in column names, enum values, log events or comments.

**`NULL` means unknown.** Never substitute a zero or a false. Both the API schemas
and the UI omit absent fields rather than showing a placeholder.

**Confidence travels with extracted values.** An extractor returns `Extracted`
with a confidence; a confidence of 0 marks a default, not a finding, and is
excluded from scoring.

**Comments explain *why*.** The code says what it does. Comments carry the
reasoning a reader cannot recover — especially where behaviour looks wrong until
you know the upstream data.

**Type hints throughout.** Backend fully annotated; frontend `strict` with
`noUncheckedIndexedAccess`.

---

## Pitfalls

| Pitfall | Consequence |
|---|---|
| `SAEnum(...)` instead of `pg_enum(...)` | Stores `'ACTIVE'`; raw SQL comparing `'active'` silently matches nothing |
| Substring matching Persian terms | False positives like «کالی» inside unrelated words. Use `contains_term()` |
| Scoring missing data as poor fit | Collapses the catalogue. See `TestUnknownIsNotBad` |
| Forgetting `POST /admin/reindex` after a model change | Recommendations degrade with no error |
| Normal sync after improving an extractor | Content hash skips everything. Use `{"full": true}` |
| A non-reentrant lock in the vector store | `FaissVectorStore` mutators hold the lock then call `_ensure_index`, which locks again. It is an `RLock` for exactly this reason |
| `useSearchParams()` without Suspense | Next.js build failure during static generation |
| Changing `NEXT_PUBLIC_*` without rebuilding `web` | Values are inlined at build time; a restart changes nothing |
| Reusing a request session in a background task | The session closes with the response. Use `session_scope()` |
| Mutable class attributes holding ORM objects | Leaks detached instances across sessions. `CourseSynchronizer._skill_cache` is per-instance for this reason |
| Trusting the role claim in a JWT | Authorisation re-reads the role from the database so demotions take effect immediately |
