import { Check, ChevronDown, Search } from "lucide-react";
import {
  Children,
  isValidElement,
  useCallback,
  useEffect,
  useId,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  type ChangeEvent,
  type CSSProperties,
  type KeyboardEvent as ReactKeyboardEvent,
  type ReactNode,
  type SelectHTMLAttributes,
} from "react";
import { createPortal } from "react-dom";
import { SemanticBadge, type SemanticBadgeTone } from "./badge";
import { cn } from "./cn";

export type SelectDotTone =
  | "pass"
  | "fail"
  | "running"
  | "uncertain"
  | "blocked"
  | "neutral";

export interface SelectMenuOption {
  value: string;
  label: string;
  description?: string;
  dotTone?: SelectDotTone;
  badge?: string;
  badgeTone?: SemanticBadgeTone;
  icon?: ReactNode;
  group?: string;
  disabled?: boolean;
}

const DOT_COLOR_CLASS: Record<SelectDotTone, string> = {
  pass: "bg-[var(--ve-verdict-pass-dot)]",
  fail: "bg-[var(--ve-verdict-fail-dot)]",
  running: "bg-[var(--ve-verdict-running-dot)]",
  uncertain: "bg-[var(--ve-verdict-uncertain-dot)]",
  blocked: "bg-[var(--ve-verdict-blocked-dot)]",
  neutral: "bg-[var(--ve-verdict-not-eval-dot)]",
};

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

/**
 * Computes fixed viewport coordinates for a portal popover with auto-flip
 * so menus are never clipped or overlapped by parent overflow containers.
 */
function useFloatingPopoverPosition(
  open: boolean,
  triggerRef: React.RefObject<HTMLElement | null>,
  menuRef: React.RefObject<HTMLElement | null>,
  align: "left" | "right",
  minWidthPx = 180,
): CSSProperties {
  const [style, setStyle] = useState<CSSProperties>({
    position: "fixed",
    top: -9999,
    left: -9999,
    zIndex: 9999,
    pointerEvents: "auto",
  });

  const update = useCallback(() => {
    const trigger = triggerRef.current;
    if (!trigger) return;
    const rect = trigger.getBoundingClientRect();
    const menuEl = menuRef.current;
    const vw = window.innerWidth || 1280;
    const vh = window.innerHeight || 800;
    const gap = 6;
    const estWidth = Math.max(rect.width, minWidthPx, menuEl?.offsetWidth ?? 0);
    const estHeight = Math.min(menuEl?.offsetHeight || 260, 320);

    const spaceBelow = vh - rect.bottom - gap;
    const spaceAbove = rect.top - gap;
    const openUpward = spaceBelow < estHeight && spaceAbove > spaceBelow;

    let left = align === "right" ? rect.right - estWidth : rect.left;
    if (left + estWidth > vw - 8) left = Math.max(8, vw - estWidth - 8);
    if (left < 8) left = 8;

    const maxHeight = Math.max(120, Math.min(300, openUpward ? spaceAbove - 8 : spaceBelow - 8));

    const nextLeft = Math.round(left);
    const nextMinWidth = Math.round(Math.max(rect.width, minWidthPx));
    const nextMaxWidth = Math.round(Math.min(vw - 16, 420));
    const nextMaxHeight = Math.round(maxHeight);
    const nextTop = openUpward ? "auto" : Math.round(rect.bottom + gap);
    const nextBottom = openUpward ? Math.round(vh - rect.top + gap) : "auto";

    setStyle((prev) => {
      if (
        prev.left === nextLeft &&
        prev.top === nextTop &&
        prev.bottom === nextBottom &&
        prev.minWidth === nextMinWidth &&
        prev.maxWidth === nextMaxWidth &&
        prev.maxHeight === nextMaxHeight
      ) {
        return prev;
      }
      return {
        position: "fixed",
        zIndex: 9999,
        pointerEvents: "auto",
        left: nextLeft,
        minWidth: nextMinWidth,
        maxWidth: nextMaxWidth,
        maxHeight: nextMaxHeight,
        top: nextTop,
        bottom: nextBottom,
      };
    });
  }, [align, minWidthPx, triggerRef, menuRef]);

  useLayoutEffect(() => {
    if (!open) return undefined;
    update();
    const raf = window.requestAnimationFrame(update);
    window.addEventListener("scroll", update, true);
    window.addEventListener("resize", update);
    return () => {
      window.cancelAnimationFrame(raf);
      window.removeEventListener("scroll", update, true);
      window.removeEventListener("resize", update);
    };
  }, [open, update]);

  return style;
}

export interface SelectProps extends SelectHTMLAttributes<HTMLSelectElement> {
  hasError?: boolean;
  controlSize?: "sm" | "md";
  align?: "left" | "right";
}

/**
 * Custom portal popover Select matching DropdownMenu visual design.
 * Never clipped by overflow-hidden containers; preserves drop-in <option> children.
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
  const menuRef = useRef<HTMLUListElement | null>(null);
  const nativeSelectRef = useRef<HTMLSelectElement | null>(null);
  const listboxId = useId();
  const popoverStyle = useFloatingPopoverPosition(open, triggerRef, menuRef, align, 180);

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
      const target = e.target as Node;
      if (
        rootRef.current &&
        !rootRef.current.contains(target) &&
        (!menuRef.current || !menuRef.current.contains(target))
      ) {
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

  const menuContent = open ? (
    <ul
      ref={menuRef}
      id={listboxId}
      role="listbox"
      data-ve-portal="true"
      aria-label={ariaLabel}
      style={popoverStyle}
      className="pointer-events-auto overflow-y-auto rounded-xl border border-[var(--ve-border-strong)] bg-[var(--ve-bg-elevated)] p-1.5 shadow-[var(--ve-shadow-lg)]"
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
                "flex w-full cursor-pointer items-center justify-between gap-2 rounded-lg px-2.5 py-2 text-left text-xs font-medium transition-colors duration-100 disabled:pointer-events-none disabled:opacity-50",
                isSelected
                  ? "bg-[var(--ve-bg-muted)] text-[var(--ve-text-primary)]"
                  : isActive
                    ? "bg-[var(--ve-bg-subtle)] text-[var(--ve-text-primary)]"
                    : "text-[var(--ve-text-secondary)] hover:bg-[var(--ve-bg-subtle)] hover:text-[var(--ve-text-primary)]",
              )}
            >
              <span className="truncate">{opt.label}</span>
              {isSelected && (
                <Check
                  strokeWidth={2}
                  className="h-3.5 w-3.5 shrink-0 text-[var(--ve-text-primary)]"
                  aria-hidden="true"
                />
              )}
            </button>
          </li>
        );
      })}
    </ul>
  ) : null;

  return (
    <div
      ref={rootRef}
      className={cn("relative max-w-full", isFullWidth ? "block w-full" : "inline-block", className)}
    >
      <select
        ref={nativeSelectRef}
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
        id={id}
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
          "inline-flex w-full cursor-pointer items-center justify-between gap-2 rounded-lg border bg-[var(--ve-bg-elevated)] px-3 font-medium text-[var(--ve-text-primary)] shadow-[var(--ve-shadow-xs)] transition-colors duration-150 hover:border-[var(--ve-border-strong)] hover:bg-[var(--ve-bg-subtle)] focus-visible:border-[var(--ve-focus-ring)] focus-visible:shadow-[0_0_0_3px_var(--ve-brand-ring)] focus-visible:outline-2 focus-visible:outline-transparent disabled:cursor-not-allowed disabled:opacity-50",
          controlSize === "sm" ? "h-8 text-xs" : "h-9 text-[13px]",
          open && "border-[var(--ve-focus-ring)] shadow-[0_0_0_3px_var(--ve-brand-ring)]",
          hasError ? "border-[var(--ve-danger-text)]" : "border-[var(--ve-border-default)]",
        )}
      >
        <span className="truncate">{selected?.label ?? ""}</span>
        <ChevronDown
          strokeWidth={1.75}
          className={cn(
            "h-3.5 w-3.5 shrink-0 text-[var(--ve-text-muted)] transition-transform duration-150",
            open && "rotate-180 text-[var(--ve-text-primary)]",
          )}
          aria-hidden="true"
        />
      </button>

      {menuContent && typeof document !== "undefined" ? createPortal(menuContent, document.body) : null}
    </div>
  );
}

export type SelectMenuVariant = "default" | "pill" | "ghost" | "rich";

export interface SelectMenuProps {
  options: SelectMenuOption[];
  value: string;
  onChange: (value: string) => void;
  ariaLabel: string;
  placeholder?: string;
  size?: "sm" | "md";
  variant?: SelectMenuVariant;
  searchable?: boolean;
  searchPlaceholder?: string;
  align?: "left" | "right";
  disabled?: boolean;
  testId?: string;
  className?: string;
}

/**
 * Portal-based SelectMenu supporting 4 variants (default, pill, ghost, rich),
 * status dots, badges, descriptions, group headers, inline search, and auto-flip
 * viewport positioning so menus are never clipped or overlapped.
 */
export function SelectMenu({
  options,
  value,
  onChange,
  ariaLabel,
  placeholder = "Select...",
  size = "sm",
  variant = "default",
  searchable = false,
  searchPlaceholder = "Tìm kiếm...",
  align = "left",
  disabled = false,
  testId,
  className,
}: SelectMenuProps) {
  const [open, setOpen] = useState(false);
  const [activeIndex, setActiveIndex] = useState(-1);
  const [searchQuery, setSearchQuery] = useState("");
  const rootRef = useRef<HTMLDivElement | null>(null);
  const triggerRef = useRef<HTMLButtonElement | null>(null);
  const menuRef = useRef<HTMLDivElement | null>(null);
  const searchInputRef = useRef<HTMLInputElement | null>(null);
  const listboxId = useId();
  const selected = options.find((o) => o.value === value);

  const visibleOptions = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    if (!searchable || !q) return options;
    return options.filter(
      (o) =>
        o.label.toLowerCase().includes(q) ||
        o.value.toLowerCase().includes(q) ||
        (o.description?.toLowerCase().includes(q) ?? false) ||
        (o.group?.toLowerCase().includes(q) ?? false),
    );
  }, [options, searchable, searchQuery]);

  const minMenuWidth = variant === "rich" ? 260 : 196;
  const popoverStyle = useFloatingPopoverPosition(open, triggerRef, menuRef, align, minMenuWidth);

  const openMenu = (initialIndex?: number) => {
    setSearchQuery("");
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
    if (searchable) {
      window.requestAnimationFrame(() => searchInputRef.current?.focus());
    }
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setOpen(false);
        triggerRef.current?.focus();
      }
    };
    const onClickOutside = (e: MouseEvent) => {
      const target = e.target as Node;
      if (
        rootRef.current &&
        !rootRef.current.contains(target) &&
        (!menuRef.current || !menuRef.current.contains(target))
      ) {
        setOpen(false);
      }
    };
    document.addEventListener("keydown", onKey);
    document.addEventListener("mousedown", onClickOutside);
    return () => {
      document.removeEventListener("keydown", onKey);
      document.removeEventListener("mousedown", onClickOutside);
    };
  }, [open, searchable]);

  const handleTriggerKeyDown = (e: ReactKeyboardEvent<HTMLButtonElement>) => {
    if (e.key === "ArrowDown") {
      e.preventDefault();
      if (!open) {
        openMenu();
      } else {
        setActiveIndex((prev) => findNextEnabledIndex(visibleOptions, prev < 0 ? -1 : prev, 1));
      }
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      if (!open) {
        const lastEnabled = findNextEnabledIndex(visibleOptions, 0, -1);
        openMenu(lastEnabled);
      } else {
        setActiveIndex((prev) => findNextEnabledIndex(visibleOptions, prev < 0 ? 0 : prev, -1));
      }
    } else if (e.key === "Home" && open) {
      e.preventDefault();
      setActiveIndex(findNextEnabledIndex(visibleOptions, visibleOptions.length - 1, 1));
    } else if (e.key === "End" && open) {
      e.preventDefault();
      setActiveIndex(findNextEnabledIndex(visibleOptions, 0, -1));
    } else if ((e.key === "Enter" || e.key === " ") && open) {
      e.preventDefault();
      const activeOpt = activeIndex >= 0 ? visibleOptions[activeIndex] : undefined;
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

  const triggerVariantClass =
    variant === "pill"
      ? "rounded-full border border-[var(--ve-border-default)] bg-[var(--ve-bg-elevated)] px-3 shadow-[var(--ve-shadow-xs)] hover:border-[var(--ve-border-strong)] hover:bg-[var(--ve-bg-subtle)]"
      : variant === "ghost"
        ? "rounded-lg border border-transparent bg-transparent px-2 hover:bg-[var(--ve-bg-muted)]"
        : "rounded-lg border border-[var(--ve-border-default)] bg-[var(--ve-bg-elevated)] px-3 shadow-[var(--ve-shadow-xs)] hover:border-[var(--ve-border-strong)] hover:bg-[var(--ve-bg-subtle)]";

  const hasGroups = visibleOptions.some((o) => Boolean(o.group));

  const popover = open ? (
    <div
      ref={menuRef}
      data-ve-portal="true"
      style={popoverStyle}
      className="pointer-events-auto flex flex-col overflow-hidden rounded-xl border border-[var(--ve-border-strong)] bg-[var(--ve-bg-elevated)] shadow-[var(--ve-shadow-lg)]"
    >
      {searchable && (
        <div className="border-b border-[var(--ve-border-subtle)] p-1.5">
          <div className="relative">
            <Search
              strokeWidth={1.75}
              className="pointer-events-none absolute top-1/2 left-2.5 h-3.5 w-3.5 -translate-y-1/2 text-[var(--ve-text-muted)]"
              aria-hidden="true"
            />
            <input
              ref={searchInputRef}
              type="text"
              value={searchQuery}
              onChange={(e) => {
                setSearchQuery(e.target.value);
                setActiveIndex(0);
              }}
              placeholder={searchPlaceholder}
              className="h-7 w-full rounded-md border border-[var(--ve-border-subtle)] bg-[var(--ve-bg-subtle)] pr-2 pl-7 text-xs text-[var(--ve-text-primary)] placeholder:text-[var(--ve-text-muted)] focus:border-[var(--ve-focus-ring)] focus:bg-[var(--ve-bg-elevated)] focus:outline-none"
            />
          </div>
        </div>
      )}
      <ul
        id={listboxId}
        role="listbox"
        aria-label={ariaLabel}
        className="overflow-y-auto p-1.5"
      >
        {visibleOptions.length === 0 ? (
          <li className="px-2.5 py-2 text-center text-xs text-[var(--ve-text-muted)]">
            Không có mục phù hợp
          </li>
        ) : (
          visibleOptions.map((opt, idx) => {
            const isSelected = opt.value === value;
            const isActive = idx === activeIndex;
            const showGroupHeader =
              hasGroups && opt.group && (idx === 0 || visibleOptions[idx - 1]?.group !== opt.group);

            return (
              <li
                key={opt.value}
                id={`${listboxId}-opt-${idx}`}
                role="option"
                aria-selected={isSelected}
              >
                {showGroupHeader && (
                  <div className="mt-1 mb-0.5 px-2.5 text-[11px] font-medium text-[var(--ve-text-muted)] first:mt-0">
                    {opt.group}
                  </div>
                )}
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
                    "flex w-full cursor-pointer items-center justify-between gap-2.5 rounded-lg px-2.5 text-left text-xs transition-colors duration-100 disabled:pointer-events-none disabled:opacity-50",
                    opt.description ? "py-2" : "py-2",
                    isSelected
                      ? "bg-[var(--ve-bg-muted)] font-medium text-[var(--ve-text-primary)]"
                      : isActive
                        ? "bg-[var(--ve-bg-subtle)] text-[var(--ve-text-primary)]"
                        : "text-[var(--ve-text-secondary)] hover:bg-[var(--ve-bg-subtle)] hover:text-[var(--ve-text-primary)]",
                  )}
                >
                  <div className="flex min-w-0 items-center gap-2">
                    {opt.dotTone && (
                      <span
                        className={cn("h-2 w-2 shrink-0 rounded-full", DOT_COLOR_CLASS[opt.dotTone])}
                        aria-hidden="true"
                      />
                    )}
                    {opt.icon && (
                      <span className="shrink-0 text-[var(--ve-text-muted)]" aria-hidden="true">
                        {opt.icon}
                      </span>
                    )}
                    <div className="min-w-0">
                      <div className="truncate font-medium text-[var(--ve-text-primary)]">
                        {opt.label}
                      </div>
                      {opt.description && (
                        <div className="mt-0.5 truncate text-[11px] font-normal text-[var(--ve-text-muted)]">
                          {opt.description}
                        </div>
                      )}
                    </div>
                  </div>
                  <div className="flex shrink-0 items-center gap-1.5">
                    {opt.badge && (
                      <SemanticBadge tone={opt.badgeTone ?? "neutral"} variant="soft">
                        {opt.badge}
                      </SemanticBadge>
                    )}
                    {isSelected && (
                      <Check
                        strokeWidth={2}
                        className="h-3.5 w-3.5 shrink-0 text-[var(--ve-text-primary)]"
                        aria-hidden="true"
                      />
                    )}
                  </div>
                </button>
              </li>
            );
          })
        )}
      </ul>
    </div>
  ) : null;

  return (
    <div
      ref={rootRef}
      className={cn(
        "relative max-w-full",
        className?.includes("w-full") ? "block w-full" : "inline-block",
        className,
      )}
    >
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
          "inline-flex w-full cursor-pointer items-center justify-between gap-2 font-medium text-[var(--ve-text-primary)] transition-colors duration-150 focus-visible:border-[var(--ve-focus-ring)] focus-visible:shadow-[0_0_0_3px_var(--ve-brand-ring)] focus-visible:outline-2 focus-visible:outline-transparent disabled:cursor-not-allowed disabled:opacity-50",
          triggerVariantClass,
          size === "sm" ? "h-8 text-xs" : "h-9 text-[13px]",
          open && "border-[var(--ve-focus-ring)] shadow-[0_0_0_3px_var(--ve-brand-ring)]",
        )}
      >
        <span className="flex min-w-0 items-center gap-1.5">
          {selected?.dotTone && (
            <span
              className={cn("h-2 w-2 shrink-0 rounded-full", DOT_COLOR_CLASS[selected.dotTone])}
              aria-hidden="true"
            />
          )}
          {selected?.icon && (
            <span className="shrink-0 text-[var(--ve-text-muted)]" aria-hidden="true">
              {selected.icon}
            </span>
          )}
          <span className="truncate">{selected?.label ?? placeholder}</span>
        </span>
        <ChevronDown
          strokeWidth={1.75}
          className={cn(
            "h-3.5 w-3.5 shrink-0 text-[var(--ve-text-muted)] transition-transform duration-150",
            open && "rotate-180 text-[var(--ve-text-primary)]",
          )}
          aria-hidden="true"
        />
      </button>
      {popover && typeof document !== "undefined" ? createPortal(popover, document.body) : null}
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
                    <div className="truncate text-[11px] text-[var(--ve-text-muted)]">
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
