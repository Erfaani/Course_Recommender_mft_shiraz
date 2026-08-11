import { clsx, type ClassValue } from 'clsx';

/**
 * Compose conditional class names.
 *
 * No `tailwind-merge` here: Bootstrap's own classes (`btn-primary`,
 * `card`, ...) rarely conflict the way Tailwind utility classes do, so
 * plain `clsx` is enough.
 */
export function cn(...inputs: ClassValue[]): string {
  return clsx(inputs);
}
