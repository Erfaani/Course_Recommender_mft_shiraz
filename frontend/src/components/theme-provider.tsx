'use client';

import { ThemeProvider as NextThemesProvider } from 'next-themes';
import type { ComponentProps } from 'react';

/**
 * Client boundary around next-themes.
 *
 * next-themes reads `localStorage` and the OS preference, so it cannot run on the
 * server. Isolating it here keeps the root layout a server component.
 */
export function ThemeProvider({
  children,
  ...props
}: ComponentProps<typeof NextThemesProvider>) {
  return <NextThemesProvider {...props}>{children}</NextThemesProvider>;
}
