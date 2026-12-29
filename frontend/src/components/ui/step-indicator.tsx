import { Check, Lock } from "lucide-react";
import { cn } from "./cn";

export type StepStatus = "completed" | "current" | "upcoming" | "locked";

export interface StepItem {
  id: string | number;
  title: string;
  description?: string;
  summary?: string;
  status: StepStatus;
  testId?: string;
}

export interface StepIndicatorProps {
  steps: StepItem[];
  orientation?: "horizontal" | "vertical";
  onStepClick?: (stepId: string | number) => void;
  showProgressBar?: boolean;
  progressLabel?: string;
  className?: string;
}

/**
 * Multi-step progress indicator supporting vertical rail and horizontal bar layouts,
 * sequential step locking, completed summaries, and optional progress bar.
 */
export function StepIndicator({
  steps,
  orientation = "vertical",
  onStepClick,
  showProgressBar = false,
  progressLabel,
  className,
}: StepIndicatorProps) {
  const currentIdx = Math.max(
    0,
    steps.findIndex((s) => s.status === "current"),
  );
  const completedCount = steps.filter((s) => s.status === "completed").length;
  const pct = steps.length > 0 ? Math.round(((completedCount + 0.5) / steps.length) * 100) : 0;
  const clampedPct = completedCount === steps.length ? 100 : Math.min(95, Math.max(8, pct));

  const renderNode = (step: StepItem, idx: number) => {
    if (step.status === "completed") {
      return (
        <span
          className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full border border-[var(--ve-border-strong)] bg-[var(--ve-bg-muted)] text-[var(--ve-text-primary)]"
          aria-hidden="true"
        >
          <Check strokeWidth={2.25} className="h-3.5 w-3.5" />
        </span>
      );
    }
    if (step.status === "current") {
      return (
        <span
          className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-[var(--ve-text-primary)] text-[11px] font-semibold tabular-nums text-[var(--ve-bg-elevated)]"
          aria-hidden="true"
        >
          {idx + 1}
        </span>
      );
    }
    if (step.status === "locked") {
      return (
        <span
          className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full border border-[var(--ve-border-subtle)] bg-[var(--ve-bg-subtle)] text-[var(--ve-text-muted)]"
          aria-hidden="true"
        >
          <Lock strokeWidth={1.75} className="h-3 w-3" />
        </span>
      );
    }
    return (
      <span
        className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full border border-[var(--ve-border-strong)] bg-[var(--ve-bg-elevated)] text-[11px] font-semibold tabular-nums text-[var(--ve-text-secondary)]"
        aria-hidden="true"
      >
        {idx + 1}
      </span>
    );
  };

  if (orientation === "horizontal") {
    return (
      <nav aria-label={progressLabel ?? "Tiến trình các bước"} className={cn("space-y-3", className)}>
        {showProgressBar && (
          <div className="space-y-1.5">
            <div className="flex items-center justify-between text-xs">
              <span className="font-medium text-[var(--ve-text-secondary)]">
                {progressLabel ?? `Bước ${currentIdx + 1} / ${steps.length}`}
              </span>
              <span className="tabular-nums text-[11px] text-[var(--ve-text-muted)]">
                {completedCount}/{steps.length}
              </span>
            </div>
            <div className="h-1.5 w-full overflow-hidden rounded-full bg-[var(--ve-bg-muted)]">
              <div
                className="h-full rounded-full bg-[var(--ve-text-primary)] transition-all duration-300"
                style={{ width: `${clampedPct}%` }}
              />
            </div>
          </div>
        )}

        <ol className="grid grid-cols-2 gap-2 sm:grid-cols-4">
          {steps.map((step, idx) => {
            const isLocked = step.status === "locked";
            const isCurrent = step.status === "current";
            const isCompleted = step.status === "completed";
            const clickable = Boolean(onStepClick) && !isLocked;
            return (
              <li key={step.id} className="min-w-0">
                <button
                  type="button"
                  data-testid={step.testId}
                  disabled={!clickable}
                  aria-current={isCurrent ? "step" : undefined}
                  onClick={() => clickable && onStepClick?.(step.id)}
                  className={cn(
                    "flex w-full items-start gap-2.5 rounded-xl border p-2.5 text-left transition-colors",
                    isCurrent
                      ? "border-[var(--ve-text-primary)] bg-[var(--ve-bg-muted)]/70 shadow-[var(--ve-shadow-xs)]"
                      : isCompleted
                        ? "border-[var(--ve-border-default)] bg-[var(--ve-bg-elevated)] hover:border-[var(--ve-border-strong)] hover:bg-[var(--ve-bg-subtle)]"
                        : "border-[var(--ve-border-subtle)] bg-[var(--ve-bg-subtle)]/60",
                    clickable ? "cursor-pointer" : "cursor-not-allowed opacity-65",
                  )}
                >
                  {renderNode(step, idx)}
                  <div className="min-w-0 flex-1">
                    <div
                      className={cn(
                        "truncate text-xs",
                        isCurrent
                          ? "font-semibold text-[var(--ve-text-primary)]"
                          : isCompleted
                            ? "font-medium text-[var(--ve-text-primary)]"
                            : "font-medium text-[var(--ve-text-muted)]",
                      )}
                    >
                      {step.title}
                    </div>
                    {(step.summary || step.description) && (
                      <div className="mt-0.5 truncate text-[11px] text-[var(--ve-text-muted)]">
                        {step.summary || step.description}
                      </div>
                    )}
                  </div>
                </button>
              </li>
            );
          })}
        </ol>
      </nav>
    );
  }

  return (
    <nav aria-label={progressLabel ?? "Tiến trình các bước"} className={cn("space-y-4", className)}>
      {showProgressBar && (
        <div className="space-y-1.5">
          <div className="flex items-baseline justify-between">
            <span className="text-sm font-semibold tabular-nums text-[var(--ve-text-primary)]">
              {progressLabel ?? `Bước ${currentIdx + 1} / ${steps.length}`}
            </span>
            <span className="text-[11px] tabular-nums text-[var(--ve-text-muted)]">
              {clampedPct}%
            </span>
          </div>
          <div className="h-1.5 w-full overflow-hidden rounded-full bg-[var(--ve-bg-muted)]">
            <div
              className="h-full rounded-full bg-[var(--ve-text-primary)] transition-all duration-300"
              style={{ width: `${clampedPct}%` }}
            />
          </div>
        </div>
      )}

      <ol className="relative space-y-1">
        {steps.map((step, idx) => {
          const isLast = idx === steps.length - 1;
          const isLocked = step.status === "locked";
          const isCurrent = step.status === "current";
          const isCompleted = step.status === "completed";
          const clickable = Boolean(onStepClick) && !isLocked;

          return (
            <li key={step.id} className="relative">
              {!isLast && (
                <span
                  aria-hidden="true"
                  className={cn(
                    "pointer-events-none absolute top-9 left-[22px] h-[calc(100%-22px)] w-[1.5px] transition-colors",
                    isCompleted ? "bg-[var(--ve-border-strong)]" : "bg-[var(--ve-border-subtle)]",
                  )}
                />
              )}
              <button
                type="button"
                data-testid={step.testId}
                disabled={!clickable}
                aria-current={isCurrent ? "step" : undefined}
                onClick={() => clickable && onStepClick?.(step.id)}
                className={cn(
                  "relative flex w-full items-start gap-3 rounded-xl border px-3 py-2.5 text-left transition-colors",
                  isCurrent
                    ? "border-[var(--ve-text-primary)] bg-[var(--ve-bg-muted)]/70 shadow-[var(--ve-shadow-xs)]"
                    : isCompleted
                      ? "border-transparent bg-transparent hover:border-[var(--ve-border-subtle)] hover:bg-[var(--ve-bg-subtle)]"
                      : "border-transparent bg-transparent",
                  clickable ? "cursor-pointer" : "cursor-not-allowed opacity-60",
                )}
              >
                <span className="relative z-10 mt-0.5">{renderNode(step, idx)}</span>
                <span className="min-w-0 flex-1">
                  <span
                    className={cn(
                      "block truncate text-xs",
                      isCurrent
                        ? "font-semibold text-[var(--ve-text-primary)]"
                        : isCompleted
                          ? "font-medium text-[var(--ve-text-primary)]"
                          : "font-medium text-[var(--ve-text-muted)]",
                    )}
                  >
                    {step.title}
                  </span>
                  {step.summary ? (
                    <span className="mt-0.5 block truncate text-[11px] text-[var(--ve-text-secondary)]">
                      {step.summary}
                    </span>
                  ) : step.description ? (
                    <span className="mt-0.5 block truncate text-[11px] text-[var(--ve-text-muted)]">
                      {step.description}
                    </span>
                  ) : null}
                </span>
              </button>
            </li>
          );
        })}
      </ol>
    </nav>
  );
}
