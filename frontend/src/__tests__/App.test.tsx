import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { App } from "../App";
import { normalizeApiError, resolveActiveCsrfToken } from "../api/client";
import { normalizeThemeMode, useAppStore } from "../store/useAppStore";

vi.mock("../api/client", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../api/client")>();
  return {
    ...actual,
    apiClient: {
      GET: vi.fn().mockResolvedValue({ data: null, error: { error: { code: "UNAUTHENTICATED" } } }),
      POST: vi.fn(),
    },
  };
});

afterEach(() => {
  useAppStore.setState({ locale: "vi", theme: "system", csrfToken: null });
  window.localStorage.clear();
  document.cookie = "vieval_csrf=; expires=Thu, 01 Jan 1970 00:00:00 GMT; path=/";
  vi.restoreAllMocks();
});

describe("Phase 1 Frontend Foundation Scaffold", () => {
  it("defaults to Vietnamese, supports only Light and System themes, and follows OS change", () => {
    let darkMatches = false;
    const listeners: Array<() => void> = [];
    Object.defineProperty(window, "matchMedia", {
      writable: true,
      value: vi.fn().mockImplementation(() => ({
        get matches() {
          return darkMatches;
        },
        addEventListener: (_event: string, cb: () => void) => listeners.push(cb),
        removeEventListener: (_event: string, cb: () => void) => {
          const idx = listeners.indexOf(cb);
          if (idx >= 0) listeners.splice(idx, 1);
        },
      })),
    });

    const qc = new QueryClient();
    render(
      <QueryClientProvider client={qc}>
        <App />
      </QueryClientProvider>,
    );

    expect(screen.getByText(/ViEvals — Khung Kỹ Thuật Phase 1/)).toBeInTheDocument();

    const langSelect = screen.getByLabelText("Ngôn ngữ");
    fireEvent.change(langSelect, { target: { value: "en" } });
    expect(screen.getByText(/ViEvals — Phase 1 Technical Scaffold/)).toBeInTheDocument();

    // F07 Revised v2: ONLY system and light options, NO manual dark option
    const themeSelect = screen.getByLabelText("Theme") as HTMLSelectElement;
    const optionValues = Array.from(themeSelect.options).map((o) => o.value);
    expect(optionValues).toEqual(["system", "light"]);
    expect(document.documentElement.dataset.theme).toBe("light");

    // OS switches to dark -> system mode follows OS
    darkMatches = true;
    act(() => {
      for (const cb of listeners) cb();
    });
    expect(document.documentElement.dataset.theme).toBe("dark");

    // Switching explicitly to light overrides OS dark
    fireEvent.change(themeSelect, { target: { value: "light" } });
    expect(document.documentElement.dataset.theme).toBe("light");

    // Legacy "dark" preference migrates cleanly to "system"
    expect(normalizeThemeMode("dark")).toBe("system");
    expect(normalizeThemeMode("light")).toBe("light");
  });

  it("prefers fresh browser CSRF cookie over stale in-memory token for multi-tab safety", () => {
    useAppStore.getState().setCsrfToken("stale_tab_token");
    document.cookie = "vieval_csrf=fresh_rotated_cookie_token; path=/";
    expect(resolveActiveCsrfToken()).toBe("fresh_rotated_cookie_token");
    expect(useAppStore.getState().csrfToken).toBe("fresh_rotated_cookie_token");
  });

  it("normalizes standardized API errors", () => {
    const err = normalizeApiError({
      error: { code: "CSRF_TOKEN_INVALID", message: "Invalid CSRF", correlation_id: "corr_1" },
    });
    expect(err.code).toBe("CSRF_TOKEN_INVALID");
    expect(err.correlationId).toBe("corr_1");
  });
});
