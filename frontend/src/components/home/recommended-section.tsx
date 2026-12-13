'use client';

import useSWR from 'swr';

import { CourseRailShell } from '@/components/home/course-rail-shell';
import { api, getSessionId } from '@/lib/api';

/**
 * «پیشنهاد شده برای شما» — real personalization for a returning visitor who
 * already answered the questionnaire at some point, trending courses for
 * everyone else.
 *
 * Deliberately does not start a new session just to try personalizing a
 * first-time visitor's homepage: `getSessionId()` only returns non-null once
 * the wizard has actually been used in this browser, so a plain landing on
 * "/" never creates a `UserSession` row. Only when a stored id already
 * exists is it resumed (via the idempotent `POST /v1/sessions`, not the
 * heavy recommendation engine) to check whether it carries real answers.
 */
export function RecommendedSection() {
  const existingSessionId = getSessionId();

  const { data: session, error: sessionError } = useSWR(
    existingSessionId ? ['home-session-check'] : null,
    () => api.startSession(),
    { revalidateOnFocus: false, dedupingInterval: 300_000 },
  );

  const hasAnswers = !!session && Object.keys(session.answers ?? {}).length > 0;
  const sessionSettled = !existingSessionId || !!session || !!sessionError;

  const { data: recommendations, isLoading: loadingRecommendations } = useSWR(
    hasAnswers ? ['home-recommendations', session.session_id] : null,
    () => api.getRecommendations(session!.session_id, { topN: 10 }),
    { revalidateOnFocus: false, dedupingInterval: 300_000 },
  );

  // Fallback fetches once we know personalization either isn't available or
  // came back empty - never in parallel with a still-pending real attempt.
  const needsFallback =
    sessionSettled && (!hasAnswers || (!loadingRecommendations && recommendations?.items.length === 0));

  const { data: fallback, isLoading: loadingFallback } = useSWR(
    needsFallback ? ['home-recommendations-fallback'] : null,
    () => api.getFeaturedCourses(10),
    { revalidateOnFocus: false, dedupingInterval: 300_000 },
  );

  const personalizedItems = recommendations?.items.map((item) => item.course);
  const items = hasAnswers ? personalizedItems : fallback;
  const isLoading = hasAnswers ? loadingRecommendations : !sessionSettled || loadingFallback;

  return (
    <CourseRailShell
      title="🎯 پیشنهاد شده برای شما"
      viewAllHref="/wizard"
      isLoading={isLoading}
      items={items}
    />
  );
}
