import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  CheckCircle2,
  Database,
  ExternalLink,
  Play,
  Plus,
  RefreshCw,
  Scale,
  ShieldCheck,
  Target,
  Upload,
} from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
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
  Textarea,
  useToast,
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
  maxJudgeRequests: number;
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
      max_judge_requests: judgeMode === "live" ? Math.max(1, args.maxJudgeRequests) : null,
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
  const [judgeRuntimeMode, setJudgeRuntimeMode] = useState<"mock" | "live">("mock");
  const [selectedProviderId, setSelectedProviderId] = useState("");
  const [selectedModelId, setSelectedModelId] = useState("");
  const [maxJudgeRequests, setMaxJudgeRequests] = useState(3);
  const [judgeFeeAck, setJudgeFeeAck] = useState(false);

  // Step 4: Run config, preflight & live execution/evaluation lifecycle
  const [runName, setRunName] = useState("");
  const [runMode, setRunMode] = useState<"mock" | "live">("mock");
  const [maxRunRequests, setMaxRunRequests] = useState(5);
  const [liveCostAck, setLiveCostAck] = useState(false);
  const [manualFixtureAck, setManualFixtureAck] = useState(false);
  const [preflightPreview, setPreflightPreview] = useState<RunPreflightResponse | null>(null);
  const [activeRun, setActiveRun] = useState<ActiveWizardRunSession | null>(null);
  const [evalJobStatus, setEvalJobStatus] = useState<
    "idle" | "waiting_run" | "dispatching" | "queued" | "running" | "completed" | "failed"
  >("idle");
  const [evalJobId, setEvalJobId] = useState<string | null>(null);
  const [evalErrorMsg, setEvalErrorMsg] = useState<string | null>(null);
  const evalDispatchedForRunRef = useRef<string | null>(null);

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

  const eligibleModels = useMemo(() => {
    const models = providerCatalogQuery.data?.models ?? [];
    if (providerCatalogQuery.data?.is_stale) return [];
    return models.filter((m) => m.judge_eligible).map((m) => m.model_id);
  }, [providerCatalogQuery.data]);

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
        throw new Error(isVi ? "Hãy nhập tên chatbot (Target)." : "Enter a target name.");
      }
      if (!newTargetUrl.trim()) {
        throw new Error(
          isVi
            ? "Hãy nhập URL kết nối của chatbot (ví dụ http://127.0.0.1:7860/api/v1/run/...)."
            : "Enter the chatbot endpoint URL.",
        );
      }
      const initialConfig: Record<string, unknown> =
        newTargetAdapter === "langflow"
          ? {
              base_url: newTargetUrl.trim(),
              flow_id: "default-flow",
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
        max_requests: runMode === "live" ? Math.max(1, maxRunRequests) : null,
        unknown_cost_opt_in: runMode === "live" ? liveCostAck : false,
        manual_fixture_acknowledged: manualFixtureAck,
        judge_enabled: false,
        evaluator_profile_refs: evaluatorProfileRefs,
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
      const effectiveJudgeMode: "off" | "mock" | "live" = judgeEnabled ? judgeRuntimeMode : "off";
      if (effectiveJudgeMode === "live") {
        if (!selectedProviderId || !effectiveJudgeModelId) {
          throw new Error(
            isVi
              ? "Live LLM Judge yêu cầu chọn Provider và Model đã khám phá hợp lệ."
              : "Live LLM Judge requires a selected provider and discovered model.",
          );
        }
        if (!judgeFeeAck || maxJudgeRequests < 1) {
          throw new Error(
            isVi
              ? "Live LLM Judge yêu cầu xác nhận chi phí và nhập giới hạn lượt gọi >= 1."
              : "Live LLM Judge requires fee acknowledgment and max_judge_requests >= 1.",
          );
        }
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
        feeWarningAck: judgeFeeAck,
        maxJudgeRequests,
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
        feeWarningAck: effectiveJudgeMode === "live" ? judgeFeeAck : false,
        maxJudgeRequests: effectiveJudgeMode === "live" ? Math.max(1, maxJudgeRequests) : null,
      } satisfies ActiveWizardRunSession;
    },
    onSuccess: (session) => {
      evalDispatchedForRunRef.current = null;
      setEvalJobId(null);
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

  // Coordinate EvaluationJob on actual Dramatiq worker once Run reaches terminal state (H03)
  useEffect(() => {
    const runStatus = activeRunDetailQuery.data?.status;
    if (!activeRun || !runStatus || !TERMINAL_RUN_STATES.has(runStatus)) return;
    if (evalDispatchedForRunRef.current === activeRun.runId) return;
    evalDispatchedForRunRef.current = activeRun.runId;
    setEvalJobStatus("dispatching");

    void (async () => {
      try {
        const res = await apiFetch<{
          evaluation_job_id: string;
          status: string;
        }>(`/api/v1/runs/${activeRun.runId}/evaluate`, {
          method: "POST",
          body: JSON.stringify({
            evaluator_profile_id: activeRun.evaluatorProfileId,
            judge_enabled: activeRun.judgeEnabled,
            judge_mode: activeRun.judgeMode,
            judge_provider_profile_id: activeRun.judgeProviderProfileId,
            judge_model_id: activeRun.judgeModelId,
            fee_warning_acknowledged: activeRun.feeWarningAck,
            max_judge_requests: activeRun.maxJudgeRequests,
            max_output_tokens: 512,
            force_re_evaluate: false,
            execute_inline: false,
          }),
        });
        setEvalJobId(res.evaluation_job_id);
        setEvalJobStatus(
          res.status === "completed"
            ? "completed"
            : res.status === "failed"
              ? "failed"
              : "queued",
        );
        void queryClient.invalidateQueries({ queryKey: ["run-evaluations", activeRun.runId] });
      } catch (err) {
        const norm = normalizeApiError(err);
        setEvalJobStatus("failed");
        setEvalErrorMsg(`${norm.code}: ${norm.message}`);
      }
    })();
  }, [activeRun, activeRunDetailQuery.data?.status, queryClient]);

  // Poll evaluation overview until worker completes the EvaluationJob
  const activeRunEvalQuery = useQuery<RunEvaluationOverview>({
    queryKey: ["run-evaluations", activeRun?.runId],
    enabled: Boolean(activeRun?.runId && evalJobId),
    refetchInterval: (q) => {
      const st = q.state.data?.latest_job?.status;
      return st === "completed" || st === "failed" ? false : 1500;
    },
    queryFn: () => apiFetch<RunEvaluationOverview>(`/api/v1/runs/${activeRun!.runId}/evaluations`),
  });

  useEffect(() => {
    const st = activeRunEvalQuery.data?.latest_job?.status;
    if (st === "completed" || st === "failed" || st === "running" || st === "queued") {
      setEvalJobStatus(st);
    }
  }, [activeRunEvalQuery.data?.latest_job?.status]);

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

  const stepsMeta = [
    { id: 1 as const, label: isVi ? "1. Chọn chatbot" : "1. Select chatbot", icon: Target },
    { id: 2 as const, label: isVi ? "2. Bộ dữ liệu" : "2. Dataset", icon: Database },
    { id: 3 as const, label: isVi ? "3. Cách chấm điểm" : "3. Evaluation", icon: Scale },
    { id: 4 as const, label: isVi ? "4. Rà soát và chạy" : "4. Review and run", icon: Play },
  ];

  const activeRunDetail = activeRunDetailQuery.data;
  const activeRunTerminal = Boolean(
    activeRunDetail?.status && TERMINAL_RUN_STATES.has(activeRunDetail.status),
  );

  return (
    <div className="space-y-4" data-testid="quick-test-wizard">
      <PageHeader title={t.quickTestTitle} subtitle={t.quickTestSubtitle} />

      <ErrorBanner message={errorMsg} />

      {/* Stepper bar */}
      <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
        {stepsMeta.map(({ id, label, icon: Icon }) => {
          const active = step === id;
          const completed = step > id;
          return (
            <button
              key={id}
              type="button"
              data-testid={`wizard-step-${id}`}
              onClick={() => setStep(id)}
              className={`flex cursor-pointer items-center gap-2 rounded-lg border px-3 py-2 text-left text-xs transition-colors ${
                active
                  ? "border-[var(--ve-text-primary)] bg-[var(--ve-bg-muted)] font-semibold text-[var(--ve-text-primary)]"
                  : "border-[var(--ve-border-default)] bg-[var(--ve-bg-elevated)] text-[var(--ve-text-secondary)] hover:bg-[var(--ve-bg-subtle)]"
              }`}
            >
              <Icon className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
              <span className="truncate">{label}</span>
              {completed && (
                <CheckCircle2
                  className="ml-auto h-3.5 w-3.5 shrink-0 text-[var(--ve-success-text)]"
                  aria-hidden="true"
                />
              )}
            </button>
          );
        })}
      </div>

      {/* Step 1: Select or Quick-Create Chatbot / Target */}
      {step === 1 && (
        <Card className="space-y-4 p-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-sm font-semibold">
              {isVi ? "Bước 1: Chọn chatbot (Target) cần kiểm thử" : "Step 1: Select target chatbot"}
            </h2>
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
                    <option value="rest">REST API (hỗ trợ chạy Mock $0 & Live)</option>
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
                    placeholder="http://127.0.0.1:7860/api/v1/run/..."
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
          <div className="flex justify-end">
            <Button
              size="sm"
              data-testid="wiz-next-step-2"
              disabled={!effectiveTargetVersionId}
              onClick={() => setStep(2)}
            >
              {isVi ? "Tiếp theo: Chọn bộ dữ liệu" : "Next: Select dataset"}
            </Button>
          </div>
        </Card>
      )}

      {/* Step 2: Select Published Dataset OR Upload & Publish Excel Inline */}
      {step === 2 && (
        <Card className="space-y-4 p-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-sm font-semibold">
              {isVi
                ? "Bước 2: Chọn hoặc tải workbook Excel (đã Publish)"
                : "Step 2: Select or upload Excel workbook"}
            </h2>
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

          <div className="flex justify-between">
            <Button size="sm" variant="secondary" onClick={() => setStep(1)}>
              {isVi ? "Quay lại" : "Back"}
            </Button>
            <Button
              size="sm"
              data-testid="wiz-next-step-3"
              disabled={!effectiveDatasetVersionId}
              onClick={() => setStep(3)}
            >
              {isVi ? "Tiếp theo: Cách chấm điểm" : "Next: Evaluation"}
            </Button>
          </div>
        </Card>
      )}

      {/* Step 3: No-code Evaluation Mode (H02 & H03) */}
      {step === 3 && (
        <Card className="space-y-4 p-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-sm font-semibold">
              {isVi ? "Bước 3: Chọn cách chấm điểm tự động" : "Step 3: Choose evaluation mode"}
            </h2>
            <Button size="sm" variant="ghost" onClick={() => setActiveSection("providers")}>
              {isVi ? "Quản lý Shared Providers" : "Manage providers"}
            </Button>
          </div>
          <div className="grid grid-cols-1 gap-2 sm:grid-cols-3">
            {(
              [
                {
                  id: "deterministic",
                  title: t.evalModeDeterministic,
                  desc: isVi
                    ? "Chấm theo quy tắc tất định ($0, tắt AI Judge)."
                    : "Deterministic rules only ($0, AI judge off).",
                },
                {
                  id: "ai",
                  title: t.evalModeAi,
                  desc: isVi
                    ? "Dùng LLM Judge so sánh phản hồi với expected_behavior."
                    : "Use LLM judge against expected_behavior.",
                },
                {
                  id: "hybrid",
                  title: t.evalModeHybrid,
                  desc: isVi
                    ? "Chạy quy tắc bắt buộc trước, kết hợp AI chấm ngữ nghĩa."
                    : "Run mandatory rules first, combined with semantic AI judge.",
                },
              ] as const
            ).map((opt) => (
              <button
                key={opt.id}
                type="button"
                data-testid={`wizard-eval-${opt.id}`}
                onClick={() => setEvalMode(opt.id)}
                className={`cursor-pointer rounded-lg border p-3 text-left transition-colors ${
                  evalMode === opt.id
                    ? "border-[var(--ve-text-primary)] bg-[var(--ve-bg-muted)]"
                    : "border-[var(--ve-border-default)] bg-[var(--ve-bg-elevated)] hover:bg-[var(--ve-bg-subtle)]"
                }`}
              >
                <div className="text-xs font-semibold text-[var(--ve-text-primary)]">
                  {opt.title}
                </div>
                <p className="mt-1 text-[11px] text-[var(--ve-text-muted)]">{opt.desc}</p>
              </button>
            ))}
          </div>

          {(evalMode === "ai" || evalMode === "hybrid") && (
            <div className="space-y-3 rounded-md border border-[var(--ve-border-subtle)] bg-[var(--ve-bg-subtle)] p-3">
              <FormField
                label={
                  isVi
                    ? "Tiêu chí chấm bằng ngôn ngữ tự nhiên (Rubric)"
                    : "Natural-language rubric"
                }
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
              <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
                <FormField label={isVi ? "Provider chấm điểm" : "Judge provider"} htmlFor="wiz-prov">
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
                      {isVi ? "-- Chọn provider --" : "-- Select provider --"}
                    </option>
                    {enabledProviders.map((p) => (
                      <option key={p.id} value={p.id}>
                        {p.name} ({p.provider_type})
                      </option>
                    ))}
                  </Select>
                </FormField>

                <FormField
                  label={isVi ? "Model đã khám phá (chọn từ danh sách)" : "Discovered model"}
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
                              ? "Chưa có model judge_eligible"
                              : "No eligible models"
                            : isVi
                              ? "Chọn provider trước"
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

                <FormField
                  label={isVi ? "Chế độ chạy Judge" : "Judge runtime mode"}
                  htmlFor="wiz-jmode"
                >
                  <Select
                    id="wiz-jmode"
                    data-testid="wiz-judge-mode-select"
                    className="w-full"
                    value={judgeRuntimeMode}
                    onChange={(e) => {
                      const next = e.target.value as "mock" | "live";
                      setJudgeRuntimeMode(next);
                      if (next !== "live") setJudgeFeeAck(false);
                    }}
                  >
                    <option value="mock">
                      {isVi
                        ? "Mock Offline (0 live calls — $0)"
                        : "Mock offline (0 live calls — $0)"}
                    </option>
                    <option value="live">
                      {isVi
                        ? "Live LLM Judge (opt-in, có giới hạn chi phí)"
                        : "Live LLM judge (opt-in, bounded budget)"}
                    </option>
                  </Select>
                </FormField>
              </div>

              {selectedProviderId && providerCatalogQuery.data?.is_stale && (
                <p className="text-[11px] text-[var(--ve-text-muted)]">
                  {t.providerCatalogStaleHint}
                </p>
              )}
              {!selectedProviderId && (
                <p className="text-[11px] text-[var(--ve-text-muted)]">
                  {isVi
                    ? "Nếu không chọn provider có model đã khám phá, tiêu chí AI Judge sẽ tự động trả NOT_EVALUATED (không báo PASS giả)."
                    : "Without a discovered provider/model, AI Judge criteria will return NOT_EVALUATED (fail-closed)."}
                </p>
              )}

              {judgeRuntimeMode === "live" && (
                <div className="space-y-2 rounded border border-[var(--ve-border-default)] bg-[var(--ve-bg-elevated)] p-2.5">
                  <FormField
                    label={isVi ? "Giới hạn số lượt gọi Live Judge" : "Max live judge requests"}
                    htmlFor="wiz-jmax"
                  >
                    <Input
                      id="wiz-jmax"
                      data-testid="wiz-max-judge-requests"
                      type="number"
                      mono
                      min={1}
                      max={100}
                      value={maxJudgeRequests}
                      onChange={(e) => setMaxJudgeRequests(Number(e.target.value))}
                    />
                  </FormField>
                  <Checkbox
                    checked={judgeFeeAck}
                    onChange={(e) => setJudgeFeeAck(e.target.checked)}
                    label={
                      isVi
                        ? "Tôi hiểu Live LLM Judge có thể phát sinh chi phí và đồng ý giới hạn lượt gọi ở trên."
                        : "I understand Live LLM Judge may incur provider costs and accept the request cap."
                    }
                  />
                </div>
              )}
            </div>
          )}

          <div className="flex justify-between">
            <Button size="sm" variant="secondary" onClick={() => setStep(2)}>
              {isVi ? "Quay lại" : "Back"}
            </Button>
            <Button size="sm" data-testid="wiz-next-step-4" onClick={() => setStep(4)}>
              {isVi ? "Tiếp theo: Rà soát và chạy" : "Next: Review and run"}
            </Button>
          </div>
        </Card>
      )}

      {/* Step 4: Review, Preflight, Run & Live Evaluation Lifecycle */}
      {step === 4 && (
        <Card className="space-y-4 p-4">
          <h2 className="text-sm font-semibold">
            {isVi ? "Bước 4: Rà soát cấu hình và bắt đầu chạy" : "Step 4: Review and start run"}
          </h2>
          <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
            <FormField label={isVi ? "Tên lần chạy" : "Run name"} htmlFor="wiz-run-name">
              <Input
                id="wiz-run-name"
                data-testid="wiz-run-name-input"
                value={runName}
                onChange={(e) => setRunName(e.target.value)}
                placeholder={isVi ? "Ví dụ: FoodGo UAT smoke 3 ca" : "e.g. FoodGo UAT smoke 3 cases"}
              />
            </FormField>
            <FormField
              label={isVi ? "Chế độ chạy Target" : "Target execution mode"}
              htmlFor="wiz-rmode"
            >
              <Select
                id="wiz-rmode"
                data-testid="wiz-run-mode-select"
                className="w-full"
                value={runMode}
                onChange={(e) => {
                  const next = e.target.value as "mock" | "live";
                  setRunMode(next);
                  if (next !== "live") setLiveCostAck(false);
                }}
              >
                <option value="mock">
                  {isVi ? "Mock / Offline mặc định ($0)" : "Mock / Offline default ($0)"}
                </option>
                <option value="live">
                  {isVi ? "Live Target (giới hạn số lượt gọi)" : "Live target (bounded request cap)"}
                </option>
              </Select>
            </FormField>
          </div>

          {runMode === "live" && (
            <div className="space-y-2 rounded-md border border-[var(--ve-border-default)] bg-[var(--ve-bg-subtle)] p-3">
              <FormField
                label={isVi ? "Giới hạn số lượt gọi tối đa (Max Requests)" : "Max requests cap"}
                htmlFor="wiz-max-req"
              >
                <Input
                  id="wiz-max-req"
                  type="number"
                  mono
                  min={1}
                  max={200}
                  value={maxRunRequests}
                  onChange={(e) => setMaxRunRequests(Number(e.target.value))}
                />
              </FormField>
              <Checkbox
                checked={liveCostAck}
                onChange={(e) => setLiveCostAck(e.target.checked)}
                label={
                  isVi
                    ? "Tôi xác nhận cho phép chạy Live Target (kể cả khi chi phí là unknown) với giới hạn lượt gọi ở trên."
                    : "I acknowledge Live Target execution (including unknown cost) under the request cap above."
                }
              />
            </div>
          )}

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
                  {preflightPreview.expanded_cases} cases · {preflightPreview.planned_turns} turns ·{" "}
                  {preflightPreview.cost_classification}
                </span>
              </div>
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
            <SemanticBadge tone={runMode === "mock" ? "pass" : "uncertain"} variant="soft">
              {runMode === "mock" ? "Mock ($0)" : `Live (cap ${maxRunRequests})`}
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
                {isVi ? "Judge: Tắt (mặc định)" : "Judge: OFF (default)"}
              </SemanticBadge>
            ) : (
              <SemanticBadge
                tone={judgeRuntimeMode === "live" ? "uncertain" : "running"}
                variant="outline"
              >
                {judgeRuntimeMode === "live"
                  ? `Judge: Live (${effectiveJudgeModelId || "—"})`
                  : `Judge: Mock Offline (${effectiveJudgeModelId || "NOT_EVALUATED"})`}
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
                variant="accent"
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
                    Cases: {activeRunDetail.completed_cases}/{activeRunDetail.total_cases}
                  </span>
                  <span>
                    Turns: {activeRunDetail.completed_turns}/{activeRunDetail.total_turns}
                  </span>
                  <span>Errors: {activeRunDetail.error_turns}</span>
                  <span>
                    EvaluatorProfile: v{activeRun.evaluatorProfileVersion}
                  </span>
                  {evalJobId && <span>EvalJob: {evalJobId.slice(0, 8)}</span>}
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
  );
}
