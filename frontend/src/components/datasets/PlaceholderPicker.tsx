import { Sparkles } from "lucide-react";
import { Select, SemanticBadge } from "../ui";
import { getDatasetsCopy } from "./i18n";
import {
  resolveLocalPlaceholders,
  type PlaceholderOption,
} from "./types";

interface PlaceholderPickerProps {
  options: PlaceholderOption[];
  onInsert: (placeholderToken: string) => void;
  locale: string;
  testId?: string;
  disabled?: boolean;
}

/**
 * Interactive scoped Placeholder Picker (dataset / case / persona / fixture) that inserts `{{scope.key}}`
 * directly into supported text/JSON fields (F05 / IA31-05).
 */
export function PlaceholderPicker({
  options,
  onInsert,
  locale,
  testId,
  disabled = false,
}: PlaceholderPickerProps) {
  const t = getDatasetsCopy(locale);
  if (options.length === 0) {
    return (
      <span className="text-[11px] text-[var(--ve-text-muted)]">{t.noPlaceholders}</span>
    );
  }

  const scopes: Array<PlaceholderOption["scope"]> = ["dataset", "case", "persona", "fixture"];

  return (
    <div className="flex flex-wrap items-center gap-1.5">
      <Select
        controlSize="sm"
        aria-label={t.insertPlaceholder}
        data-testid={testId}
        disabled={disabled}
        value=""
        onChange={(e) => {
          const val = e.target.value;
          if (val) onInsert(`{{${val}}}`);
        }}
      >
        <option value="">{`+ ${t.insertPlaceholder}...`}</option>
        {scopes.map((scope) => {
          const items = options.filter((o) => o.scope === scope);
          if (items.length === 0) return null;
          return (
            <optgroup key={scope} label={scope.toUpperCase()}>
              {items.map((opt) => (
                <option key={opt.token} value={opt.token}>
                  {`{{${opt.token}}} = ${opt.previewValue.slice(0, 32)}`}
                </option>
              ))}
            </optgroup>
          );
        })}
      </Select>
    </div>
  );
}

interface LivePlaceholderPreviewProps {
  text: string;
  sources: {
    dataset?: Record<string, unknown>;
    caseVars?: Record<string, unknown>;
    persona?: Record<string, unknown>;
    fixture?: Record<string, unknown>;
  };
  locale: string;
  testId?: string;
}

export function LivePlaceholderPreview({
  text,
  sources,
  locale,
  testId,
}: LivePlaceholderPreviewProps) {
  const t = getDatasetsCopy(locale);
  if (!text.includes("{{")) return null;

  const preview = resolveLocalPlaceholders(text, sources);
  const hasErrors =
    preview.missing.length > 0 ||
    preview.typeErrors.length > 0 ||
    preview.cycleErrors.length > 0;

  return (
    <div
      data-testid={testId}
      className="space-y-1 rounded border border-[var(--ve-border-subtle)] bg-[var(--ve-bg-elevated)] px-2.5 py-1.5 text-[11px]"
    >
      <div className="flex items-center justify-between gap-2">
        <span className="inline-flex items-center gap-1 font-medium text-[var(--ve-text-muted)]">
          <Sparkles className="h-3 w-3" />
          {t.livePreview}
        </span>
        <SemanticBadge variant="dot" tone={hasErrors ? "fail" : "pass"}>
          {hasErrors ? "Warning" : "Resolved"}
        </SemanticBadge>
      </div>
      <p className="font-mono text-[11px] text-[var(--ve-text-primary)] break-words">
        {preview.resolvedText}
      </p>
      {preview.missing.length > 0 && (
        <p className="text-[var(--ve-danger-text)]">
          {t.missingVars}: <code className="font-mono">{preview.missing.join(", ")}</code>
        </p>
      )}
      {preview.typeErrors.length > 0 && (
        <p className="text-[var(--ve-danger-text)]">
          {t.typeErrors}: {preview.typeErrors.join(" ")}
        </p>
      )}
      {preview.cycleErrors.length > 0 && (
        <p className="text-[var(--ve-danger-text)]">
          {t.cycleErrors}: {preview.cycleErrors.join(" ")}
        </p>
      )}
    </div>
  );
}
