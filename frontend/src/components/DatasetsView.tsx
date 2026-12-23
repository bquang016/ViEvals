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
  Layers,
  Lock,
  Plus,
  Search,
  Sparkles,
  Upload,
} from "lucide-react";
import { Fragment, useEffect, useMemo, useState } from "react";
import { apiClient, normalizeApiError } from "../api/client";
import type { components } from "../api/schema";
import { useAppStore } from "../store/useAppStore";
import { EmptyState, ErrorBanner, PageHeader } from "./shared";
import {
  Button,
  Card,
  Drawer,
  FormField,
  Input,
  ModalDialog,
  Select,
  SemanticBadge,
  Textarea,
  useToast,
} from "./ui";

type DatasetResponse = components["schemas"]["DatasetResponse"];
type DatasetVersionResponse = components["schemas"]["DatasetVersionResponse"];
type TestCaseResponse = components["schemas"]["TestCaseResponse"];
type ImportPreviewResponse = components["schemas"]["ImportPreviewResponse"];
type VariablePreviewResponse = components["schemas"]["VariablePreviewResponse"];

type SubTab = "cases" | "versions" | "variables" | "suites";
type ImportFmt = "xlsx" | "csv" | "json" | "jsonl";

const API_BASE = import.meta.env.VITE_API_BASE_URL || "http://127.0.0.1:8100";

function fileToBase64(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => {
      const result = String(reader.result || "");
      const idx = result.indexOf(",");
      resolve(idx >= 0 ? result.slice(idx + 1) : result);
    };
    reader.onerror = () => reject(new Error("Failed to read file"));
    reader.readAsDataURL(file);
  });
}

function lifecycleTone(status: string): "pass" | "uncertain" | "neutral" {
  if (status === "ready") return "pass";
  if (status === "draft") return "uncertain";
  return "neutral";
}

export function DatasetsView() {
  const queryClient = useQueryClient();
  const { activeProjectId, locale } = useAppStore();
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

  const [createCaseOpen, setCreateCaseOpen] = useState(false);
  const [caseMode, setCaseMode] = useState<"nocode" | "json">("nocode");
  const [newCaseKey, setNewCaseKey] = useState("TC-001");
  const [newCaseTitle, setNewCaseTitle] = useState("");
  const [newCaseDomain, setNewCaseDomain] = useState("general");
  const [newCaseStatus, setNewCaseStatus] = useState<"draft" | "ready">("ready");
  const [newTurn1Text, setNewTurn1Text] = useState("");
  const [newTurn2Text, setNewTurn2Text] = useState("");
  const [newExpectedBehavior, setNewExpectedBehavior] = useState("");
  const [newCaseJson, setNewCaseJson] = useState(
    JSON.stringify(
      {
        external_case_key: "TC-JSON-01",
        title: "Synthetic JSON Case",
        lifecycle_status: "ready",
        business_domain: "api_json",
        variables: { currency: "VND" },
        turns: [
          {
            turn_index: 1,
            input_type: "json",
            input_payload: { action: "quote", currency: "{{currency}}" },
            expected_behavior: "Return valid quote",
          },
        ],
      },
      null,
      2,
    ),
  );

  const [publishConfirmOpen, setPublishConfirmOpen] = useState(false);

  // Import modal state
  const [importOpen, setImportOpen] = useState(false);
  const [importFmt, setImportFmt] = useState<ImportFmt>("csv");
  const [importB64, setImportB64] = useState("");
  const [importMappingJson, setImportMappingJson] = useState("{}");
  const [importPreview, setImportPreview] = useState<ImportPreviewResponse | null>(null);
  const [skipDuplicates, setSkipDuplicates] = useState(false);

  // Variable preview & resources state
  const [draftVarsText, setDraftVarsText] = useState("{}");
  const [varPreviewResult, setVarPreviewResult] = useState<VariablePreviewResponse | null>(null);
  const [personaKey, setPersonaKey] = useState("");
  const [personaName, setPersonaName] = useState("");
  const [personaAttrs, setPersonaAttrs] = useState('{"tier":"gold"}');
  const [fixtureKey, setFixtureKey] = useState("");
  const [fixtureName, setFixtureName] = useState("");
  const [fixtureManual, setFixtureManual] = useState("");
  const [docTitle, setDocTitle] = useState("");
  const [ruleCode, setRuleCode] = useState("");
  const [ruleTitle, setRuleTitle] = useState("");
  const [suiteName, setSuiteName] = useState("");
  const [suiteType, setSuiteType] = useState<
    "business" | "smoke" | "regression" | "guardrail" | "custom"
  >("smoke");
  const [suiteStatusRule, setSuiteStatusRule] = useState("ready");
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
      setDraftVarsText(JSON.stringify(activeVersion.variables ?? {}, null, 2));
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
        body: { name: dsName.trim(), description: dsDesc.trim() },
      });
      if (error || !data) throw normalizeApiError(error);
      return data;
    },
    onSuccess: (created) => {
      setCreateDsOpen(false);
      setDsName("");
      setDsDesc("");
      setSelectedDatasetId(created.id);
      setSelectedVersionId(created.current_draft_version_id ?? null);
      void queryClient.invalidateQueries({ queryKey: ["datasets", activeProjectId] });
      pushToast({ tone: "success", title: "Dataset created", description: created.name });
    },
    onError: (err) => setErrorMsg(`${normalizeApiError(err).code}: ${normalizeApiError(err).message}`),
  });

  const createCaseMutation = useMutation({
    mutationFn: async () => {
      setErrorMsg(null);
      let body: components["schemas"]["TestCaseCreateRequest"];
      if (caseMode === "json") {
        body = JSON.parse(newCaseJson) as components["schemas"]["TestCaseCreateRequest"];
      } else {
        const turns: components["schemas"]["TestTurnInput"][] = [
          {
            turn_index: 1,
            input_type: "text",
            input_payload: { text: newTurn1Text.trim() },
            expected_behavior: newExpectedBehavior.trim(),
          },
        ];
        if (newTurn2Text.trim()) {
          turns.push({
            turn_index: 2,
            input_type: "text",
            input_payload: { text: newTurn2Text.trim() },
            expected_behavior: "",
          });
        }
        body = {
          external_case_key: newCaseKey.trim(),
          title: newCaseTitle.trim() || newCaseKey.trim(),
          lifecycle_status: newCaseStatus,
          business_domain: newCaseDomain.trim(),
          turns,
        };
      }
      const { data, error } = await apiClient.POST("/api/v1/datasets/{dataset_id}/cases", {
        params: { path: { dataset_id: selectedDatasetId! } },
        body,
      });
      if (error || !data) throw normalizeApiError(error);
      return data;
    },
    onSuccess: (created) => {
      setCreateCaseOpen(false);
      setNewCaseKey(`TC-${String(Math.floor(Math.random() * 900) + 100)}`);
      setNewCaseTitle("");
      setNewTurn1Text("");
      setNewTurn2Text("");
      setNewExpectedBehavior("");
      void queryClient.invalidateQueries({ queryKey: ["dataset-cases", selectedDatasetId] });
      void queryClient.invalidateQueries({ queryKey: ["dataset-versions", selectedDatasetId] });
      pushToast({ tone: "success", title: "Test case added", description: created.external_case_key });
    },
    onError: (err) => setErrorMsg(`${normalizeApiError(err).code}: ${normalizeApiError(err).message}`),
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
      if (drawerCase?.id === updated.id) setDrawerCase(updated);
      void queryClient.invalidateQueries({ queryKey: ["dataset-cases", selectedDatasetId] });
      void queryClient.invalidateQueries({ queryKey: ["dataset-versions", selectedDatasetId] });
      pushToast({ tone: "success", title: "Test case updated", description: updated.external_case_key });
    },
    onError: (err) => setErrorMsg(`${normalizeApiError(err).code}: ${normalizeApiError(err).message}`),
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
      pushToast({
        tone: "success",
        title: `Draft v${draft.version_number} created`,
        description: "Copy-on-write snapshot ready for editing.",
      });
    },
    onError: (err) => setErrorMsg(`${normalizeApiError(err).code}: ${normalizeApiError(err).message}`),
  });

  const importPreviewMutation = useMutation({
    mutationFn: async () => {
      setErrorMsg(null);
      const mapping = JSON.parse(importMappingJson || "{}") as Record<string, string>;
      const { data, error } = await apiClient.POST("/api/v1/datasets/{dataset_id}/import/preview", {
        params: { path: { dataset_id: selectedDatasetId! } },
        body: {
          format: importFmt,
          content_base64: importB64,
          column_mapping: Object.keys(mapping).length > 0 ? mapping : undefined,
        },
      });
      if (error || !data) throw normalizeApiError(error);
      return data;
    },
    onSuccess: (preview) => setImportPreview(preview),
    onError: (err) => setErrorMsg(`${normalizeApiError(err).code}: ${normalizeApiError(err).message}`),
  });

  const importCommitMutation = useMutation({
    mutationFn: async () => {
      if (!importPreview?.preview_token) throw new Error("Missing preview token");
      const { data, error } = await apiClient.POST("/api/v1/datasets/{dataset_id}/import/commit", {
        params: { path: { dataset_id: selectedDatasetId! } },
        body: {
          preview_token: importPreview.preview_token,
          confirm_valid_rows_only: true,
          skip_duplicates: skipDuplicates,
        },
      });
      if (error || !data) throw normalizeApiError(error);
      return data;
    },
    onSuccess: (res) => {
      setImportOpen(false);
      setImportPreview(null);
      setImportB64("");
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

  const saveVarsMutation = useMutation({
    mutationFn: async () => {
      if (!activeVersion) return;
      const parsed = JSON.parse(draftVarsText || "{}") as Record<string, unknown>;
      const { data, error } = await apiClient.PATCH(
        "/api/v1/datasets/{dataset_id}/draft/variables",
        {
          params: { path: { dataset_id: selectedDatasetId! } },
          body: {
            variables: parsed,
            expected_draft_revision: activeVersion.draft_revision,
          },
        },
      );
      if (error || !data) throw normalizeApiError(error);
      return data;
    },
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["dataset-versions", selectedDatasetId] });
      pushToast({ tone: "success", title: "Dataset variables saved" });
    },
    onError: (err) => setErrorMsg(`${normalizeApiError(err).code}: ${normalizeApiError(err).message}`),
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
      const attrs = JSON.parse(personaAttrs || "{}") as Record<string, unknown>;
      const { data, error } = await apiClient.POST("/api/v1/projects/{project_id}/personas", {
        params: { path: { project_id: activeProjectId! } },
        body: { persona_key: personaKey.trim(), name: personaName.trim(), attributes: attrs },
      });
      if (error || !data) throw normalizeApiError(error);
      return data;
    },
    onSuccess: () => {
      setPersonaKey("");
      setPersonaName("");
      void queryClient.invalidateQueries({ queryKey: ["personas", activeProjectId] });
      pushToast({ tone: "success", title: "Persona version created" });
    },
    onError: (err) => setErrorMsg(`${normalizeApiError(err).code}: ${normalizeApiError(err).message}`),
  });

  const createFixtureMutation = useMutation({
    mutationFn: async () => {
      const { data, error } = await apiClient.POST("/api/v1/projects/{project_id}/fixtures", {
        params: { path: { project_id: activeProjectId! } },
        body: {
          fixture_key: fixtureKey.trim(),
          name: fixtureName.trim(),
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
      void queryClient.invalidateQueries({ queryKey: ["fixtures", activeProjectId] });
      pushToast({ tone: "success", title: "Fixture version created" });
    },
    onError: (err) => setErrorMsg(`${normalizeApiError(err).code}: ${normalizeApiError(err).message}`),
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
          severity: "critical",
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
    mutationFn: async () => {
      const { data, error } = await apiClient.POST("/api/v1/projects/{project_id}/suites", {
        params: { path: { project_id: activeProjectId! } },
        body: {
          name: suiteName.trim(),
          description: "",
          suite_type: suiteType,
          filter_query: {
            match_mode: "all",
            rules: [{ field: "lifecycle_status", op: "eq", value: suiteStatusRule }],
          },
        },
      });
      if (error || !data) throw normalizeApiError(error);
      return data;
    },
    onSuccess: () => {
      setSuiteName("");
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

  // TanStack Table v8 columns for Cases Grid
  const isImmutable = Boolean(activeVersion?.is_immutable);
  const casesData = casesQuery.data?.items ?? [];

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
              <SemanticBadge variant="soft" tone="uncertain">DUP</SemanticBadge>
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
              <Select
                controlSize="sm"
                aria-label={`Status for ${c.external_case_key}`}
                value={c.lifecycle_status}
                onChange={(e) =>
                  updateCaseMutation.mutate({
                    caseId: c.id,
                    body: {
                      lifecycle_status: e.target.value as "draft" | "ready" | "archived",
                      clear_persona: false,
                      clear_fixture: false,
                      expected_draft_revision: activeVersion?.draft_revision,
                    },
                  })
                }
              >
                <option value="draft">draft</option>
                <option value="ready">ready</option>
                <option value="archived">archived</option>
              </Select>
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
          <Button
            size="sm"
            variant="ghost"
            onClick={(e) => {
              e.stopPropagation();
              setDrawerCase(row.original);
            }}
          >
            Details
          </Button>
        ),
      },
    ],
    [expandedIds, editingCaseId, inlineTitle, isImmutable, activeVersion?.draft_revision, locale, updateCaseMutation],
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
        title={locale === "vi" ? "Chọn dự án để quản lý Datasets" : "Select a project to manage Datasets"}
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
            ? "Quản lý bộ dữ liệu kiểm thử đa lượt, nhập/xuất 4 định dạng, biến/persona/fixture và phiên bản bất biến."
            : "Manage multi-turn test datasets, 4-format import/export, variable previews, and immutable snapshots."
        }
        actions={
          <div className="flex items-center gap-2">
            <Button
              size="sm"
              variant="primary"
              data-testid="open-create-dataset"
              onClick={() => setCreateDsOpen(true)}
            >
              <Plus className="h-3.5 w-3.5" />
              {locale === "vi" ? "Tạo Dataset" : "New Dataset"}
            </Button>
          </div>
        }
      />

      <ErrorBanner message={errorMsg} />

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
        {/* Left Dataset Rail (Neon / Basedash pattern) */}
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
              {/* Version & Action Header */}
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
                      Publish Snapshot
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
                        New Draft (Copy-on-Write)
                      </Button>
                    )
                  )}
                  {activeVersion && (
                    <a
                      href={`${API_BASE}/api/v1/dataset-versions/${activeVersion.id}/export?format=json`}
                      target="_blank"
                      rel="noreferrer"
                      className="inline-flex h-8 items-center gap-1.5 rounded-md border border-[var(--ve-border-default)] bg-[var(--ve-bg-elevated)] px-2.5 text-xs font-medium text-[var(--ve-text-primary)] hover:bg-[var(--ve-bg-subtle)]"
                    >
                      <Download className="h-3.5 w-3.5" />
                      Export JSON
                    </a>
                  )}
                </div>
              </Card>

              {/* Horizontal Section Tabs (ElevenLabs pattern) */}
              <div
                role="tablist"
                aria-label="Dataset sections"
                className="flex items-center gap-1 border-b border-[var(--ve-border-default)]"
              >
                {(
                  [
                    { id: "cases", label: "Test Cases" },
                    { id: "versions", label: "Versions" },
                    { id: "variables", label: "Variables & Resources" },
                    { id: "suites", label: "Suites" },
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
                      <Select
                        controlSize="sm"
                        aria-label="Filter lifecycle status"
                        value={lifecycleFilter}
                        onChange={(e) => {
                          setLifecycleFilter(e.target.value);
                          setPage(1);
                        }}
                      >
                        <option value="all">All statuses</option>
                        <option value="ready">ready</option>
                        <option value="draft">draft</option>
                        <option value="archived">archived</option>
                      </Select>
                      <Select
                        controlSize="sm"
                        aria-label="Sort by"
                        value={`${sortBy}:${sortDir}`}
                        onChange={(e) => {
                          const [sb, sd] = e.target.value.split(":");
                          setSortBy(sb);
                          setSortDir(sd as "asc" | "desc");
                        }}
                      >
                        <option value="external_case_key:asc">Key (A-Z)</option>
                        <option value="external_case_key:desc">Key (Z-A)</option>
                        <option value="title:asc">Title (A-Z)</option>
                        <option value="updated_at:desc">Recently Updated</option>
                      </Select>
                      <label className="flex cursor-pointer items-center gap-1.5 text-xs text-[var(--ve-text-secondary)]">
                        <input
                          type="checkbox"
                          checked={duplicatesOnly}
                          onChange={(e) => {
                            setDuplicatesOnly(e.target.checked);
                            setPage(1);
                          }}
                        />
                        Duplicates only
                      </label>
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
                          Import
                        </Button>
                        <Button
                          size="sm"
                          variant="primary"
                          data-testid="open-create-case"
                          onClick={() => setCreateCaseOpen(true)}
                        >
                          <Plus className="h-3.5 w-3.5" />
                          Add Case
                        </Button>
                      </div>
                    )}
                  </div>

                  {/* Flat TanStack Table v8 with expandable multi-turn rows */}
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
                            <td colSpan={columns.length} className="px-3 py-6 text-center text-xs text-[var(--ve-text-muted)]">
                              Loading test cases...
                            </td>
                          </tr>
                        ) : table.getRowModel().rows.length === 0 ? (
                          <tr>
                            <td colSpan={columns.length} className="px-3 py-8 text-center text-xs text-[var(--ve-text-muted)]">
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

                  {/* Pagination Footer */}
                  <div className="flex items-center justify-between text-xs text-[var(--ve-text-muted)]">
                    <span className="font-mono tabular-nums">
                      Total: {casesQuery.data?.total ?? 0} case(s) · Page {page}
                    </span>
                    <div className="flex items-center gap-2">
                      <Select
                        controlSize="sm"
                        aria-label="Page size"
                        value={String(pageSize)}
                        onChange={(e) => {
                          setPageSize(Number(e.target.value));
                          setPage(1);
                        }}
                      >
                        <option value="25">25 / page</option>
                        <option value="50">50 / page</option>
                        <option value="100">100 / page</option>
                      </Select>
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
                        <a
                          href={`${API_BASE}/api/v1/dataset-versions/${v.id}/export?format=xlsx`}
                          target="_blank"
                          rel="noreferrer"
                          className="inline-flex h-7 items-center gap-1 rounded border border-[var(--ve-border-default)] px-2 text-[11px] hover:bg-[var(--ve-bg-subtle)]"
                        >
                          <FileSpreadsheet className="h-3 w-3" />
                          XLSX
                        </a>
                      </div>
                    </div>
                  ))}
                </Card>
              )}

              {/* TAB 3: VARIABLES, PERSONAS, FIXTURES, DOCUMENTS/RULES */}
              {subTab === "variables" && (
                <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
                  <Card className="space-y-3 p-4">
                    <div className="flex items-center justify-between">
                      <h3 className="text-xs font-semibold uppercase tracking-wider text-[var(--ve-text-muted)]">
                        Dataset Variables (JSON)
                      </h3>
                      <Button
                        size="sm"
                        variant="secondary"
                        onClick={() => previewVariablesMutation.mutate(undefined)}
                      >
                        <Sparkles className="h-3.5 w-3.5" />
                        Preview Resolution
                      </Button>
                    </div>
                    <Textarea
                      rows={5}
                      className="font-mono text-xs"
                      disabled={isImmutable}
                      value={draftVarsText}
                      onChange={(e) => setDraftVarsText(e.target.value)}
                    />
                    {!isImmutable && (
                      <Button
                        size="sm"
                        variant="primary"
                        onClick={() => saveVarsMutation.mutate()}
                        disabled={saveVarsMutation.isPending}
                      >
                        Save Variables
                      </Button>
                    )}
                    {varPreviewResult && (
                      <div className="rounded-md border border-[var(--ve-border-default)] bg-[var(--ve-bg-subtle)] p-2.5 text-xs">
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
                      Personas ({personasQuery.data?.length ?? 0}) & Fixtures ({fixturesQuery.data?.length ?? 0})
                    </h3>
                    <div className="grid grid-cols-2 gap-2">
                      <Input
                        className="h-8 text-xs"
                        placeholder="persona_key"
                        value={personaKey}
                        onChange={(e) => setPersonaKey(e.target.value)}
                      />
                      <Input
                        className="h-8 text-xs"
                        placeholder="Persona name"
                        value={personaName}
                        onChange={(e) => setPersonaName(e.target.value)}
                      />
                    </div>
                    <Input
                      className="h-8 font-mono text-xs"
                      placeholder='{"tier":"gold"}'
                      value={personaAttrs}
                      onChange={(e) => setPersonaAttrs(e.target.value)}
                    />
                    <Button
                      size="sm"
                      variant="secondary"
                      disabled={!personaKey.trim() || !personaName.trim()}
                      onClick={() => createPersonaMutation.mutate()}
                    >
                      Add Persona Version
                    </Button>

                    <div className="border-t border-[var(--ve-border-subtle)] pt-3 space-y-2">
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
                      <Button
                        size="sm"
                        variant="secondary"
                        disabled={!fixtureKey.trim() || !fixtureName.trim()}
                        onClick={() => createFixtureMutation.mutate()}
                      >
                        Add Fixture Version
                      </Button>
                    </div>
                  </Card>

                  <Card className="space-y-3 p-4 md:col-span-2">
                    <h3 className="text-xs font-semibold uppercase tracking-wider text-[var(--ve-text-muted)]">
                      Documents ({documentsQuery.data?.length ?? 0}) & Rule Versions ({rulesQuery.data?.length ?? 0})
                    </h3>
                    <div className="grid grid-cols-1 gap-2 sm:grid-cols-4">
                      <Input
                        className="h-8 text-xs"
                        placeholder="Document title"
                        value={docTitle}
                        onChange={(e) => setDocTitle(e.target.value)}
                      />
                      <Input
                        className="h-8 text-xs"
                        placeholder="Rule code (e.g. R-01)"
                        value={ruleCode}
                        onChange={(e) => setRuleCode(e.target.value)}
                      />
                      <Input
                        className="h-8 text-xs"
                        placeholder="Rule title"
                        value={ruleTitle}
                        onChange={(e) => setRuleTitle(e.target.value)}
                      />
                      <Button
                        size="sm"
                        variant="secondary"
                        disabled={!docTitle.trim() || !ruleCode.trim() || !ruleTitle.trim()}
                        onClick={() => createDocRuleMutation.mutate()}
                      >
                        Create Doc & Rule
                      </Button>
                    </div>
                    <div className="flex flex-wrap gap-2">
                      {(rulesQuery.data ?? []).map((r) => (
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

              {/* TAB 4: SUITES */}
              {subTab === "suites" && (
                <Card className="space-y-4 p-4">
                  <div className="grid grid-cols-1 gap-2 sm:grid-cols-4">
                    <Input
                      className="h-8 text-xs"
                      placeholder="Suite name"
                      value={suiteName}
                      onChange={(e) => setSuiteName(e.target.value)}
                    />
                    <Select
                      controlSize="sm"
                      value={suiteType}
                      onChange={(e) =>
                        setSuiteType(
                          e.target.value as
                            | "business"
                            | "smoke"
                            | "regression"
                            | "guardrail"
                            | "custom",
                        )
                      }
                    >
                      <option value="smoke">smoke</option>
                      <option value="business">business</option>
                      <option value="regression">regression</option>
                      <option value="guardrail">guardrail</option>
                      <option value="custom">custom</option>
                    </Select>
                    <Select
                      controlSize="sm"
                      value={suiteStatusRule}
                      onChange={(e) => setSuiteStatusRule(e.target.value)}
                    >
                      <option value="ready">lifecycle_status = ready</option>
                      <option value="draft">lifecycle_status = draft</option>
                    </Select>
                    <Button
                      size="sm"
                      variant="primary"
                      disabled={!suiteName.trim()}
                      onClick={() => createSuiteMutation.mutate()}
                    >
                      <Layers className="h-3.5 w-3.5" />
                      Create Suite
                    </Button>
                  </div>

                  <div className="divide-y divide-[var(--ve-border-subtle)] rounded-md border border-[var(--ve-border-default)]">
                    {(suitesQuery.data ?? []).map((s) => (
                      <div key={s.id} className="flex items-center justify-between p-3 text-xs">
                        <div className="flex items-center gap-2">
                          <span className="font-medium">{s.name}</span>
                          <SemanticBadge variant="outline" tone="neutral">
                            {s.suite_type}
                          </SemanticBadge>
                        </div>
                        <Button
                          size="sm"
                          variant="secondary"
                          onClick={() => resolveSuiteMutation.mutate(s.id)}
                        >
                          Resolve against v{activeVersion?.version_number ?? "?"}
                        </Button>
                      </div>
                    ))}
                  </div>
                  {suiteResolveResult && (
                    <div className="rounded-md border border-[var(--ve-border-default)] bg-[var(--ve-bg-subtle)] p-2.5 text-xs">
                      Matched <strong className="font-mono">{suiteResolveResult.count}</strong> case(s):{" "}
                      <span className="font-mono">{suiteResolveResult.keys.join(", ") || "none"}</span>
                    </div>
                  )}
                </Card>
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
        description="Starts at Draft v1. Publish to freeze an immutable snapshot."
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

      {/* Create Test Case Dialog (No-code & Advanced JSON) */}
      <ModalDialog
        open={createCaseOpen}
        onOpenChange={(open) => {
          if (!open) setCreateCaseOpen(false);
        }}
        title="Add Test Case to Draft"
      >
        <div className="mb-3 flex gap-2">
          <Button
            size="sm"
            variant={caseMode === "nocode" ? "primary" : "secondary"}
            onClick={() => setCaseMode("nocode")}
          >
            No-code Form
          </Button>
          <Button
            size="sm"
            variant={caseMode === "json" ? "primary" : "secondary"}
            onClick={() => setCaseMode("json")}
          >
            Advanced JSON
          </Button>
        </div>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            createCaseMutation.mutate();
          }}
          className="space-y-3"
        >
          {caseMode === "nocode" ? (
            <>
              <div className="grid grid-cols-2 gap-2">
                <FormField label="Case Key" htmlFor="tc-key" required>
                  <Input
                    id="tc-key"
                    name="case_key"
                    value={newCaseKey}
                    onChange={(e) => setNewCaseKey(e.target.value)}
                    required
                  />
                </FormField>
                <FormField label="Status" htmlFor="tc-status">
                  <Select
                    id="tc-status"
                    value={newCaseStatus}
                    onChange={(e) => setNewCaseStatus(e.target.value as "draft" | "ready")}
                  >
                    <option value="ready">ready</option>
                    <option value="draft">draft</option>
                  </Select>
                </FormField>
              </div>
              <FormField label="Title" htmlFor="tc-title" required>
                <Input
                  id="tc-title"
                  name="case_title"
                  value={newCaseTitle}
                  onChange={(e) => setNewCaseTitle(e.target.value)}
                  required
                />
              </FormField>
              <FormField label="Business Domain" htmlFor="tc-domain">
                <Input
                  id="tc-domain"
                  value={newCaseDomain}
                  onChange={(e) => setNewCaseDomain(e.target.value)}
                />
              </FormField>
              <FormField label="Turn 1 Input (Text)" htmlFor="tc-turn1" required>
                <Textarea
                  id="tc-turn1"
                  name="turn_1_text"
                  rows={2}
                  value={newTurn1Text}
                  onChange={(e) => setNewTurn1Text(e.target.value)}
                  required
                />
              </FormField>
              <FormField label="Turn 2 Input (Optional multi-turn)" htmlFor="tc-turn2">
                <Textarea
                  id="tc-turn2"
                  name="turn_2_text"
                  rows={2}
                  value={newTurn2Text}
                  onChange={(e) => setNewTurn2Text(e.target.value)}
                />
              </FormField>
              <FormField label="Expected Behavior" htmlFor="tc-expected">
                <Input
                  id="tc-expected"
                  name="expected_behavior"
                  value={newExpectedBehavior}
                  onChange={(e) => setNewExpectedBehavior(e.target.value)}
                />
              </FormField>
            </>
          ) : (
            <FormField label="Test Case JSON Payload" htmlFor="tc-json">
              <Textarea
                id="tc-json"
                rows={10}
                className="font-mono text-xs"
                value={newCaseJson}
                onChange={(e) => setNewCaseJson(e.target.value)}
              />
            </FormField>
          )}
          <div className="flex justify-end gap-2 pt-2">
            <Button type="button" variant="secondary" onClick={() => setCreateCaseOpen(false)}>
              Cancel
            </Button>
            <Button type="submit" variant="primary" disabled={createCaseMutation.isPending}>
              Add Case
            </Button>
          </div>
        </form>
      </ModalDialog>

      {/* Import Modal (Preview -> Review Errors -> Confirm Valid Rows Only) */}
      <ModalDialog
        open={importOpen}
        onOpenChange={(open) => {
          if (!open) setImportOpen(false);
        }}
        title="Import Test Cases (XLSX / CSV / JSON / JSONL)"
        description="Preview parses all rows without writing to the dataset. Confirm valid rows to commit atomically."
      >
        <div className="space-y-3 text-xs">
          <div className="flex flex-wrap items-center gap-2">
            <Select
              controlSize="sm"
              aria-label="Import format"
              value={importFmt}
              onChange={(e) => setImportFmt(e.target.value as ImportFmt)}
            >
              <option value="csv">CSV</option>
              <option value="xlsx">XLSX</option>
              <option value="json">JSON</option>
              <option value="jsonl">JSONL</option>
            </Select>
            <a
              href={`${API_BASE}/api/v1/datasets/import/template?format=${importFmt}`}
              target="_blank"
              rel="noreferrer"
              className="text-[var(--ve-brand-fg)] hover:underline"
            >
              Download .{importFmt} template
            </a>
          </div>
          <input
            type="file"
            data-testid="import-file-input"
            accept=".xlsx,.csv,.json,.jsonl"
            onChange={async (e) => {
              const f = e.target.files?.[0];
              if (!f) return;
              const ext = f.name.split(".").pop()?.toLowerCase();
              if (ext === "xlsx" || ext === "csv" || ext === "json" || ext === "jsonl") {
                setImportFmt(ext);
              }
              const b64 = await fileToBase64(f);
              setImportB64(b64);
              setImportPreview(null);
            }}
          />
          <FormField label="Optional Column Mapping JSON" htmlFor="imp-map">
            <Input
              id="imp-map"
              className="font-mono"
              value={importMappingJson}
              onChange={(e) => setImportMappingJson(e.target.value)}
            />
          </FormField>
          <Button
            size="sm"
            variant="secondary"
            data-testid="run-import-preview"
            disabled={!importB64 || importPreviewMutation.isPending}
            onClick={() => importPreviewMutation.mutate()}
          >
            Preview & Validate All Rows
          </Button>

          {importPreview && (
            <div className="space-y-2 rounded-md border border-[var(--ve-border-default)] bg-[var(--ve-bg-subtle)] p-3">
              <div className="flex flex-wrap gap-3 font-mono tabular-nums">
                <span>Rows: {importPreview.total_rows}</span>
                <span>Valid Cases: {importPreview.valid_case_count}</span>
                <span>Errors: {importPreview.invalid_row_count}</span>
                <span>Duplicates: {importPreview.duplicate_count}</span>
              </div>
              {(importPreview.row_errors ?? []).length > 0 && (
                <ul className="max-h-28 overflow-auto space-y-1 text-[var(--ve-danger-fg)]">
                  {(importPreview.row_errors ?? []).map((err, idx) => (
                    <li key={idx}>
                      Row {err.row_number} [{err.code}]: {err.message}
                    </li>
                  ))}
                </ul>
              )}
              <label className="flex items-center gap-1.5">
                <input
                  type="checkbox"
                  checked={skipDuplicates}
                  onChange={(e) => setSkipDuplicates(e.target.checked)}
                />
                Skip exact duplicates on commit
              </label>
              <Button
                size="sm"
                variant="primary"
                data-testid="confirm-import-commit"
                disabled={!importPreview.preview_token || importCommitMutation.isPending}
                onClick={() => importCommitMutation.mutate()}
              >
                Confirm & Commit Valid Rows Only
              </Button>
            </div>
          )}
        </div>
      </ModalDialog>

      {/* Publish Confirmation Dialog */}
      <ModalDialog
        open={publishConfirmOpen}
        onOpenChange={(open) => {
          if (!open) setPublishConfirmOpen(false);
        }}
        title="Publish Immutable Snapshot?"
        description="Publishing freezes all test cases, turns, variables, and referenced persona/fixture/rule versions with a canonical SHA-256 hash."
      >
        <div className="flex justify-end gap-2 pt-2">
          <Button variant="secondary" onClick={() => setPublishConfirmOpen(false)}>
            Cancel
          </Button>
          <Button
            variant="primary"
            data-testid="confirm-publish-dataset"
            disabled={publishMutation.isPending}
            onClick={() => publishMutation.mutate()}
          >
            Confirm Publish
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
        description={isImmutable ? "Read-only Published Snapshot" : "Draft Test Case Details"}
      >
        {drawerCase && (
          <div className="space-y-3 text-xs">
            <div className="flex flex-wrap gap-2">
              <SemanticBadge variant="dot" tone={lifecycleTone(drawerCase.lifecycle_status)}>
                {drawerCase.lifecycle_status}
              </SemanticBadge>
              <span className="font-mono text-[11px] text-[var(--ve-text-muted)]">
                fp: {drawerCase.input_fingerprint.slice(0, 12)}
              </span>
            </div>
            <div>
              <p className="font-semibold text-[var(--ve-text-muted)] uppercase">Turns ({drawerCase.turns?.length ?? 0})</p>
              <div className="mt-1.5 space-y-2">
                {(drawerCase.turns ?? []).map((t) => (
                  <div
                    key={t.id}
                    className="rounded-md border border-[var(--ve-border-default)] p-2.5"
                  >
                    <p className="font-mono font-semibold">
                      Turn {t.turn_index} ({t.input_type})
                    </p>
                    <pre className="mt-1 overflow-x-auto rounded bg-[var(--ve-bg-subtle)] p-2 font-mono text-[11px]">
                      {JSON.stringify(t.input_payload, null, 2)}
                    </pre>
                    {t.expected_behavior && (
                      <p className="mt-1 text-[var(--ve-text-secondary)]">
                        Expected: {t.expected_behavior}
                      </p>
                    )}
                  </div>
                ))}
              </div>
            </div>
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
              Preview Variables for Case
            </Button>
          </div>
        )}
      </Drawer>
    </div>
  );
}
