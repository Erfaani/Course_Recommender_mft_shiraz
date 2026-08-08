# Deployment Guide

Target: a single VPS running Docker Compose, serving one institute. That is the
realistic shape of this deployment, and the stack is sized for it.

## Contents

- [Requirements](#requirements)
- [First deployment](#first-deployment)
- [Populating the catalogue](#populating-the-catalogue)
- [TLS](#tls)
- [Operations](#operations)
- [Backup and restore](#backup-and-restore)
- [Upgrades](#upgrades)
- [Troubleshooting](#troubleshooting)
- [Scaling beyond one replica](#scaling-beyond-one-replica)

---

## Requirements

| Resource | Minimum | Recommended | Why |
|---|---|---|---|
| CPU | 2 cores | 4 cores | Embedding 266 courses is CPU-bound |
| RAM | 4 GB | 8 GB | ~1.5 GB for torch + the model, plus Postgres |
| Disk | 20 GB | 40 GB | ~2.5 GB of images, the rest for Postgres and backups |
| OS | Any Docker host | Ubuntu 22.04 LTS | — |

No GPU. No paid API. Outbound HTTPS to `mftshiraz.ir` is required for
synchronisation, and to `huggingface.co` **at image build time only** (the model is
baked in; set `HF_OFFLINE=true` for air-gapped runtime).

---

## First deployment

### 1. Configure

```bash
git clone <repository> && cd <repository>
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
ENVIRONMENT=production
CORS_ORIGINS=https://recommender.mftshiraz.ir
NEXT_PUBLIC_API_URL=/api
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

Migrations and seeding run automatically in the API entrypoint. To confirm:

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

The stack ships HTTP-only so it can be verified before DNS is pointed at it. To
enable HTTPS:

```bash
sudo certbot certonly --standalone -d recommender.mftshiraz.ir
sudo mkdir -p deploy/nginx/certs
sudo cp /etc/letsencrypt/live/recommender.mftshiraz.ir/{fullchain,privkey}.pem \
        deploy/nginx/certs/
```

Uncomment the `server { listen 443 ssl; ... }` block at the bottom of
`deploy/nginx/nginx.conf`, copy the `location` blocks from the port-80 server into
it, then make port 80 redirect:

```nginx
server {
    listen 80;
    server_name recommender.mftshiraz.ir;
    location /.well-known/acme-challenge/ { root /var/www/certbot; }
    location / { return 301 https://$host$request_uri; }
}
```

```bash
docker compose restart nginx
```

Renewal (certbot's timer handles the certificate itself):

```
0 3 * * 1 cd /srv/mft && docker compose restart nginx
```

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
derived cache, rebuildable with `POST /admin/reindex`; the model cache is
re-downloadable.

```bash
# Backup
docker compose exec -T postgres pg_dump -U mft -Fc mft_recommender \
  > "backup-$(date +%F).dump"

# Restore
docker compose exec -T postgres pg_restore -U mft -d mft_recommender --clean \
  < backup-2026-07-30.dump
docker compose restart api
curl -X POST localhost/api/v1/admin/reindex -H "Authorization: Bearer $TOKEN"
```

Daily, keeping 14 days:

```
0 2 * * * cd /srv/mft && docker compose exec -T postgres pg_dump -U mft -Fc mft_recommender > /backups/mft-$(date +\%F).dump && find /backups -name 'mft-*.dump' -mtime +14 -delete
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

Migrations apply automatically on API start. To review one first:

```bash
docker compose run --rm --entrypoint "" api alembic upgrade head --sql
```

That works because the initial migration uses explicit operations rather than
`metadata.create_all()`, which emits nothing offline.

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
docker compose run --rm --entrypoint "" api alembic downgrade -1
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
`alembic upgrade`. Run it as a one-shot job:

```yaml
migrate:
  build: ./backend
  entrypoint: ["alembic", "upgrade", "head"]
  depends_on: { postgres: { condition: service_healthy } }
```

and drop the `alembic upgrade head` line from `docker-entrypoint.sh`.

**2. Share the vector store.** Chroma's persistent client is a local directory and
is not safe for concurrent writers across containers. Either run Chroma in server
mode as its own service, or move to `pgvector` and keep vectors in PostgreSQL,
which also removes a volume from the backup story.

The application layer is otherwise stateless: sessions live in PostgreSQL, not in
memory. Also note that `docs/architecture.md` records the point at which loading
the whole catalogue per recommendation stops being viable (~5,000 courses).
