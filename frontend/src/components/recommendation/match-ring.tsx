'use client';

import { motion } from 'framer-motion';

import { toPersianDigits } from '@/lib/format';
import { cn } from '@/lib/utils';

/**
 * Circular match-percentage indicator.
 *
 * An SVG ring rather than a bar: it reads as a confidence score at a glance and
 * takes far less horizontal space on a card. Colour is graded by band so a weak
 * match is not presented with the same visual confidence as a strong one.
 */
export function MatchRing({ percent }: { percent: number }) {
  const clamped = Math.max(0, Math.min(100, percent));
  const radius = 22;
  const circumference = 2 * Math.PI * radius;
  const offset = circumference * (1 - clamped / 100);

  const tone =
    clamped >= 80 ? 'text-success' : clamped >= 60 ? 'text-primary' : 'text-warning';

  return (
    <div
      className="relative grid size-14 shrink-0 place-items-center"
      role="img"
      aria-label={`میزان تطابق ${toPersianDigits(Math.round(clamped))} درصد`}
    >
      {/* Rotated so the arc starts at 12 o'clock instead of 3 o'clock. */}
      <svg className="absolute size-14 -rotate-90" viewBox="0 0 52 52">
        <circle
          cx="26" cy="26" r={radius}
          className="fill-none stroke-muted"
          strokeWidth="4"
        />
        <motion.circle
          cx="26" cy="26" r={radius}
          className={cn('fill-none', tone)}
          stroke="currentColor"
          strokeWidth="4"
          strokeLinecap="round"
          strokeDasharray={circumference}
          initial={{ strokeDashoffset: circumference }}
          animate={{ strokeDashoffset: offset }}
          transition={{ duration: 0.9, ease: [0.22, 1, 0.36, 1] }}
        />
      </svg>
      <span className={cn('text-sm font-bold', tone)}>
        {toPersianDigits(Math.round(clamped))}
        <span className="text-[0.6rem]">٪</span>
      </span>
    </div>
  );
}
