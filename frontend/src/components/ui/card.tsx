import type { ReactNode } from "react";
import { cn } from "./cn";

export function Card({
  children,
  className,
}: {
  children: ReactNode;
  className?: string;
}) {
  return (
    <div
      className={cn(
        "rounded-xl border border-[var(--ve-border-default)] bg-[var(--ve-bg-elevated)] shadow-[var(--ve-shadow-xs)]",
        className,
      )}
    >
      {children}
    </div>
  );
}
