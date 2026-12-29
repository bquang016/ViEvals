import { useState } from "react";
import { Button, Checkbox, ModalDialog, Select, SemanticBadge } from "../ui";
import { getDatasetsCopy } from "./i18n";
import type {
  FixtureResponse,
  ImportPreviewResponse,
  PersonaResponse,
  RuleVersionResponse,
} from "./types";

type ImportFmt = "xlsx" | "csv" | "json" | "jsonl";
export type DefaultPersonaPolicy = "apply_if_unset" | "overwrite_default" | "keep_existing";
export type DatasetVariablesPolicy =
  | "apply_if_unset"
  | "overwrite_variables"
  | "merge_prefer_imported"
  | "merge_prefer_existing"
  | "keep_existing";

const PRIMARY_MAPPING_FIELDS = [
  "external_case_key",
  "title",
  "turn_index",
  "input_payload",
  "expected_behavior",
] as const;

const ADVANCED_MAPPING_FIELDS = [
  "lifecycle_status",
  "business_domain",
  "input_type",
  "expected_output",
  "structured_assertions",
  "variables",
  "persona_ref",
  "fixture_ref",
  "case_rule_refs",
  "turn_rule_refs",
  "dataset_default_persona_ref",
  "dataset_variables",
] as const;

interface ImportWizardModalProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  apiBase: string;
  locale: string;
  rules: RuleVersionResponse[];
  personas: PersonaResponse[];
  fixtures: FixtureResponse[];
  preview: ImportPreviewResponse | null;
  isPreviewing: boolean;
  isCommitting: boolean;
  onRunPreview: (args: {
    format: ImportFmt;
    contentBase64: string;
    columnMapping: Record<string, string>;
    refResolutions: Record<string, string>;
  }) => void;
  onConfirmCommit: (args: {
    previewToken: string;
    skipDuplicates: boolean;
    defaultPersonaPolicy: DefaultPersonaPolicy;
    datasetVariablesPolicy: DatasetVariablesPolicy;
  }) => void;
}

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

/**
 * No-code 3-step Import Wizard: Upload -> Visual Column Mapping Dropdowns -> Preview/Resolve/Confirm (F01, F05, P31-AC13).
 */
export function ImportWizardModal({
  open,
  onOpenChange,
  apiBase,
  locale,
  rules,
  personas,
  fixtures,
  preview,
  isPreviewing,
  isCommitting,
  onRunPreview,
  onConfirmCommit,
}: ImportWizardModalProps) {
  const t = getDatasetsCopy(locale);
  const [importFmt, setImportFmt] = useState<ImportFmt>("xlsx");
  const [importB64, setImportB64] = useState("");
  const [fileName, setFileName] = useState("");
  const [fileError, setFileError] = useState<string | null>(null);
  const [columnMapping, setColumnMapping] = useState<Record<string, string>>({});
  const [refResolutions, setRefResolutions] = useState<Record<string, string>>({});
  const [skipDuplicates, setSkipDuplicates] = useState(false);
  const [defaultPersonaPolicy, setDefaultPersonaPolicy] =
    useState<DefaultPersonaPolicy>("apply_if_unset");
  const [datasetVariablesPolicy, setDatasetVariablesPolicy] =
    useState<DatasetVariablesPolicy>("apply_if_unset");

  const triggerPreview = (
    nextMapping: Record<string, string> = columnMapping,
    nextResolutions: Record<string, string> = refResolutions,
  ) => {
    if (!importB64) return;
    const cleanMapping: Record<string, string> = {};
    for (const [k, v] of Object.entries(nextMapping)) {
      if (v.trim()) cleanMapping[k] = v.trim();
    }
    const cleanRes: Record<string, string> = {};
    for (const [k, v] of Object.entries(nextResolutions)) {
      if (v.trim()) cleanRes[k] = v.trim();
    }
    onRunPreview({
      format: importFmt,
      contentBase64: importB64,
      columnMapping: cleanMapping,
      refResolutions: cleanRes,
    });
  };

  const detectedCols = preview?.detected_columns ?? [];
  const unresolvedRefs = preview?.unresolved_refs ?? [];
  const hasDefaultConflict = Boolean(preview?.default_persona_conflict);
  const needsExplicitConflictChoice =
    hasDefaultConflict && defaultPersonaPolicy === "apply_if_unset";
  const hasVarsConflict = Boolean(preview?.dataset_variables_conflict);
  const needsExplicitVarsChoice =
    hasVarsConflict && datasetVariablesPolicy === "apply_if_unset";

  const extractRefToken = (msg: string): string => {
    const match = msg.match(/'([^']+)'/);
    return match ? match[1] : msg;
  };

  return (
    <ModalDialog
      open={open}
      onOpenChange={onOpenChange}
      title={t.importTitle}
      description={t.importDesc}
      className="max-w-2xl"
    >
      <div className="max-h-[72vh] space-y-4 overflow-y-auto pr-1 text-xs">
        {/* Step 1: Upload & Templates */}
        <div className="space-y-2 rounded-md border border-[var(--ve-border-default)] bg-[var(--ve-bg-subtle)] p-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="font-semibold text-[var(--ve-text-primary)]">{t.step1Upload}</span>
            <div className="flex items-center gap-2">
              <Select
                controlSize="sm"
                aria-label="Import format"
                value={importFmt}
                onChange={(e) => setImportFmt(e.target.value as ImportFmt)}
              >
                <option value="xlsx">XLSX (Excel)</option>
                <option value="csv">CSV</option>
                <option value="json">JSON</option>
                <option value="jsonl">JSONL</option>
              </Select>
              <a
                href={`${apiBase}/api/v1/datasets/import/template?format=${importFmt}`}
                target="_blank"
                rel="noreferrer"
                className="text-[var(--ve-brand-fg)] hover:underline"
              >
                {t.downloadTemplate(importFmt)}
              </a>
            </div>
          </div>

          <input
            type="file"
            data-testid="import-file-input"
            accept=".xlsx,.csv,.json,.jsonl"
            onChange={async (e) => {
              const f = e.target.files?.[0];
              if (!f) return;
              const ext = f.name.split(".").pop()?.toLowerCase();
              if (ext !== "xlsx" && ext !== "csv" && ext !== "json" && ext !== "jsonl") {
                setFileError(
                  locale === "vi"
                    ? `Tệp '${f.name}' không được hỗ trợ. Chỉ chấp nhận .xlsx, .csv, .json hoặc .jsonl.`
                    : `Unsupported file '${f.name}'. Allowed formats: .xlsx, .csv, .json, .jsonl.`,
                );
                setFileName("");
                setImportB64("");
                e.target.value = "";
                return;
              }
              if (f.size === 0 || f.size > 10 * 1024 * 1024) {
                setFileError(
                  locale === "vi"
                    ? "Tệp rỗng hoặc vượt quá giới hạn 10 MB."
                    : "File is empty or exceeds the 10 MB limit.",
                );
                setFileName("");
                setImportB64("");
                e.target.value = "";
                return;
              }
              setFileError(null);
              setFileName(f.name);
              const fmt: ImportFmt = ext;
              setImportFmt(fmt);
              const b64 = await fileToBase64(f);
              setImportB64(b64);
              setColumnMapping({});
              setRefResolutions({});
              setDefaultPersonaPolicy("apply_if_unset");
              setDatasetVariablesPolicy("apply_if_unset");
              onRunPreview({
                format: fmt,
                contentBase64: b64,
                columnMapping: {},
                refResolutions: {},
              });
            }}
          />
          {fileError && (
            <p
              data-testid="import-file-error"
              role="alert"
              className="rounded-md border border-[var(--ve-danger-border)] bg-[var(--ve-danger-bg)] px-2.5 py-1.5 text-[11px] text-[var(--ve-danger-text)]"
            >
              {fileError}
            </p>
          )}
          {fileName && (
            <p className="font-mono text-[11px] text-[var(--ve-text-muted)]">
              {t.selectedFile(fileName)}
            </p>
          )}
        </div>

        {/* Step 2: Visual Column Mapping Dropdowns (Primary first, Advanced collapsed — UX02) */}
        {detectedCols.length > 0 && (
          <div className="space-y-2 rounded-md border border-[var(--ve-border-default)] p-3">
            <div className="flex items-center justify-between">
              <span className="font-semibold text-[var(--ve-text-primary)]">
                {t.step2Mapping(detectedCols.length)}
              </span>
              <Button
                type="button"
                size="sm"
                variant="secondary"
                data-testid="apply-column-mapping-btn"
                disabled={isPreviewing}
                onClick={() => triggerPreview()}
              >
                {t.revalidateMapping}
              </Button>
            </div>
            <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
              {PRIMARY_MAPPING_FIELDS.map((canonical) => {
                const currentVal =
                  columnMapping[canonical] ?? preview?.applied_mapping?.[canonical] ?? "";
                return (
                  <div key={canonical} className="flex items-center justify-between gap-2">
                    <label
                      htmlFor={`map-${canonical}`}
                      className="truncate font-mono text-[11px] text-[var(--ve-text-secondary)]"
                    >
                      {canonical}
                    </label>
                    <Select
                      id={`map-${canonical}`}
                      controlSize="sm"
                      aria-label={`Map column for ${canonical}`}
                      value={currentVal}
                      onChange={(e) => {
                        const next = { ...columnMapping, [canonical]: e.target.value };
                        setColumnMapping(next);
                      }}
                    >
                      <option value="">{t.unmappedOption}</option>
                      {detectedCols.map((col) => (
                        <option key={col} value={col}>
                          {col}
                        </option>
                      ))}
                    </Select>
                  </div>
                );
              })}
            </div>
            <details className="rounded border border-[var(--ve-border-subtle)] bg-[var(--ve-bg-subtle)] px-2.5 py-2">
              <summary className="cursor-pointer text-[11px] font-medium text-[var(--ve-text-secondary)]">
                {t.advancedMappingToggle(ADVANCED_MAPPING_FIELDS.length)}
              </summary>
              <div className="mt-2 grid grid-cols-1 gap-2 sm:grid-cols-2">
                {ADVANCED_MAPPING_FIELDS.map((canonical) => {
                  const currentVal =
                    columnMapping[canonical] ?? preview?.applied_mapping?.[canonical] ?? "";
                  return (
                    <div key={canonical} className="flex items-center justify-between gap-2">
                      <label
                        htmlFor={`map-${canonical}`}
                        className="truncate font-mono text-[11px] text-[var(--ve-text-secondary)]"
                      >
                        {canonical}
                      </label>
                      <Select
                        id={`map-${canonical}`}
                        controlSize="sm"
                        aria-label={`Map column for ${canonical}`}
                        value={currentVal}
                        onChange={(e) => {
                          const next = { ...columnMapping, [canonical]: e.target.value };
                          setColumnMapping(next);
                        }}
                      >
                        <option value="">{t.unmappedOption}</option>
                        {detectedCols.map((col) => (
                          <option key={col} value={col}>
                            {col}
                          </option>
                        ))}
                      </Select>
                    </div>
                  );
                })}
              </div>
            </details>
          </div>
        )}

        {!preview && (
          <Button
            type="button"
            size="sm"
            variant="secondary"
            data-testid="run-import-preview"
            disabled={!importB64 || isPreviewing}
            onClick={() => triggerPreview()}
          >
            {t.previewValidateAll}
          </Button>
        )}

        {/* Step 3: Preview Summary, Errors, Unresolved Ref Resolver, Default Persona Conflict & Commit */}
        {preview && (
          <div
            data-testid="import-preview-summary"
            className="space-y-3 rounded-md border border-[var(--ve-border-default)] bg-[var(--ve-bg-subtle)] p-3"
          >
            <div className="flex flex-wrap items-center gap-3 font-mono tabular-nums">
              <span>{t.rowsTotal(preview.total_rows)}</span>
              <SemanticBadge variant="dot" tone="pass">
                {t.validBadge(preview.valid_case_count)}
              </SemanticBadge>
              {preview.invalid_row_count > 0 && (
                <SemanticBadge variant="dot" tone="fail">
                  {t.invalidBadge(preview.invalid_row_count)}
                </SemanticBadge>
              )}
              {preview.duplicate_count > 0 && (
                <SemanticBadge variant="dot" tone="uncertain">
                  {t.duplicateBadge(preview.duplicate_count)}
                </SemanticBadge>
              )}
              {preview.imported_default_persona_ref && (
                <SemanticBadge variant="outline" tone="neutral">
                  {`Default Persona: ${preview.imported_default_persona_ref}`}
                </SemanticBadge>
              )}
              {preview.imported_dataset_variables &&
                Object.keys(preview.imported_dataset_variables).length > 0 && (
                  <SemanticBadge variant="outline" tone="neutral">
                    {`Dataset Vars: ${Object.keys(preview.imported_dataset_variables).length} key(s)`}
                  </SemanticBadge>
                )}
            </div>

            {(preview.warnings ?? []).length > 0 && (
              <div className="rounded border border-[var(--ve-border-default)] bg-[var(--ve-bg-elevated)] p-2 text-[11px] text-[var(--ve-text-secondary)]">
                {(preview.warnings ?? []).map((w, idx) => (
                  <p key={idx}>{w}</p>
                ))}
              </div>
            )}

            {/* Explicit QC Confirmation for Dataset Default Persona Conflict (F01 / IA31-01) */}
            {hasDefaultConflict && (
              <div
                data-testid="default-persona-conflict-box"
                className="space-y-2 rounded border border-[var(--ve-danger-border)] bg-[var(--ve-bg-elevated)] p-2.5"
              >
                <p className="font-semibold text-[var(--ve-danger-text)]">
                  {t.defaultPersonaConflictTitle}
                </p>
                <p className="text-[11px] text-[var(--ve-text-secondary)]">
                  {t.defaultPersonaConflictDesc}
                </p>
                <Select
                  controlSize="sm"
                  aria-label="Default Persona Conflict Resolution"
                  data-testid="default-persona-policy-select"
                  value={defaultPersonaPolicy}
                  onChange={(e) =>
                    setDefaultPersonaPolicy(e.target.value as DefaultPersonaPolicy)
                  }
                >
                  <option value="apply_if_unset">{t.selectActionOption}</option>
                  <option value="keep_existing">{t.keepExistingDefault}</option>
                  <option value="overwrite_default">{t.overwriteDefaultPersona}</option>
                </Select>
              </div>
            )}

            {/* Explicit QC Confirmation for Dataset Variables Conflict (T02 / IA32-01) */}
            {hasVarsConflict && (
              <div
                data-testid="dataset-vars-conflict-box"
                className="space-y-2 rounded border border-[var(--ve-danger-border)] bg-[var(--ve-bg-elevated)] p-2.5"
              >
                <p className="font-semibold text-[var(--ve-danger-text)]">
                  {t.datasetVarsConflictTitle}
                </p>
                <p className="text-[11px] text-[var(--ve-text-secondary)]">
                  {t.datasetVarsConflictDesc}
                </p>
                {preview.dataset_variables_diff && (
                  <div className="flex flex-wrap gap-2 font-mono text-[10px] text-[var(--ve-text-muted)]">
                    {(preview.dataset_variables_diff.added?.length ?? 0) > 0 && (
                      <span>+{preview.dataset_variables_diff.added.join(", ")}</span>
                    )}
                    {(preview.dataset_variables_diff.changed?.length ?? 0) > 0 && (
                      <span>~{preview.dataset_variables_diff.changed.join(", ")}</span>
                    )}
                    {(preview.dataset_variables_diff.removed?.length ?? 0) > 0 && (
                      <span>-{preview.dataset_variables_diff.removed.join(", ")}</span>
                    )}
                  </div>
                )}
                <Select
                  controlSize="sm"
                  aria-label="Dataset Variables Conflict Resolution"
                  data-testid="dataset-vars-policy-select"
                  value={datasetVariablesPolicy}
                  onChange={(e) =>
                    setDatasetVariablesPolicy(e.target.value as DatasetVariablesPolicy)
                  }
                >
                  <option value="apply_if_unset">{t.selectActionOption}</option>
                  <option value="keep_existing">{t.keepExistingVars}</option>
                  <option value="overwrite_variables">{t.overwriteVars}</option>
                  <option value="merge_prefer_imported">{t.mergePreferImportedVars}</option>
                  <option value="merge_prefer_existing">{t.mergePreferExistingVars}</option>
                </Select>
              </div>
            )}

            {/* Explicit Unresolved Reference Resolver */}
            {unresolvedRefs.length > 0 && (
              <div className="space-y-2 rounded border border-[var(--ve-danger-border)] bg-[var(--ve-bg-elevated)] p-2.5">
                <div className="flex items-center justify-between">
                  <span className="font-semibold text-[var(--ve-danger-text)]">
                    {t.unresolvedRefsTitle(unresolvedRefs.length)}
                  </span>
                  <Button
                    type="button"
                    size="sm"
                    variant="secondary"
                    data-testid="apply-ref-resolutions-btn"
                    onClick={() => triggerPreview(columnMapping, refResolutions)}
                  >
                    {t.revalidateResolutions}
                  </Button>
                </div>
                {unresolvedRefs.map((u, idx) => {
                  const token = extractRefToken(u.message);
                  const isRule = u.field === "case_rule_refs" || u.field === "turn_rule_refs";
                  const isPersona =
                    u.field === "persona_ref" || u.field === "dataset_default_persona_ref";
                  return (
                    <div
                      key={`${u.row_number}-${u.field}-${idx}`}
                      className="grid grid-cols-12 items-center gap-2 text-[11px]"
                    >
                      <span className="col-span-6 truncate text-[var(--ve-danger-text)]">
                        Row {u.row_number} [{u.code}]: {u.message}
                      </span>
                      <div className="col-span-6">
                        <Select
                          controlSize="sm"
                          aria-label={`Resolve reference ${token}`}
                          value={refResolutions[token] ?? ""}
                          onChange={(e) =>
                            setRefResolutions((prev) => ({ ...prev, [token]: e.target.value }))
                          }
                        >
                          <option value="">-- Exclude row or pick active target --</option>
                          {isRule &&
                            rules.map((r) => (
                              <option
                                key={r.id}
                                value={`${r.rule_code}@v${r.version_number}#doc:${r.document_version_id}`}
                              >
                                {`${r.rule_code} v${r.version_number} (${r.severity})`}
                              </option>
                            ))}
                          {isPersona &&
                            personas.map((p) => (
                              <option key={p.id} value={`${p.persona_key}@v${p.version_number}`}>
                                {`${p.name} (${p.persona_key} · v${p.version_number})`}
                              </option>
                            ))}
                          {!isRule &&
                            !isPersona &&
                            fixtures.map((f) => (
                              <option key={f.id} value={`${f.fixture_key}@v${f.version_number}`}>
                                {`${f.name} (${f.fixture_key} · v${f.version_number})`}
                              </option>
                            ))}
                        </Select>
                      </div>
                    </div>
                  );
                })}
              </div>
            )}

            {(preview.row_errors ?? []).length > 0 && (
              <ul className="max-h-28 space-y-1 overflow-auto text-[11px] text-[var(--ve-danger-text)]">
                {(preview.row_errors ?? []).map((err, idx) => (
                  <li key={idx}>
                    {t.rowErrorPrefix(err.row_number, err.code)}: {err.message}
                  </li>
                ))}
              </ul>
            )}

            <Checkbox
              label={t.skipDuplicates}
              className="items-center"
              checked={skipDuplicates}
              onChange={(e) => setSkipDuplicates(e.target.checked)}
            />

            <Button
              type="button"
              size="sm"
              variant="primary"
              data-testid="confirm-import-commit"
              disabled={
                !preview.preview_token ||
                isCommitting ||
                needsExplicitConflictChoice ||
                needsExplicitVarsChoice
              }
              onClick={() => {
                if (preview.preview_token) {
                  onConfirmCommit({
                    previewToken: preview.preview_token,
                    skipDuplicates,
                    defaultPersonaPolicy,
                    datasetVariablesPolicy,
                  });
                }
              }}
            >
              {t.confirmCommitValid(preview.valid_case_count)}
            </Button>

            <p className="text-[11px] text-[var(--ve-text-muted)]">{t.nextStepAfterImport}</p>
          </div>
        )}
      </div>
    </ModalDialog>
  );
}
