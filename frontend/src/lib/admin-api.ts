/**
 * Admin API client.
 *
 * Separate from `lib/api.ts` because these calls all require a bearer token and
 * a 401 must trigger a redirect to the login screen. Keeping that behaviour out
 * of the public client means an expired admin session can never break the
 * anonymous wizard.
 */

import type { CourseDetail, DifficultyLevel, DeliveryMode, Paged } from '@/lib/api';

const API_BASE = process.env.NEXT_PUBLIC_API_URL ?? '/api';
const TOKEN_KEY = 'mft.admin_token';
const REFRESH_KEY = 'mft.admin_refresh';

// ------------------------------------------------------------------- types

export interface AdminUser {
  public_id: string;
  email: string;
  full_name: string | null;
  role: 'guest' | 'user' | 'editor' | 'admin';
  is_active: boolean;
}

export interface AnalyticsOverview {
  total_courses: number;
  active_courses: number;
  archived_courses: number;
  courses_missing_price: number;
  courses_missing_duration: number;
  courses_needing_curation: number;
  total_sessions: number;
  completed_sessions: number;
  completion_rate: number;
  total_recommendations: number;
  feedback_positive: number;
  feedback_negative: number;
  /** `null` when nobody has rated anything — distinct from a 0% rate. */
  recommendation_success_rate: number | null;
  last_sync_at: string | null;
  last_sync_status: string | null;
  vector_index_size: number;
}

export interface NamedCount {
  label: string;
  value: string;
  count: number;
  percentage: number;
}

export interface AIInsights {
  most_requested_interests: NamedCount[];
  most_recommended_courses: NamedCount[];
  popular_goals: NamedCount[];
  popular_categories: NamedCount[];
  trending_interests: NamedCount[];
  budget_distribution: NamedCount[];
  level_distribution: NamedCount[];
  /** Interests in demand the catalogue serves poorly. `percentage` = supply count. */
  unmet_demand: NamedCount[];
  drop_off_by_step: NamedCount[];
}

export interface SyncRun {
  id: number;
  strategy: string;
  trigger: string;
  status: 'running' | 'success' | 'partial' | 'failed';
  started_at: string;
  finished_at: string | null;
  duration_ms: number | null;
  courses_discovered: number;
  courses_created: number;
  courses_updated: number;
  courses_unchanged: number;
  courses_deleted: number;
  courses_failed: number;
  http_requests: number;
  warnings: string[];
  error_message: string | null;
}

export interface SyncItemLog {
  id: number;
  course_id: number | null;
  wp_post_id: number | null;
  url: string | null;
  action: string;
  changed_fields: Record<string, { old: unknown; new: unknown }>;
  error_message: string | null;
  source: string | null;
  created_at: string;
}

export interface FeedbackItem {
  id: number;
  kind: 'relevant' | 'not_relevant' | 'enrolled' | 'rating' | 'comment';
  rating: number | null;
  comment: string | null;
  is_reviewed: boolean;
  admin_note: string | null;
  created_at: string;
  course_id: number | null;
  course_title_fa: string | null;
  run_id: string | null;
}

export interface Setting {
  key: string;
  value: unknown;
  default_value: unknown;
  is_overridden: boolean;
  value_type: string;
  description: string;
  updated_at: string | null;
}

export interface CourseUpdatePayload {
  title_fa?: string;
  summary?: string;
  difficulty?: DifficultyLevel;
  delivery_mode?: DeliveryMode;
  duration_hours?: number;
  sessions_count?: number;
  price_toman?: number;
  has_prerequisites?: boolean;
  prerequisites?: string[];
  learning_objectives?: string[];
  instructor_name?: string;
  provides_certificate?: boolean;
  admin_hidden?: boolean;
}

// ----------------------------------------------------------------- storage

const isBrowser = () => typeof window !== 'undefined';

export function getAdminToken(): string | null {
  if (!isBrowser()) return null;
  try {
    return window.localStorage.getItem(TOKEN_KEY);
  } catch {
    return null;
  }
}

export function setAdminTokens(access: string | null, refresh?: string | null): void {
  if (!isBrowser()) return;
  try {
    if (access) window.localStorage.setItem(TOKEN_KEY, access);
    else window.localStorage.removeItem(TOKEN_KEY);
    if (refresh !== undefined) {
      if (refresh) window.localStorage.setItem(REFRESH_KEY, refresh);
      else window.localStorage.removeItem(REFRESH_KEY);
    }
  } catch {
    /* Non-fatal. */
  }
}

function getRefreshToken(): string | null {
  if (!isBrowser()) return null;
  try {
    return window.localStorage.getItem(REFRESH_KEY);
  } catch {
    return null;
  }
}

// ------------------------------------------------------------------ client

export class AdminApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
    this.name = 'AdminApiError';
  }
}

/** Set by the admin shell so a 401 anywhere can bounce to the login screen. */
let onUnauthorized: (() => void) | null = null;

export function setUnauthorizedHandler(handler: (() => void) | null): void {
  onUnauthorized = handler;
}

async function adminRequest<T>(
  path: string,
  options: { method?: string; body?: unknown; retryOn401?: boolean } = {},
): Promise<T> {
  const { method = 'GET', body, retryOn401 = true } = options;
  const token = getAdminToken();

  const headers: Record<string, string> = { Accept: 'application/json' };
  if (token) headers.Authorization = `Bearer ${token}`;
  if (body !== undefined) headers['Content-Type'] = 'application/json';

  let response: Response;
  try {
    response = await fetch(`${API_BASE}${path}`, {
      method,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new AdminApiError('اتصال به سرور برقرار نشد.', 0);
  }

  // An expired access token is recoverable: rotate it once and retry. Without
  // this, an admin gets logged out every 30 minutes mid-task.
  if (response.status === 401 && retryOn401) {
    const refreshed = await tryRefresh();
    if (refreshed) {
      return adminRequest<T>(path, { ...options, retryOn401: false });
    }
    setAdminTokens(null, null);
    onUnauthorized?.();
    throw new AdminApiError('نشست شما منقضی شده است. دوباره وارد شوید.', 401);
  }

  if (response.status === 204) return undefined as T;

  const payload = await response.json().catch(() => null);

  if (!response.ok) {
    const detail =
      payload && typeof payload === 'object' && typeof payload.detail === 'string'
        ? payload.detail
        : 'خطایی رخ داد.';
    throw new AdminApiError(detail, response.status);
  }
  return payload as T;
}

async function tryRefresh(): Promise<boolean> {
  const refresh = getRefreshToken();
  if (!refresh) return false;
  try {
    const response = await fetch(`${API_BASE}/v1/auth/refresh`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ refresh_token: refresh }),
    });
    if (!response.ok) return false;
    const tokens = (await response.json()) as {
      access_token: string;
      refresh_token: string;
    };
    setAdminTokens(tokens.access_token, tokens.refresh_token);
    return true;
  } catch {
    return false;
  }
}

// --------------------------------------------------------------------- api

export const adminApi = {
  async login(email: string, password: string): Promise<AdminUser> {
    const tokens = await adminRequest<{
      access_token: string;
      refresh_token: string;
    }>('/v1/auth/login', {
      method: 'POST',
      body: { email, password },
      retryOn401: false,
    });
    setAdminTokens(tokens.access_token, tokens.refresh_token);
    return adminRequest<AdminUser>('/v1/auth/me');
  },

  async logout(): Promise<void> {
    const refresh = getRefreshToken();
    if (refresh) {
      // Best-effort: revoke server-side, but always clear locally.
      await adminRequest<void>('/v1/auth/logout', {
        method: 'POST',
        body: { refresh_token: refresh },
      }).catch(() => undefined);
    }
    setAdminTokens(null, null);
  },

  me: () => adminRequest<AdminUser>('/v1/auth/me'),

  overview: () => adminRequest<AnalyticsOverview>('/v1/admin/analytics/overview'),

  insights: (days = 30) =>
    adminRequest<AIInsights>(`/v1/admin/analytics/insights?days=${days}`),

  refreshPopularity: () =>
    adminRequest<{ updated: number }>('/v1/admin/analytics/refresh-popularity', {
      method: 'POST',
    }),

  triggerSync: (full: boolean) =>
    adminRequest<{ status: string; message: string }>('/v1/admin/sync', {
      method: 'POST',
      body: { full },
    }),

  reindex: () =>
    adminRequest<{ status: string; message: string }>('/v1/admin/reindex', {
      method: 'POST',
    }),

  syncRuns: (page = 1, pageSize = 20) =>
    adminRequest<Paged<SyncRun>>(
      `/v1/admin/sync/runs?page=${page}&page_size=${pageSize}`,
    ),

  syncRunItems: (runId: number, page = 1, action?: string) => {
    const query = new URLSearchParams({ page: String(page), page_size: '50' });
    if (action) query.set('action', action);
    return adminRequest<Paged<SyncItemLog>>(
      `/v1/admin/sync/runs/${runId}/items?${query}`,
    );
  },

  courses: (params: { page?: number; needsCuration?: boolean } = {}) => {
    const query = new URLSearchParams({
      page: String(params.page ?? 1),
      page_size: '20',
    });
    if (params.needsCuration) query.set('needs_curation', 'true');
    return adminRequest<Paged<CourseDetail>>(`/v1/admin/courses?${query}`);
  },

  updateCourse: (courseId: number, payload: CourseUpdatePayload) =>
    adminRequest<CourseDetail>(`/v1/admin/courses/${courseId}`, {
      method: 'PATCH',
      body: payload,
    }),

  feedback: (
    params: { page?: number; unreviewedOnly?: boolean; hasComment?: boolean } = {},
  ) => {
    const query = new URLSearchParams({
      page: String(params.page ?? 1),
      page_size: '25',
    });
    if (params.unreviewedOnly) query.set('unreviewed_only', 'true');
    if (params.hasComment) query.set('has_comment', 'true');
    return adminRequest<Paged<FeedbackItem>>(`/v1/admin/feedback?${query}`);
  },

  reviewFeedback: (id: number, payload: { is_reviewed: boolean; admin_note?: string }) =>
    adminRequest<FeedbackItem>(`/v1/admin/feedback/${id}`, {
      method: 'PATCH',
      body: payload,
    }),

  settings: () => adminRequest<Setting[]>('/v1/admin/settings'),

  updateSettings: (updates: Array<{ key: string; value: unknown }>) =>
    adminRequest<Setting[]>('/v1/admin/settings', { method: 'PUT', body: updates }),
};
