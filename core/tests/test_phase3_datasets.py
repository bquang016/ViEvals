"""Phase 3 Core Tests: Import/Export (4 formats), Variables, Exact Duplicates, Suite Filters."""

from __future__ import annotations

import io
import zipfile
from typing import Literal

import pytest

from vieval_core.dataset_export import export_dataset_cases, sanitize_spreadsheet_cell
from vieval_core.dataset_import import (
    DatasetImportError,
    generate_import_template,
    parse_and_validate_import,
)
from vieval_core.dataset_variables import (
    SuiteFilterQuery,
    compute_case_input_fingerprint,
    evaluate_suite_filter,
    json_semantic_equal,
    resolve_placeholders,
)


@pytest.mark.parametrize("fmt", ["xlsx", "csv", "json", "jsonl"])
def test_p3_ac06_ac09_template_export_and_roundtrip_all_four_formats(
    fmt: Literal["xlsx", "csv", "json", "jsonl"],
) -> None:
    raw, content_type, filename = generate_import_template(fmt)
    assert raw
    assert content_type
    assert filename.endswith(f".{fmt}")

    preview = parse_and_validate_import(raw_bytes=raw, fmt=fmt)
    assert preview.invalid_row_count == 0
    assert preview.row_errors == []
    assert preview.valid_case_count == 2
    assert preview.valid_cases[0].external_case_key == "TC-001"
    assert len(preview.valid_cases[0].turns) == 2
    assert preview.valid_cases[1].external_case_key == "TC-002"
    assert preview.valid_cases[1].turns[0].input_type == "json"
    assert preview.valid_cases[1].turns[0].input_payload["action"] == "quote"

    # Re-export and re-import to prove lossless round-trip
    re_exported, _, _ = export_dataset_cases([c.model_dump() for c in preview.valid_cases], fmt=fmt)
    preview2 = parse_and_validate_import(raw_bytes=re_exported, fmt=fmt)
    assert preview2.invalid_row_count == 0
    assert preview2.valid_case_count == 2
    assert [c.input_fingerprint for c in preview2.valid_cases] == [
        c.input_fingerprint for c in preview.valid_cases
    ]


def test_p3_ac07_ac10_custom_mapping_full_row_errors_and_exact_duplicates() -> None:
    csv_text = "\n".join(
        [
            "cid,name_col,seq,mode,utterance,status_col",
            "C-1,First valid,1,text,Hello FoodGo,ready",
            "C-2,Duplicate of C-1,1,text,  Hello FoodGo  ,draft",
            "C-3,Bad status,1,text,Check status,invalid_state",
            "C-4,Bad json,1,json,{not-valid-json,draft",
            "C-5,Formula attack,1,text,=CMD|' /C calc'!A0,draft",
            ",Missing key,1,text,No key here,draft",
        ]
    ).encode("utf-8")

    custom_map = {
        "external_case_key": "cid",
        "title": "name_col",
        "turn_index": "seq",
        "input_type": "mode",
        "input_payload": "utterance",
        "lifecycle_status": "status_col",
    }
    res = parse_and_validate_import(raw_bytes=csv_text, fmt="csv", column_mapping=custom_map)

    assert res.total_rows == 6
    assert res.valid_case_count == 2
    assert res.invalid_row_count == 4
    assert res.duplicate_count == 1
    assert res.valid_cases[0].is_duplicate_in_file is False
    assert res.valid_cases[1].is_duplicate_in_file is True

    error_codes = {e.code for e in res.row_errors}
    assert "INVALID_LIFECYCLE_STATUS" in error_codes
    assert "INVALID_JSON_FIELD" in error_codes
    assert "FORMULA_NOT_ALLOWED" in error_codes
    assert "MISSING_REQUIRED_FIELD" in error_codes


def test_p3_import_security_bounds_zip_bomb_and_spreadsheet_sanitization() -> None:
    # Oversized upload rejected
    with pytest.raises(DatasetImportError) as exc_size:
        parse_and_validate_import(raw_bytes=b"a" * 100, fmt="csv", max_bytes=10)
    assert exc_size.value.code == "IMPORT_FILE_TOO_LARGE"

    # Malformed XLSX rejected
    with pytest.raises(DatasetImportError) as exc_bad_zip:
        parse_and_validate_import(raw_bytes=b"not-a-zip", fmt="xlsx")
    assert exc_bad_zip.value.code == "IMPORT_MALFORMED_XLSX"

    # Zip entry count bound
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for i in range(260):
            zf.writestr(f"f{i}.txt", "x")
    with pytest.raises(DatasetImportError) as exc_entries:
        parse_and_validate_import(raw_bytes=buf.getvalue(), fmt="xlsx")
    assert exc_entries.value.code == "IMPORT_ARCHIVE_TOO_MANY_ENTRIES"

    # Safe spreadsheet cell neutralization
    assert sanitize_spreadsheet_cell("=SUM(A1:A2)") == "'=SUM(A1:A2)"
    assert sanitize_spreadsheet_cell("'=quoted") == "''=quoted"
    assert sanitize_spreadsheet_cell("+1+1") == "'+1+1"
    assert sanitize_spreadsheet_cell("-42.5") == "-42.5"
    assert sanitize_spreadsheet_cell("normal text") == "normal text"


@pytest.mark.parametrize("fmt", ["xlsx", "csv", "json", "jsonl"])
def test_p31_r01_ia01_case_rule_and_turn_rule_never_mix_across_four_formats(
    fmt: Literal["xlsx", "csv", "json", "jsonl"],
) -> None:
    """Repro IA01: CASE-RULE and TURN-RULE stay strictly separated across 4-format round-trip."""
    cases = [
        {
            "external_case_key": "IA01-TC-1",
            "title": "Case vs Turn rule separation",
            "lifecycle_status": "ready",
            "business_domain": "compliance",
            "persona_ref": "vip_user@v2",
            "fixture_ref": "seed_order@v1",
            "variables": {"order_id": "ORD-99", "nested": {"k": [1, 2]}},
            "case_expected": {"overall": "pass"},
            "case_rule_refs": ["CASE-RULE@v1"],
            "turns": [
                {
                    "turn_index": 1,
                    "input_type": "text",
                    "input_payload": {"text": "Xin chào, kiểm tra đơn {{order_id}}"},
                    "expected_behavior": "Verify order",
                    "expected_output": {"step": 1},
                    "structured_assertions": [{"type": "contains", "value": "ORD-99"}],
                    "preconditions": {"logged_in": True},
                    "turn_rule_refs": ["TURN-RULE@v1"],
                },
                {
                    "turn_index": 2,
                    "input_type": "json",
                    "input_payload": {"confirm": True, "items": ["phở", "bún chả"]},
                    "expected_behavior": "Complete flow",
                    "expected_output": {"done": True},
                    "structured_assertions": [{"type": "eq", "field": "done", "value": True}],
                    "preconditions": {},
                    "turn_rule_refs": ["TURN2-RULE@v2"],
                },
            ],
        }
    ]
    raw, _, _ = export_dataset_cases(cases, fmt=fmt, default_persona_ref="default_p@v1")
    parsed = parse_and_validate_import(raw_bytes=raw, fmt=fmt)
    assert parsed.invalid_row_count == 0
    assert parsed.valid_case_count == 1
    assert parsed.default_persona_ref == "default_p@v1"
    c = parsed.valid_cases[0]
    assert c.case_rule_refs == ["CASE-RULE@v1"]
    assert c.persona_ref == "vip_user@v2"
    assert c.fixture_ref == "seed_order@v1"
    assert c.variables == {"order_id": "ORD-99", "nested": {"k": [1, 2]}}
    assert len(c.turns) == 2
    assert c.turns[0].turn_rule_refs == ["TURN-RULE@v1"]
    assert c.turns[1].turn_rule_refs == ["TURN2-RULE@v2"]
    assert c.turns[1].input_payload == {"confirm": True, "items": ["phở", "bún chả"]}


@pytest.mark.parametrize("fmt", ["xlsx", "csv", "json", "jsonl"])
def test_p32_f01_ia31_01_default_persona_roundtrip_inherited_vs_override_all_formats(
    fmt: Literal["xlsx", "csv", "json", "jsonl"],
) -> None:
    """IA31-01 repro & fix: default_persona_ref round-trips all 4 formats cleanly."""
    cases = [
        {
            "external_case_key": "INHERIT-1",
            "title": "Inherits dataset default persona",
            "lifecycle_status": "ready",
            "business_domain": "order",
            "persona_ref": None,
            "fixture_ref": None,
            "variables": {"flag": None, "nested": {"a": [1, True, None]}},
            "case_expected": {"ok": True},
            "case_rule_refs": [],
            "turns": [
                {
                    "turn_index": 1,
                    "input_type": "text",
                    "input_payload": {"text": "Hello {{persona.role}}"},
                    "expected_behavior": "Greet buyer",
                    "expected_output": {"result": None},
                    "structured_assertions": [],
                    "preconditions": {},
                    "turn_rule_refs": [],
                }
            ],
        },
        {
            "external_case_key": "OVERRIDE-1",
            "title": "Explicit persona override",
            "lifecycle_status": "ready",
            "business_domain": "order",
            "persona_ref": "vip_buyer@v2",
            "fixture_ref": "seed_cart@v1",
            "variables": {},
            "case_expected": {},
            "case_rule_refs": [],
            "turns": [
                {
                    "turn_index": 1,
                    "input_type": "text",
                    "input_payload": {"text": "Hello {{persona.role}}"},
                    "expected_behavior": "Greet VIP",
                    "expected_output": None,
                    "structured_assertions": [],
                    "preconditions": {},
                    "turn_rule_refs": [],
                }
            ],
        },
    ]
    raw, _, _ = export_dataset_cases(cases, fmt=fmt, default_persona_ref="buyer@v1")
    parsed = parse_and_validate_import(raw_bytes=raw, fmt=fmt)
    assert parsed.invalid_row_count == 0
    assert parsed.default_persona_ref == "buyer@v1"
    by_key = {c.external_case_key: c for c in parsed.valid_cases}
    assert by_key["INHERIT-1"].persona_ref is None
    assert by_key["INHERIT-1"].variables == {"flag": None, "nested": {"a": [1, True, None]}}
    assert by_key["INHERIT-1"].turns[0].expected_output == {"result": None}
    assert by_key["OVERRIDE-1"].persona_ref == "vip_buyer@v2"
    assert by_key["OVERRIDE-1"].fixture_ref == "seed_cart@v1"


def test_p32_f01_conflicting_default_persona_in_file_flagged() -> None:
    csv_bytes = "\n".join(
        [
            "external_case_key,title,dataset_default_persona_ref,turn_index,input_type,input_payload",
            "C1,First,buyer@v1,1,text,hi",
            "C2,Second,seller@v1,1,text,hello",
        ]
    ).encode("utf-8")
    parsed = parse_and_validate_import(raw_bytes=csv_bytes, fmt="csv")
    assert any(e.code == "CONFLICTING_DEFAULT_PERSONA_REF" for e in parsed.row_errors)


@pytest.mark.parametrize("fmt", ["xlsx", "csv", "json", "jsonl"])
def test_p321_t01_ia32_01_dataset_variables_roundtrip_all_formats_empty_vs_absent(
    fmt: Literal["xlsx", "csv", "json", "jsonl"],
) -> None:
    """T01 (IA32-01): dataset_variables round-trips across all 4 formats without flattening."""
    ds_vars = {
        "currency": "VND",
        "optional_note": None,
        "count": 42,
        "vip": True,
        "nested": {"channel": "phở_app", "tags": ["a", 1, None, False]},
        "account id ": "ACC-SPACE-1",
    }
    cases = [
        {
            "external_case_key": "T01-TC-1",
            "title": "Uses dataset variable",
            "lifecycle_status": "ready",
            "business_domain": "order",
            "variables": {"case_only": "kept"},
            "turns": [
                {
                    "turn_index": 1,
                    "input_type": "text",
                    "input_payload": {"text": "Currency {{dataset.currency}}"},
                    "expected_behavior": "Reply VND",
                    "expected_output": None,
                    "structured_assertions": [],
                    "preconditions": {},
                    "turn_rule_refs": [],
                }
            ],
        }
    ]
    raw, _, _ = export_dataset_cases(
        cases, fmt=fmt, default_persona_ref="buyer@v1", dataset_variables=ds_vars
    )
    parsed = parse_and_validate_import(raw_bytes=raw, fmt=fmt)
    assert parsed.invalid_row_count == 0
    assert parsed.default_persona_ref == "buyer@v1"
    assert parsed.dataset_variables == ds_vars
    # Dataset variables must NOT be flattened into case variables
    assert parsed.valid_cases[0].variables == {"case_only": "kept"}

    # Explicit empty {} vs legacy absent None
    raw_empty, _, _ = export_dataset_cases(cases, fmt=fmt, dataset_variables={})
    parsed_empty = parse_and_validate_import(raw_bytes=raw_empty, fmt=fmt)
    assert parsed_empty.dataset_variables == {}

    raw_absent, _, _ = export_dataset_cases(cases, fmt=fmt, dataset_variables=None)
    parsed_absent = parse_and_validate_import(raw_bytes=raw_absent, fmt=fmt)
    assert parsed_absent.dataset_variables is None


def test_p321_hotfix_h01_h02_type_aware_equality_and_jsonl_meta_conflicts() -> None:
    """H01 (IA321-01) & H02 (IA321-02): bool vs int conflict & repeated JSONL __dataset_meta__."""
    # Direct helper checks
    assert json_semantic_equal({"enabled": True}, {"enabled": 1}) is False
    assert json_semantic_equal({"enabled": False}, {"enabled": 0}) is False
    assert json_semantic_equal({"nested": [True, {"k": False}]}, {"nested": [1, {"k": 0}]}) is False
    assert json_semantic_equal({"a": 1, "b": True}, {"b": True, "a": 1}) is True
    assert json_semantic_equal({"n": 1}, {"n": 1.0}) is True

    # H01 CSV repro: enabled=true vs enabled=1 MUST trigger CONFLICTING_DATASET_VARIABLES
    csv_bool_int = (
        b"external_case_key,title,dataset_variables,turn_index,input_type,input_payload\n"
        b'C1,Bool row,"{""enabled"": true}",1,text,hi\n'
        b'C2,Int row,"{""enabled"": 1}",1,text,hello\n'
    )
    parsed_csv = parse_and_validate_import(raw_bytes=csv_bool_int, fmt="csv")
    assert any(e.code == "CONFLICTING_DATASET_VARIABLES" for e in parsed_csv.row_errors)

    # Benign identical metadata with different key order succeeds with 0 errors
    csv_benign = (
        b"external_case_key,title,dataset_variables,turn_index,input_type,input_payload\n"
        b'C1,Row1,"{""a"": 1, ""enabled"": true}",1,text,hi\n'
        b'C2,Row2,"{""enabled"": true, ""a"": 1}",1,text,hello\n'
    )
    parsed_benign = parse_and_validate_import(raw_bytes=csv_benign, fmt="csv")
    assert parsed_benign.invalid_row_count == 0
    assert parsed_benign.valid_case_count == 2

    # H02 JSONL repro: two conflicting __dataset_meta__ lines MUST NOT silently last-wins
    case_line = (
        '{"external_case_key": "J1", "title": "T1", '
        '"turns": [{"turn_index": 1, "input_type": "text", "input_payload": {"text": "hi"}}]}'
    )
    jsonl_conflict = "\n".join(
        [
            '{"__dataset_meta__": true, "dataset_variables": {"currency": "VND"}, '
            '"default_persona_ref": "buyer@v1"}',
            '{"__dataset_meta__": true, "dataset_variables": {"currency": "USD"}, '
            '"default_persona_ref": "seller@v1"}',
            case_line,
        ]
    ).encode("utf-8")
    parsed_jsonl = parse_and_validate_import(raw_bytes=jsonl_conflict, fmt="jsonl")
    codes = {(e.row_number, e.code) for e in parsed_jsonl.row_errors}
    assert (2, "CONFLICTING_DATASET_VARIABLES") in codes
    assert (2, "CONFLICTING_DEFAULT_PERSONA_REF") in codes

    # H02 benign identical repeated __dataset_meta__ lines succeed cleanly
    jsonl_identical = "\n".join(
        [
            '{"__dataset_meta__": true, "dataset_variables": {"currency": "VND", "flag": false}, '
            '"default_persona_ref": "buyer@v1"}',
            '{"__dataset_meta__": true, "dataset_variables": {"flag": false, "currency": "VND"}, '
            '"default_persona_ref": "buyer@v1"}',
            case_line.replace("J1", "J2"),
        ]
    ).encode("utf-8")
    parsed_ident = parse_and_validate_import(raw_bytes=jsonl_identical, fmt="jsonl")
    assert parsed_ident.invalid_row_count == 0
    assert parsed_ident.valid_case_count == 1
    assert parsed_ident.dataset_variables == {"currency": "VND", "flag": False}
    assert parsed_ident.default_persona_ref == "buyer@v1"


@pytest.mark.parametrize("fmt", ["xlsx", "csv", "json", "jsonl"])
def test_p31_r03_ia03_lossless_literal_equals_unicode_multiline_and_formula_defense(
    fmt: Literal["xlsx", "csv", "json", "jsonl"],
) -> None:
    """R03: literal text starting with '=' round-trips losslessly without extra apostrophe."""
    literal_eq = "=1+1 là phép tính\nDòng 2: tiếng Việt 🍜"
    literal_quoted = "'=already_quoted"
    cases = [
        {
            "external_case_key": "R03-TC-1",
            "title": "=Literal title",
            "lifecycle_status": "ready",
            "business_domain": "math",
            "turns": [
                {
                    "turn_index": 1,
                    "input_type": "text",
                    "input_payload": {"text": literal_eq},
                    "expected_behavior": literal_quoted,
                    "structured_assertions": [],
                    "preconditions": {},
                    "turn_rule_refs": [],
                }
            ],
        }
    ]
    raw, _, _ = export_dataset_cases(cases, fmt=fmt)
    if fmt == "csv":
        assert b"'=1+1" in raw  # Spreadsheet formula defense is active in exported file
    parsed = parse_and_validate_import(raw_bytes=raw, fmt=fmt)
    assert parsed.invalid_row_count == 0
    assert parsed.valid_case_count == 1
    assert parsed.valid_cases[0].title == "=Literal title"
    assert parsed.valid_cases[0].turns[0].input_payload["text"] == literal_eq
    assert parsed.valid_cases[0].turns[0].expected_behavior == literal_quoted


def test_p3_ac12_deterministic_variable_resolution_precedence_types_and_cycles() -> None:
    # Precedence: case > dataset > persona > fixture, plus namespaced access
    res = resolve_placeholders(
        {
            "greeting": "Hi {{user_name}} ({{persona.tier}})",
            "order": "{{order_id}}",
            "count": "{{item_count}}",
            "env": "{{fixture.region}}",
        },
        dataset_variables={"user_name": "DatasetUser", "order_id": "DS-1", "item_count": 3},
        case_variables={"order_id": "CASE-99"},
        persona_attributes={"user_name": "PersonaUser", "tier": "gold"},
        fixture_context={"region": "ap-southeast-1"},
        expected_types={"item_count": "integer"},
    )
    assert res.is_valid is True
    assert res.resolved_payload["greeting"] == "Hi DatasetUser (gold)"
    assert res.resolved_payload["order"] == "CASE-99"
    assert res.resolved_payload["count"] == 3
    assert res.resolved_payload["env"] == "ap-southeast-1"

    # Missing variable + type error + cycle detection
    bad = resolve_placeholders(
        {"a": "{{missing_one}}", "b": "{{cycle_a}}", "c": "inline {{obj_var}}"},
        case_variables={
            "cycle_a": "{{cycle_b}}",
            "cycle_b": "{{cycle_a}}",
            "obj_var": {"nested": 1},
            "flag_not_int": True,
        },
        expected_types={"flag_not_int": "integer"},
    )
    assert bad.is_valid is False
    assert "missing_one" in bad.missing_variables
    assert any("Cyclic" in c for c in bad.cycle_errors)
    assert len(bad.type_errors) >= 2


def test_p3_ac14_safe_suite_filter_evaluation_and_canonical_fingerprint() -> None:
    fp1 = compute_case_input_fingerprint(
        [
            {"turn_index": 2, "input_type": "text", "input_payload": {"text": "B\r\n"}},
            {"turn_index": 1, "input_type": "text", "input_payload": {"text": "  A  "}},
        ]
    )
    fp2 = compute_case_input_fingerprint(
        [
            {"turn_index": 1, "input_type": "text", "input_payload": {"text": "A"}},
            {"turn_index": 2, "input_type": "text", "input_payload": {"text": "B"}},
        ]
    )
    assert fp1 == fp2

    cases = [
        {
            "id": "c1",
            "external_case_key": "TC-1",
            "lifecycle_status": "ready",
            "business_domain": "order",
            "turn_count": 2,
            "has_multi_turn": True,
            "rule_version_ids": ["r1"],
        },
        {
            "id": "c2",
            "external_case_key": "TC-2",
            "lifecycle_status": "draft",
            "business_domain": "billing",
            "turn_count": 1,
            "has_multi_turn": False,
            "rule_version_ids": [],
        },
    ]
    q = SuiteFilterQuery.model_validate(
        {
            "match_mode": "all",
            "rules": [
                {"field": "lifecycle_status", "op": "eq", "value": "ready"},
                {"field": "turn_count", "op": "gte", "value": 2},
                {"field": "rule_version_id", "op": "eq", "value": "r1"},
            ],
        }
    )
    matched = evaluate_suite_filter(cases, q)
    assert [m["id"] for m in matched] == ["c1"]
