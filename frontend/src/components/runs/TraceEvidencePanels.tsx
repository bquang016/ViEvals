import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  Check,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Code2,
  Copy,
  Database,
  Download,
  FileJson,
  FileUp,
  History,
  Maximize2,
  Minimize2,
  Plus,
  RefreshCw,
  Search,
  Settings2,
  SlidersHorizontal,
} from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { apiFetch, normalizeApiError } from "../../api/client";
import { messages } from "../../i18n/messages";
import { ErrorBanner } from "../shared";
import {
  Button,
  Checkbox,
  Drawer,
  FormField,
  Input,
  ModalDialog,
  SelectMenu,
  SemanticBadge,
  Textarea,
  UiIcon,
  type SemanticBadgeTone,
} from "../ui";

export interface TraceConnectorItem {
  id: string;
  project_id: string;
  name: string;
  connector_type:
    | "langflow_monitor"
    | "langfuse_live"
    | "generic_json_http"
    | "langfuse_mock"
    | "generic_json_mock"
    | "none";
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
    full_trace?: Record<string, unknown>;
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
    label: "Phản hồi quan sát",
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
    label: "Danh sách thẻ gợi ý",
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
    label: "Gợi ý tiếp theo",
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
    label: "Luồng quan sát từ Trace",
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

interface TraceSpanNode {
  id: string;
  name: string;
  type?: string;
  status?: string;
  latencyMs?: number;
  inputs?: unknown;
  outputs?: unknown;
  error?: unknown;
  modelName?: string | null;
  tokenUsage?: unknown;
  children?: TraceSpanNode[];
  raw?: Record<string, unknown>;
}

function toFiniteNumber(val: unknown): number | undefined {
  if (val === null || val === undefined || val === "") return undefined;
  const n = typeof val === "number" ? val : Number(val);
  return Number.isFinite(n) && n >= 0 ? n : undefined;
}

function formatLatencyMs(ms: unknown): string {
  const n = toFiniteNumber(ms);
  if (n === undefined) return "—";
  if (n >= 1000) return `${(n / 1000).toFixed(2)} s`;
  return `${Math.round(n)} ms`;
}

function formatTokenUsage(usage: unknown): string | null {
  if (usage === null || usage === undefined) return null;
  if (typeof usage === "number" && Number.isFinite(usage)) {
    return usage.toLocaleString();
  }
  if (typeof usage === "object" && !Array.isArray(usage)) {
    const u = usage as Record<string, unknown>;
    const total = toFiniteNumber(u.total_tokens ?? u.totalTokens ?? u.total);
    const input = toFiniteNumber(u.prompt_tokens ?? u.input_tokens ?? u.inputTokens ?? u.input);
    const output = toFiniteNumber(
      u.completion_tokens ?? u.output_tokens ?? u.outputTokens ?? u.output,
    );
    if (total !== undefined) {
      if (input !== undefined && output !== undefined) {
        return `${total.toLocaleString()} (${input.toLocaleString()} / ${output.toLocaleString()})`;
      }
      return total.toLocaleString();
    }
    if (input !== undefined || output !== undefined) {
      return `${(input ?? 0).toLocaleString()} / ${(output ?? 0).toLocaleString()}`;
    }
  }
  return null;
}

function normalizeSpanNode(raw: unknown, fallbackId: string): TraceSpanNode | null {
  if (!raw || typeof raw !== "object" || Array.isArray(raw)) return null;
  const obj = raw as Record<string, unknown>;
  const id = String(obj.id ?? obj.span_id ?? obj.observation_id ?? fallbackId);
  const name = String(obj.name ?? obj.span_name ?? obj.type ?? id);
  const rawType = obj.type ?? obj.span_type ?? obj.kind;
  const rawStatus = obj.status ?? obj.level;
  const latencyMs = toFiniteNumber(obj.latencyMs ?? obj.latency_ms ?? obj.duration_ms);
  const inputs = obj.inputs !== undefined ? obj.inputs : obj.input;
  const outputs = obj.outputs !== undefined ? obj.outputs : obj.output;
  const modelName =
    typeof obj.modelName === "string"
      ? obj.modelName
      : typeof obj.model === "string"
        ? obj.model
        : null;
  const tokenUsage = obj.tokenUsage ?? obj.token_usage ?? obj.usage ?? obj.tokens;
  const rawChildren = Array.isArray(obj.children)
    ? obj.children
    : Array.isArray(obj.spans)
      ? obj.spans
      : [];
  const children = rawChildren
    .map((child, idx) => normalizeSpanNode(child, `${id}-child-${idx}`))
    .filter((child): child is TraceSpanNode => child !== null);

  return {
    id,
    name,
    type: rawType ? String(rawType) : undefined,
    status: rawStatus ? String(rawStatus) : undefined,
    latencyMs,
    inputs,
    outputs,
    error: obj.error ?? obj.statusMessage ?? obj.error_message,
    modelName,
    tokenUsage,
    children: children.length > 0 ? children : undefined,
    raw: obj,
  };
}

function extractSpanTree(fullTrace: Record<string, unknown>): TraceSpanNode[] {
  const source = Array.isArray(fullTrace.spans) && fullTrace.spans.length > 0
    ? fullTrace.spans
    : Array.isArray(fullTrace.observations)
      ? fullTrace.observations
      : [];
  return source
    .map((item, idx) => normalizeSpanNode(item, `span-${idx}`))
    .filter((item): item is TraceSpanNode => item !== null);
}

function findSpanById(nodes: TraceSpanNode[], targetId: string): TraceSpanNode | null {
  for (const node of nodes) {
    if (node.id === targetId) return node;
    if (node.children?.length) {
      const found = findSpanById(node.children, targetId);
      if (found) return found;
    }
  }
  return null;
}

function countSpans(nodes: TraceSpanNode[]): number {
  let total = 0;
  for (const node of nodes) {
    total += 1;
    if (node.children?.length) {
      total += countSpans(node.children);
    }
  }
  return total;
}

function filterSpanTree(nodes: TraceSpanNode[], query: string): TraceSpanNode[] {
  const q = query.trim().toLowerCase();
  if (!q) return nodes;
  const result: TraceSpanNode[] = [];
  for (const node of nodes) {
    const filteredChildren = node.children ? filterSpanTree(node.children, q) : [];
    const selfMatch =
      node.name.toLowerCase().includes(q) ||
      (node.type ? node.type.toLowerCase().includes(q) : false) ||
      node.id.toLowerCase().includes(q);
    if (selfMatch || filteredChildren.length > 0) {
      result.push({
        ...node,
        children: filteredChildren.length > 0 ? filteredChildren : undefined,
      });
    }
  }
  return result;
}

function TraceJsonBlock({
  title,
  data,
  emptyLabel,
  copyLabel,
  copiedLabel,
  expandLabel,
  collapseLabel,
  alwaysExpanded = false,
}: {
  title: string;
  data: unknown;
  emptyLabel: string;
  copyLabel: string;
  copiedLabel: string;
  expandLabel: string;
  collapseLabel: string;
  alwaysExpanded?: boolean;
}) {
  const [copied, setCopied] = useState(false);
  const [expanded, setExpanded] = useState(alwaysExpanded);
  const isEmpty = data === undefined || data === null;
  const formatted = useMemo(() => {
    if (isEmpty) return "";
    try {
      return typeof data === "string" ? data : JSON.stringify(data, null, 2);
    } catch {
      return String(data);
    }
  }, [data, isEmpty]);

  const isLong = formatted.split("\n").length > 14 || formatted.length > 900;

  return (
    <div className="overflow-hidden rounded-lg border border-[var(--ve-border-default)] bg-[var(--ve-bg-subtle)]">
      <div className="flex items-center justify-between gap-2 border-b border-[var(--ve-border-subtle)] bg-[var(--ve-bg-elevated)] px-3 py-2">
        <div className="flex min-w-0 items-center gap-2">
          <span className="truncate text-xs font-semibold text-[var(--ve-text-primary)]">
            {title}
          </span>
          {!isEmpty && (
            <span className="font-mono text-[11px] text-[var(--ve-text-muted)]">
              {typeof data === "string" ? "text" : "json"}
            </span>
          )}
        </div>
        {!isEmpty && (
          <div className="flex shrink-0 items-center gap-1">
            {!alwaysExpanded && isLong && (
              <Button
                variant="ghost"
                size="sm"
                className="h-7 px-2 text-[11px]"
                onClick={() => setExpanded((prev) => !prev)}
              >
                <UiIcon icon={expanded ? Minimize2 : Maximize2} size="xs" />
                {expanded ? collapseLabel : expandLabel}
              </Button>
            )}
            <Button
              variant="ghost"
              size="sm"
              className="h-7 px-2 text-[11px]"
              onClick={() => {
                void navigator.clipboard?.writeText(formatted);
                setCopied(true);
                window.setTimeout(() => setCopied(false), 1500);
              }}
            >
              <UiIcon icon={copied ? Check : Copy} size="xs" />
              {copied ? copiedLabel : copyLabel}
            </Button>
          </div>
        )}
      </div>
      {isEmpty ? (
        <div className="px-3 py-4 text-xs text-[var(--ve-text-muted)]">{emptyLabel}</div>
      ) : (
        <pre
          className={`${
            alwaysExpanded || expanded ? "max-h-none" : "max-h-80"
          } overflow-auto whitespace-pre-wrap break-words p-3 font-mono text-xs leading-relaxed text-[var(--ve-text-primary)]`}
        >
          {formatted}
        </pre>
      )}
    </div>
  );
}

function TraceSpanTreeItem({
  span,
  depth,
  selectedId,
  collapsedIds,
  totalLatencyMs,
  expandLabel,
  collapseLabel,
  onSelect,
  onToggleCollapse,
}: {
  span: TraceSpanNode;
  depth: number;
  selectedId: string;
  collapsedIds: Record<string, boolean>;
  totalLatencyMs?: number;
  expandLabel: string;
  collapseLabel: string;
  onSelect: (id: string) => void;
  onToggleCollapse: (id: string) => void;
}) {
  const hasChildren = Boolean(span.children && span.children.length > 0);
  const isCollapsed = Boolean(collapsedIds[span.id]);
  const isSelected = selectedId === span.id;
  const normalizedStatus = (span.status ?? "").toLowerCase();
  const isErr =
    normalizedStatus === "error" ||
    normalizedStatus === "failed" ||
    Boolean(span.error);
  const isOk =
    !isErr &&
    (normalizedStatus === "" ||
      normalizedStatus === "ok" ||
      normalizedStatus === "success" ||
      normalizedStatus === "collected");

  const ratioPct =
    totalLatencyMs && totalLatencyMs > 0 && span.latencyMs !== undefined
      ? Math.max(4, Math.min(100, Math.round((span.latencyMs / totalLatencyMs) * 100)))
      : null;

  return (
    <div className={depth > 0 ? "ml-3 border-l border-[var(--ve-border-default)] pl-2" : ""}>
      <div
        className={`group flex items-center gap-1 rounded-md transition-colors ${
          isSelected
            ? "bg-[var(--ve-bg-muted)] text-[var(--ve-text-primary)]"
            : "text-[var(--ve-text-secondary)] hover:bg-[var(--ve-bg-elevated)]"
        }`}
      >
        {hasChildren ? (
          <button
            type="button"
            aria-label={isCollapsed ? expandLabel : collapseLabel}
            onClick={(e) => {
              e.stopPropagation();
              onToggleCollapse(span.id);
            }}
            className="flex h-6 w-5 shrink-0 cursor-pointer items-center justify-center rounded text-[var(--ve-text-muted)] hover:text-[var(--ve-text-primary)]"
          >
            <UiIcon icon={isCollapsed ? ChevronRight : ChevronDown} size="xs" />
          </button>
        ) : (
          <span className="w-5 shrink-0" aria-hidden="true" />
        )}

        <button
          type="button"
          onClick={() => onSelect(span.id)}
          className="flex min-w-0 flex-1 cursor-pointer flex-col gap-1 py-1.5 pr-2 text-left"
        >
          <div className="flex items-center justify-between gap-2">
            <span className="flex min-w-0 items-center gap-1.5">
              <span
                className={`h-1.5 w-1.5 shrink-0 rounded-full ${
                  isErr
                    ? "bg-[var(--ve-verdict-fail-dot)]"
                    : isOk
                      ? "bg-[var(--ve-verdict-pass-dot)]"
                      : "bg-[var(--ve-text-muted)]"
                }`}
                aria-hidden="true"
              />
              <span className={`truncate text-xs ${isSelected ? "font-semibold" : "font-medium"}`}>
                {span.name}
              </span>
            </span>
            <span className="shrink-0 font-mono text-[11px] tabular-nums text-[var(--ve-text-muted)]">
              {formatLatencyMs(span.latencyMs)}
            </span>
          </div>
          {(span.type || ratioPct !== null) && (
            <div className="flex items-center justify-between gap-2 pl-3">
              <span className="truncate text-[11px] text-[var(--ve-text-muted)]">
                {span.type ?? ""}
              </span>
              {ratioPct !== null && (
                <div className="h-1 w-14 shrink-0 overflow-hidden rounded-full bg-[var(--ve-border-subtle)]">
                  <div
                    className={`h-full rounded-full ${
                      isErr ? "bg-[var(--ve-verdict-fail-dot)]" : "bg-[var(--ve-border-strong)]"
                    }`}
                    style={{ width: `${ratioPct}%` }}
                  />
                </div>
              )}
            </div>
          )}
        </button>
      </div>

      {hasChildren && !isCollapsed && (
        <div className="mt-0.5 space-y-0.5">
          {span.children!.map((child) => (
            <TraceSpanTreeItem
              key={child.id}
              span={child}
              depth={depth + 1}
              selectedId={selectedId}
              collapsedIds={collapsedIds}
              totalLatencyMs={totalLatencyMs}
              expandLabel={expandLabel}
              collapseLabel={collapseLabel}
              onSelect={onSelect}
              onToggleCollapse={onToggleCollapse}
            />
          ))}
        </div>
      )}
    </div>
  );
}

function TraceDetailsDrawer({
  open,
  onOpenChange,
  evidence,
  matchedTraceId,
  locale,
  onRefreshTrace,
  isRefreshing,
  canRefresh = true,
  refreshError,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  evidence: TurnTraceEvidenceItem | null;
  matchedTraceId: string | null;
  locale: string;
  onRefreshTrace?: () => void;
  isRefreshing?: boolean;
  canRefresh?: boolean;
  refreshError?: string | null;
}) {
  const t = messages[locale === "vi" ? "vi" : "en"];
  const fullTrace = useMemo(
    () =>
      (evidence?.normalized_evidence?.full_trace ??
        evidence?.normalized_evidence ??
        {}) as Record<string, unknown>,
    [evidence],
  );
  const spans = useMemo(() => extractSpanTree(fullTrace), [fullTrace]);
  const totalSpans = useMemo(() => countSpans(spans), [spans]);

  const [selectedId, setSelectedId] = useState<string>("__root__");
  const [viewTab, setViewTab] = useState<"io" | "raw">("io");
  const [spanFilter, setSpanFilter] = useState("");
  const [collapsedIds, setCollapsedIds] = useState<Record<string, boolean>>({});
  const [idCopied, setIdCopied] = useState(false);

  useEffect(() => {
    if (open) {
      setSelectedId("__root__");
      setViewTab("io");
      setSpanFilter("");
      setCollapsedIds({});
    }
  }, [open, evidence?.id]);

  const filteredSpans = useMemo(
    () => filterSpanTree(spans, spanFilter),
    [spans, spanFilter],
  );

  const selectedSpan = useMemo(
    () => (selectedId === "__root__" ? null : findSpanById(spans, selectedId)),
    [selectedId, spans],
  );

  const rootLatencyMs = toFiniteNumber(
    fullTrace.totalLatencyMs ??
      fullTrace.duration_ms ??
      evidence?.normalized_evidence?.observed_trace_metadata?.duration_ms,
  );
  const rootMeta = (fullTrace.metadata ??
    evidence?.normalized_evidence?.observed_trace_metadata ??
    {}) as Record<string, unknown>;

  const traceIdLabel = matchedTraceId ?? evidence?.matched_trace_id ?? evidence?.id ?? "";
  const activeId = selectedSpan ? selectedSpan.id : traceIdLabel;
  const activeTitle = selectedSpan
    ? selectedSpan.name
    : String(fullTrace.name ?? t.traceDrawerRootName);
  const rawActiveStatus = selectedSpan
    ? String(selectedSpan.status ?? (selectedSpan.error ? "error" : "ok"))
    : String(fullTrace.status ?? evidence?.status ?? "ok");
  const normalizedStatus = rawActiveStatus.toLowerCase();
  const activeLatency = selectedSpan ? selectedSpan.latencyMs : rootLatencyMs;
  const activeModel = selectedSpan
    ? selectedSpan.modelName
    : typeof rootMeta.model === "string"
      ? rootMeta.model
      : null;
  const activeTokens = formatTokenUsage(
    selectedSpan ? selectedSpan.tokenUsage : fullTrace.totalTokens ?? rootMeta.tokens,
  );
  const activeError = selectedSpan
    ? selectedSpan.error
    : evidence?.error_message || evidence?.error_code || fullTrace.error;
  const activeInput = selectedSpan
    ? selectedSpan.inputs
    : fullTrace.input !== undefined
      ? fullTrace.input
      : fullTrace.inputs;
  const activeOutput = selectedSpan
    ? selectedSpan.outputs
    : fullTrace.output !== undefined
      ? fullTrace.output
      : fullTrace.outputs !== undefined
        ? fullTrace.outputs
        : evidence?.normalized_evidence?.observed_response;

  const toolsCalled = Array.isArray(evidence?.normalized_evidence?.last_turn_tools)
    ? (evidence.normalized_evidence.last_turn_tools as string[])
    : [];

  const statusTone: SemanticBadgeTone =
    normalizedStatus === "ok" ||
    normalizedStatus === "success" ||
    normalizedStatus === "collected" ||
    normalizedStatus === "imported_offline"
      ? "pass"
      : normalizedStatus === "error" || normalizedStatus === "failed"
        ? "fail"
        : normalizedStatus === "partial" || normalizedStatus === "missing"
          ? "uncertain"
          : "neutral";

  const statusLabel =
    normalizedStatus === "ok" || normalizedStatus === "success"
      ? t.traceDrawerStatusSuccess
      : normalizedStatus === "error" || normalizedStatus === "failed"
        ? t.traceDrawerStatusError
        : rawActiveStatus;

  const handleDownloadJson = () => {
    const payload = selectedSpan?.raw ?? selectedSpan ?? fullTrace;
    const blob = new Blob([JSON.stringify(payload, null, 2)], {
      type: "application/json;charset=utf-8",
    });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = `trace-${(activeId || "detail").replace(/[^a-zA-Z0-9_-]/g, "_")}.json`;
    link.click();
    URL.revokeObjectURL(url);
  };

  return (
    <Drawer
      open={open}
      onOpenChange={onOpenChange}
      className="max-w-5xl"
      bodyClassName="min-h-0 flex-1 overflow-hidden p-0"
      closeLabel={t.traceDrawerClose}
      title={t.traceDrawerTitle}
      description={traceIdLabel ? `ID: ${traceIdLabel}` : undefined}
    >
      <div className="flex h-full min-h-0 flex-col md:flex-row">
        {/* Left Span Tree Pane (LangSmith / Sentry split-pane pattern) */}
        <aside className="flex max-h-[38vh] shrink-0 flex-col border-b border-[var(--ve-border-default)] bg-[var(--ve-bg-subtle)] md:max-h-none md:w-80 md:border-r md:border-b-0 lg:w-96">
          <div className="flex shrink-0 items-center justify-between gap-2 border-b border-[var(--ve-border-subtle)] px-3 py-2.5">
            <div className="flex items-center gap-2">
              <span className="text-xs font-semibold text-[var(--ve-text-primary)]">
                {t.traceDrawerSpansHeading}
              </span>
              <SemanticBadge tone="neutral" variant="outline">
                <span className="tabular-nums">
                  {totalSpans} {t.traceDrawerSpanCountSuffix}
                </span>
              </SemanticBadge>
            </div>
            {onRefreshTrace && canRefresh && (
              <Button
                size="sm"
                variant="ghost"
                className="h-7 px-2 text-xs"
                disabled={isRefreshing}
                onClick={onRefreshTrace}
              >
                <UiIcon
                  icon={RefreshCw}
                  size="xs"
                  className={isRefreshing ? "animate-spin" : undefined}
                />
                {t.traceDrawerRefetch}
              </Button>
            )}
          </div>

          {totalSpans >= 4 && (
            <div className="shrink-0 border-b border-[var(--ve-border-subtle)] px-2.5 py-2">
              <div className="relative">
                <UiIcon
                  icon={Search}
                  size="xs"
                  className="pointer-events-none absolute top-1/2 left-2.5 -translate-y-1/2 text-[var(--ve-text-muted)]"
                />
                <Input
                  value={spanFilter}
                  onChange={(e) => setSpanFilter(e.target.value)}
                  placeholder={t.traceDrawerFilterPlaceholder}
                  aria-label={t.traceDrawerFilterPlaceholder}
                  className="h-8 pl-7 text-xs"
                />
              </div>
            </div>
          )}

          <div className="min-h-0 flex-1 space-y-1 overflow-y-auto p-2">
            <button
              type="button"
              onClick={() => setSelectedId("__root__")}
              className={`flex w-full cursor-pointer items-center justify-between gap-2 rounded-md px-2.5 py-2 text-left text-xs transition-colors ${
                selectedId === "__root__"
                  ? "bg-[var(--ve-bg-muted)] font-semibold text-[var(--ve-text-primary)]"
                  : "text-[var(--ve-text-secondary)] hover:bg-[var(--ve-bg-elevated)]"
              }`}
            >
              <span className="flex min-w-0 items-center gap-1.5">
                <span
                  className={`h-2 w-2 shrink-0 rounded-full ${
                    statusTone === "fail"
                      ? "bg-[var(--ve-verdict-fail-dot)]"
                      : statusTone === "pass"
                        ? "bg-[var(--ve-verdict-pass-dot)]"
                        : "bg-[var(--ve-text-muted)]"
                  }`}
                  aria-hidden="true"
                />
                <span className="truncate">
                  {String(fullTrace.name ?? t.traceDrawerRootName)}
                </span>
              </span>
              <span className="shrink-0 font-mono text-[11px] tabular-nums text-[var(--ve-text-muted)]">
                {formatLatencyMs(rootLatencyMs)}
              </span>
            </button>

            {filteredSpans.length > 0 ? (
              <div className="space-y-0.5 pt-0.5">
                {filteredSpans.map((sp) => (
                  <TraceSpanTreeItem
                    key={sp.id}
                    span={sp}
                    depth={0}
                    selectedId={selectedId}
                    collapsedIds={collapsedIds}
                    totalLatencyMs={rootLatencyMs}
                    expandLabel={t.traceDrawerExpand}
                    collapseLabel={t.traceDrawerCollapse}
                    onSelect={setSelectedId}
                    onToggleCollapse={(id) =>
                      setCollapsedIds((prev) => ({ ...prev, [id]: !prev[id] }))
                    }
                  />
                ))}
              </div>
            ) : totalSpans > 0 ? (
              <div className="px-2.5 py-4 text-xs text-[var(--ve-text-muted)]">
                {t.traceDrawerNoMatchingSpans}
              </div>
            ) : (
              <div className="space-y-2.5 px-2.5 py-3 text-xs text-[var(--ve-text-muted)]">
                <p>{t.traceDrawerNoSpans}</p>
                {onRefreshTrace && canRefresh && (
                  <Button
                    size="sm"
                    variant="secondary"
                    disabled={isRefreshing}
                    onClick={onRefreshTrace}
                  >
                    <UiIcon
                      icon={RefreshCw}
                      size="xs"
                      className={isRefreshing ? "animate-spin" : undefined}
                    />
                    {t.traceDrawerRefetchFull}
                  </Button>
                )}
              </div>
            )}
          </div>
        </aside>

        {/* Right Detail Pane (independently scrollable, Stripe Workbench / LangSmith pattern) */}
        <section className="flex min-h-0 flex-1 flex-col bg-[var(--ve-bg-canvas)]">
          <div className="flex shrink-0 flex-wrap items-center justify-between gap-2 border-b border-[var(--ve-border-default)] px-5 py-3">
            <div className="flex min-w-0 items-center gap-2">
              <h3 className="truncate text-sm font-semibold text-[var(--ve-text-primary)]">
                {activeTitle}
              </h3>
              <SemanticBadge tone={statusTone} variant="soft">
                {statusLabel}
              </SemanticBadge>
            </div>
            <div className="flex flex-wrap items-center gap-1.5">
              {activeId && (
                <Button
                  size="sm"
                  variant="ghost"
                  className="h-7 px-2 text-xs"
                  onClick={() => {
                    void navigator.clipboard?.writeText(activeId);
                    setIdCopied(true);
                    window.setTimeout(() => setIdCopied(false), 1500);
                  }}
                >
                  <UiIcon icon={idCopied ? Check : Copy} size="xs" />
                  {idCopied ? t.traceDrawerCopied : t.traceDrawerCopyId}
                </Button>
              )}
              <Button
                size="sm"
                variant="ghost"
                className="h-7 px-2 text-xs"
                onClick={handleDownloadJson}
              >
                <UiIcon icon={Download} size="xs" />
                {t.traceDrawerDownloadJson}
              </Button>
              <div className="ml-1 flex items-center gap-1 rounded-lg border border-[var(--ve-border-default)] bg-[var(--ve-bg-subtle)] p-0.5">
                <Button
                  size="sm"
                  variant={viewTab === "io" ? "primary" : "ghost"}
                  className="h-7 px-2.5 text-xs"
                  onClick={() => setViewTab("io")}
                >
                  {t.traceDrawerTabIo}
                </Button>
                <Button
                  size="sm"
                  variant={viewTab === "raw" ? "primary" : "ghost"}
                  className="h-7 px-2.5 text-xs"
                  onClick={() => setViewTab("raw")}
                >
                  {t.traceDrawerTabRaw}
                </Button>
              </div>
            </div>
          </div>

          <div className="min-h-0 flex-1 space-y-4 overflow-y-auto p-5">
            {refreshError && <ErrorBanner message={refreshError} />}

            {Boolean(activeError) && (
              <div className="flex items-start gap-2 rounded-lg border border-[var(--ve-danger-border)] bg-[var(--ve-danger-bg)] p-3 text-xs text-[var(--ve-danger-text)]">
                <UiIcon icon={AlertTriangle} size="sm" className="mt-0.5" />
                <div className="min-w-0 flex-1 space-y-0.5">
                  <div className="font-semibold">{t.traceDrawerErrorHeading}</div>
                  <div className="break-words font-mono text-[11px]">
                    {typeof activeError === "string"
                      ? activeError
                      : JSON.stringify(activeError, null, 2)}
                  </div>
                </div>
              </div>
            )}

            {/* Key-value metadata summary bar */}
            <div className="flex flex-wrap gap-x-6 gap-y-2 rounded-lg border border-[var(--ve-border-default)] bg-[var(--ve-bg-subtle)] px-4 py-2.5">
              <div>
                <div className="text-[11px] text-[var(--ve-text-muted)]">
                  {t.traceDrawerLatency}
                </div>
                <div className="font-mono text-xs font-semibold tabular-nums text-[var(--ve-text-primary)]">
                  {formatLatencyMs(activeLatency)}
                </div>
              </div>
              {selectedSpan?.type && (
                <div>
                  <div className="text-[11px] text-[var(--ve-text-muted)]">
                    {t.traceDrawerSpanType}
                  </div>
                  <div className="font-mono text-xs font-medium text-[var(--ve-text-primary)]">
                    {selectedSpan.type}
                  </div>
                </div>
              )}
              {activeModel && (
                <div>
                  <div className="text-[11px] text-[var(--ve-text-muted)]">
                    {t.traceDrawerModel}
                  </div>
                  <div className="font-mono text-xs font-medium text-[var(--ve-text-primary)]">
                    {activeModel}
                  </div>
                </div>
              )}
              {activeTokens && (
                <div>
                  <div className="text-[11px] text-[var(--ve-text-muted)]">
                    {t.traceDrawerTokens}
                  </div>
                  <div className="font-mono text-xs font-medium tabular-nums text-[var(--ve-text-primary)]">
                    {activeTokens}
                  </div>
                </div>
              )}
              {!selectedSpan && toolsCalled.length > 0 && (
                <div className="min-w-0">
                  <div className="text-[11px] text-[var(--ve-text-muted)]">
                    {t.traceDrawerToolsCalled}
                  </div>
                  <div className="truncate font-mono text-xs font-medium text-[var(--ve-text-primary)]">
                    {toolsCalled.join(", ")}
                  </div>
                </div>
              )}
            </div>

            {viewTab === "io" ? (
              <div className="space-y-4">
                <TraceJsonBlock
                  title={t.traceDrawerInput}
                  data={activeInput}
                  emptyLabel={t.traceDrawerNoInput}
                  copyLabel={t.traceDrawerCopy}
                  copiedLabel={t.traceDrawerCopied}
                  expandLabel={t.traceDrawerExpand}
                  collapseLabel={t.traceDrawerCollapse}
                />
                <TraceJsonBlock
                  title={t.traceDrawerOutput}
                  data={activeOutput}
                  emptyLabel={t.traceDrawerNoOutput}
                  copyLabel={t.traceDrawerCopy}
                  copiedLabel={t.traceDrawerCopied}
                  expandLabel={t.traceDrawerExpand}
                  collapseLabel={t.traceDrawerCollapse}
                />
              </div>
            ) : (
              <TraceJsonBlock
                title={selectedSpan ? t.traceDrawerSpanJsonTitle : t.traceDrawerFullJsonTitle}
                data={selectedSpan?.raw ?? selectedSpan ?? fullTrace}
                emptyLabel={t.traceDrawerNoOutput}
                copyLabel={t.traceDrawerCopy}
                copiedLabel={t.traceDrawerCopied}
                expandLabel={t.traceDrawerExpand}
                collapseLabel={t.traceDrawerCollapse}
                alwaysExpanded
              />
            )}
          </div>
        </section>
      </div>
    </Drawer>
  );
}

export function TurnTraceEvidenceSection({
  runId,
  turnExecutionId,
  turnIndex,
  traceStatus,
  locale,
  fallbackConnectorId,
  onRefetched,
}: {
  runId: string;
  turnExecutionId: string;
  turnIndex: number;
  traceStatus: string;
  locale: string;
  fallbackConnectorId?: string | null;
  onRefetched?: () => void;
}) {
  const isVi = locale === "vi";
  const qc = messages[locale === "vi" ? "vi" : "en"];
  const queryClient = useQueryClient();
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [detailsOpen, setDetailsOpen] = useState(false);

  const traceQuery = useQuery<TurnTraceResponse>({
    queryKey: ["turn-trace", runId, turnExecutionId, traceStatus],
    queryFn: () =>
      apiFetch<TurnTraceResponse>(`/api/v1/runs/${runId}/turns/${turnExecutionId}/trace`),
    enabled: Boolean(runId && turnExecutionId),
  });

  const refetchMutation = useMutation({
    mutationFn: () => {
      const st = traceQuery.data?.trace_status ?? traceStatus;
      const overrideId =
        st === "not_configured" && fallbackConnectorId ? fallbackConnectorId : undefined;
      return apiFetch<Record<string, unknown>>(
        `/api/v1/runs/${runId}/turns/${turnExecutionId}/trace/refetch`,
        {
          method: "POST",
          body: JSON.stringify({
            execute_sync: true,
            ...(overrideId ? { connector_override_id: overrideId } : {}),
          }),
        },
      );
    },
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
            {qc.qcTraceTitle}
          </span>
          <SemanticBadge
            tone={traceStatusTone(effectiveStatus)}
            variant="soft"
            data-testid={`turn-${turnIndex}-trace-status`}
          >
            {formatTraceStatusLabel(effectiveStatus, isVi)}
          </SemanticBadge>
        </div>
        <div className="flex flex-wrap items-center gap-1.5">
          {current && (
            <Button
              variant="secondary"
              size="sm"
              data-testid={`turn-${turnIndex}-open-trace-details-btn`}
              onClick={() => setDetailsOpen(true)}
            >
              <UiIcon icon={FileJson} size="xs" />
              {qc.traceViewFullBtn}
            </Button>
          )}
          <Button
            variant="ghost"
            size="sm"
            data-testid={`turn-${turnIndex}-refetch-trace-btn`}
            disabled={
              refetchMutation.isPending ||
              (effectiveStatus === "not_configured" && !fallbackConnectorId)
            }
            onClick={() => refetchMutation.mutate()}
          >
            <UiIcon
              icon={RefreshCw}
              size="xs"
              className={refetchMutation.isPending ? "animate-spin" : undefined}
            />
            {qc.traceRefetchBtn}
          </Button>
        </div>
      </div>

      {errorMsg && <ErrorBanner message={errorMsg} />}

      {(effectiveStatus === "not_configured" || effectiveStatus === "missing") && !current && (
        <div className="text-[11px] text-[var(--ve-text-muted)]">
          {qc.qcTraceMissingDetail}
        </div>
      )}

      {current && (current.error_code || current.error_message) && (
        <div className="flex items-start gap-1.5 rounded border border-[var(--ve-border-default)] bg-[var(--ve-bg-subtle)] p-2 text-[11px] text-[var(--ve-text-secondary)]">
          <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-[var(--ve-text-muted)]" />
          <div>
            <span className="font-mono font-semibold">{current.error_code ?? "TRACE_ISSUE"}</span>
            {current.error_code === "LIVE_TRACE_SOURCE_REQUIRED" && isVi
              ? ": Lần chạy thật cần nguồn Trace từ hệ thống thật (ví dụ Langfuse hoặc API Trace có correlation theo phiên). Connector mock không được dùng làm bằng chứng cho lượt chạy thật."
              : current.error_message
                ? `: ${current.error_message}`
                : ""}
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
      <TraceDetailsDrawer
        open={detailsOpen}
        onOpenChange={setDetailsOpen}
        evidence={current}
        matchedTraceId={traceQuery.data?.trace_ref_id ?? current?.matched_trace_id ?? null}
        locale={locale}
        onRefreshTrace={() => refetchMutation.mutate()}
        isRefreshing={refetchMutation.isPending}
        canRefresh={!(effectiveStatus === "not_configured" && !fallbackConnectorId)}
        refreshError={errorMsg}
      />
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
  const t = messages[locale === "vi" ? "vi" : "en"];
  const queryClient = useQueryClient();
  const [section, setSection] = useState<"connector" | "profile">("connector");
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);

  // Connector form
  const [connName, setConnName] = useState("");
  const [connType, setConnType] = useState<
    | "langflow_monitor"
    | "langfuse_live"
    | "generic_json_http"
    | "langfuse_mock"
    | "generic_json_mock"
    | "none"
  >("langfuse_live");
  const [baseUrl, setBaseUrl] = useState("");
  const [projectKey, setProjectKey] = useState("");
  const [corrStrategy, setCorrStrategy] = useState("trace_id_then_session_turn");
  const [maxPolls, setMaxPolls] = useState("3");
  const [healthResult, setHealthResult] = useState<string | null>(null);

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

  const isLiveConnector =
    connType === "langflow_monitor" ||
    connType === "langfuse_live" ||
    connType === "generic_json_http";

  const createConnectorMutation = useMutation({
    mutationFn: () =>
      apiFetch<TraceConnectorItem>(`/api/v1/projects/${projectId}/trace-connectors`, {
        method: "POST",
        body: JSON.stringify({
          name: connName.trim() || "Trace Connector",
          connector_type: connType,
          config: {
            ...(isLiveConnector && baseUrl.trim() ? { base_url: baseUrl.trim() } : {}),
            ...(isLiveConnector && projectKey.trim() ? { project_key: projectKey.trim() } : {}),
            correlation_strategy: corrStrategy,
            max_poll_attempts: Math.max(1, Math.min(10, Number(maxPolls) || 3)),
            allow_live_calls: isLiveConnector,
          },
        }),
      }),
    onSuccess: (created) => {
      setErrorMsg(null);
      setSuccessMsg(
        isVi
          ? `Đã tạo Trace Connector "${created.name}" (${isLiveConnector ? "Live" : "Mock $0"}).`
          : `Created Trace Connector "${created.name}" (${isLiveConnector ? "Live" : "Mock $0"}).`,
      );
      void queryClient.invalidateQueries({ queryKey: ["trace-connectors", projectId] });
      onSaved?.(created.id, undefined);
    },
    onError: (err) => setErrorMsg(normalizeApiError(err).message),
  });

  const testHealthMutation = useMutation({
    mutationFn: (connectorId: string) =>
      apiFetch<{ ok: boolean; mode?: string; http_status?: number; error_message?: string }>(
        `/api/v1/projects/${projectId}/trace-connectors/${connectorId}/health`,
        { method: "POST" },
      ),
    onSuccess: (res) => {
      setErrorMsg(null);
      setHealthResult(
        res.ok
          ? isVi
            ? `Kết nối Trace thành công (${res.mode ?? "live"}${res.http_status ? ` · HTTP ${res.http_status}` : ""}).`
            : `Trace connector healthy (${res.mode ?? "live"}).`
          : res.error_message || (isVi ? "Kết nối Trace thất bại." : "Trace health check failed."),
      );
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
      title={t.traceConfigTitle}
      description={t.traceConfigDesc}
    >
      <div className="space-y-4">
        <div className="rounded-lg border border-[var(--ve-border-default)] bg-[var(--ve-bg-subtle)] px-3 py-2 text-xs text-[var(--ve-text-secondary)]">
          {t.traceConfigLangflowAutoNote}
        </div>

        <div className="flex items-center gap-2 border-b border-[var(--ve-border-default)] pb-2">
          <Button
            variant={section === "connector" ? "primary" : "ghost"}
            size="sm"
            onClick={() => setSection("connector")}
          >
            <UiIcon icon={Settings2} size="sm" />
            {t.traceConfigTabConnector}
          </Button>
          <Button
            variant={section === "profile" ? "primary" : "ghost"}
            size="sm"
            data-testid="trace-config-profile-tab"
            onClick={() => setSection("profile")}
          >
            <UiIcon icon={SlidersHorizontal} size="sm" />
            {t.traceConfigTabProfile}
          </Button>
        </div>

        {errorMsg && <ErrorBanner message={errorMsg} />}
        {successMsg && (
          <div className="flex items-center gap-2 rounded-md border border-[var(--ve-border-default)] bg-[var(--ve-bg-subtle)] px-3 py-2 text-xs text-[var(--ve-text-primary)]">
            <UiIcon icon={CheckCircle2} size="md" className="text-[var(--ve-brand-primary)]" />
            <span>{successMsg}</span>
          </div>
        )}

        {section === "connector" ? (
          <div className="space-y-3">
            <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
              <FormField label={isVi ? "Tên nguồn Trace" : "Trace source name"} required>
                <Input
                  value={connName}
                  onChange={(e) => setConnName(e.target.value)}
                  placeholder={t.traceConfigNamePlaceholder}
                  data-testid="trace-connector-name-input"
                />
              </FormField>
              <FormField label={isVi ? "Loại Connector" : "Connector Type"}>
                <SelectMenu
                  ariaLabel="Trace connector type"
                  value={connType}
                  onChange={(v) =>
                    setConnType(
                      v as
                        | "langflow_monitor"
                        | "langfuse_live"
                        | "generic_json_http"
                        | "langfuse_mock"
                        | "generic_json_mock"
                        | "none",
                    )
                  }
                  options={[
                    {
                      value: "langflow_monitor",
                      label: isVi
                        ? "Langflow Monitor (Live — lấy tool calls trực tiếp)"
                        : "Langflow Monitor (Live — direct tool calls)",
                    },
                    {
                      value: "langfuse_live",
                      label: isVi ? "Langfuse Live (REST API)" : "Langfuse Live (REST API)",
                    },
                    {
                      value: "generic_json_http",
                      label: isVi
                        ? "Generic HTTP JSON (Live Endpoint)"
                        : "Generic HTTP JSON (Live Endpoint)",
                    },
                    { value: "langfuse_mock", label: "Langfuse Mock Connector ($0)" },
                    {
                      value: "generic_json_mock",
                      label: "Generic JSON Mock (IT Helpdesk)",
                    },
                    { value: "none", label: isVi ? "Tắt Trace (None)" : "Disabled (None)" },
                  ]}
                />
              </FormField>
              {isLiveConnector && (
                <>
                  <FormField label={isVi ? "Base URL nguồn Trace" : "Trace Base URL"} required>
                    <Input
                      value={baseUrl}
                      onChange={(e) => setBaseUrl(e.target.value)}
                      placeholder={
                        connType === "langflow_monitor"
                          ? "http://host.docker.internal:7860"
                          : "https://cloud.langfuse.com"
                      }
                      data-testid="trace-connector-base-url"
                    />
                  </FormField>
                  <FormField
                    label={
                      connType === "langflow_monitor"
                        ? isVi
                          ? "Langflow Flow ID"
                          : "Langflow Flow ID"
                        : isVi
                          ? "Project Key (tùy chọn)"
                          : "Project Key (optional)"
                    }
                  >
                    <Input
                      value={projectKey}
                      onChange={(e) => setProjectKey(e.target.value)}
                      placeholder={
                        connType === "langflow_monitor"
                          ? t.traceConfigFlowIdPlaceholder
                          : t.traceConfigProjectKeyPlaceholder
                      }
                      data-testid="trace-connector-project-key"
                    />
                  </FormField>
                </>
              )}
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

            {healthResult && (
              <div className="rounded border border-[var(--ve-border-default)] bg-[var(--ve-bg-subtle)] px-2.5 py-1.5 text-xs text-[var(--ve-text-primary)]">
                {healthResult}
              </div>
            )}

            {(connectorsQuery.data?.length ?? 0) > 0 && (
              <div className="space-y-1.5 border-t border-[var(--ve-border-subtle)] pt-3">
                <div className="text-xs font-medium text-[var(--ve-text-secondary)]">
                  {isVi ? "Connectors hiện có trong dự án" : "Existing Project Connectors"}
                </div>
                {connectorsQuery.data?.map((c) => (
                  <div
                    key={c.id}
                    className="flex items-center justify-between gap-2 rounded border border-[var(--ve-border-subtle)] bg-[var(--ve-bg-subtle)] px-2.5 py-1.5 text-xs"
                  >
                    <div>
                      <span className="font-medium text-[var(--ve-text-primary)]">{c.name}</span>{" "}
                      <span className="font-mono text-[11px] text-[var(--ve-text-muted)]">
                        ({c.connector_type})
                      </span>
                    </div>
                    <div className="flex items-center gap-2">
                      <Button
                        size="sm"
                        variant="ghost"
                        disabled={testHealthMutation.isPending}
                        onClick={() => testHealthMutation.mutate(c.id)}
                      >
                        {isVi ? "Thử kết nối" : "Test"}
                      </Button>
                      <SemanticBadge tone={c.is_active ? "pass" : "neutral"} variant="dot">
                        {c.is_active ? (isVi ? "Hoạt động" : "Active") : "Inactive"}
                      </SemanticBadge>
                    </div>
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
