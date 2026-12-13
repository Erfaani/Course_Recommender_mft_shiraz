import type { Metadata } from 'next';
import Link from 'next/link';
import { notFound } from 'next/navigation';

import { SiteFooter } from '@/components/landing/site-footer';
import { SiteHeader } from '@/components/layout/site-header';
import { Badge } from '@/components/ui/badge';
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

/**
 * The route parameter arrives still percent-encoded, and most slugs are
 * themselves percent-encoded Persian. Decoding once before re-encoding keeps
 * the API call from being encoded twice, which made nearly every page 404.
 */
function decodeParam(value: string): string {
  try {
    return decodeURIComponent(value);
  } catch {
    return value;
  }
}

async function fetchCourse(slug: string): Promise<CourseDetail | null> {
  try {
    const response = await fetch(
      `${INTERNAL_API}/api/v1/courses/${encodeURIComponent(decodeParam(slug))}`,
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
    <div className="min-vh-100">
      {/* Records a detail view for analytics; renders nothing. */}
      <TrackView courseId={course.id} />

      <SiteHeader
        brand="مشاور هوشمند دوره‌ها"
        action={
          <Link href="/courses" className="btn btn-outline-primary btn-sm">
            همه دوره‌ها
          </Link>
        }
      />

      <main id="main" className="container py-5" style={{ maxWidth: '64rem' }}>
        <nav aria-label="مسیر" className="small text-muted">
          <Link href="/" className="link-secondary">
            خانه
          </Link>
          <span className="mx-2">/</span>
          <Link href="/courses" className="link-secondary">
            دوره‌ها
          </Link>
          {course.primary_category && (
            <>
              <span className="mx-2">/</span>
              <Link
                href={`/courses?category=${encodeURIComponent(course.primary_category.slug)}`}
                className="link-secondary"
              >
                {course.primary_category.name_fa}
              </Link>
            </>
          )}
        </nav>

        <div className="row g-4 mt-1">
          {/* ------------------------------------------------------ main */}
          <article className="col-12 col-lg-8">
            <div className="d-flex flex-wrap align-items-center gap-2">
              <Badge>{course.difficulty_label_fa}</Badge>
              {course.delivery_mode !== 'unknown' && <Badge variant="secondary">{course.delivery_label_fa}</Badge>}
              {course.has_prerequisites === false && <Badge variant="success">بدون پیش‌نیاز</Badge>}
            </div>

            <h1 className="mt-3 fw-bold">{course.title_fa}</h1>

            {course.summary && <p className="mt-3 fs-5 text-muted">{course.summary}</p>}

            {course.image_url && (
              /* eslint-disable-next-line @next/next/no-img-element */
              <img
                src={course.image_url}
                alt={course.title_fa}
                className="mt-4 w-100 rounded-3 border"
                style={{ aspectRatio: '16 / 9', objectFit: 'cover' }}
              />
            )}

            {course.learning_objectives.length > 0 && (
              <section className="mt-5">
                <h2 className="h4 fw-bold">در این دوره چه می‌آموزید؟</h2>
                <ul className="list-unstyled row row-cols-1 row-cols-sm-2 g-2 mt-2">
                  {course.learning_objectives.map((objective) => (
                    <li key={objective} className="col d-flex align-items-start gap-2 small">
                      <i className="bi bi-check-circle-fill text-success mt-1 flex-shrink-0" aria-hidden />
                      <span>{objective}</span>
                    </li>
                  ))}
                </ul>
              </section>
            )}

            {course.prerequisites.length > 0 && (
              <section className="mt-5">
                <h2 className="h4 fw-bold">پیش‌نیازها</h2>
                <ul className="mt-2 small">
                  {course.prerequisites.map((item) => (
                    <li key={item}>{item}</li>
                  ))}
                </ul>
              </section>
            )}

            {course.target_audience.length > 0 && (
              <section className="mt-5">
                <h2 className="h4 fw-bold">این دوره برای چه کسانی است؟</h2>
                <ul className="list-unstyled mt-2 d-flex flex-column gap-2">
                  {course.target_audience.map((item) => (
                    <li key={item} className="d-flex align-items-start gap-2 small">
                      <i className="bi bi-people text-muted mt-1 flex-shrink-0" aria-hidden />
                      {item}
                    </li>
                  ))}
                </ul>
              </section>
            )}

            {course.description_text && (
              <section className="mt-5">
                <h2 className="h4 fw-bold">توضیحات دوره</h2>
                {/* `white-space: pre-line` preserves the paragraph structure the
                    extractor deliberately kept when converting HTML to text. */}
                <div className="mt-2 small text-muted" style={{ whiteSpace: 'pre-line', lineHeight: 2 }}>
                  {course.description_text}
                </div>
              </section>
            )}

            {course.skills.length > 0 && (
              <section className="mt-5">
                <h2 className="h4 fw-bold">مهارت‌های این دوره</h2>
                <div className="d-flex flex-wrap gap-2 mt-2">
                  {course.skills.map((skill) => (
                    <Badge key={skill.slug} variant="light">
                      {skill.name_fa}
                    </Badge>
                  ))}
                </div>
              </section>
            )}
          </article>

          {/* ---------------------------------------------------- sidebar */}
          <aside className="col-12 col-lg-4">
            <div className="card p-4 sticky-lg-top" style={{ top: '6rem' }}>
              {price !== null ? (
                <div>
                  <div className="d-flex align-items-baseline gap-2">
                    <span className="fs-3 fw-bold">{formatPrice(price)}</span>
                    {discount !== null && <Badge variant="danger">{toPersianDigits(discount)}٪</Badge>}
                  </div>
                  {discount !== null && course.price_toman && (
                    <p className="small text-muted text-decoration-line-through mb-0 mt-1">
                      {formatPrice(course.price_toman)}
                    </p>
                  )}
                </div>
              ) : (
                <p className="small text-muted mb-0">
                  قیمت این دوره اعلام نشده است. برای اطلاع از هزینه با آموزشگاه
                  تماس بگیرید.
                </p>
              )}

              <a href={course.url} target="_blank" rel="noopener noreferrer" className="btn btn-primary btn-lg w-100 mt-3">
                ثبت‌نام در سایت آموزشگاه
                <i className="bi bi-box-arrow-up-left ms-2" aria-hidden />
              </a>

              <dl className="d-flex flex-column gap-2 border-top mt-4 pt-3 small mb-0">
                <Fact icon="layers" label="سطح" value={course.difficulty_label_fa} />
                {duration && <Fact icon="clock" label="مدت" value={duration} />}
                {sessions && <Fact icon="calendar3" label="جلسات" value={sessions} />}
                {course.delivery_mode !== 'unknown' && (
                  <Fact icon="geo-alt" label="برگزاری" value={course.delivery_label_fa} />
                )}
                {course.instructor_name && <Fact icon="person" label="مدرس" value={course.instructor_name} />}
                {(course.min_age || course.max_age) && (
                  <Fact
                    icon="people"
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
                {course.provides_certificate && <Fact icon="award" label="گواهی" value="ارائه می‌شود" />}
              </dl>

              {nextSchedule && (
                <div className="border-top mt-3 pt-3 small">
                  <h3 className="fw-semibold h6">زمان‌بندی</h3>
                  <ul className="list-unstyled text-muted mb-0 mt-1">
                    {nextSchedule.start_date_jalali && <li>شروع: {nextSchedule.start_date_jalali}</li>}
                    {formatWeekdays(nextSchedule.weekdays) && <li>روزها: {formatWeekdays(nextSchedule.weekdays)}</li>}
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
              <p className="d-flex align-items-start gap-2 border-top mt-3 pt-3 text-muted mb-0" style={{ fontSize: '0.75rem' }}>
                <i className="bi bi-info-circle mt-1 flex-shrink-0" aria-hidden />
                اطلاعات این صفحه از سایت رسمی آموزشگاه استخراج شده و ممکن است
                تغییر کند. برای اطلاعات قطعی، صفحه رسمی دوره را ببینید.
              </p>
            </div>

            <div className="card mt-3 p-4 text-center">
              <p className="small text-muted mb-0">مطمئن نیستید این دوره مناسب شماست؟</p>
              <Link href="/wizard" className="btn btn-outline-primary w-100 mt-3">
                یافتن دوره مناسب
              </Link>
            </div>
          </aside>
        </div>
      </main>

      <SiteFooter />
    </div>
  );
}

function Fact({ icon, label, value }: { icon: string; label: string; value: string }) {
  return (
    <div className="d-flex align-items-center justify-content-between gap-3">
      <dt className="d-flex align-items-center gap-2 text-muted fw-normal">
        <i className={`bi bi-${icon}`} aria-hidden />
        {label}
      </dt>
      <dd className="fw-medium mb-0">{value}</dd>
    </div>
  );
}
