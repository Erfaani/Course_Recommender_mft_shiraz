'use client';

import { motion } from 'framer-motion';
import { ArrowDown, Clock, Route, Wallet } from 'lucide-react';

import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import type { LearningPath } from '@/lib/api';
import { formatDuration, formatPriceCompact, toPersianDigits } from '@/lib/format';

const STAGE_LABELS = [
  'مرحله اول',
  'مرحله دوم',
  'مرحله سوم',
  'مرحله چهارم',
  'مرحله پنجم',
] as const;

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
  const totalHours = formatDuration(path.total_hours);
  const totalCost = formatPriceCompact(path.total_cost_toman);

  return (
    <section aria-labelledby="learning-path-heading" className="surface p-6 sm:p-8">
      <header className="flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
        <div className="flex items-start gap-3">
          <span className="grid size-11 shrink-0 place-items-center rounded-xl bg-primary/10">
            <Route className="size-5 text-primary" aria-hidden />
          </span>
          <div>
            <h2 id="learning-path-heading" className="text-xl font-bold">
              {path.title_fa}
            </h2>
            {path.summary_fa && (
              <p className="mt-1.5 text-pretty text-sm text-muted-foreground">
                {path.summary_fa}
              </p>
            )}
          </div>
        </div>

        <dl className="flex shrink-0 flex-wrap gap-x-5 gap-y-2 text-sm">
          {totalHours && (
            <div className="flex items-center gap-1.5 text-muted-foreground">
              <Clock className="size-4" aria-hidden />
              <dt className="sr-only">مجموع ساعت</dt>
              <dd>{totalHours}</dd>
            </div>
          )}
          {totalCost && (
            <div className="flex items-center gap-1.5 text-muted-foreground">
              <Wallet className="size-4" aria-hidden />
              <dt className="sr-only">هزینه کل</dt>
              <dd>{totalCost}</dd>
            </div>
          )}
          {path.estimated_weeks !== null && (
            <div className="flex items-center gap-1.5 text-muted-foreground">
              <dt className="sr-only">مدت تقریبی</dt>
              <dd>
                حدود {toPersianDigits(Math.ceil(path.estimated_weeks))} هفته
              </dd>
            </div>
          )}
        </dl>
      </header>

      <ol className="mt-8 space-y-1">
        {path.steps.map((step, index) => {
          const isLast = index === path.steps.length - 1;
          const stageLabel =
            STAGE_LABELS[index] ?? `مرحله ${toPersianDigits(step.step_number)}`;
          const stepHours = formatDuration(step.estimated_hours);

          return (
            <motion.li
              key={step.step_number}
              initial={{ opacity: 0, x: 16 }}
              whileInView={{ opacity: 1, x: 0 }}
              viewport={{ once: true, margin: '-40px' }}
              transition={{ duration: 0.3, delay: index * 0.08 }}
              className="relative pb-6 ps-14 last:pb-0"
            >
              {/* Connector line, drawn between stages only. */}
              {!isLast && (
                <span
                  aria-hidden
                  className="absolute start-[1.375rem] top-11 h-[calc(100%-2.75rem)] w-px bg-gradient-to-b from-primary/40 to-border"
                />
              )}

              <span
                aria-hidden
                className="absolute start-0 top-0 grid size-11 place-items-center rounded-full border-2 border-primary/30 bg-background font-bold text-primary"
              >
                {toPersianDigits(step.step_number)}
              </span>

              <div className="flex flex-wrap items-center gap-2">
                <span className="text-xs font-semibold uppercase tracking-wide text-primary">
                  {stageLabel}
                </span>
                {step.is_optional && <Badge variant="outline">اختیاری</Badge>}
                {stepHours && (
                  <span className="text-xs text-muted-foreground">{stepHours}</span>
                )}
              </div>

              <h3 className="mt-1 text-pretty font-bold leading-snug">
                {step.title_fa}
              </h3>

              {step.rationale_fa && (
                <p className="mt-1.5 text-sm leading-relaxed text-muted-foreground">
                  {step.rationale_fa}
                </p>
              )}

              {step.course ? (
                <Button asChild variant="link" size="sm" className="mt-1 h-auto p-0">
                  <a
                    href={step.course.url}
                    target="_blank"
                    rel="noopener noreferrer"
                  >
                    مشاهده دوره
                  </a>
                </Button>
              ) : (
                // A stage with no matching course is a genuine catalogue gap, and
                // saying so is more useful than hiding the stage.
                <p className="mt-1.5 text-xs text-warning-foreground">
                  در حال حاضر دوره‌ای برای این مرحله در دسترس نیست.
                </p>
              )}

              {!isLast && (
                <ArrowDown
                  aria-hidden
                  className="absolute -bottom-1 start-[1.125rem] size-4 text-border"
                />
              )}
            </motion.li>
          );
        })}
      </ol>
    </section>
  );
}
