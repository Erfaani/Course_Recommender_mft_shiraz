import Link from 'next/link';

import { toPersianDigits } from '@/lib/format';

/**
 * Site footer.
 *
 * Contact details are the institute's real published numbers, taken from its
 * course pages. The disclaimer is deliberate: this platform recommends, it does
 * not enrol, and the user must know where the authoritative information lives.
 */
export function SiteFooter() {
  return (
    <footer className="border-top bg-light">
      <div className="container py-5">
        <div className="row g-4">
          <div className="col-12 col-lg-6">
            <h2 className="h6 fw-bold">مشاور هوشمند دوره‌ها</h2>
            <p className="mt-2 text-muted small" style={{ maxWidth: '32rem' }}>
              سامانه پیشنهاد دوره برای مجتمع فنی تهران — نمایندگی شیراز. این سامانه
              به شما در انتخاب دوره کمک می‌کند؛ ثبت‌نام و اطلاعات نهایی از طریق سایت
              رسمی آموزشگاه انجام می‌شود.
            </p>
          </div>

          <nav className="col-6 col-lg-3" aria-label="پیوندها">
            <h3 className="h6 fw-semibold">دسترسی سریع</h3>
            <ul className="list-unstyled mt-3 small text-muted">
              <li className="mb-2">
                <Link href="/wizard" className="link-secondary link-underline-opacity-0">
                  یافتن دوره مناسب
                </Link>
              </li>
              <li className="mb-2">
                <Link href="/courses" className="link-secondary link-underline-opacity-0">
                  همه دوره‌ها
                </Link>
              </li>
              <li className="mb-2">
                <a
                  href="https://mftshiraz.ir"
                  target="_blank"
                  rel="noopener noreferrer"
                  className="link-secondary link-underline-opacity-0"
                >
                  سایت رسمی آموزشگاه
                </a>
              </li>
            </ul>
          </nav>

          <div className="col-6 col-lg-3">
            <h3 className="h6 fw-semibold">تماس</h3>
            <ul className="list-unstyled mt-3 small text-muted">
              <li className="mb-2 d-flex align-items-center gap-2">
                <i className="bi bi-telephone flex-shrink-0" aria-hidden />
                <a href="tel:07136292293" className="latin link-secondary link-underline-opacity-0">
                  {toPersianDigits('071-36292293')}
                </a>
              </li>
              <li className="mb-2 d-flex align-items-center gap-2">
                <i className="bi bi-envelope flex-shrink-0" aria-hidden />
                <a href="mailto:mftshz@gmail.com" className="latin link-secondary link-underline-opacity-0">
                  mftshz@gmail.com
                </a>
              </li>
              <li className="d-flex align-items-center gap-2">
                <i className="bi bi-geo-alt flex-shrink-0" aria-hidden />
                <span>شیراز</span>
              </li>
            </ul>
          </div>
        </div>

        <div className="mt-4 pt-4 border-top text-center text-muted" style={{ fontSize: '0.8rem' }}>
          <p className="mb-0">
            قیمت‌ها و اطلاعات دوره‌ها از سایت رسمی آموزشگاه دریافت می‌شود و ممکن است
            تغییر کند. برای اطلاعات قطعی، صفحه رسمی هر دوره را ببینید.
          </p>
          <p className="mt-2 mb-0">
            طراحی و توسعه توسط{' '}
            <a
              href="https://www.linkedin.com/in/erfanjouybar"
              target="_blank"
              rel="noopener noreferrer"
              className="link-secondary fw-semibold"
            >
              عرفان جویبار
              <i className="bi bi-linkedin ms-1" aria-hidden />
            </a>
          </p>
        </div>
      </div>
    </footer>
  );
}
