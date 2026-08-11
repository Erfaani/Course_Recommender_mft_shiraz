import { useId } from 'react';

import { Badge } from '@/components/ui/badge';
import type { LearningPath } from '@/lib/api';
import { formatDuration, formatPriceCompact, toPersianDigits } from '@/lib/format';

const STAGE_LABELS = ['مرحله اول', 'مرحله دوم', 'مرحله سوم', 'مرحله چهارم', 'مرحله پنجم'] as const;

/**
 * The personalised learning path, rendered as a vertical timeline.
 *
 * Stage order is pedagogical, not score-ordered — the backend sequences by
 * prerequisite depth and difficulty so a course never appears before its own
 * prerequisite.
 *
 * `estimated_weeks` and `total_cost_toman` render only when the backend supplies
 * them. It returns `null` unless enough steps have a *published* duration or
 * price, because the institute leaves both blank for most courses and a
 * confidently wrong estimate is worse than none.
 */
export function LearningPathTimeline({ path }: { path: LearningPath }) {
  const headingId = useId();
  const totalHours = formatDuration(path.total_hours);
  const totalCost = formatPriceCompact(path.total_cost_toman);

  return (
    <section aria-labelledby={headingId} className="card p-4 p-sm-5">
      <header className="d-flex flex-column flex-sm-row gap-3 justify-content-between align-items-sm-start">
        <div className="d-flex align-items-start gap-3">
          <span
            className="d-grid flex-shrink-0 rounded-3 bg-primary-subtle"
            style={{ width: '2.75rem', height: '2.75rem', placeItems: 'center' }}
          >
            <i className="bi bi-signpost-split text-primary" aria-hidden />
          </span>
          <div>
            <h2 id={headingId} className="h4 fw-bold mb-0">
              {path.title_fa}
            </h2>
            {path.summary_fa && <p className="mt-2 small text-muted mb-0">{path.summary_fa}</p>}
          </div>
        </div>

        <ul className="list-unstyled d-flex flex-wrap gap-3 small text-muted mb-0 flex-shrink-0">
          {totalHours && (
            <li className="d-flex align-items-center gap-1">
              <i className="bi bi-clock" aria-hidden />
              {totalHours}
            </li>
          )}
          {totalCost && (
            <li className="d-flex align-items-center gap-1">
              <i className="bi bi-wallet2" aria-hidden />
              {totalCost}
            </li>
          )}
          {path.estimated_weeks !== null && (
            <li>حدود {toPersianDigits(Math.ceil(path.estimated_weeks))} هفته</li>
          )}
        </ul>
      </header>

      <ol className="list-unstyled mt-4 mb-0">
        {path.steps.map((step, index) => {
          const isLast = index === path.steps.length - 1;
          const stageLabel = STAGE_LABELS[index] ?? `مرحله ${toPersianDigits(step.step_number)}`;
          const stepHours = formatDuration(step.estimated_hours);

          return (
            <li key={step.step_number} className="position-relative ps-5" style={{ paddingBottom: isLast ? 0 : '1.75rem' }}>
              {/* Connector line, drawn between stages only. */}
              {!isLast && (
                <span
                  aria-hidden
                  className="position-absolute bg-primary-subtle"
                  style={{ insetInlineStart: '1.1rem', top: '2.75rem', bottom: 0, width: '2px' }}
                />
              )}

              <span
                aria-hidden
                className="position-absolute top-0 start-0 d-grid rounded-circle border border-2 border-primary-subtle bg-white fw-bold text-primary"
                style={{ width: '2.75rem', height: '2.75rem', placeItems: 'center' }}
              >
                {toPersianDigits(step.step_number)}
              </span>

              <div className="d-flex flex-wrap align-items-center gap-2">
                <span className="text-primary small fw-semibold text-uppercase">{stageLabel}</span>
                {step.is_optional && <Badge variant="light">اختیاری</Badge>}
                {stepHours && <span className="small text-muted">{stepHours}</span>}
              </div>

              <h3 className="fw-bold mt-1">{step.title_fa}</h3>

              {step.rationale_fa && <p className="small text-muted mt-1">{step.rationale_fa}</p>}

              {step.course ? (
                <a
                  href={step.course.url}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="btn btn-link btn-sm p-0 mt-1"
                >
                  مشاهده دوره
                </a>
              ) : (
                // A stage with no matching course is a genuine catalogue gap, and
                // saying so is more useful than hiding the stage.
                <p className="small text-warning-emphasis mt-1 mb-0">
                  در حال حاضر دوره‌ای برای این مرحله در دسترس نیست.
                </p>
              )}
            </li>
          );
        })}
      </ol>
    </section>
  );
}
