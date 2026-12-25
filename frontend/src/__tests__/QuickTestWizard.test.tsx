import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { apiClient, apiFetch } from "../api/client";
import { QuickTestWizard } from "../components/QuickTestWizard";
import { ToastProvider } from "../components/ui";
import { useAppStore } from "../store/useAppStore";

vi.mock("../api/client", () => ({
  apiClient: {
    GET: vi.fn(),
    POST: vi.fn(),
  },
  apiFetch: vi.fn(),
  normalizeApiError: (e: unknown) => ({
    code: "ERR",
    message: e instanceof Error ? e.message : String(e),
  }),
}));

function renderWizard() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <ToastProvider>
        <QuickTestWizard />
      </ToastProvider>
    </QueryClientProvider>,
  );
}

describe("QuickTestWizard (H02 & H03 real preflight/create/start/evaluation lifecycle)", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    useAppStore.setState({
      locale: "vi",
      activeProjectId: "proj-1",
    });

    vi.mocked(apiClient.GET).mockImplementation((async (url: string) => {
      if (url === "/api/v1/projects/{project_id}/targets") {
        return {
          data: [{ id: "tgt-1", name: "FoodGo Mock", adapter_type: "mock", environment: "dev" }],
        };
      }
      if (url === "/api/v1/targets/{target_id}/versions") {
        return { data: [{ id: "tver-1", version_number: 1 }] };
      }
      if (url === "/api/v1/projects/{project_id}/datasets") {
        return {
          data: [
            {
              id: "ds-1",
              name: "FoodGo UAT 40",
              latest_published_version_id: "dver-1",
            },
          ],
        };
      }
      if (url === "/api/v1/datasets/{dataset_id}/versions") {
        return {
          data: [{ id: "dver-1", version_number: 1, is_immutable: true, case_count: 40 }],
        };
      }
      if (url === "/api/v1/providers") {
        return {
          data: [
            {
              id: "prov-1",
              name: "Mock Judge Provider",
              provider_type: "openai_compatible",
              is_enabled: true,
              selected_model_id: "mock-judge-v1",
              catalog_is_stale: false,
            },
          ],
        };
      }
      if (url === "/api/v1/providers/{provider_id}/models") {
        return {
          data: {
            is_stale: false,
            models: [{ model_id: "mock-judge-v1", display_name: "Mock Judge v1", judge_eligible: true }],
          },
        };
      }
      if (url === "/api/v1/projects/{project_id}/provider-allowlist") {
        return { data: [] };
      }
      if (url === "/api/v1/runs/{run_id}") {
        return {
          data: {
            id: "run-123",
            name: "Smoke Run",
            status: "completed",
            total_cases: 2,
            completed_cases: 2,
            total_turns: 2,
            completed_turns: 2,
            error_turns: 0,
          },
        };
      }
      return { data: [] };
    }) as never);
  });

  it("persists Rule-only EvaluatorProfile (Judge OFF), runs preflight, starts run, and dispatches worker evaluation", async () => {
    const postCalls: Array<{ url: string; body?: unknown }> = [];
    vi.mocked(apiClient.POST).mockImplementation((async (url: string, opts?: { body?: unknown }) => {
      postCalls.push({ url, body: opts?.body });
      if (url === "/api/v1/projects/{project_id}/runs/preflight") {
        return {
          data: {
            can_create: true,
            preflight_token: "pf-tok-001",
            expanded_cases: 2,
            planned_turns: 2,
            cost_classification: "zero_cost",
            manual_fixture_cases: [],
            blocking_issues: [],
            warnings: [],
          },
        };
      }
      if (url === "/api/v1/projects/{project_id}/runs") {
        return {
          data: { id: "run-123", name: "Rule-only Smoke", status: "queued" },
        };
      }
      return { data: {} };
    }) as never);

    const fetchCalls: Array<{ url: string; body?: unknown }> = [];
    vi.mocked(apiFetch).mockImplementation((async (url: string, init?: RequestInit) => {
      const parsedBody = init?.body ? JSON.parse(String(init.body)) : undefined;
      fetchCalls.push({ url, body: parsedBody });
      if (url.endsWith("/evaluators")) {
        return { id: "evprof-1", version_number: 1, config_hash: "hash-rule" };
      }
      if (url.endsWith("/evaluate")) {
        return { evaluation_job_id: "ejob-1", status: "queued" };
      }
      if (url.endsWith("/evaluations")) {
        return {
          run_id: "run-123",
          has_evaluation: true,
          latest_job: {
            id: "ejob-1",
            run_id: "run-123",
            evaluation_attempt_no: 1,
            status: "completed",
            config_hash: "hash-rule",
            judge_enabled: false,
            judge_mode: "off",
            judge_model_id: null,
            same_model_disclosure: false,
            summary: { pass_count: 2, fail_count: 0, not_evaluated_count: 0, pass_rate: 1.0 },
          },
          jobs: [],
          case_results: {},
          turn_results: {},
          criteria_by_turn: {},
          conversation_criteria_by_case: {},
        };
      }
      return {};
    }) as never);

    renderWizard();

    // Auto-selected target -> Step 2 -> Step 3 -> Step 4
    await waitFor(() => expect(screen.getByTestId("wiz-next-step-2")).not.toBeDisabled());
    fireEvent.click(screen.getByTestId("wiz-next-step-2"));
    await waitFor(() => expect(screen.getByTestId("wiz-next-step-3")).not.toBeDisabled());
    fireEvent.click(screen.getByTestId("wiz-next-step-3"));
    fireEvent.click(screen.getByTestId("wiz-next-step-4"));

    fireEvent.click(screen.getByTestId("wizard-start-run-btn"));

    await waitFor(() => expect(screen.getByTestId("wizard-active-run-panel")).toBeInTheDocument());
    await waitFor(() => expect(screen.getByTestId("run-evaluation-summary")).toBeInTheDocument());

    // Verify EvaluatorProfile persisted with Judge OFF
    const evalCreateCall = fetchCalls.find((c) => c.url.endsWith("/evaluators"));
    expect(evalCreateCall).toBeDefined();
    const evCfg = (evalCreateCall?.body as Record<string, unknown>).config as Record<string, unknown>;
    expect(evCfg.judge_enabled).toBe(false);
    expect(evCfg.judge_mode).toBe("off");

    // Verify preflight and run create used real contract + evaluator_profile_refs + preflight_token
    const preflightCall = postCalls.find((c) => c.url.endsWith("/runs/preflight"));
    expect(preflightCall).toBeDefined();
    const pfPolicy = (preflightCall?.body as Record<string, unknown>).policy as Record<string, unknown>;
    expect(pfPolicy.evaluator_profile_refs).toEqual(["evprof-1"]);
    expect(pfPolicy.judge_enabled).toBe(false);

    const runCreateCall = postCalls.find((c) => c.url.endsWith("/runs"));
    expect((runCreateCall?.body as Record<string, unknown>).preflight_token).toBe("pf-tok-001");
    expect((runCreateCall?.body as Record<string, unknown>).auto_start).toBe(true);

    // Verify post-terminal evaluation dispatched to worker (execute_inline: false)
    const evaluateCall = fetchCalls.find((c) => c.url.endsWith("/evaluate"));
    expect(evaluateCall).toBeDefined();
    expect(evaluateCall?.body).toMatchObject({
      evaluator_profile_id: "evprof-1",
      judge_enabled: false,
      judge_mode: "off",
      execute_inline: false,
    });
  });

  it("persists Hybrid rubric, provider, discovered model, links allowlist, and dispatches mock worker evaluation", async () => {
    const postCalls: Array<{ url: string; body?: unknown }> = [];
    vi.mocked(apiClient.POST).mockImplementation((async (url: string, opts?: { body?: unknown }) => {
      postCalls.push({ url, body: opts?.body });
      if (url === "/api/v1/projects/{project_id}/provider-allowlist") {
        return { data: { id: "al-1" } };
      }
      if (url === "/api/v1/projects/{project_id}/runs/preflight") {
        return {
          data: {
            can_create: true,
            preflight_token: "pf-tok-hyb",
            expanded_cases: 2,
            planned_turns: 2,
            cost_classification: "zero_cost",
            manual_fixture_cases: [],
            blocking_issues: [],
            warnings: [],
          },
        };
      }
      if (url === "/api/v1/projects/{project_id}/runs") {
        return { data: { id: "run-123", name: "Hybrid Smoke", status: "running" } };
      }
      return { data: {} };
    }) as never);

    const fetchCalls: Array<{ url: string; body?: unknown }> = [];
    vi.mocked(apiFetch).mockImplementation((async (url: string, init?: RequestInit) => {
      const parsedBody = init?.body ? JSON.parse(String(init.body)) : undefined;
      fetchCalls.push({ url, body: parsedBody });
      if (url.endsWith("/evaluators")) {
        return { id: "evprof-hyb", version_number: 2, config_hash: "hash-hyb" };
      }
      if (url.endsWith("/evaluate")) {
        return { evaluation_job_id: "ejob-hyb", status: "queued" };
      }
      if (url.endsWith("/evaluations")) {
        return {
          run_id: "run-123",
          has_evaluation: true,
          latest_job: {
            id: "ejob-hyb",
            run_id: "run-123",
            evaluation_attempt_no: 1,
            status: "completed",
            config_hash: "hash-hyb",
            judge_enabled: true,
            judge_mode: "mock",
            judge_model_id: "mock-judge-v1",
            same_model_disclosure: false,
            summary: { pass_count: 2, fail_count: 0, not_evaluated_count: 0, pass_rate: 1.0 },
          },
          jobs: [],
          case_results: {},
          turn_results: {},
          criteria_by_turn: {},
          conversation_criteria_by_case: {},
        };
      }
      return {};
    }) as never);

    renderWizard();
    await waitFor(() => expect(screen.getByTestId("wiz-next-step-2")).not.toBeDisabled());
    fireEvent.click(screen.getByTestId("wiz-next-step-2"));
    await waitFor(() => expect(screen.getByTestId("wiz-next-step-3")).not.toBeDisabled());
    fireEvent.click(screen.getByTestId("wiz-next-step-3"));

    // Select Hybrid mode, set custom rubric, select discovered provider
    fireEvent.click(screen.getByTestId("wizard-eval-hybrid"));
    fireEvent.change(screen.getByTestId("wiz-rubric-input"), {
      target: { value: "Custom FoodGo rubric for hybrid evaluation" },
    });
    fireEvent.change(screen.getByTestId("wiz-provider-select"), {
      target: { value: "prov-1" },
    });
    await waitFor(() =>
      expect((screen.getByTestId("wiz-model-select") as HTMLSelectElement).value).toBe(
        "mock-judge-v1",
      ),
    );

    fireEvent.click(screen.getByTestId("wiz-next-step-4"));
    fireEvent.click(screen.getByTestId("wizard-start-run-btn"));

    await waitFor(() => expect(screen.getByTestId("run-evaluation-summary")).toBeInTheDocument());

    // Provider auto-linked to project allowlist
    expect(postCalls.some((c) => c.url.endsWith("/provider-allowlist"))).toBe(true);

    // EvaluatorProfile has rubric + provider + model + both deterministic and llm_judge criteria
    const evalCreateCall = fetchCalls.find((c) => c.url.endsWith("/evaluators"));
    const evCfg = (evalCreateCall?.body as Record<string, unknown>).config as Record<string, unknown>;
    expect(evCfg.judge_enabled).toBe(true);
    expect(evCfg.judge_mode).toBe("mock");
    expect(evCfg.judge_provider_profile_id).toBe("prov-1");
    expect(evCfg.judge_model_id).toBe("mock-judge-v1");
    const criteria = evCfg.criteria as Array<Record<string, unknown>>;
    expect(criteria.some((c) => c.evaluator_type === "regex")).toBe(true);
    const judgeCrit = criteria.find((c) => c.evaluator_type === "llm_judge");
    expect((judgeCrit?.config as Record<string, unknown>)?.rubric).toBe(
      "Custom FoodGo rubric for hybrid evaluation",
    );

    // Worker evaluation dispatched with mock judge
    const evaluateCall = fetchCalls.find((c) => c.url.endsWith("/evaluate"));
    expect(evaluateCall?.body).toMatchObject({
      evaluator_profile_id: "evprof-hyb",
      judge_enabled: true,
      judge_mode: "mock",
      judge_provider_profile_id: "prov-1",
      judge_model_id: "mock-judge-v1",
      execute_inline: false,
    });
  });

  it("never creates run or toasts started when preflight blocks creation", async () => {
    const postCalls: string[] = [];
    vi.mocked(apiClient.POST).mockImplementation((async (url: string) => {
      postCalls.push(url);
      if (url === "/api/v1/projects/{project_id}/runs/preflight") {
        return {
          data: {
            can_create: false,
            preflight_token: null,
            expanded_cases: 1,
            planned_turns: 1,
            cost_classification: "unknown",
            manual_fixture_cases: ["CASE-1"],
            blocking_issues: [
              { code: "MANUAL_FIXTURE_ACK_REQUIRED", message: "Manual fixture ack required." },
            ],
            warnings: [],
          },
        };
      }
      return { data: {} };
    }) as never);

    vi.mocked(apiFetch).mockResolvedValue({
      id: "evprof-blocked",
      version_number: 1,
      config_hash: "h",
    });

    renderWizard();
    await waitFor(() => expect(screen.getByTestId("wiz-next-step-2")).not.toBeDisabled());
    fireEvent.click(screen.getByTestId("wiz-next-step-2"));
    await waitFor(() => expect(screen.getByTestId("wiz-next-step-3")).not.toBeDisabled());
    fireEvent.click(screen.getByTestId("wiz-next-step-3"));
    fireEvent.click(screen.getByTestId("wiz-next-step-4"));

    fireEvent.click(screen.getByTestId("wizard-start-run-btn"));

    await waitFor(() =>
      expect(screen.getAllByText(/MANUAL_FIXTURE_ACK_REQUIRED/i).length).toBeGreaterThan(0),
    );
    expect(postCalls.includes("/api/v1/projects/{project_id}/runs")).toBe(false);
    expect(screen.queryByTestId("wizard-active-run-panel")).not.toBeInTheDocument();
  });
});
