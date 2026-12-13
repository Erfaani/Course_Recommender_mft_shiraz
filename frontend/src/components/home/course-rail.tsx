'use client';

import useSWR from 'swr';

import { CourseRailShell } from '@/components/home/course-rail-shell';
import { api } from '@/lib/api';

/** A homepage rail backed directly by `GET /v1/courses?sort=...`. */
export function CourseRail({
  title,
  sort,
  viewAllHref,
  pageSize = 10,
}: {
  title: string;
  sort: string;
  viewAllHref?: string;
  pageSize?: number;
}) {
  const { data, isLoading } = useSWR(
    ['home-rail', sort, pageSize],
    () => api.listCourses({ sort, page_size: pageSize }),
    { revalidateOnFocus: false, dedupingInterval: 300_000 },
  );

  return (
    <CourseRailShell title={title} viewAllHref={viewAllHref} isLoading={isLoading} items={data?.items} />
  );
}
