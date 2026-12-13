# Architecture

## Contents

- [Guiding constraints](#guiding-constraints)
- [System architecture](#system-architecture)
- [Layering](#layering)
- [User flow](#user-flow)
- [Request flows](#request-flows)
- [The recommendation engine](#the-recommendation-engine)
- [Data acquisition](#data-acquisition)
- [Database ERD](#database-erd)
- [AI components](#ai-components)
- [Cross-cutting concerns](#cross-cutting-concerns)
- [Deliberate trade-offs](#deliberate-trade-offs)

> Every diagram in this document also exists as a standalone Mermaid source
> file under [`docs/diagrams/`](diagrams/), importable directly into
> draw.io/diagrams.net (**Extras → Edit Diagram**, format: Mermaid).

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
(content authored by staff), the reason-code templates in `engine/llm/provider.py`
(coupled to the codes that produce them), and the frontend. Nothing else —
column names, enum values, log events, comments — contains Persian.

---

## System architecture

```mermaid
flowchart TB
    Browser["Browser (Persian, RTL)"]

    subgraph Edge["nginx — TLS, rate limits, caching, CSP"]
        Nginx["nginx"]
    end

    subgraph App["Docker Compose stack"]
        Web["Next.js (web)\nBootstrap 5 UI"]
        Api["Django + DRF (api)\ngunicorn, 2 workers"]
        Scheduler["scheduler\nmanage.py run_scheduler\n(APScheduler BlockingScheduler)"]
    end

    subgraph Data["Data layer"]
        Postgres[("PostgreSQL 17\n22 app tables + Django auth/admin")]
        Vector[("Vector store\nChroma / FAISS")]
        Redis[("Redis\ncache")]
    end

    WP["mftshiraz.ir\nWordPress + WooCommerce"]

    Browser -->|HTTPS| Nginx
    Nginx -->|"/ , /_next/*"| Web
    Nginx -->|"/api/v1/*"| Api
    Nginx -->|"/django-admin/*, /static/*"| Api
    Web -->|"SSR fetches (internal)"| Api

    Api --> Postgres
    Api --> Vector
    Api --> Redis

    Scheduler -->|"sync · reindex · popularity · prune"| Postgres
    Scheduler --> Vector
    Scheduler -->|"polite HTTP\n≤4 concurrent, ≥250ms apart"| WP
```

*(source: [`docs/diagrams/01-system-architecture.mmd`](diagrams/01-system-architecture.mmd))*

**Why the scheduler is a separate container.** A full synchronisation fetches 266
pages under a politeness delay and takes minutes. Inside the API it would compete
with request handling, and any horizontal scaling of the API would duplicate every
cron job. As a separate service it shares the image and the code but not the
lifecycle — it runs the same Django project via `manage.py run_scheduler` rather
than `gunicorn`.

**Why nginx caches the catalogue.** `GET /api/v1/courses`, `/categories`,
`/questionnaire` and `/labels` are identical for every visitor and change only
when a sync runs. A 5-minute edge cache removes almost all read load, and
`proxy_cache_use_stale` keeps the site browsable during an API restart.

**Why Django Admin is mounted at `/django-admin/`, not `/admin/`.** The Next.js
frontend already owns `/admin/*` as its own client-side route tree (the primary
staff dashboard). Django Admin is a supplementary tool — course curation, the
questionnaire, runtime settings — reachable at a different path so nginx never
has to choose between the two.

---

## Layering

Dependencies point in one direction only. Django's own app boundaries
(`accounts`, `catalog`, `questionnaire`, `recommendations`, `sync`) sit
alongside two framework-free packages, `engine/` and `common/`, that mirror
the previous FastAPI build's layering exactly — the migration changed the web
framework and ORM, not this structure.

```mermaid
flowchart TB
    subgraph Views["Django apps — views.py · serializers.py · admin_views.py"]
        Accounts["accounts\nauth, JWT, sessions"]
        Catalog["catalog\ncourses, categories"]
        Questionnaire["questionnaire\nwizard steps, answers"]
        Recommendations["recommendations\nservices.py orchestrates the engine"]
        Sync["sync\nsynchronizer, indexing, analytics,\nadmin_views (sync/curation/settings)"]
    end

    subgraph Engine["engine/ — pure Python, zero Django imports"]
        RecEngine["recommender/\nengine · rules · dedupe · learning_path"]
        Nlp["nlp/\npersian · pipeline · embeddings · vector_store"]
        Llm["llm/\nprovider abstraction"]
    end

    subgraph Foundation["Foundation"]
        Models["*/models.py — Django ORM\n22 tables across 5 apps"]
        Common["common/\nenums.py — pure choices, ZERO dependencies\nlabels.py · pagination.py · session.py"]
    end

    Views --> Engine
    Views --> Models
    Engine -.->|"Course passed in as a plain\nduck-typed argument, never queried"| Models
    Models --> Common
    Engine --> Common
```

*(source: [`docs/diagrams/01-system-architecture.mmd`](diagrams/01-system-architecture.mmd) covers topology; this layering view has no separate `.mmd` file — it is small enough to keep inline.)*

Two properties are enforced rather than merely intended:

**`common/enums.py` imports nothing beyond Django's `models.TextChoices`.**
Every domain value (`DifficultyLevel`, `UserRole`, `SyncStrategy`, …) lives here,
so a module that needs `DifficultyLevel` never has to import a Django app's
`models.py` — which matters for `engine/`, which must stay ORM-independent.

**The recommendation engine is a pure function.** `RecommendationEngine.recommend`
takes `(list[Course], UserProfile)` and returns a result. It performs no I/O — no
Django ORM call anywhere in `engine/recommender/` or `engine/nlp/` — the
`recommendations` app's `services.py` loads candidates and persists the outcome.
That is why `tests/test_recommender.py` exercises real scoring behaviour with
plain duck-typed objects and no database, fixtures or mocks (the only tests that
touch a database are the API scenarios in `tests/test_api.py`).

---

## User flow

The entire intended journey, and the reason the homepage is deliberately
minimal (a headline, one sentence, one CTA) rather than a marketing page —
every element that isn't this path is friction the brief asks to remove.

```mermaid
flowchart LR
    Enter(["Enter\nhomepage"]) --> Start["Start Questionnaire\nشروع پیشنهاد دوره"]
    Start --> Q1["Answer Questions\nمرحله ۱ از ۷ … ۷ از ۷"]
    Q1 -->|"progress bar · back/continue\nresumable via X-Session-Id"| Q1
    Q1 --> Gen["Generating…\nengine scores candidates"]
    Gen --> Results["See Recommendations\n🎯 دوره‌های پیشنهادی برای شما"]
    Results -->|"مشاهده دوره"| View(["View Course\non mftshiraz.ir"])
    Results -.->|"پرسشنامه جدید"| Start
    Results -.->|"👍 / 👎 feedback"| Results
```

*(source: [`docs/diagrams/02-user-flow.mmd`](diagrams/02-user-flow.mmd))*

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
 1. load answers  ──▶ newest revision per question + free text read by rules ──▶ UserProfile
                     (nothing that names a subject, goal or level ──▶ 422)
 2. load candidates ─▶ active, not hidden, not deleted (eager-loaded relations)
 3. semantic retrieval ─▶ embed the profile query ─▶ k-NN over the vector store
 4. hard filters   ──▶ drop archived / hidden / over-budget
 5. score          ──▶ 0.35·semantic + 0.25·content + 0.30·rule + 0.10·popularity
 6. dedupe         ──▶ one representative per course family
 7. confidence gate ─▶ withhold anything below MIN_CONFIDENCE_THRESHOLD
 8. explain        ──▶ reason codes ─▶ Persian sentences
 9. roadmaps      ──▶ one per interest, planned over the skill graph (curriculum.py)
10. persist        ──▶ RecommendationRun + items + path
```

```mermaid
flowchart TD
    A["POST /api/v1/recommendations\nsession_id"] --> B["Load profile\nlatest revision per question\n→ UserProfile"]
    B --> C["Load candidates\nactive, non-hidden courses\n(engine/recommender)"]
    C --> D["Semantic retrieval\nk-NN over vector store"]
    D --> E["Hard filters\nbudget, delivery, prerequisites…\n'unknown ≠ bad'"]
    E --> F{"Any candidates\nsurvive filters?"}
    F -->|no| F2["Relaxed retry\nbudget enforcement off\nflag used_fallback"]
    F2 --> G
    F -->|yes| G["Weighted scoring\n0.35 semantic + 0.25 content\n+ 0.30 rule + 0.10 popularity"]
    G --> H["Cohort de-duplication\ncollapse same-course intakes\n(engine/recommender/dedupe.py)"]
    H --> I{"score ≥\nMIN_CONFIDENCE_THRESHOLD?"}
    I -->|no, drop| I
    I -->|yes, keep top N| J["Explain\nLLM provider (local template\nby default, rephrase-only)"]
    J --> K["Roadmap planner\none per interest, whole catalogue\nskill graph → prerequisite closure\n→ topological order → phases, gaps"]
    K --> L[("Persist\nRecommendationRun + Items\n+ LearningPath (audit trail)")]
    L --> M["RecommendationOut\nitems, match_percent, reasons,\nlearning_path"]
```

*(source: [`docs/diagrams/03-recommendation-pipeline.mmd`](diagrams/03-recommendation-pipeline.mmd))*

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

The governing rule of `engine/recommender/rules.py`. Every scorer returns `NEUTRAL` (0.5)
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

The institute publishes each intake separately. `engine/recommender/dedupe.py` groups by a family key
derived from the title with explicit cohort markers stripped (`گروه N`, `ترم N`,
`نوبت N`, intake months). A bare trailing number is **preserved**, because it
usually carries level meaning — `زبان انگلیسی A1.1` and `B2.1` are different
courses, and `پکیج ... 1` and `... 2` are a sequence.

### Roadmaps

Ordering is pedagogical, not score-based — sorting by score routinely places an
advanced course before its own prerequisite. `engine/recommender/learning_path.py`
plans one roadmap per interest, deterministically, over a hand-curated skill
graph in `engine/recommender/curriculum.py` (91 skills, 27 tracks):

1. **destination** — the track's target skills, with skills named in the free
   text first;
2. **starting point** — skills the visitor knows are skipped; skills assumed from
   their level are skipped but shown as assumed;
3. **prerequisites** — closure over the graph's `requires` edges plus the
   prerequisites the institute publishes on each course page, in topological
   order;
4. **courses** — one active course per skill (within budget, a real course over a
   workshop, matching level, then the engine's score, then price); a skill with
   no course is reported as a **gap**, never filled with an unrelated course;
5. **pace** — 3 to 6 steps depending on weekly hours, the rest listed for later;
6. **phases** — grouped with an objective and the outcomes the course pages
   publish.

Languages use a CEFR ladder instead. Totals (cost, hours, weeks) are published
only when **every** step's figure is known; otherwise the field is `null`, the UI
omits it, and the weekly plan gives pacing advice instead of a number. The
planner runs over the whole catalogue, not only the ranked top N, and reuses the
engine's scores. `manage.py evaluate_engine` checks prerequisite order against
28 labelled cases.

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

The full sync pipeline — strategy negotiation, the politeness/work-avoidance
layers below, and where curation protection sits — is diagrammed in
[`docs/wordpress-integration.md`](wordpress-integration.md#sync-pipeline).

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
making the admin UI pointless — both through the Next.js admin dashboard's PATCH
calls and directly through Django Admin.

---

## Database ERD

22 application tables across the five Django apps, plus Django's own
`auth`/`admin`/`sessions`/`contenttypes` tables (not shown — standard Django
internals, not part of the domain schema). Table names match the previous
SQLAlchemy schema exactly (`courses`, `categories`, `recommendation_runs`, …),
set explicitly via `Meta.db_table` on every model, so an existing database
populated by the old backend loads unchanged.

```mermaid
erDiagram
    USER {
        bigint id PK
        uuid public_id UK
        string email UK
        string role "guest|user|editor|admin"
    }
    USER_SESSION {
        uuid id PK
        bigint user_id FK "nullable"
        bool is_completed
        int furthest_step
    }
    COURSE {
        bigint id PK
        int wp_post_id UK
        string slug
        string content_hash
        string title_fa
        string difficulty
        string delivery_mode
        decimal price_toman "nullable = unknown, never 0"
        bool is_curated
        json curated_fields "protected from sync overwrite"
        string status
        float popularity_score
    }
    CATEGORY {
        bigint id PK
        string slug UK
        bigint parent_id FK "self, nullable"
    }
    SKILL {
        bigint id PK
        string slug UK
    }
    QUESTION {
        bigint id PK
        string key UK "stable, never renamed"
        json visible_when "branching predicate"
    }
    QUESTION_OPTION {
        bigint id PK
        bigint question_id FK
        json signals "→ recommender"
    }
    QUESTIONNAIRE_ANSWER {
        bigint id PK
        uuid session_id FK
        string question_key
        int revision "append-only"
    }
    RECOMMENDATION_RUN {
        uuid id PK
        uuid session_id FK
        json profile_snapshot
        bool used_fallback
    }
    RECOMMENDATION_ITEM {
        bigint id PK
        uuid run_id FK
        bigint course_id FK
        smallint rank
        float score "0..1, shown as match %"
    }
    LEARNING_PATH {
        bigint id PK
        uuid run_id FK UK "1:1"
    }
    LEARNING_PATH_STEP {
        bigint id PK
        bigint path_id FK
        bigint course_id FK "nullable — gap in catalogue"
    }
    FEEDBACK {
        bigint id PK
        bigint course_id FK "nullable"
        string kind
    }
    SYNC_RUN {
        bigint id PK
        string strategy
        string status
    }
    SYNC_ITEM_LOG {
        bigint id PK
        bigint run_id FK
        string action
    }
    SYSTEM_SETTING {
        bigint id PK
        string key UK
        json value
    }
    COURSE_VIEW_EVENT {
        bigint id PK
        bigint course_id FK "nullable"
        string event_type
    }

    USER ||--o{ USER_SESSION : "may own"
    CATEGORY ||--o{ CATEGORY : "parent of"
    COURSE }o--o{ CATEGORY : "through course_categories"
    COURSE }o--o{ SKILL : "through course_skills"
    QUESTION ||--o{ QUESTION_OPTION : has
    QUESTION ||--o{ QUESTIONNAIRE_ANSWER : "answered via"
    USER_SESSION ||--o{ QUESTIONNAIRE_ANSWER : gives
    USER_SESSION ||--o{ RECOMMENDATION_RUN : requests
    RECOMMENDATION_RUN ||--o{ RECOMMENDATION_ITEM : contains
    COURSE ||--o{ RECOMMENDATION_ITEM : "recommended as"
    RECOMMENDATION_RUN ||--o| LEARNING_PATH : generates
    LEARNING_PATH ||--o{ LEARNING_PATH_STEP : contains
    COURSE ||--o{ LEARNING_PATH_STEP : "optional step"
    USER_SESSION ||--o{ FEEDBACK : "may give"
    COURSE ||--o{ FEEDBACK : about
    SYNC_RUN ||--o{ SYNC_ITEM_LOG : contains
    COURSE ||--o{ SYNC_ITEM_LOG : concerns
    COURSE ||--o{ COURSE_VIEW_EVENT : "viewed in"
```

*(the full 22-entity version, including `Department`, `Tag`, `RefreshToken` and
every through-table, is in [`docs/diagrams/05-database-erd.mmd`](diagrams/05-database-erd.mmd)
— trimmed here for readability)*

---

## AI components

### Embeddings

`paraphrase-multilingual-MiniLM-L12-v2` — Apache-2.0, 384 dimensions, ~460 MB on disk,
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

**Authentication.** Argon2id (`Argon2PasswordHasher`, first in
`PASSWORD_HASHERS`) for passwords. Short-lived stateless JWT access tokens,
hand-rolled with PyJWT (`accounts/tokens.py`) rather than
djangorestframework-simplejwt, because the refresh-token design doesn't map
onto simplejwt's own token model; long-lived **stateful** refresh tokens
stored as SHA-256 digests, single-use with rotation. Replaying a rotated token
revokes the entire chain for that user — the signal of a stolen token.
Authorisation re-reads the role from the database on every request
(`accounts/authentication.py`) rather than trusting the token claim, so a
demotion takes effect immediately.

**Observability.** structlog routed through stdlib logging
(`common/logging.py`'s `JsonFormatter`), so application events and
third-party output share one JSON schema. A request id is bound per request
by `common/middleware.py` and propagates into sync, NLP and recommendation
logs.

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

**Migrations run in the API entrypoint.** `docker-entrypoint.sh` runs
`manage.py migrate --noinput` before `exec`-ing gunicorn. Correct for a single
replica and keeps schema coupled to deploy. **Must be split into a separate
job before scaling the API horizontally**, or concurrent replicas will race on
the migration — see [`deployment.md`](deployment.md#scaling-beyond-one-replica).

**No user-facing course search ranking.** `/courses` search is a simple `ILIKE`
over title, summary and description. The semantic index exists and could power it,
but a browse page is a different problem from a recommendation, and reusing the
engine there would be a worse experience — a visitor typing "فتوشاپ" wants
Photoshop courses, not semantically adjacent ones.
