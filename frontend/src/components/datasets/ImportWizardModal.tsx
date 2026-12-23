import { useState } from "react";
import { Button, ModalDialog, Select, SemanticBadge } from "../ui";
import type {
  FixtureResponse,
  ImportPreviewResponse,
  PersonaResponse,
  RuleVersionResponse,
} from "./types";

type ImportFmt = "xlsx" | "csv" | "json" | "jsonl";

const CANONICAL_MAPPING_FIELDS = [
  "external_case_key",
  "title",
  "lifecycle_status",
  "business_domain",
  "persona_ref",
  "fixture_ref",
  "turn_index",
  "input_type",
  "input_payload",
  "expected_behavior",
  "expected_output",
  "structured_assertions",
  "variables",
  "case_rule_refs",
  "turn_rule_refs",
] as const;

interface ImportWizardModalProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  apiBase: string;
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
  onConfirmCommit: (args: { previewToken: string; skipDuplicates: boolean }) => void;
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
 * No-code 3-step Import Wizard: Upload -> Visual Column Mapping Dropdowns -> Preview/Resolve/Confirm (R05, P31-AC13).
 */
export function ImportWizardModal({
  open,
  onOpenChange,
  apiBase,
  rules,
  personas,
  fixtures,
  preview,
  isPreviewing,
  isCommitting,
  onRunPreview,
  onConfirmCommit,
}: ImportWizardModalProps) {
  const [importFmt, setImportFmt] = useState<ImportFmt>("xlsx");
  const [importB64, setImportB64] = useState("");
  const [fileName, setFileName] = useState("");
  const [columnMapping, setColumnMapping] = useState<Record<string, string>>({});
  const [refResolutions, setRefResolutions] = useState<Record<string, string>>({});
  const [skipDuplicates, setSkipDuplicates] = useState(false);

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

  // Extract unique ref strings from unresolved_refs messages (e.g. 'RULE-X@v1')
  const extractRefToken = (msg: string): string => {
    const match = msg.match(/'([^']+)'/);
    return match ? match[1] : msg;
  };

  return (
    <ModalDialog
      open={open}
      onOpenChange={onOpenChange}
      title="Import Wizard (XLSX / CSV / JSON / JSONL)"
      description="Step 1: Upload file → Step 2: Map columns visually → Step 3: Preview errors & confirm valid rows only."
      className="max-w-2xl"
    >
      <div className="max-h-[72vh] space-y-4 overflow-y-auto pr-1 text-xs">
        {/* Step 1: Upload & Templates */}
        <div className="space-y-2 rounded-md border border-[var(--ve-border-default)] bg-[var(--ve-bg-subtle)] p-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="font-semibold text-[var(--ve-text-primary)]">
              1. Upload File & Format
            </span>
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
                Download .{importFmt} template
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
              setFileName(f.name);
              const ext = f.name.split(".").pop()?.toLowerCase();
              const fmt: ImportFmt =
                ext === "xlsx" || ext === "csv" || ext === "json" || ext === "jsonl"
                  ? ext
                  : importFmt;
              setImportFmt(fmt);
              const b64 = await fileToBase64(f);
              setImportB64(b64);
              setColumnMapping({});
              setRefResolutions({});
              onRunPreview({
                format: fmt,
                contentBase64: b64,
                columnMapping: {},
                refResolutions: {},
              });
            }}
          />
          {fileName && (
            <p className="font-mono text-[11px] text-[var(--ve-text-muted)]">
              Selected: {fileName}
            </p>
          )}
        </div>

        {/* Step 2: Visual Column Mapping Dropdowns (No JSON required, P31-AC13) */}
        {detectedCols.length > 0 && (
          <div className="space-y-2 rounded-md border border-[var(--ve-border-default)] p-3">
            <div className="flex items-center justify-between">
              <span className="font-semibold text-[var(--ve-text-primary)]">
                2. Visual Column Mapping ({detectedCols.length} source column(s) detected)
              </span>
              <Button
                type="button"
                size="sm"
                variant="secondary"
                data-testid="apply-column-mapping-btn"
                disabled={isPreviewing}
                onClick={() => triggerPreview()}
              >
                Re-validate Mapping
              </Button>
            </div>
            <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
              {CANONICAL_MAPPING_FIELDS.map((canonical) => {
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
                      <option value="">-- unmapped --</option>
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
            Preview & Validate All Rows
          </Button>
        )}

        {/* Step 3: Preview Summary, Errors, Unresolved Ref Resolver & Atomic Commit */}
        {preview && (
          <div
            data-testid="import-preview-summary"
            className="space-y-3 rounded-md border border-[var(--ve-border-default)] bg-[var(--ve-bg-subtle)] p-3"
          >
            <div className="flex flex-wrap items-center gap-3 font-mono tabular-nums">
              <span>Rows: {preview.total_rows}</span>
              <SemanticBadge variant="dot" tone="pass">
                {`${preview.valid_case_count} valid`}
              </SemanticBadge>
              {preview.invalid_row_count > 0 && (
                <SemanticBadge variant="dot" tone="fail">
                  {`${preview.invalid_row_count} invalid`}
                </SemanticBadge>
              )}
              {preview.duplicate_count > 0 && (
                <SemanticBadge variant="dot" tone="uncertain">
                  {`${preview.duplicate_count} duplicate(s)`}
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

            {/* Explicit Unresolved Reference Resolver (R02, P31-AC05) */}
            {unresolvedRefs.length > 0 && (
              <div className="space-y-2 rounded border border-[var(--ve-danger-border)] bg-[var(--ve-bg-elevated)] p-2.5">
                <div className="flex items-center justify-between">
                  <span className="font-semibold text-[var(--ve-danger-text)]">
                    Unresolved / Ambiguous / Revoked References ({unresolvedRefs.length})
                  </span>
                  <Button
                    type="button"
                    size="sm"
                    variant="secondary"
                    data-testid="apply-ref-resolutions-btn"
                    onClick={() => triggerPreview(columnMapping, refResolutions)}
                  >
                    Re-validate with Resolutions
                  </Button>
                </div>
                {unresolvedRefs.map((u, idx) => {
                  const token = extractRefToken(u.message);
                  const isRule = u.field === "case_rule_refs" || u.field === "turn_rule_refs";
                  const isPersona = u.field === "persona_ref";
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
                    Row {err.row_number} [{err.code}]: {err.message}
                  </li>
                ))}
              </ul>
            )}

            <label className="flex cursor-pointer items-center gap-1.5">
              <input
                type="checkbox"
                checked={skipDuplicates}
                onChange={(e) => setSkipDuplicates(e.target.checked)}
              />
              Skip exact duplicates on commit
            </label>

            <Button
              type="button"
              size="sm"
              variant="primary"
              data-testid="confirm-import-commit"
              disabled={!preview.preview_token || isCommitting}
              onClick={() => {
                if (preview.preview_token) {
                  onConfirmCommit({
                    previewToken: preview.preview_token,
                    skipDuplicates,
                  });
                }
              }}
            >
              Confirm & Commit Valid Rows Only ({preview.valid_case_count})
            </Button>
          </div>
        )}
      </div>
    </ModalDialog>
  );
}
