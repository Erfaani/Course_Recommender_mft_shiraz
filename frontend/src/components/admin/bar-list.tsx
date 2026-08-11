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
    <section className="card p-4 h-100">
      <h2 className="h6 fw-bold mb-0">{title}</h2>
      {description && <p className="mt-1 small text-muted">{description}</p>}

      {items.length === 0 ? (
        <p className="mt-4 small text-muted mb-0">{emptyMessage}</p>
      ) : (
        <ul className="list-unstyled d-flex flex-column gap-3 mt-3 mb-0">
          {items.map((item) => (
            <li key={item.label}>
              <div className="d-flex align-items-baseline justify-content-between gap-3 small">
                <span className="text-truncate">{item.label}</span>
                <span className="flex-shrink-0 fw-semibold text-nowrap">
                  {toPersianDigits(item.count)}
                  {valueLabel && <span className="ms-1 small fw-normal text-muted">{valueLabel}</span>}
                </span>
              </div>
              <div className="mt-1 rounded-pill bg-light overflow-hidden" style={{ height: '0.375rem' }}>
                <div
                  className="h-100 rounded-pill bg-primary"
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
