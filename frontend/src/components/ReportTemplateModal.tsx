import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  ArrowDown,
  ArrowUp,
  Copy,
  Download,
  FileSpreadsheet,
  Plus,
  RefreshCw,
  RotateCcw,
  Save,
  Search,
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
}: {
  open: boolean;
  onClose: () => void;
  projectId: string;
  runId: string;
  runName: string;
}) {
  const queryClient = useQueryClient();
  const { locale } = useAppStore();
  const t = messages[locale];
  const { pushToast } = useToast();

  const [selectedTemplateId, setSelectedTemplateId] = useState<string>("builtin:mentor_13_columns");
  const [templateName, setTemplateName] = useState<string>("");
  const [setAsDefault, setSetAsDefault] = useState<boolean>(false);
  const [draftConfig, setDraftConfig] = useState<ReportTemplateConfig | null>(null);
  const [fieldSearch, setFieldSearch] = useState<string>("");
  const [customHeader, setCustomHeader] = useState<string>("");
  const [customPath, setCustomPath] = useState<string>("");
  const [actionError, setActionError] = useState<string | null>(null);

  const templatesQuery = useQuery({
    queryKey: ["report-templates", projectId],
    enabled: open && Boolean(projectId),
    queryFn: () =>
      apiFetch<{ project_id: string; items: ReportTemplateItem[] }>(
        `/api/v1/projects/${projectId}/report-templates`,
      ),
  });

  const exportsQuery = useQuery({
    queryKey: ["report-exports", runId],
    enabled: open && Boolean(runId),
    queryFn: () =>
      apiFetch<{ run_id: string; items: ReportExportItem[] }>(
        `/api/v1/runs/${runId}/report/exports`,
      ),
  });

  const activeGranularity: RowGranularity = draftConfig?.row_granularity ?? "turn";

  const discoveryQuery = useQuery({
    queryKey: ["report-discover-fields", runId, activeGranularity],
    enabled: open && Boolean(runId),
    queryFn: () =>
      apiFetch<DiscoveryResponse>(
        `/api/v1/runs/${runId}/report/discover-fields?row_granularity=${activeGranularity}`,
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
    }
  }, [open]);

  const previewMutation = useMutation({
    mutationFn: (cfg: ReportTemplateConfig) =>
      apiFetch<PreviewResponse>(`/api/v1/runs/${runId}/report/preview`, {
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
      const created = await apiFetch<ReportExportItem>(`/api/v1/runs/${runId}/report/export`, {
        method: "POST",
        body: JSON.stringify({
          template_id: selectedTemplateId,
          template_config: draftConfig,
        }),
      });
      return created;
    },
    onSuccess: (created) => {
      setActionError(null);
      void queryClient.invalidateQueries({ queryKey: ["report-exports", runId] });
      pushToast({ tone: "success", title: t.reportExportSuccess });
      if (typeof window !== "undefined") {
        window.open(`/api/v1/report-exports/${created.id}/download`, "_blank", "noopener");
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

  return (
    <ModalDialog
      open={open}
      onOpenChange={(next) => {
        if (!next) onClose();
      }}
      title={t.reportBuilderTitle}
      description={t.reportBuilderSubtitle}
      className="max-w-6xl"
    >
      <div className="space-y-4">
        {actionError && <ErrorBanner message={actionError} />}
        {isExportBlocked && (
          <div
            data-testid="report-blind-export-blocked"
            className="flex items-start gap-2 rounded-md border border-[var(--ve-border-default)] bg-[var(--ve-bg-subtle)] p-3 text-xs text-[var(--ve-text-primary)]"
          >
            <UiIcon icon={AlertTriangle} size="sm" className="mt-0.5 text-[var(--ve-verdict-uncertain-dot)]" />
            <span>{t.reportBlindExportBlocked}</span>
          </div>
        )}

        {/* Top bar: Saved Template + 3 UX Modes + Granularity + Verdict Source */}
        <div className="grid grid-cols-1 gap-3 rounded-md border border-[var(--ve-border-default)] bg-[var(--ve-bg-subtle)] p-3 md:grid-cols-12">
          <div className="md:col-span-4">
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
          </div>

          <div className="md:col-span-4">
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
          </div>

          <div className="md:col-span-4">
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

          <div className="flex flex-wrap items-center justify-between gap-2 pt-1 md:col-span-12">
            <div className="flex flex-wrap items-center gap-1.5" role="group" aria-label="Builder mode">
              {(
                [
                  { id: "default_13", label: t.reportModeDefault13 },
                  { id: "expanded_13_plus", label: t.reportModeExpanded },
                  { id: "custom", label: t.reportModeCustom },
                ] as const
              ).map((m) => (
                <Button
                  key={m.id}
                  size="sm"
                  data-testid={`report-mode-${m.id}`}
                  variant={draftConfig?.builder_mode === m.id ? "primary" : "secondary"}
                  onClick={() => handleSwitchMode(m.id)}
                >
                  {m.label}
                </Button>
              ))}
            </div>

            <div className="flex flex-wrap items-center gap-1.5">
              <Button
                size="sm"
                variant="ghost"
                onClick={() => handleSwitchMode("default_13")}
              >
                <UiIcon icon={RotateCcw} size="sm" />
                {t.reportResetDefault}
              </Button>
              <Button
                size="sm"
                variant="secondary"
                disabled={cloneTemplateMutation.isPending}
                onClick={() => cloneTemplateMutation.mutate()}
              >
                <UiIcon icon={Copy} size="sm" />
                {t.reportCloneTemplate}
              </Button>
            </div>
          </div>
        </div>

        {/* Split pane: Left = Dynamic Field Discovery (R11-R12), Right = Active Columns */}
        {draftConfig && draftConfig.builder_mode !== "default_13" && (
          <div className="grid grid-cols-1 gap-3 lg:grid-cols-12">
            {/* Left: Discovered Fields */}
            <div className="flex flex-col rounded-md border border-[var(--ve-border-default)] bg-[var(--ve-bg-canvas)] lg:col-span-6">
              <div className="flex items-center justify-between gap-2 border-b border-[var(--ve-border-subtle)] px-3 py-2">
                <div className="text-xs font-medium text-[var(--ve-text-primary)]">
                  {t.reportDiscoveryTitle}
                </div>
                {discoveryQuery.data && (
                  <SemanticBadge variant="outline" tone="neutral">
                    {discoveryQuery.data.field_count} ·{" "}
                    {discoveryQuery.data.is_exact ? t.reportDiscoveryExact : t.reportDiscoveryApprox}
                  </SemanticBadge>
                )}
              </div>
              <div className="border-b border-[var(--ve-border-subtle)] p-2">
                <div className="relative">
                  <UiIcon
                    icon={Search}
                    size="sm"
                    className="pointer-events-none absolute left-2.5 top-2 text-[var(--ve-text-muted)]"
                  />
                  <Input
                    value={fieldSearch}
                    onChange={(e) => setFieldSearch(e.target.value)}
                    placeholder={t.reportDiscoverySearch}
                    className="pl-8"
                    data-testid="report-discovery-search"
                  />
                </div>
              </div>
              <div className="max-h-64 divide-y divide-[var(--ve-border-subtle)] overflow-y-auto">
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
                        className="flex items-start justify-between gap-2 px-3 py-2 text-xs hover:bg-[var(--ve-bg-subtle)]"
                      >
                        <div className="flex min-w-0 items-start gap-2">
                          <Checkbox
                            label={
                              <div className="min-w-0">
                                <div className="flex flex-wrap items-center gap-1.5">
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
                                <div className="truncate font-mono text-[11px] text-[var(--ve-text-muted)]">
                                  {f.path}
                                </div>
                                {f.sample_value && (
                                  <div className="truncate text-[11px] text-[var(--ve-text-muted)]">
                                    {f.sample_value}
                                  </div>
                                )}
                              </div>
                            }
                            checked={checked}
                            onChange={() => toggleDiscoveredField(f)}
                          />
                        </div>
                        <span className="shrink-0 font-mono text-[11px] tabular-nums text-[var(--ve-text-muted)]">
                          {f.non_empty_count}/{f.total_scanned} ({pct}%)
                        </span>
                      </div>
                    );
                  })
                )}
              </div>
            </div>

            {/* Right: Selected Columns + Custom JSONPath */}
            <div className="flex flex-col rounded-md border border-[var(--ve-border-default)] bg-[var(--ve-bg-canvas)] lg:col-span-6">
              <div className="flex items-center justify-between border-b border-[var(--ve-border-subtle)] px-3 py-2">
                <div className="text-xs font-medium text-[var(--ve-text-primary)]">
                  {t.reportColumnsTitle} ({draftConfig.columns.filter((c) => c.enabled).length})
                </div>
              </div>
              <div className="max-h-52 divide-y divide-[var(--ve-border-subtle)] overflow-y-auto">
                {draftConfig.columns.map((col, idx) => {
                  const isLockedMentor =
                    draftConfig.builder_mode === "expanded_13_plus" && MENTOR_13_KEYS.has(col.key);
                  return (
                    <div
                      key={`${col.key}-${idx}`}
                      className="flex items-center gap-1.5 px-2.5 py-1.5 text-xs"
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
                      <span className="hidden max-w-[130px] truncate font-mono text-[10px] text-[var(--ve-text-muted)] xl:inline">
                        {col.field_path}
                      </span>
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
              <div className="border-t border-[var(--ve-border-subtle)] bg-[var(--ve-bg-subtle)] p-2">
                <div className="mb-1.5 text-[11px] font-medium text-[var(--ve-text-muted)]">
                  {t.reportAddCustomField}
                </div>
                <div className="flex flex-wrap items-center gap-1.5">
                  <Input
                    value={customHeader}
                    onChange={(e) => setCustomHeader(e.target.value)}
                    placeholder={t.reportCustomHeaderPlaceholder}
                    className="h-7 w-36 text-xs"
                  />
                  <Input
                    value={customPath}
                    onChange={(e) => setCustomPath(e.target.value)}
                    placeholder={t.reportCustomPathPlaceholder}
                    className="h-7 flex-1 font-mono text-xs"
                  />
                  <Button size="sm" variant="secondary" onClick={addCustomField}>
                    <UiIcon icon={Plus} size="xs" />
                    {t.reportAddFieldBtn}
                  </Button>
                </div>
              </div>
            </div>
          </div>
        )}

        {/* Save template row */}
        <div className="flex flex-wrap items-end justify-between gap-2 rounded-md border border-[var(--ve-border-default)] bg-[var(--ve-bg-subtle)] p-3">
          <div className="flex flex-wrap items-end gap-3">
            <div className="w-64">
              <FormField label={t.reportTemplateName}>
                <Input
                  value={templateName}
                  onChange={(e) => setTemplateName(e.target.value)}
                  placeholder={t.reportTemplateNamePlaceholder}
                  data-testid="report-template-name-input"
                />
              </FormField>
            </div>
            <div className="flex h-8 items-center">
              <Checkbox
                label={t.reportSaveDefault}
                checked={setAsDefault}
                onChange={(e) => setSetAsDefault(e.target.checked)}
              />
            </div>
            <Button
              size="sm"
              variant="secondary"
              disabled={saveTemplateMutation.isPending || !draftConfig}
              onClick={() => saveTemplateMutation.mutate()}
              data-testid="report-save-template-btn"
            >
              <UiIcon icon={Save} size="sm" />
              {t.reportSaveTemplate}
            </Button>
          </div>

          <Button
            size="sm"
            variant="accent"
            disabled={exportMutation.isPending || !draftConfig || isExportBlocked}
            onClick={() => exportMutation.mutate()}
            data-testid="report-export-xlsx-btn"
          >
            <UiIcon icon={FileSpreadsheet} size="sm" />
            {exportMutation.isPending ? t.reportExporting : t.reportExportNow}
          </Button>
        </div>

        {/* Live Preview Table (<=20 rows) */}
        <div className="rounded-md border border-[var(--ve-border-default)] bg-[var(--ve-bg-canvas)]">
          <div className="flex items-center justify-between border-b border-[var(--ve-border-subtle)] px-3 py-2">
            <div className="flex items-center gap-2 text-xs font-medium text-[var(--ve-text-primary)]">
              <span>{t.reportPreviewTitle}</span>
              {preview && (
                <span className="font-mono text-[11px] tabular-nums text-[var(--ve-text-muted)]">
                  ({preview.preview_row_count}/{preview.total_matching_rows})
                </span>
              )}
            </div>
            <Button
              size="sm"
              variant="ghost"
              disabled={!draftConfig || previewMutation.isPending}
              onClick={() => draftConfig && previewMutation.mutate(draftConfig)}
            >
              <UiIcon icon={RefreshCw} size="xs" />
              {t.reportRefreshPreview}
            </Button>
          </div>

          {preview &&
            (preview.diagnostics.missing_fields.length > 0 ||
              preview.diagnostics.truncated_cells > 0) && (
              <div className="border-b border-[var(--ve-border-subtle)] bg-[var(--ve-bg-subtle)] px-3 py-1.5 text-[11px] text-[var(--ve-text-muted)]">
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

          <div className="max-h-56 overflow-x-auto overflow-y-auto">
            {preview && preview.headers.length > 0 ? (
              <table className="w-full border-collapse text-left text-xs" data-testid="report-preview-table">
                <thead className="sticky top-0 z-10 bg-[var(--ve-bg-subtle)]">
                  <tr className="h-9 border-b border-[var(--ve-border-default)] text-[11px] font-medium text-[var(--ve-text-muted)]">
                    {preview.headers.map((h, i) => (
                      <th key={`${h}-${i}`} className="whitespace-nowrap px-2.5">
                        {h}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {preview.rows.map((row, rIdx) => (
                    <tr
                      key={rIdx}
                      className="h-9 border-b border-[var(--ve-border-subtle)] hover:bg-[var(--ve-bg-subtle)]"
                    >
                      {row.map((cell, cIdx) => (
                        <td
                          key={cIdx}
                          className="max-w-[220px] truncate px-2.5 text-[var(--ve-text-primary)]"
                          title={cell}
                        >
                          {cell || "—"}
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            ) : (
              <div className="p-4 text-center text-xs text-[var(--ve-text-muted)]">
                {t.reportNoRows}
              </div>
            )}
          </div>
        </div>

        {/* Immutable Export History */}
        <div className="rounded-md border border-[var(--ve-border-default)] bg-[var(--ve-bg-canvas)]">
          <div className="border-b border-[var(--ve-border-subtle)] px-3 py-2 text-xs font-medium text-[var(--ve-text-primary)]">
            {t.reportHistoryTitle}
          </div>
          {exportsQuery.data && exportsQuery.data.items.length > 0 ? (
            <div className="max-h-36 divide-y divide-[var(--ve-border-subtle)] overflow-y-auto">
              {exportsQuery.data.items.map((exp) => (
                <div
                  key={exp.id}
                  className="flex flex-wrap items-center justify-between gap-2 px-3 py-2 text-xs"
                >
                  <div className="min-w-0">
                    <div className="truncate font-medium text-[var(--ve-text-primary)]">
                      {exp.file_name}
                    </div>
                    <div className="font-mono text-[11px] tabular-nums text-[var(--ve-text-muted)]">
                      {exp.row_count} rows · {exp.column_count} cols · sha256:{exp.file_sha256.slice(0, 10)}
                    </div>
                  </div>
                  <Button
                    size="sm"
                    variant="secondary"
                    disabled={Boolean(exp.download_blocked_by_blind)}
                    onClick={() =>
                      window.open(`/api/v1/report-exports/${exp.id}/download`, "_blank", "noopener")
                    }
                  >
                    <UiIcon icon={Download} size="xs" />
                    {t.reportDownloadAgain}
                  </Button>
                </div>
              ))}
            </div>
          ) : (
            <div className="p-3 text-xs text-[var(--ve-text-muted)]">{t.reportHistoryEmpty}</div>
          )}
        </div>
      </div>
    </ModalDialog>
  );
}
