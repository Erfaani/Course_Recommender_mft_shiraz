import { Badge } from '@/components/ui/badge';

const SYNC_STATUS_FA: Record<string, { label: string; variant: 'default' | 'success' | 'warning' | 'destructive' }> = {
  running: { label: 'در حال اجرا', variant: 'default' },
  success: { label: 'موفق', variant: 'success' },
  partial: { label: 'با خطای جزئی', variant: 'warning' },
  failed: { label: 'ناموفق', variant: 'destructive' },
};

/** Persian status badge for a synchronisation run. */
export function SyncStatusBadge({ status }: { status: string }) {
  const spec = SYNC_STATUS_FA[status] ?? { label: status, variant: 'default' as const };
  return <Badge variant={spec.variant}>{spec.label}</Badge>;
}

const ACTION_FA: Record<string, string> = {
  created: 'ایجاد شد',
  updated: 'به‌روزرسانی شد',
  deleted: 'حذف شد',
  restored: 'بازگردانی شد',
  failed: 'خطا',
};

/** Persian label for a per-course sync action. */
export function SyncActionBadge({ action }: { action: string }) {
  const variant =
    action === 'failed' ? 'destructive' : action === 'deleted' ? 'warning' : 'secondary';
  return <Badge variant={variant}>{ACTION_FA[action] ?? action}</Badge>;
}
