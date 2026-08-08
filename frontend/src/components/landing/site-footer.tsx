import { Mail, MapPin, Phone } from 'lucide-react';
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
    <footer className="border-t border-border bg-muted/30">
      <div className="mx-auto max-w-6xl px-4 py-14">
        <div className="grid gap-10 sm:grid-cols-2 lg:grid-cols-4">
          <div className="lg:col-span-2">
            <h2 className="font-bold">مشاور هوشمند دوره‌ها</h2>
            <p className="mt-3 max-w-md text-pretty text-sm leading-relaxed text-muted-foreground">
              سامانه پیشنهاد دوره برای مجتمع فنی تهران — نمایندگی شیراز. این سامانه
              به شما در انتخاب دوره کمک می‌کند؛ ثبت‌نام و اطلاعات نهایی از طریق سایت
              رسمی آموزشگاه انجام می‌شود.
            </p>
          </div>

          <nav aria-label="پیوندها">
            <h3 className="font-semibold">دسترسی سریع</h3>
            <ul className="mt-4 space-y-2.5 text-sm text-muted-foreground">
              <li>
                <Link href="/wizard" className="hover:text-foreground">
                  یافتن دوره مناسب
                </Link>
              </li>
              <li>
                <Link href="/courses" className="hover:text-foreground">
                  همه دوره‌ها
                </Link>
              </li>
              <li>
                <a
                  href="https://mftshiraz.ir"
                  target="_blank"
                  rel="noopener noreferrer"
                  className="hover:text-foreground"
                >
                  سایت رسمی آموزشگاه
                </a>
              </li>
            </ul>
          </nav>

          <div>
            <h3 className="font-semibold">تماس</h3>
            <ul className="mt-4 space-y-2.5 text-sm text-muted-foreground">
              <li className="flex items-center gap-2">
                <Phone className="size-4 shrink-0" aria-hidden />
                {/* `latin` isolates the LTR run so the digits do not reorder. */}
                <a href="tel:07136292293" className="latin hover:text-foreground">
                  {toPersianDigits('071-36292293')}
                </a>
              </li>
              <li className="flex items-center gap-2">
                <Mail className="size-4 shrink-0" aria-hidden />
                <a href="mailto:mftshz@gmail.com" className="latin hover:text-foreground">
                  mftshz@gmail.com
                </a>
              </li>
              <li className="flex items-start gap-2">
                <MapPin className="mt-0.5 size-4 shrink-0" aria-hidden />
                <span>شیراز</span>
              </li>
            </ul>
          </div>
        </div>

        <div className="mt-12 border-t border-border pt-6 text-center text-xs text-muted-foreground">
          <p>
            قیمت‌ها و اطلاعات دوره‌ها از سایت رسمی آموزشگاه دریافت می‌شود و ممکن است
            تغییر کند. برای اطلاعات قطعی، صفحه رسمی هر دوره را ببینید.
          </p>
        </div>
      </div>
    </footer>
  );
}
