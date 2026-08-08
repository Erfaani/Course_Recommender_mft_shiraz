'use client';

import { AlertTriangle, Database, Loader2, RefreshCw } from 'lucide-react';
import Link from 'next/link';
import { useState } from 'react';
import useSWR from 'swr';

import { SyncStatusBadge } from '@/components/admin/status-badge';
import { Button } from '@/components/ui/button';
import { adminApi, AdminApiError, type SyncRun } from '@/lib/admin-api';
import type { Paged } from '@/lib/api';
import { formatRelativeTime, toPersianDigits } from '@/lib/format';

/**
 * Synchronisation control and history.
 *
 * Polls every 5 seconds while a run is active so progress is visible without a
 * manual refresh, and stops polling once it settles — a full sync takes minutes
 * under the politeness delay, and an idle admin page should not keep hitting the
 * API for no reason.
 */
export default function AdminSyncPage() {
  const [page, setPage] = useState(1);
  const [notice, setNotice] = useState<{ tone: 'ok' | 'error'; text: string } | null>(null);
  const [isTriggering, setTriggering] = useState(false);

  const { data, mutate, isLoading } = useSWR<Paged<SyncRun>>(
    ['admin-sync-runs', page],
    () => adminApi.syncRuns(page),
    {
      refreshInterval: (latest) =>
        latest?.items.some((run) => run.status === 'running') ? 5_000 : 0,
    },
  );

  const isRunning = data?.items.some((run) => run.status === 'running') ?? false;

  const trigger = async (full: boolean) => {
    setTriggering(true);
    setNotice(null);
    try {
      const result = await adminApi.triggerSync(full);
      setNotice({ tone: 'ok', text: result.message });
      await mutate();
    } catch (cause) {
      setNotice({
        tone: 'error',
        text: cause instanceof AdminApiError ? cause.message : 'شروع همگام‌سازی ناموفق بود.',
      });
    } finally {
      setTriggering(false);
    }
  };

  const reindex = async () => {
    setTriggering(true);
    setNotice(null);
    try {
      const result = await adminApi.reindex();
      setNotice({ tone: 'ok', text: result.message });
    } catch (cause) {
      setNotice({
        tone: 'error',
        text: cause instanceof AdminApiError ? cause.message : 'بازسازی نمایه ناموفق بود.',
      });
    } finally {
      setTriggering(false);
    }
  };

  const totalPages = data ? Math.max(1, Math.ceil(data.total / data.page_size)) : 1;

  return (
    <div className="space-y-8">
      <header>
        <h1 className="text-2xl font-bold">همگام‌سازی</h1>
        <p className="mt-1 text-sm text-muted-foreground">
          دریافت دوره‌ها از سایت مجتمع فنی تهران نمایندگی شیراز
        </p>
      </header>

      <section className="surface p-5">
        <h2 className="font-bold">اجرای دستی</h2>
        <p className="mt-2 text-sm leading-relaxed text-muted-foreground">
          همگام‌سازی افزایشی فقط دوره‌های تغییر‌یافته را بررسی می‌کند و سریع‌تر
          است. همگام‌سازی کامل همه دوره‌ها را از نو استخراج می‌کند — بعد از بهبود
          الگوریتم استخراج از این گزینه استفاده کنید.
        </p>

        <div className="mt-5 flex flex-wrap gap-3">
          <Button onClick={() => trigger(false)} disabled={isTriggering || isRunning}>
            {isTriggering ? (
              <Loader2 className="size-4 animate-spin" aria-hidden />
            ) : (
              <RefreshCw className="size-4" aria-hidden />
            )}
            همگام‌سازی افزایشی
          </Button>
          <Button
            variant="outline"
            onClick={() => trigger(true)}
            disabled={isTriggering || isRunning}
          >
            همگام‌سازی کامل
          </Button>
          <Button variant="outline" onClick={reindex} disabled={isTriggering}>
            <Database className="size-4" aria-hidden />
            بازسازی نمایه معنایی
          </Button>
        </div>

        {isRunning && (
          <p className="mt-4 flex items-center gap-2 text-sm text-primary">
            <Loader2 className="size-4 animate-spin" aria-hidden />
            یک همگام‌سازی در حال اجراست. این صفحه به‌طور خودکار به‌روز می‌شود.
          </p>
        )}

        {notice && (
          <p
            role="status"
            className={
              notice.tone === 'ok'
                ? 'mt-4 text-sm text-success'
                : 'mt-4 text-sm text-destructive'
            }
          >
            {notice.text}
          </p>
        )}
      </section>

      <section>
        <h2 className="font-bold">تاریخچه</h2>

        {isLoading && !data ? (
          <div className="mt-4 space-y-3" aria-busy="true">
            {Array.from({ length: 5 }).map((_, index) => (
              <div key={index} className="skeleton h-20" />
            ))}
          </div>
        ) : !data || data.items.length === 0 ? (
          <p className="surface mt-4 p-8 text-center text-sm text-muted-foreground">
            هنوز همگام‌سازی‌ای انجام نشده است.
          </p>
        ) : (
          <>
            <div className="mt-4 space-y-3">
              {data.items.map((run) => (
                <article key={run.id} className="surface p-4">
                  <div className="flex flex-wrap items-center justify-between gap-3">
                    <div className="flex items-center gap-3">
                      <SyncStatusBadge status={run.status} />
                      <span className="text-sm text-muted-foreground">
                        {formatRelativeTime(run.started_at)}
                      </span>
                      <span className="text-xs text-muted-foreground">
                        {run.trigger === 'manual' ? 'دستی' : 'زمان‌بندی‌شده'}
                      </span>
                    </div>
                    <Link
                      href={`/admin/logs?run=${run.id}`}
                      className="text-sm font-medium text-primary hover:underline"
                    >
                      جزئیات
                    </Link>
                  </div>

                  <dl className="mt-3 flex flex-wrap gap-x-5 gap-y-1 text-xs text-muted-foreground">
                    <Metric label="بررسی‌شده" value={run.courses_discovered} />
                    <Metric label="جدید" value={run.courses_created} />
                    <Metric label="به‌روز" value={run.courses_updated} />
                    <Metric label="بی‌تغییر" value={run.courses_unchanged} />
                    {run.courses_deleted > 0 && (
                      <Metric label="حذف‌شده" value={run.courses_deleted} />
                    )}
                    {run.courses_failed > 0 && (
                      <Metric label="خطا" value={run.courses_failed} tone="destructive" />
                    )}
                    <Metric label="درخواست HTTP" value={run.http_requests} />
                    {run.duration_ms !== null && (
                      <div>
                        <dt className="inline">مدت: </dt>
                        <dd className="inline font-medium">
                          {toPersianDigits(Math.round(run.duration_ms / 1000))} ثانیه
                        </dd>
                      </div>
                    )}
                  </dl>

                  {run.error_message && (
                    <p className="mt-3 rounded-lg bg-destructive/10 p-2.5 text-xs text-destructive">
                      {run.error_message}
                    </p>
                  )}

                  {run.warnings.length > 0 && (
                    <details className="mt-3">
                      <summary className="cursor-pointer text-xs font-medium text-warning-foreground">
                        <AlertTriangle className="me-1 inline size-3.5" aria-hidden />
                        {toPersianDigits(run.warnings.length)} هشدار
                      </summary>
                      <ul className="mt-2 space-y-1 text-xs text-muted-foreground">
                        {run.warnings.slice(0, 20).map((warning, index) => (
                          <li key={index} dir="ltr" className="text-start font-mono">
                            {warning}
                          </li>
                        ))}
                      </ul>
                    </details>
                  )}
                </article>
              ))}
            </div>

            {totalPages > 1 && (
              <nav className="mt-6 flex items-center justify-center gap-2">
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
      </section>
    </div>
  );
}

function Metric({
  label,
  value,
  tone,
}: {
  label: string;
  value: number;
  tone?: 'destructive';
}) {
  return (
    <div className={tone === 'destructive' ? 'text-destructive' : undefined}>
      <dt className="inline">{label}: </dt>
      <dd className="inline font-medium tabular-nums">{toPersianDigits(value)}</dd>
    </div>
  );
}
