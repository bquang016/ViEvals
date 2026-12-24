"""Phase 4.2 Backend API, Worker Collection, Re-fetch, Offline Import & $RESET Isolation tests."""

from __future__ import annotations

import base64
import json
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import select

from vieval_backend.app import create_app
from vieval_backend.config import Settings
from vieval_backend.models import (
    CaseExecution,
    TurnAttempt,
    TurnExecution,
    User,
)
from vieval_backend.security import hash_password
from vieval_core.trace_collector import build_default_langfuse_extraction_profile
from vieval_worker.execution_worker import execute_trace_collection_job, execute_turn_job


def _make_client(tmp_path: Path) -> tuple[TestClient, Any]:
    db_path = tmp_path / "p42_test.db"
    settings = Settings(
        database_url=f"sqlite+pysqlite:///{db_path.as_posix()}",
        artifact_root=str(tmp_path / "artifacts"),
        master_key=base64.b64encode(b"2" * 32).decode("ascii"),
        allowed_origins="http://testserver",
        cookie_secure=False,
    )
    app = create_app(settings)
    from vieval_backend.db import Base

    Base.metadata.create_all(bind=app.state.engine)
    with app.state.session_factory() as db:
        db.add(
            User(
                username="qa_p42",
                email="qa_p42@local.test",
                password_hash=hash_password("StrongPassword123!"),
            )
        )
        db.commit()

    # Deterministic in-memory outbox dispatcher recording dispatched payloads without needing Redis
    dispatched: list[tuple[str, dict[str, Any]]] = []
    app.state.outbox_dispatcher = lambda q, p: dispatched.append((q, p))
    app.state._dispatched_events = dispatched

    client = TestClient(app)
    csrf_resp = client.get("/api/v1/auth/csrf")
    assert csrf_resp.status_code == 200
    init_csrf = csrf_resp.json()["csrf_token"]
    resp = client.post(
        "/api/v1/auth/login",
        json={"username": "qa_p42", "password": "StrongPassword123!"},
        headers={"X-CSRF-Token": init_csrf, "Origin": "http://testserver"},
    )
    assert resp.status_code == 200, resp.text
    csrf = resp.json()["csrf_token"]
    client.headers.update({"X-CSRF-Token": csrf, "Origin": "http://testserver"})
    return client, app


def _seed_project_target_and_dataset(
    client: TestClient, *, two_reset_cases: bool = False
) -> tuple[str, str, str]:
    proj = client.post(
        "/api/v1/projects",
        json={
            "name": "P42 Trace Project",
            "slug": "p42-trace-project",
            "description": "Synthetic trace test",
        },
    )
    assert proj.status_code == 201, proj.text
    project_id = proj.json()["id"]

    tgt = client.post(
        f"/api/v1/projects/{project_id}/targets",
        json={
            "name": "Synthetic Chatbot Target",
            "target_type": "chatbot",
            "adapter_type": "rest",
            "environment": "test",
        },
    )
    assert tgt.status_code == 201, tgt.text
    target_id = tgt.json()["id"]

    tv = client.post(
        f"/api/v1/targets/{target_id}/versions",
        json={
            "config": {
                "endpoint_url": "http://127.0.0.1:19999/chat",
                "auth_type": "none",
                "input_template": {"_synthetic_target_kind": "generic_synthetic"},
            }
        },
    )
    assert tv.status_code == 201, tv.text
    target_version_id = tv.json()["id"]

    ds = client.post(
        f"/api/v1/projects/{project_id}/datasets",
        json={"name": "P42 Dataset", "description": "Synthetic dataset"},
    )
    assert ds.status_code == 201, ds.text
    dataset_id = ds.json()["id"]

    cases_payload = [
        {
            "external_case_key": "CASE-001",
            "title": "Case 1 ($RESET)",
            "variables": {"user_id": "shared-user-99"},
            "turns": [
                {
                    "turn_index": 1,
                    "input_type": "text",
                    "input_payload": {"text": "Xin chào, tư vấn sản phẩm A"},
                    "expected_behavior": "Chào và gợi ý sản phẩm A",
                },
                {
                    "turn_index": 2,
                    "input_type": "text",
                    "input_payload": {"text": "Cho xem giá chi tiết"},
                    "expected_behavior": "Hiển thị giá",
                },
            ],
        }
    ]
    if two_reset_cases:
        cases_payload.append(
            {
                "external_case_key": "CASE-002",
                "title": "Case 2 ($RESET same user_id)",
                "variables": {"user_id": "shared-user-99"},
                "turns": [
                    {
                        "turn_index": 1,
                        "input_type": "text",
                        "input_payload": {"text": "Kiểm tra đơn hàng khác"},
                        "expected_behavior": "Trả lời độc lập",
                    }
                ],
            }
        )

    for c in cases_payload:
        cr = client.post(f"/api/v1/datasets/{dataset_id}/cases", json=c)
        assert cr.status_code == 201, cr.text

    pub = client.post(f"/api/v1/datasets/{dataset_id}/publish", json={})
    assert pub.status_code == 200, pub.text
    published_ver_id = pub.json()["id"]
    return project_id, target_version_id, published_ver_id


def _drain_turn_and_trace_jobs(app: Any, run_id: str) -> None:
    """Deterministically execute all queued turn & trace jobs in-process (mirrors worker)."""
    sf = app.state.session_factory
    store = app.state.artifact_store
    settings = app.state.settings
    dispatched: list[tuple[str, dict[str, Any]]] = app.state._dispatched_events

    for _ in range(25):
        with sf() as db:
            turns = (
                db.execute(
                    select(TurnExecution)
                    .where(
                        TurnExecution.run_id == run_id,
                        TurnExecution.status.in_(["queued", "retry_wait"]),
                    )
                    .order_by(TurnExecution.turn_index.asc())
                )
                .scalars()
                .all()
            )
            turn_ids = [t.id for t in turns]
        if not turn_ids:
            break
        for tid in turn_ids:
            execute_turn_job(
                tid,
                session_factory=sf,
                artifact_store=store,
                settings=settings,
                dispatch_fn=lambda q, p: dispatched.append((q, p)),
            )

    # Execute trace collection jobs with bounded polling
    with sf() as db:
        pending_traces = (
            db.execute(
                select(TurnExecution).where(
                    TurnExecution.run_id == run_id,
                    TurnExecution.trace_status.in_(["pending", "polling"]),
                )
            )
            .scalars()
            .all()
        )
        trace_turn_ids = [t.id for t in pending_traces]

    for tid in trace_turn_ids:
        poll = 1
        while True:
            res = execute_trace_collection_job(
                tid,
                poll_attempt=poll,
                session_factory=sf,
                artifact_store=store,
                settings=settings,
            )
            if res.get("status") == "retry_poll":
                poll = int(res["next_poll_attempt"])
                continue
            break


def test_ac01_ac02_ac03_ac04_ac06_full_trace_lifecycle_and_refetch_idempotency(
    tmp_path: Path,
) -> None:
    client, app = _make_client(tmp_path)
    project_id, target_version_id, dataset_version_id = _seed_project_target_and_dataset(
        client, two_reset_cases=True
    )

    # 1. Create independent TraceConnector (R01-R02) with secret injection to verify redaction
    conn_resp = client.post(
        f"/api/v1/projects/{project_id}/trace-connectors",
        json={
            "name": "Mock Langfuse Connector",
            "connector_type": "langfuse_mock",
            "config": {
                "correlation_strategy": "trace_id_then_session_turn",
                "max_poll_attempts": 3,
                "mock_behavior": {
                    "inject_cross_session_decoy": True,
                    "inject_secret_field": "lf-secret-should-be-redacted",
                },
            },
        },
    )
    assert conn_resp.status_code == 200, conn_resp.text
    connector_id = conn_resp.json()["id"]

    # Health check must succeed with 0 live calls
    hc = client.post(f"/api/v1/projects/{project_id}/trace-connectors/{connector_id}/health")
    assert hc.status_code == 200
    assert hc.json()["ok"] is True
    assert hc.json()["live_calls"] == 0

    # Live calls must be rejected (400 LIVE_TRACE_LOCKED_P42)
    live_rej = client.post(
        f"/api/v1/projects/{project_id}/trace-connectors",
        json={
            "name": "Live Forbidden",
            "connector_type": "langfuse_mock",
            "config": {"allow_live_calls": True},
        },
    )
    assert live_rej.status_code == 400
    assert live_rej.json()["error"]["code"] == "LIVE_TRACE_LOCKED_P42"

    # 2. Create versioned TraceExtractionProfile v1 (R04)
    base_profile_cfg = build_default_langfuse_extraction_profile().model_dump(mode="json")
    prof_v1 = client.post(
        f"/api/v1/projects/{project_id}/trace-profiles",
        json={
            "profile_key": "chatbot_default",
            "name": "Chatbot Default v1",
            "description": "Initial no-code fields",
            "config": base_profile_cfg,
        },
    )
    assert prof_v1.status_code == 200, prof_v1.text
    assert prof_v1.json()["version_number"] == 1
    profile_v1_id = prof_v1.json()["id"]

    # 3. Preflight & Create Run with trace connector + profile v1
    pre = client.post(
        f"/api/v1/projects/{project_id}/runs/preflight",
        json={
            "name": "P42 Trace Run",
            "dataset_version_id": dataset_version_id,
            "target_version_id": target_version_id,
            "run_mode": "mock",
            "trace_connector_id": connector_id,
            "trace_extraction_profile_id": profile_v1_id,
        },
    )
    assert pre.status_code == 200, pre.text
    assert pre.json()["can_create"] is True
    token = pre.json()["preflight_token"]

    create_run = client.post(
        f"/api/v1/projects/{project_id}/runs",
        json={
            "name": "P42 Trace Run",
            "dataset_version_id": dataset_version_id,
            "target_version_id": target_version_id,
            "run_mode": "mock",
            "trace_connector_id": connector_id,
            "trace_extraction_profile_id": profile_v1_id,
            "preflight_token": token,
            "auto_start": True,
        },
    )
    assert create_run.status_code == 201, create_run.text
    run_id = create_run.json()["id"]
    assert create_run.json()["config_snapshot"]["trace_config"]["enabled"] is True

    # 4. Drain execution + trace collection jobs
    _drain_turn_and_trace_jobs(app, run_id)

    # 5. Verify Run Trace Summary & per-turn strict correlation (AC01, AC02)
    summary = client.get(f"/api/v1/runs/{run_id}/traces/summary")
    assert summary.status_code == 200
    s_data = summary.json()
    assert s_data["total_turns"] == 3
    assert s_data["status_counts"]["collected"] == 3
    assert s_data["unique_matched_trace_ids"] == 3

    with app.state.session_factory() as db:
        turns = (
            db.execute(select(TurnExecution).where(TurnExecution.run_id == run_id)).scalars().all()
        )
        cases = {
            c.id: c
            for c in db.execute(select(CaseExecution).where(CaseExecution.run_id == run_id))
            .scalars()
            .all()
        }
        attempt_counts_before = {
            t.id: db.execute(select(TurnAttempt).where(TurnAttempt.turn_execution_id == t.id))
            .scalars()
            .all()
            for t in turns
        }

    # Verify each turn has distinct trace_id, rejected same-user decoy, redacted secret
    seen_trace_ids: set[str] = set()
    first_turn_id = turns[0].id
    for t in turns:
        tr = client.get(f"/api/v1/runs/{run_id}/turns/{t.id}/trace")
        assert tr.status_code == 200
        curr = tr.json()["current_evidence"]
        assert curr is not None
        assert curr["status"] == "collected"
        assert curr["matched_trace_id"] not in seen_trace_ids
        seen_trace_ids.add(curr["matched_trace_id"])
        assert curr["correlation_proof"]["user_id_inference_used"] is False
        assert (
            curr["correlation_proof"]["matched_session_id"] == cases[t.case_execution_id].session_id
        )
        assert curr["correlation_proof"]["rejected_candidates_count"] >= 1
        assert curr["raw_trace_artifact_id"] is not None
        assert curr["normalized_evidence"]["observed_trace_metadata"]["api_key"] == "[REDACTED]"
        assert curr["normalized_evidence"]["prompt_chars"] > 0

    # 6. Idempotent re-fetch with same profile -> idempotent_noop=True, ZERO chatbot replay (AC06)
    rf_same = client.post(
        f"/api/v1/runs/{run_id}/turns/{first_turn_id}/trace/refetch",
        json={"execute_sync": True},
    )
    assert rf_same.status_code == 200
    assert rf_same.json()["chatbot_replayed"] is False
    assert rf_same.json()["idempotent_noop"] is True

    # 7. Create Profile v2 adding custom JSONPath field, re-fetch -> preserves v1 history (AC06)
    v2_cfg = json.loads(json.dumps(base_profile_cfg))
    v2_cfg["fields"].append(
        {
            "field_key": "first_card_price",
            "label": "Giá thẻ đầu tiên",
            "category": "custom",
            "source_mode": "jsonpath",
            "source_path": "$.output.card_items[0].nested.price",
            "value_type": "integer",
            "required": False,
        }
    )
    prof_v2 = client.post(
        f"/api/v1/projects/{project_id}/trace-profiles",
        json={
            "profile_key": "chatbot_default",
            "name": "Chatbot Default v2",
            "description": "Added custom JSONPath field",
            "config": v2_cfg,
        },
    )
    assert prof_v2.status_code == 200
    assert prof_v2.json()["version_number"] == 2
    profile_v2_id = prof_v2.json()["id"]

    rf_v2 = client.post(
        f"/api/v1/runs/{run_id}/turns/{first_turn_id}/trace/refetch",
        json={"execute_sync": True, "profile_override_id": profile_v2_id},
    )
    assert rf_v2.status_code == 200
    assert rf_v2.json()["chatbot_replayed"] is False
    assert rf_v2.json()["idempotent_noop"] is False
    assert rf_v2.json()["collection_attempt_no"] == 2

    # Check history has BOTH attempt 1 (is_current=False) and attempt 2 (is_current=True)
    hist_resp = client.get(f"/api/v1/runs/{run_id}/turns/{first_turn_id}/trace")
    assert hist_resp.status_code == 200
    hist = hist_resp.json()["history"]
    assert len(hist) == 2
    assert hist[0]["collection_attempt_no"] == 2 and hist[0]["is_current"] is True
    assert hist[0]["normalized_evidence"]["custom_fields"]["first_card_price"] == 45000
    assert hist[1]["collection_attempt_no"] == 1 and hist[1]["is_current"] is False

    # Verify ZERO chatbot replay: TurnAttempt count unchanged!
    with app.state.session_factory() as db:
        for t in turns:
            after_atts = (
                db.execute(select(TurnAttempt).where(TurnAttempt.turn_execution_id == t.id))
                .scalars()
                .all()
            )
            assert len(after_atts) == len(attempt_counts_before[t.id])


def test_ac05_ac07_r10_delayed_missing_malformed_no_trace_and_offline_import(
    tmp_path: Path,
) -> None:
    client, app = _make_client(tmp_path)
    project_id, target_version_id, dataset_version_id = _seed_project_target_and_dataset(
        client, two_reset_cases=True
    )

    # AC07: Run WITHOUT trace connector remains 100% functional
    pre_no_trace = client.post(
        f"/api/v1/projects/{project_id}/runs/preflight",
        json={
            "name": "No-Trace Run",
            "dataset_version_id": dataset_version_id,
            "target_version_id": target_version_id,
            "run_mode": "mock",
        },
    )
    assert pre_no_trace.status_code == 200
    run_no_trace = client.post(
        f"/api/v1/projects/{project_id}/runs",
        json={
            "name": "No-Trace Run",
            "dataset_version_id": dataset_version_id,
            "target_version_id": target_version_id,
            "run_mode": "mock",
            "preflight_token": pre_no_trace.json()["preflight_token"],
            "auto_start": True,
        },
    )
    assert run_no_trace.status_code == 201
    run_nt_id = run_no_trace.json()["id"]
    _drain_turn_and_trace_jobs(app, run_nt_id)
    sum_nt = client.get(f"/api/v1/runs/{run_nt_id}/traces/summary").json()
    assert sum_nt["status_counts"]["not_configured"] == 3

    # AC05: Delayed (attempt 2), Missing (CASE-002), Malformed (CASE-001)
    conn = client.post(
        f"/api/v1/projects/{project_id}/trace-connectors",
        json={
            "name": "Faulty Mock Langfuse",
            "connector_type": "langfuse_mock",
            "config": {
                "max_poll_attempts": 2,
                "mock_behavior": {
                    "delay_until_attempt": 2,
                    "missing_case_keys": ["CASE-002"],
                    "malformed_case_keys": ["CASE-001"],
                },
            },
        },
    ).json()

    pre2 = client.post(
        f"/api/v1/projects/{project_id}/runs/preflight",
        json={
            "name": "Faulty Trace Run",
            "dataset_version_id": dataset_version_id,
            "target_version_id": target_version_id,
            "run_mode": "mock",
            "trace_connector_id": conn["id"],
        },
    ).json()
    run2 = client.post(
        f"/api/v1/projects/{project_id}/runs",
        json={
            "name": "Faulty Trace Run",
            "dataset_version_id": dataset_version_id,
            "target_version_id": target_version_id,
            "run_mode": "mock",
            "trace_connector_id": conn["id"],
            "preflight_token": pre2["preflight_token"],
            "auto_start": True,
        },
    ).json()
    run2_id = run2["id"]
    _drain_turn_and_trace_jobs(app, run2_id)

    sum2 = client.get(f"/api/v1/runs/{run2_id}/traces/summary").json()
    # CASE-001 has 2 turns (malformed -> partial), CASE-002 has 1 turn (missing)
    assert sum2["status_counts"]["partial"] == 2
    assert sum2["status_counts"]["missing"] == 1

    # R10: Recover the missing CASE-002 turn via Offline JSON Trace Import (preview -> commit)
    with app.state.session_factory() as db:
        ce2 = db.execute(
            select(CaseExecution).where(
                CaseExecution.run_id == run2_id,
                CaseExecution.external_case_key == "CASE-002",
            )
        ).scalar_one()
        t2 = db.execute(
            select(TurnExecution).where(TurnExecution.case_execution_id == ce2.id)
        ).scalar_one()

    offline_bundle = json.dumps(
        [
            {
                "id": "offline-trace-case2-t1",
                "sessionId": ce2.session_id,
                "metadata": {"turn_index": 1, "flow": "recovered_offline_flow"},
                "output": {
                    "response_text": "Recovered offline trace response",
                    "card_items": [],
                    "suggestions": ["Next step"],
                },
            }
        ]
    )
    prev = client.post(
        f"/api/v1/runs/{run2_id}/traces/import/preview",
        json={"content_text": offline_bundle},
    )
    assert prev.status_code == 200
    assert prev.json()["matched_count"] == 1
    assert prev.json()["can_commit"] is True

    comm = client.post(
        f"/api/v1/runs/{run2_id}/traces/import/commit",
        json={"content_text": offline_bundle},
    )
    assert comm.status_code == 200
    assert comm.json()["imported_count"] == 1
    assert comm.json()["chatbot_replayed"] is False

    # Verify history preserved old 'missing' attempt 1 AND added 'imported_offline' attempt 2
    t2_trace = client.get(f"/api/v1/runs/{run2_id}/turns/{t2.id}/trace").json()
    assert t2_trace["trace_status"] == "imported_offline"
    assert len(t2_trace["history"]) == 2
    assert t2_trace["history"][0]["status"] == "imported_offline"
    assert t2_trace["history"][0]["provenance"] == "offline_json_import"
    assert t2_trace["history"][1]["status"] == "missing"


def test_ia420_02_ia420_03_offline_contradictions_mandatory_raw_and_bundle_preservation(
    tmp_path: Path,
) -> None:
    """Audit reproductions IA420-02 & IA420-03: reject offline contradictions, keep raw bundle."""
    client, app = _make_client(tmp_path)
    project_id, target_version_id, dataset_version_id = _seed_project_target_and_dataset(
        client, two_reset_cases=True
    )

    # Profile with preserve_raw_trace=False MUST STILL persist raw artifact (IA420-03)
    prof_cfg = build_default_langfuse_extraction_profile().model_dump(mode="json")
    prof_cfg["preserve_raw_trace"] = False
    prof_resp = client.post(
        f"/api/v1/projects/{project_id}/trace-profiles",
        json={
            "profile_key": "try_omit_raw",
            "name": "Try Omit Raw",
            "config": prof_cfg,
        },
    )
    assert prof_resp.status_code == 200
    conn = client.post(
        f"/api/v1/projects/{project_id}/trace-connectors",
        json={"name": "Mock LF", "connector_type": "langfuse_mock", "config": {}},
    ).json()

    pre = client.post(
        f"/api/v1/projects/{project_id}/runs/preflight",
        json={
            "name": "IA420-02/03 Run",
            "dataset_version_id": dataset_version_id,
            "target_version_id": target_version_id,
            "run_mode": "mock",
            "trace_connector_id": conn["id"],
            "trace_extraction_profile_id": prof_resp.json()["id"],
        },
    ).json()
    run = client.post(
        f"/api/v1/projects/{project_id}/runs",
        json={
            "name": "IA420-02/03 Run",
            "dataset_version_id": dataset_version_id,
            "target_version_id": target_version_id,
            "run_mode": "mock",
            "trace_connector_id": conn["id"],
            "trace_extraction_profile_id": prof_resp.json()["id"],
            "preflight_token": pre["preflight_token"],
            "auto_start": True,
        },
    ).json()
    run_id = run["id"]
    _drain_turn_and_trace_jobs(app, run_id)

    with app.state.session_factory() as db:
        ce1 = db.execute(
            select(CaseExecution).where(
                CaseExecution.run_id == run_id, CaseExecution.external_case_key == "CASE-001"
            )
        ).scalar_one()
        ce2 = db.execute(
            select(CaseExecution).where(
                CaseExecution.run_id == run_id, CaseExecution.external_case_key == "CASE-002"
            )
        ).scalar_one()
        t1 = db.execute(
            select(TurnExecution).where(
                TurnExecution.case_execution_id == ce1.id, TurnExecution.turn_index == 1
            )
        ).scalar_one()

    # IA420-03: Even though profile had preserve_raw_trace=False, raw artifact MUST be stored!
    t1_trace = client.get(f"/api/v1/runs/{run_id}/turns/{t1.id}/trace").json()
    assert t1_trace["current_evidence"]["raw_trace_artifact_id"] is not None
    assert t1_trace["current_evidence"]["raw_trace_sha256"] is not None

    # IA420-02 reproductions:
    # Record 0: explicit turn_a (t1.id) WITH session_b (ce2.session_id) -> MUST reject!
    # Record 1: case_a (CASE-001) fallback WITH session_b (ce2.session_id) -> MUST reject!
    # Record 2: valid match for ce2 turn 1 with custom whitespace
    contradictory_bundle = (
        "[\n"
        f'  {{"id": "bad-1", "turn_execution_id": "{t1.id}", "sessionId": "{ce2.session_id}", '
        '"turn_index": 1, "output": {"response_text": "wrong"}},\n'
        f'  {{"id": "bad-2", "external_case_key": "CASE-001", "sessionId": "{ce2.session_id}", '
        '"turn_index": 1, "output": {"response_text": "wrong cross-case"}},\n'
        '  {"id": "bad-3", "external_case_key": "CASE-001", "sessionId": "nonexistent-sess-999", '
        '"turn_index": 1, "output": {"response_text": "wrong fallback"}},\n'
        f'  {{"id": "good-4",   "sessionId": "{ce2.session_id}", "turn_index": 1, '
        '"output": {"response_text": "exact match"}}\n'
        "]"
    )
    prev = client.post(
        f"/api/v1/runs/{run_id}/traces/import/preview",
        json={"content_text": contradictory_bundle},
    ).json()
    assert prev["matched_count"] == 1
    assert prev["unmatched_count"] == 3
    assert prev["preview_items"][0]["outcome"] == "unmatched"
    assert prev["preview_items"][0]["matched_by"] == "contradictory_session_id"
    assert prev["preview_items"][1]["outcome"] == "unmatched"
    assert prev["preview_items"][1]["matched_by"] == "contradictory_external_case_key"
    assert prev["preview_items"][2]["outcome"] == "unmatched"
    assert prev["preview_items"][2]["matched_by"] == "session_id_mismatch"
    assert prev["preview_items"][3]["outcome"] == "matched"

    comm = client.post(
        f"/api/v1/runs/{run_id}/traces/import/commit",
        json={"content_text": contradictory_bundle},
    ).json()
    assert comm["imported_count"] == 1
    assert comm["skipped_unmatched"] == 3
    assert comm["raw_bundle_artifact_id"] is not None
    assert len(comm["rejected_records"]) == 3
    assert comm["rejected_records"][0]["reason"] == "contradictory_session_id"
    assert comm["rejected_records"][1]["reason"] == "contradictory_external_case_key"
    assert comm["rejected_records"][2]["reason"] == "session_id_mismatch"


def test_ia420_04_durable_bounded_polling_overrides_and_stale_job_fencing(
    tmp_path: Path,
) -> None:
    """Audit reproduction IA420-04: durable poll count, frozen overrides & stale epoch fencing."""
    from vieval_backend.execution_service import reconcile_durable_execution
    from vieval_backend.trace_service import collect_trace_for_turn, get_trace_poll_state

    client, app = _make_client(tmp_path)
    project_id, target_version_id, dataset_version_id = _seed_project_target_and_dataset(
        client, two_reset_cases=False
    )

    # Connector 1: delayed beyond max_poll_attempts=2 (will exhaust)
    conn_delayed = client.post(
        f"/api/v1/projects/{project_id}/trace-connectors",
        json={
            "name": "Delayed Exhaust Connector",
            "connector_type": "langfuse_mock",
            "config": {
                "max_poll_attempts": 2,
                "mock_behavior": {"delay_until_attempt": 5},
            },
        },
    ).json()
    # Connector 2: healthy override connector (delay_until_attempt=2, max_poll_attempts=3)
    conn_override = client.post(
        f"/api/v1/projects/{project_id}/trace-connectors",
        json={
            "name": "Override Connector",
            "connector_type": "langfuse_mock",
            "config": {
                "max_poll_attempts": 3,
                "mock_behavior": {"delay_until_attempt": 2, "mock_flow": "override_flow_v2"},
            },
        },
    ).json()

    pre = client.post(
        f"/api/v1/projects/{project_id}/runs/preflight",
        json={
            "name": "IA420-04 Durable Poll Run",
            "dataset_version_id": dataset_version_id,
            "target_version_id": target_version_id,
            "run_mode": "mock",
            "trace_connector_id": conn_delayed["id"],
        },
    ).json()
    run = client.post(
        f"/api/v1/projects/{project_id}/runs",
        json={
            "name": "IA420-04 Durable Poll Run",
            "dataset_version_id": dataset_version_id,
            "target_version_id": target_version_id,
            "run_mode": "mock",
            "trace_connector_id": conn_delayed["id"],
            "preflight_token": pre["preflight_token"],
            "auto_start": True,
        },
    ).json()
    run_id = run["id"]

    # Execute turns only (without draining traces)
    sf = app.state.session_factory
    store = app.state.artifact_store
    settings = app.state.settings
    for _ in range(5):
        with sf() as db:
            tids = [
                t.id
                for t in db.execute(
                    select(TurnExecution).where(
                        TurnExecution.run_id == run_id, TurnExecution.status == "queued"
                    )
                )
                .scalars()
                .all()
            ]
        if not tids:
            break
        for tid in tids:
            execute_turn_job(tid, session_factory=sf, artifact_store=store, settings=settings)

    with sf() as db:
        t1 = db.execute(
            select(TurnExecution).where(
                TurnExecution.run_id == run_id, TurnExecution.turn_index == 1
            )
        ).scalar_one()
        t1_id = t1.id

    # Request async re-fetch with conn_override (bumps epoch -> 2, freezes connector_override_id)
    rf = client.post(
        f"/api/v1/runs/{run_id}/turns/{t1_id}/trace/refetch",
        json={"connector_override_id": conn_override["id"], "execute_sync": False},
    ).json()
    epoch2 = rf["trace_job_epoch"]
    assert epoch2 >= 2

    # Run attempt 1 under epoch2 -> returns retry_poll, durable attempts_used == 1
    with sf() as db:
        r1 = collect_trace_for_turn(
            db,
            turn_execution_id=t1_id,
            artifact_store=store,
            poll_attempt=1,
            trace_job_epoch=epoch2,
        )
        assert r1["status"] == "retry_poll"
        assert r1["next_poll_attempt"] == 2
        assert r1["connector_override_id"] == conn_override["id"]

    # Simulate worker crash & Redis FLUSHALL: reconcile_durable_execution MUST preserve
    # poll_attempt=2, trace_job_epoch=epoch2, AND connector_override_id (NEVER reset to 1!)
    reconciled_payloads: list[dict[str, Any]] = []
    with sf() as db:
        reconcile_durable_execution(
            db,
            dispatch_fn=lambda q, p: reconciled_payloads.append(p),
            run_id=run_id,
            stale_queued_after_sec=0.0,
        )
    t1_reconciled = [
        p
        for p in reconciled_payloads
        if p.get("kind") == "collect_trace" and p.get("turn_execution_id") == t1_id
    ]
    assert len(t1_reconciled) >= 1
    last_p = t1_reconciled[-1]
    assert last_p["poll_attempt"] == 2
    assert last_p["trace_job_epoch"] == epoch2
    assert last_p["connector_override_id"] == conn_override["id"]

    # Execute recovered attempt 2 -> succeeds using frozen conn_override!
    with sf() as db:
        r2 = collect_trace_for_turn(
            db,
            turn_execution_id=t1_id,
            artifact_store=store,
            poll_attempt=last_p["poll_attempt"],
            trace_job_epoch=last_p["trace_job_epoch"],
            connector_override_id=last_p["connector_override_id"],
        )
        assert r2["status"] == "collected"
        st = get_trace_poll_state(db.get(TurnExecution, t1_id))  # type: ignore[arg-type]
        assert st["terminal"] is True

    # Verify stale delayed job from old epoch=1 is FENCED OUT and cannot overwrite newer evidence!
    with sf() as db:
        stale = collect_trace_for_turn(
            db,
            turn_execution_id=t1_id,
            artifact_store=store,
            poll_attempt=2,
            trace_job_epoch=1,
        )
        assert stale["status"] == "stale_ignored"
        assert stale["reason"] == "stale_trace_job_epoch"
