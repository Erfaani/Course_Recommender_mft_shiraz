'use client';

import Link from 'next/link';
import useSWR from 'swr';

import { StatCard } from '@/components/admin/stat-card';
import { SyncStatusBadge } from '@/components/admin/status-badge';
import { Button } from '@/components/ui/button';
import { adminApi, type AnalyticsOverview } from '@/lib/admin-api';
import { formatPercent, formatRelativeTime, toPersianDigits } from '@/lib/format';

/**
 * Admin dashboard.
 *
 * Leads with data-quality counters rather than vanity metrics. Because the
 * upstream site publishes so little structured data, "how many courses need
 * curation" is the most actionable number an administrator has — it directly
 * predicts recommendation quality.
 */
export default function AdminDashboardPage() {
  const { data, error, isLoading, mutate } = useSWR<AnalyticsOverview>(
    'admin-overview',
    () => adminApi.overview(),
    { refreshInterval: 60_000 },
  );

  if (isLoading) {
    return (
      <div className="row row-cols-1 row-cols-sm-2 row-cols-lg-4 g-3 placeholder-glow" aria-busy="true">
        {Array.from({ length: 8 }).map((_, index) => (
          <div key={index} className="col">
            <span className="placeholder col-12 rounded-3 d-block" style={{ height: '7rem' }} />
          </div>
        ))}
      </div>
    );
  }

  if (error || !data) {
    return (
      <div className="card p-5 text-center">
        <p className="text-muted mb-0">بارگذاری آمار ناموفق بود.</p>
        <Button className="mt-3 mx-auto" onClick={() => mutate()}>
          تلاش دوباره
        </Button>
      </div>
    );
  }

  const curationShare =
    data.active_courses > 0
      ? (data.courses_needing_curation / data.active_courses) * 100
      : 0;

  return (
    <div className="d-flex flex-column gap-4">
      <header className="d-flex flex-wrap align-items-center justify-content-between gap-3">
        <div>
          <h1 className="fs-4 fw-bold mb-0">داشبورد</h1>
          <p className="mt-1 small text-muted mb-0">
            وضعیت کلی سامانه و کیفیت داده‌های استخراج‌شده
          </p>
        </div>
        <Button variant="outline" size="sm" onClick={() => mutate()}>
          <i className="bi bi-arrow-clockwise" aria-hidden />
          به‌روزرسانی
        </Button>
      </header>

      {/* --- catalogue ------------------------------------------------- */}
      <section>
        <h2 className="small fw-semibold text-muted">فهرست دوره‌ها</h2>
        <div className="row row-cols-1 row-cols-sm-2 row-cols-lg-4 g-3 mt-1">
          <div className="col">
            <StatCard label="دوره‌های فعال" value={data.active_courses} icon="bi-book" />
          </div>
          <div className="col">
            <StatCard
              label="برگزار شده (آرشیو)"
              value={data.archived_courses}
              hint="در پیشنهادها نمایش داده نمی‌شود"
            />
          </div>
          <div className="col">
            <StatCard
              label="در نمایه معنایی"
              value={data.vector_index_size}
              icon="bi-database"
              hint={
                data.vector_index_size < data.active_courses
                  ? 'کمتر از دوره‌های فعال — بازسازی نمایه لازم است'
                  : undefined
              }
              tone={data.vector_index_size < data.active_courses ? 'warning' : 'default'}
            />
          </div>
          <div className="col">
            <StatCard label="کل دوره‌ها" value={data.total_courses} />
          </div>
        </div>
      </section>

      {/* --- data quality: the actionable section ---------------------- */}
      <section>
        <h2 className="small fw-semibold text-muted">کیفیت داده</h2>
        <div className="row row-cols-1 row-cols-sm-2 row-cols-lg-3 g-3 mt-1">
          <div className="col">
            <StatCard
              label="نیازمند بازبینی"
              value={data.courses_needing_curation}
              icon="bi-clipboard-check"
              tone={curationShare > 50 ? 'warning' : 'default'}
              hint={`${formatPercent(curationShare)} از دوره‌های فعال`}
            />
          </div>
          <div className="col">
            <StatCard
              label="بدون قیمت"
              value={data.courses_missing_price}
              icon="bi-exclamation-triangle"
              tone={data.courses_missing_price > 0 ? 'warning' : 'success'}
            />
          </div>
          <div className="col">
            <StatCard
              label="بدون مدت دوره"
              value={data.courses_missing_duration}
              hint="سایت آموزشگاه معمولاً مدت دوره را منتشر نمی‌کند"
            />
          </div>
        </div>

        {data.courses_needing_curation > 0 && (
          <div className="card mt-3 p-3 d-flex flex-wrap align-items-center justify-content-between gap-3 flex-row">
            <p className="small mb-0">
              {toPersianDigits(data.courses_needing_curation)} دوره اطلاعات ناقص
              دارند. تکمیل آن‌ها دقت پیشنهادها را بالا می‌برد.
            </p>
            <Link href="/admin/courses?needs_curation=true" className="btn btn-primary btn-sm">
              مشاهده صف بازبینی
            </Link>
          </div>
        )}
      </section>

      {/* --- usage ----------------------------------------------------- */}
      <section>
        <h2 className="small fw-semibold text-muted">استفاده کاربران</h2>
        <div className="row row-cols-1 row-cols-sm-2 row-cols-lg-4 g-3 mt-1">
          <div className="col">
            <StatCard label="کل نشست‌ها" value={data.total_sessions} icon="bi-people" />
          </div>
          <div className="col">
            <StatCard
              label="پرسشنامه‌های کامل"
              value={data.completed_sessions}
              hint={`نرخ تکمیل ${formatPercent(data.completion_rate * 100)}`}
            />
          </div>
          <div className="col">
            <StatCard label="پیشنهادهای تولیدشده" value={data.total_recommendations} />
          </div>
          <div className="col">
            <StatCard
              label="نرخ رضایت"
              value={
                data.recommendation_success_rate === null
                  ? null
                  : formatPercent(data.recommendation_success_rate * 100)
              }
              icon="bi-hand-thumbs-up"
              tone={
                data.recommendation_success_rate === null
                  ? 'default'
                  : data.recommendation_success_rate >= 0.7
                    ? 'success'
                    : 'warning'
              }
              hint={
                data.recommendation_success_rate === null
                  ? 'هنوز بازخوردی ثبت نشده است'
                  : `${toPersianDigits(data.feedback_positive)} مثبت / ${toPersianDigits(data.feedback_negative)} منفی`
              }
            />
          </div>
        </div>
      </section>

      {/* --- last sync ------------------------------------------------- */}
      <section className="card p-4">
        <div className="d-flex flex-wrap align-items-center justify-content-between gap-3">
          <div>
            <h2 className="h6 fw-bold mb-0">آخرین همگام‌سازی</h2>
            <p className="mt-1 small text-muted mb-0">
              {data.last_sync_at
                ? formatRelativeTime(data.last_sync_at)
                : 'تا کنون همگام‌سازی انجام نشده است'}
            </p>
          </div>
          <div className="d-flex align-items-center gap-2">
            {data.last_sync_status && <SyncStatusBadge status={data.last_sync_status} />}
            <Link href="/admin/sync" className="btn btn-outline-primary btn-sm">
              مدیریت همگام‌سازی
            </Link>
          </div>
        </div>
      </section>
    </div>
  );
}
