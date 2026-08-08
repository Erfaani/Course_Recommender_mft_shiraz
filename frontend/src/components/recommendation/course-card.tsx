'use client';

import { motion } from 'framer-motion';
import {
  Award,
  Clock,
  ExternalLink,
  Layers,
  MapPin,
  ThumbsDown,
  ThumbsUp,
} from 'lucide-react';
import { useState } from 'react';

import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { MatchRing } from '@/components/recommendation/match-ring';
import { api, type RecommendationItem } from '@/lib/api';
import {
  discountPercent,
  formatDuration,
  formatPriceCompact,
  toPersianDigits,
} from '@/lib/format';
import { cn } from '@/lib/utils';

interface RecommendationCardProps {
  item: RecommendationItem;
  runId: string;
}

/**
 * A recommended course, with its match score and the reasons behind it.
 *
 * The explainability requirement is met by rendering `item.reasons` — each is a
 * sentence the engine can actually support, keyed to a reason code. Nothing here
 * is generated prose, so a card can never claim a fit the engine did not compute.
 *
 * Fields the institute does not publish are **omitted entirely** rather than
 * shown as zero or "unknown clutter": duration exists for only ~7% of courses,
 * so a card that always showed a duration row would be mostly empty.
 */
export function RecommendationCard({ item, runId }: RecommendationCardProps) {
  const { course, reasons, match_percent: matchPercent } = item;
  const [feedback, setFeedback] = useState<'relevant' | 'not_relevant' | null>(null);
  const [showAllCohorts, setShowAllCohorts] = useState(false);

  const effectivePrice = course.sale_price_toman ?? course.price_toman;
  const discount = discountPercent(course.price_toman, course.sale_price_toman);
  const duration = formatDuration(course.duration_hours);
  const positives = reasons.filter((reason) => reason.polarity === 'positive');
  const caveats = reasons.filter((reason) => reason.polarity === 'negative');

  const sendFeedback = async (kind: 'relevant' | 'not_relevant') => {
    setFeedback(kind); // Optimistic: feedback is advisory, not transactional.
    await api
      .sendFeedback({ run_id: runId, course_id: course.id, kind })
      .catch(() => setFeedback(null));
  };

  const openCourse = () => {
    void api.trackEvent({
      course_id: course.id,
      event_type: 'outbound_click',
      context: { run_id: runId, rank: item.rank },
    });
  };

  return (
    <motion.article
      initial={{ opacity: 0, y: 20 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{
        duration: 0.35,
        delay: Math.min((item.rank - 1) * 0.07, 0.35),
        ease: [0.22, 1, 0.36, 1],
      }}
      className="surface-interactive overflow-hidden"
    >
      <div className="flex flex-col sm:flex-row">
        {/* Course image, or a typographic placeholder when none is published. */}
        <div className="relative shrink-0 sm:w-56">
          {course.image_url ? (
            // eslint-disable-next-line @next/next/no-img-element -- images are on
            // the institute's WordPress host, which is not a configured
            // next/image remote pattern in air-gapped deployments.
            <img
              src={course.image_url}
              alt={course.title_fa}
              loading="lazy"
              className="h-44 w-full object-cover sm:h-full"
            />
          ) : (
            <div className="grid h-44 w-full place-items-center bg-gradient-to-br from-primary/10 to-accent sm:h-full">
              <Layers className="size-10 text-primary/40" aria-hidden />
            </div>
          )}

          <div className="absolute end-3 top-3 flex flex-col items-end gap-2">
            <Badge variant="rank">{toPersianDigits(item.rank)}</Badge>
            {discount !== null && (
              <Badge variant="destructive">
                {toPersianDigits(discount)}٪ تخفیف
              </Badge>
            )}
          </div>
        </div>

        <div className="flex min-w-0 flex-1 flex-col p-5">
          <div className="flex items-start justify-between gap-4">
            <div className="min-w-0">
              {course.primary_category && (
                <span className="text-xs font-medium text-primary">
                  {course.primary_category.name_fa}
                </span>
              )}
              <h3 className="mt-1 text-pretty text-lg font-bold leading-snug">
                {course.title_fa}
              </h3>
            </div>
            <MatchRing percent={matchPercent} />
          </div>

          {/* Facts, each rendered only when actually published. */}
          <dl className="mt-4 flex flex-wrap items-center gap-x-5 gap-y-2 text-sm text-muted-foreground">
            {duration && (
              <div className="flex items-center gap-1.5">
                <Clock className="size-4" aria-hidden />
                <dt className="sr-only">مدت دوره</dt>
                <dd>{duration}</dd>
              </div>
            )}
            {course.delivery_mode !== 'unknown' && (
              <div className="flex items-center gap-1.5">
                <MapPin className="size-4" aria-hidden />
                <dt className="sr-only">شیوه برگزاری</dt>
                <dd>{course.delivery_label_fa}</dd>
              </div>
            )}
            <div className="flex items-center gap-1.5">
              <Layers className="size-4" aria-hidden />
              <dt className="sr-only">سطح</dt>
              <dd>{course.difficulty_label_fa}</dd>
            </div>
            {course.provides_certificate && (
              <div className="flex items-center gap-1.5 text-success">
                <Award className="size-4" aria-hidden />
                <dd>گواهی پایان دوره</dd>
              </div>
            )}
          </dl>

          {/* Explainable AI: why this course, in the engine's own terms. */}
          {positives.length > 0 && (
            <div className="mt-4 rounded-lg bg-muted/60 p-3.5">
              <p className="text-xs font-semibold text-muted-foreground">
                این دوره به شما پیشنهاد شده زیرا:
              </p>
              <ul className="mt-2 space-y-1.5">
                {positives.slice(0, 4).map((reason) => (
                  <li
                    key={reason.code}
                    className="flex items-start gap-2 text-sm leading-relaxed"
                  >
                    <span className="mt-0.5 text-success" aria-hidden>
                      ✓
                    </span>
                    <span>{reason.text_fa}</span>
                  </li>
                ))}
              </ul>

              {/* Caveats are shown, not hidden: an honest trade-off builds more
                  trust than a uniformly positive pitch. */}
              {caveats.length > 0 && (
                <ul className="mt-2.5 space-y-1.5 border-t border-border pt-2.5">
                  {caveats.map((reason) => (
                    <li
                      key={reason.code}
                      className="flex items-start gap-2 text-sm leading-relaxed text-warning"
                    >
                      <span className="mt-0.5" aria-hidden>
                        !
                      </span>
                      <span>{reason.text_fa}</span>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          )}

          {/* Other intakes of the same course, collapsed by de-duplication. */}
          {item.other_cohorts.length > 0 && (
            <div className="mt-3">
              <button
                type="button"
                onClick={() => setShowAllCohorts((open) => !open)}
                className="text-xs font-medium text-primary hover:underline"
              >
                {toPersianDigits(item.other_cohorts.length)} گروه دیگر این دوره نیز
                موجود است
              </button>
              {showAllCohorts && (
                <ul className="mt-2 space-y-1">
                  {item.other_cohorts.map((cohort) => (
                    <li key={cohort.id}>
                      <a
                        href={cohort.url}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="text-xs text-muted-foreground hover:text-foreground hover:underline"
                      >
                        {cohort.title_fa}
                      </a>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          )}

          <div className="mt-auto flex flex-wrap items-center justify-between gap-3 pt-5">
            <div>
              {effectivePrice !== null ? (
                <>
                  <span className="text-lg font-bold">
                    {formatPriceCompact(effectivePrice)}
                  </span>
                  {discount !== null && course.price_toman && (
                    <span className="ms-2 text-sm text-muted-foreground line-through">
                      {formatPriceCompact(course.price_toman)}
                    </span>
                  )}
                </>
              ) : (
                // Never invent a price; direct the user to the source instead.
                <span className="text-sm text-muted-foreground">
                  برای قیمت تماس بگیرید
                </span>
              )}
            </div>

            <div className="flex items-center gap-2">
              {/* Feedback is the platform's only ground-truth signal. */}
              <div className="flex items-center gap-1">
                <button
                  type="button"
                  onClick={() => sendFeedback('relevant')}
                  disabled={feedback !== null}
                  aria-label="این پیشنهاد مناسب بود"
                  className={cn(
                    'grid size-8 place-items-center rounded-lg transition-colors',
                    feedback === 'relevant'
                      ? 'bg-success/15 text-success'
                      : 'text-muted-foreground hover:bg-muted',
                  )}
                >
                  <ThumbsUp className="size-4" />
                </button>
                <button
                  type="button"
                  onClick={() => sendFeedback('not_relevant')}
                  disabled={feedback !== null}
                  aria-label="این پیشنهاد مناسب نبود"
                  className={cn(
                    'grid size-8 place-items-center rounded-lg transition-colors',
                    feedback === 'not_relevant'
                      ? 'bg-destructive/15 text-destructive'
                      : 'text-muted-foreground hover:bg-muted',
                  )}
                >
                  <ThumbsDown className="size-4" />
                </button>
              </div>

              <Button asChild size="sm">
                <a
                  href={course.url}
                  target="_blank"
                  rel="noopener noreferrer"
                  onClick={openCourse}
                >
                  مشاهده و ثبت‌نام
                  <ExternalLink className="size-3.5" aria-hidden />
                </a>
              </Button>
            </div>
          </div>
        </div>
      </div>
    </motion.article>
  );
}
