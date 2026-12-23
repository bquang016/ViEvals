/**
 * Shared Phase 3.2 No-code First Dataset types, recursive Visual Data Builder model,
 * lossless Form <-> Advanced JSON sync, and deterministic placeholder preview (F02-F05, GUX01-08).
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

export const MAX_VISUAL_DEPTH = 6;
export const MAX_VISUAL_NODES = 250;

export type VisualValueType = "string" | "number" | "boolean" | "null" | "object" | "array";

export interface VisualObjectEntry {
  id: string;
  key: string;
  value: VisualValueNode;
}

export interface VisualArrayItem {
  id: string;
  value: VisualValueNode;
}

export interface VisualValueNode {
  id: string;
  type: VisualValueType;
  stringValue?: string;
  numberValue?: string;
  booleanValue?: boolean;
  objectEntries?: VisualObjectEntry[];
  arrayItems?: VisualArrayItem[];
}

export type AssertionType = "contains" | "not_contains" | "eq" | "regex" | "json_key";

export const ALLOWED_ASSERTION_TYPES: readonly AssertionType[] = [
  "contains",
  "not_contains",
  "eq",
  "regex",
  "json_key",
] as const;

export const ALLOWED_LIFECYCLE_STATUSES = ["draft", "ready", "archived"] as const;
export const ALLOWED_INPUT_TYPES = ["text", "json"] as const;

export interface VisualAssertionRow {
  id: string;
  type: AssertionType;
  field: string;
  hasKeyField?: boolean;
  hasValueField?: boolean;
  valueNode: VisualValueNode;
  extra?: Record<string, unknown>;
}

export interface VisualTurnDraft {
  id: string;
  turn_index: number;
  input_type: "text" | "json";
  text_input: string;
  /** Preserves extra keys on text input_payload if any existed besides 'text'. */
  text_input_extra?: Record<string, unknown>;
  json_input_entries: VisualObjectEntry[];
  expected_behavior: string;
  has_expected_output: boolean;
  expected_output_entries: VisualObjectEntry[];
  assertions: VisualAssertionRow[];
  preconditions_entries: VisualObjectEntry[];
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
  variables: VisualObjectEntry[];
  case_expected_entries: VisualObjectEntry[];
  case_assertions: VisualAssertionRow[];
  case_rule_version_ids: string[];
  turns: VisualTurnDraft[];
  /** Preserves unknown top-level JSON fields on round-trip (GUX04, F02). */
  extra_fields?: Record<string, unknown>;
}

let _uidSeq = 1;
export function nextLocalId(prefix = "node"): string {
  _uidSeq += 1;
  return `${prefix}_${_uidSeq}_${Date.now().toString(36)}`;
}

export function createVisualNode(type: VisualValueType = "string"): VisualValueNode {
  switch (type) {
    case "number":
      return { id: nextLocalId("val"), type: "number", numberValue: "0" };
    case "boolean":
      return { id: nextLocalId("val"), type: "boolean", booleanValue: true };
    case "null":
      return { id: nextLocalId("val"), type: "null" };
    case "object":
      return { id: nextLocalId("val"), type: "object", objectEntries: [] };
    case "array":
      return { id: nextLocalId("val"), type: "array", arrayItems: [] };
    case "string":
    default:
      return { id: nextLocalId("val"), type: "string", stringValue: "" };
  }
}

export function cloneVisualNode(node: VisualValueNode): VisualValueNode {
  return {
    ...node,
    id: nextLocalId("val"),
    objectEntries: node.objectEntries?.map((e) => ({
      id: nextLocalId("entry"),
      key: e.key,
      value: cloneVisualNode(e.value),
    })),
    arrayItems: node.arrayItems?.map((item) => ({
      id: nextLocalId("item"),
      value: cloneVisualNode(item.value),
    })),
  };
}

export function detectVisualType(val: unknown): VisualValueType {
  if (val === null) return "null";
  if (typeof val === "number") return "number";
  if (typeof val === "boolean") return "boolean";
  if (Array.isArray(val)) return "array";
  if (typeof val === "object") return "object";
  return "string";
}

const FORBIDDEN_SPECIAL_KEYS = new Set(["__proto__", "constructor", "prototype"]);

export function unknownToVisualNode(
  val: unknown,
  depth = 0,
  counter: { count: number } = { count: 0 },
): { node: VisualValueNode | null; error: string | null } {
  counter.count += 1;
  if (counter.count > MAX_VISUAL_NODES) {
    return {
      node: null,
      error: `Structured value exceeds maximum visual node limit (${MAX_VISUAL_NODES}).`,
    };
  }
  if (depth > MAX_VISUAL_DEPTH) {
    return {
      node: null,
      error: `Structured value exceeds maximum visual nesting depth (${MAX_VISUAL_DEPTH}).`,
    };
  }
  if (val === null || val === undefined) {
    return { node: { id: nextLocalId("val"), type: "null" }, error: null };
  }
  if (typeof val === "string") {
    return { node: { id: nextLocalId("val"), type: "string", stringValue: val }, error: null };
  }
  if (typeof val === "number") {
    if (!Number.isFinite(val)) {
      return { node: null, error: "Non-finite numbers (NaN/Infinity) are not valid JSON." };
    }
    return {
      node: { id: nextLocalId("val"), type: "number", numberValue: String(val) },
      error: null,
    };
  }
  if (typeof val === "boolean") {
    return { node: { id: nextLocalId("val"), type: "boolean", booleanValue: val }, error: null };
  }
  if (Array.isArray(val)) {
    const items: VisualArrayItem[] = [];
    for (const elem of val) {
      const child = unknownToVisualNode(elem, depth + 1, counter);
      if (child.error || !child.node) return { node: null, error: child.error };
      items.push({ id: nextLocalId("item"), value: child.node });
    }
    return { node: { id: nextLocalId("val"), type: "array", arrayItems: items }, error: null };
  }
  if (typeof val === "object") {
    const entries: VisualObjectEntry[] = [];
    for (const [k, v] of Object.entries(val as Record<string, unknown>)) {
      if (k === "") {
        return {
          node: null,
          error: "Empty string object key \"\" is not supported in visual builder.",
        };
      }
      if (FORBIDDEN_SPECIAL_KEYS.has(k)) {
        return {
          node: null,
          error: `Unsafe special object key "${k}" is not permitted.`,
        };
      }
      const child = unknownToVisualNode(v, depth + 1, counter);
      if (child.error || !child.node) return { node: null, error: child.error };
      entries.push({ id: nextLocalId("entry"), key: k, value: child.node });
    }
    return {
      node: { id: nextLocalId("val"), type: "object", objectEntries: entries },
      error: null,
    };
  }
  return { node: null, error: `Unsupported value type: ${typeof val}` };
}

export function visualNodeToUnknown(
  node: VisualValueNode,
  path = "root",
  depth = 0,
  counter: { count: number } = { count: 0 },
): { value: unknown; error: string | null } {
  counter.count += 1;
  if (counter.count > MAX_VISUAL_NODES) {
    return {
      value: undefined,
      error: `${path}: exceeds maximum node count (${MAX_VISUAL_NODES}).`,
    };
  }
  if (depth > MAX_VISUAL_DEPTH) {
    return {
      value: undefined,
      error: `${path}: exceeds maximum nesting depth (${MAX_VISUAL_DEPTH}).`,
    };
  }
  switch (node.type) {
    case "null":
      return { value: null, error: null };
    case "string":
      return { value: node.stringValue ?? "", error: null };
    case "boolean":
      return { value: Boolean(node.booleanValue), error: null };
    case "number": {
      const raw = (node.numberValue ?? "").trim();
      if (raw === "") {
        return { value: undefined, error: `${path}: number value is required.` };
      }
      const n = Number(raw);
      if (!Number.isFinite(n)) {
        return { value: undefined, error: `${path}: "${raw}" is not a valid number.` };
      }
      return { value: n, error: null };
    }
    case "array": {
      const out: unknown[] = [];
      const items = node.arrayItems ?? [];
      for (let i = 0; i < items.length; i += 1) {
        const res = visualNodeToUnknown(items[i].value, `${path}[${i}]`, depth + 1, counter);
        if (res.error) return res;
        out.push(res.value);
      }
      return { value: out, error: null };
    }
    case "object": {
      const out: Record<string, unknown> = {};
      const seen = new Set<string>();
      const entries = node.objectEntries ?? [];
      for (let i = 0; i < entries.length; i += 1) {
        const entry = entries[i];
        const k = entry.key;
        if (k === "") {
          return {
            value: undefined,
            error: `${path}: empty key at field #${i + 1} is not allowed.`,
          };
        }
        if (FORBIDDEN_SPECIAL_KEYS.has(k)) {
          return {
            value: undefined,
            error: `${path}: unsafe special key "${k}" is not permitted.`,
          };
        }
        if (seen.has(k)) {
          return {
            value: undefined,
            error: `${path}: duplicate key "${k}".`,
          };
        }
        seen.add(k);
        const res = visualNodeToUnknown(entry.value, `${path}.${k}`, depth + 1, counter);
        if (res.error) return res;
        Object.defineProperty(out, k, {
          value: res.value,
          enumerable: true,
          writable: true,
          configurable: true,
        });
      }
      return { value: out, error: null };
    }
    default:
      return { value: undefined, error: `${path}: unknown value type.` };
  }
}

export function recordToObjectEntries(
  obj: Record<string, unknown> | null | undefined,
): { entries: VisualObjectEntry[]; error: string | null } {
  if (!obj || typeof obj !== "object" || Array.isArray(obj)) {
    return { entries: [], error: null };
  }
  const counter = { count: 0 };
  const entries: VisualObjectEntry[] = [];
  for (const [k, v] of Object.entries(obj)) {
    if (k === "") {
      return { entries: [], error: 'Empty string object key "" is not supported.' };
    }
    if (FORBIDDEN_SPECIAL_KEYS.has(k)) {
      return { entries: [], error: `Unsafe special object key "${k}" is not permitted.` };
    }
    const res = unknownToVisualNode(v, 1, counter);
    if (res.error || !res.node) {
      return { entries: [], error: `${k}: ${res.error ?? "conversion failed"}` };
    }
    entries.push({ id: nextLocalId("entry"), key: k, value: res.node });
  }
  return { entries, error: null };
}

export function objectEntriesToRecord(
  entries: VisualObjectEntry[],
  path = "object",
): { record: Record<string, unknown>; error: string | null } {
  const res = visualNodeToUnknown(
    { id: "tmp", type: "object", objectEntries: entries },
    path,
    0,
    { count: 0 },
  );
  if (res.error) return { record: {}, error: res.error };
  return { record: (res.value as Record<string, unknown>) ?? {}, error: null };
}

export function createEmptyAssertion(): VisualAssertionRow {
  return {
    id: nextLocalId("asrt"),
    type: "contains",
    field: "",
    hasKeyField: false,
    hasValueField: true,
    valueNode: createVisualNode("string"),
  };
}

export function createEmptyTurn(turnIndex: number): VisualTurnDraft {
  return {
    id: nextLocalId("turn"),
    turn_index: turnIndex,
    input_type: "text",
    text_input: "",
    json_input_entries: [],
    expected_behavior: "",
    has_expected_output: false,
    expected_output_entries: [],
    assertions: [],
    preconditions_entries: [],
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
    case_expected_entries: [],
    case_assertions: [],
    case_rule_version_ids: [],
    turns: [createEmptyTurn(1)],
  };
}

function parseAssertionArray(
  rawList: unknown,
  path: string,
): { rows: VisualAssertionRow[]; error: string | null } {
  if (rawList === undefined || rawList === null) return { rows: [], error: null };
  if (!Array.isArray(rawList)) {
    return { rows: [], error: `${path} must be an array of assertion objects.` };
  }
  const rows: VisualAssertionRow[] = [];
  for (let i = 0; i < rawList.length; i += 1) {
    const item = rawList[i];
    if (!item || typeof item !== "object" || Array.isArray(item)) {
      return { rows: [], error: `${path}[${i}] must be a JSON object.` };
    }
    const ao = item as Record<string, unknown>;
    const rawType = ao.type;
    if (
      typeof rawType !== "string" ||
      !(ALLOWED_ASSERTION_TYPES as readonly string[]).includes(rawType)
    ) {
      return {
        rows: [],
        error: `${path}[${i}].type "${String(rawType)}" is unsupported. Allowed: ${ALLOWED_ASSERTION_TYPES.join(", ")}.`,
      };
    }
    const atype = rawType as AssertionType;
    const hasKey = Object.prototype.hasOwnProperty.call(ao, "key");
    const hasField = Object.prototype.hasOwnProperty.call(ao, "field");
    const hasValue = Object.prototype.hasOwnProperty.call(ao, "value");
    const fieldName = hasField
      ? String(ao.field ?? "")
      : hasKey
        ? String(ao.key ?? "")
        : "";
    const valRes = hasValue
      ? unknownToVisualNode(ao.value, 0, { count: 0 })
      : { node: createVisualNode("string"), error: null };
    if (valRes.error || !valRes.node) {
      return { rows: [], error: `${path}[${i}].value: ${valRes.error ?? "invalid value"}` };
    }
    const extraA: Record<string, unknown> = {};
    for (const [ak, av] of Object.entries(ao)) {
      if (!["type", "field", "key", "value"].includes(ak)) {
        extraA[ak] = av;
      } else if (ak === "key" && hasField) {
        extraA.key = av;
      }
    }
    rows.push({
      id: nextLocalId("asrt"),
      type: atype,
      field: fieldName,
      hasKeyField: hasKey && !hasField,
      hasValueField: hasValue || atype !== "json_key",
      valueNode: valRes.node,
      extra: Object.keys(extraA).length > 0 ? extraA : undefined,
    });
  }
  return { rows, error: null };
}

function serializeAssertionArray(
  rows: VisualAssertionRow[],
  path: string,
): { assertions: Record<string, unknown>[]; error: string | null } {
  const out: Record<string, unknown>[] = [];
  for (let i = 0; i < rows.length; i += 1) {
    const a = rows[i];
    const base: Record<string, unknown> = { ...(a.extra ?? {}), type: a.type };
    if (a.type === "json_key" && (a.hasKeyField || !a.hasValueField)) {
      const keyVal = a.field.trim() || (a.valueNode.type === "string" ? (a.valueNode.stringValue ?? "") : "");
      if (keyVal) base.key = keyVal;
      if (a.hasValueField && a.valueNode) {
        const valRes = visualNodeToUnknown(a.valueNode, `${path}[${i}].value`);
        if (valRes.error) return { assertions: [], error: valRes.error };
        base.value = valRes.value;
      }
    } else {
      if (a.field.trim()) {
        if (a.hasKeyField) base.key = a.field.trim();
        else base.field = a.field.trim();
      }
      const valRes = visualNodeToUnknown(a.valueNode, `${path}[${i}].value`);
      if (valRes.error) return { assertions: [], error: valRes.error };
      base.value = valRes.value;
    }
    out.push(base);
  }
  return { assertions: out, error: null };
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
 * Convert VisualCaseDraft -> API/JSON object losslessly (preserving null, nested types, preconditions, extra_fields).
 */
export function caseDraftToPayload(
  draft: VisualCaseDraft,
  options?: { allowIncompleteRequired?: boolean },
): {
  payload: Record<string, unknown> | null;
  error: string | null;
} {
  const allowIncomplete = Boolean(options?.allowIncompleteRequired);
  if (!allowIncomplete && !draft.external_case_key.trim()) {
    return { payload: null, error: "Case Key is required." };
  }
  if (!allowIncomplete && !draft.title.trim()) {
    return { payload: null, error: "Title is required." };
  }
  if (draft.turns.length === 0) {
    return { payload: null, error: "At least one turn is required." };
  }

  const varsRes = objectEntriesToRecord(draft.variables, "variables");
  if (varsRes.error) return { payload: null, error: varsRes.error };

  const caseExpRes = objectEntriesToRecord(draft.case_expected_entries, "case_expected");
  if (caseExpRes.error) return { payload: null, error: caseExpRes.error };

  const caseExpectedObj: Record<string, unknown> = { ...caseExpRes.record };
  if (draft.case_assertions.length > 0) {
    const caRes = serializeAssertionArray(draft.case_assertions, "case_expected.assertions");
    if (caRes.error) return { payload: null, error: caRes.error };
    caseExpectedObj.assertions = caRes.assertions;
  }

  const turnsPayload: Record<string, unknown>[] = [];
  const seenTurnIndices = new Set<number>();

  for (let i = 0; i < draft.turns.length; i += 1) {
    const t = draft.turns[i];
    const tIdx = Number.isInteger(t.turn_index) && t.turn_index >= 1 ? t.turn_index : i + 1;
    if (seenTurnIndices.has(tIdx)) {
      return { payload: null, error: `Duplicate turn_index ${tIdx}.` };
    }
    seenTurnIndices.add(tIdx);

    let inputPayload: Record<string, unknown>;
    if (t.input_type === "text") {
      if (!allowIncomplete && !t.text_input.trim()) {
        return { payload: null, error: `Turn #${tIdx} text input is required.` };
      }
      inputPayload = { ...(t.text_input_extra ?? {}), text: t.text_input };
    } else {
      const jsonInRes = objectEntriesToRecord(t.json_input_entries, `turns[${i}].input_payload`);
      if (jsonInRes.error) return { payload: null, error: jsonInRes.error };
      inputPayload = jsonInRes.record;
    }

    let expectedOutput: Record<string, unknown> | null = null;
    if (t.has_expected_output || t.expected_output_entries.length > 0) {
      const expOutRes = objectEntriesToRecord(
        t.expected_output_entries,
        `turns[${i}].expected_output`,
      );
      if (expOutRes.error) return { payload: null, error: expOutRes.error };
      expectedOutput = expOutRes.record;
    }

    const precondRes = objectEntriesToRecord(t.preconditions_entries, `turns[${i}].preconditions`);
    if (precondRes.error) return { payload: null, error: precondRes.error };

    const asrtRes = serializeAssertionArray(t.assertions, `turns[${i}].structured_assertions`);
    if (asrtRes.error) return { payload: null, error: asrtRes.error };

    const turnObj: Record<string, unknown> = {
      ...(t.extra_fields ?? {}),
      turn_index: tIdx,
      input_type: t.input_type,
      input_payload: inputPayload,
      expected_behavior: t.expected_behavior,
      expected_output: expectedOutput,
      structured_assertions: asrtRes.assertions,
      preconditions: precondRes.record,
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
    case_expected: caseExpectedObj,
    rule_version_ids: draft.case_rule_version_ids,
    turns: turnsPayload,
  };
  return { payload, error: null };
}

/**
 * Parse raw JSON string -> VisualCaseDraft strictly and losslessly (F02 / IA31-02).
 * Blocks conversion with actionable feedback if invalid or unrepresentable; never coerces silently.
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

  // Validate lifecycle_status strictly if present
  let lifecycleStatus: "draft" | "ready" | "archived" = "draft";
  if (obj.lifecycle_status !== undefined) {
    if (
      typeof obj.lifecycle_status !== "string" ||
      !(ALLOWED_LIFECYCLE_STATUSES as readonly string[]).includes(obj.lifecycle_status)
    ) {
      return {
        draft: null,
        error: `Invalid lifecycle_status "${String(obj.lifecycle_status)}". Must be draft, ready, or archived.`,
      };
    }
    lifecycleStatus = obj.lifecycle_status as "draft" | "ready" | "archived";
  }

  if (obj.persona_id !== undefined && obj.persona_id !== null && typeof obj.persona_id !== "string") {
    return { draft: null, error: "persona_id must be a string or null." };
  }
  if (obj.fixture_id !== undefined && obj.fixture_id !== null && typeof obj.fixture_id !== "string") {
    return { draft: null, error: "fixture_id must be a string or null." };
  }
  if (obj.variables !== undefined && (obj.variables === null || typeof obj.variables !== "object" || Array.isArray(obj.variables))) {
    return { draft: null, error: "variables must be a JSON object." };
  }
  if (obj.case_expected !== undefined && (obj.case_expected === null || typeof obj.case_expected !== "object" || Array.isArray(obj.case_expected))) {
    return { draft: null, error: "case_expected must be a JSON object." };
  }
  if (obj.rule_version_ids !== undefined && !Array.isArray(obj.rule_version_ids)) {
    return { draft: null, error: "rule_version_ids must be an array of strings." };
  }

  const rawTurns = obj.turns;
  if (!Array.isArray(rawTurns) || rawTurns.length === 0) {
    return { draft: null, error: "JSON must include a non-empty 'turns' array." };
  }

  const varsRes = recordToObjectEntries(obj.variables as Record<string, unknown> | undefined);
  if (varsRes.error) return { draft: null, error: `variables.${varsRes.error}` };

  // Separate case_expected.assertions (if valid visual assertions) from remaining case_expected keys
  const rawCaseExp = (obj.case_expected as Record<string, unknown> | undefined) ?? {};
  let caseAssertions: VisualAssertionRow[] = [];
  const remainingCaseExp: Record<string, unknown> = {};
  for (const [k, v] of Object.entries(rawCaseExp)) {
    if (k === "assertions" && Array.isArray(v)) {
      const caRes = parseAssertionArray(v, "case_expected.assertions");
      if (!caRes.error) {
        caseAssertions = caRes.rows;
        continue;
      }
    }
    remainingCaseExp[k] = v;
  }
  const caseExpRes = recordToObjectEntries(remainingCaseExp);
  if (caseExpRes.error) return { draft: null, error: `case_expected.${caseExpRes.error}` };

  const extraTop: Record<string, unknown> = {};
  for (const [k, v] of Object.entries(obj)) {
    if (!KNOWN_CASE_KEYS.has(k)) extraTop[k] = v;
  }

  const turns: VisualTurnDraft[] = [];
  const seenTurnIndices = new Set<number>();

  for (let i = 0; i < rawTurns.length; i += 1) {
    const rawT = rawTurns[i];
    if (!rawT || typeof rawT !== "object" || Array.isArray(rawT)) {
      return { draft: null, error: `turns[${i}] must be a JSON object.` };
    }
    const tObj = rawT as Record<string, unknown>;

    // Validate turn_index strictly
    let turnIndex = i + 1;
    if (tObj.turn_index !== undefined) {
      if (
        typeof tObj.turn_index !== "number" ||
        !Number.isInteger(tObj.turn_index) ||
        tObj.turn_index < 1
      ) {
        return { draft: null, error: `turns[${i}].turn_index must be a positive integer.` };
      }
      turnIndex = tObj.turn_index;
    }
    if (seenTurnIndices.has(turnIndex)) {
      return { draft: null, error: `Duplicate turn_index ${turnIndex} in turns.` };
    }
    seenTurnIndices.add(turnIndex);

    // Validate input_type strictly
    let inType: "text" | "json" = "text";
    if (tObj.input_type !== undefined) {
      if (
        typeof tObj.input_type !== "string" ||
        !(ALLOWED_INPUT_TYPES as readonly string[]).includes(tObj.input_type)
      ) {
        return {
          draft: null,
          error: `turns[${i}].input_type "${String(tObj.input_type)}" is invalid. Must be "text" or "json".`,
        };
      }
      inType = tObj.input_type as "text" | "json";
    }

    if (
      tObj.input_payload !== undefined &&
      (tObj.input_payload === null ||
        typeof tObj.input_payload !== "object" ||
        Array.isArray(tObj.input_payload))
    ) {
      return { draft: null, error: `turns[${i}].input_payload must be a JSON object.` };
    }
    const inPayload = (tObj.input_payload as Record<string, unknown> | undefined) ?? {};

    let textInput = "";
    let textInputExtra: Record<string, unknown> | undefined;
    let jsonInputEntries: VisualObjectEntry[] = [];
    if (inType === "text") {
      if (inPayload.text !== undefined && typeof inPayload.text !== "string") {
        return { draft: null, error: `turns[${i}].input_payload.text must be a string.` };
      }
      textInput = typeof inPayload.text === "string" ? inPayload.text : "";
      const extraIn: Record<string, unknown> = {};
      for (const [ik, iv] of Object.entries(inPayload)) {
        if (ik !== "text") extraIn[ik] = iv;
      }
      if (Object.keys(extraIn).length > 0) textInputExtra = extraIn;
    } else {
      const jRes = recordToObjectEntries(inPayload);
      if (jRes.error) return { draft: null, error: `turns[${i}].input_payload.${jRes.error}` };
      jsonInputEntries = jRes.entries;
    }

    const hasExpectedOutput = tObj.expected_output !== undefined && tObj.expected_output !== null;
    if (
      hasExpectedOutput &&
      (typeof tObj.expected_output !== "object" || Array.isArray(tObj.expected_output))
    ) {
      return { draft: null, error: `turns[${i}].expected_output must be a JSON object or null.` };
    }
    const expOutRes = hasExpectedOutput
      ? recordToObjectEntries(tObj.expected_output as Record<string, unknown>)
      : { entries: [], error: null };
    if (expOutRes.error) {
      return { draft: null, error: `turns[${i}].expected_output.${expOutRes.error}` };
    }

    if (
      tObj.preconditions !== undefined &&
      (tObj.preconditions === null ||
        typeof tObj.preconditions !== "object" ||
        Array.isArray(tObj.preconditions))
    ) {
      return { draft: null, error: `turns[${i}].preconditions must be a JSON object.` };
    }
    const preRes = recordToObjectEntries(
      tObj.preconditions as Record<string, unknown> | undefined,
    );
    if (preRes.error) return { draft: null, error: `turns[${i}].preconditions.${preRes.error}` };

    const asrtRes = parseAssertionArray(
      tObj.structured_assertions,
      `turns[${i}].structured_assertions`,
    );
    if (asrtRes.error) return { draft: null, error: asrtRes.error };

    if (tObj.rule_version_ids !== undefined && !Array.isArray(tObj.rule_version_ids)) {
      return { draft: null, error: `turns[${i}].rule_version_ids must be an array.` };
    }

    const extraTurn: Record<string, unknown> = {};
    for (const [k, v] of Object.entries(tObj)) {
      if (!KNOWN_TURN_KEYS.has(k)) extraTurn[k] = v;
    }

    turns.push({
      id: nextLocalId("turn"),
      turn_index: turnIndex,
      input_type: inType,
      text_input: textInput,
      text_input_extra: textInputExtra,
      json_input_entries: jsonInputEntries,
      expected_behavior: typeof tObj.expected_behavior === "string" ? tObj.expected_behavior : "",
      has_expected_output: hasExpectedOutput,
      expected_output_entries: expOutRes.entries,
      assertions: asrtRes.rows,
      preconditions_entries: preRes.entries,
      turn_rule_version_ids: Array.isArray(tObj.rule_version_ids)
        ? tObj.rule_version_ids.map(String)
        : [],
      extra_fields: Object.keys(extraTurn).length > 0 ? extraTurn : undefined,
    });
  }

  return {
    draft: {
      external_case_key: typeof obj.external_case_key === "string" ? obj.external_case_key : "",
      title: typeof obj.title === "string" ? obj.title : "",
      lifecycle_status: lifecycleStatus,
      business_domain: typeof obj.business_domain === "string" ? obj.business_domain : "",
      persona_id: typeof obj.persona_id === "string" ? obj.persona_id : null,
      fixture_id: typeof obj.fixture_id === "string" ? obj.fixture_id : null,
      variables: varsRes.entries,
      case_expected_entries: caseExpRes.entries,
      case_assertions: caseAssertions,
      case_rule_version_ids: Array.isArray(obj.rule_version_ids)
        ? obj.rule_version_ids.map(String)
        : [],
      turns,
      extra_fields: Object.keys(extraTop).length > 0 ? extraTop : undefined,
    },
    error: null,
  };
}

/**
 * Hydrate a saved TestCaseResponse from the API into a full VisualCaseDraft for editing (F04).
 */
export function caseResponseToDraft(tc: TestCaseResponse): VisualCaseDraft {
  const payload = {
    external_case_key: tc.external_case_key,
    title: tc.title,
    lifecycle_status: tc.lifecycle_status,
    business_domain: tc.business_domain,
    persona_id: tc.persona_id ?? null,
    fixture_id: tc.fixture_id ?? null,
    variables: tc.variables ?? {},
    case_expected: tc.case_expected ?? {},
    rule_version_ids: tc.rule_version_ids ?? [],
    turns: (tc.turns ?? []).map((t) => ({
      turn_index: t.turn_index,
      input_type: t.input_type,
      input_payload: t.input_payload ?? {},
      expected_behavior: t.expected_behavior ?? "",
      expected_output: t.expected_output ?? null,
      structured_assertions: t.structured_assertions ?? [],
      preconditions: t.preconditions ?? {},
      rule_version_ids: t.rule_version_ids ?? [],
    })),
  };
  const { draft } = jsonToCaseDraft(JSON.stringify(payload));
  return draft ?? createEmptyCaseDraft(tc.external_case_key);
}

// --- Client-side deterministic placeholder resolution preview (F05 / IA31-05) ---

export interface PlaceholderOption {
  scope: "dataset" | "case" | "persona" | "fixture";
  key: string;
  token: string;
  previewValue: string;
}

export interface LocalResolutionPreview {
  resolvedText: string;
  missing: string[];
  typeErrors: string[];
  cycleErrors: string[];
}

const PLACEHOLDER_RE = /\{\{\s*([a-zA-Z_][a-zA-Z0-9_.-]*)\s*\}\}/g;
const MAX_LOCAL_RES_DEPTH = 8;

function lookupInContext(ctx: Record<string, unknown>, key: string): { found: boolean; val: unknown } {
  if (Object.prototype.hasOwnProperty.call(ctx, key)) {
    return { found: true, val: ctx[key] };
  }
  const parts = key.split(".");
  if (parts.length > 1) {
    const headTwo = `${parts[0]}.${parts[1]}`;
    if (Object.prototype.hasOwnProperty.call(ctx, headTwo)) {
      let cur: unknown = ctx[headTwo];
      for (let i = 2; i < parts.length; i += 1) {
        if (cur !== null && typeof cur === "object" && !Array.isArray(cur) && parts[i] in cur) {
          cur = (cur as Record<string, unknown>)[parts[i]];
        } else {
          return { found: false, val: undefined };
        }
      }
      return { found: true, val: cur };
    }
    if (Object.prototype.hasOwnProperty.call(ctx, parts[0])) {
      let cur: unknown = ctx[parts[0]];
      for (let i = 1; i < parts.length; i += 1) {
        if (cur !== null && typeof cur === "object" && !Array.isArray(cur) && parts[i] in cur) {
          cur = (cur as Record<string, unknown>)[parts[i]];
        } else {
          return { found: false, val: undefined };
        }
      }
      return { found: true, val: cur };
    }
  }
  return { found: false, val: undefined };
}

export function resolveLocalPlaceholders(
  rawText: string,
  sources: {
    dataset?: Record<string, unknown>;
    caseVars?: Record<string, unknown>;
    persona?: Record<string, unknown>;
    fixture?: Record<string, unknown>;
  },
): LocalResolutionPreview {
  // Precedence: case > dataset > persona > fixture (matches backend core/dataset_variables.py)
  const ctx: Record<string, unknown> = {};
  const ordered: Array<[string, Record<string, unknown> | undefined]> = [
    ["fixture", sources.fixture],
    ["persona", sources.persona],
    ["dataset", sources.dataset],
    ["case", sources.caseVars],
  ];
  for (const [ns, map] of ordered) {
    if (!map) continue;
    for (const [k, v] of Object.entries(map)) {
      if (!k) continue;
      ctx[k] = v;
      ctx[`${ns}.${k}`] = v;
    }
  }

  const missing = new Set<string>();
  const typeErrors: string[] = [];
  const cycleErrors: string[] = [];

  const resolveStr = (input: string, visiting: Set<string>, depth: number): string => {
    if (depth > MAX_LOCAL_RES_DEPTH) {
      cycleErrors.push(`Maximum resolution depth (${MAX_LOCAL_RES_DEPTH}) exceeded.`);
      return input;
    }
    return input.replace(PLACEHOLDER_RE, (full, varName: string) => {
      if (visiting.has(varName)) {
        cycleErrors.push(`Cyclic variable reference: ${varName}`);
        return full;
      }
      const { found, val } = lookupInContext(ctx, varName);
      if (!found) {
        missing.add(varName);
        return full;
      }
      if (val === null) return "";
      if (typeof val === "string") {
        if (PLACEHOLDER_RE.test(val)) {
          PLACEHOLDER_RE.lastIndex = 0;
          const nextVisiting = new Set(visiting);
          nextVisiting.add(varName);
          return resolveStr(val, nextVisiting, depth + 1);
        }
        return val;
      }
      if (typeof val === "number" || typeof val === "boolean") {
        return String(val);
      }
      typeErrors.push(`"${varName}" is a non-scalar (${Array.isArray(val) ? "array" : "object"}) and cannot be embedded inline.`);
      return full;
    });
  };

  const resolvedText = resolveStr(rawText, new Set<string>(), 0);
  return {
    resolvedText,
    missing: Array.from(missing).sort(),
    typeErrors,
    cycleErrors,
  };
}

export function buildPlaceholderOptions(sources: {
  dataset?: Record<string, unknown>;
  caseVars?: Record<string, unknown>;
  persona?: Record<string, unknown>;
  fixture?: Record<string, unknown>;
}): PlaceholderOption[] {
  const options: PlaceholderOption[] = [];
  const addScope = (
    scope: PlaceholderOption["scope"],
    obj: Record<string, unknown> | undefined,
    prefix = "",
  ) => {
    if (!obj) return;
    for (const [k, v] of Object.entries(obj)) {
      if (!k) continue;
      const fullKey = prefix ? `${prefix}.${k}` : k;
      const token = `${scope}.${fullKey}`;
      const previewValue =
        v === null
          ? "null"
          : typeof v === "object"
            ? JSON.stringify(v)
            : String(v);
      options.push({ scope, key: fullKey, token, previewValue });
      if (v !== null && typeof v === "object" && !Array.isArray(v)) {
        addScope(scope, v as Record<string, unknown>, fullKey);
      }
    }
  };
  addScope("dataset", sources.dataset);
  addScope("case", sources.caseVars);
  addScope("persona", sources.persona);
  addScope("fixture", sources.fixture);
  return options;
}
