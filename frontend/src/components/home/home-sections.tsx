import Link from 'next/link';

import type { Track } from '@/lib/server-api';
import { toPersianDigits } from '@/lib/format';

/*
 * Homepage sections. All server-rendered and free of client JavaScript; the
 * only data they show comes from `/api/v1/tracks`, which is counted against
 * the live catalogue.
 */

function SectionHeading({
  id,
  eyebrow,
  title,
  lead,
}: {
  id: string;
  eyebrow: string;
  title: string;
  lead?: string;
}) {
  return (
    <header className="text-center mx-auto mb-4 mb-lg-5" style={{ maxWidth: '40rem' }}>
      <span className="small fw-semibold text-primary">{eyebrow}</span>
      <h2 id={id} className="h3 fw-bold mt-1">
        {title}
      </h2>
      {lead && <p className="text-muted mt-2 mb-0">{lead}</p>}
    </header>
  );
}

const HOW_IT_WORKS = [
  {
    icon: 'ui-checks',
    title: 'بگویید دنبال چه هستید',
    body: 'به چند پرسش کوتاه جواب بدهید یا به زبان خودتان بنویسید چه می‌خواهید یاد بگیرید و چه چیزهایی را بلدید.',
  },
  {
    icon: 'funnel',
    title: 'دوره‌ها سنجیده می‌شوند',
    body: 'همه دوره‌های فعال مجتمع با هدف، سطح، بودجه، زمان و شیوه برگزاری دلخواه شما مقایسه می‌شوند.',
  },
  {
    icon: 'signpost-split',
    title: 'پیشنهاد و نقشه‌راه بگیرید',
    body: 'چند دوره با دلیل انتخاب، و یک نقشه‌راه مرحله‌به‌مرحله که ترتیب و پیش‌نیاز هر دوره را نشان می‌دهد.',
  },
];

export function HowItWorks() {
  return (
    <section aria-labelledby="how-heading" className="py-5">
      <div className="container reveal">
        <SectionHeading id="how-heading" eyebrow="روند کار" title="سه قدم تا دوره مناسب" />
        <ol className="row row-cols-1 row-cols-md-3 g-4 list-unstyled mb-0">
          {HOW_IT_WORKS.map((step, index) => (
            <li className="col" key={step.title}>
              <div className="card h-100 border-0 shadow-sm p-4">
                <div className="d-flex align-items-center gap-3">
                  <span
                    className="d-grid flex-shrink-0 rounded-3 bg-primary-subtle text-primary"
                    style={{
                      width: '2.75rem',
                      height: '2.75rem',
                      placeItems: 'center',
                    }}
                  >
                    <i className={`bi bi-${step.icon} fs-5`} aria-hidden />
                  </span>
                  <span className="small text-muted">قدم {toPersianDigits(index + 1)}</span>
                </div>
                <h3 className="h5 fw-bold mt-3">{step.title}</h3>
                <p className="text-muted small mb-0">{step.body}</p>
              </div>
            </li>
          ))}
        </ol>
      </div>
    </section>
  );
}

const SIGNALS = [
  {
    icon: 'translate',
    title: 'شباهت معنایی',
    body: 'یک مدل زبانی چندزبانه کوچک که روی سرور خود سامانه اجرا می‌شود، معنای پاسخ‌ها و متن شما را با توضیح دوره‌ها مقایسه می‌کند؛ پس «برنامه‌نویس وب» به دوره‌های مرتبط می‌رسد حتی اگر این عبارت در عنوان نباشد.',
  },
  {
    icon: 'tags',
    title: 'تطبیق موضوعی',
    body: 'کلیدواژه‌ها، دسته‌بندی و مهارت‌های هر دوره با حوزه‌ای که انتخاب کرده‌اید سنجیده می‌شود.',
  },
  {
    icon: 'list-check',
    title: 'قواعد آموزشی',
    body: 'سطح، پیش‌نیاز، بودجه، شیوه برگزاری و گواهی. دوره‌ای که چیزی را که بلدید از نو درس می‌دهد یا برای کودکان است کنار گذاشته می‌شود.',
  },
  {
    icon: 'people',
    title: 'استقبال دیگران',
    body: 'سهم کوچکی از امتیاز به بازخورد و استقبال واقعی کاربران از هر دوره می‌رسد.',
  },
];

export function EngineExplainer() {
  return (
    <section aria-labelledby="engine-heading" className="py-5 bg-light">
      <div className="container reveal">
        <SectionHeading
          id="engine-heading"
          eyebrow="پشت صحنه"
          title="پیشنهادها چطور ساخته می‌شوند"
          lead="امتیاز هر دوره از چهار نشانه ساخته می‌شود و دلیل هر پیشنهاد کنار آن نوشته می‌شود."
        />
        <div className="row row-cols-1 row-cols-sm-2 row-cols-lg-4 g-4">
          {SIGNALS.map((signal) => (
            <div className="col" key={signal.title}>
              <div className="h-100 p-3">
                <i className={`bi bi-${signal.icon} text-primary fs-3`} aria-hidden />
                <h3 className="h6 fw-bold mt-2">{signal.title}</h3>
                <p className="small text-muted mb-0">{signal.body}</p>
              </div>
            </div>
          ))}
        </div>
        <p className="small text-muted text-center mt-4 mb-0 mx-auto" style={{ maxWidth: '44rem' }}>
          امتیاز تناسب فقط دوره‌های یک فهرست را با هم مقایسه می‌کند و احتمال موفقیت یا استخدام نیست.
          نقشه‌راه هم فقط از دوره‌های فعال مجتمع ساخته می‌شود؛ اگر مرحله‌ای دوره‌ای نداشته باشد،
          همین را صریح می‌گوییم.
        </p>
      </div>
    </section>
  );
}

/** One path per interest, the best-covered first. */
function pickFeatured(tracks: Track[], count: number): Track[] {
  const seen = new Set<string>();
  const picked: Track[] = [];
  for (const track of tracks) {
    if (seen.has(track.interest)) continue;
    seen.add(track.interest);
    picked.push(track);
    if (picked.length === count) break;
  }
  return picked;
}

export function FeaturedPaths({ tracks }: { tracks: Track[] }) {
  const featured = pickFeatured(tracks, 6);
  if (featured.length === 0) return null;

  return (
    <section aria-labelledby="paths-heading" className="py-5">
      <div className="container reveal">
        <SectionHeading
          id="paths-heading"
          eyebrow="مسیرهای یادگیری"
          title="مسیرهایی که دوره‌هایشان در مجتمع هست"
          lead="ترتیب مهارت‌ها از نقشه پیش‌نیازها می‌آید و تعداد دوره‌ها از کاتالوگ فعلی شمرده می‌شود."
        />
        <div className="row row-cols-1 row-cols-md-2 row-cols-lg-3 g-4 stagger-grid">
          {featured.map((track) => (
            <div className="col" key={track.id}>
              <article className="card surface-interactive h-100 border-0 shadow-sm p-4">
                <h3 className="h5 fw-bold">{track.title_fa}</h3>
                <ol className="list-unstyled d-flex flex-wrap align-items-center gap-1 small mt-2 mb-3">
                  {track.steps.map((step, index) => (
                    <li key={step.skill_fa} className="d-flex align-items-center gap-1">
                      {index > 0 && <i className="bi bi-arrow-left text-muted" aria-hidden />}
                      <span
                        className={
                          step.course_count > 0
                            ? 'badge rounded-pill text-bg-light border fw-medium'
                            : 'badge rounded-pill text-bg-light border fw-medium text-muted text-decoration-line-through'
                        }
                      >
                        {step.skill_fa}
                      </span>
                    </li>
                  ))}
                </ol>
                <p className="small text-muted mt-auto mb-3">
                  {toPersianDigits(track.course_count)} دوره و گروه فعال در این مسیر
                </p>
                <Link href="/wizard" className="btn btn-outline-primary btn-sm align-self-start">
                  نقشه‌راه شخصی من
                </Link>
              </article>
            </div>
          ))}
        </div>
      </div>
    </section>
  );
}

const PHASE_NAMES = ['پی‌ریزی', 'مهارت اصلی', 'تکمیل و تخصص'];

/**
 * An example roadmap drawn from a real track, without naming courses: the
 * visitor's own roadmap picks those against their level and budget.
 */
export function ExampleRoadmap({ tracks }: { tracks: Track[] }) {
  const example =
    tracks.find((track) => track.id === 'backend' && track.covered_steps === track.steps.length) ??
    tracks.find((track) => track.covered_steps === track.steps.length && track.steps.length >= 3);
  if (!example) return null;

  return (
    <section aria-labelledby="example-heading" className="py-5">
      <div className="container reveal">
        <div className="row g-5 align-items-center">
          <div className="col-lg-5">
            <span className="small fw-semibold text-primary">نمونه نقشه‌راه</span>
            <h2 id="example-heading" className="h3 fw-bold mt-1">
              فقط فهرست دوره نیست؛ ترتیب و دلیل هم دارد
            </h2>
            <p className="text-muted mt-3">
              نقشه‌راه شما مرحله‌بندی می‌شود، هر دوره بعد از پیش‌نیازش می‌آید، چیزهایی که بلدید کنار
              گذاشته می‌شود، و اگر دوره‌ای از بودجه شما بیشتر باشد یا مرحله‌ای در مجتمع دوره نداشته
              باشد، صریح گفته می‌شود.
            </p>
            <Link href="/wizard" className="btn btn-primary mt-2">
              ساخت نقشه‌راه من
              <i className="bi bi-arrow-left ms-2" aria-hidden />
            </Link>
          </div>

          <div className="col-lg-7">
            <div className="card border-0 shadow-sm p-4">
              <div className="d-flex align-items-center justify-content-between">
                <h3 className="h5 fw-bold mb-0">نقشه‌راه {example.title_fa}</h3>
                <span className="badge text-bg-light border">نمونه</span>
              </div>
              <ol className="list-unstyled mt-4 mb-0">
                {example.steps.map((step, index) => {
                  const isLast = index === example.steps.length - 1;
                  const phase =
                    PHASE_NAMES[
                      Math.min(
                        PHASE_NAMES.length - 1,
                        Math.floor((index * PHASE_NAMES.length) / example.steps.length),
                      )
                    ];
                  return (
                    <li
                      key={step.skill_fa}
                      className="position-relative"
                      style={{ paddingInlineStart: '3rem', paddingBottom: isLast ? 0 : '1.25rem' }}
                    >
                      {!isLast && (
                        <span
                          aria-hidden
                          className="position-absolute bg-primary-subtle"
                          style={{
                            insetInlineStart: '0.95rem',
                            top: '2.25rem',
                            bottom: 0,
                            width: '2px',
                          }}
                        />
                      )}
                      <span
                        aria-hidden
                        className="position-absolute top-0 d-grid rounded-circle border border-2 border-primary-subtle bg-white fw-bold text-primary small"
                        style={{
                          insetInlineStart: 0,
                          width: '2.25rem',
                          height: '2.25rem',
                          placeItems: 'center',
                        }}
                      >
                        {toPersianDigits(index + 1)}
                      </span>
                      <div className="small text-primary fw-semibold">{phase}</div>
                      <div className="fw-bold">{step.skill_fa}</div>
                      <div className="small text-muted">{step.aim_fa}</div>
                    </li>
                  );
                })}
              </ol>
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}

const BENEFITS = [
  {
    icon: 'person-check',
    title: 'بدون ثبت‌نام',
    body: 'برای گرفتن پیشنهاد نه حساب کاربری لازم است نه شماره تماس.',
  },
  {
    icon: 'chat-square-text',
    title: 'دلیل هر پیشنهاد',
    body: 'کنار هر دوره نوشته می‌شود چرا انتخاب شده و چه چیزی با شرایط شما نمی‌خواند.',
  },
  {
    icon: 'exclamation-diamond',
    title: 'صادق درباره کمبودها',
    body: 'اگر مهارتی در مجتمع دوره نداشته باشد یا قیمت از بودجه بیشتر باشد، پنهانش نمی‌کنیم.',
  },
  {
    icon: 'arrow-repeat',
    title: 'همیشه به‌روز',
    body: 'دوره‌ها، قیمت‌ها و زمان شروع هر شب از سایت رسمی مجتمع خوانده می‌شود.',
  },
];

export function Benefits() {
  return (
    <section aria-labelledby="benefits-heading" className="py-5 bg-light">
      <div className="container reveal">
        <SectionHeading
          id="benefits-heading"
          eyebrow="چرا این سامانه"
          title="کمک به انتخاب، نه فروش"
        />
        <div className="row row-cols-1 row-cols-sm-2 row-cols-lg-4 g-4">
          {BENEFITS.map((benefit) => (
            <div className="col" key={benefit.title}>
              <div className="card h-100 border-0 shadow-sm p-4">
                <i className={`bi bi-${benefit.icon} text-primary fs-4`} aria-hidden />
                <h3 className="h6 fw-bold mt-2">{benefit.title}</h3>
                <p className="small text-muted mb-0">{benefit.body}</p>
              </div>
            </div>
          ))}
        </div>
      </div>
    </section>
  );
}
