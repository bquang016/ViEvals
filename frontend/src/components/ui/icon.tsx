import type { LucideIcon } from "lucide-react";
import { cn } from "./cn";

export type UiIconSize = "xs" | "sm" | "md" | "lg";

const SIZE_CLASSES: Record<UiIconSize, string> = {
  xs: "h-3 w-3",
  sm: "h-3.5 w-3.5",
  md: "h-4 w-4",
  lg: "h-5 w-5",
};

const STROKE_BY_SIZE: Record<UiIconSize, number> = {
  xs: 1.75,
  sm: 1.75,
  md: 1.75,
  lg: 1.5,
};

export interface UiIconProps {
  icon: LucideIcon;
  size?: UiIconSize;
  className?: string;
}

/**
 * Calibrated Lucide icon wrapper enforcing optical strokeWidth (1.75 / 1.5),
 * shrink-0, and aria-hidden="true" across the UI (icon-craft-system).
 */
export function UiIcon({ icon: Icon, size = "sm", className }: UiIconProps) {
  return (
    <Icon
      strokeWidth={STROKE_BY_SIZE[size]}
      className={cn(SIZE_CLASSES[size], "shrink-0", className)}
      aria-hidden="true"
    />
  );
}
