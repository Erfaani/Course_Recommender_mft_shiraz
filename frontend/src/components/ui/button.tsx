import { forwardRef } from 'react';

import { cn } from '@/lib/utils';

type Variant = 'primary' | 'secondary' | 'outline' | 'ghost' | 'danger' | 'link';
type Size = 'sm' | 'default' | 'lg' | 'icon';

const VARIANT_CLASS: Record<Variant, string> = {
  primary: 'btn-primary',
  secondary: 'btn-secondary',
  outline: 'btn-outline-primary',
  ghost: 'btn-light border-0',
  danger: 'btn-danger',
  link: 'btn-link',
};

const SIZE_CLASS: Record<Size, string> = {
  sm: 'btn-sm',
  default: '',
  lg: 'btn-lg',
  icon: 'btn-sm p-2 lh-1',
};

export interface ButtonProps extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: Variant;
  size?: Size;
}

/**
 * Thin wrapper over Bootstrap's `.btn` classes.
 *
 * No `asChild`/polymorphic-component pattern (the old shadcn-style button
 * had one, via Radix `Slot`): a button styled as a link just renders
 * `<Link className="btn btn-primary">` directly at the call site — one
 * fewer abstraction, which is the point of moving off a component-kit UI
 * library in the first place.
 */
export const Button = forwardRef<HTMLButtonElement, ButtonProps>(
  ({ className, variant = 'primary', size = 'default', type = 'button', ...props }, ref) => {
    return (
      <button
        ref={ref}
        type={type}
        className={cn('btn', VARIANT_CLASS[variant], SIZE_CLASS[size], className)}
        {...props}
      />
    );
  },
);
Button.displayName = 'Button';
