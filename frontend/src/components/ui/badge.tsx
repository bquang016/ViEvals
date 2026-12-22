import {
  AlertTriangle,
  CheckCircle2,
  CircleDashed,
  HelpCircle,
  Loader2,
  XCircle,
} from "lucide-react";
import type { ReactNode } from "react";
import { cn } from "./cn";

export type SemanticBadgeTone =
  | "pass"
  | "fail"
  | "blocked"
  | "not_evaluated"
  | "uncertain"
  | "running"
  | "neutral";

export type SemanticBadgeVariant = "soft" | "dot" | "outline";

const SOFT_STYLES: Record<SemanticBadgeTone, string> = {
  pass: "bg-[var(--ve-verdict-pass-bg)] text-[var(--ve-verdict-pass-text)]",
  fail: "bg-[var(--ve-verdict-fail-bg)] text-[var(--ve-verdict-fail-text)]",
  blocked: "bg-[var(--ve-verdict-blocked-bg)] text-[var(--ve-verdict-blocked-text)]",
  not_evaluated: "bg-[var(--ve-verdict-not-eval-bg)] text-[var(--ve-verdict-not-eval-text)]",
  uncertain: "bg-[var(--ve-verdict-uncertain-bg)] text-[var(--ve-verdict-uncertain-text)]",
  running: "bg-[var(--ve-verdict-running-bg)] text-[var(--ve-verdict-running-text)]",
  neutral: "bg-[var(--ve-bg-muted)] text-[var(--ve-text-secondary)]",
};

const DOT_COLORS: Record<SemanticBadgeTone, string> = {
  pass: "bg-[var(--ve-verdict-pass-dot)]",
  fail: "bg-[var(--ve-verdict-fail-dot)]",
  blocked: "bg-[var(--ve-verdict-blocked-dot)]",
  not_evaluated: "bg-[var(--ve-verdict-not-eval-dot)]",
  uncertain: "bg-[var(--ve-verdict-uncertain-dot)]",
  running: "bg-[var(--ve-verdict-running-dot)]",
  neutral: "bg-[var(--ve-text-muted)]",
};

/**
 * 3-tier status badge system (ui-craft-system):
 * - soft (default): borderless low-opacity tint + crisp text + icon (Vapi/Render verdicts)
 * - dot: 7px colored dot + plain neutral text, zero box/border (Vercel live status)
 * - outline: neutral hairline border + 6px colored dot + secondary text (Linear tags)
 */
export function SemanticBadge({
  tone,
  variant = "soft",
  children,
  className,
}: {
  tone: SemanticBadgeTone;
  variant?: SemanticBadgeVariant;
  children: ReactNode;
  className?: string;
}) {
  if (variant === "dot") {
    return (
      <span
        className={cn(
          "inline-flex items-center gap-1.5 text-xs font-medium text-[var(--ve-text-primary)]",
          className,
        )}
      >
        <span
          className={cn(
            "h-[7px] w-[7px] shrink-0 rounded-full",
            DOT_COLORS[tone],
            tone === "running" && "animate-pulse",
          )}
          aria-hidden="true"
        />
        <span>{children}</span>
      </span>
    );
  }

  if (variant === "outline") {
    return (
      <span
        className={cn(
          "inline-flex items-center gap-1.5 rounded-full border border-[var(--ve-border-default)] bg-[var(--ve-bg-elevated)] px-2 py-0.5 text-[11px] font-medium text-[var(--ve-text-secondary)]",
          className,
        )}
      >
        <span
          className={cn("h-1.5 w-1.5 shrink-0 rounded-full", DOT_COLORS[tone])}
          aria-hidden="true"
        />
        <span>{children}</span>
      </span>
    );
  }

  return (
    <span
      className={cn(
        "inline-flex items-center gap-1 rounded-[5px] px-2 py-0.5 text-[11px] font-medium tracking-tight",
        SOFT_STYLES[tone],
        className,
      )}
    >
      {tone === "pass" && (
        <CheckCircle2 strokeWidth={1.75} className="h-3 w-3 shrink-0" aria-hidden="true" />
      )}
      {tone === "fail" && (
        <XCircle strokeWidth={1.75} className="h-3 w-3 shrink-0" aria-hidden="true" />
      )}
      {tone === "blocked" && (
        <AlertTriangle strokeWidth={1.75} className="h-3 w-3 shrink-0" aria-hidden="true" />
      )}
      {tone === "not_evaluated" && (
        <CircleDashed strokeWidth={1.75} className="h-3 w-3 shrink-0" aria-hidden="true" />
      )}
      {tone === "uncertain" && (
        <HelpCircle strokeWidth={1.75} className="h-3 w-3 shrink-0" aria-hidden="true" />
      )}
      {tone === "running" && (
        <Loader2 strokeWidth={1.75} className="h-3 w-3 shrink-0 animate-spin" aria-hidden="true" />
      )}
      <span>{children}</span>
    </span>
  );
}
