# Complete Learning Guide — MFT Shiraz Course Recommendation Platform

A file-by-file, stage-by-stage walkthrough of the whole system: how data is
collected from a live WordPress site, how it is cleaned and turned into
structured fields, how the recommendation engine decides what to show, what
Django and the frontend each do, and why every non-obvious choice was made. It
covers the deterministic roadmap planner, the free-text reader and the
production Docker stack added in the production-readiness work.

This document assumes you have the code open next to it. Every section names
real files and real functions so you can jump straight to them.

---

## Table of contents

1. [The one-paragraph mental model](#1-the-one-paragraph-mental-model)
2. [System map](#2-system-map)
3. [Part I — How data is collected](#part-i--how-data-is-collected)
4. [Part II — How data is polished](#part-ii--how-data-is-polished)
5. [Part III — How the recommender decides](#part-iii--how-the-recommender-decides)
6. [Part IV — What Django and the backend actually do](#part-iv--what-django-and-the-backend-actually-do)
7. [Part V — What the frontend does](#part-v--what-the-frontend-does)
8. [Part VI — Folder-by-folder, file-by-file reference](#part-vi--folder-by-folder-file-by-file-reference)
9. [Part VII — Cross-cutting principles](#part-vii--cross-cutting-principles)
10. [Part VIII — Trace-it-yourself exercises](#part-viii--trace-it-yourself-exercises)

---

## 1. The one-paragraph mental model

There are exactly **two flows** in this system, and everything else is
plumbing around them.

**Flow A — the catalogue flow (write path, runs nightly).**
A scheduled job fetches ~266 course pages from `mftshiraz.ir`, strips the HTML
down to Persian prose, mines that prose with regexes for price, duration,
difficulty, prerequisites, objectives and delivery mode, stores the result in
PostgreSQL, and converts each course into a 384-dimension vector stored in a
local FAISS vector index.

**Flow B — the recommendation flow (read path, runs per user).**
A visitor answers seven questions and may add a few sentences of their own (or
skips the questions and only writes). The text is read by plain rules into
structured signals, and answers plus text become a `UserProfile` object. The
engine embeds the profile into the *same* vector space, retrieves nearest
courses, applies hard filters, scores every survivor on four blended signals,
collapses duplicate cohorts, drops weak matches and renders Persian explanations
from reason codes. A separate deterministic planner then walks a curated skill
graph to build one roadmap per interest: phases, courses in prerequisite order,
gaps the catalogue can't cover. The entire run is persisted for auditing.

**No generative model is involved anywhere in Flow B.** The only model is the
local sentence-embedding model used for retrieval.

Everything else — Django apps, auth, the admin dashboard, analytics — exists to
operate, observe, correct or explain those two flows.

---

## 2. System map

```
                    ┌──────────────────────────────┐
                    │   mftshiraz.ir (WordPress)   │  <- real production site
                    │  WooCommerce `product` posts │     of a real institute
                    └──────────────┬───────────────┘
                                   │  HTTP (polite: 4 concurrent, 250ms gap,
                                   │        ETag/304, exponential backoff)
                    ┌──────────────▼───────────────┐
   FLOW A           │  sync/wordpress_client.py    │
   (nightly)        │  sync/extractors.py          │  regex mining of Persian prose
                    │  engine/nlp/pipeline.py      │  keywords, skills, schedule
                    │  sync/synchronizer.py        │  upsert / diff / soft-delete
                    └──────────────┬───────────────┘
                                   │
              ┌────────────────────┴────────────────────┐
              ▼                                         ▼
   ┌────────────────────┐                    ┌──────────────────────┐
   │    PostgreSQL      │                    │  Vector index        │
   │  courses, skills,  │<-- sync/indexing ->│  FAISS (default)     │
   │  runs, feedback... │    embeddings.py   │  384-dim, cosine     │
   └─────────┬──────────┘                    └──────────┬───────────┘
             │                                          │
             │        ┌─────────────────────────────────┘
             ▼        ▼
   ┌──────────────────────────────────────────┐
   │  engine/recommender/engine.py            │   FLOW B (per request)
   │   retrieve -> filter -> score -> dedupe  │
   │   -> gate -> explain                     │
   │  engine/recommender/learning_path.py     │
   │   skill graph -> roadmap per interest    │
   └──────────────────┬───────────────────────┘
                      │  Django REST Framework  /api/v1/*
                      ▼
   ┌──────────────────────────────────────────┐
   │  Next.js 15 App Router (Persian, RTL)    │
   │  landing · wizard · results · courses ·  │
   │  admin dashboard                         │
   └──────────────────────────────────────────┘
```

**The layering rule that governs the whole backend:**
`backend/engine/` never imports an app's `models.py` for domain values — it is
framework-free in the sense that matters: it only ever *reads attributes* off
whatever objects you hand it, and never issues an ORM query itself. That is why
most of the ~150-test suite can feed it plain duck-typed dataclasses with no
database. Django apps (`accounts/`, `catalog/`, `questionnaire/`,
`recommendations/`, `sync/`) own HTTP and the ORM; `common/enums.py` is the
shared vocabulary that lets both sides speak without importing each other.

---

# Part I — How data is collected

## I.1 The problem that shaped everything

Before any code was written, the upstream WordPress install was audited
(`docs/wordpress-integration.md`). Three findings changed the design:

| Expected | Reality |
|---|---|
| A `course-category` taxonomy | 404. Courses are WooCommerce `product` posts under `product_cat`. |
| Structured duration/prereq/objective fields | Only **title, category, image** are structured. Everything else is Persian prose in a `content.rendered` blob. |
| `wc/store/v1/products` for prices | **HTTP 500.** Prices exist only inside rendered page HTML. |

Then measured field coverage across a 30-course sample:

| Field | Coverage |
|---|---:|
| Price | 100% |
| Learning objectives | 90% |
| Certificate | 70% |
| Delivery mode | 67% |
| Prerequisites | 40% |
| **Duration** | **7%** |

That 7% is the single most important number in the codebase. It is why
`NULL` never means "bad" anywhere in the scoring logic (see Part III.4).

## I.2 Stage 1 — HTTP acquisition

**File: `backend/sync/wordpress_client.py`** (458 lines, pure httpx + asyncio,
zero database calls)

This is the only module that talks to the institute's server. Because that
server is a live production site with real students on it, politeness is a
*functional requirement*, not a courtesy. Five mechanisms enforce it:

### a. Concurrency cap + rate limiter

```python
self._semaphore = asyncio.Semaphore(settings.WP_MAX_CONCURRENCY)         # default 4
self._limiter   = RateLimiter(settings.WP_MIN_REQUEST_INTERVAL_SECONDS)  # 0.25s
```

`RateLimiter.acquire()` holds an `asyncio.Lock` and sleeps until at least
`min_interval` has passed since the last request *started*. The lock means
concurrent workers serialise their start times rather than all firing at once.

### b. Retry with full jitter

```python
_RETRY_STATUS = frozenset({408, 425, 429, 500, 502, 503, 504})
delay = min(2.0 ** attempt, 30.0) * (0.5 + random.random())
```

404 and 403 are **permanent** and never retried — retrying them just hammers
the server for nothing. An explicit `Retry-After` header wins over the local
backoff. The jitter matters: without it, four parallel workers that all hit a
503 would retry in lockstep and re-create the same thundering herd.

### c. Capability probing

`probe_capabilities()` runs **once per sync run** and measures what actually
works right now, rather than assuming:

```
wp_rest   -> GET /wp-json/wp/v2/product?per_page=1     # baseline, must work
wc_store  -> GET /wp-json/wc/store/v1/products         # returns 500 on this site
wc_rest   -> GET /wp-json/wc/v3/products               # only if credentials exist
```

`Capabilities.preferred_strategy` then picks `WC_REST > WP_REST > SCRAPE`.
Endpoint availability on this particular site has proven unstable, which is
exactly why it is *measured* and the notes are recorded on the sync log.

### d. Conditional requests

`fetch_page_html()` sends `If-None-Match` / `If-Modified-Since` from stored
`ETag` / `Last-Modified` validators. An unchanged page costs a **304 with no
body** instead of a full download. The counter `RequestStats.not_modified`
tracks how often this saved a transfer.

### e. Honest identification

```
User-Agent: MFT-Recommender-Sync/1.0 (+https://mftshiraz.ir)
```

The bot says what it is and links back. `_fields=` on every request keeps
payloads minimal — only the columns actually needed are requested.

### What it fetches

| Method | Endpoint | Returns |
|---|---|---|
| `iter_products()` | `wp/v2/product` (paginated) | title, slug, content, excerpt, categories, tags, `modified_gmt` |
| `fetch_categories()` | `wp/v2/product_cat` | terms + a `slug_decoded` copy (WordPress percent-encodes Persian slugs) |
| `fetch_tags()` | `wp/v2/product_tag` | tag terms |
| `fetch_media(id)` | `wp/v2/media/{id}` | featured image URL + dimensions |
| `fetch_page_html(url)` | the rendered product page | **the only source of price** |

Note `iter_products(modified_after=...)`: an incremental run asks WordPress for
only the products changed since the last successful sync. That is the cheap
path. Deletions are invisible to such a query, so they are handled separately.

## I.3 Stage 2 — Orchestration

**File: `backend/sync/synchronizer.py`** (740 lines)

`CourseSynchronizer.run()` is the entry point for every sync, whether triggered
by the scheduler, a management command, or an admin clicking "sync now".

### The async/sync boundary

This is the module's most important structural decision:

```python
result = asyncio.run(self._fetch_upstream(...))   # ALL network I/O, one call
...
for item in result.products:                      # ALL database I/O, plain sync ORM
    with transaction.atomic():
        self._upsert_course(...)
```

Every network call happens inside **one** `asyncio.run()`. Re-entering
`asyncio.run()` a second time on the same `httpx.AsyncClient` would bind its
internal locks to a since-closed event loop and break. Everything after is
ordinary synchronous Django ORM code with no `await` anywhere.

### Three layers of work avoidance

1. **Conditional fetches** (in the client) — unchanged page → 304, no body.
2. **Content hashing** — `CourseDraft.content_hash()` digests only the
   *semantically meaningful* fields (title, text, price, difficulty, objectives,
   category ids…). Volatile presentation details like view counters and image
   CDN query strings are deliberately excluded so cosmetic churn does not
   trigger work. If the hash is unchanged, the row is **not written** and the
   course is **not re-embedded** — re-embedding is the expensive part.
3. **Modified-since querying** — incremental runs fetch only changed products,
   then perform one cheap `_fields=id` full sweep purely to detect deletions.

The counter proving this works is `SyncRun.courses_unchanged`.

### Per-course transaction isolation

```python
for item in result.products:
    try:
        with transaction.atomic():
            self._upsert_course(...)
    except Exception:
        report.failed += 1
        SyncItemLog.objects.create(..., action="failed", error_message=...)
```

One malformed course cannot roll back the whole run. It is logged, counted, and
the run continues — ending with status `PARTIAL` rather than `FAILED`.

### Curated fields are never overwritten

```python
_SYNCED_COLUMNS = ("title_fa", "slug", "url", "summary", ..., "certificate_name")

def _apply_draft(self, course, draft):
    curated = set(course.curated_fields or [])
    for column in _SYNCED_COLUMNS:
        if column in curated:
            continue          # human-owned; upstream does not win
        ...
```

When a staff member corrects a course's difficulty in the admin UI, that column
name is appended to `Course.curated_fields` and the sync writer skips it
forever. **Without this guarantee there would be no point correcting anything** —
the next nightly sync would silently revert the work. The same protection
applies to skills via `CourseSkill.is_curated`.

The method also returns a **column-level diff** (`{"price_toman": {"old": ...,
"new": ...}}`) stored on `SyncItemLog.changed_fields`, so an admin can see
exactly what the institute changed upstream.

### Deletion detection

```python
def _mark_missing_as_deleted(self, upstream_ids, run):
    if not upstream_ids:
        logger.warning("sync.skip_deletion_empty_upstream")
        return 0     # a fetch fault, not a deleted catalogue — refuse to act
```

Deletion is **soft** (`deleted_at` + `status=DELETED`). A course that vanishes
because of a temporary upstream fault must be recoverable, and historical
recommendations must stay explainable. The empty-set guard is a safety valve
against wiping the catalogue because of one bad fetch.

### Archive handling

The institute has a category «دوره های برگزاره شده» (finished courses).
`_is_archived_changed()` is checked *alongside* the content hash, because
archive status comes from the **category**, not the course body — a course moved
into the archive bucket has an unchanged hash but must stop being recommended.

### Relationship writing

`Course.categories` / `.skills` / `.tags` go through **through-models** with
extra columns (`is_primary`, `confidence`, `is_curated`), so Django refuses a
plain `.set()`. `_sync_relations()` manages the join rows directly:

- **Categories**: first upstream category becomes `is_primary=True`, giving the
  UI a stable label for a card.
- **Skills**: matched by slug via `_slugify()`, which produces an ASCII slug for
  Latin names and a deterministic `fa-<blake2b>` hash for Persian-only names, so
  the column stays ASCII while remaining stable across runs.
- **Schedules**: replaced only when extraction found something this run. An
  empty result usually means "the page text didn't change enough to re-detect
  it", not "there is no more schedule".

---

# Part II — How data is polished

This is the part that carries the most weight, because the upstream site
publishes almost nothing structured.

## II.1 Stage 1 — Character-level normalisation

**File: `backend/engine/nlp/persian.py`** (354 lines)

Every downstream stage depends on this being right. Persian web content from
WordPress is messy in specific, predictable ways:

| Problem | Handling |
|---|---|
| Digits in **three** scripts: `0-9`, `۰-۹` (U+06F0), `٠-٩` (U+0660) | `to_ascii_digits()` folds all three |
| Arabic `ي` / `ك` vs Persian `ی` / `ک` | `_LETTER_TRANSLATION` folds them, or a word fails to match itself |
| ZWNJ (U+200C) is **semantically meaningful** in Persian («می‌روم») | **Preserved** — explicitly excluded from the invisible-character class |
| Other zero-width and bidi controls (200b, 200d, 200e/f, 202a-e, 2066-9, feff) | Stripped |
| Diacritics (U+064B–U+0652, U+0670, tatweel) | Stripped, so vocalised and unvocalised spellings compare equal |
| Thousands separators: `,` or `٫` or `،` | Normalised |

```python
normalize(normalize(x)) == normalize(x)     # idempotent, and tested
```

Every invisible code point in the module is written as a `\u` escape rather than
pasted literally, so a reviewer can see exactly what a pattern matches.

### Persian number parsing

`parse_persian_decimal()` implements the additive-with-multipliers structure of
Persian numerals:

```python
parse_persian_decimal("۲ میلیون و ۵۰۰ هزار")   -> 2500000.0
parse_persian_decimal("چهل و پنج")              -> 45.0
parse_persian_decimal("۱٫۵")                    -> 1.5
```

Two subtleties:
- The tokeniser **matches** `\d+(?:\.\d+)?` rather than splitting, so `1.5`
  survives as one token instead of parsing as `1 + 5 = 6`.
- Any unrecognised word **ends** the expression rather than being skipped. This
  prevents «۳ ساعت در ۵ جلسه» collapsing into `8`.

### Whole-word matching — the `contains_term` fix

```python
contains_term("مالیات بر ارزش افزوده کالا", "کالی")   -> False
contains_term("آموزش کالی لینوکس", "کالی")            -> True
```

Persian script has no case and no ASCII word boundary, so `\b` is unreliable and
a bare `in` test matches across morpheme boundaries. Validation caught «کالی»
(Kali Linux) matching inside Persian accounting text and **tagging tax courses
with a security skill**. `contains_term()` compiles a lookaround pattern over an
explicit word-character class and caches it (bounded at 4096 entries).

### Stop words

`PERSIAN_STOP_WORDS` includes the usual function words **plus** institute-
specific terms: `دوره`, `آموزش`, `کلاس`, `مجتمع`, `فنی`, `تهران`, `شیراز`,
`نمایندگی`. These appear in essentially every course on this site, so they carry
**zero discriminative power for this corpus** and are stopped deliberately.

## II.2 Stage 2 — HTML → clean Persian text

**File: `backend/sync/extractors.py`**, functions `html_to_text()` and
`clean_rendered_field()`

### Boilerplate removal

`_BOILERPLATE_SELECTORS` is a long, deliberately broad list. The interesting
entries are the related/upsell blocks:

```python
".related", ".related-posts", ".related-products", ".upsells",
"[class*='related']", "[class*='upsell']", "[class*='crosssell']", ...
```

Validation found these leaking **other courses' titles** into the text, which
then produced keywords like «حسابداری» and «دوخت» on an English-language course.
The selectors are broad on purpose because Elementor and WooCommerce each render
these blocks differently.

### Text-level backstop

Selector stripping is theme-dependent, so `_truncate_at_trailing_sections()`
cuts everything from the first trailing-furniture marker onward:

```
"موارد مرتبط", "محصولات مرتبط", "دوره های مرتبط", "نقد و بررسی",
"دیدگاه", "نظرات کاربران", "اطلاعیه مجتمع فنی"
```

with a `position > 80` guard so a marker at the very top (a page whose layout
puts furniture above the description) does not delete the whole body.

### Preserving line structure

```python
_BLOCK_TAGS = {"p","div","li","br","tr","h1".."h6","section","td"}
```

Block boundaries become newlines. This matters enormously: the Persian bullet
lists that encode objectives and prerequisites are only recoverable
line-by-line. Naive tag stripping merges them into one unparseable paragraph.

### Entity decoding

`clean_rendered_field()` runs `html.unescape()` **twice**, because WordPress
double-encodes some fields (`&amp;#8211;`). The live catalogue yields titles
like `ورکشاپ مانتو دوزی &#8211; ورکشاپ` — undecoded, every UI surface would show
the raw escape.

### Bullet splitting

```python
re.split(r"[\n•·▪◾▶►✓✔✅❖◆‣⁃−–—]\s*|(?:^|\s)-\s+", text)
```

Persian course pages mark bullets with a wide variety of glyphs. Each is treated
as a line boundary so a single `<p>` holding several bullet-separated objectives
splits correctly.

## II.3 Stage 3 — Field extraction

Every extractor returns a **confidence** alongside its value and returns `None`
rather than guessing. A `NULL` in the database is a truthful "unknown" the
recommender handles explicitly; a fabricated number would silently corrupt
budget and schedule filtering.

```python
@dataclass(frozen=True, slots=True)
class Extracted(Generic[T]):
    value: T | None
    confidence: float = 0.0
    evidence: str | None = None   # verbatim snippet, shown in the curation UI
```

### Price — `extract_price()`

Strategy, most to least reliable:

1. **`<ins>`/`<del>` pair** inside `p.price` / `.summary .price` → an explicit
   sale. Confidence **0.95**.
2. **All `.woocommerce-Price-amount` values**: max = regular price, min = sale
   price (how WooCommerce orders a range). Confidence **0.85** for ≤2 values,
   **0.6** otherwise.
3. **Currency-word regex** over plain text, for themes bypassing standard
   markup. Confidence **0.55**.
4. An explicit «رایگان / مجانی / بدون هزینه» → free, confidence 0.75.

Two guards:

```python
def _to_toman(amount, unit_text):
    if any(rial in unit_text for rial in ("ريال", "ریال")):
        return amount // 10          # 1 Toman = 10 Rial
    return amount

_MIN_PLAUSIBLE_PRICE = 10_000        # below -> instalment count or stray number
_MAX_PLAUSIBLE_PRICE = 5_000_000_000 # above -> formatting artefact
```

Getting the Rial/Toman unit wrong would **inflate every price tenfold** and
break budget filtering entirely.

### Duration — `extract_duration()`

Resolves three phrasings, in order of directness:

1. **Total hours stated**: «مدت دوره: ۴۰ ساعت» → 40 hours, confidence 0.75.
2. **Sessions × hours-per-session**: «۱۰ جلسه ۳ ساعته» → 30 hours,
   confidence 0.85. The disambiguation test is `hours <= 12` — no course has a
   12-hour session, so a figure that small must be per-session.
3. **Calendar span only**: «۸ هفته» → weeks recorded, `total_hours` stays
   **`None`**. Weekly intensity is unknowable, so hours are *not* inferred.

Persian is head-final, so the number may precede or follow its unit; both orders
are matched. Sanity bounds: 1–2000 hours, ≤400 sessions. Months convert at
4.345 weeks/month.

### Prerequisites — `extract_prerequisites()`

The result is deliberately **tri-state**:

```python
has_prerequisites: bool | None
#  True  = required
#  False = the page explicitly says none are needed
#  None  = the page is silent
```

`_NO_PREREQ_RE` matches phrases like «بدون پیش‌نیاز», «پیش‌نیاز خاصی ندارد»,
«از صفر شروع», «برای همه سطوح». Detecting these lets the platform assert
`has_prerequisites=False`, which is a genuine selling point for beginners and
materially changes both the score and the explanation. A silent page warrants
no claim either way.

### Learning objectives — `extract_learning_objectives()`

Two paths: headed sections first (they are authored as lists), then sentences
carrying outcome verb markers («...را یاد می‌گیرید», «خواهید آموخت»,
«آشنایی با...»).

Both paths are filtered through `_is_plausible_objective()`, which rejects:

```python
r"[?؟]\s*$"                       # rhetorical question: «در این ورکشاپ چه می‌آموزید؟»
r"^\s*(?:📍|📞|🌐|☎|✉|📱|🎓|💰|🔗)"  # contact / logistics line
r"(?:www\.|https?://|@[\w.]+)"    # URL or handle
r"\d{7,}"                         # phone number
r"(?:ثبت\s*نام|تماس|آدرس|هزینه|شهریه|تخفیف|ظرفیت\s*محدود)"
r"(?:همین\s*(?:حالا|امروز)|فرصت\s*را|از\s*دست\s*نده)"   # call to action
r"!\s*$"                          # exclamatory slogan: «خلاقیتت را زنده کن!»
```

plus a length gate (8–200 chars, 2–30 words). Live pages mix rhetorical
headings, marketing slogans and contact blocks into the same bullet lists, and
without this filter they reach the user as "what you'll learn".

`_find_next_heading()` stops a section at the *next heading of any known type*,
so an objectives list terminates cleanly at a following «پیش‌نیازها» instead of
swallowing it.

### Difficulty — `extract_difficulty()` — the hardest one

The goal is the **entry level a course requires**, not the depth it reaches.
Getting it backwards is costly: an entry-level course mislabelled `ADVANCED` is
filtered away from exactly the beginners it was written for.

Precedence, highest first:

1. **A stated range** («پایه و پیشرفته», «از صفر تا صد») → `BEGINNER`,
   confidence 0.8. This construction describes what the *curriculum covers*, not
   an entry requirement. Read literally, the word «پیشرفته» in these sentences
   would exclude the very beginners the course is designed for.
2. **Explicit level word in the title** → confidence 0.9. Institutes name
   courses «پایتون پیشرفته» deliberately.
3. **Explicit declaration in the body** («سطح: متوسط») → confidence 0.7. A bare
   adjective in prose is **ignored** — it almost always modifies a technique
   («تکنیک‌های پیشرفته»), not the student.
4. **The prerequisite signal** → `False` gives `BEGINNER` (0.5); `True` gives
   `INTERMEDIATE` (0.45).
5. Otherwise `BEGINNER` at **confidence 0.0** — a fallback, not a finding. The
   admin dashboard surfaces exactly these rows for curation, and
   `score_level_fit()` refuses to use a zero-confidence difficulty as evidence.

**Deliberately excluded from the ADVANCED pattern: bare `تخصصی` and `حرفه‌ای`.**
Validation showed these are marketing adjectives describing course *quality*.
«آموزش تخصصی دوخت مانتو» is an absolute-beginner sewing workshop. They only
count when explicitly qualified as a level («سطح حرفه‌ای»).

### Delivery mode — `extract_delivery_mode()` — the nastiest false friend

The word «آنلاین» on this site appears almost exclusively in **commerce and
topic contexts**:

- «ثبت‌نام آنلاین» — online *enrolment*
- «بازاریابی آنلاین» — online marketing as a *subject*

…on workshops whose pages also state a physical venue. Naive matching labelled
in-person workshops as online — **the single most damaging metadata error
available here**, because delivery mode is a hard user preference.

The fix is to excise those contexts *before* any matching runs:

```python
_ONLINE_FALSE_FRIENDS = re.compile(
    r"(?:ثبت\s*نام|پرداخت|خرید|رزرو|فروش|پشتیبانی|مشاوره|بازاریابی|تبلیغات"
    r"|کسب\s*و\s*کار|فروشگاه|بانکداری|دیجیتال\s*مارکتینگ|شبکه\s*های\s*اجتماعی)"
    r"\s*(?:ی\s*)?آنلاین", re.I)

haystack = _ONLINE_FALSE_FRIENDS.sub(" ", haystack)
```

Then the mode word must sit in a **teaching context** («برگزاری آنلاین»,
«کلاس‌های مجازی», «وبینار», «ادوبی کانکت»). In-person evidence is a stated venue
(«محل برگزاری», «آدرس آموزشگاه») — the strongest signal there is, and how this
institute actually announces it.

Silence → `UNKNOWN`, never a guess. The rule engine treats `UNKNOWN` as
compatible with any preference, so an unlabelled course is never wrongly
excluded — whereas a *wrong* label would be.

### The remaining extractors

| Function | Returns | Guard |
|---|---|---|
| `extract_course_format()` | `COURSE` / `WORKSHOP` / `SEMINAR` / `BOOTCAMP` | Matched on title **and category names** |
| `extract_age_range()` | `(min, max)` | Bounds 3–90; outside that the number is a duration or a year |
| `extract_certificate()` | `(bool \| None, name \| None)` | Requires a certificate word **and** a corroborating phrase within 90 chars |
| `extract_instructor()` | name | **Only** the explicit «مدرس: ...» form. Identifying Persian person names from free prose produces far too many false positives |
| `extract_target_audience()` | list | Headed sections only |

## II.4 Stage 4 — Enrichment

**File: `backend/engine/nlp/pipeline.py`** (468 lines)

`build_draft(payload, page_html, base_url)` is the single function that turns one
raw upstream product into a fully populated `CourseDraft`. Order matters:

```
1. title/slug/url            <- from payload
2. body text                 <- API content preferred; falls back to page HTML
                                when the API body is < 200 chars
3. price                     <- page HTML only (no REST endpoint has it)
4. prerequisites             <- must run BEFORE difficulty
5. difficulty                <- consumes has_prerequisites
6. duration
7. delivery mode, objectives, audience, ages, certificate, instructor
8. keywords                  <- needs title + text
9. skills                    <- needs keywords
10. schedule
```

### Keyword extraction — `extract_keywords()`

IDF needs a corpus. Rather than maintain one, the scoring uses a curated stop
list plus the **domain vocabulary** — terms that appear in the interest taxonomy
are known to be discriminative for this catalogue:

```python
score = 1.0 + math.log1p(count)     # log-damped, so a repeated marketing
                                    # phrase cannot dominate
if token in _DOMAIN_VOCABULARY: score *= 3.0
if token in title_tokens:       score *= 2.5
```

Multi-word phrases («هوش مصنوعی») are lost by unigram tokenisation, so they are
matched against the raw text directly and awarded a flat `+6.0`.

### Skill extraction — `extract_skills()`

Restricted to the curated vocabulary. A generic noun-phrase extractor would
produce plausible-looking noise («مهارت ارتباطی مؤثر») that pollutes similarity
scoring and the admin's skill list. Matching is **whole-word via
`contains_term`**, longest phrase first, so «یادگیری ماشین» claims the match
before «یادگیری» does.

### Schedule extraction — `extract_schedule()`

Maps Persian weekday names to ISO numbers, parses a time range, derives
`weekly_hours = span × weekday_count`, and parses a Jalali date.

```python
_JALALI_DATE_RE = re.compile(
    r"\b(0?[1-9]|[12][0-9]|3[01])\s*(فروردین|...|اسفند)(?:\s*(1[34][0-9]{2}))?\b")
```

The day must be 1–31 and the year, when present, a plausible Jalali year.
Validation caught a looser form matching «0 دی» out of page furniture and
producing a bogus start date.

Jalali→Gregorian conversion is **skipped rather than approximated** when the
year is absent: a start date wrong by a year is worse than no start date. The
original Jalali string is retained verbatim either way.

Returns **at most one** entry — the institute publishes one upcoming cohort per
product page, and each cohort is a separate product upstream.

### The content hash

```python
def content_hash(self) -> str:
    material = "␟".join([title, summary, description_text, price, sale_price,
                         difficulty, delivery_mode, duration_hours,
                         sorted(objectives), sorted(prerequisites),
                         sorted(category_ids), sorted(tag_ids)])
    return hashlib.sha256(material.encode("utf-8")).hexdigest()
```

This is the gate that makes nightly syncs cheap.

## II.5 Stage 5 — Embedding and indexing

### Embeddings — `backend/engine/nlp/embeddings.py`

Model: **`paraphrase-multilingual-MiniLM-L12-v2`** — Apache-2.0, ~120 MB, 384
dimensions, strong Persian support, fast enough on CPU that a full 266-course
re-index takes under a minute. **No API key, no external service.**

`CourseEmbeddingInput.to_text()` composes what gets embedded:

```python
parts = [self.title, self.title]     # <- title repeated DELIBERATELY
        + categories + skills + keywords + summary + objectives + description
text = normalize("\n".join(parts))[:2000]
```

**Why the title is repeated:** sentence-transformer models mean-pool over
tokens, so in a long document the title's contribution is diluted. Every page on
this site carries the same certificate and contact blurb; without the repetition
that shared boilerplate pulls unrelated courses together in vector space.

Other design points:

- **Lazy, thread-safe loading** with double-checked locking. The fast path avoids
  the lock entirely once loaded; concurrent first calls cannot load the model
  twice and double peak memory.
- **Dimension trust**: `model.get_sentence_embedding_dimension()` overrides the
  configured value, so swapping models cannot silently desynchronise the index.
- **Model-conditional prefixes**: E5 models require asymmetric
  `query:` / `passage:` prefixes; applying them to other models would corrupt the
  embedding, so `_prepare()` checks the model name.
- **`HF_OFFLINE`** sets `HF_HUB_OFFLINE=1` so air-gapped deployments refuse
  network access rather than hanging on a blocked download.
- **`HashingBackend`** is a dependency-free fallback (hashed bag-of-tokens). It is
  selected **only when explicitly requested** — a silent downgrade would make
  recommendation quality collapse with no visible cause.
- Vectors are L2-normalised, so a dot product **is** cosine similarity.

### Vector store — `backend/engine/nlp/vector_store.py`

Two backends behind one `Protocol`:

| | ChromaDB (default) | FAISS |
|---|---|---|
| Persistence | `PersistentClient` directory | `.faiss` file + `.json` sidecar |
| Metric | `hnsw:space = cosine`, reports **distance** (`1 - similarity`) | `IndexFlatIP`, inner product = cosine for unit vectors |
| Update | native upsert | **rebuild** (`IndexFlatIP` has no in-place update or delete) |
| Windows | needs a C++ compiler via `chroma-hnswlib` | ships a working wheel |

At 266 courses, exact search is instantaneous, so **neither backend uses
approximate indexing** — recall is 100% by construction and there is nothing to
tune.

The FAISS rebuild is worth reading (`_rebuild()`): positions must be read
against the *current* id ordering before it is replaced, and retained vectors
are recovered with `reconstruct()`. Its lock is an `RLock` by necessity — the
public mutators hold it across a read-modify-write and then call
`_ensure_index()`, which locks again; a plain `Lock` deadlocks.

A note on Chroma: it attaches a `DefaultEmbeddingFunction` (ONNX MiniLM) to
every collection, which *would* download a model on first use. It is never
invoked here because `upsert` and `search` always pass explicit vectors — Chroma
only calls its own embedding function when given raw `documents`.

### Index maintenance — `backend/sync/indexing.py`

```python
model_changed = course.embedding_model != backend.model_name
if force or model_changed or course.embedding_hash != digest:
    pending.append(...)
```

Re-embedding is the most expensive step in the whole sync, so it is skipped
aggressively — only courses whose *embedded text* actually changed are
re-encoded. `_stale_course_ids()` then deletes vectors for deleted, hidden or
non-active courses, so a hidden course cannot surface through semantic
retrieval.

The metadata stored alongside each vector (`_metadata_for`) is kept to filterable
scalars: `course_id`, `slug`, `status`, `difficulty`, `delivery_mode`,
`price_toman` (`-1` for unknown), `admin_hidden`, `categories`.
`_flatten_metadata()` joins lists with `|` because both backends require scalars.

---

# Part III — How the recommender decides

## III.1 Step 0 — The questionnaire is data, not code

**Files: `backend/questionnaire/models.py`, `backend/questionnaire/seed_data.py`,
`backend/questionnaire/views.py`**

The eight wizard steps live in the `questions` and `question_options` tables:

| # | key | type | asks |
|---|---|---|---|
| 1 | `goal` | single | «هدف شما چیست؟» — find_job, change_career, upskill, immigration, increase_income, start_business, personal_interest |
| 2 | `current_level` | single | «سطح فعلی شما؟» — none, beginner, intermediate, advanced |
| 3 | `interests` | multi | 12 interest areas |
| 4 | `budget` | single | under_5m, from_5m_to_10m, from_10m_to_20m, unlimited |
| 5 | `weekly_time` | single | under_3h, from_3h_to_5h, from_5h_to_10h, over_10h |
| 6 | `delivery_preference` | single | in_person, online, no_preference |
| 7 | `certificate_importance` | single | essential, nice_to_have, not_important |
| 8 | `about_you` | free text | «چیز دیگری هست که باید بدانیم؟» — optional; read by `engine/nlp/freetext.py` (III.3a) |

Every step can be skipped. `/wizard?mode=text` shows step 8 alone, for visitors
who would rather describe what they want than tick boxes.

Because they are rows, **staff can reword a question without a deploy**.
`GET /api/v1/questionnaire` serves them; the frontend renders whatever it is
given, driven by each question's `type`, `min_selections` and `max_selections`.

Two extra mechanisms live on these rows:

- **`visible_when`** — a JSON predicate for branching
  (`{"question_key": "goal", "operator": "not_in", "values": [...]}`). An empty
  object means always visible. The wizard evaluates it client-side, so the
  backend can introduce a conditional step with no frontend change.
- **`QuestionOption.signals`** — a JSON nudge payload
  (`{"interests": ["programming"], "prefer_certificate": true}`) that connects an
  answer to the engine without a migration.

**Answers are append-only.** Re-answering a question inserts a new row with an
incremented `revision` rather than mutating history, which keeps the drop-off
and answer-change analytics honest. A unique constraint on
`(session, question_key, revision)` enforces it.

## III.2 Step 1 — Session and answers

**File: `backend/common/session.py`**

Anonymous visitors are identified **solely** by the `X-Session-Id` header — no
account, no cookie. `resolve_session(request)`:

1. Reads `X-Session-Id`, looks up `UserSession` by UUID.
2. If absent or unknown, creates a fresh session (recording IP via a
   single-hop `X-Forwarded-For` read, user agent and referrer).
3. If a visitor signs in mid-wizard, the anonymous session is **claimed** by the
   user so their answers and results survive registration.

The `UserSession` primary key *is* the opaque token handed to the browser, which
is why it is a `UUIDPKModel` — a sequential integer would leak row counts and be
trivially guessable.

## III.3 Step 2 — Answers become a profile

**File: `backend/engine/recommender/profile.py`**

```python
@dataclass(frozen=True, slots=True)
class UserProfile:
    goal: GoalType | None = None
    current_level: DifficultyLevel | None = None
    interests: tuple[InterestArea, ...] = ()
    budget: BudgetBand | None = None
    weekly_time: WeeklyTimeBand | None = None
    delivery_preference: DeliveryPreference | None = None
    certificate_importance: CertificateImportance | None = None
    free_text: str | None = None
    # read from the free text only
    known_skills: tuple[str, ...] = ()      # skill ids from curriculum.py
    unknown_skills: tuple[str, ...] = ()
    wanted_skills: tuple[str, ...] = ()
    languages: tuple[str, ...] = ()
    language_level: str | None = None       # CEFR, e.g. "b1"
    budget_exact_toman: int | None = None
    budget_is_total: bool = False
    weekly_hours_exact: float | None = None
    for_minor: bool = False
    inferred_interests: tuple[InterestArea, ...] = ()
    interpretation: tuple[dict, ...] = ()   # what was read, and from which words
```

This immutable dataclass — separate from both the ORM and the API schemas — is
**what makes the engine a pure function of `(UserProfile, list[Course])`**. It is
why the engine is unit-testable without a database and why a stored
`profile_snapshot` can reconstruct a six-month-old run exactly.

`RecommendationService.load_profile()` rebuilds it from the database: answers are
read `ORDER BY question_key, -revision` and the **first row per key wins**, i.e.
the newest revision.

`build_profile()` then coerces raw strings into enums via `_coerce()`, which
**drops unrecognised values rather than raising**. The questionnaire is
data-driven and staff may add options faster than the enums are extended;
anything unmapped simply contributes no rule signal while still reaching the
semantic layer through free text.

Derived properties:

```python
budget_ceiling_toman   # exact figure from the text wins; else band ceiling
weekly_hours           # exact figure from the text wins; else band midpoint
is_career_oriented     # goal in {find_job, change_career, upskill, increase_income,
                       #          start_business} OR outcomes intersect
                       #          {employment, freelancing, start_business}
completeness           # fraction of the 7 core questions answered, 0..1
```

`completeness` is surfaced to the UI so a partially completed wizard can explain
why its confidence scores are lower.

## III.3a Free text — `backend/engine/nlp/freetext.py`

`extract_signals(text)` turns a visitor's own words into a `TextSignals`
object: goal, level, interests wanted and **not** wanted, skills already known,
skills not known, skills wanted, languages and CEFR level, weekly hours, budget
(and whether it is per course or for everything), delivery, certificate, and
whether the learner is a child.

**Plain rules, no model.** It reuses the existing Persian normaliser,
`contains_term()`, the interest vocabulary from `taxonomy.py` and the skill
names from `curriculum.py`. It runs in a fraction of a millisecond and needs no
network.

The hard part of Persian is that the deciding verb comes **last**: «پایتون بلدم»
and «پایتون بلد نیستم» differ only in the ending. So the text is split into
clauses, and each subject is judged by the nearest cue *after* it, falling back
to one before it (English word order). Numbers accept Persian and ASCII digits
and number words; «۵ تا ۸ ساعت در هفته» is a range, «روزی یک ساعت» is converted
to a weekly figure.

**Who wins when text and answers disagree.** In `build_profile()` a ticked answer
beats a conflicting figure in the text, *unless* the text says it corrects the
answer («بودجه‌ام را اشتباه زدم، در واقع ۱۰ میلیون است»), and a figure that falls
inside the ticked band refines it. Text can add interests the visitor didn't
tick; a dislike in the text never removes an interest they ticked.

**Every reading carries its evidence.** `TextSignals.readings` is a list of
`(field, value, evidence)` where `evidence` is the visitor's own words. It
becomes `UserProfile.interpretation`, and the results page shows it in a panel
«از نوشته شما این‌ها را برداشت کردیم». A misreading is therefore visible and
fixable instead of silently shaping results.

**Privacy.** `clean_free_text()` caps the text at 1000 characters, strips
markup and control characters, and removes e-mail addresses and long digit runs
(phone and card numbers) **before** anything is stored or embedded.

**Too little input.** If a visitor answers nothing that names a subject, goal or
level and writes something like «سلام», `has_enough_input()` fails and the API
returns **422** with a Persian message instead of returning random courses.

## III.4 Step 3 — The engine pipeline

**File: `backend/engine/recommender/engine.py`**, `ENGINE_VERSION = "1.2.0"`

```
1. Candidate retrieval   semantic k-NN over course vectors
2. Hard filtering        archived / hidden / deleted / over-budget removed
3. Scoring               4 signals blended with configurable weights
4. Cohort de-duplication one representative per course family
5. Confidence gating     below MIN_CONFIDENCE_THRESHOLD -> withheld
6. Minimum-results fill  labelled low-confidence, never silently blended
7. Explanation           reason codes -> Persian prose
```

### 3.1 — Candidate retrieval

```python
def _build_query_text(self, profile):
    parts = [interest_query_text(profile.interests, [profile.goal])]
    if profile.free_text:
        parts.append(profile.free_text)
    text = normalize(" ".join(parts))
    return text if len(tokenize(text)) >= 2 else ""   # boilerplate-only -> no signal
```

`interest_query_text()` (in `taxonomy.py`) builds a **natural-language Persian
query** rather than a bag of enum names, because the embedding model is
multilingual and sentence-level and performs far better on prose:

```
"آموزش " + "، ".join(top 6 keywords per interest + top 3 per goal-implied interest)
```

The result is embedded with `is_query=True` and searched against the index for
`RECOMMENDATION_CANDIDATE_POOL` (default 60) neighbours.

**Crucially, this whole step is wrapped in a broad `except`:**

```python
except Exception as exc:
    logger.warning("engine.semantic_unavailable", ...)
    return {}
```

Semantic retrieval is an *enhancement*. If the model fails to load or the index
is empty, rules alone still produce a sane result — the wizard stays useful
before the first embedding run completes, and a model fault degrades rather
than 500s.

### 3.2 — Hard filters

**File: `backend/engine/recommender/rules.py`**, `passes_hard_filters()`

Only four things can *eliminate* a course:

```python
status != ACTIVE        -> rejected_by = "status:archived" etc.
admin_hidden            -> "admin_hidden"
deleted_at is not None  -> "deleted"
known price > budget    -> "over_budget"    (only when enforce_budget=True)
```

Two deliberate non-filters:

- **An unpriced course is never filtered out.** Only a *known* price can breach
  a budget.
- **Delivery preference is NOT a hard filter.** 33% of courses publish no
  delivery mode; excluding them on absent data would discard a third of the
  catalogue. It is scored instead.

### 3.3 — The four signals

```python
blended = 0.35 * semantic      # local sentence embeddings, cosine 0..1
        + 0.25 * content       # literal keyword overlap
        + 0.30 * rule          # level, budget, interests, goal, prereq, delivery, time
        + 0.10 * popularity    # click-through + feedback, normalised
```

The weights must sum to 1.0 or **the app refuses to start**
(`config/settings.py::validate_runtime()`, called from `wsgi.py`/`asgi.py`).

**Why content overlap exists alongside embeddings:** exact technology names —
`CCNA`, `MS Project`, `C#` — are precisely what a semantic model blurs, and
precisely what a user searching for them cares about most.

```python
hits = sum(1 for term in vocabulary if normalize(term) in haystack)
return min(1.0, hits / 4.0)     # saturating: 4+ distinct hits is already strong
```

The haystack is title + summary + keywords + objectives + skill names.

**Popularity** is a pre-computed prior on the row
(`Course.popularity_score`), refreshed by
`RecommendationService.refresh_popularity_scores()`:

```python
ctr          = clicks / max(1, recommend_count)
net_feedback = positive_feedback_count - negative_feedback_count
raw          = 3.0 * ctr + 1.0 * (net_feedback / impressions)
                        + 0.2 * min(1.0, impressions / 100)
score        = clamp(raw / max_raw_across_catalogue, 0, 1)
```

Click-through is weighted **above** raw impressions on purpose: impressions are
a *consequence* of ranking, so letting them drive ranking directly would create
a feedback loop entrenching whatever was shown first.

### 3.4 — Rule scoring in detail

**The governing principle: unknown is not the same as bad.**

```python
NEUTRAL = 0.5
```

Seven scorers, each returning `(score, Reason | None)`:

| Scorer | Weight | Behaviour |
|---|---:|---|
| `score_interest_match` | 0.30 | Keyword hits + subject-category hit. **No match gives 0.2** (a real topical miss, not missing data). `strength = min(1.0, 0.55 + 0.15 * hit_count)` |
| `score_level_fit` | 0.20 | gap 0 gives **1.0**; gap +1 gives **0.8** (a stretch is desirable — users who only see their exact level never advance); gap -1 gives 0.45; gap >=2 gives **0.15** plus a negative caveat |
| `score_budget_fit` | 0.20 | ratio <= 0.6 gives **1.0** (comfortable); <= 1.0 gives 0.75; > 1.0 gives **0.0** plus a caveat |
| `score_outcome_fit` | 0.12 | Certificate rewarded **only** for employment/immigration/further_study outcomes, where it is genuinely decisive |
| `score_prerequisite_fit` | 0.08 | `False` + novice gives **1.0**; `True` + novice gives 0.25; `None` gives neutral |
| `score_delivery_fit` | 0.06 | Match or HYBRID gives 1.0; stated mismatch gives 0.2 (soft, with a caveat); `UNKNOWN` gives neutral |
| `score_time_fit` | 0.04 | **Almost always neutral by design** — duration coverage is 7% |

Two structural details that matter more than the numbers:

**a. Zero-confidence difficulty is not evidence.**

```python
if course.difficulty_confidence <= 0.0:
    return NEUTRAL, None
```

A difficulty the extractor merely *defaulted* to must not affect the score.

**b. Weights are renormalised over contributing dimensions only.**

```python
for name, scorer in scorers:
    value, reason = scorer(course, profile)
    if reason is None and value == NEUTRAL:
        continue                       # carries no information -> excluded
    weighted_total += value * RULE_WEIGHTS[name]
    weight_used    += RULE_WEIGHTS[name]

score = weighted_total / weight_used if weight_used > 0 else NEUTRAL
```

A profile that answered three questions is scored **on those three**, rather
than being dragged toward 0.5 by four neutrals. This is the mechanism that
makes "unknown is not bad" actually work end to end.

**c. Sale price is informational.** `REASON_ON_SALE` is emitted with
`weight=0.0` — it is a genuine, checkable incentive worth surfacing to the user,
but it does not alter the fit score.

### 3.5 — Reason codes

Every scorer emits machine-readable justifications, never text:

```python
@dataclass(slots=True)
class Reason:
    code: str                    # "budget_fit"
    polarity: str                # "positive" | "negative"
    weight: float                # contribution, for auditing
    detail: dict[str, Any]       # {"price": 5850000, "ceiling": 10000000}
```

No user-facing Persian lives in the engine. The frontend and
`engine/llm/provider.py` each hold a dictionary keyed by `code`. This keeps
stored data language-neutral and makes reason codes the audit trail.

Two reasons come from the engine rather than the rules:

```python
if semantic_value >= 0.55:  reasons.append(Reason(REASON_SEMANTIC, ...))
if popularity_value >= 0.7: reasons.append(Reason(REASON_POPULAR, ...))
```

A weak cosine score is deliberately **not** something to tell a user about.

### 3.6 — Cohort de-duplication

**File: `backend/engine/recommender/dedupe.py`**

The institute publishes every intake as its own product:

```
حسابداری جامع ویژه بازار کار – گروه 64
حسابداری جامع ویژه بازار کار – گروه 72
فتوشاپ – گروه 64
```

Left alone, one course family could take four of five result slots — which reads
as a broken product and wastes the limited attention a result page gets.

But some numeric suffixes are genuinely **different courses**:

```
زبان انگلیسی A1.1  vs  زبان انگلیسی B2.1        <- CEFR sequence
پکیج طراحی کاراکتر 1 (مقدماتی)  vs  ... 2       <- real progression
```

So `course_family_key()` strips **only explicitly labelled** cohort markers —
the word `گروه` / `ترم` / `نوبت` / `سری` / `batch` must precede the number. A
bare trailing number is preserved, because it usually carries level meaning.

Four accumulated fixes, each from a real failure:

1. **Repeated stripping (three passes)** — «فتوشاپ – گروه 64 (ترم 2)» carries two markers.
2. **Brackets excluded from `_TRAILING_JUNK_RE`** — they used to be included,
   which truncated a *balanced* parenthetical: «برنامه نویسی با
   پایتون(جامع)» became «...(جامع», so two intakes produced different keys.
3. **`_canonicalise_spacing()`** — these two were recommended side by side
   because of bracket spacing alone:
   ```
   ماشین لرنینگ ( هوش مصنوعی ) Machine Learning – گروه 25
   ماشین لرنینگ(هوش مصنوعی) Machine Learning – گروه 23
   ```
4. **`_strip_redundant_trailing_word()`** — drops a trailing "– WORD" *only when
   WORD already appears earlier in the title*, making it provably redundant.
   Stripping any trailing word would merge «طراحی معماری – پیشرفته» with
   «طراحی معماری», which are not the same offering.

`group_by_family()` returns `FamilyGroup(key, representative, alternates)` where
the representative is the **highest-scoring** intake. The alternates become the
"other cohorts" affordance on the results card.

### 3.7 — Confidence gating and the minimum-results floor

```python
for group in groups:
    if len(selected) >= limit: break
    if group.representative.score < MIN_CONFIDENCE_THRESHOLD:   # default 0.30
        continue                        # withheld, NOT padded
    selected.append(group.representative)
```

A weak match is dropped rather than padded to five. An honest empty result page
is a possible outcome.

But an empty page also reads as broken, so there is a floor
(`RECOMMENDATION_MIN_RESULTS`, default 3):

```python
if len(selected) < min_results:
    for group in groups:
        ...
        representative.reasons.append(Reason(REASON_LOW_CONFIDENCE, "negative", 0.0))
        selected.append(representative)
```

The filler courses have already passed the hard filters, and each is **explicitly
labelled** with a negative reason code that renders as:

> «تطابق این دوره با پاسخ‌های شما به‌اندازه موارد بالاتر قوی نیست، اما
> نزدیک‌ترین گزینه بعدی است.»

Nothing is silently blended in at a bar it did not clear.

### 3.8 — The single relaxed retry

```python
scored, filtered_out = self._score_all(..., enforce_budget=True)
if not scored:
    scored, filtered_out = self._score_all(..., enforce_budget=False)
    used_fallback = bool(scored)
```

An over-constrained profile — usually a tight budget — would otherwise produce
nothing. Budget enforcement is relaxed **once**, the run is flagged
`used_fallback=True`, the user is told, and analytics record that the profile
was over-constrained. Only budget is relaxed; status and visibility filters are
never bypassed.

## III.5 A worked numeric example

Profile: `current_level=beginner`, `interests=(programming,)`,
`budget=from_5m_to_10m` (ceiling 10,000,000), `weekly_time=None`,
`delivery_preference=no_preference`, `outcomes=(employment,)`.

Course: «برنامه نویسی با پایتون (جامع)», difficulty `beginner`
(confidence 0.9), price 5,850,000, `has_prerequisites=False`,
`delivery_mode=UNKNOWN`, `duration_hours=None`, `provides_certificate=True`,
`popularity_score=0.42`, semantic similarity 0.71.

**Rule scoring:**

| dimension | value | weight | contributes? |
|---|---:|---:|---|
| interest | 0.55 + 0.15x3 hits = **1.00** | 0.30 | yes |
| level | gap 0 gives **1.00** | 0.20 | yes |
| budget | 5.85M / 10M = 0.585 <= 0.6 gives **1.00** | 0.20 | yes |
| outcome | employment + certificate gives **1.00** | 0.12 | yes |
| prerequisite | `False` + novice gives **1.00** | 0.08 | yes |
| delivery | `no_preference` gives NEUTRAL, no reason | 0.06 | **no** |
| time | `weekly_time=None` gives NEUTRAL, no reason | 0.04 | **no** |

```
weight_used = 0.30+0.20+0.20+0.12+0.08 = 0.90
rule_score  = (1.00x0.30 + 1.00x0.20 + 1.00x0.20 + 1.00x0.12 + 1.00x0.08) / 0.90
            = 0.90 / 0.90 = 1.00
```

Note how the two uninformative dimensions were excluded from the denominator
rather than dragging the score to 0.90.

**Content score:** the vocabulary for `programming` includes «برنامه نویسی» and
«پایتون» — 2 hits, so `min(1.0, 2/4) = 0.50`.

**Blend:**

```
0.35 x 0.71  = 0.2485   semantic
0.25 x 0.50  = 0.1250   content
0.30 x 1.00  = 0.3000   rule
0.10 x 0.42  = 0.0420   popularity
             ----------
score        = 0.7155   ->  match_percent = 72%
```

Reasons emitted: `interest_match`, `level_match`, `budget_comfortable`,
`certificate_offered`, `no_prerequisites`, `semantic_similarity` (0.71 >= 0.55).
`popular_choice` is **not** emitted (0.42 < 0.7).

## III.6 Step 4 — Roadmaps

**Files: `backend/engine/recommender/curriculum.py`,
`backend/engine/recommender/learning_path.py`,
`backend/recommendations/services.py::plan_paths()`**

A roadmap is **not** "the top five recommendations in order" — ordering by
score would routinely put an advanced course before its own prerequisite. It is
planned separately, over a curated skill graph, and it is fully deterministic:
same catalogue and same answers, same roadmap.

### The skill graph — `curriculum.py`

Hand-written, reviewed data rather than something inferred:

- **91 skills** (`SKILLS`). Each has an id, a Persian name, a level, the
  prerequisite skills it needs (`requires`, where an inner tuple means "any one
  of these"), and the title terms that identify a course teaching it.
- **27 tracks** (`TRACKS`), each tied to an interest: a list of target skills, a
  few electives, substitutes, and hint words. "Programming" has a web track, a
  Python track and so on; the free text («می‌خوام بک‌اند کار کنم») picks between
  them.
- **Course → skill mapping** from the course *title* (`skills_taught()`), plus
  the institute's own published prerequisites (`published_requirements()`) read
  from the course page. Where the institute says a course needs something, that
  edge is used even if the graph didn't have it.
- `validate_curriculum()` checks for cycles, unknown references and unreachable
  skills; a test runs it.

### The planner — `learning_path.py`

It works the way an educational adviser does, in this order:

1. **Destination.** The track's targets, with any skill the visitor named in
   their text first.
2. **Starting point.** Skills the visitor says they know (and everything below
   them) are skipped. Skills only *assumed* from their stated level are skipped
   too, but listed with the label «طبق سطح شما» (versus «بلدید» for what they
   said) so the assumption is visible.
3. **Prerequisites.** `_chain()` walks `requires` and published prerequisites
   depth-first, foundations first. This is a real topological order, not a
   sort by difficulty.
4. **Courses.** One active course per skill (`_pick_course()`): within budget
   first, then a real course over a one-day workshop, then matching level
   (introductory vs «پیشرفته»), then the engine's own score for this visitor,
   then the cheaper one. Other courses for the same skill become *alternatives*.
   A skill with no course becomes a **gap** with the reason
   («در صفحه دوره X به‌عنوان پیش‌نیاز آمده، ولی فعلاً دوره فعالی برای آن نیست»).
   **No course, duration or outcome is ever invented.**
5. **Pace.** `_cap()` limits the number of steps by weekly hours (under 3 h →
   3 steps, under 5 h → 4, under 10 h → 5, otherwise 6). What doesn't fit is
   listed under «برای ادامه بعد از این مسیر». Advanced targets for a complete beginner are moved to
   "later" too.
6. **Phases.** Steps are grouped into phases («پی‌ریزی», «مهارت اصلی»,
   «تخصصی‌تر شدن», «مکمل مسیر»), each with an objective, the outcomes the
   course pages publish, and pacing advice (in order, or two at once if they
   are independent and there's time), and every step gets a rationale built from
   facts: which step needs it, what the course page says you'll learn.

Foreign languages are planned differently (`_LanguagePlan`): a CEFR ladder
(A1 → A2 → B1 …) per language, starting from the level the visitor stated or a
placement test, with any missing rung reported as a gap.

### Honest totals — `_finish()`

```python
prices = [s.course.effective_price for s in core]
if core and all(p is not None for p in prices):
    plan.total_cost_toman = sum(prices)            # else None

known_hours = [s.estimated_hours for s in core if s.estimated_hours]
if core and len(known_hours) == len(core):
    plan.total_hours = sum(known_hours)            # else None
    if weekly: plan.estimated_weeks = total_hours / weekly
```

A total is given **only when every step's figure is known**. A partial sum
presented as a total would understate the real cost, which is exactly the kind
of error a prospective student would act on. When durations are missing, the
weekly plan says so and gives pacing advice instead («در هر زمان فقط یک دوره
بردارید») rather than an invented «۸ هفته».

Over-budget steps are **kept and flagged**, with a note: dropping them would
leave a roadmap with a hole in it. Every roadmap ends with a disclaimer
(`DISCLAIMER_FA`): no guarantee of a job, income or level.

### One roadmap per interest

`RecommendationService.plan_paths()` plans one roadmap per selected interest
(at most 4), from the **whole catalogue** rather than the ranked top five, so a
foundation that ranks low for the visitor's query is still put first. It reuses
the engine's scores; nothing is embedded twice. If the visitor picked no
interest, `infer_interest()` guesses one from the top matches and the roadmap
says it was guessed. `mark_shared_steps()` marks a course that appears in two
roadmaps, so the visitor knows they only need to take it once.

`python manage.py evaluate_engine` checks this against 28 hand-labelled cases in
`backend/evaluation/cases.json`: on the current catalogue every roadmap
prerequisite comes in order (29/29), alongside precision@5 0.786, recall@5
0.914 and NDCG@5 0.899 for the ranking.

## III.7 Step 5 — Explanations

**File: `backend/engine/llm/provider.py`**

**The platform is fully functional with no LLM at all.** The default provider is
`LocalTemplateProvider`, which composes Persian explanations from reason codes
using deterministic templates. No model, no network, no API key.

```python
REASON_TEMPLATES_FA = {
    "level_match":      "با سطح فعلی شما ({level_fa}) سازگار است.",
    "budget_fit":       "در بودجه شما قرار می‌گیرد.",
    "interest_match":   "با حوزه‌های مورد علاقه شما همخوانی دارد.",
    "no_prerequisites": "پیش‌نیاز خاصی ندارد و از پایه شروع می‌شود.",
    "on_sale":          "در حال حاضر {discount_percent} درصد تخفیف دارد.",
    ...
}
```

Producing:

```
این دوره به شما پیشنهاد شده زیرا:
با سطح فعلی شما (مبتدی) سازگار است.
با حوزه‌های مورد علاقه شما همخوانی دارد.
در بودجه شما قرار می‌گیرد.
پیش‌نیاز خاصی ندارد و از پایه شروع می‌شود.
```

**Templates are the right default here, not a corner cut:**

- **Faithfulness.** A template driven by reason codes *physically cannot* claim
  a course fits your schedule when duration is unknown. On a catalogue where
  93% of durations are missing, a generative model would do exactly that,
  fluently.
- **Determinism.** The same profile yields the same explanation, so the stored
  `explanation_fa` stays consistent with the `reason_codes` beside it.
- **Latency and cost.** No inference in the request path.

Positive reasons are sorted by their captured weight (strongest justification
leads), capped at 5; negative reasons are appended as caveats, capped at 2 —
they are shown, not quietly dropped.

`render_reason_fa()` returns `None` for an unknown code, so a new engine code
renders nothing rather than a broken placeholder, and a `KeyError` in
`.format()` falls back to the template's static prefix.

**Optional commercial providers** (`openai` / `anthropic` / `gemini`) are
supported via `_HTTPChatProvider`. Their system prompt is strictly
*rephrase-only*:

```
1. Use ONLY the facts in the provided reasons. Never invent a price,
   duration, prerequisite, instructor, or outcome.
2. If a fact is absent, do not mention that topic at all.
```

`ExplanationRequest` has no free-form prompt field by design. Any failure falls
back to the local provider (`LLM_FALLBACK_TO_LOCAL`), and
`explanation_source` is persisted for auditability.

## III.8 Step 6 — Persistence and the feedback loop

**File: `backend/recommendations/services.py`**

Every run is persisted **whole**:

```python
RecommendationRun(
    profile_snapshot = profile.to_snapshot(),   # frozen inputs
    weights_snapshot = result.weights,          # weights in force at the time
    engine_version   = "1.2.0",
    embedding_model  = "...MiniLM-L12-v2",
    candidate_count, returned_count, filtered_out_count,
    duration_ms, used_fallback,
)
```

plus one `RecommendationItem` per course carrying the **full score breakdown**
(`semantic_score`, `content_score`, `rule_score`, `popularity_score`,
`reason_codes`, `explanation_fa`, `explanation_source`).

That is what makes the system auditable: when a student asks why they were shown
a course six months ago, the answer is reconstructible; when weights are
retuned, the effect is measurable against real history.

### The loop closes

```
recommendation shown  -> Course.recommend_count += 1   (impressions)
user clicks through   -> POST /api/v1/events {outbound_click} -> click_count += 1
user rates it         -> POST /api/v1/feedback -> positive/negative_feedback_count
                      -> refresh_popularity_scores() -> Course.popularity_score
                      -> feeds the 0.10-weighted popularity signal on the next run
```

`Feedback` is the platform's **only ground-truth signal**, which is why it drives
both the popularity component and the success-rate metric in AI Insights.

### The taxonomy — the bridge between users and the catalogue

**File: `backend/engine/recommender/taxonomy.py`**

The questionnaire offers 12 interest areas. The institute's WooCommerce
categories are a different, flatter set that mixes subjects with formats:

```
بورس و ارز دیجیتال · تولید محتوا · حسابداری · دوره ها ·
دوره های برگزاره شده · زبان های خارجی · سمینار-همایش-ورکشاپ ·
عکاسی و سینما · فن بیان و سخنوری · کامپیوتر و ICT · کوچینگ و مشاوره
```

This module is the **single translation point**, so upstream re-categorisation
never invalidates stored answers. Three data structures:

- `INTEREST_TO_CATEGORY_NAMES` — interest to upstream category. Catch-all
  buckets are excluded deliberately; matching them would make every interest
  match everything.
- `INTEREST_KEYWORDS` — the **primary** matching signal, because the upstream
  categories are far too coarse. «کامپیوتر و ICT» covers programming, networking
  and security alike.
- `NON_SUBJECT_CATEGORY_NAMES` — «دوره ها» (266 courses, a catch-all) and
  «دوره های برگزاره شده» (134, finished offerings) carry no subject meaning.

### The false-positive guard — the bug that motivated it

An InDesign course was being recommended to an accounting profile, and the card
cheerfully claimed «با حوزه‌های مورد علاقه شما همخوانی دارد» — that it matched
the user's interests. It didn't. The single matching keyword was «بازار کار»
("job market"), a sales phrase appearing on courses of every conceivable
subject. Same story for «طراحی» ("design") pulling in ICDL and HR courses.

**That is not a ranking problem. It is a false factual statement shown to a
user** — precisely what this platform exists to avoid.

```python
GENERIC_TERM_DENYLIST = frozenset({
    "بازار کار", "طراحی", "دیجیتال", "آموزش", "دوره", "مدرک", "گواهی",
    "حرفه ای", "تخصصی", "کاربردی", "جامع", "مقدماتی", "پیشرفته",
    "سیستم", "مدیریت", "پروژه", "بین المللی",
})

def validate_interest_keywords() -> list[str]:
    """Returns a list of problems, empty when clean. Called by a TEST,
    not at import time, so a vocabulary edit fails CI with a clear
    message instead of breaking startup."""
```

It detects two classes of problem: a denylisted term, and a Persian term shorter
than 4 characters not on `SHORT_TERM_ALLOWLIST`. Latin tokens are exempt —
`sql`, `ai`, `c#` and `ccna` are all short *and* highly specific. The allowlist
carries reviewed exceptions with a note each:

```
هلو  Holoo, an Iranian accounting software product
هک   "hack" — unambiguous in a course catalogue
هنر  "art" — the subject word itself; there is no longer synonym
چرم  "leather" — a specific craft material
```

This turns a whole class of quality regression into a **test failure** instead of
a silent degradation.

---

# Part IV — What Django and the backend actually do

If you strip away the NLP and the ranking maths, Django's job here is
**five things**: serve HTTP, own the schema, enforce identity, run scheduled
work, and give staff a way to correct the data.

## IV.1 The request lifecycle, end to end

Take the single most important request, `POST /api/v1/recommendations`:

```
1. nginx                     TLS, rate limit (12r/m for this endpoint),
                             CSP/security headers, proxy to api:8000
2. gunicorn (2 sync workers) hands the WSGI env to Django
3. SecurityMiddleware        HTTPS/HSTS concerns
   WhiteNoiseMiddleware      serves Django Admin static assets
   CorsMiddleware            allows X-Session-Id (see below)
   Session/Common/Csrf/Auth  Django standard stack
   RequestContextMiddleware  binds request_id, times the request,
                             sets X-Request-Id + X-Response-Time-Ms,
                             logs anything over 2000ms
4. URLconf                   config/urls.py -> config/api_urls.py
                             -> recommendations/urls.py -> RecommendationsView
5. DRF authentication        JWTAuthentication.authenticate()
                             -> AnonymousUser when there is no bearer token
6. DRF permission            AllowAny (the wizard must work anonymously)
7. View                      @transaction.atomic
                             RecommendationRequestSerializer validates the body
                             resolve_session(request) -> UserSession
                             PermissionDenied if body session_id != header session
8. Service                   RecommendationService.recommend(session)
                               load_profile()     -> questionnaire_answers
                               load_candidates()  -> one query + prefetch_related
                               engine.recommend() -> the pure function
                               provider.explain() -> Persian bullets per course
                               persist run + items + learning paths
9. Serialisation             CourseCardSerializer per course + rendered reasons
10. Response                 JSON; exception_handler normalises any error to
                             {"detail": "<Persian sentence>"}
```

### The N+1 that isn't

```python
def load_candidates(self):
    return list(Course.objects.filter(status=ACTIVE, admin_hidden=False,
                                      deleted_at__isnull=True)
                .prefetch_related("categories", "skills", "tags", "media", "schedules"))
```

The engine touches `course.skills.all()` and `course.categories.all()` for every
candidate. Without those prefetches this would be several hundred round trips per
request. **This is the reason the engine can be ORM-agnostic** — the service
hands it fully-hydrated objects, so the engine never issues a query.

### The CORS detail worth knowing

```python
CORS_EXPOSE_HEADERS = ["X-Session-Id", "X-Request-Id"]
CORS_ALLOW_HEADERS  = [*default_headers, "x-session-id"]
```

Exposing a header only lets the browser *read* it off a response. **Sending** one
needs it allowed as well. `X-Session-Id` rides on every non-anonymous request
from `lib/api.ts`; without the second line the preflight omits it, the browser
blocks the request, and the whole anonymous wizard fails with a connection
error. It stays invisible under nginx and under `next dev` because both make
the API same-origin — it only surfaces on a genuinely cross-origin client.

## IV.2 The five Django apps

Each app owns one bounded slice of the domain: models, serializers, views, urls,
admin registration, and (where relevant) seed data.

| App | Owns | Public endpoints | Admin endpoints |
|---|---|---|---|
| `accounts` | `User`, `UserSession`, `RefreshToken` | `/auth/register`, `/auth/login`, `/auth/refresh`, `/auth/logout`, `/auth/me` | — |
| `catalog` | `Course`, `Category`, `Skill`, `Tag`, `Schedule`, `CourseMedia`, `Department` | `/courses`, `/courses/featured`, `/courses/{slug}`, `/categories` | `/admin/courses`, `/admin/courses/{id}` |
| `questionnaire` | `Question`, `QuestionOption`, `QuestionnaireAnswer` | `/questionnaire`, `/sessions`, `/answers` | — |
| `recommendations` | `RecommendationRun`, `RecommendationItem`, `LearningPath`, `LearningPathStep`, `Feedback` | `/recommendations`, `/feedback`, `/events` | `/admin/feedback`, `/admin/feedback/{id}` |
| `sync` | `SyncRun`, `SyncItemLog`, `SystemSetting`, `CourseViewEvent` | — | `/admin/sync`, `/admin/sync/runs`, `/admin/reindex`, `/admin/analytics/*`, `/admin/settings` |

Plus `common/` (shared, no models of its own beyond abstract bases) and
`engine/` (not a Django app at all — a plain Python package).

Note `sync/apps.py` sets `label = "sync_app"`, because `sync` collides with a
reserved name in some Django tooling contexts.

## IV.3 Identity and authentication

**Files: `accounts/tokens.py`, `accounts/authentication.py`, `accounts/views.py`**

A deliberately hybrid scheme:

| | Access token | Refresh token |
|---|---|---|
| Form | Signed JWT (HS256) | Opaque 48-byte urlsafe random |
| Lifetime | 30 minutes | 14 days |
| State | Stateless | **Stateful** — a row in `refresh_tokens` |
| Stored | Not stored | **Only the SHA-256 digest** |
| Revocable | No (short-lived) | Yes, immediately |

Why not `djangorestframework-simplejwt`? Because the required behaviour —
rotating refresh tokens with replay-triggered chain revocation and login
lockout — does not map onto simplejwt's own `RefreshToken`/blacklist model.

Six specific security decisions:

1. **`sub` is `User.public_id` (a UUID), never the row id.** Tokens leak no row
   counts.
2. **Token type is checked on decode.** Without `expected_type`, a refresh token
   would be accepted as an access token, silently extending its privileges to
   every endpoint.
3. **The role is re-read from the database on every request.** The JWT carries a
   `role` claim for convenience, but `authenticate()` looks up the user row and
   permission classes read `request.user.role`, so **a demotion in the admin
   takes effect immediately** rather than at token expiry.
4. **`authenticate()` never raises.** A missing, malformed or expired token
   always resolves to `AnonymousUser`, exactly like no token at all. DRF's
   *authentication* layer answers "who is this?"; its *permission* layer answers
   "are they allowed?", and only the second should reject. That is what lets the
   wizard endpoints work anonymously while `IsAuthenticatedUser` / `IsAdmin`
   still return a correct 401 vs 403.
5. **Plain SHA-256 for refresh tokens is correct** — unlike for passwords. The
   token is 384 bits of cryptographic randomness, so it is not brute-forceable
   and needs no slow KDF. Passwords use Argon2id via Django's hashers.
6. **Login failures return one generic message** regardless of cause, and a
   lookup is still hashed for a nonexistent user, so a missing account does not
   answer measurably faster than a wrong password. Lockout after 8 failures for
   15 minutes.

Role hierarchy: `guest(0) < user(1) < editor(2) < admin(3)`, compared by
`role_satisfies()`. `IsEditor` guards read-only admin surfaces (sync history,
analytics, curation); `IsAdmin` guards mutations (triggering a sync, reindexing,
changing settings).

## IV.4 The schema

Seventeen tables. The design rules that recur:

**Every extracted field is nullable.** `NULL` means "unknown", never "zero" —
and the recommender treats the two very differently.

**Tri-state booleans where the distinction matters.** `has_prerequisites` and
`provides_certificate` are `BooleanField(null=True)`.

**Provenance is retained.** `Course.raw_payload` keeps the verbatim upstream
JSON, so re-extraction after an NLP improvement never requires re-crawling the
institute's site.

**Money is `DecimalField(max_digits=14, decimal_places=0)`.** Toman has no
practical subunit, and integer maths avoids float drift in budget filters.

**Database-level constraints, not just application checks:**

```python
CheckConstraint(price_toman IS NULL OR price_toman >= 0,    name="price_non_negative")
CheckConstraint(duration_hours IS NULL OR duration_hours > 0, name="duration_positive")
CheckConstraint(min_age <= max_age,                          name="age_range_ordered")
CheckConstraint(0 <= score <= 1,                             name="score_in_unit_range")
CheckConstraint(1 <= rating <= 5,                            name="rating_in_range")
UniqueConstraint(run, course)                                # no duplicate items
UniqueConstraint(session, question_key, revision)            # append-only answers
```

**Indexes chosen for real queries:**

```python
Index(["status", "difficulty"])            # the candidate scan
Index(["price_toman"])                     # budget filtering / price sort
GinIndex(["title_fa"], opclasses=["gin_trgm_ops"])   # fuzzy Persian search
```

The trigram index needs the `pg_trgm` extension, created by
`deploy/postgres/init/01-extensions.sql` on first cluster initialisation.

**Two abstract bases** in `common/models.py`:
`TimestampedModel` (indexed `created_at` + `updated_at`) and `UUIDPKModel`
(opaque primary key for anything exposed in URLs or to anonymous clients).
Integer-keyed models rely on `DEFAULT_AUTO_FIELD = BigAutoField` project-wide.

## IV.5 Configuration and fail-fast startup

**File: `backend/config/settings.py`**

Everything is an environment variable, read via `django-environ`, with `.env` at
the **repo root** (one level above `backend/`).

```python
def validate_runtime() -> None:
    weight_sum = WEIGHT_SEMANTIC + WEIGHT_CONTENT + WEIGHT_RULE + WEIGHT_POPULARITY
    if abs(weight_sum - 1.0) > 1e-6:
        raise RuntimeError(f"Recommendation weights must sum to 1.0, got {weight_sum}")
    if ENVIRONMENT == "production":
        if SECRET_KEY == "dev-secret-key-not-for-production":       raise RuntimeError(...)
        if FIRST_ADMIN_PASSWORD == "change-me-in-dev":              raise RuntimeError(...)
        if LLM_PROVIDER != "local" and not LLM_API_KEY:             raise RuntimeError(...)
```

Called from `wsgi.py` and `asgi.py` — **server boot only**, deliberately not
from `settings.py` itself or an `AppConfig.ready()` hook, because those also run
for `manage.py makemigrations` / `check` / `migrate`. A missing production
secret should fail the *server*, not every CLI command.

### Warmup

**File: `backend/common/warmup.py`**

`warm_recommendation_engine()` is also called from `wsgi.py`/`asgi.py`. The
embedding model and vector index load lazily on first use — the right default,
since a `manage.py` command that never recommends anything should not pay that
cost. But it means the *first* recommendation after every server start pays it
synchronously **inside the request**: 30–60 seconds on a cold CPU cache. A user
mid-wizard would see a stalled request, retry, and pile up concurrent requests
all blocked on the same model load.

Warmup forces the load at boot, where it is visible in the startup log. It never
raises — a warmup failure must not block boot; the lazy load simply happens on
the first request instead, exactly as it would without the call.

## IV.6 Background work

Two deployment shapes, **one implementation**.

### Docker: the `scheduler` container

**File: `backend/sync/management/commands/run_scheduler.py`**

Runs as its own container so a long sync never competes with request handling,
and so the API can be scaled to multiple replicas without every replica
duplicating the cron jobs.

All cron triggers are pinned to `Asia/Tehran`, and the sync job is registered
only when `SYNC_ENABLED` is true.

| Job | Schedule | Does |
|---|---|---|
| `job_sync` | `CronTrigger.from_crontab(SYNC_SCHEDULE_CRON)`, default `0 3 * * *` | Incremental sync, **then reindex in the same job** — a course in the database but absent from the vector index is invisible to semantic retrieval |
| `job_reindex` | `IntervalTrigger(hours=6)` | Embed anything whose text changed |
| `job_refresh_popularity` | daily 04:30 | Recompute engagement priors |
| `job_prune` | daily 05:00 | Expire refresh tokens, drop events older than 365 days, sync logs older than 180 days, and **release sync runs stuck in RUNNING for over 120 minutes** |

That last one matters: a run still marked `RUNNING` after a container crash
would block every future sync forever, because the API refuses to start a second
concurrent run.

`BlockingScheduler` (not `AsyncIOScheduler`) with `max_instances=1` and
`coalesce`, so a job that overruns its interval is never started concurrently
with itself and race on the same course rows.

### cPanel: management commands

`sync_courses`, `reindex`, `refresh_popularity`, `prune` are thin wrappers that
call the **same** `job_*()` function bodies, so a cron-based host runs
identical logic.

### Admin "sync now"

**File: `backend/sync/admin_views.py`**

```python
thread = threading.Thread(target=_run_sync, kwargs={...}, daemon=True)
thread.start()
return Response({"status": "accepted", ...}, status=202)
```

FastAPI's `BackgroundTasks` has no Django equivalent for a plain WSGI app, and
pulling in Celery plus a broker for an occasional manual button click is not
worth it. A daemon thread gives the same effect. `close_old_connections()` in a
`finally` block releases the thread's own database connection. A run already in
progress returns **409**, since two concurrent syncs would race.

## IV.7 The admin surface

Two distinct admin UIs, and it is worth being clear which is which:

- **`/admin/*`** — the **Next.js dashboard**, the one staff are meant to use.
  Seven screens, all talking to `/api/v1/admin/*`.
- **`/django-admin/`** — Django's built-in admin, **supplementary**. Mounted at
  the non-standard path precisely because the Next.js frontend already owns
  `/admin/*`, and colliding would force nginx to pick one.

### The curation queue — the feature that earns its keep

```python
needs_curation = Q(price_toman__isnull=True) \
               | Q(duration_hours__isnull=True) \
               | Q(difficulty_confidence__lte=0.0)
qs = qs.order_by("difficulty_confidence", "title_fa")     # worst first
```

Because the upstream site publishes so little structured data, this returns the
courses whose extraction came back worst, ranked. `PATCH /admin/courses/{id}`
then writes each edited field name into `Course.curated_fields`, making it
**permanently immune to overwriting by later syncs**.

`EDITABLE_COURSE_FIELDS` is an allow-list. One special case: `admin_hidden` is
platform state, not extracted data, so it is *not* marked curated. And setting
`difficulty` by hand sets `difficulty_confidence = 1.0`, because extraction
confidence no longer applies to a human decision.

### Runtime settings

`EDITABLE_SETTINGS` is an allow-list too, with validation bounds. Without it the
endpoint would be an arbitrary-configuration-write primitive, and a typo could
disable recommendations silently. **Secrets are absent by design** — they stay
in the environment and are never readable through the API.

The four ranking weights are validated **as a group**:

```python
WEIGHT_KEYS = ("weight_semantic", "weight_content", "weight_rule", "weight_popularity")
# changing them one at a time would necessarily pass through invalid
# intermediate states where they no longer sum to 1.0
```

### Analytics

**File: `backend/sync/analytics.py`**

Every figure is computed from **stored facts** — questionnaire answers, runs,
feedback, events. Nothing is estimated or extrapolated, so an administrator can
act on the numbers.

`overview()` leads with **data quality** rather than vanity metrics:
`courses_missing_price`, `courses_missing_duration`, `courses_needing_curation`.
On this catalogue, data quality *is* the whole problem, and those numbers
directly predict recommendation quality.

One `None`-vs-`0` distinction worth copying:

```python
"recommendation_success_rate": round(positive / rated, 4) if rated else None,
```

A 0% success rate and "no data yet" are entirely different situations, and the
`StatCard` component renders `null` as «—», not «۰».

`insights(days=30)` produces:

| Output | Method |
|---|---|
| Most requested interests / goals / budgets / levels | `_answer_distribution()` |
| Most recommended courses | `_top_recommended()` |
| Popular categories | `_top_categories()` |
| **Trending** interests | `_compute_trends()` — recent half vs older half of the window, reporting only the *change*, so it answers "what is gaining attention" rather than repeating the all-time leaders |
| **Unmet demand** | `_unmet_demand()` — the commercially useful one |
| Drop-off by step | `_drop_off()` — where users abandon the wizard |

**Unmet demand** measures demand from questionnaire answers and supply from how
many active courses match that interest's keyword vocabulary. `count >= 3 and
supply <= 2` flags a genuine gap. It names, in effect, **the courses the
institute should consider creating**.

`_answer_distribution()` keeps one piece of Postgres-specific raw SQL:

```sql
FROM questionnaire_answers,
     LATERAL jsonb_array_elements_text(questionnaire_answers.selected_values) AS selected(value)
```

Django's ORM has no portable equivalent for a LATERAL join, and pulling every
answer row into Python to count in-process would be the actual regression.

## IV.8 Health, logging and errors

**`GET /health`** (`common/views.py`) reports each dependency **separately** and
never raises:

```json
{"status":"ok","version":"1.0.0","environment":"production","database":true,
 "vector_store":true,"embedding_model":"...MiniLM-L12-v2",
 "llm_provider":"local","courses_indexed":132}
```

Status 503 only when the **database** is down. A cold or missing vector index
reports `vector_store: false` and `status: degraded` but still returns 200, so
the Docker healthcheck (which reads only `d['database']`) does not restart-loop
a container that is merely un-indexed.

**Logging** is JSON in every non-local environment, with `ensure_ascii=False` so
Persian in log messages stays readable rather than turning into `\uXXXX`.
`RequestContextMiddleware` attaches `request_id` and elapsed time.

**Errors** are normalised by `common/exceptions.py`. Unexpected exceptions are
logged in full server-side but the client gets one generic Persian sentence,
never internals. DRF validation errors are reshaped so `detail` is always a
single Persian string, with per-field errors kept under `errors` — this is what
lets `frontend/src/lib/api.ts::extractMessage()` stay a three-line function.

---

# Part V — What the frontend does

**Stack:** Next.js 15 (App Router), React 19, TypeScript strict, Bootstrap 5.3
compiled from source, SWR for admin data fetching, self-hosted Estedad variable
font. Entirely Persian and right-to-left.

## V.1 The RTL decision

```tsx
<html lang="fa" dir="rtl">
```

That single attribute is what makes Bootstrap's logical CSS properties
(`margin-inline-start`, `text-align: start`) resolve correctly, **so the whole
UI mirrors without a single RTL-specific override.** Bootstrap is compiled from
its Sass source (`src/styles/bootstrap-custom.scss`) rather than loaded as a
prebuilt CSS file, so the theme's variables are set at compile time.

## V.2 Fonts

The Estedad variable font is an **npm dependency**, copied into `public/fonts`
by `scripts/copy-fonts.mjs`, which runs automatically via `predev` and
`prebuild`. Three reasons it is self-hosted rather than loaded from a CDN:

1. The production CSP in `deploy/nginx/nginx.conf` forbids external font hosts.
2. Google Fonts is slow or unreachable for many Iranian users.
3. Reaching into `node_modules` from CSS at request time would break the Docker
   build, where only `public/` and `.next/` reach the runtime image.

Only the `arabic` and `latin` subsets are copied — course titles routinely mix
in English terms ("Python", "Django") — declared under one family via
`unicode-range`, so the browser fetches only what a given string needs.

## V.3 The user journey

```
/            landing        two ways in + how it works, how recommendations
                            are built, example roadmap, tracks from GET /tracks
/wizard      questionnaire  8 steps, rendered from the API (last: free text)
/wizard?mode=text           the free-text step alone
/results/[runId]            what we read from your text, 5 cards, roadmaps
/courses     catalogue      filters, search, pagination
/courses/[slug]             detail, then an outbound link to the institute
```

### The wizard — `src/components/wizard/wizard.tsx`

The most behaviour-dense component in the app:

- **Questions come from the API, never hardcoded.** The component renders
  whatever it is given, driven by `type`, `min_selections`, `max_selections`.
- **Bootstrap fetches run concurrently** — `Promise.all([getQuestionnaire(),
  startSession()])`.
- **Resume on reload.** `startSession()` is idempotent: sending an existing
  `X-Session-Id` returns the answers already recorded, and the component jumps
  to the right step.
- **Answers are submitted step by step**, not all at once, so a user who
  abandons midway still contributes to the drop-off analytics.
- **Time on step** is tracked in a `useRef` (not state, so updating it never
  triggers a re-render) and sent as `time_spent_ms`, feeding the "confusing
  question" report.
- **Branching** is evaluated client-side from each question's `visible_when`.
- **The free-text step** (`free-text-step.tsx`) is a `dir="auto"` textarea with
  a live character count (max 1000) and clickable example sentences. Sending
  nothing is allowed.

### Options are real form controls — `option-card.tsx`

A real `<input type="radio"|"checkbox">` inside a `<label>`, **not** a `<div>`
with a click handler and an ARIA role bolted on. Keyboard navigation, screen
readers and browser form semantics all work for free.

### Results — `results-view.tsx`

Reads the run cached by the wizard in `sessionStorage` first, so navigating from
the last step renders instantly rather than re-running the engine. A direct
visit or reload falls back to regenerating from the stored session, keeping the
URL shareable within the same browser. The page is `robots: noindex` — results
are personal to one session.

### The recommendation card — `course-card.tsx`

The explainability requirement is met by rendering `item.reasons` — each is a
sentence the engine can actually support, keyed to a reason code. **Nothing here
is generated prose**, so a card can never claim a fit the engine did not
compute. Fields the institute does not publish are **omitted entirely** rather
than rendered as zero.

`MatchRing` is deliberately a plain badge, not a decorative gauge. It is
labelled «امتیاز تناسب» (fit score) with a tooltip saying it compares the
courses in this list with each other and is not a probability of success.

### The learning path — `learning-path.tsx`

Renders a roadmap: summary, the skills assumed or skipped, phases with their
objective, each step with its course, rationale, published outcomes,
alternatives and an over-budget badge, then gaps, "later" steps, the weekly
plan, notes and the disclaimer. Totals render **only when the backend supplies
them**, which it refuses to do unless every step's figure is known (Part III.6).

`results-view.tsx` also shows the «از نوشته شما این‌ها را برداشت کردیم» panel: each reading with
the visitor's own words as evidence (Part III.3a).

### Number formatting — `src/lib/format.ts`

Persian readers expect Persian digits (۰-۹); the API returns ASCII. Every
user-facing number passes through here. Crucially these helpers **distinguish
unknown from zero** — rendering a missing price as «۰ تومان» would be a lie the
user could act on.

## V.4 The API client — `src/lib/api.ts`

- Session id lives in `localStorage` under `mft.session_id`, sent as
  `X-Session-Id` on every non-anonymous request. Every `localStorage` access is
  wrapped in try/catch (private mode, blocked site data).
- `ApiError` carries `status` and an `isRetryable` getter (status 0, 429, or 5xx).
  Status **0** signals a transport failure rather than an HTTP error.
- `extractMessage()` surfaces the backend's Persian `detail` verbatim, with
  Persian fallbacks per status class.
- **`trackEvent` is fire-and-forget** — `.catch(() => undefined)`. Analytics must
  never surface an error to the user or block a navigation they asked for.
- Every response type mirrors a backend serializer, and **every optional field is
  genuinely `| null`** in TypeScript, matching the nullable database columns.

`src/lib/admin-api.ts` is the separate authenticated client: bearer token in
`localStorage`, plus a `setUnauthorizedHandler` hook so any 401 bounces the user
back to the login form.

## V.5 The admin dashboard

Seven screens under `/admin`, gated by `AdminShell`. The gate is **client-side
only for rendering** — every admin endpoint independently verifies the bearer
token *and* re-checks the role against the database, so bypassing the component
still yields 401s from every request.

| Route | Screen |
|---|---|
| `/admin` | Dashboard — leads with data-quality counters |
| `/admin/courses` | Curation queue, worst extraction first |
| `/admin/sync` | Trigger + history; polls every 5s **while a run is active**, then stops |
| `/admin/insights` | Trending interests, unmet demand, drop-off |
| `/admin/feedback` | Moderation queue |
| `/admin/logs` | Per-course sync outcomes |
| `/admin/settings` | Weights and toggles, validated as a group |

`BarList` is a horizontal bar list rather than a pie or donut: comparing lengths
against a shared baseline is far more accurate than comparing angles, and it
reads correctly in RTL without mirroring anything, since bars grow from the
inline start.

`/api/health` (the Next.js route) deliberately **does not** call the backend. It
answers "is the Next.js server up"; coupling it to the API would make the web
container unhealthy during an API restart, causing an unnecessary restart loop.

---

# Part VI — Folder-by-folder, file-by-file reference

## Repository root

| Path | What it is |
|---|---|
| `README.md` | Project overview with real screenshots, running instructions, known issues |
| `LICENSE` | **Source-available, not open source.** Reading and citation permitted; running, copying, modifying and redistributing require written permission |
| `TUTORIAL-FOR-RUN.md` | Step-by-step run guide |
| `complete_learn.md` | This document |
| `.env` / `.env.example` | Configuration. `.env.example` is the annotated reference; the real `.env` is gitignored |
| `DEPLOYMENT_FA.md` | Step-by-step VPS deployment guide in Persian |
| `run.bat`, `run.ps1` | One-click local start on Windows: test database, migrate, seed, backend and frontend in one window |
| `docker-compose.yml` | Production stack: `postgres`, `redis`, `api`, `scheduler`, `web`, `nginx`, plus `certbot` under the `tls` profile. Every service has a health check, memory and CPU limits, `no-new-privileges` and log rotation; dependents wait on health, not on container start. Postgres, Redis and the frontend are only on the `internal: true` network; only `nginx` publishes ports. `api` and `scheduler` also join `egress` to download from the institute's site |
| `.gitignore` | Excludes `.venv`, `node_modules`, `.model_cache`, `.vector_store`, `.env` |
| `.vector_store/` | Local vector index (a cache; rebuildable from Postgres) |

## `backend/config/` — the Django project

| File | Role |
|---|---|
| `settings.py` | Every setting as an env var. Apps, middleware, DRF config, JWT TTLs, WP sync params, NLP/vector params, the four ranking weights, LLM provider, logging. Ends with `validate_runtime()` |
| `urls.py` | Root URLconf: `/django-admin/`, `/health`, `/api/v1/`. Swagger UI at `/api/v1/docs` **only when `DEBUG`** |
| `api_urls.py` | Aggregates each app's public routes plus `/labels` |
| `admin_api_urls.py` | Aggregates every `/api/v1/admin/...` route, split for scannability |
| `wsgi.py` | **What gunicorn serves.** Calls `validate_runtime()` then `warm_recommendation_engine()` |
| `asgi.py` | Same, kept for parity / a possible async server later |

## `backend/common/` — shared infrastructure

| File | Role |
|---|---|
| `enums.py` | **The shared vocabulary.** `CourseStatus`, `DifficultyLevel`, `DeliveryMode`, `CourseFormat`, `GoalType`, `OutcomeType`, `BudgetBand`, `WeeklyTimeBand`, `DeliveryPreference`, `InterestArea`, `QuestionType`, `UserRole`, `SyncStrategy/Trigger/RunStatus`, `FeedbackKind` — plus `difficulty_rank()`, `budget_ceiling_toman()`, `weekly_hours()`, `role_satisfies()`. Depends on nothing beyond `TextChoices`, which is why the engine can import it without touching any app's `models.py` |
| `labels.py` | Persian display labels for every enum value, plus `ALL_LABELS` served at `GET /api/v1/labels` so the frontend can stay in sync at runtime |
| `models.py` | `TimestampedModel`, `UUIDPKModel` abstract bases |
| `session.py` | `resolve_session()` — anonymous session resolution from `X-Session-Id` |
| `middleware.py` | `RequestContextMiddleware` — request id, timing headers, slow-request logging |
| `pagination.py` | `{"items", "total", "page", "page_size"}` envelope, matching the frontend's `Paged<T>` |
| `exceptions.py` | Global handler; normalises everything to `{"detail": "<Persian>"}` |
| `logging.py` | `JsonFormatter` with `ensure_ascii=False` |
| `views.py` | `GET /health` and `GET /api/v1/labels` |
| `warmup.py` | `warm_recommendation_engine()` — forces the lazy singletons at boot |
| `management/commands/seed_data.py` | Idempotent seeding: questionnaire, departments, bootstrap admin |

## `backend/engine/` — framework-free logic

### `engine/nlp/`

| File | Role |
|---|---|
| `persian.py` | `normalize()`, `to_ascii_digits()`, `parse_persian_decimal()`, `parse_persian_number()`, `tokenize()`, **`contains_term()`**, `split_sentences()`, `stem()`, `PERSIAN_STOP_WORDS`, `ZWNJ` |
| `pipeline.py` | `CourseDraft`, `build_draft()`, `extract_keywords()`, `extract_skills()`, `extract_schedule()`, `apply_category_context()` |
| `embeddings.py` | `EmbeddingBackend` protocol, `CourseEmbeddingInput`, `SentenceTransformerBackend`, `HashingBackend`, `get_embedding_backend()` / `set_embedding_backend()` |
| `vector_store.py` | `VectorStore` protocol, `VectorMatch`, `FaissVectorStore` (default), `ChromaVectorStore` (optional), `get_vector_store()` / `set_vector_store()` |
| `freetext.py` | `clean_free_text()`, `extract_signals()`, `TextSignals`, `Reading` — free text to signals, rules only |

### `engine/recommender/`

| File | Role |
|---|---|
| `engine.py` | `RecommendationEngine`, `ScoredCourse`, `RecommendationResult`, `ENGINE_VERSION`. The pipeline: retrieve, filter, score, dedupe, gate, fill |
| `rules.py` | `passes_hard_filters()`, the seven `score_*` functions, `score_rules()`, `Reason`, `RULE_WEIGHTS`, every `REASON_*` constant, `NEUTRAL` |
| `profile.py` | `UserProfile`, `AnswerSet`, `build_profile()`, the `QUESTION_*` key constants |
| `taxonomy.py` | `INTEREST_KEYWORDS`, `INTEREST_TO_CATEGORY_NAMES`, `GOAL_AFFINITY`, `GENERIC_TERM_DENYLIST`, `SHORT_TERM_ALLOWLIST`, `NON_SUBJECT_CATEGORY_NAMES`, `validate_interest_keywords()`, `interest_query_text()` |
| `dedupe.py` | `course_family_key()`, `FamilyGroup`, `group_by_family()`, `deduplicate()` |
| `curriculum.py` | The skill graph: `SKILLS` (91), `TRACKS` (27), `skills_taught()`, `published_requirements()`, `published_outcomes()`, `ancestors()`, `validate_curriculum()` |
| `learning_path.py` | `LearningPathBuilder.plan()`, `PathStep`, `PathPhase`, `PathGap`, `AssumedSkill`, `LearningPathPlan`, `mark_shared_steps()`, `DISCLAIMER_FA` |

### `engine/llm/`

| File | Role |
|---|---|
| `provider.py` | `LLMProvider` ABC, `LocalTemplateProvider` (**the default, and the only one this deployment uses**), `_HTTPChatProvider` with `AnthropicProvider` / `OpenAIProvider` / `GeminiProvider`, `FallbackProvider` (wraps a commercial provider and falls back to local on failure), `REASON_TEMPLATES_FA`, `render_reason_fa()`, `get_llm_provider()` |

## `backend/accounts/` — identity

| File | Role |
|---|---|
| `models.py` | `User` (AbstractBaseUser + PermissionsMixin, email as username, `public_id`, `role`, lockout fields), `UserSession`, `RefreshToken` |
| `tokens.py` | `create_access_token()`, `decode_token()`, `generate_refresh_token()`, `hash_refresh_token()` |
| `authentication.py` | `JWTAuthentication`, `IsAuthenticatedUser`, `HasRole`, `IsEditor`, `IsAdmin` |
| `views.py` | register, login, refresh, logout, me |
| `serializers.py` | Request/response contracts for the above |
| `urls.py` | `/auth/*` routes |
| `seed_data.py` | `seed_admin()` — creates the bootstrap admin **only if absent**; never resets an existing password |
| `admin.py` | Django Admin registration |
| `migrations/0001_initial.py` | Initial schema |

## `backend/catalog/` — the course catalogue

| File | Role |
|---|---|
| `models.py` | `Department`, `Category`, `Skill`, `Tag`, the three through-models, **`Course`**, `Schedule`, `CourseMedia`. `Course.effective_price` and `.is_recommendable` are the two properties the engine reads |
| `views.py` | `CourseListView` (search/filter/sort), `FeaturedCoursesView`, `CourseDetailView`, `CategoryListView`, `TrackListView` (tracks the catalogue can support, for the homepage; cached) |
| `admin_views.py` | `AdminCourseListView` (the curation queue), `AdminCourseDetailView` (PATCH, writes `curated_fields`) |
| `serializers.py` | `CourseCardSerializer`, `CourseDetailSerializer`, `CategorySerializer`. Centralised so the "unknown means omit, never zero" price rule is applied identically everywhere |
| `urls.py` | `/courses`, `/courses/featured`, `/courses/{slug}`, `/categories`, `/tracks` |
| `seed_data.py` | Eight platform-side departments |
| `admin.py` | Django Admin with schedule/media inlines |

Note the detail route is `path("courses/<str:slug>")`, not `<slug:slug>`.
Django's `slug` converter matches `[-a-zA-Z0-9_]+`, which cannot match the `%`
in a percent-encoded Persian slug, so most detail pages used to 404. The
frontend page (`src/app/courses/[slug]/page.tsx`) decodes the route parameter
once before encoding it for the API, so the slug is never encoded twice. A test
in `test_api.py` covers it.

## `backend/questionnaire/` — the wizard definition

| File | Role |
|---|---|
| `models.py` | `Question` (with `visible_when`, `weight`), `QuestionOption` (with `signals`), `QuestionnaireAnswer` (append-only, `revision`, `time_spent_ms`) |
| `views.py` | `QuestionnaireView`, `SessionStartView` (idempotent/resumable), `AnswersView` (append-only) |
| `serializers.py` | Wire contracts |
| `urls.py` | `/questionnaire`, `/sessions`, `/answers` |
| `seed_data.py` | **The seven questions and all their options.** All learner-facing strings are Persian because they are *content*; every key, value and enum stays English |

## `backend/recommendations/` — runs, paths, feedback

| File | Role |
|---|---|
| `models.py` | `RecommendationRun`, `RecommendationItem`, `LearningPath` (one per interest), `LearningPathStep`, `Feedback` |
| `services.py` | **`RecommendationService`** — the bridge between HTTP and the pure engine. `load_profile()`, `load_candidates()`, `recommend()` (raises `InsufficientInput` → 422), `plan_paths()`, `render_reasons()`, `refresh_popularity_scores()`, `count_active_courses()` |
| `views.py` | `RecommendationsView`, `FeedbackView`, `EventsView` |
| `admin_views.py` | Feedback moderation list/detail |
| `serializers.py` | Request/response contracts |
| `urls.py` | `/recommendations`, `/feedback`, `/events` |
| `migrations/0002_*` | Adds `LearningPath.interest` and `sort_order` — the migration that introduced per-interest paths |
| `migrations/0003_*` | Adds the roadmap's `details` JSON (phases, gaps, assumed skills, weekly plan) |
| `management/commands/evaluate_engine.py` | Offline evaluation against `backend/evaluation/cases.json` |

## `backend/sync/` — catalogue synchronisation

| File | Role |
|---|---|
| `wordpress_client.py` | The polite async HTTP client. `WordPressClient`, `Capabilities`, `RateLimiter`, `RequestStats` |
| `extractors.py` | **924 lines of Persian-prose mining.** Every regex is a fix for a specific documented defect found against the live catalogue |
| `synchronizer.py` | `CourseSynchronizer`, `SyncReport`. Upsert, diff, curated-field protection, soft deletion |
| `indexing.py` | `index_courses()`, `reindex_all()`, `build_embedding_input()` |
| `analytics.py` | `AnalyticsService.overview()` and `.insights()` |
| `models.py` | `SyncRun`, `SyncItemLog`, `SystemSetting`, `CourseViewEvent` |
| `admin_views.py` | Sync trigger/history, analytics, reindex, runtime settings |
| `apps.py` | `SyncConfig` with `label = "sync_app"` |
| `management/commands/run_scheduler.py` | The APScheduler worker and the four `job_*()` bodies |
| `management/commands/{sync_courses,reindex,refresh_popularity,prune}.py` | One-shot cron wrappers around those same job bodies |

## `backend/tests/` — about 150 tests

| File | Covers |
|---|---|
| `test_extractors.py` | Persian numbers, normalisation idempotency, whole-word matching, price extraction, the difficulty and delivery false positives, duration, prerequisites, text cleaning, certificate/format |
| `test_recommender.py` | Cohort de-duplication, **the "unknown is not bad" invariants**, hard filters, level/budget/aggregate scoring, profile building |
| `test_learning_path.py` | The planner: prerequisite order, known and assumed skills, gaps instead of invented courses, the weekly cap, totals only when complete, languages, the curriculum validator |
| `test_freetext.py` | Contact details and markup never reach storage, length limit, known/wanted skills, negation as a dislike, language level, income is not a budget, corrections, ticked answer vs text, a course for a child |
| `test_api.py` | End-to-end API scenarios against a temporary test database (needs local PostgreSQL), with a stand-in embedding model: questionnaire only, text only, both, too little input (422), missing prerequisite, nothing suitable, limited weekly time, Persian course slugs |
| `test_taxonomy.py` | Vocabulary hygiene (`validate_interest_keywords()`), the specific false positives found in production, that the vocabularies still work, query construction, category exclusions |

Everything except `test_api.py` runs without a database. `make_course()`
builds a lightweight duck-typed `FakeCourse` exposing exactly the attributes
`rules.py` reads — which is more honest than persisting a real model, given the
engine is documented as framework-free. **Each regression test's docstring
records the failure it was written for.**

## `backend/` — build and tooling

| File | Role |
|---|---|
| `manage.py` | Django CLI entry point |
| `requirements.txt` | Pinned to minor ranges. Every comment explains a constraint — notably `hazm>=0.11` (0.10 pins `numpy==1.24.3`, which has no Python 3.12 wheel) and CPU-only torch |
| `Dockerfile` | Multi-stage. Builder installs CPU torch first so the resolver cannot pick the CUDA wheel transitively, then **bakes the embedding model into the image** so a container start never blocks on a download. Runtime stage is `libpq5` only, runs as an unprivileged user, `collectstatic` at build time |
| `docker-entrypoint.sh` | `set -euo pipefail`, waits for Postgres (90s deadline); only when `RUN_MIGRATIONS=1` (the `api` service) migrates and seeds; then `exec`s the command |
| `requirements-dev.txt` / `requirements-chroma.txt` | Adds pytest / the optional ChromaDB backend |
| `evaluation/` | `cases.json` (28 labelled cases) and `metrics.py` |
| `pytest.ini` | `DJANGO_SETTINGS_MODULE=config.settings` |

## `frontend/`

| Path | Role |
|---|---|
| `package.json` | Deps + the `predev`/`prebuild` font-copy hooks. The `overrides` block and its `//overrides` comment explain two forced transitive bumps (`brace-expansion` DoS, `sharp` libvips CVEs) and why `npm audit fix --force` is not acceptable |
| `next.config.mjs` | `output: 'standalone'`, remote image pattern for `mftshiraz.ir`, and a **dev-only `/api` rewrite** so local development is same-origin and needs no CORS setup |
| `Dockerfile` / `.dockerignore` | Standalone build |
| `tsconfig.json` | Strict, with `noUncheckedIndexedAccess` |
| `scripts/copy-fonts.mjs` | Idempotent font subset copy |
| `src/app/layout.tsx` | `<html lang="fa" dir="rtl">`, metadata, skip link |
| `src/app/page.tsx` | Landing — two entry points, how it works, how recommendations are built, an example roadmap, tracks the catalogue supports |
| `src/app/wizard/page.tsx` | Wizard shell |
| `src/app/results/[runId]/page.tsx` | Results shell, `noindex` |
| `src/app/courses/page.tsx` | Catalogue |
| `src/app/courses/[slug]/page.tsx` | Course detail |
| `src/app/admin/**` | Seven admin screens + `layout.tsx` |
| `src/app/api/health/route.ts` | Frontend liveness only |
| `src/components/wizard/*` | `wizard.tsx`, `option-card.tsx`, `free-text-step.tsx`, `wizard-progress.tsx`, `new-questionnaire-link.tsx` |
| `src/components/recommendation/*` | `results-view.tsx`, `course-card.tsx`, `learning-path.tsx`, `match-ring.tsx` |
| `src/components/courses/*` | `course-browser.tsx`, `course-grid-card.tsx`, `track-view.tsx` |
| `src/components/admin/*` | `admin-shell.tsx`, `admin-login.tsx`, `stat-card.tsx`, `bar-list.tsx`, `status-badge.tsx` |
| `src/components/layout/site-header.tsx` | Shared sticky header |
| `src/components/landing/site-footer.tsx` | Real institute contact details, the "we recommend, we don't enrol" disclaimer, and the author credit |
| `src/components/ui/*` | `button.tsx`, `badge.tsx`, `icon.tsx` (the icon-name allow-list, so a typo in the admin UI cannot take the wizard down) |
| `src/lib/api.ts` | Public typed client |
| `src/lib/admin-api.ts` | Authenticated admin client |
| `src/lib/format.ts` | Persian digits, prices, durations — unknown-vs-zero aware |
| `src/lib/utils.ts` | `cn()` over `clsx` |
| `src/styles/*` | `bootstrap-custom.scss`, `fonts.css` |

## `deploy/`, `docs/`, `scripts/`

| Path | Role |
|---|---|
| `deploy/nginx/nginx.conf` | 1 MB request body limit, gzip, UTF-8 charset declaration (Persian would otherwise be guessed), JSON access logs, **three rate-limit zones** (general 300r/m, recommend 30r/m, auth 10r/m), Docker DNS resolver so a restarted container is found again |
| `deploy/nginx/templates/{http,https}.conf.template` | The site, chosen by `NGINX_SITE`; HTTPS adds the redirect, TLS settings and HSTS. `envsubst` fills in `DOMAIN` |
| `deploy/nginx/snippets/*` | `security-headers.conf` (CSP and friends), `app-locations.conf` (routing to `api` and `web`, ACME challenge) |
| `deploy/postgres/init/01-extensions.sql` | `pg_trgm` (backs the fuzzy title index) and `unaccent`. Runs once, on first cluster initialisation |
| `docs/architecture.md` | Topology, layering, request flows, engine internals, ERD, trade-offs |
| `docs/api-reference.md` | All ~30 endpoints with nullability and reason-code contracts |
| `docs/deployment.md` | First deploy, TLS, backup/restore, upgrades, scaling, cPanel fallbacks |
| `docs/developer-guide.md` | Local setup, project map, schema, Persian text rules, pitfalls |
| `docs/wordpress-integration.md` | **The upstream audit** — read this first if you want to understand why the extractors look the way they do |
| `docs/diagrams/*.mmd` | Six standalone Mermaid diagrams, importable into draw.io |
| `docs/images/*.png` | Fifteen real screenshots |
| `docs/technical-audit.md` | The production-readiness review: findings, fixes, evaluation, resource measurements |
| `scripts/start-test-db.ps1` | Spins up a throwaway PostgreSQL cluster on port **15432**, without touching any service already installed |
| `scripts/stop-test-db.ps1` | Tears it down |
| `scripts/backup-db.sh` | `pg_dump` of the Docker database into `backups/`, keeps the newest 14 |

---

# Part VII — Cross-cutting principles

Seven ideas recur in almost every file. If you internalise these, the rest of
the codebase becomes predictable.

### 1. Unknown is not the same as bad

The single most load-bearing principle. Duration is missing for 93% of courses.
If missing data scored badly, the catalogue would collapse to the handful of
well-documented courses and the recommender would be **worse than useless**.

Concretely, this shows up as:

- Every extractor returns `None` rather than a guess, and every returned value
  carries a confidence.
- Every scorer returns `NEUTRAL` (0.5) for missing data **and emits no reason
  code either way** — nobody gets told a course "fits your schedule" on the
  strength of a field nobody filled in.
- Neutral dimensions are **excluded from the weight denominator**, so they do
  not dilute the dimensions that do carry information.
- An unpriced course is never filtered out by a budget.
- `DeliveryMode.UNKNOWN` is compatible with any stated preference.
- A zero-confidence difficulty is not used as evidence.
- `_total_cost()` and `_estimated_weeks()` return `None` rather than a partial
  figure.
- The frontend renders unknown as «—», never «۰».

### 2. Say only what you can support

The InDesign/accounting bug (Part III.8) is the canonical failure: the card made
a **false factual statement** to a user. The responses were structural, not
cosmetic — a denylist, a validator, and a test that fails CI.

The same instinct drives the choice of templates over generation for
explanations, the strict rephrase-only system prompt for optional LLM providers,
and the refusal to publish a calendar estimate without duration coverage.

### 3. Every regex is a bug fix, not a style choice

`extractors.py`, `dedupe.py` and `taxonomy.py` read like a changelog because
they are one. `تخصصی` excluded from ADVANCED; `پایه و پیشرفته` resolving to the
bottom of the range; `آنلاین` false friends excised; brackets removed from
`_TRAILING_JUNK_RE`; the Jalali day-range tightened; `کالی` matching inside
Persian words — each has a documented failure behind it, and most have a
regression test whose docstring names it.

**Practical consequence: do not "simplify" a regex here without reading the
comment above it and running the tests.**

### 4. Provenance and auditability

- `Course.raw_payload` — the verbatim upstream JSON, so re-extraction after an
  NLP improvement needs no re-crawl.
- `Extracted.evidence` — the verbatim snippet that produced a value, shown to
  admins in the curation UI.
- `SyncItemLog.changed_fields` — a column-level diff of what upstream changed.
- `RecommendationRun.profile_snapshot` + `weights_snapshot` + `engine_version` +
  `embedding_model` — a run from six months ago is exactly reconstructible.
- `RecommendationItem` per-signal scores — you can see *which* signal drove a
  ranking, not just the total.
- `explanation_source` — whether a bullet came from the local templates or a
  provider.

### 5. Human corrections must survive automation

`Course.curated_fields` and `CourseSkill.is_curated` make manual edits immune to
the next sync. Without this the curation queue would be busywork.

### 6. Politeness toward the upstream site is a feature

Concurrency cap 4, minimum 250 ms between requests, conditional requests,
content-hash skipping, honest User-Agent, exponential backoff with jitter, and a
refusal to delete the catalogue on an empty fetch. `WP_MAX_CONCURRENCY` is
configurable but the `.env.example` comment asks you not to raise it: the target
is a real institute's production website with real students on it.

### 7. Degrade, don't fail

- Semantic retrieval failure → rules-only results, logged as a warning.
- Vector store cold → `/health` reports `degraded` but still returns 200.
- LLM provider failure → local templates.
- hazm missing → `stem()` returns identity.
- Warmup failure → lazy load on first request instead.
- One bad course → counted, logged, run continues as `PARTIAL`.
- Unknown reason code → renders nothing, not a placeholder.
- Unknown enum value in a stored snapshot → dropped, historical runs stay
  readable.

---

# Part VIII — Trace-it-yourself exercises

The fastest way to internalise this codebase is to follow one value end to end.
Six suggested traces, in increasing difficulty.

### Trace 1 — A price, from HTML to a budget filter

1. `sync/wordpress_client.py::fetch_page_html()` — the rendered page arrives.
2. `sync/extractors.py::extract_price()` — `<ins>`/`<del>`, or min/max of
   `.woocommerce-Price-amount`; `_to_toman()` handles the Rial case;
   `_is_plausible()` rejects artefacts.
3. `engine/nlp/pipeline.py::build_draft()` — writes `draft.price_toman`,
   `draft.confidences["price"]`, and appends `"price_not_found"` to warnings if
   it failed.
4. `sync/synchronizer.py::_apply_draft()` — copies to the column **unless**
   `"price_toman"` is in `curated_fields`.
5. `catalog/models.py::Course.effective_price` — resolves free/sale/regular.
6. `engine/recommender/rules.py::passes_hard_filters()` — over budget → removed.
7. `engine/recommender/rules.py::score_budget_fit()` — ratio → 1.0 / 0.75 / 0.0
   plus a reason code.
8. `engine/llm/provider.py::render_reason_fa()` — «در بودجه شما قرار می‌گیرد.»
9. `frontend/src/lib/format.ts::formatPriceCompact()` — Persian digits, or «—».

### Trace 2 — A difficulty label

`extract_difficulty()` (note the four-level precedence and the confidence it
returns) → `CourseDraft.difficulty` + `difficulty_confidence` →
`Course.difficulty` → `score_level_fit()` (which **ignores** confidence ≤ 0) →
`Reason("level_match", detail={"level": ...})` → `render_reason_fa()`
interpolating `DIFFICULTY_LABELS_FA` → the card.

Then read `tests/test_extractors.py::TestDifficultyExtraction` to see the exact
strings that used to break it.

### Trace 3 — One questionnaire answer

`questionnaire/seed_data.py` (the row) → `GET /api/v1/questionnaire` →
`wizard.tsx` renders an `OptionCard` → `POST /api/v1/answers` →
`QuestionnaireAnswer` with `revision = max + 1` →
`RecommendationService.load_profile()` takes the newest revision →
`build_profile()` coerces to `InterestArea.PROGRAMMING` →
`interest_query_text()` builds the embedding query **and**
`score_interest_match()` uses `INTEREST_KEYWORDS[PROGRAMMING]`.

### Trace 4 — A single course's vector

`build_embedding_input()` (`sync/indexing.py`) → `CourseEmbeddingInput.to_text()`
(note the doubled title) → `content_hash()` → compared against
`Course.embedding_hash` → `SentenceTransformerBackend.encode()` →
`VectorStore.upsert()` with `_metadata_for()` → at request time,
`RecommendationEngine.semantic_scores()` → `VectorMatch.similarity` → the 0.35
term in the blend.

### Trace 5 — Why two cohorts of one course don't both appear

`course_family_key()` on each title → `group_by_family()` buckets them →
`prefer=lambda item: item.score` picks the representative →
`RecommendationResult.alternates[course_id]` holds the rest →
`views.py` serialises them as `other_cohorts` → the card shows an "other
cohorts" affordance.

Then read `tests/test_recommender.py::TestCohortDeduplication` for the pairs
that must merge and the pairs that must **not**.

### Trace 6 — What a nightly sync actually costs

Start at `run_scheduler.py::job_sync()` and count the requests:

- 3 capability probes
- ~1 page of categories, 1 of tags
- N product pages (N = courses modified since the watermark, not 266)
- N rendered pages (many returning 304)
- N media lookups
- 1 cheap `_fields=id` full sweep for deletion detection

then note how many of those courses reach a database write at all
(`report.unchanged` vs `report.updated`) and how many reach the embedder
(`Course.embedding_hash` unchanged → skipped). Compare against
`SyncRun.http_requests` and `bytes_downloaded` on the `/admin/sync` screen.

---

## A note on what is *not* finished

Being straight about the state of things, in the project's own words:

1. **The admin area has no automated tests.** The tests cover the engine, the
   extractors, the planner, free text and the public API; the admin surface was
   verified by hand. The `courses__` vs
   `course__` reverse-accessor bug in `analytics.py` — which threw a `FieldError`
   on every insights request — is the reminder of why that gap matters.
2. **Popularity is cold on a new deployment.** Until real clicks and feedback
   accumulate, the 0.10 popularity term contributes almost nothing, and the
   ranking is effectively 0.35/0.25/0.30 across three signals.
3. **The skill graph is hand-maintained.** A new kind of course the graph doesn't
   know is still recommended, but it won't appear in a roadmap until a skill for
   it is added to `curriculum.py`.
4. **Free text is read by rules.** Unusual phrasing can be missed. That is why
   every reading is shown back to the visitor with its evidence.

(Course detail pages used to 404 for most courses because of percent-encoded
Persian slugs. That is fixed and covered by a test.)

---

## Quick command reference

```bash
# --- One click (Windows) ---
run.bat                   # needs ENVIRONMENT=local, POSTGRES_PORT=15432 in .env

# --- Docker (production stack) ---
cp .env.example .env      # set DOMAIN, ALLOWED_HOSTS, SECRET_KEY, POSTGRES_PASSWORD, FIRST_ADMIN_PASSWORD
docker compose up -d --build
docker compose exec scheduler python manage.py sync_courses

# --- Local backend ---
cd backend
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install torch --index-url https://download.pytorch.org/whl/cpu   # CPU-only FIRST
pip install -r requirements-dev.txt
python manage.py migrate
python manage.py seed_data          # idempotent
python manage.py runserver

# --- Local frontend ---
cd frontend && npm install && npm run dev     # proxies /api to :8000, no CORS setup

# --- Populate the catalogue ---
cd backend
python manage.py sync_courses       # minutes on a cold database; updates the index
python manage.py reindex --force    # only after changing the embedding model

# --- Tests ---
cd backend && python -m pytest -q             # ~150 tests; test_api.py needs local PostgreSQL
python manage.py evaluate_engine              # ranking + roadmap metrics

# --- Operations ---
python manage.py refresh_popularity
python manage.py prune
python manage.py run_scheduler      # the long-running Docker worker
./scripts/backup-db.sh              # database backup (Docker)
```

Key URLs: web `http://localhost` · API docs `/api/v1/docs` (local only) ·
Django Admin `/django-admin/` · health `/health`.

If recommendations come back empty, check `/health`: `courses_indexed: 0` means
run `reindex`; `vector_store: false` means the index could not be opened at all,
so check that `VECTOR_STORE_PATH` is writable.

---

*Document generated from a full read of the codebase. Every claim here is
traceable to a named file and function — if something reads as surprising, the
source comment usually explains the failure that motivated it.*
