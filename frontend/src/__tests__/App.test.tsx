import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { App } from "../App";
import { normalizeApiError } from "../api/client";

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

describe("Phase 1 Frontend Foundation Scaffold", () => {
  it("defaults to Vietnamese and switches to English and Dark theme", () => {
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

    const themeSelect = screen.getByLabelText("Theme");
    fireEvent.change(themeSelect, { target: { value: "dark" } });
    expect(document.documentElement.dataset.theme).toBe("dark");
  });

  it("normalizes standardized API errors", () => {
    const err = normalizeApiError({
      error: { code: "CSRF_TOKEN_INVALID", message: "Invalid CSRF", correlation_id: "corr_1" },
    });
    expect(err.code).toBe("CSRF_TOKEN_INVALID");
    expect(err.correlationId).toBe("corr_1");
  });
});
