# Deployment Guide

> **Step-by-step instructions for a fresh VPS, in Persian:**
> [`DEPLOYMENT_FA.md`](../DEPLOYMENT_FA.md). It is the authoritative runbook for
> the current `docker-compose.yml`; this page explains the design behind it.

Preferred target: a single VPS running Docker Compose, serving one institute.
That is the realistic shape of this deployment, and the stack is sized for it.
If the institute's actual hosting is cPanel rather than a VPS, see
[cPanel hosting](#cpanel-hosting) for the two fallback shapes that applies to.

## Contents

- [Deployment architecture](#deployment-architecture)
- [Requirements](#requirements)
- [First deployment](#first-deployment)
- [Populating the catalogue](#populating-the-catalogue)
- [TLS](#tls)
- [Operations](#operations)
- [Backup and restore](#backup-and-restore)
- [Upgrades](#upgrades)
- [Troubleshooting](#troubleshooting)
- [Scaling beyond one replica](#scaling-beyond-one-replica)
- [cPanel hosting](#cpanel-hosting)

---

## Deployment architecture

```mermaid
flowchart TB
    subgraph OptionA["Option A — Docker on a single VPS (preferred)"]
        direction TB
        UserA["Visitor"] --> NginxA["nginx container\nTLS, rate limits, cache"]
        NginxA --> WebA["web (Next.js)"]
        NginxA --> ApiA["api (Django + gunicorn)"]
        ApiA --> PgA[("postgres container")]
        ApiA --> VecA[("vector store volume")]
        ApiA --> RedisA[("redis container")]
        SchedA["scheduler container\nmanage.py run_scheduler"] --> PgA
        SchedA -->|"polite HTTP"| WPA["mftshiraz.ir\n(unchanged WordPress)"]
    end

    subgraph OptionB["Option B — cPanel hosting only supports PHP/MySQL"]
        direction TB
        UserB["Visitor"] --> WPB["mftshiraz.ir\nWordPress on existing cPanel\n— untouched"]
        WPB -.->|"REST API\nHTTPS, polite sync pull"| VPS

        subgraph VPS["Separate VPS — full Docker stack"]
            direction TB
            NginxB["nginx"] --> WebB["Next.js"]
            NginxB --> ApiB["Django REST API"]
            ApiB --> PgB[("PostgreSQL")]
            ApiB --> MLB["ML / recommendation\nengine + vector store"]
        end
    end

    subgraph OptionC["Option C — cPanel with Python + Node.js + PostgreSQL + SSH + cron"]
        direction TB
        NginxC["cPanel-managed\nApache/nginx + SSL"] --> PassengerC["Passenger\npassenger_wsgi.py → Django"]
        NginxC --> NodeC["cPanel Node.js App\nNext.js (standalone build)"]
        PassengerC --> PgC[("cPanel PostgreSQL")]
        CronC["cPanel Cron Jobs\n(replace the scheduler container)"] -->|"manage.py sync_courses\nreindex / refresh_popularity / prune"| PgC
        CronC -->|"polite HTTP"| WPC["mftshiraz.ir\n(same account or separate)"]
    end
```

*(source: [`docs/diagrams/06-deployment-architecture.mmd`](diagrams/06-deployment-architecture.mmd))*

**Option A is what the rest of this guide documents.** Options B and C are
covered in [cPanel hosting](#cpanel-hosting), for institutes whose existing
hosting is cPanel rather than a VPS they control.

---

## Requirements

| Resource | Minimum | Recommended | Why |
|---|---|---|---|
| CPU | 2 cores | 2–4 cores | Embedding courses is CPU-bound |
| RAM | 2 GB + 2 GB swap | 4 GB | The API holds torch and the model (~600–800 MB) |
| Disk | 15 GB | 25 GB | The backend image is ~2.2 GB unpacked; the rest is Postgres and backups |
| OS | Any Docker host | Ubuntu 24.04 LTS | — |

Each service has a memory and CPU ceiling in `docker-compose.yml` (api 1.5 GB,
scheduler 1.5 GB, postgres 512 MB, web 320 MB, redis 96 MB, nginx 64 MB).
Only nginx publishes ports; PostgreSQL and Redis sit on an internal network with
no route out.

No GPU. No paid API. Outbound HTTPS to `mftshiraz.ir` is required for
synchronisation, and to `huggingface.co` **at image build time only** (the model is
baked into `/opt/model_cache` in the image and the containers run with
`HF_OFFLINE=true`).

---

## First deployment

### 1. Configure

```bash
git clone https://github.com/Erfaani/Course_Recommender_mft_shiraz.git /opt/mft-recommender
cd /opt/mft-recommender
cp .env.example .env
```

Three values **must** be changed — the application refuses to start in production
otherwise:

```bash
# 64 random bytes
python -c "import secrets; print(secrets.token_urlsafe(64))"
```

| Variable | Notes |
|---|---|
| `SECRET_KEY` | JWT signing key. Changing it later invalidates all sessions |
| `POSTGRES_PASSWORD` | Database password |
| `FIRST_ADMIN_PASSWORD` | Bootstrap admin. Not reset on re-seed, so change it here |

Then set your public origin, which must match exactly or the browser will block
API calls:

```dotenv
DOMAIN=recommender.mftshiraz.ir
ALLOWED_HOSTS=recommender.mftshiraz.ir
CORS_ORIGINS=https://recommender.mftshiraz.ir
NEXT_PUBLIC_API_URL=/api
NGINX_SITE=http          # https once the certificate exists (see TLS)
HTTPS_ENABLED=false      # true together with NGINX_SITE=https
```

> `NEXT_PUBLIC_API_URL` is inlined into the client bundle **at build time** —
> Next.js cannot read it at runtime. Changing it requires rebuilding the `web`
> image, not just restarting it.

### 2. Build and start

```bash
docker compose up -d --build
```

The first build takes 10–20 minutes: it installs CPU-only torch and downloads the
embedding model into the image.

### 3. Verify

```bash
docker compose ps                      # all services healthy
curl -s localhost/health | jq
```

```json
{ "status": "ok", "database": true, "vector_store": true, "courses_indexed": 0 }
```

`courses_indexed: 0` is expected — nothing has been synchronised yet.

Migrations and seeding run automatically in the API entrypoint (only the `api`
service sets `RUN_MIGRATIONS=1`; the scheduler never migrates). To confirm:

```bash
docker compose logs api | grep -E "entrypoint|seed"
```

---

## Populating the catalogue

```bash
# 1. Authenticate
TOKEN=$(curl -s -X POST localhost/api/v1/auth/login \
  -H 'Content-Type: application/json' \
  -d '{"email":"admin@mftshiraz.ir","password":"<your password>"}' | jq -r .access_token)

# 2. Full synchronisation (returns 202 immediately)
curl -X POST localhost/api/v1/admin/sync \
  -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -d '{"full": true}'

# 3. Watch it — 266 pages at ≥250 ms apart takes several minutes
watch -n 10 "curl -s localhost/api/v1/admin/sync/runs \
  -H 'Authorization: Bearer $TOKEN' | jq '.items[0]'"

# 4. Build the embedding index
curl -X POST localhost/api/v1/admin/reindex -H "Authorization: Bearer $TOKEN"

# 5. Confirm
curl -s localhost/health | jq '.courses_indexed'
```

A healthy first run reports roughly:

```json
{ "status": "success", "courses_discovered": 266,
  "courses_created": 266, "courses_failed": 0, "http_requests": 540 }
```

**Expected warnings.** These are upstream data gaps, not faults:

| Warning | Meaning |
|---|---|
| `wc/store/v1/products returned HTTP 500` | The institute's Store API is broken; prices are scraped instead |
| `<id>:difficulty_defaulted` | No level evidence found; queued for curation |
| `<id>:price_not_found` | Investigate if frequent — the theme's price markup may have changed |

Afterwards, check the curation queue — the single highest-leverage action for
recommendation quality:

```
https://your-domain/admin/courses?needs_curation=true
```

---

## TLS

The stack starts on HTTP (`NGINX_SITE=http`) so it can be checked before the
certificate exists. nginx serves the ACME challenge from a shared volume, so
certbot runs as a container and nothing is installed on the host:

```bash
docker compose run --rm --entrypoint certbot certbot certonly --webroot \
  -w /var/www/certbot -d recommender.mftshiraz.ir \
  --email you@example.com --agree-tos --no-eff-email
```

Then in `.env`:

```dotenv
NGINX_SITE=https
HTTPS_ENABLED=true
COMPOSE_PROFILES=tls
```

and `docker compose up -d`. nginx switches to
`deploy/nginx/templates/https.conf.template` (HTTP redirects to HTTPS, HSTS on),
Django marks cookies `Secure`, and the `certbot` service (profile `tls`) checks for
renewal twice a day. nginx reloads itself every 12 hours to pick up a renewed
certificate.

---

## Operations

### Scheduled jobs

The `scheduler` container runs on `Asia/Tehran`:

| Job | Schedule | Purpose |
|---|---|---|
| `sync` | `SYNC_SCHEDULE_CRON` (03:00) | Incremental sync, then reindex if anything changed |
| `reindex` | every 6 h | Catch manual edits and interrupted syncs |
| `popularity` | 04:30 | Recompute engagement priors |
| `prune` | 05:00 | Expired tokens, old events, and **release crashed sync runs** |

The `prune` job matters more than it looks: a run left in `RUNNING` by a container
restart would otherwise block every future sync, because the API refuses
concurrent runs.

```bash
docker compose logs -f scheduler
docker compose stop scheduler          # pause all scheduled work
```

### Tuning the ranking

Adjust weights in the admin UI (`/admin/settings`) — they are validated to sum to
1.0. Guidance:

| Symptom | Adjustment |
|---|---|
| Results feel topically off | Raise `weight_semantic` |
| Exact technology searches miss | Raise `weight_content` |
| Budget or level respected too loosely | Raise `weight_rule` |
| Too many "no results" | Lower `min_confidence_threshold` |
| Irrelevant results appearing | Raise `min_confidence_threshold` |

### Logs

JSON to stdout, with a `request_id` correlating a request across the API, sync and
recommendation layers.

```bash
docker compose logs api | jq 'select(.level == "error")'
docker compose logs api | jq 'select(.event | startswith("sync."))'
docker compose logs api | jq 'select(.request_id == "b8166ff9-...")'
```

---

## Backup and restore

**PostgreSQL is the only stateful component that matters.** The vector store is a
derived cache, rebuildable with `manage.py reindex`; the model is part of the
image. `scripts/backup-db.sh` takes a compressed dump into `backups/` and keeps
the newest 14.

```bash
# Backup
docker compose exec -T postgres pg_dump -U mft -Fc mft_recommender \
  > "backup-$(date +%F).dump"

# Restore
docker compose exec -T postgres pg_restore -U mft -d mft_recommender --clean \
  < backup-2026-07-30.dump
docker compose exec scheduler python manage.py reindex
```

Daily, keeping 14 days:

```
30 2 * * * cd /opt/mft-recommender && ./scripts/backup-db.sh >> backups/backup.log 2>&1
```

Verify a restore into a scratch database periodically. An untested backup is not a
backup.

---

## Upgrades

```bash
git pull
docker compose build
docker compose up -d
```

Migrations apply automatically on API start (`manage.py migrate --noinput` in
`docker-entrypoint.sh`). To review the SQL a pending migration will run first:

```bash
docker compose run --rm --entrypoint "" api python manage.py sqlmigrate <app_label> <migration_name>
# e.g.: python manage.py sqlmigrate catalog 0002_add_something
```

`python manage.py showmigrations` lists every app's migrations and which are
already applied, useful for spotting what a deploy is about to run before it
runs it.

### Changing the embedding model

```bash
# 1. Edit .env: EMBEDDING_MODEL and EMBEDDING_DIMENSIONS (must match the model)
docker compose build api && docker compose up -d api
# 2. MANDATORY — old vectors are not comparable with new ones
curl -X POST localhost/api/v1/admin/reindex -H "Authorization: Bearer $TOKEN"
```

Skipping step 2 silently degrades every recommendation with no visible error. If
the configured `EMBEDDING_DIMENSIONS` disagrees with the model, the backend logs
`embeddings.dimension_mismatch` and trusts the model.

### Rollback

```bash
git checkout <previous-tag>
docker compose build && docker compose up -d
# Only if the release included a migration:
docker compose run --rm --entrypoint "" api python manage.py migrate <app_label> <previous_migration_name>
```

---

## Troubleshooting

| Symptom | Cause and fix |
|---|---|
| `api` unhealthy, logs show `password authentication failed` | `POSTGRES_PASSWORD` changed after the volume was initialised. Postgres only reads it on first init — either restore the old value or recreate the volume (destroys data) |
| Startup fails: `SECRET_KEY must be set` | The development default is refused in production. Generate one |
| Startup fails: `weights must sum to 1.0` | The four `WEIGHT_*` values do not total 1.0 |
| Recommendations return `items: []` for everyone | Vector index empty (`courses_indexed: 0`) → run reindex. Or `min_confidence_threshold` too high |
| All courses labelled `اعلام‌نشده` for delivery | Expected: 33% of the catalogue publishes no mode |
| No durations anywhere | Expected: ~93% unpublished. Fill them via the curation queue |
| Sync returns 409 forever | A run is stuck in `RUNNING`. The `prune` job clears it at 05:00, or restart the `api` and wait |
| `courses_failed` high | Check `/admin/sync/runs/{id}/items?action=failed`. Usually upstream 5xx; the run retries with backoff |
| Frontend loads, all API calls fail | `CORS_ORIGINS` does not include the browser's origin, or `NEXT_PUBLIC_API_URL` was changed without rebuilding `web` |
| Persian text renders as boxes | The font is missing. `npm run copy-fonts` runs automatically before build; confirm `vazirmatn` installed |
| `web` build fails on the font | Run `npm install` — the font ships in the `vazirmatn` package, not committed as a binary |

### Health as a diagnostic

```bash
curl -s localhost/health | jq
```

| Reading | Interpretation |
|---|---|
| `database: false` | The only condition that fails the container health check |
| `vector_store: false` | Volume permissions, or a corrupt index. Reindex |
| `courses_indexed` < active courses | Stale index. Reindex |
| `llm_provider: "local"` | Correct default. No external calls are made |

---

## Scaling beyond one replica

Two things must change **before** running more than one `api` container:

**1. Move migrations out of the entrypoint.** Concurrent replicas would race on
`manage.py migrate`. Run it as a one-shot job:

```yaml
migrate:
  build: ./backend
  entrypoint: ["python", "manage.py", "migrate", "--noinput"]
  depends_on: { postgres: { condition: service_healthy } }
```

and drop the `manage.py migrate` line from `docker-entrypoint.sh`.

**2. Share the vector store.** Chroma's persistent client is a local directory and
is not safe for concurrent writers across containers. Either run Chroma in server
mode as its own service, or move to `pgvector` and keep vectors in PostgreSQL,
which also removes a volume from the backup story.

The application layer is otherwise stateless: sessions live in PostgreSQL, not in
memory. Also note that `docs/architecture.md` records the point at which loading
the whole catalogue per recommendation stops being viable (~5,000 courses).

---

## cPanel hosting

Docker on a VPS (above) is the preferred shape. Not every institute has one,
so here is what changes if the only hosting available is cPanel. Which of the
two scenarios below applies depends entirely on what that cPanel account
actually supports — check before assuming.

### Scenario 1 — cPanel supports Python, Node.js, PostgreSQL, SSH and cron

Most "Premium"/"Business" cPanel/WHM plans and cPanel-on-a-real-VPS setups
qualify. In this shape the whole application still runs on the same account,
just without Docker.

**Django, via Passenger.** cPanel's "Setup Python App" feature runs Django
through Phusion Passenger instead of gunicorn. Point it at a
`passenger_wsgi.py` at the app root:

```python
# backend/passenger_wsgi.py
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

from django.core.wsgi import get_wsgi_application

application = get_wsgi_application()
```

cPanel's Python App UI creates the virtualenv and exposes an "Enter to the
virtual environment" command — use it for `pip install -r requirements-dev.txt`,
`python manage.py migrate`, `python manage.py collectstatic`, and
`python manage.py seed_data`, the same commands `docker-entrypoint.sh` runs,
just invoked by hand (or by a cron job) instead of a container entrypoint.

**Next.js, via cPanel's Node.js App.** Same idea: cPanel's "Setup Node.js App"
runs `node server.js` against the `output: 'standalone'` build
(`next build`, then cPanel points at `.next/standalone/server.js`) that
`frontend/Dockerfile` already produces for the Docker path — no frontend code
changes, only how the process is supervised.

**PostgreSQL.** Use cPanel's own PostgreSQL database feature. Point
`POSTGRES_HOST`/`POSTGRES_PORT`/etc. at it in `.env` exactly as for the VPS
path; nothing in the Django settings assumes a container-networked host.

**The scheduler becomes cPanel Cron Jobs**, replacing the long-running
`scheduler` container — cPanel/shared hosting doesn't keep an arbitrary
background process alive the way Docker Compose does. Each of the four
existing scheduled jobs becomes a management command invoked on its own cron
line, inside the Python app's virtualenv:

```cron
0 3 * * *    cd ~/backend && ~/virtualenv/backend/3.12/bin/python manage.py sync_courses
0 */6 * * *  cd ~/backend && ~/virtualenv/backend/3.12/bin/python manage.py reindex
30 4 * * *   cd ~/backend && ~/virtualenv/backend/3.12/bin/python manage.py refresh_popularity
0 5 * * *    cd ~/backend && ~/virtualenv/backend/3.12/bin/python manage.py prune
```

(`sync_courses`, `reindex`, `refresh_popularity` and `prune` wrap the same
`job_sync`/`job_reindex`/`job_refresh_popularity`/`job_prune` functions
`sync/management/commands/run_scheduler.py` already defines — exposing them
as separate one-shot commands for cron is a small addition, not a rewrite;
the scheduler's job bodies are the source of truth for what each cron line
must do.)

**Reverse proxy / SSL.** cPanel's own Apache/nginx (via AutoSSL) fronts both
apps — a subdomain or a path-based proxy rule routes `/` to the Node.js app
and `/api/`, `/django-admin/`, `/static/` to the Python app, mirroring
`deploy/nginx/nginx.conf`'s location blocks. The exact mechanism (an
`.htaccess` `ProxyPass`, or cPanel's Application Manager reverse-proxy option)
depends on the specific cPanel/WHM version.

### Scenario 2 — cPanel only supports PHP/MySQL

Some shared-hosting plans genuinely can't run Python or Node.js processes at
all. Forcing Django, Next.js and the ML stack onto that hosting is not
possible, so the shape changes instead of the software:

```
Existing WordPress (cPanel, PHP/MySQL)  ──── stays exactly where it is
                │
                │  REST API — the sync job already pulls from here over
                │  HTTPS; nothing about this direction changes, it now
                │  just crosses the public internet instead of a Docker
                │  network
                ▼
Separate VPS — the full Docker Compose stack from "Deployment architecture"
above (nginx, Next.js, Django REST API, PostgreSQL, ML/recommendation engine)
```

**WordPress is untouched.** The institute's site keeps running on its
existing cPanel hosting, unchanged, unmigrated. The recommendation platform
is simply a separate application on a separate VPS that happens to read
`mftshiraz.ir`'s public REST API — exactly the relationship it already has in
the Docker-on-one-VPS shape, just with the WordPress side no longer
colocated. `WP_BASE_URL` in `.env` just points at the public domain instead
of an internal hostname, and everything in
[`docs/wordpress-integration.md`](wordpress-integration.md) — the strategy
negotiation, the politeness limits, the extraction coverage — applies
unchanged, since it was always talking to the public site over HTTPS, never
to WordPress's internals directly.

**Linking the two.** However the institute wants visitors to discover the
recommender — a nav link or button on the WordPress site pointing at
`https://recommender.mftshiraz.ir` (or a subdomain the VPS serves) — is a
WordPress-side content change, not something this platform needs to
implement or depend on.
