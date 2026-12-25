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


# --- Hotfix H01, H02, H05 Core Negative Regression Tests ---


def test_h01_duplicate_headers_case_ambiguity_and_unheaded_data_blocked_and_preserved() -> None:
    """IA402-01: duplicate headers (exact/case) and unheaded non-empty cells never silently drop."""
    wb = openpyxl.Workbook()
    ws = wb.active
    assert ws is not None
    ws.title = "Test data"
    # Exact independent audit reproduction: ['id', 'custom_nlp_sample', 'custom_nlp_sample', None]
    ws.append(["id", "custom_preconds", "custom_nlp_sample", "custom_nlp_sample", None])
    ws.append(["a", "$RESET", "first", "second", "unheaded"])
    buf = io.BytesIO()
    wb.save(buf)

    profile = build_company_six_field_template_profile()
    preview = parse_workbook_with_profile(
        raw_bytes=buf.getvalue(),
        filename="dup_and_unheaded.xlsx",
        profile=profile,
        sheet_name="Test data",
    )
    assert preview.can_publish is False
    codes = {i.code for i in preview.row_issues}
    assert "DUPLICATE_HEADER" in codes
    assert "UNHEADED_COLUMN_DATA" in codes
    # Verify all three values ('first', 'second', 'unheaded') are preserved in raw_fields!
    raw_vals = list(preview.raw_rows[0].raw_fields.values())
    assert "first" in raw_vals
    assert "second" in raw_vals
    assert "unheaded" in raw_vals

    # Case-insensitive normalized duplicate header ambiguity
    wb2 = openpyxl.Workbook()
    ws2 = wb2.active
    assert ws2 is not None
    ws2.title = "Test data"
    ws2.append(["id", "custom_preconds", "Custom_NLP_Sample", "custom_nlp_sample"])
    ws2.append(["b", "$RESET", "upper_val", "lower_val"])
    buf2 = io.BytesIO()
    wb2.save(buf2)
    preview2 = parse_workbook_with_profile(
        raw_bytes=buf2.getvalue(),
        filename="case_dup.xlsx",
        profile=profile,
        sheet_name="Test data",
    )
    assert preview2.can_publish is False
    assert "DUPLICATE_HEADER" in {i.code for i in preview2.row_issues}
    raw_vals2 = list(preview2.raw_rows[0].raw_fields.values())
    assert "upper_val" in raw_vals2
    assert "lower_val" in raw_vals2


def test_h01_preconditions_duplicate_refs_and_malformed_secondary_sheets_blocked() -> None:
    """IA402-01: duplicate PRECONDITIONS refs & malformed Traceability sheet must block."""
    wb = openpyxl.Workbook()
    ws_pre = wb.active
    assert ws_pre is not None
    ws_pre.title = "PRECONDITIONS"
    ws_pre.append(["key", "json"])
    ws_pre.append(["_USER_METADATA_DUP", '{"external_user_id":"first_user"}'])
    ws_pre.append(["_USER_METADATA_DUP", '{"external_user_id":"second_user"}'])
    ws_pre.append(["", '{"orphan":true}'])

    ws_data = wb.create_sheet("Test data")
    ws_data.append(["id", "custom_preconds", "custom_nlp_sample"])
    ws_data.append(["R1", "$RESET _USER_METADATA_DUP", "Hello"])

    # Malformed Traceability sheet: completely empty header row (only blank row)
    ws_trace = wb.create_sheet("Traceability")
    ws_trace.append([None, None])
    ws_trace.append(["R1", "RULE-X"])

    buf = io.BytesIO()
    wb.save(buf)

    profile = build_company_six_field_template_profile()
    preview = parse_workbook_with_profile(
        raw_bytes=buf.getvalue(),
        filename="secondary_malformed.xlsx",
        profile=profile,
        sheet_name="Test data",
    )
    assert preview.can_publish is False
    codes = {i.code for i in preview.row_issues}
    assert "DUPLICATE_PRECONDITION_REF" in codes
    assert "PRECONDITION_MISSING_KEY" in codes
    assert "MALFORMED_TRACEABILITY_SHEET" in codes
    # First definition preserved (no silent last-wins overwrite)
    assert preview.resolved_precondition_refs["_USER_METADATA_DUP"]["external_user_id"] == (
        "first_user"
    )


def test_h02_traceability_row_scope_never_leaks_to_same_flow_and_explicit_scopes_work() -> None:
    """IA402-02: row-bound traceability never leaks to same-flow rows; explicit scope works."""
    # 1. Synthetic FoodGo workbook: FG-SYN-001 has RULE-O1 & RULE-ALLERGY; FG-SYN-002 shares flow
    #    'recommendation_weather_o1' and MUST NOT inherit FG-SYN-001's row-bound rules!
    raw_fg = build_synthetic_foodgo_workbook_bytes()
    fg_prev = parse_workbook_with_profile(
        raw_bytes=raw_fg,
        filename="synthetic_foodgo.xlsx",
        profile=build_company_six_field_template_profile(),
        sheet_name="Test data",
        metadata_schema=build_foodgo_synthetic_metadata_schema(),
    )
    assert fg_prev.can_publish is True
    conv1 = fg_prev.compiled_conversations[0]
    assert conv1.turns[0].raw_row_key == "FG-SYN-001"
    assert {lnk.rule_id for lnk in conv1.turns[0].traceability_links} == {
        "RULE-O1",
        "RULE-ALLERGY",
    }
    assert conv1.turns[1].raw_row_key == "FG-SYN-002"
    assert conv1.turns[1].traceability_links == []

    # 2. Explicit flow-scoped rule applies to all rows with that flow, while row-scoped stays exact
    wb = openpyxl.Workbook()
    ws_data = wb.active
    assert ws_data is not None
    ws_data.title = "Test data"
    ws_data.append(["id", "custom_preconds", "custom_nlp_sample", "flow"])
    ws_data.append(["ROW-A", "$RESET", "Turn A", "shared_flow"])
    ws_data.append(["ROW-B", "", "Turn B", "shared_flow"])
    ws_data.append(["ROW-C", "$RESET", "Turn C", "other_flow"])

    ws_trace = wb.create_sheet("Traceability")
    ws_trace.append(["scope", "case_id", "rule_id", "requirement_id", "expected_flow", "version"])
    ws_trace.append(["row", "ROW-A", "RULE-ROW-A", "REQ-A", "shared_flow", "v1"])
    ws_trace.append(["flow", "", "RULE-FLOW-SHARED", "REQ-F", "shared_flow", "v2"])
    buf = io.BytesIO()
    wb.save(buf)

    prev = parse_workbook_with_profile(
        raw_bytes=buf.getvalue(),
        filename="explicit_scopes.xlsx",
        profile=build_company_six_field_template_profile(),
        sheet_name="Test data",
    )
    assert prev.can_publish is True
    turn_a, turn_b = prev.compiled_conversations[0].turns
    turn_c = prev.compiled_conversations[1].turns[0]
    assert {lnk.rule_id for lnk in turn_a.traceability_links} == {"RULE-ROW-A", "RULE-FLOW-SHARED"}
    assert {lnk.rule_id for lnk in turn_b.traceability_links} == {"RULE-FLOW-SHARED"}
    assert turn_c.traceability_links == []

    # 3. Invalid scope, ambiguous flow+case_id, and unresolved ref all produce blocking issues
    wb_bad = openpyxl.Workbook()
    ws_d2 = wb_bad.active
    assert ws_d2 is not None
    ws_d2.title = "Test data"
    ws_d2.append(["id", "custom_preconds", "custom_nlp_sample", "flow"])
    ws_d2.append(["ROW-1", "$RESET", "Prompt", "flow_1"])

    ws_t2 = wb_bad.create_sheet("Traceability")
    ws_t2.append(["scope", "case_id", "rule_id", "expected_flow", "version"])
    ws_t2.append(["bogus_scope", "ROW-1", "R-BAD-SCOPE", "flow_1", "v1"])
    ws_t2.append(["flow", "ROW-1", "R-AMBIG", "flow_1", "v1"])
    ws_t2.append(["row", "ROW-MISSING", "R-UNRES", "flow_1", "v1"])
    buf_bad = io.BytesIO()
    wb_bad.save(buf_bad)

    prev_bad = parse_workbook_with_profile(
        raw_bytes=buf_bad.getvalue(),
        filename="bad_trace.xlsx",
        profile=build_company_six_field_template_profile(),
        sheet_name="Test data",
    )
    assert prev_bad.can_publish is False
    bad_codes = {i.code for i in prev_bad.row_issues}
    assert "INVALID_TRACEABILITY_SCOPE" in bad_codes
    assert "AMBIGUOUS_TRACEABILITY_SCOPE" in bad_codes
    assert "UNRESOLVED_TRACEABILITY_REF" in bad_codes


def test_h05_per_turn_payload_validation_blocks_bad_later_turn_and_path_collision() -> None:
    """IA402-05: invalid turn 2 fails full validation (zero network); path collisions blocked."""
    from vieval_core.metadata_schema import (
        PayloadFieldMapping,
        TargetPayloadMappingConfig,
        validate_all_turns_payload_mapping,
    )

    mapping = build_foodgo_synthetic_payload_mapping()
    turns_payload = [
        {
            "conversation_key": "conv_1",
            "turn_index": 1,
            "source_row_number": 2,
            "session_policy": "new_session",
            "turn_input": {"text": "Valid first turn"},
            "resolved_metadata": {
                "external_user_id": "syn_u1",
                "current_location": {"lat": 10.7, "long": 106.7, "title": "D1"},
            },
            "variables": {},
        },
        {
            "conversation_key": "conv_1",
            "turn_index": 2,
            "source_row_number": 3,
            "session_policy": "continue_session",
            "turn_input": {"text": "Second turn missing required current_location"},
            "resolved_metadata": {
                "external_user_id": "syn_u1",
            },
            "variables": {},
        },
    ]
    res = validate_all_turns_payload_mapping(mapping, turns=turns_payload)
    assert res.is_valid is False
    assert res.network_calls_made == 0
    assert res.total_turns_checked == 2
    assert res.failed_turn_count == 1
    assert res.issues[0].turn_index == 2
    assert res.issues[0].code == "PAYLOAD_REQUIRED_FIELD_MISSING"

    # Nested target path collision (metadata scalar + metadata.language nested)
    colliding = TargetPayloadMappingConfig(
        mapping_key="collide_v1",
        name="Colliding Map",
        field_mappings=[
            PayloadFieldMapping(
                target_path="metadata",
                source_kind="static",
                value_type="string",
                default_value="scalar",
            ),
            PayloadFieldMapping(
                target_path="metadata.language",
                source_kind="static",
                value_type="string",
                default_value="vi",
            ),
        ],
    )
    res_col = validate_all_turns_payload_mapping(colliding, turns=[turns_payload[0]])
    assert res_col.is_valid is False
    assert any(i.code == "PAYLOAD_TARGET_PATH_COLLISION" for i in res_col.issues)


# --- Final Hardening F01 (IA403-01) & F02 (IA403-02) Negative & Positive Tests ---


def test_f01_ia403_01_generated_duplicate_and_unheaded_keys_never_collide_with_real_headers() -> (
    None
):
    """IA403-01: real headers colliding with generated duplicate/unheaded keys never overwrite."""
    profile = build_company_six_field_template_profile()

    # 1. Exact audit reproduction: ['id', 'custom_preconds', 'custom_nlp_sample',
    #    'custom_nlp_sample', 'custom_nlp_sample__col_4']
    wb1 = openpyxl.Workbook()
    ws1 = wb1.active
    assert ws1 is not None
    ws1.title = "Test data"
    ws1.append(
        [
            "id",
            "custom_preconds",
            "custom_nlp_sample",
            "custom_nlp_sample",
            "custom_nlp_sample__col_4",
        ]
    )
    ws1.append(["a", "$RESET", "first", "second", "third"])
    buf1 = io.BytesIO()
    wb1.save(buf1)

    prev1 = parse_workbook_with_profile(
        raw_bytes=buf1.getvalue(),
        filename="f01_dup_collision_after.xlsx",
        profile=profile,
        sheet_name="Test data",
    )
    assert prev1.can_publish is False
    assert "DUPLICATE_HEADER" in {i.code for i in prev1.row_issues}
    raw_vals1 = list(prev1.raw_rows[0].raw_fields.values())
    assert "first" in raw_vals1
    assert "second" in raw_vals1
    assert "third" in raw_vals1

    # 2. Reverse ordering + case variant: real header 'Custom_NLP_Sample__col_5' BEFORE duplicates
    wb2 = openpyxl.Workbook()
    ws2 = wb2.active
    assert ws2 is not None
    ws2.title = "Test data"
    ws2.append(
        [
            "id",
            "custom_preconds",
            "Custom_NLP_Sample__col_5",
            "custom_nlp_sample",
            "custom_nlp_sample",
        ]
    )
    ws2.append(["b", "$RESET", "real_third", "first_v", "second_v"])
    buf2 = io.BytesIO()
    wb2.save(buf2)

    prev2 = parse_workbook_with_profile(
        raw_bytes=buf2.getvalue(),
        filename="f01_dup_collision_before.xlsx",
        profile=profile,
        sheet_name="Test data",
    )
    assert prev2.can_publish is False
    assert "DUPLICATE_HEADER" in {i.code for i in prev2.row_issues}
    raw_vals2 = list(prev2.raw_rows[0].raw_fields.values())
    assert "real_third" in raw_vals2
    assert "first_v" in raw_vals2
    assert "second_v" in raw_vals2

    # 3. Real header colliding with generated unheaded key '__unheaded_col_4' (both orderings)
    wb3 = openpyxl.Workbook()
    ws3 = wb3.active
    assert ws3 is not None
    ws3.title = "Test data"
    ws3.append(["id", "custom_preconds", "custom_nlp_sample", None, "__unheaded_col_4"])
    ws3.append(["c", "$RESET", "prompt_c", "unheaded_val", "real_col_val"])
    buf3 = io.BytesIO()
    wb3.save(buf3)

    prev3 = parse_workbook_with_profile(
        raw_bytes=buf3.getvalue(),
        filename="f01_unheaded_collision.xlsx",
        profile=profile,
        sheet_name="Test data",
    )
    assert prev3.can_publish is False
    assert "UNHEADED_COLUMN_DATA" in {i.code for i in prev3.row_issues}
    raw_vals3 = list(prev3.raw_rows[0].raw_fields.values())
    assert "unheaded_val" in raw_vals3
    assert "real_col_val" in raw_vals3


def test_f02_ia403_02_empty_metadata_validated_with_inheritance_reset_and_defaults() -> None:
    """IA403-02: empty metadata validates schema; inheritance, reset & defaults work."""
    profile = build_company_six_field_template_profile()

    # 1. Required metadata schema + row with $RESET only (empty metadata) -> MUST block!
    req_schema = MetadataSchemaConfig(
        schema_key="req_meta_v1",
        name="Required Metadata",
        fields=[
            MetadataFieldSpec(name="external_user_id", field_type="string", required=True),
            MetadataFieldSpec(
                name="language",
                field_type="string",
                required=False,
                has_default=True,
                default_value="vi",
            ),
        ],
    )
    wb_empty = openpyxl.Workbook()
    ws_e = wb_empty.active
    assert ws_e is not None
    ws_e.title = "Test data"
    ws_e.append(["id", "custom_preconds", "custom_nlp_sample"])
    ws_e.append(["R1", "$RESET", "First turn with no metadata"])
    buf_e = io.BytesIO()
    wb_empty.save(buf_e)

    prev_empty_req = parse_workbook_with_profile(
        raw_bytes=buf_e.getvalue(),
        filename="empty_meta_req.xlsx",
        profile=profile,
        sheet_name="Test data",
        metadata_schema=req_schema,
    )
    assert prev_empty_req.can_publish is False
    assert "METADATA_REQUIRED_MISSING" in {i.code for i in prev_empty_req.row_issues}

    # 2. Optional-only + default schema + empty metadata -> VALID and default applied!
    opt_schema = MetadataSchemaConfig(
        schema_key="opt_meta_v1",
        name="Optional Default Metadata",
        fields=[
            MetadataFieldSpec(
                name="language",
                field_type="string",
                required=True,
                has_default=True,
                default_value="vi",
            ),
            MetadataFieldSpec(name="notes", field_type="string", required=False),
        ],
    )
    prev_opt = parse_workbook_with_profile(
        raw_bytes=buf_e.getvalue(),
        filename="empty_meta_opt.xlsx",
        profile=profile,
        sheet_name="Test data",
        metadata_schema=opt_schema,
    )
    assert prev_opt.can_publish is True
    assert prev_opt.compiled_conversations[0].resolved_metadata["language"] == "vi"
    assert prev_opt.compiled_conversations[0].turns[0].resolved_metadata["language"] == "vi"

    # 3. Continuation inherits valid conv1 metadata (no false failure), but $RESET does NOT inherit!
    wb_inh = openpyxl.Workbook()
    ws_p = wb_inh.active
    assert ws_p is not None
    ws_p.title = "PRECONDITIONS"
    ws_p.append(["key", "json"])
    ws_p.append(["_USER_METADATA_OK", '{"external_user_id":"syn_u1"}'])
    ws_d = wb_inh.create_sheet("Test data")
    ws_d.append(["id", "custom_preconds", "custom_nlp_sample"])
    ws_d.append(["T1", "$RESET _USER_METADATA_OK", "Turn 1 valid"])
    ws_d.append(["T2", "", "Turn 2 continues conv 1 (inherits metadata)"])
    ws_d.append(["T3", "$RESET", "Turn 3 new isolated session with NO metadata -> MUST block"])
    buf_inh = io.BytesIO()
    wb_inh.save(buf_inh)

    prev_inh = parse_workbook_with_profile(
        raw_bytes=buf_inh.getvalue(),
        filename="inherit_and_reset.xlsx",
        profile=profile,
        sheet_name="Test data",
        metadata_schema=req_schema,
    )
    assert prev_inh.can_publish is False
    conv1, conv2 = prev_inh.compiled_conversations
    assert conv1.has_blocking_issues is False
    assert conv1.turns[0].resolved_metadata == {"external_user_id": "syn_u1", "language": "vi"}
    assert conv1.turns[1].resolved_metadata == {"external_user_id": "syn_u1", "language": "vi"}
    assert conv2.has_blocking_issues is True
    assert any(
        i.row_number == 4 and i.code == "METADATA_REQUIRED_MISSING" for i in prev_inh.row_issues
    )


def test_p52_structured_uat_workbook_3sheet_grouping_and_reset() -> None:
    """R05/AC04/AC05: Structured 3-sheet UAT workbook with default_metadata_json, traceability_ref,
    explicit conversation grouping, and mid-case $RESET compiles cleanly with 0 blockers."""
    from vieval_core.workbook_profiles import build_structured_uat_workbook_profile

    wb = openpyxl.Workbook()
    ws_p = wb.active
    assert ws_p is not None
    ws_p.title = "PRECONDITIONS"
    ws_p.append(["precondition_key", "description", "session_policy", "default_metadata_json"])
    ws_p.append(["$RESET", "New isolated session", "new_session", '{"has_reset_marker": true}'])
    ws_p.append(["USER_U1", "Sample user 1", "continue_or_new", '{"user_id": "u1", "city": "HN"}'])

    ws_d = wb.create_sheet("Test data")
    ws_d.append(
        [
            "case_key",
            "conversation_key",
            "turn_index",
            "category",
            "precondition",
            "input_payload",
            "expected_behavior",
            "traceability_ref",
        ]
    )
    ws_d.append(["C-01", "C-01", 1, "normal", "USER_U1", "Hello", "Greet politely", "TR-01"])
    ws_d.append(["C-02", "C-02", 1, "multi", "USER_U1", "Turn 1", "Ask follow-up", "TR-02"])
    ws_d.append(["C-02", "C-02", 2, "multi", None, "Turn 2", "Confirm", "TR-02"])
    ws_d.append(["C-RST", "C-RST", 1, "reset", "USER_U1", "Remember X", "Ack X", "TR-03"])
    ws_d.append(["C-RST", "C-RST", 2, "reset", "$RESET", "What was X?", "Do not recall X", "TR-03"])

    ws_t = wb.create_sheet("Traceability")
    ws_t.append(["traceability_ref", "requirement_id", "source_doc"])
    ws_t.append(["TR-01", "REQ-1", "spec.md"])
    ws_t.append(["TR-02", "REQ-2", "spec.md"])
    ws_t.append(["TR-03", "REQ-3", "spec.md"])

    buf = io.BytesIO()
    wb.save(buf)

    prev = parse_workbook_with_profile(
        raw_bytes=buf.getvalue(),
        filename="structured_uat.xlsx",
        profile=build_structured_uat_workbook_profile(),
        sheet_name="Test data",
    )
    assert prev.can_publish is True
    assert prev.blocking_issue_count == 0
    assert prev.warning_count == 0
    assert prev.conversation_count == 3
    assert prev.total_rows == 5
    assert prev.valid_row_count == 5
    rst_conv = prev.compiled_conversations[2]
    assert rst_conv.conversation_key == "C-RST"
    assert len(rst_conv.turns) == 2
    assert rst_conv.turns[1].resolved_metadata.get("has_reset_marker") is True
    assert len(rst_conv.turns[0].traceability_links) == 1
    assert rst_conv.turns[0].traceability_links[0].requirement_id == "REQ-3"
