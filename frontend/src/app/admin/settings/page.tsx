'use client';

import { AlertTriangle, Loader2, RotateCcw, Save } from 'lucide-react';
import { useEffect, useState } from 'react';
import useSWR from 'swr';

import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { adminApi, AdminApiError, type Setting } from '@/lib/admin-api';
import { toPersianDigits } from '@/lib/format';

/** Ranking weights, validated as a group because they must sum to 1.0. */
const WEIGHT_KEYS = [
  'weight_semantic',
  'weight_content',
  'weight_rule',
  'weight_popularity',
] as const;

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
  const { data, isLoading, mutate } = useSWR<Setting[]>('admin-settings', () =>
    adminApi.settings(),
  );

  const [draft, setDraft] = useState<Record<string, unknown>>({});
  const [notice, setNotice] = useState<{ tone: 'ok' | 'error'; text: string } | null>(null);
  const [isSaving, setSaving] = useState(false);

  // Seed the draft from the server's effective values once loaded.
  useEffect(() => {
    if (!data) return;
    setDraft(Object.fromEntries(data.map((setting) => [setting.key, setting.value])));
  }, [data]);

  const weightSum = WEIGHT_KEYS.reduce(
    (total, key) => total + Number(draft[key] ?? 0),
    0,
  );
  const weightsValid = Math.abs(weightSum - 1) < 1e-6;

  const changed = data
    ? data.filter((setting) => draft[setting.key] !== setting.value)
    : [];

  const save = async () => {
    if (!weightsValid) return;
    setSaving(true);
    setNotice(null);
    try {
      await adminApi.updateSettings(
        changed.map((setting) => ({ key: setting.key, value: draft[setting.key] })),
      );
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
      <div className="space-y-3" aria-busy="true">
        {Array.from({ length: 8 }).map((_, index) => (
          <div key={index} className="skeleton h-16" />
        ))}
      </div>
    );
  }

  const weightSettings = data.filter((s) => WEIGHT_KEYS.includes(s.key as never));
  const otherSettings = data.filter((s) => !WEIGHT_KEYS.includes(s.key as never));

  return (
    <div className="space-y-8">
      <header>
        <h1 className="text-2xl font-bold">تنظیمات</h1>
        <p className="mt-1 text-sm text-muted-foreground">
          تنظیمات قابل تغییر در زمان اجرا. کلیدهای امنیتی از طریق متغیرهای محیطی
          مدیریت می‌شوند و در اینجا قابل مشاهده نیستند.
        </p>
      </header>

      <section className="surface p-5">
        <h2 className="font-bold">عمومی</h2>
        <div className="mt-4 space-y-4">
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

      <section className="surface p-5">
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <h2 className="font-bold">وزن‌های موتور پیشنهاد</h2>
          <span
            className={
              weightsValid
                ? 'text-sm text-success'
                : 'text-sm font-semibold text-destructive'
            }
          >
            مجموع: {toPersianDigits(weightSum.toFixed(2))}
          </span>
        </div>
        <p className="mt-2 text-sm leading-relaxed text-muted-foreground">
          مجموع این چهار وزن باید دقیقاً ۱ باشد. تغییر آن‌ها بر رتبه‌بندی همه
          پیشنهادهای بعدی اثر می‌گذارد.
        </p>

        <div className="mt-4 space-y-4">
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
          <p className="mt-4 flex items-center gap-2 text-sm text-destructive">
            <AlertTriangle className="size-4" aria-hidden />
            تا زمانی که مجموع وزن‌ها ۱ نشود، ذخیره ممکن نیست.
          </p>
        )}
      </section>

      {notice && (
        <p
          role="status"
          className={notice.tone === 'ok' ? 'text-sm text-success' : 'text-sm text-destructive'}
        >
          {notice.text}
        </p>
      )}

      <div className="sticky bottom-4 flex flex-wrap items-center gap-3 rounded-[var(--radius)] border border-border bg-background/90 p-4 backdrop-blur">
        <Button onClick={save} disabled={isSaving || changed.length === 0 || !weightsValid}>
          {isSaving ? (
            <Loader2 className="size-4 animate-spin" aria-hidden />
          ) : (
            <Save className="size-4" aria-hidden />
          )}
          ذخیره {changed.length > 0 && `(${toPersianDigits(changed.length)} تغییر)`}
        </Button>
        <Button
          variant="ghost"
          onClick={() =>
            setDraft(Object.fromEntries(data.map((s) => [s.key, s.value])))
          }
          disabled={changed.length === 0}
        >
          <RotateCcw className="size-4" aria-hidden />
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
    <div className="flex flex-wrap items-center justify-between gap-4 border-b border-border pb-4 last:border-0 last:pb-0">
      <div className="min-w-0 flex-1">
        <div className="flex items-center gap-2">
          <span className="text-sm font-medium">{label}</span>
          {setting.is_overridden && <Badge variant="secondary">تغییر یافته</Badge>}
        </div>
        {setting.description && (
          <p className="mt-0.5 text-xs text-muted-foreground">{setting.description}</p>
        )}
        <p className="mt-0.5 font-mono text-xs text-muted-foreground" dir="ltr">
          {setting.key} · default: {String(setting.default_value)}
        </p>
      </div>

      <div className="w-full sm:w-48">
        {setting.value_type === 'boolean' ? (
          <label className="flex items-center gap-2 text-sm">
            <input
              type="checkbox"
              checked={Boolean(value)}
              onChange={(event) => onChange(event.target.checked)}
              className="size-4 rounded border-input"
            />
            {value ? 'فعال' : 'غیرفعال'}
          </label>
        ) : setting.value_type === 'string' ? (
          <input
            type="text"
            value={String(value ?? '')}
            onChange={(event) => onChange(event.target.value)}
            dir="ltr"
            className="h-10 w-full rounded-lg border border-input bg-background px-3 text-start font-mono text-sm"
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
            className="h-10 w-full rounded-lg border border-input bg-background px-3 text-start text-sm"
          />
        )}
      </div>
    </div>
  );
}
