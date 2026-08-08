import type { Metadata } from 'next';
import Link from 'next/link';
import { Suspense } from 'react';

import { CourseBrowser } from '@/components/courses/course-browser';
import { SiteFooter } from '@/components/landing/site-footer';
import { Button } from '@/components/ui/button';
import { ThemeToggle } from '@/components/ui/theme-toggle';

export const metadata: Metadata = {
  title: 'همه دوره‌ها',
  description:
    'فهرست کامل دوره‌های آموزشی مجتمع فنی تهران نمایندگی شیراز، با امکان جست‌وجو و فیلتر بر اساس حوزه، سطح و بودجه.',
};

export default function CoursesPage() {
  return (
    <div className="min-h-dvh">
      <header className="sticky top-0 z-40 border-b border-border bg-background/80 backdrop-blur">
        <nav className="mx-auto flex h-16 max-w-6xl items-center justify-between px-4">
          <Link href="/" className="font-bold">
            مشاور هوشمند دوره‌ها
          </Link>
          <div className="flex items-center gap-2">
            <ThemeToggle />
            <Button asChild size="sm">
              <Link href="/wizard">یافتن دوره مناسب</Link>
            </Button>
          </div>
        </nav>
      </header>

      <main id="main" className="mx-auto max-w-6xl px-4 py-10">
        <div className="text-center">
          <h1 className="text-balance text-3xl font-bold sm:text-4xl">همه دوره‌ها</h1>
          <p className="mx-auto mt-4 max-w-xl text-pretty text-muted-foreground">
            دوره‌ها را مرور کنید، یا برای پیشنهاد شخصی‌سازی‌شده{' '}
            <Link href="/wizard" className="font-medium text-primary hover:underline">
              پرسشنامه را تکمیل کنید
            </Link>
            .
          </p>
        </div>

        {/* `CourseBrowser` reads the `category` query parameter via
            useSearchParams, which opts the subtree out of prerendering. The
            Suspense boundary lets the surrounding page stay static and render
            its heading immediately. */}
        <div className="mt-10">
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
    <div aria-busy="true">
      <div className="skeleton h-20 w-full" />
      <div className="mt-6 grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
        {Array.from({ length: 6 }).map((_, index) => (
          <div key={index} className="skeleton h-72" />
        ))}
      </div>
    </div>
  );
}
