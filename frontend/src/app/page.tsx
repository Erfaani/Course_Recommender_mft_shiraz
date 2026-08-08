import {
  ArrowLeft,
  BadgeCheck,
  BrainCircuit,
  ClipboardList,
  Route,
  Sparkles,
  Target,
} from 'lucide-react';
import Link from 'next/link';

import { CategoryGrid } from '@/components/landing/category-grid';
import { FaqSection } from '@/components/landing/faq-section';
import { FeaturedCourses } from '@/components/landing/featured-courses';
import { SiteFooter } from '@/components/landing/site-footer';
import { Button } from '@/components/ui/button';
import { ThemeToggle } from '@/components/ui/theme-toggle';
import { toPersianDigits } from '@/lib/format';

/**
 * Landing page.
 *
 * A server component: the hero, benefits and FAQ are static, so they render on
 * the server with no JavaScript cost. Only the sections that fetch live data
 * (`CategoryGrid`, `FeaturedCourses`) or need interaction are client components.
 *
 * Statistics are stated in honest, verifiable terms. There is no fabricated
 * "۹۸٪ satisfaction" figure — the platform has no such measurement, and inventing
 * one on a real institute's site would be misleading.
 */
export default function HomePage() {
  return (
    <div className="min-h-dvh">
      <header className="sticky top-0 z-40 border-b border-border bg-background/80 backdrop-blur">
        <nav className="mx-auto flex h-16 max-w-6xl items-center justify-between px-4">
          <Link href="/" className="flex items-center gap-2 font-bold">
            <span className="grid size-8 place-items-center rounded-lg bg-primary text-primary-foreground">
              <Sparkles className="size-4" aria-hidden />
            </span>
            مشاور هوشمند دوره‌ها
          </Link>
          <div className="flex items-center gap-1 sm:gap-3">
            <Link
              href="/courses"
              className="hidden px-3 text-sm font-medium text-muted-foreground transition-colors hover:text-foreground sm:block"
            >
              همه دوره‌ها
            </Link>
            <ThemeToggle />
            <Button asChild size="sm">
              <Link href="/wizard">شروع کنید</Link>
            </Button>
          </div>
        </nav>
      </header>

      <main id="main">
        {/* ------------------------------------------------------------ hero */}
        <section className="hero-glow relative overflow-hidden px-4 py-20 sm:py-28">
          <div className="mx-auto max-w-3xl text-center">
            <span className="inline-flex items-center gap-2 rounded-full border border-border bg-card/60 px-4 py-1.5 text-sm font-medium backdrop-blur">
              <BrainCircuit className="size-4 text-primary" aria-hidden />
              مجتمع فنی تهران — نمایندگی شیراز
            </span>

            <h1 className="mt-7 text-balance text-4xl font-extrabold leading-[1.25] sm:text-5xl">
              کدام دوره برای شما{' '}
              <span className="bg-gradient-to-l from-primary to-purple-500 bg-clip-text text-transparent">
                مناسب است؟
              </span>
            </h1>

            <p className="mx-auto mt-6 max-w-xl text-pretty text-lg leading-relaxed text-muted-foreground">
              به هفت پرسش کوتاه پاسخ دهید تا بر اساس هدف، سطح، بودجه و زمان شما،
              مناسب‌ترین دوره‌ها را با دلیل انتخاب پیشنهاد دهیم.
            </p>

            <div className="mt-9 flex flex-wrap items-center justify-center gap-3">
              <Button asChild size="lg">
                <Link href="/wizard">
                  یافتن دوره مناسب
                  <ArrowLeft className="size-4" aria-hidden />
                </Link>
              </Button>
              <Button asChild size="lg" variant="outline">
                <Link href="/courses">مرور دوره‌ها</Link>
              </Button>
            </div>

            <p className="mt-5 text-sm text-muted-foreground">
              بدون نیاز به ثبت‌نام — کمتر از {toPersianDigits(2)} دقیقه
            </p>
          </div>
        </section>

        {/* -------------------------------------------------------- benefits */}
        <section className="border-y border-border bg-muted/30 px-4 py-16">
          <div className="mx-auto max-w-6xl">
            <div className="grid gap-6 sm:grid-cols-2 lg:grid-cols-4">
              {BENEFITS.map((benefit) => (
                <article key={benefit.title} className="surface p-6">
                  <span className="grid size-11 place-items-center rounded-xl bg-primary/10">
                    <benefit.icon className="size-5 text-primary" aria-hidden />
                  </span>
                  <h3 className="mt-4 font-bold">{benefit.title}</h3>
                  <p className="mt-2 text-sm leading-relaxed text-muted-foreground">
                    {benefit.description}
                  </p>
                </article>
              ))}
            </div>
          </div>
        </section>

        {/* ---------------------------------------------------- how it works */}
        <section className="px-4 py-20">
          <div className="mx-auto max-w-5xl">
            <SectionHeading
              eyebrow="چگونه کار می‌کند"
              title="سه مرحله تا انتخاب درست"
              description="بدون جست‌وجوی طولانی در فهرست دوره‌ها و بدون حدس و گمان."
            />
            <ol className="mt-12 grid gap-8 md:grid-cols-3">
              {STEPS.map((step, index) => (
                <li key={step.title} className="relative">
                  <span className="text-5xl font-extrabold text-primary/15">
                    {toPersianDigits(index + 1)}
                  </span>
                  <h3 className="mt-2 text-lg font-bold">{step.title}</h3>
                  <p className="mt-2 text-sm leading-relaxed text-muted-foreground">
                    {step.description}
                  </p>
                </li>
              ))}
            </ol>
          </div>
        </section>

        {/* -------------------------------------------------- categories ---- */}
        <section className="border-t border-border bg-muted/30 px-4 py-20">
          <div className="mx-auto max-w-6xl">
            <SectionHeading
              eyebrow="حوزه‌های آموزشی"
              title="در چه زمینه‌ای می‌خواهید پیشرفت کنید؟"
            />
            <div className="mt-12">
              <CategoryGrid />
            </div>
          </div>
        </section>

        {/* ---------------------------------------------------- featured ---- */}
        <section className="px-4 py-20">
          <div className="mx-auto max-w-6xl">
            <SectionHeading
              eyebrow="دوره‌های منتخب"
              title="محبوب‌ترین دوره‌های این دوره زمانی"
            />
            <div className="mt-12">
              <FeaturedCourses />
            </div>
          </div>
        </section>

        {/* --------------------------------------------------------- faq ---- */}
        <section className="border-t border-border px-4 py-20">
          <div className="mx-auto max-w-3xl">
            <SectionHeading eyebrow="پرسش‌های متداول" title="سؤالی دارید؟" />
            <div className="mt-10">
              <FaqSection />
            </div>
          </div>
        </section>

        {/* --------------------------------------------------------- cta ---- */}
        <section className="px-4 pb-20">
          <div className="mx-auto max-w-4xl overflow-hidden rounded-2xl bg-gradient-to-l from-primary to-purple-600 p-10 text-center sm:p-14">
            <h2 className="text-balance text-3xl font-bold text-primary-foreground">
              آماده‌اید مسیر یادگیری خود را پیدا کنید؟
            </h2>
            <p className="mx-auto mt-4 max-w-lg text-pretty leading-relaxed text-primary-foreground/85">
              همین حالا شروع کنید. پاسخ‌های شما ذخیره می‌شود و هر زمان می‌توانید
              ادامه دهید.
            </p>
            <Button asChild size="lg" variant="secondary" className="mt-8">
              <Link href="/wizard">
                شروع پرسشنامه
                <ArrowLeft className="size-4" aria-hidden />
              </Link>
            </Button>
          </div>
        </section>
      </main>

      <SiteFooter />
    </div>
  );
}

function SectionHeading({
  eyebrow,
  title,
  description,
}: {
  eyebrow: string;
  title: string;
  description?: string;
}) {
  return (
    <div className="text-center">
      <span className="text-sm font-semibold text-primary">{eyebrow}</span>
      <h2 className="mt-2 text-balance text-3xl font-bold sm:text-4xl">{title}</h2>
      {description && (
        <p className="mx-auto mt-4 max-w-xl text-pretty text-muted-foreground">
          {description}
        </p>
      )}
    </div>
  );
}

const BENEFITS = [
  {
    icon: Target,
    title: 'متناسب با هدف شما',
    description:
      'پیشنهادها بر اساس هدف شغلی، سطح فعلی و بودجه شما انتخاب می‌شوند، نه فقط محبوبیت دوره.',
  },
  {
    icon: BadgeCheck,
    title: 'با دلیل روشن',
    description:
      'برای هر دوره توضیح می‌دهیم چرا پیشنهاد شده است؛ نکات قابل توجه را هم پنهان نمی‌کنیم.',
  },
  {
    icon: Route,
    title: 'مسیر یادگیری گام‌به‌گام',
    description:
      'ترتیب درست دوره‌ها را می‌بینید تا از پایه شروع کنید و به سطح پیشرفته برسید.',
  },
  {
    icon: ClipboardList,
    title: 'اطلاعات به‌روز',
    description:
      'دوره‌ها به‌صورت خودکار از سایت مجتمع فنی تهران نمایندگی شیراز به‌روزرسانی می‌شوند.',
  },
] as const;

const STEPS = [
  {
    title: 'به پرسش‌ها پاسخ دهید',
    description:
      'هفت پرسش کوتاه درباره هدف، سطح، حوزه‌های مورد علاقه، بودجه و زمان شما.',
  },
  {
    title: 'تحلیل هوشمند',
    description:
      'پاسخ‌های شما با محتوای دوره‌ها مقایسه می‌شود و مناسب‌ترین گزینه‌ها رتبه‌بندی می‌شوند.',
  },
  {
    title: 'پیشنهاد و مسیر یادگیری',
    description:
      'پنج دوره برتر با درصد تطابق، دلیل انتخاب و یک مسیر یادگیری مرحله‌به‌مرحله.',
  },
] as const;
