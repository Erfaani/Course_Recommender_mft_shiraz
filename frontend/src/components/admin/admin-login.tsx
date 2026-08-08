'use client';

import { Loader2, Lock } from 'lucide-react';
import { useState } from 'react';

import { Button } from '@/components/ui/button';
import { adminApi, AdminApiError, type AdminUser } from '@/lib/admin-api';

/**
 * Admin sign-in form.
 *
 * The API returns a single generic message for every credential failure, so this
 * form cannot be used to discover which email addresses are registered. It
 * surfaces that message verbatim rather than inventing a more specific one.
 */
export function AdminLogin({ onSuccess }: { onSuccess: (user: AdminUser) => void }) {
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [isSubmitting, setSubmitting] = useState(false);

  const submit = async (event: React.FormEvent) => {
    event.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      const user = await adminApi.login(email.trim(), password);
      if (user.role !== 'admin' && user.role !== 'editor') {
        // A valid account without staff privileges must not reach the panel.
        setError('این حساب دسترسی مدیریت ندارد.');
        await adminApi.logout();
        return;
      }
      onSuccess(user);
    } catch (cause) {
      setError(
        cause instanceof AdminApiError ? cause.message : 'ورود ناموفق بود.',
      );
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="grid min-h-dvh place-items-center bg-muted/30 px-4">
      <form onSubmit={submit} className="surface w-full max-w-sm p-8">
        <div className="mx-auto grid size-12 place-items-center rounded-xl bg-primary/10">
          <Lock className="size-5 text-primary" aria-hidden />
        </div>
        <h1 className="mt-5 text-center text-xl font-bold">ورود به پنل مدیریت</h1>
        <p className="mt-2 text-center text-sm text-muted-foreground">
          برای ادامه با حساب مدیریت خود وارد شوید.
        </p>

        <label className="mt-7 block">
          <span className="text-sm font-medium">ایمیل</span>
          <input
            type="email"
            required
            autoComplete="username"
            value={email}
            onChange={(event) => setEmail(event.target.value)}
            dir="ltr"
            className="mt-1.5 h-11 w-full rounded-lg border border-input bg-background px-3 text-start text-sm outline-none focus:border-primary"
          />
        </label>

        <label className="mt-4 block">
          <span className="text-sm font-medium">گذرواژه</span>
          <input
            type="password"
            required
            minLength={8}
            autoComplete="current-password"
            value={password}
            onChange={(event) => setPassword(event.target.value)}
            dir="ltr"
            className="mt-1.5 h-11 w-full rounded-lg border border-input bg-background px-3 text-start text-sm outline-none focus:border-primary"
          />
        </label>

        {error && (
          <p role="alert" className="mt-4 text-sm text-destructive">
            {error}
          </p>
        )}

        <Button type="submit" className="mt-6 w-full" disabled={isSubmitting}>
          {isSubmitting && <Loader2 className="size-4 animate-spin" aria-hidden />}
          ورود
        </Button>
      </form>
    </div>
  );
}
