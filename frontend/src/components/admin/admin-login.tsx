'use client';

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
    <div className="min-vh-100 d-flex align-items-center justify-content-center bg-light px-3">
      <form onSubmit={submit} className="card w-100 p-4 p-sm-5" style={{ maxWidth: '24rem' }}>
        <div
          className="mx-auto d-grid rounded-3 bg-primary bg-opacity-10"
          style={{ width: '3rem', height: '3rem', placeItems: 'center' }}
        >
          <i className="bi bi-lock text-primary fs-5" aria-hidden />
        </div>
        <h1 className="mt-4 text-center h5 fw-bold">ورود به پنل مدیریت</h1>
        <p className="mt-2 text-center small text-muted">
          برای ادامه با حساب مدیریت خود وارد شوید.
        </p>

        <label className="mt-4 d-block">
          <span className="small fw-medium">ایمیل</span>
          <input
            type="email"
            required
            autoComplete="username"
            value={email}
            onChange={(event) => setEmail(event.target.value)}
            dir="ltr"
            className="form-control mt-1 text-start"
          />
        </label>

        <label className="mt-3 d-block">
          <span className="small fw-medium">گذرواژه</span>
          <input
            type="password"
            required
            minLength={8}
            autoComplete="current-password"
            value={password}
            onChange={(event) => setPassword(event.target.value)}
            dir="ltr"
            className="form-control mt-1 text-start"
          />
        </label>

        {error && (
          <p role="alert" className="mt-3 small text-danger">
            {error}
          </p>
        )}

        <Button type="submit" className="mt-4 w-100" disabled={isSubmitting}>
          {isSubmitting && <span className="spinner-border spinner-border-sm me-2" aria-hidden />}
          ورود
        </Button>
      </form>
    </div>
  );
}
