import { ArrowDown, ArrowUp, Copy, Plus, Trash2 } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import type { components } from "../../api/schema";
import { Button, Checkbox, FormField, Input, ModalDialog, Select, SemanticBadge, Textarea } from "../ui";
import { getDatasetsCopy } from "./i18n";
import { LivePlaceholderPreview, PlaceholderPicker } from "./PlaceholderPicker";
import {
  buildPlaceholderOptions,
  caseDraftToPayload,
  caseResponseToDraft,
  cloneVisualNode,
  createEmptyAssertion,
  createEmptyCaseDraft,
  createEmptyTurn,
  jsonToCaseDraft,
  nextLocalId,
  objectEntriesToRecord,
  type AssertionType,
  type FixtureResponse,
  type PersonaResponse,
  type RuleVersionResponse,
  type TestCaseResponse,
  type VisualAssertionRow,
  type VisualCaseDraft,
  type VisualTurnDraft,
} from "./types";
import { VariableBuilder, VisualValueEditor } from "./VariableBuilder";

interface CaseBuilderModalProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  editingCase?: TestCaseResponse | null;
  draftRevision?: number;
  locale: string;
  personas: PersonaResponse[];
  fixtures: FixtureResponse[];
  rules: RuleVersionResponse[];
  datasetDefaultPersonaId: string | null;
  datasetVariables: Record<string, unknown>;
  serverError?: string | null;
  onSubmitCreate: (payload: components["schemas"]["TestCaseCreateRequest"]) => void;
  onSubmitEdit?: (
    caseId: string,
    payload: components["schemas"]["TestCaseUpdateRequest"],
  ) => void;
  isSubmitting?: boolean;
}

/**
 * No-code First Multi-turn Test Case Builder (Create + Full Saved Draft Edit)
 * with lossless Form <-> Advanced JSON sync, Recursive Visual Data Builder,
 * Case/Turn Visual Assertions, and Scoped Placeholder Picker (F02-F05, GUX01-08).
 */
export function CaseBuilderModal({
  open,
  onOpenChange,
  editingCase = null,
  draftRevision,
  locale,
  personas,
  fixtures,
  rules,
  datasetDefaultPersonaId,
  datasetVariables,
  serverError = null,
  onSubmitCreate,
  onSubmitEdit,
  isSubmitting = false,
}: CaseBuilderModalProps) {
  const t = getDatasetsCopy(locale);
  const isEditMode = Boolean(editingCase);

  const [mode, setMode] = useState<"nocode" | "json">("nocode");
  const [draft, setDraft] = useState<VisualCaseDraft>(() => createEmptyCaseDraft("TC-001"));
  const [rawJson, setRawJson] = useState("");
  const [syncError, setSyncError] = useState<string | null>(null);
  const [nestedJsonValid, setNestedJsonValid] = useState<Record<string, boolean>>({});

  useEffect(() => {
    if (open) {
      if (editingCase) {
        setDraft(caseResponseToDraft(editingCase));
      } else {
        setDraft(createEmptyCaseDraft(`TC-${String(Math.floor(Math.random() * 900) + 100)}`));
      }
      setMode("nocode");
      setSyncError(null);
      setRawJson("");
      setNestedJsonValid({});
    }
  }, [open, editingCase]);

  const hasInvalidNestedJson = Object.values(nestedJsonValid).some((ok) => !ok);

  const setNestedValidity = (key: string, valid: boolean) => {
    setNestedJsonValid((prev) => (prev[key] === valid ? prev : { ...prev, [key]: valid }));
  };

  // Compute live placeholder context (dataset + case + effective persona + fixture)
  const effectivePersona = useMemo(() => {
    const pid = draft.persona_id || datasetDefaultPersonaId;
    return personas.find((p) => p.id === pid);
  }, [draft.persona_id, datasetDefaultPersonaId, personas]);

  const selectedFixture = useMemo(
    () => fixtures.find((f) => f.id === draft.fixture_id),
    [draft.fixture_id, fixtures],
  );

  const placeholderSources = useMemo(() => {
    const caseVarsRes = objectEntriesToRecord(draft.variables, "variables");
    return {
      dataset: datasetVariables,
      caseVars: caseVarsRes.error ? {} : caseVarsRes.record,
      persona: (effectivePersona?.attributes as Record<string, unknown> | undefined) ?? {},
      fixture: (selectedFixture?.setup_spec as Record<string, unknown> | undefined) ?? {},
    };
  }, [datasetVariables, draft.variables, effectivePersona, selectedFixture]);

  const placeholderOptions = useMemo(
    () => buildPlaceholderOptions(placeholderSources),
    [placeholderSources],
  );

  // Strict lossless Form -> JSON switch (never uses lossy fallback)
  const switchToJson = () => {
    if (hasInvalidNestedJson) {
      setSyncError(
        "Fix invalid nested JSON fields before switching to full Advanced JSON mode.",
      );
      return;
    }
    const { payload, error } = caseDraftToPayload(draft, { allowIncompleteRequired: true });
    if (error || !payload) {
      setSyncError(error ?? "Cannot serialize draft to JSON; fix validation errors first.");
      return;
    }
    setSyncError(null);
    setRawJson(JSON.stringify(payload, null, 2));
    setMode("json");
  };

  // Strict lossless JSON -> Form switch (blocks if invalid or unrepresentable; preserves rawJson)
  const switchToNoCode = () => {
    if (!rawJson.trim()) {
      setSyncError("Advanced JSON is empty; provide a valid test case JSON object.");
      return;
    }
    const { draft: parsedDraft, error } = jsonToCaseDraft(rawJson);
    if (error || !parsedDraft) {
      setSyncError(error ?? "Fix invalid JSON before switching to No-code builder.");
      return;
    }
    setSyncError(null);
    setDraft(parsedDraft);
    setMode("nocode");
  };

  const updateTurn = (turnId: string, patch: Partial<VisualTurnDraft>) => {
    setDraft((prev) => ({
      ...prev,
      turns: prev.turns.map((turn) => (turn.id === turnId ? { ...turn, ...patch } : turn)),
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
        assertions: src.assertions.map((a) => ({
          ...a,
          id: nextLocalId("asrt"),
          valueNode: cloneVisualNode(a.valueNode),
        })),
        json_input_entries: src.json_input_entries.map((e) => ({
          id: nextLocalId("entry"),
          key: e.key,
          value: cloneVisualNode(e.value),
        })),
        expected_output_entries: src.expected_output_entries.map((e) => ({
          id: nextLocalId("entry"),
          key: e.key,
          value: cloneVisualNode(e.value),
        })),
        preconditions_entries: src.preconditions_entries.map((e) => ({
          id: nextLocalId("entry"),
          key: e.key,
          value: cloneVisualNode(e.value),
        })),
      };
      const next = [...prev.turns.slice(0, idx + 1), copy, ...prev.turns.slice(idx + 1)].map(
        (turn, i) => ({ ...turn, turn_index: i + 1 }),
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
      return { ...prev, turns: arr.map((turn, i) => ({ ...turn, turn_index: i + 1 })) };
    });
  };

  const removeTurn = (idx: number) => {
    setDraft((prev) => {
      if (prev.turns.length <= 1) return prev;
      const next = prev.turns
        .filter((_, i) => i !== idx)
        .map((turn, i) => ({ ...turn, turn_index: i + 1 }));
      return { ...prev, turns: next };
    });
  };

  const toggleRule = (current: string[], ruleId: string): string[] =>
    current.includes(ruleId) ? current.filter((x) => x !== ruleId) : [...current, ruleId];

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (hasInvalidNestedJson) {
      setSyncError("Fix invalid nested JSON before saving.");
      return;
    }

    let finalPayload: Record<string, unknown> | null = null;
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
      finalPayload = payload;
    } else {
      const { payload, error } = caseDraftToPayload(draft);
      if (error || !payload) {
        setSyncError(error ?? "Please complete required fields.");
        return;
      }
      finalPayload = payload;
    }

    setSyncError(null);
    if (isEditMode && editingCase && onSubmitEdit) {
      const updateBody: Record<string, unknown> = {
        ...finalPayload,
        clear_persona: !finalPayload.persona_id,
        clear_fixture: !finalPayload.fixture_id,
        expected_draft_revision: draftRevision,
      };
      onSubmitEdit(
        editingCase.id,
        updateBody as unknown as components["schemas"]["TestCaseUpdateRequest"],
      );
    } else {
      onSubmitCreate(finalPayload as unknown as components["schemas"]["TestCaseCreateRequest"]);
    }
  };

  const defaultPersona = personas.find((p) => p.id === datasetDefaultPersonaId);
  const displayedError = syncError || serverError;

  const renderAssertionList = (
    list: VisualAssertionRow[],
    onListChange: (next: VisualAssertionRow[]) => void,
    scopePrefix: string,
  ) => (
    <div className="space-y-2">
      {list.map((asrt, aIdx) => (
        <div
          key={asrt.id}
          className="space-y-1.5 rounded border border-[var(--ve-border-subtle)] bg-[var(--ve-bg-subtle)]/50 p-2"
        >
          <div className="grid grid-cols-12 items-center gap-1.5">
            <div className="col-span-4">
              <Select
                controlSize="sm"
                aria-label={`${scopePrefix} assertion ${aIdx + 1} type`}
                data-testid={`${scopePrefix}-asrt-${aIdx}-type`}
                value={asrt.type}
                onChange={(e) => {
                  const nextType = e.target.value as AssertionType;
                  onListChange(
                    list.map((a) =>
                      a.id === asrt.id
                        ? {
                            ...a,
                            type: nextType,
                            hasKeyField: nextType === "json_key",
                            hasValueField: nextType !== "json_key",
                          }
                        : a,
                    ),
                  );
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
              className="col-span-7 h-8 font-mono text-xs"
              placeholder={asrt.type === "json_key" ? "key name" : "field (optional)"}
              aria-label={`${scopePrefix} assertion ${aIdx + 1} field`}
              data-testid={`${scopePrefix}-asrt-${aIdx}-field`}
              value={asrt.field}
              onChange={(e) =>
                onListChange(
                  list.map((a) => (a.id === asrt.id ? { ...a, field: e.target.value } : a)),
                )
              }
            />
            <div className="col-span-1 flex justify-end">
              <button
                type="button"
                aria-label={`Remove ${scopePrefix} assertion ${aIdx + 1}`}
                onClick={() => onListChange(list.filter((a) => a.id !== asrt.id))}
                className="rounded p-1 text-[var(--ve-text-muted)] hover:text-[var(--ve-danger-text)]"
              >
                <Trash2 className="h-3.5 w-3.5" />
              </button>
            </div>
          </div>
          {asrt.type !== "json_key" && (
            <VisualValueEditor
              node={asrt.valueNode}
              onChange={(nextNode) =>
                onListChange(
                  list.map((a) => (a.id === asrt.id ? { ...a, valueNode: nextNode } : a)),
                )
              }
              locale={locale}
              ariaLabelPrefix={`${scopePrefix} assertion ${aIdx + 1} value`}
              placeholderOptions={placeholderOptions}
              testIdPrefix={`${scopePrefix}-asrt-${aIdx}`}
            />
          )}
        </div>
      ))}
    </div>
  );

  return (
    <ModalDialog
      open={open}
      onOpenChange={onOpenChange}
      title={isEditMode ? t.editCaseTitle : t.createCaseTitle}
      description={t.caseBuilderDesc}
      className="max-w-4xl"
    >
      <div className="mb-3 flex items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <Button
            type="button"
            size="sm"
            data-testid="case-mode-nocode"
            variant={mode === "nocode" ? "primary" : "secondary"}
            onClick={mode === "json" ? switchToNoCode : undefined}
          >
            {t.nocodeBuilder}
          </Button>
          <Button
            type="button"
            size="sm"
            data-testid="case-mode-json"
            variant={mode === "json" ? "primary" : "secondary"}
            onClick={mode === "nocode" ? switchToJson : undefined}
          >
            {t.advancedJson}
          </Button>
        </div>
        <span className="font-mono text-[11px] text-[var(--ve-text-muted)] tabular-nums">
          {t.turnsCount(draft.turns.length)}
        </span>
      </div>

      {displayedError && (
        <div
          role="alert"
          data-testid="case-builder-error"
          className="mb-3 rounded-md border border-[var(--ve-danger-border)] bg-[var(--ve-danger-bg)] px-3 py-2 text-xs text-[var(--ve-danger-text)]"
        >
          {displayedError}
        </div>
      )}

      <form onSubmit={handleSubmit} className="max-h-[72vh] space-y-4 overflow-y-auto pr-1">
        {mode === "json" ? (
          <FormField
            label="Advanced Test Case JSON (lossless bidirectional sync)"
            htmlFor="tc-advanced-json"
          >
            <Textarea
              id="tc-advanced-json"
              data-testid="case-advanced-json-input"
              rows={18}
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
              <FormField label={t.caseKey} htmlFor="tc-key" required>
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
              <FormField label={t.status} htmlFor="tc-status">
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
              <FormField label={t.businessDomain} htmlFor="tc-domain">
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

            <FormField label={t.title} htmlFor="tc-title" required>
              <Input
                id="tc-title"
                name="case_title"
                value={draft.title}
                onChange={(e) => setDraft((prev) => ({ ...prev, title: e.target.value }))}
                required
              />
            </FormField>

            {/* Multi-Turn Visual Builder (Primary Question & Expected Behavior FIRST — UX02/UX03) */}
            <div className="space-y-2.5">
              <div className="flex items-center justify-between">
                <span className="text-xs font-semibold tracking-wider text-[var(--ve-text-muted)] uppercase">
                  {t.orderedTurns(draft.turns.length)}
                </span>
                <Button
                  type="button"
                  size="sm"
                  variant="secondary"
                  data-testid="add-turn-btn"
                  onClick={addTurn}
                >
                  <Plus className="h-3.5 w-3.5" />
                  {t.addTurn}
                </Button>
              </div>

              {draft.turns.map((turn, idx) => {
                const turnAdvancedCount =
                  (turn.has_expected_output ? 1 : 0) +
                  turn.preconditions_entries.length +
                  turn.assertions.length +
                  turn.turn_rule_version_ids.length;
                return (
                  <div
                    key={turn.id}
                    data-testid={`builder-turn-${idx + 1}`}
                    className="space-y-2.5 rounded-lg border border-[var(--ve-border-default)] bg-[var(--ve-bg-subtle)] p-3"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex items-center gap-2">
                        <span className="font-mono text-xs font-semibold text-[var(--ve-text-primary)]">
                          {t.turnLabel(idx + 1)}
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
                          <option value="text">{t.textInput}</option>
                          <option value="json">{t.jsonInput}</option>
                        </Select>
                      </div>
                      <div className="flex items-center gap-1">
                        <button
                          type="button"
                          aria-label={`Move turn ${idx + 1} up`}
                          data-testid={`move-turn-${idx + 1}-up`}
                          disabled={idx === 0}
                          onClick={() => moveTurn(idx, -1)}
                          className="rounded p-1 text-[var(--ve-text-muted)] hover:bg-[var(--ve-bg-muted)] disabled:opacity-30"
                        >
                          <ArrowUp className="h-3.5 w-3.5" />
                        </button>
                        <button
                          type="button"
                          aria-label={`Move turn ${idx + 1} down`}
                          data-testid={`move-turn-${idx + 1}-down`}
                          disabled={idx === draft.turns.length - 1}
                          onClick={() => moveTurn(idx, 1)}
                          className="rounded p-1 text-[var(--ve-text-muted)] hover:bg-[var(--ve-bg-muted)] disabled:opacity-30"
                        >
                          <ArrowDown className="h-3.5 w-3.5" />
                        </button>
                        <button
                          type="button"
                          aria-label={`Duplicate turn ${idx + 1}`}
                          data-testid={`duplicate-turn-${idx + 1}`}
                          onClick={() => duplicateTurn(idx)}
                          className="rounded p-1 text-[var(--ve-text-muted)] hover:bg-[var(--ve-bg-muted)]"
                        >
                          <Copy className="h-3.5 w-3.5" />
                        </button>
                        <button
                          type="button"
                          aria-label={`Delete turn ${idx + 1}`}
                          data-testid={`delete-turn-${idx + 1}`}
                          disabled={draft.turns.length <= 1}
                          onClick={() => removeTurn(idx)}
                          className="rounded p-1 text-[var(--ve-text-muted)] hover:bg-[var(--ve-bg-muted)] hover:text-[var(--ve-danger-text)] disabled:opacity-30"
                        >
                          <Trash2 className="h-3.5 w-3.5" />
                        </button>
                      </div>
                    </div>

                    {turn.input_type === "text" ? (
                      <div className="space-y-1.5">
                        <div className="flex items-center justify-between gap-2">
                          <label className="text-xs font-medium text-[var(--ve-text-primary)]">
                            {t.turnQuestionLabel} <span className="text-[var(--ve-danger-text)]">*</span>
                          </label>
                          <PlaceholderPicker
                            options={placeholderOptions}
                            locale={locale}
                            testId={`turn-${idx + 1}-placeholder-picker`}
                            onInsert={(tok) =>
                              updateTurn(turn.id, {
                                text_input: turn.text_input
                                  ? `${turn.text_input} ${tok}`
                                  : tok,
                              })
                            }
                          />
                        </div>
                        <Textarea
                          rows={2}
                          name={`turn_${idx + 1}_text`}
                          aria-label={`Turn ${idx + 1} text input`}
                          placeholder={t.turnQuestionPlaceholder(idx + 1)}
                          value={turn.text_input}
                          onChange={(e) => updateTurn(turn.id, { text_input: e.target.value })}
                          required
                        />
                        <LivePlaceholderPreview
                          text={turn.text_input}
                          sources={placeholderSources}
                          locale={locale}
                          testId={`turn-${idx + 1}-resolved-preview`}
                        />
                      </div>
                    ) : (
                      <VariableBuilder
                        label={`Turn #${idx + 1} JSON Payload`}
                        locale={locale}
                        entries={turn.json_input_entries}
                        onChange={(json_input_entries) =>
                          updateTurn(turn.id, { json_input_entries })
                        }
                        onValidityChange={(ok) => setNestedValidity(`turn_${turn.id}_in`, ok)}
                        placeholderOptions={placeholderOptions}
                        allowJsonToggle={false}
                        addButtonTestId={`turn-${idx + 1}-add-json-field`}
                        testIdPrefix={`turn-${idx + 1}-json`}
                      />
                    )}

                    <FormField label={t.expectedBehavior}>
                      <Input
                        className="h-8 text-xs"
                        name={`turn_${idx + 1}_expected`}
                        aria-label={`Turn ${idx + 1} expected behavior`}
                        placeholder={t.expectedBehaviorPlaceholder}
                        value={turn.expected_behavior}
                        onChange={(e) => updateTurn(turn.id, { expected_behavior: e.target.value })}
                      />
                    </FormField>

                    {/* Progressive disclosure for optional Turn Advanced settings (UX02/UX03) */}
                    <details
                      data-testid={`turn-${idx + 1}-advanced-details`}
                      className="rounded border border-[var(--ve-border-subtle)] bg-[var(--ve-bg-elevated)] px-2.5 py-2 text-xs"
                    >
                      <summary className="cursor-pointer text-[11px] font-medium text-[var(--ve-text-secondary)]">
                        {t.turnAdvancedSummary(turnAdvancedCount)}
                      </summary>
                      <div className="mt-2.5 space-y-2.5">
                        {/* Turn Expected Output (Structured Visual Builder) */}
                        <div className="space-y-1.5 rounded border border-[var(--ve-border-subtle)] bg-[var(--ve-bg-subtle)]/50 p-2">
                          <div className="flex items-center justify-between gap-2">
                            <div>
                              <span className="text-[10px] font-semibold tracking-wider text-[var(--ve-text-muted)] uppercase">
                                {t.expectedOutput}
                              </span>
                              <p className="text-[11px] text-[var(--ve-text-muted)]">
                                {t.expectedOutputHint}
                              </p>
                            </div>
                            <Button
                              type="button"
                              size="sm"
                              variant="ghost"
                              data-testid={`turn-${idx + 1}-toggle-expected-output`}
                              onClick={() =>
                                updateTurn(turn.id, {
                                  has_expected_output: !turn.has_expected_output,
                                  expected_output_entries: turn.has_expected_output
                                    ? []
                                    : turn.expected_output_entries,
                                })
                              }
                            >
                              {turn.has_expected_output
                                ? t.clearExpectedOutput
                                : t.enableExpectedOutput}
                            </Button>
                          </div>
                          {turn.has_expected_output && (
                            <VariableBuilder
                              locale={locale}
                              entries={turn.expected_output_entries}
                              onChange={(expected_output_entries) =>
                                updateTurn(turn.id, { expected_output_entries })
                              }
                              allowJsonToggle={false}
                              addButtonTestId={`turn-${idx + 1}-add-expected-output-field`}
                              testIdPrefix={`turn-${idx + 1}-expout`}
                            />
                          )}
                        </div>

                        {/* Turn Preconditions */}
                        <div className="space-y-1.5 rounded border border-[var(--ve-border-subtle)] bg-[var(--ve-bg-subtle)]/50 p-2">
                          <span className="text-[10px] font-semibold tracking-wider text-[var(--ve-text-muted)] uppercase">
                            {t.preconditions} ({turn.preconditions_entries.length})
                          </span>
                          <VariableBuilder
                            locale={locale}
                            entries={turn.preconditions_entries}
                            onChange={(preconditions_entries) =>
                              updateTurn(turn.id, { preconditions_entries })
                            }
                            allowJsonToggle={false}
                            testIdPrefix={`turn-${idx + 1}-precond`}
                          />
                        </div>

                        {/* Turn-level Visual Assertion Builder */}
                        <div className="space-y-1.5 rounded border border-[var(--ve-border-subtle)] bg-[var(--ve-bg-subtle)]/50 p-2">
                          <div className="flex items-center justify-between gap-2">
                            <div>
                              <span className="text-[10px] font-semibold tracking-wider text-[var(--ve-text-muted)] uppercase">
                                {t.structuredAssertions(turn.assertions.length)}
                              </span>
                              <p className="text-[11px] text-[var(--ve-text-muted)]">
                                {t.assertionsHint}
                              </p>
                            </div>
                            <Button
                              type="button"
                              size="sm"
                              variant="ghost"
                              data-testid={`add-assertion-turn-${idx + 1}`}
                              onClick={() =>
                                updateTurn(turn.id, {
                                  assertions: [...turn.assertions, createEmptyAssertion()],
                                })
                              }
                            >
                              <Plus className="h-3 w-3" />
                              {t.addAssertion}
                            </Button>
                          </div>
                          {renderAssertionList(
                            turn.assertions,
                            (assertions) => updateTurn(turn.id, { assertions }),
                            `turn-${idx + 1}`,
                          )}
                        </div>

                        {/* Turn-level Rule Versions */}
                        {rules.length > 0 && (
                          <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
                            <span className="text-[var(--ve-text-muted)]">{t.turnRules}</span>
                            {rules.map((r) => (
                              <div
                                key={r.id}
                                className="inline-flex items-center rounded-lg border border-[var(--ve-border-default)] bg-[var(--ve-bg-elevated)] px-2 py-1"
                              >
                                <Checkbox
                                  className="items-center"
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
                                  label={
                                    <span className="font-mono text-[11px]">
                                      {r.rule_code} v{r.version_number}
                                    </span>
                                  }
                                />
                              </div>
                            ))}
                          </div>
                        )}
                      </div>
                    </details>
                  </div>
                );
              })}
            </div>

            {/* Case-level Advanced Options (Progressive Disclosure — UX02) */}
            <details
              data-testid="case-advanced-details"
              className="rounded-lg border border-[var(--ve-border-default)] bg-[var(--ve-bg-subtle)] p-3 text-xs"
            >
              <summary className="cursor-pointer font-medium text-[var(--ve-text-secondary)]">
                {t.caseAdvancedSummary(
                  (draft.persona_id ? 1 : 0) +
                    (draft.fixture_id ? 1 : 0) +
                    draft.case_rule_version_ids.length +
                    draft.variables.length +
                    draft.case_expected_entries.length +
                    draft.case_assertions.length,
                )}
              </summary>
              <div className="mt-3 space-y-3">
                {/* Persona Override & Fixture Pickers */}
                <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                  <FormField label={t.personaOverride} htmlFor="tc-persona">
                    <Select
                      id="tc-persona"
                      aria-label="Case Persona Override"
                      value={draft.persona_id ?? ""}
                      onChange={(e) =>
                        setDraft((prev) => ({ ...prev, persona_id: e.target.value || null }))
                      }
                    >
                      <option value="">
                        {t.inheritDatasetDefault(
                          defaultPersona
                            ? `${defaultPersona.name} · v${defaultPersona.version_number}`
                            : undefined,
                        )}
                      </option>
                      {personas.map((p) => (
                        <option key={p.id} value={p.id}>
                          {`${p.name} (${p.persona_key} · v${p.version_number} · ${p.status})`}
                        </option>
                      ))}
                    </Select>
                  </FormField>
                  <FormField label={t.fixtureLabel} htmlFor="tc-fixture">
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
                        {t.fixtureManualNote}
                      </p>
                    )}
                  </FormField>
                </div>

                {/* Case-level Rule Versions */}
                {rules.length > 0 && (
                  <div className="space-y-1.5 rounded-md border border-[var(--ve-border-default)] bg-[var(--ve-bg-elevated)] p-2.5">
                    <span className="text-[11px] font-semibold tracking-wider text-[var(--ve-text-muted)] uppercase">
                      {t.caseRules}
                    </span>
                    <div className="flex flex-wrap gap-2">
                      {rules.map((r) => {
                        const checked = draft.case_rule_version_ids.includes(r.id);
                        return (
                          <div
                            key={r.id}
                            className="inline-flex items-center gap-1.5 rounded-lg border border-[var(--ve-border-default)] bg-[var(--ve-bg-elevated)] px-2 py-1 text-xs"
                          >
                            <Checkbox
                              className="items-center"
                              data-testid={`case-rule-${r.rule_code}-v${r.version_number}`}
                              checked={checked}
                              onChange={() =>
                                setDraft((prev) => ({
                                  ...prev,
                                  case_rule_version_ids: toggleRule(
                                    prev.case_rule_version_ids,
                                    r.id,
                                  ),
                                }))
                              }
                              label={
                                <span className="inline-flex items-center gap-1.5">
                                  <span className="font-mono text-[11px] font-medium">
                                    {r.rule_code} v{r.version_number}
                                  </span>
                                  <SemanticBadge
                                    variant="outline"
                                    tone={r.severity === "critical" ? "fail" : "neutral"}
                                  >
                                    {r.severity}
                                  </SemanticBadge>
                                </span>
                              }
                            />
                          </div>
                        );
                      })}
                    </div>
                  </div>
                )}

                {/* Case Variables, Case Expected & Case Assertions */}
                <div className="space-y-3 rounded-md border border-[var(--ve-border-default)] bg-[var(--ve-bg-elevated)] p-3">
                  <VariableBuilder
                    label={t.caseVariables}
                    locale={locale}
                    entries={draft.variables}
                    onChange={(variables) => setDraft((prev) => ({ ...prev, variables }))}
                    onValidityChange={(ok) => setNestedValidity("case_vars", ok)}
                    placeholderOptions={placeholderOptions}
                    addButtonTestId="add-case-variable-btn"
                    testIdPrefix="case-vars"
                  />
                  <div className="border-t border-[var(--ve-border-subtle)] pt-3">
                    <VariableBuilder
                      label={t.caseExpected}
                      locale={locale}
                      entries={draft.case_expected_entries}
                      onChange={(case_expected_entries) =>
                        setDraft((prev) => ({ ...prev, case_expected_entries }))
                      }
                      onValidityChange={(ok) => setNestedValidity("case_expected", ok)}
                      allowJsonToggle={false}
                      addButtonTestId="add-case-expected-btn"
                      testIdPrefix="case-expected"
                    />
                  </div>
                  <div className="space-y-2 border-t border-[var(--ve-border-subtle)] pt-3">
                    <div className="flex items-center justify-between">
                      <span className="text-[11px] font-semibold tracking-wider text-[var(--ve-text-muted)] uppercase">
                        {t.caseAssertions} ({draft.case_assertions.length})
                      </span>
                      <Button
                        type="button"
                        size="sm"
                        variant="secondary"
                        data-testid="add-case-assertion-btn"
                        onClick={() =>
                          setDraft((prev) => ({
                            ...prev,
                            case_assertions: [...prev.case_assertions, createEmptyAssertion()],
                          }))
                        }
                      >
                        <Plus className="h-3 w-3" />
                        {t.addAssertion}
                      </Button>
                    </div>
                    {renderAssertionList(
                      draft.case_assertions,
                      (case_assertions) => setDraft((prev) => ({ ...prev, case_assertions })),
                      "case",
                    )}
                  </div>
                </div>
              </div>
            </details>
          </>
        )}

        <div className="flex justify-end gap-2 border-t border-[var(--ve-border-default)] pt-3">
          <Button type="button" variant="secondary" onClick={() => onOpenChange(false)}>
            {t.cancel}
          </Button>
          <Button
            type="submit"
            variant="primary"
            data-testid="submit-create-case"
            disabled={isSubmitting || hasInvalidNestedJson}
          >
            {isEditMode ? t.saveChanges : t.addCase}
          </Button>
        </div>
      </form>
    </ModalDialog>
  );
}
