import Link from 'next/link';

import { SiteFooter } from '@/components/landing/site-footer';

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
      <header className="border-bottom bg-white">
        <nav className="container d-flex align-items-center justify-content-between py-3">
          <Link href="/" className="d-flex align-items-center gap-2 fw-bold text-decoration-none text-dark">
            <span
              className="d-grid rounded-2 bg-primary text-white"
              style={{ width: '2rem', height: '2rem', placeItems: 'center' }}
            >
              <i className="bi bi-mortarboard" aria-hidden />
            </span>
            مجتمع فنی تهران — شیراز
          </Link>
          <Link href="/courses" className="d-none d-sm-inline-block text-decoration-none text-muted small">
            همه دوره‌ها
          </Link>
        </nav>
      </header>

      <main id="main" className="hero-section flex-grow-1 d-flex align-items-center position-relative overflow-hidden">
        <span className="hero-blob hero-blob-1" aria-hidden />
        <span className="hero-blob hero-blob-2" aria-hidden />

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

            <div className="d-flex flex-wrap justify-content-center gap-3 gap-sm-4 mt-4">
              <span className="d-inline-flex align-items-center gap-1 small text-muted">
                <i className="bi bi-lightning-charge-fill text-primary" aria-hidden />
                کمتر از ۲ دقیقه
              </span>
              <span className="d-inline-flex align-items-center gap-1 small text-muted">
                <i className="bi bi-incognito text-primary" aria-hidden />
                بدون نیاز به ثبت‌نام
              </span>
              <span className="d-inline-flex align-items-center gap-1 small text-muted">
                <i className="bi bi-graph-up-arrow text-primary" aria-hidden />
                پیشنهاد شخصی‌سازی‌شده
              </span>
            </div>
          </div>
        </div>
      </main>

      <SiteFooter />
    </div>
  );
}
