import { toPersianDigits } from '@/lib/format';

interface BarListProps {
  title: string;
  description?: string;
  items: Array<{ label: string; count: number; percentage: number }>;
  /** Label for the numeric column; defaults to a plain count. */
  valueLabel?: string;
  emptyMessage?: string;
}

/**
 * Horizontal bar list for a distribution.
 *
 * A bar list rather than a pie or donut: comparing lengths against a shared
 * baseline is far more accurate than comparing angles, and it reads correctly in
 * RTL without mirroring anything, since the bars grow from the inline start.
 */
export function BarList({
  title,
  description,
  items,
  valueLabel,
  emptyMessage = 'داده‌ای برای نمایش وجود ندارد.',
}: BarListProps) {
  const max = Math.max(...items.map((item) => item.count), 1);

  return (
    <section className="surface p-5">
      <h2 className="font-bold">{title}</h2>
      {description && (
        <p className="mt-1 text-xs text-muted-foreground">{description}</p>
      )}

      {items.length === 0 ? (
        <p className="mt-6 text-sm text-muted-foreground">{emptyMessage}</p>
      ) : (
        <ul className="mt-5 space-y-3.5">
          {items.map((item) => (
            <li key={item.label}>
              <div className="flex items-baseline justify-between gap-3 text-sm">
                <span className="min-w-0 truncate">{item.label}</span>
                <span className="shrink-0 font-semibold tabular-nums">
                  {toPersianDigits(item.count)}
                  {valueLabel && (
                    <span className="ms-1 text-xs font-normal text-muted-foreground">
                      {valueLabel}
                    </span>
                  )}
                </span>
              </div>
              <div className="mt-1.5 h-1.5 overflow-hidden rounded-full bg-muted">
                <div
                  className="h-full rounded-full bg-primary"
                  style={{ width: `${(item.count / max) * 100}%` }}
                />
              </div>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
