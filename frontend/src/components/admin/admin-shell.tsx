'use client';

import {
  BookOpen,
  BrainCircuit,
  LayoutDashboard,
  LogOut,
  Menu,
  MessageSquare,
  RefreshCw,
  ScrollText,
  Settings,
  X,
} from 'lucide-react';
import Link from 'next/link';
import { usePathname } from 'next/navigation';
import { useCallback, useEffect, useState } from 'react';

import { AdminLogin } from '@/components/admin/admin-login';
import { Button } from '@/components/ui/button';
import { ThemeToggle } from '@/components/ui/theme-toggle';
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
  icon: React.ComponentType<{ className?: string }>;
  /** Match the path exactly. Needed for `/admin`, which prefixes every child. */
  exact?: boolean;
}

const NAV_ITEMS: NavItem[] = [
  { href: '/admin', label: 'داشبورد', icon: LayoutDashboard, exact: true },
  { href: '/admin/courses', label: 'مدیریت دوره‌ها', icon: BookOpen },
  { href: '/admin/sync', label: 'همگام‌سازی', icon: RefreshCw },
  { href: '/admin/insights', label: 'تحلیل هوشمند', icon: BrainCircuit },
  { href: '/admin/feedback', label: 'بازخورد کاربران', icon: MessageSquare },
  { href: '/admin/logs', label: 'گزارش‌های سیستم', icon: ScrollText },
  { href: '/admin/settings', label: 'تنظیمات', icon: Settings },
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
      <div className="grid min-h-dvh place-items-center">
        <div className="skeleton size-12 rounded-full" />
        <span className="sr-only">در حال بررسی نشست</span>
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
    <div className="min-h-dvh bg-muted/30">
      {/* Mobile drawer backdrop. */}
      {sidebarOpen && (
        <div
          className="fixed inset-0 z-40 bg-black/40 lg:hidden"
          onClick={() => setSidebarOpen(false)}
          aria-hidden
        />
      )}

      <aside
        className={cn(
          'fixed inset-y-0 z-50 w-64 border-e border-border bg-background transition-transform duration-200',
          // In RTL the sidebar sits on the right, so it slides out to the right.
          'end-0 lg:translate-x-0',
          sidebarOpen ? 'translate-x-0' : 'translate-x-full lg:translate-x-0',
        )}
      >
        <div className="flex h-16 items-center justify-between border-b border-border px-5">
          <span className="font-bold">پنل مدیریت</span>
          <button
            type="button"
            onClick={() => setSidebarOpen(false)}
            className="lg:hidden"
            aria-label="بستن منو"
          >
            <X className="size-5" />
          </button>
        </div>

        <nav className="space-y-1 p-3" aria-label="منوی مدیریت">
          {visibleNav.map((item) => {
            const isActive = item.exact
              ? pathname === item.href
              : pathname.startsWith(item.href);
            return (
              <Link
                key={item.href}
                href={item.href}
                aria-current={isActive ? 'page' : undefined}
                className={cn(
                  'flex items-center gap-3 rounded-lg px-3 py-2.5 text-sm font-medium transition-colors',
                  isActive
                    ? 'bg-primary text-primary-foreground'
                    : 'text-muted-foreground hover:bg-muted hover:text-foreground',
                )}
              >
                <item.icon className="size-4 shrink-0" aria-hidden />
                {item.label}
              </Link>
            );
          })}
        </nav>

        <div className="absolute inset-x-0 bottom-0 border-t border-border p-3">
          <div className="px-3 py-2 text-xs text-muted-foreground">
            <p className="truncate font-medium text-foreground">{user.email}</p>
            <p className="mt-0.5">
              {user.role === 'admin' ? 'مدیر سیستم' : 'ویراستار'}
            </p>
          </div>
          <Button
            variant="ghost"
            size="sm"
            className="mt-1 w-full justify-start"
            onClick={async () => {
              await adminApi.logout();
              setUser(null);
            }}
          >
            <LogOut className="size-4" aria-hidden />
            خروج
          </Button>
        </div>
      </aside>

      <div className="lg:me-64">
        <header className="sticky top-0 z-30 flex h-16 items-center justify-between border-b border-border bg-background/80 px-4 backdrop-blur">
          <button
            type="button"
            onClick={() => setSidebarOpen(true)}
            className="lg:hidden"
            aria-label="باز کردن منو"
          >
            <Menu className="size-5" />
          </button>
          <div className="flex items-center gap-2">
            <Button asChild variant="ghost" size="sm">
              <Link href="/">مشاهده سایت</Link>
            </Button>
            <ThemeToggle />
          </div>
        </header>

        <main id="main" className="p-4 sm:p-6 lg:p-8">
          {children}
        </main>
      </div>
    </div>
  );
}
