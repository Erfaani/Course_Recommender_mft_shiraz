import type { Metadata } from 'next';

import { SiteHeader } from '@/components/layout/site-header';
import { Wizard } from '@/components/wizard/wizard';

export const metadata: Metadata = {
  title: 'یافتن دوره مناسب',
  description:
    'با پاسخ به چند پرسش کوتاه، مناسب‌ترین دوره‌های آموزشی را بر اساس هدف، سطح و بودجه خود پیدا کنید.',
  // A partially completed questionnaire is not useful as a search result.
  robots: { index: false, follow: true },
};

export default async function WizardPage({
  searchParams,
}: {
  searchParams: Promise<{ mode?: string }>;
}) {
  const { mode } = await searchParams;

  return (
    <div className="min-vh-100">
      <SiteHeader brand="مشاور هوشمند دوره‌ها" />

      <main id="main" className="container py-5">
        <Wizard mode={mode === 'text' ? 'text' : 'full'} />
      </main>
    </div>
  );
}
