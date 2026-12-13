/**
 * Persian formatting helpers.
 *
 * Persian readers expect Persian digits (۰-۹). The API returns ASCII numbers, so
 * every user-facing number passes through here. Crucially these functions
 * distinguish "unknown" from "zero": the upstream catalogue leaves most fields
 * empty (duration is published for only ~7% of courses), and rendering a missing
 * price as «۰ تومان» would be a lie the user could act on.
 */

const PERSIAN_DIGITS = ['۰', '۱', '۲', '۳', '۴', '۵', '۶', '۷', '۸', '۹'] as const;

/** Convert ASCII digits in a string to Persian digits. */
export function toPersianDigits(input: string | number): string {
  // The `?? d` satisfies `noUncheckedIndexedAccess`: the regex guarantees a
  // single digit, so the index is always 0-9, but the compiler cannot know that.
  return String(input).replace(/\d/g, (d) => PERSIAN_DIGITS[Number(d)] ?? d);
}

/**
 * Format a Toman price with thousands separators and Persian digits.
 *
 * Returns `null` for a missing price so callers must handle absence explicitly
 * rather than accidentally rendering a zero.
 */
export function formatPrice(toman: number | null | undefined): string | null {
  if (toman === null || toman === undefined) return null;
  if (toman === 0) return 'رایگان';
  return `${toPersianDigits(toman.toLocaleString('en-US'))} تومان`;
}

/** Short price form for dense layouts: «۵٫۸ میلیون تومان». */
export function formatPriceCompact(toman: number | null | undefined): string | null {
  if (toman === null || toman === undefined) return null;
  if (toman === 0) return 'رایگان';
  if (toman >= 1_000_000) {
    const millions = toman / 1_000_000;
    // One decimal only when it carries information.
    const text = millions % 1 === 0 ? millions.toFixed(0) : millions.toFixed(1);
    return `${toPersianDigits(text.replace('.', '٫'))} میلیون تومان`;
  }
  if (toman >= 1000) {
    return `${toPersianDigits(Math.round(toman / 1000))} هزار تومان`;
  }
  return `${toPersianDigits(toman)} تومان`;
}

/** Format a duration in hours, or `null` when unpublished. */
export function formatDuration(hours: number | null | undefined): string | null {
  if (hours === null || hours === undefined || hours <= 0) return null;
  if (hours < 1) {
    return `${toPersianDigits(Math.round(hours * 60))} دقیقه`;
  }
  const rounded = hours % 1 === 0 ? hours.toFixed(0) : hours.toFixed(1);
  return `${toPersianDigits(rounded.replace('.', '٫'))} ساعت`;
}

/** Format a session count, or `null` when unknown. */
export function formatSessions(count: number | null | undefined): string | null {
  if (!count || count <= 0) return null;
  return `${toPersianDigits(count)} جلسه`;
}

/** Format a percentage for the match badge. */
export function formatPercent(value: number): string {
  return `${toPersianDigits(Math.round(value))}٪`;
}

/** Discount percentage, or `null` when there is no genuine discount. */
export function discountPercent(
  price: number | null | undefined,
  salePrice: number | null | undefined,
): number | null {
  if (!price || !salePrice || salePrice >= price) return null;
  const percent = Math.round((1 - salePrice / price) * 100);
  // Below 1% is a rounding artefact, not an offer worth advertising.
  return percent >= 1 ? percent : null;
}

/** Whether a course is recent enough to earn a "new" badge on a card. */
export function isRecentlyAdded(iso: string | null | undefined, withinDays = 21): boolean {
  if (!iso) return false;
  const then = new Date(iso).getTime();
  if (Number.isNaN(then)) return false;
  const ageDays = (Date.now() - then) / 86_400_000;
  return ageDays >= 0 && ageDays <= withinDays;
}

/**
 * «شروع در ۳ روز آینده» for a start date close enough to matter, falling back
 * to the institute's own Jalali date string once it's too far out to count
 * down usefully.
 */
export function formatStartsIn(daysUntil: number, startDateJalali: string | null): string {
  if (daysUntil <= 0) return 'شروع دوره: امروز';
  if (daysUntil === 1) return 'شروع دوره: فردا';
  if (daysUntil <= 30) return `شروع در ${toPersianDigits(daysUntil)} روز آینده`;
  return startDateJalali ? `شروع دوره: ${startDateJalali}` : `شروع در ${toPersianDigits(daysUntil)} روز آینده`;
}

const WEEKDAY_NAMES_FA: Record<number, string> = {
  1: 'دوشنبه',
  2: 'سه‌شنبه',
  3: 'چهارشنبه',
  4: 'پنجشنبه',
  5: 'جمعه',
  6: 'شنبه',
  7: 'یکشنبه',
};

/** Render ISO weekday numbers as Persian day names, skipping unknown values. */
export function formatWeekdays(weekdays: number[] | null | undefined): string | null {
  if (!weekdays || weekdays.length === 0) return null;
  const names = weekdays
    .map((day) => WEEKDAY_NAMES_FA[day])
    // A typed predicate rather than `.filter(Boolean)`: the latter does not
    // narrow `string | undefined` for the compiler.
    .filter((name): name is string => name !== undefined);
  return names.length > 0 ? names.join(' و ') : null;
}

/**
 * Relative time in Persian, for admin timestamps.
 *
 * `Intl.RelativeTimeFormat` with the `fa` locale handles pluralisation and digit
 * shaping correctly, which hand-built strings get wrong.
 */
export function formatRelativeTime(iso: string | null | undefined): string | null {
  if (!iso) return null;
  const then = new Date(iso).getTime();
  if (Number.isNaN(then)) return null;

  const deltaSeconds = (then - Date.now()) / 1000;
  const formatter = new Intl.RelativeTimeFormat('fa', { numeric: 'auto' });
  const thresholds: Array<[Intl.RelativeTimeFormatUnit, number]> = [
    ['second', 60],
    ['minute', 3600],
    ['hour', 86_400],
    ['day', 604_800],
    ['week', 2_629_800],
    ['month', 31_557_600],
  ];

  let divisor = 1;
  for (const [unit, limit] of thresholds) {
    if (Math.abs(deltaSeconds) < limit) {
      return formatter.format(Math.round(deltaSeconds / divisor), unit);
    }
    divisor = limit;
  }
  return formatter.format(Math.round(deltaSeconds / 31_557_600), 'year');
}

/** Join a list into a Persian sentence: «الف، ب و ج». */
export function joinFa(items: string[]): string {
  // Destructuring rather than indexing: under `noUncheckedIndexedAccess` an
  // index access is `string | undefined` even after a length check.
  const [first] = items;
  if (first === undefined) return '';
  if (items.length === 1) return first;

  const last = items[items.length - 1] ?? '';
  return `${items.slice(0, -1).join('، ')} و ${last}`;
}
