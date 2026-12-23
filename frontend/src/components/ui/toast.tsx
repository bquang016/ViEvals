import { CheckCircle2, Info, X, XCircle } from "lucide-react";
import { createContext, useCallback, useContext, useState, type ReactNode } from "react";
import { cn } from "./cn";

export type ToastTone = "info" | "success" | "error";

export interface ToastMessage {
  id: string;
  title: string;
  description?: string;
  tone: ToastTone;
}

interface ToastContextValue {
  pushToast: (toast: Omit<ToastMessage, "id">) => void;
  dismissToast: (id: string) => void;
}

const ToastContext = createContext<ToastContextValue>({
  pushToast: () => undefined,
  dismissToast: () => undefined,
});

export function ToastProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<ToastMessage[]>([]);

  const dismissToast = useCallback((id: string) => {
    setToasts((prev) => prev.filter((item) => item.id !== id));
  }, []);

  const pushToast = useCallback((toast: Omit<ToastMessage, "id">) => {
    const id = `toast-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`;
    setToasts((prev) => [...prev.slice(-2), { ...toast, id }]);
    if (toast.tone !== "error") {
      window.setTimeout(() => {
        setToasts((prev) => prev.filter((item) => item.id !== id));
      }, 2500);
    }
  }, []);

  return (
    <ToastContext.Provider value={{ pushToast, dismissToast }}>
      {children}
      <div
        aria-live="polite"
        data-testid="toast-stack"
        className="pointer-events-none fixed right-4 bottom-4 z-50 flex w-80 max-w-[calc(100vw-2rem)] flex-col gap-2"
      >
        {toasts.map((item) => (
          <div
            key={item.id}
            role={item.tone === "error" ? "alert" : "status"}
            className={cn(
              "pointer-events-auto flex items-start justify-between gap-2 rounded-lg border p-3 text-xs shadow-md",
              item.tone === "success" &&
                "border-[var(--ve-verdict-pass-border)] bg-[var(--ve-verdict-pass-bg)] text-[var(--ve-verdict-pass-text)]",
              item.tone === "error" &&
                "border-[var(--ve-verdict-fail-border)] bg-[var(--ve-verdict-fail-bg)] text-[var(--ve-verdict-fail-text)]",
              item.tone === "info" &&
                "border-[var(--ve-border-default)] bg-[var(--ve-bg-elevated)] text-[var(--ve-text-primary)]",
            )}
          >
            <div className="flex items-start gap-2">
              {item.tone === "success" && <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0" />}
              {item.tone === "error" && <XCircle className="mt-0.5 h-3.5 w-3.5 shrink-0" />}
              {item.tone === "info" && <Info className="mt-0.5 h-3.5 w-3.5 shrink-0" />}
              <div>
                <p className="font-semibold">{item.title}</p>
                {item.description && <p className="mt-0.5 opacity-90">{item.description}</p>}
              </div>
            </div>
            <button
              type="button"
              aria-label="Dismiss notification"
              onClick={() => dismissToast(item.id)}
              className="rounded p-0.5 opacity-70 hover:opacity-100"
            >
              <X className="h-3.5 w-3.5" />
            </button>
          </div>
        ))}
      </div>
    </ToastContext.Provider>
  );
}

export function useToast(): ToastContextValue {
  return useContext(ToastContext);
}
