import { Check, Search } from "lucide-react";
import { useMemo, useState, type SelectHTMLAttributes } from "react";
import { cn } from "./cn";

export interface SelectProps extends SelectHTMLAttributes<HTMLSelectElement> {
  hasError?: boolean;
  controlSize?: "sm" | "md";
}

export function Select({
  className,
  hasError = false,
  controlSize = "md",
  ...props
}: SelectProps) {
  return (
    <select
      aria-invalid={hasError || undefined}
      className={cn(
        "rounded-md border bg-[var(--ve-bg-elevated)] px-2 text-[var(--ve-text-primary)] disabled:cursor-not-allowed disabled:opacity-50",
        controlSize === "sm" ? "h-8 text-xs" : "h-9 text-xs",
        hasError ? "border-rose-500" : "border-[var(--ve-border-default)]",
        className,
      )}
      {...props}
    />
  );
}

export interface ComboboxOption {
  value: string;
  label: string;
  sublabel?: string;
  disabled?: boolean;
}

export interface SearchableComboboxProps {
  options: ComboboxOption[];
  value: string | null;
  onSelect: (value: string) => void;
  placeholder?: string;
  emptyMessage?: string;
  disabled?: boolean;
  selectActionLabel?: string;
  selectedLabel?: string;
  ariaLabel?: string;
}

/**
 * Searchable combobox that ONLY allows selecting from explicitly provided options
 * (never permits arbitrary free-text ID entry — P2.12, U02).
 */
export function SearchableCombobox({
  options,
  value,
  onSelect,
  placeholder = "Search...",
  emptyMessage = "No matching options.",
  disabled = false,
  selectActionLabel = "Select",
  selectedLabel = "Selected",
  ariaLabel = "Search options",
}: SearchableComboboxProps) {
  const [query, setQuery] = useState("");

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return options;
    return options.filter(
      (opt) =>
        opt.label.toLowerCase().includes(q) ||
        opt.value.toLowerCase().includes(q) ||
        (opt.sublabel?.toLowerCase().includes(q) ?? false),
    );
  }, [options, query]);

  return (
    <div className="space-y-2">
      <div className="relative">
        <Search
          className="pointer-events-none absolute top-1/2 left-2.5 h-3.5 w-3.5 -translate-y-1/2 text-[var(--ve-text-muted)]"
          aria-hidden="true"
        />
        <input
          type="search"
          role="combobox"
          aria-expanded={filtered.length > 0}
          aria-label={ariaLabel}
          placeholder={placeholder}
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          disabled={disabled}
          className="h-8 w-full rounded-md border border-[var(--ve-border-default)] bg-[var(--ve-bg-elevated)] pr-3 pl-8 text-xs text-[var(--ve-text-primary)] placeholder:text-[var(--ve-text-muted)] disabled:opacity-50"
        />
      </div>

      {filtered.length === 0 ? (
        <p className="rounded-md border border-dashed border-[var(--ve-border-default)] p-3 text-xs text-[var(--ve-text-muted)]">
          {emptyMessage}
        </p>
      ) : (
        <ul
          role="listbox"
          aria-label={ariaLabel}
          className="max-h-48 divide-y divide-[var(--ve-border-subtle)] overflow-y-auto rounded-md border border-[var(--ve-border-default)] bg-[var(--ve-bg-elevated)]"
        >
          {filtered.map((opt) => {
            const isSelected = value === opt.value;
            return (
              <li
                key={opt.value}
                role="option"
                aria-selected={isSelected}
                className="flex items-center justify-between gap-2 px-2.5 py-2 text-xs"
              >
                <div className="min-w-0">
                  <div className="truncate font-medium text-[var(--ve-text-primary)]">
                    {opt.label}
                  </div>
                  {opt.sublabel && (
                    <div className="truncate font-mono text-[10px] text-[var(--ve-text-muted)]">
                      {opt.sublabel}
                    </div>
                  )}
                </div>
                <button
                  type="button"
                  disabled={disabled || opt.disabled}
                  onClick={() => onSelect(opt.value)}
                  className={cn(
                    "inline-flex h-7 shrink-0 items-center gap-1 rounded border px-2 text-xs font-medium transition-colors disabled:pointer-events-none disabled:opacity-50",
                    isSelected
                      ? "border-[var(--ve-brand-primary)] bg-[var(--ve-brand-primary)] text-white"
                      : "border-[var(--ve-border-default)] bg-[var(--ve-bg-elevated)] text-[var(--ve-text-primary)] hover:bg-[var(--ve-bg-subtle)]",
                  )}
                >
                  {isSelected && <Check className="h-3 w-3" aria-hidden="true" />}
                  <span>{isSelected ? selectedLabel : selectActionLabel}</span>
                </button>
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}
