import { fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { describe, expect, it, vi } from "vitest";
import { CaseBuilderModal } from "../components/datasets/CaseBuilderModal";
import {
  caseDraftToPayload,
  createEmptyCaseDraft,
  createEmptyTurn,
  jsonToCaseDraft,
  objectEntriesToRecord,
  recordToObjectEntries,
  resolveLocalPlaceholders,
  type TestCaseResponse,
} from "../components/datasets/types";
import { VariableBuilder } from "../components/datasets/VariableBuilder";

describe("Phase 3.2 F02 (IA31-02): Lossless Form <-> Advanced JSON Sync", () => {
  it("preserves null, nested objects/arrays, typed assertions, preconditions, and unknown fields losslessly", () => {
    const original = {
      external_case_key: "IA31-02-TC",
      title: "Lossless round-trip case",
      lifecycle_status: "ready",
      business_domain: "checkout",
      persona_id: null,
      fixture_id: null,
      variables: {
        optional: null,
        currency: "VND",
        amount: 50000,
        vip: true,
        nested: { region: "vn", retries: 2, empty: null, tags: ["a", 1, false, null] },
      },
      case_expected: {
        policy: "strict",
        note: null,
        assertions: [
          { type: "eq", field: "decision", value: { ok: true, codes: [200, null] } },
        ],
      },
      rule_version_ids: ["rule-v1"],
      custom_metadata: { owner: "qa_team", priority: 1 },
      turns: [
        {
          turn_index: 1,
          input_type: "json",
          input_payload: { field: null, nested: { items: [{ id: 1, active: true }] } },
          expected_behavior: "Return structured response",
          expected_output: { result: null, ok: true },
          structured_assertions: [
            { type: "eq", field: "payload", value: { ok: true } },
            { type: "contains", field: "tags", value: [1, "x", null] },
            { type: "json_key", key: "result" },
          ],
          preconditions: { auth: true, token: null },
          rule_version_ids: ["turn-rule-v1"],
          extra_turn_meta: { trace: "abc" },
        },
      ],
    };

    const parsed = jsonToCaseDraft(JSON.stringify(original));
    expect(parsed.error).toBeNull();
    expect(parsed.draft).not.toBeNull();

    const serialized = caseDraftToPayload(parsed.draft!);
    expect(serialized.error).toBeNull();
    expect(serialized.payload).toEqual(original);
  });

  it("rejects invalid JSON, unsupported assertion types, invalid enums, duplicate turn_index, and duplicate keys", () => {
    expect(jsonToCaseDraft("{ invalid json").draft).toBeNull();

    const badStatus = jsonToCaseDraft(
      JSON.stringify({
        external_case_key: "C1",
        title: "Bad status",
        lifecycle_status: "unknown_state",
        turns: [{ turn_index: 1, input_type: "text", input_payload: { text: "hi" } }],
      }),
    );
    expect(badStatus.draft).toBeNull();
    expect(badStatus.error).toMatch(/Invalid lifecycle_status/);

    const badAssertion = jsonToCaseDraft(
      JSON.stringify({
        external_case_key: "C1",
        title: "Bad assertion",
        lifecycle_status: "draft",
        turns: [
          {
            turn_index: 1,
            input_type: "text",
            input_payload: { text: "hi" },
            structured_assertions: [{ type: "custom_unsupported_op", value: "x" }],
          },
        ],
      }),
    );
    expect(badAssertion.draft).toBeNull();
    expect(badAssertion.error).toMatch(/unsupported/);

    const dupTurn = jsonToCaseDraft(
      JSON.stringify({
        external_case_key: "C1",
        title: "Dup turn",
        turns: [
          { turn_index: 1, input_type: "text", input_payload: { text: "a" } },
          { turn_index: 1, input_type: "text", input_payload: { text: "b" } },
        ],
      }),
    );
    expect(dupTurn.draft).toBeNull();
    expect(dupTurn.error).toMatch(/Duplicate turn_index/);

    const entries = recordToObjectEntries({ a: 1 }).entries;
    const dupEntries = [...entries, { ...entries[0], id: "dup_id" }];
    const dupRes = objectEntriesToRecord(dupEntries, "variables");
    expect(dupRes.error).toMatch(/duplicate key/i);
  });

  it("supports >= 10 ordered turns round-trip without losing data", () => {
    const draft = createEmptyCaseDraft("TC-10-TURNS");
    draft.title = "Ten-turn conversation";
    draft.turns = Array.from({ length: 10 }, (_, idx) => ({
      ...createEmptyTurn(idx + 1),
      text_input: `Turn message #${idx + 1}`,
      expected_behavior: `Expected #${idx + 1}`,
    }));
    const { payload, error } = caseDraftToPayload(draft);
    expect(error).toBeNull();
    expect((payload?.turns as unknown[]).length).toBe(10);

    const back = jsonToCaseDraft(JSON.stringify(payload));
    expect(back.error).toBeNull();
    expect(back.draft?.turns.length).toBe(10);
  });

  it("T03 (IA32-02): preserves exact JSON object keys including trailing/leading whitespace and rejects unsafe special keys", () => {
    const original = {
      external_case_key: "IA32-02-KEYS",
      title: "Exact key preservation",
      lifecycle_status: "ready",
      business_domain: "qa",
      persona_id: null,
      fixture_id: null,
      variables: {
        "account id ": "ACC-TRAILING",
        "account id": "ACC-EXACT",
        nested: { "label ": "Nested trailing", "  padded": null },
      },
      case_expected: {},
      rule_version_ids: [],
      turns: [
        {
          turn_index: 1,
          input_type: "json",
          input_payload: { "account id ": 123, meta: { "label ": true } },
          expected_behavior: "Keep exact keys",
          expected_output: { "result ": null },
          structured_assertions: [{ type: "eq", field: "meta", value: { "label ": "ok" } }],
          preconditions: {},
          rule_version_ids: [],
        },
      ],
    };

    const parsed = jsonToCaseDraft(JSON.stringify(original));
    expect(parsed.error).toBeNull();
    const reserialized = caseDraftToPayload(parsed.draft!);
    expect(reserialized.error).toBeNull();
    expect(reserialized.payload).toEqual(original);

    // Duplicate exact key with whitespace must fail
    const entries = recordToObjectEntries({ "account id ": "A" }).entries;
    const dup = objectEntriesToRecord([...entries, { ...entries[0], id: "dup_ws" }], "vars");
    expect(dup.error).toMatch(/duplicate key/i);

    // Empty key and unsafe special keys (__proto__, constructor, prototype) must be rejected explicitly
    const emptyKeyRes = jsonToCaseDraft(
      JSON.stringify({ ...original, variables: { "": "bad" } }),
    );
    expect(emptyKeyRes.draft).toBeNull();
    expect(emptyKeyRes.error).toMatch(/Empty string object key/i);

    const protoKeyRes = recordToObjectEntries({ constructor: "bad" });
    expect(protoKeyRes.error).toMatch(/Unsafe special object key/i);
  });
});

describe("Phase 3.2 F02-F05 UI Synchronization, Recursive Visual Builder, Edit Case & Placeholders", () => {
  it("blocks switching away from invalid Advanced JSON, preserves draft text, and prevents stale submit", () => {
    const onSubmitCreate = vi.fn();
    render(
      <CaseBuilderModal
        open={true}
        onOpenChange={() => {}}
        locale="en"
        personas={[]}
        fixtures={[]}
        rules={[]}
        datasetDefaultPersonaId={null}
        datasetVariables={{ order_id: "ORD-1" }}
        onSubmitCreate={onSubmitCreate}
      />,
    );

    fireEvent.click(screen.getByTestId("case-mode-json"));
    const jsonBox = screen.getByTestId("case-advanced-json-input") as HTMLTextAreaElement;
    fireEvent.change(jsonBox, { target: { value: "{ broken json" } });

    expect(screen.getByTestId("case-builder-error").textContent).toMatch(/Invalid JSON syntax/);

    // Attempt to switch back to No-code -> MUST be blocked and preserve broken text
    fireEvent.click(screen.getByTestId("case-mode-nocode"));
    expect((screen.getByTestId("case-advanced-json-input") as HTMLTextAreaElement).value).toBe(
      "{ broken json",
    );

    // Attempt to submit -> MUST NOT call onSubmitCreate with stale valid data
    fireEvent.click(screen.getByTestId("submit-create-case"));
    expect(onSubmitCreate).not.toHaveBeenCalled();
  });

  it("builds nested Object/Array/Null visually in VariableBuilder and reports JSON invalidity", () => {
    let latestEntries = recordToObjectEntries({}).entries;
    const onValidityChange = vi.fn();
    function Harness() {
      const [entries, setEntries] = useState(latestEntries);
      return (
        <VariableBuilder
          label="Variables"
          entries={entries}
          onChange={(next) => {
            latestEntries = next;
            setEntries(next);
          }}
          onValidityChange={onValidityChange}
          addButtonTestId="add-var"
          testIdPrefix="vb"
        />
      );
    }
    render(<Harness />);

    // Add root field #0: optional = null
    fireEvent.click(screen.getByTestId("add-var"));
    fireEvent.change(screen.getByTestId("vb-row-0-key"), { target: { value: "optional" } });
    fireEvent.change(screen.getByTestId("vb-row-0-type"), { target: { value: "null" } });

    // Add root field #1: nested = { items: [1, true] }
    fireEvent.click(screen.getByTestId("add-var"));
    fireEvent.change(screen.getByTestId("vb-row-1-key"), { target: { value: "nested" } });
    fireEvent.change(screen.getByTestId("vb-row-1-type"), { target: { value: "object" } });
    fireEvent.click(screen.getByTestId("vb-row-1-add-nested-field"));
    fireEvent.change(screen.getByTestId("vb-row-1-obj-0-key"), { target: { value: "items" } });
    fireEvent.change(screen.getByTestId("vb-row-1-obj-0-type"), { target: { value: "array" } });
    fireEvent.click(screen.getByTestId("vb-row-1-obj-0-add-array-item"));
    fireEvent.change(screen.getByTestId("vb-row-1-obj-0-arr-0-type"), {
      target: { value: "number" },
    });
    fireEvent.change(screen.getByTestId("vb-row-1-obj-0-arr-0-value"), {
      target: { value: "42" },
    });

    const serialized = objectEntriesToRecord(latestEntries, "vars");
    expect(serialized.error).toBeNull();
    expect(serialized.record).toEqual({ optional: null, nested: { items: [42] } });

    // Switch to JSON mode and enter invalid JSON -> onValidityChange(false)
    fireEvent.click(screen.getByTestId("vb-json-toggle"));
    fireEvent.change(screen.getByTestId("vb-raw-json"), { target: { value: "{bad" } });
    expect(onValidityChange).toHaveBeenCalledWith(false, expect.stringMatching(/Invalid JSON/));
  });

  it("loads an existing 10-turn saved case in Edit mode, inserts scoped placeholder, and submits atomic update", () => {
    const onSubmitEdit = vi.fn();
    const savedCase: TestCaseResponse = {
      id: "case-123",
      dataset_version_id: "ver-1",
      external_case_key: "TC-SAVED-10",
      title: "Saved 10-turn Case",
      lifecycle_status: "ready",
      business_domain: "order",
      persona_id: null,
      fixture_id: null,
      variables: { optional: null },
      case_expected: {},
      rule_version_ids: [],
      input_fingerprint: "fp123",
      is_exact_duplicate: false,
      turns: Array.from({ length: 10 }, (_, i) => ({
        id: `t-${i + 1}`,
        test_case_id: "case-123",
        turn_index: i + 1,
        input_type: "text",
        input_payload: { text: `Saved turn ${i + 1}` },
        expected_behavior: `Expect ${i + 1}`,
        expected_output: null,
        structured_assertions: [],
        preconditions: {},
        rule_version_ids: [],
        created_at: "2026-12-23T00:00:00Z",
        updated_at: "2026-12-23T00:00:00Z",
      })),
      created_at: "2026-12-23T00:00:00Z",
      updated_at: "2026-12-23T00:00:00Z",
    };

    render(
      <CaseBuilderModal
        open={true}
        onOpenChange={() => {}}
        editingCase={savedCase}
        draftRevision={5}
        locale="vi"
        personas={[]}
        fixtures={[]}
        rules={[]}
        datasetDefaultPersonaId={null}
        datasetVariables={{ order_id: "ORD-777" }}
        onSubmitCreate={() => {}}
        onSubmitEdit={onSubmitEdit}
      />,
    );

    // Verify Vietnamese Edit title & 10 turns loaded
    expect(screen.getByText(/Chỉnh sửa Test Case/)).toBeTruthy();
    expect(screen.getByTestId("builder-turn-10")).toBeTruthy();

    // Insert placeholder into Turn 1 via PlaceholderPicker
    fireEvent.change(screen.getByTestId("turn-1-placeholder-picker"), {
      target: { value: "dataset.order_id" },
    });
    expect(screen.getByTestId("turn-1-resolved-preview").textContent).toContain("ORD-777");

    // Submit atomic edit
    fireEvent.click(screen.getByTestId("submit-create-case"));
    expect(onSubmitEdit).toHaveBeenCalledTimes(1);
    const [caseId, body] = onSubmitEdit.mock.calls[0];
    expect(caseId).toBe("case-123");
    expect(body.expected_draft_revision).toBe(5);
    expect(body.variables).toEqual({ optional: null });
    expect(body.turns.length).toBe(10);
    expect(body.turns[0].input_payload.text).toContain("{{dataset.order_id}}");
  });

  it("detects missing variables, non-scalar inline types, and cycles in local placeholder preview", () => {
    const res = resolveLocalPlaceholders(
      "Hi {{missing_x}} {{cycle_a}} {{obj_var}}",
      {
        dataset: { cycle_a: "{{cycle_b}}", cycle_b: "{{cycle_a}}", obj_var: { k: 1 } },
      },
    );
    expect(res.missing).toEqual(["missing_x"]);
    expect(res.cycleErrors.length).toBeGreaterThan(0);
    expect(res.typeErrors.length).toBeGreaterThan(0);
  });
});
