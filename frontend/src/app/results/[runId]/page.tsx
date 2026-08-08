import type { Metadata } from 'next';
import Link from 'next/link';

import { ResultsView } from '@/components/recommendation/results-view';
import { ThemeToggle } from '@/components/ui/theme-toggle';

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
    <div className="min-h-dvh">
      <header className="sticky top-0 z-40 border-b border-border bg-background/80 backdrop-blur">
        <div className="mx-auto flex h-16 max-w-6xl items-center justify-between px-4">
          <Link href="/" className="font-bold">
            مشاور هوشمند دوره‌ها
          </Link>
          <div className="flex items-center gap-2">
            <Link
              href="/wizard"
              className="text-sm font-medium text-muted-foreground hover:text-foreground"
            >
              پرسشنامه جدید
            </Link>
            <ThemeToggle />
          </div>
        </div>
      </header>

      <main id="main" className="mx-auto max-w-5xl px-4 py-10 sm:py-14">
        <ResultsView runId={runId} />
      </main>
    </div>
  );
}
