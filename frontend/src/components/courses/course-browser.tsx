'use client';

import { Filter, Search, SearchX, X } from 'lucide-react';
import { useSearchParams } from 'next/navigation';
import { useEffect, useMemo, useState } from 'react';
import useSWR from 'swr';

import { CourseGridCard } from '@/components/courses/course-grid-card';
import { Button } from '@/components/ui/button';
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
  const [sort, setSort] = useState<string>('newest');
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

  const { data: categories } = useSWR<Category[]>(
    'categories',
    () => api.getCategories(),
    { revalidateOnFocus: false, dedupingInterval: 300_000 },
  );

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
      <div className="surface p-4">
        <div className="flex flex-col gap-3 sm:flex-row">
          <div className="relative flex-1">
            <Search
              className="pointer-events-none absolute start-3 top-1/2 size-4 -translate-y-1/2 text-muted-foreground"
              aria-hidden
            />
            <input
              type="search"
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              placeholder="نام دوره را جست‌وجو کنید…"
              aria-label="جست‌وجوی دوره"
              className="h-11 w-full rounded-lg border border-input bg-background ps-10 pe-3 text-sm outline-none transition-colors placeholder:text-muted-foreground focus:border-primary"
            />
          </div>

          <select
            value={sort}
            onChange={(event) => {
              setSort(event.target.value);
              setPage(1);
            }}
            aria-label="ترتیب نمایش"
            className="h-11 rounded-lg border border-input bg-background px-3 text-sm outline-none focus:border-primary"
          >
            {SORT_OPTIONS.map((option) => (
              <option key={option.value} value={option.value}>
                {option.label}
              </option>
            ))}
          </select>

          <Button
            variant="outline"
            onClick={() => setShowFilters((open) => !open)}
            aria-expanded={showFilters}
          >
            <Filter className="size-4" aria-hidden />
            فیلترها
            {activeFilterCount > 0 && (
              <span className="grid size-5 place-items-center rounded-full bg-primary text-xs text-primary-foreground">
                {toPersianDigits(activeFilterCount)}
              </span>
            )}
          </Button>
        </div>

        {showFilters && (
          <div className="mt-4 grid gap-4 border-t border-border pt-4 sm:grid-cols-3">
            <FilterSelect
              label="حوزه"
              value={category}
              onChange={(value) => {
                setCategory(value);
                setPage(1);
              }}
              options={[
                { value: '', label: 'همه حوزه‌ها' },
                ...(categories ?? []).map((c) => ({
                  value: c.slug,
                  label: c.name_fa,
                })),
              ]}
            />
            <FilterSelect
              label="سطح"
              value={difficulty}
              onChange={(value) => {
                setDifficulty(value);
                setPage(1);
              }}
              options={DIFFICULTY_FILTERS.map((d) => ({ ...d }))}
            />
            <FilterSelect
              label="بودجه"
              value={maxPrice}
              onChange={(value) => {
                setMaxPrice(value);
                setPage(1);
              }}
              options={BUDGET_FILTERS.map((b) => ({ ...b }))}
            />

            {activeFilterCount > 0 && (
              <div className="sm:col-span-3">
                <Button variant="ghost" size="sm" onClick={resetFilters}>
                  <X className="size-4" aria-hidden />
                  پاک کردن فیلترها
                </Button>
              </div>
            )}
          </div>
        )}
      </div>

      {/* --- results ---------------------------------------------------- */}
      {data && (
        <p className="mt-6 text-sm text-muted-foreground" aria-live="polite">
          {toPersianDigits(data.total)} دوره یافت شد
        </p>
      )}

      {isLoading && !data ? (
        <div className="mt-4 grid gap-5 sm:grid-cols-2 lg:grid-cols-3" aria-busy="true">
          {Array.from({ length: 6 }).map((_, index) => (
            <div key={index} className="surface overflow-hidden">
              <div className="skeleton h-40 w-full" />
              <div className="space-y-3 p-4">
                <div className="skeleton h-4 w-20" />
                <div className="skeleton h-5 w-full" />
                <div className="skeleton h-4 w-24" />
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
              <Button variant="outline" onClick={resetFilters}>
                پاک کردن فیلترها
              </Button>
            ) : undefined
          }
        />
      ) : (
        <>
          <div
            className={cn(
              'mt-4 grid gap-5 sm:grid-cols-2 lg:grid-cols-3',
              // Dim during a background refetch so the change is visible without
              // the list disappearing.
              isLoading && 'opacity-60 transition-opacity',
            )}
          >
            {data.items.map((course) => (
              <CourseGridCard key={course.id} course={course} />
            ))}
          </div>

          {totalPages > 1 && (
            <nav
              aria-label="صفحه‌بندی"
              className="mt-10 flex items-center justify-center gap-2"
            >
              <Button
                variant="outline"
                size="sm"
                onClick={() => setPage((p) => Math.max(1, p - 1))}
                disabled={page === 1}
              >
                قبلی
              </Button>
              <span className="px-3 text-sm text-muted-foreground">
                صفحه {toPersianDigits(page)} از {toPersianDigits(totalPages)}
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
    <label className="block">
      <span className="text-xs font-medium text-muted-foreground">{label}</span>
      <select
        value={value}
        onChange={(event) => onChange(event.target.value)}
        className="mt-1.5 h-10 w-full rounded-lg border border-input bg-background px-3 text-sm outline-none focus:border-primary"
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
    <div className="surface mt-6 p-12 text-center">
      <div className="mx-auto grid size-14 place-items-center rounded-2xl bg-muted">
        <SearchX className="size-7 text-muted-foreground" aria-hidden />
      </div>
      <h2 className="mt-5 font-bold">{title}</h2>
      <p className="mt-2 text-sm text-muted-foreground">{description}</p>
      {action && <div className="mt-6">{action}</div>}
    </div>
  );
}
