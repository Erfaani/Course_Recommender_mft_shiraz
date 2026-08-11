'use client';

import Link from 'next/link';
import { usePathname } from 'next/navigation';
import { useCallback, useEffect, useState } from 'react';

import { AdminLogin } from '@/components/admin/admin-login';
import { Button } from '@/components/ui/button';
import {
  adminApi,
  getAdminToken,
  setUnauthorizedHandler,
  type AdminUser,
} from '@/lib/admin-api';
import { cn } from '@/lib/utils';

interface NavItem {
  href: string;
  label: string;
  /** Bootstrap Icons class suffix, e.g. `bi-book`. */
  icon: string;
  /** Match the path exactly. Needed for `/admin`, which prefixes every child. */
  exact?: boolean;
}

const NAV_ITEMS: NavItem[] = [
  { href: '/admin', label: 'داشبورد', icon: 'bi-speedometer2', exact: true },
  { href: '/admin/courses', label: 'مدیریت دوره‌ها', icon: 'bi-book' },
  { href: '/admin/sync', label: 'همگام‌سازی', icon: 'bi-arrow-clockwise' },
  { href: '/admin/insights', label: 'تحلیل هوشمند', icon: 'bi-cpu' },
  { href: '/admin/feedback', label: 'بازخورد کاربران', icon: 'bi-chat-square-text' },
  { href: '/admin/logs', label: 'گزارش‌های سیستم', icon: 'bi-file-text' },
  { href: '/admin/settings', label: 'تنظیمات', icon: 'bi-gear' },
];

/**
 * Admin shell: authentication gate, sidebar and header.
 *
 * The gate is client-side because the API is the real authority — every admin
 * endpoint independently verifies the bearer token *and* re-checks the role
 * against the database. This component only decides what to render, so a user
 * bypassing it would still get 401s from every request.
 */
export function AdminShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const [user, setUser] = useState<AdminUser | null>(null);
  const [isChecking, setChecking] = useState(true);
  const [sidebarOpen, setSidebarOpen] = useState(false);

  const handleSignedOut = useCallback(() => setUser(null), []);

  // Any 401 from the admin client bounces back to the login form.
  useEffect(() => {
    setUnauthorizedHandler(handleSignedOut);
    return () => setUnauthorizedHandler(null);
  }, [handleSignedOut]);

  // Restore an existing session on mount so a reload does not force re-login.
  useEffect(() => {
    if (!getAdminToken()) {
      setChecking(false);
      return;
    }
    let cancelled = false;
    adminApi
      .me()
      .then((profile) => {
        if (!cancelled) setUser(profile);
      })
      .catch(() => undefined)
      .finally(() => {
        if (!cancelled) setChecking(false);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  // Close the mobile drawer on navigation, or it covers the page just opened.
  useEffect(() => setSidebarOpen(false), [pathname]);

  if (isChecking) {
    return (
      <div className="min-vh-100 d-grid" style={{ placeItems: 'center' }}>
        <div className="spinner-border text-primary" role="status">
          <span className="visually-hidden">در حال بررسی نشست</span>
        </div>
      </div>
    );
  }

  if (!user) {
    return <AdminLogin onSuccess={setUser} />;
  }

  // Editors may curate; only admins see settings. Enforced server-side too.
  const visibleNav = NAV_ITEMS.filter(
    (item) => item.href !== '/admin/settings' || user.role === 'admin',
  );

  return (
    <div className="admin-shell min-vh-100 bg-light">
      {/* Mobile drawer backdrop. */}
      {sidebarOpen && (
        <div
          className="offcanvas-backdrop show d-lg-none"
          onClick={() => setSidebarOpen(false)}
          aria-hidden
        />
      )}

      <aside
        className={cn('offcanvas-end offcanvas-lg bg-white', sidebarOpen && 'show')}
        style={{ width: '16rem' }}
        tabIndex={-1}
      >
        <div className="offcanvas-header border-bottom">
          <span className="fw-bold">پنل مدیریت</span>
          <button
            type="button"
            onClick={() => setSidebarOpen(false)}
            className="btn-close d-lg-none"
            aria-label="بستن منو"
          />
        </div>

        <div className="offcanvas-body d-flex flex-column p-0">
          <nav className="flex-grow-1 p-2" aria-label="منوی مدیریت">
            <ul className="list-unstyled d-flex flex-column gap-1 mb-0">
              {visibleNav.map((item) => {
                const isActive = item.exact
                  ? pathname === item.href
                  : pathname.startsWith(item.href);
                return (
                  <li key={item.href}>
                    <Link
                      href={item.href}
                      aria-current={isActive ? 'page' : undefined}
                      className={cn(
                        'd-flex align-items-center gap-2 rounded-3 px-3 py-2 text-decoration-none small fw-medium',
                        isActive ? 'bg-primary text-white' : 'text-muted',
                      )}
                    >
                      <i className={`bi ${item.icon} flex-shrink-0`} aria-hidden />
                      {item.label}
                    </Link>
                  </li>
                );
              })}
            </ul>
          </nav>

          <div className="border-top p-3">
            <div className="px-1 small text-muted">
              <p className="text-truncate fw-medium text-body mb-0">{user.email}</p>
              <p className="mt-1 mb-0">{user.role === 'admin' ? 'مدیر سیستم' : 'ویراستار'}</p>
            </div>
            <Button
              variant="ghost"
              size="sm"
              className="mt-2 w-100 justify-content-start"
              onClick={async () => {
                await adminApi.logout();
                setUser(null);
              }}
            >
              <i className="bi bi-box-arrow-right" aria-hidden />
              خروج
            </Button>
          </div>
        </div>
      </aside>

      <div className="admin-content">
        <header className="sticky-top d-flex align-items-center justify-content-between border-bottom bg-white px-3" style={{ height: '4rem', zIndex: 1030 }}>
          <button
            type="button"
            onClick={() => setSidebarOpen(true)}
            className="btn btn-light border-0 d-lg-none"
            aria-label="باز کردن منو"
          >
            <i className="bi bi-list fs-5" aria-hidden />
          </button>
          <div className="d-flex align-items-center gap-2 ms-auto">
            <Link href="/" className="btn btn-light border-0 btn-sm">
              مشاهده سایت
            </Link>
          </div>
        </header>

        <main id="main" className="p-3 p-sm-4 p-lg-5">
          {children}
        </main>
      </div>
    </div>
  );
}
