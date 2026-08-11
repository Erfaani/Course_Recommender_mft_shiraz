# WordPress Integration Audit — mftshiraz.ir

This document records what the institute's site **actually** exposes, measured
against the live installation. Every design decision in `backend/sync/` and
`backend/engine/recommender/` follows from these findings, so re-run the audit
(`scripts/audit_upstream.py`) before changing extraction logic.

*Audit date: 2026-07-30. Site: WordPress + WooCommerce + Elementor.*

The WordPress site itself is untouched by this platform — it remains exactly
where it is, on its existing hosting, and is never modified. The
recommendation platform is a separate application that only *reads* from it,
over the same public REST API documented below, on the schedule described in
[§7](#7-politeness). See [`deployment.md`](deployment.md#cpanel-hosting) for
what changes (or doesn't) about this relationship across the supported
hosting shapes.

## Sync pipeline

```mermaid
flowchart TD
    Trigger["Sync triggered\nscheduled (03:00 daily) or\nPOST /api/v1/admin/sync"]
    Trigger --> Probe["Probe capabilities\n(sync/wordpress_client.py)"]

    Probe --> S1{"wc/v3 products?\n(consumer key/secret)"}
    S1 -->|available| Use1["Strategy: wc_rest"]
    S1 -->|no creds| S2{"wc/store/v1\nproducts?"}
    S2 -->|"200 (rare — usually 500)"| Use2["Strategy: wc_rest (store)"]
    S2 -->|"500 on this site"| S3["wp/v2/product\n(always available)"]
    S3 --> Use3["Strategy: wp_rest\n+ scrape rendered HTML for price"]

    Use1 --> Fetch
    Use2 --> Fetch
    Use3 --> Fetch

    Fetch["Fetch products\npolite: ≤4 concurrent, ≥250ms apart,\nconditional ETag/If-Modified-Since,\nexponential backoff on 429/5xx"]
    Fetch --> Hash{"content_hash\nunchanged?"}
    Hash -->|yes| Skip["Skip write + re-embed\n(courses_unchanged++)"]
    Hash -->|no| Extract["Extract fields\nsync/extractors.py\nregex + selectolax over Persian prose"]

    Extract --> Curated{"Field in\nCourse.curated_fields?"}
    Curated -->|yes, staff-edited| Preserve["Preserve curated value\n(never overwritten by sync)"]
    Curated -->|no| Write["Upsert Course + relations\n(sync/synchronizer.py, Django ORM)"]
    Preserve --> Write

    Write --> Index["Re-embed if changed\n(sync/indexing.py)\n→ vector store"]
    Write --> Log[("SyncItemLog\ncreated/updated/deleted/failed")]
    Skip --> RunLog

    Index --> RunLog[("SyncRun summary\ndiscovered/created/updated/\nunchanged/deleted/failed")]
```

*(source: [`docs/diagrams/04-wordpress-integration.mmd`](diagrams/04-wordpress-integration.mmd))*

---

## 1. Courses are WooCommerce products

The brief specified `https://mftshiraz.ir/course-category/`. **That URL returns
HTTP 404.** There is no `course` post type and no `course-category` taxonomy.

`GET /wp-json/wp/v2/types` reports these public post types:

| Post type | REST base | Holds courses? |
|---|---|---|
| `post` | `posts` | No |
| `page` | `pages` | No |
| `attachment` | `media` | No |
| **`product`** | **`product`** | **Yes — all 266 courses** |
| `sc-quiz` | `sc-quiz` | No |

Course taxonomy is therefore `product_cat` / `product_tag`, not
`course-category`. Configured via `WP_PRODUCT_REST_BASE` and
`WP_CATEGORY_REST_BASE` so a future migration to a real course CPT needs only an
environment change.

**Total courses: 266** (`X-WP-Total` on `/wp-json/wp/v2/product`).

## 2. Available endpoints

| Endpoint | Status | Used for |
|---|---|---|
| `wp/v2/product` | Works, unauthenticated | Titles, slugs, content, categories, tags, modified dates |
| `wp/v2/product_cat` | Works | Category tree |
| `wc/store/v1/products/categories` | Works | Category counts |
| `wc/store/v1/products` | **HTTP 500** | Would have supplied prices — unusable |
| `wc/v3/products` | Requires consumer key/secret | Optional richer path when credentials are configured |

`wc/store/v1/products` failing is the single most consequential finding: it is
the only endpoint that would return prices as structured data. The synchroniser
therefore **must** parse the rendered product page for price. The Store API is
still probed on each run — if the institute repairs it, `SyncStrategy.WC_REST`
is selected automatically and scraping stops.

## 3. What `wp/v2/product` does *not* return

Confirmed absent from the payload: **price**, `sale_price`, duration,
prerequisites, instructor, schedule, capacity, age limits, certificate.
`meta` is an empty array — no custom fields are exposed to REST.

Course pages contain **no JSON-LD `Course` block** and **no WooCommerce
attribute table** (`table.shop_attributes` is absent). Everything beyond
title/category/image must be recovered from Persian prose.

## 4. Measured extraction coverage

Across a 30-course sample spread over the whole catalogue:

| Field | Coverage | Source | Notes |
|---|---:|---|---|
| Price | **100%** | Page HTML (`<del>`/`<ins>`) | Confidence 0.95 |
| Sale price | 93% | Page HTML | Nearly every course is discounted |
| Learning objectives | 90% | Prose sections | Filtered for slogans/CTAs |
| Certificate | 70% | Prose | |
| Delivery mode | 67% | Prose | All resolved `in_person` |
| Difficulty (evidenced) | 53% | Title / level declaration | Rest defaults to `beginner` at confidence 0 |
| Prerequisites (known) | 40% | Prose | Tri-state: 7% explicitly "none" |
| **Duration (hours)** | **7%** | Prose | **Effectively unpublished — see §5** |
| Instructor | 0% | — | Never published |
| Age range | 3% | Prose | |

## 5. Consequences for the recommender

**Duration is not published.** Verified three ways: no attribute tables, no
duration meta, and no duration phrasing in prose for 93% of courses.

This directly constrains the questionnaire's
*«در هفته چند ساعت زمان دارید؟»* question:

* Weekly availability is a **soft ranking signal, never a hard filter**. Filtering
  on it would eliminate 93% of the catalogue on missing data alone.
* A course with `duration_hours IS NULL` is **never penalised** for it — see
  `engine/recommender/rules.py::score_time_fit`, which returns a neutral score for
  unknown duration rather than a low one.
* The UI must not invent a duration. Cards omit the field when it is `NULL`.
* `Course.is_curated` / `curated_fields` let staff supply durations through the
  admin dashboard; curated values survive subsequent syncs.

**Difficulty needs linguistic care.** Two false-positive classes were found and
fixed (regression-tested in `tests/test_extractors.py`):

* `تخصصی` / `حرفه‌ای` are *marketing adjectives* ("آموزش تخصصی دوخت مانتو"),
  not levels. They appeared on absolute-beginner sewing workshops.
* `پایه و پیشرفته` ("basic **and** advanced") describes curriculum *coverage*.
  Read as a level it would exclude the beginners the course targets, so a stated
  level *range* now resolves to the bottom of that range.

**`آنلاین` is a false friend.** On this site it occurs only as
«ثبت‌نام آنلاین» (online *enrolment*) and as a subject («بازاریابی آنلاین») — on
workshops that state a physical venue. Naive matching labelled in-person
workshops `online`, which as a hard filter is the most damaging possible error.
Commerce and topic contexts are now excised before delivery matching.

## 6. Cohort duplication

Course titles carry a cohort suffix: `حسابداری جامع ویژه بازار کار – گروه 64`
and `– گروه 72` are the **same course**, same price, different intake. Left
alone, one course family could occupy several of the five recommendation slots.

`engine/recommender/dedupe.py` groups courses into families by normalised title and
returns only the best representative per family. Genuine level sequences are
preserved — `زبان انگلیسی A1.1` and `B2.1` are *different* courses and must both
remain eligible.

## 7. Politeness

This is a live production site for a real institute.

* Max 4 concurrent requests (`WP_MAX_CONCURRENCY`), ≥250 ms between requests.
* Conditional requests via `If-Modified-Since`; unchanged courses are skipped by
  content hash before any parsing or embedding work.
* Identifiable `User-Agent` with a contact URL.
* Exponential backoff with jitter on 429/5xx; `Retry-After` honoured.
