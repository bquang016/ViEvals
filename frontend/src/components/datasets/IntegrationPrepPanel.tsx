import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ChevronDown,
  ChevronUp,
  Code2,
  FileSpreadsheet,
  Layers,
  Link2,
  Lock,
  Play,
  Plus,
  ShieldAlert,
  SlidersHorizontal,
  Trash2,
  Upload,
} from "lucide-react";
import { useState } from "react";
import { apiClient, normalizeApiError } from "../../api/client";
import type { components } from "../../api/schema";
import { ErrorBanner } from "../shared";
import {
  Button,
  Card,
  Checkbox,
  FormField,
  Input,
  SelectMenu,
  SemanticBadge,
  Textarea,
  UiIcon,
  useToast,
} from "../ui";
import type { DatasetResponse, DatasetVersionResponse } from "./types";

type ImportProfileConfig = components["schemas"]["ImportProfileConfig"];
type MetadataSchemaConfig = components["schemas"]["MetadataSchemaConfig-Input"];
type MetadataFieldSpec = components["schemas"]["MetadataFieldSpec-Input"];
type TargetPayloadMappingConfig = components["schemas"]["TargetPayloadMappingConfig"];
type PayloadFieldMapping = components["schemas"]["PayloadFieldMapping"];
type TraceabilityLinkSpec = components["schemas"]["TraceabilityLinkSpec"];
type WorkbookInspectionResult = components["schemas"]["WorkbookInspectionResult"];
type WorkbookCompilationPreview = components["schemas"]["WorkbookCompilationPreview"];
type PayloadDryPreviewResult = components["schemas"]["PayloadDryPreviewResult"];

interface NamedPreconditionDraft {
  key: string;
  jsonText: string;
}

interface IntegrationPrepPanelProps {
  projectId: string;
  dataset: DatasetResponse;
  activeVersion: DatasetVersionResponse | undefined;
  locale: string;
  onRequestPublish?: () => void;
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

const PAYLOAD_SOURCE_KINDS: Array<PayloadFieldMapping["source_kind"]> = [
  "input_text",
  "input_json",
  "session_id_placeholder",
  "metadata_path",
  "variable",
  "static",
];

const CANONICAL_COLUMN_KEYS: ReadonlyArray<{ key: string; label: string }> = [
  { key: "raw_row_key", label: "Row / Case Key" },
  { key: "conversation_key", label: "Conversation Key" },
  { key: "turn_index", label: "Turn Index" },
  { key: "section_name", label: "Section / Title" },
  { key: "preconditions_raw", label: "Preconditions" },
  { key: "input_payload", label: "Input Sample" },
  { key: "expected_behavior", label: "Expected Behavior" },
  { key: "expected_flow", label: "Expected Flow" },
  { key: "traceability_ref", label: "Traceability Ref" },
];

function emptyMetadataField(name: string): MetadataFieldSpec {
  return {
    name,
    field_type: "string",
    required: false,
    nullable: false,
    has_default: false,
    description: "",
  };
}

function formatWorkbookIssueHint(code: string, message: string, isVi: boolean): string {
  if (!isVi) return message;
  const upper = code.toUpperCase();
  if (upper.includes("MISSING_INITIAL_BOUNDARY")) {
    return `${message} — Cách sửa: thêm $RESET ở dòng đầu hoặc bật chính sách mở hội thoại mới trong Cấu hình nâng cao.`;
  }
  if (upper.includes("UNRESOLVED_PRECONDITION")) {
    return `${message} — Cách sửa: kiểm tra lại khóa precondition trong sheet PRECONDITIONS hoặc khai báo thêm trong Cấu hình nâng cao.`;
  }
  if (upper.includes("MISSING_REQUIRED")) {
    return `${message} — Cách sửa: bổ sung dữ liệu cho cột bắt buộc (input_payload) hoặc kiểm tra ánh xạ cột.`;
  }
  if (upper.includes("DUPLICATE")) {
    return `${message} — Cách sửa: đảm bảo mỗi case_key/conversation_key không bị trùng lặp bất hợp lệ.`;
  }
  if (upper.includes("JSON")) {
    return `${message} — Cách sửa: kiểm tra lại cú pháp JSON hợp lệ trong ô dữ liệu hoặc sheet PRECONDITIONS.`;
  }
  return message;
}

/**
 * Phase 4.0 No-code First QA/QC Workbook & Integration Preparation Workspace (CP01-CP10, GUX01-GUX08).
 * Remediated for IA400-02 (full No-code parity) and IA400-03 (zero overflow/clipping/overlap).
 */
export function IntegrationPrepPanel({
  projectId,
  dataset,
  activeVersion,
  locale,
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

  // Import Profile, Secondary Sheets, Preconditions, Traceability & Custom Column Mapping state
  const [selectedProfileId, setSelectedProfileId] = useState<string>("");
  const [profileDirty, setProfileDirty] = useState(false);
  const [profileKey, setProfileKey] = useState("company_qa_six_field_v1");
  const [profileName, setProfileName] = useState("QA/QC 6-Field Workbook Template");
  const [precondSheetsText, setPrecondSheetsText] = useState("PRECONDITIONS, _PRECONDITIONS");
  const [traceSheetsText, setTraceSheetsText] = useState("Traceability");
  const [resetMarkersText, setResetMarkersText] = useState("$RESET");
  const [metadataPrefixText, setMetadataPrefixText] = useState("_USER_METADATA_");
  const [missingBoundaryPolicy, setMissingBoundaryPolicy] = useState<
    "require_explicit_policy" | "start_new_conversation" | "error"
  >("require_explicit_policy");
  const [boundaryMode, setBoundaryMode] = useState<
    "marker_in_column" | "explicit_conversation_id" | "row_per_case"
  >("marker_in_column");
  const [useMetadataSchema, setUseMetadataSchema] = useState(true);
  const [autoDetectedFormat, setAutoDetectedFormat] = useState<string | null>(null);
  const [showAdvancedConfig, setShowAdvancedConfig] = useState(false);
  const [columnMappings, setColumnMappings] = useState<Record<string, string[]>>({
    raw_row_key: ["id"],
    section_name: ["section_name"],
    preconditions_raw: ["custom_preconds", "custom_precond"],
    input_payload: ["custom_nlp_sample"],
    expected_behavior: ["custom_nlp_expected_dialog"],
    expected_flow: ["flow"],
  });
  const [namedPreconditions, setNamedPreconditions] = useState<NamedPreconditionDraft[]>([]);
  const [inlineTraceLinks, setInlineTraceLinks] = useState<TraceabilityLinkSpec[]>([]);
  const [showColumnMapper, setShowColumnMapper] = useState(false);
  const [showPrecondBuilder, setShowPrecondBuilder] = useState(false);
  const [showTraceBuilder, setShowTraceBuilder] = useState(false);
  const [workingProfileConfig, setWorkingProfileConfig] = useState<ImportProfileConfig | null>(
    null,
  );

  // Metadata Schema state (No-code with nested objects/arrays + optional JSON Schema toggle)
  const [selectedSchemaId, setSelectedSchemaId] = useState<string>("");
  const [schemaDirty, setSchemaDirty] = useState(false);
  const [schemaKey, setSchemaKey] = useState("foodgo_user_metadata_v1");
  const [schemaName, setSchemaName] = useState("User Metadata Schema");
  const [schemaFields, setSchemaFields] = useState<MetadataFieldSpec[]>([
    { ...emptyMetadataField("external_user_id"), required: true },
    emptyMetadataField("language"),
  ]);
  const [showJsonSchema, setShowJsonSchema] = useState(false);
  const [jsonSchemaText, setJsonSchemaText] = useState("");

  // Payload Mapping state (No-code visual field mapper + zero-network dry preview)
  const [selectedPayloadId, setSelectedPayloadId] = useState<string>("");
  const [payloadDirty, setPayloadDirty] = useState(false);
  const [workingPayloadConfig, setWorkingPayloadConfig] =
    useState<TargetPayloadMappingConfig | null>(null);
  const [showPayloadMapper, setShowPayloadMapper] = useState(false);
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

      // R05/R06: Auto-detect structured multi-turn UAT workbook format (case_key/conversation_key + input_payload)
      const pickedSheetInfo = (data.sheets ?? []).find((s) => s.sheet_name === pick);
      const headerSet = new Set(
        (pickedSheetInfo?.detected_headers ?? []).map((h) => h.trim().toLowerCase()),
      );
      if (
        headerSet.has("input_payload") &&
        (headerSet.has("case_key") || headerSet.has("conversation_key"))
      ) {
        setSelectedProfileId("");
        setProfileDirty(false);
        setWorkingProfileConfig(null);
        setProfileKey("structured_uat_workbook_v1");
        setProfileName("Structured Multi-Turn UAT Workbook");
        setBoundaryMode("explicit_conversation_id");
        setMissingBoundaryPolicy("start_new_conversation");
        setResetMarkersText("$RESET");
        setPrecondSheetsText("PRECONDITIONS, _PRECONDITIONS");
        setTraceSheetsText("Traceability");
        setColumnMappings({
          conversation_key: ["conversation_key", "conversation_id", "conv_key"],
          raw_row_key: ["case_key", "external_case_key", "id"],
          turn_index: ["turn_index", "turn_no", "turn"],
          section_name: ["category", "section_name"],
          preconditions_raw: ["precondition", "preconditions", "custom_preconds", "custom_precond"],
          input_payload: ["input_payload", "input", "prompt"],
          expected_behavior: ["expected_behavior", "expected"],
          expected_flow: ["expected_flow", "flow"],
          traceability_ref: ["traceability_ref", "trace_ref"],
        });
        setSelectedSchemaId("");
        setUseMetadataSchema(false);
        setSelectedPayloadId("");
        setWorkingPayloadConfig(null);
        setAutoDetectedFormat(
          isVi
            ? "Đã tự động nhận diện định dạng Workbook UAT chuẩn (đa lượt, 3 sheet)"
            : "Auto-detected Structured Multi-Turn UAT Workbook format (3 sheets)",
        );
      } else {
        setAutoDetectedFormat(null);
      }
    },
    onError: (e: unknown) => setErrorMsg(normalizeApiError(e).message),
  });

  const markProfileEdited = () => {
    setProfileDirty(true);
  };

  const markSchemaEdited = () => {
    setSchemaDirty(true);
  };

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
    const precondSheets = precondSheetsText
      .split(",")
      .map((s) => s.trim())
      .filter(Boolean);
    const traceSheets = traceSheetsText
      .split(",")
      .map((s) => s.trim())
      .filter(Boolean);
    const inlineDefs: Record<string, unknown> = {};
    for (const item of namedPreconditions) {
      const k = item.key.trim();
      if (!k) continue;
      inlineDefs[k] = JSON.parse(item.jsonText || "{}");
    }
    return {
      profile_key: profileKey.trim() || "custom_profile",
      name: profileName.trim() || "Custom Import Profile",
      version_number: base?.version_number ?? 1,
      description: base?.description ?? "",
      source_sheet_aliases: selectedSheet
        ? [selectedSheet]
        : (base?.source_sheet_aliases ?? ["Test data"]),
      preconditions_sheet_aliases: precondSheets,
      traceability_sheet_aliases: traceSheets,
      header_row: headerRow,
      column_mappings: columnMappings,
      required_fields: base?.required_fields ?? ["input_payload"],
      unmapped_behavior: "preserve_raw",
      transforms: ["trim", "normalize_newlines"],
      session_boundary_policy: {
        mode: boundaryMode,
        reset_markers: markers,
        marker_match_mode: "token",
        missing_initial_boundary_policy: missingBoundaryPolicy,
        continuation_without_marker: "continue_previous",
        metadata_ref_prefixes: prefixes,
        unknown_marker_policy: "preserve_and_block_publish",
      },
      inline_precondition_defs: inlineDefs,
      inline_traceability_links: inlineTraceLinks.filter(
        (lnk) => Boolean(lnk.rule_id || lnk.requirement_id || lnk.expected_behavior_ref),
      ),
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
      setProfileDirty(false);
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
      setSchemaDirty(false);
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
      setPayloadDirty(false);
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
            mapping_id: workingPayloadConfig ? undefined : selectedPayloadId || undefined,
            mapping_config: workingPayloadConfig ?? undefined,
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
      const useSavedProfile = Boolean(selectedProfileId && !profileDirty);
      const useSavedSchema = Boolean(selectedSchemaId && !schemaDirty);
      const useSavedPayload = Boolean(selectedPayloadId && !payloadDirty);
      const { data, error } = await apiClient.POST(
        "/api/v1/datasets/{dataset_id}/workbook/preview",
        {
          params: { path: { dataset_id: dataset.id } },
          body: {
            filename: filename || "workbook.xlsx",
            content_base64: contentB64,
            import_profile_id: useSavedProfile ? selectedProfileId : undefined,
            profile_config: useSavedProfile ? undefined : buildCurrentProfileConfig(),
            metadata_schema_id: useSavedSchema ? selectedSchemaId : undefined,
            metadata_schema_config:
              useSavedSchema || !useMetadataSchema ? undefined : buildCurrentMetadataSchema(),
            payload_mapping_id: useSavedPayload ? selectedPayloadId : undefined,
            payload_mapping_config: useSavedPayload
              ? undefined
              : (workingPayloadConfig ?? undefined),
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
      const useSavedProfile = Boolean(selectedProfileId && !profileDirty);
      const useSavedSchema = Boolean(selectedSchemaId && !schemaDirty);
      const useSavedPayload = Boolean(selectedPayloadId && !payloadDirty);
      const { data, error } = await apiClient.POST(
        "/api/v1/datasets/{dataset_id}/workbook/commit-draft",
        {
          params: { path: { dataset_id: dataset.id } },
          body: {
            filename: filename || "workbook.xlsx",
            content_base64: contentB64,
            import_profile_id: useSavedProfile ? selectedProfileId : undefined,
            profile_config: useSavedProfile ? undefined : buildCurrentProfileConfig(),
            metadata_schema_id: useSavedSchema ? selectedSchemaId : undefined,
            metadata_schema_config:
              useSavedSchema || !useMetadataSchema ? undefined : buildCurrentMetadataSchema(),
            payload_mapping_id: useSavedPayload ? selectedPayloadId : undefined,
            payload_mapping_config: useSavedPayload
              ? undefined
              : (workingPayloadConfig ?? undefined),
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
      void queryClient.invalidateQueries({ queryKey: ["integration-prep", "version-config"] });
      pushToast({
        title: isVi
          ? "Đã lưu bản nháp workbook — sẵn sàng Xuất bản (Publish)"
          : "Saved lossless workbook draft — ready to publish",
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
    setProfileDirty(false);
    setWorkingProfileConfig(prof);
    setProfileKey(prof.profile_key);
    setProfileName(prof.name);
    setPrecondSheetsText((prof.preconditions_sheet_aliases ?? []).join(", "));
    setTraceSheetsText((prof.traceability_sheet_aliases ?? []).join(", "));
    setColumnMappings(prof.column_mappings ?? {});
    setNamedPreconditions(
      Object.entries(prof.inline_precondition_defs ?? {}).map(([k, v]) => ({
        key: k,
        jsonText: JSON.stringify(v),
      })),
    );
    setInlineTraceLinks(prof.inline_traceability_links ?? []);
    setResetMarkersText((prof.session_boundary_policy?.reset_markers ?? []).join(", "));
    setMetadataPrefixText((prof.session_boundary_policy?.metadata_ref_prefixes ?? []).join(", "));
    setMissingBoundaryPolicy(
      prof.session_boundary_policy?.missing_initial_boundary_policy ?? "require_explicit_policy",
    );
    setBoundaryMode(prof.session_boundary_policy?.mode ?? "marker_in_column");
    setUseMetadataSchema(true);
    setAutoDetectedFormat(null);
    setShowAdvancedConfig(true);

    setSelectedSchemaId("");
    setSchemaDirty(false);
    setSchemaKey(mSchema.schema_key);
    setSchemaName(mSchema.name);
    setSchemaFields(mSchema.fields ?? []);

    setSelectedPayloadId("");
    setPayloadDirty(false);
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

  const updatePayloadField = (idx: number, patch: Partial<PayloadFieldMapping>) => {
    if (!workingPayloadConfig) return;
    setPayloadDirty(true);
    const next = [...(workingPayloadConfig.field_mappings ?? [])];
    next[idx] = { ...next[idx], ...patch };
    setWorkingPayloadConfig({ ...workingPayloadConfig, field_mappings: next });
  };

  return (
    <div className="min-w-0 space-y-4 text-xs" data-testid="integration-prep-panel">
      {errorMsg && <ErrorBanner message={errorMsg} />}

      {/* Immutable snapshot status banner */}
      {versionCfg && (
        <Card className="flex flex-wrap items-center justify-between gap-2 overflow-hidden border-[var(--ve-border-default)] p-3">
          <div className="flex min-w-0 flex-wrap items-center gap-2">
            {isImmutable ? (
              <SemanticBadge tone="pass" variant="soft">
                <UiIcon icon={Lock} size="xs" className="mr-1 inline" />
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
            <span className="truncate font-mono text-[11px] text-[var(--ve-text-muted)]">
              {versionCfg.source_filename} · sheet: {versionCfg.selected_sheet} · sha256:{" "}
              {versionCfg.source_checksum_sha256.slice(0, 12)}
            </span>
          </div>
          {!isImmutable && (
            <span
              data-testid="p40-publish-guidance"
              className="text-[11px] text-[var(--ve-text-muted)]"
            >
              {versionCfg.can_publish
                ? isVi
                  ? 'Dùng nút "Xuất bản Snapshot" ở thanh trên để chốt phiên bản cố định.'
                  : 'Use "Publish Snapshot" in the header above to freeze an immutable version.'
                : isVi
                  ? "Cần xử lý hết lỗi blocking trước khi xuất bản Snapshot."
                  : "Resolve all blocking issues before publishing a snapshot."}
            </span>
          )}
        </Card>
      )}

      {/* Step 1: Multi-sheet Workbook Upload */}
      <Card className="min-w-0 space-y-3 overflow-visible p-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex min-w-0 items-center gap-2">
            <UiIcon icon={FileSpreadsheet} size="md" className="text-[var(--ve-text-muted)]" />
            <h3 className="font-semibold text-[var(--ve-text-primary)]">
              {isVi
                ? "1. Tải Workbook Excel (.xlsx) và chọn sheet"
                : "1. Upload Excel workbook (.xlsx) and select sheet"}
            </h3>
          </div>
        </div>

        {autoDetectedFormat && (
          <div className="flex flex-wrap items-center gap-2 rounded-md border border-[var(--ve-border-subtle)] bg-[var(--ve-bg-subtle)] px-2.5 py-2">
            <SemanticBadge tone="pass" variant="soft">
              {autoDetectedFormat}
            </SemanticBadge>
            <Button
              size="sm"
              variant="secondary"
              data-testid="p40-quick-preview-btn"
              loading={compilePreviewMutation.isPending}
              disabled={!contentB64 || !selectedSheet}
              onClick={() => compilePreviewMutation.mutate()}
            >
              <UiIcon icon={Play} size="xs" />
              {isVi ? "1. Xem trước" : "1. Preview"}
            </Button>
            <Button
              size="sm"
              variant="primary"
              data-testid="p40-quick-commit-btn"
              loading={commitDraftMutation.isPending}
              disabled={isImmutable || !contentB64 || !selectedSheet}
              onClick={() => commitDraftMutation.mutate()}
            >
              {isVi ? "2. Lưu bản nháp" : "2. Save draft"}
            </Button>
          </div>
        )}

        <div className="flex flex-wrap items-end gap-3">
          <FormField label={isVi ? "Chọn file .xlsx" : "Upload .xlsx workbook"}>
            <label className="inline-flex max-w-full cursor-pointer items-center gap-1.5 rounded-md border border-[var(--ve-border-default)] bg-[var(--ve-bg-elevated)] px-3 py-1.5 text-xs font-medium hover:bg-[var(--ve-bg-subtle)]">
              <UiIcon icon={Upload} size="sm" />
              <span className="truncate">
                {filename || (isVi ? "Chọn tệp .xlsx..." : "Choose .xlsx file...")}
              </span>
              <input
                type="file"
                accept=".xlsx"
                disabled={isImmutable}
                data-testid="p40-xlsx-upload"
                className="sr-only"
                onChange={async (e) => {
                  const f = e.target.files?.[0];
                  if (!f) return;
                  const lowerName = f.name.toLowerCase();
                  if (!lowerName.endsWith(".xlsx")) {
                    const msg = isVi
                      ? `Tệp '${f.name}' không đúng định dạng. Vui lòng chọn tệp Excel (.xlsx).`
                      : `File '${f.name}' is not supported. Please select an Excel (.xlsx) file.`;
                    setErrorMsg(msg);
                    pushToast({
                      tone: "error",
                      title: isVi ? "Tệp không hợp lệ" : "Invalid file",
                      description: msg,
                    });
                    e.target.value = "";
                    return;
                  }
                  if (f.size === 0 || f.size > 10 * 1024 * 1024) {
                    const msg = isVi
                      ? "Tệp rỗng hoặc vượt quá giới hạn 10 MB."
                      : "File is empty or exceeds the 10 MB limit.";
                    setErrorMsg(msg);
                    pushToast({
                      tone: "error",
                      title: isVi ? "Tệp không hợp lệ" : "Invalid file",
                      description: msg,
                    });
                    e.target.value = "";
                    return;
                  }
                  setErrorMsg(null);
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
                <SelectMenu
                  size="sm"
                  className="w-44 max-w-full"
                  ariaLabel={isVi ? "Sheet đích" : "Target Sheet"}
                  testId="p40-sheet-select"
                  value={selectedSheet}
                  onChange={setSelectedSheet}
                  options={inspection.sheet_names.map((sn) => ({ value: sn, label: sn }))}
                />
              </FormField>
              <FormField label={isVi ? "Dòng Header" : "Header Row"}>
                <Input
                  type="number"
                  min={1}
                  max={50}
                  className="w-20"
                  data-testid="p40-header-row"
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

      {/* Advanced configuration toggle (collapsed by default for No-code First workflow) */}
      <button
        type="button"
        data-testid="p40-toggle-advanced"
        onClick={() => setShowAdvancedConfig((v) => !v)}
        className="flex w-full cursor-pointer items-center justify-between rounded-lg border border-[var(--ve-border-default)] bg-[var(--ve-bg-subtle)] px-3 py-2 text-left text-xs transition-colors hover:bg-[var(--ve-bg-muted)]"
      >
        <div className="flex items-center gap-2">
          <UiIcon icon={SlidersHorizontal} size="sm" className="text-[var(--ve-text-muted)]" />
          <div>
            <div className="font-medium text-[var(--ve-text-primary)]">
              {showAdvancedConfig
                ? isVi
                  ? "Ẩn cấu hình nâng cao"
                  : "Hide advanced configuration"
                : isVi
                  ? "Cấu hình nâng cao (tùy chọn)"
                  : "Advanced configuration (optional)"}
            </div>
            <div className="text-[11px] text-[var(--ve-text-muted)]">
              {isVi
                ? "Import Profile, quy tắc ngắt phiên $RESET, Metadata Schema và dữ liệu thử nghiệm"
                : "Import profile, $RESET session boundary rules, metadata schema, and demo fixtures"}
            </div>
          </div>
        </div>
        <UiIcon
          icon={showAdvancedConfig ? ChevronUp : ChevronDown}
          size="sm"
          className="text-[var(--ve-text-muted)]"
        />
      </button>

      {/* Step 2 & 3: Import Profile & No-code Metadata Schema (Responsive, zero overflow/clipping) */}
      {showAdvancedConfig && (
      <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-[var(--ve-border-subtle)] bg-[var(--ve-bg-subtle)] px-3 py-2 text-xs">
        <span className="text-[var(--ve-text-secondary)]">
          {isVi
            ? "Dữ liệu thử nghiệm tích hợp sẵn (chỉ dùng khi muốn thử nhanh định dạng):"
            : "Built-in demo workbooks (optional, for quick format testing):"}
        </span>
        <div className="flex flex-wrap items-center gap-2">
          <Button
            size="sm"
            variant="secondary"
            data-testid="load-synthetic-foodgo"
            disabled={isImmutable || !templatesQuery.data}
            onClick={() => loadSyntheticBundle("foodgo")}
          >
            {isVi ? "Tải mẫu FoodGo" : "Load FoodGo sample"}
          </Button>
          <Button
            size="sm"
            variant="secondary"
            data-testid="load-synthetic-helpdesk"
            disabled={isImmutable || !templatesQuery.data}
            onClick={() => loadSyntheticBundle("helpdesk")}
          >
            {isVi ? "Tải mẫu IT Helpdesk" : "Load IT Helpdesk sample"}
          </Button>
        </div>
      </div>
      <div className="grid min-w-0 grid-cols-1 gap-4 xl:grid-cols-2">
        <Card className="min-w-0 space-y-3 overflow-visible p-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex min-w-0 flex-wrap items-center gap-1.5">
              <h3 className="min-w-0 font-semibold text-[var(--ve-text-primary)]">
                {isVi
                  ? "2. Import Profile & Chính sách Session Boundary"
                  : "2. Versioned Import Profile & Session Boundary"}
              </h3>
              {profileDirty && selectedProfileId && (
                <span data-testid="p40-profile-dirty-badge">
                  <SemanticBadge tone="uncertain" variant="soft">
                    {isVi ? "Đã sửa (dùng inline)" : "Unsaved edits (inline)"}
                  </SemanticBadge>
                </span>
              )}
            </div>
            <div className="flex flex-wrap items-center gap-1.5">
              <Button
                size="sm"
                variant="ghost"
                data-testid="p40-toggle-col-map"
                onClick={() => setShowColumnMapper((v) => !v)}
              >
                <UiIcon icon={SlidersHorizontal} size="sm" />
                {isVi ? "Map cột" : "Column Map"}
              </Button>
              <Button
                size="sm"
                variant="ghost"
                data-testid="p40-toggle-precond-builder"
                onClick={() => setShowPrecondBuilder((v) => !v)}
              >
                <UiIcon icon={Plus} size="xs" />
                {isVi ? "Preconditions" : "Preconditions"}
              </Button>
              <Button
                size="sm"
                variant="ghost"
                data-testid="p40-toggle-trace-builder"
                onClick={() => setShowTraceBuilder((v) => !v)}
              >
                <UiIcon icon={Link2} size="xs" />
                {isVi ? "Traceability" : "Traceability"}
              </Button>
              <Button
                size="sm"
                variant="secondary"
                data-testid="p40-save-profile"
                disabled={isImmutable || saveProfileMutation.isPending}
                onClick={() => saveProfileMutation.mutate()}
              >
                {isVi ? "Lưu Profile (v+1)" : "Save Profile (v+1)"}
              </Button>
            </div>
          </div>

          {(profilesQuery.data?.length ?? 0) > 0 && (
            <div className="min-w-0">
              <FormField label={isVi ? "Profile đã lưu" : "Saved Import Profiles"}>
                <SelectMenu
                  size="sm"
                  className="w-full min-w-0 max-w-full"
                  ariaLabel={isVi ? "Profile đã lưu" : "Saved Import Profiles"}
                  testId="p40-saved-profile-select"
                  value={selectedProfileId}
                  onChange={(id) => {
                    setSelectedProfileId(id);
                    setProfileDirty(false);
                    const found = profilesQuery.data?.find((p) => p.id === id);
                    if (found) {
                      setWorkingProfileConfig(found.config);
                      setProfileKey(found.profile_key);
                      setProfileName(found.name);
                      setPrecondSheetsText(
                        (found.config.preconditions_sheet_aliases ?? []).join(", "),
                      );
                      setTraceSheetsText(
                        (found.config.traceability_sheet_aliases ?? []).join(", "),
                      );
                      setColumnMappings(found.config.column_mappings ?? {});
                      setNamedPreconditions(
                        Object.entries(found.config.inline_precondition_defs ?? {}).map(
                          ([k, v]) => ({ key: k, jsonText: JSON.stringify(v) }),
                        ),
                      );
                      setInlineTraceLinks(found.config.inline_traceability_links ?? []);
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
                  options={[
                    {
                      value: "",
                      label: isVi ? "-- Dùng cấu hình hiện tại --" : "-- Working config --",
                    },
                    ...(profilesQuery.data ?? []).map((p) => ({
                      value: p.id,
                      label: `${p.profile_key} (v${p.version_number}) — ${p.name}`,
                    })),
                  ]}
                />
              </FormField>
            </div>
          )}

          <div className="grid min-w-0 grid-cols-1 gap-2.5 sm:grid-cols-2">
            <div className="min-w-0">
              <FormField label="Profile Key">
                <Input
                  className="w-full min-w-0"
                  data-testid="p40-profile-key"
                  value={profileKey}
                  onChange={(e) => {
                    markProfileEdited();
                    setProfileKey(e.target.value);
                  }}
                />
              </FormField>
            </div>
            <div className="min-w-0">
              <FormField label={isVi ? "Reset Markers" : "Reset Markers"}>
                <Input
                  className="w-full min-w-0"
                  data-testid="p40-reset-markers"
                  value={resetMarkersText}
                  onChange={(e) => {
                    markProfileEdited();
                    setResetMarkersText(e.target.value);
                  }}
                  placeholder="$RESET"
                />
              </FormField>
            </div>
            <div className="min-w-0">
              <FormField label={isVi ? "Tiền tố Metadata Ref" : "Metadata Ref Prefixes"}>
                <Input
                  className="w-full min-w-0"
                  data-testid="p40-metadata-prefixes"
                  value={metadataPrefixText}
                  onChange={(e) => {
                    markProfileEdited();
                    setMetadataPrefixText(e.target.value);
                  }}
                  placeholder="_USER_METADATA_"
                />
              </FormField>
            </div>
            <div className="min-w-0">
              <FormField label={isVi ? "Thiếu Boundary dòng đầu" : "Missing Initial Boundary"}>
                <SelectMenu
                  size="sm"
                  className="w-full min-w-0 max-w-full"
                  ariaLabel={isVi ? "Thiếu Boundary dòng đầu" : "Missing Initial Boundary"}
                  testId="p40-missing-boundary-select"
                  value={missingBoundaryPolicy}
                  onChange={(val) => {
                    markProfileEdited();
                    setMissingBoundaryPolicy(
                      val as "require_explicit_policy" | "start_new_conversation" | "error",
                    );
                  }}
                  options={[
                    {
                      value: "require_explicit_policy",
                      label: isVi
                        ? "Chặn (Yêu cầu chính sách rõ)"
                        : "Block (Require explicit policy)",
                    },
                    {
                      value: "start_new_conversation",
                      label: isVi
                        ? "Mở hội thoại mới tường minh"
                        : "Start new conversation explicitly",
                    },
                  ]}
                />
              </FormField>
            </div>
            <div className="min-w-0">
              <FormField label={isVi ? "Sheet Preconditions" : "Preconditions Sheet Aliases"}>
                <Input
                  className="w-full min-w-0 font-mono text-[11px]"
                  data-testid="p40-precond-sheets"
                  value={precondSheetsText}
                  onChange={(e) => {
                    markProfileEdited();
                    setPrecondSheetsText(e.target.value);
                  }}
                  placeholder="PRECONDITIONS, _PRECONDITIONS"
                />
              </FormField>
            </div>
            <div className="min-w-0">
              <FormField label={isVi ? "Sheet Traceability" : "Traceability Sheet Aliases"}>
                <Input
                  className="w-full min-w-0 font-mono text-[11px]"
                  data-testid="p40-trace-sheets"
                  value={traceSheetsText}
                  onChange={(e) => {
                    markProfileEdited();
                    setTraceSheetsText(e.target.value);
                  }}
                  placeholder="Traceability"
                />
              </FormField>
            </div>
          </div>

          {/* No-code Custom Column & Alias Mapping Editor (CP02/CP03/CP04) */}
          {showColumnMapper && (
            <div
              className="space-y-2 rounded-md border border-[var(--ve-border-default)] bg-[var(--ve-bg-subtle)] p-2.5"
              data-testid="p40-column-mapper"
            >
              <p className="text-[11px] font-semibold text-[var(--ve-text-primary)]">
                {isVi
                  ? "Ánh xạ cột & aliases (phân tách bằng dấu phẩy)"
                  : "Column & Alias Mapping (comma-separated aliases)"}
              </p>
              <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                {CANONICAL_COLUMN_KEYS.map(({ key, label }) => (
                  <div key={key} className="min-w-0">
                    <FormField label={label}>
                      <Input
                        className="w-full min-w-0 font-mono text-[11px]"
                        data-testid={`p40-colmap-${key}`}
                        value={(columnMappings[key] ?? []).join(", ")}
                        onChange={(e) => {
                          markProfileEdited();
                          const aliases = e.target.value
                            .split(",")
                            .map((s) => s.trim())
                            .filter(Boolean);
                          setColumnMappings((prev) => ({ ...prev, [key]: aliases }));
                        }}
                      />
                    </FormField>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* No-code Named Preconditions Builder (CP06 / IA400-02) */}
          {showPrecondBuilder && (
            <div
              className="space-y-2 rounded-md border border-[var(--ve-border-default)] bg-[var(--ve-bg-subtle)] p-2.5"
              data-testid="p40-precond-builder"
            >
              <div className="flex items-center justify-between gap-2">
                <p className="text-[11px] font-semibold text-[var(--ve-text-primary)]">
                  {isVi
                    ? "Khai báo Precondition đặt tên (metadata/variable)"
                    : "Named Precondition Declarations (metadata / fixture / variable)"}
                </p>
                <Button
                  size="sm"
                  variant="ghost"
                  data-testid="p40-add-precond-def"
                  onClick={() => {
                    markProfileEdited();
                    const pref = metadataPrefixText.split(",")[0]?.trim() || "_USER_METADATA_";
                    setNamedPreconditions((prev) => [
                      ...prev,
                      {
                        key: `${pref}CUSTOM_${prev.length + 1}`,
                        jsonText: '{"language":"vi"}',
                      },
                    ]);
                  }}
                >
                  <UiIcon icon={Plus} size="xs" />
                  {isVi ? "Thêm Precondition" : "Add Precondition"}
                </Button>
              </div>
              {namedPreconditions.map((item, idx) => (
                <div key={idx} className="grid grid-cols-1 gap-1.5 sm:grid-cols-12">
                  <Input
                    className="font-mono text-[11px] sm:col-span-5"
                    data-testid={`p40-precond-key-${idx}`}
                    value={item.key}
                    placeholder="_USER_METADATA_CUSTOM"
                    onChange={(e) => {
                      markProfileEdited();
                      const next = [...namedPreconditions];
                      next[idx] = { ...item, key: e.target.value };
                      setNamedPreconditions(next);
                    }}
                  />
                  <Input
                    className="font-mono text-[11px] sm:col-span-6"
                    data-testid={`p40-precond-json-${idx}`}
                    value={item.jsonText}
                    placeholder='{"external_user_id":"syn_1"}'
                    onChange={(e) => {
                      markProfileEdited();
                      const next = [...namedPreconditions];
                      next[idx] = { ...item, jsonText: e.target.value };
                      setNamedPreconditions(next);
                    }}
                  />
                  <div className="flex justify-end sm:col-span-1">
                    <Button
                      size="sm"
                      variant="ghost"
                      aria-label={`Remove precondition ${item.key}`}
                      onClick={() => {
                        markProfileEdited();
                        setNamedPreconditions(namedPreconditions.filter((_, i) => i !== idx));
                      }}
                    >
                      <UiIcon icon={Trash2} size="xs" />
                    </Button>
                  </div>
                </div>
              ))}
            </div>
          )}

          {/* No-code Explicit Traceability Scope & Version Mapper (CP07 / IA400-02 / IA402-02) */}
          {showTraceBuilder && (
            <div
              className="space-y-2 rounded-md border border-[var(--ve-border-default)] bg-[var(--ve-bg-subtle)] p-2.5"
              data-testid="p40-trace-builder"
            >
              <div className="flex items-center justify-between gap-2">
                <p className="text-[11px] font-semibold text-[var(--ve-text-primary)]">
                  {isVi
                    ? "Quy tắc Traceability tường minh (scope & version)"
                    : "Explicit Traceability Rules (Scope & Version)"}
                </p>
                <Button
                  size="sm"
                  variant="ghost"
                  data-testid="p40-add-trace-rule"
                  onClick={() => {
                    markProfileEdited();
                    setInlineTraceLinks((prev) => [
                      ...prev,
                      {
                        scope: "row",
                        target_key: "FG-SYN-001",
                        rule_id: `RULE-CUSTOM-${prev.length + 1}`,
                        requirement_id: "REQ-CUSTOM",
                        expected_flow: null,
                        expected_behavior_ref: null,
                        source_sheet: "ui_nocode",
                        source_version: "v1.0",
                        conversation_key: "",
                        turn_index: null,
                        provenance: { source: "ui_nocode" },
                      },
                    ]);
                  }}
                >
                  <UiIcon icon={Plus} size="xs" />
                  {isVi ? "Thêm Rule" : "Add Trace Rule"}
                </Button>
              </div>
              {inlineTraceLinks.map((lnk, idx) => (
                <div key={idx} className="grid grid-cols-1 gap-1.5 sm:grid-cols-12">
                  <SelectMenu
                    size="sm"
                    className="w-full sm:col-span-2"
                    ariaLabel={`Traceability scope ${idx + 1}`}
                    testId={`p40-trace-scope-${idx}`}
                    value={lnk.scope ?? "row"}
                    onChange={(val) => {
                      markProfileEdited();
                      const next = [...inlineTraceLinks];
                      next[idx] = {
                        ...lnk,
                        scope: val as TraceabilityLinkSpec["scope"],
                      };
                      setInlineTraceLinks(next);
                    }}
                    options={[
                      { value: "row", label: "row" },
                      { value: "conversation", label: "conversation" },
                      { value: "flow", label: "flow" },
                      { value: "global", label: "global" },
                    ]}
                  />
                  <Input
                    className="font-mono text-[11px] sm:col-span-3"
                    data-testid={`p40-trace-target-${idx}`}
                    value={lnk.target_key ?? ""}
                    placeholder="target key / flow"
                    onChange={(e) => {
                      markProfileEdited();
                      const next = [...inlineTraceLinks];
                      next[idx] = { ...lnk, target_key: e.target.value || null };
                      setInlineTraceLinks(next);
                    }}
                  />
                  <Input
                    className="font-mono text-[11px] sm:col-span-3"
                    data-testid={`p40-trace-rule-${idx}`}
                    value={lnk.rule_id ?? ""}
                    placeholder="RULE-ID"
                    onChange={(e) => {
                      markProfileEdited();
                      const next = [...inlineTraceLinks];
                      next[idx] = { ...lnk, rule_id: e.target.value || null };
                      setInlineTraceLinks(next);
                    }}
                  />
                  <Input
                    className="font-mono text-[11px] sm:col-span-3"
                    data-testid={`p40-trace-ver-${idx}`}
                    value={lnk.source_version ?? "v1.0"}
                    placeholder="v1.0"
                    onChange={(e) => {
                      markProfileEdited();
                      const next = [...inlineTraceLinks];
                      next[idx] = { ...lnk, source_version: e.target.value || "v1" };
                      setInlineTraceLinks(next);
                    }}
                  />
                  <div className="flex justify-end sm:col-span-1">
                    <Button
                      size="sm"
                      variant="ghost"
                      aria-label={`Remove trace rule ${lnk.rule_id ?? idx}`}
                      onClick={() => {
                        markProfileEdited();
                        setInlineTraceLinks(inlineTraceLinks.filter((_, i) => i !== idx));
                      }}
                    >
                      <UiIcon icon={Trash2} size="xs" />
                    </Button>
                  </div>
                </div>
              ))}
            </div>
          )}
        </Card>

        <Card className="min-w-0 space-y-3 overflow-visible p-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex min-w-0 flex-wrap items-center gap-1.5">
              <h3 className="min-w-0 font-semibold text-[var(--ve-text-primary)]">
                {isVi ? "3. No-code Metadata Schema" : "3. No-code Metadata Schema"}
              </h3>
              {schemaDirty && selectedSchemaId && (
                <span data-testid="p40-schema-dirty-badge">
                  <SemanticBadge tone="uncertain" variant="soft">
                    {isVi ? "Đã sửa (dùng inline)" : "Unsaved edits (inline)"}
                  </SemanticBadge>
                </span>
              )}
            </div>
            <div className="flex flex-wrap items-center gap-1.5">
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
                <UiIcon icon={Code2} size="sm" />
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
            <div className="min-w-0 space-y-2.5">
              <div className="grid min-w-0 grid-cols-1 gap-2 sm:grid-cols-2">
                <Input
                  className="w-full min-w-0"
                  value={schemaKey}
                  onChange={(e) => {
                    markSchemaEdited();
                    setSchemaKey(e.target.value);
                  }}
                  placeholder="schema_key"
                />
                <Input
                  className="w-full min-w-0"
                  value={schemaName}
                  onChange={(e) => {
                    markSchemaEdited();
                    setSchemaName(e.target.value);
                  }}
                  placeholder="Schema name"
                />
              </div>

              {/* Unclipped metadata fields list with nested object properties & array item type */}
              <div className="space-y-2" data-testid="p40-metadata-fields-list">
                {schemaFields.map((fld, idx) => (
                  <div
                    key={`${fld.name}-${idx}`}
                    className="space-y-1.5 rounded-md border border-[var(--ve-border-subtle)] bg-[var(--ve-bg-subtle)]/50 p-2"
                  >
                    <div className="flex flex-wrap items-center gap-1.5 sm:flex-nowrap">
                      <Input
                        className="min-w-0 flex-1"
                        data-testid={`p40-meta-field-name-${idx}`}
                        value={fld.name}
                        onChange={(e) => {
                          setSelectedSchemaId("");
                          const copy = [...schemaFields];
                          copy[idx] = { ...fld, name: e.target.value };
                          setSchemaFields(copy);
                        }}
                      />
                      <SelectMenu
                        size="sm"
                        className="w-28 shrink-0"
                        ariaLabel={`Field type for ${fld.name}`}
                        testId={`p40-meta-field-type-${idx}`}
                        value={fld.field_type ?? "string"}
                        onChange={(val) => {
                          setSelectedSchemaId("");
                          const nextType = val as MetadataFieldSpec["field_type"];
                          const copy = [...schemaFields];
                          copy[idx] = {
                            ...fld,
                            field_type: nextType,
                            properties: nextType === "object" ? (fld.properties ?? []) : [],
                            items:
                              nextType === "array"
                                ? (fld.items ?? emptyMetadataField(`${fld.name}_item`))
                                : null,
                          };
                          setSchemaFields(copy);
                        }}
                        options={METADATA_FIELD_TYPES.map((ft) => ({
                          value: ft ?? "string",
                          label: ft ?? "string",
                        }))}
                      />
                      <Checkbox
                        label="req"
                        className="shrink-0 items-center"
                        checked={Boolean(fld.required)}
                        onChange={(e) => {
                          setSelectedSchemaId("");
                          const copy = [...schemaFields];
                          copy[idx] = { ...fld, required: e.target.checked };
                          setSchemaFields(copy);
                        }}
                      />
                      <Button
                        size="sm"
                        variant="ghost"
                        aria-label={`Remove field ${fld.name}`}
                        onClick={() => {
                          setSelectedSchemaId("");
                          setSchemaFields(schemaFields.filter((_, i) => i !== idx));
                        }}
                      >
                        <UiIcon icon={Trash2} size="xs" />
                      </Button>
                    </div>

                    {/* Nested Object properties editor (P40-AC10 No-code parity) */}
                    {fld.field_type === "object" && (
                      <div className="ml-3 space-y-1.5 border-l-2 border-[var(--ve-border-default)] pl-2.5">
                        {(fld.properties ?? []).map((child, cIdx) => (
                          <div key={`${child.name}-${cIdx}`} className="flex items-center gap-1.5">
                            <Input
                              className="min-w-0 flex-1 text-[11px]"
                              value={child.name}
                              onChange={(e) => {
                                setSelectedSchemaId("");
                                const copy = [...schemaFields];
                                const props = [...(fld.properties ?? [])];
                                props[cIdx] = { ...child, name: e.target.value };
                                copy[idx] = { ...fld, properties: props };
                                setSchemaFields(copy);
                              }}
                            />
                            <SelectMenu
                              size="sm"
                              className="w-24 shrink-0"
                              ariaLabel={`Nested type for ${child.name}`}
                              value={child.field_type ?? "string"}
                              onChange={(val) => {
                                setSelectedSchemaId("");
                                const copy = [...schemaFields];
                                const props = [...(fld.properties ?? [])];
                                props[cIdx] = {
                                  ...child,
                                  field_type: val as MetadataFieldSpec["field_type"],
                                };
                                copy[idx] = { ...fld, properties: props };
                                setSchemaFields(copy);
                              }}
                              options={METADATA_FIELD_TYPES.map((ft) => ({
                                value: ft ?? "string",
                                label: ft ?? "string",
                              }))}
                            />
                            <Button
                              size="sm"
                              variant="ghost"
                              aria-label={`Remove nested ${child.name}`}
                              onClick={() => {
                                setSelectedSchemaId("");
                                const copy = [...schemaFields];
                                copy[idx] = {
                                  ...fld,
                                  properties: (fld.properties ?? []).filter((_, i) => i !== cIdx),
                                };
                                setSchemaFields(copy);
                              }}
                            >
                              <UiIcon icon={Trash2} size="xs" />
                            </Button>
                          </div>
                        ))}
                        <Button
                          size="sm"
                          variant="ghost"
                          data-testid={`p40-add-nested-prop-${idx}`}
                          onClick={() => {
                            setSelectedSchemaId("");
                            const copy = [...schemaFields];
                            const props = [...(fld.properties ?? [])];
                            props.push(emptyMetadataField(`prop_${props.length + 1}`));
                            copy[idx] = { ...fld, properties: props };
                            setSchemaFields(copy);
                          }}
                        >
                          <UiIcon icon={Plus} size="xs" />
                          {isVi ? "Thêm thuộc tính con" : "Add nested property"}
                        </Button>
                      </div>
                    )}

                    {/* Array item type selector (P40-AC10 No-code parity) */}
                    {fld.field_type === "array" && (
                      <div className="ml-3 flex items-center gap-2 border-l-2 border-[var(--ve-border-default)] pl-2.5 text-[11px]">
                        <span className="text-[var(--ve-text-muted)]">
                          {isVi ? "Kiểu phần tử mảng:" : "Array item type:"}
                        </span>
                        <SelectMenu
                          size="sm"
                          className="w-28"
                          ariaLabel={`Array item type for ${fld.name}`}
                          value={fld.items?.field_type ?? "string"}
                          onChange={(val) => {
                            setSelectedSchemaId("");
                            const copy = [...schemaFields];
                            copy[idx] = {
                              ...fld,
                              items: {
                                ...(fld.items ?? emptyMetadataField(`${fld.name}_item`)),
                                field_type: val as MetadataFieldSpec["field_type"],
                              },
                            };
                            setSchemaFields(copy);
                          }}
                          options={METADATA_FIELD_TYPES.map((ft) => ({
                            value: ft ?? "string",
                            label: ft ?? "string",
                          }))}
                        />
                      </div>
                    )}
                  </div>
                ))}
              </div>
              <Button
                size="sm"
                variant="ghost"
                data-testid="p40-add-metadata-field"
                onClick={() => {
                  setSelectedSchemaId("");
                  setSchemaFields([
                    ...schemaFields,
                    emptyMetadataField(`field_${schemaFields.length + 1}`),
                  ]);
                }}
              >
                <UiIcon icon={Plus} size="xs" />
                {isVi ? "Thêm trường metadata" : "Add metadata field"}
              </Button>
            </div>
          ) : (
            <div className="space-y-2">
              <Textarea
                mono
                data-testid="p40-json-schema-textarea"
                className="h-44 bg-[var(--ve-bg-canvas)] text-[11px]"
                value={jsonSchemaText}
                onChange={(e) => setJsonSchemaText(e.target.value)}
              />
              <Button
                size="sm"
                variant="secondary"
                data-testid="p40-sync-json-to-visual"
                onClick={() => syncJsonSchemaMutation.mutate("from_json_schema")}
              >
                {isVi ? "Đồng bộ JSON → Visual" : "Sync JSON → Visual"}
              </Button>
            </div>
          )}
        </Card>
      </div>
      </div>
      )}

      {/* Step 4 & 5: Compilation Preview, Traceability, Payload Mapping & Zero-Network Dry Preview */}
      <Card className="min-w-0 space-y-3 overflow-visible p-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex min-w-0 items-center gap-2">
            <UiIcon icon={Layers} size="md" className="text-[var(--ve-text-muted)]" />
            <h3 className="font-semibold text-[var(--ve-text-primary)]">
              {isVi
                ? "4. Biên dịch Hội thoại, Traceability & Dry Payload Preview (0 Network)"
                : "4. Conversation Compilation, Traceability & Zero-Network Dry Payload"}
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
              <UiIcon icon={Play} size="sm" />
              {isVi ? "Preview biên dịch" : "Preview Compilation"}
            </Button>
            {workingPayloadConfig && (
              <>
                <Button
                  size="sm"
                  variant="ghost"
                  data-testid="p40-toggle-payload-mapper"
                  onClick={() => setShowPayloadMapper((v) => !v)}
                >
                  <UiIcon icon={SlidersHorizontal} size="sm" />
                  {isVi ? "Sửa Payload Map" : "Edit Payload Map"}
                </Button>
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

        {/* Visual Nested Target Payload Mapping Builder (CP08 No-code parity) */}
        {showPayloadMapper && workingPayloadConfig && (
          <div
            className="space-y-2 rounded-md border border-[var(--ve-border-default)] bg-[var(--ve-bg-subtle)] p-3"
            data-testid="p40-payload-mapper"
          >
            <div className="flex items-center justify-between">
              <span className="font-semibold text-[var(--ve-text-primary)]">
                {workingPayloadConfig.name} ({workingPayloadConfig.adapter_type})
              </span>
              <Button
                size="sm"
                variant="ghost"
                data-testid="p40-add-payload-field"
                onClick={() =>
                  setWorkingPayloadConfig({
                    ...workingPayloadConfig,
                    field_mappings: [
                      ...(workingPayloadConfig.field_mappings ?? []),
                      {
                        target_path: "metadata.custom_field",
                        source_kind: "metadata_path",
                        source_path: "language",
                        value_type: "string",
                        required: false,
                        nullable: false,
                        has_default: false,
                      },
                    ],
                  })
                }
              >
                <UiIcon icon={Plus} size="xs" />
                {isVi ? "Thêm trường payload" : "Add payload field"}
              </Button>
            </div>
            <div className="space-y-1.5">
              {(workingPayloadConfig.field_mappings ?? []).map((fm, idx) => (
                <div
                  key={`${fm.target_path}-${idx}`}
                  className="grid grid-cols-1 gap-1.5 sm:grid-cols-12"
                >
                  <Input
                    className="font-mono text-[11px] sm:col-span-4"
                    value={fm.target_path}
                    placeholder="metadata.field"
                    onChange={(e) => updatePayloadField(idx, { target_path: e.target.value })}
                  />
                  <SelectMenu
                    size="sm"
                    className="w-full sm:col-span-3"
                    ariaLabel={`Payload source kind ${idx + 1}`}
                    value={fm.source_kind}
                    onChange={(val) =>
                      updatePayloadField(idx, {
                        source_kind: val as PayloadFieldMapping["source_kind"],
                      })
                    }
                    options={PAYLOAD_SOURCE_KINDS.map((sk) => ({ value: sk, label: sk }))}
                  />
                  <Input
                    className="font-mono text-[11px] sm:col-span-3"
                    value={fm.source_path ?? ""}
                    placeholder="source_path"
                    onChange={(e) => updatePayloadField(idx, { source_path: e.target.value || null })}
                  />
                  <div className="flex items-center justify-end gap-1.5 sm:col-span-2">
                    <Checkbox
                      label="req"
                      className="shrink-0 items-center"
                      checked={Boolean(fm.required)}
                      onChange={(e) => updatePayloadField(idx, { required: e.target.checked })}
                    />
                    <SelectMenu
                      size="sm"
                      align="right"
                      className="w-full"
                      ariaLabel={`Payload value type ${idx + 1}`}
                      value={fm.value_type ?? "string"}
                      onChange={(val) =>
                        updatePayloadField(idx, {
                          value_type: val as PayloadFieldMapping["value_type"],
                        })
                      }
                      options={METADATA_FIELD_TYPES.map((ft) => ({
                        value: ft ?? "string",
                        label: ft ?? "string",
                      }))}
                    />
                    <Button
                      size="sm"
                      variant="ghost"
                      aria-label={`Remove payload mapping ${fm.target_path}`}
                      onClick={() => {
                        setPayloadDirty(true);
                        setWorkingPayloadConfig({
                          ...workingPayloadConfig,
                          field_mappings: (workingPayloadConfig.field_mappings ?? []).filter(
                            (_, i) => i !== idx,
                          ),
                        });
                      }}
                    >
                      <UiIcon icon={Trash2} size="xs" />
                    </Button>
                  </div>
                </div>
              ))}
            </div>
          </div>
        )}

        {compilation && (
          <div className="space-y-3" data-testid="p40-compilation-summary">
            <div className="flex flex-wrap items-center gap-2">
              <SemanticBadge tone="neutral" variant="soft" className="tabular-nums">
                {compilation.total_rows} rows
              </SemanticBadge>
              <SemanticBadge tone="pass" variant="soft" className="tabular-nums">
                {compilation.conversation_count} conversations
              </SemanticBadge>
              <SemanticBadge
                tone={compilation.blocking_issue_count === 0 ? "pass" : "fail"}
                variant="soft"
                className="tabular-nums"
              >
                {compilation.blocking_issue_count} blocking issues
              </SemanticBadge>
              {(compilation.unmapped_columns?.length ?? 0) > 0 && (
                <SemanticBadge tone="uncertain" variant="outline">
                  Unmapped preserved: {compilation.unmapped_columns?.join(", ")}
                </SemanticBadge>
              )}
              {compilation.payload_validation_summary && (
                <span data-testid="p40-payload-val-badge">
                  <SemanticBadge
                    tone={
                      (compilation.payload_validation_summary as Record<string, unknown>).is_valid
                        ? "pass"
                        : "fail"
                    }
                    variant="soft"
                    className="tabular-nums"
                  >
                    All-turn payload check:{" "}
                    {Number(
                      (compilation.payload_validation_summary as Record<string, unknown>)
                        .total_turns_checked ?? 0,
                    ) -
                      Number(
                        (compilation.payload_validation_summary as Record<string, unknown>)
                          .failed_turn_count ?? 0,
                      )}
                    /
                    {Number(
                      (compilation.payload_validation_summary as Record<string, unknown>)
                        .total_turns_checked ?? 0,
                    )}{" "}
                    turns valid
                  </SemanticBadge>
                </span>
              )}
            </div>

            {(compilation.row_issues?.length ?? 0) > 0 && (
              <div className="rounded-md border border-[var(--ve-border-default)] bg-[var(--ve-bg-subtle)] p-2.5">
                <div className="mb-1 flex items-center gap-1.5 font-semibold text-[var(--ve-text-primary)]">
                  <UiIcon
                    icon={ShieldAlert}
                    size="sm"
                    className="text-[var(--ve-verdict-uncertain-text)]"
                  />
                  <span>{isVi ? "Danh sách vấn đề theo dòng" : "Row-level Validation Issues"}</span>
                </div>
                <ul className="space-y-1 font-mono text-[11px]">
                  {(compilation.row_issues ?? []).slice(0, 10).map((iss, i) => (
                    <li key={i}>
                      [{iss.severity}] {isVi ? "Dòng" : "Row"} {iss.row_number} ({iss.code}):{" "}
                      {formatWorkbookIssueHint(iss.code, iss.message, isVi)}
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
                    <div className="flex flex-wrap items-center gap-1.5">
                      <SemanticBadge
                        tone={conv.session_policy === "new_session" ? "pass" : "uncertain"}
                        variant="outline"
                      >
                        {conv.session_policy === "new_session"
                          ? isVi
                            ? "Phiên mới ($RESET)"
                            : "New session ($RESET)"
                          : isVi
                            ? "Phiên khởi tạo mặc định"
                            : "Implicit initial session"}
                      </SemanticBadge>
                      <SemanticBadge tone="neutral" variant="soft" className="tabular-nums">
                        {(conv.turns ?? []).length} {isVi ? "lượt" : "turns"} ·{" "}
                        {isVi ? "dòng" : "rows"} {(conv.source_row_numbers ?? []).join(",")}
                      </SemanticBadge>
                    </div>
                  </div>
                  <div className="mt-1.5 space-y-1 pl-2 text-[11px] text-[var(--ve-text-secondary)]">
                    {(conv.turns ?? []).map((trn) => {
                      const hasMidReset =
                        trn.turn_index > 1 &&
                        Boolean(
                          (trn.resolved_metadata as Record<string, unknown> | undefined)
                            ?.has_reset_marker ||
                            (trn.preconditions_raw ?? "").includes("$RESET"),
                        );
                      return (
                      <div key={trn.turn_index} className="space-y-0.5">
                        {hasMidReset && (
                          <div className="flex items-center gap-1.5 py-0.5">
                            <SemanticBadge tone="running" variant="soft">
                              {isVi
                                ? "Ngắt phiên ($RESET) — tạo session mới từ lượt này"
                                : "Session boundary ($RESET) — new isolated session from this turn"}
                            </SemanticBadge>
                          </div>
                        )}
                        <div className="truncate">
                          <span className="font-mono font-semibold">T{trn.turn_index}</span> (
                          {isVi ? "dòng" : "row"} {trn.source_row_number}):{" "}
                          {String((trn.input_payload as Record<string, unknown>)?.text ?? "")}
                        </div>
                        {trn.expected_behavior && (
                          <div className="truncate pl-3 text-[11px] text-[var(--ve-text-muted)]">
                            {isVi ? "Kỳ vọng:" : "Expected:"} {trn.expected_behavior}
                          </div>
                        )}
                        {(trn.traceability_links?.length ?? 0) > 0 && (
                          <div
                            className="flex flex-wrap items-center gap-1 pl-3 text-[10px] text-[var(--ve-text-muted)]"
                            data-testid={`p40-trace-links-${conv.conversation_key}-${trn.turn_index}`}
                          >
                            <UiIcon icon={Link2} size="xs" />
                            {(trn.traceability_links ?? []).map((lnk, li) => (
                              <span
                                key={li}
                                className="rounded bg-[var(--ve-bg-subtle)] px-1.5 py-0.5 font-mono"
                              >
                                {lnk.rule_id} / {lnk.requirement_id} ({lnk.source_version})
                              </span>
                            ))}
                          </div>
                        )}
                      </div>
                      );
                    })}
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
            <div className="mb-1.5 flex flex-wrap items-center justify-between gap-2">
              <span className="font-semibold">
                Sample Turn-1 Dry Preview ({dryPreview.session_placeholder})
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
          <div className="truncate text-[11px] text-[var(--ve-text-muted)]">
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
