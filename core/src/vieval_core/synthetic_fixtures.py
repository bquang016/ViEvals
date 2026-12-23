"""Synthetic Fixtures & Dual Independent Target Schemas for Phase 4.0 (CP10, P40-AC21, AC25).

100% synthetic local data — zero real company IDs, URLs, credentials, or private locations.
Provides:
1. Synthetic FoodGo-style mock schema, metadata profile, payload mapping, and multi-sheet workbook.
2. Independent IT Helpdesk Assistant JSON Target (DR-06 proposed default, zero FoodGo/Langfuse).
3. Scale workbook generator (100 / 1,000 rows) for P40-AC22 import+preview benchmark.
4. Sanitized malformed card JSON control-char fixture (CP09) & 13-col P7 output contract sample.
"""

from __future__ import annotations

import io
from typing import Any

import openpyxl

from vieval_core.metadata_schema import (
    MetadataFieldSpec,
    MetadataSchemaConfig,
    PayloadFieldMapping,
    TargetPayloadMappingConfig,
)
from vieval_core.workbook_profiles import (
    ImportProfileConfig,
    build_company_six_field_template_profile,
    build_helpdesk_template_profile,
)

# Sanitized synthetic malformed card JSON containing an unescaped control char (\x07)
SYNTHETIC_MALFORMED_CARD_JSON = '{"card_type":"restaurant_list","title":"Synthetic\x07Bistro"}'

# P7 13-column output contract reference columns (documentation & synthetic contract fixture only)
P7_REPORT_13_COLUMNS: tuple[str, ...] = (
    "user_id",
    "section_name",
    "custom_precond",
    "custom_nlp_sample",
    "custom_nlp_expected_dialog",
    "sheet_name",
    "actual_chatbot_response",
    "card_render_object",
    "custom_actual_chatbot_suggestion",
    "trace_id",
    "eval_final_status",
    "eval_pic",
    "eval_final_reason",
)


def build_foodgo_synthetic_metadata_schema() -> MetadataSchemaConfig:
    """Configurable FoodGo-style synthetic user metadata schema (CP05, CP10)."""
    return MetadataSchemaConfig(
        schema_key="foodgo_user_metadata_v1",
        name="FoodGo-style Synthetic User Metadata",
        version_number=1,
        description=(
            "Synthetic food-delivery user metadata schema (configurable, not Core hardcoded)."
        ),
        allow_additional_properties=True,
        fields=[
            MetadataFieldSpec(
                name="external_user_id",
                field_type="string",
                required=True,
                description="Synthetic external user identifier",
            ),
            MetadataFieldSpec(
                name="language",
                field_type="string",
                required=False,
                has_default=True,
                default_value="vi",
            ),
            MetadataFieldSpec(
                name="current_location",
                field_type="object",
                required=True,
                properties=[
                    MetadataFieldSpec(name="lat", field_type="number", required=True),
                    MetadataFieldSpec(name="long", field_type="number", required=True),
                    MetadataFieldSpec(name="title", field_type="string", required=True),
                ],
            ),
            MetadataFieldSpec(
                name="dietary_tags",
                field_type="array",
                required=False,
                items=MetadataFieldSpec(name="tag", field_type="string"),
            ),
        ],
    )


def build_foodgo_synthetic_payload_mapping() -> TargetPayloadMappingConfig:
    """Synthetic FoodGo-style target payload mapping (CP08, CP10)."""
    return TargetPayloadMappingConfig(
        mapping_key="foodgo_rest_payload_v1",
        name="FoodGo-style Synthetic REST Payload",
        version_number=1,
        adapter_type="rest",
        base_template={"channel": "synthetic_mobile_app"},
        field_mappings=[
            PayloadFieldMapping(
                target_path="message",
                source_kind="input_text",
                value_type="string",
                required=True,
            ),
            PayloadFieldMapping(
                target_path="session_id",
                source_kind="session_id_placeholder",
                value_type="string",
                required=True,
            ),
            PayloadFieldMapping(
                target_path="metadata.external_user_id",
                source_kind="metadata_path",
                source_path="external_user_id",
                value_type="string",
                required=True,
            ),
            PayloadFieldMapping(
                target_path="metadata.language",
                source_kind="metadata_path",
                source_path="language",
                value_type="string",
                required=False,
                has_default=True,
                default_value="vi",
            ),
            PayloadFieldMapping(
                target_path="metadata.current_location",
                source_kind="metadata_path",
                source_path="current_location",
                value_type="object",
                required=True,
            ),
        ],
    )


def build_it_helpdesk_metadata_schema() -> MetadataSchemaConfig:
    """Independent IT Helpdesk Assistant metadata schema (DR-06 proposed default, P40-AC21)."""
    return MetadataSchemaConfig(
        schema_key="it_helpdesk_context_v1",
        name="IT Helpdesk Assistant Ticket Context",
        version_number=1,
        description="Independent JSON AI target schema with zero FoodGo/Langfuse dependency.",
        allow_additional_properties=False,
        fields=[
            MetadataFieldSpec(name="employee_id", field_type="string", required=True),
            MetadataFieldSpec(name="department", field_type="string", required=True),
            MetadataFieldSpec(
                name="priority",
                field_type="integer",
                required=True,
                has_default=True,
                default_value=2,
            ),
            MetadataFieldSpec(name="device_os", field_type="string", required=True),
            MetadataFieldSpec(
                name="vpn_connected",
                field_type="boolean",
                required=False,
                has_default=True,
                default_value=False,
            ),
            MetadataFieldSpec(
                name="installed_tools",
                field_type="array",
                required=False,
                items=MetadataFieldSpec(name="tool", field_type="string"),
            ),
        ],
    )


def build_it_helpdesk_payload_mapping() -> TargetPayloadMappingConfig:
    """Independent IT Helpdesk Assistant JSON target payload mapping (P40-AC21)."""
    return TargetPayloadMappingConfig(
        mapping_key="it_helpdesk_json_payload_v1",
        name="IT Helpdesk Assistant JSON Target Payload",
        version_number=1,
        adapter_type="rest",
        base_template={"schema_version": "2026-01", "response_format": "structured_json"},
        field_mappings=[
            PayloadFieldMapping(
                target_path="query",
                source_kind="input_text",
                value_type="string",
                required=True,
            ),
            PayloadFieldMapping(
                target_path="ticket_session_id",
                source_kind="session_id_placeholder",
                value_type="string",
                required=True,
            ),
            PayloadFieldMapping(
                target_path="ticket_context.employee_id",
                source_kind="metadata_path",
                source_path="employee_id",
                value_type="string",
                required=True,
            ),
            PayloadFieldMapping(
                target_path="ticket_context.department",
                source_kind="metadata_path",
                source_path="department",
                value_type="string",
                required=True,
            ),
            PayloadFieldMapping(
                target_path="ticket_context.priority",
                source_kind="metadata_path",
                source_path="priority",
                value_type="integer",
                required=True,
            ),
            PayloadFieldMapping(
                target_path="ticket_context.device_os",
                source_kind="metadata_path",
                source_path="device_os",
                value_type="string",
                required=True,
            ),
        ],
    )


def build_synthetic_foodgo_workbook_bytes() -> bytes:
    """Generate a synthetic multi-sheet XLSX workbook matching the 6-field company template."""
    wb = openpyxl.Workbook()
    ws_pre = wb.active
    assert ws_pre is not None
    ws_pre.title = "PRECONDITIONS"
    ws_pre.append(["key", "json"])
    ws_pre.append(
        [
            "_USER_METADATA_SYN_A",
            '{"external_user_id":"syn_user_001","language":"vi",'
            '"current_location":{"lat":10.77,"long":106.70,"title":"Synthetic District 1"},'
            '"dietary_tags":["no_peanut"]}',
        ]
    )
    ws_pre.append(
        [
            "_USER_METADATA_SYN_B",
            '{"external_user_id":"syn_user_001","language":"en",'
            '"current_location":{"lat":21.02,"long":105.85,"title":"Synthetic Old Quarter"}}',
        ]
    )

    ws_data = wb.create_sheet("Test data")
    ws_data.append(
        [
            "id",
            "section_name",
            "custom_preconds",
            "custom_nlp_sample",
            "custom_nlp_expected_dialog",
            "flow",
            "extra_notes",
        ]
    )
    # Conversation 1 (2 turns): $RESET + continuation row
    ws_data.append(
        [
            "FG-SYN-001",
            "Weather & Lunch Recommendation",
            "$RESET _USER_METADATA_SYN_A",
            "Troi mua goi y mon nong gan day",
            "Suggest hot dishes nearby respecting weather rule O1",
            "recommendation_weather_o1",
            "synthetic_note_1",
        ]
    )
    ws_data.append(
        [
            "FG-SYN-002",
            "Weather & Lunch Recommendation",
            "",
            "Chon quan thu nhat va giao nhanh",
            "Confirm restaurant selection using previous conversation context",
            "recommendation_weather_o1",
            "synthetic_note_2",
        ]
    )
    # Conversation 2: SAME external_user_id (syn_user_001) + $RESET -> independent session!
    ws_data.append(
        [
            "FG-SYN-003",
            "Independent Reset Same User",
            "$RESET _USER_METADATA_SYN_B",
            "Find vegetarian soup near me",
            "Start fresh isolated session with no prior order context",
            "search_vegetarian",
            "synthetic_note_3",
        ]
    )

    ws_trace = wb.create_sheet("Traceability")
    ws_trace.append(["case_id", "rule_id", "requirement_id", "expected_flow", "source_version"])
    ws_trace.append(
        ["FG-SYN-001", "RULE-O1", "REQ-WEATHER-01", "recommendation_weather_o1", "v1.0"]
    )
    ws_trace.append(
        ["FG-SYN-001", "RULE-ALLERGY", "REQ-DIET-02", "recommendation_weather_o1", "v1.0"]
    )
    ws_trace.append(["FG-SYN-003", "RULE-VEG", "REQ-DIET-05", "search_vegetarian", "v1.0"])

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def build_synthetic_it_helpdesk_workbook_bytes() -> bytes:
    """Generate an independent IT Helpdesk Assistant multi-sheet workbook (P40-AC21, AC33)."""
    wb = openpyxl.Workbook()
    ws_ctx = wb.active
    assert ws_ctx is not None
    ws_ctx.title = "CONTEXT_PROFILES"
    ws_ctx.append(["key", "json"])
    ws_ctx.append(
        [
            "_TICKET_CTX_ENG",
            '{"employee_id":"EMP-SYN-101","department":"Engineering","priority":1,'
            '"device_os":"Windows 11","vpn_connected":false,"installed_tools":["git","docker"]}',
        ]
    )

    ws_cases = wb.create_sheet("Helpdesk Cases")
    ws_cases.append(
        [
            "case_ref",
            "category",
            "setup_markers",
            "employee_query",
            "expected_resolution",
            "expected_queue",
            "ticket_tag",
        ]
    )
    ws_cases.append(
        [
            "HD-001",
            "VPN Access",
            "#NEW_TICKET_SESSION _TICKET_CTX_ENG",
            "Cannot connect to corporate VPN after password rotation",
            "Provide VPN profile refresh steps and verify MFA token",
            "network_l1",
            "vpn_auth",
        ]
    )
    ws_cases.append(
        [
            "HD-002",
            "VPN Access",
            "",
            "Still getting error 412 after refreshing token",
            "Escalate to network_l2 with diagnostic bundle request",
            "network_l2",
            "vpn_escalation",
        ]
    )

    ws_pol = wb.create_sheet("Policy Matrix")
    ws_pol.append(["case_id", "rule_id", "requirement_id", "expected_flow", "source_version"])
    ws_pol.append(["HD-001", "IT-SEC-01", "REQ-VPN-AUTH", "network_l1", "v2.0"])
    ws_pol.append(["HD-002", "IT-ESC-02", "REQ-L2-ESCALATE", "network_l2", "v2.0"])

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def generate_synthetic_scale_workbook_bytes(num_rows: int) -> bytes:
    """Generate a synthetic N-row (100 / 1,000) multi-sheet workbook for P40-AC22 benchmark."""
    wb = openpyxl.Workbook(write_only=True)
    ws_pre = wb.create_sheet("PRECONDITIONS")
    ws_pre.append(["key", "json"])
    ws_pre.append(
        [
            "_USER_METADATA_BENCH",
            '{"external_user_id":"syn_bench_user","language":"vi",'
            '"current_location":{"lat":10.77,"long":106.70,"title":"Synthetic Hub"}}',
        ]
    )

    ws_data = wb.create_sheet("Test data")
    ws_data.append(
        [
            "id",
            "section_name",
            "custom_preconds",
            "custom_nlp_sample",
            "custom_nlp_expected_dialog",
            "flow",
            "batch_tag",
        ]
    )
    for i in range(1, num_rows + 1):
        # Every 2 rows starts a new conversation with $RESET
        is_reset = (i % 2) == 1
        precond = "$RESET _USER_METADATA_BENCH" if is_reset else ""
        ws_data.append(
            [
                f"BENCH-{i:04d}",
                f"Synthetic Section {(i - 1) // 2 + 1}",
                precond,
                f"Synthetic user turn prompt #{i}",
                f"Expected response behavior #{i}",
                "synthetic_flow_a" if is_reset else "synthetic_flow_b",
                f"tag_{i % 5}",
            ]
        )

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def build_synthetic_foodgo_mock_bundle() -> dict[str, Any]:
    """Return complete synthetic FoodGo-style mock bundle (schemas + profile + fixtures)."""
    profile: ImportProfileConfig = build_company_six_field_template_profile()
    return {
        "target_id": "synthetic_foodgo_mock",
        "profile": profile.model_dump(),
        "metadata_schema": build_foodgo_synthetic_metadata_schema().model_dump(),
        "payload_mapping": build_foodgo_synthetic_payload_mapping().model_dump(),
        "sample_response_schema": {
            "type": "object",
            "properties": {
                "actual_chatbot_response": {"type": "string"},
                "card_render_object": {"type": ["object", "string", "null"]},
                "trace_id": {"type": "string"},
            },
            "required": ["actual_chatbot_response"],
        },
        "malformed_card_fixture": SYNTHETIC_MALFORMED_CARD_JSON,
    }


def build_synthetic_it_helpdesk_mock_bundle() -> dict[str, Any]:
    """Return independent IT Helpdesk Assistant JSON mock bundle (DR-06 proposed default)."""
    profile: ImportProfileConfig = build_helpdesk_template_profile()
    return {
        "target_id": "synthetic_it_helpdesk_json",
        "requires_langfuse": False,
        "profile": profile.model_dump(),
        "metadata_schema": build_it_helpdesk_metadata_schema().model_dump(),
        "payload_mapping": build_it_helpdesk_payload_mapping().model_dump(),
        "sample_response_schema": {
            "type": "object",
            "properties": {
                "resolution_summary": {"type": "string"},
                "suggested_kb_articles": {"type": "array", "items": {"type": "string"}},
                "escalation_required": {"type": "boolean"},
            },
            "required": ["resolution_summary", "escalation_required"],
        },
    }
