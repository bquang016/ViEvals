import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  CheckCircle2,
  Code2,
  FileSpreadsheet,
  Layers,
  Lock,
  Play,
  Plus,
  ShieldAlert,
  Trash2,
  Upload,
} from "lucide-react";
import { useState } from "react";
import { apiClient, normalizeApiError } from "../../api/client";
import type { components } from "../../api/schema";
import { ErrorBanner } from "../shared";
import { Button, Card, FormField, Input, Select, SemanticBadge, useToast } from "../ui";
import type { DatasetResponse, DatasetVersionResponse } from "./types";

type ImportProfileConfig = components["schemas"]["ImportProfileConfig"];
type MetadataSchemaConfig = components["schemas"]["MetadataSchemaConfig-Input"];
type MetadataFieldSpec = components["schemas"]["MetadataFieldSpec-Input"];
type TargetPayloadMappingConfig = components["schemas"]["TargetPayloadMappingConfig"];
type WorkbookInspectionResult = components["schemas"]["WorkbookInspectionResult"];
type WorkbookCompilationPreview = components["schemas"]["WorkbookCompilationPreview"];
type PayloadDryPreviewResult = components["schemas"]["PayloadDryPreviewResult"];

interface IntegrationPrepPanelProps {
  projectId: string;
  dataset: DatasetResponse;
  activeVersion: DatasetVersionResponse | undefined;
  locale: string;
  onRequestPublish: () => void;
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

const METADATA_FIELD_TYPES: Array<MetadataFieldSpec["field_type"]> = [
  "string",
  "number",
  "integer",
  "boolean",
  "null",
  "object",
  "array",
];

/**
 * Phase 4.0 No-code First QA/QC Workbook & Integration Preparation Workspace (CP01-CP10, GUX01-GUX08).
 * Supports full upload -> sheet select -> profile/metadata/payload config -> preview -> draft -> publish
 * without requiring JSON knowledge (Advanced JSON Schema sync remains optional).
 */
export function IntegrationPrepPanel({
  projectId,
  dataset,
  activeVersion,
  locale,
  onRequestPublish,
}: IntegrationPrepPanelProps) {
  const queryClient = useQueryClient();
  const { pushToast } = useToast();
  const isVi = locale === "vi";

  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [filename, setFilename] = useState("");
  const [contentB64, setContentB64] = useState("");
  const [inspection, setInspection] = useState<WorkbookInspectionResult | null>(null);
  const [selectedSheet, setSelectedSheet] = useState("");
  const [headerRow, setHeaderRow] = useState(1);

  // Import Profile state
  const [selectedProfileId, setSelectedProfileId] = useState<string>("");
  const [profileKey, setProfileKey] = useState("company_qa_six_field_v1");
  const [profileName, setProfileName] = useState("QA/QC 6-Field Workbook Template");
  const [resetMarkersText, setResetMarkersText] = useState("$RESET");
  const [metadataPrefixText, setMetadataPrefixText] = useState("_USER_METADATA_");
  const [missingBoundaryPolicy, setMissingBoundaryPolicy] = useState<
    "require_explicit_policy" | "start_new_conversation" | "error"
  >("require_explicit_policy");
  const [workingProfileConfig, setWorkingProfileConfig] = useState<ImportProfileConfig | null>(
    null,
  );

  // Metadata Schema state (No-code + optional JSON Schema toggle)
  const [selectedSchemaId, setSelectedSchemaId] = useState<string>("");
  const [schemaKey, setSchemaKey] = useState("foodgo_user_metadata_v1");
  const [schemaName, setSchemaName] = useState("User Metadata Schema");
  const [schemaFields, setSchemaFields] = useState<MetadataFieldSpec[]>([
    {
      name: "external_user_id",
      field_type: "string",
      required: true,
      nullable: false,
      has_default: false,
      description: "",
    },
    {
      name: "language",
      field_type: "string",
      required: false,
      nullable: false,
      has_default: false,
      description: "",
    },
  ]);
  const [showJsonSchema, setShowJsonSchema] = useState(false);
  const [jsonSchemaText, setJsonSchemaText] = useState("");

  // Payload Mapping state
  const [selectedPayloadId, setSelectedPayloadId] = useState<string>("");
  const [workingPayloadConfig, setWorkingPayloadConfig] =
    useState<TargetPayloadMappingConfig | null>(null);
  const [dryPreview, setDryPreview] = useState<PayloadDryPreviewResult | null>(null);

  // Compilation Preview state
  const [compilation, setCompilation] = useState<WorkbookCompilationPreview | null>(null);

  const templatesQuery = useQuery({
    queryKey: ["integration-prep", "templates"],
    queryFn: async () => {
      const { data, error } = await apiClient.GET("/api/v1/integration-prep/templates");
      if (error || !data) throw normalizeApiError(error);
      return data;
    },
  });

  const profilesQuery = useQuery({
    queryKey: ["integration-prep", "profiles", projectId],
    queryFn: async () => {
      const { data, error } = await apiClient.GET(
        "/api/v1/projects/{project_id}/import-profiles",
        { params: { path: { project_id: projectId } } },
      );
      if (error || !data) throw normalizeApiError(error);
      return data;
    },
  });

  const schemasQuery = useQuery({
    queryKey: ["integration-prep", "metadata-schemas", projectId],
    queryFn: async () => {
      const { data, error } = await apiClient.GET(
        "/api/v1/projects/{project_id}/metadata-schemas",
        { params: { path: { project_id: projectId } } },
      );
      if (error || !data) throw normalizeApiError(error);
      return data;
    },
  });

  const payloadMappingsQuery = useQuery({
    queryKey: ["integration-prep", "payload-mappings", projectId],
    queryFn: async () => {
      const { data, error } = await apiClient.GET(
        "/api/v1/projects/{project_id}/payload-mappings",
        { params: { path: { project_id: projectId } } },
      );
      if (error || !data) throw normalizeApiError(error);
      return data;
    },
  });

  const versionIntegrationQuery = useQuery({
    queryKey: ["integration-prep", "version-config", activeVersion?.id],
    enabled: Boolean(activeVersion?.id),
    queryFn: async () => {
      const { data, error } = await apiClient.GET(
        "/api/v1/dataset-versions/{version_id}/integration-config",
        { params: { path: { version_id: activeVersion!.id } } },
      );
      if (error) throw normalizeApiError(error);
      return data ?? null;
    },
  });

  const inspectMutation = useMutation({
    mutationFn: async (args: { fname: string; b64: string; preferredSheet?: string }) => {
      setErrorMsg(null);
      const { data, error } = await apiClient.POST(
        "/api/v1/projects/{project_id}/workbook/inspect",
        {
          params: { path: { project_id: projectId } },
          body: { filename: args.fname, content_base64: args.b64 },
        },
      );
      if (error || !data) throw normalizeApiError(error);
      return { data, preferredSheet: args.preferredSheet };
    },
    onSuccess: ({ data, preferredSheet }) => {
      setInspection(data);
      const pick =
        (preferredSheet && data.sheet_names.includes(preferredSheet) && preferredSheet) ||
        data.sheet_names.find((s) => s.toLowerCase() === "test data") ||
        data.sheet_names.find((s) => s.toLowerCase() === "helpdesk cases") ||
        data.sheet_names[0] ||
        "";
      setSelectedSheet(pick);
    },
    onError: (e: unknown) => setErrorMsg(normalizeApiError(e).message),
  });

  const buildCurrentProfileConfig = (): ImportProfileConfig => {
    const base = workingProfileConfig;
    const markers = resetMarkersText
      .split(",")
      .map((s) => s.trim())
      .filter(Boolean);
    const prefixes = metadataPrefixText
      .split(",")
      .map((s) => s.trim())
      .filter(Boolean);
    return {
      profile_key: profileKey.trim() || "custom_profile",
      name: profileName.trim() || "Custom Import Profile",
      version_number: base?.version_number ?? 1,
      description: base?.description ?? "",
      source_sheet_aliases: selectedSheet
        ? [selectedSheet]
        : (base?.source_sheet_aliases ?? ["Test data"]),
      preconditions_sheet_aliases: base?.preconditions_sheet_aliases ?? [
        "PRECONDITIONS",
        "_PRECONDITIONS",
      ],
      traceability_sheet_aliases: base?.traceability_sheet_aliases ?? ["Traceability"],
      header_row: headerRow,
      column_mappings: base?.column_mappings ?? {
        raw_row_key: ["id"],
        section_name: ["section_name"],
        preconditions_raw: ["custom_preconds", "custom_precond"],
        input_payload: ["custom_nlp_sample"],
        expected_behavior: ["custom_nlp_expected_dialog"],
        expected_flow: ["flow"],
      },
      required_fields: base?.required_fields ?? ["input_payload"],
      unmapped_behavior: "preserve_raw",
      transforms: ["trim", "normalize_newlines"],
      session_boundary_policy: {
        mode: "marker_in_column",
        reset_markers: markers,
        marker_match_mode: "token",
        missing_initial_boundary_policy: missingBoundaryPolicy,
        continuation_without_marker: "continue_previous",
        metadata_ref_prefixes: prefixes,
        unknown_marker_policy: "preserve_and_block_publish",
      },
    };
  };

  const buildCurrentMetadataSchema = (): MetadataSchemaConfig => ({
    schema_key: schemaKey.trim() || "custom_metadata_v1",
    name: schemaName.trim() || "Custom Metadata Schema",
    version_number: 1,
    description: "",
    allow_additional_properties: true,
    fields: schemaFields,
  });

  const saveProfileMutation = useMutation({
    mutationFn: async () => {
      setErrorMsg(null);
      const { data, error } = await apiClient.POST(
        "/api/v1/projects/{project_id}/import-profiles",
        {
          params: { path: { project_id: projectId } },
          body: { config: buildCurrentProfileConfig() },
        },
      );
      if (error || !data) throw normalizeApiError(error);
      return data;
    },
    onSuccess: (created) => {
      setSelectedProfileId(created.id);
      setWorkingProfileConfig(created.config);
      void queryClient.invalidateQueries({
        queryKey: ["integration-prep", "profiles", projectId],
      });
      pushToast({
        title: `${created.profile_key} v${created.version_number} saved`,
        tone: "success",
      });
    },
    onError: (e: unknown) => setErrorMsg(normalizeApiError(e).message),
  });

  const saveSchemaMutation = useMutation({
    mutationFn: async () => {
      setErrorMsg(null);
      const { data, error } = await apiClient.POST(
        "/api/v1/projects/{project_id}/metadata-schemas",
        {
          params: { path: { project_id: projectId } },
          body: { schema_config: buildCurrentMetadataSchema() },
        },
      );
      if (error || !data) throw normalizeApiError(error);
      return data;
    },
    onSuccess: (created) => {
      setSelectedSchemaId(created.id);
      setJsonSchemaText(JSON.stringify(created.json_schema, null, 2));
      void queryClient.invalidateQueries({
        queryKey: ["integration-prep", "metadata-schemas", projectId],
      });
      pushToast({
        title: `${created.schema_key} v${created.version_number} saved`,
        tone: "success",
      });
    },
    onError: (e: unknown) => setErrorMsg(normalizeApiError(e).message),
  });

  const syncJsonSchemaMutation = useMutation({
    mutationFn: async (mode: "to_json_schema" | "from_json_schema") => {
      setErrorMsg(null);
      const body =
        mode === "to_json_schema"
          ? { mode, schema_config: buildCurrentMetadataSchema() }
          : { mode, json_schema: JSON.parse(jsonSchemaText) as Record<string, unknown> };
      const { data, error } = await apiClient.POST(
        "/api/v1/projects/{project_id}/metadata-schemas/roundtrip",
        { params: { path: { project_id: projectId } }, body },
      );
      if (error || !data) throw normalizeApiError(error);
      return data;
    },
    onSuccess: (res) => {
      if (res.json_schema) setJsonSchemaText(JSON.stringify(res.json_schema, null, 2));
      if (res.schema_config) {
        setSchemaKey(res.schema_config.schema_key);
        setSchemaName(res.schema_config.name);
        setSchemaFields(res.schema_config.fields ?? []);
      }
    },
    onError: (e: unknown) => setErrorMsg(normalizeApiError(e).message),
  });

  const savePayloadMappingMutation = useMutation({
    mutationFn: async (cfg: TargetPayloadMappingConfig) => {
      setErrorMsg(null);
      const { data, error } = await apiClient.POST(
        "/api/v1/projects/{project_id}/payload-mappings",
        {
          params: { path: { project_id: projectId } },
          body: { mapping_config: cfg },
        },
      );
      if (error || !data) throw normalizeApiError(error);
      return data;
    },
    onSuccess: (created) => {
      setSelectedPayloadId(created.id);
      setWorkingPayloadConfig(created.mapping_config);
      void queryClient.invalidateQueries({
        queryKey: ["integration-prep", "payload-mappings", projectId],
      });
      pushToast({
        title: `${created.mapping_key} v${created.version_number} saved`,
        tone: "success",
      });
    },
    onError: (e: unknown) => setErrorMsg(normalizeApiError(e).message),
  });

  const dryPreviewMutation = useMutation({
    mutationFn: async () => {
      setErrorMsg(null);
      const firstConv = compilation?.compiled_conversations?.[0];
      const firstTurn = firstConv?.turns?.[0];
      const { data, error } = await apiClient.POST(
        "/api/v1/projects/{project_id}/payload-mappings/dry-preview",
        {
          params: { path: { project_id: projectId } },
          body: {
            mapping_id: selectedPayloadId || undefined,
            mapping_config: selectedPayloadId ? undefined : (workingPayloadConfig ?? undefined),
            turn_input: firstTurn?.input_payload ?? { text: "Synthetic dry preview prompt" },
            resolved_metadata: firstConv?.resolved_metadata ?? {},
            session_policy: firstConv?.session_policy ?? "new_session",
            conversation_key: firstConv?.conversation_key ?? "conv_0001",
            turn_index: firstTurn?.turn_index ?? 1,
          },
        },
      );
      if (error || !data) throw normalizeApiError(error);
      return data;
    },
    onSuccess: (res) => setDryPreview(res),
    onError: (e: unknown) => setErrorMsg(normalizeApiError(e).message),
  });

  const compilePreviewMutation = useMutation({
    mutationFn: async () => {
      setErrorMsg(null);
      const { data, error } = await apiClient.POST(
        "/api/v1/datasets/{dataset_id}/workbook/preview",
        {
          params: { path: { dataset_id: dataset.id } },
          body: {
            filename: filename || "workbook.xlsx",
            content_base64: contentB64,
            import_profile_id: selectedProfileId || undefined,
            profile_config: selectedProfileId ? undefined : buildCurrentProfileConfig(),
            metadata_schema_id: selectedSchemaId || undefined,
            metadata_schema_config: selectedSchemaId ? undefined : buildCurrentMetadataSchema(),
            sheet_name: selectedSheet || undefined,
            header_row: headerRow,
          },
        },
      );
      if (error || !data) throw normalizeApiError(error);
      return data;
    },
    onSuccess: (res) => setCompilation(res),
    onError: (e: unknown) => setErrorMsg(normalizeApiError(e).message),
  });

  const commitDraftMutation = useMutation({
    mutationFn: async () => {
      setErrorMsg(null);
      const { data, error } = await apiClient.POST(
        "/api/v1/datasets/{dataset_id}/workbook/commit-draft",
        {
          params: { path: { dataset_id: dataset.id } },
          body: {
            filename: filename || "workbook.xlsx",
            content_base64: contentB64,
            import_profile_id: selectedProfileId || undefined,
            profile_config: selectedProfileId ? undefined : buildCurrentProfileConfig(),
            metadata_schema_id: selectedSchemaId || undefined,
            metadata_schema_config: selectedSchemaId ? undefined : buildCurrentMetadataSchema(),
            payload_mapping_id: selectedPayloadId || undefined,
            sheet_name: selectedSheet || undefined,
            header_row: headerRow,
            replace_existing_cases: true,
          },
        },
      );
      if (error || !data) throw normalizeApiError(error);
      return data;
    },
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["dataset-cases"] });
      void queryClient.invalidateQueries({ queryKey: ["dataset-versions"] });
      void queryClient.invalidateQueries({
        queryKey: ["integration-prep", "version-config", activeVersion?.id],
      });
      pushToast({
        title: isVi ? "Đã lưu Draft workbook (lossless)" : "Saved lossless workbook draft",
        tone: "success",
      });
    },
    onError: (e: unknown) => setErrorMsg(normalizeApiError(e).message),
  });

  const loadSyntheticBundle = (kind: "foodgo" | "helpdesk") => {
    const tpl = templatesQuery.data;
    if (!tpl) return;
    const bundle =
      kind === "foodgo"
        ? (tpl.foodgo_synthetic_bundle as Record<string, unknown>)
        : (tpl.it_helpdesk_synthetic_bundle as Record<string, unknown>);
    const b64 =
      kind === "foodgo"
        ? tpl.foodgo_sample_workbook_base64
        : tpl.it_helpdesk_sample_workbook_base64;
    const fname =
      kind === "foodgo" ? "synthetic_foodgo_sample.xlsx" : "synthetic_it_helpdesk_sample.xlsx";

    const prof = bundle.profile as ImportProfileConfig;
    const mSchema = bundle.metadata_schema as MetadataSchemaConfig;
    const pMap = bundle.payload_mapping as TargetPayloadMappingConfig;

    setFilename(fname);
    setContentB64(b64);
    setSelectedProfileId("");
    setWorkingProfileConfig(prof);
    setProfileKey(prof.profile_key);
    setProfileName(prof.name);
    setResetMarkersText((prof.session_boundary_policy?.reset_markers ?? []).join(", "));
    setMetadataPrefixText((prof.session_boundary_policy?.metadata_ref_prefixes ?? []).join(", "));
    setMissingBoundaryPolicy(
      prof.session_boundary_policy?.missing_initial_boundary_policy ?? "require_explicit_policy",
    );

    setSelectedSchemaId("");
    setSchemaKey(mSchema.schema_key);
    setSchemaName(mSchema.name);
    setSchemaFields(mSchema.fields ?? []);

    setSelectedPayloadId("");
    setWorkingPayloadConfig(pMap);
    setDryPreview(null);
    setCompilation(null);

    inspectMutation.mutate({
      fname,
      b64,
      preferredSheet: kind === "foodgo" ? "Test data" : "Helpdesk Cases",
    });
  };

  const versionCfg = versionIntegrationQuery.data;
  const isImmutable = Boolean(activeVersion?.is_immutable || versionCfg?.is_immutable);
  const effectiveBlockingCount =
    compilation?.blocking_issue_count ?? versionCfg?.blocking_issue_count ?? 0;

  return (
    <div className="space-y-4 text-xs" data-testid="integration-prep-panel">
      {errorMsg && <ErrorBanner message={errorMsg} />}

      {/* Immutable snapshot status banner */}
      {versionCfg && (
        <Card className="flex flex-wrap items-center justify-between gap-2 border-[var(--ve-border-default)] p-3">
          <div className="flex flex-wrap items-center gap-2">
            {isImmutable ? (
              <SemanticBadge tone="pass" variant="soft">
                <Lock className="mr-1 inline h-3 w-3" />
                {isVi ? "Snapshot bất biến (Published)" : "Immutable Snapshot (Published)"}
              </SemanticBadge>
            ) : (
              <SemanticBadge tone={versionCfg.can_publish ? "pass" : "fail"} variant="soft">
                {versionCfg.can_publish
                  ? isVi
                    ? "Draft sẵn sàng Publish"
                    : "Draft Ready to Publish"
                  : isVi
                    ? `Chặn Publish (${versionCfg.blocking_issue_count} lỗi blocking)`
                    : `Publish Blocked (${versionCfg.blocking_issue_count} blocking issues)`}
              </SemanticBadge>
            )}
            <span className="font-mono text-[11px] text-[var(--ve-text-muted)]">
              {versionCfg.source_filename} · sheet: {versionCfg.selected_sheet} · sha256:{" "}
              {versionCfg.source_checksum_sha256.slice(0, 12)}
            </span>
          </div>
          {!isImmutable && (
            <Button
              size="sm"
              variant="accent"
              data-testid="p40-publish-btn"
              disabled={!versionCfg.can_publish}
              onClick={onRequestPublish}
            >
              <CheckCircle2 className="h-3.5 w-3.5" />
              {isVi ? "Publish Snapshot" : "Publish Snapshot"}
            </Button>
          )}
        </Card>
      )}

      {/* Step 1: Multi-sheet Workbook Upload / Synthetic Loader */}
      <Card className="space-y-3 p-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <FileSpreadsheet className="h-4 w-4 text-[var(--ve-text-muted)]" />
            <h3 className="font-semibold text-[var(--ve-text-primary)]">
              {isVi
                ? "1. Tải Workbook Excel nhiều sheet & Chọn Sheet"
                : "1. Multi-sheet Excel Workbook Upload & Sheet Selection"}
            </h3>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <Button
              size="sm"
              variant="secondary"
              data-testid="load-synthetic-foodgo"
              disabled={isImmutable || !templatesQuery.data}
              onClick={() => loadSyntheticBundle("foodgo")}
            >
              {isVi ? "Mẫu FoodGo Synthetic" : "Load Synthetic FoodGo"}
            </Button>
            <Button
              size="sm"
              variant="secondary"
              data-testid="load-synthetic-helpdesk"
              disabled={isImmutable || !templatesQuery.data}
              onClick={() => loadSyntheticBundle("helpdesk")}
            >
              {isVi ? "Mẫu IT Helpdesk JSON" : "Load IT Helpdesk JSON"}
            </Button>
          </div>
        </div>

        <div className="flex flex-wrap items-end gap-3">
          <FormField label={isVi ? "Chọn file .xlsx" : "Upload .xlsx Workbook"}>
            <label className="inline-flex cursor-pointer items-center gap-1.5 rounded-md border border-[var(--ve-border-default)] bg-[var(--ve-bg-elevated)] px-3 py-1.5 text-xs font-medium hover:bg-[var(--ve-bg-subtle)]">
              <Upload className="h-3.5 w-3.5" />
              <span>{filename || (isVi ? "Chọn tệp .xlsx..." : "Choose .xlsx file...")}</span>
              <input
                type="file"
                accept=".xlsx"
                disabled={isImmutable}
                data-testid="p40-xlsx-upload"
                className="sr-only"
                onChange={async (e) => {
                  const f = e.target.files?.[0];
                  if (!f) return;
                  const b64 = await fileToBase64(f);
                  setFilename(f.name);
                  setContentB64(b64);
                  setCompilation(null);
                  inspectMutation.mutate({ fname: f.name, b64 });
                }}
              />
            </label>
          </FormField>

          {inspection && (
            <>
              <FormField label={isVi ? "Sheet đích" : "Target Sheet"}>
                <Select
                  controlSize="sm"
                  data-testid="p40-sheet-select"
                  value={selectedSheet}
                  onChange={(e) => setSelectedSheet(e.target.value)}
                >
                  {inspection.sheet_names.map((sn) => (
                    <option key={sn} value={sn}>
                      {sn}
                    </option>
                  ))}
                </Select>
              </FormField>
              <FormField label={isVi ? "Dòng Header" : "Header Row"}>
                <Input
                  type="number"
                  min={1}
                  max={50}
                  className="w-20"
                  value={headerRow}
                  onChange={(e) => setHeaderRow(Math.max(1, Number(e.target.value) || 1))}
                />
              </FormField>
              <SemanticBadge tone="neutral" variant="outline">
                {inspection.sheet_names.length} sheets ·{" "}
                {inspection.source_checksum_sha256.slice(0, 10)}
              </SemanticBadge>
            </>
          )}
        </div>
      </Card>

      {/* Step 2 & 3: Import Profile & No-code Metadata Schema */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <Card className="space-y-3 p-4">
          <div className="flex items-center justify-between">
            <h3 className="font-semibold text-[var(--ve-text-primary)]">
              {isVi
                ? "2. Import Profile & Chính sách Session Boundary"
                : "2. Versioned Import Profile & Session Boundary Policy"}
            </h3>
            <Button
              size="sm"
              variant="secondary"
              data-testid="p40-save-profile"
              disabled={isImmutable || saveProfileMutation.isPending}
              onClick={() => saveProfileMutation.mutate()}
            >
              {isVi ? "Lưu Profile (v+1)" : "Save Profile Version"}
            </Button>
          </div>

          {(profilesQuery.data?.length ?? 0) > 0 && (
            <FormField label={isVi ? "Profile đã lưu" : "Saved Import Profiles"}>
              <Select
                controlSize="sm"
                value={selectedProfileId}
                onChange={(e) => {
                  const id = e.target.value;
                  setSelectedProfileId(id);
                  const found = profilesQuery.data?.find((p) => p.id === id);
                  if (found) {
                    setWorkingProfileConfig(found.config);
                    setProfileKey(found.profile_key);
                    setProfileName(found.name);
                    setResetMarkersText(
                      (found.config.session_boundary_policy?.reset_markers ?? []).join(", "),
                    );
                    setMetadataPrefixText(
                      (found.config.session_boundary_policy?.metadata_ref_prefixes ?? []).join(
                        ", ",
                      ),
                    );
                  }
                }}
              >
                <option value="">{isVi ? "-- Dùng cấu hình hiện tại --" : "-- Working config --"}</option>
                {(profilesQuery.data ?? []).map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.profile_key} (v{p.version_number}) — {p.name}
                  </option>
                ))}
              </Select>
            </FormField>
          )}

          <div className="grid grid-cols-2 gap-2">
            <FormField label="Profile Key">
              <Input
                value={profileKey}
                onChange={(e) => setProfileKey(e.target.value)}
              />
            </FormField>
            <FormField label={isVi ? "Reset Markers" : "Reset Markers"}>
              <Input
                data-testid="p40-reset-markers"
                value={resetMarkersText}
                onChange={(e) => setResetMarkersText(e.target.value)}
                placeholder="$RESET"
              />
            </FormField>
            <FormField label={isVi ? "Tiền tố Metadata Ref" : "Metadata Ref Prefixes"}>
              <Input
                value={metadataPrefixText}
                onChange={(e) => setMetadataPrefixText(e.target.value)}
                placeholder="_USER_METADATA_"
              />
            </FormField>
            <FormField label={isVi ? "Thiếu Boundary dòng đầu" : "Missing Initial Boundary"}>
              <Select
                controlSize="sm"
                value={missingBoundaryPolicy}
                onChange={(e) =>
                  setMissingBoundaryPolicy(
                    e.target.value as
                      | "require_explicit_policy"
                      | "start_new_conversation"
                      | "error",
                  )
                }
              >
                <option value="require_explicit_policy">
                  {isVi ? "Chặn (Yêu cầu chính sách rõ)" : "Block (Require explicit policy)"}
                </option>
                <option value="start_new_conversation">
                  {isVi ? "Mở hội thoại mới tường minh" : "Start new conversation explicitly"}
                </option>
              </Select>
            </FormField>
          </div>
        </Card>

        <Card className="space-y-3 p-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="font-semibold text-[var(--ve-text-primary)]">
              {isVi ? "3. No-code Metadata Schema" : "3. No-code Metadata Schema"}
            </h3>
            <div className="flex items-center gap-1.5">
              <Button
                size="sm"
                variant="ghost"
                data-testid="p40-toggle-json-schema"
                onClick={() => {
                  const next = !showJsonSchema;
                  setShowJsonSchema(next);
                  if (next) syncJsonSchemaMutation.mutate("to_json_schema");
                }}
              >
                <Code2 className="h-3.5 w-3.5" />
                {showJsonSchema ? "Visual" : "JSON Schema"}
              </Button>
              <Button
                size="sm"
                variant="secondary"
                data-testid="p40-save-schema"
                disabled={isImmutable || saveSchemaMutation.isPending}
                onClick={() => saveSchemaMutation.mutate()}
              >
                {isVi ? "Lưu Schema" : "Save Schema"}
              </Button>
            </div>
          </div>

          {!showJsonSchema ? (
            <div className="space-y-2">
              <div className="grid grid-cols-2 gap-2">
                <Input
                  value={schemaKey}
                  onChange={(e) => setSchemaKey(e.target.value)}
                  placeholder="schema_key"
                />
                <Input
                  value={schemaName}
                  onChange={(e) => setSchemaName(e.target.value)}
                  placeholder="Schema name"
                />
              </div>
              <div className="max-h-36 space-y-1.5 overflow-y-auto">
                {schemaFields.map((fld, idx) => (
                  <div key={`${fld.name}-${idx}`} className="flex items-center gap-1.5">
                    <Input
                      className="flex-1"
                      value={fld.name}
                      onChange={(e) => {
                        const copy = [...schemaFields];
                        copy[idx] = { ...fld, name: e.target.value };
                        setSchemaFields(copy);
                      }}
                    />
                    <Select
                      controlSize="sm"
                      className="w-28"
                      value={fld.field_type}
                      onChange={(e) => {
                        const copy = [...schemaFields];
                        copy[idx] = {
                          ...fld,
                          field_type: e.target.value as MetadataFieldSpec["field_type"],
                        };
                        setSchemaFields(copy);
                      }}
                    >
                      {METADATA_FIELD_TYPES.map((ft) => (
                        <option key={ft} value={ft}>
                          {ft}
                        </option>
                      ))}
                    </Select>
                    <label className="flex items-center gap-1 text-[11px]">
                      <input
                        type="checkbox"
                        checked={Boolean(fld.required)}
                        onChange={(e) => {
                          const copy = [...schemaFields];
                          copy[idx] = { ...fld, required: e.target.checked };
                          setSchemaFields(copy);
                        }}
                      />
                      req
                    </label>
                    <Button
                      size="sm"
                      variant="ghost"
                      aria-label="Remove field"
                      onClick={() => setSchemaFields(schemaFields.filter((_, i) => i !== idx))}
                    >
                      <Trash2 className="h-3 w-3" />
                    </Button>
                  </div>
                ))}
              </div>
              <Button
                size="sm"
                variant="ghost"
                onClick={() =>
                  setSchemaFields([
                    ...schemaFields,
                    {
                      name: `field_${schemaFields.length + 1}`,
                      field_type: "string",
                      required: false,
                      nullable: false,
                      has_default: false,
                      description: "",
                    },
                  ])
                }
              >
                <Plus className="h-3 w-3" />
                {isVi ? "Thêm trường metadata" : "Add metadata field"}
              </Button>
            </div>
          ) : (
            <div className="space-y-2">
              <textarea
                className="h-36 w-full rounded-md border border-[var(--ve-border-default)] bg-[var(--ve-bg-canvas)] p-2 font-mono text-[11px]"
                value={jsonSchemaText}
                onChange={(e) => setJsonSchemaText(e.target.value)}
              />
              <Button
                size="sm"
                variant="secondary"
                onClick={() => syncJsonSchemaMutation.mutate("from_json_schema")}
              >
                {isVi ? "Đồng bộ JSON → Visual" : "Sync JSON → Visual"}
              </Button>
            </div>
          )}
        </Card>
      </div>

      {/* Step 4 & 5: Compilation Preview, Conversation Grouping & Zero-Network Dry Payload */}
      <Card className="space-y-3 p-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Layers className="h-4 w-4 text-[var(--ve-text-muted)]" />
            <h3 className="font-semibold text-[var(--ve-text-primary)]">
              {isVi
                ? "4. Biên dịch Hội thoại, Validation & Dry Payload Preview (0 Network)"
                : "4. Conversation Compilation, Validation & Zero-Network Dry Payload"}
            </h3>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <Button
              size="sm"
              variant="secondary"
              data-testid="p40-preview-compile"
              disabled={!contentB64 || !selectedSheet || compilePreviewMutation.isPending}
              onClick={() => compilePreviewMutation.mutate()}
            >
              <Play className="h-3.5 w-3.5" />
              {isVi ? "Preview biên dịch" : "Preview Compilation"}
            </Button>
            {workingPayloadConfig && (
              <>
                <Button
                  size="sm"
                  variant="ghost"
                  data-testid="p40-save-payload-map"
                  disabled={isImmutable || savePayloadMappingMutation.isPending}
                  onClick={() => savePayloadMappingMutation.mutate(workingPayloadConfig)}
                >
                  {isVi ? "Lưu Payload Map" : "Save Payload Map"}
                </Button>
                <Button
                  size="sm"
                  variant="secondary"
                  data-testid="p40-dry-preview-btn"
                  disabled={dryPreviewMutation.isPending}
                  onClick={() => dryPreviewMutation.mutate()}
                >
                  {isVi ? "Dry Preview (0 Network)" : "Dry Preview (0 Network)"}
                </Button>
              </>
            )}
            <Button
              size="sm"
              variant="primary"
              data-testid="p40-commit-draft"
              disabled={isImmutable || !contentB64 || !selectedSheet || commitDraftMutation.isPending}
              onClick={() => commitDraftMutation.mutate()}
            >
              {isVi ? "Lưu Draft (Lossless)" : "Save Lossless Draft"}
            </Button>
          </div>
        </div>

        {compilation && (
          <div className="space-y-3" data-testid="p40-compilation-summary">
            <div className="flex flex-wrap items-center gap-2">
              <SemanticBadge tone="neutral" variant="soft">
                {compilation.total_rows} rows
              </SemanticBadge>
              <SemanticBadge tone="pass" variant="soft">
                {compilation.conversation_count} conversations
              </SemanticBadge>
              <SemanticBadge
                tone={compilation.blocking_issue_count === 0 ? "pass" : "fail"}
                variant="soft"
              >
                {compilation.blocking_issue_count} blocking issues
              </SemanticBadge>
              {(compilation.unmapped_columns?.length ?? 0) > 0 && (
                <SemanticBadge tone="uncertain" variant="outline">
                  Unmapped preserved: {compilation.unmapped_columns?.join(", ")}
                </SemanticBadge>
              )}
            </div>

            {(compilation.row_issues?.length ?? 0) > 0 && (
              <div className="rounded-md border border-[var(--ve-border-default)] bg-[var(--ve-bg-subtle)] p-2.5">
                <div className="mb-1 flex items-center gap-1.5 font-semibold text-[var(--ve-text-primary)]">
                  <ShieldAlert className="h-3.5 w-3.5 text-amber-600" />
                  <span>{isVi ? "Danh sách vấn đề theo dòng" : "Row-level Validation Issues"}</span>
                </div>
                <ul className="space-y-1 font-mono text-[11px]">
                  {(compilation.row_issues ?? []).slice(0, 10).map((iss, i) => (
                    <li key={i}>
                      [{iss.severity}] Row {iss.row_number} ({iss.code}): {iss.message}
                    </li>
                  ))}
                </ul>
              </div>
            )}

            <div className="space-y-2">
              {(compilation.compiled_conversations ?? []).slice(0, 6).map((conv) => (
                <div
                  key={conv.conversation_key}
                  className="rounded-md border border-[var(--ve-border-default)] p-2.5"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="font-mono font-semibold text-[var(--ve-text-primary)]">
                      {conv.conversation_key} — {conv.title}
                    </span>
                    <div className="flex items-center gap-1.5">
                      <SemanticBadge tone="neutral" variant="outline">
                        {conv.session_policy}
                      </SemanticBadge>
                      <SemanticBadge tone="neutral" variant="soft">
                        {(conv.turns ?? []).length} turns · rows{" "}
                        {(conv.source_row_numbers ?? []).join(",")}
                      </SemanticBadge>
                    </div>
                  </div>
                  <div className="mt-1.5 space-y-1 pl-2 text-[11px] text-[var(--ve-text-secondary)]">
                    {(conv.turns ?? []).map((trn) => (
                      <div key={trn.turn_index} className="truncate">
                        <span className="font-mono font-semibold">T{trn.turn_index}</span> (row{" "}
                        {trn.source_row_number}):{" "}
                        {String((trn.input_payload as Record<string, unknown>)?.text ?? "")}
                      </div>
                    ))}
                  </div>
                </div>
              ))}
            </div>
          </div>
        )}

        {dryPreview && (
          <div
            className="rounded-md border border-[var(--ve-border-default)] bg-[var(--ve-bg-subtle)] p-3"
            data-testid="p40-dry-preview-output"
          >
            <div className="mb-1.5 flex items-center justify-between">
              <span className="font-semibold">
                Target Payload Dry Preview ({dryPreview.session_placeholder})
              </span>
              <SemanticBadge tone={dryPreview.is_valid ? "pass" : "fail"} variant="soft">
                network_calls_made: {dryPreview.network_calls_made}
              </SemanticBadge>
            </div>
            <pre className="max-h-40 overflow-auto font-mono text-[11px]">
              {JSON.stringify(dryPreview.rendered_payload, null, 2)}
            </pre>
          </div>
        )}

        {effectiveBlockingCount > 0 && (
          <p className="text-[11px] text-[var(--ve-text-muted)]">
            {isVi
              ? "Lưu ý: Draft vẫn được lưu đầy đủ để kiểm tra, nhưng Publish bị chặn cho đến khi xử lý hết lỗi blocking."
              : "Note: Draft retains all rows for inspection, but Publish is blocked until blocking issues are resolved."}
          </p>
        )}

        {(payloadMappingsQuery.data?.length ?? 0) > 0 && (
          <div className="text-[11px] text-[var(--ve-text-muted)]">
            Saved Payload Mappings:{" "}
            {(payloadMappingsQuery.data ?? [])
              .map((m) => `${m.mapping_key}@v${m.version_number}`)
              .join(", ")}
            {" · "}Saved Schemas:{" "}
            {(schemasQuery.data ?? [])
              .map((s) => `${s.schema_key}@v${s.version_number}`)
              .join(", ")}
          </div>
        )}
      </Card>
    </div>
  );
}
