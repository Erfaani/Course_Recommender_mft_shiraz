'use client';

import { useEffect } from 'react';

import { api } from '@/lib/api';

/**
 * Records a course detail view, then renders nothing.
 *
 * A client component inside an otherwise server-rendered page: the event needs
 * the visitor's session id from `localStorage`, which only exists in the browser.
 * The request is fire-and-forget — analytics must never delay or break the page.
 */
export function TrackView({ courseId }: { courseId: number }) {
  useEffect(() => {
    void api.trackEvent({ course_id: courseId, event_type: 'detail_view' });
    // Runs once per course; re-firing on every render would inflate the count.
  }, [courseId]);

  return null;
}
