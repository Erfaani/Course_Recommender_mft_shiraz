import { cn } from '@/lib/utils';

type Variant = 'primary' | 'secondary' | 'success' | 'warning' | 'danger' | 'light';

const VARIANT_CLASS: Record<Variant, string> = {
  primary: 'text-bg-primary',
  secondary: 'text-bg-secondary',
  success: 'text-bg-success',
  warning: 'text-bg-warning',
  danger: 'text-bg-danger',
  light: 'text-bg-light text-body border',
};

export interface BadgeProps extends React.HTMLAttributes<HTMLSpanElement> {
  variant?: Variant;
}

export function Badge({ className, variant = 'primary', ...props }: BadgeProps) {
  return <span className={cn('badge rounded-pill', VARIANT_CLASS[variant], className)} {...props} />;
}
