'use client';

import { Lightbulb, TrendingUp } from 'lucide-react';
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

  const { data, error, isLoading } = useSWR<AIInsights>(
    ['admin-insights', days],
    () => adminApi.insights(days),
  );

  return (
    <div className="space-y-8">
      <header className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold">تحلیل هوشمند</h1>
          <p className="mt-1 text-sm text-muted-foreground">
            بر اساس پاسخ‌های واقعی کاربران در بازه انتخابی
          </p>
        </div>
        <div className="flex gap-1 rounded-lg border border-border p-1">
          {WINDOWS.map((option) => (
            <Button
              key={option.days}
              size="sm"
              variant={days === option.days ? 'default' : 'ghost'}
              onClick={() => setDays(option.days)}
            >
              {option.label}
            </Button>
          ))}
        </div>
      </header>

      {isLoading && !data ? (
        <div className="grid gap-5 lg:grid-cols-2" aria-busy="true">
          {Array.from({ length: 6 }).map((_, index) => (
            <div key={index} className="skeleton h-64" />
          ))}
        </div>
      ) : error || !data ? (
        <p className="surface p-8 text-center text-sm text-muted-foreground">
          بارگذاری تحلیل‌ها ناموفق بود.
        </p>
      ) : (
        <>
          {/* Unmet demand is the headline: it names catalogue gaps. */}
          {data.unmet_demand.length > 0 && (
            <section className="surface border-warning/40 bg-warning/5 p-5">
              <h2 className="flex items-center gap-2 font-bold">
                <Lightbulb className="size-4 text-warning-foreground" aria-hidden />
                تقاضای بی‌پاسخ
              </h2>
              <p className="mt-2 text-sm leading-relaxed text-muted-foreground">
                کاربران این حوزه‌ها را خواسته‌اند، اما فهرست دوره‌ها گزینه کافی
                ندارد. این‌ها فرصت‌های توسعه دوره هستند.
              </p>
              <ul className="mt-4 space-y-2.5">
                {data.unmet_demand.map((item) => (
                  <li
                    key={item.value}
                    className="flex flex-wrap items-baseline justify-between gap-2 border-b border-border pb-2 text-sm last:border-0"
                  >
                    <span className="font-medium">{item.label}</span>
                    <span className="text-muted-foreground">
                      {toPersianDigits(item.count)} درخواست /{' '}
                      {toPersianDigits(item.percentage)} دوره موجود
                    </span>
                  </li>
                ))}
              </ul>
            </section>
          )}

          {data.trending_interests.length > 0 && (
            <section className="surface p-5">
              <h2 className="flex items-center gap-2 font-bold">
                <TrendingUp className="size-4 text-success" aria-hidden />
                حوزه‌های در حال رشد
              </h2>
              <p className="mt-1 text-xs text-muted-foreground">
                افزایش درخواست در نیمه دوم بازه نسبت به نیمه اول
              </p>
              <div className="mt-4 flex flex-wrap gap-2">
                {data.trending_interests.map((item) => (
                  <span
                    key={item.value}
                    className="rounded-full bg-success/15 px-3 py-1 text-sm font-medium text-success"
                  >
                    {item.label} +{toPersianDigits(item.count)}
                  </span>
                ))}
              </div>
            </section>
          )}

          <div className="grid gap-5 lg:grid-cols-2">
            <BarList
              title="پرتقاضاترین حوزه‌ها"
              description="حوزه‌هایی که کاربران در پرسشنامه انتخاب کرده‌اند"
              items={data.most_requested_interests}
              valueLabel="انتخاب"
            />
            <BarList
              title="پرپیشنهادترین دوره‌ها"
              description="دوره‌هایی که موتور بیشتر پیشنهاد داده است"
              items={data.most_recommended_courses}
              valueLabel="بار"
            />
            <BarList
              title="اهداف کاربران"
              items={data.popular_goals}
              valueLabel="نفر"
            />
            <BarList
              title="دسته‌بندی‌های محبوب"
              items={data.popular_categories}
              valueLabel="بار"
            />
            <BarList
              title="توزیع بودجه"
              items={data.budget_distribution}
              valueLabel="نفر"
            />
            <BarList
              title="سطح فعلی کاربران"
              items={data.level_distribution}
              valueLabel="نفر"
            />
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
