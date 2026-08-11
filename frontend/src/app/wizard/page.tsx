import type { Metadata } from 'next';
import Link from 'next/link';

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
    <div className="min-vh-100">
      <header className="sticky-top border-bottom bg-white">
        <div className="container d-flex align-items-center justify-content-between" style={{ height: '4rem' }}>
          <Link href="/" className="fw-bold text-decoration-none text-dark">
            مشاور هوشمند دوره‌ها
          </Link>
        </div>
      </header>

      <main id="main" className="container py-5">
        <Wizard />
      </main>
    </div>
  );
}
