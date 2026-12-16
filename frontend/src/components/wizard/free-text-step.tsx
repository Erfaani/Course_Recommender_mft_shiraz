'use client';

import { useId, useRef } from 'react';

import { toPersianDigits } from '@/lib/format';

/** Mirrors `MAX_LENGTH` in `backend/engine/nlp/freetext.py`. */
export const FREE_TEXT_MAX_LENGTH = 1000;

const EXAMPLES = [
  'پایتون بلدم و می‌خواهم سراغ هوش مصنوعی بروم.',
  'تازه‌کارم، هفته‌ای ۵ ساعت وقت دارم و می‌خواهم طراحی سایت یاد بگیرم.',
  'برای مهاجرت زبان انگلیسی لازم دارم؛ سطحم متوسط است.',
  'بودجه‌ام حدود ۴ میلیون تومان است و دوره آنلاین می‌خواهم.',
];

/**
 * The optional "in your own words" step.
 *
 * Read on the server by fixed rules (`engine/nlp/freetext.py`), not by a
 * language model, so the page says plainly what helps: subject, what the
 * visitor already knows, time and budget.
 */
export function FreeTextStep({
  value,
  onChange,
  onSubmit,
  isRequired,
}: {
  value: string;
  onChange: (next: string) => void;
  /** Ctrl+Enter, since a plain Enter must add a line. */
  onSubmit: () => void;
  isRequired: boolean;
}) {
  const fieldId = useId();
  const hintId = useId();
  const fieldRef = useRef<HTMLTextAreaElement>(null);
  const remaining = FREE_TEXT_MAX_LENGTH - value.length;

  const addExample = (example: string) => {
    const joined = (value.trim() ? `${value.trim()} ${example}` : example).slice(
      0,
      FREE_TEXT_MAX_LENGTH,
    );
    onChange(joined);
    // Show where the text went and let the visitor keep typing after it.
    const field = fieldRef.current;
    if (field) {
      field.classList.remove('flash-once');
      void field.offsetWidth; // Restart the animation on repeated clicks.
      field.classList.add('flash-once');
      field.focus();
      requestAnimationFrame(() => field.setSelectionRange(joined.length, joined.length));
    }
  };

  return (
    <div className="mt-3">
      <label htmlFor={fieldId} className="visually-hidden">
        توضیح به زبان خودتان
      </label>
      <textarea
        ref={fieldRef}
        id={fieldId}
        className="form-control form-control-lg"
        rows={6}
        dir="auto"
        maxLength={FREE_TEXT_MAX_LENGTH}
        value={value}
        required={isRequired}
        aria-describedby={hintId}
        placeholder="مثلاً: HTML و CSS بلدم، می‌خواهم برنامه‌نویس وب شوم و هفته‌ای ۶ ساعت وقت دارم."
        onChange={(event) => onChange(event.target.value)}
        onKeyDown={(event) => {
          if (event.key === 'Enter' && (event.ctrlKey || event.metaKey)) {
            event.preventDefault();
            onSubmit();
          }
        }}
      />

      <div
        id={hintId}
        className="d-flex flex-wrap justify-content-between gap-2 mt-2 small text-muted"
      >
        <span>
          <i className="bi bi-shield-lock me-1" aria-hidden />
          شماره تماس، کد ملی یا نشانی ننویسید؛ اگر بنویسید، پیش از ذخیره پاک می‌شود.
        </span>
        <span aria-live="polite">{toPersianDigits(remaining)} نویسه باقی مانده</span>
      </div>

      <div className="mt-4">
        <p className="small fw-semibold mb-2">نمونه‌هایی که کمک می‌کنند:</p>
        <div className="d-flex flex-wrap gap-2">
          {EXAMPLES.map((example) => (
            <button
              key={example}
              type="button"
              className="btn btn-sm btn-outline-secondary rounded-pill text-start"
              onClick={() => addExample(example)}
            >
              <i className="bi bi-plus me-1" aria-hidden />
              {example}
            </button>
          ))}
        </div>
      </div>
    </div>
  );
}
