import type { Metadata } from 'next';
import Link from 'next/link';

import { ThemeToggle } from '@/components/ui/theme-toggle';
import { Wizard } from '@/components/wizard/wizard';

export const metadata: Metadata = {
  title: 'یافتن دوره مناسب',
  description:
    'با پاسخ به چند پرسش کوتاه، مناسب‌ترین دوره‌های آموزشی را بر اساس هدف، سطح و بودجه خود پیدا کنید.',
  // A partially completed questionnaire is not useful as a search result.
  robots: { index: false, follow: true },
};

export default function WizardPage() {
  return (
    <div className="min-h-dvh">
      <header className="sticky top-0 z-40 border-b border-border bg-background/80 backdrop-blur">
        <div className="mx-auto flex h-16 max-w-6xl items-center justify-between px-4">
          <Link href="/" className="font-bold">
            مشاور هوشمند دوره‌ها
          </Link>
          <ThemeToggle />
        </div>
      </header>

      <main id="main" className="px-4 py-12 sm:py-16">
        <Wizard />
      </main>
    </div>
  );
}
