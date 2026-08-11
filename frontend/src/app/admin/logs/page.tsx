'use client';

import { useSearchParams } from 'next/navigation';
import { Suspense, useState } from 'react';
import useSWR from 'swr';

import { SyncActionBadge } from '@/components/admin/status-badge';
import { Button } from '@/components/ui/button';
import { adminApi, type SyncItemLog, type SyncRun } from '@/lib/admin-api';
import type { Paged } from '@/lib/api';
import { formatRelativeTime, toPersianDigits } from '@/lib/format';

const ACTIONS = [
  { value: '', label: 'همه' },
  { value: 'created', label: 'ایجاد' },
  { value: 'updated', label: 'به‌روزرسانی' },
  { value: 'deleted', label: 'حذف' },
  { value: 'failed', label: 'خطا' },
] as const;

/**
 * System logs: per-course synchronisation outcomes.
 *
 * Only notable outcomes are recorded — unchanged courses are counted on the run,
 * not logged individually — so this is a compact audit trail of what the
 * institute actually changed upstream, retainable for months.
 */
export default function AdminLogsPage() {
  // useSearchParams opts a component out of prerendering, so the reader is
  // isolated behind a Suspense boundary.
  return (
    <Suspense fallback={<div className="placeholder-glow"><span className="placeholder col-12 d-block rounded-3" style={{ height: '16rem' }} /></div>}>
      <AdminLogsContent />
    </Suspense>
  );
}

function AdminLogsContent() {
  const searchParams = useSearchParams();
  const runFromQuery = searchParams.get('run');

  const [selectedRun, setSelectedRun] = useState<number | null>(runFromQuery ? Number(runFromQuery) : null);
  const [action, setAction] = useState('');
  const [page, setPage] = useState(1);

  const { data: runs } = useSWR<Paged<SyncRun>>('admin-sync-runs-for-logs', () => adminApi.syncRuns(1, 30));

  // Default to the newest run so the page is useful without a selection.
  const effectiveRun = selectedRun ?? runs?.items[0]?.id ?? null;

  const { data, isLoading } = useSWR<Paged<SyncItemLog>>(
    effectiveRun ? ['admin-sync-items', effectiveRun, action, page] : null,
    () => adminApi.syncRunItems(effectiveRun!, page, action || undefined),
  );

  const totalPages = data ? Math.max(1, Math.ceil(data.total / data.page_size)) : 1;

  return (
    <div className="d-flex flex-column gap-4">
      <header>
        <h1 className="fs-4 fw-bold mb-0">گزارش‌های سیستم</h1>
        <p className="mt-1 small text-muted mb-0">تغییرات ثبت‌شده برای هر دوره در جریان همگام‌سازی</p>
      </header>

      <div className="card p-3 row row-cols-1 row-cols-sm-2 g-3">
        <label className="d-block col">
          <span className="small fw-medium text-muted">اجرای همگام‌سازی</span>
          <select
            value={effectiveRun ?? ''}
            onChange={(event) => {
              setSelectedRun(Number(event.target.value));
              setPage(1);
            }}
            className="form-select mt-1"
          >
            {(runs?.items ?? []).map((run) => (
              <option key={run.id} value={run.id}>
                #{run.id} — {formatRelativeTime(run.started_at)} ({run.status})
              </option>
            ))}
          </select>
        </label>

        <label className="d-block col">
          <span className="small fw-medium text-muted">نوع تغییر</span>
          <select
            value={action}
            onChange={(event) => {
              setAction(event.target.value);
              setPage(1);
            }}
            className="form-select mt-1"
          >
            {ACTIONS.map((option) => (
              <option key={option.value} value={option.value}>
                {option.label}
              </option>
            ))}
          </select>
        </label>
      </div>

      {isLoading && !data ? (
        <div className="d-flex flex-column gap-2 placeholder-glow" aria-busy="true">
          {Array.from({ length: 8 }).map((_, index) => (
            <span key={index} className="placeholder col-12 d-block rounded-3" style={{ height: '4rem' }} />
          ))}
        </div>
      ) : !data || data.items.length === 0 ? (
        <div className="card p-5 text-center">
          <i className="bi bi-file-text text-muted fs-3 mx-auto" aria-hidden />
          <p className="mt-3 small text-muted mb-0">گزارشی برای این اجرا ثبت نشده است.</p>
        </div>
      ) : (
        <>
          <p className="small text-muted mb-0">{toPersianDigits(data.total)} رکورد</p>

          <div className="d-flex flex-column gap-2">
            {data.items.map((item) => (
              <article key={item.id} className="card p-3">
                <div className="d-flex flex-wrap align-items-center gap-3">
                  <SyncActionBadge action={item.action} />
                  {item.wp_post_id && (
                    <span className="text-muted" style={{ fontSize: '0.75rem' }}>
                      شناسه وردپرس: {toPersianDigits(item.wp_post_id)}
                    </span>
                  )}
                  {item.source && (
                    <span className="text-muted" style={{ fontSize: '0.75rem' }} dir="ltr">
                      {item.source}
                    </span>
                  )}
                  <span className="ms-auto text-muted" style={{ fontSize: '0.75rem' }}>
                    {formatRelativeTime(item.created_at)}
                  </span>
                </div>

                {item.url && (
                  <a
                    href={item.url}
                    target="_blank"
                    rel="noopener noreferrer"
                    dir="ltr"
                    className="d-block text-truncate text-start mt-2"
                    style={{ fontSize: '0.75rem' }}
                  >
                    {decodeURIComponent(item.url)}
                  </a>
                )}

                {/* The column-level diff is the point of this log: it shows
                    exactly what the institute changed. */}
                {Object.keys(item.changed_fields).length > 0 && (
                  <details className="mt-2">
                    <summary className="fw-medium text-primary" style={{ cursor: 'pointer', fontSize: '0.75rem' }}>
                      {toPersianDigits(Object.keys(item.changed_fields).length)} فیلد تغییر کرد
                    </summary>
                    <div className="table-responsive mt-2">
                      <table className="table table-sm mb-0" style={{ fontSize: '0.75rem' }}>
                        <thead className="text-muted">
                          <tr>
                            <th className="text-start">فیلد</th>
                            <th className="text-start">قبل</th>
                            <th className="text-start">بعد</th>
                          </tr>
                        </thead>
                        <tbody>
                          {Object.entries(item.changed_fields).map(([field, change]) => (
                            <tr key={field}>
                              <td className="font-monospace" dir="ltr">
                                {field}
                              </td>
                              <td className="text-muted text-truncate" style={{ maxWidth: '12rem' }}>
                                {String(change.old ?? '—')}
                              </td>
                              <td className="text-truncate" style={{ maxWidth: '12rem' }}>
                                {String(change.new ?? '—')}
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </details>
                )}

                {item.error_message && (
                  <p className="mt-2 mb-0 bg-danger-subtle text-danger-emphasis rounded-2 p-2" style={{ fontSize: '0.75rem' }}>
                    {item.error_message}
                  </p>
                )}
              </article>
            ))}
          </div>

          {totalPages > 1 && (
            <nav className="d-flex align-items-center justify-content-center gap-2">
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
    </div>
  );
}
