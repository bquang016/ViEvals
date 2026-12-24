import { Check } from "lucide-react";
import { useId, useState, type ChangeEvent, type InputHTMLAttributes, type ReactNode } from "react";
import { cn } from "./cn";

export interface CheckboxProps extends Omit<InputHTMLAttributes<HTMLInputElement>, "type"> {
  label: ReactNode;
  description?: string;
}

/**
 * Custom-styled accessible Checkbox aligned with ViEvals UI Kit (ui-craft-system).
 * Replaces native browser checkboxes with a neutral-charcoal checked indicator,
 * hairline borders, and soft focus ring while preserving native <input type="checkbox">
 * semantics, keyboard toggling, and form/test compatibility.
 */
export function Checkbox({
  label,
  description,
  className,
  id,
  checked,
  defaultChecked,
  onChange,
  disabled,
  ...props
}: CheckboxProps) {
  const autoId = useId();
  const inputId = id ?? autoId;
  const isControlled = checked !== undefined;
  const [internalChecked, setInternalChecked] = useState(Boolean(defaultChecked));
  const isChecked = isControlled ? Boolean(checked) : internalChecked;

  const handleChange = (e: ChangeEvent<HTMLInputElement>) => {
    if (!isControlled) {
      setInternalChecked(e.target.checked);
    }
    onChange?.(e);
  };

  return (
    <label
      htmlFor={inputId}
      className={cn(
        "group inline-flex select-none items-start gap-2 text-xs",
        disabled ? "cursor-not-allowed opacity-50" : "cursor-pointer",
        className,
      )}
    >
      <span className="relative mt-0.5 inline-flex h-4 w-4 shrink-0 items-center justify-center">
        <input
          id={inputId}
          type="checkbox"
          checked={isControlled ? isChecked : undefined}
          defaultChecked={!isControlled ? defaultChecked : undefined}
          onChange={handleChange}
          disabled={disabled}
          className="peer sr-only"
          {...props}
        />
        <span
          aria-hidden="true"
          className={cn(
            "flex h-4 w-4 items-center justify-center rounded-[5px] border transition-all duration-150 peer-focus-visible:border-[var(--ve-focus-ring)] peer-focus-visible:shadow-[0_0_0_3px_var(--ve-brand-ring)] peer-focus-visible:outline-2 peer-focus-visible:outline-transparent",
            isChecked
              ? "border-[var(--ve-text-primary)] bg-[var(--ve-text-primary)] text-[var(--ve-text-inverse)]"
              : "border-[var(--ve-border-strong)] bg-[var(--ve-bg-elevated)] text-transparent shadow-[var(--ve-shadow-xs)] group-hover:border-[var(--ve-text-secondary)]",
          )}
        >
          <Check strokeWidth={2.5} className="h-3 w-3" aria-hidden="true" />
        </span>
      </span>
      <span className="min-w-0 leading-4">
        <span className="font-medium text-[var(--ve-text-primary)]">{label}</span>
        {description && (
          <span className="mt-0.5 block text-[11px] text-[var(--ve-text-muted)]">
            {description}
          </span>
        )}
      </span>
    </label>
  );
}
