import { Icon } from '@/components/ui/icon';
import { cn } from '@/lib/utils';
import type { QuestionOption } from '@/lib/api';

interface OptionCardProps {
  option: QuestionOption;
  isSelected: boolean;
  isMulti: boolean;
  onSelect: () => void;
}

/**
 * A selectable questionnaire option.
 *
 * A real `<input type="radio"|"checkbox">` inside a `<label>` — not a `<div>`
 * with a click handler and an ARIA role bolted on — so keyboard navigation,
 * screen readers and browser autofill/form semantics all work for free.
 */
export function OptionCard({ option, isSelected, isMulti, onSelect }: OptionCardProps) {
  return (
    <label
      className={cn('option-card card p-3 h-100 mb-0', isSelected && 'is-selected')}
    >
      <div className="d-flex align-items-start gap-3">
        {option.icon && (
          <span
            className={cn(
              'option-icon d-grid flex-shrink-0 rounded-3',
              isSelected ? 'bg-primary text-white' : 'bg-light text-primary',
            )}
            style={{ width: '2.5rem', height: '2.5rem', placeItems: 'center' }}
          >
            <Icon name={option.icon} />
          </span>
        )}

        <span className="flex-grow-1 min-w-0">
          <span className="d-block fw-semibold">{option.label_fa}</span>
          {option.description_fa && (
            <span className="d-block small text-muted mt-1">{option.description_fa}</span>
          )}
        </span>

        <input
          type={isMulti ? 'checkbox' : 'radio'}
          className="form-check-input flex-shrink-0 mt-1"
          checked={isSelected}
          onChange={onSelect}
          aria-label={option.label_fa}
        />
      </div>
    </label>
  );
}
