import type { Metadata } from 'next';
import Link from 'next/link';
import { Suspense } from 'react';

import { CourseBrowser } from '@/components/courses/course-browser';
import { SiteFooter } from '@/components/landing/site-footer';

export const metadata: Metadata = {
  title: 'همه دوره‌ها',
  description:
    'فهرست کامل دوره‌های آموزشی مجتمع فنی تهران نمایندگی شیراز، با امکان جست‌وجو و فیلتر بر اساس حوزه، سطح و بودجه.',
};

export default function CoursesPage() {
  return (
    <div className="min-vh-100">
      <header className="sticky-top border-bottom bg-white">
        <nav className="container d-flex align-items-center justify-content-between" style={{ height: '4rem' }}>
          <Link href="/" className="fw-bold text-decoration-none text-dark">
            مشاور هوشمند دوره‌ها
          </Link>
          <Link href="/wizard" className="btn btn-primary btn-sm">
            یافتن دوره مناسب
          </Link>
        </nav>
      </header>

      <main id="main" className="container py-5">
        <div className="text-center">
          <h1 className="display-6 fw-bold">همه دوره‌ها</h1>
          <p className="mx-auto mt-3 text-muted" style={{ maxWidth: '36rem' }}>
            دوره‌ها را مرور کنید، یا برای پیشنهاد شخصی‌سازی‌شده{' '}
            <Link href="/wizard" className="fw-medium">
              پرسشنامه را تکمیل کنید
            </Link>
            .
          </p>
        </div>

        {/* `CourseBrowser` reads the `category` query parameter via
            useSearchParams, which opts the subtree out of prerendering. The
            Suspense boundary lets the surrounding page stay static and render
            its heading immediately. */}
        <div className="mt-5">
          <Suspense fallback={<BrowserSkeleton />}>
            <CourseBrowser />
          </Suspense>
        </div>
      </main>

      <SiteFooter />
    </div>
  );
}

function BrowserSkeleton() {
  return (
    <div aria-busy="true" className="placeholder-glow">
      <span className="placeholder col-12 d-block" style={{ height: '5rem' }} />
      <div className="row row-cols-1 row-cols-sm-2 row-cols-lg-3 g-4 mt-1">
        {Array.from({ length: 6 }).map((_, index) => (
          <div className="col" key={index}>
            <span className="placeholder col-12 d-block rounded-3" style={{ height: '18rem' }} />
          </div>
        ))}
      </div>
    </div>
  );
}
