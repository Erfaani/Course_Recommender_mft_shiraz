'use client';

import { useState } from 'react';

import { MatchRing } from '@/components/recommendation/match-ring';
import { api, type RecommendationItem } from '@/lib/api';
import { discountPercent, formatDuration, formatPriceCompact, toPersianDigits } from '@/lib/format';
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
 * shown as zero or "unknown clutter": duration exists for only a fraction of
 * courses, so a card that always showed a duration row would be mostly empty.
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

  const isBestMatch = item.rank === 1;

  return (
    <article
      className={cn(
        'card surface-interactive h-100 shadow-sm',
        isBestMatch && 'border-primary border-2',
      )}
    >
      {isBestMatch && (
        <div className="bg-primary text-white text-center small fw-semibold py-1">
          <i className="bi bi-trophy-fill me-1" aria-hidden />
          نزدیک‌ترین دوره به هدف شما
        </div>
      )}
      <div className="position-relative media-zoom">
        {course.image_url ? (
          // eslint-disable-next-line @next/next/no-img-element -- images are on
          // the institute's WordPress host, not a configured next/image remote
          // pattern in air-gapped deployments.
          <img
            src={course.image_url}
            alt={course.title_fa}
            loading="lazy"
            className="card-img-top"
            style={{ height: '11rem', objectFit: 'cover' }}
          />
        ) : (
          <div className="d-grid bg-light" style={{ height: '11rem', placeItems: 'center' }}>
            <i
              className="bi bi-layers text-primary opacity-50"
              style={{ fontSize: '2.5rem' }}
              aria-hidden
            />
          </div>
        )}

        <span
          className={cn(
            'position-absolute top-0 start-0 m-2 badge badge-floating rounded-circle fw-bold',
            isBestMatch ? 'text-bg-primary' : 'text-bg-light border',
          )}
          style={{ width: '1.75rem', height: '1.75rem', display: 'grid', placeItems: 'center' }}
        >
          {toPersianDigits(item.rank)}
        </span>
        {discount !== null && (
          <span className="position-absolute top-0 end-0 m-2 badge badge-floating text-bg-danger">
            {toPersianDigits(discount)}٪ تخفیف
          </span>
        )}
      </div>

      <div className="card-body d-flex flex-column">
        {course.primary_category && (
          <span className="text-primary small fw-medium">{course.primary_category.name_fa}</span>
        )}
        <h3 className="h6 fw-bold mt-1">{course.title_fa}</h3>

        <div className="mt-2">
          <MatchRing percent={matchPercent} />
        </div>

        {/* Facts, each rendered only when actually published. */}
        <ul className="list-unstyled d-flex flex-wrap gap-3 small text-muted mt-3 mb-0">
          {duration && (
            <li className="d-flex align-items-center gap-1">
              <i className="bi bi-clock" aria-hidden />
              {duration}
            </li>
          )}
          {course.delivery_mode !== 'unknown' && (
            <li className="d-flex align-items-center gap-1">
              <i className="bi bi-geo-alt" aria-hidden />
              {course.delivery_label_fa}
            </li>
          )}
          <li className="d-flex align-items-center gap-1">
            <i className="bi bi-bar-chart" aria-hidden />
            {course.difficulty_label_fa}
          </li>
          {course.provides_certificate && (
            <li className="d-flex align-items-center gap-1 text-success">
              <i className="bi bi-award" aria-hidden />
              گواهی پایان دوره
            </li>
          )}
        </ul>

        {/* Explainable AI: why this course, in the engine's own terms. */}
        {positives.length > 0 && (
          <div className="bg-light rounded-3 p-3 mt-3">
            <p className="text-muted small fw-semibold mb-2">این دوره به شما پیشنهاد شده زیرا:</p>
            <ul className="list-unstyled small mb-0 d-flex flex-column gap-1">
              {positives.slice(0, 4).map((reason) => (
                <li key={reason.code} className="d-flex align-items-start gap-2">
                  <i
                    className="bi bi-check-circle-fill text-success mt-1 flex-shrink-0"
                    style={{ fontSize: '0.7rem' }}
                    aria-hidden
                  />
                  <span>{reason.text_fa}</span>
                </li>
              ))}
            </ul>

            {/* Caveats are shown, not hidden: an honest trade-off builds more
                trust than a uniformly positive pitch. */}
            {caveats.length > 0 && (
              <ul className="list-unstyled small mt-2 pt-2 border-top d-flex flex-column gap-1 mb-0">
                {caveats.map((reason) => (
                  <li
                    key={reason.code}
                    className="d-flex align-items-start gap-2 text-warning-emphasis"
                  >
                    <i
                      className="bi bi-exclamation-triangle-fill mt-1 flex-shrink-0"
                      style={{ fontSize: '0.7rem' }}
                      aria-hidden
                    />
                    <span>{reason.text_fa}</span>
                  </li>
                ))}
              </ul>
            )}
          </div>
        )}

        {/* Other intakes of the same course, collapsed by de-duplication. */}
        {item.other_cohorts.length > 0 && (
          <div className="mt-2">
            <button
              type="button"
              onClick={() => setShowAllCohorts((open) => !open)}
              className="btn btn-link btn-sm p-0 small"
            >
              {toPersianDigits(item.other_cohorts.length)} گروه دیگر این دوره نیز موجود است
            </button>
            {showAllCohorts && (
              <ul className="list-unstyled small mt-1 mb-0">
                {item.other_cohorts.map((cohort) => (
                  <li key={cohort.id}>
                    <a
                      href={cohort.url}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="link-secondary"
                    >
                      {cohort.title_fa}
                    </a>
                  </li>
                ))}
              </ul>
            )}
          </div>
        )}

        <div className="mt-auto pt-3 d-flex align-items-center justify-content-between gap-2">
          <div>
            {effectivePrice !== null ? (
              <>
                <span className="fw-bold">{formatPriceCompact(effectivePrice)}</span>
                {discount !== null && course.price_toman && (
                  <span className="ms-2 small text-muted text-decoration-line-through">
                    {formatPriceCompact(course.price_toman)}
                  </span>
                )}
              </>
            ) : (
              // Never invent a price; direct the user to the source instead.
              <span className="small text-muted">برای قیمت تماس بگیرید</span>
            )}
          </div>

          {/* Feedback is the platform's only ground-truth signal. */}
          <div className="btn-group btn-group-sm" role="group" aria-label="بازخورد">
            <button
              type="button"
              onClick={() => sendFeedback('relevant')}
              disabled={feedback !== null}
              aria-label="این پیشنهاد مناسب بود"
              className={cn(
                'btn',
                feedback === 'relevant' ? 'btn-success feedback-chosen' : 'btn-outline-secondary',
              )}
            >
              <i className="bi bi-hand-thumbs-up" aria-hidden />
            </button>
            <button
              type="button"
              onClick={() => sendFeedback('not_relevant')}
              disabled={feedback !== null}
              aria-label="این پیشنهاد مناسب نبود"
              className={cn(
                'btn',
                feedback === 'not_relevant'
                  ? 'btn-danger feedback-chosen'
                  : 'btn-outline-secondary',
              )}
            >
              <i className="bi bi-hand-thumbs-down" aria-hidden />
            </button>
          </div>
        </div>

        {feedback && (
          <p
            className="feedback-thanks small text-success mb-0"
            role="status"
            style={{ textAlign: 'start' }}
          >
            <i className="bi bi-check2 me-1" aria-hidden />
            ممنون از نظرتان؛ به بهتر شدن پیشنهادها کمک می‌کند.
          </p>
        )}

        <a
          href={course.url}
          target="_blank"
          rel="noopener noreferrer"
          onClick={openCourse}
          className="btn btn-primary w-100 mt-2"
        >
          مشاهده دوره
          <i className="bi bi-box-arrow-up-left ms-2" aria-hidden />
        </a>
      </div>
    </article>
  );
}
