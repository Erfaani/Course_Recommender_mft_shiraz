'use client';

import { motion } from 'framer-motion';

import { toPersianDigits } from '@/lib/format';

/** Step progress bar. Fills right-to-left, matching the reading direction. */
export function WizardProgress({ current, total }: { current: number; total: number }) {
  const percent = total > 0 ? (current / total) * 100 : 0;

  return (
    <div>
      <div className="flex items-baseline justify-between text-sm">
        <span className="font-semibold">
          مرحله {toPersianDigits(current)} از {toPersianDigits(total)}
        </span>
        <span className="text-muted-foreground">
          {toPersianDigits(Math.round(percent))}٪
        </span>
      </div>
      <div
        role="progressbar"
        aria-valuenow={current}
        aria-valuemin={1}
        aria-valuemax={total}
        aria-label="پیشرفت پرسشنامه"
        className="mt-2 h-1.5 overflow-hidden rounded-full bg-muted"
      >
        <motion.div
          className="h-full rounded-full bg-primary"
          initial={{ width: 0 }}
          animate={{ width: `${percent}%` }}
          transition={{ duration: 0.4, ease: [0.22, 1, 0.36, 1] }}
        />
      </div>
    </div>
  );
}
