import { Loader2 } from "lucide-react";
import type { ButtonHTMLAttributes } from "react";
import { cn } from "./cn";

export interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: "primary" | "accent" | "secondary" | "ghost" | "danger";
  size?: "sm" | "md";
  loading?: boolean;
}

export function Button({
  className,
  variant = "primary",
  size = "md",
  type = "button",
  loading = false,
  disabled,
  children,
  ...props
}: ButtonProps) {
  return (
    <button
      type={type}
      disabled={disabled || loading}
      aria-busy={loading || undefined}
      className={cn(
        "inline-flex cursor-pointer items-center justify-center gap-1.5 rounded-lg font-medium transition-all duration-150 active:scale-[0.985] disabled:pointer-events-none disabled:opacity-50",
        size === "sm" ? "h-8 px-2.5 text-xs" : "h-9 px-3.5 text-[13px]",
        variant === "primary" &&
          "border border-[var(--ve-text-primary)] bg-[var(--ve-text-primary)] text-[var(--ve-text-inverse)] shadow-[var(--ve-shadow-xs)] hover:opacity-90",
        variant === "accent" &&
          "border border-[var(--ve-brand-primary)] bg-[var(--ve-brand-primary)] text-white shadow-[0_1px_2px_rgba(37,99,235,0.22)] hover:border-[var(--ve-brand-hover)] hover:bg-[var(--ve-brand-hover)]",
        variant === "secondary" &&
          "border border-[var(--ve-border-default)] bg-[var(--ve-bg-elevated)] text-[var(--ve-text-primary)] shadow-[var(--ve-shadow-xs)] hover:border-[var(--ve-border-strong)] hover:bg-[var(--ve-bg-subtle)]",
        variant === "ghost" &&
          "text-[var(--ve-text-secondary)] hover:bg-[var(--ve-bg-muted)] hover:text-[var(--ve-text-primary)]",
        variant === "danger" &&
          "border border-[var(--ve-danger-border)] bg-[var(--ve-danger-bg)] text-[var(--ve-danger-text)] shadow-[var(--ve-shadow-xs)] hover:opacity-90",
        className,
      )}
      {...props}
    >
      {loading && <Loader2 strokeWidth={1.75} className="h-3.5 w-3.5 shrink-0 animate-spin" aria-hidden="true" />}
      {children}
    </button>
  );
}
