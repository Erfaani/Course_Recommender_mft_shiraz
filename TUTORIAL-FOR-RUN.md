# Tutorial: Running This Project

A step-by-step guide to getting the MFT Shiraz Recommendation Platform running
on your own machine — written so a complete beginner can follow it, and fast
enough to skim if you've done this before.

There are three ways to run the project:

- **One click (Windows)** — double-click `run.bat`. Starts the database,
  backend and frontend in one window. The quickest way to see and test it.
- **Docker** — the same stack the production server runs (database, cache,
  backend, scheduler, frontend, nginx). Use it to check the production setup.
- **Manual** — run the backend and frontend yourself, with hot reload.
  Better once you're actively changing code.

Pick one. You don't need all three.

> Deploying to a real server (VPS) is a different job, covered step by step in
> Persian in [DEPLOYMENT_FA.md](DEPLOYMENT_FA.md).

---

## Table of contents

1. [What you need installed](#1-what-you-need-installed)
2. [Path A — One click on Windows (`run.bat`)](#2-path-a--one-click-on-windows-runbat)
3. [Path B — Run with Docker](#3-path-b--run-with-docker)
4. [Path C — Run it manually (for development)](#4-path-c--run-it-manually-for-development)
5. [Trying it out](#5-trying-it-out)
6. [Everyday commands](#6-everyday-commands)
7. [If something goes wrong](#7-if-something-goes-wrong)
8. [Where to go next](#8-where-to-go-next)

---

## 1. What you need installed

### For Docker (Path B) — this is all you need

| Tool | Check you have it | Get it |
|---|---|---|
| Docker Desktop | `docker --version` | [docker.com](https://www.docker.com/products/docker-desktop/) |
| Git | `git --version` | [git-scm.com](https://git-scm.com/) |

### For one click (Path A) or manual setup (Path C) — you'll also need

| Tool | Check you have it | Get it |
|---|---|---|
| Python **3.12** (not 3.13+) | `py -3.12 --version` (Windows) or `python3.12 --version` | [python.org](https://www.python.org/downloads/) |
| Node.js 20+ | `node --version` | [nodejs.org](https://nodejs.org/) |
| PostgreSQL 15+ | `psql --version` | [postgresql.org](https://www.postgresql.org/download/) |

> **Why Python 3.12 exactly?** Some of the machine-learning libraries this
> project uses don't ship pre-built packages for Python 3.13+ yet. If you use a
> newer Python, pip will try to compile things from source and you'll likely
> get stuck. Installing 3.12 side-by-side with any other Python version you
> have is fine — they don't conflict.

On Windows, PostgreSQL only needs to be *installed*; you don't need its service
running. The helper script starts its own private database on port 15432 and
never touches the one you already have.

Open a terminal (PowerShell on Windows) and run the version checks above before
continuing. If any command says "not recognized" / "command not found", install
that tool first.

---

## 2. Path A — One click on Windows (`run.bat`)

### Step 1 — Get the code

```bash
git clone https://github.com/Erfaani/Course_Recommender_mft_shiraz.git
cd Course_Recommender_mft_shiraz
```

### Step 2 — Create `.env` for local use

```powershell
Copy-Item .env.example .env
```

Open `.env` and change these lines (the template is written for a server, so a
few values differ on your own machine):

```
ENVIRONMENT=local
POSTGRES_HOST=localhost
POSTGRES_PORT=15432
CORS_ORIGINS=http://localhost:3100
SECRET_KEY=any-long-random-text-for-local-use
POSTGRES_PASSWORD=any-password-you-like
FIRST_ADMIN_PASSWORD=the-password-you-will-use-in-the-admin-area
```

`ENVIRONMENT=local` turns on Django's development mode (detailed errors, the
API docs page) and relaxes the production-only safety checks.

### Step 3 — Double-click `run.bat`

(Or run `.\run.ps1` in PowerShell.) On the first run it creates the Python
virtual environment and installs everything, which takes several minutes. After
that it:

1. starts the private database on port 15432,
2. applies migrations and seeds the questionnaire and your admin account,
3. starts the backend on http://localhost:8000,
4. starts the frontend on http://localhost:3100 and opens your browser.

Everything prints into that one window. Press **Ctrl+C** or close the window to
stop it all.

Options:

| You want | Run |
|---|---|
| Don't open the browser | `.\run.ps1 -NoBrowser` |
| Port 8000 is taken by something else | `.\run.ps1 -BackendPort 8010` |
| Leave the database running after you stop | `.\run.ps1 -KeepDb` |

### Step 4 — Load the course catalogue (first time only)

The database starts empty. With `run.bat` still running, open a second
PowerShell window in the project folder:

```powershell
cd backend
.\.venv\Scripts\python manage.py sync_courses
```

This reads the real catalogue from the institute's website (a few hundred
products, of which roughly 130–140 are active courses) and builds the search
index. It deliberately goes slowly so it doesn't strain their server: allow
several minutes. Refresh the browser when it finishes.

---

## 3. Path B — Run with Docker

This runs the production stack on your machine: PostgreSQL, Redis, the API,
the scheduler, the Next.js frontend and nginx, with the same limits and
settings the server uses.

### Step 1 — Get the code

Same as Path A, step 1.

### Step 2 — Create `.env`

```bash
cp .env.example .env
```

(`Copy-Item .env.example .env` in PowerShell.)

### Step 3 — Edit `.env`

Keep `ENVIRONMENT=production`. Set:

```
DOMAIN=localhost
ALLOWED_HOSTS=localhost
CORS_ORIGINS=http://localhost
SECRET_KEY=           # generate one below
POSTGRES_PASSWORD=    # any long password you make up
FIRST_ADMIN_PASSWORD= # the password you'll use to log into the admin area
```

Leave `NGINX_SITE=http` and `HTTPS_ENABLED=false`: HTTPS needs a real domain
and only matters on the server.

To generate a `SECRET_KEY`:

```bash
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

The API refuses to start in production mode while any of `SECRET_KEY`,
`POSTGRES_PASSWORD` or `FIRST_ADMIN_PASSWORD` still starts with `CHANGE_ME`.
That's intentional, so nobody deploys with a known password.

If port 80 is already used on your machine, also set `HTTP_PORT=8080` and use
`http://localhost:8080` everywhere below.

### Step 4 — Build and start everything

```bash
docker compose up -d --build
```

**The first build takes a while** — 10 to 30 minutes — because it downloads
PyTorch (CPU-only) and the embedding model and bakes them into the image. Later
starts take seconds, and the containers never download anything at runtime.

Check that everything came up:

```bash
docker compose ps
```

Wait until every service shows `healthy`. The API takes up to about three
minutes the first time: it runs migrations and loads the model before it
answers.

### Step 5 — Load the course catalogue

```bash
docker compose exec scheduler python manage.py sync_courses
```

This fetches the catalogue from the institute's website and builds the search
index in one go (several minutes). The API picks up the new index by itself;
no restart needed. After that, the scheduler syncs every night at 03:00
Tehran time.

### Step 6 — Open it in your browser

| What | URL |
|---|---|
| The website | http://localhost |
| Staff dashboard | http://localhost/admin |
| Django's built-in admin | http://localhost/django-admin/ |
| Health check | http://localhost/health |

Log into the staff dashboard with `FIRST_ADMIN_EMAIL` and
`FIRST_ADMIN_PASSWORD` from `.env`. The API docs page (`/api/v1/docs`) exists
only in local mode (Paths A and C), not in this production-mode stack.

### Stopping it

```bash
docker compose down
```

Your data stays on disk (in Docker volumes) — `docker compose up -d` brings it
back without re-syncing.

To wipe everything and start completely fresh:

```bash
docker compose down -v
```

(The `-v` deletes the volumes — your database and synced courses. Only do this
if you actually want a clean slate.)

---

## 4. Path C — Run it manually (for development)

More setup, but you see each part separately and can attach a debugger. You'll
run three things side by side, each in its own terminal: database, backend,
frontend. (Path A does exactly this for you in one window.)

### Step 1 — Get the code and the `.env` file

Same as Path A, steps 1–2: clone the repo, copy `.env.example` to `.env`, and
apply the local values shown there.

### Step 2 — Start a database

**On Windows**, the helper script starts a private PostgreSQL on port 15432,
separate from any PostgreSQL you already have:

```powershell
.\scripts\start-test-db.ps1
```

**On macOS or Linux**, point `POSTGRES_HOST`/`POSTGRES_PORT` in `.env` at any
PostgreSQL server you have running and create an empty database for the
project, then continue.

### Step 3 — Start the backend

Open a new terminal:

```bash
cd backend
python -m venv .venv
```

Activate the virtual environment:

```bash
# macOS/Linux
source .venv/bin/activate

# Windows PowerShell
.venv\Scripts\activate
```

Your prompt should now show `(.venv)` at the start of the line. Install
dependencies — **in this exact order**:

```bash
pip install torch --index-url https://download.pytorch.org/whl/cpu
pip install -r requirements-dev.txt
```

> **Why install torch separately first?** If you skip this, pip pulls in the
> GPU (CUDA) build of PyTorch as a side effect of another dependency — about
> 2 GB of files this project never uses, since everything here runs on CPU.
> Installing the small CPU-only build first avoids that entirely.
>
> `requirements-dev.txt` is `requirements.txt` plus pytest. The production
> image installs only `requirements.txt`.

Set up the database tables and starter data, then run the server:

```bash
python manage.py migrate
python manage.py seed_data
python manage.py runserver
```

`seed_data` fills in the questionnaire, departments, and your admin account —
it's safe to run more than once. Leave this terminal running; the backend is
now live at `http://localhost:8000`.

### Step 4 — Start the frontend

Open a **third** terminal:

```bash
cd frontend
npm install
npm run dev -- --port 3100
```

Open **http://localhost:3100**. The dev server forwards `/api` requests to the
backend automatically.

### Step 5 — Load the course catalogue

Back in the backend terminal (or a new one, with the virtual environment
activated):

```bash
python manage.py sync_courses
```

It pulls the real catalogue from the institute's website (several minutes) and
updates the search index at the end. Refresh the browser once it finishes.

---

## 5. Trying it out

| Page | What to try |
|---|---|
| `/` | The homepage: how it works, how recommendations are built, an example roadmap and learning paths built from the live catalogue |
| `/wizard` | The full questionnaire: eight short steps, the last one an optional free-text box |
| `/wizard?mode=text` | Text only: write what you want in Persian or English, e.g. «پایتون بلدم و می‌خواهم هوش مصنوعی یاد بگیرم. هفته‌ای ۴ ساعت وقت دارم.» |
| Results page | Course cards with a fit score and reasons, a panel showing what was read from your text, and a roadmap per interest: phases, courses in prerequisite order, gaps the catalogue can't cover, a weekly plan |
| `/courses` | Browse and filter every active course |
| `/admin` | Staff dashboard: catalogue quality, sync history, analytics, feedback, settings |

The fit score compares the courses in one result list with each other; it's not
a probability of success. The wizard remembers your answers between visits; use
a private browser window to start from scratch.

---

## 6. Everyday commands

### Docker setup

| I want to... | Run |
|---|---|
| Start everything | `docker compose up -d` |
| Stop everything | `docker compose down` |
| See logs | `docker compose logs -f` |
| See logs for just the backend | `docker compose logs -f api` |
| Rebuild after code changes | `docker compose up -d --build` |
| Check service status and memory | `docker compose ps` and `docker stats --no-stream` |
| Re-sync courses now | `docker compose exec scheduler python manage.py sync_courses` |

### Local setup (Paths A and C)

| I want to... | Run (from `backend/`, with `.venv` active) |
|---|---|
| Re-sync courses | `python manage.py sync_courses` |
| Rebuild the search index | `python manage.py reindex` (add `--force` after changing the embedding model) |
| Run the test suite | `python -m pytest -q` |
| Measure recommendation quality | `python manage.py evaluate_engine` |
| Apply new migrations | `python manage.py migrate` |

The test suite (about 150 tests) takes a few seconds. Most tests need no
database, but the API scenario tests in `tests/test_api.py` create a temporary
test database, so the local PostgreSQL must be running (Path A or
`start-test-db.ps1`). They use a lightweight stand-in for the language model,
so no model is loaded.

`evaluate_engine` runs 28 hand-labelled cases against your local catalogue and
prints precision, recall, NDCG, catalogue coverage and whether roadmap
prerequisites come in order.

---

## 7. If something goes wrong

These are real problems people hit setting this up, with the actual fix —
not guesses.

<details>
<summary><b>"Microsoft Visual C++ 14.0 or greater is required" during <code>pip install</code></b></summary>

This only happens if you install `requirements-chroma.txt`: `chromadb` needs a
C++ compiler on Windows. The default vector store is FAISS
(`VECTOR_BACKEND=faiss`), which installs without one, so you don't need
ChromaDB at all. If you really want it, install the
[Build Tools for Visual Studio](https://visualstudio.microsoft.com/visual-cpp-build-tools/)
first.
</details>

<details>
<summary><b><code>ResolutionImpossible</code> mentioning numpy</b></summary>

You're likely on an outdated copy of the code. Pull the latest changes
(`git pull`) and try installing again — this was already fixed by pinning a
newer version of a dependency.
</details>

<details>
<summary><b>"relation 'users' already exists" when running <code>migrate</code></b></summary>

Your database already has tables from a previous, different attempt. The
clean fix is to run `migrate` against a genuinely empty database. If you used
`start-test-db.ps1`, re-run it with `-Recreate` to wipe it:

```powershell
.\scripts\start-test-db.ps1 -Recreate
```
</details>

<details>
<summary><b>Port 8000 or 3000/3100 is already in use</b></summary>

Another program (often another project's Docker container) is using it.

- With `run.ps1`: `.\run.ps1 -BackendPort 8010 -FrontendPort 3200`.
- Manually: `python manage.py runserver 8010`, then tell the frontend where the
  backend is before starting it — in PowerShell
  `$env:INTERNAL_API_URL = "http://127.0.0.1:8010"`, on macOS/Linux
  `export INTERNAL_API_URL=http://127.0.0.1:8010` — and run
  `npm run dev -- --port 3200`.

If you change the frontend port, add it to `CORS_ORIGINS` in `.env`
(e.g. `CORS_ORIGINS=http://localhost:3200`) and restart the backend.
</details>

<details>
<summary><b>"Not enough information" (422) instead of results</b></summary>

The answers and the text said nothing about what you want: no subject, goal or
level, and a very short text such as «سلام». Answer at least one question, or
write a sentence that names what you'd like to learn.
</details>

<details>
<summary><b>The results page comes back empty / no recommendations</b></summary>

Almost always means the catalogue or the search index is empty. Check
http://localhost/health (Docker) or http://localhost:8000/health (local):

- `courses_active` is 0 → no courses yet; run `sync_courses`.
- `courses_indexed` well below `courses_active` → run `python manage.py
  reindex` (or `docker compose exec scheduler python manage.py reindex`).
- `vector_store` is `false` → the index file couldn't be opened; check that
  `VECTOR_STORE_PATH` points somewhere writable.
</details>

<details>
<summary><b>Docker containers keep restarting / never turn "healthy"</b></summary>

Check the logs for the specific container that's failing:

```bash
docker compose logs api
```

The usual causes:

- `.env` still has a `CHANGE_ME_...` value for `SECRET_KEY`,
  `POSTGRES_PASSWORD` or `FIRST_ADMIN_PASSWORD` — the app deliberately refuses
  to start until they're replaced.
- `DOMAIN` or `ALLOWED_HOSTS` is empty — `docker compose` stops with
  "DOMAIN is required".
- You changed `POSTGRES_PASSWORD` after the database volume was created.
  Postgres reads it only once; either put the old one back or reset with
  `docker compose down -v` (this deletes the local database).
</details>

<details>
<summary><b>"400 Bad Request" in Docker</b></summary>

The address you opened isn't in `ALLOWED_HOSTS`. Use `http://localhost`, or add
the host name you're using to `ALLOWED_HOSTS` and run `docker compose up -d`.
</details>

---

## 8. Where to go next

Once it's running, these documents go deeper:

| Document | What's in it |
|---|---|
| [README.md](README.md) | Full project overview, how the recommendation engine works, screenshots |
| [complete_learn.md](complete_learn.md) | The whole system explained file by file, from scraping to the roadmap planner |
| [DEPLOYMENT_FA.md](DEPLOYMENT_FA.md) | Putting it on a VPS, step by step, in Persian |
| [docs/developer-guide.md](docs/developer-guide.md) | Project map, schema, common development tasks |
| [docs/architecture.md](docs/architecture.md) | How the pieces fit together, request flows |
| [docs/api-reference.md](docs/api-reference.md) | Every API endpoint |
| [docs/deployment.md](docs/deployment.md) | The design behind the deployment, including cPanel hosting |
| [docs/technical-audit.md](docs/technical-audit.md) | What was reviewed, what was fixed, and the evaluation numbers |
| [.env.example](.env.example) | Every configuration option, explained inline |

If you got stuck on something not covered above, check the "Known issues"
section of the [README](README.md#known-issues) — a couple of rough edges are
already documented there.
