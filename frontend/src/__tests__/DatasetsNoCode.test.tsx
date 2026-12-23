import { describe, expect, it } from "vitest";
import {
  caseDraftToPayload,
  createEmptyCaseDraft,
  createEmptyTurn,
  jsonToCaseDraft,
  recordToTypedVars,
  typedVarsToRecord,
} from "../components/datasets/types";

describe("Phase 3.1 No-code First Form <-> JSON Bidirectional Sync (R05, P31-AC14)", () => {
  it("converts typed variables (String, Number, Boolean, Object, Array) losslessly", () => {
    const original = {
      currency: "VND",
      amount: 50000,
      vip: true,
      nested: { region: "vn", retries: 2 },
      tags: ["smoke", "order"],
    };
    const rows = recordToTypedVars(original);
    expect(rows.map((r) => r.type)).toEqual(["string", "number", "boolean", "object", "array"]);
    const { record, error } = typedVarsToRecord(rows);
    expect(error).toBeNull();
    expect(record).toEqual(original);
  });

  it("supports >= 10 ordered turns in No-code draft and round-trips Form -> JSON -> Form without losing unsupported fields", () => {
    const draft = createEmptyCaseDraft("TC-10-TURNS");
    draft.title = "Ten-turn conversation";
    draft.turns = Array.from({ length: 10 }, (_, idx) => ({
      ...createEmptyTurn(idx + 1),
      text_input: `Turn message #${idx + 1}`,
      expected_behavior: `Expected #${idx + 1}`,
    }));
    draft.extra_fields = { custom_metadata: { owner: "qa_team", priority: 1 } };

    const { payload, error } = caseDraftToPayload(draft);
    expect(error).toBeNull();
    expect(payload).not.toBeNull();
    expect((payload?.turns as unknown[]).length).toBe(10);
    expect(payload?.custom_metadata).toEqual({ owner: "qa_team", priority: 1 });

    // Round-trip back from JSON to Form draft
    const back = jsonToCaseDraft(JSON.stringify(payload));
    expect(back.error).toBeNull();
    expect(back.draft?.turns.length).toBe(10);
    expect(back.draft?.extra_fields).toEqual({ custom_metadata: { owner: "qa_team", priority: 1 } });

    // Re-serialize back to JSON and verify custom_metadata is still preserved
    const second = caseDraftToPayload(back.draft!);
    expect(second.error).toBeNull();
    expect(second.payload?.custom_metadata).toEqual({ owner: "qa_team", priority: 1 });
  });

  it("rejects invalid JSON without returning partial/corrupted draft", () => {
    const res = jsonToCaseDraft("{ invalid json");
    expect(res.draft).toBeNull();
    expect(res.error).toMatch(/Invalid JSON syntax/);
  });
});
