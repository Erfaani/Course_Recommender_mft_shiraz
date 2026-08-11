import type { Metadata } from 'next';
import Link from 'next/link';

import { ResultsView } from '@/components/recommendation/results-view';
import { NewQuestionnaireLink } from '@/components/wizard/new-questionnaire-link';

export const metadata: Metadata = {
  title: 'دوره‌های پیشنهادی شما',
  description: 'دوره‌های آموزشی پیشنهادی بر اساس پاسخ‌های شما.',
  // Results are personal to one session; they must not be indexed.
  robots: { index: false, follow: false },
};

export default async function ResultsPage({
  params,
}: {
  params: Promise<{ runId: string }>;
}) {
  // Next.js 15 makes route params async.
  const { runId } = await params;

  return (
    <div className="min-vh-100">
      <header className="sticky-top border-bottom bg-white">
        <div className="container d-flex align-items-center justify-content-between" style={{ height: '4rem' }}>
          <Link href="/" className="fw-bold text-decoration-none text-dark">
            مشاور هوشمند دوره‌ها
          </Link>
          <NewQuestionnaireLink className="small text-muted text-decoration-none" />
        </div>
      </header>

      <main id="main" className="container py-5" style={{ maxWidth: '75rem' }}>
        <ResultsView runId={runId} />
      </main>
    </div>
  );
}
