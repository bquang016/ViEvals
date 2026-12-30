import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ReportsView } from "../components/ReportsView";
import { ToastProvider } from "../components/ui";
import { useAppStore } from "../store/useAppStore";

const apiFetchMock = vi.fn();

vi.mock("../api/client", () => ({
  apiFetch: (...args: unknown[]) => apiFetchMock(...args),
  normalizeApiError: (e: unknown) => ({
    code: "ERR",
    message: e instanceof Error ? e.message : String(e),
  }),
}));

const SAMPLE_REPORT = {
  run: {
    id: "run-1",
    project_id: "proj-1",
    name: "FoodGo Run 1",
    status: "completed",
    run_mode: "mock",
    snapshot_hash: "abc12345",
    total_cases: 2,
    total_turns: 2,
  },
  verdict_source: "qc_override_or_ai",
  row_granularity: "turn",
  blind_review: { is_active: false, pending_case_count: 0 },
  metrics: {
    total_items: 2,
    evaluated_count: 2,
    pass_count: 1,
    fail_count: 1,
    pass_rate: 0.5,
    status_counts: { PASS: 1, FAIL: 1 },
    category_breakdown: [
      { category: "DatMon", total: 2, evaluated: 2, pass_count: 1, fail_count: 1, pass_rate: 0.5 },
    ],
    latency_ms: { count: 2, p50: 145, p95: 320, p99: 320, max: 320 },
    reliability: {
      total_turns: 2,
      error_count: 0,
      blocked_count: 0,
      uncertain_count: 0,
      cancelled_count: 0,
      retried_turns: 0,
      parse_fail_count: 0,
    },
    cost_and_tokens: {
      cost_usd: { status: "unknown", total: null, known_turns: 0, unknown_turns: 2 },
      tokens: { status: "unknown", total: null, known_turns: 0 },
    },
    trace_coverage: {
      total: 2,
      collected: 1,
      imported_offline: 0,
      partial: 0,
      missing: 1,
      error: 0,
      not_configured: 0,
      coverage_rate: 0.5,
    },
  },
};

const SAMPLE_ROWS = {
  total: 1,
  limit: 50,
  offset: 0,
  is_blind_active: false,
  items: [
    {
      case_execution_id: "ce-1",
      turn_execution_id: "te-1",
      external_case_key: "FG-001",
      title: "Dat bun bo",
      category: "DatMon",
      turn_index: 1,
      input_text: "Cho toi 2 to bun bo",
      expected_behavior: "Xac nhan mon",
      response_preview: "Da ghi nhan 2 to bun bo",
      trace_id: "ext-tr-001",
      trace_status: "collected",
      latency_ms: 145,
      status: "PASS",
      pic: "Lan QC (QC cấp Case)",
      reason: "Dung yeu cau",
      verdict_source: "qc_final",
      verdict_grain: "case_level_qc",
      is_blind_masked: false,
    },
  ],
};

const SAMPLE_TEMPLATES = {
  project_id: "proj-1",
  items: [
    {
      id: "builtin:mentor_13_columns",
      project_id: "proj-1",
      name: "Preset Mentor (13 cột)",
      description: "Mentor preset",
      is_builtin: true,
      is_default: true,
      template_version: 1,
      config_hash: "h1",
      config: {
        schema_version: "1.0",
        name: "Preset Mentor (13 cột)",
        description: "",
        builder_mode: "default_13",
        row_granularity: "turn",
        verdict_source: "qc_override_or_ai",
        columns: [
          {
            key: "user_id",
            header: "user_id",
            field_path: "case.user_id",
            enabled: true,
            formatter: "text",
            fallback: "",
          },
        ],
        filters: { statuses: [], categories: [], search: "", has_trace: null },
        freeze_header: true,
        auto_filter: true,
        wrap_text: true,
      },
    },
  ],
};

const SAMPLE_DISCOVERY = {
  run_id: "run-1",
  row_granularity: "turn",
  is_blind_active: false,
  total_rows: 2,
  scanned_rows: 2,
  is_exact: true,
  field_count: 1,
  fields: [
    {
      path: "trace.extracted.custom_branch_code",
      label: "custom_branch_code",
      source_group: "trace",
      data_type: "string",
      non_empty_count: 1,
      total_scanned: 2,
      coverage_ratio: 0.5,
      sample_value: "HN-01",
      is_sparse: false,
      is_configured_missing: false,
    },
  ],
};

const SAMPLE_PREVIEW = {
  run_id: "run-1",
  template_name: "Preset Mentor (13 cột)",
  template_hash: "h1",
  total_matching_rows: 1,
  preview_row_count: 1,
  is_blind_active: false,
  blind_export_blocked: false,
  headers: ["user_id"],
  column_keys: ["user_id"],
  rows: [["u_fg_001"]],
  diagnostics: { missing_fields: [], truncated_cells: 0, invalid_paths: [] },
};

describe("ReportsView & Smart Report Builder (Phase 7)", () => {
  beforeEach(() => {
    apiFetchMock.mockReset();
    useAppStore.setState({ activeProjectId: "proj-1", locale: "vi" });
    apiFetchMock.mockImplementation((url: string) => {
      if (url.includes("/report/rows")) return Promise.resolve(SAMPLE_ROWS);
      if (url.includes("/report/discover-fields")) return Promise.resolve(SAMPLE_DISCOVERY);
      if (url.includes("/report/preview")) return Promise.resolve(SAMPLE_PREVIEW);
      if (url.includes("/report/exports")) return Promise.resolve({ run_id: "run-1", items: [] });
      if (url.includes("/report-templates")) return Promise.resolve(SAMPLE_TEMPLATES);
      if (url.includes("/report?")) return Promise.resolve(SAMPLE_REPORT);
      return Promise.resolve({});
    });
  });

  it("renders dashboard KPIs with honest unknown cost and opens Smart Report Builder with dynamic discovery", async () => {
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={qc}>
        <ToastProvider>
          <ReportsView projectId="proj-1" runId="run-1" runName="FoodGo Run 1" />
        </ToastProvider>
      </QueryClientProvider>,
    );

    await waitFor(() => {
      expect(screen.getAllByText("50.0%").length).toBeGreaterThan(0);
    });
    expect(screen.getAllByText(/Chưa xác định/).length).toBeGreaterThan(0);
    expect(screen.getByText(/FG-001 #1/)).toBeInTheDocument();

    // Open Smart Report Builder modal and wait for template + preview hydration
    fireEvent.click(screen.getByTestId("open-report-builder-btn"));
    await waitFor(() => {
      expect(screen.getByTestId("report-preview-table")).toBeInTheDocument();
    });

    // Default mode label must be "Mặc định" (no Mentor 13 branding and no redundant hint div)
    expect(screen.getByTestId("report-mode-default_14")).toHaveTextContent("Mặc định");
    expect(screen.queryByText(/Mentor 13/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/14 cột mặc định/i)).not.toBeInTheDocument();

    // Switch to Expanded (14+N) mode and verify discovered dynamic trace field appears
    fireEvent.click(screen.getByTestId("report-mode-expanded_14_plus"));
    await waitFor(() => {
      expect(screen.getByText("custom_branch_code")).toBeInTheDocument();
    });
    expect(screen.getByText("1/2 (50%)")).toBeInTheDocument();
  });
});
