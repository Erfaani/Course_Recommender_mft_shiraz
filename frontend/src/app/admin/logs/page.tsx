'use client';

import { ScrollText } from 'lucide-react';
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
    <Suspense fallback={<div className="skeleton h-64" aria-busy="true" />}>
      <AdminLogsContent />
    </Suspense>
  );
}

function AdminLogsContent() {
  const searchParams = useSearchParams();
  const runFromQuery = searchParams.get('run');

  const [selectedRun, setSelectedRun] = useState<number | null>(
    runFromQuery ? Number(runFromQuery) : null,
  );
  const [action, setAction] = useState('');
  const [page, setPage] = useState(1);

  const { data: runs } = useSWR<Paged<SyncRun>>('admin-sync-runs-for-logs', () =>
    adminApi.syncRuns(1, 30),
  );

  // Default to the newest run so the page is useful without a selection.
  const effectiveRun = selectedRun ?? runs?.items[0]?.id ?? null;

  const { data, isLoading } = useSWR<Paged<SyncItemLog>>(
    effectiveRun ? ['admin-sync-items', effectiveRun, action, page] : null,
    () => adminApi.syncRunItems(effectiveRun!, page, action || undefined),
  );

  const totalPages = data ? Math.max(1, Math.ceil(data.total / data.page_size)) : 1;

  return (
    <div className="space-y-6">
      <header>
        <h1 className="text-2xl font-bold">گزارش‌های سیستم</h1>
        <p className="mt-1 text-sm text-muted-foreground">
          تغییرات ثبت‌شده برای هر دوره در جریان همگام‌سازی
        </p>
      </header>

      <div className="surface grid gap-4 p-4 sm:grid-cols-2">
        <label className="block">
          <span className="text-xs font-medium text-muted-foreground">
            اجرای همگام‌سازی
          </span>
          <select
            value={effectiveRun ?? ''}
            onChange={(event) => {
              setSelectedRun(Number(event.target.value));
              setPage(1);
            }}
            className="mt-1.5 h-10 w-full rounded-lg border border-input bg-background px-3 text-sm outline-none focus:border-primary"
          >
            {(runs?.items ?? []).map((run) => (
              <option key={run.id} value={run.id}>
                #{run.id} — {formatRelativeTime(run.started_at)} ({run.status})
              </option>
            ))}
          </select>
        </label>

        <label className="block">
          <span className="text-xs font-medium text-muted-foreground">نوع تغییر</span>
          <select
            value={action}
            onChange={(event) => {
              setAction(event.target.value);
              setPage(1);
            }}
            className="mt-1.5 h-10 w-full rounded-lg border border-input bg-background px-3 text-sm outline-none focus:border-primary"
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
        <div className="space-y-2" aria-busy="true">
          {Array.from({ length: 8 }).map((_, index) => (
            <div key={index} className="skeleton h-16" />
          ))}
        </div>
      ) : !data || data.items.length === 0 ? (
        <div className="surface p-10 text-center">
          <ScrollText className="mx-auto size-8 text-muted-foreground" aria-hidden />
          <p className="mt-4 text-sm text-muted-foreground">
            گزارشی برای این اجرا ثبت نشده است.
          </p>
        </div>
      ) : (
        <>
          <p className="text-sm text-muted-foreground">
            {toPersianDigits(data.total)} رکورد
          </p>

          <div className="space-y-2">
            {data.items.map((item) => (
              <article key={item.id} className="surface p-3.5">
                <div className="flex flex-wrap items-center gap-3">
                  <SyncActionBadge action={item.action} />
                  {item.wp_post_id && (
                    <span className="text-xs text-muted-foreground">
                      شناسه وردپرس: {toPersianDigits(item.wp_post_id)}
                    </span>
                  )}
                  {item.source && (
                    <span className="text-xs text-muted-foreground" dir="ltr">
                      {item.source}
                    </span>
                  )}
                  <span className="ms-auto text-xs text-muted-foreground">
                    {formatRelativeTime(item.created_at)}
                  </span>
                </div>

                {item.url && (
                  <a
                    href={item.url}
                    target="_blank"
                    rel="noopener noreferrer"
                    dir="ltr"
                    className="mt-2 block truncate text-start text-xs text-primary hover:underline"
                  >
                    {decodeURIComponent(item.url)}
                  </a>
                )}

                {/* The column-level diff is the point of this log: it shows
                    exactly what the institute changed. */}
                {Object.keys(item.changed_fields).length > 0 && (
                  <details className="mt-2">
                    <summary className="cursor-pointer text-xs font-medium text-primary">
                      {toPersianDigits(Object.keys(item.changed_fields).length)} فیلد
                      تغییر کرد
                    </summary>
                    <table className="mt-2 w-full text-xs">
                      <thead className="text-muted-foreground">
                        <tr>
                          <th className="p-1 text-start">فیلد</th>
                          <th className="p-1 text-start">قبل</th>
                          <th className="p-1 text-start">بعد</th>
                        </tr>
                      </thead>
                      <tbody>
                        {Object.entries(item.changed_fields).map(([field, change]) => (
                          <tr key={field} className="border-t border-border">
                            <td className="p-1 font-mono" dir="ltr">
                              {field}
                            </td>
                            <td className="max-w-[12rem] truncate p-1 text-muted-foreground">
                              {String(change.old ?? '—')}
                            </td>
                            <td className="max-w-[12rem] truncate p-1">
                              {String(change.new ?? '—')}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </details>
                )}

                {item.error_message && (
                  <p className="mt-2 rounded bg-destructive/10 p-2 text-xs text-destructive">
                    {item.error_message}
                  </p>
                )}
              </article>
            ))}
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
