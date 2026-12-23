import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { RunsView } from "../components/RunsView";
import { useAppStore } from "../store/useAppStore";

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
    expect(screen.getByText(/Judge OFF \(P4\.1\)/i)).toBeTruthy();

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
});
