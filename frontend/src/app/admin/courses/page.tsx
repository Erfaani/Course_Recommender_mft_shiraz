'use client';

import { AlertTriangle, Eye, EyeOff, Loader2, Pencil, Save, X } from 'lucide-react';
import { useSearchParams } from 'next/navigation';
import { Suspense, useState } from 'react';
import useSWR from 'swr';

import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import {
  adminApi,
  AdminApiError,
  type CourseUpdatePayload,
} from '@/lib/admin-api';
import type { CourseDetail, DeliveryMode, DifficultyLevel, Paged } from '@/lib/api';
import { formatPrice, toPersianDigits } from '@/lib/format';

const DIFFICULTIES: Array<{ value: DifficultyLevel; label: string }> = [
  { value: 'none', label: 'بدون تجربه' },
  { value: 'beginner', label: 'مبتدی' },
  { value: 'intermediate', label: 'متوسط' },
  { value: 'advanced', label: 'پیشرفته' },
];

const DELIVERY_MODES: Array<{ value: DeliveryMode; label: string }> = [
  { value: 'in_person', label: 'حضوری' },
  { value: 'online', label: 'آنلاین' },
  { value: 'hybrid', label: 'ترکیبی' },
  { value: 'unknown', label: 'اعلام‌نشده' },
];

/**
 * Course management and curation.
 *
 * This is the highest-leverage admin screen. Because the institute's site
 * publishes so little structured data — duration for ~7% of courses, difficulty
 * evidence for ~53% — filling the gaps here measurably improves recommendation
 * quality.
 *
 * Any field saved is recorded in `Course.curated_fields` server-side and is then
 * **never overwritten by a later synchronisation**. Without that guarantee this
 * screen would be pointless, so the UI states it explicitly.
 */
export default function AdminCoursesPage() {
  // useSearchParams opts a component out of prerendering, so the reader is
  // isolated behind a Suspense boundary.
  return (
    <Suspense fallback={<div className="skeleton h-64" aria-busy="true" />}>
      <AdminCoursesContent />
    </Suspense>
  );
}

function AdminCoursesContent() {
  const searchParams = useSearchParams();
  const [needsCuration, setNeedsCuration] = useState(
    searchParams.get('needs_curation') === 'true',
  );
  const [page, setPage] = useState(1);
  const [editingId, setEditingId] = useState<number | null>(null);

  const { data, isLoading, mutate } = useSWR<Paged<CourseDetail>>(
    ['admin-courses', page, needsCuration],
    () => adminApi.courses({ page, needsCuration }),
  );

  const totalPages = data ? Math.max(1, Math.ceil(data.total / data.page_size)) : 1;

  return (
    <div className="space-y-6">
      <header>
        <h1 className="text-2xl font-bold">مدیریت دوره‌ها</h1>
        <p className="mt-1 text-sm text-muted-foreground">
          اصلاح اطلاعات استخراج‌شده. هر فیلدی که ذخیره کنید در همگام‌سازی‌های بعدی
          بازنویسی نمی‌شود.
        </p>
      </header>

      <div className="surface flex flex-wrap items-center gap-4 p-4">
        <label className="flex items-center gap-2 text-sm">
          <input
            type="checkbox"
            checked={needsCuration}
            onChange={(event) => {
              setNeedsCuration(event.target.checked);
              setPage(1);
            }}
            className="size-4 rounded border-input"
          />
          فقط دوره‌های نیازمند بازبینی
        </label>
        {data && (
          <span className="text-sm text-muted-foreground">
            {toPersianDigits(data.total)} دوره
          </span>
        )}
      </div>

      {isLoading && !data ? (
        <div className="space-y-3" aria-busy="true">
          {Array.from({ length: 6 }).map((_, index) => (
            <div key={index} className="skeleton h-28" />
          ))}
        </div>
      ) : !data || data.items.length === 0 ? (
        <p className="surface p-10 text-center text-sm text-muted-foreground">
          {needsCuration
            ? 'همه دوره‌ها اطلاعات کافی دارند.'
            : 'دوره‌ای یافت نشد. ابتدا همگام‌سازی را اجرا کنید.'}
        </p>
      ) : (
        <>
          <div className="space-y-3">
            {data.items.map((course) =>
              editingId === course.id ? (
                <CourseEditor
                  key={course.id}
                  course={course}
                  onCancel={() => setEditingId(null)}
                  onSaved={async () => {
                    setEditingId(null);
                    await mutate();
                  }}
                />
              ) : (
                <CourseRow
                  key={course.id}
                  course={course}
                  onEdit={() => setEditingId(course.id)}
                />
              ),
            )}
          </div>

          {totalPages > 1 && (
            <nav className="flex items-center justify-center gap-2">
              <Button
                variant="outline"
                size="sm"
                onClick={() => setPage((p) => Math.max(1, p - 1))}
                disabled={page === 1}
              >
                قبلی
              </Button>
              <span className="px-2 text-sm text-muted-foreground">
                {toPersianDigits(page)} از {toPersianDigits(totalPages)}
              </span>
              <Button
                variant="outline"
                size="sm"
                onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
                disabled={page >= totalPages}
              >
                بعدی
              </Button>
            </nav>
          )}
        </>
      )}
    </div>
  );
}

/** Read-only row, highlighting what is missing. */
function CourseRow({ course, onEdit }: { course: CourseDetail; onEdit: () => void }) {
  const gaps: string[] = [];
  if (course.price_toman === null && !course.is_free) gaps.push('قیمت');
  if (course.duration_hours === null) gaps.push('مدت دوره');
  if (course.delivery_mode === 'unknown') gaps.push('شیوه برگزاری');
  if (course.has_prerequisites === null) gaps.push('پیش‌نیاز');

  return (
    <article className="surface p-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <h2 className="font-bold">{course.title_fa}</h2>
            {course.status !== 'active' && (
              <Badge variant="warning">
                {course.status === 'archived' ? 'برگزار شده' : course.status}
              </Badge>
            )}
          </div>
          <dl className="mt-2 flex flex-wrap gap-x-5 gap-y-1 text-xs text-muted-foreground">
            <div>
              <dt className="inline">سطح: </dt>
              <dd className="inline">{course.difficulty_label_fa}</dd>
            </div>
            <div>
              <dt className="inline">قیمت: </dt>
              <dd className="inline">
                {formatPrice(course.sale_price_toman ?? course.price_toman) ?? 'نامشخص'}
              </dd>
            </div>
            <div>
              <dt className="inline">مدت: </dt>
              <dd className="inline">
                {course.duration_hours
                  ? `${toPersianDigits(course.duration_hours)} ساعت`
                  : 'نامشخص'}
              </dd>
            </div>
            <div>
              <dt className="inline">اهداف: </dt>
              <dd className="inline">
                {toPersianDigits(course.learning_objectives.length)}
              </dd>
            </div>
          </dl>

          {gaps.length > 0 && (
            <p className="mt-2 flex items-center gap-1.5 text-xs text-warning-foreground">
              <AlertTriangle className="size-3.5" aria-hidden />
              نامشخص: {gaps.join('، ')}
            </p>
          )}
        </div>

        <Button size="sm" variant="outline" onClick={onEdit}>
          <Pencil className="size-4" aria-hidden />
          ویرایش
        </Button>
      </div>
    </article>
  );
}

/** Inline editor for a single course. */
function CourseEditor({
  course,
  onCancel,
  onSaved,
}: {
  course: CourseDetail;
  onCancel: () => void;
  onSaved: () => void;
}) {
  const [form, setForm] = useState({
    difficulty: course.difficulty,
    delivery_mode: course.delivery_mode,
    duration_hours: course.duration_hours?.toString() ?? '',
    sessions_count: course.sessions_count?.toString() ?? '',
    price_toman: (course.price_toman ?? '').toString(),
    instructor_name: course.instructor_name ?? '',
    has_prerequisites:
      course.has_prerequisites === null ? '' : String(course.has_prerequisites),
    provides_certificate:
      course.provides_certificate === null ? '' : String(course.provides_certificate),
    admin_hidden: false,
  });
  const [error, setError] = useState<string | null>(null);
  const [isSaving, setSaving] = useState(false);

  const save = async () => {
    setSaving(true);
    setError(null);

    // Only send what the administrator actually changed. An unchanged field must
    // not be marked curated, or it would be frozen against future syncs for no
    // reason.
    const payload: CourseUpdatePayload = {};
    if (form.difficulty !== course.difficulty) payload.difficulty = form.difficulty;
    if (form.delivery_mode !== course.delivery_mode) {
      payload.delivery_mode = form.delivery_mode;
    }
    if (form.duration_hours && Number(form.duration_hours) !== course.duration_hours) {
      payload.duration_hours = Number(form.duration_hours);
    }
    if (form.sessions_count && Number(form.sessions_count) !== course.sessions_count) {
      payload.sessions_count = Number(form.sessions_count);
    }
    if (form.price_toman && Number(form.price_toman) !== course.price_toman) {
      payload.price_toman = Number(form.price_toman);
    }
    if (form.instructor_name !== (course.instructor_name ?? '')) {
      payload.instructor_name = form.instructor_name;
    }
    if (
      form.has_prerequisites !== '' &&
      form.has_prerequisites !== String(course.has_prerequisites)
    ) {
      payload.has_prerequisites = form.has_prerequisites === 'true';
    }
    if (
      form.provides_certificate !== '' &&
      form.provides_certificate !== String(course.provides_certificate)
    ) {
      payload.provides_certificate = form.provides_certificate === 'true';
    }

    if (Object.keys(payload).length === 0) {
      onCancel();
      return;
    }

    try {
      await adminApi.updateCourse(course.id, payload);
      onSaved();
    } catch (cause) {
      setError(cause instanceof AdminApiError ? cause.message : 'ذخیره ناموفق بود.');
    } finally {
      setSaving(false);
    }
  };

  const toggleVisibility = async () => {
    setSaving(true);
    try {
      await adminApi.updateCourse(course.id, { admin_hidden: !course.status.includes('hidden') });
      onSaved();
    } catch (cause) {
      setError(cause instanceof AdminApiError ? cause.message : 'تغییر وضعیت ناموفق بود.');
    } finally {
      setSaving(false);
    }
  };

  return (
    <article className="surface border-primary/40 p-4">
      <h2 className="font-bold">{course.title_fa}</h2>

      <div className="mt-4 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        <Field label="سطح">
          <select
            value={form.difficulty}
            onChange={(event) =>
              setForm((f) => ({ ...f, difficulty: event.target.value as DifficultyLevel }))
            }
            className="h-10 w-full rounded-lg border border-input bg-background px-3 text-sm"
          >
            {DIFFICULTIES.map((option) => (
              <option key={option.value} value={option.value}>
                {option.label}
              </option>
            ))}
          </select>
        </Field>

        <Field label="شیوه برگزاری">
          <select
            value={form.delivery_mode}
            onChange={(event) =>
              setForm((f) => ({ ...f, delivery_mode: event.target.value as DeliveryMode }))
            }
            className="h-10 w-full rounded-lg border border-input bg-background px-3 text-sm"
          >
            {DELIVERY_MODES.map((option) => (
              <option key={option.value} value={option.value}>
                {option.label}
              </option>
            ))}
          </select>
        </Field>

        <Field label="مدت (ساعت)" hint="سایت آموزشگاه معمولاً اعلام نمی‌کند">
          <input
            type="number"
            min={1}
            max={2000}
            step="0.5"
            value={form.duration_hours}
            onChange={(event) =>
              setForm((f) => ({ ...f, duration_hours: event.target.value }))
            }
            className="h-10 w-full rounded-lg border border-input bg-background px-3 text-sm"
          />
        </Field>

        <Field label="تعداد جلسات">
          <input
            type="number"
            min={1}
            max={400}
            value={form.sessions_count}
            onChange={(event) =>
              setForm((f) => ({ ...f, sessions_count: event.target.value }))
            }
            className="h-10 w-full rounded-lg border border-input bg-background px-3 text-sm"
          />
        </Field>

        <Field label="قیمت (تومان)">
          <input
            type="number"
            min={0}
            value={form.price_toman}
            onChange={(event) =>
              setForm((f) => ({ ...f, price_toman: event.target.value }))
            }
            className="h-10 w-full rounded-lg border border-input bg-background px-3 text-sm"
          />
        </Field>

        <Field label="مدرس">
          <input
            type="text"
            value={form.instructor_name}
            onChange={(event) =>
              setForm((f) => ({ ...f, instructor_name: event.target.value }))
            }
            className="h-10 w-full rounded-lg border border-input bg-background px-3 text-sm"
          />
        </Field>

        <Field label="پیش‌نیاز دارد؟">
          <select
            value={form.has_prerequisites}
            onChange={(event) =>
              setForm((f) => ({ ...f, has_prerequisites: event.target.value }))
            }
            className="h-10 w-full rounded-lg border border-input bg-background px-3 text-sm"
          >
            <option value="">نامشخص</option>
            <option value="false">ندارد</option>
            <option value="true">دارد</option>
          </select>
        </Field>

        <Field label="گواهی می‌دهد؟">
          <select
            value={form.provides_certificate}
            onChange={(event) =>
              setForm((f) => ({ ...f, provides_certificate: event.target.value }))
            }
            className="h-10 w-full rounded-lg border border-input bg-background px-3 text-sm"
          >
            <option value="">نامشخص</option>
            <option value="true">می‌دهد</option>
            <option value="false">نمی‌دهد</option>
          </select>
        </Field>
      </div>

      {error && (
        <p role="alert" className="mt-3 text-sm text-destructive">
          {error}
        </p>
      )}

      <div className="mt-5 flex flex-wrap items-center gap-2">
        <Button size="sm" onClick={save} disabled={isSaving}>
          {isSaving ? (
            <Loader2 className="size-4 animate-spin" aria-hidden />
          ) : (
            <Save className="size-4" aria-hidden />
          )}
          ذخیره
        </Button>
        <Button size="sm" variant="ghost" onClick={onCancel} disabled={isSaving}>
          <X className="size-4" aria-hidden />
          انصراف
        </Button>
        <Button
          size="sm"
          variant="outline"
          className="ms-auto"
          onClick={toggleVisibility}
          disabled={isSaving}
        >
          {course.status === 'hidden' ? (
            <>
              <Eye className="size-4" aria-hidden />
              نمایش دوباره
            </>
          ) : (
            <>
              <EyeOff className="size-4" aria-hidden />
              پنهان کردن
            </>
          )}
        </Button>
      </div>
    </article>
  );
}

function Field({
  label,
  hint,
  children,
}: {
  label: string;
  hint?: string;
  children: React.ReactNode;
}) {
  return (
    <label className="block">
      <span className="text-xs font-medium">{label}</span>
      {hint && <span className="ms-1 text-xs text-muted-foreground">({hint})</span>}
      <div className="mt-1.5">{children}</div>
    </label>
  );
}
