'use client';

import { useSearchParams } from 'next/navigation';
import { useEffect, useMemo, useState } from 'react';
import useSWR from 'swr';

import { CourseGridCard } from '@/components/courses/course-grid-card';
import { api, type Category, type CourseCard, type Paged } from '@/lib/api';
import { toPersianDigits } from '@/lib/format';
import { cn } from '@/lib/utils';

const PAGE_SIZE = 12;

const DIFFICULTY_FILTERS = [
  { value: '', label: 'همه سطوح' },
  { value: 'none', label: 'بدون تجربه' },
  { value: 'beginner', label: 'مبتدی' },
  { value: 'intermediate', label: 'متوسط' },
  { value: 'advanced', label: 'پیشرفته' },
] as const;

const SORT_OPTIONS = [
  { value: 'newest', label: 'جدیدترین' },
  { value: 'popular', label: 'محبوب‌ترین' },
  { value: 'discount', label: 'بیشترین تخفیف' },
  { value: 'starting_soon', label: 'نزدیک به شروع' },
  { value: 'price_asc', label: 'ارزان‌ترین' },
  { value: 'price_desc', label: 'گران‌ترین' },
] as const;

const BUDGET_FILTERS = [
  { value: '', label: 'هر قیمتی' },
  { value: '5000000', label: 'تا ۵ میلیون' },
  { value: '10000000', label: 'تا ۱۰ میلیون' },
  { value: '20000000', label: 'تا ۲۰ میلیون' },
] as const;

/**
 * Course catalogue browser.
 *
 * Filter state lives in React rather than the URL, with one exception: the
 * `category` query parameter, because the landing page links here with it set.
 * Reading it on mount makes those links work without turning every filter change
 * into a navigation.
 */
export function CourseBrowser() {
  const searchParams = useSearchParams();

  const [query, setQuery] = useState('');
  const [debouncedQuery, setDebouncedQuery] = useState('');
  const [category, setCategory] = useState(searchParams.get('category') ?? '');
  const [difficulty, setDifficulty] = useState('');
  const [maxPrice, setMaxPrice] = useState('');
  const [sort, setSort] = useState<string>(searchParams.get('sort') ?? 'newest');
  const [page, setPage] = useState(1);
  const [showFilters, setShowFilters] = useState(false);

  // Debounce the search term so typing does not fire a request per keystroke.
  useEffect(() => {
    const timer = setTimeout(() => {
      setDebouncedQuery(query);
      setPage(1);
    }, 350);
    return () => clearTimeout(timer);
  }, [query]);

  const { data: categories } = useSWR<Category[]>('categories', () => api.getCategories(), {
    revalidateOnFocus: false,
    dedupingInterval: 300_000,
  });

  const params = useMemo(
    () => ({
      page,
      page_size: PAGE_SIZE,
      q: debouncedQuery || undefined,
      category: category || undefined,
      difficulty: difficulty || undefined,
      max_price: maxPrice || undefined,
      sort,
    }),
    [page, debouncedQuery, category, difficulty, maxPrice, sort],
  );

  const { data, error, isLoading } = useSWR<Paged<CourseCard>>(
    ['courses', params],
    () => api.listCourses(params),
    { keepPreviousData: true, revalidateOnFocus: false },
  );

  const activeFilterCount = [category, difficulty, maxPrice].filter(Boolean).length;
  const totalPages = data ? Math.max(1, Math.ceil(data.total / data.page_size)) : 1;

  const resetFilters = () => {
    setCategory('');
    setDifficulty('');
    setMaxPrice('');
    setQuery('');
    setPage(1);
  };

  return (
    <div>
      {/* --- search and filter bar ------------------------------------- */}
      <div className="card p-3">
        <div className="d-flex flex-column flex-sm-row gap-2">
          <div className="position-relative flex-grow-1">
            <i
              className="bi bi-search position-absolute top-50 translate-middle-y text-muted"
              style={{ insetInlineStart: '0.75rem' }}
              aria-hidden
            />
            <input
              type="search"
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              placeholder="نام دوره را جست‌وجو کنید…"
              aria-label="جست‌وجوی دوره"
              className="form-control"
              style={{ paddingInlineStart: '2.25rem' }}
            />
          </div>

          <select
            value={sort}
            onChange={(event) => {
              setSort(event.target.value);
              setPage(1);
            }}
            aria-label="ترتیب نمایش"
            className="form-select"
            style={{ maxWidth: '12rem' }}
          >
            {SORT_OPTIONS.map((option) => (
              <option key={option.value} value={option.value}>
                {option.label}
              </option>
            ))}
          </select>

          <button
            type="button"
            className="btn btn-outline-secondary text-nowrap"
            onClick={() => setShowFilters((open) => !open)}
            aria-expanded={showFilters}
          >
            <i className="bi bi-funnel me-2" aria-hidden />
            فیلترها
            {activeFilterCount > 0 && (
              <span className="badge rounded-pill text-bg-primary ms-2">
                {toPersianDigits(activeFilterCount)}
              </span>
            )}
          </button>
        </div>

        {showFilters && (
          <div className="row g-3 border-top mt-3 pt-3">
            <div className="col-12 col-sm-4">
              <FilterSelect
                label="حوزه"
                value={category}
                onChange={(value) => {
                  setCategory(value);
                  setPage(1);
                }}
                options={[
                  { value: '', label: 'همه حوزه‌ها' },
                  ...(categories ?? []).map((c) => ({ value: c.slug, label: c.name_fa })),
                ]}
              />
            </div>
            <div className="col-12 col-sm-4">
              <FilterSelect
                label="سطح"
                value={difficulty}
                onChange={(value) => {
                  setDifficulty(value);
                  setPage(1);
                }}
                options={DIFFICULTY_FILTERS.map((d) => ({ ...d }))}
              />
            </div>
            <div className="col-12 col-sm-4">
              <FilterSelect
                label="بودجه"
                value={maxPrice}
                onChange={(value) => {
                  setMaxPrice(value);
                  setPage(1);
                }}
                options={BUDGET_FILTERS.map((b) => ({ ...b }))}
              />
            </div>

            {activeFilterCount > 0 && (
              <div className="col-12">
                <button type="button" className="btn btn-link btn-sm p-0" onClick={resetFilters}>
                  <i className="bi bi-x-lg me-1" aria-hidden />
                  پاک کردن فیلترها
                </button>
              </div>
            )}
          </div>
        )}
      </div>

      {/* --- results ---------------------------------------------------- */}
      {data && (
        <p className="mt-4 small text-muted" aria-live="polite">
          {toPersianDigits(data.total)} دوره یافت شد
        </p>
      )}

      {isLoading && !data ? (
        <div className="row row-cols-1 row-cols-sm-2 row-cols-lg-3 g-4" aria-busy="true">
          {Array.from({ length: 6 }).map((_, index) => (
            <div className="col" key={index}>
              <div className="card placeholder-glow">
                <span className="placeholder col-12" style={{ height: '10rem' }} />
                <div className="card-body">
                  <span className="placeholder col-4 d-block mb-2" />
                  <span className="placeholder col-9 d-block" style={{ height: '1.25rem' }} />
                </div>
              </div>
            </div>
          ))}
        </div>
      ) : error ? (
        <EmptyResult
          title="بارگذاری دوره‌ها ناموفق بود"
          description="لطفاً اتصال خود را بررسی کنید و دوباره تلاش کنید."
        />
      ) : !data || data.items.length === 0 ? (
        <EmptyResult
          title="دوره‌ای با این مشخصات پیدا نشد"
          description="فیلترها را تغییر دهید یا عبارت جست‌وجو را کوتاه‌تر کنید."
          action={
            activeFilterCount > 0 || query ? (
              <button type="button" className="btn btn-outline-primary" onClick={resetFilters}>
                پاک کردن فیلترها
              </button>
            ) : undefined
          }
        />
      ) : (
        <>
          <div
            className={cn(
              'row row-cols-1 row-cols-sm-2 row-cols-lg-3 g-4 mt-0 stagger-grid',
              // Dim during a background refetch so the change is visible without
              // the list disappearing.
              isLoading && 'opacity-50',
            )}
          >
            {data.items.map((course) => (
              <div className="col" key={course.id}>
                <CourseGridCard course={course} />
              </div>
            ))}
          </div>

          {totalPages > 1 && (
            <nav aria-label="صفحه‌بندی" className="d-flex align-items-center justify-content-center gap-2 mt-5">
              <button
                type="button"
                className="btn btn-outline-secondary btn-sm"
                onClick={() => setPage((p) => Math.max(1, p - 1))}
                disabled={page === 1}
              >
                قبلی
              </button>
              <span className="px-2 small text-muted">
                صفحه {toPersianDigits(page)} از {toPersianDigits(totalPages)}
              </span>
              <button
                type="button"
                className="btn btn-outline-secondary btn-sm"
                onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
                disabled={page >= totalPages}
              >
                بعدی
              </button>
            </nav>
          )}
        </>
      )}
    </div>
  );
}

function FilterSelect({
  label,
  value,
  onChange,
  options,
}: {
  label: string;
  value: string;
  onChange: (value: string) => void;
  options: Array<{ value: string; label: string }>;
}) {
  return (
    <label className="form-label small text-muted w-100 mb-0">
      {label}
      <select
        value={value}
        onChange={(event) => onChange(event.target.value)}
        className="form-select mt-1"
      >
        {options.map((option) => (
          <option key={option.value} value={option.value}>
            {option.label}
          </option>
        ))}
      </select>
    </label>
  );
}

function EmptyResult({
  title,
  description,
  action,
}: {
  title: string;
  description: string;
  action?: React.ReactNode;
}) {
  return (
    <div className="card text-center p-5 mt-4">
      <div
        className="mx-auto d-grid rounded-4 bg-light"
        style={{ width: '3.5rem', height: '3.5rem', placeItems: 'center' }}
      >
        <i className="bi bi-search text-muted fs-4" aria-hidden />
      </div>
      <h2 className="h6 fw-bold mt-4">{title}</h2>
      <p className="small text-muted mt-2">{description}</p>
      {action && <div className="mt-3">{action}</div>}
    </div>
  );
}
