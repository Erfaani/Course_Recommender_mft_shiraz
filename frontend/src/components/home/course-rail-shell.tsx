import Link from 'next/link';

import { DiscoveryCourseCard } from '@/components/home/discovery-course-card';
import type { CourseCard } from '@/lib/api';

const SKELETON_COUNT = 5;

/**
 * Title bar + horizontally-scrolling row, shared by every homepage discovery
 * section regardless of where its courses come from.
 *
 * One scroll-snapping flex row rather than a grid that reflows per
 * breakpoint: on a wide screen roughly four or five 16rem cards sit in the
 * viewport already, and on narrow screens the same row becomes the
 * swipeable strip the brief asks for — no separate mobile layout to keep in
 * sync with the desktop one.
 *
 * Renders nothing once loading has finished with zero items, so a section
 * backed by real but currently-empty data (e.g. no course has an upcoming
 * schedule yet) simply doesn't appear rather than showing an empty shelf.
 */
export function CourseRailShell({
  title,
  viewAllHref,
  isLoading,
  items,
}: {
  title: string;
  viewAllHref?: string;
  isLoading: boolean;
  items: CourseCard[] | null | undefined;
}) {
  if (!isLoading && (!items || items.length === 0)) return null;

  return (
    <div>
      <div className="d-flex align-items-center justify-content-between mb-3">
        <h2 className="h5 fw-bold mb-0">{title}</h2>
        {viewAllHref && (
          <Link
            href={viewAllHref}
            className="small text-primary text-decoration-none fw-medium text-nowrap"
          >
            مشاهده همه
            <i className="bi bi-arrow-left ms-1" aria-hidden />
          </Link>
        )}
      </div>

      <div
        className="d-flex gap-3 overflow-x-auto pb-2 stagger-grid"
        style={{ scrollSnapType: 'x proximity' }}
      >
        {items && items.length > 0
          ? items.map((course) => <DiscoveryCourseCard key={course.id} course={course} />)
          : Array.from({ length: SKELETON_COUNT }).map((_, index) => <RailSkeletonCard key={index} />)}
      </div>
    </div>
  );
}

function RailSkeletonCard() {
  return (
    <div className="card placeholder-glow flex-shrink-0" style={{ width: '16rem' }} aria-hidden>
      <span className="placeholder col-12 d-block" style={{ height: '9rem' }} />
      <div className="card-body">
        <span className="placeholder col-5 d-block mb-2" />
        <span className="placeholder col-9 d-block" style={{ height: '1.25rem' }} />
        <span className="placeholder col-7 d-block mt-2" />
      </div>
    </div>
  );
}
