import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  CheckCircle2,
  Code2,
  Database,
  Download,
  FileUp,
  History,
  Plus,
  RefreshCw,
  Settings2,
  SlidersHorizontal,
} from "lucide-react";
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

export interface TraceConnectorItem {
  id: string;
  project_id: string;
  name: string;
  connector_type: "langfuse_mock" | "generic_json_mock" | "none";
  base_url: string | null;
  secret_ref_id: string | null;
  has_secret_ref: boolean;
  config: Record<string, unknown>;
  is_active: boolean;
  created_at: string;
  updated_at: string;
}

export interface TraceExtractionFieldSpec {
  field_key: string;
  label: string;
  category:
    | "response"
    | "cards"
    | "suggestions"
    | "flow"
    | "tools"
    | "turn_facts"
    | "metrics"
    | "custom";
  source_mode: "preset" | "path" | "jsonpath";
  source_path: string;
  value_type: "string" | "number" | "integer" | "boolean" | "array" | "object" | "any";
  required: boolean;
  redact: boolean;
  enabled: boolean;
  description?: string;
  extra_config?: Record<string, unknown>;
}

export interface TraceExtractionProfileConfig {
  fields: TraceExtractionFieldSpec[];
  preserve_raw_trace: boolean;
  redact_keys: string[];
  redact_pii_patterns: boolean;
  extra_json?: Record<string, unknown>;
}

export interface TraceProfileItem {
  id: string;
  project_id: string;
  profile_key: string;
  version_number: number;
  name: string;
  description: string;
  config: TraceExtractionProfileConfig;
  config_hash: string;
  is_active: boolean;
  created_at: string;
}

export interface TurnTraceEvidenceItem {
  id: string;
  run_id: string;
  case_execution_id: string;
  turn_execution_id: string;
  collection_attempt_no: number;
  is_current: boolean;
  status: string;
  provenance: string;
  connector_id: string | null;
  extraction_profile_id: string | null;
  extraction_profile_hash: string | null;
  matched_trace_id: string | null;
  correlation_proof: Record<string, unknown>;
  raw_trace_artifact_id: string | null;
  raw_trace_sha256: string | null;
  parse_status: string;
  normalized_evidence: {
    observed_response?: unknown;
    card_items?: unknown;
    suggestions?: unknown;
    observed_trace_flow?: unknown;
    last_turn_tools?: unknown;
    turn_facts?: unknown;
    prompt_chars?: unknown;
    custom_fields?: Record<string, unknown>;
    selected_fields?: Record<
      string,
      {
        label: string;
        category: string;
        source_path: string;
        status: string;
        value: unknown;
        required: boolean;
      }
    >;
    observed_trace_metadata?: Record<string, unknown>;
    parse_error?: string;
  };
  normalized_sha256: string | null;
  missing_evidence_flags: string[];
  redaction_summary: { redacted_count?: number; redacted_paths?: string[] };
  poll_attempts: number;
  idempotent_noop: boolean;
  error_code: string | null;
  error_message: string | null;
  created_at: string;
}

export interface TurnTraceResponse {
  turn_execution_id: string;
  trace_status: string;
  trace_ref_id: string | null;
  current_evidence: TurnTraceEvidenceItem | null;
  history: TurnTraceEvidenceItem[];
}

export interface RunTraceSummary {
  run_id: string;
  total_turns: number;
  status_counts: Record<string, number>;
  unique_matched_trace_ids: number;
  turns_with_missing_flags: number;
}

export function traceStatusTone(status: string): SemanticBadgeTone {
  switch (status) {
    case "collected":
    case "imported_offline":
      return "pass";
    case "pending":
    case "polling":
      return "running";
    case "partial":
    case "missing":
      return "uncertain";
    case "error":
      return "fail";
    default:
      return "neutral";
  }
}

export function formatTraceStatusLabel(status: string, isVi: boolean): string {
  if (!isVi) {
    switch (status) {
      case "collected":
        return "Collected";
      case "imported_offline":
        return "Imported Offline";
      case "partial":
        return "Partial Evidence";
      case "missing":
        return "Trace Missing";
      case "error":
        return "Trace Error";
      case "pending":
        return "Trace Pending";
      case "polling":
        return "Polling Trace";
      case "not_configured":
        return "No Trace Configured";
      default:
        return status;
    }
  }
  switch (status) {
    case "collected":
      return "Đã thu thập trace";
    case "imported_offline":
      return "Đã nhập trace offline";
    case "partial":
      return "Thiếu một phần bằng chứng";
    case "missing":
      return "Không tìm thấy trace";
    case "error":
      return "Lỗi thu thập trace";
    case "pending":
      return "Đang chờ lấy trace";
    case "polling":
      return "Đang thăm dò trace";
    case "not_configured":
      return "Không cấu hình trace";
    default:
      return status;
  }
}

const DEFAULT_NO_CODE_FIELDS: TraceExtractionFieldSpec[] = [
  {
    field_key: "response_text",
    label: "Phản hồi quan sát (Observed Response)",
    category: "response",
    source_mode: "preset",
    source_path: "$.output.response_text",
    value_type: "string",
    required: true,
    redact: false,
    enabled: true,
  },
  {
    field_key: "card_items",
    label: "Danh sách thẻ gợi ý (Card Items)",
    category: "cards",
    source_mode: "preset",
    source_path: "$.output.card_items",
    value_type: "array",
    required: false,
    redact: false,
    enabled: true,
  },
  {
    field_key: "suggestions",
    label: "Gợi ý tiếp theo (Suggestions)",
    category: "suggestions",
    source_mode: "preset",
    source_path: "$.output.suggestions",
    value_type: "array",
    required: false,
    redact: false,
    enabled: true,
  },
  {
    field_key: "observed_trace_flow",
    label: "Luồng quan sát từ trace (Observed Flow)",
    category: "flow",
    source_mode: "preset",
    source_path: "$.metadata.flow",
    value_type: "string",
    required: false,
    redact: false,
    enabled: true,
  },
  {
    field_key: "last_turn_tools",
    label: "Công cụ đã gọi (Last Turn Tools)",
    category: "tools",
    source_mode: "preset",
    source_path: "$.metadata.last_turn_tools",
    value_type: "array",
    required: false,
    redact: false,
    enabled: true,
  },
  {
    field_key: "turn_facts",
    label: "Dữ kiện lượt hội thoại (Turn Facts)",
    category: "turn_facts",
    source_mode: "preset",
    source_path: "$.output.turn_facts",
    value_type: "object",
    required: false,
    redact: false,
    enabled: true,
  },
  {
    field_key: "prompt_chars",
    label: "Số ký tự prompt (Prompt Chars)",
    category: "metrics",
    source_mode: "jsonpath",
    source_path: "$.observations[?(@.type=='GENERATION')].metadata.prompt_chars",
    value_type: "integer",
    required: false,
    redact: false,
    enabled: true,
  },
];

function renderFieldValue(val: unknown): string {
  if (val === null || val === undefined) return "—";
  if (typeof val === "string") return val;
  if (typeof val === "number" || typeof val === "boolean") return String(val);
  try {
    return JSON.stringify(val, null, 2);
  } catch {
    return String(val);
  }
}

/* =========================================================================
 * 1. TurnTraceEvidenceSection — Embedded inside each Turn Card in RunsView
 * ========================================================================= */

export function TurnTraceEvidenceSection({
  runId,
  turnExecutionId,
  turnIndex,
  traceStatus,
  locale,
  onRefetched,
}: {
  runId: string;
  turnExecutionId: string;
  turnIndex: number;
  traceStatus: string;
  locale: string;
  onRefetched?: () => void;
}) {
  const isVi = locale === "vi";
  const queryClient = useQueryClient();
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const traceQuery = useQuery<TurnTraceResponse>({
    queryKey: ["turn-trace", runId, turnExecutionId, traceStatus],
    queryFn: () =>
      apiFetch<TurnTraceResponse>(`/api/v1/runs/${runId}/turns/${turnExecutionId}/trace`),
    enabled: Boolean(runId && turnExecutionId),
  });

  const refetchMutation = useMutation({
    mutationFn: () =>
      apiFetch<Record<string, unknown>>(
        `/api/v1/runs/${runId}/turns/${turnExecutionId}/trace/refetch`,
        {
          method: "POST",
          body: JSON.stringify({ execute_sync: true }),
        },
      ),
    onSuccess: () => {
      setErrorMsg(null);
      void queryClient.invalidateQueries({ queryKey: ["turn-trace", runId, turnExecutionId] });
      void queryClient.invalidateQueries({ queryKey: ["run-trace-summary", runId] });
      onRefetched?.();
    },
    onError: (err) => {
      setErrorMsg(normalizeApiError(err).message);
    },
  });

  const effectiveStatus = traceQuery.data?.trace_status ?? traceStatus;
  const current = traceQuery.data?.current_evidence ?? null;
  const history = traceQuery.data?.history ?? [];
  const selectedFields = current?.normalized_evidence?.selected_fields ?? {};
  const selectedEntries = Object.entries(selectedFields);

  return (
    <div
      data-testid={`turn-${turnIndex}-trace-section`}
      className="space-y-2 rounded-md border border-[var(--ve-border-default)] bg-[var(--ve-bg-elevated)] p-2.5"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <Database className="h-3.5 w-3.5 text-[var(--ve-text-muted)]" />
          <span className="text-[11px] font-semibold text-[var(--ve-text-primary)]">
            {isVi
              ? "Bằng chứng Trace (Observed — tách biệt Kỳ vọng & Chấm điểm)"
              : "Trace Evidence (Observed — separate from Expected & Evaluation)"}
          </span>
          <SemanticBadge
            tone={traceStatusTone(effectiveStatus)}
            variant="soft"
            data-testid={`turn-${turnIndex}-trace-status`}
          >
            {formatTraceStatusLabel(effectiveStatus, isVi)}
          </SemanticBadge>
        </div>
        <Button
          variant="ghost"
          size="sm"
          data-testid={`turn-${turnIndex}-refetch-trace-btn`}
          disabled={refetchMutation.isPending || effectiveStatus === "not_configured"}
          onClick={() => refetchMutation.mutate()}
        >
          <RefreshCw
            className={`mr-1 h-3 w-3 ${refetchMutation.isPending ? "animate-spin" : ""}`}
          />
          {isVi ? "Lấy lại Trace (không gọi lại bot)" : "Re-fetch Trace (no replay)"}
        </Button>
      </div>

      {errorMsg && <ErrorBanner message={errorMsg} />}

      {effectiveStatus === "not_configured" && !current && (
        <div className="text-[11px] text-[var(--ve-text-muted)]">
          {isVi
            ? "Lần chạy này không gắn Trace Connector (target không cần trace vẫn hoạt động bình thường). Bạn có thể nhập file JSON trace offline ở thanh công cụ phía trên."
            : "No trace connector configured for this run. Target execution works normally without traces, or you can import offline JSON traces."}
        </div>
      )}

      {current && (current.error_code || current.error_message) && (
        <div className="flex items-start gap-1.5 rounded border border-[var(--ve-border-default)] bg-[var(--ve-bg-subtle)] p-2 text-[11px] text-[var(--ve-text-secondary)]">
          <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-[var(--ve-text-muted)]" />
          <div>
            <span className="font-mono font-semibold">{current.error_code ?? "TRACE_ISSUE"}</span>
            {current.error_message ? `: ${current.error_message}` : ""}
          </div>
        </div>
      )}

      {current && current.missing_evidence_flags.length > 0 && (
        <div
          data-testid={`turn-${turnIndex}-missing-flags`}
          className="flex flex-wrap items-center gap-1.5 text-[11px]"
        >
          <span className="font-medium text-[var(--ve-text-secondary)]">
            {isVi ? "Bằng chứng còn thiếu:" : "Missing evidence flags:"}
          </span>
          {current.missing_evidence_flags.map((flag) => (
            <SemanticBadge key={flag} tone="uncertain" variant="outline">
              {flag}
            </SemanticBadge>
          ))}
        </div>
      )}

      {selectedEntries.length > 0 && (
        <div
          data-testid={`turn-${turnIndex}-trace-fields`}
          className="grid grid-cols-1 gap-1.5 sm:grid-cols-2"
        >
          {selectedEntries.map(([key, info]) => (
            <div
              key={key}
              className="rounded border border-[var(--ve-border-subtle)] bg-[var(--ve-bg-subtle)] p-2 text-[11px]"
            >
              <div className="flex items-center justify-between gap-1">
                <span className="font-medium text-[var(--ve-text-secondary)]">{info.label}</span>
                <SemanticBadge
                  tone={
                    info.status === "extracted"
                      ? "pass"
                      : info.status === "missing"
                        ? "uncertain"
                        : "neutral"
                  }
                  variant="outline"
                >
                  {info.status === "extracted"
                    ? isVi
                      ? "Có dữ liệu"
                      : "Extracted"
                    : info.status === "missing"
                      ? isVi
                        ? "Thiếu"
                        : "Missing"
                      : info.status}
                </SemanticBadge>
              </div>
              <div className="mt-1 max-h-28 overflow-auto font-mono text-[11px] whitespace-pre-wrap text-[var(--ve-text-primary)]">
                {renderFieldValue(info.value)}
              </div>
            </div>
          ))}
        </div>
      )}

      {/* Collapsed Advanced Trace Diagnostics & Immutable History (R11, R12) */}
      {current && (
        <details
          data-testid={`turn-${turnIndex}-trace-diagnostics`}
          className="rounded border border-[var(--ve-border-subtle)] bg-[var(--ve-bg-subtle)] px-2.5 py-1.5 text-[11px]"
        >
          <summary className="cursor-pointer font-medium text-[var(--ve-text-muted)]">
            {isVi
              ? `Chẩn đoán Trace nâng cao (trace_id: ${current.matched_trace_id ?? "chưa có"} · ${history.length} bản ghi lịch sử)`
              : `Advanced Trace Diagnostics (trace_id: ${current.matched_trace_id ?? "none"} · ${history.length} snapshot(s))`}
          </summary>
          <div className="mt-2 space-y-2">
            <div className="flex flex-wrap items-center gap-3 font-mono text-[10px] text-[var(--ve-text-muted)]">
              <span>provenance={current.provenance}</span>
              <span>parse={current.parse_status}</span>
              <span>polls={current.poll_attempts}</span>
              <span>
                redacted={Number(current.redaction_summary?.redacted_count ?? 0)}
              </span>
              {current.raw_trace_sha256 && (
                <span>raw_sha256={current.raw_trace_sha256.slice(0, 12)}…</span>
              )}
              {current.raw_trace_artifact_id && (
                <a
                  href={`/api/v1/artifacts/${current.raw_trace_artifact_id}/download`}
                  target="_blank"
                  rel="noreferrer"
                  className="inline-flex items-center gap-1 text-[var(--ve-brand-primary)] underline"
                >
                  <Download className="h-3 w-3" />
                  {isVi ? "Tải raw trace" : "Download raw trace"}
                </a>
              )}
            </div>
            <div>
              <div className="text-[10px] font-medium text-[var(--ve-text-muted)]">
                {isVi ? "Bằng chứng tương quan (Correlation Proof)" : "Correlation Proof"}
              </div>
              <pre className="mt-0.5 overflow-x-auto rounded bg-[var(--ve-bg-elevated)] p-1.5 font-mono text-[10px]">
                {JSON.stringify(current.correlation_proof, null, 2)}
              </pre>
            </div>
            {history.length > 0 && (
              <div className="space-y-1">
                <div className="flex items-center gap-1 text-[10px] font-medium text-[var(--ve-text-muted)]">
                  <History className="h-3 w-3" />
                  {isVi ? "Lịch sử bằng chứng bất biến" : "Immutable Evidence History"}
                </div>
                {history.map((snap) => (
                  <div
                    key={snap.id}
                    className="flex flex-wrap items-center justify-between gap-2 rounded bg-[var(--ve-bg-elevated)] px-2 py-1 font-mono text-[10px]"
                  >
                    <span>
                      #{snap.collection_attempt_no} · {snap.status} ({snap.provenance})
                      {snap.is_current ? (isVi ? " [hiện tại]" : " [current]") : ""}
                    </span>
                    <span>
                      {snap.matched_trace_id ?? "no-trace"} ·{" "}
                      {snap.raw_trace_sha256 ? snap.raw_trace_sha256.slice(0, 8) : "no-raw"}
                    </span>
                  </div>
                ))}
              </div>
            )}
          </div>
        </details>
      )}
    </div>
  );
}

/* =========================================================================
 * 2. TraceConfigModal — No-code Trace Connector + Versioned Extraction Profile
 * ========================================================================= */

export function TraceConfigModal({
  open,
  onOpenChange,
  projectId,
  locale,
  onSaved,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  projectId: string | null;
  locale: string;
  onSaved?: (connectorId?: string, profileId?: string) => void;
}) {
  const isVi = locale === "vi";
  const queryClient = useQueryClient();
  const [section, setSection] = useState<"connector" | "profile">("connector");
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);

  // Connector form
  const [connName, setConnName] = useState("Mock Langfuse Connector");
  const [connType, setConnType] = useState<"langfuse_mock" | "generic_json_mock" | "none">(
    "langfuse_mock",
  );
  const [corrStrategy, setCorrStrategy] = useState("trace_id_then_session_turn");
  const [maxPolls, setMaxPolls] = useState("3");

  // Profile form (No-code + optional JSON advanced with lossless parity)
  const [profileKey, setProfileKey] = useState("default_chatbot_trace");
  const [profileName, setProfileName] = useState("Cấu hình trích xuất Trace chuẩn");
  const [fields, setFields] = useState<TraceExtractionFieldSpec[]>(DEFAULT_NO_CODE_FIELDS);
  const [jsonMode, setJsonMode] = useState(false);
  const [rawProfileJson, setRawProfileJson] = useState("");
  const [customKey, setCustomKey] = useState("");
  const [customLabel, setCustomLabel] = useState("");
  const [customPath, setCustomPath] = useState("");

  useEffect(() => {
    if (open) {
      setErrorMsg(null);
      setSuccessMsg(null);
    }
  }, [open]);

  const connectorsQuery = useQuery<TraceConnectorItem[]>({
    queryKey: ["trace-connectors", projectId],
    queryFn: () =>
      apiFetch<TraceConnectorItem[]>(`/api/v1/projects/${projectId}/trace-connectors`),
    enabled: Boolean(projectId) && open,
  });

  const profilesQuery = useQuery<TraceProfileItem[]>({
    queryKey: ["trace-profiles", projectId],
    queryFn: () => apiFetch<TraceProfileItem[]>(`/api/v1/projects/${projectId}/trace-profiles`),
    enabled: Boolean(projectId) && open,
  });

  const createConnectorMutation = useMutation({
    mutationFn: () =>
      apiFetch<TraceConnectorItem>(`/api/v1/projects/${projectId}/trace-connectors`, {
        method: "POST",
        body: JSON.stringify({
          name: connName.trim() || "Mock Trace Connector",
          connector_type: connType,
          config: {
            correlation_strategy: corrStrategy,
            max_poll_attempts: Math.max(1, Math.min(10, Number(maxPolls) || 3)),
            allow_live_calls: false,
          },
        }),
      }),
    onSuccess: (created) => {
      setErrorMsg(null);
      setSuccessMsg(
        isVi
          ? `Đã tạo Trace Connector "${created.name}" (chế độ Mock $0).`
          : `Created Trace Connector "${created.name}" (Mock $0).`,
      );
      void queryClient.invalidateQueries({ queryKey: ["trace-connectors", projectId] });
      onSaved?.(created.id, undefined);
    },
    onError: (err) => setErrorMsg(normalizeApiError(err).message),
  });

  const createProfileMutation = useMutation({
    mutationFn: () => {
      let configObj: TraceExtractionProfileConfig;
      if (jsonMode) {
        configObj = JSON.parse(rawProfileJson) as TraceExtractionProfileConfig;
      } else {
        configObj = {
          fields,
          preserve_raw_trace: true,
          redact_keys: [
            "api_key",
            "authorization",
            "password",
            "secret",
            "token",
            "cookie",
          ],
          redact_pii_patterns: false,
        };
      }
      return apiFetch<TraceProfileItem>(`/api/v1/projects/${projectId}/trace-profiles`, {
        method: "POST",
        body: JSON.stringify({
          profile_key: profileKey.trim() || "default_chatbot_trace",
          name: profileName.trim() || "Trace Extraction Profile",
          description: "Versioned no-code trace extraction profile",
          config: configObj,
        }),
      });
    },
    onSuccess: (created) => {
      setErrorMsg(null);
      setSuccessMsg(
        isVi
          ? `Đã lưu phiên bản v${created.version_number} cho cấu hình "${created.name}".`
          : `Saved v${created.version_number} of "${created.name}".`,
      );
      void queryClient.invalidateQueries({ queryKey: ["trace-profiles", projectId] });
      onSaved?.(undefined, created.id);
    },
    onError: (err) => setErrorMsg(normalizeApiError(err).message),
  });

  function toggleJsonMode() {
    if (!jsonMode) {
      setRawProfileJson(
        JSON.stringify(
          {
            fields,
            preserve_raw_trace: true,
            redact_keys: ["api_key", "authorization", "password", "secret", "token", "cookie"],
            redact_pii_patterns: false,
          },
          null,
          2,
        ),
      );
      setJsonMode(true);
    } else {
      try {
        const parsed = JSON.parse(rawProfileJson) as TraceExtractionProfileConfig;
        if (Array.isArray(parsed.fields)) {
          setFields(parsed.fields);
        }
        setErrorMsg(null);
        setJsonMode(false);
      } catch {
        setErrorMsg(
          isVi
            ? "JSON không hợp lệ — vui lòng sửa lỗi cú pháp trước khi quay lại chế độ No-code."
            : "Invalid JSON — fix syntax before switching back to No-code mode.",
        );
      }
    }
  }

  function addCustomField() {
    const key = customKey.trim();
    const path = customPath.trim();
    if (!key || !path) return;
    setFields((prev) => [
      ...prev,
      {
        field_key: key,
        label: customLabel.trim() || key,
        category: "custom",
        source_mode: path.includes("[?(") || path.includes("[*]") ? "jsonpath" : "path",
        source_path: path,
        value_type: "any",
        required: false,
        redact: false,
        enabled: true,
      },
    ]);
    setCustomKey("");
    setCustomLabel("");
    setCustomPath("");
  }

  return (
    <ModalDialog
      open={open}
      onOpenChange={onOpenChange}
      title={isVi ? "Cấu hình Trace & Trích xuất bằng chứng" : "Trace Connector & Extraction Profile"}
      description={
        isVi
          ? "Thiết lập kết nối Trace (Mock $0, tách biệt Target) và chọn các trường cần trích xuất không cần viết code."
          : "Configure Trace Connector (Mock $0, decoupled from Target) and choose trace fields no-code."
      }
    >
      <div className="space-y-4">
        <div className="flex items-center gap-2 border-b border-[var(--ve-border-default)] pb-2">
          <Button
            variant={section === "connector" ? "primary" : "ghost"}
            size="sm"
            onClick={() => setSection("connector")}
          >
            <Settings2 className="mr-1.5 h-3.5 w-3.5" />
            {isVi ? "1. Trace Connector" : "1. Trace Connector"}
          </Button>
          <Button
            variant={section === "profile" ? "primary" : "ghost"}
            size="sm"
            data-testid="trace-config-profile-tab"
            onClick={() => setSection("profile")}
          >
            <SlidersHorizontal className="mr-1.5 h-3.5 w-3.5" />
            {isVi ? "2. Chọn trường trích xuất (No-code)" : "2. Extraction Fields (No-code)"}
          </Button>
        </div>

        {errorMsg && <ErrorBanner message={errorMsg} />}
        {successMsg && (
          <div className="flex items-center gap-2 rounded-md border border-[var(--ve-border-default)] bg-[var(--ve-bg-subtle)] px-3 py-2 text-xs text-[var(--ve-text-primary)]">
            <CheckCircle2 className="h-4 w-4 text-[var(--ve-brand-primary)]" />
            <span>{successMsg}</span>
          </div>
        )}

        {section === "connector" ? (
          <div className="space-y-3">
            <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
              <FormField label={isVi ? "Tên Trace Connector" : "Connector Name"} required>
                <Input
                  value={connName}
                  onChange={(e) => setConnName(e.target.value)}
                  data-testid="trace-connector-name-input"
                />
              </FormField>
              <FormField label={isVi ? "Loại Connector (Mock $0)" : "Connector Type (Mock $0)"}>
                <SelectMenu
                  ariaLabel="Trace connector type"
                  value={connType}
                  onChange={(v) =>
                    setConnType(v as "langfuse_mock" | "generic_json_mock" | "none")
                  }
                  options={[
                    { value: "langfuse_mock", label: "Langfuse Mock Connector ($0)" },
                    {
                      value: "generic_json_mock",
                      label: "Generic JSON Mock (IT Helpdesk / Không Langfuse)",
                    },
                    { value: "none", label: isVi ? "Tắt Trace (None)" : "Disabled (None)" },
                  ]}
                />
              </FormField>
              <FormField label={isVi ? "Chiến lược tương quan (Correlation)" : "Correlation Strategy"}>
                <SelectMenu
                  ariaLabel="Correlation strategy"
                  value={corrStrategy}
                  onChange={setCorrStrategy}
                  options={[
                    {
                      value: "trace_id_then_session_turn",
                      label: isVi
                        ? "Ưu tiên trace_id → session_id + lượt (khuyên dùng)"
                        : "trace_id then session_id + turn (recommended)",
                    },
                    {
                      value: "session_turn_strict",
                      label: isVi ? "Khớp chặt session_id + lượt" : "Strict session_id + turn",
                    },
                    {
                      value: "explicit_trace_id",
                      label: isVi ? "Chỉ khớp theo trace_id tường minh" : "Explicit trace_id only",
                    },
                  ]}
                />
              </FormField>
              <FormField label={isVi ? "Số lần thăm dò tối đa (1–10)" : "Max Poll Attempts (1–10)"}>
                <Input
                  type="number"
                  min={1}
                  max={10}
                  value={maxPolls}
                  onChange={(e) => setMaxPolls(e.target.value)}
                />
              </FormField>
            </div>

            <div className="flex justify-end">
              <Button
                variant="primary"
                size="sm"
                data-testid="save-trace-connector-btn"
                disabled={createConnectorMutation.isPending || !projectId}
                onClick={() => createConnectorMutation.mutate()}
              >
                <Plus className="mr-1.5 h-3.5 w-3.5" />
                {isVi ? "Tạo Trace Connector" : "Create Trace Connector"}
              </Button>
            </div>

            {(connectorsQuery.data?.length ?? 0) > 0 && (
              <div className="space-y-1.5 border-t border-[var(--ve-border-subtle)] pt-3">
                <div className="text-xs font-medium text-[var(--ve-text-secondary)]">
                  {isVi ? "Connectors hiện có trong dự án" : "Existing Project Connectors"}
                </div>
                {connectorsQuery.data?.map((c) => (
                  <div
                    key={c.id}
                    className="flex items-center justify-between rounded border border-[var(--ve-border-subtle)] bg-[var(--ve-bg-subtle)] px-2.5 py-1.5 text-xs"
                  >
                    <div>
                      <span className="font-medium text-[var(--ve-text-primary)]">{c.name}</span>{" "}
                      <span className="font-mono text-[11px] text-[var(--ve-text-muted)]">
                        ({c.connector_type})
                      </span>
                    </div>
                    <SemanticBadge tone={c.is_active ? "pass" : "neutral"} variant="dot">
                      {c.is_active ? (isVi ? "Hoạt động" : "Active") : "Inactive"}
                    </SemanticBadge>
                  </div>
                ))}
              </div>
            )}
          </div>
        ) : (
          <div className="space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="grid flex-1 grid-cols-1 gap-2 sm:grid-cols-2">
                <FormField label={isVi ? "Mã cấu hình (Profile Key)" : "Profile Key"} required>
                  <Input
                    value={profileKey}
                    onChange={(e) => setProfileKey(e.target.value)}
                    data-testid="trace-profile-key-input"
                  />
                </FormField>
                <FormField label={isVi ? "Tên hiển thị" : "Display Name"} required>
                  <Input
                    value={profileName}
                    onChange={(e) => setProfileName(e.target.value)}
                  />
                </FormField>
              </div>
              <Button
                variant="secondary"
                size="sm"
                data-testid="toggle-trace-json-mode-btn"
                onClick={toggleJsonMode}
              >
                <Code2 className="mr-1.5 h-3.5 w-3.5" />
                {jsonMode
                  ? isVi
                    ? "Quay lại No-code"
                    : "Back to No-code"
                  : isVi
                    ? "JSON nâng cao"
                    : "Advanced JSON"}
              </Button>
            </div>

            {jsonMode ? (
              <FormField label={isVi ? "Cấu hình JSON trích xuất (Lossless)" : "Extraction Profile JSON"}>
                <Textarea
                  rows={12}
                  className="font-mono text-xs"
                  value={rawProfileJson}
                  onChange={(e) => setRawProfileJson(e.target.value)}
                  data-testid="trace-profile-json-textarea"
                />
              </FormField>
            ) : (
              <div className="space-y-2">
                <div className="text-xs font-medium text-[var(--ve-text-secondary)]">
                  {isVi
                    ? "Chọn các trường cần trích xuất từ Trace (mỗi lần lưu tạo phiên bản mới bất biến):"
                    : "Select trace fields to extract (each save creates a new immutable version):"}
                </div>
                <div className="max-h-60 space-y-1.5 overflow-y-auto rounded-md border border-[var(--ve-border-default)] p-2">
                  {fields.map((f, idx) => (
                    <div
                      key={f.field_key}
                      className="flex flex-wrap items-center justify-between gap-2 rounded bg-[var(--ve-bg-subtle)] px-2.5 py-1.5 text-xs"
                    >
                      <Checkbox
                        checked={f.enabled}
                        onChange={(e) =>
                          setFields((prev) =>
                            prev.map((item, i) =>
                              i === idx ? { ...item, enabled: e.target.checked } : item,
                            ),
                          )
                        }
                        label={`${f.label}`}
                      />
                      <span className="font-mono text-[10px] text-[var(--ve-text-muted)]">
                        {f.source_path}
                      </span>
                    </div>
                  ))}
                </div>

                {/* Add custom JSONPath / dot-path field */}
                <div className="grid grid-cols-1 gap-2 rounded-md border border-[var(--ve-border-subtle)] bg-[var(--ve-bg-subtle)] p-2.5 sm:grid-cols-4">
                  <Input
                    placeholder={isVi ? "Mã trường (VD: cart_total)" : "field_key"}
                    value={customKey}
                    onChange={(e) => setCustomKey(e.target.value)}
                    data-testid="trace-custom-field-key"
                  />
                  <Input
                    placeholder={isVi ? "Nhãn hiển thị" : "Label"}
                    value={customLabel}
                    onChange={(e) => setCustomLabel(e.target.value)}
                  />
                  <Input
                    placeholder="$.output.card_items[0].nested.price"
                    value={customPath}
                    onChange={(e) => setCustomPath(e.target.value)}
                    data-testid="trace-custom-field-path"
                  />
                  <Button
                    variant="secondary"
                    size="sm"
                    data-testid="add-trace-custom-field-btn"
                    onClick={addCustomField}
                  >
                    <Plus className="mr-1 h-3.5 w-3.5" />
                    {isVi ? "Thêm trường" : "Add Field"}
                  </Button>
                </div>
              </div>
            )}

            <div className="flex justify-end">
              <Button
                variant="primary"
                size="sm"
                data-testid="save-trace-profile-btn"
                disabled={createProfileMutation.isPending || !projectId}
                onClick={() => createProfileMutation.mutate()}
              >
                {isVi ? "Lưu phiên bản Profile mới" : "Save New Profile Version"}
              </Button>
            </div>

            {(profilesQuery.data?.length ?? 0) > 0 && (
              <div className="space-y-1 border-t border-[var(--ve-border-subtle)] pt-2">
                <div className="text-xs font-medium text-[var(--ve-text-secondary)]">
                  {isVi ? "Các phiên bản Profile đã lưu" : "Saved Profile Versions"}
                </div>
                {profilesQuery.data?.slice(0, 6).map((p) => (
                  <div
                    key={p.id}
                    className="flex items-center justify-between rounded bg-[var(--ve-bg-subtle)] px-2.5 py-1 text-xs"
                  >
                    <span>
                      {p.name}{" "}
                      <span className="font-mono text-[11px] text-[var(--ve-text-muted)]">
                        ({p.profile_key} v{p.version_number})
                      </span>
                    </span>
                    <span className="font-mono text-[10px] text-[var(--ve-text-muted)]">
                      {p.config.fields?.filter((f) => f.enabled).length ?? 0} fields
                    </span>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}
      </div>
    </ModalDialog>
  );
}

/* =========================================================================
 * 3. OfflineTraceImportModal — Preview & Commit Offline JSON/JSONL Traces
 * ========================================================================= */

export function OfflineTraceImportModal({
  open,
  onOpenChange,
  runId,
  locale,
  onImported,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  runId: string;
  locale: string;
  onImported?: () => void;
}) {
  const isVi = locale === "vi";
  const [contentText, setContentText] = useState("");
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [previewData, setPreviewData] = useState<{
    total_records: number;
    matched_count: number;
    unmatched_count: number;
    ambiguous_count: number;
    malformed_count: number;
    can_commit: boolean;
  } | null>(null);

  useEffect(() => {
    if (open) {
      setErrorMsg(null);
      setPreviewData(null);
    }
  }, [open]);

  const previewMutation = useMutation({
    mutationFn: () =>
      apiFetch<{
        total_records: number;
        matched_count: number;
        unmatched_count: number;
        ambiguous_count: number;
        malformed_count: number;
        can_commit: boolean;
      }>(`/api/v1/runs/${runId}/traces/import/preview`, {
        method: "POST",
        body: JSON.stringify({ content_text: contentText }),
      }),
    onSuccess: (data) => {
      setErrorMsg(null);
      setPreviewData(data);
    },
    onError: (err) => setErrorMsg(normalizeApiError(err).message),
  });

  const commitMutation = useMutation({
    mutationFn: () =>
      apiFetch<Record<string, unknown>>(`/api/v1/runs/${runId}/traces/import/commit`, {
        method: "POST",
        body: JSON.stringify({ content_text: contentText }),
      }),
    onSuccess: () => {
      setErrorMsg(null);
      onImported?.();
      onOpenChange(false);
    },
    onError: (err) => setErrorMsg(normalizeApiError(err).message),
  });

  return (
    <ModalDialog
      open={open}
      onOpenChange={onOpenChange}
      title={isVi ? "Nhập Trace JSON / JSONL Offline" : "Import Offline Trace JSON / JSONL"}
      description={
        isVi
          ? "Đối chiếu bằng chứng trace từ file JSON/JSONL theo session_id / turn_index / trace_id mà không gọi lại chatbot."
          : "Match offline JSON/JSONL traces strictly by session_id / turn_index / trace_id without replaying the chatbot."
      }
    >
      <div className="space-y-3">
        {errorMsg && <ErrorBanner message={errorMsg} />}

        <FormField
          label={isVi ? "Nội dung JSON hoặc JSONL Trace" : "Trace JSON or JSONL Content"}
          required
        >
          <Textarea
            rows={10}
            className="font-mono text-xs"
            placeholder='[{"id": "trace-01", "sessionId": "...", "metadata": {"turn_index": 1}, "output": {"response_text": "..."}}]'
            value={contentText}
            onChange={(e) => {
              setContentText(e.target.value);
              setPreviewData(null);
            }}
            data-testid="offline-trace-json-input"
          />
        </FormField>

        {previewData && (
          <div
            data-testid="offline-trace-preview-summary"
            className="flex flex-wrap items-center gap-2 rounded-md border border-[var(--ve-border-default)] bg-[var(--ve-bg-subtle)] p-2.5 text-xs"
          >
            <SemanticBadge tone="pass" variant="soft">
              {isVi ? `Khớp: ${previewData.matched_count}` : `Matched: ${previewData.matched_count}`}
            </SemanticBadge>
            <SemanticBadge tone="neutral" variant="outline">
              {isVi
                ? `Không khớp: ${previewData.unmatched_count}`
                : `Unmatched: ${previewData.unmatched_count}`}
            </SemanticBadge>
            {previewData.ambiguous_count > 0 && (
              <SemanticBadge tone="fail" variant="soft">
                {isVi
                  ? `Mơ hồ: ${previewData.ambiguous_count}`
                  : `Ambiguous: ${previewData.ambiguous_count}`}
              </SemanticBadge>
            )}
            {previewData.malformed_count > 0 && (
              <SemanticBadge tone="uncertain" variant="soft">
                {isVi
                  ? `JSON lỗi: ${previewData.malformed_count}`
                  : `Malformed: ${previewData.malformed_count}`}
              </SemanticBadge>
            )}
          </div>
        )}

        <div className="flex justify-end gap-2">
          <Button variant="ghost" size="sm" onClick={() => onOpenChange(false)}>
            {isVi ? "Đóng" : "Close"}
          </Button>
          <Button
            variant="secondary"
            size="sm"
            data-testid="offline-trace-preview-btn"
            disabled={!contentText.trim() || previewMutation.isPending}
            onClick={() => previewMutation.mutate()}
          >
            {isVi ? "Xem trước đối chiếu" : "Preview Match"}
          </Button>
          <Button
            variant="primary"
            size="sm"
            data-testid="offline-trace-commit-btn"
            disabled={!previewData?.can_commit || commitMutation.isPending}
            onClick={() => commitMutation.mutate()}
          >
            <FileUp className="mr-1.5 h-3.5 w-3.5" />
            {isVi ? "Xác nhận nhập Trace" : "Commit Trace Import"}
          </Button>
        </div>
      </div>
    </ModalDialog>
  );
}
