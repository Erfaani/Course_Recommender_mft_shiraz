'use client';

import { Award, Clock, Layers } from 'lucide-react';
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
      className="surface-interactive flex flex-col overflow-hidden"
    >
      <div className="relative">
        {course.image_url ? (
          /* eslint-disable-next-line @next/next/no-img-element -- served from the
             institute's WordPress host; see next.config.mjs remotePatterns. */
          <img
            src={course.image_url}
            alt={course.title_fa}
            loading="lazy"
            className="h-40 w-full object-cover"
          />
        ) : (
          <div className="grid h-40 w-full place-items-center bg-gradient-to-br from-primary/10 to-accent">
            <Layers className="size-8 text-primary/40" aria-hidden />
          </div>
        )}
        {discount !== null && (
          <Badge variant="destructive" className="absolute end-3 top-3">
            {toPersianDigits(discount)}٪ تخفیف
          </Badge>
        )}
      </div>

      <div className="flex flex-1 flex-col p-4">
        {course.primary_category && (
          <span className="text-xs font-medium text-primary">
            {course.primary_category.name_fa}
          </span>
        )}
        <h3 className="mt-1 line-clamp-2 text-pretty font-bold leading-snug">
          {course.title_fa}
        </h3>

        {course.summary && (
          <p className="mt-2 line-clamp-2 text-sm leading-relaxed text-muted-foreground">
            {course.summary}
          </p>
        )}

        {/* Facts render only when the institute actually published them. */}
        <div className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-muted-foreground">
          <span>{course.difficulty_label_fa}</span>
          {duration && (
            <span className="flex items-center gap-1">
              <Clock className="size-3.5" aria-hidden />
              {duration}
            </span>
          )}
          {course.provides_certificate && (
            <span className="flex items-center gap-1 text-success">
              <Award className="size-3.5" aria-hidden />
              گواهی
            </span>
          )}
        </div>

        <div className="mt-auto flex items-baseline gap-2 pt-4">
          {price !== null ? (
            <>
              <span className="font-bold">{formatPriceCompact(price)}</span>
              {discount !== null && course.price_toman && (
                <span className="text-xs text-muted-foreground line-through">
                  {formatPriceCompact(course.price_toman)}
                </span>
              )}
            </>
          ) : (
            // Never render an unknown price as zero.
            <span className="text-sm text-muted-foreground">برای قیمت تماس بگیرید</span>
          )}
        </div>
      </div>
    </Link>
  );
}
