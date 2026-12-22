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

const TONE_STYLES: Record<SemanticBadgeTone, string> = {
  pass: "border-[var(--ve-verdict-pass-border)] bg-[var(--ve-verdict-pass-bg)] text-[var(--ve-verdict-pass-text)]",
  fail: "border-[var(--ve-verdict-fail-border)] bg-[var(--ve-verdict-fail-bg)] text-[var(--ve-verdict-fail-text)]",
  blocked:
    "border-[var(--ve-verdict-blocked-border)] bg-[var(--ve-verdict-blocked-bg)] text-[var(--ve-verdict-blocked-text)]",
  not_evaluated:
    "border-[var(--ve-verdict-not-eval-border)] bg-[var(--ve-verdict-not-eval-bg)] text-[var(--ve-verdict-not-eval-text)]",
  uncertain:
    "border-dashed border-[var(--ve-verdict-uncertain-border)] bg-[var(--ve-verdict-uncertain-bg)] text-[var(--ve-verdict-uncertain-text)]",
  running:
    "border-[var(--ve-verdict-running-border)] bg-[var(--ve-verdict-running-bg)] text-[var(--ve-verdict-running-text)]",
  neutral:
    "border-[var(--ve-border-default)] bg-[var(--ve-bg-elevated)] text-[var(--ve-text-secondary)]",
};

export function SemanticBadge({
  tone,
  children,
  className,
}: {
  tone: SemanticBadgeTone;
  children: ReactNode;
  className?: string;
}) {
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1 rounded border px-2 py-0.5 text-xs font-medium",
        TONE_STYLES[tone],
        className,
      )}
    >
      {tone === "pass" && <CheckCircle2 className="h-3 w-3 shrink-0" aria-hidden="true" />}
      {tone === "fail" && <XCircle className="h-3 w-3 shrink-0" aria-hidden="true" />}
      {tone === "blocked" && <AlertTriangle className="h-3 w-3 shrink-0" aria-hidden="true" />}
      {tone === "not_evaluated" && <CircleDashed className="h-3 w-3 shrink-0" aria-hidden="true" />}
      {tone === "uncertain" && <HelpCircle className="h-3 w-3 shrink-0" aria-hidden="true" />}
      {tone === "running" && (
        <Loader2 className="h-3 w-3 shrink-0 animate-spin" aria-hidden="true" />
      )}
      <span>{children}</span>
    </span>
  );
}
