import { ArrowDown, ArrowUp, Plus, Trash2 } from "lucide-react";
import { useMemo, useState } from "react";
import { Button, Input, Select, Textarea } from "../ui";
import { getDatasetsCopy } from "./i18n";
import { PlaceholderPicker } from "./PlaceholderPicker";
import {
  createVisualNode,
  MAX_VISUAL_DEPTH,
  nextLocalId,
  objectEntriesToRecord,
  recordToObjectEntries,
  type PlaceholderOption,
  type VisualArrayItem,
  type VisualObjectEntry,
  type VisualValueNode,
  type VisualValueType,
} from "./types";

interface VisualValueEditorProps {
  node: VisualValueNode;
  onChange: (next: VisualValueNode) => void;
  disabled?: boolean;
  depth?: number;
  locale?: string;
  ariaLabelPrefix?: string;
  placeholderOptions?: PlaceholderOption[];
  testIdPrefix?: string;
}

/**
 * Recursive Visual Value Editor supporting String, Number, Boolean, Null, Object, and Array (F03 / IA31-03).
 */
export function VisualValueEditor({
  node,
  onChange,
  disabled = false,
  depth = 1,
  locale = "en",
  ariaLabelPrefix = "Value",
  placeholderOptions = [],
  testIdPrefix,
}: VisualValueEditorProps) {
  const t = getDatasetsCopy(locale);
  const canNestDeeper = depth < MAX_VISUAL_DEPTH;

  const handleTypeChange = (nextType: VisualValueType) => {
    if (nextType === node.type) return;
    const fresh = createVisualNode(nextType);
    if (nextType === "string" && node.type === "number" && node.numberValue !== undefined) {
      fresh.stringValue = node.numberValue;
    }
    onChange({ ...fresh, id: node.id });
  };

  const updateObjectEntry = (entryId: string, patch: Partial<VisualObjectEntry>) => {
    const entries = (node.objectEntries ?? []).map((e) =>
      e.id === entryId ? { ...e, ...patch } : e,
    );
    onChange({ ...node, objectEntries: entries });
  };

  const addObjectEntry = () => {
    const entries = [
      ...(node.objectEntries ?? []),
      { id: nextLocalId("entry"), key: "", value: createVisualNode("string") },
    ];
    onChange({ ...node, objectEntries: entries });
  };

  const removeObjectEntry = (entryId: string) => {
    const entries = (node.objectEntries ?? []).filter((e) => e.id !== entryId);
    onChange({ ...node, objectEntries: entries });
  };

  const updateArrayItem = (itemId: string, nextVal: VisualValueNode) => {
    const items = (node.arrayItems ?? []).map((it) =>
      it.id === itemId ? { ...it, value: nextVal } : it,
    );
    onChange({ ...node, arrayItems: items });
  };

  const addArrayItem = () => {
    const items: VisualArrayItem[] = [
      ...(node.arrayItems ?? []),
      { id: nextLocalId("item"), value: createVisualNode("string") },
    ];
    onChange({ ...node, arrayItems: items });
  };

  const moveArrayItem = (idx: number, delta: -1 | 1) => {
    const items = [...(node.arrayItems ?? [])];
    const target = idx + delta;
    if (target < 0 || target >= items.length) return;
    const [moved] = items.splice(idx, 1);
    items.splice(target, 0, moved);
    onChange({ ...node, arrayItems: items });
  };

  const removeArrayItem = (itemId: string) => {
    const items = (node.arrayItems ?? []).filter((it) => it.id !== itemId);
    onChange({ ...node, arrayItems: items });
  };

  const duplicateKeys = useMemo(() => {
    const seen = new Set<string>();
    const dups = new Set<string>();
    for (const e of node.objectEntries ?? []) {
      const k = e.key.trim();
      if (!k) continue;
      if (seen.has(k)) dups.add(k);
      seen.add(k);
    }
    return dups;
  }, [node.objectEntries]);

  const numberInvalid =
    node.type === "number" &&
    ((node.numberValue ?? "").trim() === "" || !Number.isFinite(Number(node.numberValue)));

  return (
    <div className="space-y-1.5">
      <div className="flex flex-wrap items-center gap-1.5">
        <div className="w-28 shrink-0">
          <Select
            controlSize="sm"
            aria-label={`${ariaLabelPrefix} type`}
            data-testid={testIdPrefix ? `${testIdPrefix}-type` : undefined}
            disabled={disabled}
            value={node.type}
            onChange={(e) => handleTypeChange(e.target.value as VisualValueType)}
          >
            <option value="string">String</option>
            <option value="number">Number</option>
            <option value="boolean">Boolean</option>
            <option value="null">Null</option>
            {canNestDeeper && <option value="object">Object</option>}
            {canNestDeeper && <option value="array">Array</option>}
          </Select>
        </div>

        {node.type === "string" && (
          <div className="flex flex-1 items-center gap-1">
            <Input
              className="h-8 flex-1 font-mono text-xs"
              placeholder="value"
              aria-label={`${ariaLabelPrefix} string value`}
              data-testid={testIdPrefix ? `${testIdPrefix}-value` : undefined}
              disabled={disabled}
              value={node.stringValue ?? ""}
              onChange={(e) => onChange({ ...node, stringValue: e.target.value })}
            />
            {!disabled && placeholderOptions.length > 0 && (
              <PlaceholderPicker
                options={placeholderOptions}
                locale={locale}
                onInsert={(tok) =>
                  onChange({ ...node, stringValue: `${node.stringValue ?? ""}${tok}` })
                }
              />
            )}
          </div>
        )}

        {node.type === "number" && (
          <div className="flex flex-1 flex-col">
            <Input
              className="h-8 font-mono text-xs"
              placeholder="123"
              aria-label={`${ariaLabelPrefix} number value`}
              data-testid={testIdPrefix ? `${testIdPrefix}-value` : undefined}
              disabled={disabled}
              value={node.numberValue ?? ""}
              onChange={(e) => onChange({ ...node, numberValue: e.target.value })}
            />
            {numberInvalid && (
              <span role="alert" className="text-[10px] text-[var(--ve-danger-text)]">
                Invalid number
              </span>
            )}
          </div>
        )}

        {node.type === "boolean" && (
          <div className="flex-1">
            <Select
              controlSize="sm"
              aria-label={`${ariaLabelPrefix} boolean value`}
              data-testid={testIdPrefix ? `${testIdPrefix}-value` : undefined}
              disabled={disabled}
              value={node.booleanValue ? "true" : "false"}
              onChange={(e) => onChange({ ...node, booleanValue: e.target.value === "true" })}
            >
              <option value="true">true</option>
              <option value="false">false</option>
            </Select>
          </div>
        )}

        {node.type === "null" && (
          <span
            data-testid={testIdPrefix ? `${testIdPrefix}-null-badge` : undefined}
            className="rounded border border-[var(--ve-border-default)] bg-[var(--ve-bg-subtle)] px-2 py-1 font-mono text-[11px] text-[var(--ve-text-muted)]"
          >
            {t.nullBadge}
          </span>
        )}

        {node.type === "object" && !disabled && (
          <Button
            type="button"
            size="sm"
            variant="secondary"
            data-testid={testIdPrefix ? `${testIdPrefix}-add-nested-field` : undefined}
            onClick={addObjectEntry}
          >
            <Plus className="h-3 w-3" />
            {t.addField}
          </Button>
        )}

        {node.type === "array" && !disabled && (
          <Button
            type="button"
            size="sm"
            variant="secondary"
            data-testid={testIdPrefix ? `${testIdPrefix}-add-array-item` : undefined}
            onClick={addArrayItem}
          >
            <Plus className="h-3 w-3" />
            {t.addItem}
          </Button>
        )}
      </div>

      {/* Nested Object Children */}
      {node.type === "object" && (
        <div className="ml-3 space-y-2 border-l-2 border-[var(--ve-border-default)] pl-3">
          {(node.objectEntries ?? []).length === 0 ? (
            <p className="text-[11px] text-[var(--ve-text-muted)]">{`{}`}</p>
          ) : (
            (node.objectEntries ?? []).map((entry, eIdx) => {
              const isDup = duplicateKeys.has(entry.key.trim());
              return (
                <div
                  key={entry.id}
                  className="space-y-1 rounded border border-[var(--ve-border-subtle)] bg-[var(--ve-bg-elevated)] p-2"
                >
                  <div className="flex items-center gap-1.5">
                    <Input
                      className="h-7 flex-1 font-mono text-xs"
                      placeholder="nested_key"
                      aria-label={`${ariaLabelPrefix} nested key ${eIdx + 1}`}
                      data-testid={
                        testIdPrefix ? `${testIdPrefix}-obj-${eIdx}-key` : undefined
                      }
                      disabled={disabled}
                      value={entry.key}
                      onChange={(e) => updateObjectEntry(entry.id, { key: e.target.value })}
                    />
                    {!disabled && (
                      <button
                        type="button"
                        aria-label={`Remove nested field ${eIdx + 1}`}
                        onClick={() => removeObjectEntry(entry.id)}
                        className="rounded p-1 text-[var(--ve-text-muted)] hover:bg-[var(--ve-bg-muted)] hover:text-[var(--ve-danger-text)]"
                      >
                        <Trash2 className="h-3 w-3" />
                      </button>
                    )}
                  </div>
                  {isDup && (
                    <p role="alert" className="text-[10px] text-[var(--ve-danger-text)]">
                      Duplicate key &ldquo;{entry.key.trim()}&rdquo;
                    </p>
                  )}
                  <VisualValueEditor
                    node={entry.value}
                    onChange={(nextVal) => updateObjectEntry(entry.id, { value: nextVal })}
                    disabled={disabled}
                    depth={depth + 1}
                    locale={locale}
                    ariaLabelPrefix={`${ariaLabelPrefix}.${entry.key || eIdx + 1}`}
                    placeholderOptions={placeholderOptions}
                    testIdPrefix={testIdPrefix ? `${testIdPrefix}-obj-${eIdx}` : undefined}
                  />
                </div>
              );
            })
          )}
        </div>
      )}

      {/* Nested Array Children */}
      {node.type === "array" && (
        <div className="ml-3 space-y-2 border-l-2 border-[var(--ve-border-default)] pl-3">
          {(node.arrayItems ?? []).length === 0 ? (
            <p className="text-[11px] text-[var(--ve-text-muted)]">{t.noItemsYet}</p>
          ) : (
            (node.arrayItems ?? []).map((item, aIdx) => (
              <div
                key={item.id}
                className="space-y-1 rounded border border-[var(--ve-border-subtle)] bg-[var(--ve-bg-elevated)] p-2"
              >
                <div className="flex items-center justify-between gap-1.5">
                  <span className="font-mono text-[10px] font-semibold text-[var(--ve-text-muted)]">
                    [{aIdx}]
                  </span>
                  {!disabled && (
                    <div className="flex items-center gap-0.5">
                      <button
                        type="button"
                        aria-label={`Move array item ${aIdx} up`}
                        disabled={aIdx === 0}
                        onClick={() => moveArrayItem(aIdx, -1)}
                        className="rounded p-1 text-[var(--ve-text-muted)] hover:bg-[var(--ve-bg-muted)] disabled:opacity-30"
                      >
                        <ArrowUp className="h-3 w-3" />
                      </button>
                      <button
                        type="button"
                        aria-label={`Move array item ${aIdx} down`}
                        disabled={aIdx === (node.arrayItems ?? []).length - 1}
                        onClick={() => moveArrayItem(aIdx, 1)}
                        className="rounded p-1 text-[var(--ve-text-muted)] hover:bg-[var(--ve-bg-muted)] disabled:opacity-30"
                      >
                        <ArrowDown className="h-3 w-3" />
                      </button>
                      <button
                        type="button"
                        aria-label={`Remove array item ${aIdx}`}
                        onClick={() => removeArrayItem(item.id)}
                        className="rounded p-1 text-[var(--ve-text-muted)] hover:bg-[var(--ve-bg-muted)] hover:text-[var(--ve-danger-text)]"
                      >
                        <Trash2 className="h-3 w-3" />
                      </button>
                    </div>
                  )}
                </div>
                <VisualValueEditor
                  node={item.value}
                  onChange={(nextVal) => updateArrayItem(item.id, nextVal)}
                  disabled={disabled}
                  depth={depth + 1}
                  locale={locale}
                  ariaLabelPrefix={`${ariaLabelPrefix}[${aIdx}]`}
                  placeholderOptions={placeholderOptions}
                  testIdPrefix={testIdPrefix ? `${testIdPrefix}-arr-${aIdx}` : undefined}
                />
              </div>
            ))
          )}
        </div>
      )}
    </div>
  );
}

interface VariableBuilderProps {
  entries: VisualObjectEntry[];
  onChange: (entries: VisualObjectEntry[]) => void;
  onValidityChange?: (valid: boolean, error: string | null) => void;
  disabled?: boolean;
  label?: string;
  locale?: string;
  allowJsonToggle?: boolean;
  placeholderOptions?: PlaceholderOption[];
  addButtonTestId?: string;
  testIdPrefix?: string;
}

/**
 * Recursive No-code Key-Value Visual Data Builder with strict lossless Advanced JSON sync (F02, F03, GUX01-04).
 */
export function VariableBuilder({
  entries,
  onChange,
  onValidityChange,
  disabled = false,
  label,
  locale = "en",
  allowJsonToggle = true,
  placeholderOptions = [],
  addButtonTestId,
  testIdPrefix,
}: VariableBuilderProps) {
  const t = getDatasetsCopy(locale);
  const [jsonMode, setJsonMode] = useState(false);
  const [rawJson, setRawJson] = useState("");
  const [jsonError, setJsonError] = useState<string | null>(null);

  const reportError = (err: string | null) => {
    setJsonError(err);
    onValidityChange?.(err === null, err);
  };

  const switchToJson = () => {
    const { record, error } = objectEntriesToRecord(entries, label ?? "object");
    if (error) {
      reportError(error);
      return;
    }
    reportError(null);
    setRawJson(JSON.stringify(record, null, 2));
    setJsonMode(true);
  };

  const switchToForm = () => {
    let parsed: unknown;
    try {
      parsed = JSON.parse(rawJson || "{}");
    } catch {
      reportError("Fix invalid JSON syntax before switching back to No-code builder.");
      return;
    }
    if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
      reportError("JSON must be a key-value object.");
      return;
    }
    const res = recordToObjectEntries(parsed as Record<string, unknown>);
    if (res.error) {
      reportError(res.error);
      return;
    }
    reportError(null);
    onChange(res.entries);
    setJsonMode(false);
  };

  const addEntry = () => {
    onChange([
      ...entries,
      { id: nextLocalId("entry"), key: "", value: createVisualNode("string") },
    ]);
  };

  const updateEntry = (id: string, patch: Partial<VisualObjectEntry>) => {
    onChange(entries.map((e) => (e.id === id ? { ...e, ...patch } : e)));
  };

  const removeEntry = (id: string) => {
    onChange(entries.filter((e) => e.id !== id));
  };

  const duplicateKeys = useMemo(() => {
    const seen = new Set<string>();
    const dups = new Set<string>();
    for (const e of entries) {
      const k = e.key.trim();
      if (!k) continue;
      if (seen.has(k)) dups.add(k);
      seen.add(k);
    }
    return dups;
  }, [entries]);

  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center justify-between gap-2">
        {label && (
          <span className="text-[11px] font-semibold tracking-wider text-[var(--ve-text-muted)] uppercase">
            {label}
          </span>
        )}
        <div className="flex items-center gap-1.5">
          {!disabled && !jsonMode && (
            <Button
              type="button"
              size="sm"
              variant="secondary"
              data-testid={addButtonTestId}
              onClick={addEntry}
            >
              <Plus className="h-3 w-3" />
              {t.addField}
            </Button>
          )}
          {allowJsonToggle && (
            <Button
              type="button"
              size="sm"
              variant="ghost"
              data-testid={testIdPrefix ? `${testIdPrefix}-json-toggle` : undefined}
              onClick={jsonMode ? switchToForm : switchToJson}
            >
              {jsonMode ? t.nocodeBuilder : t.advancedJson}
            </Button>
          )}
        </div>
      </div>

      {jsonError && (
        <p role="alert" className="text-xs text-[var(--ve-danger-text)]">
          {jsonError}
        </p>
      )}

      {jsonMode ? (
        <Textarea
          rows={6}
          className="font-mono text-xs"
          data-testid={testIdPrefix ? `${testIdPrefix}-raw-json` : undefined}
          disabled={disabled}
          value={rawJson}
          onChange={(e) => {
            const val = e.target.value;
            setRawJson(val);
            try {
              const parsed: unknown = JSON.parse(val || "{}");
              if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
                reportError("JSON must be a key-value object.");
                return;
              }
              const res = recordToObjectEntries(parsed as Record<string, unknown>);
              if (res.error) {
                reportError(res.error);
                return;
              }
              reportError(null);
              onChange(res.entries);
            } catch {
              reportError("Invalid JSON syntax — edits preserved; fix before saving.");
            }
          }}
        />
      ) : entries.length === 0 ? (
        <p className="rounded-md border border-dashed border-[var(--ve-border-default)] px-3 py-2 text-xs text-[var(--ve-text-muted)]">
          {t.noFieldsYet}
        </p>
      ) : (
        <div className="space-y-2">
          {entries.map((entry, idx) => {
            const isDup = duplicateKeys.has(entry.key.trim());
            const entryPrefix = testIdPrefix ? `${testIdPrefix}-row-${idx}` : undefined;
            return (
              <div
                key={entry.id}
                className="space-y-1.5 rounded-md border border-[var(--ve-border-subtle)] bg-[var(--ve-bg-subtle)]/50 p-2"
              >
                <div className="flex items-center gap-1.5">
                  <Input
                    className="h-8 flex-1 font-mono text-xs"
                    placeholder="key"
                    aria-label={`${label ?? "Field"} key ${idx + 1}`}
                    data-testid={entryPrefix ? `${entryPrefix}-key` : undefined}
                    disabled={disabled}
                    value={entry.key}
                    onChange={(e) => updateEntry(entry.id, { key: e.target.value })}
                  />
                  {!disabled && (
                    <button
                      type="button"
                      aria-label={`Remove field ${idx + 1}`}
                      onClick={() => removeEntry(entry.id)}
                      className="rounded p-1 text-[var(--ve-text-muted)] hover:bg-[var(--ve-bg-muted)] hover:text-[var(--ve-danger-text)]"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  )}
                </div>
                {isDup && (
                  <p role="alert" className="text-[11px] text-[var(--ve-danger-text)]">
                    Duplicate key &ldquo;{entry.key.trim()}&rdquo;
                  </p>
                )}
                <VisualValueEditor
                  node={entry.value}
                  onChange={(nextVal) => updateEntry(entry.id, { value: nextVal })}
                  disabled={disabled}
                  depth={1}
                  locale={locale}
                  ariaLabelPrefix={`${label ?? "Field"} ${entry.key || idx + 1}`}
                  placeholderOptions={placeholderOptions}
                  testIdPrefix={entryPrefix}
                />
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
