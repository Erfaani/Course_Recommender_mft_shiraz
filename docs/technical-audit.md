# Technical audit

Audit of the repository before the production-readiness work, dated 2026-12-13.
Findings were read from the code and checked against the real synchronised
catalogue, not assumed. Each one carries an identifier so the change log at the
end can say what happened to it.

Scope constraint that shapes every decision here: the VPS is already bought for
the project as it stands (2 vCPU / 4 GB RAM / 20 GB disk is the documented
minimum in [deployment.md](deployment.md)), and **no external LLM, local LLM or
new AI service may be added.**

## 1. What exists and works

| Area | State |
|---|---|
| Wizard, results page, catalogue, admin panel | Working end to end |
| Hybrid engine (semantic .35, content .25, rules .30, popularity .10) | Working, persisted and auditable |
| WordPress sync, extraction, curation protection | Working outside Docker |
| JWT auth with rotating refresh tokens and lockout | Working |
| Baseline checks | 100 backend tests pass, no missing migrations, frontend typecheck and build pass |

The catalogue the engine actually has to work with:

| Fact | Value |
|---|---|
| Active courses / distinct courses after removing repeated intakes | 132 / 113 |
| Published duration | 10 of 132 (8%) |
| Published prerequisites | 54 of 132, and many of those rows are syllabus lines or audience descriptions |
| Published learning objectives | 112 of 132 |
| Difficulty that is a real reading rather than a default | 81 of 132 |
| Popularity signal | 0 for every course (no traffic yet), so 10% of the score is currently inert |

## 2. Bugs and weaknesses

### Roadmap

| ID | Finding |
|---|---|
| R1 | The roadmap is built from the top five *recommendations*, not from the catalogue. If Python does not rank in the top five for "AI", the plan starts at Machine Learning and nothing says so |
| R2 | No gap detection: "statistics" is a published prerequisite of the ML course, the institute offers no such course, and the user is never told |
| R3 | The user's level changes one sentence. It does not skip basics for an advanced user or hold back advanced courses from a novice |
| R4 | `_prerequisite_depth` is single-pass, so the result depends on input order, and it matches by raw substring in both directions |
| R5 | Rationales are generic, and "builds on earlier stages" is claimed whenever the course lists any prerequisite, met or not |
| R6 | No phases, objectives, alternatives, skills or study advice. Security, architecture, filmmaking and art have no progression at all |
| R7 | A path whose total cost is 0 is stored as unknown |

### Matching and profile

| ID | Finding |
|---|---|
| M1 | Interest and content scoring use a raw, case-sensitive substring test although a whole-word matcher exists: `ai` and `ui` match inside other words, `java` matches `javascript`, `Machine Learning` misses `machine learning` |
| M2 | «کامپیوتر و ICT» counts as an interest hit for programming, AI, web, networking *and* security, so every ICT course is presented as matching all five |
| M3 | The category map is out of date. The site now has «معماری», «هنر و گرافیک», «مد و پوشاک», «مدیریت کسب و کار» and «هوش مصنوعی AI»; none is mapped |
| M4 | About 35 distinct active courses (management, marketing, sales, fashion) belong to no questionnaire interest |
| M5 | Explicit interests are diluted: choosing photography with the goal "find a job" adds programming and accounting terms to the semantic query |
| M6 | Free text is stored and appended to the semantic query, but no question asks for it, nothing is parsed from it, and content and rule scoring ignore it |
| M7 | The match figure is a blended relevance score but is displayed as «٪ تطابق», which reads as a probability |
| M8 | There is no offline evaluation, so no scoring change can be judged |

### Application

| ID | Finding |
|---|---|
| A1 | The whole recommendation request, model inference included, runs inside one database transaction |
| A2 | Click, view, feedback and recommend counters are read-modify-write, so concurrent requests lose updates |
| A3 | Candidate loading drags `raw_payload` and `description_html` through memory for every course on every request |
| A4 | `?max_price=abc` and `?limit=abc` return 500 |
| A5 | `selected_values` are stored without checking them against the question's options |
| A6 | Reindexing returns early when no text changed, *before* removing archived courses from the index |
| A7 | Change detection looks only at the database hash. Restore the database on a new server and the index stays empty forever while every hash says "up to date" |
| A8 | With FAISS, vectors written by the scheduler are invisible to the API until it restarts |
| A9 | `/health` calls the number of active database courses `courses_indexed` |

### Security

| ID | Finding |
|---|---|
| S1 | `ALLOWED_HOSTS = ["*"]` |
| S2 | No secure cookies, HSTS, `SECURE_PROXY_SSL_HEADER` or `CSRF_TRUSTED_ORIGINS` |
| S3 | No application-level throttling; nginx is the only limit |
| S4 | The stored client IP is the *first* `X-Forwarded-For` entry, which the client controls |
| S5 | The HTTPS server block is commented out, and nginx locations that add a header silently drop the global security headers |

### Docker

| ID | Finding |
|---|---|
| D1 | **The API and scheduler are attached only to an `internal: true` network. They have no outbound internet, so course synchronisation cannot work in Docker at all** |
| D2 | `backend/` has no `.dockerignore`; a local build copies the virtualenv into the context |
| D3 | A Windows checkout can give `docker-entrypoint.sh` CRLF endings, and the container then fails to start |
| D4 | The named `model_cache` volume hides the model baked into the image after an upgrade |
| D5 | pytest is installed in the production image; so are both vector stores |
| D6 | Next.js standalone binds to the container's `HOSTNAME`, which is fragile |
| D7 | Redis runs but nothing in the code uses it |

## 3. VPS resource risks

| ID | Risk | Response |
|---|---|---|
| V1 | Gunicorn runs two worker *processes*, each loading PyTorch and the model; the scheduler loads a third copy and keeps it | One worker with threads; the scheduler embeds in a short-lived subprocess |
| V2 | No memory or CPU limits: one leak can take Postgres down with it | Limits on every service, sized to fit 4 GB |
| V3 | ChromaDB brings onnxruntime, a server stack and telemetry packages for 132 vectors | FAISS becomes the default, Chroma an optional extra |
| V4 | Container logs grow without bound | Rotation on every service |
| V5 | Each selected interest triggers a separate embedding pass for its roadmap (up to five per request) | One pass, scores reused |
| V6 | PyTorch uses every core per request | Thread count capped by configuration |

## 4. Plan

1. Build the offline evaluation first and record the baseline.
2. Replace the roadmap builder with a deterministic planner: a curated skill
   graph, course classification from titles, published prerequisites parsed into
   graph edges, then closure, topological order, course selection and phases.
   Whatever the catalogue cannot cover is reported as a gap, never invented.
3. Parse free text with the existing Persian utilities and merge it with the
   questionnaire under explicit precedence rules.
4. Fix matching (M1 to M5), then re-run the evaluation.
5. Rework the homepage, the free-text step and the roadmap view with the
   existing Bootstrap theme.
6. Harden settings, images, Compose and nginx.
7. Verify with tests, real image builds and a running stack, then write
   `DEPLOYMENT_FA.md` against the configuration that was verified.

Deliberately **not** done: no LLM work (the optional provider in
`engine/llm/provider.py` is left exactly as it was, default `local`), no new
service, no second model, no change to the four blend weights without evidence.

## 5. Status after the work

Every finding above was addressed. Where it was fixed:

| Finding | Fix |
|---|---|
| R1–R7 | `engine/recommender/learning_path.py` (planner over the whole catalogue) and `engine/recommender/curriculum.py` (skill graph: 91 skills, 27 tracks, title classification, published outcomes) |
| M1–M5 | `engine/recommender/rules.py`, `taxonomy.py`, `profile.py`; new interests `business` and `fashion` |
| M6 | `engine/nlp/freetext.py`, the optional `about_you` question, and the merge in `profile.py` |
| M7 | The UI shows «امتیاز تناسب» and says it is relative, not a probability |
| M8 | `backend/evaluation/` and `manage.py evaluate_engine` |
| A1–A9 | `recommendations/views.py`, `services.py`, `questionnaire/views.py`, `common/params.py`, `sync/indexing.py`, `engine/nlp/vector_store.py`, `common/views.py` |
| S1–S5 | `config/settings.py`, `common/throttling.py`, `common/session.py`, `deploy/nginx/` |
| D1–D7 | `docker-compose.yml`, `backend/Dockerfile`, `backend/.dockerignore`, `backend/docker-entrypoint.sh`, `frontend/Dockerfile`, `.gitattributes`; Redis now holds the rate-limit counters |
| V1–V6 | One gunicorn worker with threads, the index built in a short-lived subprocess, limits and log rotation on every service, FAISS by default, one embedding pass per request, `EMBEDDING_THREADS` |

Found while verifying, and fixed:

| # | Finding | Fix |
|---|---|---|
| F1 | `run_scheduler` crashed on start with APScheduler 3.11 (`Job` has no `next_run_time` before the scheduler starts), so the scheduler container restarted forever and nothing was ever synchronised | Logs each job's trigger instead |
| F2 | The trigram index needs `pg_trgm`, which only the Postgres init script created; any database made another way (a test database, a managed server) failed to migrate | `TrigramExtension()` in `catalog/migrations/0001_initial.py` |
| F3 | After `docker compose up -d --build`, nginx kept the old address of a recreated container and answered 502 | `resolver` plus `resolve` on the upstreams |
| F4 | Django and nginx both sent `X-Frame-Options`, with different values | nginx hides the upstream copies and sets them once |
| F5 | Free text missed «دنبال کار هستم» as a job goal and a budget figure in the clause after «بودجه‌ام را اشتباه زدم» | Goal phrases added; the money context carries over one clause |
| F6 | A relative `VECTOR_STORE_PATH` or `MODEL_CACHE_DIR` depended on the working directory | Anchored to `backend/` |

Evaluation, before and after (28 cases, k = 5; `manage.py evaluate_engine`):

| Metric | Baseline | Now |
|---|---|---|
| Precision@5 | 0.707 | 0.786 |
| Recall@5 | 0.814 | 0.914 |
| NDCG@5 | 0.798 | 0.899 |
| Catalogue coverage | 0.602 | 0.637 |
| Roadmap prerequisites in order | 25 / 39 | 29 / 29 |

The cases are hand-labelled by title against the live catalogue, so these figures
measure agreement with that labelling, not learner outcomes.
