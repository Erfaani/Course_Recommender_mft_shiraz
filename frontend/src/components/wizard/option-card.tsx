'use client';

import { motion } from 'framer-motion';
import { Check } from 'lucide-react';

import { Icon } from '@/components/ui/icon';
import { cn } from '@/lib/utils';
import type { QuestionOption } from '@/lib/api';

interface OptionCardProps {
  option: QuestionOption;
  index: number;
  isSelected: boolean;
  isMulti: boolean;
  onSelect: () => void;
}

/**
 * A selectable questionnaire option.
 *
 * Rendered as a real `<button>` with the appropriate ARIA role so screen readers
 * and keyboard users get correct radio/checkbox semantics — a `<div>` with a
 * click handler would announce nothing useful.
 */
export function OptionCard({
  option,
  index,
  isSelected,
  isMulti,
  onSelect,
}: OptionCardProps) {
  return (
    <motion.button
      type="button"
      role={isMulti ? 'checkbox' : 'radio'}
      aria-checked={isSelected}
      onClick={onSelect}
      // Staggered entrance, capped so a 12-option grid does not crawl in.
      initial={{ opacity: 0, y: 12 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.22, delay: Math.min(index * 0.035, 0.28) }}
      whileTap={{ scale: 0.985 }}
      className={cn(
        'group relative flex items-start gap-3 rounded-[var(--radius)] border p-4 text-start transition-all duration-200',
        'hover:border-primary/40 hover:bg-accent/40',
        isSelected
          ? 'border-primary bg-accent/60 shadow-sm shadow-primary/10'
          : 'border-border bg-card',
      )}
    >
      {option.icon && (
        <span
          className={cn(
            'grid size-10 shrink-0 place-items-center rounded-lg transition-colors',
            isSelected
              ? 'bg-primary text-primary-foreground'
              : 'bg-muted text-muted-foreground group-hover:bg-primary/10 group-hover:text-primary',
          )}
        >
          <Icon name={option.icon} className="size-5" />
        </span>
      )}

      <span className="min-w-0 flex-1">
        <span className="block font-semibold leading-snug">{option.label_fa}</span>
        {option.description_fa && (
          <span className="mt-1 block text-sm leading-relaxed text-muted-foreground">
            {option.description_fa}
          </span>
        )}
      </span>

      {/* Selection indicator: a tick for multi-select, a filled dot for single. */}
      <span
        aria-hidden
        className={cn(
          'grid size-5 shrink-0 place-items-center border transition-all',
          isMulti ? 'rounded-md' : 'rounded-full',
          isSelected
            ? 'border-primary bg-primary text-primary-foreground'
            : 'border-border bg-transparent',
        )}
      >
        {isSelected &&
          (isMulti ? (
            <Check className="size-3.5" strokeWidth={3} />
          ) : (
            <span className="size-2 rounded-full bg-primary-foreground" />
          ))}
      </span>
    </motion.button>
  );
}
