import { Eye, EyeOff } from "lucide-react";
import { useState, type InputHTMLAttributes, type TextareaHTMLAttributes } from "react";
import { cn } from "./cn";

export interface InputProps extends InputHTMLAttributes<HTMLInputElement> {
  hasError?: boolean;
  mono?: boolean;
}

export function Input({ className, hasError = false, mono = false, ...props }: InputProps) {
  return (
    <input
      aria-invalid={hasError || undefined}
      className={cn(
        "block h-9 w-full rounded-lg border bg-[var(--ve-bg-elevated)] px-3 text-[13px] text-[var(--ve-text-primary)] shadow-[var(--ve-shadow-xs)] transition-colors duration-150 placeholder:text-[var(--ve-text-muted)] hover:border-[var(--ve-border-strong)] disabled:cursor-not-allowed disabled:opacity-50",
        hasError
          ? "border-rose-500 focus:border-rose-500"
          : "border-[var(--ve-border-default)]",
        mono && "font-mono text-xs",
        className,
      )}
      {...props}
    />
  );
}

export interface PasswordInputProps extends Omit<InputProps, "type"> {
  showLabel?: string;
  hideLabel?: string;
}

export function PasswordInput({
  className,
  showLabel = "Show password",
  hideLabel = "Hide password",
  ...props
}: PasswordInputProps) {
  const [visible, setVisible] = useState(false);
  return (
    <div className="relative">
      <Input type={visible ? "text" : "password"} className={cn("pr-9", className)} {...props} />
      <button
        type="button"
        aria-label={visible ? hideLabel : showLabel}
        aria-pressed={visible}
        onClick={() => setVisible((v) => !v)}
        className="absolute top-1/2 right-2 -translate-y-1/2 rounded p-1 text-[var(--ve-text-muted)] hover:text-[var(--ve-text-primary)]"
      >
        {visible ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
      </button>
    </div>
  );
}

export interface TextareaProps extends TextareaHTMLAttributes<HTMLTextAreaElement> {
  hasError?: boolean;
  mono?: boolean;
}

export function Textarea({ className, hasError = false, mono = false, ...props }: TextareaProps) {
  return (
    <textarea
      aria-invalid={hasError || undefined}
      className={cn(
        "block w-full rounded-lg border bg-[var(--ve-bg-elevated)] p-2.5 text-[13px] text-[var(--ve-text-primary)] shadow-[var(--ve-shadow-xs)] transition-colors duration-150 placeholder:text-[var(--ve-text-muted)] hover:border-[var(--ve-border-strong)] disabled:cursor-not-allowed disabled:opacity-50",
        hasError
          ? "border-rose-500 focus:border-rose-500"
          : "border-[var(--ve-border-default)]",
        mono && "font-mono text-xs",
        className,
      )}
      {...props}
    />
  );
}
