import Link from 'next/link';

import { SiteFooter } from '@/components/landing/site-footer';
import { SiteHeader } from '@/components/layout/site-header';

/**
 * Landing page.
 *
 * Deliberately minimal: the platform's whole job is to get a visitor into
 * the questionnaire as fast as possible. Enter → Start Questionnaire →
 * Answer Questions → See Recommendations → View Course is the entire
 * intended journey, and the homepage's only responsibility is the first
 * arrow. No feature grid, no testimonials, no pricing, no blog — see the
 * brief for why.
 */
export default function HomePage() {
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

      <main id="main" className="hero-section flex-grow-1 d-flex align-items-center position-relative overflow-hidden">
        <span className="hero-blob hero-blob-1" aria-hidden />
        <span className="hero-blob hero-blob-2" aria-hidden />
        <span className="hero-blob hero-blob-3" aria-hidden />

        <div className="container py-5 position-relative">
          <div className="mx-auto text-center" style={{ maxWidth: '40rem' }}>
            <span
              className="d-inline-flex align-items-center gap-2 rounded-pill bg-primary-subtle text-primary-emphasis small fw-medium px-3 py-1 mb-3"
            >
              <i className="bi bi-stars" aria-hidden />
              مشاور هوشمند دوره‌های مجتمع فنی شیراز
            </span>

            <h1 className="display-5 fw-bold">دوره مناسب خودت رو پیدا کن 🎯</h1>
            <p className="mt-3 fs-5 text-muted">
              با پاسخ به چند سؤال کوتاه، مناسب‌ترین دوره‌های مجتمع فنی شیراز رو پیدا
              کن.
            </p>
            <Link href="/wizard" className="btn btn-primary btn-lg mt-4 px-5 shadow-sm">
              شروع پیشنهاد دوره
              <i className="bi bi-arrow-left ms-2" aria-hidden />
            </Link>

            <div className="row row-cols-3 g-2 g-sm-3 mt-4 mx-auto stagger-grid" style={{ maxWidth: '30rem' }}>
              <HeroStat icon="lightning-charge-fill" label="کمتر از ۲ دقیقه" />
              <HeroStat icon="incognito" label="بدون نیاز به ثبت‌نام" />
              <HeroStat icon="graph-up-arrow" label="پیشنهاد شخصی‌سازی‌شده" />
            </div>
          </div>
        </div>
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
