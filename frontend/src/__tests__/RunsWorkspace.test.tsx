import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { RunsView } from "../components/RunsView";
import { DataTable } from "../components/shared/DataTable";
import { buildCanonicalTabId, useAppStore } from "../store/useAppStore";

const mockGet = vi.fn();
const mockPost = vi.fn();

vi.mock("../api/client", () => ({
  apiClient: {
    GET: (...args: unknown[]) => mockGet(...args),
    POST: (...args: unknown[]) => mockPost(...args),
  },
  normalizeApiError: (e: unknown) => ({
    code: "API_ERROR",
    message: String(e ?? "error"),
  }),
}));

function renderRuns() {
  const qc = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={qc}>
      <RunsView />
    </QueryClientProvider>,
  );
}

describe("Phase 4.1 Runs Workspace (P41-AC31, GUX01-08, L03)", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    useAppStore.setState({
      activeProjectId: "proj-1",
      locale: "en",
    });
    mockGet.mockImplementation(async (path: string) => {
      if (path === "/api/v1/projects/{project_id}/runs") {
        return {
          data: {
            items: [
              {
                id: "run-1111-2222",
                project_id: "proj-1",
                parent_run_id: null,
                name: "FoodGo Synthetic Stress",
                run_mode: "mock",
                status: "completed",
                dataset_version_id: "dv-1",
                target_version_id: "tv-1",
                suite_id: null,
                snapshot_hash: "abcdef1234567890",
                judge_enabled: false,
                unknown_cost_opt_in: false,
                concurrency_limit: 5,
                request_timeout_sec: 30,
                max_safe_retries: 2,
                repeats: 1,
                total_cases: 2,
                total_turns: 4,
                completed_cases: 2,
                completed_turns: 4,
                error_turns: 0,
                blocked_turns: 0,
                uncertain_turns: 0,
                cancelled_turns: 0,
                last_event_seq: 6,
                started_at: "2026-12-23T15:00:00Z",
                completed_at: "2026-12-23T15:00:05Z",
                created_at: "2026-12-23T15:00:00Z",
                updated_at: "2026-12-23T15:00:05Z",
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
            id: "run-1111-2222",
            project_id: "proj-1",
            parent_run_id: null,
            name: "FoodGo Synthetic Stress",
            run_mode: "mock",
            status: "completed",
            dataset_version_id: "dv-1",
            target_version_id: "tv-1",
            suite_id: null,
            snapshot_hash: "abcdef1234567890",
            judge_enabled: false,
            unknown_cost_opt_in: false,
            concurrency_limit: 5,
            request_timeout_sec: 30,
            max_safe_retries: 2,
            repeats: 1,
            total_cases: 2,
            total_turns: 4,
            completed_cases: 2,
            completed_turns: 4,
            error_turns: 0,
            blocked_turns: 0,
            uncertain_turns: 0,
            cancelled_turns: 0,
            last_event_seq: 6,
            started_at: "2026-12-23T15:00:00Z",
            completed_at: "2026-12-23T15:00:05Z",
            created_at: "2026-12-23T15:00:00Z",
            updated_at: "2026-12-23T15:00:05Z",
            config_snapshot: {},
            offline_provenance: null,
            budget_ledger: {
              cost_classification: "synthetic_zero",
              execution_budget_cap_usd: null,
              evaluation_budget_cap_usd: null,
              total_budget_cap_usd: null,
              max_requests: 12,
              max_concurrency: 5,
              active_concurrency: 0,
              peak_concurrency: 2,
              reserved_execution_usd: "0",
              actual_execution_usd: "0",
              reserved_evaluation_usd: "0",
              actual_evaluation_usd: "0",
              uncertain_reserved_usd: "0",
              reserved_requests: 4,
              completed_requests: 4,
              unknown_cost_requests_count: 0,
            },
          },
          error: undefined,
        };
      }
      if (path === "/api/v1/runs/{run_id}/case-executions") {
        return { data: { items: [], total: 0, page: 1, page_size: 100 }, error: undefined };
      }
      if (path === "/api/v1/runs/{run_id}/events/history") {
        return {
          data: {
            run_id: "run-1111-2222",
            run_status: "completed",
            last_event_seq: 2,
            items: [
              {
                event_seq: 1,
                run_event_seq: 1,
                run_id: "run-1111-2222",
                event_type: "run_created",
                payload: {},
                created_at: "2026-12-23T15:00:00Z",
              },
              {
                event_seq: 1,
                run_event_seq: 1,
                run_id: "run-1111-2222",
                event_type: "run_created",
                payload: {},
                created_at: "2026-12-23T15:00:00Z",
              },
              {
                event_seq: 2,
                run_event_seq: 2,
                run_id: "run-1111-2222",
                event_type: "run_finished",
                payload: {},
                created_at: "2026-12-23T15:00:05Z",
              },
            ],
          },
          error: undefined,
        };
      }
      return { data: [], error: undefined };
    });
  });

  it("renders runs list without evaluation pass-rate and deduplicates durable events", async () => {
    renderRuns();
    const row = await screen.findByTestId("run-row-run-1111-2222");
    expect(row).toBeTruthy();
    expect(screen.queryByText(/pass rate/i)).toBeNull();

    fireEvent.click(row);
    await waitFor(() => {
      expect(screen.getByTestId("run-detail-panel")).toBeTruthy();
    });
    expect(screen.getByText(/Not Evaluated · Judge OFF/i)).toBeTruthy();

    // UX05: diagnostics & event stream collapsed by default, accessible on toggle
    const diagPanel = screen.getByTestId("run-diagnostics-panel") as HTMLDetailsElement;
    expect(diagPanel.open).toBe(false);
    fireEvent.click(screen.getByTestId("run-diagnostics-toggle"));

    // Duplicate event #1 in history must appear only once after dedup
    const seq1Matches = await screen.findAllByText(/#1 · run_created/);
    expect(seq1Matches).toHaveLength(1);
    expect(screen.getByText(/#2 · run_finished/)).toBeTruthy();
  });

  it("supports lossless bidirectional No-code <-> Advanced JSON toggle in Create Run modal", async () => {
    renderRuns();
    fireEvent.click(await screen.findByTestId("open-create-run-btn"));
    expect(screen.getByText("No-code Form")).toBeTruthy();

    fireEvent.click(screen.getByText("Advanced JSON"));
    const textarea = screen.getByRole("textbox") as HTMLTextAreaElement;
    expect(textarea.value).toContain('"judge_enabled": false');
    expect(textarea.value).toContain('"concurrency_limit": 5');

    fireEvent.click(screen.getByText("No-code Form"));
    expect(screen.getByText("Run Name")).toBeTruthy();
  });

  it("IA410-07: preserves 0 retries, budget caps, selected cases, evaluator refs & extra JSON fields losslessly", async () => {
    renderRuns();
    fireEvent.click(await screen.findByTestId("open-create-run-btn"));

    // Set max_safe_retries = 0 (must NEVER be remapped to 2 via || 2)
    fireEvent.click(screen.getByText("Advanced JSON"));
    const textarea = screen.getByRole("textbox") as HTMLTextAreaElement;
    const customPayload = {
      name: "Zero Retry & Budget Parity",
      dataset_version_id: "dv-1",
      target_version_id: "tv-1",
      run_mode: "mock",
      suite_id: null,
      selected_case_ids: ["case-a", "case-b"],
      custom_unsupported_top: "keep-me",
      policy: {
        concurrency_limit: 3,
        request_timeout_sec: 45,
        max_safe_retries: 0,
        repeats: 2,
        lease_duration_sec: 90,
        lease_heartbeat_sec: 10,
        execution_budget_cap_usd: "4.50",
        evaluation_budget_cap_usd: null,
        total_budget_cap_usd: "9.00",
        max_requests: 50,
        manual_fixture_acknowledged: false,
        unknown_cost_opt_in: false,
        judge_enabled: false,
        evaluator_profile_refs: ["det_v1"],
        custom_policy_ext: 42,
      },
    };
    fireEvent.change(textarea, { target: { value: JSON.stringify(customPayload, null, 2) } });

    // Roundtrip JSON -> No-code -> JSON
    fireEvent.click(screen.getByText("No-code Form"));
    fireEvent.click(screen.getByText("Advanced JSON"));
    const roundtripped = JSON.parse(
      (screen.getByRole("textbox") as HTMLTextAreaElement).value,
    ) as typeof customPayload;
    expect(roundtripped.policy.max_safe_retries).toBe(0);
    expect(roundtripped.policy.execution_budget_cap_usd).toBe("4.50");
    expect(roundtripped.policy.total_budget_cap_usd).toBe("9.00");
    expect(roundtripped.selected_case_ids).toEqual(["case-a", "case-b"]);
    expect(roundtripped.policy.evaluator_profile_refs).toEqual(["det_v1"]);
    expect(roundtripped.custom_unsupported_top).toBe("keep-me");
    expect(roundtripped.policy.custom_policy_ext).toBe(42);
  });

  it("IA410-06: drains multi-page event history (>200 events) using contiguous cursor", async () => {
    mockGet.mockImplementation(async (path: string, opts?: { params?: { query?: { after_seq?: number } } }) => {
      if (path === "/api/v1/runs/{run_id}/events/history") {
        const after = opts?.params?.query?.after_seq ?? 0;
        if (after === 0) {
          return {
            data: {
              run_id: "run-1111-2222",
              run_status: "completed",
              last_event_seq: 205,
              items: Array.from({ length: 200 }, (_, i) => ({
                event_seq: i + 1,
                run_event_seq: i + 1,
                run_id: "run-1111-2222",
                event_type: "turn_completed",
                payload: {},
                created_at: "2026-12-23T15:00:00Z",
              })),
            },
            error: undefined,
          };
        }
        if (after === 200) {
          return {
            data: {
              run_id: "run-1111-2222",
              run_status: "completed",
              last_event_seq: 205,
              items: Array.from({ length: 5 }, (_, i) => ({
                event_seq: 201 + i,
                run_event_seq: 201 + i,
                run_id: "run-1111-2222",
                event_type: i === 4 ? "run_finished" : "turn_completed",
                payload: {},
                created_at: "2026-12-23T15:00:05Z",
              })),
            },
            error: undefined,
          };
        }
        return { data: { run_id: "run-1111-2222", run_status: "completed", last_event_seq: 205, items: [] }, error: undefined };
      }
      if (path === "/api/v1/projects/{project_id}/runs") {
        return {
          data: {
            items: [
              {
                id: "run-1111-2222",
                project_id: "proj-1",
                parent_run_id: null,
                name: "Large Run",
                run_mode: "mock",
                status: "completed",
                dataset_version_id: "dv-1",
                target_version_id: "tv-1",
                suite_id: null,
                snapshot_hash: "abcdef1234567890",
                judge_enabled: false,
                unknown_cost_opt_in: false,
                concurrency_limit: 5,
                request_timeout_sec: 30,
                max_safe_retries: 2,
                repeats: 1,
                total_cases: 100,
                total_turns: 200,
                completed_cases: 100,
                completed_turns: 200,
                error_turns: 0,
                blocked_turns: 0,
                uncertain_turns: 0,
                cancelled_turns: 0,
                last_event_seq: 205,
                started_at: "2026-12-23T15:00:00Z",
                completed_at: "2026-12-23T15:00:05Z",
                created_at: "2026-12-23T15:00:00Z",
                updated_at: "2026-12-23T15:00:05Z",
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
            id: "run-1111-2222",
            project_id: "proj-1",
            parent_run_id: null,
            name: "Large Run",
            run_mode: "mock",
            status: "completed",
            dataset_version_id: "dv-1",
            target_version_id: "tv-1",
            suite_id: null,
            snapshot_hash: "abcdef1234567890",
            judge_enabled: false,
            unknown_cost_opt_in: false,
            concurrency_limit: 5,
            request_timeout_sec: 30,
            max_safe_retries: 2,
            repeats: 1,
            total_cases: 100,
            total_turns: 200,
            completed_cases: 100,
            completed_turns: 200,
            error_turns: 0,
            blocked_turns: 0,
            uncertain_turns: 0,
            cancelled_turns: 0,
            last_event_seq: 205,
            started_at: "2026-12-23T15:00:00Z",
            completed_at: "2026-12-23T15:00:05Z",
            created_at: "2026-12-23T15:00:00Z",
            updated_at: "2026-12-23T15:00:05Z",
            config_snapshot: {},
            offline_provenance: null,
            budget_ledger: null,
          },
          error: undefined,
        };
      }
      return { data: { items: [], total: 0, page: 1, page_size: 100 }, error: undefined };
    });

    renderRuns();
    fireEvent.click(await screen.findByTestId("run-row-run-1111-2222"));
    fireEvent.click(await screen.findByTestId("run-diagnostics-toggle"));
    expect(await screen.findByText(/#205 · run_finished/)).toBeTruthy();
  });

  it("UX01/UX02/UX04/UX05: renders consistent Vietnamese UI, separates Input/Expected/Actual, and explicitly marks unavailable expected", async () => {
    useAppStore.setState({ activeProjectId: "proj-1", locale: "vi" });
    mockGet.mockImplementation(async (path: string) => {
      if (path === "/api/v1/projects/{project_id}/runs") {
        return {
          data: {
            items: [
              {
                id: "run-vi-1",
                project_id: "proj-1",
                parent_run_id: null,
                name: "Kiểm thử Mock QA",
                run_mode: "mock",
                status: "completed",
                dataset_version_id: "dv-1",
                target_version_id: "tv-1",
                suite_id: null,
                snapshot_hash: "1234567890abcdef",
                judge_enabled: false,
                unknown_cost_opt_in: false,
                concurrency_limit: 5,
                request_timeout_sec: 30,
                max_safe_retries: 2,
                repeats: 1,
                total_cases: 1,
                total_turns: 2,
                completed_cases: 1,
                completed_turns: 2,
                error_turns: 0,
                blocked_turns: 0,
                uncertain_turns: 0,
                cancelled_turns: 0,
                last_event_seq: 2,
                started_at: "2026-12-24T05:00:00Z",
                completed_at: "2026-12-24T05:00:02Z",
                created_at: "2026-12-24T05:00:00Z",
                updated_at: "2026-12-24T05:00:02Z",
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
            id: "run-vi-1",
            project_id: "proj-1",
            parent_run_id: null,
            name: "Kiểm thử Mock QA",
            run_mode: "mock",
            status: "completed",
            dataset_version_id: "dv-1",
            target_version_id: "tv-1",
            suite_id: null,
            snapshot_hash: "1234567890abcdef",
            judge_enabled: false,
            unknown_cost_opt_in: false,
            concurrency_limit: 5,
            request_timeout_sec: 30,
            max_safe_retries: 2,
            repeats: 1,
            total_cases: 1,
            total_turns: 2,
            completed_cases: 1,
            completed_turns: 2,
            error_turns: 0,
            blocked_turns: 0,
            uncertain_turns: 0,
            cancelled_turns: 0,
            last_event_seq: 2,
            started_at: "2026-12-24T05:00:00Z",
            completed_at: "2026-12-24T05:00:02Z",
            created_at: "2026-12-24T05:00:00Z",
            updated_at: "2026-12-24T05:00:02Z",
            config_snapshot: { dataset_version: { dataset_id: "ds-1", id: "dv-1" } },
            offline_provenance: null,
            budget_ledger: null,
          },
          error: undefined,
        };
      }
      if (path === "/api/v1/runs/{run_id}/case-executions") {
        return {
          data: {
            items: [
              {
                id: "ce-1",
                run_id: "run-vi-1",
                test_case_id: "tc-1",
                external_case_key: "QA-001",
                conversation_key: "conv-1",
                repeat_index: 1,
                session_id: "sess-1",
                reset_policy_applied: "new_session",
                fixture_status: "not_required",
                status: "completed",
                started_at: "2026-12-24T05:00:00Z",
                completed_at: "2026-12-24T05:00:02Z",
              },
            ],
            total: 1,
            page: 1,
            page_size: 100,
          },
          error: undefined,
        };
      }
      if (path === "/api/v1/case-executions/{case_exec_id}/turns") {
        return {
          data: [
            {
              id: "te-1",
              run_id: "run-vi-1",
              case_execution_id: "ce-1",
              test_turn_id: "tt-1",
              turn_index: 1,
              status: "completed",
              idempotency_key: "idem-1",
              request_fingerprint: "fp-1",
              attempt_count: 1,
              lease_epoch: 1,
              stale_job_flag: false,
              session_continuity_status: "verified",
              resolved_input: { text: "Đơn hàng #123 của tôi đang ở đâu?" },
              request_metadata: { channel: "web" },
              response_preview: "Đơn hàng #123 đang được giao.",
              parse_status: "parsed_json",
              http_status: 200,
              latency_ms: 42.5,
              response_size_bytes: 64,
              usage_metadata: { evidence_provenance: { response_provenance: "synthetic" } },
              cost_usd: "0",
              cost_classification: "synthetic_zero",
              raw_request_artifact_id: null,
              raw_response_artifact_id: null,
              trace_ref_id: null,
              trace_status: "not_configured",
              external_verdict_raw: null,
              external_verdict_provenance: null,
              error_code: null,
              error_message: null,
              blocked_reason: null,
              started_at: "2026-12-24T05:00:00Z",
              completed_at: "2026-12-24T05:00:01Z",
              attempts: [],
            },
            {
              id: "te-2",
              run_id: "run-vi-1",
              case_execution_id: "ce-1",
              test_turn_id: "tt-2",
              turn_index: 2,
              status: "completed",
              idempotency_key: "idem-2",
              request_fingerprint: "fp-2",
              attempt_count: 1,
              lease_epoch: 1,
              stale_job_flag: false,
              session_continuity_status: "verified",
              resolved_input: { text: "Cảm ơn bạn nhé" },
              request_metadata: {},
              response_preview: "Rất hân hạnh hỗ trợ bạn!",
              parse_status: "parsed_json",
              http_status: 200,
              latency_ms: 21.0,
              response_size_bytes: 40,
              usage_metadata: {},
              cost_usd: "0",
              cost_classification: "synthetic_zero",
              raw_request_artifact_id: null,
              raw_response_artifact_id: null,
              trace_ref_id: null,
              trace_status: "not_configured",
              external_verdict_raw: null,
              external_verdict_provenance: null,
              error_code: null,
              error_message: null,
              blocked_reason: null,
              started_at: "2026-12-24T05:00:01Z",
              completed_at: "2026-12-24T05:00:02Z",
              attempts: [],
            },
          ],
          error: undefined,
        };
      }
      if (path === "/api/v1/datasets/{dataset_id}/cases/{case_id}") {
        return {
          data: {
            id: "tc-1",
            case_expected: null,
            turns: [
              {
                id: "tt-1",
                turn_index: 1,
                expected_behavior: "Báo đúng trạng thái giao hàng của đơn #123",
                expected_output: null,
              },
              {
                id: "tt-2",
                turn_index: 2,
                expected_behavior: null,
                expected_output: null,
              },
            ],
          },
          error: undefined,
        };
      }
      if (path === "/api/v1/runs/{run_id}/events/history") {
        return { data: { run_id: "run-vi-1", run_status: "completed", last_event_seq: 0, items: [] }, error: undefined };
      }
      return { data: [], error: undefined };
    });

    renderRuns();
    expect(await screen.findByText("Chạy kiểm thử (Runs)")).toBeTruthy();
    fireEvent.click(await screen.findByTestId("run-row-run-vi-1"));
    expect(await screen.findByText("Chưa chấm điểm · Judge tắt")).toBeTruthy();

    fireEvent.click(await screen.findByTestId("case-exec-row-QA-001"));
    // Turn 1: Input, frozen Expected, Actual Output all clearly separated
    expect(await screen.findByText("Đơn hàng #123 của tôi đang ở đâu?")).toBeTruthy();
    expect(await screen.findByText("Báo đúng trạng thái giao hàng của đơn #123")).toBeTruthy();
    expect(await screen.findByText("Đơn hàng #123 đang được giao.")).toBeTruthy();
    // Turn 2: Missing expected explicitly shown as "Không có dữ liệu kỳ vọng" (UX04)
    expect(await screen.findByText("Không có dữ liệu kỳ vọng")).toBeTruthy();
    // Turn diagnostics collapsed by default (UX04/UX05)
    expect((screen.getByTestId("turn-1-diagnostics") as HTMLDetailsElement).open).toBe(false);

    // UX02: Create Run modal hides advanced options by default
    fireEvent.click(screen.getByTestId("open-create-run-btn"));
    expect((screen.getByTestId("advanced-run-options") as HTMLDetailsElement).open).toBe(false);
  });

  it("WS01-WS06: object-only tabs, VS Code preview tab reuse/promotion, pin protection, project-isolated persistence, and sticky 100-row DataTable", () => {
    window.localStorage.clear();
    const store = useAppStore.getState();
    store.resetWorkspace();
    store.setCurrentUserId("user-ws-1");
    store.setActiveProjectId("proj-A");

    // Sidebar navigation changes activeSection WITHOUT spawning redundant section tabs
    useAppStore.getState().setActiveSection("runs");
    expect(useAppStore.getState().activeSection).toBe("runs");
    expect(useAppStore.getState().tabs).toHaveLength(0);

    const run41TabId = buildCanonicalTabId("runs", "proj-A", "run-41");
    const run42TabId = buildCanonicalTabId("runs", "proj-A", "run-42");
    const run43TabId = buildCanonicalTabId("runs", "proj-A", "run-43");

    // VS Code preview tab: single-click run-41 -> preview; single-click run-42 -> reuses preview slot!
    useAppStore.getState().openTab({
      id: run41TabId,
      kind: "runs",
      titleKey: "navRuns",
      label: "Mock Run #41",
      projectId: "proj-A",
      resourceId: "run-41",
      closable: true,
      isPreview: true,
    });
    expect(useAppStore.getState().tabs.map((t) => t.id)).toEqual([run41TabId]);
    expect(useAppStore.getState().tabs[0]?.isPreview).toBe(true);

    useAppStore.getState().openTab({
      id: run42TabId,
      kind: "runs",
      titleKey: "navRuns",
      label: "Mock Run #42",
      projectId: "proj-A",
      resourceId: "run-42",
      closable: true,
      isPreview: true,
    });
    expect(useAppStore.getState().tabs.map((t) => t.id)).toEqual([run42TabId]);

    // Promote run-42 (e.g. double-click) then open run-43 -> both stay open, zero duplicates
    useAppStore.getState().promoteTab(run42TabId);
    expect(useAppStore.getState().tabs[0]?.isPreview).toBe(false);
    useAppStore.getState().openTab({
      id: run43TabId,
      kind: "runs",
      titleKey: "navRuns",
      label: "Mock Run #43",
      projectId: "proj-A",
      resourceId: "run-43",
      closable: true,
      isPreview: false,
    });
    expect(useAppStore.getState().tabs.map((t) => t.id)).toEqual([run42TabId, run43TabId]);

    // WS04: pin run42TabId, then closeAllTabs preserves pinned tab
    useAppStore.getState().togglePinTab(run42TabId);
    useAppStore.getState().setTabDirty(run42TabId, true);
    useAppStore.getState().closeAllTabs();
    expect(useAppStore.getState().tabs.map((t) => t.id)).toEqual([run42TabId]);

    // WS05: persisted payload stores minimal metadata only (never dirty flag or raw data)
    const rawSaved = window.localStorage.getItem("vieval_workspace_tabs_v2:user-ws-1:proj-A");
    expect(rawSaved).toBeTruthy();
    expect(rawSaved).not.toContain('"dirty":true');

    // WS05: project isolation — switching to proj-B does not leak proj-A tabs
    useAppStore.getState().setActiveProjectId("proj-B");
    expect(useAppStore.getState().tabs).toEqual([]);

    // Switching back to proj-A restores proj-A tabs cleanly
    useAppStore.getState().setActiveProjectId("proj-A");
    expect(useAppStore.getState().tabs.map((t) => t.id)).toEqual([run42TabId]);

    // WS06: sticky header & 100 synthetic rows render cleanly in existing DataTable
    const rows = Array.from({ length: 100 }, (_, i) => ({
      id: `row-${i + 1}`,
      key: `TC-${String(i + 1).padStart(3, "0")}`,
      title: `Synthetic Case ${i + 1}`,
    }));
    const { container } = render(
      <DataTable
        data={rows}
        getRowId={(r) => r.id}
        columns={[
          { accessorKey: "key", header: "Case Key" },
          { accessorKey: "title", header: "Title" },
        ]}
      />,
    );
    const thead = container.querySelector("thead");
    expect(thead?.className).toContain("sticky");
    expect(container.querySelectorAll("tbody tr")).toHaveLength(100);
  });
});
