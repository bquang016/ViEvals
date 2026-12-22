import { Loader2 } from "lucide-react";
import type { ButtonHTMLAttributes } from "react";
import { cn } from "./cn";

export interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: "primary" | "secondary" | "ghost" | "danger";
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
        "inline-flex items-center justify-center gap-1.5 rounded-md font-medium transition-colors disabled:pointer-events-none disabled:opacity-50",
        size === "sm" ? "h-8 px-2.5 text-xs" : "h-9 px-3.5 text-sm",
        variant === "primary" &&
          "bg-[var(--ve-brand-primary)] text-white hover:bg-[var(--ve-brand-hover)]",
        variant === "secondary" &&
          "border border-[var(--ve-border-default)] bg-[var(--ve-bg-elevated)] text-[var(--ve-text-primary)] hover:bg-[var(--ve-bg-subtle)]",
        variant === "ghost" &&
          "text-[var(--ve-text-secondary)] hover:bg-[var(--ve-bg-muted)] hover:text-[var(--ve-text-primary)]",
        variant === "danger" &&
          "border border-[var(--ve-danger-border)] bg-[var(--ve-danger-bg)] text-[var(--ve-danger-text)] hover:opacity-90",
        className,
      )}
      {...props}
    >
      {loading && <Loader2 className="h-3.5 w-3.5 shrink-0 animate-spin" aria-hidden="true" />}
      {children}
    </button>
  );
}
