# MFT Shiraz — AI Course Recommendation Platform

An AI-powered course recommendation platform for **مجتمع فنی تهران — نمایندگی شیراز**
([mftshiraz.ir](https://mftshiraz.ir)). It synchronises the institute's live course
catalogue, understands each course through a local NLP pipeline, and recommends
the best five courses for a prospective student with an explanation of *why*.

**Runs entirely on open-source models. No paid API is required for any feature.**
Commercial LLM providers (OpenAI / Anthropic / Gemini) are optional and only
rephrase explanations the engine already produced.

The entire learner-facing experience is Persian (RTL). All code, schema, comments
and documentation are English.

---

## Table of contents

- [What makes this build different](#what-makes-this-build-different)
- [Architecture](#architecture)
- [Quick start](#quick-start)
- [Project structure](#project-structure)
- [How recommendation works](#how-recommendation-works)
- [Configuration](#configuration)
- [Operations](#operations)
- [Testing](#testing)
- [Documentation](#documentation)

---

## What makes this build different

Before writing the recommendation engine, the upstream site was audited. The
findings changed the design substantially, and are recorded in
**[docs/wordpress-integration.md](docs/wordpress-integration.md)**.

| The brief assumed | What the live site actually does |
|---|---|
| A `course-category` taxonomy at `/course-category/` | **404.** Courses are WooCommerce `product` posts under `product_cat` |
| Structured course fields | Only title/category/image are structured. Duration, prerequisites, objectives and certificates are **Persian prose** |
| Store API for prices | `wc/store/v1/products` returns **HTTP 500**. Prices exist only in rendered page HTML |

Measured extraction coverage over a 30-course sample spanning the catalogue:

| Field | Coverage | Consequence |
|---|---:|---|
| Price | **100%** | Reliable; budget filtering works |
| Learning objectives | 90% | Shown on cards |
| Certificate | 70% | Boosted for employment/immigration goals |
| Delivery mode | 67% | Soft signal, never a hard filter |
| Prerequisites | 40% | Tri-state: required / explicitly none / unstated |
| **Duration** | **7%** | **Effectively unpublished** — see below |

### Three design decisions that follow from the data

**1. Unknown is never treated as bad.** Because duration is missing for 93% of
courses, scoring it as a poor fit would collapse the catalogue to a handful of
well-documented courses. Every scorer returns a *neutral* score for missing data
and emits no reason code either way, so a user is never told a course "fits your
schedule" on the basis of a field nobody filled in.
(`backend/app/recommender/rules.py`)

**2. Difficulty needs linguistic care.** Two false-positive classes were found
against live data and fixed:

- `تخصصی` / `حرفه‌ای` are *marketing adjectives* («آموزش تخصصی دوخت مانتو»), not
  levels. Matching them tagged absolute-beginner sewing workshops as `advanced`.
- `پایه و پیشرفته` ("basic **and** advanced") describes curriculum *coverage*. Read
  as a level it would exclude the very beginners the course targets, so a stated
  level *range* now resolves to the bottom of that range.

**3. `آنلاین` is a false friend.** On this site it appears only as
«ثبت‌نام آنلاین» (online *enrolment*) and as a subject («بازاریابی آنلاین») — on
workshops that state a physical venue. Naive matching labelled in-person
workshops `online`, the most damaging possible error since delivery mode is a
filter. Commerce and topic contexts are now excised before matching.

****4. Generic marketing terms poisoned interest matching.** Caught by reading the
explanations from a real end-to-end run: an **InDesign** course was recommended to
an *accounting* profile, and the card claimed «با حوزه‌های مورد علاقه شما همخوانی
دارد» — a false factual statement. The sole matching keyword was `بازار کار`
("job market"), a sales phrase appearing on courses of every subject. Same class
of problem: `طراحی` ("design") matched ICDL and HR courses, `دیجیتال` ("digital")
matched InDesign for a photography interest.

`taxonomy.GENERIC_TERM_DENYLIST` plus a `validate_interest_keywords()` guard now
make this a CI failure rather than a silent quality regression.

**Plus cohort de-duplication.** The institute publishes each intake as a separate
product (`حسابداری جامع … گروه 64`, `… گروه 72`). Without collapsing them, one
course family could occupy several of the five result slots. Genuine level
sequences (`زبان انگلیسی A1.1` vs `B2.1`) are preserved.
(`backend/app/recommender/dedupe.py`)

Every one of these is locked in by a regression test in
`backend/tests/test_extractors.py` or `test_taxonomy.py`, with the failure mode
recorded in the docstring.

### Verification status

| Check | Result |
|---|---|
| Test suite | **96 passing** (`pytest tests/`) |
| Schema against real PostgreSQL 17 | `alembic upgrade head` → **25 tables, 10 enums, 47 indexes**, `pg_trgm` + `unaccent` |
| Migration offline review | `alembic upgrade head --sql` and `downgrade 0001:base --sql` both generate valid SQL |
| Seeds | Idempotent — verified by running twice |
| Live synchronisation | 40-course slice from mftshiraz.ir: **0 failures**, prices extracted |
| Change detection | Re-run reported **40 unchanged, 0 updated** |
| End-to-end recommendation | Real courses → embeddings → ranked results with Persian explanations → learning path → persisted run |
| Frontend typecheck | Clean (`strict` + `noUncheckedIndexedAccess`) |
| Frontend production build | Passes — 13 routes, 103 kB shared JS |
| Dependency audit | `next` upgraded off CVE-2025-66478; `sharp`/libvips CVEs cleared via override |

---

## Architecture

```
                         ┌──────────────┐
   Browser  ──────────────►    nginx    │  TLS, rate limits, caching, CSP
   (Persian RTL)          └──┬───────┬──┘
                             │       │
                  ┌──────────▼─┐   ┌─▼──────────────┐
                  │  Next.js   │   │    FastAPI     │
                  │  (web)     │   │    (api)       │
                  └────────────┘   └─┬───┬───┬──────┘
                                     │   │   │
        ┌────────────────────────────┘   │   └──────────────┐
        │                                │                  │
┌───────▼────────┐            ┌──────────▼──────┐   ┌───────▼────────┐
│  PostgreSQL 17 │            │  Vector store   │   │     Redis      │
│  25 tables     │            │ Chroma / FAISS  │   │  cache/queue   │
└────────────────┘            └─────────────────┘   └────────────────┘
        ▲
        │  nightly sync (scheduler container)
┌───────┴──────────────────────────────────────────┐
│  mftshiraz.ir — WordPress + WooCommerce          │
│  wp/v2/product  +  rendered HTML (prices)        │
└──────────────────────────────────────────────────┘
```

**Clean architecture, strictly layered.** `api → services → repositories/models`,
with the recommendation engine and NLP pipeline as pure, dependency-free modules.
The engine is a pure function of `(UserProfile, list[Course])`, which is why it is
fully unit-testable without a database — see `backend/tests/test_recommender.py`.

Domain enums live in `app/domain/enums.py` with **no** SQLAlchemy import, so the
domain layer never depends on persistence.

---

## Quick start

### With Docker (recommended)

```bash
cp .env.example .env
# Set SECRET_KEY, POSTGRES_PASSWORD and FIRST_ADMIN_PASSWORD — startup refuses
# the defaults when ENVIRONMENT=production.
docker compose up -d --build
```

Then populate the catalogue (the first run fetches 266 courses under a politeness
delay, so it takes a few minutes):

```bash
# Log in and trigger the first synchronisation.
TOKEN=$(curl -s -X POST localhost/api/v1/auth/login \
  -H 'Content-Type: application/json' \
  -d '{"email":"admin@mftshiraz.ir","password":"<your password>"}' | jq -r .access_token)

curl -X POST localhost/api/v1/admin/sync \
  -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -d '{"full": true}'

# Build the embedding index once courses are stored.
curl -X POST localhost/api/v1/admin/reindex -H "Authorization: Bearer $TOKEN"
```

| Service | URL |
|---|---|
| Web app | http://localhost |
| API docs | http://localhost/docs *(local environment only)* |
| Health | http://localhost/health |

### Local development

```bash
# Backend
cd backend
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
alembic upgrade head
python -m app.db.seeds.run
uvicorn app.main:app --reload

# Frontend (separate terminal)
cd frontend
npm install
npm run dev     # proxies /api to localhost:8000 — no CORS setup needed
```

> **Font asset:** place the Vazirmatn variable font at
> `frontend/public/fonts/Vazirmatn[wght].woff2`
> (from [rastikerdar/vazirmatn](https://github.com/rastikerdar/vazirmatn), SIL OFL).
> It is self-hosted because the CSP forbids external font hosts and Google Fonts
> is unreliable for Iranian users.

---

## Project structure

```
backend/
├── app/
│   ├── api/               HTTP layer only — no business logic
│   │   ├── deps.py        DB session, auth, RBAC, wizard session resolution
│   │   └── v1/
│   │       ├── routers/   wizard · courses · auth · admin
│   │       ├── schemas.py Wire contracts (separate from ORM by design)
│   │       ├── labels.py  Persian labels for enum values
│   │       └── serializers.py
│   ├── core/              config · security (Argon2id + JWT) · logging
│   ├── domain/enums.py    Pure domain values, zero dependencies
│   ├── models/            25 tables across 5 modules
│   ├── db/                base · session · Alembic · seeds
│   ├── nlp/
│   │   ├── persian.py     Digits, ZWNJ, numerals, whole-word matching
│   │   ├── pipeline.py    Enrichment: keywords, skills, schedule
│   │   ├── embeddings.py  Local sentence-transformers
│   │   └── vector_store.py Chroma + FAISS behind one interface
│   ├── recommender/
│   │   ├── engine.py      Hybrid ranking
│   │   ├── rules.py       Hard filters + soft scores + reason codes
│   │   ├── dedupe.py      Cohort collapsing
│   │   ├── learning_path.py Pedagogical ordering
│   │   ├── profile.py     Answers → UserProfile
│   │   └── taxonomy.py    Interests ↔ real site categories
│   ├── sync/
│   │   ├── wordpress_client.py  Polite, retrying REST client
│   │   ├── extractors.py        Persian prose → structured fields
│   │   └── synchronizer.py      Create/update/delete detection
│   ├── llm/provider.py    Local templates + optional providers
│   └── services/          recommendation · analytics · indexing
└── tests/                 77 tests

frontend/
├── src/
│   ├── app/               App Router: landing · wizard · results
│   ├── components/
│   │   ├── wizard/        Data-driven multi-step wizard
│   │   ├── recommendation/ Cards, match ring, learning path
│   │   ├── landing/       Page sections
│   │   └── ui/            Primitives
│   └── lib/               api.ts (typed client) · format.ts (Persian)
deploy/nginx/              Production nginx config
docs/                      Architecture and integration docs
```

---

## How recommendation works

A **hybrid** engine, blending four signals with configurable weights:

| Signal | Default weight | What it contributes |
|---|---:|---|
| Semantic similarity | 0.35 | Local sentence embeddings over course text |
| Content overlap | 0.25 | Exact keyword matching — catches `CCNA`, `MS Project` that embeddings blur |
| Rule fit | 0.30 | Level, budget, interests, outcome, prerequisites, delivery, time |
| Popularity | 0.10 | Click-through and feedback, normalised |

Weights must sum to `1.0`; startup fails otherwise.

**Pipeline:** semantic k-NN retrieval → hard filters → weighted scoring → cohort
de-duplication → confidence gate → explanation.

Two behaviours worth knowing:

- **Weak matches are withheld, not padded.** Below `MIN_CONFIDENCE_THRESHOLD` a
  course is dropped, so an empty result page is an honest outcome with an
  explanation rather than five irrelevant courses.
- **A single relaxed retry.** If strict filtering returns nothing (usually a tight
  budget), the engine retries with budget enforcement off and flags the run
  `used_fallback` — surfaced to the user *and* recorded for analytics.

Every run is persisted in full: the profile snapshot, the weights in force, the
engine version, and a per-course score breakdown. A recommendation from six
months ago is reconstructible.

### Explainability

Explanations are built from **reason codes** the scorer emitted, rendered through
Persian templates:

```
این دوره به شما پیشنهاد شده زیرا:
✓ با سطح فعلی شما (مبتدی) سازگار است.
✓ با حوزه‌های مورد علاقه شما همخوانی دارد.
✓ در بودجه شما قرار می‌گیرد.
✓ پیش‌نیاز خاصی ندارد و از پایه شروع می‌شود.
```

The default explainer is **deliberately template-based, not generative** — and it
is the safer choice, not a stopgap. A template driven by reason codes *cannot*
claim a course fits your schedule when duration is unknown. On this catalogue,
where 93% of durations are missing, a generative model easily would. Negative
reasons are shown as caveats rather than hidden.

---

## Configuration

Every setting is an environment variable; see [`.env.example`](.env.example) for the
annotated list. The ones that matter most:

| Variable | Default | Notes |
|---|---|---|
| `SECRET_KEY` | — | **Required.** Startup fails on the dev default in production |
| `EMBEDDING_MODEL` | `paraphrase-multilingual-MiniLM-L12-v2` | Local, Apache-2.0, ~120 MB. **Run `/admin/reindex` after changing** |
| `VECTOR_BACKEND` | `chroma` | or `faiss` |
| `LLM_PROVIDER` | `local` | `local` needs no key and is the default |
| `WP_MAX_CONCURRENCY` | `4` | Politeness cap — this is a live institute site |
| `MIN_CONFIDENCE_THRESHOLD` | `0.30` | Below this, courses are withheld |

---

## Operations

| Task | How |
|---|---|
| Trigger sync | `POST /api/v1/admin/sync` (admin) |
| Sync history | `GET /api/v1/admin/sync/runs` |
| Curation queue | `GET /api/v1/admin/courses?needs_curation=true` |
| Edit metadata | `PATCH /api/v1/admin/courses/{id}` — edited fields become **immune to sync overwrites** |
| Rebuild index | `POST /api/v1/admin/reindex` |
| AI insights | `GET /api/v1/admin/analytics/insights` |
| Health | `GET /health` — reports each dependency separately |

**Curation matters here.** Because the upstream site publishes so little
structured data, `GET /admin/courses?needs_curation=true` returns the courses
whose extraction is incomplete, ranked worst-first. Anything a staff member
corrects is recorded in `Course.curated_fields` and never overwritten by a later
sync — without that guarantee, manual correction would be pointless.

**Politeness.** The synchroniser caps concurrency at 4, waits ≥250 ms between
requests, sends conditional requests, skips unchanged courses by content hash,
identifies itself in the `User-Agent`, and backs off exponentially on 429/5xx.

---

## Testing

```bash
cd backend && python -m pytest tests/ -q       # 77 tests
```

Coverage focuses on what actually broke against real data: Persian number
parsing, normalisation idempotency, whole-word matching, price extraction, the
difficulty and delivery false positives, cohort de-duplication, and the
"unknown ≠ bad" invariants.

---

## Documentation

| Document | Contents |
|---|---|
| [docs/architecture.md](docs/architecture.md) | Topology, layering, request flows, engine internals, and the explicit trade-offs (including where each one breaks) |
| [docs/api-reference.md](docs/api-reference.md) | All 30 endpoints, with the nullability and reason-code contracts |
| [docs/deployment.md](docs/deployment.md) | First deploy, TLS, backup/restore, upgrades, troubleshooting, scaling past one replica |
| [docs/developer-guide.md](docs/developer-guide.md) | Local setup, project map, schema, common tasks, Persian text rules, pitfalls |
| [docs/wordpress-integration.md](docs/wordpress-integration.md) | Upstream audit, endpoint availability, measured coverage, design consequences |
| [.env.example](.env.example) | Annotated configuration reference |
| `/docs` (running app) | Interactive OpenAPI, local environment only |

---

## Licence and attribution

Course content belongs to مجتمع فنی تهران — نمایندگی شیراز. This platform
recommends courses and links to the institute's official pages for enrolment; it
does not process payments or replace the official catalogue.
