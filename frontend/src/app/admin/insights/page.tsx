'use client';

import { useState } from 'react';
import useSWR from 'swr';

import { BarList } from '@/components/admin/bar-list';
import { Button } from '@/components/ui/button';
import { adminApi, type AIInsights } from '@/lib/admin-api';
import { toPersianDigits } from '@/lib/format';

const WINDOWS = [
  { days: 7, label: '۷ روز' },
  { days: 30, label: '۳۰ روز' },
  { days: 90, label: '۹۰ روز' },
] as const;

/**
 * AI insights derived from real questionnaire and feedback data.
 *
 * Nothing here is estimated. The most commercially useful panel is "unmet
 * demand": interests users repeatedly ask for that the catalogue barely serves —
 * in effect, a list of courses worth creating.
 */
export default function AdminInsightsPage() {
  const [days, setDays] = useState<number>(30);

  const { data, error, isLoading } = useSWR<AIInsights>(['admin-insights', days], () => adminApi.insights(days));

  return (
    <div className="d-flex flex-column gap-5">
      <header className="d-flex flex-wrap align-items-center justify-content-between gap-3">
        <div>
          <h1 className="fs-4 fw-bold mb-0">تحلیل هوشمند</h1>
          <p className="mt-1 small text-muted mb-0">بر اساس پاسخ‌های واقعی کاربران در بازه انتخابی</p>
        </div>
        <div className="d-flex gap-1 border rounded-3 p-1">
          {WINDOWS.map((option) => (
            <Button
              key={option.days}
              size="sm"
              variant={days === option.days ? 'primary' : 'ghost'}
              onClick={() => setDays(option.days)}
            >
              {option.label}
            </Button>
          ))}
        </div>
      </header>

      {isLoading && !data ? (
        <div className="row row-cols-1 row-cols-lg-2 g-4 placeholder-glow" aria-busy="true">
          {Array.from({ length: 6 }).map((_, index) => (
            <div className="col" key={index}>
              <span className="placeholder col-12 d-block rounded-3" style={{ height: '16rem' }} />
            </div>
          ))}
        </div>
      ) : error || !data ? (
        <p className="card p-4 text-center small text-muted mb-0">بارگذاری تحلیل‌ها ناموفق بود.</p>
      ) : (
        <>
          {/* Unmet demand is the headline: it names catalogue gaps. */}
          {data.unmet_demand.length > 0 && (
            <section className="card border-warning bg-warning-subtle p-4">
              <h2 className="d-flex align-items-center gap-2 fw-bold h6">
                <i className="bi bi-lightbulb text-warning-emphasis" aria-hidden />
                تقاضای بی‌پاسخ
              </h2>
              <p className="mt-2 small text-muted">
                کاربران این حوزه‌ها را خواسته‌اند، اما فهرست دوره‌ها گزینه کافی
                ندارد. این‌ها فرصت‌های توسعه دوره هستند.
              </p>
              <ul className="list-unstyled mt-3 mb-0 d-flex flex-column gap-2">
                {data.unmet_demand.map((item) => (
                  <li key={item.value} className="d-flex flex-wrap align-items-baseline justify-content-between gap-2 border-bottom pb-2 small">
                    <span className="fw-medium">{item.label}</span>
                    <span className="text-muted">
                      {toPersianDigits(item.count)} درخواست / {toPersianDigits(item.percentage)} دوره موجود
                    </span>
                  </li>
                ))}
              </ul>
            </section>
          )}

          {data.trending_interests.length > 0 && (
            <section className="card p-4">
              <h2 className="d-flex align-items-center gap-2 fw-bold h6">
                <i className="bi bi-graph-up-arrow text-success" aria-hidden />
                حوزه‌های در حال رشد
              </h2>
              <p className="mt-1 text-muted" style={{ fontSize: '0.75rem' }}>
                افزایش درخواست در نیمه دوم بازه نسبت به نیمه اول
              </p>
              <div className="d-flex flex-wrap gap-2 mt-3">
                {data.trending_interests.map((item) => (
                  <span key={item.value} className="badge rounded-pill bg-success-subtle text-success-emphasis fw-medium">
                    {item.label} +{toPersianDigits(item.count)}
                  </span>
                ))}
              </div>
            </section>
          )}

          <div className="row row-cols-1 row-cols-lg-2 g-4">
            <div className="col">
              <BarList
                title="پرتقاضاترین حوزه‌ها"
                description="حوزه‌هایی که کاربران در پرسشنامه انتخاب کرده‌اند"
                items={data.most_requested_interests}
                valueLabel="انتخاب"
              />
            </div>
            <div className="col">
              <BarList
                title="پرپیشنهادترین دوره‌ها"
                description="دوره‌هایی که موتور بیشتر پیشنهاد داده است"
                items={data.most_recommended_courses}
                valueLabel="بار"
              />
            </div>
            <div className="col">
              <BarList title="اهداف کاربران" items={data.popular_goals} valueLabel="نفر" />
            </div>
            <div className="col">
              <BarList title="دسته‌بندی‌های محبوب" items={data.popular_categories} valueLabel="بار" />
            </div>
            <div className="col">
              <BarList title="توزیع بودجه" items={data.budget_distribution} valueLabel="نفر" />
            </div>
            <div className="col">
              <BarList title="سطح فعلی کاربران" items={data.level_distribution} valueLabel="نفر" />
            </div>
          </div>

          <BarList
            title="ریزش در پرسشنامه"
            description="مرحله‌ای که کاربران پرسشنامه را رها کرده‌اند — مرحله با بیشترین ریزش، نامزد بازنویسی است"
            items={data.drop_off_by_step}
            valueLabel="نشست"
            emptyMessage="هیچ پرسشنامه نیمه‌کاره‌ای ثبت نشده است."
          />
        </>
      )}
    </div>
  );
}
