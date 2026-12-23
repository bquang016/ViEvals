import { Check, ChevronDown, Search } from "lucide-react";
import {
  useEffect,
  useId,
  useMemo,
  useRef,
  useState,
  type KeyboardEvent as ReactKeyboardEvent,
  type SelectHTMLAttributes,
} from "react";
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
    <div className={cn("relative inline-flex items-center", className?.includes("w-full") && "w-full")}>
      <select
        aria-invalid={hasError || undefined}
        className={cn(
          "cursor-pointer appearance-none rounded-lg border bg-[var(--ve-bg-elevated)] pr-7 pl-2.5 font-medium text-[var(--ve-text-primary)] shadow-[var(--ve-shadow-xs)] transition-colors duration-150 hover:border-[var(--ve-border-strong)] disabled:cursor-not-allowed disabled:opacity-50",
          controlSize === "sm" ? "h-8 text-xs" : "h-9 text-[13px]",
          hasError ? "border-rose-500" : "border-[var(--ve-border-default)]",
          className,
        )}
        {...props}
      />
      <ChevronDown
        strokeWidth={1.75}
        className="pointer-events-none absolute right-2 h-3.5 w-3.5 text-[var(--ve-text-muted)]"
        aria-hidden="true"
      />
    </div>
  );
}

export interface SelectMenuOption {
  value: string;
  label: string;
  disabled?: boolean;
}

export interface SelectMenuProps {
  options: SelectMenuOption[];
  value: string;
  onChange: (value: string) => void;
  ariaLabel: string;
  placeholder?: string;
  size?: "sm" | "md";
  align?: "left" | "right";
  disabled?: boolean;
  testId?: string;
  className?: string;
}

function findNextEnabledIndex(
  items: { disabled?: boolean }[],
  startIndex: number,
  direction: 1 | -1,
): number {
  if (items.length === 0) return -1;
  let idx = startIndex;
  for (let step = 0; step < items.length; step++) {
    idx = (idx + direction + items.length) % items.length;
    if (!items[idx]?.disabled) return idx;
  }
  return -1;
}

/**
 * Custom popover SelectMenu eliminating native OS <select> popups (ui-craft-system).
 * Supports full keyboard navigation (ArrowDown/Up, Home/End, Enter/Space, Escape)
 * with ARIA listbox linkage and focus restoration (R05).
 */
export function SelectMenu({
  options,
  value,
  onChange,
  ariaLabel,
  placeholder = "Select...",
  size = "sm",
  align = "left",
  disabled = false,
  testId,
  className,
}: SelectMenuProps) {
  const [open, setOpen] = useState(false);
  const [activeIndex, setActiveIndex] = useState(-1);
  const rootRef = useRef<HTMLDivElement | null>(null);
  const triggerRef = useRef<HTMLButtonElement | null>(null);
  const listboxId = useId();
  const selected = options.find((o) => o.value === value);

  const openMenu = (initialIndex?: number) => {
    const selectedIdx = options.findIndex((o) => o.value === value && !o.disabled);
    const fallbackIdx = options.findIndex((o) => !o.disabled);
    const targetIdx =
      initialIndex !== undefined && initialIndex >= 0 && !options[initialIndex]?.disabled
        ? initialIndex
        : selectedIdx >= 0
          ? selectedIdx
          : fallbackIdx;
    setActiveIndex(targetIdx);
    setOpen(true);
  };

  useEffect(() => {
    if (!open) return undefined;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setOpen(false);
        triggerRef.current?.focus();
      }
    };
    const onClickOutside = (e: MouseEvent) => {
      if (rootRef.current && !rootRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    };
    document.addEventListener("keydown", onKey);
    document.addEventListener("mousedown", onClickOutside);
    return () => {
      document.removeEventListener("keydown", onKey);
      document.removeEventListener("mousedown", onClickOutside);
    };
  }, [open]);

  const handleTriggerKeyDown = (e: ReactKeyboardEvent<HTMLButtonElement>) => {
    if (e.key === "ArrowDown") {
      e.preventDefault();
      if (!open) {
        openMenu();
      } else {
        setActiveIndex((prev) => findNextEnabledIndex(options, prev < 0 ? -1 : prev, 1));
      }
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      if (!open) {
        const lastEnabled = findNextEnabledIndex(options, 0, -1);
        openMenu(lastEnabled);
      } else {
        setActiveIndex((prev) => findNextEnabledIndex(options, prev < 0 ? 0 : prev, -1));
      }
    } else if (e.key === "Home" && open) {
      e.preventDefault();
      setActiveIndex(findNextEnabledIndex(options, options.length - 1, 1));
    } else if (e.key === "End" && open) {
      e.preventDefault();
      setActiveIndex(findNextEnabledIndex(options, 0, -1));
    } else if ((e.key === "Enter" || e.key === " ") && open) {
      e.preventDefault();
      const activeOpt = activeIndex >= 0 ? options[activeIndex] : undefined;
      if (activeOpt && !activeOpt.disabled) {
        onChange(activeOpt.value);
        setOpen(false);
        triggerRef.current?.focus();
      }
    } else if (e.key === "Escape" && open) {
      e.preventDefault();
      setOpen(false);
      triggerRef.current?.focus();
    }
  };

  return (
    <div ref={rootRef} className={cn("relative inline-block", className)}>
      <button
        ref={triggerRef}
        type="button"
        role="combobox"
        data-testid={testId}
        disabled={disabled}
        aria-label={ariaLabel}
        aria-expanded={open}
        aria-haspopup="listbox"
        aria-controls={open ? listboxId : undefined}
        aria-activedescendant={open && activeIndex >= 0 ? `${listboxId}-opt-${activeIndex}` : undefined}
        onClick={() => (open ? setOpen(false) : openMenu())}
        onKeyDown={handleTriggerKeyDown}
        className={cn(
          "inline-flex w-full cursor-pointer items-center justify-between gap-2 rounded-lg border border-[var(--ve-border-default)] bg-[var(--ve-bg-elevated)] px-2.5 font-medium text-[var(--ve-text-primary)] shadow-[var(--ve-shadow-xs)] transition-colors duration-150 hover:border-[var(--ve-border-strong)] hover:bg-[var(--ve-bg-subtle)] focus-visible:border-[var(--ve-focus-ring)] focus-visible:shadow-[0_0_0_3px_var(--ve-brand-ring)] focus-visible:outline-2 focus-visible:outline-transparent disabled:cursor-not-allowed disabled:opacity-50",
          size === "sm" ? "h-8 text-xs" : "h-9 text-[13px]",
        )}
      >
        <span className="truncate">{selected?.label ?? placeholder}</span>
        <ChevronDown
          strokeWidth={1.75}
          className="h-3.5 w-3.5 shrink-0 text-[var(--ve-text-muted)]"
          aria-hidden="true"
        />
      </button>
      {open && (
        <ul
          id={listboxId}
          role="listbox"
          aria-label={ariaLabel}
          className={cn(
            "absolute z-40 mt-1.5 max-h-60 min-w-[max(100%,8rem)] overflow-y-auto rounded-xl border border-[var(--ve-border-default)] bg-[var(--ve-bg-elevated)] p-1.5 shadow-[var(--ve-shadow-md)]",
            align === "right" ? "right-0" : "left-0",
          )}
        >
          {options.map((opt, idx) => {
            const isSelected = opt.value === value;
            const isActive = idx === activeIndex;
            return (
              <li
                key={opt.value}
                id={`${listboxId}-opt-${idx}`}
                role="option"
                aria-selected={isSelected}
              >
                <button
                  type="button"
                  tabIndex={-1}
                  disabled={opt.disabled}
                  onMouseEnter={() => !opt.disabled && setActiveIndex(idx)}
                  onClick={() => {
                    onChange(opt.value);
                    setOpen(false);
                    triggerRef.current?.focus();
                  }}
                  className={cn(
                    "flex w-full cursor-pointer items-center justify-between gap-2 rounded-lg px-2.5 py-1.5 text-left text-xs transition-colors duration-100 disabled:pointer-events-none disabled:opacity-50",
                    isSelected
                      ? "bg-[var(--ve-bg-muted)] font-semibold text-[var(--ve-text-primary)]"
                      : "font-medium text-[var(--ve-text-secondary)] hover:bg-[var(--ve-bg-subtle)] hover:text-[var(--ve-text-primary)]",
                    isActive && "ring-1 ring-inset ring-[var(--ve-border-strong)] bg-[var(--ve-bg-subtle)]",
                  )}
                >
                  <span className="truncate">{opt.label}</span>
                  {isSelected && (
                    <Check
                      strokeWidth={1.75}
                      className="h-3.5 w-3.5 shrink-0 text-[var(--ve-text-primary)]"
                      aria-hidden="true"
                    />
                  )}
                </button>
              </li>
            );
          })}
        </ul>
      )}
    </div>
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
  const [activeIndex, setActiveIndex] = useState(-1);
  const listboxId = useId();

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

  const effectiveActiveIndex =
    activeIndex >= 0 && activeIndex < filtered.length && !filtered[activeIndex]?.disabled
      ? activeIndex
      : -1;

  const handleInputKeyDown = (e: ReactKeyboardEvent<HTMLInputElement>) => {
    if (disabled || filtered.length === 0) return;
    if (e.key === "ArrowDown") {
      e.preventDefault();
      setActiveIndex(findNextEnabledIndex(filtered, effectiveActiveIndex, 1));
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      setActiveIndex(
        findNextEnabledIndex(filtered, effectiveActiveIndex < 0 ? 0 : effectiveActiveIndex, -1),
      );
    } else if (e.key === "Enter" && effectiveActiveIndex >= 0) {
      e.preventDefault();
      const target = filtered[effectiveActiveIndex];
      if (target && !target.disabled) {
        onSelect(target.value);
      }
    } else if (e.key === "Escape") {
      if (query) {
        e.preventDefault();
        setQuery("");
      }
      setActiveIndex(-1);
    }
  };

  return (
    <div className="space-y-2">
      <div className="relative">
        <Search
          strokeWidth={1.75}
          className="pointer-events-none absolute top-1/2 left-2.5 h-3.5 w-3.5 -translate-y-1/2 text-[var(--ve-text-muted)]"
          aria-hidden="true"
        />
        <input
          type="search"
          role="combobox"
          aria-autocomplete="list"
          aria-expanded={filtered.length > 0}
          aria-controls={filtered.length > 0 ? listboxId : undefined}
          aria-activedescendant={
            effectiveActiveIndex >= 0 ? `${listboxId}-opt-${effectiveActiveIndex}` : undefined
          }
          aria-label={ariaLabel}
          placeholder={placeholder}
          value={query}
          onChange={(e) => {
            setQuery(e.target.value);
            setActiveIndex(-1);
          }}
          onKeyDown={handleInputKeyDown}
          disabled={disabled}
          className="h-8 w-full rounded-lg border border-[var(--ve-border-default)] bg-[var(--ve-bg-elevated)] pr-3 pl-8 text-xs text-[var(--ve-text-primary)] shadow-[var(--ve-shadow-xs)] transition-colors duration-150 placeholder:text-[var(--ve-text-muted)] hover:border-[var(--ve-border-strong)] disabled:opacity-50"
        />
      </div>

      {filtered.length === 0 ? (
        <p className="rounded-lg border border-dashed border-[var(--ve-border-default)] p-3 text-xs text-[var(--ve-text-muted)]">
          {emptyMessage}
        </p>
      ) : (
        <ul
          id={listboxId}
          role="listbox"
          aria-label={ariaLabel}
          className="max-h-48 divide-y divide-[var(--ve-border-subtle)] overflow-y-auto rounded-lg border border-[var(--ve-border-default)] bg-[var(--ve-bg-elevated)]"
        >
          {filtered.map((opt, idx) => {
            const isSelected = value === opt.value;
            const isActive = idx === effectiveActiveIndex;
            return (
              <li
                key={opt.value}
                id={`${listboxId}-opt-${idx}`}
                role="option"
                aria-selected={isSelected}
                onMouseEnter={() => !opt.disabled && setActiveIndex(idx)}
                className={cn(
                  "flex items-center justify-between gap-2 px-3 py-2 text-xs transition-colors duration-100",
                  isSelected ? "bg-[var(--ve-bg-subtle)]" : "hover:bg-[var(--ve-bg-subtle)]/60",
                  isActive && "bg-[var(--ve-bg-subtle)] ring-1 ring-inset ring-[var(--ve-focus-ring)]",
                )}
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
                    "inline-flex h-7 shrink-0 cursor-pointer items-center gap-1 rounded-md border px-2 text-xs font-medium transition-colors duration-150 disabled:pointer-events-none disabled:opacity-50",
                    isSelected
                      ? "border-[var(--ve-border-strong)] bg-[var(--ve-bg-muted)] text-[var(--ve-text-primary)]"
                      : "border-[var(--ve-border-default)] bg-[var(--ve-bg-elevated)] text-[var(--ve-text-secondary)] hover:border-[var(--ve-border-strong)] hover:bg-[var(--ve-bg-subtle)] hover:text-[var(--ve-text-primary)]",
                  )}
                >
                  {isSelected && <Check strokeWidth={1.75} className="h-3 w-3" aria-hidden="true" />}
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
