import { clsx, type ClassValue } from 'clsx';
import { twMerge } from 'tailwind-merge';

/**
 * Merge Tailwind class names, resolving conflicts in favour of the last value.
 *
 * `clsx` handles conditionals; `twMerge` then collapses genuine conflicts, so a
 * caller can always override a component's default (`className="p-8"` beats a
 * built-in `p-4`) without resorting to `!important`.
 */
export function cn(...inputs: ClassValue[]): string {
  return twMerge(clsx(inputs));
}
