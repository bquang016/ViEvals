"""Phase 4.1 Core Execution Engine unit tests (P41-D01..D10, P41-AC07, AC21, AC25, AC26, AC28)."""

from __future__ import annotations

import json
from decimal import Decimal

import pytest
from pydantic import ValidationError

from vieval_core.capabilities import AdapterCapabilities
from vieval_core.execution_engine import (
    DEFAULT_CONCURRENCY,
    DEFAULT_LEASE_DURATION_SEC,
    DEFAULT_LEASE_HEARTBEAT_SEC,
    DEFAULT_MAX_SAFE_RETRIES,
    DEFAULT_REQUEST_TIMEOUT_SEC,
    ExecutionPolicyConfig,
    OfflineImportMapping,
    SyntheticTargetExecutor,
    classify_target_cost,
    decide_execution_retry,
    parse_offline_responses,
    parse_raw_response_payload,
    redact_preview_text,
    validate_run_lifecycle_transition,
)


def test_p41_approved_defaults_and_judge_locked() -> None:
    pol = ExecutionPolicyConfig()
    assert pol.concurrency_limit == DEFAULT_CONCURRENCY == 5
    assert pol.request_timeout_sec == DEFAULT_REQUEST_TIMEOUT_SEC == 30.0
    assert pol.max_safe_retries == DEFAULT_MAX_SAFE_RETRIES == 2
    assert pol.lease_duration_sec == DEFAULT_LEASE_DURATION_SEC == 90
    assert pol.lease_heartbeat_sec == DEFAULT_LEASE_HEARTBEAT_SEC == 10
    assert pol.judge_enabled is False

    with pytest.raises(ValidationError, match="judge_enabled"):
        ExecutionPolicyConfig(judge_enabled=True)


def test_p41_ac21_retry_and_side_effect_safety() -> None:
    safe_caps = AdapterCapabilities(has_business_side_effects=False, supports_idempotency_key=False)
    se_no_idem = AdapterCapabilities(has_business_side_effects=True, supports_idempotency_key=False)
    se_with_idem = AdapterCapabilities(
        has_business_side_effects=True, supports_idempotency_key=True
    )

    # Validation / auth 4xx never retried
    d400 = decide_execution_retry(
        error_code="HTTP_400", http_status=400, capabilities=safe_caps, attempt_no=1
    )
    assert d400.action == "fail"

    # Safe target transient error -> bounded retry up to max_safe_retries=2
    assert (
        decide_execution_retry(
            error_code="HTTP_503", http_status=503, capabilities=safe_caps, attempt_no=1
        ).action
        == "retry"
    )
    assert (
        decide_execution_retry(
            error_code="HTTP_503", http_status=503, capabilities=safe_caps, attempt_no=3
        ).action
        == "fail"
    )

    # Side-effect target without idempotency key on ambiguous timeout -> UNCERTAIN (no blind replay)
    d_unc = decide_execution_retry(
        error_code="TIMEOUT", http_status=None, capabilities=se_no_idem, attempt_no=1
    )
    assert d_unc.action == "uncertain"
    assert d_unc.reason_code == "SIDE_EFFECT_OUTCOME_UNCERTAIN"

    # Side-effect target WITH confirmed idempotency key -> safe bounded retry allowed
    d_idem = decide_execution_retry(
        error_code="TIMEOUT", http_status=None, capabilities=se_with_idem, attempt_no=1
    )
    assert d_idem.action == "retry"


def test_p41_lifecycle_transitions_idempotent() -> None:
    assert validate_run_lifecycle_transition("draft", "start") == ("running", True)
    assert validate_run_lifecycle_transition("running", "start") == ("running", False)
    assert validate_run_lifecycle_transition("running", "pause") == ("paused", True)
    assert validate_run_lifecycle_transition("paused", "pause") == ("paused", False)
    assert validate_run_lifecycle_transition("paused", "resume") == ("running", True)
    assert validate_run_lifecycle_transition("running", "cancel") == ("cancelled", True)
    assert validate_run_lifecycle_transition("cancelled", "cancel") == ("cancelled", False)
    with pytest.raises(ValueError):
        validate_run_lifecycle_transition("completed", "pause")


def test_p41_ac25_cost_classification_unknown_never_zero() -> None:
    cls_syn, cost_syn = classify_target_cost(run_mode="mock", adapter_config={})
    assert cls_syn == "synthetic_zero"
    assert cost_syn == Decimal("0")

    cls_unk, cost_unk = classify_target_cost(
        run_mode="mock", adapter_config={"simulated_cost_mode": "unknown"}
    )
    assert cls_unk == "unknown"
    assert cost_unk is None  # Unknown is NEVER $0


def test_p41_ac07_ac10_ac26_dual_synthetic_targets_isolation_and_malformed_raw() -> None:
    executor = SyntheticTargetExecutor()

    # Same user_id across two distinct sessions must stay completely isolated
    res1, raw1 = executor.invoke(
        target_kind="foodgo_synthetic",
        adapter_type="langflow",
        payload={"input_value": "Dat pho bo", "metadata": {"external_user_id": "u_same"}},
        session_id="sess_A",
        turn_index=1,
    )
    res2, _ = executor.invoke(
        target_kind="foodgo_synthetic",
        adapter_type="langflow",
        payload={"input_value": "Them nuoc cam", "metadata": {"external_user_id": "u_same"}},
        session_id="sess_A",
        turn_index=2,
    )
    res3, _ = executor.invoke(
        target_kind="foodgo_synthetic",
        adapter_type="langflow",
        payload={"input_value": "Dat bun cha", "metadata": {"external_user_id": "u_same"}},
        session_id="sess_B",
        turn_index=1,
    )
    assert res1.response_json is not None and res1.response_json["session_turn_count"] == 1
    assert res2.response_json is not None and res2.response_json["session_turn_count"] == 2
    assert res3.response_json is not None and res3.response_json["session_turn_count"] == 1
    assert parse_raw_response_payload(raw1)[1] == "ok"

    # Independent IT Helpdesk JSON target (#NEW_TICKET_SESSION)
    it_res, _ = executor.invoke(
        target_kind="it_helpdesk_json",
        adapter_type="rest",
        payload={
            "ticket_context": {"employee_id": "E-101", "department": "infra"},
            "query": "Urgent VPN outage",
        },
        session_id="sess_IT_1",
        turn_index=1,
    )
    assert it_res.response_json is not None
    assert it_res.response_json["escalation_required"] is True
    assert "KB-INFRA-001" in it_res.response_json["suggested_kb_articles"]

    # Malformed JSON raw preservation (R20)
    bad_res, bad_raw = executor.invoke(
        target_kind="foodgo_synthetic",
        adapter_type="rest",
        payload={"input_value": "test"},
        session_id="sess_malformed",
        turn_index=1,
        fault_config={"mode": "malformed_json"},
    )
    assert bad_res.status_code == 200
    parsed_obj, p_status = parse_raw_response_payload(bad_raw)
    assert parsed_obj is None
    assert p_status == "malformed_json"
    assert b"\x07broken" in bad_raw

    # Secret/PII preview redaction
    redacted = redact_preview_text("Bearer supersecret123 email qa.user@corp.local 0912345678")
    assert "supersecret123" not in redacted
    assert "qa.user@corp.local" not in redacted
    assert "0912345678" not in redacted


def test_p41_ac28_offline_response_parser_strict_matching() -> None:
    payload = json.dumps(
        [
            {
                "external_case_key": "CASE-1",
                "turn_index": 1,
                "actual_response": "Hello offline",
                "trace_id": "tr_ext_001",
                "eval_final_status": "PASS",
            },
            {
                "external_case_key": "CASE-1",
                "turn_index": 1,
                "actual_response": "Duplicate ambiguous row",
            },
            {
                "external_case_key": "CASE-UNKNOWN",
                "turn_index": 1,
                "actual_response": "Unmatched case",
            },
        ]
    ).encode("utf-8")
    res = parse_offline_responses(
        file_bytes=payload,
        file_format="json",
        mapping=OfflineImportMapping(),
        valid_case_turn_keys={("CASE-1", 1)},
    )
    assert len(res.rows) == 1
    assert res.rows[0].external_verdict_raw == "PASS"
    assert res.rows[0].trace_ref_id == "tr_ext_001"
    codes = {i.code for i in res.issues}
    assert "OFFLINE_AMBIGUOUS_DUPLICATE_ROW" in codes
    assert "OFFLINE_UNMATCHED_CASE_TURN" in codes
