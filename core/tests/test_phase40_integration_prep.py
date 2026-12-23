"""Phase 4.0 Core Unit Tests — CP01..CP10 & P40-AC01..P40-AC33 (Zero Network, $0)."""

from __future__ import annotations

import io
import time

import openpyxl
import pytest

from vieval_core.dataset_import import DatasetImportError
from vieval_core.metadata_schema import (
    MetadataFieldSpec,
    MetadataSchemaConfig,
    json_schema_to_metadata_schema,
    metadata_schema_to_json_schema,
    parse_raw_json_with_status,
    render_target_payload_dry_preview,
    resolve_layered_metadata,
    validate_metadata_against_schema,
)
from vieval_core.synthetic_fixtures import (
    SYNTHETIC_MALFORMED_CARD_JSON,
    build_foodgo_synthetic_metadata_schema,
    build_foodgo_synthetic_payload_mapping,
    build_it_helpdesk_metadata_schema,
    build_it_helpdesk_payload_mapping,
    build_synthetic_foodgo_mock_bundle,
    build_synthetic_foodgo_workbook_bytes,
    build_synthetic_it_helpdesk_mock_bundle,
    build_synthetic_it_helpdesk_workbook_bytes,
    generate_synthetic_scale_workbook_bytes,
)
from vieval_core.workbook_profiles import (
    SessionBoundaryPolicy,
    build_company_six_field_template_profile,
    build_helpdesk_template_profile,
    inspect_xlsx_sheets,
    parse_workbook_with_profile,
)


def test_p40_ac01_ac02_ac05_ac26_to_ac31_multi_sheet_company_template_and_session_boundaries() -> (
    None
):
    raw = build_synthetic_foodgo_workbook_bytes()
    inspection = inspect_xlsx_sheets(raw, filename="synthetic_foodgo.xlsx")
    assert inspection.sheet_names == ["PRECONDITIONS", "Test data", "Traceability"]
    assert len(inspection.source_checksum_sha256) == 64

    profile = build_company_six_field_template_profile()
    schema = build_foodgo_synthetic_metadata_schema()
    preview = parse_workbook_with_profile(
        raw_bytes=raw,
        filename="synthetic_foodgo.xlsx",
        profile=profile,
        sheet_name="Test data",
        header_row=1,
        metadata_schema=schema,
    )

    assert preview.selected_sheet == "Test data"
    assert preview.preconditions_sheet_used == "PRECONDITIONS"
    assert preview.traceability_sheet_used == "Traceability"
    assert preview.total_rows == 3
    assert preview.valid_row_count == 3
    assert preview.blocking_issue_count == 0
    assert preview.can_publish is True
    # P40-AC08: unmapped column preserved losslessly
    assert "extra_notes" in preview.unmapped_columns
    assert preview.raw_rows[0].unmapped_fields["extra_notes"] == "synthetic_note_1"

    # P40-AC26, AC27, AC28, AC30, AC31:
    # Row 2 ($RESET) + Row 3 (no reset) -> Conv 1 (2 turns in row order)
    # Row 4 ($RESET, SAME external_user_id syn_user_001) -> Conv 2 (independent!)
    assert preview.conversation_count == 2
    conv1, conv2 = preview.compiled_conversations
    assert conv1.external_user_id == "syn_user_001"
    assert conv2.external_user_id == "syn_user_001"
    assert conv1.conversation_key != conv2.conversation_key
    assert [t.source_row_number for t in conv1.turns] == [2, 3]
    assert [t.turn_index for t in conv1.turns] == [1, 2]
    assert [t.raw_row_key for t in conv1.turns] == ["FG-SYN-001", "FG-SYN-002"]
    assert len(conv2.turns) == 1
    assert conv2.turns[0].source_row_number == 4

    # P40-AC29: _USER_METADATA_* resolved from PRECONDITIONS sheet
    assert conv1.resolved_metadata["current_location"]["title"] == "Synthetic District 1"
    assert conv2.resolved_metadata["current_location"]["title"] == "Synthetic Old Quarter"

    # P40-AC15: many-to-many traceability links preserved with provenance
    assert len(conv1.turns[0].traceability_links) == 2
    assert {lnk.rule_id for lnk in conv1.turns[0].traceability_links} == {
        "RULE-O1",
        "RULE-ALLERGY",
    }


def test_p40_ac01_no_default_active_sheet_fallback() -> None:
    wb = openpyxl.Workbook()
    ws = wb.active
    assert ws is not None
    ws.title = "UnrecognizedSheet"
    ws.append(["col1"])
    ws.append(["val1"])
    buf = io.BytesIO()
    wb.save(buf)

    profile = build_company_six_field_template_profile()
    with pytest.raises(DatasetImportError) as exc_info:
        parse_workbook_with_profile(
            raw_bytes=buf.getvalue(),
            filename="unknown.xlsx",
            profile=profile,
        )
    assert exc_info.value.code == "IMPORT_SHEET_SELECTION_REQUIRED"


def test_p40_ac06_ac07_alias_support_and_conflict_validation() -> None:
    # Single alias 'custom_precond' works cleanly
    wb_ok = openpyxl.Workbook()
    ws_ok = wb_ok.active
    assert ws_ok is not None
    ws_ok.title = "Test data"
    ws_ok.append(["id", "section_name", "custom_precond", "custom_nlp_sample"])
    ws_ok.append(["R1", "Sec", "$RESET", "Hello"])
    buf_ok = io.BytesIO()
    wb_ok.save(buf_ok)

    profile = build_company_six_field_template_profile()
    prev_ok = parse_workbook_with_profile(
        raw_bytes=buf_ok.getvalue(),
        filename="alias_ok.xlsx",
        profile=profile,
        sheet_name="Test data",
    )
    assert prev_ok.applied_mapping["preconditions_raw"] == "custom_precond"
    assert prev_ok.can_publish is True

    # Both 'custom_precond' AND 'custom_preconds' present -> blocking ALIAS_CONFLICT
    wb_bad = openpyxl.Workbook()
    ws_bad = wb_bad.active
    assert ws_bad is not None
    ws_bad.title = "Test data"
    ws_bad.append(["id", "section_name", "custom_precond", "custom_preconds", "custom_nlp_sample"])
    ws_bad.append(["R1", "Sec", "$RESET", "$RESET", "Hello"])
    buf_bad = io.BytesIO()
    wb_bad.save(buf_bad)

    prev_bad = parse_workbook_with_profile(
        raw_bytes=buf_bad.getvalue(),
        filename="alias_conflict.xlsx",
        profile=profile,
        sheet_name="Test data",
    )
    assert prev_bad.can_publish is False
    codes = {i.code for i in prev_bad.row_issues}
    assert "ALIAS_CONFLICT" in codes
    assert "ALIAS_CONFLICT_ROW" in codes


def test_p40_ac14_ac18_ac19_ac32_unknown_precond_and_missing_initial_boundary_block_publish() -> (
    None
):
    wb = openpyxl.Workbook()
    ws = wb.active
    assert ws is not None
    ws.title = "Test data"
    ws.append(["id", "section_name", "custom_preconds", "custom_nlp_sample"])
    # Row 2: missing initial $RESET AND contains unknown marker + missing metadata ref
    ws.append(["R1", "Sec", "$UNKNOWN_CMD _USER_METADATA_DOES_NOT_EXIST", "Hello"])
    # Row 3: duplicate key R1
    ws.append(["R1", "Sec", "$RESET", "Second prompt"])
    buf = io.BytesIO()
    wb.save(buf)

    profile = build_company_six_field_template_profile()
    preview = parse_workbook_with_profile(
        raw_bytes=buf.getvalue(),
        filename="blocking.xlsx",
        profile=profile,
        sheet_name="Test data",
    )
    assert preview.can_publish is False
    # Draft still retains all raw rows (PD03, P40-AC18)
    assert len(preview.raw_rows) == 2
    codes = {i.code for i in preview.row_issues}
    assert "MISSING_INITIAL_BOUNDARY" in codes
    assert "UNKNOWN_PRECONDITION_REF" in codes
    assert "UNRESOLVED_METADATA_REF" in codes
    assert "DUPLICATE_EXTERNAL_KEY" in codes
    assert "$UNKNOWN_CMD" in preview.unresolved_precondition_refs
    assert "_USER_METADATA_DOES_NOT_EXIST" in preview.unresolved_precondition_refs

    # Explicit policy 'start_new_conversation' allows missing initial boundary
    relaxed_profile = profile.model_copy(
        update={
            "session_boundary_policy": SessionBoundaryPolicy(
                mode="marker_in_column",
                reset_markers=["$RESET"],
                missing_initial_boundary_policy="start_new_conversation",
                metadata_ref_prefixes=["_USER_METADATA_"],
            )
        }
    )
    wb2 = openpyxl.Workbook()
    ws2 = wb2.active
    assert ws2 is not None
    ws2.title = "Test data"
    ws2.append(["id", "section_name", "custom_preconds", "custom_nlp_sample"])
    ws2.append(["R10", "Sec", "", "First turn without marker"])
    buf2 = io.BytesIO()
    wb2.save(buf2)
    prev2 = parse_workbook_with_profile(
        raw_bytes=buf2.getvalue(),
        filename="explicit_policy.xlsx",
        profile=relaxed_profile,
        sheet_name="Test data",
    )
    assert prev2.can_publish is True
    assert prev2.compiled_conversations[0].session_policy == "implicit_initial_session"


def test_p40_ac09_to_ac12_metadata_schema_nested_roundtrip_and_layered_precedence() -> None:
    schema = build_foodgo_synthetic_metadata_schema()
    # P40-AC11: Lossless No-code <-> JSON Schema round-trip
    json_schema = metadata_schema_to_json_schema(schema)
    restored = json_schema_to_metadata_schema(json_schema)
    assert restored.model_dump() == schema.model_dump()

    # P40-AC12: Invalid type (bool is NOT integer/number) & missing required
    int_schema = MetadataSchemaConfig(
        schema_key="strict_types",
        name="Strict Types",
        fields=[
            MetadataFieldSpec(name="count", field_type="integer", required=True),
            MetadataFieldSpec(name="label", field_type="string", required=True),
        ],
    )
    bad = validate_metadata_against_schema({"count": True}, int_schema)
    assert bad.is_valid is False
    bad_codes = {i.code for i in bad.issues}
    assert "METADATA_TYPE_MISMATCH" in bad_codes
    assert "METADATA_REQUIRED_MISSING" in bad_codes

    # PD01 precedence: test_case > dataset_version > target_default + deep merge + type collision
    layered = resolve_layered_metadata(
        target_default={
            "language": "en",
            "current_location": {"lat": 0.0, "long": 0.0, "title": "Default"},
        },
        dataset_metadata={
            "external_user_id": "ds_user",
            "current_location": {"lat": 10.77, "long": 106.70},
        },
        case_metadata={
            "language": "vi",
            "current_location": {"title": "Case Override"},
        },
        schema=schema,
    )
    assert layered.is_valid is True
    assert layered.request_metadata["language"] == "vi"
    assert layered.request_metadata["external_user_id"] == "ds_user"
    assert layered.request_metadata["current_location"] == {
        "lat": 10.77,
        "long": 106.70,
        "title": "Case Override",
    }
    assert layered.observed_trace_metadata == {}

    collision = resolve_layered_metadata(
        target_default={"priority": 1},
        case_metadata={"priority": "urgent"},
    )
    assert collision.is_valid is False
    assert collision.issues[0].code == "METADATA_TYPE_COLLISION"


def test_p40_ac16_ac17_ac21_ac33_dual_independent_targets_and_zero_network_preview() -> None:
    fg_bundle = build_synthetic_foodgo_mock_bundle()
    hd_bundle = build_synthetic_it_helpdesk_mock_bundle()
    assert fg_bundle["target_id"] != hd_bundle["target_id"]
    assert hd_bundle["requires_langfuse"] is False
    assert (
        fg_bundle["payload_mapping"]["field_mappings"]
        != hd_bundle["payload_mapping"]["field_mappings"]
    )

    # IT Helpdesk workbook uses custom #NEW_TICKET_SESSION (P40-AC33: not hardcoded $RESET)
    hd_bytes = build_synthetic_it_helpdesk_workbook_bytes()
    hd_profile = build_helpdesk_template_profile()
    hd_schema = build_it_helpdesk_metadata_schema()
    hd_prev = parse_workbook_with_profile(
        raw_bytes=hd_bytes,
        filename="helpdesk.xlsx",
        profile=hd_profile,
        metadata_schema=hd_schema,
    )
    assert hd_prev.can_publish is True
    assert hd_prev.conversation_count == 1
    assert len(hd_prev.compiled_conversations[0].turns) == 2
    assert hd_prev.compiled_conversations[0].resolved_metadata["employee_id"] == "EMP-SYN-101"

    # Zero-network dry preview for both FoodGo and IT Helpdesk
    fg_dry = render_target_payload_dry_preview(
        build_foodgo_synthetic_payload_mapping(),
        turn_input={"text": "Goi y bun bo"},
        resolved_metadata={
            "external_user_id": "syn_u1",
            "current_location": {"lat": 10.7, "long": 106.7, "title": "Syn"},
        },
        session_policy="new_session",
        conversation_key="conv_fg_1",
        turn_index=1,
    )
    assert fg_dry.is_valid is True
    assert fg_dry.network_calls_made == 0
    assert fg_dry.rendered_payload["metadata"]["external_user_id"] == "syn_u1"

    hd_dry = render_target_payload_dry_preview(
        build_it_helpdesk_payload_mapping(),
        turn_input={"text": "VPN error 412"},
        resolved_metadata=hd_prev.compiled_conversations[0].resolved_metadata,
        session_policy="continue_session",
        conversation_key="conv_hd_1",
        turn_index=2,
    )
    assert hd_dry.is_valid is True
    assert hd_dry.network_calls_made == 0
    assert hd_dry.rendered_payload["ticket_context"]["department"] == "Engineering"
    assert "DRY_RUN_SESSION_CONTINUE" in hd_dry.rendered_payload["ticket_session_id"]


def test_p40_cp09_malformed_card_json_control_char_preserved() -> None:
    parsed = parse_raw_json_with_status(SYNTHETIC_MALFORMED_CARD_JSON)
    assert parsed.parse_status == "malformed_json"
    assert parsed.raw_text == SYNTHETIC_MALFORMED_CARD_JSON
    assert parsed.parsed_value is None
    assert parsed.error_message is not None


@pytest.mark.parametrize("num_rows", [100, 1000])
def test_p40_ac22_scale_import_and_preview_100_and_1000_rows(num_rows: int) -> None:
    raw = generate_synthetic_scale_workbook_bytes(num_rows)
    profile = build_company_six_field_template_profile()
    schema = build_foodgo_synthetic_metadata_schema()
    t0 = time.perf_counter()
    preview = parse_workbook_with_profile(
        raw_bytes=raw,
        filename=f"scale_{num_rows}.xlsx",
        profile=profile,
        sheet_name="Test data",
        metadata_schema=schema,
    )
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    assert preview.can_publish is True
    assert preview.total_rows == num_rows
    assert preview.conversation_count == num_rows // 2
    assert elapsed_ms < 15000.0
