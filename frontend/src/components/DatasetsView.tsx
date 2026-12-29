import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  flexRender,
  getCoreRowModel,
  useReactTable,
  type ColumnDef,
} from "@tanstack/react-table";
import {
  ChevronDown,
  ChevronRight,
  Copy,
  Download,
  FileSpreadsheet,
  GitBranch,
  Lock,
  Pencil,
  Plus,
  Search,
  Sparkles,
  Upload,
} from "lucide-react";
import { Fragment, useEffect, useMemo, useState } from "react";
import { apiClient, normalizeApiError } from "../api/client";
import type { components } from "../api/schema";
import { buildCanonicalTabId, useAppStore } from "../store/useAppStore";
import { CaseBuilderModal } from "./datasets/CaseBuilderModal";
import { getDatasetsCopy } from "./datasets/i18n";
import {
  ImportWizardModal,
  type DatasetVariablesPolicy,
  type DefaultPersonaPolicy,
} from "./datasets/ImportWizardModal";
import { IntegrationPrepPanel } from "./datasets/IntegrationPrepPanel";
import { SuitesPanel } from "./datasets/SuitesPanel";
import {
  objectEntriesToRecord,
  recordToObjectEntries,
  type DatasetResponse,
  type DatasetVersionResponse,
  type ImportPreviewResponse,
  type TestCaseResponse,
  type VariablePreviewResponse,
  type VisualObjectEntry,
} from "./datasets/types";
import { VariableBuilder } from "./datasets/VariableBuilder";
import { EmptyState, ErrorBanner, PageHeader } from "./shared";
import {
  Button,
  Card,
  Checkbox,
  Drawer,
  FormField,
  Input,
  ModalDialog,
  SelectMenu,
  SemanticBadge,
  useToast,
} from "./ui";

type SubTab = "cases" | "versions" | "variables" | "suites" | "integration";

const API_BASE = import.meta.env.VITE_API_BASE_URL || "http://127.0.0.1:8100";

function lifecycleTone(status: string): "pass" | "uncertain" | "neutral" {
  if (status === "ready") return "pass";
  if (status === "draft") return "uncertain";
  return "neutral";
}

/**
 * Modular No-code First Datasets, Test Cases & Rules Workspace (P3.12, P3.1 R04-R06).
 */
export function DatasetsView({ tabId }: { tabId?: string } = {}) {
  const queryClient = useQueryClient();
  const { activeProjectId, locale, openTab, setTabDirty } = useAppStore();
  const t = getDatasetsCopy(locale);
  const { pushToast } = useToast();

  const [selectedDatasetId, setSelectedDatasetId] = useState<string | null>(null);
  const [selectedVersionId, setSelectedVersionId] = useState<string | null>(null);
  const [subTab, setSubTab] = useState<SubTab>("cases");
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  // Cases grid filters & pagination
  const [searchQuery, setSearchQuery] = useState("");
  const [lifecycleFilter, setLifecycleFilter] = useState<string>("all");
  const [duplicatesOnly, setDuplicatesOnly] = useState(false);
  const [sortBy, setSortBy] = useState("external_case_key");
  const [sortDir, setSortDir] = useState<"asc" | "desc">("asc");
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(25);
  const [expandedIds, setExpandedIds] = useState<Record<string, boolean>>({});
  const [editingCaseId, setEditingCaseId] = useState<string | null>(null);
  const [inlineTitle, setInlineTitle] = useState("");
  const [drawerCase, setDrawerCase] = useState<TestCaseResponse | null>(null);

  // Dialog states
  const [createDsOpen, setCreateDsOpen] = useState(false);
  const [dsName, setDsName] = useState("");
  const [dsDesc, setDsDesc] = useState("");
  const [dsDefaultPersonaId, setDsDefaultPersonaId] = useState<string>("");

  const [caseModalOpen, setCaseModalOpen] = useState(false);
  const [editingModalCase, setEditingModalCase] = useState<TestCaseResponse | null>(null);
  const [caseModalServerError, setCaseModalServerError] = useState<string | null>(null);
  const [publishConfirmOpen, setPublishConfirmOpen] = useState(false);
  const [importOpen, setImportOpen] = useState(false);
  const [importPreview, setImportPreview] = useState<ImportPreviewResponse | null>(null);

  // Track unsaved modal work on this tab so closing warns before discard (WS03/WS04)
  useEffect(() => {
    if (!tabId) return;
    const isDirty = caseModalOpen || Boolean(editingModalCase) || importOpen;
    setTabDirty(tabId, isDirty);
    return () => setTabDirty(tabId, false);
  }, [tabId, caseModalOpen, editingModalCase, importOpen, setTabDirty]);

  // No-code Dataset Variables & Resources state
  const [draftVarEntries, setDraftVarEntries] = useState<VisualObjectEntry[]>([]);
  const [draftVarsValid, setDraftVarsValid] = useState(true);
  const [draftDefaultPersonaId, setDraftDefaultPersonaId] = useState<string>("");
  const [varPreviewResult, setVarPreviewResult] = useState<VariablePreviewResponse | null>(null);

  const [personaKey, setPersonaKey] = useState("");
  const [personaName, setPersonaName] = useState("");
  const [personaAttrEntries, setPersonaAttrEntries] = useState<VisualObjectEntry[]>([]);
  const [fixtureKey, setFixtureKey] = useState("");
  const [fixtureName, setFixtureName] = useState("");
  const [fixtureManual, setFixtureManual] = useState("");
  const [fixtureSetupEntries, setFixtureSetupEntries] = useState<VisualObjectEntry[]>([]);
  const [fixtureTeardownEntries, setFixtureTeardownEntries] = useState<VisualObjectEntry[]>([]);
  const [docTitle, setDocTitle] = useState("");
  const [ruleCode, setRuleCode] = useState("");
  const [ruleTitle, setRuleTitle] = useState("");
  const [ruleSeverity, setRuleSeverity] = useState<"critical" | "major" | "minor">("critical");
  const [suiteResolveResult, setSuiteResolveResult] = useState<{
    suiteId: string;
    count: number;
    keys: string[];
  } | null>(null);

  // Queries
  const datasetsQuery = useQuery({
    queryKey: ["datasets", activeProjectId],
    enabled: Boolean(activeProjectId),
    queryFn: async () => {
      const { data, error } = await apiClient.GET("/api/v1/projects/{project_id}/datasets", {
        params: { path: { project_id: activeProjectId! } },
      });
      if (error || !data) throw normalizeApiError(error);
      return data;
    },
  });

  useEffect(() => {
    const list = datasetsQuery.data ?? [];
    if (list.length > 0 && (!selectedDatasetId || !list.some((d) => d.id === selectedDatasetId))) {
      setSelectedDatasetId(list[0].id);
      setSelectedVersionId(null);
    } else if (list.length === 0) {
      setSelectedDatasetId(null);
      setSelectedVersionId(null);
    }
  }, [datasetsQuery.data, selectedDatasetId]);

  const activeDataset: DatasetResponse | undefined = useMemo(
    () => (datasetsQuery.data ?? []).find((d) => d.id === selectedDatasetId),
    [datasetsQuery.data, selectedDatasetId],
  );

  const versionsQuery = useQuery({
    queryKey: ["dataset-versions", selectedDatasetId],
    enabled: Boolean(selectedDatasetId),
    queryFn: async () => {
      const { data, error } = await apiClient.GET("/api/v1/datasets/{dataset_id}/versions", {
        params: { path: { dataset_id: selectedDatasetId! } },
      });
      if (error || !data) throw normalizeApiError(error);
      return data;
    },
  });

  const activeVersion: DatasetVersionResponse | undefined = useMemo(() => {
    const versions = versionsQuery.data ?? [];
    if (selectedVersionId) {
      return versions.find((v) => v.id === selectedVersionId) ?? versions[0];
    }
    return (
      versions.find((v) => v.id === activeDataset?.current_draft_version_id) ??
      versions.find((v) => v.id === activeDataset?.latest_published_version_id) ??
      versions[0]
    );
  }, [versionsQuery.data, selectedVersionId, activeDataset]);

  useEffect(() => {
    if (activeVersion) {
      setDraftVarEntries(recordToObjectEntries(activeVersion.variables).entries);
      setDraftVarsValid(true);
      setDraftDefaultPersonaId(activeVersion.default_persona_id ?? "");
    }
  }, [activeVersion]);

  const casesQuery = useQuery({
    queryKey: [
      "dataset-cases",
      selectedDatasetId,
      activeVersion?.id,
      lifecycleFilter,
      searchQuery,
      duplicatesOnly,
      sortBy,
      sortDir,
      page,
      pageSize,
    ],
    enabled: Boolean(selectedDatasetId && activeVersion?.id),
    queryFn: async () => {
      const { data, error } = await apiClient.GET("/api/v1/datasets/{dataset_id}/cases", {
        params: {
          path: { dataset_id: selectedDatasetId! },
          query: {
            version_id: activeVersion?.id,
            lifecycle_status: lifecycleFilter === "all" ? undefined : lifecycleFilter,
            search: searchQuery || undefined,
            duplicates_only: duplicatesOnly,
            sort_by: sortBy,
            sort_dir: sortDir,
            page,
            page_size: pageSize,
          },
        },
      });
      if (error || !data) throw normalizeApiError(error);
      return data;
    },
  });

  const personasQuery = useQuery({
    queryKey: ["personas", activeProjectId],
    enabled: Boolean(activeProjectId),
    queryFn: async () => {
      const { data, error } = await apiClient.GET("/api/v1/projects/{project_id}/personas", {
        params: { path: { project_id: activeProjectId! } },
      });
      if (error || !data) throw normalizeApiError(error);
      return data;
    },
  });

  const fixturesQuery = useQuery({
    queryKey: ["fixtures", activeProjectId],
    enabled: Boolean(activeProjectId),
    queryFn: async () => {
      const { data, error } = await apiClient.GET("/api/v1/projects/{project_id}/fixtures", {
        params: { path: { project_id: activeProjectId! } },
      });
      if (error || !data) throw normalizeApiError(error);
      return data;
    },
  });

  const documentsQuery = useQuery({
    queryKey: ["documents", activeProjectId],
    enabled: Boolean(activeProjectId),
    queryFn: async () => {
      const { data, error } = await apiClient.GET("/api/v1/projects/{project_id}/documents", {
        params: { path: { project_id: activeProjectId! } },
      });
      if (error || !data) throw normalizeApiError(error);
      return data;
    },
  });

  const rulesQuery = useQuery({
    queryKey: ["rules", activeProjectId],
    enabled: Boolean(activeProjectId),
    queryFn: async () => {
      const { data, error } = await apiClient.GET("/api/v1/projects/{project_id}/rules", {
        params: { path: { project_id: activeProjectId! } },
      });
      if (error || !data) throw normalizeApiError(error);
      return data;
    },
  });

  const suitesQuery = useQuery({
    queryKey: ["suites", activeProjectId],
    enabled: Boolean(activeProjectId),
    queryFn: async () => {
      const { data, error } = await apiClient.GET("/api/v1/projects/{project_id}/suites", {
        params: { path: { project_id: activeProjectId! } },
      });
      if (error || !data) throw normalizeApiError(error);
      return data;
    },
  });

  // Mutations
  const createDatasetMutation = useMutation({
    mutationFn: async () => {
      setErrorMsg(null);
      const { data, error } = await apiClient.POST("/api/v1/projects/{project_id}/datasets", {
        params: { path: { project_id: activeProjectId! } },
        body: {
          name: dsName.trim(),
          description: dsDesc.trim(),
          default_persona_id: dsDefaultPersonaId || null,
        },
      });
      if (error || !data) throw normalizeApiError(error);
      return data;
    },
    onSuccess: (created) => {
      setCreateDsOpen(false);
      setDsName("");
      setDsDesc("");
      setDsDefaultPersonaId("");
      setSelectedDatasetId(created.id);
      setSelectedVersionId(created.current_draft_version_id ?? null);
      void queryClient.invalidateQueries({ queryKey: ["datasets", activeProjectId] });
      pushToast({ tone: "success", title: "Dataset created", description: created.name });
    },
    onError: (err) => setErrorMsg(`${normalizeApiError(err).code}: ${normalizeApiError(err).message}`),
  });

  const createCaseMutation = useMutation({
    mutationFn: async (body: components["schemas"]["TestCaseCreateRequest"]) => {
      setErrorMsg(null);
      setCaseModalServerError(null);
      const { data, error } = await apiClient.POST("/api/v1/datasets/{dataset_id}/cases", {
        params: { path: { dataset_id: selectedDatasetId! } },
        body,
      });
      if (error || !data) throw normalizeApiError(error);
      return data;
    },
    onSuccess: (created) => {
      setCaseModalOpen(false);
      setEditingModalCase(null);
      setCaseModalServerError(null);
      void queryClient.invalidateQueries({ queryKey: ["dataset-cases", selectedDatasetId] });
      void queryClient.invalidateQueries({ queryKey: ["dataset-versions", selectedDatasetId] });
      pushToast({ tone: "success", title: "Test case added", description: created.external_case_key });
    },
    onError: (err) => {
      const msg = `${normalizeApiError(err).code}: ${normalizeApiError(err).message}`;
      setCaseModalServerError(msg);
      setErrorMsg(msg);
    },
  });

  const updateCaseMutation = useMutation({
    mutationFn: async ({
      caseId,
      body,
    }: {
      caseId: string;
      body: components["schemas"]["TestCaseUpdateRequest"];
    }) => {
      setErrorMsg(null);
      setCaseModalServerError(null);
      const { data, error } = await apiClient.PATCH(
        "/api/v1/datasets/{dataset_id}/cases/{case_id}",
        {
          params: { path: { dataset_id: selectedDatasetId!, case_id: caseId } },
          body,
        },
      );
      if (error || !data) throw normalizeApiError(error);
      return data;
    },
    onSuccess: (updated) => {
      setEditingCaseId(null);
      setCaseModalOpen(false);
      setEditingModalCase(null);
      setCaseModalServerError(null);
      if (drawerCase?.id === updated.id) setDrawerCase(updated);
      void queryClient.invalidateQueries({ queryKey: ["dataset-cases", selectedDatasetId] });
      void queryClient.invalidateQueries({ queryKey: ["dataset-versions", selectedDatasetId] });
      pushToast({ tone: "success", title: "Test case updated", description: updated.external_case_key });
    },
    onError: (err) => {
      const msg = `${normalizeApiError(err).code}: ${normalizeApiError(err).message}`;
      setCaseModalServerError(msg);
      setErrorMsg(msg);
    },
  });

  const publishMutation = useMutation({
    mutationFn: async () => {
      setErrorMsg(null);
      const { data, error } = await apiClient.POST("/api/v1/datasets/{dataset_id}/publish", {
        params: { path: { dataset_id: selectedDatasetId! } },
        body: { expected_draft_revision: activeVersion?.draft_revision },
      });
      if (error || !data) throw normalizeApiError(error);
      return data;
    },
    onSuccess: (published) => {
      setPublishConfirmOpen(false);
      setSelectedVersionId(published.id);
      void queryClient.invalidateQueries({ queryKey: ["datasets", activeProjectId] });
      void queryClient.invalidateQueries({ queryKey: ["dataset-versions", selectedDatasetId] });
      void queryClient.invalidateQueries({ queryKey: ["dataset-cases", selectedDatasetId] });
      void queryClient.invalidateQueries({ queryKey: ["integration-prep"] });
      pushToast({
        tone: "success",
        title: `Published v${published.version_number}`,
        description: `SHA-256: ${(published.content_hash ?? "").slice(0, 12)}...`,
      });
    },
    onError: (err) => {
      setPublishConfirmOpen(false);
      setErrorMsg(`${normalizeApiError(err).code}: ${normalizeApiError(err).message}`);
    },
  });

  const newDraftMutation = useMutation({
    mutationFn: async (sourceVersionId?: string) => {
      setErrorMsg(null);
      const { data, error } = await apiClient.POST("/api/v1/datasets/{dataset_id}/drafts", {
        params: { path: { dataset_id: selectedDatasetId! } },
        body: { source_version_id: sourceVersionId ?? null },
      });
      if (error || !data) throw normalizeApiError(error);
      return data;
    },
    onSuccess: (draft) => {
      setSelectedVersionId(draft.id);
      void queryClient.invalidateQueries({ queryKey: ["datasets", activeProjectId] });
      void queryClient.invalidateQueries({ queryKey: ["dataset-versions", selectedDatasetId] });
      void queryClient.invalidateQueries({ queryKey: ["dataset-cases", selectedDatasetId] });
      void queryClient.invalidateQueries({ queryKey: ["integration-prep"] });
      pushToast({
        tone: "success",
        title: `Draft v${draft.version_number} created`,
        description: "Copy-on-write snapshot ready for editing.",
      });
    },
    onError: (err) => setErrorMsg(`${normalizeApiError(err).code}: ${normalizeApiError(err).message}`),
  });

  const importPreviewMutation = useMutation({
    mutationFn: async (args: {
      format: "xlsx" | "csv" | "json" | "jsonl";
      contentBase64: string;
      columnMapping: Record<string, string>;
      refResolutions: Record<string, string>;
    }) => {
      setErrorMsg(null);
      const { data, error } = await apiClient.POST("/api/v1/datasets/{dataset_id}/import/preview", {
        params: { path: { dataset_id: selectedDatasetId! } },
        body: {
          format: args.format,
          content_base64: args.contentBase64,
          column_mapping:
            Object.keys(args.columnMapping).length > 0 ? args.columnMapping : undefined,
          ref_resolutions:
            Object.keys(args.refResolutions).length > 0 ? args.refResolutions : undefined,
        },
      });
      if (error || !data) throw normalizeApiError(error);
      return data;
    },
    onSuccess: (preview) => setImportPreview(preview),
    onError: (err) => setErrorMsg(`${normalizeApiError(err).code}: ${normalizeApiError(err).message}`),
  });

  const importCommitMutation = useMutation({
    mutationFn: async (args: {
      previewToken: string;
      skipDuplicates: boolean;
      defaultPersonaPolicy: DefaultPersonaPolicy;
      datasetVariablesPolicy: DatasetVariablesPolicy;
    }) => {
      const { data, error } = await apiClient.POST("/api/v1/datasets/{dataset_id}/import/commit", {
        params: { path: { dataset_id: selectedDatasetId! } },
        body: {
          preview_token: args.previewToken,
          confirm_valid_rows_only: true,
          skip_duplicates: args.skipDuplicates,
          default_persona_policy: args.defaultPersonaPolicy,
          dataset_variables_policy: args.datasetVariablesPolicy,
        },
      });
      if (error || !data) throw normalizeApiError(error);
      return data;
    },
    onSuccess: (res) => {
      setImportOpen(false);
      setImportPreview(null);
      void queryClient.invalidateQueries({ queryKey: ["dataset-cases", selectedDatasetId] });
      void queryClient.invalidateQueries({ queryKey: ["dataset-versions", selectedDatasetId] });
      pushToast({
        tone: "success",
        title: `Imported ${res.imported_case_count} test case(s)`,
        description: `Draft rev ${res.new_draft_revision}`,
      });
    },
    onError: (err) => setErrorMsg(`${normalizeApiError(err).code}: ${normalizeApiError(err).message}`),
  });

  const saveDraftSettingsMutation = useMutation({
    mutationFn: async () => {
      if (!activeVersion) return;
      if (!draftVarsValid) throw new Error("Fix invalid JSON in Dataset Variables before saving.");
      const { record, error: varErr } = objectEntriesToRecord(draftVarEntries, "variables");
      if (varErr) throw new Error(varErr);
      const { data, error } = await apiClient.PATCH(
        "/api/v1/datasets/{dataset_id}/draft/variables",
        {
          params: { path: { dataset_id: selectedDatasetId! } },
          body: {
            variables: record,
            default_persona_id: draftDefaultPersonaId || null,
            clear_default_persona: !draftDefaultPersonaId,
            expected_draft_revision: activeVersion.draft_revision,
          },
        },
      );
      if (error || !data) throw normalizeApiError(error);
      return data;
    },
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["dataset-versions", selectedDatasetId] });
      pushToast({ tone: "success", title: "Dataset variables & default persona saved" });
    },
    onError: (err) =>
      setErrorMsg(
        err instanceof Error ? err.message : `${normalizeApiError(err).code}: ${normalizeApiError(err).message}`,
      ),
  });

  const previewVariablesMutation = useMutation({
    mutationFn: async (caseId?: string) => {
      if (!activeVersion) throw new Error("No version selected");
      const { data, error } = await apiClient.POST(
        "/api/v1/dataset-versions/{ver_id}/preview-variables",
        {
          params: { path: { ver_id: activeVersion.id } },
          body: { case_id: caseId ?? null },
        },
      );
      if (error || !data) throw normalizeApiError(error);
      return data;
    },
    onSuccess: (res) => setVarPreviewResult(res),
    onError: (err) => setErrorMsg(`${normalizeApiError(err).code}: ${normalizeApiError(err).message}`),
  });

  const createPersonaMutation = useMutation({
    mutationFn: async () => {
      const { record, error: attrErr } = objectEntriesToRecord(
        personaAttrEntries,
        "persona.attributes",
      );
      if (attrErr) throw new Error(attrErr);
      const { data, error } = await apiClient.POST("/api/v1/projects/{project_id}/personas", {
        params: { path: { project_id: activeProjectId! } },
        body: { persona_key: personaKey.trim(), name: personaName.trim(), attributes: record },
      });
      if (error || !data) throw normalizeApiError(error);
      return data;
    },
    onSuccess: () => {
      setPersonaKey("");
      setPersonaName("");
      setPersonaAttrEntries([]);
      void queryClient.invalidateQueries({ queryKey: ["personas", activeProjectId] });
      pushToast({ tone: "success", title: "Persona version created" });
    },
    onError: (err) =>
      setErrorMsg(
        err instanceof Error ? err.message : `${normalizeApiError(err).code}: ${normalizeApiError(err).message}`,
      ),
  });

  const createFixtureMutation = useMutation({
    mutationFn: async () => {
      const setupRes = objectEntriesToRecord(fixtureSetupEntries, "fixture.setup_spec");
      if (setupRes.error) throw new Error(setupRes.error);
      const tearRes = objectEntriesToRecord(fixtureTeardownEntries, "fixture.teardown_spec");
      if (tearRes.error) throw new Error(tearRes.error);
      const { data, error } = await apiClient.POST("/api/v1/projects/{project_id}/fixtures", {
        params: { path: { project_id: activeProjectId! } },
        body: {
          fixture_key: fixtureKey.trim(),
          name: fixtureName.trim(),
          setup_spec: setupRes.record,
          teardown_spec: tearRes.record,
          manual_instructions: fixtureManual.trim(),
          supports_automated_setup: false,
        },
      });
      if (error || !data) throw normalizeApiError(error);
      return data;
    },
    onSuccess: () => {
      setFixtureKey("");
      setFixtureName("");
      setFixtureManual("");
      setFixtureSetupEntries([]);
      setFixtureTeardownEntries([]);
      void queryClient.invalidateQueries({ queryKey: ["fixtures", activeProjectId] });
      pushToast({ tone: "success", title: "Fixture version created" });
    },
    onError: (err) =>
      setErrorMsg(
        err instanceof Error ? err.message : `${normalizeApiError(err).code}: ${normalizeApiError(err).message}`,
      ),
  });

  const createDocRuleMutation = useMutation({
    mutationFn: async () => {
      const docRes = await apiClient.POST("/api/v1/projects/{project_id}/documents", {
        params: { path: { project_id: activeProjectId! } },
        body: {
          title: docTitle.trim(),
          description: "",
          version_label: "v1.0",
          content_text: ruleTitle.trim(),
        },
      });
      if (docRes.error || !docRes.data) throw normalizeApiError(docRes.error);
      const docVerId = docRes.data.versions?.[0]?.id;
      if (!docVerId) throw new Error("Missing document version");
      const ruleRes = await apiClient.POST("/api/v1/projects/{project_id}/rules", {
        params: { path: { project_id: activeProjectId! } },
        body: {
          document_version_id: docVerId,
          rule_code: ruleCode.trim(),
          title: ruleTitle.trim(),
          description: "",
          severity: ruleSeverity,
        },
      });
      if (ruleRes.error || !ruleRes.data) throw normalizeApiError(ruleRes.error);
      return ruleRes.data;
    },
    onSuccess: () => {
      setDocTitle("");
      setRuleCode("");
      setRuleTitle("");
      void queryClient.invalidateQueries({ queryKey: ["documents", activeProjectId] });
      void queryClient.invalidateQueries({ queryKey: ["rules", activeProjectId] });
      pushToast({ tone: "success", title: "Document & Rule version created" });
    },
    onError: (err) => setErrorMsg(`${normalizeApiError(err).code}: ${normalizeApiError(err).message}`),
  });

  const createSuiteMutation = useMutation({
    mutationFn: async (payload: {
      name: string;
      suite_type: "business" | "smoke" | "regression" | "guardrail" | "custom";
      match_mode: "all" | "any";
      rules: Array<{
        field:
          | "lifecycle_status"
          | "business_domain"
          | "title"
          | "external_case_key"
          | "turn_count"
          | "has_multi_turn"
          | "rule_version_id";
        op: "eq" | "neq" | "contains" | "gte" | "lte";
        value: unknown;
      }>;
    }) => {
      const { data, error } = await apiClient.POST("/api/v1/projects/{project_id}/suites", {
        params: { path: { project_id: activeProjectId! } },
        body: {
          name: payload.name,
          description: "",
          suite_type: payload.suite_type,
          filter_query: {
            match_mode: payload.match_mode,
            rules: payload.rules,
          },
        },
      });
      if (error || !data) throw normalizeApiError(error);
      return data;
    },
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["suites", activeProjectId] });
      pushToast({ tone: "success", title: "Suite created" });
    },
    onError: (err) => setErrorMsg(`${normalizeApiError(err).code}: ${normalizeApiError(err).message}`),
  });

  const resolveSuiteMutation = useMutation({
    mutationFn: async (suiteId: string) => {
      if (!activeVersion) throw new Error("Select a dataset version first");
      const { data, error } = await apiClient.POST("/api/v1/suites/{suite_id}/resolve", {
        params: { path: { suite_id: suiteId } },
        body: { dataset_version_id: activeVersion.id },
      });
      if (error || !data) throw normalizeApiError(error);
      return data;
    },
    onSuccess: (res) => {
      setSuiteResolveResult({
        suiteId: res.suite_id,
        count: res.matched_count,
        keys: res.matched_case_keys ?? [],
      });
    },
    onError: (err) => setErrorMsg(`${normalizeApiError(err).code}: ${normalizeApiError(err).message}`),
  });

  const isImmutable = Boolean(activeVersion?.is_immutable);
  const casesData = casesQuery.data?.items ?? [];
  const personas = personasQuery.data ?? [];
  const fixtures = fixturesQuery.data ?? [];
  const rules = rulesQuery.data ?? [];

  const activeDatasetVariables = useMemo(() => {
    const res = objectEntriesToRecord(draftVarEntries, "variables");
    return res.error ? ((activeVersion?.variables as Record<string, unknown>) ?? {}) : res.record;
  }, [draftVarEntries, activeVersion?.variables]);

  const columns = useMemo<ColumnDef<TestCaseResponse>[]>(
    () => [
      {
        id: "expand",
        header: "",
        cell: ({ row }) => {
          const isOpen = Boolean(expandedIds[row.original.id]);
          return (
            <button
              type="button"
              aria-label={`Expand turns for ${row.original.external_case_key}`}
              aria-expanded={isOpen}
              onClick={(e) => {
                e.stopPropagation();
                setExpandedIds((prev) => ({ ...prev, [row.original.id]: !isOpen }));
              }}
              className="rounded p-1 text-[var(--ve-text-muted)] hover:bg-[var(--ve-bg-muted)] hover:text-[var(--ve-text-primary)]"
            >
              {isOpen ? <ChevronDown className="h-3.5 w-3.5" /> : <ChevronRight className="h-3.5 w-3.5" />}
            </button>
          );
        },
      },
      {
        accessorKey: "external_case_key",
        header: "Case Key",
        cell: ({ row }) => (
          <div className="flex items-center gap-1.5">
            <span className="font-mono text-xs font-medium text-[var(--ve-brand-fg)]">
              {row.original.external_case_key}
            </span>
            {row.original.is_exact_duplicate && (
              <SemanticBadge variant="soft" tone="uncertain">
                DUP
              </SemanticBadge>
            )}
          </div>
        ),
      },
      {
        accessorKey: "title",
        header: locale === "vi" ? "Tiêu đề (Inline Edit)" : "Title (Inline Edit)",
        cell: ({ row }) => {
          const c = row.original;
          if (editingCaseId === c.id && !isImmutable) {
            return (
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  updateCaseMutation.mutate({
                    caseId: c.id,
                    body: {
                      title: inlineTitle.trim(),
                      clear_persona: false,
                      clear_fixture: false,
                      expected_draft_revision: activeVersion?.draft_revision,
                    },
                  });
                }}
                onClick={(e) => e.stopPropagation()}
                className="flex items-center gap-1.5"
              >
                <Input
                  className="h-8 text-xs"
                  aria-label={`Inline edit title for ${c.external_case_key}`}
                  value={inlineTitle}
                  onChange={(e) => setInlineTitle(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === "Escape") setEditingCaseId(null);
                  }}
                  autoFocus
                />
                <Button type="submit" size="sm" variant="primary">
                  Save
                </Button>
              </form>
            );
          }
          return (
            <button
              type="button"
              disabled={isImmutable}
              onClick={(e) => {
                e.stopPropagation();
                if (!isImmutable) {
                  setEditingCaseId(c.id);
                  setInlineTitle(c.title);
                }
              }}
              className="max-w-xs truncate text-left font-medium text-[var(--ve-text-primary)] hover:underline disabled:no-underline"
              title={isImmutable ? "Published version is immutable" : "Click to inline edit title"}
            >
              {c.title}
            </button>
          );
        },
      },
      {
        accessorKey: "lifecycle_status",
        header: "Status",
        cell: ({ row }) => {
          const c = row.original;
          if (isImmutable) {
            return (
              <SemanticBadge variant="dot" tone={lifecycleTone(c.lifecycle_status)}>
                {c.lifecycle_status}
              </SemanticBadge>
            );
          }
          return (
            <div onClick={(e) => e.stopPropagation()}>
              <SelectMenu
                size="sm"
                ariaLabel={`Status for ${c.external_case_key}`}
                value={c.lifecycle_status}
                onChange={(val) =>
                  updateCaseMutation.mutate({
                    caseId: c.id,
                    body: {
                      lifecycle_status: val as "draft" | "ready" | "archived",
                      clear_persona: false,
                      clear_fixture: false,
                      expected_draft_revision: activeVersion?.draft_revision,
                    },
                  })
                }
                options={[
                  { value: "draft", label: "draft" },
                  { value: "ready", label: "ready" },
                  { value: "archived", label: "archived" },
                ]}
              />
            </div>
          );
        },
      },
      {
        accessorKey: "business_domain",
        header: "Domain",
        cell: ({ row }) =>
          row.original.business_domain ? (
            <SemanticBadge variant="outline" tone="neutral">
              {row.original.business_domain}
            </SemanticBadge>
          ) : (
            <span className="text-xs text-[var(--ve-text-muted)]">—</span>
          ),
      },
      {
        id: "turns",
        header: "Turns",
        cell: ({ row }) => (
          <span className="font-mono text-xs tabular-nums text-[var(--ve-text-secondary)]">
            {row.original.turns?.length ?? 0}
          </span>
        ),
      },
      {
        id: "actions",
        header: "",
        cell: ({ row }) => (
          <div className="flex items-center justify-end gap-1">
            {!isImmutable && (
              <Button
                size="sm"
                variant="ghost"
                data-testid={`edit-case-${row.original.external_case_key}`}
                onClick={(e) => {
                  e.stopPropagation();
                  setCaseModalServerError(null);
                  setEditingModalCase(row.original);
                  setCaseModalOpen(true);
                }}
              >
                <Pencil className="h-3 w-3" />
                {t.editCase}
              </Button>
            )}
            <Button
              size="sm"
              variant="ghost"
              onClick={(e) => {
                e.stopPropagation();
                setDrawerCase(row.original);
              }}
            >
              {t.details}
            </Button>
          </div>
        ),
      },
    ],
    [
      expandedIds,
      editingCaseId,
      inlineTitle,
      isImmutable,
      activeVersion?.draft_revision,
      locale,
      t,
      updateCaseMutation,
    ],
  );

  const table = useReactTable({
    data: casesData,
    columns,
    getCoreRowModel: getCoreRowModel(),
    getRowId: (row) => row.id,
  });

  if (!activeProjectId) {
    return (
      <EmptyState
        title={
          locale === "vi"
            ? "Chọn dự án để quản lý Datasets"
            : "Select a project to manage Datasets"
        }
        description="Choose an active project from the left sidebar."
      />
    );
  }

  return (
    <div className="space-y-4">
      <PageHeader
        title={locale === "vi" ? "Datasets, Test Cases & Rules" : "Datasets, Test Cases & Rules"}
        subtitle={
          locale === "vi"
            ? "No-code First: xây dựng test case đa lượt, nhập/xuất 4 định dạng, biến/persona/fixture và phiên bản bất biến."
            : "No-code First: visual multi-turn builder, 4-format lossless import/export, variable previews, and immutable snapshots."
        }
        actions={
          <Button
            size="sm"
            variant="primary"
            data-testid="open-create-dataset"
            onClick={() => setCreateDsOpen(true)}
          >
            <Plus className="h-3.5 w-3.5" />
            {locale === "vi" ? "Tạo Dataset" : "New Dataset"}
          </Button>
        }
      />

      <ErrorBanner message={errorMsg} />

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
        {/* Left Dataset Rail */}
        <Card className="p-3 lg:col-span-3">
          <div className="mb-2 flex items-center justify-between">
            <span className="text-[11px] font-semibold tracking-wider text-[var(--ve-text-muted)] uppercase">
              Datasets ({datasetsQuery.data?.length ?? 0})
            </span>
          </div>
          {(datasetsQuery.data ?? []).length === 0 ? (
            <p className="py-4 text-xs text-[var(--ve-text-muted)]">
              No datasets yet. Click &ldquo;New Dataset&rdquo; to start a Draft v1.
            </p>
          ) : (
            <div className="space-y-1">
              {(datasetsQuery.data ?? []).map((ds) => {
                const isSel = ds.id === selectedDatasetId;
                return (
                  <button
                    key={ds.id}
                    type="button"
                    onClick={() => {
                      setSelectedDatasetId(ds.id);
                      setSelectedVersionId(null);
                      setPage(1);
                    }}
                    className={`flex w-full cursor-pointer flex-col rounded-lg px-2.5 py-2 text-left transition-colors ${
                      isSel
                        ? "bg-[var(--ve-bg-muted)] text-[var(--ve-text-primary)]"
                        : "text-[var(--ve-text-secondary)] hover:bg-[var(--ve-bg-subtle)]"
                    }`}
                  >
                    <span className="truncate text-[13px] font-medium">{ds.name}</span>
                    <span className="mt-0.5 flex items-center gap-2 font-mono text-[11px] text-[var(--ve-text-muted)] tabular-nums">
                      <span>{ds.draft_case_count} draft</span>
                      <span>·</span>
                      <span>{ds.published_version_count} pub</span>
                    </span>
                  </button>
                );
              })}
            </div>
          )}
        </Card>

        {/* Right Main Workspace */}
        <div className="space-y-3 lg:col-span-9">
          {!activeDataset ? (
            <EmptyState
              title="No dataset selected"
              description="Create or select a dataset from the left panel."
            />
          ) : (
            <>
              <Card className="flex flex-wrap items-center justify-between gap-3 p-3">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-sm font-semibold text-[var(--ve-text-primary)]">
                    {activeDataset.name}
                  </span>
                  {activeVersion && (
                    <>
                      <SemanticBadge
                        variant="dot"
                        tone={activeVersion.status === "published" ? "pass" : "uncertain"}
                      >
                        {`v${activeVersion.version_number} (${activeVersion.status})`}
                      </SemanticBadge>
                      {activeVersion.is_immutable ? (
                        <span className="inline-flex items-center gap-1 rounded border border-[var(--ve-border-default)] px-2 py-0.5 font-mono text-[11px] text-[var(--ve-text-muted)]">
                          <Lock className="h-3 w-3" />
                          Immutable · {(activeVersion.content_hash ?? "").slice(0, 10)}
                        </span>
                      ) : (
                        <span className="font-mono text-[11px] text-[var(--ve-text-muted)] tabular-nums">
                          rev {activeVersion.draft_revision}
                        </span>
                      )}
                    </>
                  )}
                </div>

                <div className="flex flex-wrap items-center gap-2">
                  {activeVersion && !activeVersion.is_immutable ? (
                    <Button
                      size="sm"
                      variant="primary"
                      data-testid="open-publish-dataset"
                      onClick={() => setPublishConfirmOpen(true)}
                    >
                      <GitBranch className="h-3.5 w-3.5" />
                      {t.publishSnapshot}
                    </Button>
                  ) : (
                    !activeDataset.current_draft_version_id && (
                      <Button
                        size="sm"
                        variant="primary"
                        data-testid="create-cow-draft"
                        onClick={() => newDraftMutation.mutate(activeVersion?.id)}
                        disabled={newDraftMutation.isPending}
                      >
                        <Copy className="h-3.5 w-3.5" />
                        {t.newDraftCow}
                      </Button>
                    )
                  )}
                  {activeVersion?.is_immutable && (
                    <Button
                      size="sm"
                      variant="secondary"
                      data-testid="dataset-next-go-runs"
                      onClick={() =>
                        openTab({
                          id: buildCanonicalTabId("runs", activeProjectId),
                          kind: "runs",
                          titleKey: "navRuns",
                          projectId: activeProjectId ?? undefined,
                          closable: true,
                        })
                      }
                    >
                      {t.goToRunsCta} →
                    </Button>
                  )}
                  {activeVersion && (
                    <a
                      href={`${API_BASE}/api/v1/dataset-versions/${activeVersion.id}/export?format=xlsx`}
                      target="_blank"
                      rel="noreferrer"
                      className="inline-flex h-8 items-center gap-1.5 rounded-md border border-[var(--ve-border-default)] bg-[var(--ve-bg-elevated)] px-2.5 text-xs font-medium text-[var(--ve-text-primary)] hover:bg-[var(--ve-bg-subtle)]"
                    >
                      <Download className="h-3.5 w-3.5" />
                      {t.exportXlsx}
                    </a>
                  )}
                </div>
              </Card>

              {/* Horizontal Section Tabs */}
              <div
                role="tablist"
                aria-label="Dataset sections"
                className="flex items-center gap-1 border-b border-[var(--ve-border-default)]"
              >
                {(
                  [
                    { id: "cases", label: t.tabCases },
                    { id: "versions", label: t.tabVersions },
                    { id: "variables", label: t.tabVariables },
                    { id: "suites", label: t.tabSuites },
                    {
                      id: "integration",
                      label: locale === "vi" ? "Tích hợp Workbook" : "Workbook Prep",
                    },
                  ] as const
                ).map((tb) => (
                  <button
                    key={tb.id}
                    type="button"
                    role="tab"
                    data-testid={`dataset-tab-${tb.id}`}
                    aria-selected={subTab === tb.id}
                    onClick={() => setSubTab(tb.id)}
                    className={`cursor-pointer border-b-2 px-3 py-2 text-xs font-medium transition-colors ${
                      subTab === tb.id
                        ? "border-[var(--ve-text-primary)] text-[var(--ve-text-primary)]"
                        : "border-transparent text-[var(--ve-text-muted)] hover:text-[var(--ve-text-primary)]"
                    }`}
                  >
                    {tb.label}
                  </button>
                ))}
              </div>

              {/* TAB 1: CASES GRID */}
              {subTab === "cases" && (
                <div className="space-y-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex flex-wrap items-center gap-2">
                      <div className="relative w-56">
                        <Search className="pointer-events-none absolute top-2 left-2.5 h-3.5 w-3.5 text-[var(--ve-text-muted)]" />
                        <Input
                          className="h-8 pl-8 text-xs"
                          placeholder="Search key, title, domain..."
                          value={searchQuery}
                          onChange={(e) => {
                            setSearchQuery(e.target.value);
                            setPage(1);
                          }}
                        />
                      </div>
                      <SelectMenu
                        size="sm"
                        ariaLabel="Filter lifecycle status"
                        value={lifecycleFilter}
                        onChange={(val) => {
                          setLifecycleFilter(val);
                          setPage(1);
                        }}
                        options={[
                          { value: "all", label: "All statuses" },
                          { value: "ready", label: "ready" },
                          { value: "draft", label: "draft" },
                          { value: "archived", label: "archived" },
                        ]}
                      />
                      <SelectMenu
                        size="sm"
                        ariaLabel="Sort by"
                        value={`${sortBy}:${sortDir}`}
                        onChange={(val) => {
                          const [sb, sd] = val.split(":");
                          setSortBy(sb);
                          setSortDir(sd as "asc" | "desc");
                        }}
                        options={[
                          { value: "external_case_key:asc", label: "Key (A-Z)" },
                          { value: "external_case_key:desc", label: "Key (Z-A)" },
                          { value: "title:asc", label: "Title (A-Z)" },
                          { value: "updated_at:desc", label: "Recently Updated" },
                        ]}
                      />
                      <Checkbox
                        label="Duplicates only"
                        className="items-center"
                        checked={duplicatesOnly}
                        onChange={(e) => {
                          setDuplicatesOnly(e.target.checked);
                          setPage(1);
                        }}
                      />
                    </div>

                    {!isImmutable && (
                      <div className="flex items-center gap-2">
                        <Button
                          size="sm"
                          variant="secondary"
                          data-testid="open-import-modal"
                          onClick={() => {
                            setImportPreview(null);
                            setImportOpen(true);
                          }}
                        >
                          <Upload className="h-3.5 w-3.5" />
                          Import Wizard
                        </Button>
                        <Button
                          size="sm"
                          variant="primary"
                          data-testid="open-create-case"
                          onClick={() => {
                            setCaseModalServerError(null);
                            setEditingModalCase(null);
                            setCaseModalOpen(true);
                          }}
                        >
                          <Plus className="h-3.5 w-3.5" />
                          {t.addCase}
                        </Button>
                      </div>
                    )}
                  </div>

                  <div className="overflow-x-auto rounded-lg border border-[var(--ve-border-default)] bg-[var(--ve-bg-elevated)]">
                    <table className="w-full border-collapse text-left text-[13px]">
                      <thead className="border-b border-[var(--ve-border-default)] bg-[var(--ve-bg-subtle)] text-xs font-medium text-[var(--ve-text-muted)]">
                        {table.getHeaderGroups().map((hg) => (
                          <tr key={hg.id} className="h-[var(--ve-row-header)]">
                            {hg.headers.map((header) => (
                              <th key={header.id} className="px-3 font-medium">
                                {header.isPlaceholder
                                  ? null
                                  : flexRender(header.column.columnDef.header, header.getContext())}
                              </th>
                            ))}
                          </tr>
                        ))}
                      </thead>
                      <tbody className="divide-y divide-[var(--ve-border-subtle)]">
                        {casesQuery.isLoading ? (
                          <tr>
                            <td
                              colSpan={columns.length}
                              className="px-3 py-6 text-center text-xs text-[var(--ve-text-muted)]"
                            >
                              Loading test cases...
                            </td>
                          </tr>
                        ) : table.getRowModel().rows.length === 0 ? (
                          <tr>
                            <td
                              colSpan={columns.length}
                              className="px-3 py-8 text-center text-xs text-[var(--ve-text-muted)]"
                            >
                              No test cases match the current filter.
                            </td>
                          </tr>
                        ) : (
                          table.getRowModel().rows.map((row) => {
                            const isOpen = Boolean(expandedIds[row.original.id]);
                            return (
                              <Fragment key={row.id}>
                                <tr
                                  data-testid={`case-row-${row.original.external_case_key}`}
                                  className="h-[var(--ve-row-data)] hover:bg-[var(--ve-bg-subtle)]"
                                >
                                  {row.getVisibleCells().map((cell) => (
                                    <td key={cell.id} className="px-3">
                                      {flexRender(cell.column.columnDef.cell, cell.getContext())}
                                    </td>
                                  ))}
                                </tr>
                                {isOpen && (
                                  <tr className="bg-[var(--ve-bg-subtle)]/70">
                                    <td colSpan={columns.length} className="px-6 py-3">
                                      <div className="space-y-2">
                                        {(row.original.turns ?? []).map((turn) => (
                                          <div
                                            key={turn.id}
                                            className="rounded-md border border-[var(--ve-border-default)] bg-[var(--ve-bg-elevated)] p-2.5 text-xs"
                                          >
                                            <div className="flex items-center justify-between">
                                              <span className="font-mono font-semibold text-[var(--ve-text-primary)]">
                                                Turn #{turn.turn_index} ({turn.input_type})
                                              </span>
                                              {turn.expected_behavior && (
                                                <span className="text-[var(--ve-text-muted)]">
                                                  Expected: {turn.expected_behavior}
                                                </span>
                                              )}
                                            </div>
                                            <pre className="mt-1.5 overflow-x-auto rounded bg-[var(--ve-bg-subtle)] p-2 font-mono text-[11px] text-[var(--ve-text-secondary)]">
                                              {turn.input_type === "text" &&
                                              typeof turn.input_payload?.text === "string"
                                                ? turn.input_payload.text
                                                : JSON.stringify(turn.input_payload, null, 2)}
                                            </pre>
                                          </div>
                                        ))}
                                      </div>
                                    </td>
                                  </tr>
                                )}
                              </Fragment>
                            );
                          })
                        )}
                      </tbody>
                    </table>
                  </div>

                  <div className="flex items-center justify-between text-xs text-[var(--ve-text-muted)]">
                    <span className="font-mono tabular-nums">
                      Total: {casesQuery.data?.total ?? 0} case(s) · Page {page}
                    </span>
                    <div className="flex items-center gap-2">
                      <SelectMenu
                        size="sm"
                        align="right"
                        ariaLabel="Page size"
                        value={String(pageSize)}
                        onChange={(val) => {
                          setPageSize(Number(val));
                          setPage(1);
                        }}
                        options={[
                          { value: "25", label: "25 / page" },
                          { value: "50", label: "50 / page" },
                          { value: "100", label: "100 / page" },
                        ]}
                      />
                      <Button
                        size="sm"
                        variant="secondary"
                        disabled={page <= 1}
                        onClick={() => setPage((p) => Math.max(1, p - 1))}
                      >
                        Prev
                      </Button>
                      <Button
                        size="sm"
                        variant="secondary"
                        disabled={page * pageSize >= (casesQuery.data?.total ?? 0)}
                        onClick={() => setPage((p) => p + 1)}
                      >
                        Next
                      </Button>
                    </div>
                  </div>
                </div>
              )}

              {/* TAB 2: VERSIONS HISTORY */}
              {subTab === "versions" && (
                <Card className="divide-y divide-[var(--ve-border-subtle)] p-0">
                  {(versionsQuery.data ?? []).map((v) => (
                    <div
                      key={v.id}
                      data-testid={`dataset-version-v${v.version_number}`}
                      className="flex flex-wrap items-center justify-between gap-3 p-3 text-xs"
                    >
                      <div className="space-y-1">
                        <div className="flex items-center gap-2">
                          <span className="font-mono font-semibold text-[var(--ve-text-primary)]">
                            v{v.version_number}
                          </span>
                          <SemanticBadge
                            variant="dot"
                            tone={v.status === "published" ? "pass" : "uncertain"}
                          >
                            {v.status}
                          </SemanticBadge>
                          <span className="font-mono text-[var(--ve-text-muted)] tabular-nums">
                            {v.case_count} cases ({v.ready_case_count} ready)
                          </span>
                        </div>
                        {v.content_hash && (
                          <p className="font-mono text-[11px] text-[var(--ve-text-muted)]">
                            sha256: {v.content_hash}
                          </p>
                        )}
                      </div>
                      <div className="flex items-center gap-2">
                        <Button
                          size="sm"
                          variant={activeVersion?.id === v.id ? "primary" : "secondary"}
                          onClick={() => {
                            setSelectedVersionId(v.id);
                            setSubTab("cases");
                          }}
                        >
                          {activeVersion?.id === v.id ? "Viewing" : "Inspect"}
                        </Button>
                        {(["xlsx", "csv", "json", "jsonl"] as const).map((fmt) => (
                          <a
                            key={fmt}
                            href={`${API_BASE}/api/v1/dataset-versions/${v.id}/export?format=${fmt}`}
                            target="_blank"
                            rel="noreferrer"
                            className="inline-flex h-7 items-center gap-1 rounded border border-[var(--ve-border-default)] px-2 text-[11px] uppercase hover:bg-[var(--ve-bg-subtle)]"
                          >
                            <FileSpreadsheet className="h-3 w-3" />
                            {fmt}
                          </a>
                        ))}
                      </div>
                    </div>
                  ))}
                </Card>
              )}

              {/* TAB 3: VARIABLES, DEFAULT PERSONA, PERSONAS, FIXTURES, DOCUMENTS/RULES */}
              {subTab === "variables" && (
                <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
                  <Card className="space-y-3 p-4">
                    <div className="flex items-center justify-between">
                      <h3 className="text-xs font-semibold uppercase tracking-wider text-[var(--ve-text-muted)]">
                        Dataset Defaults & Variables
                      </h3>
                      <Button
                        size="sm"
                        variant="secondary"
                        data-testid="run-var-preview-btn"
                        onClick={() => previewVariablesMutation.mutate(undefined)}
                      >
                        <Sparkles className="h-3.5 w-3.5" />
                        Preview Resolution
                      </Button>
                    </div>

                    <FormField label="Dataset Default Persona">
                      <SelectMenu
                        size="md"
                        ariaLabel="Dataset Default Persona"
                        disabled={isImmutable}
                        value={draftDefaultPersonaId}
                        onChange={setDraftDefaultPersonaId}
                        className="w-full"
                        options={[
                          { value: "", label: "None" },
                          ...personas.map((p) => ({
                            value: p.id,
                            label: `${p.name} (${p.persona_key} · v${p.version_number} · ${p.status})`,
                          })),
                        ]}
                      />
                    </FormField>

                    <VariableBuilder
                      label={t.datasetDefaultsVars}
                      locale={locale}
                      entries={draftVarEntries}
                      onChange={setDraftVarEntries}
                      onValidityChange={(ok) => setDraftVarsValid(ok)}
                      disabled={isImmutable}
                      addButtonTestId="add-dataset-var-btn"
                      testIdPrefix="dataset-vars"
                    />

                    {!isImmutable && (
                      <Button
                        size="sm"
                        variant="primary"
                        data-testid="save-dataset-vars-btn"
                        onClick={() => saveDraftSettingsMutation.mutate()}
                        disabled={saveDraftSettingsMutation.isPending || !draftVarsValid}
                      >
                        {t.saveDatasetSettings}
                      </Button>
                    )}

                    {varPreviewResult && (
                      <div
                        data-testid="var-preview-output"
                        className="rounded-md border border-[var(--ve-border-default)] bg-[var(--ve-bg-subtle)] p-2.5 text-xs"
                      >
                        <p className="font-semibold">
                          Preview ({varPreviewResult.all_valid ? "All Valid" : "Has Errors"})
                        </p>
                        <pre className="mt-1 max-h-40 overflow-auto font-mono text-[11px]">
                          {JSON.stringify(varPreviewResult.cases, null, 2)}
                        </pre>
                      </div>
                    )}
                  </Card>

                  <Card className="space-y-3 p-4">
                    <h3 className="text-xs font-semibold uppercase tracking-wider text-[var(--ve-text-muted)]">
                      Personas ({personas.length}) & Fixtures ({fixtures.length})
                    </h3>
                    <div className="grid grid-cols-2 gap-2">
                      <Input
                        className="h-8 text-xs"
                        name="persona_key"
                        placeholder="persona_key"
                        value={personaKey}
                        onChange={(e) => setPersonaKey(e.target.value)}
                      />
                      <Input
                        className="h-8 text-xs"
                        name="persona_name"
                        placeholder="Persona name"
                        value={personaName}
                        onChange={(e) => setPersonaName(e.target.value)}
                      />
                    </div>
                    <VariableBuilder
                      label={t.personaAttributes}
                      locale={locale}
                      entries={personaAttrEntries}
                      onChange={setPersonaAttrEntries}
                      allowJsonToggle={false}
                      addButtonTestId="add-persona-attr-btn"
                      testIdPrefix="persona-attrs"
                    />
                    <Button
                      size="sm"
                      variant="secondary"
                      data-testid="create-persona-btn"
                      disabled={!personaKey.trim() || !personaName.trim()}
                      onClick={() => createPersonaMutation.mutate()}
                    >
                      {t.addPersonaVersion}
                    </Button>

                    <div className="space-y-2 border-t border-[var(--ve-border-subtle)] pt-3">
                      <div className="grid grid-cols-2 gap-2">
                        <Input
                          className="h-8 text-xs"
                          placeholder="fixture_key"
                          value={fixtureKey}
                          onChange={(e) => setFixtureKey(e.target.value)}
                        />
                        <Input
                          className="h-8 text-xs"
                          placeholder="Fixture name"
                          value={fixtureName}
                          onChange={(e) => setFixtureName(e.target.value)}
                        />
                      </div>
                      <Input
                        className="h-8 text-xs"
                        placeholder="Manual setup instructions (hooks deferred to Phase 4)"
                        value={fixtureManual}
                        onChange={(e) => setFixtureManual(e.target.value)}
                      />
                      <VariableBuilder
                        label={t.fixtureSetupSpec}
                        locale={locale}
                        entries={fixtureSetupEntries}
                        onChange={setFixtureSetupEntries}
                        allowJsonToggle={false}
                        addButtonTestId="add-fixture-setup-btn"
                        testIdPrefix="fixture-setup"
                      />
                      <VariableBuilder
                        label={t.fixtureTeardownSpec}
                        locale={locale}
                        entries={fixtureTeardownEntries}
                        onChange={setFixtureTeardownEntries}
                        allowJsonToggle={false}
                        addButtonTestId="add-fixture-teardown-btn"
                        testIdPrefix="fixture-teardown"
                      />
                      <Button
                        size="sm"
                        variant="secondary"
                        data-testid="create-fixture-btn"
                        disabled={!fixtureKey.trim() || !fixtureName.trim()}
                        onClick={() => createFixtureMutation.mutate()}
                      >
                        {t.addFixtureVersion}
                      </Button>
                    </div>
                  </Card>

                  <Card className="space-y-3 p-4 md:col-span-2">
                    <h3 className="text-xs font-semibold uppercase tracking-wider text-[var(--ve-text-muted)]">
                      Documents ({documentsQuery.data?.length ?? 0}) & Rule Versions ({rules.length})
                    </h3>
                    <div className="grid grid-cols-1 gap-2 sm:grid-cols-5">
                      <Input
                        className="h-8 text-xs"
                        name="doc_title"
                        placeholder="Document title"
                        value={docTitle}
                        onChange={(e) => setDocTitle(e.target.value)}
                      />
                      <Input
                        className="h-8 text-xs"
                        name="rule_code"
                        placeholder="Rule code (e.g. R-01)"
                        value={ruleCode}
                        onChange={(e) => setRuleCode(e.target.value)}
                      />
                      <Input
                        className="h-8 text-xs"
                        name="rule_title"
                        placeholder="Rule title"
                        value={ruleTitle}
                        onChange={(e) => setRuleTitle(e.target.value)}
                      />
                      <SelectMenu
                        size="sm"
                        ariaLabel="Rule severity"
                        value={ruleSeverity}
                        onChange={(val) =>
                          setRuleSeverity(val as "critical" | "major" | "minor")
                        }
                        options={[
                          { value: "critical", label: "critical" },
                          { value: "major", label: "major" },
                          { value: "minor", label: "minor" },
                        ]}
                      />
                      <Button
                        size="sm"
                        variant="secondary"
                        data-testid="create-doc-rule-btn"
                        disabled={!docTitle.trim() || !ruleCode.trim() || !ruleTitle.trim()}
                        onClick={() => createDocRuleMutation.mutate()}
                      >
                        Create Doc & Rule
                      </Button>
                    </div>
                    <div className="flex flex-wrap gap-2">
                      {rules.map((r) => (
                        <SemanticBadge
                          key={r.id}
                          variant="outline"
                          tone={r.severity === "critical" ? "fail" : "neutral"}
                        >
                          {`${r.rule_code} v${r.version_number} (${r.severity})`}
                        </SemanticBadge>
                      ))}
                    </div>
                  </Card>
                </div>
              )}

              {/* TAB 4: VISUAL SUITES */}
              {subTab === "suites" && (
                <SuitesPanel
                  suites={suitesQuery.data ?? []}
                  rules={rules}
                  activeVersion={activeVersion}
                  locale={locale}
                  onCreateSuite={(p) => createSuiteMutation.mutate(p)}
                  onResolveSuite={(id) => resolveSuiteMutation.mutate(id)}
                  resolveResult={suiteResolveResult}
                  isCreating={createSuiteMutation.isPending}
                />
              )}

              {/* TAB 5: PHASE 4.0 WORKBOOK & INTEGRATION PREPARATION */}
              {subTab === "integration" && activeProjectId && (
                <IntegrationPrepPanel
                  projectId={activeProjectId}
                  dataset={activeDataset}
                  activeVersion={activeVersion}
                  locale={locale}
                  onRequestPublish={() => setPublishConfirmOpen(true)}
                />
              )}
            </>
          )}
        </div>
      </div>

      {/* Create Dataset Dialog */}
      <ModalDialog
        open={createDsOpen}
        onOpenChange={(open) => {
          if (!open) setCreateDsOpen(false);
        }}
        title="Create Dataset"
        description="Starts at Draft v1. Optionally attach a Dataset Default Persona."
      >
        <form
          onSubmit={(e) => {
            e.preventDefault();
            createDatasetMutation.mutate();
          }}
          className="space-y-3"
        >
          <FormField label="Dataset Name" htmlFor="ds-name" required>
            <Input
              id="ds-name"
              name="dataset_name"
              value={dsName}
              onChange={(e) => setDsName(e.target.value)}
              required
            />
          </FormField>
          <FormField label="Description" htmlFor="ds-desc">
            <Input
              id="ds-desc"
              name="dataset_desc"
              value={dsDesc}
              onChange={(e) => setDsDesc(e.target.value)}
            />
          </FormField>
          {personas.length > 0 && (
            <FormField label="Default Persona (Optional)">
              <SelectMenu
                size="md"
                ariaLabel="Default Persona (Optional)"
                value={dsDefaultPersonaId}
                onChange={setDsDefaultPersonaId}
                className="w-full"
                options={[
                  { value: "", label: "None" },
                  ...personas.map((p) => ({
                    value: p.id,
                    label: `${p.name} (${p.persona_key} · v${p.version_number})`,
                  })),
                ]}
              />
            </FormField>
          )}
          <div className="flex justify-end gap-2 pt-2">
            <Button type="button" variant="secondary" onClick={() => setCreateDsOpen(false)}>
              Cancel
            </Button>
            <Button type="submit" variant="primary" disabled={createDatasetMutation.isPending}>
              Create
            </Button>
          </div>
        </form>
      </ModalDialog>

      {/* Modular No-code First Case Builder Modal (Create & Full Saved Draft Edit) */}
      <CaseBuilderModal
        open={caseModalOpen}
        onOpenChange={(open) => {
          setCaseModalOpen(open);
          if (!open) {
            setEditingModalCase(null);
            setCaseModalServerError(null);
          }
        }}
        editingCase={editingModalCase}
        draftRevision={activeVersion?.draft_revision}
        locale={locale}
        personas={personas}
        fixtures={fixtures}
        rules={rules}
        datasetDefaultPersonaId={activeVersion?.default_persona_id ?? null}
        datasetVariables={activeDatasetVariables}
        serverError={caseModalServerError}
        onSubmitCreate={(payload) => createCaseMutation.mutate(payload)}
        onSubmitEdit={(caseId, body) => updateCaseMutation.mutate({ caseId, body })}
        isSubmitting={createCaseMutation.isPending || updateCaseMutation.isPending}
      />

      {/* Modular 3-Step Visual Import Wizard */}
      <ImportWizardModal
        open={importOpen}
        onOpenChange={setImportOpen}
        apiBase={API_BASE}
        locale={locale}
        rules={rules}
        personas={personas}
        fixtures={fixtures}
        preview={importPreview}
        isPreviewing={importPreviewMutation.isPending}
        isCommitting={importCommitMutation.isPending}
        onRunPreview={(args) => importPreviewMutation.mutate(args)}
        onConfirmCommit={(args) => importCommitMutation.mutate(args)}
      />

      {/* Publish Confirmation Dialog */}
      <ModalDialog
        open={publishConfirmOpen}
        onOpenChange={(open) => {
          if (!open) setPublishConfirmOpen(false);
        }}
        title={t.publishConfirmTitle}
        description={t.publishConfirmDesc}
      >
        <div className="flex justify-end gap-2 pt-2">
          <Button variant="secondary" onClick={() => setPublishConfirmOpen(false)}>
            {t.cancel}
          </Button>
          <Button
            variant="primary"
            data-testid="confirm-publish-dataset"
            disabled={publishMutation.isPending}
            onClick={() => publishMutation.mutate()}
          >
            {t.confirmPublish}
          </Button>
        </div>
      </ModalDialog>

      {/* Case Details Drawer */}
      <Drawer
        open={Boolean(drawerCase)}
        onOpenChange={(open) => {
          if (!open) setDrawerCase(null);
        }}
        title={drawerCase ? `${drawerCase.external_case_key} — ${drawerCase.title}` : ""}
        description={
          isImmutable
            ? locale === "vi"
              ? "Phiên bản đã xuất bản (chỉ đọc)"
              : "Published snapshot (read-only)"
            : locale === "vi"
              ? "Chi tiết ca kiểm thử (bản nháp)"
              : "Draft test case details"
        }
      >
        {drawerCase && (
          <div className="space-y-3 text-xs" data-testid="case-detail-drawer-body">
            <div className="flex flex-wrap items-center gap-2">
              <SemanticBadge variant="dot" tone={lifecycleTone(drawerCase.lifecycle_status)}>
                {drawerCase.lifecycle_status}
              </SemanticBadge>
              {drawerCase.business_domain && (
                <SemanticBadge variant="outline" tone="neutral">
                  {drawerCase.business_domain}
                </SemanticBadge>
              )}
              <span className="font-mono text-[11px] text-[var(--ve-text-muted)]">
                fp: {drawerCase.input_fingerprint.slice(0, 12)}
              </span>
            </div>

            {drawerCase.variables && Object.keys(drawerCase.variables).length > 0 && (
              <div
                data-testid="case-detail-metadata"
                className="rounded-md border border-[var(--ve-border-default)] bg-[var(--ve-bg-subtle)] p-2.5"
              >
                <p className="font-semibold text-[var(--ve-text-primary)]">
                  {locale === "vi" ? "Metadata & biến ca kiểm thử" : "Case metadata & variables"}
                </p>
                <pre className="mt-1 overflow-x-auto rounded bg-[var(--ve-bg-canvas)] p-2 font-mono text-[11px]">
                  {JSON.stringify(drawerCase.variables, null, 2)}
                </pre>
              </div>
            )}

            {drawerCase.case_expected && Object.keys(drawerCase.case_expected).length > 0 && (
              <div className="rounded-md border border-[var(--ve-border-default)] bg-[var(--ve-bg-subtle)] p-2.5">
                <p className="font-semibold text-[var(--ve-text-primary)]">
                  {locale === "vi" ? "Kỳ vọng cấp hội thoại" : "Conversation expected criteria"}
                </p>
                <pre className="mt-1 overflow-x-auto rounded bg-[var(--ve-bg-canvas)] p-2 font-mono text-[11px]">
                  {JSON.stringify(drawerCase.case_expected, null, 2)}
                </pre>
              </div>
            )}

            <div>
              <p className="font-semibold text-[var(--ve-text-primary)]">
                {locale === "vi"
                  ? `Các lượt hội thoại (${drawerCase.turns?.length ?? 0})`
                  : `Conversation turns (${drawerCase.turns?.length ?? 0})`}
              </p>
              <div className="mt-1.5 space-y-2">
                {(drawerCase.turns ?? []).map((trn) => {
                  const preconds = (trn.preconditions ?? {}) as Record<string, unknown>;
                  const hasPreconds = Object.keys(preconds).length > 0;
                  const rawPrecondStr =
                    typeof preconds.raw === "string"
                      ? preconds.raw
                      : JSON.stringify(preconds);
                  const hasResetMarker =
                    Boolean(preconds.has_reset_marker) ||
                    preconds.session_policy === "new_session" ||
                    rawPrecondStr.includes("$RESET");
                  const inputText =
                    typeof trn.input_payload?.text === "string"
                      ? trn.input_payload.text
                      : null;

                  return (
                    <div
                      key={trn.id}
                      data-testid={`case-detail-turn-${trn.turn_index}`}
                      className="space-y-2 rounded-md border border-[var(--ve-border-default)] p-2.5"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <p className="font-mono font-semibold text-[var(--ve-text-primary)]">
                          {locale === "vi" ? `Lượt ${trn.turn_index}` : `Turn ${trn.turn_index}`} (
                          {trn.input_type})
                        </p>
                        {hasResetMarker && (
                          <SemanticBadge
                            tone="running"
                            variant="soft"
                            data-testid={`turn-reset-badge-${trn.turn_index}`}
                          >
                            {locale === "vi"
                              ? "Phiên mới ($RESET)"
                              : "New session ($RESET)"}
                          </SemanticBadge>
                        )}
                      </div>

                      {hasPreconds && (
                        <div
                          data-testid={`turn-preconditions-${trn.turn_index}`}
                          className="rounded border border-[var(--ve-border-subtle)] bg-[var(--ve-bg-subtle)] p-2"
                        >
                          <p className="text-[11px] font-medium text-[var(--ve-text-secondary)]">
                            {locale === "vi"
                              ? "Tiền điều kiện & Metadata"
                              : "Preconditions & metadata"}
                          </p>
                          <pre className="mt-1 overflow-x-auto font-mono text-[11px] text-[var(--ve-text-primary)]">
                            {JSON.stringify(preconds, null, 2)}
                          </pre>
                        </div>
                      )}

                      <div>
                        <p className="text-[11px] font-medium text-[var(--ve-text-secondary)]">
                          {locale === "vi" ? "Đầu vào (Input)" : "Input"}
                        </p>
                        {inputText && Object.keys(trn.input_payload).length === 1 ? (
                          <p className="mt-1 whitespace-pre-wrap rounded bg-[var(--ve-bg-subtle)] p-2 text-xs text-[var(--ve-text-primary)]">
                            {inputText}
                          </p>
                        ) : (
                          <pre className="mt-1 overflow-x-auto rounded bg-[var(--ve-bg-subtle)] p-2 font-mono text-[11px]">
                            {JSON.stringify(trn.input_payload, null, 2)}
                          </pre>
                        )}
                      </div>

                      <div>
                        <p className="text-[11px] font-medium text-[var(--ve-text-secondary)]">
                          {locale === "vi" ? "Hành vi kỳ vọng (Expected)" : "Expected behavior"}
                        </p>
                        <p className="mt-1 whitespace-pre-wrap text-[var(--ve-text-primary)]">
                          {trn.expected_behavior ||
                            (locale === "vi" ? "Chưa thiết lập" : "Not specified")}
                        </p>
                      </div>

                      {trn.expected_output && Object.keys(trn.expected_output).length > 0 && (
                        <div>
                          <p className="text-[11px] font-medium text-[var(--ve-text-secondary)]">
                            {locale === "vi" ? "Đầu ra kỳ vọng (JSON)" : "Expected output (JSON)"}
                          </p>
                          <pre className="mt-1 overflow-x-auto rounded bg-[var(--ve-bg-subtle)] p-2 font-mono text-[11px]">
                            {JSON.stringify(trn.expected_output, null, 2)}
                          </pre>
                        </div>
                      )}

                      {(trn.structured_assertions?.length ?? 0) > 0 && (
                        <div>
                          <p className="text-[11px] font-medium text-[var(--ve-text-secondary)]">
                            {locale === "vi" ? "Ràng buộc kiểm tra" : "Structured assertions"}
                          </p>
                          <pre className="mt-1 overflow-x-auto rounded bg-[var(--ve-bg-subtle)] p-2 font-mono text-[11px]">
                            {JSON.stringify(trn.structured_assertions, null, 2)}
                          </pre>
                        </div>
                      )}
                    </div>
                  );
                })}
              </div>
            </div>
            <div className="flex flex-wrap gap-2">
              {!isImmutable && (
                <Button
                  size="sm"
                  variant="primary"
                  onClick={() => {
                    setCaseModalServerError(null);
                    setEditingModalCase(drawerCase);
                    setCaseModalOpen(true);
                    setDrawerCase(null);
                  }}
                >
                  <Pencil className="h-3.5 w-3.5" />
                  {t.editCase}
                </Button>
              )}
              <Button
                size="sm"
                variant="secondary"
                onClick={() => {
                  previewVariablesMutation.mutate(drawerCase.id);
                  setSubTab("variables");
                  setDrawerCase(null);
                }}
              >
                <Sparkles className="h-3.5 w-3.5" />
                {t.previewCaseVars}
              </Button>
            </div>
          </div>
        )}
      </Drawer>
    </div>
  );
}
