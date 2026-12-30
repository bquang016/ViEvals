import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  ArrowDown,
  ArrowUp,
  ChevronDown,
  Copy,
  Download,
  FileSpreadsheet,
  History,
  Plus,
  RefreshCw,
  RotateCcw,
  Save,
  Search,
  Table2,
  Trash2,
} from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { apiFetch, normalizeApiError } from "../api/client";
import { messages } from "../i18n/messages";
import { useAppStore } from "../store/useAppStore";
import { ErrorBanner } from "./shared";
import {
  Button,
  Checkbox,
  FormField,
  Input,
  ModalDialog,
  SelectMenu,
  SemanticBadge,
  UiIcon,
  useToast,
} from "./ui";

export type BuilderMode = "default_13" | "expanded_13_plus" | "custom";
export type RowGranularity = "turn" | "case";
export type VerdictSource =
  | "qc_override_or_ai"
  | "hybrid_ai"
  | "rule_only"
  | "llm_judge"
  | "qc_final_strict";

export interface ReportColumnSpec {
  key: string;
  header: string;
  field_path: string;
  enabled: boolean;
  formatter: "auto" | "text" | "json" | "number" | "status" | "datetime";
  fallback: string;
  width_hint?: number | null;
}

export interface ReportTemplateConfig {
  schema_version: string;
  name: string;
  description: string;
  builder_mode: BuilderMode;
  row_granularity: RowGranularity;
  verdict_source: VerdictSource;
  columns: ReportColumnSpec[];
  filters: {
    statuses: string[];
    categories: string[];
    search: string;
    has_trace: boolean | null;
  };
  freeze_header: boolean;
  auto_filter: boolean;
  wrap_text: boolean;
}

interface ReportTemplateItem {
  id: string;
  project_id: string;
  name: string;
  description: string;
  is_builtin: boolean;
  is_default: boolean;
  template_version: number;
  config: ReportTemplateConfig;
  config_hash: string;
}

interface DiscoveredField {
  path: string;
  label: string;
  source_group: string;
  data_type: string;
  non_empty_count: number;
  total_scanned: number;
  coverage_ratio: number;
  sample_value: string | null;
  is_sparse: boolean;
  is_configured_missing: boolean;
}

interface DiscoveryResponse {
  run_id: string;
  row_granularity: RowGranularity;
  is_blind_active: boolean;
  total_rows: number;
  scanned_rows: number;
  is_exact: boolean;
  field_count: number;
  fields: DiscoveredField[];
}

interface PreviewResponse {
  run_id: string;
  template_name: string;
  template_hash: string;
  total_matching_rows: number;
  preview_row_count: number;
  is_blind_active: boolean;
  blind_export_blocked: boolean;
  headers: string[];
  column_keys: string[];
  rows: string[][];
  diagnostics: {
    missing_fields: Array<{ key: string; header: string; field_path: string; missing_count: number }>;
    truncated_cells: number;
    invalid_paths: string[];
  };
}

interface ReportExportItem {
  id: string;
  template_name: string;
  template_hash: string;
  source_manifest_hash: string;
  row_count: number;
  column_count: number;
  file_name: string;
  file_sha256: string;
  file_bytes: number;
  blind_mode_applied: boolean;
  download_blocked_by_blind?: boolean;
  created_at: string;
}

const MENTOR_13_KEYS = new Set([
  "user_id",
  "section_name",
  "custom_precond",
  "custom_nlp_sample",
  "custom_nlp_expected_dialog",
  "sheet_name",
  "actual_chatbot_response",
  "card_render_object",
  "custom_actual_chatbot_suggestion",
  "trace_id",
  "eval_final_status",
  "eval_pic",
  "eval_final_reason",
]);

function slugKey(path: string): string {
  return path.replace(/[^A-Za-z0-9_]+/g, "_").replace(/^_+|_+$/g, "").slice(0, 60) || "field";
}

export function ReportTemplateModal({
  open,
  onClose,
  projectId,
  runId,
  runName,
  reportContext = "ordinary",
  reviewQueueId,
  reviewQueueName,
}: {
  open: boolean;
  onClose: () => void;
  projectId: string;
  runId: string;
  runName: string;
  reportContext?: "ordinary" | "independent";
  reviewQueueId?: string;
  reviewQueueName?: string;
}) {
  const queryClient = useQueryClient();
  const { locale } = useAppStore();
  const t = messages[locale];
  const isVi = locale === "vi";
  const { pushToast } = useToast();
  const isIndependent = reportContext === "independent" && Boolean(reviewQueueId);
  const apiBasePath = isIndependent
    ? `/api/v1/review-queues/${reviewQueueId}/report`
    : `/api/v1/runs/${runId}/report`;
  const scopeKey = isIndependent ? `queue:${reviewQueueId}` : `run:${runId}`;

  const [selectedTemplateId, setSelectedTemplateId] = useState<string>("builtin:mentor_13_columns");
  const [templateName, setTemplateName] = useState<string>("");
  const [setAsDefault, setSetAsDefault] = useState<boolean>(false);
  const [draftConfig, setDraftConfig] = useState<ReportTemplateConfig | null>(null);
  const [fieldSearch, setFieldSearch] = useState<string>("");
  const [customHeader, setCustomHeader] = useState<string>("");
  const [customPath, setCustomPath] = useState<string>("");
  const [actionError, setActionError] = useState<string | null>(null);
  const [leftSubTab, setLeftSubTab] = useState<"discover" | "columns">("discover");
  const [rightTab, setRightTab] = useState<"preview" | "history">("preview");
  const [savePanelOpen, setSavePanelOpen] = useState<boolean>(false);

  const templatesQuery = useQuery({
    queryKey: ["report-templates", projectId],
    enabled: open && Boolean(projectId),
    queryFn: () =>
      apiFetch<{ project_id: string; items: ReportTemplateItem[] }>(
        `/api/v1/projects/${projectId}/report-templates`,
      ),
  });

  const exportsQuery = useQuery({
    queryKey: ["report-exports", scopeKey],
    enabled: open && Boolean(isIndependent ? reviewQueueId : runId),
    queryFn: () =>
      apiFetch<{ run_id: string; items: ReportExportItem[] }>(`${apiBasePath}/exports`),
  });

  const activeGranularity: RowGranularity = draftConfig?.row_granularity ?? "turn";

  const discoveryQuery = useQuery({
    queryKey: ["report-discover-fields", scopeKey, activeGranularity],
    enabled: open && Boolean(isIndependent ? reviewQueueId : runId),
    queryFn: () =>
      apiFetch<DiscoveryResponse>(
        `${apiBasePath}/discover-fields?row_granularity=${activeGranularity}`,
      ),
  });

  const builtinMentorConfig = useMemo(() => {
    const found = templatesQuery.data?.items.find((i) => i.id === "builtin:mentor_13_columns");
    return found?.config ?? null;
  }, [templatesQuery.data]);

  useEffect(() => {
    if (!open || !templatesQuery.data?.items.length) return;
    if (draftConfig !== null) return;
    const defItem =
      templatesQuery.data.items.find((i) => i.is_default) ?? templatesQuery.data.items[0];
    setSelectedTemplateId(defItem.id);
    setTemplateName(defItem.is_builtin ? "" : defItem.name);
    setSetAsDefault(defItem.is_default && !defItem.is_builtin);
    setDraftConfig(structuredClone(defItem.config));
  }, [open, templatesQuery.data, draftConfig]);

  useEffect(() => {
    if (!open) {
      setDraftConfig(null);
      setActionError(null);
      setFieldSearch("");
      setRightTab("preview");
      setSavePanelOpen(false);
    }
  }, [open]);

  const previewMutation = useMutation({
    mutationFn: (cfg: ReportTemplateConfig) =>
      apiFetch<PreviewResponse>(`${apiBasePath}/preview`, {
        method: "POST",
        body: JSON.stringify({
          template_id: selectedTemplateId,
          template_config: cfg,
          limit: 20,
        }),
      }),
    onError: (err) => setActionError(normalizeApiError(err).message),
  });

  useEffect(() => {
    if (!open || !draftConfig) return;
    const timer = window.setTimeout(() => {
      previewMutation.mutate(draftConfig);
    }, 180);
    return () => window.clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, draftConfig]);

  const saveTemplateMutation = useMutation({
    mutationFn: async () => {
      if (!draftConfig) throw new Error("No template config");
      const name = templateName.trim() || `${runName} Template`;
      const existing = templatesQuery.data?.items.find(
        (i) => i.id === selectedTemplateId && !i.is_builtin,
      );
      if (existing) {
        return apiFetch<ReportTemplateItem>(
          `/api/v1/projects/${projectId}/report-templates/${existing.id}`,
          {
            method: "PATCH",
            body: JSON.stringify({
              name,
              is_default: setAsDefault,
              config: draftConfig,
              expected_version: existing.template_version,
            }),
          },
        );
      }
      return apiFetch<ReportTemplateItem>(`/api/v1/projects/${projectId}/report-templates`, {
        method: "POST",
        body: JSON.stringify({
          name,
          description: draftConfig.description || "",
          is_default: setAsDefault,
          config: draftConfig,
        }),
      });
    },
    onSuccess: (saved) => {
      setActionError(null);
      setSelectedTemplateId(saved.id);
      setTemplateName(saved.name);
      void queryClient.invalidateQueries({ queryKey: ["report-templates", projectId] });
      pushToast({ tone: "success", title: t.reportTemplateSaved });
    },
    onError: (err) => setActionError(normalizeApiError(err).message),
  });

  const cloneTemplateMutation = useMutation({
    mutationFn: () =>
      apiFetch<ReportTemplateItem>(
        `/api/v1/projects/${projectId}/report-templates/${encodeURIComponent(selectedTemplateId)}/clone`,
        {
          method: "POST",
          body: JSON.stringify({
            name: templateName.trim() ? `${templateName.trim()} (Copy)` : undefined,
          }),
        },
      ),
    onSuccess: (cloned) => {
      setActionError(null);
      setSelectedTemplateId(cloned.id);
      setTemplateName(cloned.name);
      setDraftConfig(structuredClone(cloned.config));
      void queryClient.invalidateQueries({ queryKey: ["report-templates", projectId] });
      pushToast({ tone: "success", title: t.reportTemplateSaved });
    },
    onError: (err) => setActionError(normalizeApiError(err).message),
  });

  const exportMutation = useMutation({
    mutationFn: async () => {
      if (!draftConfig) throw new Error("No template config");
      return apiFetch<ReportExportItem>(`${apiBasePath}/export`, {
        method: "POST",
        body: JSON.stringify({
          template_id: selectedTemplateId,
          template_config: draftConfig,
        }),
      });
    },
    onSuccess: (created) => {
      setActionError(null);
      void queryClient.invalidateQueries({ queryKey: ["report-exports", scopeKey] });
      pushToast({ tone: "success", title: t.reportExportSuccess });
      if (typeof window !== "undefined") {
        const apiBase = import.meta.env.VITE_API_BASE_URL || "http://127.0.0.1:8100";
        window.open(`${apiBase}/api/v1/report-exports/${created.id}/download`, "_blank", "noopener");
      }
    },
    onError: (err) => setActionError(normalizeApiError(err).message),
  });

  const handleSelectTemplate = (id: string) => {
    const item = templatesQuery.data?.items.find((i) => i.id === id);
    if (!item) return;
    setSelectedTemplateId(item.id);
    setTemplateName(item.is_builtin ? "" : item.name);
    setSetAsDefault(item.is_default && !item.is_builtin);
    setDraftConfig(structuredClone(item.config));
    setActionError(null);
  };

  const handleSwitchMode = (mode: BuilderMode) => {
    if (!draftConfig) return;
    if (mode === "default_13" && builtinMentorConfig) {
      setDraftConfig({
        ...structuredClone(builtinMentorConfig),
        verdict_source: draftConfig.verdict_source,
        row_granularity: draftConfig.row_granularity,
        builder_mode: "default_13",
      });
      return;
    }
    if (mode === "expanded_13_plus" && builtinMentorConfig) {
      const existingExtra = draftConfig.columns.filter((c) => !MENTOR_13_KEYS.has(c.key));
      setDraftConfig({
        ...draftConfig,
        builder_mode: "expanded_13_plus",
        columns: [...structuredClone(builtinMentorConfig.columns), ...existingExtra],
      });
      setLeftSubTab("discover");
      return;
    }
    setDraftConfig({ ...draftConfig, builder_mode: mode });
  };

  const selectedPaths = useMemo(
    () => new Set((draftConfig?.columns ?? []).filter((c) => c.enabled).map((c) => c.field_path)),
    [draftConfig],
  );

  const toggleDiscoveredField = (field: DiscoveredField) => {
    if (!draftConfig) return;
    const existsIdx = draftConfig.columns.findIndex((c) => c.field_path === field.path);
    const nextCols = [...draftConfig.columns];
    if (existsIdx >= 0) {
      if (draftConfig.builder_mode === "expanded_13_plus" && MENTOR_13_KEYS.has(nextCols[existsIdx].key)) {
        return;
      }
      nextCols.splice(existsIdx, 1);
    } else {
      nextCols.push({
        key: slugKey(field.path),
        header: field.label,
        field_path: field.path,
        enabled: true,
        formatter: field.data_type === "object" || field.data_type === "array" ? "json" : "auto",
        fallback: "",
      });
    }
    const nextMode: BuilderMode =
      draftConfig.builder_mode === "default_13" ? "expanded_13_plus" : draftConfig.builder_mode;
    setDraftConfig({ ...draftConfig, builder_mode: nextMode, columns: nextCols });
  };

  const addCustomField = () => {
    if (!draftConfig || !customPath.trim()) return;
    const path = customPath.trim();
    const header = customHeader.trim() || path.split(".").pop() || path;
    setDraftConfig({
      ...draftConfig,
      builder_mode:
        draftConfig.builder_mode === "default_13" ? "expanded_13_plus" : draftConfig.builder_mode,
      columns: [
        ...draftConfig.columns,
        {
          key: slugKey(path),
          header,
          field_path: path,
          enabled: true,
          formatter: "auto",
          fallback: "",
        },
      ],
    });
    setCustomHeader("");
    setCustomPath("");
  };

  const moveColumn = (index: number, delta: -1 | 1) => {
    if (!draftConfig) return;
    const target = index + delta;
    if (target < 0 || target >= draftConfig.columns.length) return;
    const next = [...draftConfig.columns];
    const [moved] = next.splice(index, 1);
    next.splice(target, 0, moved);
    setDraftConfig({ ...draftConfig, columns: next });
  };

  const updateColumnHeader = (index: number, header: string) => {
    if (!draftConfig) return;
    const next = [...draftConfig.columns];
    next[index] = { ...next[index], header };
    setDraftConfig({ ...draftConfig, columns: next });
  };

  const toggleColumnEnabled = (index: number, enabled: boolean) => {
    if (!draftConfig) return;
    const next = [...draftConfig.columns];
    next[index] = { ...next[index], enabled };
    setDraftConfig({ ...draftConfig, columns: next });
  };

  const removeColumn = (index: number) => {
    if (!draftConfig) return;
    const next = [...draftConfig.columns];
    next.splice(index, 1);
    setDraftConfig({ ...draftConfig, columns: next });
  };

  const filteredDiscovered = useMemo(() => {
    const q = fieldSearch.trim().toLowerCase();
    const list = discoveryQuery.data?.fields ?? [];
    if (!q) return list;
    return list.filter(
      (f) =>
        f.path.toLowerCase().includes(q) ||
        f.label.toLowerCase().includes(q) ||
        f.source_group.toLowerCase().includes(q),
    );
  }, [discoveryQuery.data, fieldSearch]);

  const groupLabel = (group: string) => {
    switch (group) {
      case "core":
        return t.reportGroupCore;
      case "conversation":
        return t.reportGroupConversation;
      case "trace":
        return t.reportGroupTrace;
      case "evaluation":
        return t.reportGroupEvaluation;
      case "independent":
        return t.reportGroupIndependent;
      case "metadata":
        return t.reportGroupMetadata;
      case "response":
        return t.reportGroupResponse;
      default:
        return group;
    }
  };

  const preview = previewMutation.data;
  const isExportBlocked = Boolean(preview?.blind_export_blocked);
  const enabledColCount = (draftConfig?.columns ?? []).filter((c) => c.enabled).length;
  const exportCount = exportsQuery.data?.items.length ?? 0;

  return (
    <ModalDialog
      open={open}
      onOpenChange={(next) => {
        if (!next) onClose();
      }}
      title={t.reportBuilderTitle}
      description={t.reportBuilderSubtitle}
      className="h-[86vh] max-w-6xl overflow-hidden p-0 [&>div:first-child]:px-5 [&>div:first-child]:pt-4 [&>div:first-child]:pb-3"
      bodyClassName="mt-0 flex min-h-0 flex-1 flex-col overflow-hidden"
    >
      {/* Split-Pane Body: Left Config Rail (Jira/Remote pattern) + Right Full-Height Preview Canvas (Airtable/Zapier pattern) */}
      <div className="flex min-h-0 flex-1 flex-col lg:flex-row">
        {/* LEFT RAIL: Configuration, Mode Switcher, Field Discovery / Columns & Save Template */}
        <aside className="flex w-full shrink-0 flex-col border-b border-[var(--ve-border-default)] bg-[var(--ve-bg-subtle)]/55 lg:w-[356px] lg:border-r lg:border-b-0">
          <div className="flex-1 space-y-4 overflow-y-auto px-4 py-4">
            {actionError && <ErrorBanner message={actionError} />}

            {/* Report Context Indicator */}
            <div className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-[var(--ve-border-default)] bg-[var(--ve-bg-canvas)] px-2.5 py-1.5 text-xs">
              <SemanticBadge
                variant="outline"
                tone={isIndependent ? "pass" : "neutral"}
                data-testid="report-context-badge"
              >
                {isIndependent ? t.reportContextIndependent : t.reportContextOrdinary}
              </SemanticBadge>
              <span className="truncate font-medium text-[var(--ve-text-secondary)]">
                {isIndependent ? (reviewQueueName || runName) : runName}
              </span>
            </div>

            {/* Segmented Mode Control (Quiet Neutral Zinc) */}
            <div>
              <div className="mb-1.5 text-[11px] font-medium text-[var(--ve-text-muted)]">
                {isVi ? "Chế độ cột báo cáo" : "Column layout mode"}
              </div>
              <div
                className="grid grid-cols-3 gap-1 rounded-lg bg-[var(--ve-bg-muted)] p-1"
                role="group"
                aria-label="Builder mode"
              >
                {(
                  [
                    { id: "default_13", label: isVi ? "Mentor 13" : "Mentor 13" },
                    { id: "expanded_13_plus", label: isVi ? "Mở rộng" : "Expanded" },
                    { id: "custom", label: isVi ? "Tùy biến" : "Custom" },
                  ] as const
                ).map((m) => {
                  const active = draftConfig?.builder_mode === m.id;
                  return (
                    <button
                      key={m.id}
                      type="button"
                      data-testid={`report-mode-${m.id}`}
                      onClick={() => handleSwitchMode(m.id)}
                      className={`cursor-pointer rounded-md px-2 py-1.5 text-xs font-medium transition-all ${
                        active
                          ? "bg-[var(--ve-bg-elevated)] text-[var(--ve-text-primary)] shadow-[var(--ve-shadow-xs)]"
                          : "text-[var(--ve-text-secondary)] hover:text-[var(--ve-text-primary)]"
                      }`}
                    >
                      {m.label}
                    </button>
                  );
                })}
              </div>
            </div>

            {/* Template + Data Options stacked cleanly */}
            <div className="space-y-2.5">
              <FormField label={t.reportTemplateSelect}>
                <SelectMenu
                  ariaLabel={t.reportTemplateSelect}
                  value={selectedTemplateId}
                  onChange={handleSelectTemplate}
                  options={(templatesQuery.data?.items ?? []).map((item) => ({
                    value: item.id,
                    label: item.is_default ? `${item.name} ★` : item.name,
                  }))}
                />
              </FormField>

              <FormField label={t.reportVerdictSource}>
                <SelectMenu
                  ariaLabel={t.reportVerdictSource}
                  value={draftConfig?.verdict_source ?? "qc_override_or_ai"}
                  onChange={(v) =>
                    draftConfig &&
                    setDraftConfig({ ...draftConfig, verdict_source: v as VerdictSource })
                  }
                  options={[
                    { value: "qc_override_or_ai", label: t.reportVerdictQcOrAi },
                    { value: "hybrid_ai", label: t.reportVerdictHybridAi },
                    { value: "rule_only", label: t.reportVerdictRuleOnly },
                    { value: "llm_judge", label: t.reportVerdictLlmJudge },
                    { value: "qc_final_strict", label: t.reportVerdictQcOnly },
                  ]}
                />
              </FormField>

              <FormField label={t.reportGranularity}>
                <SelectMenu
                  ariaLabel={t.reportGranularity}
                  value={draftConfig?.row_granularity ?? "turn"}
                  onChange={(v) =>
                    draftConfig &&
                    setDraftConfig({ ...draftConfig, row_granularity: v as RowGranularity })
                  }
                  options={[
                    { value: "turn", label: t.reportGranularityTurn },
                    { value: "case", label: t.reportGranularityCase },
                  ]}
                />
              </FormField>
            </div>

            {/* Default 13 summary hint OR Interactive Field Discovery / Column Editor */}
            {draftConfig && draftConfig.builder_mode === "default_13" ? (
              <div className="rounded-lg border border-[var(--ve-border-default)] bg-[var(--ve-bg-canvas)] p-3 text-xs text-[var(--ve-text-secondary)]">
                <div className="font-medium text-[var(--ve-text-primary)]">
                  {t.reportModeDefault13}
                </div>
                <p className="mt-1 leading-relaxed text-[var(--ve-text-muted)]">
                  {isVi
                    ? "Giữ nguyên 13 cột chuẩn Mentor (user_id → eval_final_reason). Chuyển sang tab Mở rộng hoặc Tùy biến để thêm trường Trace / Metadata."
                    : "Keeps the exact 13 Mentor columns (user_id → eval_final_reason). Switch to Expanded or Custom to add Trace or Metadata fields."}
                </p>
              </div>
            ) : (
              draftConfig && (
                <div className="flex flex-col overflow-hidden rounded-lg border border-[var(--ve-border-default)] bg-[var(--ve-bg-canvas)]">
                  {/* Sub-tabs inside Left Rail: Discovered Fields vs Selected Columns */}
                  <div className="flex border-b border-[var(--ve-border-subtle)] bg-[var(--ve-bg-subtle)]/60">
                    <button
                      type="button"
                      onClick={() => setLeftSubTab("discover")}
                      className={`flex-1 cursor-pointer border-b-2 px-3 py-2 text-xs font-medium transition-colors ${
                        leftSubTab === "discover"
                          ? "border-[var(--ve-text-primary)] text-[var(--ve-text-primary)]"
                          : "border-transparent text-[var(--ve-text-muted)] hover:text-[var(--ve-text-primary)]"
                      }`}
                    >
                      {isVi ? "Trường phát hiện" : "Discovered"} (
                      {discoveryQuery.data?.field_count ?? 0})
                    </button>
                    <button
                      type="button"
                      onClick={() => setLeftSubTab("columns")}
                      className={`flex-1 cursor-pointer border-b-2 px-3 py-2 text-xs font-medium transition-colors ${
                        leftSubTab === "columns"
                          ? "border-[var(--ve-text-primary)] text-[var(--ve-text-primary)]"
                          : "border-transparent text-[var(--ve-text-muted)] hover:text-[var(--ve-text-primary)]"
                      }`}
                    >
                      {isVi ? "Cột đã chọn" : "Columns"} ({enabledColCount})
                    </button>
                  </div>

                  {leftSubTab === "discover" ? (
                    <div className="flex flex-col">
                      <div className="border-b border-[var(--ve-border-subtle)] p-2">
                        <div className="relative">
                          <UiIcon
                            icon={Search}
                            size="xs"
                            className="pointer-events-none absolute left-2.5 top-2.5 text-[var(--ve-text-muted)]"
                          />
                          <Input
                            value={fieldSearch}
                            onChange={(e) => setFieldSearch(e.target.value)}
                            placeholder={t.reportDiscoverySearch}
                            className="h-8 pl-7 text-xs"
                            data-testid="report-discovery-search"
                          />
                        </div>
                      </div>
                      <div className="max-h-60 divide-y divide-[var(--ve-border-subtle)] overflow-y-auto">
                        {filteredDiscovered.length === 0 ? (
                          <div className="p-4 text-center text-xs text-[var(--ve-text-muted)]">
                            {t.reportDiscoveryEmpty}
                          </div>
                        ) : (
                          filteredDiscovered.map((f) => {
                            const checked = selectedPaths.has(f.path);
                            const pct = Math.round(f.coverage_ratio * 100);
                            return (
                              <div
                                key={f.path}
                                className="flex items-start justify-between gap-2 px-2.5 py-2 text-xs hover:bg-[var(--ve-bg-subtle)]"
                              >
                                <div className="min-w-0 flex-1">
                                  <Checkbox
                                    label={
                                      <div className="min-w-0">
                                        <div className="flex flex-wrap items-center gap-1">
                                          <span className="font-medium text-[var(--ve-text-primary)]">
                                            {f.label}
                                          </span>
                                          <SemanticBadge variant="outline" tone="neutral">
                                            {groupLabel(f.source_group)}
                                          </SemanticBadge>
                                          {f.is_configured_missing && (
                                            <SemanticBadge variant="soft" tone="uncertain">
                                              {t.reportMissingHint}
                                            </SemanticBadge>
                                          )}
                                          {!f.is_configured_missing && f.is_sparse && (
                                            <SemanticBadge variant="soft" tone="uncertain">
                                              {t.reportSparseHint}
                                            </SemanticBadge>
                                          )}
                                        </div>
                                        <div className="truncate font-mono text-[10px] text-[var(--ve-text-muted)]">
                                          {f.path}
                                        </div>
                                      </div>
                                    }
                                    checked={checked}
                                    onChange={() => toggleDiscoveredField(f)}
                                  />
                                </div>
                                <span className="shrink-0 font-mono text-[10px] tabular-nums text-[var(--ve-text-muted)]">
                                  {f.non_empty_count}/{f.total_scanned} ({pct}%)
                                </span>
                              </div>
                            );
                          })
                        )}
                      </div>
                    </div>
                  ) : (
                    <div className="flex flex-col">
                      <div className="max-h-52 divide-y divide-[var(--ve-border-subtle)] overflow-y-auto">
                        {draftConfig.columns.map((col, idx) => {
                          const isLockedMentor =
                            draftConfig.builder_mode === "expanded_13_plus" &&
                            MENTOR_13_KEYS.has(col.key);
                          return (
                            <div
                              key={`${col.key}-${idx}`}
                              className="flex items-center gap-1 px-2 py-1.5 text-xs"
                            >
                              <Checkbox
                                label=""
                                aria-label={`Toggle ${col.header}`}
                                checked={col.enabled}
                                disabled={isLockedMentor}
                                onChange={(e) => toggleColumnEnabled(idx, e.target.checked)}
                              />
                              <Input
                                value={col.header}
                                onChange={(e) => updateColumnHeader(idx, e.target.value)}
                                className="h-7 flex-1 text-xs"
                                aria-label={`Header ${col.key}`}
                              />
                              <Button
                                size="sm"
                                variant="ghost"
                                aria-label={t.reportMoveUp}
                                disabled={idx === 0}
                                onClick={() => moveColumn(idx, -1)}
                              >
                                <UiIcon icon={ArrowUp} size="xs" />
                              </Button>
                              <Button
                                size="sm"
                                variant="ghost"
                                aria-label={t.reportMoveDown}
                                disabled={idx === draftConfig.columns.length - 1}
                                onClick={() => moveColumn(idx, 1)}
                              >
                                <UiIcon icon={ArrowDown} size="xs" />
                              </Button>
                              {!isLockedMentor && (
                                <Button
                                  size="sm"
                                  variant="ghost"
                                  aria-label={t.reportRemoveColumn}
                                  onClick={() => removeColumn(idx)}
                                >
                                  <UiIcon icon={Trash2} size="xs" />
                                </Button>
                              )}
                            </div>
                          );
                        })}
                      </div>
                      <div className="space-y-1.5 border-t border-[var(--ve-border-subtle)] bg-[var(--ve-bg-subtle)] p-2">
                        <div className="text-[11px] font-medium text-[var(--ve-text-muted)]">
                          {t.reportAddCustomField}
                        </div>
                        <Input
                          value={customHeader}
                          onChange={(e) => setCustomHeader(e.target.value)}
                          placeholder={t.reportCustomHeaderPlaceholder}
                          className="h-7 text-xs"
                        />
                        <div className="flex gap-1.5">
                          <Input
                            value={customPath}
                            onChange={(e) => setCustomPath(e.target.value)}
                            placeholder={t.reportCustomPathPlaceholder}
                            className="h-7 flex-1 font-mono text-xs"
                          />
                          <Button size="sm" variant="secondary" onClick={addCustomField}>
                            <UiIcon icon={Plus} size="xs" />
                            {isVi ? "Thêm" : "Add"}
                          </Button>
                        </div>
                      </div>
                    </div>
                  )}
                </div>
              )
            )}

            {/* Collapsible Template Persistence Section (Progressive Disclosure) */}
            <div className="border-t border-[var(--ve-border-subtle)] pt-3">
              <button
                type="button"
                onClick={() => setSavePanelOpen((v) => !v)}
                className="flex w-full cursor-pointer items-center justify-between text-xs font-medium text-[var(--ve-text-secondary)] hover:text-[var(--ve-text-primary)]"
              >
                <span>{isVi ? "Lưu & quản lý mẫu dự án" : "Save & manage template"}</span>
                <UiIcon
                  icon={ChevronDown}
                  size="xs"
                  className={`transition-transform ${savePanelOpen ? "rotate-180" : ""}`}
                />
              </button>

              {savePanelOpen && (
                <div className="mt-2.5 space-y-2.5">
                  <FormField label={t.reportTemplateName}>
                    <Input
                      value={templateName}
                      onChange={(e) => setTemplateName(e.target.value)}
                      placeholder={t.reportTemplateNamePlaceholder}
                      data-testid="report-template-name-input"
                    />
                  </FormField>
                  <Checkbox
                    label={t.reportSaveDefault}
                    checked={setAsDefault}
                    onChange={(e) => setSetAsDefault(e.target.checked)}
                  />
                  <div className="flex flex-wrap gap-1.5">
                    <Button
                      size="sm"
                      variant="secondary"
                      disabled={saveTemplateMutation.isPending || !draftConfig}
                      onClick={() => saveTemplateMutation.mutate()}
                      data-testid="report-save-template-btn"
                    >
                      <UiIcon icon={Save} size="xs" />
                      {t.reportSaveTemplate}
                    </Button>
                    <Button
                      size="sm"
                      variant="ghost"
                      disabled={cloneTemplateMutation.isPending}
                      onClick={() => cloneTemplateMutation.mutate()}
                    >
                      <UiIcon icon={Copy} size="xs" />
                      {t.reportCloneTemplate}
                    </Button>
                    <Button
                      size="sm"
                      variant="ghost"
                      onClick={() => handleSwitchMode("default_13")}
                    >
                      <UiIcon icon={RotateCcw} size="xs" />
                      {isVi ? "Đặt lại 13 cột" : "Reset 13-col"}
                    </Button>
                  </div>
                </div>
              )}
            </div>
          </div>
        </aside>

        {/* RIGHT CANVAS: Edge-to-Edge Live Preview Table & Export History Tabs */}
        <section className="flex min-h-0 min-w-0 flex-1 flex-col bg-[var(--ve-bg-canvas)]">
          {/* Underline Tab Bar */}
          <div className="flex shrink-0 items-center justify-between border-b border-[var(--ve-border-default)] px-4">
            <div className="flex items-center gap-4">
              <button
                type="button"
                onClick={() => setRightTab("preview")}
                className={`inline-flex cursor-pointer items-center gap-1.5 border-b-2 py-2.5 text-xs font-medium transition-colors ${
                  rightTab === "preview"
                    ? "border-[var(--ve-text-primary)] text-[var(--ve-text-primary)]"
                    : "border-transparent text-[var(--ve-text-muted)] hover:text-[var(--ve-text-primary)]"
                }`}
              >
                <UiIcon icon={Table2} size="xs" />
                <span>{t.reportPreviewTitle}</span>
                {preview && (
                  <span className="font-mono text-[11px] tabular-nums text-[var(--ve-text-muted)]">
                    ({preview.preview_row_count}/{preview.total_matching_rows})
                  </span>
                )}
              </button>

              <button
                type="button"
                onClick={() => setRightTab("history")}
                className={`inline-flex cursor-pointer items-center gap-1.5 border-b-2 py-2.5 text-xs font-medium transition-colors ${
                  rightTab === "history"
                    ? "border-[var(--ve-text-primary)] text-[var(--ve-text-primary)]"
                    : "border-transparent text-[var(--ve-text-muted)] hover:text-[var(--ve-text-primary)]"
                }`}
              >
                <UiIcon icon={History} size="xs" />
                <span>{t.reportHistoryTitle}</span>
                <span className="font-mono text-[11px] tabular-nums text-[var(--ve-text-muted)]">
                  ({exportCount})
                </span>
              </button>
            </div>

            {rightTab === "preview" && (
              <Button
                size="sm"
                variant="ghost"
                disabled={!draftConfig || previewMutation.isPending}
                onClick={() => draftConfig && previewMutation.mutate(draftConfig)}
              >
                <UiIcon icon={RefreshCw} size="xs" />
                {t.reportRefreshPreview}
              </Button>
            )}
          </div>

          {/* Blind Export Blocked Banner */}
          {isExportBlocked && (
            <div
              data-testid="report-blind-export-blocked"
              className="flex shrink-0 items-start gap-2 border-b border-[var(--ve-border-default)] bg-[var(--ve-bg-subtle)] px-4 py-2.5 text-xs text-[var(--ve-text-primary)]"
            >
              <UiIcon
                icon={AlertTriangle}
                size="sm"
                className="mt-0.5 text-[var(--ve-verdict-uncertain-dot)]"
              />
              <span>{t.reportBlindExportBlocked}</span>
            </div>
          )}

          {/* Diagnostics Banner */}
          {rightTab === "preview" &&
            preview &&
            (preview.diagnostics.missing_fields.length > 0 ||
              preview.diagnostics.truncated_cells > 0) && (
              <div className="shrink-0 border-b border-[var(--ve-border-subtle)] bg-[var(--ve-bg-subtle)]/70 px-4 py-1.5 text-[11px] text-[var(--ve-text-muted)]">
                <span className="font-medium text-[var(--ve-text-primary)]">
                  {t.reportDiagnosticsWarning}:{" "}
                </span>
                {preview.diagnostics.missing_fields
                  .slice(0, 4)
                  .map((m) => `${m.header} (${m.missing_count})`)
                  .join(", ")}
                {preview.diagnostics.truncated_cells > 0 &&
                  ` · truncated: ${preview.diagnostics.truncated_cells}`}
              </div>
            )}

          {/* Main Tab Content */}
          {rightTab === "preview" ? (
            <div className="min-h-0 flex-1 overflow-auto">
              {preview && preview.headers.length > 0 ? (
                <table
                  className="w-full border-collapse text-left text-xs"
                  data-testid="report-preview-table"
                >
                  <thead className="sticky top-0 z-10 bg-[var(--ve-bg-subtle)]">
                    <tr className="h-9 border-b border-[var(--ve-border-default)] text-[11px] font-medium text-[var(--ve-text-muted)]">
                      <th className="w-10 border-r border-[var(--ve-border-subtle)] px-2.5 text-center font-mono">
                        #
                      </th>
                      {preview.headers.map((h, i) => (
                        <th
                          key={`${h}-${i}`}
                          className="whitespace-nowrap border-r border-[var(--ve-border-subtle)] px-3 last:border-r-0"
                        >
                          {h}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {preview.rows.map((row, rIdx) => (
                      <tr
                        key={rIdx}
                        className="h-10 border-b border-[var(--ve-border-subtle)] hover:bg-[var(--ve-bg-subtle)]/60"
                      >
                        <td className="border-r border-[var(--ve-border-subtle)] px-2.5 text-center font-mono text-[11px] tabular-nums text-[var(--ve-text-muted)]">
                          {rIdx + 1}
                        </td>
                        {row.map((cell, cIdx) => (
                          <td
                            key={cIdx}
                            className="max-w-[240px] truncate border-r border-[var(--ve-border-subtle)] px-3 text-[var(--ve-text-primary)] last:border-r-0"
                            title={cell}
                          >
                            {cell || (
                              <span className="text-[var(--ve-text-muted)]">—</span>
                            )}
                          </td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>
              ) : (
                <div className="flex h-full items-center justify-center p-8 text-xs text-[var(--ve-text-muted)]">
                  {t.reportNoRows}
                </div>
              )}
            </div>
          ) : (
            <div className="min-h-0 flex-1 overflow-y-auto">
              {exportsQuery.data && exportsQuery.data.items.length > 0 ? (
                <div className="divide-y divide-[var(--ve-border-subtle)]">
                  {exportsQuery.data.items.map((exp) => (
                    <div
                      key={exp.id}
                      className="flex flex-wrap items-center justify-between gap-3 px-4 py-3 text-xs hover:bg-[var(--ve-bg-subtle)]/50"
                    >
                      <div className="min-w-0">
                        <div className="truncate font-medium text-[var(--ve-text-primary)]">
                          {exp.file_name}
                        </div>
                        <div className="mt-0.5 font-mono text-[11px] tabular-nums text-[var(--ve-text-muted)]">
                          {exp.row_count} {isVi ? "dòng" : "rows"} · {exp.column_count}{" "}
                          {isVi ? "cột" : "cols"} · sha256:{exp.file_sha256.slice(0, 10)}
                        </div>
                      </div>
                      <Button
                        size="sm"
                        variant="secondary"
                        disabled={Boolean(exp.download_blocked_by_blind)}
                        onClick={() => {
                          const apiBase =
                            import.meta.env.VITE_API_BASE_URL || "http://127.0.0.1:8100";
                          window.open(
                            `${apiBase}/api/v1/report-exports/${exp.id}/download`,
                            "_blank",
                            "noopener",
                          );
                        }}
                      >
                        <UiIcon icon={Download} size="xs" />
                        {t.reportDownloadAgain}
                      </Button>
                    </div>
                  ))}
                </div>
              ) : (
                <div className="flex h-full items-center justify-center p-8 text-xs text-[var(--ve-text-muted)]">
                  {t.reportHistoryEmpty}
                </div>
              )}
            </div>
          )}
        </section>
      </div>

      {/* Sticky Footer Action Bar (Jira + Remote + Airtable pattern) */}
      <footer className="flex shrink-0 flex-wrap items-center justify-between gap-3 border-t border-[var(--ve-border-default)] bg-[var(--ve-bg-elevated)] px-5 py-3">
        <div className="flex items-center gap-2 text-xs text-[var(--ve-text-muted)]">
          <span className="font-mono tabular-nums text-[var(--ve-text-primary)]">
            {enabledColCount} {isVi ? "cột" : "cols"}
          </span>
          <span>·</span>
          <span className="font-mono tabular-nums">
            {preview?.total_matching_rows ?? 0} {isVi ? "dòng khớp" : "matching rows"}
          </span>
          {preview?.template_name && (
            <>
              <span className="hidden sm:inline">·</span>
              <span className="hidden truncate sm:inline">{preview.template_name}</span>
            </>
          )}
        </div>

        <div className="flex items-center gap-2">
          <Button size="sm" variant="secondary" onClick={onClose}>
            {isVi ? "Đóng" : "Cancel"}
          </Button>
          <Button
            size="sm"
            variant="primary"
            disabled={exportMutation.isPending || !draftConfig || isExportBlocked}
            onClick={() => exportMutation.mutate()}
            data-testid="report-export-xlsx-btn"
          >
            <UiIcon icon={FileSpreadsheet} size="sm" />
            {exportMutation.isPending ? t.reportExporting : t.reportExportNow}
          </Button>
        </div>
      </footer>
    </ModalDialog>
  );
}
