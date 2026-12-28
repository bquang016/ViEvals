import { Check, ChevronDown, Search } from "lucide-react";
import {
  Children,
  isValidElement,
  useEffect,
  useId,
  useMemo,
  useRef,
  useState,
  type ChangeEvent,
  type KeyboardEvent as ReactKeyboardEvent,
  type ReactNode,
  type SelectHTMLAttributes,
} from "react";
import { cn } from "./cn";

export interface SelectMenuOption {
  value: string;
  label: string;
  disabled?: boolean;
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

function extractTextContent(node: ReactNode): string {
  if (node === null || node === undefined || typeof node === "boolean") return "";
  if (typeof node === "string" || typeof node === "number") return String(node);
  if (Array.isArray(node)) return node.map(extractTextContent).join("");
  if (isValidElement<{ children?: ReactNode }>(node)) {
    return extractTextContent(node.props.children);
  }
  return "";
}

function extractOptionsFromChildren(children: ReactNode): SelectMenuOption[] {
  const result: SelectMenuOption[] = [];
  Children.forEach(children, (child) => {
    if (!isValidElement<{ value?: string | number; disabled?: boolean; children?: ReactNode }>(child)) {
      return;
    }
    if (child.type === "option") {
      const label = extractTextContent(child.props.children).trim();
      const rawVal = child.props.value !== undefined ? String(child.props.value) : label;
      result.push({
        value: rawVal,
        label: label || rawVal,
        disabled: Boolean(child.props.disabled),
      });
    } else if (child.type === "optgroup" || child.props.children) {
      result.push(...extractOptionsFromChildren(child.props.children));
    }
  });
  return result;
}

export interface SelectProps extends SelectHTMLAttributes<HTMLSelectElement> {
  hasError?: boolean;
  controlSize?: "sm" | "md";
  align?: "left" | "right";
}

/**
 * Custom popover Select matching DropdownMenu visual design (ui-craft-system).
 * Eliminates native OS <select> popups while preserving drop-in <option> children,
 * value/onChange semantics, form submission, and existing test compatibility.
 */
export function Select({
  className,
  hasError = false,
  controlSize = "md",
  align = "left",
  children,
  value,
  defaultValue,
  onChange,
  disabled = false,
  id,
  name,
  "aria-label": ariaLabel,
  "aria-labelledby": ariaLabelledBy,
  ...rest
}: SelectProps) {
  const options = useMemo(() => extractOptionsFromChildren(children), [children]);
  const isControlled = value !== undefined;
  const [internalValue, setInternalValue] = useState<string>(() => {
    if (defaultValue !== undefined) return String(defaultValue);
    return options[0]?.value ?? "";
  });
  const currentValue = isControlled ? String(value ?? "") : internalValue;
  const selected = options.find((o) => o.value === currentValue) ?? options[0];

  const [open, setOpen] = useState(false);
  const [activeIndex, setActiveIndex] = useState(-1);
  const rootRef = useRef<HTMLDivElement | null>(null);
  const triggerRef = useRef<HTMLButtonElement | null>(null);
  const nativeSelectRef = useRef<HTMLSelectElement | null>(null);
  const listboxId = useId();

  const openMenu = (initialIndex?: number) => {
    if (disabled) return;
    const selectedIdx = options.findIndex((o) => o.value === currentValue && !o.disabled);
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
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setOpen(false);
        triggerRef.current?.focus();
      }
    };
    const onPointerDown = (e: MouseEvent) => {
      if (rootRef.current && !rootRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    };
    document.addEventListener("keydown", onKeyDown);
    document.addEventListener("mousedown", onPointerDown);
    return () => {
      document.removeEventListener("keydown", onKeyDown);
      document.removeEventListener("mousedown", onPointerDown);
    };
  }, [open]);

  const commitValue = (nextValue: string) => {
    if (!isControlled) {
      setInternalValue(nextValue);
    }
    const selectEl = nativeSelectRef.current;
    if (selectEl) {
      selectEl.value = nextValue;
    }
    if (onChange) {
      const target = selectEl ?? ({ value: nextValue, name: name ?? "" } as HTMLSelectElement);
      const syntheticEvent = {
        target,
        currentTarget: target,
        type: "change",
        bubbles: true,
        cancelable: false,
        defaultPrevented: false,
        preventDefault: () => {},
        stopPropagation: () => {},
      } as unknown as ChangeEvent<HTMLSelectElement>;
      onChange(syntheticEvent);
    }
  };

  const handleNativeChange = (e: ChangeEvent<HTMLSelectElement>) => {
    if (!isControlled) {
      setInternalValue(e.target.value);
    }
    onChange?.(e);
  };

  const handleTriggerKeyDown = (e: ReactKeyboardEvent<HTMLButtonElement>) => {
    if (disabled) return;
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
        commitValue(activeOpt.value);
        setOpen(false);
        triggerRef.current?.focus();
      }
    } else if (e.key === "Escape" && open) {
      e.preventDefault();
      setOpen(false);
      triggerRef.current?.focus();
    } else if (e.key === "Tab" && open) {
      setOpen(false);
    }
  };

  const isFullWidth = Boolean(className?.includes("w-full"));

  return (
    <div
      ref={rootRef}
      className={cn("relative inline-block", isFullWidth && "w-full", className)}
    >
      {/* Synchronized native <select> kept visually hidden for form submission & label/test parity */}
      <select
        ref={nativeSelectRef}
        id={id}
        name={name}
        tabIndex={-1}
        disabled={disabled}
        aria-label={ariaLabel}
        aria-labelledby={ariaLabelledBy}
        aria-invalid={hasError || undefined}
        value={isControlled ? currentValue : undefined}
        defaultValue={!isControlled ? defaultValue : undefined}
        onChange={handleNativeChange}
        className="pointer-events-none sr-only"
        {...rest}
      >
        {children}
      </select>

      <button
        ref={triggerRef}
        type="button"
        role="combobox"
        disabled={disabled}
        aria-expanded={open}
        aria-haspopup="listbox"
        aria-controls={open ? listboxId : undefined}
        aria-activedescendant={open && activeIndex >= 0 ? `${listboxId}-opt-${activeIndex}` : undefined}
        aria-invalid={hasError || undefined}
        onClick={() => (open ? setOpen(false) : openMenu())}
        onKeyDown={handleTriggerKeyDown}
        className={cn(
          "inline-flex w-full cursor-pointer items-center justify-between gap-2 rounded-lg border bg-[var(--ve-bg-elevated)] px-2.5 font-medium text-[var(--ve-text-primary)] shadow-[var(--ve-shadow-xs)] transition-colors duration-150 hover:border-[var(--ve-border-strong)] hover:bg-[var(--ve-bg-subtle)] focus-visible:border-[var(--ve-focus-ring)] focus-visible:shadow-[0_0_0_3px_var(--ve-brand-ring)] focus-visible:outline-2 focus-visible:outline-transparent disabled:cursor-not-allowed disabled:opacity-50",
          controlSize === "sm" ? "h-8 text-xs" : "h-9 text-[13px]",
          hasError ? "border-[var(--ve-danger-text)]" : "border-[var(--ve-border-default)]",
        )}
      >
        <span className="truncate">{selected?.label ?? ""}</span>
        <ChevronDown
          strokeWidth={1.75}
          className={cn(
            "h-3.5 w-3.5 shrink-0 text-[var(--ve-text-muted)] transition-transform duration-150",
            open && "rotate-180",
          )}
          aria-hidden="true"
        />
      </button>

      {open && (
        <ul
          id={listboxId}
          role="listbox"
          aria-label={ariaLabel}
          className={cn(
            "absolute top-full z-40 mt-1.5 max-h-60 min-w-[max(100%,10rem)] overflow-y-auto rounded-xl border border-[var(--ve-border-default)] bg-[var(--ve-bg-elevated)] p-1.5 shadow-[var(--ve-shadow-md)]",
            align === "right" ? "right-0" : "left-0",
          )}
        >
          {options.map((opt, idx) => {
            const isSelected = opt.value === currentValue;
            const isActive = idx === activeIndex;
            return (
              <li
                key={`${opt.value}-${idx}`}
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
                    commitValue(opt.value);
                    setOpen(false);
                    triggerRef.current?.focus();
                  }}
                  className={cn(
                    "flex w-full cursor-pointer items-center justify-between gap-2 rounded-lg px-2.5 py-1.5 text-left text-xs font-medium transition-colors duration-100 disabled:pointer-events-none disabled:opacity-50",
                    isSelected
                      ? "bg-[var(--ve-bg-muted)] text-[var(--ve-text-primary)]"
                      : isActive
                        ? "bg-[var(--ve-bg-muted)] text-[var(--ve-text-primary)]"
                        : "text-[var(--ve-text-primary)] hover:bg-[var(--ve-bg-muted)]",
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

/**
 * Custom popover SelectMenu aligned pixel-for-pixel with DropdownMenu (ui-craft-system).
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
    } else if (e.key === "Tab" && open) {
      setOpen(false);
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
          className={cn(
            "h-3.5 w-3.5 shrink-0 text-[var(--ve-text-muted)] transition-transform duration-150",
            open && "rotate-180",
          )}
          aria-hidden="true"
        />
      </button>
      {open && (
        <ul
          id={listboxId}
          role="listbox"
          aria-label={ariaLabel}
          className={cn(
            "absolute top-full z-40 mt-1.5 max-h-60 min-w-[max(100%,10rem)] overflow-y-auto rounded-xl border border-[var(--ve-border-default)] bg-[var(--ve-bg-elevated)] p-1.5 shadow-[var(--ve-shadow-md)]",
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
                    "flex w-full cursor-pointer items-center justify-between gap-2 rounded-lg px-2.5 py-1.5 text-left text-xs font-medium transition-colors duration-100 disabled:pointer-events-none disabled:opacity-50",
                    isSelected
                      ? "bg-[var(--ve-bg-muted)] text-[var(--ve-text-primary)]"
                      : isActive
                        ? "bg-[var(--ve-bg-muted)] text-[var(--ve-text-primary)]"
                        : "text-[var(--ve-text-primary)] hover:bg-[var(--ve-bg-muted)]",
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
          className="max-h-48 divide-y divide-[var(--ve-border-subtle)] overflow-y-auto rounded-xl border border-[var(--ve-border-default)] bg-[var(--ve-bg-elevated)] p-1 shadow-[var(--ve-shadow-xs)]"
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
                  "flex items-center justify-between gap-2 rounded-lg px-2.5 py-2 text-xs transition-colors duration-100",
                  isSelected || isActive
                    ? "bg-[var(--ve-bg-muted)]"
                    : "hover:bg-[var(--ve-bg-subtle)]",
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
