import { cn } from '@/lib/utils';
import { toPersianDigits } from '@/lib/format';

interface StatCardProps {
  label: string;
  value: number | string | null;
  hint?: string;
  icon?: string;
  /** Draws attention to a number that represents work outstanding. */
  tone?: 'default' | 'warning' | 'success' | 'destructive';
}

/**
 * A single headline metric.
 *
 * A `null` value renders as «—», not «۰»: "no data yet" and "measured zero" are
 * different facts, and conflating them would misreport a brand-new deployment as
 * having a 0% success rate.
 */
export function StatCard({ label, value, hint, icon, tone = 'default' }: StatCardProps) {
  const toneClass = {
    default: 'text-body',
    warning: 'text-warning-emphasis',
    success: 'text-success',
    destructive: 'text-danger',
  }[tone];

  return (
    <div className="card h-100 p-3">
      <div className="d-flex align-items-start justify-content-between gap-2">
        <span className="small text-muted">{label}</span>
        {icon && <i className={cn('bi', icon, 'text-muted')} aria-hidden />}
      </div>
      <p className={cn('mt-2 fs-4 fw-bold mb-0', toneClass)}>
        {value === null || value === undefined
          ? '—'
          : typeof value === 'number'
            ? toPersianDigits(value.toLocaleString('en-US'))
            : value}
      </p>
      {hint && <p className="mt-1 small text-muted mb-0">{hint}</p>}
    </div>
  );
}
