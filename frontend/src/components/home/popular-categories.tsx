'use client';

import Link from 'next/link';
import useSWR from 'swr';

import { api } from '@/lib/api';

const VISIBLE_COUNT = 10;

/** «دسته‌بندی‌های محبوب» — a horizontally-scrolling row of category chips. */
export function PopularCategories() {
  const { data, isLoading } = useSWR('home-categories', () => api.getCategories(), {
    revalidateOnFocus: false,
    dedupingInterval: 300_000,
  });

  const items = data?.slice(0, VISIBLE_COUNT);
  if (!isLoading && (!items || items.length === 0)) return null;

  return (
    <div>
      <div className="d-flex align-items-center justify-content-between mb-3">
        <h2 className="h5 fw-bold mb-0">دسته‌بندی‌های محبوب</h2>
        <Link href="/courses" className="small text-primary text-decoration-none fw-medium text-nowrap">
          مشاهده همه
          <i className="bi bi-arrow-left ms-1" aria-hidden />
        </Link>
      </div>

      <div className="d-flex gap-2 overflow-x-auto pb-2">
        {items && items.length > 0
          ? items.map((category) => (
              <Link
                key={category.slug}
                href={`/courses?category=${encodeURIComponent(category.slug)}`}
                className="btn btn-outline-secondary btn-sm rounded-pill text-nowrap flex-shrink-0 d-inline-flex align-items-center gap-2"
              >
                <i className="bi bi-tag" aria-hidden />
                {category.name_fa}
              </Link>
            ))
          : Array.from({ length: 6 }).map((_, index) => (
              <span
                key={index}
                className="placeholder rounded-pill flex-shrink-0"
                style={{ width: '6rem', height: '2rem' }}
                aria-hidden
              />
            ))}
      </div>
    </div>
  );
}
