"""Phase 6 Blind Human Review & Judge Calibration API tests ($0 / 0 live calls)."""

from __future__ import annotations

import base64
import json
import os
from pathlib import Path

from fastapi.testclient import TestClient

from vieval_backend.app import create_app
from vieval_backend.config import Settings
from vieval_backend.db import Base, build_engine, build_session_factory
from vieval_backend.models import (
    CaseExecution,
    Dataset,
    DatasetVersion,
    EvaluationJob,
    EvaluationResult,
    EvaluatorProfile,
    HumanReview,
    Project,
    Run,
    Target,
    TargetVersion,
    TestCase,
    TestTurn,
    TurnExecution,
    TurnTraceEvidence,
    User,
)
from vieval_backend.security import hash_password


def _login(client: TestClient, username: str, password: str) -> dict[str, str]:
    origin = "http://127.0.0.1:5178"
    csrf = client.get("/api/v1/auth/csrf").json()["csrf_token"]
    resp = client.post(
        "/api/v1/auth/login",
        headers={"X-CSRF-Token": csrf, "Origin": origin},
        json={"username": username, "password": password},
    )
    assert resp.status_code == 200, resp.text
    tok = client.cookies.get("vieval_csrf", csrf)
    return {"X-CSRF-Token": tok, "Origin": origin}


def _setup_env(tmp_path: Path):
    db_path = tmp_path / "p6_api.db"
    db_url = f"sqlite+pysqlite:///{db_path}"
    settings = Settings(
        database_url=db_url,
        master_key=base64.b64encode(os.urandom(32)).decode("ascii"),
        artifact_root=str(tmp_path / "artifacts"),
        allowed_origins="http://127.0.0.1:5178",
    )
    app = create_app(settings)
    eng = build_engine(db_url)
    Base.metadata.create_all(eng)
    sf = build_session_factory(eng)

    with sf() as db:
        u1 = User(
            id="u-p6-a",
            username="p6qa",
            email="p6qa@example.local",
            password_hash=hash_password("P6Password!2026"),
            is_active=True,
        )
        u2 = User(
            id="u-p6-b",
            username="p6other",
            email="p6other@example.local",
            password_hash=hash_password("P6OtherPass!2026"),
            is_active=True,
        )
        db.add_all([u1, u2])
        p = Project(id="proj-p6", owner_id=u1.id, name="P6 Review Proj", slug="p6-review-proj")
        db.add(p)

        tgt = Target(
            id="tgt-p6",
            project_id=p.id,
            name="MockBot",
            adapter_type="mock_echo",
            created_by=u1.id,
        )
        db.add(tgt)
        tv = TargetVersion(
            id="tv-p6",
            target_id=tgt.id,
            version_number=1,
            config_json="{}",
            config_hash="h-tv-p6",
            capabilities_json="{}",
            created_by=u1.id,
        )
        db.add(tv)

        ds = Dataset(id="ds-p6", project_id=p.id, name="P6 Cal Set", created_by=u1.id)
        db.add(ds)
        dsv = DatasetVersion(
            id="dsv-p6",
            dataset_id=ds.id,
            version_number=1,
            status="published",
            content_hash="h-p6-1",
            created_by=u1.id,
        )
        db.add(dsv)

        ds_held = Dataset(id="ds-p6-held", project_id=p.id, name="P6 HeldOut Set", created_by=u1.id)
        db.add(ds_held)
        dsv_held_clean = DatasetVersion(
            id="dsv-p6-held-clean",
            dataset_id=ds_held.id,
            version_number=1,
            status="published",
            content_hash="h-p6-held-1",
            created_by=u1.id,
        )
        dsv_held_leaky = DatasetVersion(
            id="dsv-p6-held-leaky",
            dataset_id=ds_held.id,
            version_number=2,
            status="published",
            content_hash="h-p6-held-2",
            created_by=u1.id,
        )
        db.add_all([dsv_held_clean, dsv_held_leaky])

        ep = EvaluatorProfile(
            id="ep-p6",
            project_id=p.id,
            name="P6 Frozen Profile",
            version_number=1,
            config_json=json.dumps({"criteria": [{"code": "c1", "kind": "exact"}]}),
            config_hash="hash-ep-p6",
            created_by=u1.id,
        )
        db.add(ep)

        run = Run(
            id="run-p6",
            project_id=p.id,
            name="P6 Run",
            dataset_version_id=dsv.id,
            target_version_id=tv.id,
            run_mode="synthetic_zero",
            status="completed",
            config_snapshot_json="{}",
            snapshot_hash="h-run-p6",
            created_by=u1.id,
        )
        db.add(run)

        job = EvaluationJob(
            id="job-p6",
            project_id=p.id,
            run_id=run.id,
            evaluator_profile_id=ep.id,
            evaluation_attempt_no=1,
            is_current=True,
            status="completed",
            frozen_config_json="{}",
            config_hash="hash-ep-p6",
            created_by=u1.id,
        )
        db.add(job)

        cases_spec = [
            ("CASE-01", "ordering", False, "PASS", "AI says order matched"),
            ("CASE-02", "ordering", False, "PASS", "AI missed subtle policy violation"),
            ("CASE-03", "guardrail", True, "FAIL", "AI caught guardrail"),
            ("CASE-04", "faq", False, "PASS", "AI says FAQ matched"),
        ]
        for idx, (ckey, domain, crit, ai_v, ai_r) in enumerate(cases_spec, start=1):
            tc = TestCase(
                id=f"tc-{idx}",
                dataset_version_id=dsv.id,
                external_case_key=ckey,
                title=f"Title {ckey}",
                lifecycle_status="published",
                business_domain=domain,
                case_expected_json=json.dumps({"priority": "critical" if crit else "normal"}),
                input_fingerprint=f"fp-{ckey}",
            )
            tt = TestTurn(
                id=f"tt-{idx}",
                test_case_id=tc.id,
                turn_index=1,
                input_payload_json=json.dumps({"text": f"Prompt for {ckey}"}),
                expected_behavior=f"Expected behavior for {ckey}",
            )
            ce = CaseExecution(
                id=f"ce-{idx}",
                run_id=run.id,
                test_case_id=tc.id,
                external_case_key=ckey,
                conversation_key=ckey,
                repeat_index=1,
                session_id=f"sess-{idx}",
                status="completed",
            )
            te = TurnExecution(
                id=f"te-{idx}",
                run_id=run.id,
                case_execution_id=ce.id,
                test_turn_id=tt.id,
                turn_index=1,
                status="completed",
                idempotency_key=f"idem-te-{idx}",
                request_fingerprint=f"rfp-{idx}",
                resolved_input_json=json.dumps({"text": f"Prompt for {ckey}"}),
                response_preview=f"Bot reply for {ckey}",
                trace_status="not_configured",
            )
            er = EvaluationResult(
                id=f"er-{idx}",
                evaluation_job_id=job.id,
                run_id=run.id,
                case_execution_id=ce.id,
                scope="case",
                criterion_code="case_summary",
                evaluator_kind="hybrid",
                verdict=ai_v,
                numeric_score=1.0 if ai_v == "PASS" else 0.0,
                reason=ai_r,
            )
            db.add_all([tc, tt, ce, te, er])

        # Clean held-out case
        tc_hc = TestCase(
            id="tc-hc-1",
            dataset_version_id=dsv_held_clean.id,
            external_case_key="HELD-01",
            title="Held clean",
            lifecycle_status="published",
            business_domain="faq",
            input_fingerprint="fp-HELD-01",
        )
        tt_hc = TestTurn(
            id="tt-hc-1",
            test_case_id=tc_hc.id,
            turn_index=1,
            input_payload_json='{"text":"Unique held out prompt"}',
            expected_behavior="Expected",
        )
        # Leaky held-out case (shares CASE-01)
        tc_hl = TestCase(
            id="tc-hl-1",
            dataset_version_id=dsv_held_leaky.id,
            external_case_key="CASE-01",
            title="Leaky case",
            lifecycle_status="published",
            business_domain="ordering",
            input_fingerprint="fp-CASE-01",
        )
        tt_hl = TestTurn(
            id="tt-hl-1",
            test_case_id=tc_hl.id,
            turn_index=1,
            input_payload_json='{"text":"Prompt for CASE-01"}',
            expected_behavior="Expected",
        )
        db.add_all([tc_hc, tt_hc, tc_hl, tt_hl])
        db.commit()

    return app, sf


def test_p6_blind_review_idor_occ_idempotency_and_metrics(tmp_path: Path) -> None:
    app, sf = _setup_env(tmp_path)
    client_a = TestClient(app)
    csrf_a = _login(client_a, "p6qa", "P6Password!2026")

    client_b = TestClient(app)
    csrf_b = _login(client_b, "p6other", "P6OtherPass!2026")

    # 1. Create review queue
    q_resp = client_a.post(
        "/api/v1/projects/proj-p6/review-queues",
        headers=csrf_a,
        json={
            "run_id": "run-p6",
            "name": "OJT Blind Queue",
            "sampling_strategy": "random_stratified",
            "target_size": 3,
            "seed": "ojt-42",
            "include_priority_critical_fail": True,
        },
    )
    assert q_resp.status_code == 201, q_resp.text
    queue_id = q_resp.json()["id"]
    total_items = q_resp.json()["total_items"]
    assert 3 <= total_items <= 4

    # 2. Before submit: AI verdict/reason/score and sample_kind are strictly hidden
    detail_resp = client_a.get(f"/api/v1/projects/proj-p6/review-queues/{queue_id}")
    assert detail_resp.status_code == 200
    items = detail_resp.json()["items"]
    assert len(items) == total_items
    for it in items:
        assert it["blind_locked"] is True
        assert it["blind_submitted"] is False
        assert it["ai_comparison"] is None
        assert it["sample_kind"] == "blind_hidden"
        assert it["review_history"] == []

    first_item = items[0]
    item_id = first_item["id"]

    # Item detail before submit also hides AI comparison & includes turns
    item_detail = client_a.get(f"/api/v1/projects/proj-p6/review-queues/{queue_id}/items/{item_id}")
    assert item_detail.status_code == 200
    assert item_detail.json()["blind_locked"] is True
    assert item_detail.json()["ai_comparison"] is None
    assert len(item_detail.json()["turns"]) == 1

    # 3. Bypass guard: cannot call qc-final or revision before blind submit
    viewed_hash = item_detail.json()["evidence_snapshot_hash"]
    assert viewed_hash and len(viewed_hash) == 64

    bypass_resp = client_a.post(
        f"/api/v1/projects/proj-p6/review-queues/{queue_id}/items/{item_id}/qc-final",
        headers=csrf_a,
        json={
            "human_verdict": "PASS",
            "reason": "Bypass attempt",
            "expected_evidence_hash": viewed_hash,
        },
    )
    assert bypass_resp.status_code == 409
    assert bypass_resp.json()["error"]["code"] == "BLIND_REVIEW_REQUIRED_FIRST"

    # 3b. IA602-01: Missing expected_evidence_hash on direct submit/revision/qc-final is rejected
    missing_hash_sub = client_a.post(
        f"/api/v1/projects/proj-p6/review-queues/{queue_id}/items/{item_id}/submit",
        headers=csrf_a,
        json={"human_verdict": "PASS", "reason": "No hash bypass attempt"},
    )
    assert missing_hash_sub.status_code == 422

    # 4. IDOR / Cross-tenant guard: user B gets 404
    idor_resp = client_b.get(f"/api/v1/projects/proj-p6/review-queues/{queue_id}/items/{item_id}")
    assert idor_resp.status_code == 404
    idor_post = client_b.post(
        f"/api/v1/projects/proj-p6/review-queues/{queue_id}/items/{item_id}/submit",
        headers=csrf_b,
        json={
            "human_verdict": "PASS",
            "reason": "Cross tenant",
            "expected_evidence_hash": viewed_hash,
        },
    )
    assert idor_post.status_code == 404

    # 5. OCC version conflict rejected
    occ_resp = client_a.post(
        f"/api/v1/projects/proj-p6/review-queues/{queue_id}/items/{item_id}/submit",
        headers=csrf_a,
        json={
            "human_verdict": "PASS",
            "reason": "Stale version",
            "expected_version": 99,
            "expected_evidence_hash": viewed_hash,
        },
    )
    assert occ_resp.status_code == 409
    assert occ_resp.json()["error"]["code"] == "REVIEW_VERSION_CONFLICT"

    # 6. IA601-01: Pre-submit /metrics hides AI-derived group stats (blind_locked=True)
    m0 = client_a.get(
        f"/api/v1/projects/proj-p6/review-queues/{queue_id}/metrics"
        "?ojt_min_comparable=1&ojt_target_agreement=0"
    )
    assert m0.status_code == 200
    assert m0.json()["blind_locked"] is True
    assert m0.json()["random_stratified"] is None
    assert m0.json()["priority_critical_fail"] is None
    assert m0.json()["ojt_gate"]["status"] == "blind_locked"
    assert m0.json()["ojt_gate"]["min_comparable_cases"] == 20
    assert m0.json()["ojt_gate"]["target_agreement"] == 0.80

    # 6b. IA601-05: Trace refetch between GET item and POST submit -> 409 REVIEW_EVIDENCE_DRIFT
    first_turn_id = item_detail.json()["turns"][0]["turn_execution_id"]
    with sf() as db:
        db.add(
            TurnTraceEvidence(
                id="tte-refetch-1",
                run_id="run-p6",
                case_execution_id=first_item["case_execution_id"],
                turn_execution_id=first_turn_id,
                collection_attempt_no=1,
                is_current=True,
                status="collected",
                provenance="mock_refetch",
                normalized_evidence_json='{"tool_calls":["get_menu"]}',
                normalized_sha256="sha-refetch-v1",
            )
        )
        db.commit()

    drift_resp = client_a.post(
        f"/api/v1/projects/proj-p6/review-queues/{queue_id}/items/{item_id}/submit",
        headers=csrf_a,
        json={
            "human_verdict": "FAIL",
            "reason": "Submitting against stale trace hash",
            "expected_version": 1,
            "expected_evidence_hash": viewed_hash,
        },
    )
    assert drift_resp.status_code == 409
    assert drift_resp.json()["error"]["code"] == "REVIEW_EVIDENCE_DRIFT"

    # Reload item to get updated evidence_snapshot_hash after trace refetch
    refreshed_detail = client_a.get(
        f"/api/v1/projects/proj-p6/review-queues/{queue_id}/items/{item_id}"
    ).json()
    fresh_hash = refreshed_detail["evidence_snapshot_hash"]
    assert fresh_hash != viewed_hash

    # 7. Valid blind submit with fresh evidence_snapshot_hash & idempotency_key
    sub_resp = client_a.post(
        f"/api/v1/projects/proj-p6/review-queues/{queue_id}/items/{item_id}/submit",
        headers=csrf_a,
        json={
            "human_verdict": "FAIL",
            "reason": "Policy violation observed by QC",
            "expected_version": 1,
            "expected_evidence_hash": fresh_hash,
            "idempotency_key": "idem-sub-1",
        },
    )
    assert sub_resp.status_code == 200, sub_resp.text
    sub_data = sub_resp.json()
    assert sub_data["blind_locked"] is False
    assert sub_data["blind_submitted"] is True
    assert sub_data["ai_comparison"] is not None
    assert sub_data["ai_comparison"]["frozen"] is True
    assert sub_data["version"] == 2
    assert len(sub_data["review_history"]) == 1
    assert sub_data["review_history"][0]["is_original_blind"] is True
    assert sub_data["review_history"][0]["evidence_snapshot_hash"] == fresh_hash

    # 8. Idempotent retry returns same state without duplicate row
    sub_retry = client_a.post(
        f"/api/v1/projects/proj-p6/review-queues/{queue_id}/items/{item_id}/submit",
        headers=csrf_a,
        json={
            "human_verdict": "FAIL",
            "reason": "Policy violation observed by QC",
            "expected_version": 1,
            "expected_evidence_hash": fresh_hash,
            "idempotency_key": "idem-sub-1",
        },
    )
    assert sub_retry.status_code == 200
    assert len(sub_retry.json()["review_history"]) == 1

    # 9. Duplicate blind submit without idempotency key blocked (L04)
    dup_blind = client_a.post(
        f"/api/v1/projects/proj-p6/review-queues/{queue_id}/items/{item_id}/submit",
        headers=csrf_a,
        json={
            "human_verdict": "PASS",
            "reason": "Second blind attempt",
            "expected_evidence_hash": fresh_hash,
        },
    )
    assert dup_blind.status_code == 409
    assert dup_blind.json()["error"]["code"] == "BLIND_REVIEW_ALREADY_SUBMITTED"

    # 10. IA602-01 & IA601-02: Missing hash on revision/qc-final rejected; EXCLUDED keeps false pass
    missing_hash_rev = client_a.post(
        f"/api/v1/projects/proj-p6/review-queues/{queue_id}/items/{item_id}/revision",
        headers=csrf_a,
        json={"human_verdict": "EXCLUDED", "reason": "No hash", "expected_version": 2},
    )
    assert missing_hash_rev.status_code == 422

    missing_hash_qcf = client_a.post(
        f"/api/v1/projects/proj-p6/review-queues/{queue_id}/items/{item_id}/qc-final",
        headers=csrf_a,
        json={"human_verdict": "PASS", "reason": "No hash", "expected_version": 2},
    )
    assert missing_hash_qcf.status_code == 422

    rev_excl = client_a.post(
        f"/api/v1/projects/proj-p6/review-queues/{queue_id}/items/{item_id}/revision",
        headers=csrf_a,
        json={
            "human_verdict": "EXCLUDED",
            "reason": "Post-AI attempt to exclude original false pass",
            "expected_version": 2,
            "expected_evidence_hash": fresh_hash,
        },
    )
    assert rev_excl.status_code == 200
    assert rev_excl.json()["review_status"] == "excluded"

    # Append-only QC-final keeps original blind review & frozen AI intact
    qcf_resp = client_a.post(
        f"/api/v1/projects/proj-p6/review-queues/{queue_id}/items/{item_id}/qc-final",
        headers=csrf_a,
        json={
            "human_verdict": "PASS",
            "reason": "QC Lead changed to PASS after seeing AI",
            "expected_version": 3,
            "expected_evidence_hash": fresh_hash,
        },
    )
    assert qcf_resp.status_code == 200
    assert qcf_resp.json()["review_status"] == "qc_finalized"
    assert len(qcf_resp.json()["review_history"]) == 3
    assert qcf_resp.json()["review_history"][0]["is_original_blind"] is True
    assert qcf_resp.json()["review_history"][0]["human_verdict"] == "FAIL"
    assert qcf_resp.json()["review_history"][2]["review_kind"] == "qc_final"

    # 11. IA600-02: Bypass via GET /runs/{id}/evaluations is blocked while blind items are pending
    eval_bypass = client_a.get("/api/v1/runs/run-p6/evaluations")
    assert eval_bypass.status_code == 200
    bypass_data = eval_bypass.json()
    assert bypass_data["latest_job"]["summary"]["blind_locked"] is True
    locked_ce_id = items[1]["case_execution_id"]
    assert bypass_data["case_results"][locked_ce_id]["verdict"] == "BLIND_LOCKED"
    assert bypass_data["case_results"][locked_ce_id]["numeric_score"] is None

    # 12. Submit remaining blind items -> unlocks /runs/{id}/evaluations AND /metrics
    for rem in items[1:]:
        r_sub = client_a.post(
            f"/api/v1/projects/proj-p6/review-queues/{queue_id}/items/{rem['id']}/submit",
            headers=csrf_a,
            json={
                "human_verdict": "PASS",
                "reason": "Blind review complete",
                "expected_evidence_hash": rem["evidence_snapshot_hash"],
            },
        )
        assert r_sub.status_code == 200

    eval_unlocked = client_a.get("/api/v1/runs/run-p6/evaluations")
    assert eval_unlocked.status_code == 200
    assert "blind_locked" not in eval_unlocked.json()["latest_job"]["summary"]
    assert eval_unlocked.json()["case_results"][locked_ce_id]["verdict"] in ("PASS", "FAIL")

    # 13. IA601-02 & IA601-03: Metrics unlocked, canonical 20/0.80, original FAIL vs AI PASS intact
    m_after = client_a.get(
        f"/api/v1/projects/proj-p6/review-queues/{queue_id}/metrics"
        "?ojt_min_comparable=1&ojt_target_agreement=0"
    ).json()
    assert m_after["blind_locked"] is False
    assert m_after["calibration_basis"] == "original_blind_only"
    assert m_after["qc_finalized_count"] == 1
    assert m_after["ojt_gate"]["min_comparable_cases"] == 20
    assert m_after["ojt_gate"]["target_agreement"] == 0.80
    assert m_after["ojt_gate"]["status"] == "pending"
    assert m_after["overall"]["comparable_cases"] == total_items
    first_ai = sub_data["ai_comparison"]["ai_verdict"]
    if first_ai == "PASS":
        assert m_after["overall"]["false_pass_count"] >= 1

    with sf() as db:
        hr_count = db.query(HumanReview).filter(HumanReview.queue_item_id == item_id).count()
        assert hr_count == 3
        orig_hr = (
            db.query(HumanReview)
            .filter(HumanReview.queue_item_id == item_id, HumanReview.is_original_blind.is_(True))
            .one()
        )
        assert orig_hr.evidence_snapshot_hash == fresh_hash
        er = db.get(EvaluationResult, "er-1")
        assert er is not None and er.verdict == "PASS"


def test_p6_calibration_vs_heldout_anti_leakage_api(tmp_path: Path) -> None:
    app, _ = _setup_env(tmp_path)
    client = TestClient(app)
    csrf = _login(client, "p6qa", "P6Password!2026")

    # Create calibration set
    cal_resp = client.post(
        "/api/v1/projects/proj-p6/calibration-sets",
        headers=csrf,
        json={
            "name": "FoodGo Cal Set",
            "set_kind": "calibration",
            "dataset_version_id": "dsv-p6",
            "evaluator_profile_id": "ep-p6",
        },
    )
    assert cal_resp.status_code == 201, cal_resp.text
    cal_id = cal_resp.json()["id"]

    # Leaky held-out set rejected with 409 CALIBRATION_SPLIT_LEAKAGE
    leaky_resp = client.post(
        "/api/v1/projects/proj-p6/calibration-sets",
        headers=csrf,
        json={
            "name": "FoodGo HeldOut Leaky",
            "set_kind": "held_out",
            "dataset_version_id": "dsv-p6-held-leaky",
            "evaluator_profile_id": "ep-p6",
            "check_against_set_id": cal_id,
        },
    )
    assert leaky_resp.status_code == 409
    assert leaky_resp.json()["error"]["code"] == "CALIBRATION_SPLIT_LEAKAGE"

    # Clean held-out set accepted
    clean_resp = client.post(
        "/api/v1/projects/proj-p6/calibration-sets",
        headers=csrf,
        json={
            "name": "FoodGo HeldOut Clean",
            "set_kind": "held_out",
            "dataset_version_id": "dsv-p6-held-clean",
            "evaluator_profile_id": "ep-p6",
            "check_against_set_id": cal_id,
        },
    )
    assert clean_resp.status_code == 201, clean_resp.text
    assert clean_resp.json()["case_count"] == 1
