import Link from 'next/link';
import { useId } from 'react';

import { Badge } from '@/components/ui/badge';
import type {
  CourseCard,
  LearningPath,
  LearningPathPhase,
  LearningPathStep,
  StepRequirement,
} from '@/lib/api';
import { formatDuration, formatPriceCompact, toPersianDigits } from '@/lib/format';

/**
 * A personalised roadmap: phases, ordered steps, and what each step needs.
 *
 * Everything shown comes from the backend planner
 * (`engine/recommender/learning_path.py`), which builds the order from a skill
 * graph and the prerequisites the institute publishes. This component adds no
 * claims of its own. Totals render only when the backend supplies them, since
 * most courses publish no duration and a confident wrong estimate is worse than
 * none.
 */
export function LearningPathTimeline({ path }: { path: LearningPath }) {
  const headingId = useId();
  const totalHours = formatDuration(path.total_hours);
  const totalCost = formatPriceCompact(path.total_cost_toman);
  const phases = phasesOf(path);
  const gaps = path.gaps ?? [];
  const assumed = path.assumed_skills ?? [];
  const notes = path.notes_fa ?? [];
  const nextCourses = path.next_courses ?? [];
  const bundles = path.bundles ?? [];

  return (
    <section aria-labelledby={headingId} className="card p-4 p-sm-5">
      <header className="d-flex flex-column flex-lg-row gap-3 justify-content-between align-items-lg-start">
        <div className="d-flex align-items-start gap-3">
          <span
            className="d-grid flex-shrink-0 rounded-3 bg-primary-subtle"
            style={{
              width: '2.75rem',
              height: '2.75rem',
              placeItems: 'center',
            }}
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
            <li className="d-flex align-items-center gap-1" title="جمع قیمت اعلام‌شده دوره‌ها">
              <i className="bi bi-wallet2" aria-hidden />
              {totalCost}
            </li>
          )}
          {path.estimated_weeks !== null && (
            <li className="d-flex align-items-center gap-1">
              <i className="bi bi-calendar3" aria-hidden />
              حدود {toPersianDigits(Math.ceil(path.estimated_weeks))} هفته
            </li>
          )}
        </ul>
      </header>

      {(path.start_level_fa || path.target_fa) && (
        <div className="row g-3 mt-2">
          {path.start_level_fa && (
            <div className="col-sm-6">
              <div className="rounded-3 bg-light p-3 h-100">
                <div className="small text-muted">نقطه شروع</div>
                <div className="fw-semibold">{path.start_level_fa}</div>
              </div>
            </div>
          )}
          {path.target_fa && (
            <div className="col-sm-6">
              <div className="rounded-3 bg-primary-subtle p-3 h-100">
                <div className="small text-primary-emphasis">در پایان مسیر</div>
                <div className="fw-semibold">{path.target_fa}</div>
              </div>
            </div>
          )}
        </div>
      )}

      {assumed.length > 0 && (
        <div className="mt-3 small">
          <span className="text-muted">کنار گذاشته شد چون بلدید: </span>
          {assumed.map((skill) => (
            <span key={skill.name_fa} className="badge rounded-pill text-bg-light border me-1">
              <i className="bi bi-check2 me-1" aria-hidden />
              {skill.name_fa}
              <span className="text-muted fw-normal">
                {' '}
                ({skill.basis === 'stated' ? 'طبق نوشته شما' : 'طبق سطحی که گفتید'})
              </span>
            </span>
          ))}
          <span className="text-muted">؛ اگر درست نیست، پاسخ‌ها را اصلاح کنید.</span>
        </div>
      )}

      <div className="mt-4 d-flex flex-column gap-4">
        {phases.map(({ phase, steps }) => (
          <PhaseBlock
            key={phase.number}
            phase={phase}
            steps={steps}
            showHeader={phases.length > 1}
          />
        ))}
      </div>

      {gaps.length > 0 && (
        <div className="alert alert-warning mt-4 mb-0" role="note">
          <h3 className="h6 fw-bold">
            <i className="bi bi-exclamation-triangle me-1" aria-hidden />
            آنچه فعلاً در دوره‌های مجتمع نیست
          </h3>
          <ul className="mb-0 small ps-3">
            {gaps.map((gap) => (
              <li key={gap.name_fa} className="mt-1">
                <span className="fw-semibold">{gap.name_fa}:</span> {gap.reason_fa}
              </li>
            ))}
          </ul>
        </div>
      )}

      {(path.weekly_plan_fa || path.progression_fa) && (
        <div className="row g-3 mt-2">
          {path.weekly_plan_fa && (
            <div className="col-md-6">
              <InfoBox icon="calendar-week" title="برنامه هفتگی">
                {path.weekly_plan_fa}
              </InfoBox>
            </div>
          )}
          {path.progression_fa && (
            <div className="col-md-6">
              <InfoBox icon="diagram-3" title="چرا این ترتیب">
                {path.progression_fa}
              </InfoBox>
            </div>
          )}
        </div>
      )}

      {notes.length > 0 && (
        <ul className="mt-3 mb-0 small text-muted ps-3">
          {notes.map((note) => (
            <li key={note}>{note}</li>
          ))}
        </ul>
      )}

      {(nextCourses.length > 0 || bundles.length > 0) && (
        <div className="row g-3 mt-2">
          {nextCourses.length > 0 && (
            <div className="col-md-6">
              <CourseList title="برای ادامه بعد از این مسیر" courses={nextCourses} />
            </div>
          )}
          {bundles.length > 0 && (
            <div className="col-md-6">
              <CourseList title="بسته‌هایی که چند مرحله را با هم پوشش می‌دهند" courses={bundles} />
            </div>
          )}
        </div>
      )}

      {path.disclaimer_fa && (
        <p className="mt-4 mb-0 small text-muted border-top pt-3">
          <i className="bi bi-info-circle me-1" aria-hidden />
          {path.disclaimer_fa}
        </p>
      )}
    </section>
  );
}

/** Older cached results have no phases: show their steps as one block. */
function phasesOf(
  path: LearningPath,
): Array<{ phase: LearningPathPhase; steps: LearningPathStep[] }> {
  const phases = path.phases ?? [];
  if (phases.length === 0) {
    return [
      {
        phase: {
          number: 1,
          title_fa: '',
          objective_fa: '',
          outcomes_fa: [],
          pacing_fa: null,
        },
        steps: path.steps,
      },
    ];
  }
  return phases.map((phase) => ({
    phase,
    steps: path.steps.filter((step) => (step.phase_number ?? 1) === phase.number),
  }));
}

function PhaseBlock({
  phase,
  steps,
  showHeader,
}: {
  phase: LearningPathPhase;
  steps: LearningPathStep[];
  showHeader: boolean;
}) {
  return (
    <div>
      {showHeader && (
        <div className="mb-3">
          <div className="d-flex align-items-center gap-2">
            <span className="badge text-bg-primary">فاز {toPersianDigits(phase.number)}</span>
            <h3 className="h5 fw-bold mb-0">{phase.title_fa}</h3>
          </div>
          {phase.objective_fa && (
            <p className="small text-muted mt-1 mb-0">
              <span className="fw-semibold">هدف این فاز: </span>
              {phase.objective_fa}
            </p>
          )}
        </div>
      )}

      <ol className="list-unstyled mb-0 stagger-list">
        {steps.map((step, index) => (
          <StepItem key={step.step_number} step={step} isLast={index === steps.length - 1} />
        ))}
      </ol>

      {phase.pacing_fa && <p className="small text-muted mt-2 mb-0">{phase.pacing_fa}</p>}

      {phase.outcomes_fa.length > 0 && (
        <details className="mt-2 small">
          <summary className="text-primary" style={{ cursor: 'pointer' }}>
            سرفصل‌هایی از صفحه دوره‌های این فاز
          </summary>
          <ul className="mt-2 mb-0 text-muted ps-3">
            {phase.outcomes_fa.map((line) => (
              <li key={line}>{line}</li>
            ))}
          </ul>
        </details>
      )}
    </div>
  );
}

const REQUIREMENT_STYLE: Record<
  StepRequirement['status'],
  { icon: string; tone: string; label: string }
> = {
  in_path: { icon: 'arrow-up-circle', tone: 'text-primary', label: 'در مرحله' },
  known: { icon: 'check-circle', tone: 'text-success', label: 'بلدید' },
  assumed: { icon: 'check-circle', tone: 'text-success', label: 'طبق سطح شما' },
  missing: {
    icon: 'exclamation-circle',
    tone: 'text-warning-emphasis',
    label: 'در دوره‌ها نیست',
  },
};

function StepItem({ step, isLast }: { step: LearningPathStep; isLast: boolean }) {
  const hours = formatDuration(step.estimated_hours);
  const course = step.course;
  const price = course ? formatPriceCompact(course.sale_price_toman ?? course.price_toman) : null;

  return (
    <li
      className="position-relative"
      style={{ paddingInlineStart: '3rem', paddingBottom: isLast ? 0 : '1.75rem' }}
    >
      {!isLast && (
        <span
          aria-hidden
          className="timeline-line position-absolute bg-primary-subtle"
          style={{
            insetInlineStart: '1.1rem',
            top: '2.75rem',
            bottom: 0,
            width: '2px',
          }}
        />
      )}
      <span
        aria-hidden
        className="timeline-dot position-absolute top-0 d-grid rounded-circle border border-2 border-primary-subtle bg-white fw-bold text-primary"
        style={{ insetInlineStart: 0, width: '2.75rem', height: '2.75rem', placeItems: 'center' }}
      >
        {toPersianDigits(step.step_number)}
      </span>

      <div className="d-flex flex-wrap align-items-center gap-2">
        <span className="text-primary small fw-semibold">
          مرحله {toPersianDigits(step.step_number)}
        </span>
        {step.is_optional && <Badge variant="light">اختیاری</Badge>}
        {step.over_budget && (
          <span
            className="badge text-bg-warning"
            title="از بودجه هر دوره‌ای که گفته‌اید گران‌تر است"
          >
            بیش از بودجه
          </span>
        )}
        {hours && <span className="small text-muted">{hours}</span>}
      </div>

      <h4 className="h6 fw-bold mt-1 mb-1">{step.skill_fa ?? step.title_fa}</h4>

      {course ? (
        <div className="d-flex flex-wrap align-items-center gap-2 small">
          <Link href={`/courses/${encodeURIComponent(course.slug)}`} className="fw-semibold">
            {course.title_fa}
          </Link>
          {price && <span className="text-muted">· {price}</span>}
          {course.delivery_mode !== 'unknown' && (
            <span className="text-muted">· {course.delivery_label_fa}</span>
          )}
        </div>
      ) : (
        <p className="small text-warning-emphasis mb-0">
          در حال حاضر دوره فعالی برای این مرحله در مجتمع نیست.
        </p>
      )}

      {step.rationale_fa && <p className="small text-muted mt-2 mb-0">{step.rationale_fa}</p>}

      {step.requirements.length > 0 && (
        <ul className="list-unstyled d-flex flex-wrap gap-2 mt-2 mb-0 small">
          <li className="text-muted">پیش‌نیاز:</li>
          {step.requirements.map((requirement) => {
            const style = REQUIREMENT_STYLE[requirement.status];
            const where =
              requirement.status === 'in_path' && requirement.step_number
                ? `${style.label} ${toPersianDigits(requirement.step_number)}`
                : style.label;
            return (
              <li key={requirement.name_fa} className={style.tone}>
                <i className={`bi bi-${style.icon} me-1`} aria-hidden />
                {requirement.name_fa}
                <span className="text-muted"> ({where})</span>
              </li>
            );
          })}
        </ul>
      )}

      {step.shared_with_fa && (
        <p className="small text-muted mt-2 mb-0">
          <i className="bi bi-link-45deg me-1" aria-hidden />
          همین دوره در «{step.shared_with_fa}» هم آمده؛ یک بار گذراندنش کافی است.
        </p>
      )}

      {step.alternatives.length > 0 && (
        <details className="mt-2 small">
          <summary className="text-primary" style={{ cursor: 'pointer' }}>
            دوره‌های دیگری که همین را آموزش می‌دهند ({toPersianDigits(step.alternatives.length)})
          </summary>
          <ul className="mt-2 mb-0 ps-3">
            {step.alternatives.map((alternative) => (
              <CourseLine key={alternative.id} course={alternative} />
            ))}
          </ul>
        </details>
      )}
    </li>
  );
}

function CourseLine({ course }: { course: CourseCard }) {
  const price = formatPriceCompact(course.sale_price_toman ?? course.price_toman);
  return (
    <li className="mt-1">
      <Link href={`/courses/${encodeURIComponent(course.slug)}`}>{course.title_fa}</Link>
      {price && <span className="text-muted"> · {price}</span>}
    </li>
  );
}

function CourseList({ title, courses }: { title: string; courses: CourseCard[] }) {
  return (
    <div className="rounded-3 border p-3 h-100 small">
      <div className="fw-semibold mb-1">{title}</div>
      <ul className="mb-0 ps-3">
        {courses.map((course) => (
          <CourseLine key={course.id} course={course} />
        ))}
      </ul>
    </div>
  );
}

function InfoBox({
  icon,
  title,
  children,
}: {
  icon: string;
  title: string;
  children: React.ReactNode;
}) {
  return (
    <div className="rounded-3 bg-light p-3 h-100 small">
      <div className="fw-semibold mb-1">
        <i className={`bi bi-${icon} me-1 text-primary`} aria-hidden />
        {title}
      </div>
      <p className="mb-0 text-muted">{children}</p>
    </div>
  );
}
