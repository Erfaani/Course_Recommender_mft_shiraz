import Link from 'next/link';

import { Badge } from '@/components/ui/badge';
import type { CourseCard } from '@/lib/api';
import { discountPercent, formatDuration, formatPriceCompact, toPersianDigits } from '@/lib/format';

/**
 * Course card for the catalogue grid.
 *
 * Links to the internal detail page rather than straight to the institute's site,
 * so a visitor can read extracted objectives and prerequisites before deciding —
 * and so the outbound click is attributable.
 */
export function CourseGridCard({ course }: { course: CourseCard }) {
  const price = course.sale_price_toman ?? course.price_toman;
  const discount = discountPercent(course.price_toman, course.sale_price_toman);
  const duration = formatDuration(course.duration_hours);

  return (
    <Link
      href={`/courses/${encodeURIComponent(course.slug)}`}
      className="card surface-interactive h-100 text-decoration-none text-body shadow-sm"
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
            style={{ height: '10rem', objectFit: 'cover' }}
          />
        ) : (
          <div className="d-grid bg-light" style={{ height: '10rem', placeItems: 'center' }}>
            <i className="bi bi-layers text-primary opacity-50" style={{ fontSize: '2rem' }} aria-hidden />
          </div>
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

        {course.summary && (
          <p
            className="small text-muted mt-2 mb-0"
            style={{ display: '-webkit-box', WebkitLineClamp: 2, WebkitBoxOrient: 'vertical', overflow: 'hidden' }}
          >
            {course.summary}
          </p>
        )}

        {/* Facts render only when the institute actually published them. */}
        <div className="d-flex flex-wrap align-items-center gap-3 small text-muted mt-2">
          <span>{course.difficulty_label_fa}</span>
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
      </div>
    </Link>
  );
}
