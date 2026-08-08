# Architecture

## Contents

- [Guiding constraints](#guiding-constraints)
- [System topology](#system-topology)
- [Layering](#layering)
- [Request flows](#request-flows)
- [The recommendation engine](#the-recommendation-engine)
- [Data acquisition](#data-acquisition)
- [AI components](#ai-components)
- [Cross-cutting concerns](#cross-cutting-concerns)
- [Deliberate trade-offs](#deliberate-trade-offs)

---

## Guiding constraints

Three constraints shaped every significant decision. They are worth stating first,
because much of the design looks arbitrary without them.

**1. The data source is poor and cannot be changed.** The institute's WordPress
site publishes courses as WooCommerce products with almost no structured
metadata — see [`wordpress-integration.md`](wordpress-integration.md). Price is
recoverable from page HTML; duration is absent for 93% of courses; delivery mode
for 33%. The platform cannot fix the source, so it must be *honest about
uncertainty* instead. This is why `NULL` is a first-class value throughout, why
every extractor reports a confidence, and why scoring treats "unknown" as neutral
rather than bad.

**2. No paid AI API may be required.** Embeddings run locally via
sentence-transformers; explanations are generated from the engine's own reason
codes by deterministic Persian templates. Commercial LLM providers are an
optional enhancement behind an interface, never a dependency.

**3. The user-facing product is entirely Persian; the codebase is entirely
English.** Persian text exists in exactly three places: the questionnaire rows
(content authored by staff), the reason-code templates in `app/llm/provider.py`
(coupled to the codes that produce them), and the frontend. Nothing else —
column names, enum values, log events, comments — contains Persian.

---

## System topology

```
                            ┌─────────────────┐
                            │     Browser     │
                            │  Persian, RTL   │
                            └────────┬────────┘
                                     │ HTTPS
                            ┌────────▼────────┐
                            │      nginx      │  TLS · rate limits · CSP
                            │                 │  caches catalogue reads
                            └───┬─────────┬───┘
                    /_next, /   │         │  /api/*
                     ┌──────────▼──┐   ┌──▼──────────────┐
                     │   Next.js   │   │     FastAPI     │
                     │    (web)    │──▶│      (api)      │
                     └─────────────┘   └──┬───┬───┬──────┘
                       SSR uses the       │   │   │
                       internal network   │   │   │
                ┌─────────────────────────┘   │   └───────────────┐
                │                             │                   │
        ┌───────▼────────┐          ┌─────────▼────────┐  ┌───────▼───────┐
        │  PostgreSQL 17 │          │   Vector store   │  │     Redis     │
        │   25 tables    │          │ Chroma or FAISS  │  │  cache/locks  │
        └───────▲────────┘          └─────────▲────────┘  └───────────────┘
                │                             │
                │      ┌──────────────────────┘
                │      │
        ┌───────┴──────┴──────┐
        │     scheduler       │  APScheduler: sync · reindex · popularity · prune
        └──────────┬──────────┘
                   │ polite HTTP (≤4 concurrent, ≥250 ms apart)
        ┌──────────▼─────────────────────────────┐
        │  mftshiraz.ir — WordPress + WooCommerce │
        └────────────────────────────────────────┘
```

**Why the scheduler is a separate container.** A full synchronisation fetches 266
pages under a politeness delay and takes minutes. Inside the API it would compete
with request handling, and any horizontal scaling of the API would duplicate every
cron job. As a separate service it shares the image and the code but not the
lifecycle.

**Why nginx caches the catalogue.** `GET /api/v1/courses`, `/categories`,
`/questionnaire` and `/labels` are identical for every visitor and change only
when a sync runs. A 5-minute edge cache removes almost all read load, and
`proxy_cache_use_stale` keeps the site browsable during an API restart.

---

## Layering

Dependencies point in one direction only.

```
        ┌──────────────────────────────────────────────┐
        │  api/          routers · schemas · deps      │  HTTP only
        └───────────────────────┬──────────────────────┘
                                │
        ┌───────────────────────▼──────────────────────┐
        │  services/     orchestration, transactions   │
        └───────┬──────────────────────────┬───────────┘
                │                          │
    ┌───────────▼──────────┐   ┌───────────▼───────────┐
    │  recommender/        │   │  sync/                │
    │  engine · rules      │   │  client · extractors  │
    │  dedupe · path       │   │  synchronizer         │
    └───────────┬──────────┘   └───────────┬───────────┘
                │                          │
    ┌───────────▼──────────────────────────▼───────────┐
    │  nlp/          persian · pipeline · embeddings    │
    │  llm/          provider abstraction               │
    └───────────────────────┬──────────────────────────┘
                            │
    ┌───────────────────────▼──────────────────────────┐
    │  models/       SQLAlchemy ORM                     │
    │  domain/       pure enums, ZERO dependencies      │
    └──────────────────────────────────────────────────┘
```

Two properties are enforced rather than merely intended:

**`domain/enums.py` imports nothing.** It was originally `models/enums.py`, which
meant importing a domain value pulled in SQLAlchemy through the package
`__init__`. Moving it made the extractors — which need `DifficultyLevel` but no
database — genuinely independent of persistence.

**The recommendation engine is a pure function.** `RecommendationEngine.recommend`
takes `(list[Course], UserProfile)` and returns a result. It performs no I/O; the
service layer loads candidates and persists the outcome. That is why
`tests/test_recommender.py` exercises real scoring behaviour with in-memory
objects and no database, fixtures or mocks.

---

## Request flows

### The wizard

```
POST /v1/sessions            → UserSession row, id returned to the browser
GET  /v1/questionnaire       → questions + options, read from the database
POST /v1/answers   (×N)      → one append-only revision per answer
POST /v1/recommendations     → the flow below
```

Answers are submitted per step, not in one batch at the end. Two consequences:
a user who abandons midway still contributes to the drop-off funnel, and the
session is resumable — `POST /v1/sessions` with an existing `X-Session-Id`
returns the answers already recorded.

### Generating a recommendation

```
 1. load answers  ──▶ newest revision per question ──▶ UserProfile
 2. load candidates ─▶ active, not hidden, not deleted (eager-loaded relations)
 3. semantic retrieval ─▶ embed the profile query ─▶ k-NN over the vector store
 4. hard filters   ──▶ drop archived / hidden / over-budget
 5. score          ──▶ 0.35·semantic + 0.25·content + 0.30·rule + 0.10·popularity
 6. dedupe         ──▶ one representative per course family
 7. confidence gate ─▶ withhold anything below MIN_CONFIDENCE_THRESHOLD
 8. explain        ──▶ reason codes ─▶ Persian sentences
 9. learning path  ──▶ pedagogical ordering of the selected courses
10. persist        ──▶ RecommendationRun + items + path
```

Step 2 loads the *entire* active catalogue — 266 rows — into memory. At this scale
that is faster than a filtered query per dimension, and it lets the engine stay
pure. This is the single most scale-sensitive decision in the system; see
[trade-offs](#deliberate-trade-offs).

If step 4 leaves nothing, one relaxed pass runs with budget enforcement disabled
and the run is flagged `used_fallback` — surfaced to the user *and* recorded, so
over-constrained profiles are measurable.

---

## The recommendation engine

### Four signals

| Signal | Weight | Purpose | Failure mode it covers |
|---|---:|---|---|
| Semantic | 0.35 | Meaning-level similarity via local embeddings | Vocabulary mismatch between user and catalogue |
| Content | 0.25 | Exact keyword overlap | Embeddings blur precise technology names (`CCNA`, `MS Project`) |
| Rule | 0.30 | Level, budget, interests, outcome, prerequisites, delivery, time | Hard requirements a similarity score cannot express |
| Popularity | 0.10 | Click-through and feedback | Cold-start ties between otherwise equal courses |

Content and semantic scoring are deliberately redundant. A user searching for
"CCNA" wants that exact course; a user describing "I want to work with networks"
needs semantic matching. Neither alone serves both.

Popularity is weighted low and derived from **click-through**, not impressions.
Impressions are a *consequence* of ranking, so feeding them back would entrench
whatever was shown first.

### Unknown is not bad

The governing rule of `recommender/rules.py`. Every scorer returns `NEUTRAL` (0.5)
and emits no reason code when its input is missing:

| Field | Coverage | Behaviour when absent |
|---|---:|---|
| Duration | 7% | Neutral. Never claims a schedule fit. |
| Delivery mode | 67% | Neutral, and `UNKNOWN` is compatible with any preference. |
| Prerequisites | 40% | Neutral. Only an explicit "none required" is rewarded. |
| Difficulty confidence | 53% | A confidence of 0 is a default, not evidence — ignored. |
| Price | 100% | `NULL` never treated as free, and never as over-budget. |

Weights are renormalised over the dimensions that actually produced a signal, so
a profile answering three questions is scored on those three rather than dragged
toward 0.5 by four neutrals.

### Cohort de-duplication

The institute publishes each intake separately. `dedupe.py` groups by a family key
derived from the title with explicit cohort markers stripped (`گروه N`, `ترم N`,
`نوبت N`, intake months). A bare trailing number is **preserved**, because it
usually carries level meaning — `زبان انگلیسی A1.1` and `B2.1` are different
courses, and `پکیج ... 1` and `... 2` are a sequence.

### Learning paths

Ordering is pedagogical, not score-based, which is the whole point — sorting by
score routinely places an advanced course before its own prerequisite. The
composite sort key is:

1. prerequisite depth, where an edge was recoverable from the prose;
2. difficulty rank;
3. position in a curated per-subject skill progression;
4. price, as a stable tie-break favouring a cheaper start.

A total order over stable proxies rather than a topological sort: the recoverable
prerequisite graph is too sparse (40% coverage, mostly prose) for a partial order
to be useful.

Calendar estimates are published only when ≥60% of steps have a *real* duration.
Otherwise `estimated_weeks` is `null` and the UI omits it.

---

## Data acquisition

### Strategy negotiation

Capabilities are **measured** on every run, not assumed — the Store API on this
site returns HTTP 500, and if the institute repairs it the synchroniser should
start using it without a code change.

```
probe wc/v3   (credentials configured?) ─▶ WC_REST   richest
probe wc/store/v1                       ─▶ (currently 500)
probe wp/v2                             ─▶ WP_REST   + HTML scrape for price
otherwise                               ─▶ SCRAPE
```

### Work avoidance

Four layers, because the target is a live production site serving real students:

1. `modified_after` on the incremental fetch;
2. conditional `If-None-Match` / `If-Modified-Since` on page fetches;
3. a **content hash** over the semantically meaningful fields — an unchanged
   course skips the database write *and* the expensive re-embedding;
4. embedding skipped unless the embedded text itself changed
   (`Course.embedding_hash`).

Deletion detection needs the full upstream ID set, which a `modified_after` query
cannot provide, so one lightweight `_fields=id` sweep always runs. If that sweep
returns an empty set the synchroniser **refuses to delete anything** — an empty
result is far more likely a fetch fault than the institute deleting its catalogue.

### Curation is protected

Fields a staff member edits are recorded in `Course.curated_fields` and skipped by
the sync writer. Without this the next sync would silently revert their work,
making the admin UI pointless.

---

## AI components

### Embeddings

`paraphrase-multilingual-MiniLM-L12-v2` — Apache-2.0, 384 dimensions, ~120 MB,
baked into the Docker image at build time so a container start never blocks on a
download and `HF_OFFLINE=true` works air-gapped.

The document builder repeats the course title. Sentence-transformers mean-pool
over tokens, so in a long document the title is diluted — and on this site every
page carries the same certificate and contact boilerplate, which would pull
unrelated courses together. Repeating the title keeps the actual subject dominant.

### Vector store

Chroma and FAISS behind one `VectorStore` protocol. At 266 courses exact search
is instantaneous, so neither uses approximate indexing: recall is 100% by
construction and there is nothing to tune.

### LLM abstraction

`LocalTemplateProvider` is the default and needs no model, network or key. It is
also the *safer* choice: a template driven by reason codes cannot claim a course
fits your schedule when duration is unknown — and with 93% of durations missing, a
generative model easily would.

Optional providers are constrained to rephrasing established facts, and
`FallbackProvider` degrades to local on any error, so an expired key affects
explanation *phrasing* and never the recommendation.

---

## Cross-cutting concerns

**Authentication.** Argon2id (OWASP profile) for passwords. Short-lived stateless
JWT access tokens; long-lived **stateful** refresh tokens stored as SHA-256
digests, single-use with rotation. Replaying a rotated token revokes the entire
chain for that user — the signal of a stolen token. Authorisation re-reads the
role from the database rather than trusting the token claim, so a demotion takes
effect immediately.

**Observability.** structlog routed through stdlib logging, so application events
and third-party output (uvicorn, SQLAlchemy) share one JSON schema. A request id
is bound per request and propagates into sync, NLP and recommendation logs.

**Health.** `/health` reports each dependency separately. A cold vector index
returns `degraded` but still serves — the API remains useful for browsing — while
the Docker health check fails only on database unreachability.

**Configuration.** Validated at startup before traffic is accepted: ranking
weights must sum to 1.0, and production refuses the development `SECRET_KEY` and
default admin password. A misconfigured deployment fails loudly instead of
serving subtly wrong recommendations.

---

## Deliberate trade-offs

Each of these is a decision, not an oversight.

**Whole catalogue loaded per recommendation.** 266 rows with eager-loaded
relations. Simple, keeps the engine pure, fast at this size. **Breaks at roughly
5,000 courses**, at which point candidate retrieval must move into SQL with the
vector store supplying the shortlist. The engine's interface already accepts a
candidate list, so this is a repository change, not a redesign.

**Prices scraped from HTML.** Fragile against a theme change, but it is the only
available source: no REST endpoint on this site exposes price. Mitigated by
extracting from the standard WooCommerce markup first, sanity-bounding the result,
recording a confidence, and reporting the failure count on every sync run.

**A curated interest vocabulary rather than a learned one.** A generic keyword
extractor produces plausible noise that then pollutes similarity scoring and the
admin's skill list. The curated list is maintenance work, but it is auditable and
its failures are visible.

**Difficulty defaults to `beginner` at confidence 0.** The catalogue is
predominantly entry-level, so this is the least-wrong default — and the zero
confidence marks it as a fallback, excludes it from scoring, and surfaces the
course in the curation queue.

**Migrations run in the API entrypoint.** Correct for a single replica and keeps
schema coupled to deploy. **Must be split into a separate job before scaling the
API horizontally**, or concurrent replicas will race on `alembic upgrade`.

**No user-facing course search ranking.** `/courses` search is a simple `ILIKE`
over title, summary and description. The semantic index exists and could power it,
but a browse page is a different problem from a recommendation, and reusing the
engine there would be a worse experience — a visitor typing "فتوشاپ" wants
Photoshop courses, not semantically adjacent ones.
