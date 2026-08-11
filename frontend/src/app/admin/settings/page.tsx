'use client';

import { useEffect, useState } from 'react';
import useSWR from 'swr';

import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { adminApi, AdminApiError, type Setting } from '@/lib/admin-api';
import { toPersianDigits } from '@/lib/format';

/** Ranking weights, validated as a group because they must sum to 1.0. */
const WEIGHT_KEYS = ['weight_semantic', 'weight_content', 'weight_rule', 'weight_popularity'] as const;

const LABELS_FA: Record<string, string> = {
  sync_schedule_cron: 'زمان‌بندی همگام‌سازی',
  sync_enabled: 'همگام‌سازی خودکار',
  recommendation_top_n: 'تعداد دوره‌های پیشنهادی',
  min_confidence_threshold: 'حد آستانه اطمینان',
  weight_semantic: 'وزن شباهت معنایی',
  weight_content: 'وزن تطابق کلیدواژه',
  weight_rule: 'وزن قواعد',
  weight_popularity: 'وزن محبوبیت',
};

/**
 * Runtime settings.
 *
 * Only values the institute's staff legitimately need to change without a deploy
 * are editable, and the list is an allow-list on the server. Secrets are never
 * exposed here — they stay in the environment.
 *
 * The four ranking weights are submitted together and their sum is shown live,
 * because the API rejects any batch that does not total exactly 1.0. Validating
 * client-side as well turns a rejected save into immediate feedback.
 */
export default function AdminSettingsPage() {
  const { data, isLoading, mutate } = useSWR<Setting[]>('admin-settings', () => adminApi.settings());

  const [draft, setDraft] = useState<Record<string, unknown>>({});
  const [notice, setNotice] = useState<{ tone: 'ok' | 'error'; text: string } | null>(null);
  const [isSaving, setSaving] = useState(false);

  // Seed the draft from the server's effective values once loaded.
  useEffect(() => {
    if (!data) return;
    setDraft(Object.fromEntries(data.map((setting) => [setting.key, setting.value])));
  }, [data]);

  const weightSum = WEIGHT_KEYS.reduce((total, key) => total + Number(draft[key] ?? 0), 0);
  const weightsValid = Math.abs(weightSum - 1) < 1e-6;

  const changed = data ? data.filter((setting) => draft[setting.key] !== setting.value) : [];

  const save = async () => {
    if (!weightsValid) return;
    setSaving(true);
    setNotice(null);
    try {
      await adminApi.updateSettings(changed.map((setting) => ({ key: setting.key, value: draft[setting.key] })));
      setNotice({ tone: 'ok', text: 'تنظیمات ذخیره شد.' });
      await mutate();
    } catch (cause) {
      setNotice({
        tone: 'error',
        text: cause instanceof AdminApiError ? cause.message : 'ذخیره ناموفق بود.',
      });
    } finally {
      setSaving(false);
    }
  };

  if (isLoading || !data) {
    return (
      <div className="d-flex flex-column gap-3 placeholder-glow" aria-busy="true">
        {Array.from({ length: 8 }).map((_, index) => (
          <span key={index} className="placeholder col-12 d-block rounded-3" style={{ height: '4rem' }} />
        ))}
      </div>
    );
  }

  const weightSettings = data.filter((s) => WEIGHT_KEYS.includes(s.key as never));
  const otherSettings = data.filter((s) => !WEIGHT_KEYS.includes(s.key as never));

  return (
    <div className="d-flex flex-column gap-4">
      <header>
        <h1 className="fs-4 fw-bold mb-0">تنظیمات</h1>
        <p className="mt-1 small text-muted mb-0">
          تنظیمات قابل تغییر در زمان اجرا. کلیدهای امنیتی از طریق متغیرهای محیطی
          مدیریت می‌شوند و در اینجا قابل مشاهده نیستند.
        </p>
      </header>

      <section className="card p-4">
        <h2 className="h6 fw-bold">عمومی</h2>
        <div className="d-flex flex-column gap-3 mt-3">
          {otherSettings.map((setting) => (
            <SettingRow
              key={setting.key}
              setting={setting}
              value={draft[setting.key]}
              onChange={(value) => setDraft((d) => ({ ...d, [setting.key]: value }))}
            />
          ))}
        </div>
      </section>

      <section className="card p-4">
        <div className="d-flex flex-wrap align-items-baseline justify-content-between gap-2">
          <h2 className="h6 fw-bold mb-0">وزن‌های موتور پیشنهاد</h2>
          <span className={weightsValid ? 'small text-success' : 'small fw-semibold text-danger'}>
            مجموع: {toPersianDigits(weightSum.toFixed(2))}
          </span>
        </div>
        <p className="mt-2 small text-muted">
          مجموع این چهار وزن باید دقیقاً ۱ باشد. تغییر آن‌ها بر رتبه‌بندی همه
          پیشنهادهای بعدی اثر می‌گذارد.
        </p>

        <div className="d-flex flex-column gap-3 mt-3">
          {weightSettings.map((setting) => (
            <SettingRow
              key={setting.key}
              setting={setting}
              value={draft[setting.key]}
              onChange={(value) => setDraft((d) => ({ ...d, [setting.key]: value }))}
            />
          ))}
        </div>

        {!weightsValid && (
          <p className="d-flex align-items-center gap-2 mt-3 mb-0 small text-danger">
            <i className="bi bi-exclamation-triangle" aria-hidden />
            تا زمانی که مجموع وزن‌ها ۱ نشود، ذخیره ممکن نیست.
          </p>
        )}
      </section>

      {notice && (
        <p role="status" className={notice.tone === 'ok' ? 'small text-success mb-0' : 'small text-danger mb-0'}>
          {notice.text}
        </p>
      )}

      <div className="position-sticky bottom-0 d-flex flex-wrap align-items-center gap-3 border rounded-3 bg-white p-3" style={{ bottom: '1rem' }}>
        <Button onClick={save} disabled={isSaving || changed.length === 0 || !weightsValid}>
          {isSaving ? (
            <span className="spinner-border spinner-border-sm me-1" aria-hidden />
          ) : (
            <i className="bi bi-check-lg me-1" aria-hidden />
          )}
          ذخیره {changed.length > 0 && `(${toPersianDigits(changed.length)} تغییر)`}
        </Button>
        <Button
          variant="ghost"
          onClick={() => setDraft(Object.fromEntries(data.map((s) => [s.key, s.value])))}
          disabled={changed.length === 0}
        >
          <i className="bi bi-arrow-counterclockwise me-1" aria-hidden />
          بازگردانی
        </Button>
      </div>
    </div>
  );
}

function SettingRow({
  setting,
  value,
  onChange,
}: {
  setting: Setting;
  value: unknown;
  onChange: (value: unknown) => void;
}) {
  const label = LABELS_FA[setting.key] ?? setting.key;

  return (
    <div className="d-flex flex-wrap align-items-center justify-content-between gap-3 border-bottom pb-3">
      <div className="min-w-0 flex-grow-1">
        <div className="d-flex align-items-center gap-2">
          <span className="small fw-medium">{label}</span>
          {setting.is_overridden && <Badge variant="secondary">تغییر یافته</Badge>}
        </div>
        {setting.description && <p className="mt-1 mb-0 text-muted" style={{ fontSize: '0.75rem' }}>{setting.description}</p>}
        <p className="mt-1 mb-0 font-monospace text-muted" style={{ fontSize: '0.75rem' }} dir="ltr">
          {setting.key} · default: {String(setting.default_value)}
        </p>
      </div>

      <div className="w-100" style={{ maxWidth: '12rem' }}>
        {setting.value_type === 'boolean' ? (
          <div className="form-check">
            <input
              type="checkbox"
              id={`setting-${setting.key}`}
              checked={Boolean(value)}
              onChange={(event) => onChange(event.target.checked)}
              className="form-check-input"
            />
            <label htmlFor={`setting-${setting.key}`} className="form-check-label small">
              {value ? 'فعال' : 'غیرفعال'}
            </label>
          </div>
        ) : setting.value_type === 'string' ? (
          <input
            type="text"
            value={String(value ?? '')}
            onChange={(event) => onChange(event.target.value)}
            dir="ltr"
            className="form-control text-start font-monospace"
          />
        ) : (
          <input
            type="number"
            step={setting.value_type === 'integer' ? 1 : 0.05}
            min={0}
            value={String(value ?? '')}
            onChange={(event) =>
              onChange(
                setting.value_type === 'integer'
                  ? Number.parseInt(event.target.value, 10)
                  : Number.parseFloat(event.target.value),
              )
            }
            dir="ltr"
            className="form-control text-start"
          />
        )}
      </div>
    </div>
  );
}
