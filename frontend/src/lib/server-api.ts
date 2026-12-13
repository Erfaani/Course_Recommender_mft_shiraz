/**
 * Server-side reads for pages rendered by Next.js itself.
 *
 * Calls the API over the internal network (`INTERNAL_API_URL`, `http://api:8000`
 * in Docker) and never throws: a page section whose data is unavailable is
 * left out rather than taking the page down. Results are cached by Next for
 * ten minutes, so the homepage costs the API one request per ten minutes.
 */

const INTERNAL_API = process.env.INTERNAL_API_URL ?? 'http://localhost:8000';

export interface TrackStep {
  skill_fa: string;
  aim_fa: string;
  /** Active courses (cohorts included) that teach this skill. */
  course_count: number;
}

export interface Track {
  id: string;
  interest: string;
  title_fa: string;
  steps: TrackStep[];
  covered_steps: number;
  course_count: number;
}

export async function getTracks(): Promise<Track[]> {
  try {
    const response = await fetch(`${INTERNAL_API}/api/v1/tracks`, {
      // Short: the API caches the summary itself (ten minutes, or one while the
      // catalogue is still empty), so this only bounds how stale a page can be.
      next: { revalidate: 60 },
      signal: AbortSignal.timeout(5000),
    });
    if (!response.ok) return [];
    return (await response.json()) as Track[];
  } catch {
    return [];
  }
}
