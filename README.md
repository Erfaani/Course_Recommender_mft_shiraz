# MFT Shiraz — Course Recommendation Platform

A course recommender for **مجتمع فنی تهران — نمایندگی شیراز** ([mftshiraz.ir](https://mftshiraz.ir)).

Someone lands on the site, answers seven short questions, and gets five courses
back with a plain-Persian explanation of why each one was picked. Behind that
there's a sync job that pulls the institute's live catalogue, an NLP pipeline
that reads Persian course descriptions, and a ranking engine that blends four
different signals.

The whole thing runs on open-source models. No OpenAI key, no Anthropic key, no
paid API anywhere in the critical path. Commercial LLM providers are supported
but strictly optional, and all they do is reword explanations the engine has
already produced.

The learner-facing UI is entirely Persian and right-to-left. The code, schema,
comments and docs are all English.

<p align="center">
  <img src="docs/images/03-results.png" alt="Recommendation results in Persian: five ranked course cards with fit scores, what was read from the free text, and phased learning roadmaps" width="900">
</p>

---

## Contents

- [What it looks like](#what-it-looks-like)
- [Why it's built this way](#why-its-built-this-way)
- [How the ranking works](#how-the-ranking-works)
- [Running it](#running-it)
- [Configuration](#configuration)
- [Day-to-day operations](#day-to-day-operations)
- [Tests](#tests)
- [Known issues](#known-issues)
- [Project layout](#project-layout)
- [Further documentation](#further-documentation)
- [Licence](#licence)

---

## What it looks like

Every screenshot below is the real application running against the real
catalogue — 266 synced courses, 132 of them currently active.

### The learner side

| | |
|---|---|
| <img src="docs/images/01-landing.png" alt="Landing page" width="420"> | <img src="docs/images/02-wizard.png" alt="Questionnaire step" width="420"> |
| **Landing.** Two ways in: answer a few questions, or just write what you want. Below the fold: how it works, how recommendations are built, and learning paths the catalogue can actually serve. | **The questionnaire.** Eight steps, all served from the database, so staff can reword a question without a deploy. The last one, free text, is optional. |
| <img src="docs/images/04-courses.png" alt="Course catalogue browser" width="420"> | <img src="docs/images/05-course-detail.png" alt="Course detail page" width="420"> |
| **Browsing.** For people who'd rather skip the wizard and look around. | **Course detail.** Price, objectives, prerequisites, and a link out to the institute's own enrolment page. |
| <img src="docs/images/15-free-text.png" alt="Text-only mode: one box to describe what you want to learn" width="420"> | |
| **Text only.** `/wizard?mode=text`: describe your goal, what you already know, your time and budget in Persian or English. What was understood is shown back on the results page. | |

The results page is the one at the top of this README. Each card carries a fit
score (relative to this list, not a probability), a list of reasons, and the
price. Underneath, the planner builds a roadmap per interest: phases with
objectives, courses in prerequisite order, and the gaps no course in the
catalogue covers, stated rather than papered over.

### On a phone

Most traffic to the institute's site is mobile, so this was built narrow-first.

<p align="center">
  <img src="docs/images/10-mobile-landing.png" alt="Landing page on mobile" width="240">
  <img src="docs/images/11-mobile-wizard.png" alt="Questionnaire on mobile" width="240">
  <img src="docs/images/12-mobile-results.png" alt="Results on mobile" width="240">
</p>

### The staff side

There's a separate admin area at `/admin` for the people who actually run the
institute.

<p align="center">
  <img src="docs/images/06-admin-dashboard.png" alt="Admin dashboard showing catalogue and data-quality statistics" width="860">
</p>

The dashboard leads with data quality rather than vanity metrics, because on this
catalogue data quality is the whole problem. 123 of 132 active courses are
missing at least one field worth having.

<p align="center">
  <img src="docs/images/07-admin-insights.png" alt="Analytics page showing trending interests, most recommended courses and drop-off" width="860">
</p>

Analytics are built from what people actually answered: which interests are
rising, which courses the engine keeps recommending, where users abandon the
questionnaire, and — the useful one — *unmet demand*, meaning things people ask
for that the catalogue can't satisfy.

<p align="center">
  <img src="docs/images/08-admin-sync.png" alt="Synchronisation page with run history" width="430">
  <img src="docs/images/09-admin-courses.png" alt="Course curation queue" width="430">
</p>

On the left, sync history: courses checked, HTTP requests made, how long it took,
how many warnings. On the right, the curation queue — courses whose extraction
came back incomplete, worst first. Anything a staff member fixes by hand is
recorded and never overwritten by a later sync. Without that guarantee there'd be
no point correcting anything.

---

## Why it's built this way

I audited the upstream site before writing a line of the recommender, and what I
found changed the design substantially. The full write-up is in
[docs/wordpress-integration.md](docs/wordpress-integration.md); the short version:

| What you'd expect | What's actually there |
|---|---|
| A `course-category` taxonomy at `/course-category/` | 404. Courses are WooCommerce `product` posts under `product_cat`. |
| Structured fields for duration, prerequisites, objectives | Only title, category and image are structured. Everything else is Persian prose. |
| `wc/store/v1/products` for prices | HTTP 500. Prices exist only in rendered page HTML. |

So I measured how much could actually be extracted, across a 30-course sample
spanning the whole catalogue:

| Field | Coverage |
|---|---:|
| Price | 100% |
| Learning objectives | 90% |
| Certificate | 70% |
| Delivery mode | 67% |
| Prerequisites | 40% |
| **Duration** | **7%** |

That last row is the one that shaped everything.

### Unknown is not the same as bad

Duration is missing for 93% of courses. If a missing duration scored badly, the
catalogue would collapse to the handful of well-documented courses and the
recommender would be worse than useless. So every scorer returns a *neutral*
score for missing data and emits no reason code either way. Nobody gets told a
course "fits your schedule" on the strength of a field that nobody filled in.

### Persian text will lie to you

Three false-positive classes showed up against real data, all fixed and all
locked in by regression tests:

`تخصصی` and `حرفه‌ای` read like difficulty levels. They aren't — they're
marketing adjectives. «آموزش تخصصی دوخت مانتو» is an absolute-beginner sewing
workshop, and matching on those words tagged it `advanced`.

`پایه و پیشرفته` means "basic **and** advanced" and describes what the curriculum
*covers*. Read as a level it excludes the exact beginners the course is aimed at.
A stated range now resolves to the bottom of that range.

`آنلاین` was the nastiest one. On this site it almost always appears as
«ثبت‌نام آنلاین» — online *enrolment* — or as a subject, «بازاریابی آنلاین», on
workshops that state a physical address. Naive matching labelled in-person
workshops as online. That's the most damaging error available, since delivery
mode is a hard filter. Commerce and topic contexts get stripped before matching
now.

### The one I only caught by reading the output

An InDesign course was being recommended to an accounting profile, and the card
cheerfully claimed «با حوزه‌های مورد علاقه شما همخوانی دارد» — that it matched
the user's interests. It didn't. The single matching keyword was `بازار کار`
("job market"), a sales phrase that appears on courses of every conceivable
subject. Same story for `طراحی` ("design") pulling in ICDL and HR courses.

That's not a ranking problem, it's a false factual statement shown to a user.
There's now a denylist plus a `validate_interest_keywords()` guard that turns
this class of regression into a test failure instead of a silent quality drop.

### Cohorts

The institute publishes every intake as its own product — `حسابداری جامع … گروه 64`,
`… گروه 72`, and so on. Left alone, one course family could take four of the five
result slots. They're collapsed. Genuine level sequences like `زبان انگلیسی A1.1`
versus `B2.1` are left alone, because those really are different courses.

---

## How the ranking works

Four signals, blended:

| Signal | Weight | What it's for |
|---|---:|---|
| Semantic similarity | 0.35 | Local sentence embeddings over course text |
| Content overlap | 0.25 | Literal keyword matching, which catches `CCNA` and `MS Project` where embeddings blur |
| Rule fit | 0.30 | Level, budget, interests, goal, prerequisites, delivery, time |
| Popularity | 0.10 | Click-through and feedback, normalised |

The weights have to sum to 1.0 or the app refuses to start.

The pipeline runs: semantic k-NN retrieval → hard filters → weighted scoring →
cohort de-duplication → confidence gate → explanation.

Two behaviours are worth calling out. **Weak matches get withheld rather than
padded** — below `MIN_CONFIDENCE_THRESHOLD` a course is dropped, so an empty
result page with an honest explanation is a possible outcome. And there's **one
relaxed retry**: if strict filtering returns nothing, usually because of a tight
budget, the engine retries with budget enforcement off and flags the run as
`used_fallback`. The user is told, and it's recorded for analytics.

Every run is persisted whole — the profile snapshot, the weights that were in
force, the engine version, and a per-course score breakdown. A recommendation
from six months ago can be reconstructed exactly.

### Explanations

They're built from reason codes the scorer emitted, rendered through Persian
templates:

```
این دوره به شما پیشنهاد شده زیرا:
✓ با سطح فعلی شما (مبتدی) سازگار است.
✓ با حوزه‌های مورد علاقه شما همخوانی دارد.
✓ در بودجه شما قرار می‌گیرد.
✓ پیش‌نیاز خاصی ندارد و از پایه شروع می‌شود.
```

Templates, not generation, and that's a deliberate choice rather than a corner
cut. A template driven by reason codes physically cannot claim a course fits your
schedule when the duration is unknown. On a catalogue where 93% of durations are
missing, a generative model would do exactly that, fluently. Negative reasons show
up as caveats instead of being quietly dropped.

---

## Running it

Two ways. Docker is much easier and is what I'd suggest for a first look.

### What you need first

| Tool | Version | Check it with |
|---|---|---|
| Docker Desktop | any current | `docker --version` |
| Git | any | `git --version` |

For the local (non-Docker) route you'll also want:

| Tool | Version | Check it with |
|---|---|---|
| Python | 3.12 (**not** 3.13+) | `python --version` |
| Node.js | 20 or newer | `node --version` |
| PostgreSQL | 15 or newer | `psql --version` |

Python 3.12 specifically. Some of the ML dependencies don't have wheels for newer
versions yet, and you'll spend an afternoon compiling things if you ignore this.

### Option 1 — Docker

```bash
git clone <repository-url>
cd mft-shiraz-recommendation-platform
cp .env.example .env
```

Open `.env` and set three things. The app refuses to start in production with the
defaults still in place, which is intentional:

```
SECRET_KEY=            # python -c "import secrets; print(secrets.token_urlsafe(64))"
POSTGRES_PASSWORD=     # anything long
FIRST_ADMIN_PASSWORD=  # your admin password
```

Then:

```bash
docker compose up -d --build
```

The first build takes a while — it downloads PyTorch and bakes the embedding
model into the image so containers never block on a download at startup. Go make
tea.

When it's up, the catalogue is still empty. Log in and trigger the first sync:

```bash
TOKEN=$(curl -s -X POST localhost/api/v1/auth/login \
  -H 'Content-Type: application/json' \
  -d '{"email":"admin@mftshiraz.ir","password":"<the password you set>"}' | jq -r .access_token)

curl -X POST localhost/api/v1/admin/sync \
  -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -d '{"full": true}'
```

That fetches 266 courses under a deliberate politeness delay, so give it several
minutes. It's a real institute's production website, not a test fixture. When it
finishes, build the embedding index:

```bash
curl -X POST localhost/api/v1/admin/reindex -H "Authorization: Bearer $TOKEN"
```

Now you have something to look at:

| | |
|---|---|
| Web app | http://localhost |
| API docs | http://localhost/api/v1/docs (local environment only) |
| Django Admin | http://localhost/django-admin/ |
| Health check | http://localhost/health |

The Django Admin is supplementary. The Next.js `/admin` dashboard is the one
staff are meant to use.

No VPS? [docs/deployment.md](docs/deployment.md#cpanel-hosting) covers two
cPanel-compatible shapes.

### Option 2 — running it locally

More moving parts, but you get hot reload and a debugger.

**Database.** On Windows there's a helper that spins up a throwaway cluster on
port 15432 without touching any PostgreSQL service you already have:

```powershell
.\scripts\start-test-db.ps1
```

On macOS or Linux, point `.env` at any PostgreSQL you like and create an empty
database.

**Backend.**

```bash
cd backend
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate

pip install torch --index-url https://download.pytorch.org/whl/cpu
pip install -r requirements-dev.txt   # requirements.txt plus pytest
```

Install CPU-only torch first, deliberately. If you skip that line, pip resolves
the CUDA build as a transitive dependency of `sentence-transformers` and pulls
about 2 GB of libraries this workload can't use.

Then set up the schema and start it:

```bash
python manage.py migrate
python manage.py seed_data      # questionnaire, departments, admin account
python manage.py runserver
```

`seed_data` is idempotent, so running it twice is harmless.

**Frontend**, in a second terminal:

```bash
cd frontend
npm install
npm run dev
```

Fonts are handled for you. The Estedad variable font ships as an npm dependency
and gets copied into `public/fonts` automatically before `dev` and `build` — you
don't need to download anything. It's self-hosted rather than loaded from a CDN
because the production CSP forbids external font hosts, and because Google Fonts
is unreliable for users in Iran.

The dev server proxies `/api` to `localhost:8000`, so there's no CORS setup to do.

**Populate the catalogue**, once the backend is running:

```bash
cd backend
python manage.py sync_courses    # incremental; several minutes on a cold database
python manage.py reindex         # build embeddings
```

Then open http://localhost:3000.

### When it goes wrong

These are all errors I hit while setting this up, not hypotheticals.

<details>
<summary><code>Microsoft Visual C++ 14.0 or greater is required</code> during pip install</summary>

Only `requirements-chroma.txt` asks for a compiler: `chromadb` pulls in
`chroma-hnswlib`, which has no Windows wheel. The default vector store is FAISS
(`VECTOR_BACKEND=faiss`), which ships a working wheel, so `requirements.txt` and
`requirements-dev.txt` install without one. Install chromadb only if you set
`VECTOR_BACKEND=chroma`, and then install the
[Build Tools for Visual Studio](https://visualstudio.microsoft.com/visual-cpp-build-tools/) first.
</details>

<details>
<summary><code>ResolutionImpossible</code> mentioning numpy</summary>

You're on an old checkout. `hazm` 0.10 pins `numpy==1.24.3` exactly, which has no
Python 3.12 wheel and contradicts the `numpy==2.*` that everything else wants.
`requirements.txt` now requires `hazm>=0.11`. Pull the latest and try again.
</details>

<details>
<summary><code>relation "users" already exists</code> when running migrate</summary>

Your database has tables from a previous, different schema. The clean fix is an
empty database:

```bash
python manage.py migrate
```

against a fresh one. Resist the urge to reach for `--fake-initial` — it marks
migrations as applied without actually reconciling the columns, and you'll get a
confusing `column users.password does not exist` at login time instead.
</details>

<details>
<summary>Port 3000 is already taken</summary>

Run the frontend somewhere else and tell the backend about it:

```bash
npm run dev -- --port 3100
```

then set `CORS_ORIGINS=http://localhost:3100` in `.env` and restart the backend.
</details>

<details>
<summary>Recommendations come back empty</summary>

Almost always an empty vector index. Check `/health` — if `courses_indexed` is 0,
run `python manage.py reindex`. If `vector_store` is `false`, the index couldn't
be opened at all; check `VECTOR_STORE_PATH` is writable.
</details>

---

## Configuration

Everything is an environment variable. [`.env.example`](.env.example) is the
annotated reference; these are the ones that matter most.

| Variable | Default | Notes |
|---|---|---|
| `SECRET_KEY` | — | Required. Startup fails on the dev default in production. |
| `EMBEDDING_MODEL` | `paraphrase-multilingual-MiniLM-L12-v2` | Local, Apache-2.0, ~460 MB, baked into the Docker image. Rebuild and `reindex --force` after changing it. |
| `VECTOR_BACKEND` | `faiss` | Or `chroma` (needs `requirements-chroma.txt`). |
| `LLM_PROVIDER` | `local` | `local` needs no key and is the default. |
| `MIN_CONFIDENCE_THRESHOLD` | `0.30` | Below this, a course is withheld rather than shown. |
| `WP_MAX_CONCURRENCY` | `4` | Politeness cap. Please don't raise it. |

That last one deserves a sentence. The sync target is a live production site
belonging to a real institute with real students on it. The synchroniser caps
concurrency at 4, waits at least 250 ms between requests, sends conditional
requests, skips unchanged courses by content hash, identifies itself honestly in
the `User-Agent`, and backs off exponentially on 429 and 5xx. Turning any of that
up to make your local setup faster degrades the site for actual students.

---

## Day-to-day operations

| Task | How |
|---|---|
| Trigger a sync | `POST /api/v1/admin/sync` |
| Sync history | `GET /api/v1/admin/sync/runs` |
| Curation queue | `GET /api/v1/admin/courses?needs_curation=true` |
| Edit course metadata | `PATCH /api/v1/admin/courses/{id}` |
| Rebuild the index | `POST /api/v1/admin/reindex` |
| Analytics | `GET /api/v1/admin/analytics/insights` |
| Health | `GET /health` — reports each dependency separately |

All of these have a UI in the admin dashboard; the endpoints are there for
scripting and cron.

The curation queue is the one that earns its keep. Because the upstream site
publishes so little structured data, it returns the courses whose extraction came
back worst, ranked. Every field a staff member corrects is written to
`Course.curated_fields` and becomes immune to being overwritten by later syncs.

For scheduled work there are management commands — `sync_courses`, `reindex`,
`refresh_popularity`, `prune` — which exist so cPanel-style cron deployments can
call the same job bodies that `run_scheduler` runs in-process under Docker.

---

## Tests

```bash
cd backend
python -m pytest tests/ -q
```

100 tests, and they run in well under a second because none of them touch a
database. The recommendation engine under `backend/engine/` has no Django import
anywhere in it — it's a pure function of `(UserProfile, list[Course])` — so the
tests feed it plain duck-typed Python objects.

Coverage follows what actually broke against real data rather than chasing a
percentage: Persian number parsing, normalisation idempotency, whole-word
matching, price extraction, the difficulty and delivery false positives above,
cohort de-duplication, and the "unknown is not bad" invariants. Each regression
test's docstring records the failure it was written for.

---

## Known issues

Being straight about the state of things.

**Course detail pages only work for 43 of 266 courses.** The sync stores
WordPress slugs percent-encoded, so most look like
`%d9%81%d9%86-%d9%88-...`. The route is declared as `path("courses/<slug:slug>")`,
and Django's `slug` converter matches `[-a-zA-Z0-9_]+`, which can't match a `%`.
Every course with a Persian slug 404s on its detail page. The catalogue listing,
the wizard and the results page are all unaffected. The fix is to decode slugs at
sync time (there's already a `slug_decoded` column on categories doing exactly
this) or to widen the route converter.

**Analytics were broken until recently.** `sync/analytics.py` queried
`course__recommendationitem` where the reverse accessor is `courses__…`, which
threw a `FieldError` on every request and surfaced in the UI as "loading analytics
failed". Fixed, but it's a reminder that the admin surface has thinner test
coverage than the engine does.

**The admin area has no automated tests.** The 100 tests cover the engine and the
extractors. Everything you see in the admin screenshots was verified by hand.

---

## Project layout

```
backend/
├── config/           Django project: settings, urls, wsgi/asgi
├── common/           enums.py (pure choices, no deps), labels, pagination,
│                     session resolution, middleware
├── engine/           framework-free — there is no Django import in here
│   ├── nlp/
│   │   ├── persian.py       digits, ZWNJ, numerals, whole-word matching
│   │   ├── pipeline.py      enrichment: keywords, skills, schedule
│   │   ├── embeddings.py    local sentence-transformers
│   │   └── vector_store.py  Chroma and FAISS behind one interface
│   ├── recommender/
│   │   ├── engine.py        hybrid ranking
│   │   ├── rules.py         hard filters, soft scores, reason codes
│   │   ├── dedupe.py        cohort collapsing
│   │   ├── learning_path.py pedagogical ordering
│   │   ├── profile.py       answers → UserProfile
│   │   └── taxonomy.py      interests ↔ real site categories
│   └── llm/provider.py      local templates + optional providers
├── accounts/         users, sessions, JWT auth
├── catalog/          courses, categories, skills, tags
├── questionnaire/    questions, options, answers
├── recommendations/  runs, items, learning paths, feedback
├── sync/             WordPress client, extractors, synchroniser, indexing,
│                     analytics, scheduler and cron commands
└── tests/            100 tests, no database

frontend/
└── src/
    ├── app/          App Router: landing, wizard, results, courses, admin
    ├── components/   wizard, recommendation, courses, admin, ui
    ├── styles/       bootstrap-custom.scss, compiled from Bootstrap's source
    └── lib/          api.ts (typed client), format.ts (Persian formatting)

deploy/               nginx config, PostgreSQL extension bootstrap
docs/                 architecture, API, deployment, integration notes, diagrams
```

The layering is the point. Django apps handle HTTP and the ORM; `backend/engine/`
is pure Python. Domain enums live in `common/enums.py` and depend on nothing
beyond Django's `TextChoices`, so the engine never has to import an app's
`models.py` just to get a domain value.

---

## Further documentation

| Document | What's in it |
|---|---|
| [docs/architecture.md](docs/architecture.md) | Topology, layering, request flows, engine internals, ERD, and where each trade-off breaks down |
| [docs/api-reference.md](docs/api-reference.md) | All ~30 endpoints, with nullability and reason-code contracts |
| [docs/deployment.md](docs/deployment.md) | First deploy, TLS, backup and restore, upgrades, scaling past one replica, cPanel fallbacks |
| [docs/developer-guide.md](docs/developer-guide.md) | Local setup, project map, schema, common tasks, Persian text rules, pitfalls |
| [docs/wordpress-integration.md](docs/wordpress-integration.md) | The upstream audit, endpoint availability, measured coverage, and what followed from it |
| [docs/diagrams/](docs/diagrams/) | Six architecture diagrams as standalone Mermaid, importable into draw.io |
| [.env.example](.env.example) | Annotated configuration reference |

---

## Licence

**This is not open-source software.** It's published so it can be read and
evaluated, not so it can be used.

Copyright © 2026 Erfan Jouybar. All rights reserved.

You're welcome to read the code, and to quote from it for review, teaching or
academic citation. You may **not** run it, copy it, modify it, redistribute it, or
build anything on it without my written permission, given in advance and case by
case. Forking it through the GitHub UI doesn't count as permission, and neither
does the repository being public.

If you want to do something with it, email me at **erfanjouybar@gmail.com** and
tell me who you are and what you have in mind. Requests are genuinely welcome —
I just want to know about them and agree to them first.

Full terms in [LICENSE](LICENSE), which is the binding document.

### Attribution

Built for مجتمع فنی تهران — نمایندگی شیراز. All course content, course titles,
imagery and branding belong to the institute, not to this project, and are not
covered by any permission I grant. The platform recommends courses and links out
to the institute's official pages for enrolment; it doesn't take payments and it
isn't a replacement for the official catalogue.

Third-party dependencies keep their own licences. Their presence doesn't make
this project open source.

---

<p align="center">طراحی و توسعه توسط <a href="https://github.com/Erfaani"><b>عرفان جویبار</b></a></p>
