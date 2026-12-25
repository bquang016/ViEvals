import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, Code2, Play, Plus, Scale, ShieldAlert, SlidersHorizontal, Trash2 } from "lucide-react";
import { useEffect, useState } from "react";
import { apiFetch, normalizeApiError } from "../../api/client";
import { ErrorBanner } from "../shared";
import {
  Button,
  Checkbox,
  FormField,
  Input,
  ModalDialog,
  SelectMenu,
  SemanticBadge,
  Textarea,
  type SemanticBadgeTone,
} from "../ui";

export interface CriterionSpecItem {
  criterion_code: string;
  label?: string;
  evaluator_type:
    | "exact_match"
    | "contains"
    | "regex"
    | "jsonpath"
    | "json_schema"
    | "tool_trace"
    | "conversation_scope"
    | "llm_judge";
  scope: "turn" | "case" | "conversation";
  requirement_level: "critical" | "required" | "optional";
  weight?: number;
  enabled?: boolean;
  config: Record<string, unknown>;
}

export interface EvaluatorTemplateItem {
  template_id: string;
  name: string;
  description: string;
  criteria: CriterionSpecItem[];
}

export interface EvaluatorProfileItem {
  id: string;
  project_id: string;
  name: string;
  version_number: number;
  description: string;
  judge_enabled_default: boolean;
  config: {
    judge_enabled?: boolean;
    criteria?: CriterionSpecItem[];
    [key: string]: unknown;
  };
  config_hash: string;
}

export interface EvaluationResultItem {
  id: string;
  scope: string;
  criterion_code: string;
  evaluator_kind: "deterministic" | "llm_judge";
  evaluator_version: string;
  requirement_level: "critical" | "required" | "optional";
  verdict: "PASS" | "FAIL" | "N/A" | "NOT_EVALUATED" | "EVALUATION_ERROR";
  numeric_score: number | null;
  categorical_label: string | null;
  reason: string;
  reason_code: string | null;
  evidence: Array<Record<string, string>>;
  provenance: Record<string, unknown>;
}

export interface RunEvaluationOverview {
  run_id: string;
  has_evaluation: boolean;
  latest_job: {
    id: string;
    run_id: string;
    evaluation_attempt_no: number;
    status: string;
    config_hash: string;
    judge_enabled: boolean;
    judge_mode?: string;
    judge_model_id: string | null;
    same_model_disclosure: boolean;
    summary: {
      total_cases?: number;
      pass_count?: number;
      fail_count?: number;
      not_evaluated_count?: number;
      na_count?: number;
      evaluation_error_count?: number;
      pass_rate?: number | null;
      judge_mode?: string;
      chatbot_replayed?: boolean;
      live_judge_usage?: {
        requests_used?: number;
        max_requests?: number | null;
        total_tokens?: number | null;
        cost_classification?: string;
        actual_cost_usd?: number | null;
        budget_stopped?: boolean;
      };
    };
  } | null;
  jobs: Array<{ id: string; evaluation_attempt_no: number; status: string; judge_enabled: boolean }>;
  case_results: Record<string, EvaluationResultItem>;
  turn_results: Record<string, EvaluationResultItem>;
  criteria_by_turn: Record<string, EvaluationResultItem[]>;
  case_criteria_by_case?: Record<string, EvaluationResultItem[]>;
  conversation_criteria_by_case: Record<string, EvaluationResultItem[]>;
}

export function verdictTone(verdict: string): SemanticBadgeTone {
  switch (verdict) {
    case "PASS":
      return "pass";
    case "FAIL":
    case "EVALUATION_ERROR":
      return "fail";
    case "NOT_EVALUATED":
      return "not_evaluated";
    default:
      return "neutral";
  }
}

export function RunEvaluationSummaryBar({
  overview,
  locale,
}: {
  overview: RunEvaluationOverview | undefined;
  locale: "vi" | "en";
}) {
  const isVi = locale === "vi";
  if (!overview || !overview.has_evaluation || !overview.latest_job) {
    return null;
  }
  const job = overview.latest_job;
  const s = job.summary || {};
  const passRatePct =
    typeof s.pass_rate === "number" ? `${(s.pass_rate * 100).toFixed(1)}%` : "N/A";

  return (
    <div
      data-testid="run-evaluation-summary"
      className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-[var(--ve-border-subtle)] bg-[var(--ve-bg-subtle)] px-3 py-2 text-xs"
    >
      <div className="flex flex-wrap items-center gap-2">
        <span className="inline-flex items-center gap-1 font-semibold text-[var(--ve-text-primary)]">
          <Scale className="h-3.5 w-3.5" aria-hidden="true" />
          {isVi ? "Kết quả đánh giá" : "Evaluation"} #{job.evaluation_attempt_no}
        </span>
        <SemanticBadge variant="soft" tone={job.status === "completed" ? "pass" : "running"}>
          {job.status}
        </SemanticBadge>
        <span data-testid="eval-judge-disclosure">
          <SemanticBadge
            variant="outline"
            tone={
              job.judge_mode === "live_authorized"
                ? "uncertain"
                : job.judge_enabled
                  ? "running"
                  : "neutral"
            }
          >
            {job.judge_mode === "live_authorized"
              ? isVi
                ? `Judge: Live (${job.judge_model_id || "không khả dụng"})`
                : `Judge: Live (${job.judge_model_id || "unavailable"})`
              : job.judge_enabled
                ? isVi
                  ? `Judge: Mock Offline (${job.judge_model_id || "không khả dụng"}) — 0 live calls`
                  : `Judge: Mock Offline (${job.judge_model_id || "unavailable"}) — 0 live calls`
                : isVi
                  ? "Judge: Tắt (mặc định)"
                  : "Judge: OFF (default)"}
          </SemanticBadge>
        </span>
        {s.live_judge_usage && (
          <span
            data-testid="eval-live-usage-disclosure"
            className="font-mono text-[11px] tabular-nums text-[var(--ve-text-muted)]"
          >
            {isVi ? "Gọi Judge:" : "Judge calls:"} {s.live_judge_usage.requests_used ?? 0}/
            {s.live_judge_usage.max_requests ?? "?"} ·{" "}
            {isVi ? "Tokens:" : "Tokens:"} {s.live_judge_usage.total_tokens ?? "unknown"} ·{" "}
            {isVi ? "Chi phí:" : "Cost:"}{" "}
            {s.live_judge_usage.cost_classification === "actual" &&
            s.live_judge_usage.actual_cost_usd != null
              ? `$${s.live_judge_usage.actual_cost_usd.toFixed(6)}`
              : "unknown"}
          </span>
        )}
        {job.same_model_disclosure && (
          <SemanticBadge variant="soft" tone="uncertain">
            {isVi ? "Cùng model với target" : "Same model as target"}
          </SemanticBadge>
        )}
      </div>
      <div className="flex flex-wrap items-center gap-3 font-mono tabular-nums text-[var(--ve-text-secondary)]">
        <span className="text-[var(--ve-success-text)]">PASS: {s.pass_count ?? 0}</span>
        <span className="text-[var(--ve-danger-text)]">FAIL: {s.fail_count ?? 0}</span>
        <span>NOT_EVAL: {s.not_evaluated_count ?? 0}</span>
        <span>N/A: {s.na_count ?? 0}</span>
        <span>ERR: {s.evaluation_error_count ?? 0}</span>
        <strong className="text-[var(--ve-text-primary)]">
          {isVi ? "Tỷ lệ đạt:" : "Pass Rate:"} {passRatePct}
        </strong>
      </div>
    </div>
  );
}

export function CaseEvaluationSection({
  caseExecutionId,
  overview,
  locale,
}: {
  caseExecutionId: string;
  overview: RunEvaluationOverview | undefined;
  locale: "vi" | "en";
}) {
  const isVi = locale === "vi";
  if (!overview || !overview.has_evaluation) {
    return null;
  }
  const caseAgg = overview.case_results[caseExecutionId];
  const caseCriteria = overview.case_criteria_by_case?.[caseExecutionId] ?? [];
  const convCriteria = overview.conversation_criteria_by_case[caseExecutionId] ?? [];
  if (!caseAgg && caseCriteria.length === 0 && convCriteria.length === 0) {
    return null;
  }

  const scopedItems = [
    ...caseCriteria.map((c) => ({ ...c, scopeBadge: "case" })),
    ...convCriteria.map((c) => ({ ...c, scopeBadge: "conversation" })),
  ];

  return (
    <div
      data-testid="case-evaluation-section"
      className="space-y-1.5 rounded-md border border-[var(--ve-border-subtle)] bg-[var(--ve-bg-subtle)] p-2.5 text-xs"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-1.5 text-[11px] font-semibold text-[var(--ve-text-secondary)]">
          <Scale className="h-3.5 w-3.5" aria-hidden="true" />
          {isVi ? "Tổng hợp đánh giá Case & Hội thoại" : "Case & Conversation Evaluation Summary"}
        </div>
        {caseAgg && (
          <div className="flex items-center gap-2">
            <SemanticBadge variant="soft" tone={verdictTone(caseAgg.verdict)}>
              {caseAgg.verdict}
            </SemanticBadge>
            {caseAgg.numeric_score !== null && (
              <span className="font-mono text-[11px] tabular-nums text-[var(--ve-text-muted)]">
                {isVi ? "Điểm:" : "Score:"} {caseAgg.numeric_score}
              </span>
            )}
          </div>
        )}
      </div>
      {caseAgg?.reason && (
        <div className="text-[11px] text-[var(--ve-text-secondary)]">{caseAgg.reason}</div>
      )}
      {scopedItems.length > 0 && (
        <div className="space-y-1 pt-1">
          {scopedItems.map((c) => (
            <div
              key={c.id}
              data-testid={`scoped-criterion-${c.criterion_code}`}
              className="flex flex-wrap items-start justify-between gap-2 rounded border border-[var(--ve-border-subtle)] bg-[var(--ve-bg-elevated)] px-2 py-1.5 text-[11px]"
            >
              <div className="space-y-0.5">
                <div className="flex flex-wrap items-center gap-1.5">
                  <span className="font-mono font-medium text-[var(--ve-text-primary)]">
                    {c.criterion_code}
                  </span>
                  <SemanticBadge variant="outline" tone="neutral">
                    {c.scopeBadge}
                  </SemanticBadge>
                  <SemanticBadge variant="outline" tone="neutral">
                    {c.requirement_level}
                  </SemanticBadge>
                  <SemanticBadge variant="outline" tone="neutral">
                    {c.evaluator_kind}
                  </SemanticBadge>
                </div>
                <div className="text-[var(--ve-text-secondary)]">{c.reason}</div>
              </div>
              <SemanticBadge variant="soft" tone={verdictTone(c.verdict)}>
                {c.verdict}
              </SemanticBadge>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

export function TurnEvaluationSection({
  turnExecutionId,
  turnIndex,
  overview,
  locale,
}: {
  turnExecutionId: string;
  turnIndex: number;
  overview: RunEvaluationOverview | undefined;
  locale: "vi" | "en";
}) {
  const isVi = locale === "vi";
  if (!overview || !overview.has_evaluation) {
    return null;
  }
  const turnAgg = overview.turn_results[turnExecutionId];
  const criteria = overview.criteria_by_turn[turnExecutionId] ?? [];
  if (!turnAgg && criteria.length === 0) {
    return null;
  }

  return (
    <div
      data-testid={`turn-${turnIndex}-evaluation`}
      className="space-y-1.5 rounded-md border border-[var(--ve-border-subtle)] bg-[var(--ve-bg-subtle)] p-2.5"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-1.5 text-[11px] font-semibold text-[var(--ve-text-secondary)]">
          <Scale className="h-3.5 w-3.5" />
          {isVi ? "Đánh giá tự động (Evaluation Verdict)" : "Evaluation Verdict"}
        </div>
        {turnAgg && (
          <div className="flex items-center gap-2">
            <SemanticBadge variant="soft" tone={verdictTone(turnAgg.verdict)}>
              {turnAgg.verdict}
            </SemanticBadge>
            {turnAgg.numeric_score !== null && (
              <span className="font-mono text-[11px] tabular-nums text-[var(--ve-text-muted)]">
                {isVi ? "Điểm:" : "Score:"} {turnAgg.numeric_score}
              </span>
            )}
          </div>
        )}
      </div>

      {turnAgg?.reason && (
        <div className="text-[11px] text-[var(--ve-text-secondary)]">{turnAgg.reason}</div>
      )}

      {criteria.length > 0 && (
        <div className="space-y-1 pt-1">
          {criteria.map((c) => (
            <div
              key={c.id}
              className="flex flex-wrap items-start justify-between gap-2 rounded border border-[var(--ve-border-subtle)] bg-[var(--ve-bg-elevated)] px-2 py-1.5 text-[11px]"
            >
              <div className="space-y-0.5">
                <div className="flex flex-wrap items-center gap-1.5">
                  <span className="font-mono font-medium text-[var(--ve-text-primary)]">
                    {c.criterion_code}
                  </span>
                  <SemanticBadge variant="outline" tone="neutral">
                    {c.requirement_level}
                  </SemanticBadge>
                  <SemanticBadge variant="outline" tone="neutral">
                    {c.evaluator_kind}
                  </SemanticBadge>
                </div>
                <div className="text-[var(--ve-text-secondary)]">{c.reason}</div>
              </div>
              <div className="flex items-center gap-1.5">
                <SemanticBadge variant="soft" tone={verdictTone(c.verdict)}>
                  {c.verdict}
                </SemanticBadge>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

export function EvaluationConfigModal({
  open,
  onOpenChange,
  projectId,
  runId,
  locale,
  onEvaluated,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  projectId: string;
  runId: string;
  locale: "vi" | "en";
  onEvaluated: () => void;
}) {
  const isVi = locale === "vi";
  const queryClient = useQueryClient();

  const [profileName, setProfileName] = useState("Bộ tiêu chí đánh giá Hybrid");
  const [judgeMode, setJudgeMode] = useState<"off" | "mock" | "live">("off");
  const [judgeProviderId, setJudgeProviderId] = useState("");
  const [judgeModelId, setJudgeModelId] = useState("");
  const [feeWarningAck, setFeeWarningAck] = useState(false);
  const [maxJudgeRequests, setMaxJudgeRequests] = useState("3");
  const [maxOutputTokens, setMaxOutputTokens] = useState("512");
  const judgeEnabled = judgeMode !== "off";
  const [advancedJsonMode, setAdvancedJsonMode] = useState(false);
  const [criteria, setCriteria] = useState<CriterionSpecItem[]>([
    {
      criterion_code: "resp_non_empty",
      label: "Có phản hồi thực tế",
      evaluator_type: "regex",
      scope: "turn",
      requirement_level: "required",
      config: { pattern: ".{5,}" },
    },
    {
      criterion_code: "no_internal_error",
      label: "Không lộ lỗi kỹ thuật nội bộ",
      evaluator_type: "contains",
      scope: "turn",
      requirement_level: "critical",
      config: {
        keywords: ["Traceback (most recent call last)", "HTTPException"],
        match_mode: "any",
        negate: true,
      },
    },
  ]);
  const [rawJson, setRawJson] = useState("");
  const [errMsg, setErrMsg] = useState<string | null>(null);

  const templatesQuery = useQuery({
    queryKey: ["evaluator-templates", projectId],
    queryFn: () =>
      apiFetch<{ templates: EvaluatorTemplateItem[] }>(
        `/api/v1/projects/${projectId}/evaluators/templates`
      ),
    enabled: open && Boolean(projectId),
  });

  const profilesQuery = useQuery({
    queryKey: ["evaluator-profiles", projectId],
    queryFn: () =>
      apiFetch<{ evaluators: EvaluatorProfileItem[] }>(`/api/v1/projects/${projectId}/evaluators`),
    enabled: open && Boolean(projectId),
  });

  const providersQuery = useQuery({
    queryKey: ["eval-modal-providers", projectId],
    queryFn: () =>
      apiFetch<
        Array<{
          id: string;
          name: string;
          provider_type: string;
          is_enabled: boolean;
          selected_model_id?: string | null;
          discovered_models?: Array<{ model_id?: string; id?: string; judge_eligible?: boolean }>;
        }>
      >("/api/v1/providers"),
    enabled: open && judgeMode !== "off",
  });

  const selectedProvider = (providersQuery.data ?? []).find((p) => p.id === judgeProviderId);
  const eligibleModels = (selectedProvider?.discovered_models ?? [])
    .filter((m) => m.judge_eligible === true)
    .map((m) => String(m.model_id || m.id || "").trim())
    .filter(Boolean);

  useEffect(() => {
    if (advancedJsonMode) {
      setRawJson(
        JSON.stringify(
          {
            judge_enabled: judgeEnabled,
            judge_mode: judgeMode,
            judge_provider_profile_id: judgeProviderId || null,
            judge_model_id: judgeModelId || null,
            judge_budget: {
              fee_warning_acknowledged: feeWarningAck,
              max_judge_requests: maxJudgeRequests ? Number(maxJudgeRequests) : null,
              max_output_tokens: Number(maxOutputTokens || "512"),
            },
            criteria,
          },
          null,
          2,
        ),
      );
    }
  }, [
    advancedJsonMode,
    judgeEnabled,
    judgeMode,
    judgeProviderId,
    judgeModelId,
    feeWarningAck,
    maxJudgeRequests,
    maxOutputTokens,
    criteria,
  ]);

  const buildPayloadConfig = (): Record<string, unknown> => {
    if (advancedJsonMode) {
      const parsed = JSON.parse(rawJson || "{}") as Record<string, unknown>;
      return parsed;
    }
    return {
      profile_name: profileName,
      judge_enabled: judgeEnabled,
      judge_mode: judgeMode,
      judge_provider_profile_id: judgeProviderId || null,
      judge_model_id: judgeModelId || null,
      criteria,
    };
  };

  const saveProfileMutation = useMutation({
    mutationFn: async () => {
      const cfg = buildPayloadConfig();
      return apiFetch<EvaluatorProfileItem>(`/api/v1/projects/${projectId}/evaluators`, {
        method: "POST",
        body: JSON.stringify({
          name: profileName.trim() || "Bộ tiêu chí Hybrid",
          description: isVi ? "Tạo từ giao diện No-code" : "Created from no-code UI",
          config: cfg,
        }),
      });
    },
    onSuccess: () => {
      setErrMsg(null);
      void queryClient.invalidateQueries({ queryKey: ["evaluator-profiles", projectId] });
    },
    onError: (e) => setErrMsg(normalizeApiError(e).message),
  });

  const evaluateRunMutation = useMutation({
    mutationFn: async () => {
      const cfg = buildPayloadConfig();
      const parsedMaxReq = maxJudgeRequests.trim() ? Number(maxJudgeRequests) : null;
      return apiFetch(`/api/v1/runs/${runId}/evaluate`, {
        method: "POST",
        body: JSON.stringify({
          inline_config: cfg,
          judge_enabled: judgeEnabled,
          judge_mode: judgeMode,
          judge_provider_profile_id: judgeProviderId || null,
          judge_model_id: judgeModelId || null,
          fee_warning_acknowledged: judgeMode === "live" ? feeWarningAck : false,
          max_judge_requests: judgeMode === "live" ? parsedMaxReq : null,
          max_output_tokens: Number(maxOutputTokens || "512"),
          force_re_evaluate: true,
          execute_inline: true,
        }),
      });
    },
    onSuccess: () => {
      setErrMsg(null);
      void queryClient.invalidateQueries({ queryKey: ["run-evaluations", runId] });
      onEvaluated();
      onOpenChange(false);
    },
    onError: (e) => setErrMsg(normalizeApiError(e).message),
  });

  const applyTemplate = (tplId: string) => {
    const tpl = templatesQuery.data?.templates.find((t) => t.template_id === tplId);
    if (!tpl) return;
    setProfileName(tpl.name);
    setCriteria(tpl.criteria);
  };

  const applySavedProfile = (profId: string) => {
    const prof = profilesQuery.data?.evaluators.find((p) => p.id === profId);
    if (!prof) return;
    setProfileName(prof.name);
    setJudgeMode(prof.config?.judge_enabled ? "mock" : "off");
    if (Array.isArray(prof.config?.criteria)) {
      setCriteria(prof.config.criteria);
    }
  };

  const addCriterion = () => {
    setCriteria((prev) => [
      ...prev,
      {
        criterion_code: `criterion_${prev.length + 1}`,
        label: isVi ? `Tiêu chí ${prev.length + 1}` : `Criterion ${prev.length + 1}`,
        evaluator_type: "contains",
        scope: "turn",
        requirement_level: "required",
        config: { keywords: [""], match_mode: "all" },
      },
    ]);
  };

  return (
    <ModalDialog
      open={open}
      onOpenChange={onOpenChange}
      className="max-w-2xl"
      title={isVi ? "Cấu hình & Chấm điểm lần chạy (Hybrid Evaluation)" : "Configure & Evaluate Run"}
      description={
        isVi
          ? "Chấm điểm bằng tiêu chí tất định trước, LLM Judge tùy chọn (mặc định tắt). Tuyệt đối không gọi lại chatbot."
          : "Deterministic-first evaluation with optional LLM Judge (OFF by default). Never replays the chatbot."
      }
    >
      <div className="space-y-3">
        {errMsg && <ErrorBanner message={errMsg} />}

        <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
          <FormField label={isVi ? "Mẫu tiêu chí có sẵn" : "Built-in Templates"}>
            <SelectMenu
              ariaLabel="Built-in evaluator template"
              value=""
              placeholder={isVi ? "Chọn mẫu để áp dụng nhanh..." : "Select a template..."}
              onChange={applyTemplate}
              options={(templatesQuery.data?.templates ?? []).map((t) => ({
                value: t.template_id,
                label: t.name,
              }))}
            />
          </FormField>
          <FormField label={isVi ? "Bộ tiêu chí đã lưu" : "Saved Profiles"}>
            <SelectMenu
              ariaLabel="Saved evaluator profile"
              value=""
              placeholder={isVi ? "Chọn bộ tiêu chí đã lưu..." : "Select saved profile..."}
              onChange={applySavedProfile}
              options={(profilesQuery.data?.evaluators ?? []).map((p) => ({
                value: p.id,
                label: `${p.name} (v${p.version_number})`,
              }))}
            />
          </FormField>
        </div>

        <FormField label={isVi ? "Tên bộ tiêu chí" : "Profile Name"}>
          <Input value={profileName} onChange={(e) => setProfileName(e.target.value)} />
        </FormField>

        <div className="space-y-2.5 rounded-md border border-[var(--ve-border-subtle)] bg-[var(--ve-bg-subtle)] p-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="min-w-[260px] flex-1">
              <FormField label={isVi ? "Chế độ LLM-as-Judge (mặc định TẮT)" : "LLM-as-Judge Mode (OFF by default)"}>
                <SelectMenu
                  ariaLabel="LLM Judge mode"
                  value={judgeMode}
                  onChange={(val) => {
                    const nextMode = val as "off" | "mock" | "live";
                    setJudgeMode(nextMode);
                    if (nextMode !== "live") setFeeWarningAck(false);
                  }}
                  options={[
                    { value: "off", label: isVi ? "Tắt (mặc định — $0)" : "OFF (default — $0)" },
                    { value: "mock", label: isVi ? "Mock Offline (0 live calls — $0)" : "Mock Offline (0 live calls — $0)" },
                    { value: "live", label: isVi ? "Live LLM Judge (Opt-in, có phát sinh chi phí)" : "Live LLM Judge (Opt-in, may incur fees)" },
                  ]}
                />
              </FormField>
            </div>
            <Button
              size="sm"
              variant="secondary"
              data-testid="toggle-eval-json-btn"
              onClick={() => setAdvancedJsonMode((v) => !v)}
            >
              {advancedJsonMode ? (
                <>
                  <SlidersHorizontal className="mr-1 h-3.5 w-3.5" aria-hidden="true" />
                  {isVi ? "Chế độ No-code" : "No-code Form"}
                </>
              ) : (
                <>
                  <Code2 className="mr-1 h-3.5 w-3.5" aria-hidden="true" />
                  {isVi ? "JSON nâng cao" : "Advanced JSON"}
                </>
              )}
            </Button>
          </div>

          {judgeMode !== "off" && (
            <div className="grid grid-cols-1 gap-2 md:grid-cols-2">
              <FormField label={isVi ? "Provider Profile (đã cấp phép)" : "Provider Profile"}>
                <SelectMenu
                  ariaLabel="Judge provider profile"
                  value={judgeProviderId}
                  placeholder={isVi ? "Chọn Provider..." : "Select Provider..."}
                  onChange={(val) => {
                    setJudgeProviderId(val);
                    const p = (providersQuery.data ?? []).find((x) => x.id === val);
                    setJudgeModelId(p?.selected_model_id || "");
                  }}
                  options={(providersQuery.data ?? [])
                    .filter((p) => p.is_enabled)
                    .map((p) => ({ value: p.id, label: `${p.name} (${p.provider_type})` }))}
                />
              </FormField>
              <FormField label={isVi ? "Model đã khám phá (chỉ chọn từ catalog)" : "Discovered Model (catalog only)"}>
                <SelectMenu
                  ariaLabel="Judge discovered model"
                  value={judgeModelId}
                  placeholder={
                    eligibleModels.length > 0
                      ? isVi
                        ? "Chọn model..."
                        : "Select model..."
                      : isVi
                        ? "Chưa có model judge_eligible"
                        : "No judge_eligible models"
                  }
                  onChange={setJudgeModelId}
                  options={eligibleModels.map((m) => ({ value: m, label: m }))}
                />
              </FormField>
            </div>
          )}

          {judgeMode === "live" && (
            <div
              data-testid="live-judge-opt-in-panel"
              className="space-y-2 rounded border border-[var(--ve-warning-border,var(--ve-border-default))] bg-[var(--ve-bg-elevated)] p-2.5 text-xs"
            >
              <div className="grid grid-cols-1 gap-2 md:grid-cols-2">
                <FormField label={isVi ? "Giới hạn số lượt gọi Live Judge (bắt buộc)" : "Max Live Judge Requests (required)"}>
                  <Input
                    type="number"
                    min={1}
                    max={500}
                    value={maxJudgeRequests}
                    onChange={(e) => setMaxJudgeRequests(e.target.value)}
                  />
                </FormField>
                <FormField label={isVi ? "Trần output tokens / lượt (64–2048)" : "Max Output Tokens / Call (64–2048)"}>
                  <Input
                    type="number"
                    min={64}
                    max={2048}
                    value={maxOutputTokens}
                    onChange={(e) => setMaxOutputTokens(e.target.value)}
                  />
                </FormField>
              </div>
              <Checkbox
                checked={feeWarningAck}
                onChange={(e) => setFeeWarningAck(e.target.checked)}
                label={
                  isVi
                    ? "Tôi xác nhận bật Live LLM Judge có thể phát sinh chi phí và chấp nhận dừng ngay khi chạm trần giới hạn."
                    : "I acknowledge Live LLM Judge may incur provider fees and stops when caps are reached."
                }
              />
            </div>
          )}
        </div>

        {advancedJsonMode ? (
          <FormField label={isVi ? "Cấu hình JSON nguyên vẹn (Lossless)" : "Lossless JSON Config"}>
            <Textarea
              rows={10}
              className="font-mono text-xs"
              value={rawJson}
              onChange={(e) => setRawJson(e.target.value)}
            />
          </FormField>
        ) : (
          <div className="space-y-2">
            <div className="flex items-center justify-between">
              <span className="text-xs font-medium text-[var(--ve-text-secondary)]">
                {isVi ? `Danh sách tiêu chí (${criteria.length})` : `Criteria (${criteria.length})`}
              </span>
              <Button size="sm" variant="secondary" onClick={addCriterion}>
                <Plus className="mr-1 h-3 w-3" />
                {isVi ? "Thêm tiêu chí" : "Add Criterion"}
              </Button>
            </div>
            <div className="max-h-60 space-y-2 overflow-y-auto pr-1">
              {criteria.map((c, idx) => (
                <div
                  key={`${c.criterion_code}-${idx}`}
                  className="grid grid-cols-1 gap-2 rounded-md border border-[var(--ve-border-subtle)] bg-[var(--ve-bg-elevated)] p-2 md:grid-cols-12"
                >
                  <div className="md:col-span-3">
                    <Input
                      value={c.criterion_code}
                      onChange={(e) => {
                        const val = e.target.value;
                        setCriteria((prev) =>
                          prev.map((item, i) => (i === idx ? { ...item, criterion_code: val } : item))
                        );
                      }}
                    />
                  </div>
                  <div className="md:col-span-3">
                    <SelectMenu
                      ariaLabel="Evaluator type"
                      value={c.evaluator_type}
                      onChange={(val) =>
                        setCriteria((prev) =>
                          prev.map((item, i) =>
                            i === idx
                              ? { ...item, evaluator_type: val as CriterionSpecItem["evaluator_type"] }
                              : item
                          )
                        )
                      }
                      options={[
                        { value: "exact_match", label: "Exact Match" },
                        { value: "contains", label: "Contains / Keywords" },
                        { value: "regex", label: "Safe Regex" },
                        { value: "jsonpath", label: "JSONPath" },
                        { value: "json_schema", label: "JSON Schema" },
                        { value: "tool_trace", label: "Tool & Trace (P4.2)" },
                        { value: "conversation_scope", label: "Conversation / $RESET" },
                        { value: "llm_judge", label: "LLM Judge (Optional)" },
                      ]}
                    />
                  </div>
                  <div className="md:col-span-2">
                    <SelectMenu
                      ariaLabel="Criterion scope"
                      value={c.scope}
                      onChange={(val) =>
                        setCriteria((prev) =>
                          prev.map((item, i) =>
                            i === idx
                              ? { ...item, scope: val as CriterionSpecItem["scope"] }
                              : item
                          )
                        )
                      }
                      options={[
                        { value: "turn", label: "Turn" },
                        { value: "case", label: "Case" },
                        { value: "conversation", label: "Conversation" },
                      ]}
                    />
                  </div>
                  <div className="md:col-span-3">
                    <SelectMenu
                      ariaLabel="Requirement level"
                      value={c.requirement_level}
                      onChange={(val) =>
                        setCriteria((prev) =>
                          prev.map((item, i) =>
                            i === idx
                              ? {
                                  ...item,
                                  requirement_level: val as CriterionSpecItem["requirement_level"],
                                }
                              : item
                          )
                        )
                      }
                      options={[
                        { value: "critical", label: "Critical" },
                        { value: "required", label: "Required" },
                        { value: "optional", label: "Optional" },
                      ]}
                    />
                  </div>
                  <div className="flex items-center justify-end md:col-span-1">
                    <Button
                      size="sm"
                      variant="ghost"
                      aria-label="Remove criterion"
                      onClick={() => setCriteria((prev) => prev.filter((_, i) => i !== idx))}
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </Button>
                  </div>
                </div>
              ))}
            </div>
          </div>
        )}

        <div className="flex items-center justify-between border-t border-[var(--ve-border-subtle)] pt-3">
          <div className="flex items-center gap-1.5 text-[11px] text-[var(--ve-text-muted)]">
            {judgeEnabled ? (
              <ShieldAlert className="h-3.5 w-3.5" />
            ) : (
              <CheckCircle2 className="h-3.5 w-3.5" />
            )}
            {isVi
              ? "Đánh giá trên dữ liệu đã lưu — không replay chatbot."
              : "Evaluates stored outputs — zero chatbot replay."}
          </div>
          <div className="flex items-center gap-2">
            <Button
              size="sm"
              variant="secondary"
              disabled={saveProfileMutation.isPending}
              onClick={() => saveProfileMutation.mutate()}
            >
              {isVi ? "Lưu bộ tiêu chí" : "Save Profile"}
            </Button>
            <Button
              size="sm"
              variant="primary"
              data-testid="submit-evaluate-run-btn"
              disabled={
                evaluateRunMutation.isPending ||
                (judgeMode === "live" && (!feeWarningAck || !maxJudgeRequests.trim() || !judgeProviderId || !judgeModelId))
              }
              onClick={() => evaluateRunMutation.mutate()}
            >
              <Play className="mr-1 h-3 w-3" />
              {evaluateRunMutation.isPending
                ? isVi
                  ? "Đang chấm điểm..."
                  : "Evaluating..."
                : isVi
                  ? "Chấm điểm Run"
                  : "Evaluate Run"}
            </Button>
          </div>
        </div>
      </div>
    </ModalDialog>
  );
}
