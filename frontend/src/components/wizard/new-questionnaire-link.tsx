'use client';

import Link from 'next/link';

import { clearSession } from '@/lib/api';

/**
 * Link into a genuinely fresh wizard run.
 *
 * A plain `<Link href="/wizard">` would resume the stored session (by
 * design, so a reload doesn't lose progress) — this clears it first, so
 * "پرسشنامه جدید" actually starts at question one instead of resuming with
 * the previous answers.
 */
export function NewQuestionnaireLink({ className }: { className?: string }) {
  return (
    <Link href="/wizard" onClick={() => clearSession()} className={className}>
      پرسشنامه جدید
    </Link>
  );
}
