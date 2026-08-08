'use client';

import {
  AlertTriangle,
  BookOpen,
  ClipboardCheck,
  Database,
  RefreshCw,
  ThumbsUp,
  Users,
} from 'lucide-react';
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
      <div className="grid gap-5 sm:grid-cols-2 lg:grid-cols-4" aria-busy="true">
        {Array.from({ length: 8 }).map((_, index) => (
          <div key={index} className="skeleton h-28" />
        ))}
      </div>
    );
  }

  if (error || !data) {
    return (
      <div className="surface p-8 text-center">
        <p className="text-muted-foreground">بارگذاری آمار ناموفق بود.</p>
        <Button className="mt-4" onClick={() => mutate()}>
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
    <div className="space-y-8">
      <header className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold">داشبورد</h1>
          <p className="mt-1 text-sm text-muted-foreground">
            وضعیت کلی سامانه و کیفیت داده‌های استخراج‌شده
          </p>
        </div>
        <Button variant="outline" size="sm" onClick={() => mutate()}>
          <RefreshCw className="size-4" aria-hidden />
          به‌روزرسانی
        </Button>
      </header>

      {/* --- catalogue ------------------------------------------------- */}
      <section>
        <h2 className="text-sm font-semibold text-muted-foreground">فهرست دوره‌ها</h2>
        <div className="mt-3 grid gap-5 sm:grid-cols-2 lg:grid-cols-4">
          <StatCard label="دوره‌های فعال" value={data.active_courses} icon={BookOpen} />
          <StatCard
            label="برگزار شده (آرشیو)"
            value={data.archived_courses}
            hint="در پیشنهادها نمایش داده نمی‌شود"
          />
          <StatCard
            label="در نمایه معنایی"
            value={data.vector_index_size}
            icon={Database}
            hint={
              data.vector_index_size < data.active_courses
                ? 'کمتر از دوره‌های فعال — بازسازی نمایه لازم است'
                : undefined
            }
            tone={data.vector_index_size < data.active_courses ? 'warning' : 'default'}
          />
          <StatCard label="کل دوره‌ها" value={data.total_courses} />
        </div>
      </section>

      {/* --- data quality: the actionable section ---------------------- */}
      <section>
        <h2 className="text-sm font-semibold text-muted-foreground">کیفیت داده</h2>
        <div className="mt-3 grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
          <StatCard
            label="نیازمند بازبینی"
            value={data.courses_needing_curation}
            icon={ClipboardCheck}
            tone={curationShare > 50 ? 'warning' : 'default'}
            hint={`${formatPercent(curationShare)} از دوره‌های فعال`}
          />
          <StatCard
            label="بدون قیمت"
            value={data.courses_missing_price}
            icon={AlertTriangle}
            tone={data.courses_missing_price > 0 ? 'warning' : 'success'}
          />
          <StatCard
            label="بدون مدت دوره"
            value={data.courses_missing_duration}
            hint="سایت آموزشگاه معمولاً مدت دوره را منتشر نمی‌کند"
          />
        </div>

        {data.courses_needing_curation > 0 && (
          <div className="surface mt-4 flex flex-wrap items-center justify-between gap-3 p-4">
            <p className="text-sm">
              {toPersianDigits(data.courses_needing_curation)} دوره اطلاعات ناقص
              دارند. تکمیل آن‌ها دقت پیشنهادها را بالا می‌برد.
            </p>
            <Button asChild size="sm">
              <Link href="/admin/courses?needs_curation=true">
                مشاهده صف بازبینی
              </Link>
            </Button>
          </div>
        )}
      </section>

      {/* --- usage ----------------------------------------------------- */}
      <section>
        <h2 className="text-sm font-semibold text-muted-foreground">استفاده کاربران</h2>
        <div className="mt-3 grid gap-5 sm:grid-cols-2 lg:grid-cols-4">
          <StatCard label="کل نشست‌ها" value={data.total_sessions} icon={Users} />
          <StatCard
            label="پرسشنامه‌های کامل"
            value={data.completed_sessions}
            hint={`نرخ تکمیل ${formatPercent(data.completion_rate * 100)}`}
          />
          <StatCard label="پیشنهادهای تولیدشده" value={data.total_recommendations} />
          <StatCard
            label="نرخ رضایت"
            value={
              data.recommendation_success_rate === null
                ? null
                : formatPercent(data.recommendation_success_rate * 100)
            }
            icon={ThumbsUp}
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
      </section>

      {/* --- last sync ------------------------------------------------- */}
      <section className="surface p-5">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <h2 className="font-bold">آخرین همگام‌سازی</h2>
            <p className="mt-1 text-sm text-muted-foreground">
              {data.last_sync_at
                ? formatRelativeTime(data.last_sync_at)
                : 'تا کنون همگام‌سازی انجام نشده است'}
            </p>
          </div>
          <div className="flex items-center gap-3">
            {data.last_sync_status && <SyncStatusBadge status={data.last_sync_status} />}
            <Button asChild size="sm" variant="outline">
              <Link href="/admin/sync">مدیریت همگام‌سازی</Link>
            </Button>
          </div>
        </div>
      </section>
    </div>
  );
}
