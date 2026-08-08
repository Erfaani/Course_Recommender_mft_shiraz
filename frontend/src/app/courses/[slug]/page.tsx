import {
  Award,
  Calendar,
  CheckCircle2,
  Clock,
  ExternalLink,
  Info,
  Layers,
  MapPin,
  User,
  Users,
} from 'lucide-react';
import type { Metadata } from 'next';
import Link from 'next/link';
import { notFound } from 'next/navigation';

import { SiteFooter } from '@/components/landing/site-footer';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { ThemeToggle } from '@/components/ui/theme-toggle';
import { TrackView } from '@/components/courses/track-view';
import type { CourseDetail } from '@/lib/api';
import {
  discountPercent,
  formatDuration,
  formatPrice,
  formatSessions,
  formatWeekdays,
  toPersianDigits,
} from '@/lib/format';

/**
 * Course detail page.
 *
 * Fetched server-side so the page is indexable and renders without client
 * JavaScript. The API is called through `INTERNAL_API_URL`, which stays on the
 * Docker network — the browser-facing `NEXT_PUBLIC_API_URL` would route back out
 * through nginx for no reason.
 */

const INTERNAL_API = process.env.INTERNAL_API_URL ?? 'http://localhost:8000';

async function fetchCourse(slug: string): Promise<CourseDetail | null> {
  try {
    const response = await fetch(
      `${INTERNAL_API}/api/v1/courses/${encodeURIComponent(slug)}`,
      // Course data changes only when the institute updates it and a sync runs,
      // so a 5-minute cache is generous and keeps the page fast.
      { next: { revalidate: 300 } },
    );
    if (!response.ok) return null;
    return (await response.json()) as CourseDetail;
  } catch {
    // A backend outage should render the not-found page rather than a stack trace.
    return null;
  }
}

export async function generateMetadata({
  params,
}: {
  params: Promise<{ slug: string }>;
}): Promise<Metadata> {
  const { slug } = await params;
  const course = await fetchCourse(slug);
  if (!course) return { title: 'دوره یافت نشد' };

  return {
    title: course.title_fa,
    description:
      course.summary ??
      course.description_text?.slice(0, 155) ??
      `اطلاعات دوره ${course.title_fa} در مجتمع فنی تهران نمایندگی شیراز.`,
    openGraph: {
      title: course.title_fa,
      description: course.summary ?? undefined,
      images: course.image_url ? [course.image_url] : undefined,
    },
  };
}

export default async function CourseDetailPage({
  params,
}: {
  params: Promise<{ slug: string }>;
}) {
  const { slug } = await params;
  const course = await fetchCourse(slug);
  if (!course) notFound();

  const price = course.sale_price_toman ?? course.price_toman;
  const discount = discountPercent(course.price_toman, course.sale_price_toman);
  const duration = formatDuration(course.duration_hours);
  const sessions = formatSessions(course.sessions_count);
  const nextSchedule = course.schedules[0];

  return (
    <div className="min-h-dvh">
      {/* Records a detail view for analytics; renders nothing. */}
      <TrackView courseId={course.id} />

      <header className="sticky top-0 z-40 border-b border-border bg-background/80 backdrop-blur">
        <nav className="mx-auto flex h-16 max-w-6xl items-center justify-between px-4">
          <Link href="/" className="font-bold">
            مشاور هوشمند دوره‌ها
          </Link>
          <div className="flex items-center gap-2">
            <ThemeToggle />
            <Button asChild size="sm" variant="outline">
              <Link href="/courses">همه دوره‌ها</Link>
            </Button>
          </div>
        </nav>
      </header>

      <main id="main" className="mx-auto max-w-5xl px-4 py-10">
        <nav aria-label="مسیر" className="text-sm text-muted-foreground">
          <Link href="/" className="hover:text-foreground">
            خانه
          </Link>
          <span className="mx-2">/</span>
          <Link href="/courses" className="hover:text-foreground">
            دوره‌ها
          </Link>
          {course.primary_category && (
            <>
              <span className="mx-2">/</span>
              <Link
                href={`/courses?category=${encodeURIComponent(course.primary_category.slug)}`}
                className="hover:text-foreground"
              >
                {course.primary_category.name_fa}
              </Link>
            </>
          )}
        </nav>

        <div className="mt-6 grid gap-8 lg:grid-cols-[1fr_20rem]">
          {/* ------------------------------------------------------ main */}
          <article>
            <div className="flex flex-wrap items-center gap-2">
              <Badge>{course.difficulty_label_fa}</Badge>
              {course.delivery_mode !== 'unknown' && (
                <Badge variant="secondary">{course.delivery_label_fa}</Badge>
              )}
              {course.has_prerequisites === false && (
                <Badge variant="success">بدون پیش‌نیاز</Badge>
              )}
            </div>

            <h1 className="mt-4 text-balance text-3xl font-bold leading-tight sm:text-4xl">
              {course.title_fa}
            </h1>

            {course.summary && (
              <p className="mt-4 text-pretty text-lg leading-relaxed text-muted-foreground">
                {course.summary}
              </p>
            )}

            {course.image_url && (
              /* eslint-disable-next-line @next/next/no-img-element */
              <img
                src={course.image_url}
                alt={course.title_fa}
                className="mt-8 aspect-video w-full rounded-[var(--radius)] border border-border object-cover"
              />
            )}

            {course.learning_objectives.length > 0 && (
              <section className="mt-10">
                <h2 className="text-xl font-bold">در این دوره چه می‌آموزید؟</h2>
                <ul className="mt-4 grid gap-3 sm:grid-cols-2">
                  {course.learning_objectives.map((objective) => (
                    <li key={objective} className="flex items-start gap-2.5">
                      <CheckCircle2
                        className="mt-0.5 size-4 shrink-0 text-success"
                        aria-hidden
                      />
                      <span className="text-sm leading-relaxed">{objective}</span>
                    </li>
                  ))}
                </ul>
              </section>
            )}

            {course.prerequisites.length > 0 && (
              <section className="mt-10">
                <h2 className="text-xl font-bold">پیش‌نیازها</h2>
                <ul className="mt-4 space-y-2">
                  {course.prerequisites.map((item) => (
                    <li key={item} className="flex items-start gap-2.5 text-sm leading-relaxed">
                      <span className="mt-1.5 size-1.5 shrink-0 rounded-full bg-primary" />
                      {item}
                    </li>
                  ))}
                </ul>
              </section>
            )}

            {course.target_audience.length > 0 && (
              <section className="mt-10">
                <h2 className="text-xl font-bold">این دوره برای چه کسانی است؟</h2>
                <ul className="mt-4 space-y-2">
                  {course.target_audience.map((item) => (
                    <li key={item} className="flex items-start gap-2.5 text-sm leading-relaxed">
                      <Users className="mt-0.5 size-4 shrink-0 text-muted-foreground" aria-hidden />
                      {item}
                    </li>
                  ))}
                </ul>
              </section>
            )}

            {course.description_text && (
              <section className="mt-10">
                <h2 className="text-xl font-bold">توضیحات دوره</h2>
                {/* `whitespace-pre-line` preserves the paragraph structure the
                    extractor deliberately kept when converting HTML to text. */}
                <div className="mt-4 whitespace-pre-line text-pretty text-sm leading-loose text-muted-foreground">
                  {course.description_text}
                </div>
              </section>
            )}

            {course.skills.length > 0 && (
              <section className="mt-10">
                <h2 className="text-xl font-bold">مهارت‌های این دوره</h2>
                <div className="mt-4 flex flex-wrap gap-2">
                  {course.skills.map((skill) => (
                    <Badge key={skill.slug} variant="outline">
                      {skill.name_fa}
                    </Badge>
                  ))}
                </div>
              </section>
            )}
          </article>

          {/* ---------------------------------------------------- sidebar */}
          <aside className="lg:sticky lg:top-24 lg:self-start">
            <div className="surface p-6">
              {price !== null ? (
                <div>
                  <div className="flex items-baseline gap-2">
                    <span className="text-2xl font-extrabold">{formatPrice(price)}</span>
                    {discount !== null && (
                      <Badge variant="destructive">
                        {toPersianDigits(discount)}٪
                      </Badge>
                    )}
                  </div>
                  {discount !== null && course.price_toman && (
                    <p className="mt-1 text-sm text-muted-foreground line-through">
                      {formatPrice(course.price_toman)}
                    </p>
                  )}
                </div>
              ) : (
                <p className="text-sm text-muted-foreground">
                  قیمت این دوره اعلام نشده است. برای اطلاع از هزینه با آموزشگاه
                  تماس بگیرید.
                </p>
              )}

              <Button asChild className="mt-5 w-full" size="lg">
                <a href={course.url} target="_blank" rel="noopener noreferrer">
                  ثبت‌نام در سایت آموزشگاه
                  <ExternalLink className="size-4" aria-hidden />
                </a>
              </Button>

              <dl className="mt-6 space-y-3.5 border-t border-border pt-5 text-sm">
                <Fact icon={Layers} label="سطح" value={course.difficulty_label_fa} />
                {duration && <Fact icon={Clock} label="مدت" value={duration} />}
                {sessions && <Fact icon={Calendar} label="جلسات" value={sessions} />}
                {course.delivery_mode !== 'unknown' && (
                  <Fact icon={MapPin} label="برگزاری" value={course.delivery_label_fa} />
                )}
                {course.instructor_name && (
                  <Fact icon={User} label="مدرس" value={course.instructor_name} />
                )}
                {(course.min_age || course.max_age) && (
                  <Fact
                    icon={Users}
                    label="سن"
                    value={
                      course.min_age && course.max_age
                        ? `${toPersianDigits(course.min_age)} تا ${toPersianDigits(course.max_age)} سال`
                        : course.min_age
                          ? `از ${toPersianDigits(course.min_age)} سال`
                          : `تا ${toPersianDigits(course.max_age!)} سال`
                    }
                  />
                )}
                {course.provides_certificate && (
                  <Fact icon={Award} label="گواهی" value="ارائه می‌شود" />
                )}
              </dl>

              {nextSchedule && (
                <div className="mt-5 border-t border-border pt-5 text-sm">
                  <h3 className="font-semibold">زمان‌بندی</h3>
                  <ul className="mt-2 space-y-1 text-muted-foreground">
                    {nextSchedule.start_date_jalali && (
                      <li>شروع: {nextSchedule.start_date_jalali}</li>
                    )}
                    {formatWeekdays(nextSchedule.weekdays) && (
                      <li>روزها: {formatWeekdays(nextSchedule.weekdays)}</li>
                    )}
                    {nextSchedule.start_time && nextSchedule.end_time && (
                      <li>
                        ساعت: {toPersianDigits(nextSchedule.start_time)} تا{' '}
                        {toPersianDigits(nextSchedule.end_time)}
                      </li>
                    )}
                  </ul>
                </div>
              )}

              {/* Sets expectations honestly: extracted data can lag the source. */}
              <p className="mt-5 flex items-start gap-2 border-t border-border pt-5 text-xs leading-relaxed text-muted-foreground">
                <Info className="mt-0.5 size-3.5 shrink-0" aria-hidden />
                اطلاعات این صفحه از سایت رسمی آموزشگاه استخراج شده و ممکن است
                تغییر کند. برای اطلاعات قطعی، صفحه رسمی دوره را ببینید.
              </p>
            </div>

            <div className="surface mt-5 p-6 text-center">
              <p className="text-sm text-muted-foreground">
                مطمئن نیستید این دوره مناسب شماست؟
              </p>
              <Button asChild variant="outline" className="mt-3 w-full">
                <Link href="/wizard">یافتن دوره مناسب</Link>
              </Button>
            </div>
          </aside>
        </div>
      </main>

      <SiteFooter />
    </div>
  );
}

function Fact({
  icon: Icon,
  label,
  value,
}: {
  icon: React.ComponentType<{ className?: string }>;
  label: string;
  value: string;
}) {
  return (
    <div className="flex items-center justify-between gap-3">
      <dt className="flex items-center gap-2 text-muted-foreground">
        <Icon className="size-4" />
        {label}
      </dt>
      <dd className="font-medium">{value}</dd>
    </div>
  );
}
