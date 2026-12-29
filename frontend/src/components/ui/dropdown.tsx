import {
  useCallback,
  useEffect,
  useId,
  useLayoutEffect,
  useRef,
  useState,
  type CSSProperties,
  type KeyboardEvent as ReactKeyboardEvent,
  type ReactNode,
} from "react";
import { createPortal } from "react-dom";
import { cn } from "./cn";

export interface DropdownMenuItem {
  id: string;
  label: string;
  description?: string;
  icon?: ReactNode;
  onSelect: () => void;
  danger?: boolean;
  disabled?: boolean;
}

export interface DropdownMenuProps {
  trigger: ReactNode;
  triggerLabel: string;
  items: DropdownMenuItem[];
  align?: "left" | "right";
}

function findNextEnabledItem(
  items: DropdownMenuItem[],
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

export function DropdownMenu({
  trigger,
  triggerLabel,
  items,
  align = "right",
}: DropdownMenuProps) {
  const [open, setOpen] = useState(false);
  const [pendingFocusIndex, setPendingFocusIndex] = useState<number | null>(null);
  const containerRef = useRef<HTMLDivElement | null>(null);
  const triggerRef = useRef<HTMLButtonElement | null>(null);
  const menuRef = useRef<HTMLDivElement | null>(null);
  const itemRefs = useRef<Array<HTMLButtonElement | null>>([]);
  const menuId = useId();
  const [popoverStyle, setPopoverStyle] = useState<CSSProperties>({
    position: "fixed",
    top: -9999,
    left: -9999,
    zIndex: 9999,
    pointerEvents: "auto",
  });

  const updatePos = useCallback(() => {
    const trigger = triggerRef.current;
    if (!trigger) return;
    const rect = trigger.getBoundingClientRect();
    const vw = window.innerWidth || 1280;
    const vh = window.innerHeight || 800;
    const gap = 6;
    const estWidth = Math.max(196, menuRef.current?.offsetWidth ?? 0);
    const estHeight = Math.min(menuRef.current?.offsetHeight || 220, 320);
    const spaceBelow = vh - rect.bottom - gap;
    const spaceAbove = rect.top - gap;
    const openUpward = spaceBelow < estHeight && spaceAbove > spaceBelow;

    let left = align === "right" ? rect.right - estWidth : rect.left;
    if (left + estWidth > vw - 8) left = Math.max(8, vw - estWidth - 8);
    if (left < 8) left = 8;

    setPopoverStyle({
      position: "fixed",
      zIndex: 9999,
      pointerEvents: "auto",
      left,
      minWidth: 196,
      maxHeight: Math.max(120, Math.min(320, openUpward ? spaceAbove - 8 : spaceBelow - 8)),
      ...(openUpward
        ? { bottom: vh - rect.top + gap, top: "auto" }
        : { top: rect.bottom + gap, bottom: "auto" }),
    });
  }, [align]);

  useLayoutEffect(() => {
    if (!open) return undefined;
    updatePos();
    const raf = window.requestAnimationFrame(updatePos);
    window.addEventListener("scroll", updatePos, true);
    window.addEventListener("resize", updatePos);
    return () => {
      window.cancelAnimationFrame(raf);
      window.removeEventListener("scroll", updatePos, true);
      window.removeEventListener("resize", updatePos);
    };
  }, [open, updatePos]);

  useEffect(() => {
    if (!open) return undefined;
    if (pendingFocusIndex !== null && pendingFocusIndex >= 0) {
      itemRefs.current[pendingFocusIndex]?.focus();
      setPendingFocusIndex(null);
    }
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setOpen(false);
        triggerRef.current?.focus();
      }
    };
    const onPointerDown = (e: MouseEvent) => {
      const target = e.target as Node;
      if (
        containerRef.current &&
        !containerRef.current.contains(target) &&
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
  }, [open, pendingFocusIndex]);

  const openAndFocus = (targetIndex: number) => {
    setPendingFocusIndex(targetIndex);
    setOpen(true);
  };

  const handleTriggerKeyDown = (e: ReactKeyboardEvent<HTMLButtonElement>) => {
    if (e.key === "ArrowDown" || e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      if (!open) {
        const firstEnabled = findNextEnabledItem(items, items.length - 1, 1);
        openAndFocus(firstEnabled);
      } else {
        const firstEnabled = findNextEnabledItem(items, items.length - 1, 1);
        if (firstEnabled >= 0) itemRefs.current[firstEnabled]?.focus();
      }
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      const lastEnabled = findNextEnabledItem(items, 0, -1);
      if (!open) {
        openAndFocus(lastEnabled);
      } else if (lastEnabled >= 0) {
        itemRefs.current[lastEnabled]?.focus();
      }
    } else if (e.key === "Escape" && open) {
      e.preventDefault();
      setOpen(false);
      triggerRef.current?.focus();
    }
  };

  const handleItemKeyDown = (e: ReactKeyboardEvent<HTMLButtonElement>, idx: number) => {
    if (e.key === "ArrowDown") {
      e.preventDefault();
      const next = findNextEnabledItem(items, idx, 1);
      if (next >= 0) itemRefs.current[next]?.focus();
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      const prev = findNextEnabledItem(items, idx, -1);
      if (prev >= 0) itemRefs.current[prev]?.focus();
    } else if (e.key === "Home") {
      e.preventDefault();
      const first = findNextEnabledItem(items, items.length - 1, 1);
      if (first >= 0) itemRefs.current[first]?.focus();
    } else if (e.key === "End") {
      e.preventDefault();
      const last = findNextEnabledItem(items, 0, -1);
      if (last >= 0) itemRefs.current[last]?.focus();
    } else if (e.key === "Escape") {
      e.preventDefault();
      setOpen(false);
      triggerRef.current?.focus();
    } else if (e.key === "Tab") {
      setOpen(false);
    } else if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      const item = items[idx];
      if (item && !item.disabled) {
        setOpen(false);
        item.onSelect();
        triggerRef.current?.focus();
      }
    }
  };

  const menuEl = open ? (
    <div
      ref={menuRef}
      id={menuId}
      role="menu"
      data-ve-portal="true"
      aria-label={triggerLabel}
      style={popoverStyle}
      className="pointer-events-auto overflow-y-auto rounded-xl border border-[var(--ve-border-strong)] bg-[var(--ve-bg-elevated)] p-1.5 shadow-[var(--ve-shadow-lg)]"
    >
      {items.map((item, idx) => (
        <button
          key={item.id}
          ref={(el) => {
            itemRefs.current[idx] = el;
          }}
          type="button"
          role="menuitem"
          tabIndex={-1}
          disabled={item.disabled}
          onKeyDown={(e) => handleItemKeyDown(e, idx)}
          onClick={() => {
            setOpen(false);
            item.onSelect();
            triggerRef.current?.focus();
          }}
          className={cn(
            "flex w-full cursor-pointer items-center gap-2 rounded-lg px-2.5 py-2 text-left text-xs font-medium transition-colors duration-100 focus-visible:bg-[var(--ve-bg-muted)] focus-visible:outline-none disabled:pointer-events-none disabled:opacity-50",
            item.danger
              ? "text-[var(--ve-danger-text)] hover:bg-[var(--ve-danger-bg)]"
              : "text-[var(--ve-text-primary)] hover:bg-[var(--ve-bg-muted)]",
          )}
        >
          {item.icon && <span className="shrink-0 opacity-80">{item.icon}</span>}
          <span className="min-w-0 flex-1">
            <span className="block truncate">{item.label}</span>
            {item.description && (
              <span className="mt-0.5 block truncate text-[11px] font-normal text-[var(--ve-text-muted)]">
                {item.description}
              </span>
            )}
          </span>
        </button>
      ))}
    </div>
  ) : null;

  return (
    <div ref={containerRef} className="relative inline-block">
      <button
        ref={triggerRef}
        type="button"
        aria-label={triggerLabel}
        aria-haspopup="menu"
        aria-expanded={open}
        aria-controls={open ? menuId : undefined}
        onClick={() => setOpen((v) => !v)}
        onKeyDown={handleTriggerKeyDown}
        className="inline-flex h-8 cursor-pointer items-center justify-center rounded-lg border border-[var(--ve-border-default)] bg-[var(--ve-bg-elevated)] px-2.5 text-xs font-medium text-[var(--ve-text-primary)] shadow-[var(--ve-shadow-xs)] transition-colors duration-150 hover:border-[var(--ve-border-strong)] hover:bg-[var(--ve-bg-subtle)] focus-visible:border-[var(--ve-focus-ring)] focus-visible:shadow-[0_0_0_3px_var(--ve-brand-ring)] focus-visible:outline-2 focus-visible:outline-transparent"
      >
        {trigger}
      </button>
      {menuEl && typeof document !== "undefined" ? createPortal(menuEl, document.body) : null}
    </div>
  );
}
