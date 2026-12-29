import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { QuickTestWizard } from "../components/QuickTestWizard";
import { EvaluationConfigModal } from "../components/evaluations/EvaluationPanels";
import { ToastProvider } from "../components/ui";
import { useAppStore } from "../store/useAppStore";

const mockApiFetch = vi.fn();
const mockApiGet = vi.fn();
const mockApiPost = vi.fn();

vi.mock("../api/client", () => ({
  apiFetch: (...args: unknown[]) => mockApiFetch(...args),
  apiClient: {
    GET: (...args: unknown[]) => mockApiGet(...args),
    POST: (...args: unknown[]) => mockApiPost(...args),
  },
  normalizeApiError: (e: unknown) => ({
    code: "API_ERROR",
    message: e instanceof Error ? e.message : String(e ?? "error"),
  }),
}));

function renderModal(onEvaluated = vi.fn()) {
  const qc = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={qc}>
      <EvaluationConfigModal
        open={true}
        onOpenChange={vi.fn()}
        runId="run-uat-11"
        projectId="proj-foodgo"
        locale="vi"
        onEvaluated={onEvaluated}
      />
    </QueryClientProvider>,
  );
}

describe("BUG-020 P1: EvaluationConfigModal & QuickTestWizard Judge Model, Allowlist & Mode Restoration", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    useAppStore.setState({
      activeProjectId: "proj-foodgo",
      locale: "vi",
    });
  });

  it("loads judge-eligible models from /api/v1/providers/{id}/models, pre-fills selected_model_id, requires Live cost consent, and submits", async () => {
    const onEvaluated = vi.fn();
    mockApiFetch.mockImplementation(async (url: string, init?: RequestInit) => {
      if (url === "/api/v1/projects/proj-foodgo/evaluators/templates") return { templates: [] };
      if (url === "/api/v1/projects/proj-foodgo/evaluators") return { evaluators: [] };
      if (url === "/api/v1/providers") {
        // Real backend /api/v1/providers schema NEVER embeds discovered_models
        return [
          {
            id: "prov-foodgo",
            name: "FoodGo Judge",
            provider_type: "openai_compatible",
            is_enabled: true,
            selected_model_id: "gemini-3.1-flash-lite",
          },
        ];
      }
      if (url === "/api/v1/projects/proj-foodgo/provider-allowlist") {
        return [
          {
            provider_profile_id: "prov-foodgo",
            allowed_model_ids: ["gemini-3.1-flash-lite", "gemini-3.1-pro"],
          },
        ];
      }
      if (url === "/api/v1/providers/prov-foodgo/models") {
        return {
          provider_profile_id: "prov-foodgo",
          status: "ok",
          is_stale: false,
          provenance: "local_authorized",
          models: [
            { model_id: "gemini-3.1-flash-lite", display_name: "Gemini 3.1 Flash Lite", judge_eligible: true },
            { model_id: "gemini-3.1-pro", display_name: "Gemini 3.1 Pro", judge_eligible: true },
            { model_id: "text-embedding-004", display_name: "Embedding", judge_eligible: false },
          ],
        };
      }
      if (url === "/api/v1/runs/run-uat-11/evaluate" && init?.method === "POST") {
        return { id: "eval-job-1", status: "completed" };
      }
      return {};
    });

    renderModal(onEvaluated);

    fireEvent.click(screen.getByText("Kết hợp AI giám khảo"));
    fireEvent.click(await screen.findByTestId("eval-judge-provider-select"));
    fireEvent.click(await screen.findByText("FoodGo Judge"));

    const modelSelect = await screen.findByTestId("eval-judge-model-select");
    await waitFor(() => {
      expect(modelSelect).toHaveTextContent("gemini-3.1-flash-lite");
    });

    // Switch to another eligible model; non-eligible excluded
    fireEvent.click(modelSelect);
    expect(await screen.findByText("gemini-3.1-pro")).toBeInTheDocument();
    expect(screen.queryByText("text-embedding-004")).not.toBeInTheDocument();
    fireEvent.click(screen.getByText("gemini-3.1-pro"));

    await waitFor(() => {
      expect(modelSelect).toHaveTextContent("gemini-3.1-pro");
    });

    // Live cost consent MUST be acknowledged before submit is enabled
    const submitBtn = screen.getByTestId("submit-evaluate-run-btn");
    expect(submitBtn).toBeDisabled();
    fireEvent.click(screen.getByTestId("eval-live-fee-ack"));
    expect(submitBtn).not.toBeDisabled();

    fireEvent.click(submitBtn);
    await waitFor(() => {
      expect(onEvaluated).toHaveBeenCalledTimes(1);
    });
    const evalCall = mockApiFetch.mock.calls.find(
      (c) => c[0] === "/api/v1/runs/run-uat-11/evaluate",
    );
    const sentBody = JSON.parse(String((evalCall?.[1] as RequestInit).body));
    expect(sentBody.judge_mode).toBe("live");
    expect(sentBody.judge_provider_profile_id).toBe("prov-foodgo");
    expect(sentBody.judge_model_id).toBe("gemini-3.1-pro");
    expect(sentBody.fee_warning_acknowledged).toBe(true);
  });

  it("restores saved Mock profile without switching to Live, and warns on invalid saved model without silent fallback", async () => {
    const onEvaluated = vi.fn();
    mockApiFetch.mockImplementation(async (url: string, init?: RequestInit) => {
      if (url === "/api/v1/projects/proj-foodgo/evaluators/templates") return { templates: [] };
      if (url === "/api/v1/projects/proj-foodgo/evaluators") {
        return {
          evaluators: [
            {
              id: "prof-off",
              name: "Profile Rules Only",
              version_number: 1,
              config: { judge_enabled: false, judge_mode: "off", criteria: [] },
            },
            {
              id: "prof-mock",
              name: "Profile Mock Judge",
              version_number: 1,
              config: {
                judge_enabled: true,
                judge_mode: "mock",
                judge_provider_profile_id: "prov-foodgo",
                judge_model_id: "gemini-3.1-flash-lite",
                criteria: [],
              },
            },
            {
              id: "prof-invalid-model",
              name: "Profile Disallowed Model",
              version_number: 1,
              config: {
                judge_enabled: true,
                judge_mode: "live",
                judge_provider_profile_id: "prov-foodgo",
                judge_model_id: "removed-model-999",
                criteria: [],
              },
            },
          ],
        };
      }
      if (url === "/api/v1/providers") {
        return [
          {
            id: "prov-foodgo",
            name: "FoodGo Judge",
            provider_type: "openai_compatible",
            is_enabled: true,
            selected_model_id: "gemini-3.1-flash-lite",
          },
        ];
      }
      if (url === "/api/v1/projects/proj-foodgo/provider-allowlist") {
        return [
          {
            provider_profile_id: "prov-foodgo",
            allowed_model_ids: ["gemini-3.1-flash-lite"],
          },
        ];
      }
      if (url === "/api/v1/providers/prov-foodgo/models") {
        return {
          provider_profile_id: "prov-foodgo",
          status: "ok",
          is_stale: false,
          models: [{ model_id: "gemini-3.1-flash-lite", judge_eligible: true }],
        };
      }
      if (url === "/api/v1/runs/run-uat-11/evaluate" && init?.method === "POST") {
        return { id: "eval-job-mock", status: "completed" };
      }
      return {};
    });

    renderModal(onEvaluated);

    // 1. Apply saved Mock profile -> stays in Mock mode (never silently switches to Live)
    const profileTrigger = screen.getByLabelText("Bộ tiêu chí đã lưu");
    fireEvent.click(profileTrigger);
    fireEvent.click(await screen.findByText(/Profile Mock Judge/));

    expect(await screen.findByTestId("eval-mock-mode-badge")).toBeInTheDocument();
    expect(screen.queryByTestId("eval-live-fee-ack")).not.toBeInTheDocument();
    await waitFor(() => {
      expect(screen.getByTestId("eval-judge-model-select")).toHaveTextContent(
        "gemini-3.1-flash-lite",
      );
    });

    // Submit Mock profile -> sends judge_mode="mock", fee_warning_acknowledged=false
    fireEvent.click(screen.getByTestId("submit-evaluate-run-btn"));
    await waitFor(() => expect(onEvaluated).toHaveBeenCalledTimes(1));
    const mockCall = mockApiFetch.mock.calls.find(
      (c) => c[0] === "/api/v1/runs/run-uat-11/evaluate",
    );
    const mockBody = JSON.parse(String((mockCall?.[1] as RequestInit).body));
    expect(mockBody.judge_mode).toBe("mock");
    expect(mockBody.fee_warning_acknowledged).toBe(false);

    // 2. Apply saved Live profile with invalid/disallowed model -> warns explicitly, NO silent fallback
    fireEvent.click(profileTrigger);
    fireEvent.click(await screen.findByText(/Profile Disallowed Model/));

    expect(await screen.findByTestId("judge-invalid-saved-model-hint")).toHaveTextContent(
      "removed-model-999",
    );
    expect(screen.getByTestId("submit-evaluate-run-btn")).toBeDisabled();

    // 3. Apply saved OFF profile -> returns cleanly to OFF mode
    fireEvent.click(profileTrigger);
    fireEvent.click(await screen.findByText(/Profile Rules Only/));
    await waitFor(() => {
      expect(screen.queryByTestId("eval-judge-provider-select")).not.toBeInTheDocument();
    });
  });

  it("blocks unlinked provider, stale catalog, and discovery error with clear Vietnamese guidance", async () => {
    let scenario: "unlinked" | "stale" | "error" = "unlinked";
    mockApiFetch.mockImplementation(async (url: string) => {
      if (url === "/api/v1/projects/proj-foodgo/evaluators/templates") return { templates: [] };
      if (url === "/api/v1/projects/proj-foodgo/evaluators") return { evaluators: [] };
      if (url === "/api/v1/providers") {
        return [
          {
            id: "prov-1",
            name: "Provider Test",
            provider_type: "deepseek",
            is_enabled: true,
            selected_model_id: "deepseek-chat",
          },
        ];
      }
      if (url === "/api/v1/projects/proj-foodgo/provider-allowlist") {
        return scenario === "unlinked"
          ? []
          : [{ provider_profile_id: "prov-1", allowed_model_ids: null }];
      }
      if (url === "/api/v1/providers/prov-1/models") {
        if (scenario === "error") throw new Error("Network failure");
        return {
          provider_profile_id: "prov-1",
          status: scenario === "stale" ? "stale" : "ok",
          is_stale: scenario === "stale",
          models: [{ model_id: "deepseek-chat", judge_eligible: true }],
        };
      }
      return {};
    });

    // Unlinked
    const r1 = renderModal();
    fireEvent.click(screen.getByText("Kết hợp AI giám khảo"));
    fireEvent.click(await screen.findByTestId("eval-judge-provider-select"));
    fireEvent.click(await screen.findByText("Provider Test"));
    expect(await screen.findByTestId("judge-provider-unlinked-hint")).toBeInTheDocument();
    expect(screen.getByTestId("submit-evaluate-run-btn")).toBeDisabled();
    r1.unmount();

    // Stale
    scenario = "stale";
    const r2 = renderModal();
    fireEvent.click(screen.getByText("Kết hợp AI giám khảo"));
    fireEvent.click(await screen.findByTestId("eval-judge-provider-select"));
    fireEvent.click(await screen.findByText("Provider Test"));
    expect(await screen.findByTestId("judge-catalog-stale-hint")).toBeInTheDocument();
    expect(screen.getByTestId("submit-evaluate-run-btn")).toBeDisabled();
    r2.unmount();

    // Error
    scenario = "error";
    renderModal();
    fireEvent.click(screen.getByText("Kết hợp AI giám khảo"));
    fireEvent.click(await screen.findByTestId("eval-judge-provider-select"));
    fireEvent.click(await screen.findByText("Provider Test"));
    expect(await screen.findByTestId("judge-model-error-hint")).toBeInTheDocument();
    expect(screen.getByTestId("submit-evaluate-run-btn")).toBeDisabled();
  });

  it("QuickTestWizard enforces project allowlist allowed_model_ids and shows stale/error hints", async () => {
    let staleFlag = false;
    mockApiGet.mockImplementation(async (path: string) => {
      if (path === "/api/v1/projects") {
        return { data: [{ id: "proj-foodgo", name: "FoodGo" }], error: undefined };
      }
      if (path === "/api/v1/projects/{project_id}/targets") {
        return {
          data: [{ id: "tgt-1", name: "FoodGo Bot", adapter_type: "rest", latest_version_number: 1 }],
          error: undefined,
        };
      }
      if (path === "/api/v1/targets/{target_id}/versions") {
        return { data: [{ id: "tv-1", version_number: 1 }], error: undefined };
      }
      if (path === "/api/v1/projects/{project_id}/datasets") {
        return {
          data: [{ id: "ds-1", name: "FoodGo DS", latest_published_version_id: "dv-1" }],
          error: undefined,
        };
      }
      if (path === "/api/v1/datasets/{dataset_id}/versions") {
        return {
          data: [{ id: "dv-1", version_number: 1, is_immutable: true, case_count: 10 }],
          error: undefined,
        };
      }
      if (path === "/api/v1/providers") {
        return {
          data: [
            {
              id: "prov-foodgo",
              name: "FoodGo Judge",
              provider_type: "openai_compatible",
              is_enabled: true,
              selected_model_id: "gemini-3.1-flash-lite",
            },
          ],
          error: undefined,
        };
      }
      if (path === "/api/v1/projects/{project_id}/provider-allowlist") {
        return {
          data: [
            {
              provider_profile_id: "prov-foodgo",
              allowed_model_ids: ["gemini-3.1-flash-lite"],
            },
          ],
          error: undefined,
        };
      }
      if (path === "/api/v1/providers/{provider_id}/models") {
        return {
          data: {
            provider_profile_id: "prov-foodgo",
            status: staleFlag ? "stale" : "ok",
            is_stale: staleFlag,
            models: [
              { model_id: "gemini-3.1-flash-lite", judge_eligible: true },
              { model_id: "gemini-3.1-pro", judge_eligible: true },
            ],
          },
          error: undefined,
        };
      }
      return { data: [], error: undefined };
    });

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const view = render(
      <QueryClientProvider client={qc}>
        <ToastProvider>
          <QuickTestWizard />
        </ToastProvider>
      </QueryClientProvider>,
    );

    // Advance Steps 1 -> 2 -> 3
    const next2 = await screen.findByTestId("wiz-next-step-2");
    await waitFor(() => expect(next2).not.toBeDisabled());
    fireEvent.click(next2);
    const next3 = await screen.findByTestId("wiz-next-step-3");
    await waitFor(() => expect(next3).not.toBeDisabled());
    fireEvent.click(next3);
    fireEvent.click(await screen.findByText("Kết hợp quy tắc và AI"));

    const provSel = await screen.findByTestId("wiz-provider-select");
    fireEvent.change(provSel, { target: { value: "prov-foodgo" } });

    const modelSel = (await screen.findByTestId("wiz-model-select")) as HTMLSelectElement;
    await waitFor(() => {
      const opts = Array.from(modelSel.options).map((o) => o.value);
      expect(opts).toContain("gemini-3.1-flash-lite");
      expect(opts).not.toContain("gemini-3.1-pro");
    });

    // Stale state hides models and shows stale hint
    staleFlag = true;
    await qc.invalidateQueries({ queryKey: ["provider-models", "prov-foodgo"] });
    expect(await screen.findByTestId("wiz-catalog-stale-hint")).toBeInTheDocument();
    expect(modelSel).toBeDisabled();
    view.unmount();
  });
});
