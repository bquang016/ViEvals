import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { EvaluationConfigModal } from "../components/evaluations/EvaluationPanels";

const mockApiFetch = vi.fn();

vi.mock("../api/client", () => ({
  apiFetch: (...args: unknown[]) => mockApiFetch(...args),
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

describe("BUG-020 P1: RunEvaluationModal Shared Provider -> Model dropdown & allowlist", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("loads judge-eligible models from /api/v1/providers/{id}/models, pre-fills selected_model_id, allows switching, and submits evaluation", async () => {
    const onEvaluated = vi.fn();
    mockApiFetch.mockImplementation(async (url: string, init?: RequestInit) => {
      if (url === "/api/v1/projects/proj-foodgo/evaluators/templates") {
        return { templates: [] };
      }
      if (url === "/api/v1/projects/proj-foodgo/evaluators") {
        return { evaluators: [] };
      }
      if (url === "/api/v1/providers") {
        // Real backend /api/v1/providers schema NEVER returns discovered_models!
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

    // Switch to Rules + AI Judge
    fireEvent.click(screen.getByText("Kết hợp AI giám khảo"));

    // Select Shared Provider
    const provSelect = await screen.findByTestId("eval-judge-provider-select");
    fireEvent.click(provSelect);
    fireEvent.click(await screen.findByText("FoodGo Judge"));

    // Verify applied model (gemini-3.1-flash-lite) is auto-filled in the Model dropdown
    const modelSelect = await screen.findByTestId("eval-judge-model-select");
    await waitFor(() => {
      expect(modelSelect).toHaveTextContent("gemini-3.1-flash-lite");
    });

    // Open model dropdown: verify eligible models present & non-eligible excluded, switch to gemini-3.1-pro
    fireEvent.click(modelSelect);
    expect(await screen.findByText("gemini-3.1-pro")).toBeInTheDocument();
    expect(screen.queryByText("text-embedding-004")).not.toBeInTheDocument();
    fireEvent.click(screen.getByText("gemini-3.1-pro"));

    await waitFor(() => {
      expect(modelSelect).toHaveTextContent("gemini-3.1-pro");
    });

    // Submit evaluation & verify payload carries selected provider + model
    const submitBtn = screen.getByTestId("submit-evaluate-run-btn");
    expect(submitBtn).not.toBeDisabled();
    fireEvent.click(submitBtn);

    await waitFor(() => {
      expect(onEvaluated).toHaveBeenCalledTimes(1);
    });
    const evalCall = mockApiFetch.mock.calls.find(
      (c) => c[0] === "/api/v1/runs/run-uat-11/evaluate",
    );
    expect(evalCall).toBeDefined();
    const sentBody = JSON.parse(String((evalCall?.[1] as RequestInit).body));
    expect(sentBody.judge_provider_profile_id).toBe("prov-foodgo");
    expect(sentBody.judge_model_id).toBe("gemini-3.1-pro");
  });

  it("blocks unlinked provider with clear Vietnamese guidance and disabled submit", async () => {
    mockApiFetch.mockImplementation(async (url: string) => {
      if (url === "/api/v1/projects/proj-foodgo/evaluators/templates") return { templates: [] };
      if (url === "/api/v1/projects/proj-foodgo/evaluators") return { evaluators: [] };
      if (url === "/api/v1/providers") {
        return [
          {
            id: "prov-unlinked",
            name: "Unlinked Provider",
            provider_type: "deepseek",
            is_enabled: true,
            selected_model_id: "deepseek-chat",
          },
        ];
      }
      if (url === "/api/v1/projects/proj-foodgo/provider-allowlist") return [];
      if (url === "/api/v1/providers/prov-unlinked/models") {
        return {
          provider_profile_id: "prov-unlinked",
          status: "ok",
          is_stale: false,
          models: [{ model_id: "deepseek-chat", judge_eligible: true }],
        };
      }
      return {};
    });

    renderModal();
    fireEvent.click(screen.getByText("Kết hợp AI giám khảo"));
    fireEvent.click(await screen.findByTestId("eval-judge-provider-select"));
    fireEvent.click(await screen.findByText("Unlinked Provider"));

    expect(await screen.findByTestId("judge-provider-unlinked-hint")).toHaveTextContent(
      "chưa được gắn vào dự án hiện tại",
    );
    expect(screen.getByTestId("submit-evaluate-run-btn")).toBeDisabled();
  });

  it("shows Vietnamese stale warning and refresh action when catalog is stale", async () => {
    mockApiFetch.mockImplementation(async (url: string) => {
      if (url === "/api/v1/projects/proj-foodgo/evaluators/templates") return { templates: [] };
      if (url === "/api/v1/projects/proj-foodgo/evaluators") return { evaluators: [] };
      if (url === "/api/v1/providers") {
        return [
          {
            id: "prov-stale",
            name: "Stale Provider",
            provider_type: "deepseek",
            is_enabled: true,
            selected_model_id: "deepseek-chat",
          },
        ];
      }
      if (url === "/api/v1/projects/proj-foodgo/provider-allowlist") {
        return [{ provider_profile_id: "prov-stale", allowed_model_ids: null }];
      }
      if (url === "/api/v1/providers/prov-stale/models") {
        return {
          provider_profile_id: "prov-stale",
          status: "stale",
          is_stale: true,
          models: [{ model_id: "deepseek-chat", judge_eligible: true }],
        };
      }
      return {};
    });

    renderModal();
    fireEvent.click(screen.getByText("Kết hợp AI giám khảo"));
    fireEvent.click(await screen.findByTestId("eval-judge-provider-select"));
    fireEvent.click(await screen.findByText("Stale Provider"));

    expect(await screen.findByTestId("judge-catalog-stale-hint")).toHaveTextContent("stale");
    expect(screen.getByTestId("eval-refresh-models-btn")).toBeInTheDocument();
    expect(screen.getByTestId("submit-evaluate-run-btn")).toBeDisabled();
  });

  it("shows clear Vietnamese error when model catalog discovery fails", async () => {
    mockApiFetch.mockImplementation(async (url: string) => {
      if (url === "/api/v1/projects/proj-foodgo/evaluators/templates") return { templates: [] };
      if (url === "/api/v1/projects/proj-foodgo/evaluators") return { evaluators: [] };
      if (url === "/api/v1/providers") {
        return [
          {
            id: "prov-err",
            name: "Broken Provider",
            provider_type: "deepseek",
            is_enabled: true,
            selected_model_id: null,
          },
        ];
      }
      if (url === "/api/v1/projects/proj-foodgo/provider-allowlist") {
        return [{ provider_profile_id: "prov-err", allowed_model_ids: null }];
      }
      if (url === "/api/v1/providers/prov-err/models") {
        throw new Error("Network failure");
      }
      return {};
    });

    renderModal();
    fireEvent.click(screen.getByText("Kết hợp AI giám khảo"));
    fireEvent.click(await screen.findByTestId("eval-judge-provider-select"));
    fireEvent.click(await screen.findByText("Broken Provider"));

    expect(await screen.findByTestId("judge-model-error-hint")).toHaveTextContent(
      "Không tải được danh mục mô hình",
    );
    expect(screen.getByTestId("submit-evaluate-run-btn")).toBeDisabled();
  });
});
