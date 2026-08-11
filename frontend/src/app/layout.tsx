import type { Metadata, Viewport } from 'next';

import '@/styles/fonts.css';
import '@/styles/bootstrap-custom.scss';
import 'bootstrap-icons/font/bootstrap-icons.css';

export const metadata: Metadata = {
  title: {
    default: 'مشاور هوشمند دوره‌ها | مجتمع فنی تهران - نمایندگی شیراز',
    template: '%s | مشاور هوشمند دوره‌ها',
  },
  description:
    'با پاسخ به چند پرسش کوتاه، مناسب‌ترین دوره‌های آموزشی مجتمع فنی تهران نمایندگی شیراز را بر اساس هدف، سطح، بودجه و علاقه خود پیدا کنید.',
  keywords: [
    'مجتمع فنی تهران',
    'شیراز',
    'دوره آموزشی',
    'مشاور آموزشی',
    'انتخاب دوره',
    'آموزش برنامه نویسی',
    'آموزش حسابداری',
  ],
  authors: [{ name: 'مجتمع فنی تهران - نمایندگی شیراز' }],
  openGraph: {
    type: 'website',
    locale: 'fa_IR',
    siteName: 'مشاور هوشمند دوره‌ها',
    title: 'مشاور هوشمند انتخاب دوره',
    description: 'مناسب‌ترین دوره آموزشی خود را در چند دقیقه پیدا کنید.',
  },
  robots: { index: true, follow: true },
  formatDetection: { telephone: false },
};

export const viewport: Viewport = {
  width: 'device-width',
  initialScale: 1,
  themeColor: '#ffffff',
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    // `dir="rtl"` on <html> is what makes Bootstrap's logical CSS properties
    // (margin-inline-start, text-align: start) resolve correctly, so the
    // whole UI mirrors without a single RTL-specific override.
    <html lang="fa" dir="rtl">
      <body>
        {/* Keyboard users need to bypass the nav; visually hidden until focused. */}
        <a href="#main" className="visually-hidden-focusable visually-hidden-focusable-fixed btn btn-primary">
          رفتن به محتوای اصلی
        </a>
        {children}
      </body>
    </html>
  );
}
