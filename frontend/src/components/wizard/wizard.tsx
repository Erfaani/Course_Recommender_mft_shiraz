'use client';

import { useRouter } from 'next/navigation';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';

import { OptionCard } from '@/components/wizard/option-card';
import { WizardProgress } from '@/components/wizard/wizard-progress';
import { Button } from '@/components/ui/button';
import { api, ApiError, type Question, type Questionnaire } from '@/lib/api';
import { toPersianDigits } from '@/lib/format';

/**
 * The recommendation wizard.
 *
 * Questions come from the API, never hardcoded: the backend stores them as rows
 * so staff can add or reword a step without a frontend deploy. This component
 * therefore renders whatever it is given, driven by each question's `type`,
 * `min_selections` and `max_selections`.
 *
 * Answers are submitted step by step rather than all at once, so a user who
 * abandons midway still contributes to the drop-off analytics — and can resume
 * exactly where they left off.
 */
export function Wizard() {
  const router = useRouter();

  const [questionnaire, setQuestionnaire] = useState<Questionnaire | null>(null);
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [answers, setAnswers] = useState<Record<string, string[]>>({});
  const [stepIndex, setStepIndex] = useState(0);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [isSubmitting, setSubmitting] = useState(false);
  const [isGenerating, setGenerating] = useState(false);

  // Time-on-step feeds the "confusing question" report. A ref, not state, so
  // updating it never triggers a re-render.
  const stepEnteredAt = useRef<number>(Date.now());

  // ---------------------------------------------------------------- bootstrap

  useEffect(() => {
    let cancelled = false;

    (async () => {
      try {
        // Both requests are independent, so run them concurrently.
        const [definition, session] = await Promise.all([
          api.getQuestionnaire(),
          api.startSession(),
        ]);
        if (cancelled) return;
        setQuestionnaire(definition);
        setSessionId(session.session_id);
        // Restore prior answers so a reload resumes rather than restarting.
        setAnswers(session.answers ?? {});
        if (session.answers && Object.keys(session.answers).length > 0) {
          const resumeAt = Math.min(
            Object.keys(session.answers).length,
            Math.max(0, definition.questions.length - 1),
          );
          setStepIndex(resumeAt);
        }
      } catch (error) {
        if (!cancelled) {
          setLoadError(
            error instanceof ApiError
              ? error.message
              : 'بارگذاری پرسش‌ها ناموفق بود. صفحه را دوباره باز کنید.',
          );
        }
      }
    })();

    return () => {
      cancelled = true;
    };
  }, []);

  // -------------------------------------------------------- visible questions

  /**
   * Questions whose `visible_when` predicate is satisfied.
   *
   * Branching is data-driven: a question can declare that it only applies given
   * a particular earlier answer, so the backend can introduce conditional steps
   * without a code change here.
   */
  const visibleQuestions = useMemo(() => {
    if (!questionnaire) return [];
    return questionnaire.questions.filter((question) => isVisible(question, answers));
  }, [questionnaire, answers]);

  const currentQuestion = visibleQuestions[stepIndex] ?? null;
  const totalSteps = visibleQuestions.length;
  const isLastStep = stepIndex >= totalSteps - 1;

  const selectedValues = currentQuestion ? (answers[currentQuestion.key] ?? []) : [];

  const canAdvance = useMemo(() => {
    if (!currentQuestion) return false;
    if (!currentQuestion.is_required) return true;
    return selectedValues.length >= Math.max(1, currentQuestion.min_selections);
  }, [currentQuestion, selectedValues]);

  // ------------------------------------------------------------- interactions

  const toggleOption = useCallback(
    (value: string) => {
      if (!currentQuestion) return;
      const isMulti = currentQuestion.type === 'multi_choice';
      const limit = currentQuestion.max_selections ?? Infinity;

      setAnswers((previous) => {
        const existing = previous[currentQuestion.key] ?? [];

        if (!isMulti) {
          return { ...previous, [currentQuestion.key]: [value] };
        }
        if (existing.includes(value)) {
          return {
            ...previous,
            [currentQuestion.key]: existing.filter((v) => v !== value),
          };
        }
        // At the selection cap, drop the oldest choice rather than silently
        // ignoring the click — the user's most recent intent should win.
        const next = existing.length >= limit ? existing.slice(1) : existing;
        return { ...previous, [currentQuestion.key]: [...next, value] };
      });
    },
    [currentQuestion],
  );

  const persistCurrentStep = useCallback(async () => {
    if (!currentQuestion || !sessionId) return;
    const values = answers[currentQuestion.key] ?? [];
    if (values.length === 0 && !currentQuestion.is_required) return;

    await api.submitAnswers(sessionId, [
      {
        question_key: currentQuestion.key,
        selected_values: values,
        time_spent_ms: Date.now() - stepEnteredAt.current,
      },
    ]);
  }, [answers, currentQuestion, sessionId]);

  const goNext = useCallback(async () => {
    if (!canAdvance || isSubmitting || !sessionId) return;
    setSubmitting(true);

    try {
      await persistCurrentStep();

      if (!isLastStep) {
        setStepIndex((index) => index + 1);
        stepEnteredAt.current = Date.now();
        return;
      }

      // Final step: generate and hand off to the results page.
      setGenerating(true);
      const result = await api.getRecommendations(sessionId);
      // Cached in sessionStorage so the results page renders instantly instead
      // of re-running the engine, while the run id keeps the URL shareable.
      try {
        window.sessionStorage.setItem(
          `mft.result.${result.run_id}`,
          JSON.stringify(result),
        );
      } catch {
        /* Storage may be unavailable; the results page refetches if so. */
      }
      router.push(`/results/${result.run_id}`);
    } catch (error) {
      setLoadError(
        error instanceof ApiError
          ? error.message
          : 'ثبت پاسخ ناموفق بود. دوباره تلاش کنید.',
      );
      setGenerating(false);
    } finally {
      setSubmitting(false);
    }
  }, [canAdvance, isLastStep, isSubmitting, persistCurrentStep, router, sessionId]);

  const goBack = useCallback(() => {
    if (stepIndex === 0) return;
    setStepIndex((index) => index - 1);
    stepEnteredAt.current = Date.now();
  }, [stepIndex]);

  // Keyboard navigation: Enter advances, Escape steps back. Cheap to support and
  // makes the wizard genuinely fast for keyboard users.
  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Enter' && canAdvance && !isSubmitting) {
        event.preventDefault();
        void goNext();
      } else if (event.key === 'Escape' && stepIndex > 0) {
        event.preventDefault();
        goBack();
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [canAdvance, goBack, goNext, isSubmitting, stepIndex]);

  // ------------------------------------------------------------------ render

  if (loadError && !questionnaire) {
    return (
      <div className="card mx-auto p-4 text-center" style={{ maxWidth: '28rem' }}>
        <p className="text-muted">{loadError}</p>
        <Button className="mt-3 mx-auto" onClick={() => window.location.reload()}>
          تلاش دوباره
        </Button>
      </div>
    );
  }

  if (!questionnaire || !currentQuestion) {
    return <WizardSkeleton />;
  }

  if (isGenerating) {
    return <GeneratingState />;
  }

  return (
    <div className="mx-auto w-100" style={{ maxWidth: '42rem' }}>
      <WizardProgress current={stepIndex + 1} total={totalSteps} />

      <div key={currentQuestion.key} className="wizard-step mt-4">
        <header className="text-center">
          <h1 className="h3 fw-bold">{currentQuestion.text_fa}</h1>
          {currentQuestion.helper_text_fa && (
            <p className="mt-2 text-muted">{currentQuestion.helper_text_fa}</p>
          )}
          {currentQuestion.type === 'multi_choice' && currentQuestion.max_selections && (
            <p className="mt-2 small text-muted">
              حداکثر {toPersianDigits(currentQuestion.max_selections)} گزینه
              {selectedValues.length > 0 &&
                ` — ${toPersianDigits(selectedValues.length)} انتخاب شده`}
            </p>
          )}
        </header>

        <div
          role={currentQuestion.type === 'multi_choice' ? 'group' : 'radiogroup'}
          aria-label={currentQuestion.text_fa}
          className={
            currentQuestion.options.length > 6
              ? 'row row-cols-1 row-cols-sm-2 row-cols-lg-3 g-3 mt-2'
              : 'row row-cols-1 row-cols-sm-2 g-3 mt-2'
          }
        >
          {currentQuestion.options.map((option) => (
            <div className="col" key={option.value}>
              <OptionCard
                option={option}
                isSelected={selectedValues.includes(option.value)}
                isMulti={currentQuestion.type === 'multi_choice'}
                onSelect={() => toggleOption(option.value)}
              />
            </div>
          ))}
        </div>
      </div>

      {loadError && (
        <p role="alert" className="mt-3 text-center small text-danger">
          {loadError}
        </p>
      )}

      <nav className="mt-4 d-flex align-items-center justify-content-between gap-3">
        <Button variant="ghost" onClick={goBack} disabled={stepIndex === 0 || isSubmitting}>
          {/* In RTL, "back" points right. */}
          <i className="bi bi-arrow-right me-2" aria-hidden />
          مرحله قبل
        </Button>

        <Button size="lg" onClick={goNext} disabled={!canAdvance || isSubmitting}>
          {isSubmitting ? (
            <span className="spinner-border spinner-border-sm me-2" aria-hidden />
          ) : isLastStep ? (
            <i className="bi bi-stars me-2" aria-hidden />
          ) : null}
          {isLastStep ? 'مشاهده پیشنهادها' : 'مرحله بعد'}
          {!isLastStep && !isSubmitting && <i className="bi bi-arrow-left ms-2" aria-hidden />}
        </Button>
      </nav>

      {!canAdvance && currentQuestion.is_required && (
        <p className="mt-3 text-center small text-muted">
          {currentQuestion.min_selections > 1
            ? `حداقل ${toPersianDigits(currentQuestion.min_selections)} گزینه را انتخاب کنید`
            : 'برای ادامه یک گزینه را انتخاب کنید'}
        </p>
      )}
    </div>
  );
}

/**
 * Evaluate a question's `visible_when` predicate against current answers.
 *
 * Shape: `{ question_key, operator, values }`. An unknown operator returns
 * `true` — a question the client cannot evaluate should still be asked rather
 * than silently dropped, since dropping it loses data.
 */
function isVisible(question: Question, answers: Record<string, string[]>): boolean {
  const condition = question.visible_when as
    | { question_key?: string; operator?: string; values?: string[] }
    | undefined;

  if (!condition || !condition.question_key || !condition.operator) return true;

  const given = answers[condition.question_key] ?? [];
  const expected = condition.values ?? [];

  switch (condition.operator) {
    case 'in':
      return given.some((value) => expected.includes(value));
    case 'not_in':
      return !given.some((value) => expected.includes(value));
    case 'answered':
      return given.length > 0;
    default:
      return true;
  }
}

function WizardSkeleton() {
  return (
    <div className="mx-auto w-100" style={{ maxWidth: '42rem' }} aria-busy="true" aria-live="polite">
      <span className="visually-hidden">در حال بارگذاری پرسش‌ها</span>
      <div className="placeholder-glow">
        <div className="placeholder col-12 rounded-pill" style={{ height: '0.375rem' }} />
      </div>
      <div className="mt-4 text-center placeholder-glow">
        <span className="placeholder col-6 rounded" style={{ height: '2rem', display: 'inline-block' }} />
      </div>
      <div className="row row-cols-1 row-cols-sm-2 g-3 mt-3 placeholder-glow">
        {Array.from({ length: 6 }).map((_, index) => (
          <div className="col" key={index}>
            <span className="placeholder col-12 rounded-3" style={{ height: '6rem', display: 'inline-block' }} />
          </div>
        ))}
      </div>
    </div>
  );
}

function GeneratingState() {
  return (
    <div className="mx-auto d-flex flex-column align-items-center text-center py-5" style={{ maxWidth: '28rem' }}>
      <div
        className="d-grid rounded-4 bg-primary bg-opacity-10 mb-4"
        style={{ width: '4rem', height: '4rem', placeItems: 'center' }}
      >
        <div className="spinner-border text-primary" role="status" aria-hidden />
      </div>
      <h2 className="h4 fw-bold">در حال تحلیل پاسخ‌های شما</h2>
      <p className="mt-2 text-muted">
        بر اساس هدف، سطح و بودجه شما، مناسب‌ترین دوره‌ها را از میان دوره‌های مجتمع
        فنی تهران انتخاب می‌کنیم.
      </p>
    </div>
  );
}
