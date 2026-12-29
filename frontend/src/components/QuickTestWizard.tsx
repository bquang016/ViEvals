import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowLeft,
  ArrowRight,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  ExternalLink,
  ListChecks,
  Play,
  Plus,
  RefreshCw,
  Scale,
  ShieldCheck,
  SlidersHorizontal,
  Sparkles,
  Upload,
} from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { apiClient, apiFetch, normalizeApiError } from "../api/client";
import type { components } from "../api/schema";
import { messages } from "../i18n/messages";
import { buildCanonicalTabId, useAppStore } from "../store/useAppStore";
import {
  RunEvaluationSummaryBar,
  type RunEvaluationOverview,
} from "./evaluations/EvaluationPanels";
import { EmptyState, ErrorBanner, PageHeader } from "./shared";
import {
  Button,
  Card,
  Checkbox,
  FormField,
  Input,
  Select,
  SemanticBadge,
  StepIndicator,
  Textarea,
  useToast,
  type StepItem,
} from "./ui";

type EvalModeChoice = "deterministic" | "ai" | "hybrid";
type RunPreflightResponse = components["schemas"]["RunPreflightResponse"];
type RunDetailOut = components["schemas"]["RunDetailOut"];
type WorkbookCompilationPreview = components["schemas"]["WorkbookCompilationPreview"];

const TERMINAL_RUN_STATES = new Set([
  "completed",
  "completed_with_errors",
  "failed",
  "cancelled",
]);

interface ActiveWizardRunSession {
  runId: string;
  runName: string;
  evaluatorProfileId: string;
  evaluatorProfileVersion: number;
  evalMode: EvalModeChoice;
  judgeEnabled: boolean;
  judgeMode: "off" | "mock" | "live";
  judgeProviderProfileId: string | null;
  judgeModelId: string | null;
  feeWarningAck: boolean;
  maxJudgeRequests: number | null;
}

function fileToBase64(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => {
      const res = String(reader.result || "");
      const idx = res.indexOf(",");
      resolve(idx >= 0 ? res.slice(idx + 1) : res);
    };
    reader.onerror = () => reject(new Error("Failed to read workbook file"));
    reader.readAsDataURL(file);
  });
}

function buildWizardEvaluatorConfig(args: {
  profileName: string;
  evalMode: EvalModeChoice;
  rubricText: string;
  judgeRuntimeMode: "mock" | "live";
  providerProfileId: string | null;
  modelId: string | null;
  feeWarningAck: boolean;
  maxJudgeRequests: number | null;
}): Record<string, unknown> {
  const judgeEnabled = args.evalMode !== "deterministic";
  const judgeMode = judgeEnabled ? args.judgeRuntimeMode : "off";

  const deterministicCriteria = [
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
        keywords: [
          "Traceback (most recent call last)",
          "HTTPException",
          "503 Service Unavailable",
        ],
        match_mode: "any",
        negate: true,
      },
    },
  ];

  const judgeCriterion = {
    criterion_code: "wizard_rubric_judge",
    label: "Chấm điểm theo Rubric (LLM Judge)",
    evaluator_type: "llm_judge",
    scope: "turn",
    requirement_level: "required",
    config: {
      rubric:
        args.rubricText.trim() ||
        "Đánh giá phản hồi dựa trên hành vi kỳ vọng (expected_behavior): chính xác, đúng nghiệp vụ, không bịa thông tin.",
      pass_threshold: 0.6,
    },
  };

  const criteria =
    args.evalMode === "deterministic"
      ? deterministicCriteria
      : args.evalMode === "ai"
        ? [judgeCriterion]
        : [...deterministicCriteria, judgeCriterion];

  return {
    profile_name: args.profileName,
    judge_enabled: judgeEnabled,
    judge_mode: judgeMode,
    judge_provider_profile_id: judgeEnabled ? args.providerProfileId : null,
    judge_model_id: judgeEnabled ? args.modelId : null,
    judge_budget: {
      fee_warning_acknowledged: judgeMode === "live" ? args.feeWarningAck : false,
      max_judge_requests: judgeMode === "live" ? args.maxJudgeRequests : null,
      max_output_tokens: 512,
    },
    criteria,
  };
}

export function QuickTestWizard() {
  const queryClient = useQueryClient();
  const { locale, activeProjectId, setActiveProjectId, setActiveSection, openTab } = useAppStore();
  const { pushToast } = useToast();
  const t = messages[locale];
  const isVi = locale === "vi";

  const [step, setStep] = useState<1 | 2 | 3 | 4>(1);
  const [selectedTargetId, setSelectedTargetId] = useState("");
  const [selectedTargetVersionId, setSelectedTargetVersionId] = useState("");
  const [selectedDatasetId, setSelectedDatasetId] = useState("");
  const [selectedDatasetVersionId, setSelectedDatasetVersionId] = useState("");

  // Inline quick-create project (when no active project)
  const [newProjName, setNewProjName] = useState("");

  // Inline quick-create target (Step 1)
  const [showCreateTarget, setShowCreateTarget] = useState(false);
  const [newTargetName, setNewTargetName] = useState("");
  const [newTargetAdapter, setNewTargetAdapter] = useState<"rest" | "langflow">("rest");
  const [newTargetUrl, setNewTargetUrl] = useState("http://127.0.0.1:8000/mock/chat");

  // Inline Excel workbook upload & publish (Step 2)
  const [uploadFilename, setUploadFilename] = useState("");
  const [uploadB64, setUploadB64] = useState("");
  const [uploadDatasetId, setUploadDatasetId] = useState("");
  const [uploadSheet, setUploadSheet] = useState("");
  const [uploadProfileConfig, setUploadProfileConfig] = useState<Record<string, unknown> | null>(
    null,
  );
  const [uploadPreview, setUploadPreview] = useState<WorkbookCompilationPreview | null>(null);

  // Step 3: Evaluation config
  const [evalMode, setEvalMode] = useState<EvalModeChoice>("deterministic");
  const [rubricText, setRubricText] = useState(
    isVi
      ? "Đánh giá phản hồi dựa trên hành vi kỳ vọng (expected_behavior): chính xác, đúng nghiệp vụ, không bịa thông tin và giữ giọng điệu lịch sự."
      : "Evaluate response against expected_behavior: accurate, follows business rules, no hallucination, and polite tone.",
  );
  const [judgeRuntimeMode] = useState<"live">("live");
  const [selectedProviderId, setSelectedProviderId] = useState("");
  const [selectedModelId, setSelectedModelId] = useState("");
  const [maxJudgeRequests, setMaxJudgeRequests] = useState("");
  const [showEvalAdvanced, setShowEvalAdvanced] = useState(false);

  // Step 4: Run config, preflight & live execution/evaluation lifecycle
  const [runName, setRunName] = useState("");
  const [runMode] = useState<"live">("live");
  const [maxRunRequests, setMaxRunRequests] = useState("");
  const [showRunAdvanced, setShowRunAdvanced] = useState(false);
  const [manualFixtureAck, setManualFixtureAck] = useState(false);
  const [preflightPreview, setPreflightPreview] = useState<RunPreflightResponse | null>(null);
  const [activeRun, setActiveRun] = useState<ActiveWizardRunSession | null>(null);
  const [evalJobStatus, setEvalJobStatus] = useState<
    "idle" | "waiting_run" | "dispatching" | "queued" | "running" | "completed" | "failed"
  >("idle");
  const [evalErrorMsg, setEvalErrorMsg] = useState<string | null>(null);

  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const targetsQuery = useQuery({
    queryKey: ["targets", activeProjectId],
    enabled: Boolean(activeProjectId),
    queryFn: async () => {
      if (!activeProjectId) return [];
      const { data, error } = await apiClient.GET("/api/v1/projects/{project_id}/targets", {
        params: { path: { project_id: activeProjectId } },
      });
      if (error || !data) throw normalizeApiError(error);
      return data;
    },
  });

  // Auto-select first existing target for frictionless QC reuse (H02)
  useEffect(() => {
    const list = targetsQuery.data ?? [];
    if (list.length > 0 && !selectedTargetId) {
      setSelectedTargetId(list[0].id);
      setSelectedTargetVersionId("");
    }
  }, [targetsQuery.data, selectedTargetId]);

  const targetVersionsQuery = useQuery({
    queryKey: ["target-versions", selectedTargetId],
    enabled: Boolean(selectedTargetId),
    queryFn: async () => {
      if (!selectedTargetId) return [];
      const { data, error } = await apiClient.GET("/api/v1/targets/{target_id}/versions", {
        params: { path: { target_id: selectedTargetId } },
      });
      if (error || !data) throw normalizeApiError(error);
      return data;
    },
  });

  const datasetsQuery = useQuery({
    queryKey: ["datasets", activeProjectId],
    enabled: Boolean(activeProjectId),
    queryFn: async () => {
      if (!activeProjectId) return [];
      const { data, error } = await apiClient.GET("/api/v1/projects/{project_id}/datasets", {
        params: { path: { project_id: activeProjectId } },
      });
      if (error || !data) throw normalizeApiError(error);
      return data;
    },
  });

  // Auto-select first dataset that already has a published version (H02)
  useEffect(() => {
    const list = datasetsQuery.data ?? [];
    if (list.length > 0 && !selectedDatasetId) {
      const publishedFirst = list.find((d) => Boolean(d.latest_published_version_id)) ?? list[0];
      setSelectedDatasetId(publishedFirst.id);
      setSelectedDatasetVersionId("");
    }
  }, [datasetsQuery.data, selectedDatasetId]);

  const datasetVersionsQuery = useQuery({
    queryKey: ["dataset-versions", selectedDatasetId],
    enabled: Boolean(selectedDatasetId),
    queryFn: async () => {
      if (!selectedDatasetId) return [];
      const { data, error } = await apiClient.GET("/api/v1/datasets/{dataset_id}/versions", {
        params: { path: { dataset_id: selectedDatasetId } },
      });
      if (error || !data) throw normalizeApiError(error);
      return data;
    },
  });

  const providersQuery = useQuery({
    queryKey: ["providers"],
    enabled: Boolean(activeProjectId),
    queryFn: async () => {
      const { data, error } = await apiClient.GET("/api/v1/providers");
      if (error || !data) throw normalizeApiError(error);
      return data;
    },
  });

  const providerCatalogQuery = useQuery({
    queryKey: ["provider-models", selectedProviderId],
    enabled: Boolean(selectedProviderId),
    queryFn: async () => {
      if (!selectedProviderId) return null;
      const { data, error } = await apiClient.GET("/api/v1/providers/{provider_id}/models", {
        params: { path: { provider_id: selectedProviderId } },
      });
      if (error || !data) throw normalizeApiError(error);
      return data;
    },
  });

  const allowlistQuery = useQuery({
    queryKey: ["project-allowlist", activeProjectId],
    enabled: Boolean(activeProjectId),
    queryFn: async () => {
      if (!activeProjectId) return [];
      const { data, error } = await apiClient.GET(
        "/api/v1/projects/{project_id}/provider-allowlist",
        { params: { path: { project_id: activeProjectId } } },
      );
      if (error || !data) throw normalizeApiError(error);
      return data;
    },
  });

  const publishedDatasetVersions = useMemo(
    () => (datasetVersionsQuery.data ?? []).filter((v) => v.is_immutable),
    [datasetVersionsQuery.data],
  );

  const effectiveTargetVersionId =
    selectedTargetVersionId || targetVersionsQuery.data?.[0]?.id || "";
  const effectiveDatasetVersionId =
    selectedDatasetVersionId || publishedDatasetVersions[0]?.id || "";

  const enabledProviders = useMemo(
    () => (providersQuery.data ?? []).filter((p) => p.is_enabled),
    [providersQuery.data],
  );

  const selectedProvider = enabledProviders.find((p) => p.id === selectedProviderId);

  const selectedAllowlistEntry = (allowlistQuery.data ?? []).find(
    (a) => a.provider_profile_id === selectedProviderId,
  );

  const eligibleModels = useMemo(() => {
    const models = providerCatalogQuery.data?.models ?? [];
    if (providerCatalogQuery.data?.is_stale) return [];
    const rawEligible = models.filter((m) => m.judge_eligible).map((m) => m.model_id);
    const allowedIds = selectedAllowlistEntry?.allowed_model_ids;
    if (Array.isArray(allowedIds) && allowedIds.length > 0) {
      const allowedSet = new Set(allowedIds);
      return rawEligible.filter((id) => allowedSet.has(id));
    }
    return rawEligible;
  }, [providerCatalogQuery.data, selectedAllowlistEntry]);

  const effectiveJudgeModelId = useMemo(() => {
    if (selectedModelId && eligibleModels.includes(selectedModelId)) return selectedModelId;
    if (
      selectedProvider?.selected_model_id &&
      eligibleModels.includes(selectedProvider.selected_model_id)
    ) {
      return selectedProvider.selected_model_id;
    }
    return eligibleModels[0] ?? "";
  }, [selectedModelId, selectedProvider, eligibleModels]);

  // Inline create project mutation
  const createProjectMutation = useMutation({
    mutationFn: async () => {
      setErrorMsg(null);
      const cleanName = newProjName.trim();
      if (!cleanName) {
        throw new Error(isVi ? "Hãy nhập tên dự án." : "Enter a project name.");
      }
      const slug = `${cleanName
        .toLowerCase()
        .replace(/[^a-z0-9]+/g, "-")
        .replace(/^-|-$/g, "")
        .slice(0, 40) || "project"}-${Math.floor(Date.now() % 10000)}`;
      const { data, error } = await apiClient.POST("/api/v1/projects", {
        body: {
          name: cleanName,
          slug,
          description: isVi ? "Tạo nhanh từ Kiểm thử mới" : "Created from Quick Test Wizard",
          data_classification: "internal",
          retention_days: 90,
        },
      });
      if (error || !data) throw normalizeApiError(error);
      return data;
    },
    onSuccess: (created) => {
      setNewProjName("");
      setActiveProjectId(created.id);
      setActiveSection("quick_test");
      void queryClient.invalidateQueries({ queryKey: ["projects"] });
      pushToast({
        tone: "success",
        title: isVi ? "Đã tạo dự án mới" : "Project created",
        description: created.name,
      });
    },
    onError: (err) => {
      const norm = normalizeApiError(err);
      setErrorMsg(`${norm.code}: ${norm.message}`);
    },
  });

  // Inline create target + version mutation (Step 1)
  const createTargetMutation = useMutation({
    mutationFn: async () => {
      if (!activeProjectId) throw new Error("No active project");
      setErrorMsg(null);
      const cleanName = newTargetName.trim();
      if (!cleanName) {
        throw new Error(isVi ? "Hãy nhập tên chatbot." : "Enter a chatbot name.");
      }
      if (!newTargetUrl.trim()) {
        throw new Error(
          isVi
            ? "Hãy nhập URL kết nối của chatbot (ví dụ http://127.0.0.1:7860/api/v1/run/...)."
            : "Enter the chatbot endpoint URL.",
        );
      }
      const endpoint = new URL(newTargetUrl.trim());
      const flowMatch = endpoint.pathname.match(/^(.*)\/api\/v1\/run\/([^/]+)\/?$/);
      if (newTargetAdapter === "langflow" && !flowMatch) {
        throw new Error(t.wizardLangflowEndpointRequired);
      }
      const initialConfig: Record<string, unknown> =
        newTargetAdapter === "langflow"
          ? {
              base_url: `${endpoint.origin}${flowMatch![1]}`,
              flow_id: decodeURIComponent(flowMatch![2]),
              auth_type: "none",
              input_type: "chat",
              output_type: "chat",
            }
          : {
              endpoint_url: newTargetUrl.trim(),
              http_method: "POST",
              auth_type: "none",
              response_text_path: "answer",
            };

      const { data: tgt, error: tErr } = await apiClient.POST(
        "/api/v1/projects/{project_id}/targets",
        {
          params: { path: { project_id: activeProjectId } },
          body: {
            name: cleanName,
            target_type: "chatbot",
            adapter_type: newTargetAdapter,
            environment: "test",
            allow_production_run: false,
            description: isVi ? "Tạo nhanh từ Kiểm thử mới" : "Created from Quick Test Wizard",
            initial_config: initialConfig,
          },
        },
      );
      if (tErr || !tgt) throw normalizeApiError(tErr);
      return { tgt };
    },
    onSuccess: ({ tgt }) => {
      setShowCreateTarget(false);
      setNewTargetName("");
      setSelectedTargetId(tgt.id);
      setSelectedTargetVersionId("");
      void queryClient.invalidateQueries({ queryKey: ["targets", activeProjectId] });
      void queryClient.invalidateQueries({ queryKey: ["target-versions", tgt.id] });
      pushToast({
        tone: "success",
        title: isVi ? "Đã tạo chatbot và phiên bản v1" : "Created target and v1",
        description: tgt.name,
      });
    },
    onError: (err) => {
      const norm = normalizeApiError(err);
      setErrorMsg(`${norm.code}: ${norm.message}`);
    },
  });

  // Inline Excel inspect + auto-detect + preview (Step 2)
  const inspectAndPreviewWorkbookMutation = useMutation({
    mutationFn: async (file: File) => {
      if (!activeProjectId) throw new Error("No active project");
      setErrorMsg(null);
      setUploadPreview(null);
      const b64 = await fileToBase64(file);
      setUploadFilename(file.name);
      setUploadB64(b64);

      const { data: insp, error: iErr } = await apiClient.POST(
        "/api/v1/projects/{project_id}/workbook/inspect",
        {
          params: { path: { project_id: activeProjectId } },
          body: { filename: file.name, content_base64: b64 },
        },
      );
      if (iErr || !insp) throw normalizeApiError(iErr);

      const pickSheet =
        insp.sheet_names.find((s) => s.toLowerCase() === "test data") ||
        insp.sheet_names.find((s) => s.toLowerCase() === "helpdesk cases") ||
        insp.sheet_names[0] ||
        "";
      setUploadSheet(pickSheet);

      const pickedInfo = (insp.sheets ?? []).find((s) => s.sheet_name === pickSheet);
      const headerSet = new Set(
        (pickedInfo?.detected_headers ?? []).map((h) => h.trim().toLowerCase()),
      );
      const isStructuredUat =
        headerSet.has("input_payload") &&
        (headerSet.has("case_key") || headerSet.has("conversation_key"));

      const profileCfg: Record<string, unknown> = isStructuredUat
        ? {
            profile_key: "structured_uat_workbook_v1",
            name: "Structured Multi-Turn UAT Workbook",
            version_number: 1,
            description: "Auto-detected from Quick Test Wizard",
            source_sheet_aliases: [pickSheet],
            preconditions_sheet_aliases: ["PRECONDITIONS", "_PRECONDITIONS"],
            traceability_sheet_aliases: ["Traceability"],
            header_row: 1,
            column_mappings: {
              conversation_key: ["conversation_key", "conversation_id", "conv_key"],
              raw_row_key: ["case_key", "external_case_key", "id"],
              turn_index: ["turn_index", "turn_no", "turn"],
              section_name: ["category", "section_name"],
              preconditions_raw: ["precondition", "preconditions", "custom_preconds", "custom_precond"],
              input_payload: ["input_payload", "input", "prompt"],
              expected_behavior: ["expected_behavior", "expected"],
              expected_flow: ["expected_flow", "flow"],
              traceability_ref: ["traceability_ref", "trace_ref"],
            },
            required_fields: ["input_payload"],
            unmapped_behavior: "preserve_raw",
            transforms: ["trim", "normalize_newlines"],
            session_boundary_policy: {
              mode: "explicit_conversation_id",
              reset_markers: ["$RESET"],
              marker_match_mode: "token",
              missing_initial_boundary_policy: "start_new_conversation",
              continuation_without_marker: "continue_previous",
              metadata_ref_prefixes: ["_USER_METADATA_"],
              unknown_marker_policy: "preserve_and_block_publish",
            },
            inline_precondition_defs: {},
            inline_traceability_links: [],
          }
        : {
            profile_key: "company_qa_six_field_v1",
            name: "QA/QC 6-Field Workbook Template",
            version_number: 1,
            description: "Auto-detected from Quick Test Wizard",
            source_sheet_aliases: [pickSheet],
            preconditions_sheet_aliases: ["PRECONDITIONS", "_PRECONDITIONS"],
            traceability_sheet_aliases: ["Traceability"],
            header_row: 1,
            column_mappings: {
              raw_row_key: ["id"],
              section_name: ["section_name"],
              preconditions_raw: ["custom_preconds", "custom_precond"],
              input_payload: ["custom_nlp_sample"],
              expected_behavior: ["custom_nlp_expected_dialog"],
              expected_flow: ["flow"],
            },
            required_fields: ["input_payload"],
            unmapped_behavior: "preserve_raw",
            transforms: ["trim", "normalize_newlines"],
            session_boundary_policy: {
              mode: "marker_in_column",
              reset_markers: ["$RESET"],
              marker_match_mode: "token",
              missing_initial_boundary_policy: "start_new_conversation",
              continuation_without_marker: "continue_previous",
              metadata_ref_prefixes: ["_USER_METADATA_"],
              unknown_marker_policy: "preserve_and_block_publish",
            },
            inline_precondition_defs: {},
            inline_traceability_links: [],
          };
      setUploadProfileConfig(profileCfg);

      // Create a new dataset for this workbook upload
      const dsBaseName = file.name.replace(/\.xlsx$/i, "");
      const { data: createdDs, error: dsErr } = await apiClient.POST(
        "/api/v1/projects/{project_id}/datasets",
        {
          params: { path: { project_id: activeProjectId } },
          body: {
            name: `${dsBaseName} (${new Date().toLocaleTimeString(locale)})`,
            description: isVi
              ? `Nhập tự động từ tệp ${file.name}`
              : `Auto-imported from ${file.name}`,
          },
        },
      );
      if (dsErr || !createdDs) throw normalizeApiError(dsErr);
      setUploadDatasetId(createdDs.id);

      const { data: preview, error: pErr } = await apiClient.POST(
        "/api/v1/datasets/{dataset_id}/workbook/preview",
        {
          params: { path: { dataset_id: createdDs.id } },
          body: {
            filename: file.name,
            content_base64: b64,
            profile_config: profileCfg as components["schemas"]["ImportProfileConfig"],
            sheet_name: pickSheet,
            header_row: 1,
          },
        },
      );
      if (pErr || !preview) throw normalizeApiError(pErr);
      return preview;
    },
    onSuccess: (preview) => {
      setUploadPreview(preview);
      void queryClient.invalidateQueries({ queryKey: ["datasets", activeProjectId] });
    },
    onError: (err) => {
      const norm = normalizeApiError(err);
      setErrorMsg(`${norm.code}: ${norm.message}`);
    },
  });

  // Inline Save Draft + Publish Immutable Snapshot (Step 2)
  const commitAndPublishWorkbookMutation = useMutation({
    mutationFn: async () => {
      if (!uploadDatasetId || !uploadB64 || !uploadProfileConfig) {
        throw new Error(isVi ? "Hãy chọn tệp .xlsx trước." : "Select an .xlsx file first.");
      }
      setErrorMsg(null);
      const { data: committed, error: cErr } = await apiClient.POST(
        "/api/v1/datasets/{dataset_id}/workbook/commit-draft",
        {
          params: { path: { dataset_id: uploadDatasetId } },
          body: {
            filename: uploadFilename || "workbook.xlsx",
            content_base64: uploadB64,
            profile_config: uploadProfileConfig as components["schemas"]["ImportProfileConfig"],
            sheet_name: uploadSheet || undefined,
            header_row: 1,
            replace_existing_cases: true,
          },
        },
      );
      if (cErr || !committed) throw normalizeApiError(cErr);
      if (!committed.can_publish || committed.blocking_issue_count > 0) {
        throw new Error(
          isVi
            ? `Không thể xuất bản vì còn ${committed.blocking_issue_count} lỗi blocking. Hãy mở mục Datasets để kiểm tra chi tiết.`
            : `Cannot publish: ${committed.blocking_issue_count} blocking issues remain.`,
        );
      }
      const { data: published, error: pubErr } = await apiClient.POST(
        "/api/v1/datasets/{dataset_id}/publish",
        {
          params: { path: { dataset_id: uploadDatasetId } },
          body: {},
        },
      );
      if (pubErr || !published) throw normalizeApiError(pubErr);
      return {
        datasetId: uploadDatasetId,
        versionId: published.id,
        versionNo: published.version_number,
      };
    },
    onSuccess: ({ datasetId, versionId, versionNo }) => {
      setSelectedDatasetId(datasetId);
      setSelectedDatasetVersionId(versionId);
      void queryClient.invalidateQueries({ queryKey: ["datasets", activeProjectId] });
      void queryClient.invalidateQueries({ queryKey: ["dataset-versions", datasetId] });
      pushToast({
        tone: "success",
        title: isVi
          ? `Đã lưu và xuất bản Snapshot v${versionNo}`
          : `Saved and published Snapshot v${versionNo}`,
      });
    },
    onError: (err) => {
      const norm = normalizeApiError(err);
      setErrorMsg(`${norm.code}: ${norm.message}`);
    },
  });

  // Inline refresh provider model catalog (Step 3)
  const refreshProviderModelsMutation = useMutation({
    mutationFn: async (providerId: string) => {
      setErrorMsg(null);
      const { data, error } = await apiClient.POST(
        "/api/v1/providers/{provider_id}/models/refresh",
        { params: { path: { provider_id: providerId } } },
      );
      if (error || !data) throw normalizeApiError(error);
      return data;
    },
    onSuccess: (res) => {
      if (res.status === "ok") {
        pushToast({
          tone: "success",
          title: t.providerDiscoverySuccess,
          description: `${res.models?.length ?? 0} model(s)`,
        });
      } else {
        setErrorMsg(`${res.error_code ?? res.status}: ${res.error_message ?? ""}`.trim());
      }
      void queryClient.invalidateQueries({ queryKey: ["provider-models", selectedProviderId] });
      void queryClient.invalidateQueries({ queryKey: ["providers"] });
    },
    onError: (err) => {
      const norm = normalizeApiError(err);
      setErrorMsg(`${norm.code}: ${norm.message}`);
    },
  });

  const buildPreflightBody = (evaluatorProfileRefs: string[]) => {
    const finalName =
      runName.trim() ||
      `${isVi ? "Kiểm thử nhanh" : "Quick test"} · ${new Date().toLocaleTimeString(locale)}`;
    const parsedMaxRun = maxRunRequests.trim() ? Math.max(1, Number(maxRunRequests)) : null;
    return {
      name: finalName,
      dataset_version_id: effectiveDatasetVersionId,
      target_version_id: effectiveTargetVersionId,
      run_mode: runMode,
      policy: {
        concurrency_limit: 5,
        request_timeout_sec: 30,
        max_safe_retries: 2,
        repeats: 1,
        lease_duration_sec: 90,
        lease_heartbeat_sec: 10,
        max_requests: parsedMaxRun,
        unknown_cost_opt_in: true,
        manual_fixture_acknowledged: manualFixtureAck,
        judge_enabled: false,
        evaluator_profile_refs: evaluatorProfileRefs,
        auto_evaluate: evaluatorProfileRefs.length === 1,
      },
    };
  };

  // Optional explicit preflight check in Step 4
  const preflightMutation = useMutation({
    mutationFn: async () => {
      if (!activeProjectId || !effectiveTargetVersionId || !effectiveDatasetVersionId) {
        throw new Error(
          isVi
            ? "Hãy chọn đầy đủ phiên bản chatbot và bộ dữ liệu đã Publish."
            : "Select both a target version and a published dataset version.",
        );
      }
      setErrorMsg(null);
      const { data, error } = await apiClient.POST("/api/v1/projects/{project_id}/runs/preflight", {
        params: { path: { project_id: activeProjectId } },
        body: buildPreflightBody([]),
      });
      if (error || !data) throw normalizeApiError(error);
      return data;
    },
    onSuccess: (res) => setPreflightPreview(res),
    onError: (err) => {
      const norm = normalizeApiError(err);
      setErrorMsg(`${norm.code}: ${norm.message}`);
    },
  });

  // H03: Real preflight -> persisted EvaluatorProfile -> create/start Run -> coordinate worker EvaluationJob
  const createAndRunMutation = useMutation({
    mutationFn: async () => {
      if (!activeProjectId) {
        throw new Error(isVi ? "Hãy chọn dự án trước." : "Select a project first.");
      }
      if (!effectiveTargetVersionId || !effectiveDatasetVersionId) {
        throw new Error(
          isVi
            ? "Hãy chọn đầy đủ phiên bản chatbot và bộ test đã Publish."
            : "Select both a target version and a published dataset version.",
        );
      }

      const judgeEnabled = evalMode !== "deterministic";
      const effectiveJudgeMode: "off" | "live" = judgeEnabled ? "live" : "off";
      const parsedMaxJudge = maxJudgeRequests.trim()
        ? Math.max(1, Number(maxJudgeRequests))
        : null;
      if (effectiveJudgeMode === "live" && (!selectedProviderId || !effectiveJudgeModelId)) {
        throw new Error(
          isVi
            ? "Hãy chọn Provider và Model đã khám phá để AI chấm điểm."
            : "Select a provider and discovered model for AI Judge.",
        );
      }

      setErrorMsg(null);
      setEvalErrorMsg(null);

      // 1. Auto-link provider to project allowlist if user picked AI/Hybrid mode with an unlinked provider (R03)
      if (
        judgeEnabled &&
        selectedProvider &&
        !(allowlistQuery.data ?? []).some((a) => a.provider_profile_id === selectedProvider.id)
      ) {
        const { error: allowErr } = await apiClient.POST(
          "/api/v1/projects/{project_id}/provider-allowlist",
          {
            params: { path: { project_id: activeProjectId } },
            body: {
              provider_profile_id: selectedProvider.id,
              allowed_model_ids: effectiveJudgeModelId ? [effectiveJudgeModelId] : null,
            },
          },
        );
        if (allowErr) throw normalizeApiError(allowErr);
        void queryClient.invalidateQueries({ queryKey: ["project-allowlist", activeProjectId] });
      }

      // 2. Persist versioned EvaluatorProfile (H03: evalMode, rubricText, provider/model, runtime, limit, ack)
      const evalModeLabel =
        evalMode === "deterministic"
          ? "Rule-only"
          : evalMode === "ai"
            ? "AI Judge"
            : "Hybrid";
      const profileName = `${isVi ? "Kiểm thử nhanh" : "Quick Test"} · ${evalModeLabel}`;
      const evalConfig = buildWizardEvaluatorConfig({
        profileName,
        evalMode,
        rubricText,
        judgeRuntimeMode,
        providerProfileId: selectedProviderId || null,
        modelId: effectiveJudgeModelId || null,
        feeWarningAck: true,
        maxJudgeRequests: parsedMaxJudge,
      });

      const savedProfile = await apiFetch<{
        id: string;
        version_number: number;
        config_hash: string;
      }>(`/api/v1/projects/${activeProjectId}/evaluators`, {
        method: "POST",
        body: JSON.stringify({
          name: profileName,
          description: isVi
            ? `Cấu hình tự động (${evalModeLabel}, Judge: ${effectiveJudgeMode})`
            : `Auto-saved from Quick Test Wizard (${evalModeLabel}, Judge: ${effectiveJudgeMode})`,
          config: evalConfig,
        }),
      });

      // 3. Run Preflight against real API contract (never bypass preflight!)
      const preflightBody = buildPreflightBody([savedProfile.id]);
      const { data: preflight, error: pfErr } = await apiClient.POST(
        "/api/v1/projects/{project_id}/runs/preflight",
        {
          params: { path: { project_id: activeProjectId } },
          body: preflightBody,
        },
      );
      if (pfErr || !preflight) throw normalizeApiError(pfErr);
      setPreflightPreview(preflight);

      if (!preflight.can_create || !preflight.preflight_token) {
        const reasons = (preflight.blocking_issues ?? [])
          .map((iss) => `[${iss.code}] ${iss.message}`)
          .join(" · ");
        throw new Error(
          reasons ||
            (isVi
              ? "Preflight không đạt điều kiện tạo lần chạy. Hãy kiểm tra lại cảnh báo/lỗi."
              : "Preflight blocked run creation."),
        );
      }

      // 4. Create & auto-start Run with real preflight_token
      const { data: createdRun, error: createErr } = await apiClient.POST(
        "/api/v1/projects/{project_id}/runs",
        {
          params: { path: { project_id: activeProjectId } },
          body: {
            ...preflightBody,
            preflight_token: preflight.preflight_token,
            auto_start: true,
          },
        },
      );
      if (createErr || !createdRun) throw normalizeApiError(createErr);

      // 5. Verify run actually started (never toast "started" if still draft!)
      let finalStatus = createdRun.status;
      if (finalStatus === "draft") {
        const { data: startRes, error: startErr } = await apiClient.POST(
          "/api/v1/runs/{run_id}/start",
          { params: { path: { run_id: createdRun.id } } },
        );
        if (startErr || !startRes) throw normalizeApiError(startErr);
        finalStatus = startRes.run.status;
      }
      if (finalStatus === "draft") {
        throw new Error(
          isVi
            ? "Lần chạy được tạo nhưng chưa chuyển sang trạng thái chạy. Hãy kiểm tra worker."
            : "Run was created but did not transition out of draft.",
        );
      }

      return {
        runId: createdRun.id,
        runName: createdRun.name,
        evaluatorProfileId: savedProfile.id,
        evaluatorProfileVersion: savedProfile.version_number,
        evalMode,
        judgeEnabled,
        judgeMode: effectiveJudgeMode,
        judgeProviderProfileId: judgeEnabled ? selectedProviderId || null : null,
        judgeModelId: judgeEnabled ? effectiveJudgeModelId || null : null,
        feeWarningAck: judgeEnabled,
        maxJudgeRequests: judgeEnabled ? parsedMaxJudge : null,
      } satisfies ActiveWizardRunSession;
    },
    onSuccess: (session) => {
      setEvalErrorMsg(null);
      setEvalJobStatus("waiting_run");
      setActiveRun(session);
      void queryClient.invalidateQueries({ queryKey: ["runs", activeProjectId] });
      void queryClient.invalidateQueries({ queryKey: ["evaluator-profiles", activeProjectId] });
      pushToast({
        tone: "success",
        title: isVi ? "Đã bắt đầu chạy kiểm thử" : "Test run started",
        description: session.runName,
      });
    },
    onError: (err: unknown) => {
      const norm = normalizeApiError(err);
      setErrorMsg(`${norm.code}: ${norm.message}`);
    },
  });

  // Poll active run until terminal
  const activeRunDetailQuery = useQuery<RunDetailOut>({
    queryKey: ["wizard-run-detail", activeRun?.runId],
    enabled: Boolean(activeRun?.runId),
    refetchInterval: (q) => {
      const st = q.state.data?.status;
      return st && TERMINAL_RUN_STATES.has(st) ? false : 1500;
    },
    queryFn: async () => {
      const { data, error } = await apiClient.GET("/api/v1/runs/{run_id}", {
        params: { path: { run_id: activeRun!.runId } },
      });
      if (error || !data) throw normalizeApiError(error);
      return data;
    },
  });

  // Poll evaluation overview until worker completes the EvaluationJob
  const activeRunEvalQuery = useQuery<RunEvaluationOverview>({
    queryKey: ["run-evaluations", activeRun?.runId],
    enabled: Boolean(activeRun?.runId && TERMINAL_RUN_STATES.has(activeRunDetailQuery.data?.status ?? "")),
    refetchInterval: (q) => {
      const st = q.state.data?.latest_job?.status;
      return st === "completed" || st === "failed" ? false : 1500;
    },
    queryFn: () => apiFetch<RunEvaluationOverview>(`/api/v1/runs/${activeRun!.runId}/evaluations`),
  });

  useEffect(() => {
    const job = activeRunEvalQuery.data?.latest_job;
    const st = job?.status;
    if (job) {
      setEvalErrorMsg(job.error_message ?? null);
    }
    if (st === "completed" || st === "failed" || st === "running" || st === "queued") {
      setEvalJobStatus(st);
    }
  }, [activeRunEvalQuery.data?.latest_job]);

  if (!activeProjectId) {
    return (
      <div className="space-y-4" data-testid="quick-test-wizard">
        <PageHeader title={t.quickTestTitle} subtitle={t.quickTestSubtitle} />
        <ErrorBanner message={errorMsg} />
        <Card className="space-y-3 p-4">
          <h2 className="text-sm font-semibold">
            {isVi ? "Bắt đầu nhanh: Tạo hoặc chọn dự án" : "Quick start: Create or select a project"}
          </h2>
          <div className="flex flex-wrap items-end gap-2">
            <div className="min-w-[240px] flex-1">
              <FormField label={isVi ? "Tên dự án mới" : "New project name"} htmlFor="wiz-new-proj">
                <Input
                  id="wiz-new-proj"
                  data-testid="wiz-new-project-name"
                  value={newProjName}
                  onChange={(e) => setNewProjName(e.target.value)}
                  placeholder={isVi ? "Ví dụ: FoodGo UAT" : "e.g. FoodGo UAT"}
                />
              </FormField>
            </div>
            <Button
              size="sm"
              variant="accent"
              data-testid="wiz-create-project-btn"
              loading={createProjectMutation.isPending}
              onClick={() => createProjectMutation.mutate()}
            >
              <Plus className="h-3.5 w-3.5" aria-hidden="true" />
              {isVi ? "Tạo và chọn dự án" : "Create and select"}
            </Button>
            <Button size="sm" variant="secondary" onClick={() => setActiveSection("projects")}>
              {t.navProjects}
            </Button>
          </div>
        </Card>
        <EmptyState
          title={isVi ? "Hoặc chọn dự án có sẵn ở thanh bên trái" : "Or pick an existing project in the sidebar"}
          description={
            isVi
              ? "Sau khi chọn dự án, bạn có thể kết nối chatbot, tải file Excel và chạy kiểm thử ngay tại đây."
              : "Once a project is active, you can connect a chatbot, upload Excel, and run tests here."
          }
        />
      </div>
    );
  }

  const selectedTargetObj = (targetsQuery.data ?? []).find((x) => x.id === selectedTargetId);
  const selectedTargetVerObj = (targetVersionsQuery.data ?? []).find(
    (v) => v.id === effectiveTargetVersionId,
  );
  const selectedDatasetObj = (datasetsQuery.data ?? []).find((x) => x.id === selectedDatasetId);
  const selectedDatasetVerObj = publishedDatasetVersions.find(
    (v) => v.id === effectiveDatasetVersionId,
  );

  // Strict sequential completion gates: finish step N before unlocking step N+1
  const step1Done = Boolean(effectiveTargetVersionId);
  const step2Done = step1Done && Boolean(effectiveDatasetVersionId);
  const step3Done =
    step2Done &&
    (evalMode === "deterministic" || (Boolean(selectedProviderId) && Boolean(effectiveJudgeModelId)));

  const canEnterStep = (targetStep: 1 | 2 | 3 | 4): boolean => {
    if (targetStep === 1) return true;
    if (targetStep === 2) return step1Done;
    if (targetStep === 3) return step2Done;
    return step3Done;
  };

  const resolveStepStatus = (id: 1 | 2 | 3 | 4): StepItem["status"] => {
    if (step === id) return "current";
    if (!canEnterStep(id)) return "locked";
    if (id === 1 && step1Done) return "completed";
    if (id === 2 && step2Done) return "completed";
    if (id === 3 && step3Done && step > 3) return "completed";
    return "upcoming";
  };

  const evalModeSummary =
    evalMode === "deterministic"
      ? t.evalModeDeterministic
      : evalMode === "ai"
        ? `${t.evalModeAi}${effectiveJudgeModelId ? ` · ${effectiveJudgeModelId}` : ""}`
        : `${t.evalModeHybrid}${effectiveJudgeModelId ? ` · ${effectiveJudgeModelId}` : ""}`;

  const wizardSteps: StepItem[] = [
    {
      id: 1,
      testId: "wizard-step-1",
      title: isVi ? "Chọn chatbot" : "Select chatbot",
      description: isVi ? "Chọn hoặc tạo nhanh chatbot" : "Pick or create a chatbot",
      summary:
        step1Done && selectedTargetObj
          ? `${selectedTargetObj.name}${selectedTargetVerObj ? ` · v${selectedTargetVerObj.version_number}` : ""}`
          : undefined,
      status: resolveStepStatus(1),
    },
    {
      id: 2,
      testId: "wizard-step-2",
      title: isVi ? "Bộ dữ liệu" : "Dataset",
      description: step1Done
        ? isVi
          ? "Chọn bản xuất bản hoặc tải Excel"
          : "Pick published dataset or upload"
        : isVi
          ? "Hoàn thành bước 1 trước"
          : "Complete step 1 first",
      summary:
        step2Done && selectedDatasetObj
          ? `${selectedDatasetObj.name}${selectedDatasetVerObj ? ` · v${selectedDatasetVerObj.version_number}` : ""}`
          : undefined,
      status: resolveStepStatus(2),
    },
    {
      id: 3,
      testId: "wizard-step-3",
      title: isVi ? "Cách chấm điểm" : "Evaluation",
      description: step2Done
        ? isVi
          ? "Quy tắc tự động hoặc AI giám khảo"
          : "Rules or AI judge"
        : isVi
          ? "Hoàn thành bước 2 trước"
          : "Complete step 2 first",
      summary: step > 3 || (step === 3 && step3Done) ? evalModeSummary : undefined,
      status: resolveStepStatus(3),
    },
    {
      id: 4,
      testId: "wizard-step-4",
      title: isVi ? "Rà soát và chạy" : "Review and run",
      description: step3Done
        ? isVi
          ? "Kiểm tra và bắt đầu chạy"
          : "Review and start run"
        : isVi
          ? "Hoàn thành bước 3 trước"
          : "Complete step 3 first",
      summary: activeRun ? activeRun.runName : undefined,
      status: resolveStepStatus(4),
    },
  ];

  const handleStepSelect = (nextId: string | number) => {
    const num = Number(nextId) as 1 | 2 | 3 | 4;
    if (canEnterStep(num)) {
      setStep(num);
    }
  };

  const activeRunDetail = activeRunDetailQuery.data;
  const activeRunTerminal = Boolean(
    activeRunDetail?.status && TERMINAL_RUN_STATES.has(activeRunDetail.status),
  );

  return (
    <div className="space-y-4" data-testid="quick-test-wizard">
      <PageHeader title={t.quickTestTitle} subtitle={t.quickTestSubtitle} />

      <ErrorBanner message={errorMsg} />

      {/* Mobile / tablet horizontal progress steps */}
      <div className="lg:hidden">
        <Card className="p-3.5">
          <StepIndicator
            orientation="horizontal"
            showProgressBar
            progressLabel={isVi ? `Bước ${step} / 4` : `Step ${step} of 4`}
            steps={wizardSteps}
            onStepClick={handleStepSelect}
          />
        </Card>
      </div>

      {/* Desktop 2-column layout: Left vertical StepIndicator + Right focused step form */}
      <div className="grid grid-cols-1 items-start gap-5 lg:grid-cols-[272px_minmax(0,1fr)]">
        <Card className="hidden p-4 lg:sticky lg:top-4 lg:block">
          <StepIndicator
            orientation="vertical"
            showProgressBar
            progressLabel={isVi ? `Bước ${step} / 4` : `Step ${step} of 4`}
            steps={wizardSteps}
            onStepClick={handleStepSelect}
          />
        </Card>

        <div className="min-w-0 space-y-4">
      {/* Step 1: Select or Quick-Create Chatbot / Target */}
      {step === 1 && (
        <Card className="space-y-4 p-5">
          <div className="flex flex-wrap items-start justify-between gap-2 border-b border-[var(--ve-border-subtle)] pb-3">
            <div>
              <div className="flex items-center gap-2">
                <SemanticBadge tone="neutral" variant="soft">
                  {isVi ? "Bước 1 / 4" : "Step 1 / 4"}
                </SemanticBadge>
                <h2 className="text-sm font-semibold text-[var(--ve-text-primary)]">
                  {isVi ? "Chọn chatbot cần kiểm thử" : "Select chatbot to test"}
                </h2>
              </div>
              <p className="mt-1 text-xs text-[var(--ve-text-muted)]">
                {isVi
                  ? "Chọn chatbot và phiên bản đã cấu hình, hoặc tạo nhanh ngay bên dưới để chuyển sang bước 2."
                  : "Select a configured chatbot and version, or quick-create one to unlock step 2."}
              </p>
            </div>
            <div className="flex items-center gap-2">
              <Button
                size="sm"
                variant="secondary"
                data-testid="wiz-toggle-create-target"
                onClick={() => setShowCreateTarget((v) => !v)}
              >
                <Plus className="h-3.5 w-3.5" aria-hidden="true" />
                {isVi ? "Tạo chatbot nhanh" : "Quick create target"}
              </Button>
              <Button size="sm" variant="ghost" onClick={() => setActiveSection("targets")}>
                {isVi ? "Quản lý Targets" : "Manage targets"}
              </Button>
            </div>
          </div>

          {showCreateTarget && (
            <div
              data-testid="wiz-inline-target-form"
              className="space-y-3 rounded-md border border-[var(--ve-border-default)] bg-[var(--ve-bg-subtle)] p-3"
            >
              <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
                <FormField label={isVi ? "Tên chatbot" : "Target name"} htmlFor="wiz-new-tgt-name">
                  <Input
                    id="wiz-new-tgt-name"
                    data-testid="wiz-new-target-name"
                    value={newTargetName}
                    onChange={(e) => setNewTargetName(e.target.value)}
                    placeholder={isVi ? "Ví dụ: FoodGo Mock Chatbot" : "e.g. FoodGo Mock Chatbot"}
                  />
                </FormField>
                <FormField label={isVi ? "Loại kết nối" : "Adapter"} htmlFor="wiz-new-tgt-adapter">
                  <Select
                    id="wiz-new-tgt-adapter"
                    data-testid="wiz-new-target-adapter"
                    className="w-full"
                    value={newTargetAdapter}
                    onChange={(e) =>
                      setNewTargetAdapter(e.target.value as "rest" | "langflow")
                    }
                  >
                    <option value="rest">REST API</option>
                    <option value="langflow">Langflow</option>
                  </Select>
                </FormField>
                <FormField label="Endpoint URL" htmlFor="wiz-new-tgt-url">
                  <Input
                    id="wiz-new-tgt-url"
                    data-testid="wiz-new-target-url"
                    mono
                    value={newTargetUrl}
                    onChange={(e) => setNewTargetUrl(e.target.value)}
                    placeholder={newTargetAdapter === "langflow"
                      ? "http://host.docker.internal:7860/api/v1/run/…"
                      : "http://host.docker.internal:8000/chat"}
                  />
                </FormField>
              </div>
              <div className="flex justify-end gap-2">
                <Button size="sm" variant="ghost" onClick={() => setShowCreateTarget(false)}>
                  {t.cancel}
                </Button>
                <Button
                  size="sm"
                  variant="primary"
                  data-testid="wiz-submit-create-target"
                  loading={createTargetMutation.isPending}
                  onClick={() => createTargetMutation.mutate()}
                >
                  {isVi ? "Lưu chatbot và chọn ngay" : "Save and select"}
                </Button>
              </div>
            </div>
          )}

          <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
            <FormField label={isVi ? "Chatbot / Target" : "Chatbot / Target"} htmlFor="wiz-target">
              <Select
                id="wiz-target"
                data-testid="wiz-target-select"
                className="w-full"
                value={selectedTargetId}
                onChange={(e) => {
                  setSelectedTargetId(e.target.value);
                  setSelectedTargetVersionId("");
                }}
              >
                <option value="">
                  {isVi ? "-- Chọn Target đã cấu hình --" : "-- Select configured target --"}
                </option>
                {(targetsQuery.data ?? []).map((tgt) => (
                  <option key={tgt.id} value={tgt.id}>
                    {tgt.name} ({tgt.adapter_type} · {tgt.environment})
                  </option>
                ))}
              </Select>
            </FormField>
            <FormField label={isVi ? "Phiên bản Target" : "Target version"} htmlFor="wiz-target-ver">
              <Select
                id="wiz-target-ver"
                data-testid="wiz-target-version-select"
                className="w-full"
                value={effectiveTargetVersionId}
                onChange={(e) => setSelectedTargetVersionId(e.target.value)}
                disabled={!selectedTargetId}
              >
                {(targetVersionsQuery.data ?? []).map((v) => (
                  <option key={v.id} value={v.id}>
                    v{v.version_number}
                  </option>
                ))}
              </Select>
            </FormField>
          </div>
          <div className="flex items-center justify-end border-t border-[var(--ve-border-subtle)] pt-3">
            <Button
              size="sm"
              variant="primary"
              data-testid="wiz-next-step-2"
              disabled={!step1Done}
              onClick={() => setStep(2)}
            >
              {isVi ? "Tiếp theo: Chọn bộ dữ liệu" : "Next: Select dataset"}
              <ArrowRight className="ml-1 h-3.5 w-3.5" aria-hidden="true" />
            </Button>
          </div>
        </Card>
      )}

      {/* Step 2: Select Published Dataset OR Upload & Publish Excel Inline */}
      {step === 2 && (
        <Card className="space-y-4 p-5">
          <div className="flex flex-wrap items-start justify-between gap-2 border-b border-[var(--ve-border-subtle)] pb-3">
            <div>
              <div className="flex items-center gap-2">
                <SemanticBadge tone="neutral" variant="soft">
                  {isVi ? "Bước 2 / 4" : "Step 2 / 4"}
                </SemanticBadge>
                <h2 className="text-sm font-semibold text-[var(--ve-text-primary)]">
                  {isVi
                    ? "Chọn hoặc tải bộ dữ liệu kiểm thử"
                    : "Select or upload test dataset"}
                </h2>
              </div>
              <p className="mt-1 text-xs text-[var(--ve-text-muted)]">
                {isVi
                  ? "Chọn phiên bản bộ dữ liệu đã xuất bản hoặc tải trực tiếp tệp Excel (.xlsx) để mở khóa bước 3."
                  : "Pick a published dataset version or upload an Excel (.xlsx) workbook to unlock step 3."}
              </p>
            </div>
            <Button size="sm" variant="ghost" onClick={() => setActiveSection("datasets")}>
              {isVi ? "Mở mục Datasets đầy đủ" : "Open full Datasets"}
            </Button>
          </div>

          <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
            <FormField label={isVi ? "Bộ dữ liệu có sẵn" : "Existing dataset"} htmlFor="wiz-ds">
              <Select
                id="wiz-ds"
                data-testid="wiz-dataset-select"
                className="w-full"
                value={selectedDatasetId}
                onChange={(e) => {
                  setSelectedDatasetId(e.target.value);
                  setSelectedDatasetVersionId("");
                }}
              >
                <option value="">
                  {isVi ? "-- Chọn Dataset --" : "-- Select dataset --"}
                </option>
                {(datasetsQuery.data ?? []).map((ds) => (
                  <option key={ds.id} value={ds.id}>
                    {ds.name}
                  </option>
                ))}
              </Select>
            </FormField>
            <FormField
              label={isVi ? "Phiên bản đã Publish" : "Published version"}
              htmlFor="wiz-ds-ver"
            >
              <Select
                id="wiz-ds-ver"
                data-testid="wiz-dataset-version-select"
                className="w-full"
                value={effectiveDatasetVersionId}
                onChange={(e) => setSelectedDatasetVersionId(e.target.value)}
                disabled={!selectedDatasetId}
              >
                {publishedDatasetVersions.length === 0 ? (
                  <option value="">
                    {isVi
                      ? "Chưa có bản Publish (hãy tải lên bên dưới hoặc Publish ở mục Datasets)"
                      : "No published version yet"}
                  </option>
                ) : (
                  publishedDatasetVersions.map((v) => (
                    <option key={v.id} value={v.id}>
                      v{v.version_number} ({v.case_count} cases)
                    </option>
                  ))
                )}
              </Select>
            </FormField>
          </div>

          {/* Inline Excel Upload -> Auto-detect -> Preview -> Save & Publish */}
          <div className="space-y-2.5 rounded-md border border-[var(--ve-border-subtle)] bg-[var(--ve-bg-subtle)] p-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="text-xs font-medium text-[var(--ve-text-primary)]">
                {isVi
                  ? "Hoặc tải workbook Excel mới (.xlsx) trực tiếp tại đây"
                  : "Or upload a new Excel workbook (.xlsx) directly"}
              </span>
              <label className="inline-flex cursor-pointer items-center gap-1.5 rounded-md border border-[var(--ve-border-default)] bg-[var(--ve-bg-elevated)] px-3 py-1.5 text-xs font-medium hover:bg-[var(--ve-bg-muted)]">
                <Upload className="h-3.5 w-3.5" aria-hidden="true" />
                <span>
                  {uploadFilename || (isVi ? "Chọn tệp .xlsx..." : "Choose .xlsx file...")}
                </span>
                <input
                  type="file"
                  accept=".xlsx"
                  data-testid="wiz-xlsx-upload"
                  className="sr-only"
                  onChange={(e) => {
                    const f = e.target.files?.[0];
                    if (f) inspectAndPreviewWorkbookMutation.mutate(f);
                  }}
                />
              </label>
            </div>

            {inspectAndPreviewWorkbookMutation.isPending && (
              <p className="text-xs text-[var(--ve-text-muted)]">
                {isVi ? "Đang đọc và tự động nhận diện workbook..." : "Inspecting workbook..."}
              </p>
            )}

            {uploadPreview && (
              <div className="space-y-2" data-testid="wiz-upload-preview">
                <div className="flex flex-wrap items-center gap-2">
                  <SemanticBadge tone="pass" variant="soft" className="tabular-nums">
                    {uploadPreview.conversation_count}{" "}
                    {isVi ? "hội thoại" : "conversations"}
                  </SemanticBadge>
                  <SemanticBadge tone="neutral" variant="soft" className="tabular-nums">
                    {uploadPreview.total_rows} {isVi ? "lượt" : "turns"}
                  </SemanticBadge>
                  <SemanticBadge
                    tone={uploadPreview.blocking_issue_count === 0 ? "pass" : "fail"}
                    variant="soft"
                    className="tabular-nums"
                  >
                    {uploadPreview.blocking_issue_count} blocking
                  </SemanticBadge>
                  <Button
                    size="sm"
                    variant="accent"
                    data-testid="wiz-upload-publish-btn"
                    loading={commitAndPublishWorkbookMutation.isPending}
                    disabled={uploadPreview.blocking_issue_count > 0}
                    onClick={() => commitAndPublishWorkbookMutation.mutate()}
                  >
                    <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />
                    {isVi ? "Lưu & Xuất bản Snapshot" : "Save & Publish Snapshot"}
                  </Button>
                </div>
                {(uploadPreview.compiled_conversations ?? []).slice(0, 2).map((conv) => (
                  <div
                    key={conv.conversation_key}
                    className="rounded border border-[var(--ve-border-subtle)] bg-[var(--ve-bg-elevated)] px-2.5 py-1.5 text-[11px]"
                  >
                    <div className="font-mono font-semibold text-[var(--ve-text-primary)]">
                      {conv.conversation_key} ({(conv.turns ?? []).length} turns)
                    </div>
                    {conv.turns?.[0] && (
                      <div className="mt-0.5 truncate text-[var(--ve-text-secondary)]">
                        Input: {String((conv.turns[0].input_payload as Record<string, unknown>)?.text ?? "")}
                        {conv.turns[0].expected_behavior
                          ? ` · Expected: ${conv.turns[0].expected_behavior}`
                          : ""}
                      </div>
                    )}
                  </div>
                ))}
              </div>
            )}
          </div>

          <div className="flex items-center justify-between border-t border-[var(--ve-border-subtle)] pt-3">
            <Button size="sm" variant="secondary" onClick={() => setStep(1)}>
              <ArrowLeft className="mr-1 h-3.5 w-3.5" aria-hidden="true" />
              {isVi ? "Quay lại" : "Back"}
            </Button>
            <Button
              size="sm"
              variant="primary"
              data-testid="wiz-next-step-3"
              disabled={!step2Done}
              onClick={() => setStep(3)}
            >
              {isVi ? "Tiếp theo: Cách chấm điểm" : "Next: Evaluation"}
              <ArrowRight className="ml-1 h-3.5 w-3.5" aria-hidden="true" />
            </Button>
          </div>
        </Card>
      )}

      {/* Step 3: No-code Evaluation Mode (H02 & H03) */}
      {step === 3 && (
        <Card className="space-y-4 p-5">
          <div className="flex flex-wrap items-start justify-between gap-2 border-b border-[var(--ve-border-subtle)] pb-3">
            <div>
              <div className="flex items-center gap-2">
                <SemanticBadge tone="neutral" variant="soft">
                  {isVi ? "Bước 3 / 4" : "Step 3 / 4"}
                </SemanticBadge>
                <h2 className="text-sm font-semibold text-[var(--ve-text-primary)]">
                  {isVi ? "Chọn cách chấm điểm tự động" : "Choose evaluation mode"}
                </h2>
              </div>
              <p className="mt-1 text-xs text-[var(--ve-text-muted)]">
                {isVi
                  ? "Chọn phương thức chấm điểm phù hợp. Nếu bật AI giám khảo, hãy chọn nhà cung cấp và mô hình trước khi sang bước 4."
                  : "Pick an evaluation mode. If AI judge is enabled, select a provider and model to unlock step 4."}
              </p>
            </div>
            <Button size="sm" variant="ghost" onClick={() => setActiveSection("providers")}>
              {isVi ? "Quản lý Shared Providers" : "Manage providers"}
            </Button>
          </div>
          <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-3">
            {(
              [
                {
                  id: "deterministic",
                  icon: ListChecks,
                  title: t.evalModeDeterministic,
                  desc: isVi
                    ? "Chấm theo quy tắc tất định (tắt AI Judge)."
                    : "Deterministic rules only (AI judge off).",
                },
                {
                  id: "ai",
                  icon: Sparkles,
                  title: t.evalModeAi,
                  desc: isVi
                    ? "Dùng AI giám khảo so sánh phản hồi với kỳ vọng."
                    : "Use AI judge against expected behavior.",
                },
                {
                  id: "hybrid",
                  icon: Scale,
                  title: t.evalModeHybrid,
                  desc: isVi
                    ? "Chạy quy tắc bắt buộc trước, kết hợp AI chấm ngữ nghĩa."
                    : "Run mandatory rules first, combined with semantic AI judge.",
                },
              ] as const
            ).map((opt) => {
              const ModeIcon = opt.icon;
              const isSelected = evalMode === opt.id;
              return (
                <button
                  key={opt.id}
                  type="button"
                  data-testid={`wizard-eval-${opt.id}`}
                  onClick={() => setEvalMode(opt.id)}
                  className={`flex cursor-pointer items-start gap-2.5 rounded-xl border p-3 text-left transition-colors ${
                    isSelected
                      ? "border-[var(--ve-text-primary)] bg-[var(--ve-bg-muted)]/70 ring-1 ring-[var(--ve-text-primary)]"
                      : "border-[var(--ve-border-default)] bg-[var(--ve-bg-elevated)] hover:border-[var(--ve-border-strong)] hover:bg-[var(--ve-bg-subtle)]"
                  }`}
                >
                  <ModeIcon
                    strokeWidth={1.75}
                    className={`mt-0.5 h-4 w-4 shrink-0 ${
                      isSelected ? "text-[var(--ve-text-primary)]" : "text-[var(--ve-text-muted)]"
                    }`}
                    aria-hidden="true"
                  />
                  <div className="min-w-0">
                    <div className="text-xs font-semibold text-[var(--ve-text-primary)]">
                      {opt.title}
                    </div>
                    <p className="mt-1 text-[11px] leading-relaxed text-[var(--ve-text-muted)]">
                      {opt.desc}
                    </p>
                  </div>
                </button>
              );
            })}
          </div>

          {(evalMode === "ai" || evalMode === "hybrid") && (
            <div className="space-y-3 rounded-xl border border-[var(--ve-border-subtle)] bg-[var(--ve-bg-subtle)] p-3.5">
              <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
                <FormField label={isVi ? "Nhà cung cấp AI" : "Judge provider"} htmlFor="wiz-prov">
                  <Select
                    id="wiz-prov"
                    data-testid="wiz-provider-select"
                    className="w-full"
                    value={selectedProviderId}
                    onChange={(e) => {
                      setSelectedProviderId(e.target.value);
                      setSelectedModelId("");
                    }}
                  >
                    <option value="">
                      {isVi ? "-- Chọn nhà cung cấp --" : "-- Select provider --"}
                    </option>
                    {enabledProviders.map((p) => (
                      <option key={p.id} value={p.id}>
                        {p.name} ({p.provider_type})
                      </option>
                    ))}
                  </Select>
                </FormField>

                <FormField
                  label={isVi ? "Mô hình chấm điểm" : "Discovered model"}
                  htmlFor="wiz-model"
                >
                  <div className="flex items-center gap-1.5">
                    <Select
                      id="wiz-model"
                      data-testid="wiz-model-select"
                      className="w-full"
                      value={effectiveJudgeModelId}
                      onChange={(e) => setSelectedModelId(e.target.value)}
                      disabled={!selectedProviderId || eligibleModels.length === 0}
                    >
                      {eligibleModels.length === 0 ? (
                        <option value="">
                          {selectedProviderId
                            ? isVi
                              ? "Chưa có mô hình phù hợp"
                              : "No eligible models"
                            : isVi
                              ? "Chọn nhà cung cấp trước"
                              : "Select provider first"}
                        </option>
                      ) : (
                        eligibleModels.map((m) => (
                          <option key={m} value={m}>
                            {m}
                          </option>
                        ))
                      )}
                    </Select>
                    {selectedProviderId && (
                      <Button
                        size="sm"
                        variant="secondary"
                        data-testid="wiz-refresh-models"
                        aria-label={t.refreshModels}
                        loading={refreshProviderModelsMutation.isPending}
                        onClick={() => refreshProviderModelsMutation.mutate(selectedProviderId)}
                      >
                        <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
                      </Button>
                    )}
                  </div>
                </FormField>
              </div>

              <FormField
                label={isVi ? "Tiêu chí chấm điểm" : "Evaluation rubric"}
                htmlFor="wiz-rubric"
              >
                <Textarea
                  id="wiz-rubric"
                  data-testid="wiz-rubric-input"
                  rows={2}
                  value={rubricText}
                  onChange={(e) => setRubricText(e.target.value)}
                />
              </FormField>

              <div className="rounded-lg border border-[var(--ve-border-subtle)] bg-[var(--ve-bg-elevated)]">
                <button
                  type="button"
                  onClick={() => setShowEvalAdvanced((v) => !v)}
                  className="flex w-full cursor-pointer items-center justify-between px-3 py-2 text-xs font-medium text-[var(--ve-text-secondary)] hover:text-[var(--ve-text-primary)]"
                >
                  <span className="flex items-center gap-1.5">
                    <SlidersHorizontal className="h-3.5 w-3.5 text-[var(--ve-text-muted)]" aria-hidden="true" />
                    {isVi ? "Cài đặt nâng cao" : "Advanced settings"}
                  </span>
                  {showEvalAdvanced ? (
                    <ChevronUp className="h-3.5 w-3.5 text-[var(--ve-text-muted)]" aria-hidden="true" />
                  ) : (
                    <ChevronDown className="h-3.5 w-3.5 text-[var(--ve-text-muted)]" aria-hidden="true" />
                  )}
                </button>
                {showEvalAdvanced && (
                  <div className="border-t border-[var(--ve-border-subtle)] p-3">
                    <FormField
                      label={
                        isVi
                          ? "Giới hạn lượt gọi AI Judge (tùy chọn)"
                          : "Max AI judge requests (optional)"
                      }
                      htmlFor="wiz-jmax"
                    >
                      <Input
                        id="wiz-jmax"
                        data-testid="wiz-max-judge-requests"
                        type="number"
                        min={1}
                        max={500}
                        placeholder={t.qcJudgeAutoLimit}
                        value={maxJudgeRequests}
                        onChange={(e) => setMaxJudgeRequests(e.target.value)}
                      />
                    </FormField>
                  </div>
                )}
              </div>

              {selectedProviderId && providerCatalogQuery.isError && (
                <p
                  data-testid="wiz-model-error-hint"
                  className="text-[11px] text-[var(--ve-danger-text)]"
                >
                  {isVi
                    ? "Không tải được danh mục mô hình từ nhà cung cấp. Hãy thử làm mới lại."
                    : "Failed to load model catalog from provider. Try refreshing."}
                </p>
              )}

              {selectedProviderId && providerCatalogQuery.data?.is_stale && (
                <p
                  data-testid="wiz-catalog-stale-hint"
                  className="text-[11px] text-[var(--ve-text-muted)]"
                >
                  {t.providerCatalogStaleHint}
                </p>
              )}

              {selectedProviderId &&
                !providerCatalogQuery.isLoading &&
                !providerCatalogQuery.isError &&
                !providerCatalogQuery.data?.is_stale &&
                eligibleModels.length === 0 && (
                  <p
                    data-testid="wiz-no-eligible-models-hint"
                    className="text-[11px] text-[var(--ve-text-muted)]"
                  >
                    {isVi
                      ? "Không có mô hình nào đạt điều kiện làm Judge (judge_eligible) trong danh sách được phép của dự án."
                      : "No judge-eligible models match this project's allowlist."}
                  </p>
                )}
            </div>
          )}

          <div className="flex items-center justify-between border-t border-[var(--ve-border-subtle)] pt-3">
            <Button size="sm" variant="secondary" onClick={() => setStep(2)}>
              <ArrowLeft className="mr-1 h-3.5 w-3.5" aria-hidden="true" />
              {isVi ? "Quay lại" : "Back"}
            </Button>
            <Button
              size="sm"
              variant="primary"
              data-testid="wiz-next-step-4"
              disabled={!step3Done}
              onClick={() => setStep(4)}
            >
              {isVi ? "Tiếp theo: Rà soát và chạy" : "Next: Review and run"}
              <ArrowRight className="ml-1 h-3.5 w-3.5" aria-hidden="true" />
            </Button>
          </div>
        </Card>
      )}

      {/* Step 4: Review, Preflight, Run & Live Evaluation Lifecycle */}
      {step === 4 && (
        <Card className="space-y-4 p-5">
          <div className="border-b border-[var(--ve-border-subtle)] pb-3">
            <div className="flex items-center gap-2">
              <SemanticBadge tone="neutral" variant="soft">
                {isVi ? "Bước 4 / 4" : "Step 4 / 4"}
              </SemanticBadge>
              <h2 className="text-sm font-semibold text-[var(--ve-text-primary)]">
                {isVi ? "Rà soát cấu hình và bắt đầu chạy" : "Review and start run"}
              </h2>
            </div>
            <p className="mt-1 text-xs text-[var(--ve-text-muted)]">{t.qcLiveCostNotice}</p>
          </div>

          {/* Recap summary of Steps 1-3 */}
          <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-3">
            <div className="rounded-xl border border-[var(--ve-border-subtle)] bg-[var(--ve-bg-subtle)]/70 p-3">
              <div className="flex items-center justify-between text-[11px] text-[var(--ve-text-muted)]">
                <span>{isVi ? "1. Chatbot" : "1. Chatbot"}</span>
                <button
                  type="button"
                  onClick={() => setStep(1)}
                  className="cursor-pointer font-medium text-[var(--ve-text-secondary)] hover:text-[var(--ve-text-primary)] hover:underline"
                >
                  {isVi ? "Sửa" : "Edit"}
                </button>
              </div>
              <div className="mt-1 truncate text-xs font-semibold text-[var(--ve-text-primary)]">
                {selectedTargetObj?.name ?? "—"}
              </div>
              <div className="mt-0.5 text-[11px] text-[var(--ve-text-secondary)]">
                {selectedTargetVerObj ? `v${selectedTargetVerObj.version_number}` : "—"}
              </div>
            </div>

            <div className="rounded-xl border border-[var(--ve-border-subtle)] bg-[var(--ve-bg-subtle)]/70 p-3">
              <div className="flex items-center justify-between text-[11px] text-[var(--ve-text-muted)]">
                <span>{isVi ? "2. Bộ dữ liệu" : "2. Dataset"}</span>
                <button
                  type="button"
                  onClick={() => setStep(2)}
                  className="cursor-pointer font-medium text-[var(--ve-text-secondary)] hover:text-[var(--ve-text-primary)] hover:underline"
                >
                  {isVi ? "Sửa" : "Edit"}
                </button>
              </div>
              <div className="mt-1 truncate text-xs font-semibold text-[var(--ve-text-primary)]">
                {selectedDatasetObj?.name ?? "—"}
              </div>
              <div className="mt-0.5 text-[11px] text-[var(--ve-text-secondary)]">
                {selectedDatasetVerObj
                  ? `v${selectedDatasetVerObj.version_number} · ${selectedDatasetVerObj.case_count} cases`
                  : "—"}
              </div>
            </div>

            <div className="rounded-xl border border-[var(--ve-border-subtle)] bg-[var(--ve-bg-subtle)]/70 p-3">
              <div className="flex items-center justify-between text-[11px] text-[var(--ve-text-muted)]">
                <span>{isVi ? "3. Cách chấm điểm" : "3. Evaluation"}</span>
                <button
                  type="button"
                  onClick={() => setStep(3)}
                  className="cursor-pointer font-medium text-[var(--ve-text-secondary)] hover:text-[var(--ve-text-primary)] hover:underline"
                >
                  {isVi ? "Sửa" : "Edit"}
                </button>
              </div>
              <div className="mt-1 truncate text-xs font-semibold text-[var(--ve-text-primary)]">
                {evalMode === "deterministic"
                  ? t.evalModeDeterministic
                  : evalMode === "ai"
                    ? t.evalModeAi
                    : t.evalModeHybrid}
              </div>
              <div className="mt-0.5 truncate text-[11px] text-[var(--ve-text-secondary)]">
                {evalMode === "deterministic"
                  ? isVi
                    ? "AI giám khảo: Tắt"
                    : "AI judge: Off"
                  : effectiveJudgeModelId || "—"}
              </div>
            </div>
          </div>

          <FormField label={isVi ? "Tên lần chạy (tùy chọn)" : "Run name (optional)"} htmlFor="wiz-run-name">
            <Input
              id="wiz-run-name"
              data-testid="wiz-run-name-input"
              value={runName}
              onChange={(e) => setRunName(e.target.value)}
              placeholder={isVi ? "Ví dụ: FoodGo UAT 40 ca" : "e.g. FoodGo UAT 40 cases"}
            />
          </FormField>

          <div className="rounded-xl border border-[var(--ve-border-subtle)] bg-[var(--ve-bg-elevated)]">
            <button
              type="button"
              onClick={() => setShowRunAdvanced((v) => !v)}
              className="flex w-full cursor-pointer items-center justify-between px-3 py-2 text-xs font-medium text-[var(--ve-text-secondary)] hover:text-[var(--ve-text-primary)]"
            >
              <span className="flex items-center gap-1.5">
                <SlidersHorizontal className="h-3.5 w-3.5 text-[var(--ve-text-muted)]" aria-hidden="true" />
                {isVi ? "Cài đặt nâng cao" : "Advanced settings"}
              </span>
              {showRunAdvanced ? (
                <ChevronUp className="h-3.5 w-3.5 text-[var(--ve-text-muted)]" aria-hidden="true" />
              ) : (
                <ChevronDown className="h-3.5 w-3.5 text-[var(--ve-text-muted)]" aria-hidden="true" />
              )}
            </button>
            {showRunAdvanced && (
              <div className="border-t border-[var(--ve-border-subtle)] p-3">
                <FormField
                  label={
                    isVi
                      ? "Giới hạn số lượt gọi Target (tùy chọn)"
                      : "Max target requests (optional)"
                  }
                  htmlFor="wiz-max-req"
                >
                  <Input
                    id="wiz-max-req"
                    type="number"
                    min={1}
                    max={10000}
                    placeholder={isVi ? "Mặc định chạy hết bộ test" : "Default: full dataset"}
                    value={maxRunRequests}
                    onChange={(e) => setMaxRunRequests(e.target.value)}
                  />
                </FormField>
              </div>
            )}
          </div>

          {preflightPreview && (
            <div
              data-testid="wiz-preflight-summary"
              className="space-y-2 rounded-md border border-[var(--ve-border-default)] bg-[var(--ve-bg-subtle)] p-3 text-xs"
            >
              <div className="flex flex-wrap items-center gap-2">
                <SemanticBadge tone={preflightPreview.can_create ? "pass" : "fail"} variant="soft">
                  {preflightPreview.can_create
                    ? isVi
                      ? "Preflight đạt"
                      : "Preflight passed"
                    : isVi
                      ? "Preflight bị chặn"
                      : "Preflight blocked"}
                </SemanticBadge>
                <span className="font-mono tabular-nums text-[var(--ve-text-secondary)]">
                  {preflightPreview.expanded_cases} {isVi ? "ca" : "cases"} ·{" "}
                  {preflightPreview.planned_turns} {isVi ? "lượt" : "turns"} ·{" "}
                  {preflightPreview.cost_classification === "unknown"
                    ? isVi
                      ? `Chưa rõ chi phí (tối đa ${preflightPreview.effective_max_requests} yêu cầu)`
                      : `Unknown cost (max ${preflightPreview.effective_max_requests} requests)`
                    : preflightPreview.cost_classification}
                </span>
              </div>
              {(preflightPreview.warnings ?? []).length > 0 && (
                <div className="space-y-1">
                  {(preflightPreview.warnings ?? []).map((w, idx) => {
                    const isUnknownCost = w.code === "UNKNOWN_COST_NO_HARD_MONETARY_CAP";
                    const dynamicCap =
                      preflightPreview.effective_max_requests ??
                      Number(w.message.match(/(\d+)\s+requests?/i)?.[1] ?? 0);
                    const primaryMsg = isUnknownCost
                      ? isVi
                        ? `Chưa xác định được chi phí từ chatbot. Lượt chạy này được giới hạn tối đa ${dynamicCap} yêu cầu.`
                        : `Chatbot monetary cost is unknown. This run is capped at ${dynamicCap} requests.`
                      : w.message;
                    return (
                      <div
                        key={idx}
                        className="rounded-md border border-[var(--ve-border-subtle)] bg-[var(--ve-bg-elevated)] px-2.5 py-1.5 text-[11px]"
                      >
                        <div
                          data-testid="wiz-preflight-warning-primary"
                          className="text-[var(--ve-warning-text)]"
                        >
                          {primaryMsg}
                        </div>
                        <details className="text-[10px] text-[var(--ve-text-muted)]">
                          <summary className="cursor-pointer select-none">
                            {isVi ? "Chi tiết kỹ thuật" : "Technical diagnostic"}
                          </summary>
                          <div className="mt-1 font-mono">
                            [{w.code}] {w.message}
                          </div>
                        </details>
                      </div>
                    );
                  })}
                </div>
              )}
              {(preflightPreview.manual_fixture_cases?.length ?? 0) > 0 && (
                <Checkbox
                  checked={manualFixtureAck}
                  onChange={(e) => setManualFixtureAck(e.target.checked)}
                  label={
                    isVi
                      ? `Xác nhận đã chuẩn bị fixture thủ công cho ${preflightPreview.manual_fixture_cases.length} case.`
                      : `Acknowledge manual fixtures for ${preflightPreview.manual_fixture_cases.length} cases.`
                  }
                />
              )}
              {(preflightPreview.blocking_issues ?? []).length > 0 && (
                <ul className="space-y-1 font-mono text-[11px] text-[var(--ve-danger-text)]">
                  {preflightPreview.blocking_issues.map((iss, idx) => (
                    <li key={idx}>
                      [{iss.code}] {iss.message}
                    </li>
                  ))}
                </ul>
              )}
            </div>
          )}

          <div className="flex flex-wrap items-center gap-2 rounded-md border border-[var(--ve-border-subtle)] bg-[var(--ve-bg-subtle)] p-2.5 text-xs">
            <SemanticBadge tone="running" variant="soft">
              {isVi ? "Chạy thật (Live)" : "Live execution"}
            </SemanticBadge>
            <SemanticBadge tone="neutral" variant="outline">
              {evalMode === "deterministic"
                ? t.evalModeDeterministic
                : evalMode === "ai"
                  ? t.evalModeAi
                  : t.evalModeHybrid}
            </SemanticBadge>
            {evalMode === "deterministic" ? (
              <SemanticBadge tone="neutral" variant="soft">
                {isVi ? "Judge: Tắt" : "Judge: OFF"}
              </SemanticBadge>
            ) : (
              <SemanticBadge tone="running" variant="outline">
                {`Judge: Live (${effectiveJudgeModelId || "—"})`}
              </SemanticBadge>
            )}
          </div>

          <div className="flex flex-wrap items-center justify-between gap-2">
            <Button size="sm" variant="secondary" onClick={() => setStep(3)}>
              {isVi ? "Quay lại" : "Back"}
            </Button>
            <div className="flex items-center gap-2">
              <Button
                size="sm"
                variant="secondary"
                data-testid="wizard-preflight-btn"
                loading={preflightMutation.isPending}
                disabled={!effectiveTargetVersionId || !effectiveDatasetVersionId}
                onClick={() => preflightMutation.mutate()}
              >
                <ShieldCheck className="h-3.5 w-3.5" aria-hidden="true" />
                {isVi ? "Kiểm tra Preflight" : "Run preflight"}
              </Button>
              <Button
                size="sm"
                variant="primary"
                data-testid="wizard-start-run-btn"
                loading={createAndRunMutation.isPending}
                disabled={!effectiveTargetVersionId || !effectiveDatasetVersionId}
                onClick={() => createAndRunMutation.mutate()}
              >
                <Play className="h-3.5 w-3.5" aria-hidden="true" />
                {isVi ? "Tạo và bắt đầu kiểm thử" : "Create and start test"}
              </Button>
            </div>
          </div>

          {/* Live Run + Worker Evaluation Lifecycle Status (H03) */}
          {activeRun && (
            <div
              data-testid="wizard-active-run-panel"
              className="space-y-3 rounded-lg border border-[var(--ve-border-default)] bg-[var(--ve-bg-elevated)] p-3.5 text-xs"
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-semibold text-[var(--ve-text-primary)]">
                    {activeRun.runName}
                  </span>
                  <SemanticBadge
                    tone={
                      activeRunDetail?.status === "completed"
                        ? "pass"
                        : activeRunDetail?.status === "failed" ||
                            activeRunDetail?.status === "completed_with_errors"
                          ? "fail"
                          : "running"
                    }
                    variant="soft"
                  >
                    {isVi ? "Run:" : "Run:"} {activeRunDetail?.status ?? "queued"}
                  </SemanticBadge>
                  <SemanticBadge
                    tone={
                      evalJobStatus === "completed"
                        ? "pass"
                        : evalJobStatus === "failed"
                          ? "fail"
                          : "running"
                    }
                    variant="outline"
                  >
                    {isVi ? "Đánh giá:" : "Evaluation:"} {evalJobStatus}
                  </SemanticBadge>
                </div>
                <Button
                  size="sm"
                  variant="secondary"
                  data-testid="wizard-open-run-detail-btn"
                  onClick={() =>
                    openTab({
                      id: buildCanonicalTabId("runs", activeProjectId, activeRun.runId),
                      kind: "runs",
                      titleKey: "navRuns",
                      label: activeRun.runName,
                      projectId: activeProjectId ?? undefined,
                      resourceId: activeRun.runId,
                      closable: true,
                    })
                  }
                >
                  <ExternalLink className="h-3.5 w-3.5" aria-hidden="true" />
                  {isVi ? "Xem chi tiết kết quả & Trace" : "Open results & trace"}
                </Button>
              </div>

              {activeRunDetail && (
                <div className="flex flex-wrap items-center gap-3 font-mono text-[11px] tabular-nums text-[var(--ve-text-secondary)]">
                  <span>
                    {t.qcCases} {activeRunDetail.completed_cases}/{activeRunDetail.total_cases}
                  </span>
                  <span>
                    {t.qcTurns} {activeRunDetail.completed_turns}/{activeRunDetail.total_turns}
                  </span>
                  <span>{t.qcErrors} {activeRunDetail.error_turns}</span>

                </div>
              )}

              {!activeRunTerminal && (
                <p className="text-[11px] text-[var(--ve-text-muted)]">
                  {isVi
                    ? "Đang chạy trên Dramatiq worker — hệ thống sẽ tự động kích hoạt chấm điểm ngay khi lần chạy hoàn tất."
                    : "Executing on Dramatiq worker — evaluation will start automatically upon completion."}
                </p>
              )}

              {evalErrorMsg && <ErrorBanner message={evalErrorMsg} />}

              {activeRunEvalQuery.data && (
                <RunEvaluationSummaryBar overview={activeRunEvalQuery.data} locale={locale} />
              )}
            </div>
          )}
        </Card>
      )}
        </div>
      </div>
    </div>
  );
}
