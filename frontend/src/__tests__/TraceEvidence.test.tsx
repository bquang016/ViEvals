import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import {
  OfflineTraceImportModal,
  TraceConfigModal,
  TurnTraceEvidenceSection,
} from "../components/runs/TraceEvidencePanels";

function wrap(ui: React.ReactElement) {
  const qc = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return render(<QueryClientProvider client={qc}>{ui}</QueryClientProvider>);
}

describe("Phase 4.2 Trace Evidence UI (R04, R05, R10, R11)", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("renders selected trace fields, missing flags, collapsed diagnostics and triggers re-fetch without replay", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      if (url.endsWith("/trace/refetch") && init?.method === "POST") {
        return new Response(
          JSON.stringify({ status: "collected", chatbot_replayed: false, idempotent_noop: true }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      return new Response(
        JSON.stringify({
          turn_execution_id: "turn-1",
          trace_status: "partial",
          trace_ref_id: "lf-trace-001",
          current_evidence: {
            id: "ev-2",
            run_id: "run-1",
            case_execution_id: "ce-1",
            turn_execution_id: "turn-1",
            collection_attempt_no: 2,
            is_current: true,
            status: "partial",
            provenance: "mock_langfuse_connector",
            connector_id: "conn-1",
            extraction_profile_id: "prof-1",
            extraction_profile_hash: "abc123",
            matched_trace_id: "lf-trace-001",
            correlation_proof: {
              matched_by: "session_id_and_turn_index",
              user_id_inference_used: false,
            },
            raw_trace_artifact_id: "art-1",
            raw_trace_sha256: "deadbeef1234567890",
            parse_status: "ok",
            normalized_evidence: {
              selected_fields: {
                observed_trace_flow: {
                  label: "Luồng quan sát từ trace (Observed Flow)",
                  category: "flow",
                  source_path: "$.metadata.flow",
                  status: "extracted",
                  value: "checkout_flow",
                  required: false,
                },
                prompt_chars: {
                  label: "Số ký tự prompt (Prompt Chars)",
                  category: "metrics",
                  source_path: "$.observations[?(@.type=='GENERATION')].metadata.prompt_chars",
                  status: "extracted",
                  value: 412,
                  required: false,
                },
              },
            },
            normalized_sha256: "norm123",
            missing_evidence_flags: ["card_items"],
            redaction_summary: { redacted_count: 1 },
            poll_attempts: 1,
            idempotent_noop: false,
            error_code: null,
            error_message: null,
            created_at: "2026-12-24T00:00:00Z",
          },
          history: [
            {
              id: "ev-2",
              collection_attempt_no: 2,
              is_current: true,
              status: "partial",
              provenance: "mock_langfuse_connector",
              matched_trace_id: "lf-trace-001",
              raw_trace_sha256: "deadbeef1234567890",
            },
            {
              id: "ev-1",
              collection_attempt_no: 1,
              is_current: false,
              status: "missing",
              provenance: "mock_langfuse_connector",
              matched_trace_id: null,
              raw_trace_sha256: null,
            },
          ],
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      );
    });

    wrap(
      <TurnTraceEvidenceSection
        runId="run-1"
        turnExecutionId="turn-1"
        turnIndex={1}
        traceStatus="partial"
        locale="vi"
      />,
    );

    await waitFor(() => {
      expect(screen.getByText("checkout_flow")).toBeTruthy();
      expect(screen.getByText("412")).toBeTruthy();
    });

    expect(screen.getByTestId("turn-1-missing-flags").textContent).toContain("card_items");
    const detailsEl = screen.getByTestId("turn-1-trace-diagnostics") as HTMLDetailsElement;
    expect(detailsEl.open).toBe(false);

    fireEvent.click(screen.getByTestId("turn-1-refetch-trace-btn"));
    await waitFor(() => {
      const refetchCall = fetchMock.mock.calls.find(([url]) =>
        String(url).endsWith("/trace/refetch"),
      );
      expect(refetchCall).toBeTruthy();
    });
  });

  it("supports no-code field selection, custom JSONPath addition, and lossless JSON toggle in TraceConfigModal", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      if (url.endsWith("/trace-profiles") && init?.method === "POST") {
        return new Response(
          JSON.stringify({
            id: "prof-v2",
            project_id: "proj-1",
            profile_key: "default_chatbot_trace",
            version_number: 2,
            name: "Cấu hình trích xuất Trace chuẩn",
            description: "",
            config: { fields: [] },
            config_hash: "h2",
            is_active: true,
            created_at: "2026-12-24T00:00:00Z",
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      return new Response(JSON.stringify([]), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    });

    const onSaved = vi.fn();
    wrap(
      <TraceConfigModal
        open={true}
        onOpenChange={() => {}}
        projectId="proj-1"
        locale="vi"
        onSaved={onSaved}
      />,
    );

    fireEvent.click(screen.getByTestId("trace-config-profile-tab"));
    fireEvent.change(screen.getByTestId("trace-custom-field-key"), {
      target: { value: "cart_total" },
    });
    fireEvent.change(screen.getByTestId("trace-custom-field-path"), {
      target: { value: "$.output.card_items[0].nested.price" },
    });
    fireEvent.click(screen.getByTestId("add-trace-custom-field-btn"));

    // Toggle to JSON mode and verify custom field preserved losslessly
    fireEvent.click(screen.getByTestId("toggle-trace-json-mode-btn"));
    const textarea = screen.getByTestId("trace-profile-json-textarea") as HTMLTextAreaElement;
    expect(textarea.value).toContain("cart_total");
    expect(textarea.value).toContain("$.output.card_items[0].nested.price");

    fireEvent.click(screen.getByTestId("save-trace-profile-btn"));
    await waitFor(() => {
      expect(onSaved).toHaveBeenCalledWith(undefined, "prof-v2");
    });
  });

  it("previews and commits offline JSON trace import without replaying chatbot", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith("/traces/import/preview")) {
        return new Response(
          JSON.stringify({
            total_records: 1,
            matched_count: 1,
            unmatched_count: 0,
            ambiguous_count: 0,
            malformed_count: 0,
            can_commit: true,
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      return new Response(
        JSON.stringify({ imported_count: 1, chatbot_replayed: false }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      );
    });

    const onImported = vi.fn();
    wrap(
      <OfflineTraceImportModal
        open={true}
        onOpenChange={() => {}}
        runId="run-1"
        locale="vi"
        onImported={onImported}
      />,
    );

    fireEvent.change(screen.getByTestId("offline-trace-json-input"), {
      target: { value: '[{"id":"off-1","sessionId":"s1","turn_index":1}]' },
    });
    fireEvent.click(screen.getByTestId("offline-trace-preview-btn"));
    await waitFor(() => {
      expect(screen.getByTestId("offline-trace-preview-summary").textContent).toContain("Khớp: 1");
    });

    fireEvent.click(screen.getByTestId("offline-trace-commit-btn"));
    await waitFor(() => {
      expect(onImported).toHaveBeenCalled();
    });
  });
});
