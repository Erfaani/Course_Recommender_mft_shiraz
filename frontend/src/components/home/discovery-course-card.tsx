import Link from 'next/link';

import { Badge } from '@/components/ui/badge';
import type { CourseCard } from '@/lib/api';
import {
  discountPercent,
  formatDuration,
  formatPriceCompact,
  formatStartsIn,
  isRecentlyAdded,
  toPersianDigits,
} from '@/lib/format';

const CARD_WIDTH = '16rem';

/**
 * Course card for the homepage discovery rails.
 *
 * One shared card for every rail (discount, starting soon, popular,
 * recommended, newest) rather than a variant per section: each optional row
 * — instructor, start date, "new" badge — renders only when the course's own
 * data supports it, the same "unknown means omit" rule `CourseGridCard`
 * follows for price and duration.
 */
export function DiscoveryCourseCard({ course }: { course: CourseCard }) {
  const price = course.sale_price_toman ?? course.price_toman;
  const discount = course.discount_percent ?? discountPercent(course.price_toman, course.sale_price_toman);
  const duration = formatDuration(course.duration_hours);
  const isNew = isRecentlyAdded(course.first_seen_at);

  return (
    <Link
      href={`/courses/${encodeURIComponent(course.slug)}`}
      className="card surface-interactive h-100 text-decoration-none text-body shadow-sm flex-shrink-0"
      style={{ width: CARD_WIDTH, scrollSnapAlign: 'start' }}
    >
      <div className="position-relative media-zoom">
        {course.image_url ? (
          /* eslint-disable-next-line @next/next/no-img-element -- served from the
             institute's WordPress host; see next.config.mjs remotePatterns. */
          <img
            src={course.image_url}
            alt={course.title_fa}
            loading="lazy"
            className="card-img-top"
            style={{ height: '9rem', objectFit: 'cover' }}
          />
        ) : (
          <div className="d-grid bg-light" style={{ height: '9rem', placeItems: 'center' }}>
            <i className="bi bi-layers text-primary opacity-50" style={{ fontSize: '2rem' }} aria-hidden />
          </div>
        )}
        {isNew && (
          <Badge variant="primary" className="position-absolute top-0 start-0 m-2 badge-floating">
            جدید
          </Badge>
        )}
        {discount !== null && (
          <Badge variant="danger" className="position-absolute top-0 end-0 m-2 badge-floating">
            {toPersianDigits(discount)}٪ تخفیف
          </Badge>
        )}
      </div>

      <div className="card-body d-flex flex-column">
        {course.primary_category && (
          <span className="text-primary small fw-medium">{course.primary_category.name_fa}</span>
        )}
        <h3
          className="h6 fw-bold mt-1 mb-0"
          style={{ display: '-webkit-box', WebkitLineClamp: 2, WebkitBoxOrient: 'vertical', overflow: 'hidden' }}
        >
          {course.title_fa}
        </h3>

        {course.instructor_name && (
          <span className="d-flex align-items-center gap-1 small text-muted mt-2">
            <i className="bi bi-person" aria-hidden />
            {course.instructor_name}
          </span>
        )}

        <div className="d-flex flex-wrap align-items-center gap-3 small text-muted mt-2">
          {duration && (
            <span className="d-flex align-items-center gap-1">
              <i className="bi bi-clock" aria-hidden />
              {duration}
            </span>
          )}
          {course.provides_certificate && (
            <span className="d-flex align-items-center gap-1 text-success">
              <i className="bi bi-award" aria-hidden />
              گواهی
            </span>
          )}
        </div>

        {course.next_schedule && (
          <span className="d-flex align-items-center gap-1 small text-primary fw-medium mt-2">
            <i className="bi bi-calendar-event" aria-hidden />
            {formatStartsIn(course.next_schedule.days_until, course.next_schedule.start_date_jalali)}
          </span>
        )}

        <div className="mt-auto pt-3">
          {price !== null ? (
            <>
              <span className="fw-bold">{formatPriceCompact(price)}</span>
              {discount !== null && course.price_toman && (
                <span className="ms-2 small text-muted text-decoration-line-through">
                  {formatPriceCompact(course.price_toman)}
                </span>
              )}
            </>
          ) : (
            // Never render an unknown price as zero.
            <span className="small text-muted">برای قیمت تماس بگیرید</span>
          )}
        </div>

        <div className="d-flex align-items-center justify-content-between small text-primary fw-medium mt-3 pt-2 border-top">
          مشاهده دوره
          <i className="bi bi-arrow-left" aria-hidden />
        </div>
      </div>
    </Link>
  );
}
