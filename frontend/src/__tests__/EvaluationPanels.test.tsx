import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import {
  CaseEvaluationSection,
  RunEvaluationSummaryBar,
  TurnEvaluationSection,
  type RunEvaluationOverview,
} from "../components/evaluations/EvaluationPanels";

const SAMPLE_OVERVIEW: RunEvaluationOverview = {
  run_id: "run-1",
  has_evaluation: true,
  latest_job: {
    id: "job-1",
    run_id: "run-1",
    evaluation_attempt_no: 1,
    status: "completed",
    config_hash: "abc123",
    judge_enabled: false,
    judge_model_id: null,
    same_model_disclosure: false,
    summary: {
      total_cases: 12,
      pass_count: 10,
      fail_count: 1,
      not_evaluated_count: 1,
      na_count: 0,
      evaluation_error_count: 0,
      pass_rate: 0.9091,
      chatbot_replayed: false,
    },
  },
  jobs: [{ id: "job-1", evaluation_attempt_no: 1, status: "completed", judge_enabled: false }],
  case_results: {
    "ce-1": {
      id: "res-case-1",
      scope: "case",
      criterion_code: "__case_aggregate__",
      evaluator_kind: "deterministic",
      evaluator_version: "1.0.0",
      requirement_level: "required",
      verdict: "PASS",
      numeric_score: 1.0,
      categorical_label: null,
      reason: "All evaluated turns, case, and conversation criteria passed.",
      reason_code: "CASE_PASSED",
      evidence: [],
      provenance: {},
    },
  },
  turn_results: {
    "turn-1": {
      id: "res-turn-1",
      scope: "turn",
      criterion_code: "__turn_aggregate__",
      evaluator_kind: "deterministic",
      evaluator_version: "1.0.0",
      requirement_level: "required",
      verdict: "PASS",
      numeric_score: 1.0,
      categorical_label: null,
      reason: "All mandatory criteria passed.",
      reason_code: "ALL_MANDATORY_PASSED",
      evidence: [],
      provenance: {},
    },
  },
  criteria_by_turn: {
    "turn-1": [
      {
        id: "res-c1",
        scope: "criterion",
        criterion_code: "resp_non_empty",
        evaluator_kind: "deterministic",
        evaluator_version: "1.0.0",
        requirement_level: "required",
        verdict: "PASS",
        numeric_score: 1.0,
        categorical_label: "regex_match",
        reason: "Regex matched.",
        reason_code: "REGEX_OK",
        evidence: [],
        provenance: {},
      },
      {
        id: "res-c2",
        scope: "criterion",
        criterion_code: "judge_rubric",
        evaluator_kind: "llm_judge",
        evaluator_version: "1.0.0",
        requirement_level: "optional",
        verdict: "NOT_EVALUATED",
        numeric_score: null,
        categorical_label: null,
        reason: "LLM-as-Judge is disabled (OFF by default).",
        reason_code: "JUDGE_DISABLED",
        evidence: [],
        provenance: {},
      },
    ],
  },
  case_criteria_by_case: {
    "ce-1": [
      {
        id: "res-cc-1",
        scope: "case_criterion",
        criterion_code: "case_final_contract",
        evaluator_kind: "deterministic",
        evaluator_version: "1.0.0",
        requirement_level: "required",
        verdict: "PASS",
        numeric_score: 1.0,
        categorical_label: "exact_match",
        reason: "Final case output matched.",
        reason_code: "EXACT_MATCH_OK",
        evidence: [],
        provenance: {},
      },
    ],
  },
  conversation_criteria_by_case: {
    "ce-1": [
      {
        id: "res-conv-1",
        scope: "conversation",
        criterion_code: "reset_isolation",
        evaluator_kind: "deterministic",
        evaluator_version: "1.0.0",
        requirement_level: "critical",
        verdict: "PASS",
        numeric_score: 1.0,
        categorical_label: null,
        reason: "Verified $RESET session isolation.",
        reason_code: "RESET_ISOLATION_OK",
        evidence: [],
        provenance: {},
      },
    ],
  },
};

describe("Phase 5 EvaluationPanels UI (R11, R12, P5-AC06)", () => {
  it("renders RunEvaluationSummaryBar with Judge OFF, counts, and Pass Rate in Vietnamese", () => {
    render(<RunEvaluationSummaryBar overview={SAMPLE_OVERVIEW} locale="vi" />);
    expect(screen.getByTestId("run-evaluation-summary")).toBeTruthy();
    expect(screen.getByText(/Judge: Tắt/i)).toBeTruthy();
    expect(screen.getByText(/PASS: 10/)).toBeTruthy();
    expect(screen.getByText(/FAIL: 1/)).toBeTruthy();
    expect(screen.getByText(/90\.9%/)).toBeTruthy();
  });

  it("renders TurnEvaluationSection with deterministic PASS and disabled Judge NOT_EVALUATED", () => {
    render(
      <TurnEvaluationSection
        turnExecutionId="turn-1"
        turnIndex={1}
        overview={SAMPLE_OVERVIEW}
        locale="vi"
      />,
    );
    expect(screen.getByTestId("turn-1-evaluation")).toBeTruthy();
    expect(screen.getByText("resp_non_empty")).toBeTruthy();
    expect(screen.getByText("judge_rubric")).toBeTruthy();
    expect(screen.getByText("NOT_EVALUATED")).toBeTruthy();
  });

  it("renders CaseEvaluationSection with case and conversation scope criteria and Mock Judge disclosure", () => {
    render(
      <>
        <RunEvaluationSummaryBar
          overview={{
            ...SAMPLE_OVERVIEW,
            latest_job: {
              ...SAMPLE_OVERVIEW.latest_job!,
              judge_enabled: true,
              judge_model_id: "gemini-2.5-flash",
            },
          }}
          locale="vi"
        />
        <CaseEvaluationSection caseExecutionId="ce-1" overview={SAMPLE_OVERVIEW} locale="vi" />
      </>,
    );
    expect(screen.getByTestId("eval-judge-disclosure").textContent).toContain("Mock Offline");
    expect(screen.getByTestId("case-evaluation-section")).toBeTruthy();
    expect(screen.getByTestId("scoped-criterion-case_final_contract")).toBeTruthy();
    expect(screen.getByTestId("scoped-criterion-reset_isolation")).toBeTruthy();
  });

  it("renders Live Judge disclosure with calls, tokens, and explicit unknown cost (P51-AC04)", () => {
    render(
      <RunEvaluationSummaryBar
        overview={{
          ...SAMPLE_OVERVIEW,
          latest_job: {
            ...SAMPLE_OVERVIEW.latest_job!,
            judge_enabled: true,
            judge_mode: "live_authorized",
            judge_model_id: "gemini-3.5-flash",
            summary: {
              ...SAMPLE_OVERVIEW.latest_job!.summary,
              judge_mode: "live_authorized",
              live_judge_usage: {
                requests_used: 2,
                max_requests: 3,
                total_tokens: 410,
                cost_classification: "unknown",
                actual_cost_usd: null,
                budget_stopped: false,
              },
            },
          },
        }}
        locale="vi"
      />,
    );
    expect(screen.getByTestId("eval-judge-disclosure").textContent).toContain("Judge: Live (gemini-3.5-flash)");
    const usageTxt = screen.getByTestId("eval-live-usage-disclosure").textContent || "";
    expect(usageTxt).toContain("2/3");
    expect(usageTxt).toContain("410");
    expect(usageTxt).toContain("Chưa xác định");
  });
});
