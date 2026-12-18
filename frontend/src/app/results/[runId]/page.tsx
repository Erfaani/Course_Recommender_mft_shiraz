import type { Metadata } from 'next';

import { DesignCredit } from '@/components/layout/design-credit';
import { SiteHeader } from '@/components/layout/site-header';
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
      <SiteHeader
        brand="مشاور هوشمند دوره‌ها"
        action={<NewQuestionnaireLink className="small text-muted text-decoration-none" />}
      />

      <main id="main" className="container py-5" style={{ maxWidth: '75rem' }}>
        <ResultsView runId={runId} />
      </main>

      <footer className="border-top py-4 text-center text-muted" style={{ fontSize: '0.8rem' }}>
        <DesignCredit className="mb-0" />
      </footer>
    </div>
  );
}
