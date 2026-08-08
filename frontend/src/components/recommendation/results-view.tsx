'use client';

import { motion } from 'framer-motion';
import { Compass, Info, RefreshCw, SearchX, Sparkles } from 'lucide-react';
import Link from 'next/link';
import { useEffect, useState } from 'react';

import { LearningPathTimeline } from '@/components/recommendation/learning-path';
import { RecommendationCard } from '@/components/recommendation/course-card';
import { Button } from '@/components/ui/button';
import { api, ApiError, getSessionId, type RecommendationResult } from '@/lib/api';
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
          setError(
            cause instanceof ApiError
              ? cause.message
              : 'دریافت پیشنهادها ناموفق بود.',
          );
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
        icon={<RefreshCw className="size-7 text-muted-foreground" />}
        title="نتایج در دسترس نیست"
        description={error ?? 'خطای نامشخص'}
        action={
          <Button asChild>
            <Link href="/wizard">تکمیل پرسشنامه</Link>
          </Button>
        }
      />
    );
  }

  // An honest empty state: the engine withholds weak matches rather than padding
  // the list, so zero results is a real outcome that needs explaining.
  if (result.items.length === 0) {
    return (
      <EmptyState
        icon={<SearchX className="size-7 text-muted-foreground" />}
        title="دوره‌ای که به‌خوبی با پاسخ‌های شما بخواند پیدا نکردیم"
        description={
          result.filtered_out_count > 0
            ? `${toPersianDigits(result.filtered_out_count)} دوره بررسی شد، اما هیچ‌کدام با محدودیت‌های شما (به‌ویژه بودجه) هم‌خوانی کافی نداشت. با تغییر بودجه یا افزودن حوزه‌های بیشتر، نتیجه بهتری خواهید گرفت.`
            : 'با تغییر پاسخ‌ها، مخصوصاً حوزه‌های مورد علاقه و بودجه، نتیجه بهتری خواهید گرفت.'
        }
        action={
          <div className="flex flex-wrap justify-center gap-3">
            <Button asChild>
              <Link href="/wizard">اصلاح پاسخ‌ها</Link>
            </Button>
            <Button asChild variant="outline">
              <Link href="/courses">مرور همه دوره‌ها</Link>
            </Button>
          </div>
        }
      />
    );
  }

  return (
    <div className="space-y-12">
      <motion.header
        initial={{ opacity: 0, y: -12 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.35 }}
        className="text-center"
      >
        <span className="inline-flex items-center gap-2 rounded-full bg-primary/10 px-3.5 py-1.5 text-sm font-semibold text-primary">
          <Sparkles className="size-4" aria-hidden />
          {toPersianDigits(result.items.length)} دوره پیشنهادی برای شما
        </span>
        <h1 className="mt-5 text-balance text-3xl font-bold sm:text-4xl">
          مناسب‌ترین دوره‌ها بر اساس پاسخ‌های شما
        </h1>
        <p className="mx-auto mt-4 max-w-2xl text-pretty text-muted-foreground">
          هر پیشنهاد با درصد تطابق و دلیل انتخاب همراه است، تا بدانید چرا این دوره
          برای شما مناسب است.
        </p>
      </motion.header>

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
          شما به همه پرسش‌ها پاسخ نداده‌اید. با تکمیل پرسشنامه، دقت پیشنهادها
          بیشتر می‌شود.
        </Notice>
      )}

      <section aria-label="دوره‌های پیشنهادی" className="space-y-5">
        {result.items.map((item) => (
          <RecommendationCard key={item.course.id} item={item} runId={result.run_id} />
        ))}
      </section>

      {result.learning_path && (
        <LearningPathTimeline path={result.learning_path} />
      )}

      <footer className="surface flex flex-col items-center gap-4 p-8 text-center">
        <Compass className="size-8 text-primary" aria-hidden />
        <h2 className="text-xl font-bold">پاسخ‌ها را تغییر داده‌اید؟</h2>
        <p className="max-w-md text-pretty text-sm text-muted-foreground">
          هر زمان که هدف یا شرایط شما تغییر کند، می‌توانید پرسشنامه را دوباره
          تکمیل کنید و پیشنهادهای تازه بگیرید.
        </p>
        <Button asChild variant="outline">
          <Link href="/wizard">پرسشنامه جدید</Link>
        </Button>
      </footer>
    </div>
  );
}

function Notice({ children }: { children: React.ReactNode }) {
  return (
    <div className="flex items-start gap-3 rounded-[var(--radius)] border border-warning/30 bg-warning/10 p-4 text-sm leading-relaxed">
      <Info className="mt-0.5 size-4 shrink-0 text-warning-foreground" aria-hidden />
      <p>{children}</p>
    </div>
  );
}

function EmptyState({
  icon,
  title,
  description,
  action,
}: {
  icon: React.ReactNode;
  title: string;
  description: string;
  action: React.ReactNode;
}) {
  return (
    <div className="surface mx-auto max-w-lg p-10 text-center">
      <div className="mx-auto grid size-14 place-items-center rounded-2xl bg-muted">
        {icon}
      </div>
      <h2 className="mt-6 text-balance text-xl font-bold">{title}</h2>
      <p className="mt-3 text-pretty text-sm leading-relaxed text-muted-foreground">
        {description}
      </p>
      <div className="mt-7">{action}</div>
    </div>
  );
}

function ResultsSkeleton() {
  return (
    <div className="space-y-10" aria-busy="true" aria-live="polite">
      <span className="sr-only">در حال بارگذاری پیشنهادها</span>
      <div className="space-y-4 text-center">
        <div className="skeleton mx-auto h-8 w-56 rounded-full" />
        <div className="skeleton mx-auto h-10 w-2/3" />
        <div className="skeleton mx-auto h-5 w-1/2" />
      </div>
      <div className="space-y-5">
        {Array.from({ length: 3 }).map((_, index) => (
          <div key={index} className="surface flex flex-col overflow-hidden sm:flex-row">
            <div className="skeleton h-44 sm:h-auto sm:w-56" />
            <div className="flex-1 space-y-3 p-5">
              <div className="skeleton h-4 w-24" />
              <div className="skeleton h-6 w-3/4" />
              <div className="skeleton h-4 w-1/2" />
              <div className="skeleton h-20 w-full" />
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
