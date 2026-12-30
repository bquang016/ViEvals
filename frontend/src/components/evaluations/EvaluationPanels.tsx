import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Code2,
  ListChecks,
  Play,
  Plus,
  RefreshCw,
  Save,
  Scale,
  ShieldAlert,
  SlidersHorizontal,
  Sparkles,
  Trash2,
} from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { apiFetch, normalizeApiError } from "../../api/client";
import { messages } from "../../i18n/messages";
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
  verdict: "PASS" | "FAIL" | "N/A" | "NOT_EVALUATED" | "EVALUATION_ERROR" | "BLIND_LOCKED";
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
    error_message?: string | null;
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
  const qc = messages[locale];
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
      className="space-y-1.5 rounded-md border border-[var(--ve-border-subtle)] bg-[var(--ve-bg-subtle)] px-3 py-2 text-xs"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <span className="inline-flex items-center gap-1 font-semibold text-[var(--ve-text-primary)]">
            <Scale className="h-3.5 w-3.5" aria-hidden="true" />
            {isVi ? "Kết quả đánh giá" : "Evaluation"} #{job.evaluation_attempt_no}
          </span>
          <SemanticBadge
            variant="soft"
            tone={
              job.status === "completed"
                ? "pass"
                : job.status === "failed"
                  ? "fail"
                  : "running"
            }
          >
            {({ completed: qc.qcCompleted, failed: qc.qcFailed, queued: qc.qcQueued, running: qc.qcRunning } as Record<string, string>)[job.status] ?? job.status}
          </SemanticBadge>
          <span data-testid="eval-judge-disclosure">
            <SemanticBadge
              variant="outline"
              tone={
                job.judge_mode === "live_authorized" || job.judge_mode === "live"
                  ? "uncertain"
                  : job.judge_enabled
                    ? "running"
                    : "neutral"
              }
            >
              {job.judge_mode === "live_authorized" || job.judge_mode === "live"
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
              {isVi ? "Tokens:" : "Tokens:"} {s.live_judge_usage.total_tokens ?? qc.qcUnknown} ·{" "}
              {isVi ? "Chi phí:" : "Cost:"}{" "}
              {s.live_judge_usage.cost_classification === "actual" &&
              s.live_judge_usage.actual_cost_usd != null
                ? `$${s.live_judge_usage.actual_cost_usd.toFixed(6)}`
                : qc.qcUnknown}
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
            {qc.qcCasePassRate} {passRatePct}
          </strong>
        </div>
      </div>
      {job.status === "failed" && job.error_message && (
        <div
          data-testid="eval-job-error-message"
          className="rounded border border-[var(--ve-danger-border)] bg-[var(--ve-danger-bg)] px-2.5 py-1.5 text-[11px] text-[var(--ve-danger-text)]"
        >
          {job.error_message}
        </div>
      )}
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

  const borderAccent =
    turnAgg?.verdict === "PASS"
      ? "border-l-[var(--ve-verdict-pass-dot)]"
      : turnAgg?.verdict === "FAIL" || turnAgg?.verdict === "EVALUATION_ERROR"
        ? "border-l-[var(--ve-verdict-fail-dot)]"
        : "border-l-[var(--ve-border-strong)]";

  return (
    <div
      data-testid={`turn-${turnIndex}-evaluation`}
      className={`overflow-hidden rounded-lg border border-[var(--ve-border-default)] border-l-[3px] ${borderAccent} bg-[var(--ve-bg-elevated)]`}
    >
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--ve-border-subtle)] bg-[var(--ve-bg-subtle)] px-3 py-2">
        <div className="flex items-center gap-1.5 text-xs font-semibold text-[var(--ve-text-primary)]">
          <Scale className="h-3.5 w-3.5 text-[var(--ve-text-muted)]" aria-hidden="true" />
          {isVi ? "Đánh giá tự động" : "Evaluation verdict"}
        </div>
        {turnAgg && (
          <div className="flex items-center gap-2">
            <SemanticBadge variant="soft" tone={verdictTone(turnAgg.verdict)}>
              {turnAgg.verdict}
            </SemanticBadge>
            {turnAgg.numeric_score !== null && (
              <span className="text-xs font-medium tabular-nums text-[var(--ve-text-secondary)]">
                {isVi ? "Điểm:" : "Score:"} {turnAgg.numeric_score}
              </span>
            )}
          </div>
        )}
      </div>

      <div className="space-y-2 p-3">
        {turnAgg?.reason && (
          <div className="text-xs leading-relaxed text-[var(--ve-text-secondary)]">
            {turnAgg.reason}
          </div>
        )}

        {criteria.length > 0 && (
          <div className="space-y-1.5">
            {criteria.map((c) => (
              <div
                key={c.id}
                className="flex flex-wrap items-start justify-between gap-2 rounded-md border border-[var(--ve-border-subtle)] bg-[var(--ve-bg-subtle)]/50 px-2.5 py-2 text-xs"
              >
                <div className="min-w-0 flex-1 space-y-1">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <span className="font-semibold text-[var(--ve-text-primary)]">
                      {c.criterion_code}
                    </span>
                    <SemanticBadge variant="outline" tone="neutral">
                      {c.requirement_level}
                    </SemanticBadge>
                    <SemanticBadge variant="outline" tone="neutral">
                      {c.evaluator_kind}
                    </SemanticBadge>
                  </div>
                  <div className="leading-relaxed text-[var(--ve-text-secondary)]">{c.reason}</div>
                </div>
                <div className="flex shrink-0 items-center gap-1.5">
                  <SemanticBadge variant="soft" tone={verdictTone(c.verdict)}>
                    {c.verdict}
                  </SemanticBadge>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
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

  const [profileName, setProfileName] = useState("Bộ tiêu chí đánh giá");
  const [selectedTemplateId, setSelectedTemplateId] = useState("");
  const [selectedProfileId, setSelectedProfileId] = useState("");
  const [judgeMode, setJudgeMode] = useState<"off" | "mock" | "live">("off");
  const [judgeProviderId, setJudgeProviderId] = useState("");
  const [judgeModelId, setJudgeModelId] = useState("");
  const [savedProfileModelId, setSavedProfileModelId] = useState<string | null>(null);
  const [invalidSavedModelId, setInvalidSavedModelId] = useState<string | null>(null);
  const [feeWarningAck, setFeeWarningAck] = useState(false);
  const [maxJudgeRequests, setMaxJudgeRequests] = useState("");
  const [maxOutputTokens, setMaxOutputTokens] = useState("512");
  const judgeEnabled = judgeMode !== "off";
  const [showAdvanced, setShowAdvanced] = useState(false);
  const [advancedJsonMode, setAdvancedJsonMode] = useState(false);
  const [savedNotice, setSavedNotice] = useState(false);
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
    queryKey: ["providers"],
    queryFn: () =>
      apiFetch<
        Array<{
          id: string;
          name: string;
          provider_type: string;
          is_enabled: boolean;
          selected_model_id?: string | null;
        }>
      >("/api/v1/providers"),
    enabled: open && judgeMode !== "off",
  });

  const providerCatalogQuery = useQuery({
    queryKey: ["provider-models", judgeProviderId],
    queryFn: () =>
      apiFetch<{
        provider_profile_id: string;
        status: string;
        is_stale: boolean;
        provenance?: string | null;
        refreshed_at?: string | null;
        models: Array<{
          model_id: string;
          display_name?: string;
          judge_eligible?: boolean;
        }>;
      }>(`/api/v1/providers/${judgeProviderId}/models`),
    enabled: open && judgeMode !== "off" && Boolean(judgeProviderId),
  });

  const allowlistQuery = useQuery({
    queryKey: ["project-allowlist", projectId],
    queryFn: () =>
      apiFetch<
        Array<{
          provider_profile_id: string;
          allowed_model_ids?: string[] | null;
        }>
      >(`/api/v1/projects/${projectId}/provider-allowlist`),
    enabled: open && judgeMode !== "off" && Boolean(projectId),
  });

  const refreshModelsMutation = useMutation({
    mutationFn: async (providerId: string) =>
      apiFetch(`/api/v1/providers/${providerId}/models/refresh`, {
        method: "POST",
      }),
    onSuccess: (_data, providerId) => {
      setErrMsg(null);
      void queryClient.invalidateQueries({ queryKey: ["provider-models", providerId] });
      void queryClient.invalidateQueries({ queryKey: ["providers"] });
    },
    onError: (e) => setErrMsg(normalizeApiError(e).message),
  });

  const selectedProvider = (providersQuery.data ?? []).find((p) => p.id === judgeProviderId);
  const allowlistEntry = (allowlistQuery.data ?? []).find(
    (a) => a.provider_profile_id === judgeProviderId,
  );
  const isProviderLinked = Boolean(allowlistEntry);
  const isCatalogStale = Boolean(providerCatalogQuery.data?.is_stale);

  const eligibleModels = useMemo(() => {
    if (!judgeProviderId || isCatalogStale) return [];
    if (allowlistQuery.isSuccess && !isProviderLinked) return [];
    const rawEligible = (providerCatalogQuery.data?.models ?? [])
      .filter((m) => m.judge_eligible === true)
      .map((m) => String(m.model_id || "").trim())
      .filter(Boolean);
    const allowedIds = allowlistEntry?.allowed_model_ids;
    if (Array.isArray(allowedIds) && allowedIds.length > 0) {
      const allowedSet = new Set(allowedIds);
      return rawEligible.filter((id) => allowedSet.has(id));
    }
    return rawEligible;
  }, [
    judgeProviderId,
    isCatalogStale,
    allowlistQuery.isSuccess,
    isProviderLinked,
    providerCatalogQuery.data,
    allowlistEntry,
  ]);

  // Auto-select applied model (selected_model_id) when catalog & allowlist load,
  // while preserving an explicit valid user selection and NEVER silently replacing
  // an invalid model restored from a saved profile.
  useEffect(() => {
    if (!open || judgeMode === "off" || !judgeProviderId) return;
    if (providerCatalogQuery.isLoading || allowlistQuery.isLoading) return;
    if (savedProfileModelId) {
      if (eligibleModels.includes(savedProfileModelId)) {
        setJudgeModelId(savedProfileModelId);
        setInvalidSavedModelId(null);
      } else {
        setJudgeModelId("");
        setInvalidSavedModelId(savedProfileModelId);
      }
      setSavedProfileModelId(null);
      return;
    }
    if (invalidSavedModelId) return;
    if (eligibleModels.length === 0) {
      if (judgeModelId) setJudgeModelId("");
      return;
    }
    if (judgeModelId && eligibleModels.includes(judgeModelId)) return;
    const preferred = selectedProvider?.selected_model_id?.trim() || "";
    if (preferred && eligibleModels.includes(preferred)) {
      setJudgeModelId(preferred);
    } else {
      setJudgeModelId(eligibleModels[0]);
    }
  }, [
    open,
    judgeMode,
    judgeProviderId,
    judgeModelId,
    savedProfileModelId,
    invalidSavedModelId,
    eligibleModels,
    selectedProvider?.selected_model_id,
    providerCatalogQuery.isLoading,
    allowlistQuery.isLoading,
  ]);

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
              fee_warning_acknowledged: judgeMode === "live" ? feeWarningAck : false,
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
      setSavedNotice(true);
      window.setTimeout(() => setSavedNotice(false), 2500);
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
          execute_inline: judgeMode !== "live",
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
    setSelectedTemplateId(tplId);
    setSelectedProfileId("");
    const tpl = templatesQuery.data?.templates.find((t) => t.template_id === tplId);
    if (!tpl) return;
    setProfileName(tpl.name);
    setCriteria(tpl.criteria);
  };

  const applySavedProfile = (profId: string) => {
    setSelectedProfileId(profId);
    setSelectedTemplateId("");
    const prof = profilesQuery.data?.evaluators.find((p) => p.id === profId);
    if (!prof) return;
    setProfileName(prof.name);
    const cfg = (prof.config ?? {}) as Record<string, unknown>;
    setInvalidSavedModelId(null);
    setFeeWarningAck(false);
    if (!prof.config?.judge_enabled || cfg.judge_mode === "off") {
      setJudgeMode("off");
      setJudgeProviderId("");
      setJudgeModelId("");
      setSavedProfileModelId(null);
    } else {
      const restoredMode: "mock" | "live" = cfg.judge_mode === "mock" ? "mock" : "live";
      setJudgeMode(restoredMode);
      const restoredProvider =
        typeof cfg.judge_provider_profile_id === "string" ? cfg.judge_provider_profile_id : "";
      const restoredModel =
        typeof cfg.judge_model_id === "string" ? cfg.judge_model_id.trim() : "";
      setJudgeProviderId(restoredProvider);
      setJudgeModelId("");
      setSavedProfileModelId(restoredModel || null);
    }
    if (Array.isArray(prof.config?.criteria)) {
      setCriteria(prof.config.criteria);
    }
  };

  const addCriterion = () => {
    setCriteria((prev) => [
      ...prev,
      {
        criterion_code: `tieu_chi_${prev.length + 1}`,
        label: isVi ? `Tiêu chí ${prev.length + 1}` : `Criterion ${prev.length + 1}`,
        evaluator_type: "contains",
        scope: "turn",
        requirement_level: "required",
        config: { keywords: [""], match_mode: "all" },
      },
    ]);
  };

  const activeCriteriaSummary = criteria
    .slice(0, 3)
    .map((c) => c.label || c.criterion_code)
    .join(", ");

  return (
    <ModalDialog
      open={open}
      onOpenChange={onOpenChange}
      className="max-w-xl"
      title={isVi ? "Chấm điểm lượt chạy" : "Evaluate run"}
      description={
        isVi
          ? "Chọn nhanh cách chấm điểm và bắt đầu ngay. Toàn bộ đánh giá chạy trên dữ liệu đã lưu, không gọi lại chatbot."
          : "Pick an evaluation mode and start right away. Runs strictly on stored outputs without replaying the chatbot."
      }
    >
      <div className="space-y-4">
        {errMsg && <ErrorBanner message={errMsg} />}

        {/* Step 1: Primary evaluation mode cards */}
        <div className="space-y-2">
          <div className="text-xs font-medium text-[var(--ve-text-secondary)]">
            {isVi ? "Phương thức chấm điểm" : "Evaluation mode"}
          </div>
          <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
            <button
              type="button"
              onClick={() => {
                setJudgeMode("off");
                setCriteria((prev) =>
                  prev.filter((c) => c.criterion_code !== "llm_rubric_judge"),
                );
              }}
              className={`flex cursor-pointer items-start gap-2.5 rounded-xl border p-3 text-left transition-colors ${
                judgeMode === "off"
                  ? "border-[var(--ve-text-primary)] bg-[var(--ve-bg-muted)]/70 ring-1 ring-[var(--ve-text-primary)]"
                  : "border-[var(--ve-border-default)] bg-[var(--ve-bg-elevated)] hover:border-[var(--ve-border-strong)] hover:bg-[var(--ve-bg-subtle)]"
              }`}
            >
              <ListChecks
                strokeWidth={1.75}
                className={`mt-0.5 h-4 w-4 shrink-0 ${
                  judgeMode === "off" ? "text-[var(--ve-text-primary)]" : "text-[var(--ve-text-muted)]"
                }`}
                aria-hidden="true"
              />
              <div className="min-w-0">
                <div className="flex items-center gap-1.5 text-xs font-semibold text-[var(--ve-text-primary)]">
                  <span>{isVi ? "Chỉ chấm quy tắc" : "Rules only"}</span>
                  <SemanticBadge tone="pass" variant="soft">
                    {isVi ? "Nhanh" : "Fast"}
                  </SemanticBadge>
                </div>
                <p className="mt-0.5 text-[11px] leading-relaxed text-[var(--ve-text-muted)]">
                  {isVi
                    ? "Kiểm tra tự động bằng tiêu chí có sẵn, không dùng AI."
                    : "Deterministic checks with zero AI cost."}
                </p>
              </div>
            </button>

            <button
              type="button"
              onClick={() => {
                setJudgeMode("live");
                setCriteria((prev) => {
                  if (prev.some((c) => c.evaluator_type === "llm_judge")) return prev;
                  return [
                    ...prev,
                    {
                      criterion_code: "llm_rubric_judge",
                      label: isVi ? "Chấm điểm theo Rubric (AI Judge)" : "Rubric evaluation (AI Judge)",
                      evaluator_type: "llm_judge",
                      scope: "turn",
                      requirement_level: "required",
                      config: {
                        rubric: isVi
                          ? "Đánh giá phản hồi của chatbot dựa trên hành vi kỳ vọng (expected_behavior): chính xác, đúng nghiệp vụ, không bịa thông tin và lịch sự."
                          : "Evaluate chatbot response against expected_behavior: accurate, follows business rules, no hallucination, and polite.",
                        pass_threshold: 0.6,
                      },
                    },
                  ];
                });
              }}
              className={`flex cursor-pointer items-start gap-2.5 rounded-xl border p-3 text-left transition-colors ${
                judgeMode === "live"
                  ? "border-[var(--ve-text-primary)] bg-[var(--ve-bg-muted)]/70 ring-1 ring-[var(--ve-text-primary)]"
                  : "border-[var(--ve-border-default)] bg-[var(--ve-bg-elevated)] hover:border-[var(--ve-border-strong)] hover:bg-[var(--ve-bg-subtle)]"
              }`}
            >
              <Sparkles
                strokeWidth={1.75}
                className={`mt-0.5 h-4 w-4 shrink-0 ${
                  judgeMode === "live" ? "text-[var(--ve-text-primary)]" : "text-[var(--ve-text-muted)]"
                }`}
                aria-hidden="true"
              />
              <div className="min-w-0">
                <div className="flex items-center gap-1.5 text-xs font-semibold text-[var(--ve-text-primary)]">
                  <span>{isVi ? "Kết hợp AI giám khảo" : "Rules + AI Judge"}</span>
                </div>
                <p className="mt-0.5 text-[11px] leading-relaxed text-[var(--ve-text-muted)]">
                  {isVi
                    ? "Chấm sâu theo ngữ nghĩa bằng mô hình AI đã kết nối."
                    : "Semantic grading with your connected AI model."}
                </p>
              </div>
            </button>
          </div>
        </div>

        {/* AI Judge selector (shown for both Mock and Live Judge modes; never conflated) */}
        {judgeMode !== "off" && (
          <div className="space-y-2.5 rounded-xl border border-[var(--ve-border-default)] bg-[var(--ve-bg-subtle)] p-3">
            {judgeMode === "mock" && (
              <div
                data-testid="eval-mock-mode-badge"
                className="flex items-center justify-between gap-2"
              >
                <SemanticBadge tone="neutral" variant="soft">
                  {isVi
                    ? "Chế độ AI Judge giả lập (Mock — không phát sinh phí)"
                    : "Mock AI Judge mode (zero API cost)"}
                </SemanticBadge>
              </div>
            )}
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <FormField label={isVi ? "Nhà cung cấp AI" : "AI Provider"}>
                <SelectMenu
                  className="w-full"
                  testId="eval-judge-provider-select"
                  ariaLabel={isVi ? "Chọn nhà cung cấp AI" : "Judge provider profile"}
                  value={judgeProviderId}
                  searchable
                  searchPlaceholder={isVi ? "Tìm nhà cung cấp..." : "Search provider..."}
                  placeholder={isVi ? "Chọn nhà cung cấp..." : "Select provider..."}
                  onChange={(val) => {
                    setJudgeProviderId(val);
                    setJudgeModelId("");
                    setSavedProfileModelId(null);
                    setInvalidSavedModelId(null);
                  }}
                  options={(providersQuery.data ?? [])
                    .filter((p) => p.is_enabled)
                    .map((p) => {
                      const linked = (allowlistQuery.data ?? []).some(
                        (a) => a.provider_profile_id === p.id,
                      );
                      return {
                        value: p.id,
                        label: p.name,
                        badge: linked
                          ? isVi
                            ? "Đã gắn dự án"
                            : "Linked"
                          : p.provider_type,
                        badgeTone: linked ? ("pass" as const) : ("neutral" as const),
                      };
                    })}
                />
              </FormField>
              <FormField label={isVi ? "Mô hình chấm điểm" : "Judge model"}>
                <SelectMenu
                  className="w-full"
                  testId="eval-judge-model-select"
                  ariaLabel={isVi ? "Chọn mô hình chấm điểm" : "Judge discovered model"}
                  value={judgeModelId}
                  searchable
                  disabled={
                    !judgeProviderId ||
                    providerCatalogQuery.isLoading ||
                    allowlistQuery.isLoading ||
                    eligibleModels.length === 0
                  }
                  searchPlaceholder={isVi ? "Tìm mô hình..." : "Search model..."}
                  placeholder={
                    !judgeProviderId
                      ? isVi
                        ? "Chọn nhà cung cấp trước"
                        : "Select provider first"
                      : providerCatalogQuery.isLoading || allowlistQuery.isLoading
                        ? isVi
                          ? "Đang tải mô hình..."
                          : "Loading models..."
                        : eligibleModels.length > 0
                          ? isVi
                            ? "Chọn mô hình..."
                            : "Select model..."
                          : isVi
                            ? "Không có mô hình đủ điều kiện"
                            : "No eligible models"
                  }
                  onChange={(val) => {
                    setJudgeModelId(val);
                    setInvalidSavedModelId(null);
                  }}
                  options={eligibleModels.map((m) => ({ value: m, label: m }))}
                />
              </FormField>
            </div>

            {invalidSavedModelId && (
              <div
                data-testid="judge-invalid-saved-model-hint"
                className="rounded-lg border border-[var(--ve-danger-border)] bg-[var(--ve-danger-bg)] px-2.5 py-2 text-[11px] text-[var(--ve-danger-text)]"
              >
                {isVi
                  ? `Mô hình đã lưu '${invalidSavedModelId}' không còn đủ điều kiện làm Judge hoặc nằm ngoài allowlist của dự án. Vui lòng chọn một mô hình hợp lệ khác.`
                  : `Saved model '${invalidSavedModelId}' is no longer judge-eligible or allowed for this project. Please choose a valid model.`}
              </div>
            )}

            {judgeMode === "live" && (
              <div className="space-y-2.5 pt-0.5">
                {(() => {
                  const judgeCritIdx = criteria.findIndex((c) => c.evaluator_type === "llm_judge");
                  if (judgeCritIdx < 0) return null;
                  const rubricVal = String(criteria[judgeCritIdx].config?.rubric ?? "");
                  return (
                    <FormField
                      label={isVi ? "Tiêu chí chấm điểm AI (Rubric)" : "AI Judge rubric"}
                      htmlFor="eval-modal-judge-rubric"
                    >
                      <Textarea
                        id="eval-modal-judge-rubric"
                        data-testid="eval-judge-rubric-input"
                        rows={2}
                        value={rubricVal}
                        onChange={(e) => {
                          const nextRubric = e.target.value;
                          setCriteria((prev) =>
                            prev.map((item, i) =>
                              i === judgeCritIdx
                                ? { ...item, config: { ...item.config, rubric: nextRubric } }
                                : item,
                            ),
                          );
                        }}
                      />
                    </FormField>
                  );
                })()}
                <Checkbox
                  data-testid="eval-live-fee-ack"
                  checked={feeWarningAck}
                  onChange={(e) => setFeeWarningAck(e.target.checked)}
                  label={
                    isVi
                      ? "Tôi hiểu chạy AI Judge thật (Live) có thể phát sinh chi phí API từ nhà cung cấp đã chọn."
                      : "I understand live AI Judge calls may incur API charges from the selected provider."
                  }
                />
              </div>
            )}

            {judgeProviderId &&
              (providerCatalogQuery.isLoading || allowlistQuery.isLoading) && (
                <p
                  data-testid="judge-model-loading-hint"
                  className="text-[11px] text-[var(--ve-text-muted)]"
                >
                  {isVi
                    ? "Đang tải danh sách mô hình Judge đủ điều kiện..."
                    : "Loading eligible Judge models..."}
                </p>
              )}

            {judgeProviderId && providerCatalogQuery.isError && (
              <div
                data-testid="judge-model-error-hint"
                className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-[var(--ve-danger-border)] bg-[var(--ve-danger-bg)] px-2.5 py-2 text-[11px] text-[var(--ve-danger-text)]"
              >
                <span>
                  {isVi
                    ? "Không tải được danh mục mô hình từ nhà cung cấp. Hãy kiểm tra kết nối hoặc làm mới danh mục."
                    : "Failed to load model catalog from provider. Check connectivity or refresh models."}
                </span>
                <Button
                  size="sm"
                  variant="secondary"
                  data-testid="eval-refresh-models-btn"
                  loading={refreshModelsMutation.isPending}
                  onClick={() => refreshModelsMutation.mutate(judgeProviderId)}
                >
                  <RefreshCw className="h-3 w-3" aria-hidden="true" />
                  {isVi ? "Làm mới" : "Refresh"}
                </Button>
              </div>
            )}

            {judgeProviderId &&
              !allowlistQuery.isLoading &&
              allowlistQuery.isSuccess &&
              !isProviderLinked && (
                <div
                  data-testid="judge-provider-unlinked-hint"
                  className="rounded-lg border border-[var(--ve-border-default)] bg-[var(--ve-bg-canvas)] px-2.5 py-2 text-[11px] text-[var(--ve-text-secondary)]"
                >
                  {isVi
                    ? "Nhà cung cấp này chưa được gắn vào dự án hiện tại. Vào mục Shared Providers, chọn nhà cung cấp và bấm 'Cho phép dự án hiện tại sử dụng' để dùng làm Judge."
                    : "This provider is not linked to the active project. Open Shared Providers and allow this project to use it before running Judge."}
                </div>
              )}

            {judgeProviderId &&
              !providerCatalogQuery.isLoading &&
              !providerCatalogQuery.isError &&
              isProviderLinked &&
              isCatalogStale && (
                <div
                  data-testid="judge-catalog-stale-hint"
                  className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-[var(--ve-border-default)] bg-[var(--ve-bg-canvas)] px-2.5 py-2 text-[11px] text-[var(--ve-text-secondary)]"
                >
                  <span>
                    {isVi
                      ? "Danh mục mô hình đã cũ (stale). Bấm 'Làm mới danh mục' để đồng bộ lại trước khi chọn mô hình."
                      : "Model catalog is stale. Refresh the catalog before selecting a Judge model."}
                  </span>
                  <Button
                    size="sm"
                    variant="secondary"
                    data-testid="eval-refresh-models-btn"
                    loading={refreshModelsMutation.isPending}
                    onClick={() => refreshModelsMutation.mutate(judgeProviderId)}
                  >
                    <RefreshCw className="h-3 w-3" aria-hidden="true" />
                    {isVi ? "Làm mới danh mục" : "Refresh catalog"}
                  </Button>
                </div>
              )}

            {judgeProviderId &&
              !providerCatalogQuery.isLoading &&
              !providerCatalogQuery.isError &&
              !allowlistQuery.isLoading &&
              isProviderLinked &&
              !isCatalogStale &&
              eligibleModels.length === 0 && (
                <div
                  data-testid="judge-no-eligible-models-hint"
                  className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-[var(--ve-border-default)] bg-[var(--ve-bg-canvas)] px-2.5 py-2 text-[11px] text-[var(--ve-text-secondary)]"
                >
                  <span>
                    {isVi
                      ? "Không có mô hình nào đạt điều kiện làm Judge (judge_eligible) trong danh sách được phép của dự án. Hãy làm mới danh mục hoặc kiểm tra allowlist trong Shared Providers."
                      : "No judge-eligible models match this project's allowlist. Refresh discovery or update the project allowlist in Shared Providers."}
                  </span>
                  <Button
                    size="sm"
                    variant="secondary"
                    data-testid="eval-refresh-models-btn"
                    loading={refreshModelsMutation.isPending}
                    onClick={() => refreshModelsMutation.mutate(judgeProviderId)}
                  >
                    <RefreshCw className="h-3 w-3" aria-hidden="true" />
                    {isVi ? "Làm mới danh mục" : "Refresh catalog"}
                  </Button>
                </div>
              )}
          </div>
        )}

        {/* Step 2: Quick preset / saved profile picker */}
        <div className="space-y-2.5 rounded-xl border border-[var(--ve-border-subtle)] bg-[var(--ve-bg-subtle)]/60 p-3">
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <FormField label={isVi ? "Mẫu tiêu chí có sẵn" : "Built-in templates"}>
              <SelectMenu
                className="w-full"
                ariaLabel={isVi ? "Mẫu tiêu chí có sẵn" : "Built-in evaluator template"}
                value={selectedTemplateId}
                placeholder={isVi ? "Chọn mẫu áp dụng nhanh..." : "Select a template..."}
                onChange={applyTemplate}
                options={(templatesQuery.data?.templates ?? []).map((t) => ({
                  value: t.template_id,
                  label: t.name,
                }))}
              />
            </FormField>
            <FormField label={isVi ? "Bộ tiêu chí đã lưu" : "Saved profiles"}>
              <SelectMenu
                className="w-full"
                ariaLabel={isVi ? "Bộ tiêu chí đã lưu" : "Saved evaluator profile"}
                value={selectedProfileId}
                placeholder={isVi ? "Chọn bộ tiêu chí đã lưu..." : "Select saved profile..."}
                onChange={applySavedProfile}
                options={(profilesQuery.data?.evaluators ?? []).map((p) => ({
                  value: p.id,
                  label: `${p.name} (v${p.version_number})`,
                }))}
              />
            </FormField>
          </div>
          <div className="flex flex-wrap items-center gap-1.5 text-[11px] text-[var(--ve-text-muted)]">
            <span className="font-medium text-[var(--ve-text-secondary)]">
              {isVi ? `Đang áp dụng ${criteria.length} tiêu chí:` : `Active (${criteria.length}):`}
            </span>
            <span className="truncate">
              {activeCriteriaSummary || (isVi ? "Chưa có tiêu chí" : "No criteria")}
              {criteria.length > 3 ? ` (+${criteria.length - 3})` : ""}
            </span>
          </div>
        </div>

        {/* Step 3: Collapsible Advanced Settings (collapsed by default) */}
        <div className="rounded-xl border border-[var(--ve-border-default)] bg-[var(--ve-bg-elevated)]">
          <button
            type="button"
            data-testid="toggle-eval-advanced-btn"
            onClick={() => setShowAdvanced((v) => !v)}
            className="flex w-full cursor-pointer items-center justify-between gap-2 px-3.5 py-2.5 text-left text-xs font-medium text-[var(--ve-text-secondary)] transition-colors hover:bg-[var(--ve-bg-subtle)] hover:text-[var(--ve-text-primary)]"
          >
            <span className="flex items-center gap-2">
              <SlidersHorizontal strokeWidth={1.75} className="h-3.5 w-3.5 text-[var(--ve-text-muted)]" aria-hidden="true" />
              <span>{isVi ? "Cài đặt nâng cao" : "Advanced settings"}</span>
              <SemanticBadge tone="neutral" variant="soft">
                {isVi ? `${criteria.length} tiêu chí` : `${criteria.length} criteria`}
              </SemanticBadge>
            </span>
            {showAdvanced ? (
              <ChevronUp strokeWidth={1.75} className="h-4 w-4 text-[var(--ve-text-muted)]" aria-hidden="true" />
            ) : (
              <ChevronDown strokeWidth={1.75} className="h-4 w-4 text-[var(--ve-text-muted)]" aria-hidden="true" />
            )}
          </button>

          {showAdvanced && (
            <div className="space-y-3.5 border-t border-[var(--ve-border-subtle)] p-3.5">
              {/* Profile name & Save */}
              <div className="flex flex-col gap-2 sm:flex-row sm:items-end">
                <div className="flex-1">
                  <FormField label={isVi ? "Tên bộ tiêu chí" : "Profile name"}>
                    <Input value={profileName} onChange={(e) => setProfileName(e.target.value)} />
                  </FormField>
                </div>
                <Button
                  size="sm"
                  variant="secondary"
                  disabled={saveProfileMutation.isPending}
                  onClick={() => saveProfileMutation.mutate()}
                >
                  <Save strokeWidth={1.75} className="mr-1.5 h-3.5 w-3.5" aria-hidden="true" />
                  {savedNotice
                    ? isVi
                      ? "Đã lưu"
                      : "Saved"
                    : isVi
                      ? "Lưu bộ tiêu chí"
                      : "Save profile"}
                </Button>
              </div>

              {/* Optional Live Judge limits */}
              {judgeMode === "live" && (
                <div
                  data-testid="live-judge-opt-in-panel"
                  className="grid grid-cols-1 gap-3 rounded-lg border border-[var(--ve-border-subtle)] bg-[var(--ve-bg-subtle)] p-2.5 sm:grid-cols-2"
                >
                  <FormField
                    label={
                      isVi
                        ? "Giới hạn số lượt gọi AI (tùy chọn)"
                        : "Max AI judge requests (optional)"
                    }
                  >
                    <Input
                      type="number"
                      min={1}
                      max={500}
                      placeholder={messages[locale].qcJudgeAutoLimit}
                      value={maxJudgeRequests}
                      onChange={(e) => setMaxJudgeRequests(e.target.value)}
                    />
                  </FormField>
                  <FormField
                    label={
                      isVi
                        ? "Giới hạn token đầu ra / lượt (64–2048)"
                        : "Max output tokens / call (64–2048)"
                    }
                  >
                    <Input
                      type="number"
                      min={64}
                      max={2048}
                      value={maxOutputTokens}
                      onChange={(e) => setMaxOutputTokens(e.target.value)}
                    />
                  </FormField>
                </div>
              )}

              {/* Criteria list / JSON toggle */}
              <div className="space-y-2">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="text-xs font-medium text-[var(--ve-text-secondary)]">
                    {isVi
                      ? `Tùy chỉnh danh sách tiêu chí (${criteria.length})`
                      : `Customize criteria (${criteria.length})`}
                  </span>
                  <div className="flex items-center gap-1.5">
                    <Button
                      size="sm"
                      variant="ghost"
                      data-testid="toggle-eval-json-btn"
                      onClick={() => setAdvancedJsonMode((v) => !v)}
                    >
                      {advancedJsonMode ? (
                        <>
                          <SlidersHorizontal className="mr-1 h-3.5 w-3.5" aria-hidden="true" />
                          {isVi ? "Biểu mẫu" : "Form"}
                        </>
                      ) : (
                        <>
                          <Code2 className="mr-1 h-3.5 w-3.5" aria-hidden="true" />
                          {isVi ? "JSON nâng cao" : "JSON"}
                        </>
                      )}
                    </Button>
                    {!advancedJsonMode && (
                      <Button size="sm" variant="secondary" onClick={addCriterion}>
                        <Plus className="mr-1 h-3 w-3" aria-hidden="true" />
                        {isVi ? "Thêm tiêu chí" : "Add criterion"}
                      </Button>
                    )}
                  </div>
                </div>

                {advancedJsonMode ? (
                  <FormField label={isVi ? "Cấu hình JSON nguyên vẹn" : "Raw JSON config"}>
                    <Textarea
                      rows={9}
                      className="text-xs"
                      value={rawJson}
                      onChange={(e) => setRawJson(e.target.value)}
                    />
                  </FormField>
                ) : (
                  <div className="max-h-56 space-y-2 overflow-y-auto pr-1">
                    {criteria.map((c, idx) => (
                      <div
                        key={`${c.criterion_code}-${idx}`}
                        className="space-y-2 rounded-lg border border-[var(--ve-border-subtle)] bg-[var(--ve-bg-subtle)]/50 p-2.5"
                      >
                        <div className="flex items-center gap-2">
                          <Input
                            className="flex-1"
                            placeholder={isVi ? "Mã tiêu chí..." : "Criterion code..."}
                            value={c.criterion_code}
                            onChange={(e) => {
                              const val = e.target.value;
                              setCriteria((prev) =>
                                prev.map((item, i) =>
                                  i === idx ? { ...item, criterion_code: val } : item,
                                ),
                              );
                            }}
                          />
                          <Button
                            size="sm"
                            variant="ghost"
                            aria-label={isVi ? "Xóa tiêu chí" : "Remove criterion"}
                            onClick={() => setCriteria((prev) => prev.filter((_, i) => i !== idx))}
                          >
                            <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
                          </Button>
                        </div>
                        <div className="grid grid-cols-1 gap-2 sm:grid-cols-3">
                          <SelectMenu
                            className="w-full"
                            ariaLabel={isVi ? "Loại tiêu chí" : "Evaluator type"}
                            value={c.evaluator_type}
                            onChange={(val) =>
                              setCriteria((prev) =>
                                prev.map((item, i) =>
                                  i === idx
                                    ? {
                                        ...item,
                                        evaluator_type: val as CriterionSpecItem["evaluator_type"],
                                      }
                                    : item,
                                ),
                              )
                            }
                            options={[
                              { value: "exact_match", label: isVi ? "Khớp chính xác" : "Exact match" },
                              { value: "contains", label: isVi ? "Chứa từ khóa" : "Contains keywords" },
                              { value: "regex", label: isVi ? "Biểu thức chính quy" : "Safe regex" },
                              { value: "jsonpath", label: isVi ? "Trích xuất JSONPath" : "JSONPath" },
                              { value: "json_schema", label: isVi ? "Cấu trúc JSON" : "JSON schema" },
                              { value: "tool_trace", label: isVi ? "Công cụ & Trace" : "Tool & trace" },
                              {
                                value: "conversation_scope",
                                label: isVi ? "Ngữ cảnh hội thoại" : "Conversation scope",
                              },
                              { value: "llm_judge", label: isVi ? "AI giám khảo" : "AI judge" },
                            ]}
                          />
                          <SelectMenu
                            className="w-full"
                            ariaLabel={isVi ? "Phạm vi áp dụng" : "Criterion scope"}
                            value={c.scope}
                            onChange={(val) =>
                              setCriteria((prev) =>
                                prev.map((item, i) =>
                                  i === idx
                                    ? { ...item, scope: val as CriterionSpecItem["scope"] }
                                    : item,
                                ),
                              )
                            }
                            options={[
                              { value: "turn", label: isVi ? "Từng lượt" : "Turn" },
                              { value: "case", label: isVi ? "Cả kịch bản" : "Case" },
                              { value: "conversation", label: isVi ? "Cả hội thoại" : "Conversation" },
                            ]}
                          />
                          <SelectMenu
                            className="w-full"
                            ariaLabel={isVi ? "Mức độ yêu cầu" : "Requirement level"}
                            value={c.requirement_level}
                            onChange={(val) =>
                              setCriteria((prev) =>
                                prev.map((item, i) =>
                                  i === idx
                                    ? {
                                        ...item,
                                        requirement_level:
                                          val as CriterionSpecItem["requirement_level"],
                                      }
                                    : item,
                                ),
                              )
                            }
                            options={[
                              {
                                value: "critical",
                                label: isVi ? "Nghiêm trọng" : "Critical",
                                dotTone: "fail",
                              },
                              {
                                value: "required",
                                label: isVi ? "Bắt buộc" : "Required",
                                dotTone: "running",
                              },
                              {
                                value: "optional",
                                label: isVi ? "Tùy chọn" : "Optional",
                                dotTone: "neutral",
                              },
                            ]}
                          />
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </div>
          )}
        </div>

        {/* Clean Footer */}
        <div className="flex flex-wrap items-center justify-between gap-2 border-t border-[var(--ve-border-subtle)] pt-3">
          <div className="flex items-center gap-1.5 text-[11px] text-[var(--ve-text-muted)]">
            {judgeEnabled ? (
              <ShieldAlert className="h-3.5 w-3.5 text-[var(--ve-brand-primary)]" aria-hidden="true" />
            ) : (
              <CheckCircle2 className="h-3.5 w-3.5 text-[var(--ve-verdict-pass-dot)]" aria-hidden="true" />
            )}
            {isVi ? "Không gọi lại chatbot." : "Zero chatbot replay."}
          </div>
          <div className="flex items-center gap-2">
            <Button size="sm" variant="ghost" onClick={() => onOpenChange(false)}>
              {isVi ? "Hủy" : "Cancel"}
            </Button>
            <Button
              size="sm"
              variant="primary"
              data-testid="submit-evaluate-run-btn"
              disabled={
                evaluateRunMutation.isPending ||
                (judgeMode !== "off" &&
                  (!judgeProviderId ||
                    !judgeModelId ||
                    !isProviderLinked ||
                    isCatalogStale ||
                    !eligibleModels.includes(judgeModelId))) ||
                (judgeMode === "live" && !feeWarningAck)
              }
              onClick={() => evaluateRunMutation.mutate()}
            >
              <Play className="mr-1.5 h-3 w-3" aria-hidden="true" />
              {evaluateRunMutation.isPending
                ? isVi
                  ? "Đang chấm điểm..."
                  : "Evaluating..."
                : isVi
                  ? "Bắt đầu chấm điểm"
                  : "Start evaluation"}
            </Button>
          </div>
        </div>
      </div>
    </ModalDialog>
  );
}
