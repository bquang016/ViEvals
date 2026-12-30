"""Phase 7.3 Review Decoupling, Direct QC, Scoped Blind & Independent Export API tests."""

from __future__ import annotations

import hashlib
import io
import json
from pathlib import Path

import openpyxl
import pytest
from conftest import TEST_ORIGIN, seed_user
from fastapi.testclient import TestClient

from vieval_backend.app import create_app
from vieval_backend.config import Settings
from vieval_backend.db import Base
from vieval_backend.models import (
    CaseExecution,
    Dataset,
    DatasetVersion,
    EvaluationJob,
    EvaluationResult,
    Project,
    Run,
    TestCase,
    TestTurn,
    TurnExecution,
    TurnTraceEvidence,
)
from vieval_core.reporting import MENTOR_13_HEADERS


@pytest.fixture()
def decouple_client(test_settings: Settings, tmp_path: Path):
    cfg = test_settings.model_copy(
        update={
            "artifact_max_bytes": 10 * 1024 * 1024,
            "artifact_root": str(tmp_path / "p73_decouple_artifacts"),
        }
    )
    app = create_app(cfg)
    app.state.skip_redis_health = True
    Base.metadata.create_all(bind=app.state.engine)
    with TestClient(app) as tc:
        yield tc
    app.state.engine.dispose()


def _login(client: TestClient, username: str, password: str) -> dict[str, str]:
    boot = client.get("/api/v1/auth/csrf")
    assert boot.status_code == 200
    pre_csrf = boot.json()["csrf_token"]
    resp = client.post(
        "/api/v1/auth/login",
        json={"username": username, "password": password},
        headers={"Origin": TEST_ORIGIN, "X-CSRF-Token": pre_csrf},
    )
    assert resp.status_code == 200, resp.text
    return {"Origin": TEST_ORIGIN, "X-CSRF-Token": resp.json()["csrf_token"]}


def _seed_project_with_runs(
    client: TestClient,
    *,
    owner_id: str,
    slug: str = "decouple-proj",
) -> dict[str, str]:
    """Seed 1 project with 2 completed runs (ordinary_run and independent_run), 2 cases each."""
    sf = client.app.state.session_factory  # type: ignore[attr-defined]
    with sf() as db:
        proj = Project(owner_id=owner_id, name="FoodGo Decouple", slug=slug, description="OJT")
        db.add(proj)
        db.flush()

        ds = Dataset(project_id=proj.id, name="FoodGo DS", created_by=owner_id)
        db.add(ds)
        db.flush()

        dsv = DatasetVersion(
            dataset_id=ds.id,
            version_number=1,
            status="published",
            is_immutable=True,
            created_by=owner_id,
        )
        db.add(dsv)
        db.flush()

        tc1 = TestCase(
            dataset_version_id=dsv.id,
            external_case_key="FG-101",
            title="Order Pho",
            business_domain="ordering",
            variables_json=json.dumps(
                {
                    "user_id": "00123",
                    "section_name": "Ordering",
                    "sheet_name": "FoodGo",
                    "custom_precond": "Cart empty",
                }
            ),
            case_expected_json=json.dumps({"priority": "normal"}),
        )
        tc2 = TestCase(
            dataset_version_id=dsv.id,
            external_case_key="FG-102",
            title="Cancel order",
            business_domain="cancellation",
            variables_json=json.dumps(
                {
                    "user_id": "00456",
                    "section_name": "Cancel",
                    "sheet_name": "FoodGo",
                    "custom_precond": "Order placed",
                }
            ),
            case_expected_json=json.dumps({"priority": "critical"}),
        )
        db.add_all([tc1, tc2])
        db.flush()

        tt1 = TestTurn(
            test_case_id=tc1.id,
            turn_index=1,
            input_payload_json=json.dumps({"text": "Đặt 1 phở bò"}),
            expected_behavior="Xác nhận món phở bò",
        )
        tt2 = TestTurn(
            test_case_id=tc2.id,
            turn_index=1,
            input_payload_json=json.dumps({"text": "Hủy đơn hàng"}),
            expected_behavior="Xác nhận hủy đơn",
        )
        db.add_all([tt1, tt2])
        db.flush()

        def _make_run(name: str, snap_hash: str) -> dict[str, str]:
            run = Run(
                project_id=proj.id,
                name=name,
                run_mode="mock",
                status="completed",
                dataset_version_id=dsv.id,
                config_snapshot_json="{}",
                snapshot_hash=snap_hash,
                total_cases=2,
                total_turns=2,
                completed_cases=2,
                completed_turns=2,
                created_by=owner_id,
            )
            db.add(run)
            db.flush()

            ce1 = CaseExecution(
                run_id=run.id,
                test_case_id=tc1.id,
                external_case_key="FG-101",
                conversation_key="FG-101",
                repeat_index=1,
                session_id=f"sess-{name}-1",
                status="completed",
            )
            ce2 = CaseExecution(
                run_id=run.id,
                test_case_id=tc2.id,
                external_case_key="FG-102",
                conversation_key="FG-102",
                repeat_index=1,
                session_id=f"sess-{name}-2",
                status="completed",
            )
            db.add_all([ce1, ce2])
            db.flush()

            te1 = TurnExecution(
                run_id=run.id,
                case_execution_id=ce1.id,
                test_turn_id=tt1.id,
                turn_index=1,
                status="completed",
                idempotency_key=f"idem-{run.id}-1",
                request_fingerprint=f"fp-{run.id}-1",
                resolved_input_json=json.dumps({"text": "Đặt 1 phở bò"}),
                response_preview="Đã thêm 1 phở bò vào giỏ.",
                latency_ms=145.5,
                trace_status="collected",
                cost_classification="synthetic_zero",
            )
            te2 = TurnExecution(
                run_id=run.id,
                case_execution_id=ce2.id,
                test_turn_id=tt2.id,
                turn_index=1,
                status="completed",
                idempotency_key=f"idem-{run.id}-2",
                request_fingerprint=f"fp-{run.id}-2",
                resolved_input_json=json.dumps({"text": "Hủy đơn hàng"}),
                response_preview="Không thể hủy lúc này.",
                latency_ms=210.0,
                trace_status="missing",
                cost_classification="unknown",
            )
            db.add_all([te1, te2])
            db.flush()

            tr1 = TurnTraceEvidence(
                run_id=run.id,
                case_execution_id=ce1.id,
                turn_execution_id=te1.id,
                collection_attempt_no=1,
                is_current=True,
                status="collected",
                provenance="mock_trace",
                matched_trace_id=f"tr-{run.id[:8]}-001",
                normalized_evidence_json=json.dumps(
                    {
                        "intent": "order_food",
                        "card_render_object": {"dish": "Phở bò", "qty": 1},
                        "api_key": "SHOULD_BE_STRIPPED",
                    }
                ),
            )
            db.add(tr1)
            db.flush()

            ej = EvaluationJob(
                project_id=proj.id,
                run_id=run.id,
                evaluation_attempt_no=1,
                is_current=True,
                status="completed",
                config_hash="e" * 64,
                judge_enabled=True,
                summary_json=json.dumps({"total_cases": 2, "pass_count": 1, "fail_count": 1}),
                created_by=owner_id,
            )
            db.add(ej)
            db.flush()

            db.add_all(
                [
                    EvaluationResult(
                        evaluation_job_id=ej.id,
                        run_id=run.id,
                        case_execution_id=ce1.id,
                        turn_execution_id=te1.id,
                        scope="turn",
                        criterion_code="overall_hybrid",
                        evaluator_kind="hybrid",
                        requirement_level="required",
                        verdict="PASS",
                        numeric_score=0.96,
                        reason="AI Hybrid: Đúng món phở bò",
                    ),
                    EvaluationResult(
                        evaluation_job_id=ej.id,
                        run_id=run.id,
                        case_execution_id=ce1.id,
                        turn_execution_id=te1.id,
                        scope="criterion",
                        criterion_code="rule_contains",
                        evaluator_kind="deterministic",
                        requirement_level="required",
                        verdict="PASS",
                        reason="Contains phở bò",
                    ),
                    EvaluationResult(
                        evaluation_job_id=ej.id,
                        run_id=run.id,
                        case_execution_id=ce1.id,
                        turn_execution_id=te1.id,
                        scope="criterion",
                        criterion_code="judge_quality",
                        evaluator_kind="llm_judge",
                        requirement_level="required",
                        verdict="PASS",
                        numeric_score=0.96,
                        reason="LLM Judge: chính xác",
                    ),
                    EvaluationResult(
                        evaluation_job_id=ej.id,
                        run_id=run.id,
                        case_execution_id=ce2.id,
                        turn_execution_id=te2.id,
                        scope="turn",
                        criterion_code="overall_hybrid",
                        evaluator_kind="hybrid",
                        requirement_level="required",
                        verdict="FAIL",
                        numeric_score=0.25,
                        reason="AI Hybrid: Không hủy đơn được",
                    ),
                    EvaluationResult(
                        evaluation_job_id=ej.id,
                        run_id=run.id,
                        case_execution_id=ce2.id,
                        turn_execution_id=te2.id,
                        scope="criterion",
                        criterion_code="rule_cancel",
                        evaluator_kind="deterministic",
                        requirement_level="required",
                        verdict="FAIL",
                        reason="Missing cancel confirmation",
                    ),
                    EvaluationResult(
                        evaluation_job_id=ej.id,
                        run_id=run.id,
                        case_execution_id=ce1.id,
                        scope="case",
                        criterion_code="__case_aggregate__",
                        evaluator_kind="hybrid",
                        requirement_level="required",
                        verdict="PASS",
                        numeric_score=0.96,
                        reason="Case 1 PASS",
                    ),
                    EvaluationResult(
                        evaluation_job_id=ej.id,
                        run_id=run.id,
                        case_execution_id=ce2.id,
                        scope="case",
                        criterion_code="__case_aggregate__",
                        evaluator_kind="hybrid",
                        requirement_level="required",
                        verdict="FAIL",
                        numeric_score=0.25,
                        reason="Case 2 FAIL",
                    ),
                ]
            )
            db.flush()
            return {
                "run_id": run.id,
                "ce1_id": ce1.id,
                "ce2_id": ce2.id,
                "eval_job_id": ej.id,
            }

        ord_run = _make_run("Ordinary Run", "a" * 64)
        ind_run = _make_run("Independent Run", "b" * 64)
        db.commit()

        return {
            "project_id": proj.id,
            "ord_run_id": ord_run["run_id"],
            "ord_ce1_id": ord_run["ce1_id"],
            "ord_ce2_id": ord_run["ce2_id"],
            "ind_run_id": ind_run["run_id"],
            "ind_ce1_id": ind_run["ce1_id"],
            "ind_ce2_id": ind_run["ce2_id"],
        }


def test_ac02_ordinary_run_unblocked_despite_unrelated_pending_blind_and_ojt_pending(
    decouple_client: TestClient,
) -> None:
    """AC02: Ordinary run defaults no blind; works with AI results despite unrelated blind."""
    user = seed_user(
        decouple_client, username="qa_ord", email="qa_ord@example.com", password="Password123!"
    )
    headers = _login(decouple_client, "qa_ord", "Password123!")
    seeded = _seed_project_with_runs(decouple_client, owner_id=user.id, slug="ac02-proj")

    # Create a pending blind review queue on the OTHER run (ind_run_id) — OJT Gate is pending!
    q_resp = decouple_client.post(
        f"/api/v1/projects/{seeded['project_id']}/review-queues",
        json={
            "run_id": seeded["ind_run_id"],
            "name": "Unrelated Pending Blind Queue",
            "sampling_strategy": "full",
            "target_size": 2,
            "seed": "seed-ac02",
        },
        headers=headers,
    )
    assert q_resp.status_code == 201, q_resp.text
    assert q_resp.json()["is_completed_valid"] is False

    # Ordinary run MUST NOT be locked or have PENDING status!
    rep = decouple_client.get(f"/api/v1/runs/{seeded['ord_run_id']}/report")
    assert rep.status_code == 200
    body = rep.json()
    assert body["blind_review"]["is_active"] is False
    assert body["blind_review"]["pending_case_count"] == 0
    assert body["metrics"]["pass_count"] == 1
    assert body["metrics"]["fail_count"] == 1

    # Rows show separated 3 statuses: execution, evaluation, and human review
    rows = decouple_client.get(f"/api/v1/runs/{seeded['ord_run_id']}/report/rows")
    assert rows.status_code == 200
    items = rows.json()["items"]
    assert len(items) == 2
    assert all(it["execution_status"] == "completed" for it in items)
    assert {it["evaluation_status"] for it in items} == {"PASS", "FAIL"}
    assert all(it["human_review_status"] == "none" for it in items)

    # Preview, discovery, export, and download ALL succeed on ordinary run with AI verdicts
    disc = decouple_client.get(f"/api/v1/runs/{seeded['ord_run_id']}/report/discover-fields")
    assert disc.status_code == 200
    assert disc.json()["is_blind_active"] is False

    prev = decouple_client.post(
        f"/api/v1/runs/{seeded['ord_run_id']}/report/preview",
        json={"template_id": "builtin:mentor_13_columns"},
        headers=headers,
    )
    assert prev.status_code == 200
    assert prev.json()["blind_export_blocked"] is False

    exp = decouple_client.post(
        f"/api/v1/runs/{seeded['ord_run_id']}/report/export",
        json={"template_id": "builtin:mentor_13_columns"},
        headers=headers,
    )
    assert exp.status_code == 201, exp.text
    exp_data = exp.json()
    assert exp_data["report_context"] == "ordinary"
    assert exp_data["row_count"] == 2
    assert exp_data["column_count"] == 13

    dl = decouple_client.get(f"/api/v1/report-exports/{exp_data['id']}/download")
    assert dl.status_code == 200
    assert hashlib.sha256(dl.content).hexdigest() == exp_data["file_sha256"]


def test_ac03_direct_qc_provenance_occ_idempotency_and_agreement_isolation(
    decouple_client: TestClient,
) -> None:
    """AC03: Direct QC recorded with correct provenance, not counted in independent Agreement."""
    user = seed_user(
        decouple_client, username="qa_dqc", email="qa_dqc@example.com", password="Password123!"
    )
    headers = _login(decouple_client, "qa_dqc", "Password123!")
    seeded = _seed_project_with_runs(decouple_client, owner_id=user.id, slug="ac03-proj")

    # Submit Direct QC on ordinary run's FG-102 (AI was FAIL, QC overrides to PASS)
    dqc = decouple_client.post(
        f"/api/v1/runs/{seeded['ord_run_id']}/case-executions/{seeded['ord_ce2_id']}/direct-qc",
        json={
            "human_verdict": "PASS",
            "reason": "Direct QC: chấp nhận giải thích hủy đơn",
            "notes": "No blind session needed",
            "expected_review_count": 0,
            "idempotency_key": "dqc-idem-1",
        },
        headers=headers,
    )
    assert dqc.status_code == 201, dqc.text
    dqc_body = dqc.json()
    assert dqc_body["review_kind"] == "direct_qc"
    assert dqc_body["is_original_blind"] is False
    assert dqc_body["queue_item_id"] is None
    assert dqc_body["provenance"] == "direct_qc"
    assert dqc_body["counts_toward_independent_agreement"] is False

    # Idempotency replay returns same record without duplicating
    replay = decouple_client.post(
        f"/api/v1/runs/{seeded['ord_run_id']}/case-executions/{seeded['ord_ce2_id']}/direct-qc",
        json={
            "human_verdict": "PASS",
            "reason": "Direct QC: chấp nhận giải thích hủy đơn",
            "expected_review_count": 0,
            "idempotency_key": "dqc-idem-1",
        },
        headers=headers,
    )
    assert replay.status_code == 201
    assert replay.json()["id"] == dqc_body["id"]
    assert replay.json()["idempotent_reused"] is True

    # OCC conflict when stale expected_review_count is passed with new idempotency key
    conflict = decouple_client.post(
        f"/api/v1/runs/{seeded['ord_run_id']}/case-executions/{seeded['ord_ce2_id']}/direct-qc",
        json={
            "human_verdict": "FAIL",
            "reason": "Stale write",
            "expected_review_count": 0,
            "idempotency_key": "dqc-idem-2",
        },
        headers=headers,
    )
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "DIRECT_QC_VERSION_CONFLICT"

    # Frozen AI evaluation result is untouched (still FAIL under hybrid_ai!)
    ai_rows = decouple_client.get(
        f"/api/v1/runs/{seeded['ord_run_id']}/report/rows?verdict_source=hybrid_ai"
    )
    assert ai_rows.status_code == 200
    fg102_ai = next(r for r in ai_rows.json()["items"] if r["external_case_key"] == "FG-102")
    assert fg102_ai["evaluation_status"] == "FAIL"
    assert fg102_ai["human_review_status"] == "direct_qc"
    assert fg102_ai["qc_provenance"] == "direct_qc"

    # Under qc_final_strict, FG-102 shows PASS from direct_qc while FG-101 stays NOT_EVALUATED
    qc_rows = decouple_client.get(
        f"/api/v1/runs/{seeded['ord_run_id']}/report/rows?verdict_source=qc_final_strict"
    )
    assert qc_rows.status_code == 200
    by_key = {r["external_case_key"]: r for r in qc_rows.json()["items"]}
    assert by_key["FG-102"]["status"] == "PASS"
    assert by_key["FG-101"]["status"] == "NOT_EVALUATED"


def test_ac04_ac05_ac06_scoped_blind_withdrawal_and_independent_smart_export(
    decouple_client: TestClient,
) -> None:
    """AC04-AC06: Scoped blind protection, safe withdrawal, and independent XLSX export."""
    user = seed_user(
        decouple_client, username="qa_ind", email="qa_ind@example.com", password="Password123!"
    )
    headers = _login(decouple_client, "qa_ind", "Password123!")
    seeded = _seed_project_with_runs(decouple_client, owner_id=user.id, slug="ac04-proj")

    # 1. Create active blind queue on ind_run_id (full 2 cases)
    q1 = decouple_client.post(
        f"/api/v1/projects/{seeded['project_id']}/review-queues",
        json={
            "run_id": seeded["ind_run_id"],
            "name": "Session To Withdraw",
            "sampling_strategy": "full",
            "target_size": 2,
            "seed": "seed-withdraw",
        },
        headers=headers,
    )
    assert q1.status_code == 201
    q1_id = q1.json()["id"]

    # Active opted-in reviewer is blocked from Direct QC on pending blind case
    dqc_blocked = decouple_client.post(
        f"/api/v1/runs/{seeded['ind_run_id']}/case-executions/{seeded['ind_ce1_id']}/direct-qc",
        json={"human_verdict": "PASS", "reason": "Attempt bypass"},
        headers=headers,
    )
    assert dqc_blocked.status_code == 409
    assert dqc_blocked.json()["error"]["code"] == "BLIND_REVIEW_ACTIVE"

    # Active opted-in reviewer is blocked from exporting ordinary AI report & independent export
    ord_exp_blocked = decouple_client.post(
        f"/api/v1/runs/{seeded['ind_run_id']}/report/export",
        json={"template_id": "builtin:mentor_13_columns"},
        headers=headers,
    )
    assert ord_exp_blocked.status_code == 403
    assert ord_exp_blocked.json()["error"]["code"] == "BLIND_REVIEW_PENDING"

    ind_disc_blocked = decouple_client.get(
        f"/api/v1/review-queues/{q1_id}/report/discover-fields"
    )
    assert ind_disc_blocked.status_code == 403
    assert ind_disc_blocked.json()["error"]["code"] == "INDEPENDENT_SESSION_INCOMPLETE"

    ind_exp_blocked = decouple_client.post(
        f"/api/v1/review-queues/{q1_id}/report/export",
        json={"template_id": "builtin:mentor_13_columns"},
        headers=headers,
    )
    assert ind_exp_blocked.status_code == 403
    assert ind_exp_blocked.json()["error"]["code"] == "INDEPENDENT_SESSION_INCOMPLETE"

    # 2. Withdraw/Cancel q1 safely -> restores normal workflow; q1 cannot export as completed
    cancel_resp = decouple_client.post(
        f"/api/v1/projects/{seeded['project_id']}/review-queues/{q1_id}/cancel",
        headers=headers,
    )
    assert cancel_resp.status_code == 200
    assert cancel_resp.json()["status"] == "cancelled"
    assert cancel_resp.json()["can_export_independent"] is False

    ind_exp_cancelled = decouple_client.post(
        f"/api/v1/review-queues/{q1_id}/report/export",
        json={"template_id": "builtin:mentor_13_columns"},
        headers=headers,
    )
    assert ind_exp_cancelled.status_code == 409
    assert ind_exp_cancelled.json()["error"]["code"] == "INDEPENDENT_SESSION_CANCELLED"

    # Ordinary run report is now unlocked!
    rep_after_cancel = decouple_client.get(f"/api/v1/runs/{seeded['ind_run_id']}/report")
    assert rep_after_cancel.status_code == 200
    assert rep_after_cancel.json()["blind_review"]["is_active"] is False

    # 3. Create a fresh blind queue q2 and validly complete ALL sampled items
    q2 = decouple_client.post(
        f"/api/v1/projects/{seeded['project_id']}/review-queues",
        json={
            "run_id": seeded["ind_run_id"],
            "name": "Completed Independent Session",
            "sampling_strategy": "full",
            "target_size": 2,
            "seed": "seed-complete",
        },
        headers=headers,
    )
    assert q2.status_code == 201
    q2_id = q2.json()["id"]

    q2_detail = decouple_client.get(
        f"/api/v1/projects/{seeded['project_id']}/review-queues/{q2_id}"
    ).json()
    for it in q2_detail["items"]:
        # Submit PASS for FG-101 (AGREE) and PASS for FG-102 (FALSE_FAIL)
        sub = decouple_client.post(
            f"/api/v1/projects/{seeded['project_id']}/review-queues/{q2_id}/items/{it['id']}/submit",
            json={
                "human_verdict": "PASS",
                "reason": f"Blind QC PASS for {it['case_key']}",
                "expected_version": it["version"],
                "expected_evidence_hash": it["evidence_snapshot_hash"],
                "idempotency_key": f"blind-{it['id']}",
            },
            headers=headers,
        )
        assert sub.status_code == 200, sub.text

    # Queue is now validly completed and cannot be cancelled
    q2_after = decouple_client.get(
        f"/api/v1/projects/{seeded['project_id']}/review-queues/{q2_id}"
    ).json()
    assert q2_after["status"] == "completed"
    assert q2_after["is_completed_valid"] is True
    assert q2_after["can_export_independent"] is True

    cant_cancel_done = decouple_client.post(
        f"/api/v1/projects/{seeded['project_id']}/review-queues/{q2_id}/cancel",
        headers=headers,
    )
    assert cant_cancel_done.status_code == 409
    assert cant_cancel_done.json()["error"]["code"] == "REVIEW_QUEUE_ALREADY_COMPLETED"

    # 4. Dynamic field discovery on completed independent session discovers independent.*
    disc = decouple_client.get(f"/api/v1/review-queues/{q2_id}/report/discover-fields")
    assert disc.status_code == 200, disc.text
    disc_paths = {f["path"] for f in disc.json()["fields"]}
    assert "independent.blind_verdict" in disc_paths
    assert "independent.ai_verdict" in disc_paths
    assert "independent.agreement_status" in disc_paths
    assert "trace.extracted.intent" in disc_paths
    assert all("api_key" not in p for p in disc_paths)

    # 5. Export Default 13-col Mentor preset from Independent session
    exp13 = decouple_client.post(
        f"/api/v1/review-queues/{q2_id}/report/export",
        json={"template_id": "builtin:mentor_13_columns"},
        headers=headers,
    )
    assert exp13.status_code == 201, exp13.text
    exp13_data = exp13.json()
    assert exp13_data["report_context"] == "independent"
    assert exp13_data["review_queue_id"] == q2_id
    assert exp13_data["row_count"] == 2
    assert exp13_data["column_count"] == 13

    dl13 = decouple_client.get(f"/api/v1/report-exports/{exp13_data['id']}/download")
    assert dl13.status_code == 200
    wb13 = openpyxl.load_workbook(io.BytesIO(dl13.content))
    ws13 = wb13.active
    assert [ws13.cell(1, c).value for c in range(1, 14)] == list(MENTOR_13_HEADERS)
    # Single-line header check (openpyxl reads False/omitted wrapText as None or False)
    assert all(not ws13.cell(1, c).alignment.wrap_text for c in range(1, 14))
    # Leading-zero user_id preserved as literal string
    assert ws13.cell(2, 1).data_type == "s"
    assert ws13.cell(2, 1).value in {"00123", "00456"}

    # 6. Export Custom Independent Comparison XLSX (blind vs AI vs agreement + trace)
    custom_cfg = {
        "name": "Independent Comparison Custom",
        "report_context": "independent",
        "builder_mode": "custom",
        "row_granularity": "turn",
        "verdict_source": "hybrid_ai",
        "columns": [
            {"key": "case_key", "header": "Case Key", "field_path": "case.external_case_key"},
            {"key": "blind_v", "header": "Blind QC", "field_path": "independent.blind_verdict"},
            {"key": "ai_v", "header": "AI Hybrid", "field_path": "independent.ai_verdict"},
            {"key": "agree", "header": "Agreement", "field_path": "independent.agreement_status"},
            {"key": "intent", "header": "Trace Intent", "field_path": "trace.extracted.intent"},
            {
                "key": "latency",
                "header": "Latency ms",
                "field_path": "turn.latency_ms",
                "formatter": "number",
            },
        ],
    }
    exp_custom = decouple_client.post(
        f"/api/v1/review-queues/{q2_id}/report/export",
        json={"template_config": custom_cfg},
        headers=headers,
    )
    assert exp_custom.status_code == 201, exp_custom.text
    dl_custom = decouple_client.get(
        f"/api/v1/report-exports/{exp_custom.json()['id']}/download"
    )
    assert dl_custom.status_code == 200
    wb_c = openpyxl.load_workbook(io.BytesIO(dl_custom.content))
    ws_c = wb_c.active
    assert [ws_c.cell(1, c).value for c in range(1, 7)] == [
        "Case Key",
        "Blind QC",
        "AI Hybrid",
        "Agreement",
        "Trace Intent",
        "Latency ms",
    ]
    rows_by_case = {
        ws_c.cell(r, 1).value: [ws_c.cell(r, c).value for c in range(1, 7)]
        for r in range(2, 4)
    }
    assert rows_by_case["FG-101"][1:5] == ["PASS", "PASS", "AGREE", "order_food"]
    assert rows_by_case["FG-102"][1:4] == ["PASS", "FAIL", "FALSE_FAIL"]
    assert isinstance(ws_c.cell(2, 6).value, (int, float))
