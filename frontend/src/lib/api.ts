/**
 * Typed API client.
 *
 * Two details carry real weight:
 *
 * 1. **Session persistence.** The wizard must be usable with no account, and a
 *    half-finished questionnaire must survive a page reload. The session id is
 *    kept in `localStorage` and sent as `X-Session-Id` on every request.
 * 2. **Persian error messages.** The backend already returns Persian `detail`
 *    strings, so they are surfaced verbatim rather than replaced with a generic
 *    English fallback.
 */

const API_BASE = process.env.NEXT_PUBLIC_API_URL ?? '/api';
const SESSION_STORAGE_KEY = 'mft.session_id';
const TOKEN_STORAGE_KEY = 'mft.access_token';

// ----------------------------------------------------------------- types

export type DifficultyLevel = 'none' | 'beginner' | 'intermediate' | 'advanced';
export type DeliveryMode = 'in_person' | 'online' | 'hybrid' | 'unknown';
export type QuestionType = 'single_choice' | 'multi_choice' | 'scale' | 'free_text';

export interface QuestionOption {
  value: string;
  label_fa: string;
  description_fa: string | null;
  icon: string | null;
}

export interface Question {
  key: string;
  type: QuestionType;
  text_fa: string;
  helper_text_fa: string | null;
  icon: string | null;
  display_order: number;
  is_required: boolean;
  min_selections: number;
  max_selections: number | null;
  visible_when: Record<string, unknown>;
  options: QuestionOption[];
}

export interface Questionnaire {
  questions: Question[];
  total_steps: number;
}

export interface Category {
  slug: string;
  name_fa: string;
  icon: string | null;
}

/** Every optional field is genuinely nullable — see docs/wordpress-integration.md. */
export interface CourseCard {
  id: number;
  slug: string;
  title_fa: string;
  summary: string | null;
  url: string;
  image_url: string | null;
  price_toman: number | null;
  sale_price_toman: number | null;
  is_free: boolean;
  duration_hours: number | null;
  difficulty: DifficultyLevel;
  difficulty_label_fa: string;
  delivery_mode: DeliveryMode;
  delivery_label_fa: string;
  course_format: string;
  provides_certificate: boolean | null;
  primary_category: Category | null;
}

export interface CourseDetail extends CourseCard {
  description_text: string | null;
  learning_objectives: string[];
  prerequisites: string[];
  target_audience: string[];
  has_prerequisites: boolean | null;
  instructor_name: string | null;
  certificate_name: string | null;
  min_age: number | null;
  max_age: number | null;
  sessions_count: number | null;
  categories: Category[];
  skills: Array<{ slug: string; name_fa: string }>;
  schedules: Array<{
    label: string | null;
    start_date: string | null;
    start_date_jalali: string | null;
    weekdays: number[];
    start_time: string | null;
    end_time: string | null;
    is_open_for_registration: boolean;
  }>;
  gallery: string[];
  status: string;
}

export interface Reason {
  code: string;
  polarity: 'positive' | 'negative';
  text_fa: string;
  detail: Record<string, unknown>;
}

export interface RecommendationItem {
  rank: number;
  match_percent: number;
  course: CourseCard;
  reasons: Reason[];
  explanation_fa: string | null;
  signals: Record<string, number>;
  other_cohorts: CourseCard[];
}

export interface LearningPathStep {
  step_number: number;
  title_fa: string;
  rationale_fa: string | null;
  estimated_hours: number | null;
  is_optional: boolean;
  course: CourseCard | null;
}

export interface LearningPath {
  title_fa: string;
  summary_fa: string | null;
  total_hours: number | null;
  total_cost_toman: number | null;
  /** `null` when too few steps have a published duration to project honestly. */
  estimated_weeks: number | null;
  steps: LearningPathStep[];
}

export interface RecommendationResult {
  run_id: string;
  items: RecommendationItem[];
  /** One roadmap per selected interest — never one path mixing subjects. */
  learning_paths: LearningPath[];
  profile_completeness: number;
  used_fallback: boolean;
  filtered_out_count: number;
  total_candidates: number;
  generated_at: string;
}

export interface SessionState {
  session_id: string;
  answers: Record<string, string[]>;
  furthest_step: number;
}

export interface Paged<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
}

// ------------------------------------------------------------- storage

const isBrowser = () => typeof window !== 'undefined';

export function getSessionId(): string | null {
  if (!isBrowser()) return null;
  try {
    return window.localStorage.getItem(SESSION_STORAGE_KEY);
  } catch {
    // Private-browsing modes can throw on storage access; the wizard still works
    // for the duration of the page, so this must not be fatal.
    return null;
  }
}

export function setSessionId(id: string): void {
  if (!isBrowser()) return;
  try {
    window.localStorage.setItem(SESSION_STORAGE_KEY, id);
  } catch {
    /* Non-fatal: see getSessionId. */
  }
}

export function clearSession(): void {
  if (!isBrowser()) return;
  try {
    window.localStorage.removeItem(SESSION_STORAGE_KEY);
  } catch {
    /* Non-fatal. */
  }
}

export function getAccessToken(): string | null {
  if (!isBrowser()) return null;
  try {
    return window.localStorage.getItem(TOKEN_STORAGE_KEY);
  } catch {
    return null;
  }
}

export function setAccessToken(token: string | null): void {
  if (!isBrowser()) return;
  try {
    if (token) window.localStorage.setItem(TOKEN_STORAGE_KEY, token);
    else window.localStorage.removeItem(TOKEN_STORAGE_KEY);
  } catch {
    /* Non-fatal. */
  }
}

// ---------------------------------------------------------------- client

export class ApiError extends Error {
  constructor(
    /** Persian message, safe to display — the backend localises its details. */
    message: string,
    readonly status: number,
    readonly body?: unknown,
  ) {
    super(message);
    this.name = 'ApiError';
  }

  /** Whether retrying might succeed (network blip, rate limit, server error). */
  get isRetryable(): boolean {
    return this.status === 0 || this.status === 429 || this.status >= 500;
  }
}

interface RequestOptions extends Omit<RequestInit, 'body'> {
  body?: unknown;
  /** Skip attaching the session header (used by auth endpoints). */
  anonymous?: boolean;
}

async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const { body, anonymous, headers, ...rest } = options;

  const finalHeaders: Record<string, string> = {
    Accept: 'application/json',
    ...(headers as Record<string, string> | undefined),
  };
  if (body !== undefined) finalHeaders['Content-Type'] = 'application/json';

  if (!anonymous) {
    const sessionId = getSessionId();
    if (sessionId) finalHeaders['X-Session-Id'] = sessionId;
    const token = getAccessToken();
    if (token) finalHeaders.Authorization = `Bearer ${token}`;
  }

  let response: Response;
  try {
    response = await fetch(`${API_BASE}${path}`, {
      ...rest,
      headers: finalHeaders,
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch (cause) {
    // Status 0 signals a transport failure rather than an HTTP error.
    throw new ApiError('اتصال به سرور برقرار نشد. اتصال اینترنت خود را بررسی کنید.', 0, cause);
  }

  if (response.status === 204) return undefined as T;

  const contentType = response.headers.get('content-type') ?? '';
  const payload = contentType.includes('application/json')
    ? await response.json().catch(() => null)
    : await response.text().catch(() => null);

  if (!response.ok) {
    throw new ApiError(extractMessage(payload, response.status), response.status, payload);
  }
  return payload as T;
}

/**
 * Pull a displayable Persian message out of an error body.
 *
 * The Django backend's exception handler (`common/exceptions.py`) always
 * normalises errors to `{"detail": "<Persian sentence>"}`, with per-field
 * validation errors available separately under `errors` for a form that
 * wants them — unlike the old FastAPI build, `detail` here is never an
 * array of issue objects, so no special-casing for that shape is needed.
 */
function extractMessage(payload: unknown, status: number): string {
  if (payload && typeof payload === 'object' && 'detail' in payload) {
    const detail = (payload as { detail: unknown }).detail;
    if (typeof detail === 'string') return detail;
  }
  if (status === 404) return 'موردی یافت نشد.';
  if (status === 429) return 'تعداد درخواست‌ها زیاد است. کمی بعد تلاش کنید.';
  if (status >= 500) return 'خطای سرور. لطفاً بعداً تلاش کنید.';
  return 'خطایی رخ داد. لطفاً دوباره تلاش کنید.';
}

// ------------------------------------------------------------------- api

export const api = {
  /** Fetch the questionnaire definition (database-driven, so never hardcode it). */
  getQuestionnaire: () => request<Questionnaire>('/v1/questionnaire'),

  /**
   * Start or resume a session.
   *
   * Persists the returned id so a reload resumes rather than restarting, and
   * returns any answers already recorded.
   */
  async startSession(): Promise<SessionState> {
    const state = await request<SessionState>('/v1/sessions', { method: 'POST' });
    setSessionId(state.session_id);
    return state;
  },

  submitAnswers: (
    sessionId: string,
    answers: Array<{
      question_key: string;
      selected_values: string[];
      free_text?: string | null;
      time_spent_ms?: number | null;
    }>,
  ) =>
    request<SessionState>('/v1/answers', {
      method: 'POST',
      body: { session_id: sessionId, answers },
    }),

  getRecommendations: (sessionId: string, options?: { topN?: number }) =>
    request<RecommendationResult>('/v1/recommendations', {
      method: 'POST',
      body: {
        session_id: sessionId,
        top_n: options?.topN,
        include_learning_path: true,
      },
    }),

  sendFeedback: (payload: {
    run_id?: string;
    course_id?: number;
    kind: 'relevant' | 'not_relevant' | 'enrolled' | 'rating' | 'comment';
    rating?: number;
    comment?: string;
  }) => request<void>('/v1/feedback', { method: 'POST', body: payload }),

  /**
   * Record an engagement event.
   *
   * Deliberately fire-and-forget: analytics must never surface an error to the
   * user or block a navigation they asked for.
   */
  trackEvent: (payload: {
    course_id?: number;
    event_type: string;
    context?: Record<string, unknown>;
  }) =>
    request<void>('/v1/events', { method: 'POST', body: payload }).catch(() => undefined),

  listCourses: (params: Record<string, string | number | undefined> = {}) => {
    const query = new URLSearchParams();
    for (const [key, value] of Object.entries(params)) {
      if (value !== undefined && value !== '') query.set(key, String(value));
    }
    const suffix = query.toString();
    return request<Paged<CourseCard>>(`/v1/courses${suffix ? `?${suffix}` : ''}`);
  },

  getFeaturedCourses: (limit = 8) =>
    request<CourseCard[]>(`/v1/courses/featured?limit=${limit}`),

  getCourse: (slug: string) =>
    request<CourseDetail>(`/v1/courses/${encodeURIComponent(slug)}`),

  getCategories: () => request<Category[]>('/v1/categories'),

  getLabels: () => request<Record<string, Record<string, string>>>('/v1/labels'),
};
