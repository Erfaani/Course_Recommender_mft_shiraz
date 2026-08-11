import { toPersianDigits } from '@/lib/format';

/** Step progress bar. Fills right-to-left, matching the reading direction. */
export function WizardProgress({ current, total }: { current: number; total: number }) {
  const percent = total > 0 ? (current / total) * 100 : 0;

  return (
    <div>
      <div className="d-flex align-items-baseline justify-content-between small">
        <span className="fw-semibold">
          مرحله {toPersianDigits(current)} از {toPersianDigits(total)}
        </span>
        <span className="text-muted">{toPersianDigits(Math.round(percent))}٪</span>
      </div>
      <div
        className="progress mt-2"
        style={{ height: '0.375rem' }}
        role="progressbar"
        aria-valuenow={current}
        aria-valuemin={1}
        aria-valuemax={total}
        aria-label="پیشرفت پرسشنامه"
      >
        <div
          className="progress-bar"
          style={{ width: `${percent}%`, transition: 'width 0.4s ease' }}
        />
      </div>
    </div>
  );
}
