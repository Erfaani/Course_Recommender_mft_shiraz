'use client';

import Link from 'next/link';
import { useEffect, useState } from 'react';

import { LearningPathTimeline } from '@/components/recommendation/learning-path';
import { RecommendationCard } from '@/components/recommendation/course-card';
import { NewQuestionnaireLink } from '@/components/wizard/new-questionnaire-link';
import {
  api,
  ApiError,
  getSessionId,
  type InterpretationEntry,
  type RecommendationResult,
} from '@/lib/api';
import { toPersianDigits } from '@/lib/format';

/**
 * Recommendation results.
 *
 * Reads the run cached by the wizard in `sessionStorage` first, so navigating
 * from the last step renders instantly rather than re-running the engine. A
 * direct visit or a reload falls back to regenerating from the stored session,
 * which keeps the URL shareable within the same browser.
 */
export function ResultsView({ runId }: { runId: string }) {
  const [result, setResult] = useState<RecommendationResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [isLoading, setLoading] = useState(true);

  useEffect(() => {
    let cancelled = false;

    (async () => {
      // 1. Cached run from the wizard hand-off.
      try {
        const cached = window.sessionStorage.getItem(`mft.result.${runId}`);
        if (cached) {
          const parsed = JSON.parse(cached) as RecommendationResult;
          if (!cancelled) {
            setResult(parsed);
            setLoading(false);
          }
          return;
        }
      } catch {
        /* Fall through to regeneration. */
      }

      // 2. Regenerate from the persisted session.
      const sessionId = getSessionId();
      if (!sessionId) {
        if (!cancelled) {
          setError('نشست شما یافت نشد. لطفاً پرسشنامه را دوباره تکمیل کنید.');
          setLoading(false);
        }
        return;
      }

      try {
        const fresh = await api.getRecommendations(sessionId);
        if (!cancelled) {
          setResult(fresh);
          setLoading(false);
        }
      } catch (cause) {
        if (!cancelled) {
          setError(cause instanceof ApiError ? cause.message : 'دریافت پیشنهادها ناموفق بود.');
          setLoading(false);
        }
      }
    })();

    return () => {
      cancelled = true;
    };
  }, [runId]);

  if (isLoading) return <ResultsSkeleton />;

  if (error || !result) {
    return (
      <EmptyState
        icon="arrow-clockwise"
        title="نتایج در دسترس نیست"
        description={error ?? 'خطای نامشخص'}
        action={
          <Link href="/wizard" className="btn btn-primary">
            تکمیل پرسشنامه
          </Link>
        }
      />
    );
  }

  // An honest empty state: the engine withholds weak matches rather than padding
  // the list, so zero results is a real outcome that needs explaining.
  if (result.items.length === 0) {
    return (
      <EmptyState
        icon="search"
        title="دوره‌ای که به‌خوبی با پاسخ‌های شما بخواند پیدا نکردیم"
        description={
          result.filtered_out_count > 0
            ? `${toPersianDigits(result.filtered_out_count)} دوره بررسی شد، اما هیچ‌کدام با محدودیت‌های شما (به‌ویژه بودجه) هم‌خوانی کافی نداشت. با تغییر بودجه یا افزودن حوزه‌های بیشتر، نتیجه بهتری خواهید گرفت.`
            : 'با تغییر پاسخ‌ها، مخصوصاً حوزه‌های مورد علاقه و بودجه، نتیجه بهتری خواهید گرفت.'
        }
        action={
          <div className="d-flex flex-wrap justify-content-center gap-2">
            <Link href="/wizard" className="btn btn-primary">
              اصلاح پاسخ‌ها
            </Link>
            <Link href="/courses" className="btn btn-outline-primary">
              مرور همه دوره‌ها
            </Link>
          </div>
        }
      />
    );
  }

  return (
    <div className="d-flex flex-column gap-5">
      <header className="text-center">
        <span className="badge bg-primary-subtle text-primary-emphasis fs-6 fw-semibold px-3 py-2">
          <i className="bi bi-stars me-1" aria-hidden />
          {toPersianDigits(result.items.length)} دوره پیشنهادی برای شما
        </span>
        <h1 className="mt-3 fw-bold">دوره‌های پیشنهادی برای شما</h1>
        <p className="mx-auto mt-2 text-muted" style={{ maxWidth: '40rem' }}>
          هر پیشنهاد با دلیل انتخاب و امتیاز تناسب همراه است. امتیاز فقط دوره‌های همین
          فهرست را با هم مقایسه می‌کند و احتمال موفقیت شما نیست.
        </p>
      </header>

      {/* Transparency notices. Both describe real conditions the engine reports,
          so the user can judge how much to trust the ranking. */}
      {result.used_fallback && (
        <Notice>
          برای اینکه دست شما خالی نماند، محدودیت بودجه کمی انعطاف‌پذیر در نظر گرفته
          شد. ممکن است قیمت برخی دوره‌ها از بودجه اعلامی شما بیشتر باشد.
        </Notice>
      )}
      {result.profile_completeness < 0.7 && (
        <Notice>
          {result.interpretation && result.interpretation.length > 0 ? (
            <>
              این پیشنهادها فقط از نوشته شما ساخته شده‌اند. با{' '}
              <Link href="/wizard">پاسخ به چند پرسش کوتاه</Link>، مثل سطح و بودجه، نتیجه
              دقیق‌تر می‌شود.
            </>
          ) : (
            'شما به همه پرسش‌ها پاسخ نداده‌اید. با تکمیل پرسشنامه، دقت پیشنهادها بیشتر می‌شود.'
          )}
        </Notice>
      )}

      {result.interpretation && result.interpretation.length > 0 && (
        <Interpretation entries={result.interpretation} />
      )}

      <section aria-label="دوره‌های پیشنهادی" className="row row-cols-1 row-cols-md-2 row-cols-lg-3 g-4 stagger-grid">
        {result.items.map((item) => (
          <div className="col" key={item.course.id}>
            <RecommendationCard item={item} runId={result.run_id} />
          </div>
        ))}
      </section>

      {result.learning_paths.length > 0 && (
        <div className="d-flex flex-column gap-4 reveal">
          <h2 className="h3 fw-bold text-center mb-0">
            <i className="bi bi-signpost-2 text-primary me-2" aria-hidden />
            {result.learning_paths.length > 1 ? 'نقشه‌راه‌های یادگیری شما' : 'نقشه‌راه یادگیری شما'}
          </h2>
          {result.learning_paths.map((path) => (
            <LearningPathTimeline key={path.title_fa} path={path} />
          ))}
        </div>
      )}

      <footer className="card bg-light text-center p-5 border-0 reveal">
        <i className="bi bi-compass text-primary mb-2" style={{ fontSize: '2rem' }} aria-hidden />
        <h2 className="h4 fw-bold">پاسخ‌ها را تغییر داده‌اید؟</h2>
        <p className="mx-auto small text-muted" style={{ maxWidth: '28rem' }}>
          هر زمان که هدف یا شرایط شما تغییر کند، می‌توانید پرسشنامه را دوباره
          تکمیل کنید و پیشنهادهای تازه بگیرید.
        </p>
        <NewQuestionnaireLink className="btn btn-outline-primary mx-auto" />
      </footer>
    </div>
  );
}

/**
 * What the engine read from the visitor's own text, so a misreading is visible
 * and can be corrected instead of silently steering the results.
 */
function Interpretation({ entries }: { entries: InterpretationEntry[] }) {
  return (
    <section aria-labelledby="interpretation-heading" className="card border-0 bg-light p-4">
      <h2 id="interpretation-heading" className="h6 fw-bold mb-1">
        <i className="bi bi-chat-text text-primary me-1" aria-hidden />
        از نوشته شما این‌ها را برداشت کردیم
      </h2>
      <p className="small text-muted mb-3">
        اگر چیزی اشتباه است، متن یا پاسخ‌ها را اصلاح کنید و دوباره پیشنهاد بگیرید.
      </p>
      <ul className="list-unstyled mb-0 d-flex flex-column gap-2 small">
        {entries.map((entry, index) => (
          <li key={`${entry.field}-${index}`} className="d-flex flex-wrap align-items-baseline gap-2">
            <i
              className={`bi ${entry.applied ? 'bi-check2 text-success' : 'bi-dash-circle text-muted'}`}
              aria-label={entry.applied ? 'به کار رفت' : 'به کار نرفت'}
            />
            <span className="text-muted">{entry.label_fa}:</span>
            <span className="fw-semibold">{entry.value_fa}</span>
            {entry.evidence && <span className="text-muted">(از «{entry.evidence}»)</span>}
            {entry.note_fa && <span className="w-100 text-muted ps-4">{entry.note_fa}</span>}
          </li>
        ))}
      </ul>
    </section>
  );
}

function Notice({ children }: { children: React.ReactNode }) {
  return (
    <div className="alert alert-warning d-flex align-items-start gap-2 mb-0" role="status">
      <i className="bi bi-info-circle mt-1 flex-shrink-0" aria-hidden />
      <p className="mb-0">{children}</p>
    </div>
  );
}

function EmptyState({
  icon,
  title,
  description,
  action,
}: {
  icon: string;
  title: string;
  description: string;
  action: React.ReactNode;
}) {
  return (
    <div className="card mx-auto text-center p-5" style={{ maxWidth: '32rem' }}>
      <div
        className="mx-auto d-grid rounded-4 bg-light"
        style={{ width: '3.5rem', height: '3.5rem', placeItems: 'center' }}
      >
        <i className={`bi bi-${icon} text-muted fs-4`} aria-hidden />
      </div>
      <h2 className="h4 fw-bold mt-4">{title}</h2>
      <p className="mt-2 small text-muted">{description}</p>
      <div className="mt-4">{action}</div>
    </div>
  );
}

function ResultsSkeleton() {
  return (
    <div className="d-flex flex-column gap-4 placeholder-glow" aria-busy="true" aria-live="polite">
      <span className="visually-hidden">در حال بارگذاری پیشنهادها</span>
      <div className="text-center d-flex flex-column align-items-center gap-2">
        <span className="placeholder col-3 rounded-pill" style={{ height: '2rem' }} />
        <span className="placeholder col-6" style={{ height: '2.5rem' }} />
        <span className="placeholder col-4" style={{ height: '1.25rem' }} />
      </div>
      <div className="row row-cols-1 row-cols-md-2 row-cols-lg-3 g-4">
        {Array.from({ length: 3 }).map((_, index) => (
          <div className="col" key={index}>
            <div className="card h-100">
              <span className="placeholder col-12" style={{ height: '11rem' }} />
              <div className="card-body">
                <span className="placeholder col-4 d-block mb-2" />
                <span className="placeholder col-8 d-block mb-2" style={{ height: '1.5rem' }} />
                <span className="placeholder col-6 d-block" />
              </div>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
