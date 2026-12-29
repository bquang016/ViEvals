"""Phase 4.2 Core Trace Collector unit tests (R01-R10, AC01-AC07, TC01-TC14)."""

from __future__ import annotations

import json

import httpx
import pytest
from pydantic import ValidationError

from vieval_core.trace_collector import (
    LIVE_TRACE_LOCKED_P42,
    MockLangfuseTraceConnector,
    NoTraceConnector,
    TraceConnectorConfig,
    TraceCorrelationQuery,
    TraceExtractionFieldSpec,
    TraceExtractionProfileConfig,
    build_default_langfuse_extraction_profile,
    build_it_helpdesk_extraction_profile,
    compute_extraction_profile_hash,
    correlate_trace_candidates,
    evaluate_jsonpath,
    extract_and_normalize_trace,
    parse_offline_trace_import,
    redact_trace_payload,
)


def test_r01_r02_connector_config_validation_and_live_lock() -> None:
    assert LIVE_TRACE_LOCKED_P42 is True

    # Embedded credentials in URL forbidden
    with pytest.raises(ValidationError):
        TraceConnectorConfig(base_url="http://user:pass@127.0.0.1:8080")
    with pytest.raises(ValidationError):
        TraceConnectorConfig(base_url="http://127.0.0.1:8080?api_key=secret123")

    # Auth headers forbidden in non-secret config
    with pytest.raises(ValidationError):
        TraceConnectorConfig(static_headers={"Authorization": "Bearer sk-123"})

    # Live calls blocked by health_check and fetch_trace
    live_cfg = TraceConnectorConfig(allow_live_calls=True)
    conn = MockLangfuseTraceConnector(live_cfg)
    hc = conn.health_check()
    assert hc["ok"] is False
    assert hc["error_code"] == "LIVE_TRACE_LOCKED_P42"
    assert hc["live_calls"] == 0

    q = TraceCorrelationQuery(
        run_id="r1",
        case_execution_id="ce1",
        turn_execution_id="te1",
        turn_index=1,
        session_id="sess-1",
    )
    res = conn.fetch_trace(q)
    assert res.outcome == "error"
    assert res.error_code == "LIVE_TRACE_LOCKED_P42"

    # NoTraceConnector (AC07)
    no_conn = NoTraceConnector()
    assert no_conn.health_check()["ok"] is True
    assert no_conn.fetch_trace(q).outcome == "not_configured"


def test_r03_ac01_ac02_strict_correlation_no_user_id_inference_and_reset_isolation() -> None:
    # Two $RESET sessions share the exact same user_id ("user-shared-01")
    q_sess_a = TraceCorrelationQuery(
        run_id="run-1",
        case_execution_id="ce-A",
        turn_execution_id="te-A-1",
        turn_index=1,
        attempt_no=1,
        session_id="sess-reset-A",
        request_correlation_id="corr-A-1",
        user_id_for_audit_only="user-shared-01",
    )

    # Candidate belongs to a DIFFERENT $RESET session with the SAME user_id
    decoy_sess_b = {
        "id": "trace-B-1",
        "sessionId": "sess-reset-B",
        "userId": "user-shared-01",
        "metadata": {
            "run_id": "run-1",
            "case_execution_id": "ce-B",
            "turn_index": 1,
            "attempt_no": 1,
        },
        "output": {"response_text": "Response from session B"},
    }

    # Must NEVER match session B decoy via user_id
    miss = correlate_trace_candidates(q_sess_a, [decoy_sess_b])
    assert miss.status == "missing"
    assert miss.correlation_proof["user_id_inference_used"] is False
    assert miss.correlation_proof["rejected_candidates_count"] == 1
    assert "session_id_mismatch" in miss.correlation_proof["rejected_reasons"]

    # Now add the real trace for session A alongside decoy B -> picks A with proof
    real_sess_a = {
        "id": "trace-A-1",
        "sessionId": "sess-reset-A",
        "userId": "user-shared-01",
        "metadata": {
            "run_id": "run-1",
            "case_execution_id": "ce-A",
            "turn_index": 1,
            "attempt_no": 1,
            "request_correlation_id": "corr-A-1",
        },
        "output": {"response_text": "Response from session A"},
    }
    hit = correlate_trace_candidates(q_sess_a, [decoy_sess_b, real_sess_a])
    assert hit.status == "matched"
    assert hit.matched_trace_id == "trace-A-1"
    assert hit.correlation_proof["matched_by"] == "request_correlation_id"
    assert hit.correlation_proof["user_id_inference_used"] is False
    assert hit.correlation_proof["rejected_candidates_count"] == 1

    # Ambiguous match (2 distinct trace IDs with same correlation key) -> explicit ambiguous error
    dup_a = dict(real_sess_a)
    dup_a["id"] = "trace-A-1-duplicate"
    amb = correlate_trace_candidates(q_sess_a, [real_sess_a, dup_a])
    assert amb.status == "ambiguous"
    assert amb.error_code == "AMBIGUOUS_TRACE_CORRELATION"


def test_r04_r05_r06_jsonpath_lossless_nested_and_dual_presets() -> None:
    payload = {
        "id": "lf-001",
        "metadata": {
            "flow": "order_checkout",
            "last_turn_tools": ["cart_read", "promo_check"],
            "api_key": "sk-super-secret-value",
        },
        "output": {
            "response_text": "Đơn hàng của bạn đã sẵn sàng.",
            "card_items": [
                {"id": "c1", "price": 0, "active": False, "nested": {"tag": "zero-preserved"}}
            ],
            "suggestions": ["Thanh toán ngay", "Đổi địa chỉ"],
            "turn_facts": {
                "intent": "checkout",
                "info_user_gave": "địa chỉ A",
                "bot_offered": "Combo 1",
                "bot_asked": "Xác nhận?",
                "status": "ready",
            },
        },
        "observations": [
            {"type": "SPAN", "name": "router", "metadata": {"prompt_chars": 10}},
            {"type": "GENERATION", "name": "llm", "metadata": {"prompt_chars": 842}},
        ],
    }

    # Test JSONPath filter & lossless falsy values (0, False)
    ok_chars, chars_val = evaluate_jsonpath(
        payload, "$.observations[?(@.type=='GENERATION')].metadata.prompt_chars"
    )
    assert ok_chars is True
    assert chars_val == 842

    ok_price, price_val = evaluate_jsonpath(payload, "$.output.card_items[0].price")
    assert ok_price is True
    assert price_val == 0

    ok_active, active_val = evaluate_jsonpath(payload, "$.output.card_items[0].active")
    assert ok_active is True
    assert active_val is False

    # Extract with default Langfuse preset
    prof = build_default_langfuse_extraction_profile()
    h1 = compute_extraction_profile_hash(prof)
    assert len(h1) == 64

    raw_bytes = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    norm = extract_and_normalize_trace(raw_bytes, prof)
    assert norm.parse_status == "ok"
    assert norm.missing_evidence_flags == []
    ev = norm.normalized_evidence
    assert ev["observed_response"] == "Đơn hàng của bạn đã sẵn sàng."
    assert ev["observed_trace_flow"] == "order_checkout"
    assert ev["prompt_chars"] == 842
    assert ev["card_items"][0]["price"] == 0
    assert ev["card_items"][0]["active"] is False
    assert ev["turn_facts"]["intent"] == "checkout"
    assert ev["last_turn_tools"] == ["cart_read", "promo_check"]
    assert ev["evaluation_separated"] is True
    # Secret redaction enforced (R12)
    assert ev["observed_trace_metadata"]["api_key"] == "[REDACTED]"
    assert norm.redaction_summary["redacted_count"] >= 1

    # Independent IT Helpdesk JSON preset (zero FoodGo/Langfuse dependency)
    it_prof = build_it_helpdesk_extraction_profile()
    it_payload = {
        "metadata": {"routing_queue": "network_l2"},
        "output": {
            "resolution_summary": "Reset VPN profile",
            "suggested_kb_articles": ["KB-101"],
            "escalation_required": False,
        },
    }
    it_norm = extract_and_normalize_trace(json.dumps(it_payload).encode("utf-8"), it_prof)
    assert it_norm.parse_status == "ok"
    assert it_norm.normalized_evidence["observed_response"] == "Reset VPN profile"
    assert it_norm.normalized_evidence["observed_trace_flow"] == "network_l2"
    assert it_norm.normalized_evidence["custom_fields"]["escalation_required"] is False


def test_r07_r09_malformed_raw_json_preserved_and_missing_flags() -> None:
    prof = TraceExtractionProfileConfig(
        fields=[
            TraceExtractionFieldSpec(
                field_key="response_text",
                label="Response",
                category="response",
                source_mode="path",
                source_path="$.output.response_text",
                value_type="string",
                required=True,
            )
        ]
    )
    malformed = b'{"output": {"card_render_object": "bad\x07control", "broken": '
    norm = extract_and_normalize_trace(malformed, prof)
    assert norm.parse_status == "malformed_json"
    assert norm.raw_sha256 is not None
    assert "response_text" in norm.missing_evidence_flags
    assert "malformed_raw_trace_json" in norm.missing_evidence_flags
    assert norm.error_code == "MALFORMED_TRACE_JSON"


def test_r08_r10_r12_mock_http_connector_pii_redaction_and_offline_import() -> None:
    # PII redaction check
    sanitized, summary = redact_trace_payload(
        {"contact": "qa.user@example.com", "phone": "0912345678", "secret_key": "abc"},
        redact_pii_patterns=True,
    )
    assert sanitized["secret_key"] == "[REDACTED]"
    assert "[REDACTED_EMAIL]" in sanitized["contact"]
    assert "[REDACTED_PHONE]" in sanitized["phone"]
    assert summary["redacted_count"] == 3

    # Mock HTTP transport test (local-only, $0)
    def _handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "data": [
                    {
                        "id": "lf-http-1",
                        "sessionId": "sess-http-1",
                        "metadata": {"turn_index": 1, "attempt_no": 1},
                        "output": {"response_text": "Mock HTTP trace ok"},
                    }
                ]
            },
        )

    client = httpx.Client(transport=httpx.MockTransport(_handler))
    cfg = TraceConnectorConfig(
        connector_type="langfuse_mock",
        base_url="http://127.0.0.1:9999",
        use_http_mock=True,
    )
    from vieval_core.network_guard import NetworkPolicy

    conn = MockLangfuseTraceConnector(
        cfg,
        policy=NetworkPolicy(allow_external_cloud=False, allowed_origins=["http://127.0.0.1:9999"]),
        http_client=client,
    )
    q = TraceCorrelationQuery(
        run_id="r1",
        case_execution_id="ce1",
        turn_execution_id="te1",
        turn_index=1,
        attempt_no=1,
        session_id="sess-http-1",
    )
    res = conn.fetch_trace(q)
    assert res.outcome == "found"
    assert res.matched_trace_id == "lf-http-1"
    assert res.provenance == "mock_http_connector"

    # Offline JSONL with 1 valid + 1 malformed line
    jsonl_bytes = (
        b'{"id": "off-1", "session_id": "s1", "turn_index": 1, "output": {"response_text": "ok"}}\n'
        b'{"id": "broken-line"\n'
    )
    parsed = parse_offline_trace_import(jsonl_bytes)
    assert parsed.format_detected == "jsonl"
    assert len(parsed.records) == 2
    assert parsed.malformed_count == 1
    assert parsed.records[0].parse_status == "ok"
    assert parsed.records[1].parse_status == "malformed_json"


def test_ia420_01_contradictory_identifiers_and_malformed_indices_rejected() -> None:
    """Audit reproduction IA420-01: reject contradictions across all tiers & malformed indices."""
    q = TraceCorrelationQuery(
        run_id="run-1",
        case_execution_id="ce-1",
        turn_execution_id="te-1",
        turn_index=2,
        attempt_no=2,
        session_id="sess-A",
        request_correlation_id="corr-123",
        trace_ref_id="trace-123",
    )

    # 1. Matching trace_id with wrong attempt_no -> MUST be rejected
    bad_trace_attempt = {
        "id": "trace-123",
        "sessionId": "sess-A",
        "metadata": {"turn_index": 2, "attempt_no": 1},
    }
    res1 = correlate_trace_candidates(q, [bad_trace_attempt])
    assert res1.status == "missing"
    assert "attempt_no_mismatch" in res1.correlation_proof["rejected_reasons"]

    # 2. Matching request_correlation_id with wrong turn_index or attempt_no -> MUST be rejected
    bad_corr_turn = {
        "id": "trace-123",
        "sessionId": "sess-A",
        "metadata": {"request_correlation_id": "corr-123", "turn_index": 1, "attempt_no": 2},
    }
    res2 = correlate_trace_candidates(q, [bad_corr_turn])
    assert res2.status == "missing"
    assert "turn_index_mismatch" in res2.correlation_proof["rejected_reasons"]

    # 3. Invalid turn_index="invalid" & boolean attempt_no=True -> NO uncaught ValueError!
    malformed_idx = {
        "id": "trace-123",
        "sessionId": "sess-A",
        "metadata": {"turn_index": "invalid", "attempt_no": 2},
    }
    malformed_att = {
        "id": "trace-123",
        "sessionId": "sess-A",
        "metadata": {"turn_index": 2, "attempt_no": True},
    }
    res3 = correlate_trace_candidates(q, [malformed_idx, malformed_att])
    assert res3.status == "missing"
    assert "invalid_turn_index" in res3.correlation_proof["rejected_reasons"]
    assert "invalid_attempt_no" in res3.correlation_proof["rejected_reasons"]

    # 4. Contradictory turn_execution_id even when trace_id & session match -> rejected
    bad_turn_exec = {
        "id": "trace-123",
        "sessionId": "sess-A",
        "metadata": {"turn_execution_id": "te-OTHER", "turn_index": 2, "attempt_no": 2},
    }
    res4 = correlate_trace_candidates(q, [bad_turn_exec])
    assert res4.status == "missing"
    assert "turn_execution_id_mismatch" in res4.correlation_proof["rejected_reasons"]


def test_ia420_03_lossless_original_raw_slices_and_mandatory_redaction() -> None:
    """Audit reproduction IA420-03: verbatim raw byte slices & non-disableable secret redaction."""
    # Pretty-printed JSON array with custom whitespace & key order -> exact slice preserved!
    rec1_raw = b'{\n  "z_key": 1,\n  "id":   "t-ws-1",\n  "sessionId": "s1",\n  "turn_index": 1\n}'
    bundle = b"[\n  " + rec1_raw + b"\n]"
    parsed = parse_offline_trace_import(bundle)
    assert parsed.format_detected == "json"
    assert len(parsed.records) == 1
    assert parsed.records[0].raw_bytes == rec1_raw
    assert parsed.records[0].raw_byte_provenance == "exact_source_slice"

    # Non-UTF8 malformed JSONL line preserved verbatim byte-for-byte
    non_utf8_line = b'{"id":"bad",\xff\xfe}'
    jsonl = b'{"id":"ok-1","sessionId":"s1","turn_index":1}\n' + non_utf8_line + b"\n"
    parsed_jsonl = parse_offline_trace_import(jsonl)
    assert parsed_jsonl.format_detected == "jsonl"
    assert parsed_jsonl.malformed_count == 1
    assert parsed_jsonl.records[1].raw_bytes == non_utf8_line
    assert parsed_jsonl.records[1].raw_byte_provenance == "exact_source_line"

    # Mandatory secret redaction CANNOT be disabled by empty redact_keys or redact=False field
    prof = TraceExtractionProfileConfig(
        fields=[
            TraceExtractionFieldSpec(
                field_key="leaked_key",
                label="Try to leak api_key",
                category="custom",
                source_mode="path",
                source_path="$.metadata.api_key",
                value_type="string",
                required=False,
                redact=False,
            ),
            TraceExtractionFieldSpec(
                field_key="note_with_bearer",
                label="Bearer in normal field",
                category="custom",
                source_mode="path",
                source_path="$.output.note",
                value_type="string",
                required=False,
                redact=False,
            ),
        ],
        preserve_raw_trace=False,
        redact_keys=[],
    )
    raw = json.dumps(
        {
            "metadata": {"api_key": "sk-live-secret-99999999"},
            "output": {"note": "Authorization: Bearer supersecret_token_value_12345"},
        }
    ).encode("utf-8")
    norm = extract_and_normalize_trace(raw, prof)
    assert norm.normalized_evidence["selected_fields"]["leaked_key"]["value"] == "[REDACTED]"
    assert norm.normalized_evidence["selected_fields"]["leaked_key"]["status"] == "redacted"
    assert "supersecret_token_value_12345" not in str(
        norm.normalized_evidence["selected_fields"]["note_with_bearer"]["value"]
    )
    assert norm.redaction_summary["mandatory_secret_redaction"] is True


def test_f01_rejects_conflicting_aliases_and_nested_top_level_ids() -> None:
    """F01 / AC01: conflicting aliases & top-level vs metadata IDs rejected before precedence."""
    q = TraceCorrelationQuery(
        run_id="run-1",
        case_execution_id="ce-1",
        turn_execution_id="te-1",
        turn_index=2,
        attempt_no=1,
        session_id="S",
        request_correlation_id="corr-1",
        trace_ref_id="trace-1",
    )

    # 1. Repro: sessionId="S" AND session_id="OTHER" -> MUST be rejected (never pick sessionId)
    cand_conflict_session = {
        "id": "trace-1",
        "sessionId": "S",
        "session_id": "OTHER",
        "metadata": {"turn_index": 2, "attempt_no": 1},
    }
    res_sess = correlate_trace_candidates(q, [cand_conflict_session])
    assert res_sess.status == "missing"
    assert "conflicting_session_id_aliases" in res_sess.correlation_proof["rejected_reasons"]

    # 2. Repro: top-level turn_index=1 AND metadata.turn_index=2 (query turn=2) -> MUST be rejected
    cand_conflict_turn = {
        "id": "trace-1",
        "sessionId": "S",
        "turn_index": 1,
        "metadata": {"turn_index": 2, "attempt_no": 1},
    }
    res_turn = correlate_trace_candidates(q, [cand_conflict_turn])
    assert res_turn.status == "missing"
    assert "conflicting_turn_index_aliases" in res_turn.correlation_proof["rejected_reasons"]

    # 3. Conflicting id vs trace_id, attempt_no vs metadata.attempt_no, correlation aliases
    cand_conflict_tid = {
        "id": "trace-1",
        "trace_id": "trace-OTHER",
        "sessionId": "S",
        "turn_index": 2,
    }
    cand_conflict_att = {
        "id": "trace-1",
        "sessionId": "S",
        "turn_index": 2,
        "attempt_no": 1,
        "metadata": {"attempt_no": 2},
    }
    cand_conflict_corr = {
        "id": "trace-1",
        "sessionId": "S",
        "turn_index": 2,
        "request_correlation_id": "corr-1",
        "metadata": {"correlation_id": "corr-OTHER"},
    }
    cand_malformed_nested = {
        "id": "trace-1",
        "sessionId": "S",
        "turn_index": 2,
        "metadata": {"turn_index": "not-an-int"},
    }
    res_multi = correlate_trace_candidates(
        q, [cand_conflict_tid, cand_conflict_att, cand_conflict_corr, cand_malformed_nested]
    )
    assert res_multi.status == "missing"
    reasons = set(res_multi.correlation_proof["rejected_reasons"])
    assert "conflicting_trace_id_aliases" in reasons
    assert "conflicting_attempt_no_aliases" in reasons
    assert "conflicting_request_correlation_id_aliases" in reasons
    assert "invalid_turn_index" in reasons

    # 4. Consistent duplicated aliases & top-level/nested values MUST still match cleanly!
    valid_consistent = {
        "id": "trace-1",
        "trace_id": "trace-1",
        "sessionId": "S",
        "session_id": "S",
        "turn_index": 2,
        "metadata": {"session_id": "S", "turn_index": 2, "attempt_no": 1},
    }
    res_ok = correlate_trace_candidates(
        q, [cand_conflict_session, cand_conflict_turn, valid_consistent]
    )
    assert res_ok.status == "matched"
    assert res_ok.matched_trace_id == "trace-1"

    # 5. Same F01 checks in parse_offline_trace_import (collector & offline parser parity)
    bundle = json.dumps(
        [cand_conflict_session, cand_conflict_turn, cand_conflict_tid, valid_consistent]
    ).encode("utf-8")
    parsed = parse_offline_trace_import(bundle)
    assert len(parsed.records) == 4
    assert "session_id" in parsed.records[0].conflicting_identity_fields
    assert "turn_index" in parsed.records[1].conflicting_identity_fields
    assert "trace_id" in parsed.records[2].conflicting_identity_fields
    assert parsed.records[3].conflicting_identity_fields == []
    assert parsed.records[3].invalid_identity_fields == []
    assert parsed.records[3].session_id == "S"
    assert parsed.records[3].turn_index == 2


def test_p071_live_trace_connector_hardens_client_flags_and_blocks_metadata(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """P07.1 F-01: LiveTraceConnector enforces trust_env=False, no redirects & SSRF."""
    import httpx

    from vieval_core.network_guard import NetworkPolicy, NetworkPolicyError
    from vieval_core.trace_collector import LiveTraceConnector

    cfg = TraceConnectorConfig(
        connector_type="langflow_monitor",
        base_url="http://127.0.0.1:7860",
        allow_live_calls=True,
    )
    policy = NetworkPolicy(
        allow_external_cloud=True,
        allowed_origins=["http://127.0.0.1:7860"],
    )
    connector = LiveTraceConnector(cfg, policy=policy)

    # 1. Cloud metadata URL MUST be blocked even when allow_external_cloud=True
    with pytest.raises(NetworkPolicyError):
        connector._http_get("http://169.254.169.254/latest/meta-data/")

    # 2. Constructed httpx.Client MUST explicitly disable env proxies and redirects
    captured_kwargs: dict[str, object] = {}

    class _DummyClient:
        def __init__(self, **kwargs: object) -> None:
            captured_kwargs.update(kwargs)

        def __enter__(self) -> _DummyClient:
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def get(self, url: str, **kwargs: object) -> httpx.Response:
            return httpx.Response(200, json={"traces": []}, request=httpx.Request("GET", url))

    monkeypatch.setattr(httpx, "Client", _DummyClient)
    resp = connector._http_get("http://127.0.0.1:7860/api/v1/monitor/traces")
    assert resp.status_code == 200
    assert captured_kwargs.get("trust_env") is False
    assert captured_kwargs.get("follow_redirects") is False

    # 3. Injected http_client branch MUST also enforce follow_redirects=False & SSRF validation
    injected_kwargs: dict[str, object] = {}

    class _DummyInjectedClient:
        def get(self, url: str, **kwargs: object) -> httpx.Response:
            injected_kwargs.update(kwargs)
            return httpx.Response(200, json={"traces": []}, request=httpx.Request("GET", url))

    injected_conn = LiveTraceConnector(
        cfg,
        policy=policy,
        http_client=_DummyInjectedClient(),  # type: ignore[arg-type]
    )
    with pytest.raises(NetworkPolicyError):
        injected_conn._http_get("http://169.254.169.254/latest/meta-data/")
    resp2 = injected_conn._http_get("http://127.0.0.1:7860/api/v1/monitor/traces")
    assert resp2.status_code == 200
    assert injected_kwargs.get("follow_redirects") is False

