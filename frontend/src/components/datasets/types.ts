/**
 * Shared Phase 3.1 No-code First Dataset types & lossless Form <-> JSON sync helpers (R05, GUX04).
 */
import type { components } from "../../api/schema";

export type DatasetResponse = components["schemas"]["DatasetResponse"];
export type DatasetVersionResponse = components["schemas"]["DatasetVersionResponse"];
export type TestCaseResponse = components["schemas"]["TestCaseResponse"];
export type ImportPreviewResponse = components["schemas"]["ImportPreviewResponse"];
export type VariablePreviewResponse = components["schemas"]["VariablePreviewResponse"];
export type PersonaResponse = components["schemas"]["PersonaResponse"];
export type FixtureResponse = components["schemas"]["FixtureResponse"];
export type RuleVersionResponse = components["schemas"]["RuleVersionResponse"];
export type SuiteResponse = components["schemas"]["SuiteResponse"];

export type VarValueType = "string" | "number" | "boolean" | "object" | "array";

export interface TypedVarRow {
  id: string;
  key: string;
  type: VarValueType;
  value: string;
}

export type AssertionType = "contains" | "not_contains" | "eq" | "regex" | "json_key";

export interface VisualAssertionRow {
  id: string;
  type: AssertionType;
  field: string;
  valueType: "string" | "number" | "boolean";
  value: string;
  extra?: Record<string, unknown>;
}

export interface VisualTurnDraft {
  id: string;
  turn_index: number;
  input_type: "text" | "json";
  text_input: string;
  json_input_rows: TypedVarRow[];
  expected_behavior: string;
  expected_output_rows: TypedVarRow[];
  assertions: VisualAssertionRow[];
  turn_rule_version_ids: string[];
  /** Preserves any unsupported/advanced fields during Form <-> JSON round-trip (GUX04). */
  extra_fields?: Record<string, unknown>;
}

export interface VisualCaseDraft {
  external_case_key: string;
  title: string;
  lifecycle_status: "draft" | "ready" | "archived";
  business_domain: string;
  persona_id: string | null;
  fixture_id: string | null;
  variables: TypedVarRow[];
  case_expected_rows: TypedVarRow[];
  case_rule_version_ids: string[];
  turns: VisualTurnDraft[];
  /** Preserves unknown top-level JSON fields on round-trip (GUX04, P31-AC14). */
  extra_fields?: Record<string, unknown>;
}

let _uidSeq = 1;
export function nextLocalId(prefix = "row"): string {
  _uidSeq += 1;
  return `${prefix}_${_uidSeq}_${Date.now().toString(36)}`;
}

export function detectVarType(val: unknown): VarValueType {
  if (typeof val === "number") return "number";
  if (typeof val === "boolean") return "boolean";
  if (Array.isArray(val)) return "array";
  if (val !== null && typeof val === "object") return "object";
  return "string";
}

export function recordToTypedVars(obj: Record<string, unknown> | null | undefined): TypedVarRow[] {
  if (!obj || typeof obj !== "object") return [];
  return Object.entries(obj).map(([key, val]) => {
    const type = detectVarType(val);
    const value =
      type === "object" || type === "array"
        ? JSON.stringify(val)
        : val === null || val === undefined
          ? ""
          : String(val);
    return { id: nextLocalId("var"), key, type, value };
  });
}

export function typedVarsToRecord(rows: TypedVarRow[]): {
  record: Record<string, unknown>;
  error: string | null;
} {
  const out: Record<string, unknown> = {};
  for (const row of rows) {
    const k = row.key.trim();
    if (!k) continue;
    if (row.type === "string") {
      out[k] = row.value;
    } else if (row.type === "number") {
      const n = Number(row.value);
      if (row.value.trim() === "" || Number.isNaN(n)) {
        return { record: out, error: `Variable "${k}" must be a valid number.` };
      }
      out[k] = n;
    } else if (row.type === "boolean") {
      out[k] = row.value.trim().toLowerCase() === "true";
    } else if (row.type === "object" || row.type === "array") {
      try {
        const parsed: unknown = JSON.parse(row.value || (row.type === "array" ? "[]" : "{}"));
        if (row.type === "array" && !Array.isArray(parsed)) {
          return { record: out, error: `Variable "${k}" must be a JSON array.` };
        }
        if (
          row.type === "object" &&
          (parsed === null || Array.isArray(parsed) || typeof parsed !== "object")
        ) {
          return { record: out, error: `Variable "${k}" must be a JSON object.` };
        }
        out[k] = parsed;
      } catch {
        return { record: out, error: `Variable "${k}" contains invalid JSON.` };
      }
    }
  }
  return { record: out, error: null };
}

export function createEmptyTurn(turnIndex: number): VisualTurnDraft {
  return {
    id: nextLocalId("turn"),
    turn_index: turnIndex,
    input_type: "text",
    text_input: "",
    json_input_rows: [],
    expected_behavior: "",
    expected_output_rows: [],
    assertions: [],
    turn_rule_version_ids: [],
  };
}

export function createEmptyCaseDraft(defaultKey = "TC-001"): VisualCaseDraft {
  return {
    external_case_key: defaultKey,
    title: "",
    lifecycle_status: "ready",
    business_domain: "general",
    persona_id: null,
    fixture_id: null,
    variables: [],
    case_expected_rows: [],
    case_rule_version_ids: [],
    turns: [createEmptyTurn(1)],
  };
}

const KNOWN_CASE_KEYS = new Set([
  "external_case_key",
  "title",
  "lifecycle_status",
  "business_domain",
  "persona_id",
  "fixture_id",
  "variables",
  "case_expected",
  "rule_version_ids",
  "turns",
]);

const KNOWN_TURN_KEYS = new Set([
  "turn_index",
  "input_type",
  "input_payload",
  "expected_behavior",
  "expected_output",
  "structured_assertions",
  "preconditions",
  "rule_version_ids",
]);

/**
 * Convert VisualCaseDraft -> API/JSON object losslessly (preserving extra_fields).
 */
export function caseDraftToPayload(draft: VisualCaseDraft): {
  payload: Record<string, unknown> | null;
  error: string | null;
} {
  if (!draft.external_case_key.trim()) {
    return { payload: null, error: "Case Key is required." };
  }
  if (!draft.title.trim()) {
    return { payload: null, error: "Title is required." };
  }
  if (draft.turns.length === 0) {
    return { payload: null, error: "At least one turn is required." };
  }

  const varsRes = typedVarsToRecord(draft.variables);
  if (varsRes.error) return { payload: null, error: varsRes.error };
  const caseExpRes = typedVarsToRecord(draft.case_expected_rows);
  if (caseExpRes.error) return { payload: null, error: caseExpRes.error };

  const turnsPayload: Record<string, unknown>[] = [];
  for (let i = 0; i < draft.turns.length; i += 1) {
    const t = draft.turns[i];
    let inputPayload: Record<string, unknown>;
    if (t.input_type === "text") {
      if (!t.text_input.trim()) {
        return { payload: null, error: `Turn #${i + 1} text input is required.` };
      }
      inputPayload = { text: t.text_input };
    } else {
      const jsonInRes = typedVarsToRecord(t.json_input_rows);
      if (jsonInRes.error) return { payload: null, error: `Turn #${i + 1}: ${jsonInRes.error}` };
      inputPayload = jsonInRes.record;
    }

    const expOutRes = typedVarsToRecord(t.expected_output_rows);
    if (expOutRes.error) return { payload: null, error: `Turn #${i + 1}: ${expOutRes.error}` };

    const assertions = t.assertions.map((a) => {
      let typedVal: unknown = a.value;
      if (a.valueType === "number") typedVal = Number(a.value);
      else if (a.valueType === "boolean") typedVal = a.value.trim().toLowerCase() === "true";
      const base: Record<string, unknown> = { ...(a.extra ?? {}), type: a.type };
      if (a.field.trim()) base.field = a.field.trim();
      if (a.type === "json_key") base.key = a.field.trim() || a.value;
      else base.value = typedVal;
      return base;
    });

    const turnObj: Record<string, unknown> = {
      ...(t.extra_fields ?? {}),
      turn_index: i + 1,
      input_type: t.input_type,
      input_payload: inputPayload,
      expected_behavior: t.expected_behavior,
      expected_output: Object.keys(expOutRes.record).length > 0 ? expOutRes.record : null,
      structured_assertions: assertions,
      rule_version_ids: t.turn_rule_version_ids,
    };
    turnsPayload.push(turnObj);
  }

  const payload: Record<string, unknown> = {
    ...(draft.extra_fields ?? {}),
    external_case_key: draft.external_case_key.trim(),
    title: draft.title.trim(),
    lifecycle_status: draft.lifecycle_status,
    business_domain: draft.business_domain.trim(),
    persona_id: draft.persona_id || null,
    fixture_id: draft.fixture_id || null,
    variables: varsRes.record,
    case_expected: caseExpRes.record,
    rule_version_ids: draft.case_rule_version_ids,
    turns: turnsPayload,
  };
  return { payload, error: null };
}

/**
 * Parse raw JSON string -> VisualCaseDraft losslessly without losing unknown fields (GUX04).
 */
export function jsonToCaseDraft(rawJson: string): {
  draft: VisualCaseDraft | null;
  error: string | null;
} {
  let parsed: unknown;
  try {
    parsed = JSON.parse(rawJson);
  } catch (err) {
    return {
      draft: null,
      error: `Invalid JSON syntax: ${err instanceof Error ? err.message : "parse error"}`,
    };
  }
  if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
    return { draft: null, error: "Root JSON must be an object." };
  }
  const obj = parsed as Record<string, unknown>;
  const rawTurns = Array.isArray(obj.turns) ? obj.turns : [];
  if (rawTurns.length === 0) {
    return { draft: null, error: "JSON must include a non-empty 'turns' array." };
  }

  const extraTop: Record<string, unknown> = {};
  for (const [k, v] of Object.entries(obj)) {
    if (!KNOWN_CASE_KEYS.has(k)) extraTop[k] = v;
  }

  const turns: VisualTurnDraft[] = [];
  for (let i = 0; i < rawTurns.length; i += 1) {
    const rawT = rawTurns[i];
    if (!rawT || typeof rawT !== "object" || Array.isArray(rawT)) {
      return { draft: null, error: `turns[${i}] must be a JSON object.` };
    }
    const tObj = rawT as Record<string, unknown>;
    const inType = tObj.input_type === "json" ? "json" : "text";
    const inPayload =
      tObj.input_payload && typeof tObj.input_payload === "object"
        ? (tObj.input_payload as Record<string, unknown>)
        : {};
    const extraTurn: Record<string, unknown> = {};
    for (const [k, v] of Object.entries(tObj)) {
      if (!KNOWN_TURN_KEYS.has(k)) extraTurn[k] = v;
    }

    const rawAssertions = Array.isArray(tObj.structured_assertions)
      ? tObj.structured_assertions
      : [];
    const assertions: VisualAssertionRow[] = rawAssertions.map((a) => {
      const ao = a && typeof a === "object" ? (a as Record<string, unknown>) : {};
      const atypeRaw = String(ao.type ?? "contains");
      const atype: AssertionType =
        atypeRaw === "not_contains" ||
        atypeRaw === "eq" ||
        atypeRaw === "regex" ||
        atypeRaw === "json_key"
          ? atypeRaw
          : "contains";
      const rawVal = ao.value;
      const vType =
        typeof rawVal === "number" ? "number" : typeof rawVal === "boolean" ? "boolean" : "string";
      const extraA: Record<string, unknown> = {};
      for (const [ak, av] of Object.entries(ao)) {
        if (!["type", "field", "key", "value"].includes(ak)) extraA[ak] = av;
      }
      return {
        id: nextLocalId("asrt"),
        type: atype,
        field: String(ao.field ?? ao.key ?? ""),
        valueType: vType,
        value: rawVal === undefined || rawVal === null ? "" : String(rawVal),
        extra: Object.keys(extraA).length > 0 ? extraA : undefined,
      };
    });

    turns.push({
      id: nextLocalId("turn"),
      turn_index: typeof tObj.turn_index === "number" ? tObj.turn_index : i + 1,
      input_type: inType,
      text_input: inType === "text" ? String(inPayload.text ?? "") : "",
      json_input_rows: inType === "json" ? recordToTypedVars(inPayload) : [],
      expected_behavior: String(tObj.expected_behavior ?? ""),
      expected_output_rows: recordToTypedVars(
        tObj.expected_output as Record<string, unknown> | undefined,
      ),
      assertions,
      turn_rule_version_ids: Array.isArray(tObj.rule_version_ids)
        ? tObj.rule_version_ids.map(String)
        : [],
      extra_fields: Object.keys(extraTurn).length > 0 ? extraTurn : undefined,
    });
  }

  const statusRaw = String(obj.lifecycle_status ?? "draft");
  const lifecycle_status: "draft" | "ready" | "archived" =
    statusRaw === "ready" || statusRaw === "archived" ? statusRaw : "draft";

  return {
    draft: {
      external_case_key: String(obj.external_case_key ?? ""),
      title: String(obj.title ?? ""),
      lifecycle_status,
      business_domain: String(obj.business_domain ?? ""),
      persona_id: typeof obj.persona_id === "string" ? obj.persona_id : null,
      fixture_id: typeof obj.fixture_id === "string" ? obj.fixture_id : null,
      variables: recordToTypedVars(obj.variables as Record<string, unknown> | undefined),
      case_expected_rows: recordToTypedVars(
        obj.case_expected as Record<string, unknown> | undefined,
      ),
      case_rule_version_ids: Array.isArray(obj.rule_version_ids)
        ? obj.rule_version_ids.map(String)
        : [],
      turns,
      extra_fields: Object.keys(extraTop).length > 0 ? extraTop : undefined,
    },
    error: null,
  };
}
