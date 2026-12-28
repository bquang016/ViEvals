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
  useAppStore.getState().resetWorkspace();
  useAppStore.setState({ locale: "vi", theme: "system", sidebarCollapsed: false });
  window.localStorage.clear();
  document.cookie = "vieval_csrf=; expires=Thu, 01 Jan 1970 00:00:00 GMT; path=/";
  vi.restoreAllMocks();
});

describe("Phase 2 Official DR-05 Frontend UI", () => {
  it("renders Productboard-inspired local login in Vietnamese, supports only Light/System, and follows OS change", () => {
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

    expect(screen.getByText(/Đăng nhập vào workspace/)).toBeInTheDocument();

    const langSelect = screen.getByLabelText("Ngôn ngữ");
    fireEvent.change(langSelect, { target: { value: "en" } });
    expect(screen.getByText(/Sign in to your workspace/)).toBeInTheDocument();

    // Only system & light options, NO manual dark option (ADD-UX02-V2)
    const themeSelect = screen.getByLabelText("Theme") as HTMLSelectElement;
    const optionValues = Array.from(themeSelect.options).map((o) => o.value);
    expect(optionValues).toEqual(["system", "light"]);
    expect(document.documentElement.dataset.theme).toBe("light");

    darkMatches = true;
    act(() => {
      for (const cb of listeners) cb();
    });
    expect(document.documentElement.dataset.theme).toBe("dark");

    fireEvent.change(themeSelect, { target: { value: "light" } });
    expect(document.documentElement.dataset.theme).toBe("light");

    expect(normalizeThemeMode("dark")).toBe("system");
    expect(normalizeThemeMode("light")).toBe("light");
  });

  it("manages collapsible sidebar and IDE workspace tabs in Zustand store", () => {
    const store = useAppStore.getState();
    expect(store.sidebarCollapsed).toBe(false);
    store.toggleSidebar();
    expect(useAppStore.getState().sidebarCollapsed).toBe(true);

    store.setActiveSection("projects");
    expect(useAppStore.getState().activeSection).toBe("projects");
    expect(useAppStore.getState().tabs).toEqual([]);

    store.openTab({
      id: "p:proj-1:runs:run-1",
      kind: "runs",
      titleKey: "navRuns",
      label: "Run 1",
      projectId: "proj-1",
      resourceId: "run-1",
      closable: true,
    });
    expect(useAppStore.getState().tabs.map((t) => t.id)).toEqual(["p:proj-1:runs:run-1"]);
    expect(useAppStore.getState().activeTabId).toBe("p:proj-1:runs:run-1");

    store.closeTab("p:proj-1:runs:run-1");
    expect(useAppStore.getState().tabs).toEqual([]);
    expect(useAppStore.getState().activeTabId).toBeNull();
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
