import { Layers, Plus, Trash2 } from "lucide-react";
import { useState } from "react";
import { Button, Card, Input, Select, SemanticBadge } from "../ui";
import { getDatasetsCopy } from "./i18n";
import {
  nextLocalId,
  type DatasetVersionResponse,
  type RuleVersionResponse,
  type SuiteResponse,
} from "./types";

type SuiteField =
  | "lifecycle_status"
  | "business_domain"
  | "title"
  | "external_case_key"
  | "turn_count"
  | "has_multi_turn"
  | "rule_version_id";
type SuiteOp = "eq" | "neq" | "contains" | "gte" | "lte";

interface ConditionRow {
  id: string;
  field: SuiteField;
  op: SuiteOp;
  value: string;
}

interface SuitesPanelProps {
  suites: SuiteResponse[];
  rules: RuleVersionResponse[];
  activeVersion: DatasetVersionResponse | undefined;
  locale: string;
  onCreateSuite: (payload: {
    name: string;
    suite_type: "business" | "smoke" | "regression" | "guardrail" | "custom";
    match_mode: "all" | "any";
    rules: Array<{ field: SuiteField; op: SuiteOp; value: unknown }>;
  }) => void;
  onResolveSuite: (suiteId: string) => void;
  resolveResult: { suiteId: string; count: number; keys: string[] } | null;
  isCreating?: boolean;
}

/**
 * No-code Visual Suite Condition Builder (F05, P31-AC12).
 */
export function SuitesPanel({
  suites,
  rules,
  activeVersion,
  locale,
  onCreateSuite,
  onResolveSuite,
  resolveResult,
  isCreating = false,
}: SuitesPanelProps) {
  const t = getDatasetsCopy(locale);
  const [suiteName, setSuiteName] = useState("");
  const [suiteType, setSuiteType] = useState<
    "business" | "smoke" | "regression" | "guardrail" | "custom"
  >("smoke");
  const [matchMode, setMatchMode] = useState<"all" | "any">("all");
  const [conditions, setConditions] = useState<ConditionRow[]>([
    { id: nextLocalId("cond"), field: "lifecycle_status", op: "eq", value: "ready" },
  ]);

  const addCondition = () => {
    setConditions((prev) => [
      ...prev,
      { id: nextLocalId("cond"), field: "business_domain", op: "eq", value: "" },
    ]);
  };

  const updateCondition = (id: string, patch: Partial<ConditionRow>) => {
    setConditions((prev) => prev.map((c) => (c.id === id ? { ...c, ...patch } : c)));
  };

  const removeCondition = (id: string) => {
    setConditions((prev) => prev.filter((c) => c.id !== id));
  };

  const handleSubmit = () => {
    if (!suiteName.trim()) return;
    const normalizedRules = conditions
      .filter((c) => c.value.trim() !== "")
      .map((c) => {
        let val: unknown = c.value.trim();
        if (c.field === "turn_count") val = Number(c.value);
        else if (c.field === "has_multi_turn") val = c.value === "true";
        return { field: c.field, op: c.op, value: val };
      });
    onCreateSuite({
      name: suiteName.trim(),
      suite_type: suiteType,
      match_mode: matchMode,
      rules: normalizedRules,
    });
    setSuiteName("");
  };

  return (
    <Card className="space-y-4 p-4">
      <div className="space-y-3">
        <div className="grid grid-cols-1 gap-2 sm:grid-cols-3">
          <Input
            className="h-8 text-xs"
            name="suite_name"
            placeholder={t.suiteNamePlaceholder}
            value={suiteName}
            onChange={(e) => setSuiteName(e.target.value)}
          />
          <Select
            controlSize="sm"
            aria-label="Suite type"
            value={suiteType}
            onChange={(e) =>
              setSuiteType(
                e.target.value as "business" | "smoke" | "regression" | "guardrail" | "custom",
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
            aria-label="Match mode"
            value={matchMode}
            onChange={(e) => setMatchMode(e.target.value as "all" | "any")}
          >
            <option value="all">{t.matchAll}</option>
            <option value="any">{t.matchAny}</option>
          </Select>
        </div>

        <div className="space-y-1.5 rounded-md border border-[var(--ve-border-default)] bg-[var(--ve-bg-subtle)] p-2.5">
          <div className="flex items-center justify-between">
            <span className="text-[11px] font-semibold tracking-wider text-[var(--ve-text-muted)] uppercase">
              {t.visualFilterConditions}
            </span>
            <Button
              type="button"
              size="sm"
              variant="secondary"
              data-testid="add-suite-condition"
              onClick={addCondition}
            >
              <Plus className="h-3 w-3" />
              {t.addCondition}
            </Button>
          </div>
          {conditions.map((cond, idx) => (
            <div key={cond.id} className="grid grid-cols-12 items-center gap-1.5">
              <div className="col-span-4">
                <Select
                  controlSize="sm"
                  aria-label={`Condition field ${idx + 1}`}
                  value={cond.field}
                  onChange={(e) => {
                    const f = e.target.value as SuiteField;
                    const defaultVal =
                      f === "lifecycle_status"
                        ? "ready"
                        : f === "has_multi_turn"
                          ? "true"
                          : f === "turn_count"
                            ? "2"
                            : "";
                    updateCondition(cond.id, { field: f, value: defaultVal });
                  }}
                >
                  <option value="lifecycle_status">Lifecycle Status</option>
                  <option value="business_domain">Business Domain</option>
                  <option value="turn_count">Turn Count</option>
                  <option value="has_multi_turn">Has Multi-Turn</option>
                  <option value="rule_version_id">Rule Version</option>
                  <option value="title">Title</option>
                  <option value="external_case_key">Case Key</option>
                </Select>
              </div>
              <div className="col-span-3">
                <Select
                  controlSize="sm"
                  aria-label={`Condition operator ${idx + 1}`}
                  value={cond.op}
                  onChange={(e) => updateCondition(cond.id, { op: e.target.value as SuiteOp })}
                >
                  <option value="eq">equals</option>
                  <option value="neq">not equals</option>
                  <option value="contains">contains</option>
                  <option value="gte">&gt;=</option>
                  <option value="lte">&lt;=</option>
                </Select>
              </div>
              <div className="col-span-4">
                {cond.field === "lifecycle_status" ? (
                  <Select
                    controlSize="sm"
                    aria-label={`Condition value ${idx + 1}`}
                    value={cond.value}
                    onChange={(e) => updateCondition(cond.id, { value: e.target.value })}
                  >
                    <option value="ready">ready</option>
                    <option value="draft">draft</option>
                    <option value="archived">archived</option>
                  </Select>
                ) : cond.field === "has_multi_turn" ? (
                  <Select
                    controlSize="sm"
                    aria-label={`Condition value ${idx + 1}`}
                    value={cond.value}
                    onChange={(e) => updateCondition(cond.id, { value: e.target.value })}
                  >
                    <option value="true">true</option>
                    <option value="false">false</option>
                  </Select>
                ) : cond.field === "rule_version_id" ? (
                  <Select
                    controlSize="sm"
                    aria-label={`Condition value ${idx + 1}`}
                    value={cond.value}
                    onChange={(e) => updateCondition(cond.id, { value: e.target.value })}
                  >
                    <option value="">Select rule version...</option>
                    {rules.map((r) => (
                      <option key={r.id} value={r.id}>
                        {`${r.rule_code} v${r.version_number} (${r.severity})`}
                      </option>
                    ))}
                  </Select>
                ) : (
                  <Input
                    className="h-8 text-xs"
                    aria-label={`Condition value ${idx + 1}`}
                    placeholder="value"
                    value={cond.value}
                    onChange={(e) => updateCondition(cond.id, { value: e.target.value })}
                  />
                )}
              </div>
              <div className="col-span-1 flex justify-end">
                <button
                  type="button"
                  aria-label={`Remove condition ${idx + 1}`}
                  onClick={() => removeCondition(cond.id)}
                  className="rounded p-1 text-[var(--ve-text-muted)] hover:bg-[var(--ve-bg-muted)] hover:text-[var(--ve-danger-text)]"
                >
                  <Trash2 className="h-3.5 w-3.5" />
                </button>
              </div>
            </div>
          ))}
        </div>

        <Button
          size="sm"
          variant="primary"
          data-testid="create-suite-btn"
          disabled={!suiteName.trim() || isCreating}
          onClick={handleSubmit}
        >
          <Layers className="h-3.5 w-3.5" />
          {t.createVisualSuite}
        </Button>
      </div>

      <div className="divide-y divide-[var(--ve-border-subtle)] rounded-md border border-[var(--ve-border-default)]">
        {suites.length === 0 ? (
          <p className="p-3 text-xs text-[var(--ve-text-muted)]">{t.noSuitesYet}</p>
        ) : (
          suites.map((s) => (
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
                data-testid={`resolve-suite-${s.name}`}
                onClick={() => onResolveSuite(s.id)}
              >
                Resolve against v{activeVersion?.version_number ?? "?"}
              </Button>
            </div>
          ))
        )}
      </div>

      {resolveResult && (
        <div
          data-testid="suite-resolve-result"
          className="rounded-md border border-[var(--ve-border-default)] bg-[var(--ve-bg-subtle)] p-2.5 text-xs"
        >
          Matched <strong className="font-mono">{resolveResult.count}</strong> case(s):{" "}
          <span className="font-mono">{resolveResult.keys.join(", ") || "none"}</span>
        </div>
      )}
    </Card>
  );
}
