'use client';

import Link from 'next/link';
import { useEffect, useState, type ReactNode } from 'react';

import { cn } from '@/lib/utils';

interface SiteHeaderProps {
  /** Show the small square logo mark next to the brand text (landing page only). */
  logo?: boolean;
  brand: string;
  action?: ReactNode;
}

/**
 * Sticky site header, shared across every public page.
 *
 * Previously each page hand-rolled the same bordered flex bar. Consolidated
 * here so the one behavioural upgrade — a soft shadow once the page scrolls,
 * instead of a hairline border that's always on — only needs to be written
 * once.
 */
export function SiteHeader({ logo = false, brand, action }: SiteHeaderProps) {
  const [scrolled, setScrolled] = useState(false);

  useEffect(() => {
    const onScroll = () => setScrolled(window.scrollY > 4);
    onScroll();
    window.addEventListener('scroll', onScroll, { passive: true });
    return () => window.removeEventListener('scroll', onScroll);
  }, []);

  return (
    <header className={cn('site-header sticky-top bg-white', scrolled && 'site-header-scrolled')}>
      <nav className="container d-flex align-items-center justify-content-between" style={{ height: '4rem' }}>
        <Link
          href="/"
          className="site-header-brand d-flex align-items-center gap-2 fw-bold text-decoration-none text-dark min-w-0"
        >
          {logo && (
            <span
              className="d-grid flex-shrink-0 rounded-2 bg-primary text-white"
              style={{ width: '2rem', height: '2rem', placeItems: 'center' }}
            >
              <i className="bi bi-mortarboard" aria-hidden />
            </span>
          )}
          <span className="text-truncate">{brand}</span>
        </Link>
        {action}
      </nav>
    </header>
  );
}
