import { toPersianDigits } from '@/lib/format';
import { cn } from '@/lib/utils';

/**
 * Match-percentage indicator — a plain badge, not a decorative gauge.
 *
 * "Do not over-design the recommendation cards" — the brief's words. The
 * percentage and its meaning need to be legible at a glance, nothing more.
 */
export function MatchRing({ percent }: { percent: number }) {
  const clamped = Math.max(0, Math.min(100, Math.round(percent)));
  const tone = clamped >= 80 ? 'text-bg-success' : clamped >= 60 ? 'text-bg-primary' : 'text-bg-warning';

  return (
    <span className={cn('badge match-badge fs-6 fw-semibold', tone)}>
      <i className="bi bi-star-fill me-1" aria-hidden />
      {toPersianDigits(clamped)}٪ تطابق
    </span>
  );
}
