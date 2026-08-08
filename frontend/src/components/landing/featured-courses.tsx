'use client';

import { Award, Clock } from 'lucide-react';
import useSWR from 'swr';

import { Badge } from '@/components/ui/badge';
import { api, type CourseCard } from '@/lib/api';
import { discountPercent, formatDuration, formatPriceCompact, toPersianDigits } from '@/lib/format';

/** Popular courses for the landing page. */
export function FeaturedCourses() {
  const { data, error, isLoading } = useSWR<CourseCard[]>(
    'featured-courses',
    () => api.getFeaturedCourses(8),
    { revalidateOnFocus: false, dedupingInterval: 300_000 },
  );

  if (isLoading) {
    return (
      <div className="grid gap-5 sm:grid-cols-2 lg:grid-cols-4" aria-busy="true">
        {Array.from({ length: 4 }).map((_, index) => (
          <div key={index} className="surface overflow-hidden">
            <div className="skeleton h-36 w-full" />
            <div className="space-y-3 p-4">
              <div className="skeleton h-4 w-20" />
              <div className="skeleton h-5 w-full" />
              <div className="skeleton h-4 w-24" />
            </div>
          </div>
        ))}
      </div>
    );
  }

  if (error || !data || data.length === 0) {
    // Before the first synchronisation the catalogue is empty. Say so plainly
    // rather than rendering an unexplained blank area.
    return (
      <p className="text-center text-sm text-muted-foreground">
        دوره‌ای برای نمایش موجود نیست.
      </p>
    );
  }

  return (
    <div className="grid gap-5 sm:grid-cols-2 lg:grid-cols-4">
      {data.map((course) => {
        const price = course.sale_price_toman ?? course.price_toman;
        const discount = discountPercent(course.price_toman, course.sale_price_toman);
        const duration = formatDuration(course.duration_hours);

        return (
          <a
            key={course.id}
            href={course.url}
            target="_blank"
            rel="noopener noreferrer"
            className="surface-interactive flex flex-col overflow-hidden"
          >
            <div className="relative">
              {course.image_url ? (
                /* eslint-disable-next-line @next/next/no-img-element */
                <img
                  src={course.image_url}
                  alt={course.title_fa}
                  loading="lazy"
                  className="h-36 w-full object-cover"
                />
              ) : (
                <div className="h-36 w-full bg-gradient-to-br from-primary/10 to-accent" />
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

              <div className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-muted-foreground">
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

              <div className="mt-auto pt-4 text-sm font-bold">
                {/* Never render an unknown price as zero. */}
                {price !== null ? formatPriceCompact(price) : (
                  <span className="font-normal text-muted-foreground">
                    برای قیمت تماس بگیرید
                  </span>
                )}
              </div>
            </div>
          </a>
        );
      })}
    </div>
  );
}
