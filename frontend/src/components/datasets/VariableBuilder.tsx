import { Plus, Trash2 } from "lucide-react";
import { useState } from "react";
import { Button, Input, Select, Textarea } from "../ui";
import {
  nextLocalId,
  recordToTypedVars,
  typedVarsToRecord,
  type TypedVarRow,
  type VarValueType,
} from "./types";

interface VariableBuilderProps {
  rows: TypedVarRow[];
  onChange: (rows: TypedVarRow[]) => void;
  disabled?: boolean;
  label?: string;
  allowJsonToggle?: boolean;
  placeholderHints?: string[];
  addButtonTestId?: string;
}

/**
 * No-code Key-Value Typed Variable Builder with optional Advanced JSON sync (R05, GUX01-04).
 */
export function VariableBuilder({
  rows,
  onChange,
  disabled = false,
  label,
  allowJsonToggle = true,
  placeholderHints = [],
  addButtonTestId,
}: VariableBuilderProps) {
  const [jsonMode, setJsonMode] = useState(false);
  const [rawJson, setRawJson] = useState("");
  const [jsonError, setJsonError] = useState<string | null>(null);

  const switchToJson = () => {
    const { record, error } = typedVarsToRecord(rows);
    if (error) {
      setJsonError(error);
      return;
    }
    setJsonError(null);
    setRawJson(JSON.stringify(record, null, 2));
    setJsonMode(true);
  };

  const switchToForm = () => {
    try {
      const parsed: unknown = JSON.parse(rawJson || "{}");
      if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
        setJsonError("JSON must be a key-value object.");
        return;
      }
      setJsonError(null);
      onChange(recordToTypedVars(parsed as Record<string, unknown>));
      setJsonMode(false);
    } catch {
      setJsonError("Fix invalid JSON syntax before switching back to No-code form.");
    }
  };

  const addRow = () => {
    onChange([...rows, { id: nextLocalId("var"), key: "", type: "string", value: "" }]);
  };

  const updateRow = (id: string, patch: Partial<TypedVarRow>) => {
    onChange(rows.map((r) => (r.id === id ? { ...r, ...patch } : r)));
  };

  const removeRow = (id: string) => {
    onChange(rows.filter((r) => r.id !== id));
  };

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
              onClick={addRow}
            >
              <Plus className="h-3 w-3" />
              Add Field
            </Button>
          )}
          {allowJsonToggle && (
            <Button
              type="button"
              size="sm"
              variant="ghost"
              onClick={jsonMode ? switchToForm : switchToJson}
            >
              {jsonMode ? "No-code Builder" : "Advanced JSON"}
            </Button>
          )}
        </div>
      </div>

      {placeholderHints.length > 0 && (
        <div className="flex flex-wrap items-center gap-1 text-[11px] text-[var(--ve-text-muted)]">
          <span>Placeholders:</span>
          {placeholderHints.slice(0, 8).map((ph) => (
            <code
              key={ph}
              className="rounded border border-[var(--ve-border-default)] bg-[var(--ve-bg-subtle)] px-1.5 py-0.5 font-mono text-[10px]"
            >
              {`{{${ph}}}`}
            </code>
          ))}
        </div>
      )}

      {jsonError && (
        <p role="alert" className="text-xs text-[var(--ve-danger-text)]">
          {jsonError}
        </p>
      )}

      {jsonMode ? (
        <Textarea
          rows={5}
          className="font-mono text-xs"
          disabled={disabled}
          value={rawJson}
          onChange={(e) => {
            setRawJson(e.target.value);
            try {
              const parsed: unknown = JSON.parse(e.target.value || "{}");
              if (parsed && typeof parsed === "object" && !Array.isArray(parsed)) {
                setJsonError(null);
                onChange(recordToTypedVars(parsed as Record<string, unknown>));
              } else {
                setJsonError("JSON must be an object.");
              }
            } catch {
              setJsonError("Invalid JSON syntax — edits preserved until fixed.");
            }
          }}
        />
      ) : rows.length === 0 ? (
        <p className="rounded-md border border-dashed border-[var(--ve-border-default)] px-3 py-2 text-xs text-[var(--ve-text-muted)]">
          No fields yet. Click &ldquo;Add Field&rdquo; to configure key-value pairs visually.
        </p>
      ) : (
        <div className="space-y-1.5">
          {rows.map((row, idx) => (
            <div key={row.id} className="grid grid-cols-12 items-center gap-1.5">
              <Input
                className="col-span-4 h-8 font-mono text-xs"
                placeholder="key"
                aria-label={`Field key ${idx + 1}`}
                disabled={disabled}
                value={row.key}
                onChange={(e) => updateRow(row.id, { key: e.target.value })}
              />
              <div className="col-span-3">
                <Select
                  controlSize="sm"
                  aria-label={`Field type ${idx + 1}`}
                  disabled={disabled}
                  value={row.type}
                  onChange={(e) => {
                    const nextType = e.target.value as VarValueType;
                    const defaultVal =
                      nextType === "boolean"
                        ? "true"
                        : nextType === "object"
                          ? "{}"
                          : nextType === "array"
                            ? "[]"
                            : row.value;
                    updateRow(row.id, { type: nextType, value: defaultVal });
                  }}
                >
                  <option value="string">String</option>
                  <option value="number">Number</option>
                  <option value="boolean">Boolean</option>
                  <option value="object">Object</option>
                  <option value="array">Array</option>
                </Select>
              </div>
              {row.type === "boolean" ? (
                <div className="col-span-4">
                  <Select
                    controlSize="sm"
                    aria-label={`Field value ${idx + 1}`}
                    disabled={disabled}
                    value={row.value === "false" ? "false" : "true"}
                    onChange={(e) => updateRow(row.id, { value: e.target.value })}
                  >
                    <option value="true">true</option>
                    <option value="false">false</option>
                  </Select>
                </div>
              ) : (
                <Input
                  className="col-span-4 h-8 font-mono text-xs"
                  placeholder={
                    row.type === "number"
                      ? "123"
                      : row.type === "object"
                        ? '{"k":"v"}'
                        : row.type === "array"
                          ? '["a","b"]'
                          : "value"
                  }
                  aria-label={`Field value ${idx + 1}`}
                  disabled={disabled}
                  value={row.value}
                  onChange={(e) => updateRow(row.id, { value: e.target.value })}
                />
              )}
              <div className="col-span-1 flex justify-end">
                {!disabled && (
                  <button
                    type="button"
                    aria-label={`Remove field ${idx + 1}`}
                    onClick={() => removeRow(row.id)}
                    className="rounded p-1 text-[var(--ve-text-muted)] hover:bg-[var(--ve-bg-muted)] hover:text-[var(--ve-danger-text)]"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                )}
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
