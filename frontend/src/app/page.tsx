import Link from 'next/link';

import { CourseRail } from '@/components/home/course-rail';
import {
  Benefits,
  EngineExplainer,
  ExampleRoadmap,
  FeaturedPaths,
  HowItWorks,
} from '@/components/home/home-sections';
import { PopularCategories } from '@/components/home/popular-categories';
import { RecommendedSection } from '@/components/home/recommended-section';
import { SiteFooter } from '@/components/landing/site-footer';
import { SiteHeader } from '@/components/layout/site-header';
import { getTracks } from '@/lib/server-api';

// Rendered per request so it never ships with data from build time, when the
// API is not running. The tracks fetch itself is cached briefly (lib/server-api.ts).
export const dynamic = 'force-dynamic';

/**
 * Landing page.
 *
 * The hero keeps the platform's original job: get a visitor into the
 * questionnaire as fast as possible. Below it, the discovery rails give a
 * visitor who isn't ready for the wizard yet something real to browse —
 * every section is backed by actual catalogue data (discounts, upcoming
 * schedules, popularity, recency) rather than invented stats, and a rail
 * with no qualifying courses today (e.g. "starting soon" until the next
 * sync publishes future schedules) simply doesn't render.
 */
export default async function HomePage() {
  const tracks = await getTracks();

  return (
    <div className="d-flex flex-column min-vh-100">
      <SiteHeader
        logo
        brand="مجتمع فنی تهران — نمایندگی شیراز"
        action={
          <Link
            href="/courses"
            className="d-none d-sm-inline-flex align-items-center gap-1 text-decoration-none text-muted small"
          >
            همه دوره‌ها
          </Link>
        }
      />

      <main id="main" className="flex-grow-1">
        <section
          aria-label="معرفی"
          className="hero-section d-flex align-items-center position-relative overflow-hidden"
        >
          <span className="hero-blob hero-blob-1" aria-hidden />
          <span className="hero-blob hero-blob-2" aria-hidden />
          <span className="hero-blob hero-blob-3" aria-hidden />

          <div className="container py-5 position-relative">
            <div className="mx-auto text-center hero-enter" style={{ maxWidth: '40rem' }}>
              <span className="d-inline-flex align-items-center gap-2 rounded-pill bg-primary-subtle text-primary-emphasis small fw-medium px-3 py-1 mb-3">
                <i className="bi bi-stars" aria-hidden />
                مشاور هوشمند دوره‌های مجتمع فنی شیراز
              </span>

              <h1 className="display-5 fw-bold">دوره مناسب خودت رو پیدا کن 🎯</h1>
              <p className="mt-3 fs-5 text-muted">
                با پاسخ به چند سؤال کوتاه، مناسب‌ترین دوره‌های مجتمع فنی شیراز رو پیدا کن.
              </p>
              <div className="d-flex flex-column flex-sm-row justify-content-center gap-2 mt-4">
                <Link href="/wizard" className="btn btn-primary btn-lg px-5 shadow-sm">
                  شروع پیشنهاد دوره
                  <i className="bi bi-arrow-left ms-2" aria-hidden />
                </Link>
                <Link href="/wizard?mode=text" className="btn btn-outline-primary btn-lg px-4">
                  <i className="bi bi-pencil me-2" aria-hidden />
                  خودم می‌نویسم
                </Link>
              </div>

              <div
                className="row row-cols-3 g-2 g-sm-3 mt-4 mx-auto stagger-grid"
                style={{ maxWidth: '30rem' }}
              >
                <HeroStat icon="lightning-charge-fill" label="کمتر از ۲ دقیقه" />
                <HeroStat icon="incognito" label="بدون نیاز به ثبت‌نام" />
                <HeroStat icon="graph-up-arrow" label="پیشنهاد مخصوص شما" />
              </div>
            </div>
          </div>
        </section>

        <HowItWorks />
        <EngineExplainer />
        <ExampleRoadmap tracks={tracks} />
        <FeaturedPaths tracks={tracks} />

        <section className="py-5 bg-light">
          <div className="container reveal">
            <PopularCategories />
          </div>
        </section>

        <section className="py-5">
          <div className="container reveal">
            <CourseRail
              title="🔥 بیشترین تخفیف"
              sort="discount"
              viewAllHref="/courses?sort=discount"
            />
          </div>
        </section>

        <section className="py-5">
          <div className="container reveal">
            <CourseRail
              title="⏰ دوره‌های نزدیک به شروع"
              sort="starting_soon"
              viewAllHref="/courses?sort=starting_soon"
            />
          </div>
        </section>

        <section className="py-5 bg-light">
          <div className="container reveal">
            <CourseRail
              title="⭐ محبوب‌ترین دوره‌ها"
              sort="popular"
              viewAllHref="/courses?sort=popular"
            />
          </div>
        </section>

        <section className="py-5">
          <div className="container reveal">
            <RecommendedSection />
          </div>
        </section>

        <section className="py-5 bg-light">
          <div className="container reveal">
            <CourseRail
              title="🆕 جدیدترین دوره‌ها"
              sort="newest"
              viewAllHref="/courses?sort=newest"
            />
          </div>
        </section>

        <Benefits />

        <section className="py-5">
          <div className="container text-center reveal">
            <div
              className="surface-interactive card border-0 shadow-sm p-5 mx-auto"
              style={{ maxWidth: '40rem' }}
            >
              <h2 className="h4 fw-bold">هنوز مطمئن نیستی کدوم دوره مناسبته؟</h2>
              <p className="text-muted mt-2 mb-4">
                با پاسخ به چند سؤال کوتاه، مناسب‌ترین دوره‌ها رو بهت پیشنهاد می‌دیم.
              </p>
              <Link href="/wizard" className="btn btn-primary btn-lg mx-auto px-5">
                شروع پیشنهاد دوره
                <i className="bi bi-arrow-left ms-2" aria-hidden />
              </Link>
            </div>
          </div>
        </section>
      </main>

      <SiteFooter />
    </div>
  );
}

function HeroStat({ icon, label }: { icon: string; label: string }) {
  return (
    <div className="col">
      <div className="surface-interactive card border-0 shadow-sm h-100 p-2 p-sm-3 text-center">
        <span
          className="d-grid mx-auto rounded-circle bg-primary bg-opacity-10 text-primary mb-2"
          style={{ width: '2.25rem', height: '2.25rem', placeItems: 'center' }}
        >
          <i className={`bi bi-${icon}`} aria-hidden />
        </span>
        <span className="small fw-medium">{label}</span>
      </div>
    </div>
  );
}
