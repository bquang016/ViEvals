import { Inbox, XCircle } from "lucide-react";
import type { ReactNode } from "react";
import { Card, cn } from "../ui";

export function ErrorBanner({ message }: { message: string | null }) {
  if (!message) return null;
  return (
    <div
      role="alert"
      className="flex items-center gap-2 rounded-md border border-[var(--ve-verdict-fail-border)] bg-[var(--ve-verdict-fail-bg)] px-3 py-2 text-xs text-[var(--ve-verdict-fail-text)]"
    >
      <XCircle className="h-4 w-4 shrink-0" aria-hidden="true" />
      <span>{message}</span>
    </div>
  );
}

export function EmptyState({
  title,
  description,
  action,
  className,
}: {
  title: string;
  description?: string;
  action?: ReactNode;
  className?: string;
}) {
  return (
    <Card className={cn("flex flex-col items-center justify-center p-8 text-center", className)}>
      <Inbox className="h-6 w-6 text-[var(--ve-text-muted)]" aria-hidden="true" />
      <p className="mt-2 text-xs font-semibold text-[var(--ve-text-primary)]">{title}</p>
      {description && (
        <p className="mt-1 max-w-sm text-xs text-[var(--ve-text-muted)]">{description}</p>
      )}
      {action && <div className="mt-3">{action}</div>}
    </Card>
  );
}

export function LoadingSkeleton({ rows = 3, className }: { rows?: number; className?: string }) {
  return (
    <div className={cn("space-y-2", className)} aria-busy="true" aria-label="Loading">
      {Array.from({ length: rows }).map((_, i) => (
        <div
          key={i}
          className="h-9 w-full animate-pulse rounded-md bg-[var(--ve-bg-muted)]"
        />
      ))}
    </div>
  );
}
