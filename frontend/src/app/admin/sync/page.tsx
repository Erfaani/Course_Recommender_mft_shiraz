'use client';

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
      refreshInterval: (latest) => (latest?.items.some((run) => run.status === 'running') ? 5_000 : 0),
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
    <div className="d-flex flex-column gap-5">
      <header>
        <h1 className="fs-4 fw-bold mb-0">همگام‌سازی</h1>
        <p className="mt-1 small text-muted mb-0">دریافت دوره‌ها از سایت مجتمع فنی تهران نمایندگی شیراز</p>
      </header>

      <section className="card p-4">
        <h2 className="h6 fw-bold">اجرای دستی</h2>
        <p className="mt-2 small text-muted">
          همگام‌سازی افزایشی فقط دوره‌های تغییر‌یافته را بررسی می‌کند و سریع‌تر
          است. همگام‌سازی کامل همه دوره‌ها را از نو استخراج می‌کند — بعد از بهبود
          الگوریتم استخراج از این گزینه استفاده کنید.
        </p>

        <div className="d-flex flex-wrap gap-2 mt-3">
          <Button onClick={() => trigger(false)} disabled={isTriggering || isRunning}>
            {isTriggering ? (
              <span className="spinner-border spinner-border-sm me-1" aria-hidden />
            ) : (
              <i className="bi bi-arrow-clockwise me-1" aria-hidden />
            )}
            همگام‌سازی افزایشی
          </Button>
          <Button variant="outline" onClick={() => trigger(true)} disabled={isTriggering || isRunning}>
            همگام‌سازی کامل
          </Button>
          <Button variant="outline" onClick={reindex} disabled={isTriggering}>
            <i className="bi bi-database me-1" aria-hidden />
            بازسازی نمایه معنایی
          </Button>
        </div>

        {isRunning && (
          <p className="d-flex align-items-center gap-2 mt-3 mb-0 small text-primary">
            <span className="spinner-border spinner-border-sm" aria-hidden />
            یک همگام‌سازی در حال اجراست. این صفحه به‌طور خودکار به‌روز می‌شود.
          </p>
        )}

        {notice && (
          <p role="status" className={notice.tone === 'ok' ? 'mt-3 mb-0 small text-success' : 'mt-3 mb-0 small text-danger'}>
            {notice.text}
          </p>
        )}
      </section>

      <section>
        <h2 className="h6 fw-bold">تاریخچه</h2>

        {isLoading && !data ? (
          <div className="d-flex flex-column gap-3 mt-3 placeholder-glow" aria-busy="true">
            {Array.from({ length: 5 }).map((_, index) => (
              <span key={index} className="placeholder col-12 d-block rounded-3" style={{ height: '5rem' }} />
            ))}
          </div>
        ) : !data || data.items.length === 0 ? (
          <p className="card mt-3 p-4 text-center small text-muted mb-0">هنوز همگام‌سازی‌ای انجام نشده است.</p>
        ) : (
          <>
            <div className="d-flex flex-column gap-3 mt-3">
              {data.items.map((run) => (
                <article key={run.id} className="card p-3">
                  <div className="d-flex flex-wrap align-items-center justify-content-between gap-3">
                    <div className="d-flex align-items-center gap-3">
                      <SyncStatusBadge status={run.status} />
                      <span className="small text-muted">{formatRelativeTime(run.started_at)}</span>
                      <span className="text-muted" style={{ fontSize: '0.75rem' }}>
                        {run.trigger === 'manual' ? 'دستی' : 'زمان‌بندی‌شده'}
                      </span>
                    </div>
                    <Link href={`/admin/logs?run=${run.id}`} className="small fw-medium">
                      جزئیات
                    </Link>
                  </div>

                  <dl className="d-flex flex-wrap gap-3 mt-2 mb-0 text-muted" style={{ fontSize: '0.75rem' }}>
                    <Metric label="بررسی‌شده" value={run.courses_discovered} />
                    <Metric label="جدید" value={run.courses_created} />
                    <Metric label="به‌روز" value={run.courses_updated} />
                    <Metric label="بی‌تغییر" value={run.courses_unchanged} />
                    {run.courses_deleted > 0 && <Metric label="حذف‌شده" value={run.courses_deleted} />}
                    {run.courses_failed > 0 && <Metric label="خطا" value={run.courses_failed} tone="destructive" />}
                    <Metric label="درخواست HTTP" value={run.http_requests} />
                    {run.duration_ms !== null && (
                      <div>
                        <dt className="d-inline">مدت: </dt>
                        <dd className="d-inline fw-medium">{toPersianDigits(Math.round(run.duration_ms / 1000))} ثانیه</dd>
                      </div>
                    )}
                  </dl>

                  {run.error_message && (
                    <p className="mt-2 mb-0 bg-danger-subtle text-danger-emphasis rounded-2 p-2" style={{ fontSize: '0.75rem' }}>
                      {run.error_message}
                    </p>
                  )}

                  {run.warnings.length > 0 && (
                    <details className="mt-2">
                      <summary className="fw-medium text-warning-emphasis" style={{ cursor: 'pointer', fontSize: '0.75rem' }}>
                        <i className="bi bi-exclamation-triangle me-1" aria-hidden />
                        {toPersianDigits(run.warnings.length)} هشدار
                      </summary>
                      <ul className="list-unstyled mt-2 mb-0 d-flex flex-column gap-1 text-muted" style={{ fontSize: '0.75rem' }}>
                        {run.warnings.slice(0, 20).map((warning, index) => (
                          <li key={index} dir="ltr" className="text-start font-monospace">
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
              <nav className="d-flex align-items-center justify-content-center gap-2 mt-4">
                <Button variant="outline" size="sm" onClick={() => setPage((p) => Math.max(1, p - 1))} disabled={page === 1}>
                  قبلی
                </Button>
                <span className="px-2 small text-muted">
                  {toPersianDigits(page)} از {toPersianDigits(totalPages)}
                </span>
                <Button variant="outline" size="sm" onClick={() => setPage((p) => Math.min(totalPages, p + 1))} disabled={page >= totalPages}>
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

function Metric({ label, value, tone }: { label: string; value: number; tone?: 'destructive' }) {
  return (
    <div className={tone === 'destructive' ? 'text-danger' : undefined}>
      <dt className="d-inline">{label}: </dt>
      <dd className="d-inline fw-medium">{toPersianDigits(value)}</dd>
    </div>
  );
}
