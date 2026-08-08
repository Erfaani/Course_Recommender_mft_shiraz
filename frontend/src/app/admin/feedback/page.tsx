'use client';

import { Check, MessageSquare, ThumbsDown, ThumbsUp } from 'lucide-react';
import { useState } from 'react';
import useSWR from 'swr';

import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { adminApi, type FeedbackItem } from '@/lib/admin-api';
import type { Paged } from '@/lib/api';
import { formatRelativeTime, toPersianDigits } from '@/lib/format';

const KIND_FA: Record<string, string> = {
  relevant: 'مناسب بود',
  not_relevant: 'مناسب نبود',
  enrolled: 'ثبت‌نام کرد',
  rating: 'امتیاز',
  comment: 'نظر',
};

/** User feedback review queue. */
export default function AdminFeedbackPage() {
  const [page, setPage] = useState(1);
  const [unreviewedOnly, setUnreviewedOnly] = useState(false);
  const [hasComment, setHasComment] = useState(false);
  const [notes, setNotes] = useState<Record<number, string>>({});

  const { data, isLoading, mutate } = useSWR<Paged<FeedbackItem>>(
    ['admin-feedback', page, unreviewedOnly, hasComment],
    () => adminApi.feedback({ page, unreviewedOnly, hasComment }),
  );

  const markReviewed = async (item: FeedbackItem) => {
    await adminApi.reviewFeedback(item.id, {
      is_reviewed: true,
      admin_note: notes[item.id] ?? undefined,
    });
    await mutate();
  };

  const totalPages = data ? Math.max(1, Math.ceil(data.total / data.page_size)) : 1;

  return (
    <div className="space-y-6">
      <header>
        <h1 className="text-2xl font-bold">بازخورد کاربران</h1>
        <p className="mt-1 text-sm text-muted-foreground">
          بازخورد کاربران، تنها سیگنال واقعی کیفیت پیشنهادها است
        </p>
      </header>

      <div className="surface flex flex-wrap items-center gap-4 p-4">
        <label className="flex items-center gap-2 text-sm">
          <input
            type="checkbox"
            checked={unreviewedOnly}
            onChange={(event) => {
              setUnreviewedOnly(event.target.checked);
              setPage(1);
            }}
            className="size-4 rounded border-input"
          />
          فقط بازبینی‌نشده
        </label>
        <label className="flex items-center gap-2 text-sm">
          <input
            type="checkbox"
            checked={hasComment}
            onChange={(event) => {
              setHasComment(event.target.checked);
              setPage(1);
            }}
            className="size-4 rounded border-input"
          />
          فقط دارای متن
        </label>
        {data && (
          <span className="text-sm text-muted-foreground">
            {toPersianDigits(data.total)} مورد
          </span>
        )}
      </div>

      {isLoading && !data ? (
        <div className="space-y-3" aria-busy="true">
          {Array.from({ length: 5 }).map((_, index) => (
            <div key={index} className="skeleton h-24" />
          ))}
        </div>
      ) : !data || data.items.length === 0 ? (
        <div className="surface p-10 text-center">
          <MessageSquare className="mx-auto size-8 text-muted-foreground" aria-hidden />
          <p className="mt-4 text-sm text-muted-foreground">
            بازخوردی با این شرایط وجود ندارد.
          </p>
        </div>
      ) : (
        <>
          <div className="space-y-3">
            {data.items.map((item) => (
              <article key={item.id} className="surface p-4">
                <div className="flex flex-wrap items-center gap-3">
                  {item.kind === 'relevant' || item.kind === 'enrolled' ? (
                    <ThumbsUp className="size-4 text-success" aria-hidden />
                  ) : item.kind === 'not_relevant' ? (
                    <ThumbsDown className="size-4 text-destructive" aria-hidden />
                  ) : (
                    <MessageSquare className="size-4 text-muted-foreground" aria-hidden />
                  )}
                  <Badge variant="secondary">{KIND_FA[item.kind] ?? item.kind}</Badge>
                  {item.rating !== null && (
                    <span className="text-sm text-muted-foreground">
                      امتیاز {toPersianDigits(item.rating)} از ۵
                    </span>
                  )}
                  {item.is_reviewed && <Badge variant="success">بازبینی شد</Badge>}
                  <span className="ms-auto text-xs text-muted-foreground">
                    {formatRelativeTime(item.created_at)}
                  </span>
                </div>

                {item.course_title_fa && (
                  <p className="mt-2.5 text-sm font-medium">{item.course_title_fa}</p>
                )}

                {item.comment && (
                  <blockquote className="mt-2.5 rounded-lg bg-muted/60 p-3 text-sm leading-relaxed">
                    {item.comment}
                  </blockquote>
                )}

                {item.admin_note && (
                  <p className="mt-2.5 text-xs text-muted-foreground">
                    یادداشت: {item.admin_note}
                  </p>
                )}

                {!item.is_reviewed && (
                  <div className="mt-3 flex flex-wrap items-center gap-2">
                    <input
                      type="text"
                      placeholder="یادداشت داخلی (اختیاری)"
                      value={notes[item.id] ?? ''}
                      onChange={(event) =>
                        setNotes((prev) => ({ ...prev, [item.id]: event.target.value }))
                      }
                      className="h-9 flex-1 rounded-lg border border-input bg-background px-3 text-sm outline-none focus:border-primary"
                    />
                    <Button size="sm" variant="outline" onClick={() => markReviewed(item)}>
                      <Check className="size-4" aria-hidden />
                      بازبینی شد
                    </Button>
                  </div>
                )}
              </article>
            ))}
          </div>

          {totalPages > 1 && (
            <nav className="flex items-center justify-center gap-2">
              <Button
                variant="outline"
                size="sm"
                onClick={() => setPage((p) => Math.max(1, p - 1))}
                disabled={page === 1}
              >
                قبلی
              </Button>
              <span className="px-2 text-sm text-muted-foreground">
                {toPersianDigits(page)} از {toPersianDigits(totalPages)}
              </span>
              <Button
                variant="outline"
                size="sm"
                onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
                disabled={page >= totalPages}
              >
                بعدی
              </Button>
            </nav>
          )}
        </>
      )}
    </div>
  );
}
