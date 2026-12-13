# API Reference

Base path: `/api/v1`, served by Django + Django REST Framework. Interactive
OpenAPI (drf-spectacular / Swagger UI) is served at `/api/v1/docs` in the
`local` environment only (it is disabled in staging and production) — the
same restriction the previous FastAPI build's `/docs` had.

All error responses carry a Persian `detail` string that is safe to display
to an end user, normalised by a shared exception handler
(`common/exceptions.py`) regardless of which DRF exception raised it.
Internal details are logged, never returned. Field-level validation errors
are additionally available under `errors` (`{"field": ["message", ...]}`)
for a client that wants to highlight a specific input.

## Contents

- [Conventions](#conventions)
- [Public: wizard](#public-wizard)
- [Public: catalogue](#public-catalogue)
- [Authentication](#authentication)
- [Admin: synchronisation](#admin-synchronisation)
- [Admin: curation](#admin-curation)
- [Admin: analytics](#admin-analytics)
- [Admin: feedback and settings](#admin-feedback-and-settings)
- [Meta](#meta)

---

## Conventions

### Identifying a visitor

The wizard works without an account. A session is identified by the
`X-Session-Id` header:

```http
X-Session-Id: 3f9a1c7e-5b2d-4e8a-9f01-2c6d8e4b7a35
```

`POST /v1/sessions` returns an id; the client stores it and sends it on every
subsequent request. Omitting it creates a new session.

### Authentication

Admin endpoints require a bearer token:

```http
Authorization: Bearer eyJhbGciOiJIUzI1NiIs...
```

Access tokens last 30 minutes by default. Rotate with `POST /v1/auth/refresh`.

### Nullability

**Any course field may be `null`.** The upstream site publishes duration for ~7%
of courses, delivery mode for ~67%, prerequisites for ~40%. A `null` means
*unknown*, never zero or false. Clients must omit the field rather than render a
placeholder value — see [`wordpress-integration.md`](wordpress-integration.md).

`has_prerequisites` is deliberately **tri-state**:

| Value | Meaning |
|---|---|
| `true` | The page lists prerequisites |
| `false` | The page explicitly states none are required |
| `null` | The page says nothing |

### Money

Prices are integers in Iranian Toman. `sale_price_toman` is what a student
actually pays when present; fall back to `price_toman`.

### Pagination

```json
{ "items": [], "total": 266, "page": 1, "page_size": 20 }
```

### Status codes

| Code | Meaning |
|---|---|
| 200 / 201 / 202 / 204 | Success (202 = accepted for background processing) |
| 401 | Missing, invalid or expired token |
| 403 | Authenticated but insufficient role, or session id mismatch |
| 404 | Not found |
| 409 | Conflict (e.g. a sync is already running) |
| 400 | Validation failure (DRF's convention — the previous FastAPI build used `422`; the response shape, `{"detail": "...", "errors": {...}}`, is unchanged either way) |
| 422 | `POST /v1/recommendations` only: the answers and text say nothing about what the visitor wants (no subject, goal or level, and text under four words). `detail` is a Persian prompt to add more |
| 413 | Request body over 1 MB (nginx) |
| 429 | Rate limited, by nginx per address and by Django per endpoint. Body: `{"detail": "..."}` in Persian |

---

## Public: wizard

### `GET /v1/questionnaire`

The wizard definition. Read from the database, so questions can be added or
reworded without a deploy — clients must render whatever they receive rather than
hardcoding steps.

```json
{
  "questions": [
    {
      "key": "goal",
      "type": "single_choice",
      "text_fa": "هدف شما چیست؟",
      "helper_text_fa": "مهم‌ترین دلیل شما برای شرکت در یک دوره آموزشی چیست؟",
      "icon": "target",
      "display_order": 1,
      "is_required": true,
      "min_selections": 1,
      "max_selections": 1,
      "visible_when": {},
      "options": [
        {
          "value": "find_job",
          "label_fa": "پیدا کردن شغل",
          "description_fa": "می‌خواهم مهارتی یاد بگیرم که به استخدام من کمک کند.",
          "icon": "briefcase"
        }
      ]
    }
  ],
  "total_steps": 7
}
```

`type` is one of `single_choice`, `multi_choice`, `scale`, `free_text`.

`visible_when` is an optional branching predicate. When non-empty:

```json
{ "question_key": "goal", "operator": "not_in", "values": ["personal_interest"] }
```

Operators: `in`, `not_in`, `answered`. An unrecognised operator should be treated
as "always visible" — dropping the question would lose data.

### `POST /v1/sessions`

Start or resume a session. Idempotent: sending an existing `X-Session-Id` resumes
it and returns the answers already recorded.

```json
{
  "session_id": "3f9a1c7e-5b2d-4e8a-9f01-2c6d8e4b7a35",
  "answers": { "goal": ["find_job"], "current_level": ["beginner"] },
  "furthest_step": 2
}
```

### `POST /v1/answers`

Record answers. Append-only — re-answering inserts a new revision rather than
mutating the old row, which keeps answer-change analytics honest.

```json
{
  "session_id": "3f9a1c7e-...",
  "answers": [
    { "question_key": "interests",
      "selected_values": ["programming", "artificial_intelligence"],
      "time_spent_ms": 8400 }
  ]
}
```

Free text goes in `free_text`, only for questions of type `free_text` (today
`about_you`, optional):

```json
{ "question_key": "about_you", "selected_values": [],
  "free_text": "پایتون بلدم و می‌خواهم هوش مصنوعی یاد بگیرم. هفته‌ای ۴ ساعت وقت دارم." }
```

`free_text` is at most 1000 characters. Markup, control characters, e-mail
addresses and long digit runs (phone, card and national-id numbers) are removed
before it is stored.

`400` if `question_key` does not match an active question, if a selected value is
not one of that question's active options, or if more values are sent than the
question allows. `POST /v1/sessions` and resumed sessions return the stored text
in a separate `free_text` object (`{"about_you": "..."}`), next to `answers`.

### `POST /v1/recommendations`

Generate recommendations. `403` if `session_id` does not match the `X-Session-Id`
header.

```json
{ "session_id": "3f9a1c7e-...", "top_n": 5, "include_learning_path": true }
```

Response:

```json
{
  "run_id": "8c1e0b44-...",
  "items": [
    {
      "rank": 1,
      "match_percent": 87,
      "course": { "id": 142, "title_fa": "حسابداری جامع ویژه بازار کار – گروه 64", "price_toman": 20700000, "sale_price_toman": 19665000, "duration_hours": null, "difficulty": "intermediate", "difficulty_label_fa": "متوسط", "delivery_mode": "in_person", "delivery_label_fa": "حضوری", "provides_certificate": true },
      "reasons": [
        { "code": "interest_match", "polarity": "positive",
          "text_fa": "با حوزه‌های مورد علاقه شما همخوانی دارد.",
          "detail": { "interests": ["accounting"] } },
        { "code": "budget_fit", "polarity": "positive",
          "text_fa": "در بودجه شما قرار می‌گیرد.",
          "detail": { "price": 19665000, "ceiling": 20000000 } }
      ],
      "explanation_fa": "با حوزه‌های مورد علاقه شما همخوانی دارد.\nدر بودجه شما قرار می‌گیرد.",
      "signals": { "semantic": 0.782, "content": 0.75, "rule": 0.89, "popularity": 0.1 },
      "other_cohorts": [ { "id": 143, "title_fa": "حسابداری جامع ویژه بازار کار – گروه 72" } ]
    }
  ],
  "learning_paths": [
    {
      "title_fa": "مسیر یادگیری برنامه‌نویسی",
      "summary_fa": "...",
      "interest": "programming",
      "start_level_fa": "...",
      "target_fa": "...",
      "progression_fa": "...",
      "weekly_plan_fa": "...",
      "notes_fa": ["..."],
      "disclaimer_fa": "...",
      "total_hours": null,
      "total_cost_toman": 9000000,
      "estimated_weeks": null,
      "phases": [
        { "number": 1, "title_fa": "...", "objective_fa": "...",
          "outcomes_fa": ["..."], "pacing_fa": "..." }
      ],
      "steps": [
        { "step_number": 1, "phase_number": 1, "title_fa": "...", "skill_fa": "پایتون",
          "rationale_fa": "...", "estimated_hours": null, "is_optional": false,
          "over_budget": false, "shared_with_fa": null,
          "requirements": [ { "name_fa": "...", "status": "in_path", "step_number": null, "published": true } ],
          "alternatives": [ { } ],
          "course": { } }
      ],
      "gaps": [ { "name_fa": "...", "reason_fa": "...", "kind": "prerequisite" } ],
      "assumed_skills": [ { "name_fa": "HTML و CSS", "basis": "stated", "course": null } ],
      "next_courses": [ { } ],
      "bundles": [ { } ]
    }
  ],
  "interpretation": [
    { "field": "weekly_time", "label_fa": "...", "value_fa": "...", "applied": true,
      "evidence": "هفته‌ای ۴ ساعت وقت دارم", "note_fa": null }
  ],
  "profile_completeness": 1.0,
  "used_fallback": false,
  "filtered_out_count": 231,
  "total_candidates": 266,
  "generated_at": "2026-07-30T09:14:22Z"
}
```

Fields worth understanding:

| Field | Why it matters |
|---|---|
| `items: []` | A real outcome, not an error. Weak matches are **withheld** rather than padded. Use `filtered_out_count` to explain why. |
| `used_fallback` | Hard filters eliminated everything, so budget was relaxed once. Surface this — some results may exceed the stated budget. |
| `profile_completeness` | 0–1. Below ~0.7, tell the user that completing the questionnaire improves accuracy. |
| `other_cohorts` | Other intakes of the same course, collapsed by de-duplication. |
| `estimated_weeks: null` | Too few steps have a published duration to project honestly. Omit it; do not compute your own. |
| `match_percent` | A relative score within this result list, not a probability of success. Show it as a score. |
| `learning_paths` | Up to four roadmaps, one per interest. Every `course` is an active catalogue course; nothing is invented. |
| `steps[].requirements[].status` | `in_path` (an earlier step teaches it), `known` (the visitor said so), `assumed` (implied by their level), `missing` (no course teaches it; also listed in `gaps`). |
| `gaps` | Something the roadmap needs that no active course covers. Shown to the visitor rather than filled with a guess. |
| `phases[].outcomes_fa` | Quoted from the course pages of that phase. Empty when the pages publish none. |
| `interpretation` | What was read from the free text, whether it was applied, and the visitor's own words as evidence. A ticked answer wins over a conflicting figure in the text unless the text says it corrects the answer. |
| `signals` | Per-signal breakdown, for transparency and debugging. |

`reasons[].code` is stable and machine-readable; `text_fa` is rendered
server-side so every client shows identical wording. `polarity: "negative"`
entries are caveats and should be displayed, not hidden.

Reason codes: `level_match`, `level_stretch`, `level_too_advanced`, `budget_fit`,
`budget_comfortable`, `budget_over`, `interest_match`, `no_prerequisites`,
`delivery_match`, `certificate_offered`, `career_relevant`, `popular_choice`,
`on_sale`, `time_fit`, `semantic_similarity`.

### `POST /v1/feedback` → `204`

```json
{ "run_id": "8c1e0b44-...", "course_id": 142, "kind": "relevant" }
```

`kind`: `relevant`, `not_relevant`, `enrolled`, `rating`, `comment`. Include
`rating` (1–5) or `comment` where applicable. This is the platform's only
ground-truth signal and feeds the popularity component.

### `POST /v1/events` → `204`

Fire-and-forget engagement tracking. Never surface a failure to the user.

```json
{ "course_id": 142, "event_type": "outbound_click", "context": { "rank": 1 } }
```

`event_type`: `impression`, `detail_view`, `outbound_click`, `wizard_start`, …

---

## Public: catalogue

### `GET /v1/courses`

| Query | Notes |
|---|---|
| `page`, `page_size` | `page_size` ≤ 100 |
| `q` | Normalised before matching, so Persian/Arabic character variants and digit scripts all match |
| `category` | Slug (encoded or decoded form) |
| `difficulty` | `none`, `beginner`, `intermediate`, `advanced` |
| `delivery_mode` | `in_person`, `online`, `hybrid`, `unknown` |
| `max_price` | Toman. **Courses with a `null` price are included** — unknown is not "too expensive" |
| `sort` | `newest`, `popular`, `price_asc`, `price_desc` |

### `GET /v1/courses/featured?limit=8`

Ordered by popularity, then by completeness of extracted metadata — a course with
a real duration and objectives presents far better on a card.

### `GET /v1/courses/{slug}`

Full detail: `learning_objectives`, `prerequisites`, `target_audience`,
`categories`, `skills`, `schedules`, `gallery`.

### `GET /v1/tracks`

Learning tracks the current catalogue can actually serve, for the homepage. A
track is listed only when active courses cover at least two of its steps and at
least two thirds of them. Cached for ten minutes.

```json
[ { "id": "accounting", "interest": "accounting", "title_fa": "...",
    "steps": [ { "skill_fa": "...", "aim_fa": "...", "course_count": 3 } ],
    "covered_steps": 5, "course_count": 11 } ]
```

### `GET /v1/categories`

Subject-bearing categories only. The catch-all «دوره ها» and the archive bucket
«دوره های برگزاره شده» are excluded — they carry no subject meaning.

---

## Authentication

| Endpoint | Notes |
|---|---|
| `POST /v1/auth/register` | Accepts `session_id` to claim an anonymous wizard session, preserving answers |
| `POST /v1/auth/login` | One generic Persian message for all failures, so the endpoint cannot enumerate accounts. Locks for 15 min after 8 failures |
| `POST /v1/auth/refresh` | Single-use rotation. Replaying a rotated token **revokes the whole chain** |
| `POST /v1/auth/logout` | Revokes one refresh token |
| `GET /v1/auth/me` | Current profile |

```json
{ "access_token": "eyJ...", "refresh_token": "kR7x...", "token_type": "bearer", "expires_in": 1800 }
```

---

## Admin: synchronisation

Requires `admin` unless noted. `editor` may read.

### `POST /v1/admin/sync` → `202`

```json
{ "full": false }
```

`full: true` re-examines every course, ignoring the incremental watermark — use
after improving extraction logic. `409` if a run is already in progress:
concurrent syncs would race on the same rows.

Returns immediately because a full sync takes minutes under the politeness delay.

### `GET /v1/admin/sync/runs` *(editor)*

```json
{ "items": [ {
  "id": 12, "strategy": "wp_rest", "trigger": "scheduled", "status": "success",
  "started_at": "2026-07-30T03:00:00Z", "duration_ms": 184300,
  "courses_discovered": 266, "courses_created": 2, "courses_updated": 7,
  "courses_unchanged": 257, "courses_deleted": 0, "courses_failed": 0,
  "http_requests": 281,
  "warnings": ["8712:price_not_found", "wc/store/v1/products returned HTTP 500; prices will be scraped"]
} ] }
```

`courses_unchanged` is the metric proving work avoidance is effective.

### `GET /v1/admin/sync/runs/{id}` *(editor)* · `GET /v1/admin/sync/runs/{id}/items` *(editor)*

Per-course outcomes. Filter with `?action=created|updated|deleted|failed`. Each
item carries a column-level diff:

```json
{ "action": "updated", "wp_post_id": 8712,
  "changed_fields": { "price_toman": { "old": "5850000", "new": "6100000" } } }
```

Only notable outcomes are logged — unchanged courses are counted on the run — so
this table stays small enough to retain for months.

### `POST /v1/admin/reindex` → `202`

Rebuild the vector index. **Required after changing `EMBEDDING_MODEL`**: vectors
from different models are not comparable, so a stale index silently degrades every
recommendation.

---

## Admin: curation

### `GET /v1/admin/courses` *(editor)*

`?needs_curation=true` returns courses whose extraction is incomplete — missing
price, missing duration, or a difficulty that was defaulted rather than evidenced
— worst-first. This is the work queue.

### `PATCH /v1/admin/courses/{id}` *(editor)*

```json
{ "duration_hours": 60, "difficulty": "intermediate", "has_prerequisites": false }
```

**Every field set here is added to `curated_fields` and is thereafter never
overwritten by synchronisation.** Send only what actually changed — an unchanged
field should not be frozen against future syncs for no reason.

`admin_hidden` is the exception: it is platform state, not extracted data, so it
is not marked curated.

---

## Admin: analytics

### `GET /v1/admin/analytics/overview` *(editor)*

```json
{
  "total_courses": 266, "active_courses": 132, "archived_courses": 134,
  "courses_missing_price": 0, "courses_missing_duration": 123,
  "courses_needing_curation": 128,
  "total_sessions": 412, "completed_sessions": 287, "completion_rate": 0.6966,
  "total_recommendations": 287,
  "feedback_positive": 96, "feedback_negative": 21,
  "recommendation_success_rate": 0.8205,
  "last_sync_at": "2026-07-30T03:00:00Z", "last_sync_status": "success",
  "vector_index_size": 132
}
```

`recommendation_success_rate` is `null` when nobody has rated anything — distinct
from a measured 0%. Render `null` as «—», never as zero.

`vector_index_size` below `active_courses` means the index is stale; run reindex.

### `GET /v1/admin/analytics/insights?days=30` *(editor)*

Every figure is computed from stored facts. Nothing is estimated.

| Field | Contents |
|---|---|
| `most_requested_interests` | From questionnaire answers |
| `most_recommended_courses` | From recommendation items |
| `popular_goals`, `popular_categories` | Distributions |
| `trending_interests` | *Growth* between the two halves of the window — rising only |
| `budget_distribution`, `level_distribution` | Distributions |
| **`unmet_demand`** | Interests in demand the catalogue serves poorly. `percentage` carries the **supply count**, not a percentage. The most commercially actionable output — effectively a list of courses worth creating |
| `drop_off_by_step` | Where users abandon the wizard |

### `POST /v1/admin/analytics/refresh-popularity`

Recompute popularity priors from engagement.

---

## Admin: feedback and settings

### `GET /v1/admin/feedback` *(editor)*

`?unreviewed_only=true` for the moderation queue; `?has_comment=true` for
feedback carrying free text — a bare thumbs-down is a metric, not a message.

### `PATCH /v1/admin/feedback/{id}` *(editor)*

```json
{ "is_reviewed": true, "admin_note": "پیشنهاد نامناسب بود؛ وزن بودجه بررسی شود." }
```

### `GET /v1/admin/settings` · `PUT /v1/admin/settings`

An allow-list, not free-form key/value writes — otherwise this would be an
arbitrary-configuration-write primitive. Secrets are absent by design and stay in
the environment.

```json
[{ "key": "weight_semantic", "value": 0.35, "default_value": 0.35,
   "is_overridden": false, "value_type": "number",
   "description": "وزن شباهت معنایی", "updated_at": null }]
```

`PUT` takes an array and applies it as a batch:

```json
[{ "key": "weight_semantic", "value": 0.4 }, { "key": "weight_rule", "value": 0.25 }]
```

Batching is required for the four ranking weights: they must sum to exactly 1.0,
and changing them one at a time would necessarily pass through invalid states.
`400` with a Persian message otherwise. A malformed `sync_schedule_cron` is
parsed and rejected here rather than silently stopping all synchronisation.

---

## Meta

### `GET /v1/labels`

Persian labels for every enum, so a client can stay in sync at runtime instead of
duplicating the mapping.

```json
{ "difficulty": { "none": "بدون تجربه", "beginner": "مبتدی",
                  "intermediate": "متوسط", "advanced": "پیشرفته" },
  "delivery_mode": { "unknown": "اعلام‌نشده" } }
```

### `GET /health`

Unversioned, outside `/api/v1`, and never rate-limited.

```json
{ "status": "ok", "version": "1.0.0", "environment": "production",
  "database": true, "vector_store": true,
  "embedding_model": "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2",
  "llm_provider": "local", "courses_active": 132, "courses_indexed": 132 }
```

Dependencies are reported separately. `status` is `degraded` when the database is
unreachable; a cold vector index still returns `ok` because the API remains useful
for browsing. The container health check fails only on database unreachability.
`courses_indexed` well below `courses_active` means the vector index needs
`manage.py reindex`.
