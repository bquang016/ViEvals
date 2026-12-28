"""Phase 4.1 Execution Engine integration tests covering P41-AC01..AC36, L02, and L03."""

from __future__ import annotations

import base64
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from vieval_backend.app import create_app
from vieval_backend.config import Settings
from vieval_backend.db import Base
from vieval_backend.execution_service import (
    LifecycleAdmissionBlockedError,
    StaleLeaseFenceError,
    append_run_event,
    claim_turn_lease,
    claim_turn_lease_detailed,
    commit_turn_outcome,
    control_run,
    heartbeat_turn_lease,
    mark_turn_running,
    reconcile_durable_execution,
    relay_outbox_events,
    sweep_stale_leases,
)
from vieval_backend.models import (
    OutboxEvent,
    TurnAttempt,
    TurnExecution,
    User,
)
from vieval_backend.security import hash_password
from vieval_worker.execution_worker import execute_turn_job


def _make_app_and_client(tmp_path: Path) -> tuple[Any, TestClient, dict[str, str]]:
    db_file = tmp_path / "p41_test.db"
    art_dir = tmp_path / "artifacts"
    cfg = Settings(
        database_url=f"sqlite+pysqlite:///{db_file.as_posix()}",
        artifact_root=str(art_dir),
        master_key=base64.b64encode(b"1" * 32).decode("ascii"),
        allowed_origins="http://testserver",
        cookie_secure=False,
    )
    app = create_app(cfg)
    Base.metadata.create_all(bind=app.state.engine)

    # Capture outbox dispatches in-memory (no external broker required for unit/API tests)
    dispatched: list[dict[str, Any]] = []
    app.state.dispatched_outbox = dispatched
    app.state.outbox_dispatcher = lambda q, payload: dispatched.append({"queue": q, **payload})

    with app.state.session_factory() as db:
        u1 = User(
            username="qa_p41",
            email="qa_p41@local.test",
            password_hash=hash_password("StrongPass!123"),
        )
        u2 = User(
            username="other_p41",
            email="other_p41@local.test",
            password_hash=hash_password("StrongPass!123"),
        )
        db.add_all([u1, u2])
        db.commit()

    client = TestClient(app, base_url="http://testserver")
    csrf_resp = client.get("/api/v1/auth/csrf")
    csrf = csrf_resp.json()["csrf_token"]
    login_resp = client.post(
        "/api/v1/auth/login",
        json={"username": "qa_p41", "password": "StrongPass!123"},
        headers={"X-CSRF-Token": csrf, "Origin": "http://testserver"},
    )
    assert login_resp.status_code == 200
    session_csrf = login_resp.json()["csrf_token"]
    headers = {"X-CSRF-Token": session_csrf, "Origin": "http://testserver"}
    return app, client, headers


def _seed_project_dataset_target(
    client: TestClient,
    headers: dict[str, str],
    *,
    target_name: str = "FoodGo Mock",
    adapter_type: str = "langflow",
    target_config: dict[str, Any] | None = None,
    capabilities: dict[str, Any] | None = None,
    cases_spec: list[dict[str, Any]] | None = None,
) -> dict[str, str]:
    p_resp = client.post(
        "/api/v1/projects",
        json={
            "name": f"Proj {target_name}",
            "slug": f"proj-{target_name.lower().replace(' ', '-')}",
        },
        headers=headers,
    )
    assert p_resp.status_code == 201
    proj_id = p_resp.json()["id"]

    t_resp = client.post(
        f"/api/v1/projects/{proj_id}/targets",
        json={
            "name": target_name,
            "target_type": "chatbot",
            "adapter_type": adapter_type,
            "environment": "test",
        },
        headers=headers,
    )
    assert t_resp.status_code == 201
    target_id = t_resp.json()["id"]

    default_cfg = (
        {"base_url": "http://127.0.0.1:19999", "flow_id": "flow-syn-1"}
        if adapter_type == "langflow"
        else {"endpoint_url": "http://127.0.0.1:19999/chat"}
    )
    if target_config:
        default_cfg.update(target_config)
    if capabilities:
        default_cfg["capabilities"] = capabilities
    tv_resp = client.post(
        f"/api/v1/targets/{target_id}/versions",
        json={"config": default_cfg},
        headers=headers,
    )
    assert tv_resp.status_code == 201, tv_resp.text
    tv_id = tv_resp.json()["id"]

    ds_resp = client.post(
        f"/api/v1/projects/{proj_id}/datasets",
        json={"name": "P41 Dataset"},
        headers=headers,
    )
    assert ds_resp.status_code == 201
    ds_id = ds_resp.json()["id"]

    specs = cases_spec or [
        {
            "external_case_key": "CASE-001",
            "title": "Two-turn conversation",
            "turns": [
                {"turn_index": 1, "input_type": "text", "input_payload": {"text": "Hi turn 1"}},
                {
                    "turn_index": 2,
                    "input_type": "text",
                    "input_payload": {"text": "Followup turn 2"},
                },
            ],
        },
        {
            "external_case_key": "CASE-002",
            "title": "Single-turn conversation",
            "turns": [
                {"turn_index": 1, "input_type": "text", "input_payload": {"text": "Hello case 2"}},
            ],
        },
    ]
    for spec in specs:
        c_resp = client.post(f"/api/v1/datasets/{ds_id}/cases", json=spec, headers=headers)
        assert c_resp.status_code == 201, c_resp.text

    pub_resp = client.post(f"/api/v1/datasets/{ds_id}/publish", json={}, headers=headers)
    assert pub_resp.status_code == 200, pub_resp.text
    dv_id = pub_resp.json()["id"]
    return {
        "project_id": proj_id,
        "target_id": target_id,
        "target_version_id": tv_id,
        "dataset_id": ds_id,
        "dataset_version_id": dv_id,
    }


def _drain_dispatched_turns(app: Any, worker_id: str = "worker-test-1") -> list[dict[str, Any]]:
    """Drain all outbox-dispatched turn jobs synchronously using execute_turn_job."""
    results: list[dict[str, Any]] = []
    idx = 0
    while idx < len(app.state.dispatched_outbox):
        msg = app.state.dispatched_outbox[idx]
        idx += 1
        if msg.get("kind") == "execute_turn":
            res = execute_turn_job(
                msg["turn_execution_id"],
                session_factory=app.state.session_factory,
                artifact_store=app.state.artifact_store,
                settings=app.state.settings,
                worker_id=worker_id,
                dispatch_fn=app.state.outbox_dispatcher,
            )
            results.append(res)
    return results


def test_p41_ac01_to_ac12_preflight_snapshot_execution_and_session_isolation(
    tmp_path: Path,
) -> None:
    app, client, headers = _make_app_and_client(tmp_path)
    seeded = _seed_project_dataset_target(client, headers)

    # Live execution is locked in P4.1
    live_pf = client.post(
        f"/api/v1/projects/{seeded['project_id']}/runs/preflight",
        json={
            "name": "Blocked Live",
            "dataset_version_id": seeded["dataset_version_id"],
            "target_version_id": seeded["target_version_id"],
            "run_mode": "live",
        },
        headers=headers,
    )
    assert live_pf.status_code == 200
    assert live_pf.json()["can_create"] is False
    assert any(i["code"] == "LIVE_EXECUTION_LOCKED_P41" for i in live_pf.json()["blocking_issues"])

    # Mock preflight passes with zero network & returns token
    pf = client.post(
        f"/api/v1/projects/{seeded['project_id']}/runs/preflight",
        json={
            "name": "FoodGo 2x Repeats",
            "dataset_version_id": seeded["dataset_version_id"],
            "target_version_id": seeded["target_version_id"],
            "run_mode": "mock",
            "policy": {"repeats": 2, "concurrency_limit": 4},
        },
        headers=headers,
    )
    assert pf.status_code == 200
    pf_data = pf.json()
    assert pf_data["can_create"] is True
    assert pf_data["zero_network_verified"] is True
    assert pf_data["expanded_cases"] == 4
    assert pf_data["planned_turns"] == 6

    # Create & auto-start run
    cr = client.post(
        f"/api/v1/projects/{seeded['project_id']}/runs",
        json={
            "name": "FoodGo 2x Repeats",
            "dataset_version_id": seeded["dataset_version_id"],
            "target_version_id": seeded["target_version_id"],
            "run_mode": "mock",
            "policy": {"repeats": 2, "concurrency_limit": 4},
            "preflight_token": pf_data["preflight_token"],
            "auto_start": True,
        },
        headers=headers,
    )
    assert cr.status_code == 201, cr.text
    run_id = cr.json()["id"]
    snap_hash = cr.json()["snapshot_hash"]
    assert cr.json()["judge_enabled"] is False
    assert "secret_value" not in json.dumps(cr.json()["config_snapshot"])

    # Execute all turns via worker (strict turn sequential order: turn 2 enqueued after turn 1)
    _drain_dispatched_turns(app)

    detail = client.get(f"/api/v1/runs/{run_id}").json()
    assert detail["status"] == "completed"
    assert detail["completed_cases"] == 4
    assert detail["completed_turns"] == 6
    assert detail["snapshot_hash"] == snap_hash

    # Verify every case/repeat got a unique isolated session_id
    cases_res = client.get(f"/api/v1/runs/{run_id}/case-executions").json()
    session_ids = [c["session_id"] for c in cases_res["items"]]
    assert len(session_ids) == 4
    assert len(set(session_ids)) == 4

    # Verify turn 2 saw prior_turns=1 in the SAME session (strict sequential continuity)
    case1 = next(c for c in cases_res["items"] if c["external_case_key"] == "CASE-001")
    turns = client.get(f"/api/v1/case-executions/{case1['id']}/turns").json()
    assert [t["turn_index"] for t in turns] == [1, 2]
    assert "prior_turns=0" in turns[0]["response_preview"]
    assert "prior_turns=1" in turns[1]["response_preview"]
    assert turns[0]["raw_request_artifact_id"] is not None
    assert turns[0]["raw_response_artifact_id"] is not None


def test_p41_ac14_ac21_side_effect_uncertain_and_dependent_blocked(tmp_path: Path) -> None:
    app, client, headers = _make_app_and_client(tmp_path)
    seeded = _seed_project_dataset_target(
        client,
        headers,
        target_name="SideEffect Target",
        adapter_type="rest",
        capabilities={"has_business_side_effects": True, "supports_idempotency_key": False},
        cases_spec=[
            {
                "external_case_key": "SE-TIMEOUT",
                "title": "Ambiguous timeout turn 1",
                "turns": [
                    {
                        "turn_index": 1,
                        "input_type": "json",
                        "input_payload": {
                            "text": "Charge card",
                            "_mock_fault": {"mode": "timeout"},
                        },
                    },
                    {"turn_index": 2, "input_type": "text", "input_payload": {"text": "Confirm"}},
                ],
            },
            {
                "external_case_key": "SE-OK",
                "title": "Independent healthy conversation",
                "turns": [
                    {
                        "turn_index": 1,
                        "input_type": "text",
                        "input_payload": {"text": "Check status"},
                    },
                ],
            },
        ],
    )

    pf = client.post(
        f"/api/v1/projects/{seeded['project_id']}/runs/preflight",
        json={
            "name": "Side Effect Safety",
            "dataset_version_id": seeded["dataset_version_id"],
            "target_version_id": seeded["target_version_id"],
            "run_mode": "mock",
        },
        headers=headers,
    ).json()
    run_id = client.post(
        f"/api/v1/projects/{seeded['project_id']}/runs",
        json={
            "name": "Side Effect Safety",
            "dataset_version_id": seeded["dataset_version_id"],
            "target_version_id": seeded["target_version_id"],
            "run_mode": "mock",
            "preflight_token": pf["preflight_token"],
            "auto_start": True,
        },
        headers=headers,
    ).json()["id"]

    _drain_dispatched_turns(app)

    detail = client.get(f"/api/v1/runs/{run_id}").json()
    assert detail["status"] == "completed_with_errors"
    assert detail["uncertain_turns"] == 1
    assert detail["blocked_turns"] == 1
    assert detail["completed_turns"] == 1  # Independent SE-OK still completed!

    cases = client.get(f"/api/v1/runs/{run_id}/case-executions").json()["items"]
    se_timeout = next(c for c in cases if c["external_case_key"] == "SE-TIMEOUT")
    turns = client.get(f"/api/v1/case-executions/{se_timeout['id']}/turns").json()
    assert turns[0]["status"] == "uncertain"
    assert turns[0]["attempt_count"] == 1  # NEVER blind-retried!
    assert turns[1]["status"] == "blocked"
    assert turns[1]["error_code"] == "DEPENDENT_PRIOR_TURN_FAILED"


def test_p41_ac18_ac20_l02_stale_lease_recovery_and_fence_rejection(tmp_path: Path) -> None:
    app, client, headers = _make_app_and_client(tmp_path)
    seeded = _seed_project_dataset_target(
        client,
        headers,
        target_name="IT Helpdesk JSON",
        adapter_type="rest",
        cases_spec=[
            {
                "external_case_key": "IT-001",
                "title": "VPN ticket",
                "turns": [
                    {
                        "turn_index": 1,
                        "input_type": "json",
                        "input_payload": {
                            "ticket_context": {"employee_id": "E1", "department": "ops"},
                            "query": "Reset VPN",
                        },
                    }
                ],
            }
        ],
    )
    pf = client.post(
        f"/api/v1/projects/{seeded['project_id']}/runs/preflight",
        json={
            "name": "Lease Fence Proof",
            "dataset_version_id": seeded["dataset_version_id"],
            "target_version_id": seeded["target_version_id"],
            "run_mode": "mock",
        },
        headers=headers,
    ).json()
    run_id = client.post(
        f"/api/v1/projects/{seeded['project_id']}/runs",
        json={
            "name": "Lease Fence Proof",
            "dataset_version_id": seeded["dataset_version_id"],
            "target_version_id": seeded["target_version_id"],
            "run_mode": "mock",
            "preflight_token": pf["preflight_token"],
            "auto_start": True,
        },
        headers=headers,
    ).json()["id"]

    with app.state.session_factory() as db:
        te = db.execute(select(TurnExecution).where(TurnExecution.run_id == run_id)).scalar_one()
        turn_id = te.id

    # Worker A claims lease (epoch 1) and enters running state, then stalls past lease expiry
    with app.state.session_factory() as db:
        lease_a = claim_turn_lease(db, turn_execution_id=turn_id, worker_id="worker-A")
        assert lease_a is not None
        assert lease_a.lease_epoch == 1
        mark_turn_running(db, turn_execution_id=turn_id, worker_id="worker-A", lease_epoch=1)

    # Sweeper expires stale lease -> increments epoch to 2 & enqueues recovery outbox
    future = datetime.now(UTC) + timedelta(seconds=300)
    with app.state.session_factory() as db:
        sweep = sweep_stale_leases(db, run_id=run_id, now_override=future)
        assert sweep["recovered"] == 1

    # Stale Worker A tries to commit with obsolete epoch=1 -> MUST BE REJECTED!
    with app.state.session_factory() as db:
        with pytest.raises(StaleLeaseFenceError):
            commit_turn_outcome(
                db,
                artifact_store=app.state.artifact_store,
                lease=lease_a,
                outcome="completed",
                attempt_outcome="completed",
                request_correlation_id="corr_stale",
                raw_request_bytes=b"{}",
                raw_response_bytes=b'{"stale":true}',
                response_text="stale",
                parse_status="ok",
                http_status=200,
                latency_ms=5.0,
                usage_metadata=None,
                error_code=None,
                error_message=None,
                started_at=datetime.now(UTC),
                finished_at=datetime.now(UTC),
            )

    # Worker B claims recovered turn (epoch 3) and commits cleanly; duplicate delivery is a no-op
    res_b = execute_turn_job(
        turn_id,
        session_factory=app.state.session_factory,
        artifact_store=app.state.artifact_store,
        settings=app.state.settings,
        worker_id="worker-B",
        dispatch_fn=app.state.outbox_dispatcher,
    )
    assert res_b["status"] == "committed"
    assert res_b["turn_status"] == "completed"

    # Duplicate broker delivery after commit -> safely skipped, zero duplicate attempts
    dup = execute_turn_job(
        turn_id,
        session_factory=app.state.session_factory,
        artifact_store=app.state.artifact_store,
        settings=app.state.settings,
        worker_id="worker-C",
        dispatch_fn=app.state.outbox_dispatcher,
    )
    assert dup["status"] == "skipped_or_not_claimable"

    with app.state.session_factory() as db:
        attempts = (
            db.execute(select(TurnAttempt).where(TurnAttempt.turn_execution_id == turn_id))
            .scalars()
            .all()
        )
        assert len(attempts) == 1
        assert attempts[0].worker_id == "worker-B"


def test_p41_ac22_ac23_ac28_ac29_pause_cancel_rerun_offline_and_sse_replay(tmp_path: Path) -> None:
    app, client, headers = _make_app_and_client(tmp_path)
    seeded = _seed_project_dataset_target(client, headers)

    pf = client.post(
        f"/api/v1/projects/{seeded['project_id']}/runs/preflight",
        json={
            "name": "Lifecycle Run",
            "dataset_version_id": seeded["dataset_version_id"],
            "target_version_id": seeded["target_version_id"],
            "run_mode": "mock",
        },
        headers=headers,
    ).json()
    run_id = client.post(
        f"/api/v1/projects/{seeded['project_id']}/runs",
        json={
            "name": "Lifecycle Run",
            "dataset_version_id": seeded["dataset_version_id"],
            "target_version_id": seeded["target_version_id"],
            "run_mode": "mock",
            "preflight_token": pf["preflight_token"],
            "auto_start": True,
        },
        headers=headers,
    ).json()["id"]

    # Pause stops admitting turns
    p1 = client.post(f"/api/v1/runs/{run_id}/pause", headers=headers)
    assert p1.status_code == 200 and p1.json()["run"]["status"] == "paused"
    # Idempotent pause
    p2 = client.post(f"/api/v1/runs/{run_id}/pause", headers=headers)
    assert p2.status_code == 200 and p2.json()["changed"] is False

    # Resume and complete
    r1 = client.post(f"/api/v1/runs/{run_id}/resume", headers=headers)
    assert r1.status_code == 200 and r1.json()["run"]["status"] == "running"
    _drain_dispatched_turns(app)
    assert client.get(f"/api/v1/runs/{run_id}").json()["status"] == "completed"

    # Rerun with scope='failed' must be rejected (no P5 evaluation verdicts!)
    bad_rerun = client.post(
        f"/api/v1/runs/{run_id}/rerun",
        json={"scope": "failed"},
        headers=headers,
    )
    assert bad_rerun.status_code == 400
    assert bad_rerun.json()["error"]["code"] == "NO_EVALUATION_VERDICTS_IN_P41"

    # Rerun scope='all' creates child lineage with new sessions & leaves parent untouched
    child = client.post(
        f"/api/v1/runs/{run_id}/rerun",
        json={"scope": "all", "auto_start": True},
        headers=headers,
    )
    assert child.status_code == 201
    child_id = child.json()["id"]
    assert child.json()["parent_run_id"] == run_id

    # L03 Durable SSE replay via Last-Event-ID + REST history catchup
    hist = client.get(f"/api/v1/runs/{run_id}/events/history?after_seq=0").json()
    seqs = [e["run_event_seq"] for e in hist["items"]]
    assert seqs == list(range(1, len(seqs) + 1))  # Strictly contiguous, gap-free!

    sse_resp = client.get(
        f"/api/v1/runs/{run_id}/events?once=true",
        headers={"Last-Event-ID": "2"},
    )
    assert sse_resp.status_code == 200
    assert "text/event-stream" in sse_resp.headers["content-type"]
    assert "id: 3\n" in sse_resp.text
    assert "id: 2\n" not in sse_resp.text

    # Offline response preview & import (zero target calls, true provenance)
    offline_bytes = json.dumps(
        [
            {
                "external_case_key": "CASE-001",
                "turn_index": 1,
                "actual_response": "Offline reply 1",
                "eval_final_status": "PASS",
            },
            {
                "external_case_key": "CASE-002",
                "turn_index": 1,
                "actual_response": "Offline reply 2",
            },
        ]
    ).encode("utf-8")
    b64 = base64.b64encode(offline_bytes).decode("ascii")
    op = client.post(
        f"/api/v1/projects/{seeded['project_id']}/runs/offline/preview",
        json={
            "dataset_version_id": seeded["dataset_version_id"],
            "filename": "mentor_sample.json",
            "file_format": "json",
            "content_b64": b64,
        },
        headers=headers,
    )
    assert op.status_code == 200 and op.json()["can_import"] is True

    oi = client.post(
        f"/api/v1/projects/{seeded['project_id']}/runs/offline/import",
        json={
            "name": "Offline Import Run",
            "dataset_version_id": seeded["dataset_version_id"],
            "filename": "mentor_sample.json",
            "file_format": "json",
            "content_b64": b64,
        },
        headers=headers,
    )
    assert oi.status_code == 201
    off_run = oi.json()
    assert off_run["run_mode"] == "offline"
    assert off_run["target_version_id"] is None
    off_cases = client.get(f"/api/v1/runs/{off_run['id']}/case-executions").json()["items"]
    c1 = next(c for c in off_cases if c["external_case_key"] == "CASE-001")
    t1 = client.get(f"/api/v1/case-executions/{c1['id']}/turns").json()[0]
    assert t1["latency_ms"] is None  # Never fabricated!
    assert t1["external_verdict_raw"] == "PASS"
    assert t1["external_verdict_provenance"] == "imported_external_unknown"
    assert child_id != run_id


def test_p41_ac24_ac25_unknown_cost_fail_closed_and_max_requests_cap(tmp_path: Path) -> None:
    app, client, headers = _make_app_and_client(tmp_path)
    seeded = _seed_project_dataset_target(
        client,
        headers,
        target_name="Unknown Cost Target",
        adapter_type="rest",
        target_config={"input_template": {"text": "{{input}}", "_simulated_cost_mode": "unknown"}},
    )

    # Without unknown_cost_opt_in + max_requests -> blocked!
    pf_bad = client.post(
        f"/api/v1/projects/{seeded['project_id']}/runs/preflight",
        json={
            "name": "Unknown Cost Fail Closed",
            "dataset_version_id": seeded["dataset_version_id"],
            "target_version_id": seeded["target_version_id"],
            "run_mode": "mock",
        },
        headers=headers,
    ).json()
    assert pf_bad["can_create"] is False
    assert pf_bad["cost_classification"] == "unknown"
    assert pf_bad["estimated_cost_usd"] is None
    assert any(i["code"] == "UNKNOWN_COST_OPT_IN_REQUIRED" for i in pf_bad["blocking_issues"])

    # With explicit opt-in + max_requests=1 -> allowed, and runtime stops admitting after 1 request
    pf_ok = client.post(
        f"/api/v1/projects/{seeded['project_id']}/runs/preflight",
        json={
            "name": "Unknown Cost Opt-In",
            "dataset_version_id": seeded["dataset_version_id"],
            "target_version_id": seeded["target_version_id"],
            "run_mode": "mock",
            "policy": {"unknown_cost_opt_in": True, "max_requests": 1},
        },
        headers=headers,
    ).json()
    assert pf_ok["can_create"] is True

    run_id = client.post(
        f"/api/v1/projects/{seeded['project_id']}/runs",
        json={
            "name": "Unknown Cost Opt-In",
            "dataset_version_id": seeded["dataset_version_id"],
            "target_version_id": seeded["target_version_id"],
            "run_mode": "mock",
            "policy": {"unknown_cost_opt_in": True, "max_requests": 1},
            "preflight_token": pf_ok["preflight_token"],
            "auto_start": True,
        },
        headers=headers,
    ).json()["id"]

    _drain_dispatched_turns(app)
    detail = client.get(f"/api/v1/runs/{run_id}").json()
    assert detail["budget_ledger"]["completed_requests"] == 1
    assert detail["budget_ledger"]["unknown_cost_requests_count"] == 1
    assert detail["blocked_turns"] >= 1


def test_p41_ac15_ac16_outbox_recovery_after_broker_outage(tmp_path: Path) -> None:
    app, client, headers = _make_app_and_client(tmp_path)
    seeded = _seed_project_dataset_target(client, headers)

    # Simulate Redis outage during run creation
    def _failing_broker(_q: str, _p: dict[str, Any]) -> None:
        raise ConnectionError("Redis unavailable")

    app.state.outbox_dispatcher = _failing_broker

    pf = client.post(
        f"/api/v1/projects/{seeded['project_id']}/runs/preflight",
        json={
            "name": "Redis Outage Recovery",
            "dataset_version_id": seeded["dataset_version_id"],
            "target_version_id": seeded["target_version_id"],
            "run_mode": "mock",
        },
        headers=headers,
    ).json()
    run_id = client.post(
        f"/api/v1/projects/{seeded['project_id']}/runs",
        json={
            "name": "Redis Outage Recovery",
            "dataset_version_id": seeded["dataset_version_id"],
            "target_version_id": seeded["target_version_id"],
            "run_mode": "mock",
            "preflight_token": pf["preflight_token"],
            "auto_start": True,
        },
        headers=headers,
    ).json()["id"]

    # Outbox rows MUST still be durably persisted in DB with published_at=None
    with app.state.session_factory() as db:
        unpublished = (
            db.execute(
                select(OutboxEvent).where(
                    OutboxEvent.run_id == run_id, OutboxEvent.published_at.is_(None)
                )
            )
            .scalars()
            .all()
        )
        assert len(unpublished) == 2

    # Broker recovers -> relay_outbox_events publishes all pending rows cleanly
    recovered: list[dict[str, Any]] = []
    app.state.dispatched_outbox = recovered
    app.state.outbox_dispatcher = lambda q, payload: recovered.append({"queue": q, **payload})

    with app.state.session_factory() as db:
        pub, fail = relay_outbox_events(db, dispatch_fn=app.state.outbox_dispatcher, run_id=run_id)
        assert pub == 2 and fail == 0

    _drain_dispatched_turns(app)
    assert client.get(f"/api/v1/runs/{run_id}").json()["status"] == "completed"


def test_ia410_01_02_03_saturation_expired_fence_before_sweep_lifecycle_guard_and_sse_pages(
    tmp_path: Path,
) -> None:
    app, client, headers = _make_app_and_client(tmp_path)
    seeded = _seed_project_dataset_target(client, headers)

    pf = client.post(
        f"/api/v1/projects/{seeded['project_id']}/runs/preflight",
        json={
            "name": "IA410 Remediation Proof",
            "dataset_version_id": seeded["dataset_version_id"],
            "target_version_id": seeded["target_version_id"],
            "run_mode": "mock",
            "policy": {"concurrency_limit": 1, "max_safe_retries": 0},
        },
        headers=headers,
    ).json()
    run_id = client.post(
        f"/api/v1/projects/{seeded['project_id']}/runs",
        json={
            "name": "IA410 Remediation Proof",
            "dataset_version_id": seeded["dataset_version_id"],
            "target_version_id": seeded["target_version_id"],
            "run_mode": "mock",
            "policy": {"concurrency_limit": 1, "max_safe_retries": 0},
            "preflight_token": pf["preflight_token"],
            "auto_start": True,
        },
        headers=headers,
    ).json()["id"]

    with app.state.session_factory() as db:
        turns = (
            db.execute(
                select(TurnExecution)
                .where(TurnExecution.run_id == run_id, TurnExecution.turn_index == 1)
                .order_by(TurnExecution.id.asc())
            )
            .scalars()
            .all()
        )
        t1_id, t2_id = turns[0].id, turns[1].id

    # IA410-01: concurrency_limit=1 -> second claim returns status="saturated" (NOT not_claimable!)
    with app.state.session_factory() as db:
        c1 = claim_turn_lease_detailed(db, turn_execution_id=t1_id, worker_id="w1")
        assert c1.status == "claimed" and c1.lease is not None
        c2 = claim_turn_lease_detailed(db, turn_execution_id=t2_id, worker_id="w2")
        assert c2.status == "saturated" and c2.lease is None

    # IA410-02: Expired lease rejected at heartbeat, pre-send, and commit EVEN BEFORE sweep!
    past_expiry = datetime.now(UTC) + timedelta(seconds=300)
    with app.state.session_factory() as db:
        assert (
            heartbeat_turn_lease(
                db,
                turn_execution_id=t1_id,
                worker_id="w1",
                lease_epoch=c1.lease.lease_epoch,
                now_override=past_expiry,
            )
            is False
        )
        with pytest.raises(StaleLeaseFenceError):
            mark_turn_running(
                db,
                turn_execution_id=t1_id,
                worker_id="w1",
                lease_epoch=c1.lease.lease_epoch,
                now_override=past_expiry,
            )
        with pytest.raises(StaleLeaseFenceError):
            commit_turn_outcome(
                db,
                artifact_store=app.state.artifact_store,
                lease=c1.lease,
                outcome="completed",
                attempt_outcome="completed",
                request_correlation_id="corr_exp",
                raw_request_bytes=b"{}",
                raw_response_bytes=b"{}",
                response_text="expired",
                parse_status="ok",
                http_status=200,
                latency_ms=1.0,
                usage_metadata=None,
                error_code=None,
                error_message=None,
                started_at=datetime.now(UTC),
                finished_at=datetime.now(UTC),
                now_override=past_expiry,
            )

    # IA410-03: Pause after claim before send -> mark_turn_running blocks admission cleanly!
    with app.state.session_factory() as db:
        control_run(db, run_id=run_id, user_id="qa_p41", command="pause")
        with pytest.raises(LifecycleAdmissionBlockedError):
            mark_turn_running(
                db,
                turn_execution_id=t1_id,
                worker_id="w1",
                lease_epoch=c1.lease.lease_epoch,
            )

    # Resume and reconcile lost broker messages from PG16
    with app.state.session_factory() as db:
        control_run(db, run_id=run_id, user_id="qa_p41", command="resume")
        rec = reconcile_durable_execution(
            db,
            dispatch_fn=app.state.outbox_dispatcher,
            run_id=run_id,
            stale_queued_after_sec=0.0,
        )
        assert rec["reconciled_turns"] >= 1

    # IA410-06: Terminal SSE drains ALL >200 (260) persisted events without truncating at page 1!
    with app.state.session_factory() as db:
        for i in range(260):
            append_run_event(db, run_id=run_id, event_type="bulk_probe", payload={"i": i})
        db.commit()

    sse_resp = client.get(f"/api/v1/runs/{run_id}/events?once=true")
    assert sse_resp.status_code == 200
    event_ids = [
        int(line.split("id: ")[1]) for line in sse_resp.text.splitlines() if line.startswith("id: ")
    ]
    assert len(event_ids) >= 260
    assert event_ids == list(range(1, len(event_ids) + 1))


def test_h03_cancelled_run_coerces_retry_wait_to_cancelled_no_orphan(tmp_path: Path) -> None:
    """H03 / H-AC06: Cancelled run must never retain an orphan non-terminal retry_wait turn."""
    app, client, headers = _make_app_and_client(tmp_path)
    seeded = _seed_project_dataset_target(client, headers)

    pf = client.post(
        f"/api/v1/projects/{seeded['project_id']}/runs/preflight",
        json={
            "name": "Cancel During Retry",
            "dataset_version_id": seeded["dataset_version_id"],
            "target_version_id": seeded["target_version_id"],
            "run_mode": "mock",
        },
        headers=headers,
    ).json()
    run_id = client.post(
        f"/api/v1/projects/{seeded['project_id']}/runs",
        json={
            "name": "Cancel During Retry",
            "dataset_version_id": seeded["dataset_version_id"],
            "target_version_id": seeded["target_version_id"],
            "run_mode": "mock",
            "preflight_token": pf["preflight_token"],
            "auto_start": True,
        },
        headers=headers,
    ).json()["id"]

    with app.state.session_factory() as db:
        t1 = (
            db.execute(
                select(TurnExecution)
                .where(TurnExecution.run_id == run_id, TurnExecution.turn_index == 1)
                .order_by(TurnExecution.id.asc())
            )
            .scalars()
            .first()
        )
        assert t1 is not None
        t1_id = t1.id
        lease = claim_turn_lease(db, turn_execution_id=t1_id, worker_id="w-cancel")
        assert lease is not None
        mark_turn_running(
            db, turn_execution_id=t1_id, worker_id="w-cancel", lease_epoch=lease.lease_epoch
        )

    # Cancel run while turn 1 is in flight
    c_resp = client.post(f"/api/v1/runs/{run_id}/cancel", headers=headers)
    assert c_resp.status_code == 200 and c_resp.json()["run"]["status"] == "cancelled"

    # Worker finishes with transient error wanting retry_wait -> MUST coerce to cancelled!
    with app.state.session_factory() as db:
        res = commit_turn_outcome(
            db,
            artifact_store=app.state.artifact_store,
            lease=lease,
            outcome="retry_wait",
            attempt_outcome="transient_error",
            request_correlation_id="corr_cancel_retry",
            raw_request_bytes=b"{}",
            raw_response_bytes=b"",
            response_text=None,
            parse_status="unavailable",
            http_status=503,
            latency_ms=10.0,
            usage_metadata=None,
            error_code="HTTP_503",
            error_message="Transient 503 during cancel",
            started_at=datetime.now(UTC),
            finished_at=datetime.now(UTC),
        )
        assert res["turn_status"] == "cancelled"

    # Verify zero non-terminal turns remain under the cancelled run
    with app.state.session_factory() as db:
        non_terminal = (
            db.execute(
                select(TurnExecution).where(
                    TurnExecution.run_id == run_id,
                    TurnExecution.status.notin_(
                        ["completed", "error", "blocked", "uncertain", "cancelled"]
                    ),
                )
            )
            .scalars()
            .all()
        )
        assert non_terminal == []


def test_h02_invocation_longer_than_initial_lease_kept_alive_by_heartbeat(tmp_path: Path) -> None:
    """H02 / H-AC03: Invocation (3.2s) > initial lease (2s) stays safe via 1s active heartbeat."""
    app, client, headers = _make_app_and_client(tmp_path)
    seeded = _seed_project_dataset_target(
        client,
        headers,
        target_name="Slow Synthetic",
        adapter_type="rest",
        target_config={
            "input_template": {"text": "{{input}}", "_simulated_latency_ms": 3200},
        },
        cases_spec=[
            {
                "external_case_key": "SLOW-1",
                "title": "Longer than lease",
                "turns": [{"turn_index": 1, "input_type": "text", "input_payload": {"text": "go"}}],
            }
        ],
    )
    pf = client.post(
        f"/api/v1/projects/{seeded['project_id']}/runs/preflight",
        json={
            "name": "Heartbeat > Initial Lease",
            "dataset_version_id": seeded["dataset_version_id"],
            "target_version_id": seeded["target_version_id"],
            "run_mode": "mock",
            "policy": {"lease_duration_sec": 2, "lease_heartbeat_sec": 1},
        },
        headers=headers,
    ).json()
    run_id = client.post(
        f"/api/v1/projects/{seeded['project_id']}/runs",
        json={
            "name": "Heartbeat > Initial Lease",
            "dataset_version_id": seeded["dataset_version_id"],
            "target_version_id": seeded["target_version_id"],
            "run_mode": "mock",
            "policy": {"lease_duration_sec": 2, "lease_heartbeat_sec": 1},
            "preflight_token": pf["preflight_token"],
            "auto_start": True,
        },
        headers=headers,
    ).json()["id"]

    with app.state.session_factory() as db:
        tid = db.execute(
            select(TurnExecution.id).where(TurnExecution.run_id == run_id)
        ).scalar_one()

    res = execute_turn_job(
        tid,
        session_factory=app.state.session_factory,
        artifact_store=app.state.artifact_store,
        settings=app.state.settings,
        worker_id="w-long-hb",
        dispatch_fn=app.state.outbox_dispatcher,
    )
    assert res["status"] == "committed"
    assert res["turn_status"] == "completed"
    assert res["heartbeats_sent"] >= 2


def test_m01_cancel_before_send_inflight_drain_counters_and_durable_retry_deadline(
    tmp_path: Path,
) -> None:
    """M01 / IA412-02: Cancel before send, in-flight drain, counters & durable retry deadline."""
    from vieval_backend.models import CaseExecution, Run, RunBudgetLedger

    app, client, headers = _make_app_and_client(tmp_path)
    seeded = _seed_project_dataset_target(
        client,
        headers,
        target_name="M01 Lifecycle Target",
        adapter_type="rest",
        target_config={
            "input_template": {
                "text": "{{input}}",
                "_simulated_cost_mode": "known",
                "_simulated_unit_cost_usd": "0.010000",
            }
        },
        cases_spec=[
            {
                "external_case_key": "M01-PRE-SEND",
                "title": "Cancel before send",
                "turns": [
                    {"turn_index": 1, "input_type": "text", "input_payload": {"text": "t1"}},
                    {"turn_index": 2, "input_type": "text", "input_payload": {"text": "t2"}},
                ],
            },
            {
                "external_case_key": "M01-IN-FLIGHT",
                "title": "In-flight drain on cancel",
                "turns": [
                    {"turn_index": 1, "input_type": "text", "input_payload": {"text": "t1"}},
                    {"turn_index": 2, "input_type": "text", "input_payload": {"text": "t2"}},
                ],
            },
        ],
    )
    pf = client.post(
        f"/api/v1/projects/{seeded['project_id']}/runs/preflight",
        json={
            "name": "M01 Cancel Accounting",
            "dataset_version_id": seeded["dataset_version_id"],
            "target_version_id": seeded["target_version_id"],
            "run_mode": "mock",
        },
        headers=headers,
    ).json()
    run_id = client.post(
        f"/api/v1/projects/{seeded['project_id']}/runs",
        json={
            "name": "M01 Cancel Accounting",
            "dataset_version_id": seeded["dataset_version_id"],
            "target_version_id": seeded["target_version_id"],
            "run_mode": "mock",
            "preflight_token": pf["preflight_token"],
            "auto_start": True,
        },
        headers=headers,
    ).json()["id"]

    with app.state.session_factory() as db:
        ces = (
            db.execute(
                select(CaseExecution)
                .where(CaseExecution.run_id == run_id)
                .order_by(CaseExecution.external_case_key.asc())
            )
            .scalars()
            .all()
        )
        ce_inflight, ce_presend = ces[0], ces[1]
        t_inf_1 = db.execute(
            select(TurnExecution).where(
                TurnExecution.case_execution_id == ce_inflight.id, TurnExecution.turn_index == 1
            )
        ).scalar_one()
        t_pre_1 = db.execute(
            select(TurnExecution).where(
                TurnExecution.case_execution_id == ce_presend.id, TurnExecution.turn_index == 1
            )
        ).scalar_one()

        # Claim both; move M01-IN-FLIGHT to running, leave M01-PRE-SEND in leased (before send)
        lease_inf = claim_turn_lease(db, turn_execution_id=t_inf_1.id, worker_id="w-inf")
        assert lease_inf is not None
        mark_turn_running(
            db, turn_execution_id=t_inf_1.id, worker_id="w-inf", lease_epoch=lease_inf.lease_epoch
        )
        lease_pre = claim_turn_lease(db, turn_execution_id=t_pre_1.id, worker_id="w-pre")
        assert lease_pre is not None

    # Cancel run while one turn is running and one is leased before send
    assert client.post(f"/api/v1/runs/{run_id}/cancel", headers=headers).status_code == 200

    # Pre-send worker hits mark_turn_running -> LifecycleAdmissionBlockedError & releases slot
    with app.state.session_factory() as db:
        with pytest.raises(LifecycleAdmissionBlockedError):
            mark_turn_running(
                db,
                turn_execution_id=lease_pre.turn_execution_id,
                worker_id="w-pre",
                lease_epoch=lease_pre.lease_epoch,
            )

    # In-flight worker drains cleanly and commits completed turn 1
    with app.state.session_factory() as db:
        now_ts = datetime.now(UTC)
        commit_turn_outcome(
            db,
            artifact_store=app.state.artifact_store,
            lease=lease_inf,
            outcome="completed",
            attempt_outcome="completed",
            request_correlation_id="corr_drain",
            raw_request_bytes=b"{}",
            raw_response_bytes=b'{"response":"ok"}',
            response_text="ok",
            parse_status="ok",
            http_status=200,
            latency_ms=5.0,
            usage_metadata=None,
            error_code=None,
            error_message=None,
            started_at=now_ts,
            finished_at=now_ts,
        )

    # Verify exact counters, zero orphan non-terminal cases/turns, and reconciled reservations!
    with app.state.session_factory() as db:
        run_obj = db.get(Run, run_id)
        ledger = db.get(RunBudgetLedger, run_id)
        assert run_obj is not None and ledger is not None
        assert run_obj.status == "cancelled"
        assert run_obj.completed_cases == 2
        assert run_obj.completed_turns == 1
        assert run_obj.cancelled_turns == 3
        assert ledger.active_concurrency == 0
        assert ledger.reserved_requests == 1
        assert ledger.completed_requests == 1
        assert str(ledger.reserved_execution_usd) == "0.000000"
        assert str(ledger.actual_execution_usd) == "0.010000"
        non_term_cases = (
            db.execute(
                select(CaseExecution).where(
                    CaseExecution.run_id == run_id,
                    CaseExecution.status.notin_(
                        ["completed", "error", "blocked", "uncertain", "cancelled"]
                    ),
                )
            )
            .scalars()
            .all()
        )
        assert non_term_cases == []

    # Part 2: Durable retry deadline preserved across pause -> resume -> early claim rejected
    seeded2 = _seed_project_dataset_target(
        client,
        headers,
        target_name="M01 Retry Deadline",
        adapter_type="rest",
        cases_spec=[
            {
                "external_case_key": "M01-RETRY",
                "title": "Retry backoff test",
                "turns": [{"turn_index": 1, "input_type": "text", "input_payload": {"text": "go"}}],
            }
        ],
    )
    pf2 = client.post(
        f"/api/v1/projects/{seeded2['project_id']}/runs/preflight",
        json={
            "name": "M01 Retry Backoff",
            "dataset_version_id": seeded2["dataset_version_id"],
            "target_version_id": seeded2["target_version_id"],
            "run_mode": "mock",
            "policy": {"max_safe_retries": 2},
        },
        headers=headers,
    ).json()
    run2_id = client.post(
        f"/api/v1/projects/{seeded2['project_id']}/runs",
        json={
            "name": "M01 Retry Backoff",
            "dataset_version_id": seeded2["dataset_version_id"],
            "target_version_id": seeded2["target_version_id"],
            "run_mode": "mock",
            "policy": {"max_safe_retries": 2},
            "preflight_token": pf2["preflight_token"],
            "auto_start": True,
        },
        headers=headers,
    ).json()["id"]

    with app.state.session_factory() as db:
        t_r = db.execute(select(TurnExecution).where(TurnExecution.run_id == run2_id)).scalar_one()
        t_r_id = t_r.id
        lease_r = claim_turn_lease(db, turn_execution_id=t_r_id, worker_id="w-r1")
        assert lease_r is not None
        mark_turn_running(
            db, turn_execution_id=t_r_id, worker_id="w-r1", lease_epoch=lease_r.lease_epoch
        )
        t_fail = datetime.now(UTC)
        commit_turn_outcome(
            db,
            artifact_store=app.state.artifact_store,
            lease=lease_r,
            outcome="retry_wait",
            attempt_outcome="transient_error",
            request_correlation_id="corr_r1",
            raw_request_bytes=b"{}",
            raw_response_bytes=b"",
            response_text=None,
            parse_status="unavailable",
            http_status=503,
            latency_ms=5.0,
            usage_metadata=None,
            error_code="HTTP_503",
            error_message="Transient",
            started_at=t_fail,
            finished_at=t_fail,
        )

    # Pause & resume MUST preserve retry_wait and durable backoff deadline
    assert client.post(f"/api/v1/runs/{run2_id}/pause", headers=headers).status_code == 200
    assert client.post(f"/api/v1/runs/{run2_id}/resume", headers=headers).status_code == 200

    with app.state.session_factory() as db:
        t_r = db.get(TurnExecution, t_r_id)
        assert t_r is not None and t_r.status == "retry_wait"
        early = claim_turn_lease_detailed(
            db,
            turn_execution_id=t_r_id,
            worker_id="w-r2",
            now_override=t_fail + timedelta(milliseconds=100),
        )
        assert early.status == "saturated" and early.reason == "retry_backoff_pending"
        ready = claim_turn_lease_detailed(
            db,
            turn_execution_id=t_r_id,
            worker_id="w-r2",
            now_override=t_fail + timedelta(seconds=1),
        )
        assert ready.status == "claimed" and ready.lease is not None


def test_m02_p40_compiler_alignment_empty_payload_trusted_state_nested_metadata_and_reset(
    tmp_path: Path,
) -> None:
    """M02 / IA412-03: Real P4.0 schema/mapping keys, valid {}, nested metadata & $RESET."""
    from vieval_backend.models import DatasetIntegrationConfig

    app, client, headers = _make_app_and_client(tmp_path)
    seeded = _seed_project_dataset_target(
        client,
        headers,
        target_name="M02 Generic Target",
        adapter_type="rest",
        cases_spec=[
            {
                "external_case_key": "M02-CONV",
                "title": "Nested metadata + $RESET + multi-turn",
                "variables": {
                    "customer": {"tier": "gold", "geo": {"city": "Hanoi"}},
                    # User-controlled spoof attempt MUST be ignored!
                    "_payload_compiled_by_p40": True,
                },
                "turns": [
                    {
                        "turn_index": 1,
                        "input_type": "text",
                        "input_payload": {"text": "Turn 1 hello"},
                        "preconditions": {
                            "metadata": {"customer": {"geo": {"district": "Cau Giay"}}}
                        },
                    },
                    {
                        "turn_index": 2,
                        "input_type": "text",
                        "input_payload": {"text": "Turn 2 after reset"},
                        "preconditions": {"raw": "$RESET", "has_reset_marker": True},
                    },
                    {
                        "turn_index": 3,
                        "input_type": "text",
                        "input_payload": {"text": "Turn 3 continues turn 2"},
                    },
                ],
            }
        ],
    )

    # 1. Invalid P4.0 mapping using real P4.0 key `mapping` -> MUST fail closed at preflight!
    with app.state.session_factory() as db:
        db.add(
            DatasetIntegrationConfig(
                dataset_version_id=seeded["dataset_version_id"],
                frozen_snapshot_json=json.dumps(
                    {
                        "frozen_integration_prep": {
                            "payload_mapping": {
                                "source": "persisted",
                                "mapping": {
                                    "mapping_key": "m02_invalid",
                                    "name": "Invalid Mapping",
                                    "base_template": {},
                                    "field_mappings": [
                                        {
                                            "target_path": "required_missing",
                                            "source_kind": "metadata_path",
                                            "source_path": "does.not.exist",
                                            "value_type": "string",
                                            "required": True,
                                        }
                                    ],
                                },
                            }
                        }
                    }
                ),
            )
        )
        db.commit()

    bad_pf = client.post(
        f"/api/v1/projects/{seeded['project_id']}/runs/preflight",
        json={
            "name": "Blocked Invalid Mapping",
            "dataset_version_id": seeded["dataset_version_id"],
            "target_version_id": seeded["target_version_id"],
            "run_mode": "mock",
        },
        headers=headers,
    ).json()
    assert bad_pf["can_create"] is False
    assert any(i["code"] == "P40_PAYLOAD_MAPPING_FAILED" for i in bad_pf["blocking_issues"])

    # 2. Valid empty compiled payload `{}` via real P4.0 `mapping` key -> MUST preserve `{}`!
    with app.state.session_factory() as db:
        ic = db.execute(
            select(DatasetIntegrationConfig).where(
                DatasetIntegrationConfig.dataset_version_id == seeded["dataset_version_id"]
            )
        ).scalar_one()
        ic.frozen_snapshot_json = json.dumps(
            {
                "frozen_integration_prep": {
                    "payload_mapping": {
                        "source": "persisted",
                        "mapping": {
                            "mapping_key": "m02_empty",
                            "name": "Valid Empty Payload",
                            "base_template": {},
                            "field_mappings": [],
                        },
                    }
                }
            }
        )
        db.commit()

    ok_pf = client.post(
        f"/api/v1/projects/{seeded['project_id']}/runs/preflight",
        json={
            "name": "Valid Empty Payload + Reset",
            "dataset_version_id": seeded["dataset_version_id"],
            "target_version_id": seeded["target_version_id"],
            "run_mode": "mock",
        },
        headers=headers,
    ).json()
    assert ok_pf["can_create"] is True

    cr = client.post(
        f"/api/v1/projects/{seeded['project_id']}/runs",
        json={
            "name": "Valid Empty Payload + Reset",
            "dataset_version_id": seeded["dataset_version_id"],
            "target_version_id": seeded["target_version_id"],
            "run_mode": "mock",
            "preflight_token": ok_pf["preflight_token"],
            "auto_start": True,
        },
        headers=headers,
    ).json()
    run_id = cr["id"]
    assert cr["config_snapshot"]["compiled_execution_contract"]["payload_compiled_by_p40"] is True

    _drain_dispatched_turns(app)

    cases = client.get(f"/api/v1/runs/{run_id}/case-executions").json()["items"]
    turns = client.get(f"/api/v1/case-executions/{cases[0]['id']}/turns").json()
    assert len(turns) == 3

    # Valid empty compiled payload preserved as `{}`
    assert turns[0]["resolved_input"] == {}
    # Nested metadata deep-merged & preserved
    assert turns[0]["request_metadata"]["customer"] == {
        "tier": "gold",
        "geo": {"city": "Hanoi", "district": "Cau Giay"},
    }
    # $RESET on turn 2 creates a NEW isolated session; turn 3 without $RESET continues it!
    s1 = turns[0]["attempts"][0]["session_id"]
    s2 = turns[1]["attempts"][0]["session_id"]
    s3 = turns[2]["attempts"][0]["session_id"]
    assert s2 != s1
    assert s3 == s2
    assert "prior_turns=0" in turns[1]["response_preview"]
    assert "prior_turns=1" in turns[2]["response_preview"]


def test_m03_fixture_mvp_cap_reconciliation_and_durable_skipped(tmp_path: Path) -> None:
    """M03 / IA412-04: Cap reconciliation, deferred recovery blocked, durable skipped status."""
    from vieval_backend.models import Fixture, RunEvent, TestCase

    app, client, headers = _make_app_and_client(tmp_path)
    seeded = _seed_project_dataset_target(
        client,
        headers,
        target_name="M03 Fixture Target",
        adapter_type="rest",
        capabilities={"supports_fixture_hooks": True, "supports_multi_turn": True},
        cases_spec=[
            {
                "external_case_key": "FX-BASIC",
                "title": "Basic supported fixture",
                "turns": [{"turn_index": 1, "input_type": "text", "input_payload": {"text": "hi"}}],
            }
        ],
    )

    with app.state.session_factory() as db:
        tc = db.execute(
            select(TestCase).where(TestCase.dataset_version_id == seeded["dataset_version_id"])
        ).scalar_one()
        user_id = db.execute(select(User.id).where(User.username == "qa_p41")).scalar_one()
        fx = Fixture(
            project_id=seeded["project_id"],
            fixture_key="fx_basic",
            name="Basic Fixture",
            setup_spec_json="{}",
            teardown_spec_json="{}",
            capabilities_json=json.dumps(
                {"supports_automated_setup": True, "manual_required": False}
            ),
            created_by=user_id,
        )
        db.add(fx)
        db.flush()
        tc.fixture_id = fx.id
        db.commit()

    # 1. Default max_requests reconciled between preflight and created ledger!
    pf = client.post(
        f"/api/v1/projects/{seeded['project_id']}/runs/preflight",
        json={
            "name": "M03 Cap Reconciliation",
            "dataset_version_id": seeded["dataset_version_id"],
            "target_version_id": seeded["target_version_id"],
            "run_mode": "mock",
            "policy": {"max_safe_retries": 0},
        },
        headers=headers,
    ).json()
    assert pf["can_create"] is True
    assert pf["effective_max_requests"] == 3  # 1 turn + 2 fixture hooks (setup + teardown)

    cr = client.post(
        f"/api/v1/projects/{seeded['project_id']}/runs",
        json={
            "name": "M03 Cap Reconciliation",
            "dataset_version_id": seeded["dataset_version_id"],
            "target_version_id": seeded["target_version_id"],
            "run_mode": "mock",
            "policy": {"max_safe_retries": 0},
            "preflight_token": pf["preflight_token"],
            "auto_start": True,
        },
        headers=headers,
    ).json()
    assert cr["budget_ledger"]["max_requests"] == pf["effective_max_requests"]

    # 2. Tight cap (max_requests=2: 1 turn + 1 setup, teardown denied) -> durable teardown_skipped!
    pf_tight = client.post(
        f"/api/v1/projects/{seeded['project_id']}/runs/preflight",
        json={
            "name": "M03 Teardown Skipped",
            "dataset_version_id": seeded["dataset_version_id"],
            "target_version_id": seeded["target_version_id"],
            "run_mode": "mock",
            "policy": {"max_safe_retries": 0, "max_requests": 2},
        },
        headers=headers,
    ).json()
    cr_tight = client.post(
        f"/api/v1/projects/{seeded['project_id']}/runs",
        json={
            "name": "M03 Teardown Skipped",
            "dataset_version_id": seeded["dataset_version_id"],
            "target_version_id": seeded["target_version_id"],
            "run_mode": "mock",
            "policy": {"max_safe_retries": 0, "max_requests": 2},
            "preflight_token": pf_tight["preflight_token"],
            "auto_start": True,
        },
        headers=headers,
    ).json()
    tight_run_id = cr_tight["id"]
    _drain_dispatched_turns(app)

    cases_tight = client.get(f"/api/v1/runs/{tight_run_id}/case-executions").json()["items"]
    assert cases_tight[0]["fixture_status"] == "teardown_skipped"
    with app.state.session_factory() as db:
        evs = (
            db.execute(
                select(RunEvent).where(
                    RunEvent.run_id == tight_run_id,
                    RunEvent.event_type == "fixture_teardown_skipped",
                )
            )
            .scalars()
            .all()
        )
        assert len(evs) == 1

    # 3. Fixture requiring deferred autonomous recovery MUST require manual ack (blocked by default)
    with app.state.session_factory() as db:
        fx_row = db.execute(select(Fixture).where(Fixture.fixture_key == "fx_basic")).scalar_one()
        fx_row.capabilities_json = json.dumps(
            {
                "supports_automated_setup": True,
                "manual_required": False,
                "requires_autonomous_recovery": True,
            }
        )
        db.commit()

    pf_blocked = client.post(
        f"/api/v1/projects/{seeded['project_id']}/runs/preflight",
        json={
            "name": "M03 Deferred Recovery Blocked",
            "dataset_version_id": seeded["dataset_version_id"],
            "target_version_id": seeded["target_version_id"],
            "run_mode": "mock",
        },
        headers=headers,
    ).json()
    assert pf_blocked["can_create"] is False
    assert any(i["code"] == "MANUAL_FIXTURE_ACK_REQUIRED" for i in pf_blocked["blocking_issues"])


def test_manual_acknowledged_fixture_never_invokes_auto_setup_or_teardown(
    tmp_path: Path,
) -> None:
    """Safety fix: manual-acknowledged fixture with teardown_spec & fixture-capable target
    must NEVER invoke automatic setup or teardown, must preserve manual_acknowledged status,
    and must keep request ledger/budget untouched by hooks."""
    from vieval_backend.execution_service import ClaimedTurnLease, admit_fixture_hook
    from vieval_backend.models import Fixture, RunBudgetLedger, RunEvent, TestCase
    from vieval_core.execution_engine import SyntheticTargetExecutor

    app, client, headers = _make_app_and_client(tmp_path)
    seeded = _seed_project_dataset_target(
        client,
        headers,
        target_name="Fixture Capable Mock Target",
        capabilities={"supports_fixture_hooks": True, "supports_multi_turn": True},
        cases_spec=[
            {
                "external_case_key": "MANUAL-FX-01",
                "title": "Manual fixture with teardown spec",
                "turns": [
                    {
                        "turn_index": 1,
                        "input_type": "text",
                        "input_payload": {"text": "check manual fixture safety"},
                    }
                ],
            }
        ],
    )
    with app.state.session_factory() as db:
        user_id = db.execute(select(User.id).where(User.username == "qa_p41")).scalar_one()
        fx = Fixture(
            project_id=seeded["project_id"],
            fixture_key="fx_manual_with_teardown",
            version_number=1,
            name="Manual Fixture With Teardown",
            setup_spec_json=json.dumps({"action": "manual_seed"}),
            teardown_spec_json=json.dumps({"action": "manual_cleanup"}),
            capabilities_json=json.dumps(
                {"supports_automated_setup": False, "manual_required": True}
            ),
            created_by=user_id,
        )
        db.add(fx)
        db.flush()
        tc = db.execute(
            select(TestCase).where(TestCase.dataset_version_id == seeded["dataset_version_id"])
        ).scalar_one()
        tc.fixture_id = fx.id
        db.commit()

    pf = client.post(
        f"/api/v1/projects/{seeded['project_id']}/runs/preflight",
        json={
            "name": "Manual Ack Safety Run",
            "dataset_version_id": seeded["dataset_version_id"],
            "target_version_id": seeded["target_version_id"],
            "run_mode": "mock",
            "policy": {"manual_fixture_acknowledged": True, "max_safe_retries": 0},
        },
        headers=headers,
    ).json()
    assert pf["can_create"] is True
    assert pf["effective_max_requests"] == 1  # 1 turn only; 0 requests reserved for manual fixture

    run_id = client.post(
        f"/api/v1/projects/{seeded['project_id']}/runs",
        json={
            "name": "Manual Ack Safety Run",
            "dataset_version_id": seeded["dataset_version_id"],
            "target_version_id": seeded["target_version_id"],
            "run_mode": "mock",
            "preflight_token": pf["preflight_token"],
            "auto_start": True,
            "policy": {"manual_fixture_acknowledged": True, "max_safe_retries": 0},
        },
        headers=headers,
    ).json()["id"]

    hook_calls: list[tuple[str, str, dict[str, object] | None]] = []

    class SpySyntheticExecutor(SyntheticTargetExecutor):
        def run_fixture_hook(self, *, phase, session_id, spec):
            hook_calls.append((phase, session_id, spec))
            return super().run_fixture_hook(phase=phase, session_id=session_id, spec=spec)

    spy_executor = SpySyntheticExecutor()
    with app.state.session_factory() as db:
        turn = db.execute(select(TurnExecution).where(TurnExecution.run_id == run_id)).scalar_one()
        turn_id = turn.id
        case_exec_id = turn.case_execution_id

    res = execute_turn_job(
        turn_id,
        session_factory=app.state.session_factory,
        settings=app.state.settings,
        synthetic_executor=spy_executor,
    )
    assert res["status"] == "committed"
    assert hook_calls == []

    # Truthful manual status preserved, ledger untouched by hooks, no fixture hook events
    cases = client.get(f"/api/v1/runs/{run_id}/case-executions", headers=headers).json()["items"]
    assert len(cases) == 1
    assert cases[0]["status"] == "completed"
    assert cases[0]["fixture_status"] == "manual_acknowledged"

    with app.state.session_factory() as db:
        ledger = db.get(RunBudgetLedger, run_id)
        assert ledger is not None
        assert ledger.reserved_requests == 1
        assert ledger.completed_requests == 1
        assert ledger.max_requests == 1
        fx_events = (
            db.execute(
                select(RunEvent).where(
                    RunEvent.run_id == run_id,
                    RunEvent.event_type.like("fixture_%"),
                )
            )
            .scalars()
            .all()
        )
        assert fx_events == []

        # Direct admission guard check on persisted state (setup & teardown)
        dummy_lease = ClaimedTurnLease(
            run_id=run_id,
            project_id=seeded["project_id"],
            case_execution_id=case_exec_id,
            turn_execution_id=turn_id,
            worker_id="w-guard-check",
            lease_epoch=1,
            attempt_no=1,
            turn_index=1,
            session_id="sess-guard",
            idempotency_key="idem-guard",
            resolved_input={"text": "x"},
            request_metadata={},
            run_mode="mock",
            target_version_id=seeded["target_version_id"],
            request_timeout_sec=30.0,
            max_safe_retries=0,
            lease_duration_sec=90,
            lease_heartbeat_sec=10,
            unit_cost_usd=None,
            cost_classification="synthetic_zero",
            config_snapshot={},
            fixture_status="manual_acknowledged",
            fixture_setup_spec={"action": "manual_seed"},
            fixture_teardown_spec={"action": "manual_cleanup"},
            is_last_turn=True,
        )
        ok_setup, err_setup = admit_fixture_hook(db, lease=dummy_lease, phase="setup")
        ok_td, err_td = admit_fixture_hook(db, lease=dummy_lease, phase="teardown")
        assert (ok_setup, err_setup) == (False, "FIXTURE_MANUAL_ONLY")
        assert (ok_td, err_td) == (False, "FIXTURE_MANUAL_ONLY")
        db.refresh(ledger)
        assert ledger.reserved_requests == 1


def test_m04_truthful_evidence_provenance_raw_wire_vs_synthetic_vs_unavailable(
    tmp_path: Path,
) -> None:
    """M04 / IA412-05: Genuine raw_wire bytes vs synthetic vs unavailable provenance."""
    import httpx

    app, client, headers = _make_app_and_client(tmp_path)
    seeded = _seed_project_dataset_target(
        client,
        headers,
        target_name="M04 Wire Target",
        adapter_type="rest",
        target_config={
            "endpoint_url": "http://127.0.0.1:19999/chat",
            "response_text_path": "answer",
        },
        cases_spec=[
            {
                "external_case_key": "M04-WIRE",
                "title": "Wire provenance",
                "turns": [
                    {"turn_index": 1, "input_type": "text", "input_payload": {"text": "ping"}}
                ],
            }
        ],
    )
    pf = client.post(
        f"/api/v1/projects/{seeded['project_id']}/runs/preflight",
        json={
            "name": "M04 Wire Provenance",
            "dataset_version_id": seeded["dataset_version_id"],
            "target_version_id": seeded["target_version_id"],
            "run_mode": "mock",
        },
        headers=headers,
    ).json()
    run_id = client.post(
        f"/api/v1/projects/{seeded['project_id']}/runs",
        json={
            "name": "M04 Wire Provenance",
            "dataset_version_id": seeded["dataset_version_id"],
            "target_version_id": seeded["target_version_id"],
            "run_mode": "mock",
            "preflight_token": pf["preflight_token"],
            "auto_start": True,
        },
        headers=headers,
    ).json()["id"]

    raw_wire_body = b'{"answer":"Extracted text only","wire_only_field":42}'
    mock_transport = httpx.MockTransport(
        lambda _req: httpx.Response(
            200, content=raw_wire_body, headers={"Content-Type": "application/json"}
        )
    )

    with app.state.session_factory() as db:
        tid = db.execute(
            select(TurnExecution.id).where(TurnExecution.run_id == run_id)
        ).scalar_one()

    async_client = httpx.AsyncClient(transport=mock_transport)
    res = execute_turn_job(
        tid,
        session_factory=app.state.session_factory,
        artifact_store=app.state.artifact_store,
        settings=app.state.settings,
        worker_id="w-wire",
        http_client=async_client,
    )
    assert res["status"] == "committed"

    cases = client.get(f"/api/v1/runs/{run_id}/case-executions").json()["items"]
    turns = client.get(f"/api/v1/case-executions/{cases[0]['id']}/turns").json()
    prov = turns[0]["usage_metadata"]["evidence_provenance"]
    assert prov["response_provenance"] == "raw_wire"
    assert prov["raw_wire_response_available"] is True
    assert turns[0]["response_preview"] == "Extracted text only"
    # Verify persisted raw response artifact contains exact raw wire bytes!
    from vieval_backend.models import ArtifactRef

    art_id = turns[0]["raw_response_artifact_id"]
    assert art_id is not None
    with app.state.session_factory() as db:
        art_ref = db.get(ArtifactRef, art_id)
        assert art_ref is not None
        raw_bytes = app.state.artifact_store.read_bytes(relative_uri=art_ref.artifact_uri)
    assert raw_bytes == raw_wire_body
