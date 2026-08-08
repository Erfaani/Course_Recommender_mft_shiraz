import type { Metadata, Viewport } from 'next';
import localFont from 'next/font/local';

import { ThemeProvider } from '@/components/theme-provider';
import './globals.css';

/**
 * Vazirmatn — the de-facto standard open-source Persian UI typeface.
 *
 * Self-hosted rather than loaded from a CDN for three reasons: the Content
 * Security Policy in deploy/nginx/nginx.conf forbids external font hosts, Iranian
 * users often reach Google Fonts slowly or not at all, and `next/font/local`
 * inlines the `@font-face` rules so there is no layout shift on first paint.
 *
 * A variable font is used so weights 300–800 cost one file rather than six.
 */
const vazirmatn = localFont({
  src: [
    {
      path: '../../public/fonts/Vazirmatn[wght].woff2',
      weight: '300 800',
      style: 'normal',
    },
  ],
  variable: '--font-vazirmatn',
  display: 'swap',
  // Metric overrides keep the fallback close in size, minimising reflow.
  adjustFontFallback: false,
  fallback: ['Tahoma', 'Segoe UI', 'system-ui', 'sans-serif'],
});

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
  themeColor: [
    { media: '(prefers-color-scheme: light)', color: '#ffffff' },
    { media: '(prefers-color-scheme: dark)', color: '#0a0a0b' },
  ],
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    // `dir="rtl"` on <html> is what makes every logical CSS property
    // (padding-inline-start, text-align: start) resolve correctly, so the whole
    // UI mirrors without a single RTL-specific override.
    <html lang="fa" dir="rtl" suppressHydrationWarning>
      <body
        className={`${vazirmatn.variable} min-h-dvh bg-background font-sans text-foreground antialiased`}
      >
        <ThemeProvider
          attribute="class"
          defaultTheme="system"
          enableSystem
          disableTransitionOnChange
        >
          {/* Keyboard users need to bypass the nav; visually hidden until focused. */}
          <a
            href="#main"
            className="sr-only focus:not-sr-only focus:fixed focus:end-4 focus:top-4 focus:z-50 focus:rounded-lg focus:bg-primary focus:px-4 focus:py-2 focus:text-primary-foreground"
          >
            رفتن به محتوای اصلی
          </a>
          {children}
        </ThemeProvider>
      </body>
    </html>
  );
}
