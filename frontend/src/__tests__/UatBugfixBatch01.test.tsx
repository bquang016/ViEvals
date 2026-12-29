import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ProvidersView } from "../components/ProvidersView";
import { RunsView } from "../components/RunsView";
import { TargetsView } from "../components/TargetsView";
import { ImportWizardModal } from "../components/datasets/ImportWizardModal";
import { ToastProvider } from "../components/ui";
import { useAppStore } from "../store/useAppStore";

const mockGet = vi.fn();
const mockPost = vi.fn();
const mockPatch = vi.fn();

vi.mock("../api/client", () => ({
  apiClient: {
    GET: (...args: unknown[]) => mockGet(...args),
    POST: (...args: unknown[]) => mockPost(...args),
    PATCH: (...args: unknown[]) => mockPatch(...args),
  },
  normalizeApiError: (e: unknown) => {
    if (e && typeof e === "object" && "code" in e && "message" in e) {
      return e as { code: string; message: string };
    }
    return { code: "API_ERROR", message: String(e ?? "error") };
  },
}));

function renderWithProviders(ui: React.ReactNode) {
  const qc = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={qc}>
      <ToastProvider>{ui}</ToastProvider>
    </QueryClientProvider>,
  );
}

describe("VIEVALS-UAT-BUGFIX-BATCH-01 Regression Tests", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    useAppStore.setState({
      activeProjectId: "proj-1",
      locale: "vi",
    });
  });

  it("BUG-001/002/003/004: TargetsView shows trace config button & readable connection test feedback", async () => {
    mockGet.mockImplementation(async (path: string) => {
      if (path === "/api/v1/projects/{project_id}/targets") {
        return {
          data: [
            {
              id: "tgt-1",
              project_id: "proj-1",
              name: "FoodGo Langflow",
              description: "",
              target_type: "chatbot",
              adapter_type: "langflow",
              environment: "test",
              allow_production_run: false,
              latest_version_number: 1,
              created_at: "2026-12-29T00:00:00Z",
              updated_at: "2026-12-29T00:00:00Z",
            },
          ],
          error: undefined,
        };
      }
      if (path === "/api/v1/targets/{target_id}/versions") {
        return {
          data: [
            {
              id: "tv-1",
              target_id: "tgt-1",
              version_number: 1,
              config_hash: "abcdef1234567890abcdef",
              config: { base_url: "http://bad-host", flow_id: "f1" },
              created_at: "2026-12-29T00:00:00Z",
            },
          ],
          error: undefined,
        };
      }
      return { data: [], error: undefined };
    });

    mockPost.mockResolvedValueOnce({
      data: {
        status: "unreachable",
        latency_ms: 12,
        provenance: "local_authorized",
        error_code: "NETWORK_OR_UNKNOWN_ERROR",
        error_message: "getaddrinfo failed",
      },
      error: undefined,
    });

    renderWithProviders(<TargetsView />);

    expect(await screen.findByTestId("open-target-trace-config")).toBeInTheDocument();
    fireEvent.click(await screen.findByText("FoodGo Langflow"));
    const testBtn = await screen.findByTestId("test-conn-v1");
    fireEvent.click(testBtn);

    const feedback = await screen.findByTestId("target-conn-feedback");
    expect(feedback).toHaveTextContent("Kết nối Target thất bại");
    expect(feedback).toHaveTextContent("URL không hợp lệ hoặc lỗi mạng");
  });

  it("BUG-005/006/007/008/009: ProvidersView shows localized stale status, inline Edit, and discovery summary", async () => {
    mockGet.mockImplementation(async (path: string) => {
      if (path === "/api/v1/providers") {
        return {
          data: [
            {
              id: "prov-1",
              name: "DeepSeek Prod",
              provider_type: "deepseek",
              base_url: "https://api.deepseek.com",
              secret_source: "encrypted_db",
              masked_key_preview: "sk-****1234",
              is_enabled: true,
              data_classification: "local_only",
              selected_model_id: "deepseek-chat",
              selected_model_verification: "discovered",
              last_health_status: "stale",
              key_version: 1,
              created_at: "2026-12-29T00:00:00Z",
              updated_at: "2026-12-29T00:00:00Z",
            },
          ],
          error: undefined,
        };
      }
      if (path === "/api/v1/providers/{provider_id}/models") {
        return { data: { models: [], is_stale: true, provenance: "live" }, error: undefined };
      }
      if (path === "/api/v1/providers/{provider_id}/health-checks") {
        return { data: [], error: undefined };
      }
      if (path === "/api/v1/projects/{project_id}/provider-allowlist") {
        return { data: [], error: undefined };
      }
      return { data: [], error: undefined };
    });

    mockPost.mockResolvedValueOnce({
      data: {
        status: "ok",
        models: [
          { model_id: "deepseek-chat", display_name: "DeepSeek Chat", judge_eligible: true },
        ],
      },
      error: undefined,
    });

    renderWithProviders(<ProvidersView />);

    expect(await screen.findByText("Danh mục cũ (cần làm mới)")).toBeInTheDocument();
    expect(screen.getByText("Đã chọn (chưa thử gọi)")).toBeInTheDocument();

    fireEvent.click(screen.getByText("DeepSeek Prod"));
    expect(await screen.findByTestId("edit-provider-inline-btn")).toBeInTheDocument();

    fireEvent.click(screen.getByTestId("refresh-models-btn"));
    const summary = await screen.findByTestId("provider-discovery-summary");
    expect(summary).toHaveTextContent("DeepSeek Prod");
    expect(summary).toHaveTextContent("1 model (1 Judge)");
  });

  it("BUG-012: ImportWizardModal blocks unsupported file extension with explicit error and zero preview calls", async () => {
    const onRunPreview = vi.fn();
    renderWithProviders(
      <ImportWizardModal
        open={true}
        onOpenChange={vi.fn()}
        apiBase="http://localhost:8100"
        locale="vi"
        rules={[]}
        personas={[]}
        fixtures={[]}
        preview={null}
        isPreviewing={false}
        isCommitting={false}
        onRunPreview={onRunPreview}
        onConfirmCommit={vi.fn()}
      />,
    );

    const fileInput = screen.getByTestId("import-file-input") as HTMLInputElement;
    const badFile = new File(["not excel"], "notes.pdf", { type: "application/pdf" });
    fireEvent.change(fileInput, { target: { files: [badFile] } });

    const err = await screen.findByTestId("import-file-error");
    expect(err).toHaveTextContent("không được hỗ trợ");
    expect(onRunPreview).not.toHaveBeenCalled();
  });

  it("BUG-017 P1: RunsView never renders 'Đã nhận phản hồi' when completed_turns < total_turns", async () => {
    mockGet.mockImplementation(async (path: string) => {
      if (path === "/api/v1/projects/{project_id}/runs") {
        return {
          data: {
            items: [
              {
                id: "run-mt",
                project_id: "proj-1",
                parent_run_id: null,
                name: "Live Multi-Turn",
                run_mode: "live",
                status: "running",
                dataset_version_id: "dv-1",
                target_version_id: "tv-1",
                suite_id: null,
                snapshot_hash: "1234567890abcdef",
                judge_enabled: false,
                unknown_cost_opt_in: true,
                concurrency_limit: 2,
                request_timeout_sec: 30,
                max_safe_retries: 1,
                repeats: 1,
                total_cases: 1,
                total_turns: 3,
                completed_cases: 0,
                completed_turns: 2,
                error_turns: 0,
                blocked_turns: 0,
                uncertain_turns: 0,
                cancelled_turns: 0,
                last_event_seq: 4,
                started_at: "2026-12-29T00:00:00Z",
                completed_at: null,
                created_at: "2026-12-29T00:00:00Z",
                updated_at: "2026-12-29T00:00:05Z",
              },
            ],
            total: 1,
            page: 1,
            page_size: 50,
          },
          error: undefined,
        };
      }
      if (path === "/api/v1/runs/{run_id}") {
        return {
          data: {
            id: "run-mt",
            project_id: "proj-1",
            name: "Live Multi-Turn",
            run_mode: "live",
            status: "running",
            snapshot_hash: "1234567890abcdef",
            total_cases: 1,
            total_turns: 3,
            completed_cases: 0,
            completed_turns: 2,
            error_turns: 0,
            blocked_turns: 0,
            uncertain_turns: 0,
            cancelled_turns: 0,
            last_event_seq: 4,
            concurrency_limit: 2,
            config_snapshot: {},
          },
          error: undefined,
        };
      }
      if (path === "/api/v1/runs/{run_id}/case-executions") {
        return {
          data: {
            items: [
              {
                id: "ce-mt-1",
                run_id: "run-mt",
                test_case_id: "tc-1",
                external_case_key: "FG-MT-01",
                conversation_key: "FG-MT-01",
                repeat_index: 1,
                session_id: "sess-1",
                reset_policy_applied: "new_session",
                fixture_status: "not_required",
                // Even if backend payload had stale completed status with 2/3 turns:
                status: "completed",
                total_turns: 3,
                completed_turns: 2,
                started_at: "2026-12-29T00:00:00Z",
                completed_at: null,
              },
            ],
            total: 1,
            page: 1,
            page_size: 50,
          },
          error: undefined,
        };
      }
      if (path === "/api/v1/runs/{run_id}/events/history") {
        return { data: { items: [], last_event_seq: 4 }, error: undefined };
      }
      if (path === "/api/v1/runs/{run_id}/evaluations") {
        return { data: null, error: undefined };
      }
      return { data: [], error: undefined };
    });

    renderWithProviders(<RunsView />);

    fireEvent.click(await screen.findByText("Live Multi-Turn"));
    const row = await screen.findByTestId("case-exec-row-FG-MT-01");
    await waitFor(() => {
      expect(row).toHaveTextContent("Đang chạy");
      expect(row).toHaveTextContent("2/3 lượt đã nhận phản hồi");
      expect(row).not.toHaveTextContent(/^Đã nhận phản hồi$/);
    });
  });

  it("BUG-017 P1: RunsView stays consistent across reload and multi-tab mount as turn 3 completes", async () => {
    let turn3Done = false;
    mockGet.mockImplementation(async (path: string) => {
      if (path === "/api/v1/projects/{project_id}/runs") {
        return {
          data: {
            items: [
              {
                id: "run-sync",
                project_id: "proj-1",
                parent_run_id: null,
                name: "Sync Multi-Turn Run",
                run_mode: "live",
                status: turn3Done ? "completed" : "running",
                dataset_version_id: "dv-1",
                target_version_id: "tv-1",
                suite_id: null,
                snapshot_hash: "1234567890abcdef",
                judge_enabled: false,
                unknown_cost_opt_in: true,
                concurrency_limit: 2,
                request_timeout_sec: 30,
                max_safe_retries: 1,
                repeats: 1,
                total_cases: 1,
                total_turns: 3,
                completed_cases: turn3Done ? 1 : 0,
                completed_turns: turn3Done ? 3 : 2,
                error_turns: 0,
                blocked_turns: 0,
                uncertain_turns: 0,
                cancelled_turns: 0,
                last_event_seq: turn3Done ? 6 : 4,
                started_at: "2026-12-29T00:00:00Z",
                completed_at: turn3Done ? "2026-12-29T00:00:10Z" : null,
                created_at: "2026-12-29T00:00:00Z",
                updated_at: "2026-12-29T00:00:10Z",
              },
            ],
            total: 1,
            page: 1,
            page_size: 50,
          },
          error: undefined,
        };
      }
      if (path === "/api/v1/runs/{run_id}") {
        return {
          data: {
            id: "run-sync",
            project_id: "proj-1",
            name: "Sync Multi-Turn Run",
            run_mode: "live",
            status: turn3Done ? "completed" : "running",
            snapshot_hash: "1234567890abcdef",
            total_cases: 1,
            total_turns: 3,
            completed_cases: turn3Done ? 1 : 0,
            completed_turns: turn3Done ? 3 : 2,
            error_turns: 0,
            blocked_turns: 0,
            uncertain_turns: 0,
            cancelled_turns: 0,
            last_event_seq: turn3Done ? 6 : 4,
            concurrency_limit: 2,
            config_snapshot: {},
          },
          error: undefined,
        };
      }
      if (path === "/api/v1/runs/{run_id}/case-executions") {
        return {
          data: {
            items: [
              {
                id: "ce-sync-1",
                run_id: "run-sync",
                test_case_id: "tc-1",
                external_case_key: "FG-MT-01",
                conversation_key: "FG-MT-01",
                repeat_index: 1,
                session_id: "sess-1",
                reset_policy_applied: "new_session",
                fixture_status: "not_required",
                status: turn3Done ? "completed" : "running",
                total_turns: 3,
                completed_turns: turn3Done ? 3 : 2,
                started_at: "2026-12-29T00:00:00Z",
                completed_at: turn3Done ? "2026-12-29T00:00:10Z" : null,
              },
            ],
            total: 1,
            page: 1,
            page_size: 50,
          },
          error: undefined,
        };
      }
      if (path === "/api/v1/case-executions/{case_exec_id}/turns") {
        return {
          data: [
            { id: "t1", turn_index: 1, status: "completed", resolved_input: { text: "Hi" }, response_text_preview: "Hello" },
            { id: "t2", turn_index: 2, status: "completed", resolved_input: { text: "Order" }, response_text_preview: "OK" },
            {
              id: "t3",
              turn_index: 3,
              status: turn3Done ? "completed" : "pending",
              resolved_input: { text: "Confirm" },
              response_text_preview: turn3Done ? "Confirmed" : null,
            },
          ],
          error: undefined,
        };
      }
      if (path === "/api/v1/runs/{run_id}/events/history") {
        return { data: { items: [], last_event_seq: turn3Done ? 6 : 4 }, error: undefined };
      }
      if (path === "/api/v1/runs/{run_id}/evaluations") {
        return { data: null, error: undefined };
      }
      return { data: [], error: undefined };
    });

    // Tab 1 initial render (2/3 turns completed)
    const first = renderWithProviders(<RunsView />);
    fireEvent.click(await screen.findByText("Sync Multi-Turn Run"));
    const row1 = await screen.findByTestId("case-exec-row-FG-MT-01");
    expect(row1).toHaveTextContent("Đang chạy");
    expect(row1).toHaveTextContent("2/3 lượt đã nhận phản hồi");
    first.unmount();

    // Simulate turn 3 finishing + browser reload / second tab mount
    turn3Done = true;
    renderWithProviders(<RunsView />);
    fireEvent.click(await screen.findByText("Sync Multi-Turn Run"));
    const rowAfterReload = await screen.findByTestId("case-exec-row-FG-MT-01");
    await waitFor(() => {
      expect(rowAfterReload).toHaveTextContent("Đã nhận phản hồi");
      expect(rowAfterReload).toHaveTextContent("3/3 lượt đã nhận phản hồi");
    });
  });
});
