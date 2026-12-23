import { ArrowDown, ArrowUp, Copy, Plus, Trash2 } from "lucide-react";
import { useEffect, useState } from "react";
import type { components } from "../../api/schema";
import { Button, FormField, Input, ModalDialog, Select, SemanticBadge, Textarea } from "../ui";
import {
  caseDraftToPayload,
  createEmptyCaseDraft,
  createEmptyTurn,
  jsonToCaseDraft,
  nextLocalId,
  type AssertionType,
  type FixtureResponse,
  type PersonaResponse,
  type RuleVersionResponse,
  type VisualAssertionRow,
  type VisualCaseDraft,
  type VisualTurnDraft,
} from "./types";
import { VariableBuilder } from "./VariableBuilder";

interface CaseBuilderModalProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  personas: PersonaResponse[];
  fixtures: FixtureResponse[];
  rules: RuleVersionResponse[];
  datasetDefaultPersonaId: string | null;
  placeholderHints: string[];
  onSubmit: (payload: components["schemas"]["TestCaseCreateRequest"]) => void;
  isSubmitting?: boolean;
}

/**
 * No-code First Multi-turn Test Case Builder with bidirectional Advanced JSON sync (R05, GUX01-04).
 */
export function CaseBuilderModal({
  open,
  onOpenChange,
  personas,
  fixtures,
  rules,
  datasetDefaultPersonaId,
  placeholderHints,
  onSubmit,
  isSubmitting = false,
}: CaseBuilderModalProps) {
  const [mode, setMode] = useState<"nocode" | "json">("nocode");
  const [draft, setDraft] = useState<VisualCaseDraft>(() => createEmptyCaseDraft("TC-001"));
  const [rawJson, setRawJson] = useState("");
  const [syncError, setSyncError] = useState<string | null>(null);

  useEffect(() => {
    if (open) {
      const fresh = createEmptyCaseDraft(`TC-${String(Math.floor(Math.random() * 900) + 100)}`);
      setDraft(fresh);
      setMode("nocode");
      setSyncError(null);
      setRawJson("");
    }
  }, [open]);

  const switchToJson = () => {
    const { payload, error } = caseDraftToPayload(draft);
    // Allow viewing JSON even if a text field is still empty by building best-effort preview
    const previewObj = payload ?? {
      ...(draft.extra_fields ?? {}),
      external_case_key: draft.external_case_key,
      title: draft.title,
      lifecycle_status: draft.lifecycle_status,
      business_domain: draft.business_domain,
      persona_id: draft.persona_id,
      fixture_id: draft.fixture_id,
      rule_version_ids: draft.case_rule_version_ids,
      turns: draft.turns.map((t, idx) => ({
        ...(t.extra_fields ?? {}),
        turn_index: idx + 1,
        input_type: t.input_type,
        input_payload: t.input_type === "text" ? { text: t.text_input } : {},
        expected_behavior: t.expected_behavior,
        rule_version_ids: t.turn_rule_version_ids,
      })),
    };
    setSyncError(error);
    setRawJson(JSON.stringify(previewObj, null, 2));
    setMode("json");
  };

  const switchToNoCode = () => {
    if (!rawJson.trim()) {
      setMode("nocode");
      return;
    }
    const { draft: parsedDraft, error } = jsonToCaseDraft(rawJson);
    if (error || !parsedDraft) {
      setSyncError(error ?? "Fix invalid JSON before switching to No-code form.");
      return;
    }
    setSyncError(null);
    setDraft(parsedDraft);
    setMode("nocode");
  };

  const updateTurn = (turnId: string, patch: Partial<VisualTurnDraft>) => {
    setDraft((prev) => ({
      ...prev,
      turns: prev.turns.map((t) => (t.id === turnId ? { ...t, ...patch } : t)),
    }));
  };

  const addTurn = () => {
    setDraft((prev) => ({
      ...prev,
      turns: [...prev.turns, createEmptyTurn(prev.turns.length + 1)],
    }));
  };

  const duplicateTurn = (idx: number) => {
    setDraft((prev) => {
      const src = prev.turns[idx];
      if (!src) return prev;
      const copy: VisualTurnDraft = {
        ...src,
        id: nextLocalId("turn"),
        assertions: src.assertions.map((a) => ({ ...a, id: nextLocalId("asrt") })),
        json_input_rows: src.json_input_rows.map((r) => ({ ...r, id: nextLocalId("var") })),
        expected_output_rows: src.expected_output_rows.map((r) => ({
          ...r,
          id: nextLocalId("var"),
        })),
      };
      const next = [...prev.turns.slice(0, idx + 1), copy, ...prev.turns.slice(idx + 1)].map(
        (t, i) => ({ ...t, turn_index: i + 1 }),
      );
      return { ...prev, turns: next };
    });
  };

  const moveTurn = (idx: number, delta: -1 | 1) => {
    setDraft((prev) => {
      const target = idx + delta;
      if (target < 0 || target >= prev.turns.length) return prev;
      const arr = [...prev.turns];
      const [item] = arr.splice(idx, 1);
      arr.splice(target, 0, item);
      return { ...prev, turns: arr.map((t, i) => ({ ...t, turn_index: i + 1 })) };
    });
  };

  const removeTurn = (idx: number) => {
    setDraft((prev) => {
      if (prev.turns.length <= 1) return prev;
      const next = prev.turns
        .filter((_, i) => i !== idx)
        .map((t, i) => ({ ...t, turn_index: i + 1 }));
      return { ...prev, turns: next };
    });
  };

  const toggleRule = (current: string[], ruleId: string): string[] =>
    current.includes(ruleId) ? current.filter((x) => x !== ruleId) : [...current, ruleId];

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (mode === "json") {
      const { draft: parsedDraft, error } = jsonToCaseDraft(rawJson);
      if (error || !parsedDraft) {
        setSyncError(error ?? "Invalid JSON payload.");
        return;
      }
      const { payload, error: valErr } = caseDraftToPayload(parsedDraft);
      if (valErr || !payload) {
        setSyncError(valErr ?? "Validation error.");
        return;
      }
      setSyncError(null);
      onSubmit(payload as unknown as components["schemas"]["TestCaseCreateRequest"]);
      return;
    }

    const { payload, error } = caseDraftToPayload(draft);
    if (error || !payload) {
      setSyncError(error ?? "Please complete required fields.");
      return;
    }
    setSyncError(null);
    onSubmit(payload as unknown as components["schemas"]["TestCaseCreateRequest"]);
  };

  const selectedFixture = fixtures.find((f) => f.id === draft.fixture_id);
  const defaultPersona = personas.find((p) => p.id === datasetDefaultPersonaId);

  return (
    <ModalDialog
      open={open}
      onOpenChange={onOpenChange}
      title="Add Test Case to Draft"
      description="No-code visual builder by default; switch to Advanced JSON anytime with lossless bidirectional sync."
      className="max-w-3xl"
    >
      <div className="mb-3 flex items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <Button
            type="button"
            size="sm"
            data-testid="case-mode-nocode"
            variant={mode === "nocode" ? "primary" : "secondary"}
            onClick={switchToNoCode}
          >
            No-code Builder
          </Button>
          <Button
            type="button"
            size="sm"
            data-testid="case-mode-json"
            variant={mode === "json" ? "primary" : "secondary"}
            onClick={switchToJson}
          >
            Advanced JSON
          </Button>
        </div>
        <span className="font-mono text-[11px] text-[var(--ve-text-muted)] tabular-nums">
          {draft.turns.length} turn(s)
        </span>
      </div>

      {syncError && (
        <div
          role="alert"
          data-testid="case-builder-error"
          className="mb-3 rounded-md border border-[var(--ve-danger-border)] bg-[var(--ve-danger-bg)] px-3 py-2 text-xs text-[var(--ve-danger-text)]"
        >
          {syncError}
        </div>
      )}

      <form onSubmit={handleSubmit} className="max-h-[70vh] space-y-4 overflow-y-auto pr-1">
        {mode === "json" ? (
          <FormField
            label="Advanced Test Case JSON (bidirectional sync)"
            htmlFor="tc-advanced-json"
          >
            <Textarea
              id="tc-advanced-json"
              data-testid="case-advanced-json-input"
              rows={16}
              className="font-mono text-xs"
              value={rawJson}
              onChange={(e) => {
                setRawJson(e.target.value);
                const { draft: parsedDraft, error } = jsonToCaseDraft(e.target.value);
                if (error || !parsedDraft) {
                  setSyncError(error ?? "Invalid JSON");
                } else {
                  setSyncError(null);
                  setDraft(parsedDraft);
                }
              }}
            />
          </FormField>
        ) : (
          <>
            {/* Case Metadata */}
            <div className="grid grid-cols-1 gap-2 sm:grid-cols-3">
              <FormField label="Case Key" htmlFor="tc-key" required>
                <Input
                  id="tc-key"
                  name="case_key"
                  value={draft.external_case_key}
                  onChange={(e) =>
                    setDraft((prev) => ({ ...prev, external_case_key: e.target.value }))
                  }
                  required
                />
              </FormField>
              <FormField label="Status" htmlFor="tc-status">
                <Select
                  id="tc-status"
                  value={draft.lifecycle_status}
                  onChange={(e) =>
                    setDraft((prev) => ({
                      ...prev,
                      lifecycle_status: e.target.value as "draft" | "ready" | "archived",
                    }))
                  }
                >
                  <option value="ready">ready</option>
                  <option value="draft">draft</option>
                  <option value="archived">archived</option>
                </Select>
              </FormField>
              <FormField label="Business Domain" htmlFor="tc-domain">
                <Input
                  id="tc-domain"
                  name="business_domain"
                  value={draft.business_domain}
                  onChange={(e) =>
                    setDraft((prev) => ({ ...prev, business_domain: e.target.value }))
                  }
                />
              </FormField>
            </div>

            <FormField label="Title" htmlFor="tc-title" required>
              <Input
                id="tc-title"
                name="case_title"
                value={draft.title}
                onChange={(e) => setDraft((prev) => ({ ...prev, title: e.target.value }))}
                required
              />
            </FormField>

            {/* Persona Override & Fixture Pickers (Human-readable labels, GUX05) */}
            <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
              <FormField label="Persona (Override Dataset Default)" htmlFor="tc-persona">
                <Select
                  id="tc-persona"
                  aria-label="Case Persona Override"
                  value={draft.persona_id ?? ""}
                  onChange={(e) =>
                    setDraft((prev) => ({ ...prev, persona_id: e.target.value || null }))
                  }
                >
                  <option value="">
                    {defaultPersona
                      ? `Inherit Dataset Default (${defaultPersona.name} · v${defaultPersona.version_number})`
                      : "None (Inherit Dataset Default)"}
                  </option>
                  {personas.map((p) => (
                    <option key={p.id} value={p.id}>
                      {`${p.name} (${p.persona_key} · v${p.version_number} · ${p.status})`}
                    </option>
                  ))}
                </Select>
              </FormField>
              <FormField label="Fixture (Setup Spec)" htmlFor="tc-fixture">
                <Select
                  id="tc-fixture"
                  aria-label="Case Fixture"
                  value={draft.fixture_id ?? ""}
                  onChange={(e) =>
                    setDraft((prev) => ({ ...prev, fixture_id: e.target.value || null }))
                  }
                >
                  <option value="">None</option>
                  {fixtures.map((f) => (
                    <option key={f.id} value={f.id}>
                      {`${f.name} (${f.fixture_key} · v${f.version_number})`}
                    </option>
                  ))}
                </Select>
                {selectedFixture && (
                  <p className="mt-1 text-[11px] text-[var(--ve-text-muted)]">
                    Manual setup required · hook execution deferred to Phase 4.
                  </p>
                )}
              </FormField>
            </div>

            {/* Case-level Rule Versions */}
            {rules.length > 0 && (
              <div className="space-y-1.5 rounded-md border border-[var(--ve-border-default)] bg-[var(--ve-bg-subtle)] p-2.5">
                <span className="text-[11px] font-semibold tracking-wider text-[var(--ve-text-muted)] uppercase">
                  Case-Level Business Rules (Exact Version)
                </span>
                <div className="flex flex-wrap gap-2">
                  {rules.map((r) => {
                    const checked = draft.case_rule_version_ids.includes(r.id);
                    return (
                      <label
                        key={r.id}
                        className="flex cursor-pointer items-center gap-1.5 rounded border border-[var(--ve-border-default)] bg-[var(--ve-bg-elevated)] px-2 py-1 text-xs"
                      >
                        <input
                          type="checkbox"
                          data-testid={`case-rule-${r.rule_code}-v${r.version_number}`}
                          checked={checked}
                          onChange={() =>
                            setDraft((prev) => ({
                              ...prev,
                              case_rule_version_ids: toggleRule(prev.case_rule_version_ids, r.id),
                            }))
                          }
                        />
                        <span className="font-mono text-[11px] font-medium">
                          {r.rule_code} v{r.version_number}
                        </span>
                        <SemanticBadge
                          variant="outline"
                          tone={r.severity === "critical" ? "fail" : "neutral"}
                        >
                          {r.severity}
                        </SemanticBadge>
                      </label>
                    );
                  })}
                </div>
              </div>
            )}

            {/* Case Variables & Case Expected */}
            <div className="rounded-md border border-[var(--ve-border-default)] p-3 space-y-3">
              <VariableBuilder
                label="Case Variables"
                rows={draft.variables}
                onChange={(variables) => setDraft((prev) => ({ ...prev, variables }))}
                placeholderHints={placeholderHints}
                addButtonTestId="add-case-variable-btn"
              />
              <div className="border-t border-[var(--ve-border-subtle)] pt-3">
                <VariableBuilder
                  label="Case-Level Expected Criteria"
                  rows={draft.case_expected_rows}
                  onChange={(case_expected_rows) =>
                    setDraft((prev) => ({ ...prev, case_expected_rows }))
                  }
                  allowJsonToggle={false}
                />
              </div>
            </div>

            {/* Multi-Turn Visual Builder (1..n turns) */}
            <div className="space-y-2.5">
              <div className="flex items-center justify-between">
                <span className="text-xs font-semibold tracking-wider text-[var(--ve-text-muted)] uppercase">
                  Ordered Conversation Turns ({draft.turns.length})
                </span>
                <Button
                  type="button"
                  size="sm"
                  variant="secondary"
                  data-testid="add-turn-btn"
                  onClick={addTurn}
                >
                  <Plus className="h-3.5 w-3.5" />
                  Add Turn
                </Button>
              </div>

              {draft.turns.map((turn, idx) => (
                <div
                  key={turn.id}
                  data-testid={`builder-turn-${idx + 1}`}
                  className="space-y-2.5 rounded-lg border border-[var(--ve-border-default)] bg-[var(--ve-bg-subtle)] p-3"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <span className="font-mono text-xs font-semibold text-[var(--ve-text-primary)]">
                        Turn #{idx + 1}
                      </span>
                      <Select
                        controlSize="sm"
                        aria-label={`Turn ${idx + 1} input type`}
                        value={turn.input_type}
                        onChange={(e) =>
                          updateTurn(turn.id, {
                            input_type: e.target.value as "text" | "json",
                          })
                        }
                      >
                        <option value="text">Text Input</option>
                        <option value="json">Structured JSON Input</option>
                      </Select>
                    </div>
                    <div className="flex items-center gap-1">
                      <button
                        type="button"
                        aria-label={`Move turn ${idx + 1} up`}
                        disabled={idx === 0}
                        onClick={() => moveTurn(idx, -1)}
                        className="rounded p-1 text-[var(--ve-text-muted)] hover:bg-[var(--ve-bg-muted)] disabled:opacity-30"
                      >
                        <ArrowUp className="h-3.5 w-3.5" />
                      </button>
                      <button
                        type="button"
                        aria-label={`Move turn ${idx + 1} down`}
                        disabled={idx === draft.turns.length - 1}
                        onClick={() => moveTurn(idx, 1)}
                        className="rounded p-1 text-[var(--ve-text-muted)] hover:bg-[var(--ve-bg-muted)] disabled:opacity-30"
                      >
                        <ArrowDown className="h-3.5 w-3.5" />
                      </button>
                      <button
                        type="button"
                        aria-label={`Duplicate turn ${idx + 1}`}
                        onClick={() => duplicateTurn(idx)}
                        className="rounded p-1 text-[var(--ve-text-muted)] hover:bg-[var(--ve-bg-muted)]"
                      >
                        <Copy className="h-3.5 w-3.5" />
                      </button>
                      <button
                        type="button"
                        aria-label={`Delete turn ${idx + 1}`}
                        disabled={draft.turns.length <= 1}
                        onClick={() => removeTurn(idx)}
                        className="rounded p-1 text-[var(--ve-text-muted)] hover:bg-[var(--ve-bg-muted)] hover:text-[var(--ve-danger-text)] disabled:opacity-30"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    </div>
                  </div>

                  {turn.input_type === "text" ? (
                    <Textarea
                      rows={2}
                      name={`turn_${idx + 1}_text`}
                      aria-label={`Turn ${idx + 1} text input`}
                      placeholder={`User message for turn #${idx + 1}...`}
                      value={turn.text_input}
                      onChange={(e) => updateTurn(turn.id, { text_input: e.target.value })}
                      required
                    />
                  ) : (
                    <VariableBuilder
                      label={`Turn #${idx + 1} JSON Payload Fields`}
                      rows={turn.json_input_rows}
                      onChange={(json_input_rows) => updateTurn(turn.id, { json_input_rows })}
                      allowJsonToggle={false}
                    />
                  )}

                  <Input
                    className="h-8 text-xs"
                    name={`turn_${idx + 1}_expected`}
                    aria-label={`Turn ${idx + 1} expected behavior`}
                    placeholder="Expected behavior (optional)"
                    value={turn.expected_behavior}
                    onChange={(e) => updateTurn(turn.id, { expected_behavior: e.target.value })}
                  />

                  {/* Turn-level Visual Assertion Builder */}
                  <div className="space-y-1.5 rounded border border-[var(--ve-border-subtle)] bg-[var(--ve-bg-elevated)] p-2">
                    <div className="flex items-center justify-between">
                      <span className="text-[10px] font-semibold uppercase tracking-wider text-[var(--ve-text-muted)]">
                        Structured Assertions ({turn.assertions.length})
                      </span>
                      <Button
                        type="button"
                        size="sm"
                        variant="ghost"
                        data-testid={`add-assertion-turn-${idx + 1}`}
                        onClick={() =>
                          updateTurn(turn.id, {
                            assertions: [
                              ...turn.assertions,
                              {
                                id: nextLocalId("asrt"),
                                type: "contains",
                                field: "",
                                valueType: "string",
                                value: "",
                              },
                            ],
                          })
                        }
                      >
                        <Plus className="h-3 w-3" />
                        Add Assertion
                      </Button>
                    </div>
                    {turn.assertions.map((asrt, aIdx) => (
                      <div key={asrt.id} className="grid grid-cols-12 items-center gap-1.5">
                        <div className="col-span-3">
                          <Select
                            controlSize="sm"
                            aria-label={`Turn ${idx + 1} assertion ${aIdx + 1} type`}
                            value={asrt.type}
                            onChange={(e) => {
                              const nextA: VisualAssertionRow[] = turn.assertions.map((a) =>
                                a.id === asrt.id
                                  ? { ...a, type: e.target.value as AssertionType }
                                  : a,
                              );
                              updateTurn(turn.id, { assertions: nextA });
                            }}
                          >
                            <option value="contains">contains</option>
                            <option value="not_contains">not_contains</option>
                            <option value="eq">equals</option>
                            <option value="regex">regex</option>
                            <option value="json_key">json_key</option>
                          </Select>
                        </div>
                        <Input
                          className="col-span-3 h-8 font-mono text-xs"
                          placeholder="field (opt)"
                          aria-label={`Turn ${idx + 1} assertion ${aIdx + 1} field`}
                          value={asrt.field}
                          onChange={(e) =>
                            updateTurn(turn.id, {
                              assertions: turn.assertions.map((a) =>
                                a.id === asrt.id ? { ...a, field: e.target.value } : a,
                              ),
                            })
                          }
                        />
                        <Input
                          className="col-span-5 h-8 font-mono text-xs"
                          placeholder="expected value"
                          aria-label={`Turn ${idx + 1} assertion ${aIdx + 1} value`}
                          value={asrt.value}
                          onChange={(e) =>
                            updateTurn(turn.id, {
                              assertions: turn.assertions.map((a) =>
                                a.id === asrt.id ? { ...a, value: e.target.value } : a,
                              ),
                            })
                          }
                        />
                        <div className="col-span-1 flex justify-end">
                          <button
                            type="button"
                            aria-label={`Remove assertion ${aIdx + 1}`}
                            onClick={() =>
                              updateTurn(turn.id, {
                                assertions: turn.assertions.filter((a) => a.id !== asrt.id),
                              })
                            }
                            className="rounded p-1 text-[var(--ve-text-muted)] hover:text-[var(--ve-danger-text)]"
                          >
                            <Trash2 className="h-3 w-3" />
                          </button>
                        </div>
                      </div>
                    ))}
                  </div>

                  {/* Turn-level Rule Versions */}
                  {rules.length > 0 && (
                    <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
                      <span className="text-[var(--ve-text-muted)]">Turn Rules:</span>
                      {rules.map((r) => (
                        <label
                          key={r.id}
                          className="flex cursor-pointer items-center gap-1 rounded border border-[var(--ve-border-default)] bg-[var(--ve-bg-elevated)] px-1.5 py-0.5"
                        >
                          <input
                            type="checkbox"
                            data-testid={`turn-${idx + 1}-rule-${r.rule_code}-v${r.version_number}`}
                            checked={turn.turn_rule_version_ids.includes(r.id)}
                            onChange={() =>
                              updateTurn(turn.id, {
                                turn_rule_version_ids: toggleRule(
                                  turn.turn_rule_version_ids,
                                  r.id,
                                ),
                              })
                            }
                          />
                          <span className="font-mono">
                            {r.rule_code} v{r.version_number}
                          </span>
                        </label>
                      ))}
                    </div>
                  )}
                </div>
              ))}
            </div>
          </>
        )}

        <div className="flex justify-end gap-2 border-t border-[var(--ve-border-default)] pt-3">
          <Button type="button" variant="secondary" onClick={() => onOpenChange(false)}>
            Cancel
          </Button>
          <Button
            type="submit"
            variant="primary"
            data-testid="submit-create-case"
            disabled={isSubmitting}
          >
            Add Case
          </Button>
        </div>
      </form>
    </ModalDialog>
  );
}
