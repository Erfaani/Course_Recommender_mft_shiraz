'use client';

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
    <div className="d-flex flex-column gap-4">
      <header>
        <h1 className="fs-4 fw-bold mb-0">بازخورد کاربران</h1>
        <p className="mt-1 small text-muted mb-0">بازخورد کاربران، تنها سیگنال واقعی کیفیت پیشنهادها است</p>
      </header>

      <div className="card p-3 d-flex flex-wrap flex-row align-items-center gap-4">
        <div className="form-check">
          <input
            type="checkbox"
            id="unreviewed-only"
            checked={unreviewedOnly}
            onChange={(event) => {
              setUnreviewedOnly(event.target.checked);
              setPage(1);
            }}
            className="form-check-input"
          />
          <label htmlFor="unreviewed-only" className="form-check-label small">
            فقط بازبینی‌نشده
          </label>
        </div>
        <div className="form-check">
          <input
            type="checkbox"
            id="has-comment"
            checked={hasComment}
            onChange={(event) => {
              setHasComment(event.target.checked);
              setPage(1);
            }}
            className="form-check-input"
          />
          <label htmlFor="has-comment" className="form-check-label small">
            فقط دارای متن
          </label>
        </div>
        {data && <span className="small text-muted">{toPersianDigits(data.total)} مورد</span>}
      </div>

      {isLoading && !data ? (
        <div className="d-flex flex-column gap-3 placeholder-glow" aria-busy="true">
          {Array.from({ length: 5 }).map((_, index) => (
            <span key={index} className="placeholder col-12 d-block rounded-3" style={{ height: '6rem' }} />
          ))}
        </div>
      ) : !data || data.items.length === 0 ? (
        <div className="card p-5 text-center">
          <i className="bi bi-chat-square-text text-muted fs-3 mx-auto" aria-hidden />
          <p className="mt-3 small text-muted mb-0">بازخوردی با این شرایط وجود ندارد.</p>
        </div>
      ) : (
        <>
          <div className="d-flex flex-column gap-3">
            {data.items.map((item) => (
              <article key={item.id} className="card p-3">
                <div className="d-flex flex-wrap align-items-center gap-2">
                  {item.kind === 'relevant' || item.kind === 'enrolled' ? (
                    <i className="bi bi-hand-thumbs-up text-success" aria-hidden />
                  ) : item.kind === 'not_relevant' ? (
                    <i className="bi bi-hand-thumbs-down text-danger" aria-hidden />
                  ) : (
                    <i className="bi bi-chat-square-text text-muted" aria-hidden />
                  )}
                  <Badge variant="secondary">{KIND_FA[item.kind] ?? item.kind}</Badge>
                  {item.rating !== null && (
                    <span className="small text-muted">امتیاز {toPersianDigits(item.rating)} از ۵</span>
                  )}
                  {item.is_reviewed && <Badge variant="success">بازبینی شد</Badge>}
                  <span className="ms-auto text-muted" style={{ fontSize: '0.75rem' }}>
                    {formatRelativeTime(item.created_at)}
                  </span>
                </div>

                {item.course_title_fa && <p className="mt-2 small fw-medium mb-0">{item.course_title_fa}</p>}

                {item.comment && (
                  <blockquote className="mt-2 bg-light rounded-3 p-3 small mb-0">{item.comment}</blockquote>
                )}

                {item.admin_note && (
                  <p className="mt-2 text-muted mb-0" style={{ fontSize: '0.75rem' }}>
                    یادداشت: {item.admin_note}
                  </p>
                )}

                {!item.is_reviewed && (
                  <div className="d-flex flex-wrap align-items-center gap-2 mt-3">
                    <input
                      type="text"
                      placeholder="یادداشت داخلی (اختیاری)"
                      value={notes[item.id] ?? ''}
                      onChange={(event) => setNotes((prev) => ({ ...prev, [item.id]: event.target.value }))}
                      className="form-control form-control-sm flex-grow-1"
                      style={{ maxWidth: '24rem' }}
                    />
                    <Button size="sm" variant="outline" onClick={() => markReviewed(item)}>
                      <i className="bi bi-check-lg me-1" aria-hidden />
                      بازبینی شد
                    </Button>
                  </div>
                )}
              </article>
            ))}
          </div>

          {totalPages > 1 && (
            <nav className="d-flex align-items-center justify-content-center gap-2">
              <Button variant="outline" size="sm" onClick={() => setPage((p) => Math.max(1, p - 1))} disabled={page === 1}>
                قبلی
              </Button>
              <span className="px-2 small text-muted">
                {toPersianDigits(page)} از {toPersianDigits(totalPages)}
              </span>
              <Button variant="outline" size="sm" onClick={() => setPage((p) => Math.min(totalPages, p + 1))} disabled={page >= totalPages}>
                بعدی
              </Button>
            </nav>
          )}
        </>
      )}
    </div>
  );
}
