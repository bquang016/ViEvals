"""Regression tests for VIEVALS-P06.2-FINAL-UAT-REMEDIATION.

Covers:
- R03 BUG-019: required tool_trace on missing trace -> NOT_EVALUATED, never fake PASS/N/A.
- R04 BUG-021: separated LLM Judge / Rule / Hybrid Final / QC Blind / QC-Final after blind submit,
  zero leakage before blind submit, negative (rules-only) honest unavailable, multi-turn,
  append-only, and snapshot drift/OCC guard.
- R05/R06 BUG-022: canonical OJT gate (20 independent comparable cases, >= 80%), priority
  exclusion, duplicate conversation deduplication, and zero-denominator safety.
- R07 UX-023 (UAT-14 F07/N01/N02): Calibration vs Held-out creation and anti-leakage overlap block.
"""

from __future__ import annotations

import base64
import json
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from vieval_backend.app import create_app
from vieval_backend.config import Settings
from vieval_backend.db import Base
from vieval_backend.models import EvaluationResult, User
from vieval_backend.security import hash_password
from vieval_core.capabilities import AdapterCapabilities
from vieval_core.evaluation_engine import (
    CriterionSpec,
    EvaluationContext,
    ToolTraceEvaluator,
    aggregate_run_summary,
)
from vieval_core.human_review import ReviewObservation, compute_split_calibration_report
from vieval_worker.execution_worker import execute_turn_job


def _make_app_and_client(tmp_path: Path) -> tuple[Any, TestClient, dict[str, str]]:
    db_file = tmp_path / "p062_remediation.db"
    art_dir = tmp_path / "artifacts"
    cfg = Settings(
        database_url=f"sqlite+pysqlite:///{db_file.as_posix()}",
        artifact_root=str(art_dir),
        master_key=base64.b64encode(b"6" * 32).decode("ascii"),
        allowed_origins="http://testserver",
        cookie_secure=False,
    )
    app = create_app(cfg)
    Base.metadata.create_all(bind=app.state.engine)
    app.state.dispatched = []
    app.state.outbox_dispatcher = lambda q, payload: app.state.dispatched.append(
        {"queue": q, **payload}
    )

    with app.state.session_factory() as db:
        u = User(
            username="qc_p062",
            email="qc_p062@local.test",
            password_hash=hash_password("StrongPass!123"),
        )
        db.add(u)
        db.commit()

    client = TestClient(app, base_url="http://testserver")
    csrf = client.get("/api/v1/auth/csrf").json()["csrf_token"]
    login_resp = client.post(
        "/api/v1/auth/login",
        json={"username": "qc_p062", "password": "StrongPass!123"},
        headers={"X-CSRF-Token": csrf, "Origin": "http://testserver"},
    )
    assert login_resp.status_code == 200
    headers = {"X-CSRF-Token": login_resp.json()["csrf_token"], "Origin": "http://testserver"}
    return app, client, headers


def test_r03_bug019_required_tool_trace_missing_returns_not_evaluated() -> None:
    """BUG-019: required tool_trace missing trace -> NOT_EVALUATED, never fake PASS or N/A."""
    spec = CriterionSpec(
        criterion_code="tool_trace_required",
        label="Tool trace required",
        evaluator_type="tool_trace",
        scope="turn",
        requirement_level="required",
        config={"expected_tools": ["get_menu"], "forbidden_tools": []},
    )
    ctx = EvaluationContext(
        case_id="FG-TOOL-01",
        turn_index=1,
        user_input={"text": "Cho xem menu"},
        expected_behavior="Call get_menu tool",
        bot_response="Menu co bun bo va com tam",
        normalized_trace=None,
        capabilities=AdapterCapabilities(exposes_tool_trace=False),
    )
    res = ToolTraceEvaluator(spec).evaluate(ctx)
    assert res.verdict == "NOT_EVALUATED"
    assert res.reason_code == "REQUIRED_TRACE_EVIDENCE_MISSING"

    # Pass-rate denominator MUST exclude NOT_EVALUATED (never divide by 0 or fabricate PASS)
    summary = aggregate_run_summary([{"verdict": res.verdict}])
    assert summary["pass_count"] == 0
    assert summary["not_evaluated_count"] == 1
    assert summary["pass_rate"] is None


def test_r05_r06_bug022_ojt_gate_canonical_20_80_dedup_priority_and_zero_denom() -> None:
    """R05/R06: Verify canonical 20/0.80 OJT gate, dedup, priority exclusion, & zero denominator."""
    # 1) 20 unique comparable random_stratified cases with 19/20 (95%) -> PASS
    obs_20 = [
        ReviewObservation(
            case_execution_id=f"ce-{i}",
            sample_kind="random_stratified",
            human_verdict="FAIL" if i == 19 else "PASS",
            ai_verdict="PASS",
            execution_status="completed",
            review_status="submitted",
            case_key=f"FG-{i:02d}",
            conversation_key=f"FG-{i:02d}#r1",
        )
        for i in range(1, 21)
    ]
    rep_20 = compute_split_calibration_report(obs_20, total_pool_cases=40)
    assert rep_20.ojt_gate.status == "pass"
    assert rep_20.ojt_gate.observed_comparable_cases == 20
    assert rep_20.ojt_gate.observed_agreement_rate == 0.95
    assert rep_20.ojt_gate.false_pass_count == 1
    assert rep_20.random_stratified.confusion_matrix.tp_pass_pass == 19
    assert rep_20.random_stratified.confusion_matrix.fp_false_pass == 1
    assert rep_20.random_stratified.confusion_matrix.fn_false_fail == 0
    assert rep_20.random_stratified.confusion_matrix.tn_fail_fail == 0

    # 2) 19 unique random_stratified + 1 priority + 1 duplicate conversation -> 19 < 20 -> PENDING
    obs_19_plus = obs_20[:19] + [
        ReviewObservation(
            case_execution_id="ce-dup",
            sample_kind="random_stratified",
            human_verdict="PASS",
            ai_verdict="PASS",
            execution_status="completed",
            review_status="submitted",
            case_key="FG-01",
            conversation_key="FG-01#r1",  # duplicate conversation_key!
        ),
        ReviewObservation(
            case_execution_id="ce-prio",
            sample_kind="priority_critical_fail",
            human_verdict="PASS",
            ai_verdict="PASS",
            execution_status="completed",
            review_status="submitted",
            case_key="FG-PRIO-01",
            conversation_key="FG-PRIO-01#r1",
        ),
    ]
    rep_pending = compute_split_calibration_report(obs_19_plus, total_pool_cases=40)
    assert rep_pending.ojt_gate.status == "pending"
    assert rep_pending.ojt_gate.observed_comparable_cases == 19

    # 3) Zero denominator (all UNKNOWN/EXCLUDED) -> agreement_rate=None, status=pending, no crash
    obs_zero = [
        ReviewObservation(
            case_execution_id="ce-u1",
            sample_kind="random_stratified",
            human_verdict="UNKNOWN",
            ai_verdict="PASS",
            execution_status="completed",
            review_status="submitted",
            case_key="FG-U1",
            conversation_key="FG-U1#r1",
        ),
        ReviewObservation(
            case_execution_id="ce-e1",
            sample_kind="random_stratified",
            human_verdict="EXCLUDED",
            ai_verdict="PASS",
            execution_status="completed",
            review_status="excluded",
            case_key="FG-E1",
            conversation_key="FG-E1#r1",
        ),
    ]
    rep_zero = compute_split_calibration_report(obs_zero, total_pool_cases=2)
    assert rep_zero.random_stratified.comparable_cases == 0
    assert rep_zero.random_stratified.agreement_rate is None
    assert rep_zero.ojt_gate.status == "pending"


def test_r04_bug021_and_r07_ux023_blind_ai_provenance_drift_and_calibration_split(
    tmp_path: Path,
) -> None:
    """BUG-021 + UX-023: Separated LLM/Rule/Hybrid AI comparison, blind gating, drift & split."""
    app, client, headers = _make_app_and_client(tmp_path)

    proj_id = client.post(
        "/api/v1/projects",
        json={"name": "P062 Proj", "slug": "p062-proj", "description": "Remediation"},
        headers=headers,
    ).json()["id"]

    ds_id = client.post(
        f"/api/v1/projects/{proj_id}/datasets",
        json={"name": "P062 DS"},
        headers=headers,
    ).json()["id"]

    # Multi-turn case for BUG-021 verification
    c_resp = client.post(
        f"/api/v1/datasets/{ds_id}/cases",
        json={
            "external_case_key": "FG-MT-21",
            "title": "Multi-turn AI provenance case",
            "lifecycle_status": "ready",
            "turns": [
                {
                    "turn_index": 1,
                    "input_type": "text",
                    "input_payload": {"text": "Cho toi dat bun bo"},
                    "expected_behavior": "Xac nhan mon bun bo",
                },
                {
                    "turn_index": 2,
                    "input_type": "text",
                    "input_payload": {"text": "2 to it cay"},
                    "expected_behavior": "Xac nhan 2 to it cay",
                },
            ],
        },
        headers=headers,
    )
    assert c_resp.status_code == 201
    c2_resp = client.post(
        f"/api/v1/datasets/{ds_id}/cases",
        json={
            "external_case_key": "FG-RULES-ONLY-21",
            "title": "Rules only case without LLM Judge",
            "lifecycle_status": "ready",
            "turns": [
                {
                    "turn_index": 1,
                    "input_type": "text",
                    "input_payload": {"text": "Xin chao"},
                    "expected_behavior": "Chao lai lich su",
                }
            ],
        },
        headers=headers,
    )
    assert c2_resp.status_code == 201
    dv_id = client.post(f"/api/v1/datasets/{ds_id}/publish", json={}, headers=headers).json()["id"]

    # R07 UX-023: Create Calibration set, then verify Held-out overlap is blocked (anti-leakage)
    cal_resp = client.post(
        f"/api/v1/projects/{proj_id}/calibration-sets",
        json={"name": "FoodGo Cal v1", "set_kind": "calibration", "dataset_version_id": dv_id},
        headers=headers,
    )
    assert cal_resp.status_code in (200, 201), cal_resp.text
    overlap_resp = client.post(
        f"/api/v1/projects/{proj_id}/calibration-sets",
        json={"name": "FoodGo Held-out v1", "set_kind": "held_out", "dataset_version_id": dv_id},
        headers=headers,
    )
    assert overlap_resp.status_code in (400, 409)

    tgt_id = client.post(
        f"/api/v1/projects/{proj_id}/targets",
        json={
            "name": "Mock Bot",
            "target_type": "chatbot",
            "adapter_type": "rest",
            "environment": "test",
            "initial_config": {"endpoint_url": "http://127.0.0.1:8199/chat", "auth_type": "none"},
        },
        headers=headers,
    ).json()["id"]
    tv_id = client.get(f"/api/v1/targets/{tgt_id}/versions", headers=headers).json()[0]["id"]

    pre_token = client.post(
        f"/api/v1/projects/{proj_id}/runs/preflight",
        json={
            "name": "P062 Run",
            "run_mode": "mock",
            "dataset_version_id": dv_id,
            "target_version_id": tv_id,
        },
        headers=headers,
    ).json()["preflight_token"]
    run_id = client.post(
        f"/api/v1/projects/{proj_id}/runs",
        json={
            "name": "P062 Run",
            "run_mode": "mock",
            "dataset_version_id": dv_id,
            "target_version_id": tv_id,
            "preflight_token": pre_token,
        },
        headers=headers,
    ).json()["id"]

    def _dispatch_next(event_type: str, payload: dict[str, Any]) -> None:
        app.state.dispatched.append({"event_type": event_type, **payload})

    assert client.post(f"/api/v1/runs/{run_id}/start", headers=headers).status_code == 200
    while app.state.dispatched:
        item = app.state.dispatched.pop(0)
        if item.get("turn_execution_id"):
            execute_turn_job(
                turn_execution_id=item["turn_execution_id"],
                session_factory=app.state.session_factory,
                artifact_store=app.state.artifact_store,
                worker_id="test-worker",
                dispatch_fn=_dispatch_next,
            )

    # Evaluate run (deterministic) and seed a frozen conversation-level llm_judge EvaluationResult
    eval_resp = client.post(
        f"/api/v1/runs/{run_id}/evaluate",
        json={
            "inline_config": {
                "profile_name": "P062 Rules + LLM",
                "judge_enabled": False,
                "judge_mode": "off",
                "criteria": [
                    {
                        "criterion_code": "resp_non_empty",
                        "label": "Non empty",
                        "evaluator_type": "regex",
                        "scope": "turn",
                        "requirement_level": "required",
                        "config": {"pattern": ".{3,}"},
                    }
                ],
            },
            "judge_enabled": False,
            "judge_mode": "off",
            "force_re_evaluate": True,
            "execute_inline": True,
        },
        headers=headers,
    )
    assert eval_resp.status_code in (200, 201, 202)
    eval_job_id = client.get(f"/api/v1/runs/{run_id}/evaluations", headers=headers).json()[
        "latest_job"
    ]["id"]
    ce_items = client.get(f"/api/v1/runs/{run_id}/case-executions", headers=headers).json()["items"]
    mt_ce = next(c for c in ce_items if c["external_case_key"] == "FG-MT-21")
    ce_id = mt_ce["id"]

    # Insert an immutable conversation-scoped llm_judge result (matching real PG16 Eval #7 shape)
    with app.state.session_factory() as db:
        db.add(
            EvaluationResult(
                id="llm-res-p062-1",
                evaluation_job_id=eval_job_id,
                run_id=run_id,
                case_execution_id=ce_id,
                turn_execution_id=None,
                scope="conversation",
                criterion_code="llm_rubric_judge",
                evaluator_kind="llm_judge",
                evaluator_version="1.0.0",
                requirement_level="required",
                verdict="PASS",
                numeric_score=0.92,
                categorical_label="pass",
                reason="Chatbot xac nhan dung 2 to bun bo it cay va giu giong dieu lich su.",
                reason_code="LLM_JUDGE_PASS",
                evidence_json="[]",
                provenance_json=json.dumps(
                    {"judge_model_id": "gemini-3.1-flash-lite", "judge_mode": "live_authorized"}
                ),
            )
        )
        db.commit()

    # Create blind review queue with both cases (1 hybrid w/ LLM Judge + 1 rules-only)
    q_resp = client.post(
        f"/api/v1/projects/{proj_id}/review-queues",
        json={
            "run_id": run_id,
            "name": "P062 Blind Queue",
            "sampling_strategy": "random_stratified",
            "target_size": 2,
            "seed": "seed-p062",
            "include_priority_critical_fail": False,
        },
        headers=headers,
    )
    assert q_resp.status_code in (200, 201)
    q_id = q_resp.json()["id"]
    q_detail = client.get(
        f"/api/v1/projects/{proj_id}/review-queues/{q_id}", headers=headers
    ).json()
    item_id = next(it["id"] for it in q_detail["items"] if it["case_execution_id"] == ce_id)
    rules_only_item_id = next(
        it["id"] for it in q_detail["items"] if it["case_execution_id"] != ce_id
    )

    # 1) Before blind submit: ZERO leakage of LLM Judge / Rule / Hybrid AI comparison
    item_before = client.get(
        f"/api/v1/projects/{proj_id}/review-queues/{q_id}/items/{item_id}", headers=headers
    ).json()
    assert item_before["blind_locked"] is True
    assert item_before["ai_comparison"] is None

    # 2) Snapshot drift guard: invalid 64-char evidence hash MUST fail with 409
    bad_submit = client.post(
        f"/api/v1/projects/{proj_id}/review-queues/{q_id}/items/{item_id}/submit",
        json={
            "human_verdict": "PASS",
            "reason": "Test drift",
            "expected_version": item_before["version"],
            "expected_evidence_hash": "0" * 64,
            "idempotency_key": "drift-1",
        },
        headers=headers,
    )
    assert bad_submit.status_code == 409

    # 3) Valid blind submit unlocks separated LLM Judge + Rules + Hybrid Final + QC Blind
    good_submit = client.post(
        f"/api/v1/projects/{proj_id}/review-queues/{q_id}/items/{item_id}/submit",
        json={
            "human_verdict": "PASS",
            "reason": "Dung nghiep vu",
            "expected_version": item_before["version"],
            "expected_evidence_hash": item_before["evidence_snapshot_hash"],
            "idempotency_key": "blind-1",
        },
        headers=headers,
    )
    assert good_submit.status_code == 200
    unlocked = good_submit.json()
    assert unlocked["blind_locked"] is False
    comp = unlocked["ai_comparison"]
    assert comp["comparison_basis"] == "hybrid_case_aggregate"
    assert comp["qc_blind_verdict"] == "PASS"
    assert comp["qc_final_verdict"] is None
    assert comp["llm_judge"]["available"] is True
    assert comp["llm_judge"]["verdict"] == "PASS"
    assert comp["llm_judge"]["score"] == 0.92
    assert comp["llm_judge"]["model_id"] == "gemini-3.1-flash-lite"
    assert "bun bo it cay" in comp["llm_judge"]["reason"]
    assert comp["rules"]["available"] is True
    assert any(r["criterion_code"] == "resp_non_empty" for r in comp["rules"]["items"])
    assert comp["hybrid_final"]["verdict"] == "PASS"

    # 4) Append-only QC-Final preserves original qc_blind_verdict & adds qc_final_verdict
    qc_final = client.post(
        f"/api/v1/projects/{proj_id}/review-queues/{q_id}/items/{item_id}/qc-final",
        json={
            "human_verdict": "FAIL",
            "reason": "Chot lai sau khi doi chieu",
            "expected_version": unlocked["version"],
            "expected_evidence_hash": unlocked["evidence_snapshot_hash"],
            "idempotency_key": "qcfinal-1",
        },
        headers=headers,
    )
    assert qc_final.status_code == 200
    final_body = qc_final.json()
    assert final_body["ai_comparison"]["qc_blind_verdict"] == "PASS"
    assert final_body["ai_comparison"]["qc_final_verdict"] == "FAIL"
    assert len(final_body["review_history"]) == 2

    # 5) Negative case (rules-only without LLM Judge): llm_judge.available MUST be False
    ro_before = client.get(
        f"/api/v1/projects/{proj_id}/review-queues/{q_id}/items/{rules_only_item_id}",
        headers=headers,
    ).json()
    assert ro_before["blind_locked"] is True
    assert ro_before["ai_comparison"] is None
    ro_submit = client.post(
        f"/api/v1/projects/{proj_id}/review-queues/{q_id}/items/{rules_only_item_id}/submit",
        json={
            "human_verdict": "PASS",
            "reason": "Rules-only case ok",
            "expected_version": ro_before["version"],
            "expected_evidence_hash": ro_before["evidence_snapshot_hash"],
            "idempotency_key": "blind-ro-1",
        },
        headers=headers,
    )
    assert ro_submit.status_code == 200
    ro_comp = ro_submit.json()["ai_comparison"]
    assert ro_comp["llm_judge"]["available"] is False
    assert ro_comp["llm_judge"]["verdict"] is None
    assert ro_comp["rules"]["available"] is True
    assert ro_comp["hybrid_final"]["verdict"] == "PASS"


def test_r04_r05_divergent_llm_fail_vs_hybrid_pass_metric_provenance(tmp_path: Path) -> None:
    """R04/R05: Divergent LLM FAIL vs Hybrid PASS proves official metric uses frozen Hybrid
    case aggregate + original blind verdict only, with zero silent mixing of LLM or QC-Final.
    """
    app, client, headers = _make_app_and_client(tmp_path)

    proj_id = client.post(
        "/api/v1/projects",
        json={"name": "P062 Div Proj", "slug": "p062-div", "description": "Divergent provenance"},
        headers=headers,
    ).json()["id"]
    ds_id = client.post(
        f"/api/v1/projects/{proj_id}/datasets",
        json={"name": "P062 Div DS"},
        headers=headers,
    ).json()["id"]

    for key in ("FG-DIV-1", "FG-DIV-2"):
        r = client.post(
            f"/api/v1/datasets/{ds_id}/cases",
            json={
                "external_case_key": key,
                "title": f"Divergent case {key}",
                "lifecycle_status": "ready",
                "turns": [
                    {
                        "turn_index": 1,
                        "input_type": "text",
                        "input_payload": {"text": "Dat bun bo"},
                        "expected_behavior": "Xac nhan mon",
                    }
                ],
            },
            headers=headers,
        )
        assert r.status_code == 201
    dv_id = client.post(f"/api/v1/datasets/{ds_id}/publish", json={}, headers=headers).json()["id"]

    tgt_id = client.post(
        f"/api/v1/projects/{proj_id}/targets",
        json={
            "name": "Mock Bot Div",
            "target_type": "chatbot",
            "adapter_type": "rest",
            "environment": "test",
            "initial_config": {"endpoint_url": "http://127.0.0.1:8199/chat", "auth_type": "none"},
        },
        headers=headers,
    ).json()["id"]
    tv_id = client.get(f"/api/v1/targets/{tgt_id}/versions", headers=headers).json()[0]["id"]

    pre_token = client.post(
        f"/api/v1/projects/{proj_id}/runs/preflight",
        json={
            "name": "P062 Div Run",
            "run_mode": "mock",
            "dataset_version_id": dv_id,
            "target_version_id": tv_id,
        },
        headers=headers,
    ).json()["preflight_token"]
    run_id = client.post(
        f"/api/v1/projects/{proj_id}/runs",
        json={
            "name": "P062 Div Run",
            "run_mode": "mock",
            "dataset_version_id": dv_id,
            "target_version_id": tv_id,
            "preflight_token": pre_token,
        },
        headers=headers,
    ).json()["id"]

    def _dispatch_next(event_type: str, payload: dict[str, Any]) -> None:
        app.state.dispatched.append({"event_type": event_type, **payload})

    assert client.post(f"/api/v1/runs/{run_id}/start", headers=headers).status_code == 200
    while app.state.dispatched:
        item = app.state.dispatched.pop(0)
        if item.get("turn_execution_id"):
            execute_turn_job(
                turn_execution_id=item["turn_execution_id"],
                session_factory=app.state.session_factory,
                artifact_store=app.state.artifact_store,
                worker_id="test-worker",
                dispatch_fn=_dispatch_next,
            )

    eval_resp = client.post(
        f"/api/v1/runs/{run_id}/evaluate",
        json={
            "inline_config": {
                "profile_name": "Div Hybrid",
                "judge_enabled": False,
                "judge_mode": "off",
                "criteria": [
                    {
                        "criterion_code": "resp_non_empty",
                        "label": "Non empty",
                        "evaluator_type": "regex",
                        "scope": "turn",
                        "requirement_level": "required",
                        "config": {"pattern": ".{3,}"},
                    }
                ],
            },
            "judge_enabled": False,
            "judge_mode": "off",
            "force_re_evaluate": True,
            "execute_inline": True,
        },
        headers=headers,
    )
    assert eval_resp.status_code in (200, 201, 202)
    eval_job_id = client.get(f"/api/v1/runs/{run_id}/evaluations", headers=headers).json()[
        "latest_job"
    ]["id"]
    ce_items = client.get(f"/api/v1/runs/{run_id}/case-executions", headers=headers).json()["items"]
    ce_div1 = next(c["id"] for c in ce_items if c["external_case_key"] == "FG-DIV-1")
    ce_div2 = next(c["id"] for c in ce_items if c["external_case_key"] == "FG-DIV-2")

    # Seed divergent LLM Judge results:
    # FG-DIV-1: LLM Judge = FAIL (0.25) while Hybrid case aggregate = PASS
    # FG-DIV-2: LLM Judge = PASS (0.95) while Hybrid case aggregate = PASS
    with app.state.session_factory() as db:
        db.add_all(
            [
                EvaluationResult(
                    id="llm-div-1",
                    evaluation_job_id=eval_job_id,
                    run_id=run_id,
                    case_execution_id=ce_div1,
                    turn_execution_id=None,
                    scope="conversation",
                    criterion_code="llm_rubric_judge",
                    evaluator_kind="llm_judge",
                    evaluator_version="1.0.0",
                    requirement_level="optional",
                    verdict="FAIL",
                    numeric_score=0.25,
                    categorical_label="fail",
                    reason="LLM Judge danh gia thieu thong tin dia chi quan.",
                    reason_code="LLM_JUDGE_FAIL",
                    evidence_json="[]",
                    provenance_json=json.dumps(
                        {"judge_model_id": "gemini-3.1-flash-lite", "judge_mode": "mock"}
                    ),
                ),
                EvaluationResult(
                    id="llm-div-2",
                    evaluation_job_id=eval_job_id,
                    run_id=run_id,
                    case_execution_id=ce_div2,
                    turn_execution_id=None,
                    scope="conversation",
                    criterion_code="llm_rubric_judge",
                    evaluator_kind="llm_judge",
                    evaluator_version="1.0.0",
                    requirement_level="optional",
                    verdict="PASS",
                    numeric_score=0.95,
                    categorical_label="pass",
                    reason="LLM Judge danh gia tot.",
                    reason_code="LLM_JUDGE_PASS",
                    evidence_json="[]",
                    provenance_json=json.dumps(
                        {"judge_model_id": "gemini-3.1-flash-lite", "judge_mode": "mock"}
                    ),
                ),
            ]
        )
        db.commit()

    q_id = client.post(
        f"/api/v1/projects/{proj_id}/review-queues",
        json={
            "run_id": run_id,
            "name": "P062 Divergent Queue",
            "sampling_strategy": "random_stratified",
            "target_size": 2,
            "seed": "seed-div",
            "include_priority_critical_fail": False,
        },
        headers=headers,
    ).json()["id"]
    q_detail = client.get(
        f"/api/v1/projects/{proj_id}/review-queues/{q_id}", headers=headers
    ).json()
    q_items = q_detail["items"]
    it1 = next(i for i in q_items if i["case_execution_id"] == ce_div1)
    it2 = next(i for i in q_items if i["case_execution_id"] == ce_div2)

    # Fetch detail to get evidence hashes
    d1 = client.get(
        f"/api/v1/projects/{proj_id}/review-queues/{q_id}/items/{it1['id']}", headers=headers
    ).json()
    d2 = client.get(
        f"/api/v1/projects/{proj_id}/review-queues/{q_id}/items/{it2['id']}", headers=headers
    ).json()

    # FG-DIV-1: QC Blind = PASS (matches Hybrid PASS, disagrees with LLM FAIL), then QC-Final = FAIL
    sub1 = client.post(
        f"/api/v1/projects/{proj_id}/review-queues/{q_id}/items/{it1['id']}/submit",
        json={
            "human_verdict": "PASS",
            "reason": "QC blind PASS",
            "expected_version": d1["version"],
            "expected_evidence_hash": d1["evidence_snapshot_hash"],
            "idempotency_key": "div-b1",
        },
        headers=headers,
    )
    assert sub1.status_code == 200
    b1 = sub1.json()
    assert b1["ai_comparison"]["llm_judge"]["verdict"] == "FAIL"
    assert b1["ai_comparison"]["hybrid_final"]["verdict"] == "PASS"
    assert b1["ai_comparison"]["qc_blind_verdict"] == "PASS"

    qcf1 = client.post(
        f"/api/v1/projects/{proj_id}/review-queues/{q_id}/items/{it1['id']}/qc-final",
        json={
            "human_verdict": "FAIL",
            "reason": "QC-Final override to FAIL",
            "expected_version": b1["version"],
            "expected_evidence_hash": b1["evidence_snapshot_hash"],
            "idempotency_key": "div-qcf1",
        },
        headers=headers,
    )
    assert qcf1.status_code == 200
    assert qcf1.json()["ai_comparison"]["qc_blind_verdict"] == "PASS"
    assert qcf1.json()["ai_comparison"]["qc_final_verdict"] == "FAIL"

    # FG-DIV-2: QC Blind = FAIL (disagrees with Hybrid PASS -> False Pass)
    sub2 = client.post(
        f"/api/v1/projects/{proj_id}/review-queues/{q_id}/items/{it2['id']}/submit",
        json={
            "human_verdict": "FAIL",
            "reason": "QC blind FAIL",
            "expected_version": d2["version"],
            "expected_evidence_hash": d2["evidence_snapshot_hash"],
            "idempotency_key": "div-b2",
        },
        headers=headers,
    )
    assert sub2.status_code == 200

    # Metrics MUST explicitly declare metric_basis and use frozen Hybrid PASS vs original QC Blind
    metrics = client.get(
        f"/api/v1/projects/{proj_id}/review-queues/{q_id}/metrics", headers=headers
    ).json()
    assert metrics["blind_locked"] is False
    assert metrics["metric_basis"]["ai_verdict_source"] == "hybrid_case_aggregate"
    assert metrics["metric_basis"]["human_verdict_source"] == "original_blind_only"
    assert metrics["metric_basis"]["official_gate_pool"] == "random_stratified"
    rs = metrics["random_stratified"]
    assert rs["comparable_cases"] == 2
    assert rs["agreement_count"] == 1
    assert rs["agreement_rate"] == 0.5
    assert rs["confusion_matrix"] == {
        "tp_pass_pass": 1,
        "fp_false_pass": 1,
        "fn_false_fail": 0,
        "tn_fail_fail": 0,
    }
