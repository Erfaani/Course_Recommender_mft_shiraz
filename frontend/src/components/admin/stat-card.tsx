import { cn } from '@/lib/utils';
import { toPersianDigits } from '@/lib/format';

interface StatCardProps {
  label: string;
  value: number | string | null;
  hint?: string;
  icon?: React.ComponentType<{ className?: string }>;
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
export function StatCard({ label, value, hint, icon: Icon, tone = 'default' }: StatCardProps) {
  const toneClass = {
    default: 'text-foreground',
    warning: 'text-warning-foreground',
    success: 'text-success',
    destructive: 'text-destructive',
  }[tone];

  return (
    <div className="surface p-5">
      <div className="flex items-start justify-between gap-3">
        <span className="text-sm text-muted-foreground">{label}</span>
        {Icon && <Icon className="size-4 shrink-0 text-muted-foreground" />}
      </div>
      <p className={cn('mt-2 text-2xl font-bold', toneClass)}>
        {value === null || value === undefined
          ? '—'
          : typeof value === 'number'
            ? toPersianDigits(value.toLocaleString('en-US'))
            : value}
      </p>
      {hint && <p className="mt-1 text-xs text-muted-foreground">{hint}</p>}
    </div>
  );
}
