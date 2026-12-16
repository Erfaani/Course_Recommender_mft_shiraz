'use client';

import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';

import { FreeTextStep } from '@/components/wizard/free-text-step';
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
 *
 * `mode="text"` shows only the free-text question, for visitors who would
 * rather describe what they want than tick options. The server decides whether
 * the text says enough and answers with a Persian 422 when it does not.
 */
export function Wizard({ mode = 'full' }: { mode?: 'full' | 'text' }) {
  const textOnly = mode === 'text';
  const router = useRouter();

  const [questionnaire, setQuestionnaire] = useState<Questionnaire | null>(null);
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [answers, setAnswers] = useState<Record<string, string[]>>({});
  const [texts, setTexts] = useState<Record<string, string>>({});
  const [stepIndex, setStepIndex] = useState(0);
  // Which way the last move went, so the step animates in from that side.
  const [direction, setDirection] = useState<'forward' | 'back'>('forward');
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
        setTexts(session.free_text ?? {});
        if (!textOnly && session.answers && Object.keys(session.answers).length > 0) {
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
  }, [textOnly]);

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
    return questionnaire.questions.filter(
      (question) => isVisible(question, answers) && (!textOnly || question.type === 'free_text'),
    );
  }, [questionnaire, answers, textOnly]);

  const currentQuestion = visibleQuestions[stepIndex] ?? null;
  const totalSteps = visibleQuestions.length;
  const isLastStep = stepIndex >= totalSteps - 1;

  const selectedValues = currentQuestion ? (answers[currentQuestion.key] ?? []) : [];
  const isFreeText = currentQuestion?.type === 'free_text';
  const currentText = currentQuestion ? (texts[currentQuestion.key] ?? '') : '';

  const canAdvance = useMemo(() => {
    if (!currentQuestion) return false;
    if (currentQuestion.type === 'free_text') {
      // Optional inside the questionnaire; the whole input on the text-only path.
      return textOnly ? currentText.trim().length >= 3 : true;
    }
    if (!currentQuestion.is_required) return true;
    return selectedValues.length >= Math.max(1, currentQuestion.min_selections);
  }, [currentQuestion, selectedValues, currentText, textOnly]);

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
    if (currentQuestion.type === 'free_text') {
      // Always sent, even empty, so clearing the box really clears the answer.
      await api.submitAnswers(sessionId, [
        {
          question_key: currentQuestion.key,
          selected_values: [],
          free_text: currentText.trim() || null,
          time_spent_ms: Date.now() - stepEnteredAt.current,
        },
      ]);
      return;
    }
    const values = answers[currentQuestion.key] ?? [];
    if (values.length === 0 && !currentQuestion.is_required) return;

    await api.submitAnswers(sessionId, [
      {
        question_key: currentQuestion.key,
        selected_values: values,
        time_spent_ms: Date.now() - stepEnteredAt.current,
      },
    ]);
  }, [answers, currentQuestion, currentText, sessionId]);

  const goNext = useCallback(async () => {
    if (!canAdvance || isSubmitting || !sessionId) return;
    setSubmitting(true);

    try {
      await persistCurrentStep();

      if (!isLastStep) {
        setDirection('forward');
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
        window.sessionStorage.setItem(`mft.result.${result.run_id}`, JSON.stringify(result));
      } catch {
        /* Storage may be unavailable; the results page refetches if so. */
      }
      router.push(`/results/${result.run_id}`);
    } catch (error) {
      setLoadError(
        error instanceof ApiError ? error.message : 'ثبت پاسخ ناموفق بود. دوباره تلاش کنید.',
      );
      setGenerating(false);
    } finally {
      setSubmitting(false);
    }
  }, [canAdvance, isLastStep, isSubmitting, persistCurrentStep, router, sessionId]);

  const goBack = useCallback(() => {
    if (stepIndex === 0) return;
    setDirection('back');
    setStepIndex((index) => index - 1);
    stepEnteredAt.current = Date.now();
  }, [stepIndex]);

  // Keyboard navigation: Enter advances, Escape steps back. Cheap to support and
  // makes the wizard genuinely fast for keyboard users.
  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      // Enter inside the text box adds a line; that box handles Ctrl+Enter.
      if (event.target instanceof HTMLTextAreaElement) return;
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

      <div key={currentQuestion.key} className="wizard-step mt-4" data-direction={direction}>
        <header className="text-center">
          <h1 className="h3 fw-bold">
            {textOnly ? 'دنبال یادگیری چه چیزی هستید؟' : currentQuestion.text_fa}
          </h1>
          {textOnly ? (
            <p className="mt-2 text-muted">
              بنویسید چه چیزی می‌خواهید یاد بگیرید، چه چیزهایی را از قبل بلدید و چقدر وقت و بودجه
              دارید. هرچه مشخص‌تر، نتیجه دقیق‌تر.
            </p>
          ) : (
            currentQuestion.helper_text_fa && (
              <p className="mt-2 text-muted">{currentQuestion.helper_text_fa}</p>
            )
          )}
          {isFreeText && !textOnly && (
            <span className="badge rounded-pill text-bg-light border mt-1">اختیاری</span>
          )}
          {currentQuestion.type === 'multi_choice' && currentQuestion.max_selections && (
            <p className="mt-2 small text-muted">
              حداکثر {toPersianDigits(currentQuestion.max_selections)} گزینه
              {selectedValues.length > 0 &&
                ` — ${toPersianDigits(selectedValues.length)} انتخاب شده`}
            </p>
          )}
        </header>

        {isFreeText ? (
          <FreeTextStep
            value={currentText}
            isRequired={textOnly}
            onChange={(next) =>
              setTexts((previous) => ({ ...previous, [currentQuestion.key]: next }))
            }
            onSubmit={() => void goNext()}
          />
        ) : (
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
        )}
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

      {stepIndex === 0 && (
        <p className="mt-4 text-center small text-muted">
          {textOnly ? (
            <>
              ترجیح می‌دهید گزینه انتخاب کنید؟ <Link href="/wizard">پاسخ به پرسش‌ها</Link>
            </>
          ) : (
            <>
              ترجیح می‌دهید خودتان بنویسید؟{' '}
              <Link href="/wizard?mode=text">توضیح به زبان خودتان</Link>
            </>
          )}
        </p>
      )}

      {textOnly && !canAdvance && (
        <p className="mt-3 text-center small text-muted">برای ادامه چند کلمه بنویسید.</p>
      )}

      {!canAdvance && !isFreeText && currentQuestion.is_required && (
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
    { question_key?: string; operator?: string; values?: string[] } | undefined;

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
    <div
      className="mx-auto w-100"
      style={{ maxWidth: '42rem' }}
      aria-busy="true"
      aria-live="polite"
    >
      <span className="visually-hidden">در حال بارگذاری پرسش‌ها</span>
      <div className="placeholder-glow">
        <div className="placeholder col-12 rounded-pill" style={{ height: '0.375rem' }} />
      </div>
      <div className="mt-4 text-center placeholder-glow">
        <span
          className="placeholder col-6 rounded"
          style={{ height: '2rem', display: 'inline-block' }}
        />
      </div>
      <div className="row row-cols-1 row-cols-sm-2 g-3 mt-3 placeholder-glow">
        {Array.from({ length: 6 }).map((_, index) => (
          <div className="col" key={index}>
            <span
              className="placeholder col-12 rounded-3"
              style={{ height: '6rem', display: 'inline-block' }}
            />
          </div>
        ))}
      </div>
    </div>
  );
}

/** What the server actually does, in order. Each line appears in turn. */
const GENERATING_STAGES = [
  'خواندن پاسخ‌ها و نوشته شما',
  'مقایسه با دوره‌های فعال مجتمع',
  'چیدن نقشه‌راه به ترتیب پیش‌نیازها',
];

function GeneratingState() {
  const [shown, setShown] = useState(1);
  useEffect(() => {
    if (shown >= GENERATING_STAGES.length) return;
    const timer = window.setTimeout(() => setShown((count) => count + 1), 700);
    return () => window.clearTimeout(timer);
  }, [shown]);

  return (
    <div
      className="mx-auto d-flex flex-column align-items-center text-center py-5"
      style={{ maxWidth: '28rem' }}
      aria-live="polite"
    >
      <div
        className="d-grid rounded-4 bg-primary bg-opacity-10 mb-4 generating-pulse"
        style={{ width: '4rem', height: '4rem', placeItems: 'center' }}
      >
        <div className="spinner-border text-primary" role="status" aria-hidden />
      </div>
      <h2 className="h4 fw-bold">در حال تحلیل پاسخ‌های شما</h2>
      <ul className="list-unstyled mt-3 mb-0 small" style={{ textAlign: 'start' }}>
        {GENERATING_STAGES.slice(0, shown).map((stage, index) => {
          const done = index < shown - 1;
          return (
            <li key={stage} className="generating-stage d-flex align-items-center gap-2 mt-2">
              <i
                className={
                  done ? 'bi bi-check-circle-fill text-success' : 'bi bi-three-dots text-primary'
                }
                aria-hidden
              />
              <span className={done ? 'text-muted' : 'fw-semibold'}>{stage}</span>
            </li>
          );
        })}
      </ul>
    </div>
  );
}
