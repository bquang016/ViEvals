import { useId, type InputHTMLAttributes } from "react";
import { cn } from "./cn";

export interface CheckboxProps extends Omit<InputHTMLAttributes<HTMLInputElement>, "type"> {
  label: string;
  description?: string;
}

export function Checkbox({ label, description, className, id, ...props }: CheckboxProps) {
  const autoId = useId();
  const inputId = id ?? autoId;
  return (
    <div className={cn("flex items-start gap-2", className)}>
      <input
        id={inputId}
        type="checkbox"
        className="mt-0.5 h-4 w-4 rounded border border-[var(--ve-border-strong)] accent-[var(--ve-brand-primary)] disabled:cursor-not-allowed disabled:opacity-50"
        {...props}
      />
      <label htmlFor={inputId} className="cursor-pointer text-xs">
        <span className="font-medium text-[var(--ve-text-primary)]">{label}</span>
        {description && (
          <span className="block text-[11px] text-[var(--ve-text-muted)]">{description}</span>
        )}
      </label>
    </div>
  );
}
