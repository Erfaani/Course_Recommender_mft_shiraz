'use client';

import Link from 'next/link';
import useSWR from 'swr';

import { Icon } from '@/components/ui/icon';
import { api, type Category } from '@/lib/api';

/**
 * Subject categories, loaded from the API.
 *
 * The backend already excludes the catch-all «دوره ها» bucket and the archived
 * «دوره های برگزاره شده» bucket, so anything returned here is a real subject the
 * user can meaningfully choose.
 */
export function CategoryGrid() {
  const { data, error, isLoading } = useSWR<Category[]>(
    'categories',
    () => api.getCategories(),
    // Categories change only when the institute restructures its catalogue.
    { revalidateOnFocus: false, dedupingInterval: 300_000 },
  );

  if (isLoading) {
    return (
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4" aria-busy="true">
        {Array.from({ length: 8 }).map((_, index) => (
          <div key={index} className="skeleton h-24" />
        ))}
      </div>
    );
  }

  // A failed side-section must not break the page; it simply renders nothing.
  if (error || !data || data.length === 0) return null;

  return (
    <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
      {data.map((category) => (
        <Link
          key={category.slug}
          href={`/courses?category=${encodeURIComponent(category.slug)}`}
          className="surface-interactive group flex items-center gap-3 p-5"
        >
          <span className="grid size-11 shrink-0 place-items-center rounded-xl bg-primary/10 transition-colors group-hover:bg-primary group-hover:text-primary-foreground">
            <Icon name={category.icon ?? 'layout'} className="size-5 text-primary group-hover:text-primary-foreground" />
          </span>
          <span className="min-w-0 font-semibold leading-snug">{category.name_fa}</span>
        </Link>
      ))}
    </div>
  );
}
