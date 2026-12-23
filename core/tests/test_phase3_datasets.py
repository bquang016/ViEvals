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
    assert sanitize_spreadsheet_cell("+1+1") == "'+1+1"
    assert sanitize_spreadsheet_cell("-42.5") == "-42.5"
    assert sanitize_spreadsheet_cell("normal text") == "normal text"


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
