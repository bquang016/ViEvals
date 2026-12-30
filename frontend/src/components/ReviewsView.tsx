import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  ClipboardCheck,
  Eye,
  EyeOff,
  FileSpreadsheet,
  GitCommitHorizontal,
  Plus,
  RefreshCw,
  Scale,
  ShieldAlert,
  ShieldCheck,
  XCircle,
} from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { apiFetch, normalizeApiError } from "../api/client";
import { messages } from "../i18n/messages";
import { useAppStore } from "../store/useAppStore";
import { ReportTemplateModal } from "./ReportTemplateModal";
import {
  Button,
  Card,
  Checkbox,
  FormField,
  Input,
  Label,
  ModalDialog,
  SelectMenu,
  SemanticBadge,
  type SemanticBadgeTone,
  Textarea,
  UiIcon,
  useToast,
} from "./ui";

type HumanVerdict = "PASS" | "FAIL" | "UNKNOWN" | "EXCLUDED";

interface RunOption {
  id: string;
  name: string;
  status: string;
}

interface ReviewQueueSummary {
  id: string;
  project_id: string;
  run_id: string;
  evaluation_job_id: string | null;
  calibration_set_id: string | null;
  name: string;
  calibration_basis?: string;
  metric_basis?: {
    ai_verdict_source: string;
    human_verdict_source: string;
    official_gate_pool: string;
    canonical_min_comparable_cases: number;
    canonical_min_agreement_rate: number;
    label_vi?: string;
    label_en?: string;
  };
  sampling_strategy: string;
  sampling_seed: string;
  sampling_version: string;
  status: string;
  total_items: number;
  reviewed_items: number;
  pending_items?: number;
  qc_finalized_items: number;
  is_completed_valid?: boolean;
  can_export_independent?: boolean;
  can_cancel?: boolean;
  created_at: string;
}

interface TurnEvidenceView {
  turn_execution_id: string;
  turn_index: number;
  execution_status: string;
  input_text: string;
  expected_behavior: string;
  expected_output: unknown;
  actual_response: string;
  latency_ms: number | null;
  error_code: string | null;
  error_message: string | null;
  trace_status: string;
  trace_missing: boolean;
  trace_source: string | null;
  trace_provenance: Record<string, unknown>;
  normalized_trace: Record<string, unknown> | null;
}

interface HumanReviewHistoryItem {
  id: string;
  queue_item_id: string;
  reviewer_user_id: string;
  reviewer_name: string;
  review_kind: "blind_initial" | "override_revision" | "qc_final";
  is_original_blind: boolean;
  human_verdict: HumanVerdict;
  reason: string;
  notes: string;
  submitted_at: string;
}

interface AiCriterionDetail {
  criterion_code: string;
  scope: string;
  turn_index: number | null;
  requirement_level: string;
  verdict: string;
  score: number | null;
  reason: string | null;
  reason_code: string | null;
}

interface AiComparison {
  evaluation_job_id: string | null;
  comparison_basis?: string;
  ai_verdict: string | null;
  ai_reason: string | null;
  ai_score: number | null;
  agreed_with_human: boolean | null;
  qc_blind_verdict?: string | null;
  qc_final_verdict?: string | null;
  hybrid_final?: {
    verdict: string | null;
    score: number | null;
    reason: string | null;
    source: string;
  };
  llm_judge?: {
    available: boolean;
    verdict: string | null;
    score: number | null;
    reason: string | null;
    model_id: string | null;
    judge_mode: string | null;
    items: AiCriterionDetail[];
  };
  rules?: {
    available: boolean;
    verdict: string | null;
    items: AiCriterionDetail[];
  };
  frozen: boolean;
}

interface ReviewQueueItemView {
  id: string;
  queue_id: string;
  project_id: string;
  run_id: string;
  case_execution_id: string;
  case_key: string;
  conversation_key: string;
  stratum_key: string;
  sample_kind: string;
  selection_order: number;
  review_status: "pending" | "submitted" | "qc_finalized" | "excluded";
  version: number;
  evidence_snapshot_hash?: string;
  execution_status: string;
  case_title: string;
  blind_locked: boolean;
  blind_submitted: boolean;
  current_human_verdict: HumanVerdict | null;
  current_review_kind: string | null;
  ai_comparison: AiComparison | null;
  review_history: HumanReviewHistoryItem[];
  turns?: TurnEvidenceView[];
}

interface ReviewQueueDetail extends ReviewQueueSummary {
  items: ReviewQueueItemView[];
}

interface CalibrationMetricsBucket {
  total_pool_cases: number;
  sampled_cases: number;
  reviewed_cases: number;
  unreviewed_cases: number;
  excluded_cases: number;
  unknown_cases: number;
  comparable_cases: number;
  agreement_count: number;
  agreement_rate: number | null;
  false_pass_count: number;
  false_pass_rate: number | null;
  false_fail_count: number;
  false_fail_rate: number | null;
  coverage_rate: number | null;
  confusion_matrix: {
    tp_pass_pass: number;
    fp_false_pass: number;
    fn_false_fail: number;
    tn_fail_fail: number;
  };
}

interface QueueMetricsResponse {
  queue_id: string;
  run_id: string;
  blind_locked?: boolean;
  pending_blind_count?: number;
  total_items?: number;
  reviewed_by_user?: number;
  calibration_basis?: string;
  metric_basis?: {
    ai_verdict_source: string;
    human_verdict_source: string;
    official_gate_pool: string;
    canonical_min_comparable_cases: number;
    canonical_min_agreement_rate: number;
    label_vi?: string;
    label_en?: string;
  };
  sampling_strategy: string;
  sampling_seed: string;
  sampling_version: string;
  random_stratified: CalibrationMetricsBucket | null;
  priority_critical_fail: CalibrationMetricsBucket | null;
  overall: CalibrationMetricsBucket | null;
  ojt_gate: {
    status: "blind_locked" | "pending" | "pass" | "fail";
    target_agreement: number;
    min_comparable_cases: number;
    observed_comparable_cases: number;
    observed_agreement_rate: number | null;
    false_pass_count: number;
    sample_size_limit_note: string;
    technical_vs_business_note: string;
  };
}

interface CalibrationSetItem {
  id: string;
  name: string;
  set_kind: "calibration" | "held_out";
  version_number: number;
  dataset_version_id: string;
  evaluator_profile_id: string | null;
  case_count: number;
  is_locked: boolean;
  created_at: string;
}

interface DatasetItem {
  id: string;
  name: string;
}

interface DatasetVersionItem {
  id: string;
  version_number: number;
  status: string;
}

function formatPct(rate: number | null): string {
  if (rate === null || Number.isNaN(rate)) return "—";
  return `${(rate * 100).toFixed(1)}%`;
}

function verdictTone(verdict: string | null | undefined): SemanticBadgeTone {
  const v = (verdict ?? "").toUpperCase();
  if (v === "PASS") return "pass";
  if (v === "FAIL") return "fail";
  if (v === "EXCLUDED") return "blocked";
  if (v === "UNKNOWN" || v === "NOT_EVALUATED") return "not_evaluated";
  return "neutral";
}

export function ReviewsView() {
  const { activeProjectId, locale } = useAppStore();
  const t = messages[locale];
  const { pushToast } = useToast();
  const qc = useQueryClient();

  const [selectedQueueId, setSelectedQueueId] = useState<string>("");
  const [selectedItemId, setSelectedItemId] = useState<string>("");
  const [showCreateModal, setShowCreateModal] = useState(false);
  const [showCancelModal, setShowCancelModal] = useState(false);
  const [independentReportOpen, setIndependentReportOpen] = useState(false);
  const [showMetrics, setShowMetrics] = useState(true);
  const [showAdvanced, setShowAdvanced] = useState(false);

  // Create queue form
  const [queueName, setQueueName] = useState("OJT Blind Review");
  const [selectedRunId, setSelectedRunId] = useState("");
  const [samplingStrategy, setSamplingStrategy] = useState<"random_stratified" | "random" | "full">(
    "random_stratified"
  );
  const [targetSize, setTargetSize] = useState("20");
  const [samplingSeed, setSamplingSeed] = useState("ojt-seed-v1");
  const [includePriority, setIncludePriority] = useState(true);
  const [selectedCalSetId, setSelectedCalSetId] = useState("");

  // Blind review form
  const [humanVerdict, setHumanVerdict] = useState<HumanVerdict>("PASS");
  const [reason, setReason] = useState("");
  const [notes, setNotes] = useState("");

  // Calibration set form (Advanced Optional)
  const [calName, setCalName] = useState("");
  const [calKind, setCalKind] = useState<"calibration" | "held_out">("calibration");
  const [calDatasetId, setCalDatasetId] = useState("");
  const [calDatasetVersionId, setCalDatasetVersionId] = useState("");

  const queuesQuery = useQuery({
    queryKey: ["review-queues", activeProjectId],
    enabled: Boolean(activeProjectId),
    queryFn: () =>
      apiFetch<{ items: ReviewQueueSummary[] }>(
        `/api/v1/projects/${activeProjectId}/review-queues`
      ),
  });

  const runsQuery = useQuery({
    queryKey: ["project-runs-for-review", activeProjectId],
    enabled: Boolean(activeProjectId),
    queryFn: () =>
      apiFetch<{ items: RunOption[] }>(`/api/v1/projects/${activeProjectId}/runs`),
  });

  const calSetsQuery = useQuery({
    queryKey: ["calibration-sets", activeProjectId],
    enabled: Boolean(activeProjectId),
    queryFn: () =>
      apiFetch<{ items: CalibrationSetItem[] }>(
        `/api/v1/projects/${activeProjectId}/calibration-sets`
      ),
  });

  const datasetsQuery = useQuery({
    queryKey: ["datasets-for-cal", activeProjectId],
    enabled: Boolean(activeProjectId) && showAdvanced,
    queryFn: () =>
      apiFetch<{ items: DatasetItem[] }>(`/api/v1/projects/${activeProjectId}/datasets`),
  });

  const datasetVersionsQuery = useQuery({
    queryKey: ["dataset-versions-for-cal", calDatasetId],
    enabled: Boolean(calDatasetId) && showAdvanced,
    queryFn: () =>
      apiFetch<{ items: DatasetVersionItem[] }>(
        `/api/v1/datasets/${calDatasetId}/versions`
      ),
  });

  const queues = useMemo(() => queuesQuery.data?.items ?? [], [queuesQuery.data?.items]);
  useEffect(() => {
    if (!selectedQueueId && queues.length > 0) {
      setSelectedQueueId(queues[0].id);
    }
  }, [queues, selectedQueueId]);

  const queueDetailQuery = useQuery({
    queryKey: ["review-queue-detail", activeProjectId, selectedQueueId],
    enabled: Boolean(activeProjectId && selectedQueueId),
    queryFn: () =>
      apiFetch<ReviewQueueDetail>(
        `/api/v1/projects/${activeProjectId}/review-queues/${selectedQueueId}`
      ),
  });

  const queueItems = useMemo(
    () => queueDetailQuery.data?.items ?? [],
    [queueDetailQuery.data?.items]
  );
  useEffect(() => {
    if (queueItems.length > 0 && !queueItems.some((it) => it.id === selectedItemId)) {
      setSelectedItemId(queueItems[0].id);
    }
  }, [queueItems, selectedItemId]);

  const itemDetailQuery = useQuery({
    queryKey: ["review-item-detail", activeProjectId, selectedQueueId, selectedItemId],
    enabled: Boolean(
      activeProjectId &&
        selectedQueueId &&
        selectedItemId &&
        queueItems.some((it) => it.id === selectedItemId),
    ),
    queryFn: () =>
      apiFetch<ReviewQueueItemView>(
        `/api/v1/projects/${activeProjectId}/review-queues/${selectedQueueId}/items/${selectedItemId}`
      ),
  });

  const metricsQuery = useQuery({
    queryKey: ["review-queue-metrics", activeProjectId, selectedQueueId],
    enabled: Boolean(activeProjectId && selectedQueueId && showMetrics),
    queryFn: () =>
      apiFetch<QueueMetricsResponse>(
        `/api/v1/projects/${activeProjectId}/review-queues/${selectedQueueId}/metrics`
      ),
  });

  const selectedItem = itemDetailQuery.data;

  useEffect(() => {
    if (selectedItem?.current_human_verdict) {
      setHumanVerdict(selectedItem.current_human_verdict);
    } else {
      setHumanVerdict("PASS");
    }
    setReason("");
    setNotes("");
  }, [selectedItem?.id, selectedItem?.current_human_verdict]);

  const createQueueMutation = useMutation({
    mutationFn: () =>
      apiFetch<ReviewQueueSummary>(`/api/v1/projects/${activeProjectId}/review-queues`, {
        method: "POST",
        body: JSON.stringify({
          run_id: selectedRunId,
          name: queueName.trim() || "OJT Blind Review",
          sampling_strategy: samplingStrategy,
          target_size: Math.max(1, Number(targetSize) || 20),
          seed: samplingSeed.trim() || "ojt-seed-v1",
          include_priority_critical_fail: includePriority,
          calibration_set_id: selectedCalSetId || null,
        }),
      }),
    onSuccess: (created) => {
      pushToast({
        title: locale === "vi" ? "Đã tạo hàng đợi đánh giá mù." : "Blind review queue created.",
        tone: "success",
      });
      setShowCreateModal(false);
      setSelectedQueueId(created.id);
      void qc.invalidateQueries({ queryKey: ["review-queues", activeProjectId] });
    },
    onError: (err) => pushToast({ title: normalizeApiError(err).message, tone: "error" }),
  });

  const submitBlindMutation = useMutation({
    mutationFn: (mode: "submit" | "qc-final" | "revision") =>
      apiFetch<ReviewQueueItemView>(
        `/api/v1/projects/${activeProjectId}/review-queues/${selectedQueueId}/items/${selectedItemId}/${mode}`,
        {
          method: "POST",
          body: JSON.stringify({
            human_verdict: humanVerdict,
            reason: reason.trim(),
            notes: notes.trim(),
            expected_version: selectedItem?.version ?? null,
            expected_evidence_hash: selectedItem?.evidence_snapshot_hash ?? null,
            idempotency_key: `${mode}-${selectedItemId}-v${selectedItem?.version ?? 1}-${Date.now()}`,
          }),
        }
      ),
    onSuccess: (updated, mode) => {
      pushToast({
        title:
          mode === "submit"
            ? locale === "vi"
              ? "Đã gửi đánh giá mù và mở khóa đối chiếu AI."
              : "Blind review submitted and AI comparison unlocked."
            : locale === "vi"
              ? "Đã lưu bản ghi đánh giá QC."
              : "QC review record saved.",
        tone: "success",
      });
      setReason("");
      setNotes("");
      qc.setQueryData(
        ["review-item-detail", activeProjectId, selectedQueueId, selectedItemId],
        updated
      );
      void qc.invalidateQueries({ queryKey: ["review-queue-detail", activeProjectId, selectedQueueId] });
      void qc.invalidateQueries({ queryKey: ["review-queue-metrics", activeProjectId, selectedQueueId] });
      void qc.invalidateQueries({ queryKey: ["review-queues", activeProjectId] });
    },
    onError: (err) => pushToast({ title: normalizeApiError(err).message, tone: "error" }),
  });

  const createCalSetMutation = useMutation({
    mutationFn: () =>
      apiFetch<CalibrationSetItem>(`/api/v1/projects/${activeProjectId}/calibration-sets`, {
        method: "POST",
        body: JSON.stringify({
          name: calName.trim(),
          set_kind: calKind,
          dataset_version_id: calDatasetVersionId,
        }),
      }),
    onSuccess: () => {
      pushToast({
        title: locale === "vi" ? "Đã tạo tập hiệu chuẩn / held-out." : "Calibration set created.",
        tone: "success",
      });
      setCalName("");
      void qc.invalidateQueries({ queryKey: ["calibration-sets", activeProjectId] });
    },
    onError: (err) => pushToast({ title: normalizeApiError(err).message, tone: "error" }),
  });

  const cancelQueueMutation = useMutation({
    mutationFn: () =>
      apiFetch<ReviewQueueSummary>(
        `/api/v1/projects/${activeProjectId}/review-queues/${selectedQueueId}/cancel`,
        { method: "POST" },
      ),
    onSuccess: () => {
      pushToast({ title: t.reviewsCancelSessionSuccess, tone: "success" });
      setShowCancelModal(false);
      void qc.invalidateQueries({ queryKey: ["review-queues", activeProjectId] });
      void qc.invalidateQueries({
        queryKey: ["review-queue-detail", activeProjectId, selectedQueueId],
      });
      void qc.invalidateQueries({
        queryKey: ["review-queue-metrics", activeProjectId, selectedQueueId],
      });
      void qc.invalidateQueries({ queryKey: ["run-report"] });
      void qc.invalidateQueries({ queryKey: ["run-evaluations"] });
    },
    onError: (err) => pushToast({ title: normalizeApiError(err).message, tone: "error" }),
  });

  const runOptions = useMemo(
    () =>
      (runsQuery.data?.items ?? []).map((r) => ({
        value: r.id,
        label: `${r.name} (${r.status})`,
      })),
    [runsQuery.data?.items]
  );

  if (!activeProjectId) {
    return (
      <Card className="p-6">
        <p className="text-sm text-[var(--ve-text-muted)]">{t.reviewsNoProject}</p>
      </Card>
    );
  }

  const metrics = metricsQuery.data;

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="text-lg font-semibold text-[var(--ve-text-primary)]">{t.reviewsTitle}</h1>
          <p className="text-xs text-[var(--ve-text-muted)]">{t.reviewsSubtitle}</p>
        </div>
        <div className="flex items-center gap-2">
          <Button
            variant="secondary"
            size="sm"
            onClick={() => setShowMetrics((v) => !v)}
          >
            <UiIcon icon={Scale} size="sm" />
            <span>{t.reviewsMetricsTitle}</span>
          </Button>
          <Button
            variant="primary"
            size="sm"
            data-testid="btn-open-create-review-queue"
            onClick={() => {
              if (!selectedRunId && runOptions.length > 0) {
                setSelectedRunId(runOptions[0].value);
              }
              setShowCreateModal(true);
            }}
          >
            <UiIcon icon={Plus} size="sm" />
            <span>{t.reviewsCreateQueue}</span>
          </Button>
        </div>
      </div>

      {/* Queue selector bar */}
      <Card className="p-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex min-w-[260px] flex-1 items-center gap-2">
            <Label className="shrink-0 text-xs text-[var(--ve-text-muted)]">
              {locale === "vi" ? "Hàng đợi" : "Queue"}
            </Label>
            <div className="w-72">
              <SelectMenu
                ariaLabel={locale === "vi" ? "Chọn hàng đợi đánh giá" : "Select review queue"}
                value={selectedQueueId}
                onChange={(nextId) => {
                  setSelectedQueueId(nextId);
                  setSelectedItemId("");
                }}
                options={queues.map((q) => ({
                  value: q.id,
                  label: `${q.name} (${q.reviewed_items}/${q.total_items})`,
                }))}
                placeholder={t.reviewsNoQueues}
              />
            </div>
          </div>
          {queueDetailQuery.data && (
            <div className="flex flex-wrap items-center gap-2 text-xs text-[var(--ve-text-muted)]">
              <SemanticBadge variant="outline" tone="neutral">
                Seed: {queueDetailQuery.data.sampling_seed}
              </SemanticBadge>
              <SemanticBadge variant="outline" tone="neutral">
                {queueDetailQuery.data.reviewed_items}/{queueDetailQuery.data.total_items}{" "}
                {locale === "vi" ? "đã chấm" : "reviewed"}
              </SemanticBadge>
              {queueDetailQuery.data.status === "cancelled" && (
                <SemanticBadge
                  variant="soft"
                  tone="blocked"
                  data-testid="review-queue-cancelled-badge"
                >
                  {t.reviewsSessionCancelledBadge}
                </SemanticBadge>
              )}
              {queueDetailQuery.data.can_export_independent && (
                <SemanticBadge
                  variant="soft"
                  tone="pass"
                  data-testid="review-queue-completed-badge"
                >
                  {t.reviewsSessionCompletedBadge}
                </SemanticBadge>
              )}
              {queueDetailQuery.data.can_cancel && (
                <Button
                  variant="secondary"
                  size="sm"
                  data-testid="btn-cancel-review-queue"
                  onClick={() => setShowCancelModal(true)}
                >
                  <UiIcon icon={XCircle} size="sm" />
                  <span>{t.reviewsCancelSessionBtn}</span>
                </Button>
              )}
              <Button
                variant="primary"
                size="sm"
                data-testid="btn-open-independent-report-builder"
                disabled={!queueDetailQuery.data.can_export_independent}
                title={
                  queueDetailQuery.data.status === "cancelled"
                    ? t.reviewsExportCancelledHint
                    : !queueDetailQuery.data.can_export_independent
                      ? t.reviewsExportIncompleteHint
                      : undefined
                }
                onClick={() => setIndependentReportOpen(true)}
              >
                <UiIcon icon={FileSpreadsheet} size="sm" />
                <span>{t.reviewsExportReportBtn}</span>
              </Button>
              <Button
                variant="ghost"
                size="sm"
                aria-label="Refresh review queue"
                onClick={() => {
                  void queueDetailQuery.refetch();
                  void metricsQuery.refetch();
                }}
              >
                <UiIcon icon={RefreshCw} size="sm" />
              </Button>
            </div>
          )}
        </div>
      </Card>

      {/* Metrics & OJT Calibration Gate */}
      {showMetrics && metrics && (
        <Card className="p-4 space-y-3" data-testid="review-metrics-panel">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <UiIcon icon={Scale} size="md" />
              <h2 className="text-sm font-semibold text-[var(--ve-text-primary)]">
                {t.reviewsMetricsTitle}
              </h2>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <span className="font-mono text-[11px] tabular-nums text-[var(--ve-text-muted)]">
                {locale === "vi"
                  ? `${metrics.ojt_gate.observed_comparable_cases}/${metrics.ojt_gate.min_comparable_cases} ca đối chiếu độc lập · ngưỡng ≥ ${Math.round(metrics.ojt_gate.target_agreement * 100)}%`
                  : `${metrics.ojt_gate.observed_comparable_cases}/${metrics.ojt_gate.min_comparable_cases} independent comparable cases · target ≥ ${Math.round(metrics.ojt_gate.target_agreement * 100)}%`}
              </span>
              <SemanticBadge
                variant="soft"
                tone={
                  metrics.ojt_gate.status === "pass"
                    ? "pass"
                    : metrics.ojt_gate.status === "fail"
                      ? "fail"
                      : "not_evaluated"
                }
              >
                OJT Gate: {metrics.ojt_gate.status.toUpperCase()}
              </SemanticBadge>
            </div>
          </div>

          {metrics.blind_locked || !metrics.random_stratified || !metrics.priority_critical_fail ? (
            <div
              data-testid="metrics-blind-locked"
              className="flex items-center gap-2 rounded-lg border border-[var(--ve-border-default)] bg-[var(--ve-bg-subtle)] px-3 py-2 text-xs text-[var(--ve-text-primary)]"
            >
              <UiIcon icon={EyeOff} size="sm" />
              <span>
                {locale === "vi"
                  ? `Chỉ số đồng thuận và phân nhóm ưu tiên được ẩn cho đến khi bạn hoàn tất đánh giá mù toàn bộ hàng đợi (còn ${metrics.pending_blind_count ?? 0} ca).`
                  : `Agreement and priority group statistics remain hidden until all blind items are submitted (${metrics.pending_blind_count ?? 0} pending).`}
              </span>
            </div>
          ) : (
            <div className="grid grid-cols-2 gap-3 md:grid-cols-5">
              <div className="rounded-lg border border-[var(--ve-border-default)] bg-[var(--ve-bg-subtle)] p-2.5">
                <div className="text-[11px] text-[var(--ve-text-muted)]">
                  {locale === "vi" ? "Đồng thuận (Ngẫu nhiên/Phân tầng)" : "Agreement (Stratified)"}
                </div>
                <div className="mt-0.5 font-mono text-base font-semibold text-[var(--ve-text-primary)]">
                  {formatPct(metrics.random_stratified.agreement_rate)}
                </div>
                <div className="text-[11px] text-[var(--ve-text-muted)]">
                  {metrics.random_stratified.agreement_count}/{metrics.random_stratified.comparable_cases}
                </div>
              </div>

              <div className="rounded-lg border border-[var(--ve-border-default)] bg-[var(--ve-bg-subtle)] p-2.5">
                <div className="text-[11px] text-[var(--ve-text-muted)]">False Pass</div>
                <div className="mt-0.5 font-mono text-base font-semibold text-[var(--ve-text-primary)]">
                  {metrics.random_stratified.false_pass_count} (
                  {formatPct(metrics.random_stratified.false_pass_rate)})
                </div>
                <div className="text-[11px] text-[var(--ve-text-muted)]">
                  {locale === "vi" ? "Mẫu số" : "Denom"}: {metrics.random_stratified.comparable_cases}
                </div>
              </div>

              <div className="rounded-lg border border-[var(--ve-border-default)] bg-[var(--ve-bg-subtle)] p-2.5">
                <div className="text-[11px] text-[var(--ve-text-muted)]">False Fail</div>
                <div className="mt-0.5 font-mono text-base font-semibold text-[var(--ve-text-primary)]">
                  {metrics.random_stratified.false_fail_count} (
                  {formatPct(metrics.random_stratified.false_fail_rate)})
                </div>
                <div className="text-[11px] text-[var(--ve-text-muted)]">
                  {locale === "vi" ? "Độ phủ" : "Coverage"}:{" "}
                  {formatPct(metrics.random_stratified.coverage_rate)}
                </div>
              </div>

              <div className="rounded-lg border border-[var(--ve-border-default)] bg-[var(--ve-bg-subtle)] p-2.5">
                <div className="text-[11px] text-[var(--ve-text-muted)]">
                  {locale === "vi" ? "Ma trận nhầm lẫn (TP/FP/FN/TN)" : "Confusion (TP/FP/FN/TN)"}
                </div>
                <div className="mt-0.5 font-mono text-sm font-semibold text-[var(--ve-text-primary)]">
                  {metrics.random_stratified.confusion_matrix.tp_pass_pass}/
                  {metrics.random_stratified.confusion_matrix.fp_false_pass}/
                  {metrics.random_stratified.confusion_matrix.fn_false_fail}/
                  {metrics.random_stratified.confusion_matrix.tn_fail_fail}
                </div>
                <div className="text-[11px] text-[var(--ve-text-muted)]">
                  Unknown: {metrics.random_stratified.unknown_cases} · Excl:{" "}
                  {metrics.random_stratified.excluded_cases}
                </div>
              </div>

              <div className="rounded-lg border border-[var(--ve-border-default)] bg-[var(--ve-bg-subtle)] p-2.5">
                <div className="text-[11px] text-[var(--ve-text-muted)]">
                  {locale === "vi" ? "Nhóm ưu tiên Critical/FAIL" : "Priority Critical/FAIL"}
                </div>
                <div className="mt-0.5 font-mono text-base font-semibold text-[var(--ve-text-primary)]">
                  {formatPct(metrics.priority_critical_fail.agreement_rate)}
                </div>
                <div className="text-[11px] text-[var(--ve-text-muted)]">
                  {metrics.priority_critical_fail.reviewed_cases}/
                  {metrics.priority_critical_fail.sampled_cases}{" "}
                  {locale === "vi" ? "đã chấm" : "reviewed"}
                </div>
              </div>
            </div>
          )}

          <div
            data-testid="metrics-provenance-basis"
            className="flex flex-wrap items-center gap-2 rounded-md border border-[var(--ve-border-subtle)] bg-[var(--ve-bg-subtle)] px-2.5 py-1.5 text-[11px] text-[var(--ve-text-secondary)]"
          >
            <SemanticBadge variant="outline" tone="neutral">
              AI: {metrics.metric_basis?.ai_verdict_source ?? "hybrid_case_aggregate"}
            </SemanticBadge>
            <SemanticBadge variant="outline" tone="neutral">
              QC: {metrics.metric_basis?.human_verdict_source ?? "original_blind_only"}
            </SemanticBadge>
            <SemanticBadge variant="outline" tone="neutral">
              Pool: {metrics.metric_basis?.official_gate_pool ?? "random_stratified"}
            </SemanticBadge>
            <span>
              {locale === "vi"
                ? (metrics.metric_basis?.label_vi ??
                  "Chỉ số chính thức so sánh QC Blind gốc với Tổng hợp Hybrid đóng băng (case aggregate) trên nhóm mẫu phân tầng.")
                : (metrics.metric_basis?.label_en ??
                  "Official metrics compare original QC blind verdict against frozen Hybrid case aggregate on random_stratified.")}
            </span>
          </div>

          <p className="text-[11px] text-[var(--ve-text-muted)]">
            {metrics.ojt_gate.sample_size_limit_note}
          </p>
        </Card>
      )}

      {/* Main Blind Review Split Workspace */}
      {queues.length === 0 ? (
        <Card className="p-6 text-center space-y-2">
          <UiIcon icon={ClipboardCheck} size="lg" className="mx-auto text-[var(--ve-text-muted)]" />
          <p className="text-sm text-[var(--ve-text-muted)]">{t.reviewsNoQueues}</p>
        </Card>
      ) : (
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
          {/* Case List */}
          <Card className="lg:col-span-4 p-2 space-y-1 max-h-[680px] overflow-y-auto">
            {queueItems.map((it) => {
              const active = it.id === selectedItemId;
              return (
                <button
                  key={it.id}
                  type="button"
                  data-testid={`review-item-row-${it.case_key}`}
                  onClick={() => setSelectedItemId(it.id)}
                  className={`w-full text-left rounded-lg px-3 py-2 transition-colors border ${
                    active
                      ? "bg-[var(--ve-bg-muted)] border-[var(--ve-border-default)]"
                      : "bg-transparent border-transparent hover:bg-[var(--ve-bg-subtle)]"
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-mono text-xs font-medium text-[var(--ve-text-primary)] truncate">
                      {it.selection_order}. {it.case_key}
                    </span>
                    <SemanticBadge
                      variant="soft"
                      tone={
                        it.blind_locked
                          ? "neutral"
                          : verdictTone(it.current_human_verdict)
                      }
                    >
                      {it.blind_locked
                        ? locale === "vi"
                          ? "Chờ chấm"
                          : "Pending"
                        : it.current_human_verdict ?? it.review_status}
                    </SemanticBadge>
                  </div>
                  <div className="mt-1 flex items-center justify-between text-[11px] text-[var(--ve-text-muted)]">
                    <span className="truncate">{it.stratum_key}</span>
                    <span>
                      {it.blind_locked ? (
                        <UiIcon icon={EyeOff} size="xs" />
                      ) : (
                        <UiIcon icon={Eye} size="xs" />
                      )}
                    </span>
                  </div>
                </button>
              );
            })}
          </Card>

          {/* Selected Case Review Panel */}
          <Card className="lg:col-span-8 p-4 space-y-4">
            {!selectedItem ? (
              <p className="text-sm text-[var(--ve-text-muted)]">
                {locale === "vi" ? "Chọn một ca bên trái để bắt đầu." : "Select a case to review."}
              </p>
            ) : (
              <>
                <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--ve-border-subtle)] pb-3">
                  <div>
                    <div className="flex items-center gap-2">
                      <span className="font-mono text-sm font-semibold text-[var(--ve-text-primary)]">
                        {selectedItem.case_key}
                      </span>
                      <SemanticBadge variant="outline" tone="neutral">
                        {selectedItem.stratum_key}
                      </SemanticBadge>
                      {!selectedItem.blind_locked && (
                        <SemanticBadge variant="outline" tone="neutral">
                          {selectedItem.sample_kind}
                        </SemanticBadge>
                      )}
                    </div>
                    <p className="text-xs text-[var(--ve-text-muted)] mt-0.5">
                      {selectedItem.case_title} · v{selectedItem.version}
                    </p>
                  </div>
                  <SemanticBadge
                    variant="dot"
                    tone={selectedItem.execution_status === "completed" ? "pass" : "not_evaluated"}
                  >
                    Exec: {selectedItem.execution_status}
                  </SemanticBadge>
                </div>

                {/* Blind status banner */}
                {selectedItem.blind_locked ? (
                  <div
                    data-testid="blind-lock-banner"
                    className="flex items-center gap-2 rounded-lg border border-[var(--ve-border-default)] bg-[var(--ve-bg-subtle)] px-3 py-2 text-xs text-[var(--ve-text-primary)]"
                  >
                    <UiIcon icon={EyeOff} size="sm" />
                    <span>{t.reviewsBlindBanner}</span>
                  </div>
                ) : (
                  <div
                    data-testid="blind-unlocked-comparison"
                    className="rounded-lg border border-[var(--ve-border-default)] bg-[var(--ve-bg-subtle)] p-3 space-y-2.5"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="text-xs font-semibold text-[var(--ve-text-primary)] flex items-center gap-1.5">
                        <UiIcon icon={ShieldCheck} size="sm" />
                        {t.reviewsAiComparisonTitle}
                      </span>
                      <div className="flex flex-wrap items-center gap-1.5">
                        {selectedItem.ai_comparison?.qc_blind_verdict && (
                          <SemanticBadge
                            variant="outline"
                            tone={verdictTone(selectedItem.ai_comparison.qc_blind_verdict)}
                          >
                            QC Blind: {selectedItem.ai_comparison.qc_blind_verdict}
                          </SemanticBadge>
                        )}
                        {selectedItem.ai_comparison?.qc_final_verdict && (
                          <SemanticBadge
                            variant="outline"
                            tone={verdictTone(selectedItem.ai_comparison.qc_final_verdict)}
                          >
                            QC-Final: {selectedItem.ai_comparison.qc_final_verdict}
                          </SemanticBadge>
                        )}
                        <SemanticBadge
                          variant="soft"
                          tone={verdictTone(selectedItem.ai_comparison?.ai_verdict)}
                        >
                          Hybrid: {selectedItem.ai_comparison?.ai_verdict ?? "N/A"}
                        </SemanticBadge>
                        {selectedItem.ai_comparison?.agreed_with_human !== null &&
                          selectedItem.ai_comparison?.agreed_with_human !== undefined && (
                            <SemanticBadge
                              variant="soft"
                              tone={selectedItem.ai_comparison.agreed_with_human ? "pass" : "fail"}
                            >
                              {selectedItem.ai_comparison.agreed_with_human
                                ? locale === "vi"
                                  ? "Đồng thuận"
                                  : "Agreed"
                                : locale === "vi"
                                  ? "Lệch kết quả"
                                  : "Disagreed"}
                            </SemanticBadge>
                          )}
                      </div>
                    </div>

                    {/* 1. LLM Judge source (distinct from Rule & Hybrid) */}
                    <div
                      data-testid="ai-comparison-llm-judge"
                      className="rounded-md border border-[var(--ve-border-subtle)] bg-[var(--ve-bg-canvas)] p-2.5 space-y-1.5 text-xs"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <span className="font-semibold text-[var(--ve-text-primary)]">
                          {locale === "vi" ? "Kết quả LLM Judge" : "LLM Judge result"}
                          {selectedItem.ai_comparison?.llm_judge?.model_id && (
                            <span className="ml-1.5 font-mono text-[11px] font-normal text-[var(--ve-text-muted)]">
                              ({selectedItem.ai_comparison.llm_judge.model_id}
                              {selectedItem.ai_comparison.llm_judge.judge_mode
                                ? ` · ${selectedItem.ai_comparison.llm_judge.judge_mode}`
                                : ""}
                              )
                            </span>
                          )}
                        </span>
                        {selectedItem.ai_comparison?.llm_judge?.available ? (
                          <div className="flex items-center gap-1.5">
                            <SemanticBadge
                              variant="soft"
                              tone={verdictTone(selectedItem.ai_comparison.llm_judge.verdict)}
                            >
                              {selectedItem.ai_comparison.llm_judge.verdict ?? "N/A"}
                            </SemanticBadge>
                            {selectedItem.ai_comparison.llm_judge.score !== null &&
                              selectedItem.ai_comparison.llm_judge.score !== undefined && (
                                <span className="font-mono text-[11px] tabular-nums text-[var(--ve-text-secondary)]">
                                  {locale === "vi" ? "Điểm" : "Score"}:{" "}
                                  {selectedItem.ai_comparison.llm_judge.score.toFixed(2)}
                                </span>
                              )}
                          </div>
                        ) : (
                          <SemanticBadge variant="outline" tone="not_evaluated">
                            {locale === "vi" ? "Không có dữ liệu LLM Judge" : "LLM Judge unavailable"}
                          </SemanticBadge>
                        )}
                      </div>
                      {selectedItem.ai_comparison?.llm_judge?.available ? (
                        <div className="space-y-1">
                          {(selectedItem.ai_comparison.llm_judge.items ?? []).map((it, idx) => (
                            <div
                              key={`${it.criterion_code}-${idx}`}
                              className="text-xs text-[var(--ve-text-secondary)]"
                            >
                              <span className="font-mono text-[11px] text-[var(--ve-text-muted)]">
                                [{it.criterion_code}
                                {it.turn_index ? ` · T${it.turn_index}` : ` · ${it.scope}`}]
                              </span>{" "}
                              {it.reason || "—"}
                            </div>
                          ))}
                        </div>
                      ) : (
                        <p className="text-[11px] text-[var(--ve-text-muted)]">
                          {locale === "vi"
                            ? "Lần chấm này không có kết quả tiêu chí LLM Judge cho ca này."
                            : "No LLM Judge criterion result was recorded for this case."}
                        </p>
                      )}
                    </div>

                    {/* 2. Deterministic Rule criteria */}
                    {selectedItem.ai_comparison?.rules?.available && (
                      <div
                        data-testid="ai-comparison-rules"
                        className="rounded-md border border-[var(--ve-border-subtle)] bg-[var(--ve-bg-canvas)] p-2.5 space-y-1 text-xs"
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-semibold text-[var(--ve-text-primary)]">
                            {locale === "vi" ? "Kết quả Quy tắc (Deterministic)" : "Deterministic rule checks"}
                          </span>
                          <SemanticBadge
                            variant="soft"
                            tone={verdictTone(selectedItem.ai_comparison.rules.verdict)}
                          >
                            {selectedItem.ai_comparison.rules.verdict ?? "N/A"}
                          </SemanticBadge>
                        </div>
                        <div className="space-y-1">
                          {(selectedItem.ai_comparison.rules.items ?? []).map((it, idx) => (
                            <div
                              key={`${it.criterion_code}-${idx}`}
                              className="flex flex-wrap items-baseline gap-1.5 text-[11px] text-[var(--ve-text-secondary)]"
                            >
                              <SemanticBadge variant="outline" tone={verdictTone(it.verdict)}>
                                {it.verdict}
                              </SemanticBadge>
                              <span className="font-mono text-[var(--ve-text-muted)]">
                                {it.criterion_code}
                                {it.turn_index ? ` (T${it.turn_index})` : ""}:
                              </span>
                              <span>{it.reason || "—"}</span>
                            </div>
                          ))}
                        </div>
                      </div>
                    )}

                    {/* 3. Hybrid Final Aggregate */}
                    <div
                      data-testid="ai-comparison-hybrid"
                      className="text-[11px] text-[var(--ve-text-muted)]"
                    >
                      <span className="font-medium text-[var(--ve-text-secondary)]">
                        {locale === "vi" ? "Tổng hợp Hybrid (nguồn đối chiếu):" : "Hybrid final (comparison basis):"}
                      </span>{" "}
                      {selectedItem.ai_comparison?.hybrid_final?.reason ??
                        selectedItem.ai_comparison?.ai_reason ??
                        "—"}
                    </div>
                  </div>
                )}

                {/* Turn Evidence (Input / Expected / Actual / Trace) */}
                <div className="space-y-3">
                  {(selectedItem.turns ?? []).map((turn) => (
                    <div
                      key={turn.turn_execution_id}
                      className="rounded-lg border border-[var(--ve-border-default)] p-3 space-y-2"
                    >
                      <div className="flex items-center justify-between text-xs">
                        <span className="font-semibold text-[var(--ve-text-primary)]">
                          {locale === "vi" ? `Lượt ${turn.turn_index}` : `Turn ${turn.turn_index}`}
                        </span>
                        <SemanticBadge
                          variant="outline"
                          tone={turn.trace_missing ? "not_evaluated" : "pass"}
                        >
                          Trace: {turn.trace_status}
                        </SemanticBadge>
                      </div>
                      <div className="grid grid-cols-1 gap-2 md:grid-cols-3 text-xs">
                        <div className="rounded-md bg-[var(--ve-bg-subtle)] p-2">
                          <div className="font-medium text-[var(--ve-text-muted)] mb-1">
                            {locale === "vi" ? "Đầu vào đã gửi" : "Input"}
                          </div>
                          <div className="whitespace-pre-wrap text-[var(--ve-text-primary)]">
                            {turn.input_text}
                          </div>
                        </div>
                        <div className="rounded-md bg-[var(--ve-bg-subtle)] p-2">
                          <div className="font-medium text-[var(--ve-text-muted)] mb-1">
                            {locale === "vi" ? "Kỳ vọng" : "Expected"}
                          </div>
                          <div className="whitespace-pre-wrap text-[var(--ve-text-primary)]">
                            {turn.expected_behavior || "—"}
                          </div>
                        </div>
                        <div className="rounded-md bg-[var(--ve-bg-subtle)] p-2">
                          <div className="font-medium text-[var(--ve-text-muted)] mb-1">
                            {locale === "vi" ? "Phản hồi thực tế" : "Actual"}
                          </div>
                          <div className="whitespace-pre-wrap text-[var(--ve-text-primary)]">
                            {turn.actual_response || "—"}
                          </div>
                        </div>
                      </div>
                      {turn.normalized_trace && (
                        <details className="text-xs">
                          <summary className="cursor-pointer text-[var(--ve-text-muted)]">
                            {locale === "vi" ? "Xem chi tiết Trace" : "Inspect Trace JSON"}
                          </summary>
                          <pre className="mt-1 overflow-x-auto rounded bg-[var(--ve-bg-subtle)] p-2 font-mono text-[11px]">
                            {JSON.stringify(turn.normalized_trace, null, 2)}
                          </pre>
                        </details>
                      )}
                    </div>
                  ))}
                </div>

                {/* Human Verdict Form */}
                <div className="rounded-lg border border-[var(--ve-border-default)] p-3 space-y-3">
                  <div className="flex flex-wrap items-center gap-2">
                    {(["PASS", "FAIL", "UNKNOWN", "EXCLUDED"] as HumanVerdict[]).map((v) => (
                      <Button
                        key={v}
                        variant={humanVerdict === v ? "primary" : "secondary"}
                        size="sm"
                        data-testid={`verdict-btn-${v}`}
                        onClick={() => setHumanVerdict(v)}
                      >
                        {v}
                      </Button>
                    ))}
                  </div>
                  <FormField label={t.reviewsReasonLabel}>
                    <Textarea
                      rows={2}
                      value={reason}
                      onChange={(e) => setReason(e.target.value)}
                      data-testid="review-reason-input"
                      placeholder={
                        locale === "vi"
                          ? "Nhập nhận xét của QC dựa trên Input, Kỳ vọng và Thực tế..."
                          : "Enter QC rationale based on Input, Expected, and Actual..."
                      }
                    />
                  </FormField>
                  <FormField label={t.reviewsNotesLabel}>
                    <Input
                      value={notes}
                      onChange={(e) => setNotes(e.target.value)}
                      placeholder="..."
                    />
                  </FormField>
                  <div className="flex flex-wrap items-center gap-2">
                    {selectedItem.blind_locked ? (
                      <Button
                        variant="primary"
                        size="sm"
                        data-testid="btn-submit-blind-review"
                        disabled={submitBlindMutation.isPending}
                        onClick={() => submitBlindMutation.mutate("submit")}
                      >
                        <UiIcon icon={CheckCircle2} size="sm" />
                        <span>{t.reviewsSubmitBlind}</span>
                      </Button>
                    ) : (
                      <>
                        <Button
                          variant="secondary"
                          size="sm"
                          data-testid="btn-submit-revision"
                          disabled={submitBlindMutation.isPending}
                          onClick={() => submitBlindMutation.mutate("revision")}
                        >
                          <UiIcon icon={GitCommitHorizontal} size="sm" />
                          <span>{t.reviewsSubmitRevision}</span>
                        </Button>
                        <Button
                          variant="primary"
                          size="sm"
                          data-testid="btn-submit-qc-final"
                          disabled={submitBlindMutation.isPending}
                          onClick={() => submitBlindMutation.mutate("qc-final")}
                        >
                          <UiIcon icon={ShieldAlert} size="sm" />
                          <span>{t.reviewsSubmitQcFinal}</span>
                        </Button>
                      </>
                    )}
                  </div>
                </div>

                {/* Append-only Review History (visible only after blind submit) */}
                {!selectedItem.blind_locked && selectedItem.review_history.length > 0 && (
                  <div className="space-y-2" data-testid="review-history-list">
                    <h3 className="text-xs font-semibold text-[var(--ve-text-primary)]">
                      {t.reviewsHistoryTitle}
                    </h3>
                    <div className="space-y-1.5">
                      {selectedItem.review_history.map((h) => (
                        <div
                          key={h.id}
                          className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-[var(--ve-border-subtle)] bg-[var(--ve-bg-subtle)] px-3 py-1.5 text-xs"
                        >
                          <div className="flex items-center gap-2">
                            <SemanticBadge variant="soft" tone={verdictTone(h.human_verdict)}>
                              {h.human_verdict}
                            </SemanticBadge>
                            <SemanticBadge variant="outline" tone="neutral">
                              {h.review_kind}
                            </SemanticBadge>
                            <span className="text-[var(--ve-text-primary)]">{h.reason || "—"}</span>
                          </div>
                          <span className="font-mono text-[11px] text-[var(--ve-text-muted)]">
                            {h.reviewer_name} · {new Date(h.submitted_at).toLocaleString()}
                          </span>
                        </div>
                      ))}
                    </div>
                  </div>
                )}
              </>
            )}
          </Card>
        </div>
      )}

      {/* Advanced Optional: Calibration vs Held-out Sets */}
      <Card className="p-3">
        <button
          type="button"
          onClick={() => setShowAdvanced((v) => !v)}
          className="flex w-full items-center justify-between text-xs font-medium text-[var(--ve-text-primary)]"
        >
          <span>{t.reviewsAdvancedTitle}</span>
          <UiIcon icon={showAdvanced ? ChevronUp : ChevronDown} size="sm" />
        </button>
        {showAdvanced && (
          <div className="mt-3 space-y-3 border-t border-[var(--ve-border-subtle)] pt-3">
            <div
              data-testid="calibration-heldout-guide"
              className="rounded-md border border-[var(--ve-border-subtle)] bg-[var(--ve-bg-subtle)] p-2.5 text-xs text-[var(--ve-text-secondary)] space-y-1"
            >
              <p>
                <strong className="text-[var(--ve-text-primary)]">
                  {locale === "vi" ? "Calibration (Tập hiệu chuẩn):" : "Calibration set:"}
                </strong>{" "}
                {locale === "vi"
                  ? "Dùng để tinh chỉnh rubric/prompt của AI Judge dựa trên đối chiếu với QC."
                  : "Used to tune AI Judge rubrics and prompts against QC reviews."}
              </p>
              <p>
                <strong className="text-[var(--ve-text-primary)]">
                  {locale === "vi" ? "Held-out (Tập kiểm chứng độc lập):" : "Held-out set:"}
                </strong>{" "}
                {locale === "vi"
                  ? "Giữ tách biệt để kiểm tra lại sau khi chỉnh rubric; hệ thống tự động chặn trùng case/hội thoại giữa Calibration và Held-out (chống rò rỉ dữ liệu)."
                  : "Kept strictly separate to validate after tuning; overlapping cases/conversations between Calibration and Held-out are blocked automatically (anti-leakage)."}
              </p>
            </div>
            <div className="grid grid-cols-1 gap-3 md:grid-cols-4">
              <FormField label={locale === "vi" ? "Tên tập" : "Set name"}>
                <Input
                  value={calName}
                  onChange={(e) => setCalName(e.target.value)}
                  placeholder="FoodGo Held-out v1"
                />
              </FormField>
              <FormField label={locale === "vi" ? "Loại tập" : "Set kind"}>
                <SelectMenu
                  ariaLabel="Set kind"
                  value={calKind}
                  onChange={(v) => setCalKind(v as "calibration" | "held_out")}
                  options={[
                    { value: "calibration", label: "Calibration" },
                    { value: "held_out", label: "Held-out" },
                  ]}
                />
              </FormField>
              <FormField label="Dataset">
                <SelectMenu
                  ariaLabel="Dataset"
                  value={calDatasetId}
                  onChange={(v) => {
                    setCalDatasetId(v);
                    setCalDatasetVersionId("");
                  }}
                  options={(datasetsQuery.data?.items ?? []).map((d) => ({
                    value: d.id,
                    label: d.name,
                  }))}
                />
              </FormField>
              <FormField label={locale === "vi" ? "Phiên bản" : "Version"}>
                <SelectMenu
                  ariaLabel="Dataset version"
                  value={calDatasetVersionId}
                  onChange={setCalDatasetVersionId}
                  options={(datasetVersionsQuery.data?.items ?? []).map((v) => ({
                    value: v.id,
                    label: `v${v.version_number} (${v.status})`,
                  }))}
                />
              </FormField>
            </div>
            <Button
              variant="secondary"
              size="sm"
              disabled={!calName.trim() || !calDatasetVersionId || createCalSetMutation.isPending}
              onClick={() => createCalSetMutation.mutate()}
            >
              {locale === "vi" ? "Tạo & kiểm tra chống trùng lặp" : "Create & verify split"}
            </Button>
            <div className="flex flex-wrap gap-2">
              {(calSetsQuery.data?.items ?? []).map((cs) => (
                <SemanticBadge key={cs.id} variant="outline" tone="neutral">
                  {cs.name} ({cs.set_kind} v{cs.version_number} · {cs.case_count} cases)
                </SemanticBadge>
              ))}
            </div>
          </div>
        )}
      </Card>

      {/* Create Queue Modal */}
      <ModalDialog
        open={showCreateModal}
        onOpenChange={setShowCreateModal}
        title={t.reviewsCreateQueue}
      >
        <div className="space-y-3">
          <FormField label={t.reviewsQueueName}>
            <Input value={queueName} onChange={(e) => setQueueName(e.target.value)} />
          </FormField>
          <FormField label={t.reviewsSelectRun}>
            <SelectMenu
              ariaLabel={t.reviewsSelectRun}
              value={selectedRunId}
              onChange={setSelectedRunId}
              options={runOptions}
              placeholder={locale === "vi" ? "Chọn Run..." : "Select Run..."}
            />
          </FormField>
          <div className="grid grid-cols-2 gap-3">
            <FormField label={t.reviewsSamplingStrategy}>
              <SelectMenu
                ariaLabel={t.reviewsSamplingStrategy}
                value={samplingStrategy}
                onChange={(v) =>
                  setSamplingStrategy(v as "random_stratified" | "random" | "full")
                }
                options={[
                  { value: "random_stratified", label: "Random + Stratified" },
                  { value: "random", label: "Random" },
                  { value: "full", label: "Full Run" },
                ]}
              />
            </FormField>
            <FormField label={t.reviewsTargetSize}>
              <Input
                type="number"
                min={1}
                max={500}
                value={targetSize}
                onChange={(e) => setTargetSize(e.target.value)}
              />
            </FormField>
          </div>
          <div className="grid grid-cols-2 gap-3">
            <FormField label={t.reviewsSeed}>
              <Input value={samplingSeed} onChange={(e) => setSamplingSeed(e.target.value)} />
            </FormField>
            <FormField label="Calibration Set (optional)">
              <SelectMenu
                ariaLabel="Calibration Set"
                value={selectedCalSetId}
                onChange={setSelectedCalSetId}
                options={[
                  { value: "", label: "—" },
                  ...(calSetsQuery.data?.items ?? []).map((c) => ({
                    value: c.id,
                    label: `${c.name} (${c.set_kind})`,
                  })),
                ]}
              />
            </FormField>
          </div>
          <Checkbox
            checked={includePriority}
            onChange={(e) => setIncludePriority(e.target.checked)}
            label={t.reviewsIncludePriority}
          />
          <div className="flex justify-end gap-2 pt-2">
            <Button variant="ghost" size="sm" onClick={() => setShowCreateModal(false)}>
              {locale === "vi" ? "Hủy" : "Cancel"}
            </Button>
            <Button
              variant="primary"
              size="sm"
              data-testid="btn-confirm-create-review-queue"
              disabled={!selectedRunId || createQueueMutation.isPending}
              onClick={() => createQueueMutation.mutate()}
            >
              {t.reviewsCreateQueue}
            </Button>
          </div>
        </div>
      </ModalDialog>

      {/* Cancel / Withdraw Blind Session Confirmation Modal */}
      <ModalDialog
        open={showCancelModal}
        onOpenChange={setShowCancelModal}
        title={t.reviewsCancelSessionTitle}
      >
        <div className="space-y-4 text-xs text-[var(--ve-text-secondary)]">
          <p className="leading-relaxed">{t.reviewsCancelSessionWarning}</p>
          <div className="flex justify-end gap-2">
            <Button variant="ghost" size="sm" onClick={() => setShowCancelModal(false)}>
              {locale === "vi" ? "Đóng" : "Close"}
            </Button>
            <Button
              variant="danger"
              size="sm"
              data-testid="btn-confirm-cancel-review-queue"
              disabled={cancelQueueMutation.isPending}
              onClick={() => cancelQueueMutation.mutate()}
            >
              {t.reviewsCancelSessionConfirm}
            </Button>
          </div>
        </div>
      </ModalDialog>

      {/* Shared Smart Report Builder Modal in Independent Review Context */}
      {queueDetailQuery.data && (
        <ReportTemplateModal
          open={independentReportOpen}
          onClose={() => setIndependentReportOpen(false)}
          projectId={activeProjectId}
          runId={queueDetailQuery.data.run_id}
          runName={queueDetailQuery.data.name}
          reportContext="independent"
          reviewQueueId={queueDetailQuery.data.id}
          reviewQueueName={queueDetailQuery.data.name}
        />
      )}
    </div>
  );
}
