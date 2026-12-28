import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ReviewsView } from "../components/ReviewsView";
import { ToastProvider } from "../components/ui";
import { useAppStore } from "../store/useAppStore";

const apiFetchMock = vi.fn();

vi.mock("../api/client", () => ({
  apiFetch: (...args: unknown[]) => apiFetchMock(...args),
  normalizeApiError: (e: unknown) => (e instanceof Error ? e.message : String(e)),
}));

describe("ReviewsView (Phase 6 Blind Review)", () => {
  beforeEach(() => {
    apiFetchMock.mockReset();
    useAppStore.setState({ activeProjectId: "proj-1", locale: "vi" });
  });

  it("hides AI verdict before submit and reveals frozen comparison after blind submit", async () => {
    const lockedItem = {
      id: "item-1",
      queue_id: "q-1",
      project_id: "proj-1",
      run_id: "run-1",
      case_execution_id: "ce-1",
      case_key: "CASE-01",
      conversation_key: "CASE-01",
      stratum_key: "ordering",
      sample_kind: "blind_hidden",
      selection_order: 1,
      review_status: "pending",
      version: 1,
      execution_status: "completed",
      case_title: "Order Test",
      blind_locked: true,
      blind_submitted: false,
      current_human_verdict: null,
      current_review_kind: null,
      ai_comparison: null,
      review_history: [],
      turns: [
        {
          turn_execution_id: "te-1",
          turn_index: 1,
          execution_status: "completed",
          input_text: "Cho toi dat com tam",
          expected_behavior: "Hoi mon cu the",
          expected_output: null,
          actual_response: "Ban muon dat com tam suon hay bi cha?",
          latency_ms: 120,
          error_code: null,
          error_message: null,
          trace_status: "not_configured",
          trace_missing: true,
          trace_source: null,
          trace_provenance: {},
          normalized_trace: null,
        },
      ],
    };

    const unlockedItem = {
      ...lockedItem,
      sample_kind: "random_stratified",
      review_status: "submitted",
      version: 2,
      blind_locked: false,
      blind_submitted: true,
      current_human_verdict: "PASS",
      current_review_kind: "blind_initial",
      ai_comparison: {
        evaluation_job_id: "job-1",
        ai_verdict: "PASS",
        ai_reason: "AI matched expected behavior",
        ai_score: 1.0,
        agreed_with_human: true,
        frozen: true,
      },
      review_history: [
        {
          id: "rev-1",
          queue_item_id: "item-1",
          reviewer_user_id: "u-1",
          reviewer_name: "qc_lead",
          review_kind: "blind_initial",
          is_original_blind: true,
          human_verdict: "PASS",
          reason: "Dung nghiep vu",
          notes: "",
          submitted_at: "2026-12-28T05:00:00Z",
        },
      ],
    };

    apiFetchMock.mockImplementation((url: string) => {
      if (url.endsWith("/review-queues")) {
        return Promise.resolve({
          items: [
            {
              id: "q-1",
              project_id: "proj-1",
              run_id: "run-1",
              evaluation_job_id: "job-1",
              calibration_set_id: null,
              name: "OJT Queue",
              sampling_strategy: "random_stratified",
              sampling_seed: "ojt-seed-v1",
              sampling_version: "p6-sampler-v1",
              status: "active",
              total_items: 1,
              reviewed_items: 0,
              qc_finalized_items: 0,
              created_at: "2026-12-28T05:00:00Z",
            },
          ],
        });
      }
      if (url.endsWith("/runs")) {
        return Promise.resolve({ items: [{ id: "run-1", name: "Run 1", status: "completed" }] });
      }
      if (url.endsWith("/calibration-sets")) {
        return Promise.resolve({ items: [] });
      }
      if (url.endsWith("/review-queues/q-1")) {
        return Promise.resolve({
          id: "q-1",
          project_id: "proj-1",
          run_id: "run-1",
          evaluation_job_id: "job-1",
          calibration_set_id: null,
          name: "OJT Queue",
          sampling_strategy: "random_stratified",
          sampling_seed: "ojt-seed-v1",
          sampling_version: "p6-sampler-v1",
          status: "active",
          total_items: 1,
          reviewed_items: 0,
          qc_finalized_items: 0,
          created_at: "2026-12-28T05:00:00Z",
          items: [lockedItem],
        });
      }
      if (url.endsWith("/items/item-1")) {
        return Promise.resolve(lockedItem);
      }
      if (url.endsWith("/metrics")) {
        return Promise.resolve({
          queue_id: "q-1",
          run_id: "run-1",
          sampling_strategy: "random_stratified",
          sampling_seed: "ojt-seed-v1",
          sampling_version: "p6-sampler-v1",
          random_stratified: {
            total_pool_cases: 1,
            sampled_cases: 1,
            reviewed_cases: 0,
            unreviewed_cases: 1,
            excluded_cases: 0,
            unknown_cases: 0,
            comparable_cases: 0,
            agreement_count: 0,
            agreement_rate: null,
            false_pass_count: 0,
            false_pass_rate: null,
            false_fail_count: 0,
            false_fail_rate: null,
            coverage_rate: 0,
            confusion_matrix: { tp_pass_pass: 0, fp_false_pass: 0, fn_false_fail: 0, tn_fail_fail: 0 },
          },
          priority_critical_fail: {
            total_pool_cases: 0,
            sampled_cases: 0,
            reviewed_cases: 0,
            unreviewed_cases: 0,
            excluded_cases: 0,
            unknown_cases: 0,
            comparable_cases: 0,
            agreement_count: 0,
            agreement_rate: null,
            false_pass_count: 0,
            false_pass_rate: null,
            false_fail_count: 0,
            false_fail_rate: null,
            coverage_rate: null,
            confusion_matrix: { tp_pass_pass: 0, fp_false_pass: 0, fn_false_fail: 0, tn_fail_fail: 0 },
          },
          overall: {
            total_pool_cases: 1,
            sampled_cases: 1,
            reviewed_cases: 0,
            unreviewed_cases: 1,
            excluded_cases: 0,
            unknown_cases: 0,
            comparable_cases: 0,
            agreement_count: 0,
            agreement_rate: null,
            false_pass_count: 0,
            false_pass_rate: null,
            false_fail_count: 0,
            false_fail_rate: null,
            coverage_rate: 0,
            confusion_matrix: { tp_pass_pass: 0, fp_false_pass: 0, fn_false_fail: 0, tn_fail_fail: 0 },
          },
          ojt_gate: {
            status: "pending",
            target_agreement: 0.8,
            min_comparable_cases: 20,
            observed_comparable_cases: 0,
            observed_agreement_rate: null,
            false_pass_count: 0,
            sample_size_limit_note: "OJT threshold note",
            technical_vs_business_note: "Technical vs business note",
          },
        });
      }
      if (url.endsWith("/items/item-1/submit")) {
        return Promise.resolve(unlockedItem);
      }
      return Promise.resolve({});
    });

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={qc}>
        <ToastProvider>
          <ReviewsView />
        </ToastProvider>
      </QueryClientProvider>
    );

    // Before submit: blind lock banner visible, AI comparison hidden
    await waitFor(() => {
      expect(screen.getByTestId("blind-lock-banner")).toBeInTheDocument();
    });
    expect(screen.queryByTestId("blind-unlocked-comparison")).not.toBeInTheDocument();

    // Submit blind review
    fireEvent.change(screen.getByTestId("review-reason-input"), {
      target: { value: "Dung nghiep vu" },
    });
    fireEvent.click(screen.getByTestId("btn-submit-blind-review"));

    // After submit: AI comparison & history unlocked
    await waitFor(() => {
      expect(screen.getByTestId("blind-unlocked-comparison")).toBeInTheDocument();
    });
    expect(screen.getByText("AI matched expected behavior")).toBeInTheDocument();
    expect(screen.getByTestId("review-history-list")).toBeInTheDocument();
  });
});
