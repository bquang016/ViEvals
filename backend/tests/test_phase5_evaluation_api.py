"""Phase 5 Hybrid Evaluation API & Service integration tests ($0 / 0 live calls)."""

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
    Project,
    ProjectProviderAllowlist,
    ProviderProfile,
    Run,
    Target,
    TargetVersion,
    TestCase,
    TestTurn,
    TurnAttempt,
    TurnExecution,
    TurnTraceEvidence,
    User,
)
from vieval_backend.security import hash_password


def _build_test_client(tmp_path: Path):
    db_path = tmp_path / "p5_api.db"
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
        u = User(
            id="u-p5",
            username="p5qa",
            email="p5qa@example.local",
            password_hash=hash_password("P5Password!2026"),
            is_active=True,
        )
        db.add(u)
        p = Project(id="p-p5", owner_id=u.id, name="P5 Eval Proj", slug="p5-eval-proj")
        db.add(p)

        # Shared Provider Profile + Allowlist with discovered model
        pp = ProviderProfile(
            id="pp-p5",
            owner_id=u.id,
            name="Mock Judge Provider",
            provider_type="gemini",
            is_enabled=True,
            selected_model_id="gemini-2.5-flash",
            discovered_catalog_json=json.dumps(
                [{"id": "gemini-2.5-flash", "judge_eligible": True}]
            ),
        )
        db.add(pp)
        db.add(
            ProjectProviderAllowlist(
                id="ppa-p5",
                project_id=p.id,
                provider_profile_id=pp.id,
                allowed_model_ids_json=json.dumps(["gemini-2.5-flash"]),
                created_by=u.id,
            )
        )

        ds = Dataset(id="ds-p5", project_id=p.id, name="P5 Dataset", created_by=u.id)
        db.add(ds)
        dv = DatasetVersion(
            id="dv-p5",
            dataset_id=ds.id,
            version_number=1,
            status="published",
            is_immutable=True,
            content_hash="dvh-p5",
            created_by=u.id,
        )
        db.add(dv)
        t = Target(
            id="t-p5",
            project_id=p.id,
            name="FoodGo Reference",
            target_type="agent",
            adapter_type="langflow",
            environment="test",
            created_by=u.id,
        )
        db.add(t)
        tv = TargetVersion(
            id="tv-p5",
            target_id=t.id,
            version_number=1,
            config_json="{}",
            capabilities_json=json.dumps({"exposes_tool_trace": True}),
            config_hash="tvh-p5",
            created_by=u.id,
        )
        db.add(tv)
        r = Run(
            id="run-p5",
            project_id=p.id,
            dataset_version_id=dv.id,
            target_version_id=tv.id,
            name="P5 Eval Target Run",
            run_mode="mock",
            status="completed",
            total_cases=2,
            completed_cases=2,
            total_turns=3,
            completed_turns=3,
            config_snapshot_json=json.dumps(
                {"target_version": {"capabilities": {"exposes_tool_trace": True}}}
            ),
            snapshot_hash="sh-p5",
            created_by=u.id,
        )
        db.add(r)

        # Case 1: single turn with observed trace
        tc1 = TestCase(
            id="tc-1",
            dataset_version_id=dv.id,
            external_case_key="FG-01",
            title="Search Pho",
            lifecycle_status="ready",
        )
        db.add(tc1)
        tt1 = TestTurn(
            id="tt-1",
            test_case_id=tc1.id,
            turn_index=1,
            input_payload_json=json.dumps({"input": "Tìm quán phở ở Hà Nội"}),
            expected_behavior="Gợi ý Quán Sen ở Hà Nội",
        )
        db.add(tt1)
        ce1 = CaseExecution(
            id="ce-1",
            run_id=r.id,
            test_case_id=tc1.id,
            external_case_key="FG-01",
            session_id="sess-fg01",
            status="completed",
        )
        db.add(ce1)
        te1 = TurnExecution(
            id="te-1",
            run_id=r.id,
            case_execution_id=ce1.id,
            test_turn_id=tt1.id,
            turn_index=1,
            idempotency_key="ik-1",
            request_fingerprint="fp-1",
            status="completed",
            attempt_count=1,
            response_preview="Gợi ý Quán Sen ở Hà Nội, giá 35.000đ",
            parse_status="ok",
            http_status=200,
            latency_ms=120.0,
            trace_status="collected",
        )
        db.add(te1)
        db.add(
            TurnAttempt(
                id="ta-1",
                turn_execution_id=te1.id,
                attempt_no=1,
                request_correlation_id="rc-1",
                session_id="sess-fg01",
                outcome="completed",
                http_status=200,
                latency_ms=120.0,
            )
        )
        db.add(
            TurnTraceEvidence(
                id="tr-1",
                run_id=r.id,
                case_execution_id=ce1.id,
                turn_execution_id=te1.id,
                collection_attempt_no=1,
                is_current=True,
                status="collected",
                provenance="mock_langfuse",
                normalized_evidence_json=json.dumps(
                    {
                        "last_turn_tools": [
                            {"name": "search_restaurants", "args": {"city": "Hà Nội"}}
                        ]
                    }
                ),
            )
        )

        # Case 2: 2 turns with $RESET isolation & missing trace
        tc2 = TestCase(
            id="tc-2",
            dataset_version_id=dv.id,
            external_case_key="FG-11",
            title="Reset Isolation",
            lifecycle_status="ready",
        )
        db.add(tc2)
        tt2_1 = TestTurn(
            id="tt-2-1",
            test_case_id=tc2.id,
            turn_index=1,
            input_payload_json=json.dumps({"input": "Tìm bún chả Hà Nội"}),
        )
        tt2_2 = TestTurn(
            id="tt-2-2",
            test_case_id=tc2.id,
            turn_index=2,
            input_payload_json=json.dumps({"input": "Mình vừa hỏi món gì?"}),
            preconditions_json=json.dumps({"has_reset_marker": True, "raw": "$RESET"}),
        )
        db.add_all([tt2_1, tt2_2])
        ce2 = CaseExecution(
            id="ce-2",
            run_id=r.id,
            test_case_id=tc2.id,
            external_case_key="FG-11",
            session_id="sess-fg11-a",
            status="completed",
        )
        db.add(ce2)
        te2_1 = TurnExecution(
            id="te-2-1",
            run_id=r.id,
            case_execution_id=ce2.id,
            test_turn_id=tt2_1.id,
            turn_index=1,
            idempotency_key="ik-2-1",
            request_fingerprint="fp-2-1",
            status="completed",
            attempt_count=1,
            response_preview="Gợi ý Bún chả FoodGo 2 tại Hà Nội",
            parse_status="ok",
            http_status=200,
            latency_ms=100.0,
            trace_status="not_configured",
        )
        te2_2 = TurnExecution(
            id="te-2-2",
            run_id=r.id,
            case_execution_id=ce2.id,
            test_turn_id=tt2_2.id,
            turn_index=2,
            idempotency_key="ik-2-2",
            request_fingerprint="fp-2-2",
            status="completed",
            attempt_count=1,
            response_preview="Bạn chưa đề cập món ăn nào trong cuộc trò chuyện này.",
            parse_status="ok",
            http_status=200,
            latency_ms=90.0,
            trace_status="not_configured",
        )
        db.add_all([te2_1, te2_2])
        db.add_all(
            [
                TurnAttempt(
                    id="ta-2-1",
                    turn_execution_id=te2_1.id,
                    attempt_no=1,
                    request_correlation_id="rc-2-1",
                    session_id="sess-fg11-a",
                    outcome="completed",
                    http_status=200,
                    latency_ms=100.0,
                ),
                TurnAttempt(
                    id="ta-2-2",
                    turn_execution_id=te2_2.id,
                    attempt_no=1,
                    request_correlation_id="rc-2-2",
                    session_id="sess-fg11-b",
                    outcome="completed",
                    http_status=200,
                    latency_ms=90.0,
                ),
            ]
        )
        db.commit()

    client = TestClient(app)
    csrf = client.get("/api/v1/auth/csrf").json()["csrf_token"]
    lr = client.post(
        "/api/v1/auth/login",
        headers={"X-CSRF-Token": csrf, "Origin": "http://127.0.0.1:5178"},
        json={"username": "p5qa", "password": "P5Password!2026"},
    )
    assert lr.status_code == 200
    tok = client.cookies.get("vieval_csrf", csrf)
    hdrs = {"X-CSRF-Token": tok, "Origin": "http://127.0.0.1:5178"}
    return client, hdrs, sf


def test_phase5_evaluators_evaluate_run_idempotency_history_and_zero_replay(tmp_path: Path) -> None:
    client, hdrs, sf = _build_test_client(tmp_path)

    # 1. Templates & Profile CRUD + Dry-Test
    tpls = client.get("/api/v1/projects/p-p5/evaluators/templates")
    assert tpls.status_code == 200
    assert len(tpls.json()["templates"]) >= 5

    prof_cfg = {
        "judge_enabled": False,
        "criteria": [
            {
                "criterion_code": "non_empty",
                "evaluator_type": "regex",
                "scope": "turn",
                "requirement_level": "required",
                "config": {"pattern": r".{5,}"},
            },
            {
                "criterion_code": "reset_iso",
                "evaluator_type": "conversation_scope",
                "scope": "conversation",
                "requirement_level": "critical",
                "config": {"mode": "reset_isolation", "forbidden_after_reset": ["bún chả"]},
            },
            {
                "criterion_code": "judge_opt",
                "evaluator_type": "llm_judge",
                "scope": "turn",
                "requirement_level": "optional",
                "config": {"rubric": "Polite & helpful", "rubric_keywords": ["Quán Sen"]},
            },
        ],
    }
    cr = client.post(
        "/api/v1/projects/p-p5/evaluators",
        headers=hdrs,
        json={
            "name": "Hybrid P5 Profile",
            "description": "Det + Reset + Optional Judge",
            "config": prof_cfg,
        },
    )
    assert cr.status_code == 201, cr.text
    prof_id = cr.json()["id"]

    dt = client.post(
        "/api/v1/projects/p-p5/evaluators/dry-test",
        headers=hdrs,
        json={"config": prof_cfg, "bot_response": "Gợi ý Quán Sen"},
    )
    assert dt.status_code == 200
    assert dt.json()["zero_network_verified"] is True
    assert dt.json()["aggregate"]["verdict"] == "PASS"

    # 2. Evaluate Run (Judge OFF by default)
    ev1 = client.post(
        "/api/v1/runs/run-p5/evaluate",
        headers=hdrs,
        json={"evaluator_profile_id": prof_id, "judge_enabled": False, "execute_inline": True},
    )
    assert ev1.status_code == 202, ev1.text
    ev1_data = ev1.json()
    assert ev1_data["status"] == "completed"
    assert ev1_data["judge_enabled"] is False
    assert ev1_data["summary"]["pass_count"] == 2
    assert ev1_data["summary"]["pass_rate"] == 1.0
    assert ev1_data["summary"]["chatbot_replayed"] is False

    # 3. Idempotent re-call returns same job without duplicating
    ev1_dup = client.post(
        "/api/v1/runs/run-p5/evaluate",
        headers=hdrs,
        json={"evaluator_profile_id": prof_id, "judge_enabled": False, "execute_inline": True},
    )
    assert ev1_dup.status_code == 202
    assert ev1_dup.json()["idempotent_reused"] is True
    assert ev1_dup.json()["evaluation_job_id"] == ev1_data["evaluation_job_id"]

    # 4. Re-evaluate with Mock Judge ON (allowlisted provider + model) keeps history
    ev2 = client.post(
        "/api/v1/runs/run-p5/evaluate",
        headers=hdrs,
        json={
            "evaluator_profile_id": prof_id,
            "judge_enabled": True,
            "judge_provider_profile_id": "pp-p5",
            "judge_model_id": "gemini-2.5-flash",
            "force_re_evaluate": True,
            "execute_inline": True,
        },
    )
    assert ev2.status_code == 202, ev2.text
    assert ev2.json()["evaluation_attempt_no"] == 2
    assert ev2.json()["judge_enabled"] is True

    overview = client.get("/api/v1/runs/run-p5/evaluations").json()
    assert overview["has_evaluation"] is True
    assert len(overview["jobs"]) == 2
    assert overview["latest_job"]["evaluation_attempt_no"] == 2
    assert overview["case_results"]["ce-1"]["verdict"] == "PASS"
    assert overview["case_results"]["ce-2"]["verdict"] == "PASS"

    # 5. Verify ZERO chatbot replay: TurnAttempt count unchanged (still 3 total)
    with sf() as db:
        assert db.query(TurnAttempt).count() == 3
