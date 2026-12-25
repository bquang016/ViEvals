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


def test_ia501_03_case_scope_conv_judge_full_artifact_and_truncated_fail_closed(
    tmp_path: Path,
) -> None:
    """RA03 / IA501-03: case scope, conv judge frozen config, full artifact vs truncated."""
    from vieval_backend.models import ArtifactRef
    from vieval_core.artifacts import LocalFilesystemArtifactStore

    client, hdrs, sf = _build_test_client(tmp_path)

    # 1. Required case-scope criterion with wrong output MUST FAIL (never skipped for PASS)
    #    AND conversation-scope llm_judge MUST receive frozen judge config & evidence!
    cfg_scopes = {
        "profile_version": "2.1.0",
        "judge_enabled": True,
        "criteria": [
            {
                "criterion_code": "case_req_exact",
                "evaluator_type": "exact_match",
                "evaluator_version": "1.2.0",
                "scope": "case",
                "requirement_level": "required",
                "config": {"expected_value": "IMPOSSIBLE_EXACT_MATCH"},
            },
            {
                "criterion_code": "conv_llm_judge",
                "evaluator_type": "llm_judge",
                "evaluator_version": "1.3.0",
                "scope": "conversation",
                "requirement_level": "required",
                "config": {"rubric": "Must mention Hà Nội", "rubric_keywords": ["Hà Nội"]},
            },
        ],
    }
    res = client.post(
        "/api/v1/runs/run-p5/evaluate",
        headers=hdrs,
        json={
            "inline_config": cfg_scopes,
            "judge_enabled": True,
            "judge_provider_profile_id": "pp-p5",
            "judge_model_id": "gemini-2.5-flash",
            "execute_inline": True,
        },
    )
    assert res.status_code == 202, res.text
    ov = client.get("/api/v1/runs/run-p5/evaluations").json()
    # Both cases fail because required case_req_exact failed!
    assert ov["case_results"]["ce-1"]["verdict"] == "FAIL"
    assert ov["case_results"]["ce-2"]["verdict"] == "FAIL"
    assert ov["case_criteria_by_case"]["ce-1"][0]["criterion_code"] == "case_req_exact"
    assert ov["case_criteria_by_case"]["ce-1"][0]["verdict"] == "FAIL"
    assert ov["case_criteria_by_case"]["ce-1"][0]["evaluator_version"] == "1.2.0"
    # Conversation judge got frozen config & passed for ce-1 ("Hà Nội")!
    conv_ce1 = ov["conversation_criteria_by_case"]["ce-1"][0]
    assert conv_ce1["criterion_code"] == "conv_llm_judge"
    assert conv_ce1["verdict"] == "PASS"
    assert conv_ce1["evaluator_version"] == "1.3.0"
    assert conv_ce1["provenance"]["judge_model_id"] == "gemini-2.5-flash"

    # 2. Full authorized artifact overrides truncated preview: artifact has "forbidden" past preview
    art_store = LocalFilesystemArtifactStore(tmp_path / "artifacts")
    full_body = ("A" * 6000) + " SECRET_FORBIDDEN_TAIL"
    art_meta = art_store.write_bytes(
        project_id="p-p5",
        run_id="run-p5",
        artifact_id="art-full-te1",
        data=full_body.encode("utf-8"),
        content_type="text/plain",
    )
    with sf() as db:
        db.add(
            ArtifactRef(
                id="art-full-te1",
                project_id="p-p5",
                artifact_uri=art_meta.relative_uri,
                content_type=art_meta.content_type,
                byte_size=art_meta.byte_size,
                sha256=art_meta.sha256,
                created_by="u-p5",
            )
        )
        te1 = db.get(TurnExecution, "te-1")
        assert te1 is not None
        te1.response_preview = "A" * 200  # truncated preview without forbidden tail!
        te1.response_size_bytes = art_meta.byte_size
        te1.raw_response_artifact_id = "art-full-te1"
        # Also make te-2-1 truncated WITHOUT artifact -> must fail closed (NOT_EVALUATED)!
        te21 = db.get(TurnExecution, "te-2-1")
        assert te21 is not None
        te21.response_preview = "Short preview...[truncated]"
        te21.response_size_bytes = 5000
        te21.raw_response_artifact_id = None
        db.commit()

    neg_cfg = {
        "criteria": [
            {
                "criterion_code": "no_forbidden_tail",
                "evaluator_type": "contains",
                "scope": "turn",
                "requirement_level": "required",
                "config": {"keywords": ["SECRET_FORBIDDEN_TAIL"], "negate": True},
            }
        ]
    }
    res2 = client.post(
        "/api/v1/runs/run-p5/evaluate",
        headers=hdrs,
        json={"inline_config": neg_cfg, "force_re_evaluate": True, "execute_inline": True},
    )
    assert res2.status_code == 202, res2.text
    ov2 = client.get("/api/v1/runs/run-p5/evaluations").json()
    # te-1 read full artifact -> found SECRET_FORBIDDEN_TAIL -> FAIL!
    assert ov2["turn_results"]["te-1"]["verdict"] == "FAIL"
    assert (
        ov2["criteria_by_turn"]["te-1"][0]["provenance"]["response_source"]
        == "authorized_raw_artifact"
    )
    # te-2-1 truncated without artifact -> NOT_EVALUATED (never false PASS!)
    assert ov2["turn_results"]["te-2-1"]["verdict"] == "NOT_EVALUATED"
    assert ov2["criteria_by_turn"]["te-2-1"][0]["reason_code"] == "RESPONSE_EVIDENCE_TRUNCATED"


def test_ia501_04_judge_provider_governance_negative_cases_and_dry_test(tmp_path: Path) -> None:
    """RA04 / IA501-04: ineligible, empty catalog, selected_model_id bypass, unallowlisted."""
    from vieval_backend.evaluation_service import _resolve_judge_provider_status

    client, hdrs, sf = _build_test_client(tmp_path)

    with sf() as db:
        # Provider 1: empty catalog + selected_model_id set (must NOT bypass!)
        pp_empty = ProviderProfile(
            id="pp-empty",
            owner_id="u-p5",
            name="Empty Catalog Provider",
            provider_type="openai",
            is_enabled=True,
            selected_model_id="gpt-bypass",
            discovered_catalog_json="[]",
        )
        # Provider 2: model in catalog but judge_eligible=False + selected_model_id set
        pp_inelig = ProviderProfile(
            id="pp-inelig",
            owner_id="u-p5",
            name="Ineligible Model Provider",
            provider_type="openai",
            is_enabled=True,
            selected_model_id="text-embedding-3",
            discovered_catalog_json=json.dumps(
                [{"id": "text-embedding-3", "judge_eligible": False}]
            ),
        )
        # Provider 3: disabled provider with valid catalog
        pp_dis = ProviderProfile(
            id="pp-dis",
            owner_id="u-p5",
            name="Disabled Provider",
            provider_type="gemini",
            is_enabled=False,
            selected_model_id="gemini-2.5-flash",
            discovered_catalog_json=json.dumps(
                [{"id": "gemini-2.5-flash", "judge_eligible": True}]
            ),
        )
        # Provider 4: enabled + eligible, NOT in project allowlist
        pp_noallow = ProviderProfile(
            id="pp-noallow",
            owner_id="u-p5",
            name="Not Allowlisted Provider",
            provider_type="gemini",
            is_enabled=True,
            selected_model_id="gemini-2.5-flash",
            discovered_catalog_json=json.dumps(
                [{"id": "gemini-2.5-flash", "judge_eligible": True}]
            ),
        )
        db.add_all([pp_empty, pp_inelig, pp_dis, pp_noallow])
        db.add_all(
            [
                ProjectProviderAllowlist(
                    id="ppa-empty",
                    project_id="p-p5",
                    provider_profile_id="pp-empty",
                    allowed_model_ids_json="[]",
                    created_by="u-p5",
                ),
                ProjectProviderAllowlist(
                    id="ppa-inelig",
                    project_id="p-p5",
                    provider_profile_id="pp-inelig",
                    allowed_model_ids_json="[]",
                    created_by="u-p5",
                ),
                ProjectProviderAllowlist(
                    id="ppa-dis",
                    project_id="p-p5",
                    provider_profile_id="pp-dis",
                    allowed_model_ids_json="[]",
                    created_by="u-p5",
                ),
            ]
        )
        db.commit()

        # Negative checks
        ok1, m1, e1 = _resolve_judge_provider_status(
            db, project_id="p-p5", provider_profile_id="pp-empty", requested_model_id="gpt-bypass"
        )
        assert not ok1 and m1 is None and e1 == "JUDGE_CATALOG_EMPTY_OR_NO_ELIGIBLE_MODELS"

        ok2, m2, e2 = _resolve_judge_provider_status(
            db,
            project_id="p-p5",
            provider_profile_id="pp-inelig",
            requested_model_id="text-embedding-3",
        )
        assert not ok2 and m2 is None and e2 == "JUDGE_CATALOG_EMPTY_OR_NO_ELIGIBLE_MODELS"

        ok3, m3, e3 = _resolve_judge_provider_status(
            db,
            project_id="p-p5",
            provider_profile_id="pp-dis",
            requested_model_id="gemini-2.5-flash",
        )
        assert not ok3 and m3 is None and e3 == "JUDGE_PROVIDER_DISABLED_OR_MISSING"

        ok4, m4, e4 = _resolve_judge_provider_status(
            db,
            project_id="p-p5",
            provider_profile_id="pp-noallow",
            requested_model_id="gemini-2.5-flash",
        )
        assert not ok4 and m4 is None and e4 == "JUDGE_PROVIDER_NOT_ALLOWLISTED"

        # Unallowlisted model on allowlisted provider pp-p5
        pp5 = db.get(ProviderProfile, "pp-p5")
        assert pp5 is not None
        pp5.discovered_catalog_json = json.dumps(
            [
                {"id": "gemini-2.5-flash", "judge_eligible": True},
                {"id": "gemini-2.5-pro", "judge_eligible": True},
            ]
        )
        db.commit()
        ok5, m5, e5 = _resolve_judge_provider_status(
            db,
            project_id="p-p5",
            provider_profile_id="pp-p5",
            requested_model_id="gemini-2.5-pro",
        )
        assert not ok5 and m5 is None and e5 == "JUDGE_MODEL_NOT_ALLOWLISTED"

    # Dry-test MUST NOT assume provider available when provider is unallowlisted/empty!
    dt_bad = client.post(
        "/api/v1/projects/p-p5/evaluators/dry-test",
        headers=hdrs,
        json={
            "config": {
                "judge_enabled": True,
                "judge_provider_profile_id": "pp-empty",
                "judge_model_id": "gpt-bypass",
                "criteria": [
                    {
                        "criterion_code": "j1",
                        "evaluator_type": "llm_judge",
                        "scope": "turn",
                        "requirement_level": "required",
                        "config": {"rubric": "helpful"},
                    }
                ],
            },
            "bot_response": "Great answer here",
        },
    )
    assert dt_bad.status_code == 200, dt_bad.text
    dt_data = dt_bad.json()
    assert dt_data["judge_provider_available"] is False
    assert dt_data["judge_status_reason"] == "JUDGE_CATALOG_EMPTY_OR_NO_ELIGIBLE_MODELS"
    assert dt_data["aggregate"]["verdict"] == "NOT_EVALUATED"


def test_auto_evaluation_reconciles_explicit_run_once(tmp_path: Path) -> None:
    from sqlalchemy import select

    from vieval_backend.evaluation_service import (
        create_evaluator_profile,
        reconcile_evaluation_jobs,
    )
    from vieval_backend.models import EvaluationJob

    _, _, sf = _build_test_client(tmp_path)
    with sf() as db:
        dispatched: list[str] = []

        def dispatch(queue: str, payload: dict[str, str]) -> None:
            dispatched.append(payload["evaluation_job_id"])

        assert reconcile_evaluation_jobs(db, dispatch_fn=dispatch) == 0
        profile = create_evaluator_profile(
            db,
            project_id="p-p5",
            user_id="u-p5",
            name="Automatic test",
            description="",
            config={"criteria": []},
        )
        run = db.get(Run, "run-p5")
        snapshot = json.loads(run.config_snapshot_json)
        snapshot["policy"] = {"auto_evaluate": True}
        snapshot["evaluator_profile_refs"] = [profile.id]
        run.config_snapshot_json = json.dumps(snapshot)
        db.commit()
        assert reconcile_evaluation_jobs(db, dispatch_fn=dispatch) == 1
        first_job = db.scalar(select(EvaluationJob).where(EvaluationJob.run_id == run.id))
        assert first_job is not None and first_job.evaluator_profile_id == profile.id
        assert dispatched == [first_job.id]
        reconcile_evaluation_jobs(db, dispatch_fn=dispatch)
        assert list(db.scalars(select(EvaluationJob.id).where(EvaluationJob.run_id == run.id))) == [
            first_job.id
        ]


def test_ia501_05_terminal_run_guard_lease_fencing_and_reconciler_retries(tmp_path: Path) -> None:
    """RA05 / IA501-05: non-terminal run rejected, lease epoch fencing, bounded retries."""
    from datetime import UTC, datetime, timedelta

    from vieval_backend.evaluation_service import (
        create_evaluation_job,
        execute_evaluation_job_sync,
        reconcile_evaluation_jobs,
    )
    from vieval_backend.models import EvaluationJob

    client, hdrs, sf = _build_test_client(tmp_path)

    # 1. Non-terminal run cannot be evaluated (409 RUN_NOT_TERMINAL)
    with sf() as db:
        run_live = Run(
            id="run-running",
            project_id="p-p5",
            dataset_version_id="dv-p5",
            target_version_id="tv-p5",
            name="Still Running",
            run_mode="mock",
            status="running",
            config_snapshot_json="{}",
            snapshot_hash="sh-run",
            created_by="u-p5",
        )
        db.add(run_live)
        db.commit()

    r_nonterm = client.post(
        "/api/v1/runs/run-running/evaluate",
        headers=hdrs,
        json={"inline_config": {"criteria": []}},
    )
    assert r_nonterm.status_code == 409
    assert r_nonterm.json()["error"]["code"] == "RUN_NOT_TERMINAL"

    # 2. Reconciler increments lease_epoch on stale lease reclaim & bounds retries
    with sf() as db:
        job, _ = create_evaluation_job(
            db,
            run_id="run-p5",
            user_id="u-p5",
            inline_config={
                "criteria": [
                    {
                        "criterion_code": "c1",
                        "evaluator_type": "regex",
                        "config": {"pattern": ".+"},
                    }
                ]
            },
        )
        # Simulate worker 1 holding an expired lease at epoch=1, attempt=1
        job.status = "running"
        job.lease_owner = "stale-worker-1"
        job.lease_epoch = 1
        job.attempt_count = 1
        job.lease_expires_at = datetime.now(UTC) - timedelta(seconds=30)
        db.commit()

        dispatched: list[str] = []
        rec_cnt = reconcile_evaluation_jobs(
            db,
            dispatch_fn=lambda q, p: dispatched.append(p["evaluation_job_id"]),
            max_attempts=3,
        )
        assert rec_cnt == 1 and dispatched == [job.id]
        db.refresh(job)
        # Lease epoch MUST have incremented from 1 -> 2 to fence stale-worker-1!
        assert job.status == "queued"
        assert job.lease_epoch == 2
        assert job.lease_owner is None

        # Simulate retry exhaustion: attempt_count == max_attempts with expired lease -> failed!
        job.status = "running"
        job.lease_owner = "stale-worker-3"
        job.attempt_count = 3
        job.lease_expires_at = datetime.now(UTC) - timedelta(seconds=30)
        db.commit()

        rec_cnt2 = reconcile_evaluation_jobs(
            db,
            dispatch_fn=lambda q, p: dispatched.append(p["evaluation_job_id"]),
            max_attempts=3,
        )
        assert rec_cnt2 == 0
        db.refresh(job)
        assert job.status == "failed"
        assert job.error_code == "EVALUATION_MAX_RETRIES_EXHAUSTED"
        assert job.lease_epoch == 3

        # Subsequent execute_evaluation_job_sync sees already_terminal
        res_term = execute_evaluation_job_sync(db, evaluation_job_id=job.id, worker_id="w4")
        assert res_term["status"] == "already_terminal"
        assert db.get(EvaluationJob, job.id).status == "failed"  # type: ignore[union-attr]


def test_ia502_02_frozen_judge_model_no_silent_switch_and_idempotency(tmp_path: Path) -> None:
    """HAC02 / IA502-02: frozen model A vs default switch B, creation denied stays denied, hash."""
    from vieval_backend.evaluation_service import (
        _resolve_judge_provider_status,
        create_evaluation_job,
        execute_evaluation_job_sync,
    )
    from vieval_backend.models import EvaluationResult

    _client, _hdrs, sf = _build_test_client(tmp_path)
    judge_cfg = {
        "judge_enabled": True,
        "criteria": [
            {
                "criterion_code": "j_helpful",
                "evaluator_type": "llm_judge",
                "scope": "turn",
                "requirement_level": "required",
                "config": {"rubric": "Helpful", "rubric_keywords": ["Quán Sen"]},
            }
        ],
    }

    with sf() as db:
        # Provider has BOTH model-A (selected default) and model-B discovered & allowlisted
        pp = db.get(ProviderProfile, "pp-p5")
        allow = db.get(ProjectProviderAllowlist, "ppa-p5")
        assert pp is not None and allow is not None
        pp.selected_model_id = "model-A"
        pp.discovered_catalog_json = json.dumps(
            [
                {"id": "model-A", "judge_eligible": True},
                {"id": "model-B", "judge_eligible": True},
            ]
        )
        allow.allowed_model_ids_json = json.dumps(["model-A", "model-B"])
        db.commit()

        # 1. Enqueue with default model (model-A) — judge_model_id=None
        j1, reused1 = create_evaluation_job(
            db,
            run_id="run-p5",
            user_id="u-p5",
            inline_config=judge_cfg,
            judge_enabled=True,
            judge_provider_profile_id="pp-p5",
            judge_model_id=None,
        )
        assert not reused1 and j1.judge_model_id == "model-A"

        # Change provider default selected_model_id to model-B BEFORE worker runs j1!
        pp.selected_model_id = "model-B"
        pp.state_generation += 1
        db.commit()

        # Execute j1 -> MUST use frozen model-A (NEVER silent switch to model-B!)
        r1 = execute_evaluation_job_sync(db, evaluation_job_id=j1.id, worker_id="w-h02-1")
        assert r1["status"] == "completed"
        assert r1["summary"]["judge_model_id"] == "model-A"
        assert r1["summary"]["frozen_resolved_model_id"] == "model-A"

        # 2. Enqueue again with same inline_config (judge_model_id=None) now that default is model-B
        #    MUST NOT reuse j1 because effective model & state_generation changed!
        j2, reused2 = create_evaluation_job(
            db,
            run_id="run-p5",
            user_id="u-p5",
            inline_config=judge_cfg,
            judge_enabled=True,
            judge_provider_profile_id="pp-p5",
            judge_model_id=None,
        )
        assert not reused2 and j2.id != j1.id and j2.judge_model_id == "model-B"

        # Revoke model-B BEFORE executing j2 -> fail-closed NOT_EVALUATED (not model-A!)
        allow.allowed_model_ids_json = json.dumps(["model-A"])
        db.commit()
        r2 = execute_evaluation_job_sync(db, evaluation_job_id=j2.id, worker_id="w-h02-2")
        assert r2["status"] == "completed"
        assert r2["summary"]["judge_model_id"] is None
        assert r2["summary"]["judge_authz_error"] == "JUDGE_MODEL_NOT_ALLOWLISTED"
        assert r2["summary"]["not_evaluated_count"] == 2 and r2["summary"]["pass_count"] == 0

        # 3. Creation authz denied (empty catalog) -> later catalog restored -> MUST stay denied!
        pp.discovered_catalog_json = "[]"
        db.commit()
        j3, _ = create_evaluation_job(
            db,
            run_id="run-p5",
            user_id="u-p5",
            inline_config=judge_cfg,
            judge_enabled=True,
            judge_provider_profile_id="pp-p5",
            judge_model_id="model-A",
            force_re_evaluate=True,
        )
        # Restore catalog before worker runs j3
        pp.discovered_catalog_json = json.dumps([{"id": "model-A", "judge_eligible": True}])
        db.commit()
        r3 = execute_evaluation_job_sync(db, evaluation_job_id=j3.id, worker_id="w-h02-3")
        assert r3["status"] == "completed"
        assert r3["summary"]["creation_authz_ok"] is False
        assert r3["summary"]["judge_model_id"] is None
        assert r3["summary"]["not_evaluated_count"] == 2 and r3["summary"]["pass_count"] == 0
        j3_rows = (
            db.query(EvaluationResult).filter(EvaluationResult.evaluation_job_id == j3.id).all()
        )
        assert len(j3_rows) > 0

        # 4. Malformed allowlist JSON (object instead of list) -> fail-closed
        allow.allowed_model_ids_json = json.dumps({"bad": "dict"})
        db.commit()
        ok_mal, mod_mal, err_mal = _resolve_judge_provider_status(
            db, project_id="p-p5", provider_profile_id="pp-p5", requested_model_id="model-A"
        )
        assert not ok_mal and mod_mal is None and err_mal == "JUDGE_ALLOWLIST_MALFORMED"


def test_ia502_03_commit_time_drift_and_expired_lease_exception_fencing(tmp_path: Path) -> None:
    """HAC03 / IA502-03: commit-time evidence drift rejected; expired worker cannot write failed."""
    from datetime import UTC, datetime, timedelta

    from vieval_backend.evaluation_service import create_evaluation_job, execute_evaluation_job_sync
    from vieval_backend.models import EvaluationJob, EvaluationResult

    _client, _hdrs, sf = _build_test_client(tmp_path)
    det_cfg = {
        "criteria": [
            {"criterion_code": "c1", "evaluator_type": "regex", "config": {"pattern": ".+"}}
        ]
    }

    # 1. Evidence drift AFTER evaluation read and BEFORE commit -> MUST NOT persist results!
    with sf() as db:
        j_drift, _ = create_evaluation_job(
            db, run_id="run-p5", user_id="u-p5", inline_config=det_cfg
        )
        drift_id = j_drift.id

    def _inject_trace_drift() -> None:
        with sf() as db2:
            tr = db2.get(TurnTraceEvidence, "tr-1")
            assert tr is not None
            tr.is_current = False
            db2.add(
                TurnTraceEvidence(
                    id="tr-1-v2",
                    run_id="run-p5",
                    case_execution_id="ce-1",
                    turn_execution_id="te-1",
                    collection_attempt_no=2,
                    is_current=True,
                    status="collected",
                    provenance="offline_import",
                    normalized_evidence_json=json.dumps({"last_turn_tools": ["new_tool"]}),
                    normalized_sha256="new-sha-v2",
                )
            )
            db2.commit()

    with sf() as db:
        res_drift = execute_evaluation_job_sync(
            db,
            evaluation_job_id=drift_id,
            worker_id="w-drift",
            _before_commit_hook=_inject_trace_drift,
        )
        assert res_drift["status"] == "evidence_snapshot_drift", res_drift
        j_after = db.get(EvaluationJob, drift_id)
        assert j_after is not None and j_after.status == "failed"
        assert j_after.error_code == "EVIDENCE_SNAPSHOT_DRIFT"
        assert (
            db.query(EvaluationResult)
            .filter(EvaluationResult.evaluation_job_id == drift_id)
            .count()
            == 0
        )

        # Re-evaluating with the new evidence succeeds cleanly with a new config_hash!
        j_fresh, reused_f = create_evaluation_job(
            db, run_id="run-p5", user_id="u-p5", inline_config=det_cfg
        )
        assert not reused_f and j_fresh.id != drift_id
        res_fresh = execute_evaluation_job_sync(db, evaluation_job_id=j_fresh.id, worker_id="w-ok")
        assert res_fresh["status"] == "completed"

    # 2. Expired worker encounters exception -> MUST NOT overwrite job status to failed!
    with sf() as db:
        j_exp, _ = create_evaluation_job(
            db, run_id="run-p5", user_id="u-p5", inline_config=det_cfg, force_re_evaluate=True
        )
        exp_id = j_exp.id

    def _expire_lease_and_raise() -> None:
        with sf() as db2:
            je = db2.get(EvaluationJob, exp_id)
            assert je is not None
            je.lease_expires_at = datetime.now(UTC) - timedelta(seconds=10)
            db2.commit()
        raise RuntimeError("Simulated crash after lease expired")

    with sf() as db:
        res_exp = execute_evaluation_job_sync(
            db,
            evaluation_job_id=exp_id,
            worker_id="w-expired",
            _before_commit_hook=_expire_lease_and_raise,
        )
        assert res_exp["status"] == "stale_lease_error_ignored", res_exp
        je_after = db.get(EvaluationJob, exp_id)
        # Status MUST remain 'running' (ready for reconciler), NOT overwritten to 'failed'!
        assert je_after is not None and je_after.status == "running"
        assert je_after.error_code is None


def test_p51_live_judge_opt_in_negative_gates_and_mock_transport_budget_cap(tmp_path: Path) -> None:
    """P51-AC02/AC03: default lock, fee ack, max_requests, origin, secret, and budget stop."""
    import httpx

    from vieval_backend.evaluation_service import create_evaluation_job, execute_evaluation_job_sync
    from vieval_core.secrets import AesGcmSecretStore

    client, hdrs, sf = _build_test_client(tmp_path)
    master_key = base64.b64encode(os.urandom(32)).decode("ascii")
    sec_store = AesGcmSecretStore(active_key_b64=master_key)
    enc = sec_store.encrypt_secret("sk-synthetic-live-judge-test-key", aad="provider:pp-live")

    with sf() as db:
        pp_live = ProviderProfile(
            id="pp-live",
            owner_id="u-p5",
            name="Authorized Gateway Judge",
            provider_type="openai_compatible",
            base_url="http://127.0.0.1:8199/v1",
            is_enabled=True,
            secret_source="encrypted_db",
            ciphertext_b64=enc.ciphertext_b64,
            nonce_b64=enc.nonce_b64,
            key_version=enc.key_version,
            aad="provider:pp-live",
            masked_key_preview=enc.masked_preview,
            selected_model_id="gemini-3.5-flash",
            discovered_catalog_json=json.dumps(
                [{"id": "gemini-3.5-flash", "judge_eligible": True}]
            ),
        )
        db.add(pp_live)
        db.add(
            ProjectProviderAllowlist(
                id="ppa-live",
                project_id="p-p5",
                provider_profile_id="pp-live",
                allowed_model_ids_json=json.dumps(["gemini-3.5-flash"]),
                created_by="u-p5",
            )
        )
        db.commit()

    live_cfg = {
        "criteria": [
            {
                "criterion_code": "live_rubric",
                "evaluator_type": "llm_judge",
                "scope": "turn",
                "requirement_level": "required",
                "config": {"rubric": "Check Vietnamese accuracy and politeness"},
            }
        ]
    }

    # 1. Default policy (allow_limited_live_judge=False) -> 403 LIVE_JUDGE_DISABLED_BY_POLICY
    r_locked = client.post(
        "/api/v1/runs/run-p5/evaluate",
        headers=hdrs,
        json={
            "inline_config": live_cfg,
            "judge_enabled": True,
            "judge_mode": "live",
            "judge_provider_profile_id": "pp-live",
            "judge_model_id": "gemini-3.5-flash",
            "fee_warning_acknowledged": True,
            "max_judge_requests": 2,
        },
    )
    assert r_locked.status_code == 403
    assert r_locked.json()["error"]["code"] == "LIVE_JUDGE_DISABLED_BY_POLICY"

    # 2. Service-level negative gates with allow_limited_live_judge=True
    live_settings = Settings(
        database_url=f"sqlite+pysqlite:///{tmp_path / 'p5_api.db'}",
        master_key=master_key,
        artifact_root=str(tmp_path / "artifacts"),
        allow_limited_live_judge=True,
        allowed_local_origins="http://127.0.0.1:8199",
        live_judge_allowed_origins="http://127.0.0.1:8199",
    )
    from vieval_backend.errors import AppError

    with sf() as db:
        # Missing fee ack -> LIVE_JUDGE_FEE_ACK_REQUIRED
        try:
            create_evaluation_job(
                db,
                run_id="run-p5",
                user_id="u-p5",
                inline_config=live_cfg,
                judge_mode="live",
                judge_provider_profile_id="pp-live",
                judge_model_id="gemini-3.5-flash",
                fee_warning_acknowledged=False,
                max_judge_requests=2,
                settings=live_settings,
                secret_store=sec_store,
            )
            raise AssertionError("Expected LIVE_JUDGE_FEE_ACK_REQUIRED")
        except AppError as exc:
            assert exc.code == "LIVE_JUDGE_FEE_ACK_REQUIRED"

        # An optional UI limit becomes an internal cap based on the frozen run size.
        auto_job, _ = create_evaluation_job(
            db,
            run_id="run-p5",
            user_id="u-p5",
            inline_config=live_cfg,
            judge_mode="live",
            judge_provider_profile_id="pp-live",
            judge_model_id="gemini-3.5-flash",
            fee_warning_acknowledged=True,
            max_judge_requests=None,
            settings=live_settings,
            secret_store=sec_store,
        )
        assert json.loads(auto_job.frozen_config_json)["judge_budget"]["max_judge_requests"] == 3

        # Disallowed origin -> LIVE_JUDGE_ORIGIN_NOT_ALLOWED
        bad_origin_settings = Settings(
            database_url=live_settings.database_url,
            master_key=master_key,
            allow_limited_live_judge=True,
            live_judge_allowed_origins="https://other-origin.example.local",
        )
        try:
            create_evaluation_job(
                db,
                run_id="run-p5",
                user_id="u-p5",
                inline_config=live_cfg,
                judge_mode="live",
                judge_provider_profile_id="pp-live",
                judge_model_id="gemini-3.5-flash",
                fee_warning_acknowledged=True,
                max_judge_requests=2,
                settings=bad_origin_settings,
                secret_store=sec_store,
            )
            raise AssertionError("Expected LIVE_JUDGE_ORIGIN_NOT_ALLOWED")
        except AppError as exc:
            assert exc.code == "LIVE_JUDGE_ORIGIN_NOT_ALLOWED"

        # 3. Valid opt-in with max_judge_requests=2 across 3 turns -> 2 live calls, 3rd stopped!
        j_live, _ = create_evaluation_job(
            db,
            run_id="run-p5",
            user_id="u-p5",
            inline_config=live_cfg,
            judge_mode="live",
            judge_provider_profile_id="pp-live",
            judge_model_id="gemini-3.5-flash",
            fee_warning_acknowledged=True,
            max_judge_requests=2,
            max_output_tokens=256,
            settings=live_settings,
            secret_store=sec_store,
        )

        call_count = 0

        def _mock_live_handler(request: httpx.Request) -> httpx.Response:
            nonlocal call_count
            call_count += 1
            assert request.headers.get("Authorization") == "Bearer sk-synthetic-live-judge-test-key"
            return httpx.Response(
                200,
                json={
                    "model": "gemini-3.5-flash",
                    "choices": [
                        {
                            "message": {
                                "role": "assistant",
                                "content": json.dumps(
                                    {
                                        "verdict": "PASS",
                                        "score": 0.92,
                                        "reason": "Structured live judge verified.",
                                        "rule_refs": ["EV10"],
                                        "evidence": [{"quote": "Quán Sen"}],
                                    }
                                ),
                            }
                        }
                    ],
                    "usage": {"prompt_tokens": 120, "completion_tokens": 45, "total_tokens": 165},
                },
            )

        mock_client = httpx.AsyncClient(transport=httpx.MockTransport(_mock_live_handler))
        res_live = execute_evaluation_job_sync(
            db,
            evaluation_job_id=j_live.id,
            worker_id="w-live-test",
            settings=live_settings,
            secret_store=sec_store,
            _live_judge_client_override=mock_client,
        )
        assert res_live["status"] == "completed", res_live
        assert call_count == 2, f"Hard cap max_judge_requests=2 violated: {call_count}"
        summary = res_live["summary"]
        assert summary["judge_mode"] == "live_authorized"
        assert summary["live_judge_usage"]["requests_used"] == 2
        assert summary["live_judge_usage"]["budget_stopped"] is True
        assert summary["live_judge_usage"]["stop_reason"] == "JUDGE_BUDGET_CAP_REACHED"
        assert summary["live_judge_usage"]["total_tokens"] == 330
        assert summary["live_judge_usage"]["cost_classification"] == "unknown"
        # Case 1 PASS; Case 2 turn 1 PASS, turn 2 stopped -> NOT_EVALUATED!
        assert summary["pass_count"] == 1 and summary["not_evaluated_count"] == 1


def test_p51_uat_hotfix_provider_discovery_policy_and_error_differentiation(
    tmp_path: Path,
) -> None:
    """HA01/HA02: UI model discovery respects exact live_judge_allowed_origins when opted in,
    remains fail-closed by default and for disallowed origins/SSRF, and differentiates errors."""
    import pytest

    from vieval_backend.config import Settings
    from vieval_backend.routers.providers import (
        _build_provider_network_policy,
        _refine_policy_blocked_error,
    )
    from vieval_core.network_guard import NetworkPolicyError, validate_destination

    # 1. Default ($0 local-first) -> live_judge_allowed_origins NOT included
    s_default = Settings(
        allow_external_cloud=False,
        allow_limited_live_judge=False,
        live_judge_allowed_origins="https://blue-llm.up.railway.app",
    )
    pol_default = _build_provider_network_policy(s_default)
    assert pol_default.allow_external_cloud is False
    assert "https://blue-llm.up.railway.app" not in pol_default.normalized_allowed_origins()
    with pytest.raises(NetworkPolicyError) as exc_def:
        validate_destination(
            "https://blue-llm.up.railway.app/v1/models",
            policy=pol_default,
            resolver=lambda _h, _p: ["104.26.10.233"],
        )
    code_def, _msg_def = _refine_policy_blocked_error(
        settings=s_default,
        error_code="PROVIDER_POLICY_BLOCKED",
        error_message=str(exc_def.value),
    )
    assert code_def == "LIVE_JUDGE_OPT_IN_REQUIRED"

    # 2. Narrow Live Judge opt-in -> exact origin allowed, other origins & metadata blocked
    s_opt_in = Settings(
        allow_external_cloud=False,
        allow_limited_live_judge=True,
        live_judge_allowed_origins="https://blue-llm.up.railway.app",
        allowed_local_origins="http://127.0.0.1:7860",
    )
    pol_opt = _build_provider_network_policy(s_opt_in)
    assert pol_opt.allow_external_cloud is False
    dest_ok = validate_destination(
        "https://blue-llm.up.railway.app/v1/models",
        policy=pol_opt,
        resolver=lambda _h, _p: ["104.26.10.233"],
    )
    assert dest_ok.origin == "https://blue-llm.up.railway.app"

    # Disallowed external origin -> PROVIDER_ORIGIN_NOT_ALLOWED
    with pytest.raises(NetworkPolicyError) as exc_other:
        validate_destination(
            "https://api.openai.com/v1/models",
            policy=pol_opt,
            resolver=lambda _h, _p: ["104.18.7.192"],
        )
    code_other, _msg_other = _refine_policy_blocked_error(
        settings=s_opt_in,
        error_code="PROVIDER_POLICY_BLOCKED",
        error_message=str(exc_other.value),
    )
    assert code_other == "PROVIDER_ORIGIN_NOT_ALLOWED"

    # SSRF / Cloud metadata -> still strictly PROVIDER_POLICY_BLOCKED (never rewritten)
    with pytest.raises(NetworkPolicyError) as exc_ssrf:
        validate_destination(
            "http://169.254.169.254/latest/meta-data",
            policy=pol_opt,
            resolver=lambda _h, _p: ["169.254.169.254"],
        )
    code_ssrf, _msg_ssrf = _refine_policy_blocked_error(
        settings=s_opt_in,
        error_code="PROVIDER_POLICY_BLOCKED",
        error_message=str(exc_ssrf.value),
    )
    assert code_ssrf == "PROVIDER_POLICY_BLOCKED"

    # 3. API end-to-end negative test via /models/refresh (default OFF -> opt-in required)
    client, hdrs, _sf = _build_test_client(tmp_path)
    create_resp = client.post(
        "/api/v1/providers",
        headers=hdrs,
        json={
            "name": "External Gateway Test",
            "provider_type": "openai_compatible",
            "base_url": "https://disallowed-gateway.example/v1",
            "secret_source": "none",
            "data_classification": "external_restricted",
        },
    )
    assert create_resp.status_code == 201, create_resp.text
    prov_id = create_resp.json()["id"]
    # Stub DNS inside provider_adapters/network_guard? Real DNS for .example fails or blocks;
    # set allow_limited_live_judge=True on app settings and verify disallowed origin returns
    # policy_blocked without leaking secrets.
    client.app.state.settings = s_opt_in  # type: ignore[union-attr]
    # Also test localhost origin not in allowlist (resolves immediately without external DNS)
    create_local = client.post(
        "/api/v1/providers",
        headers=hdrs,
        json={
            "name": "Unallowlisted Local Port",
            "provider_type": "openai_compatible",
            "base_url": "http://127.0.0.1:19999/v1",
            "secret_source": "none",
            "data_classification": "external_restricted",
        },
    )
    assert create_local.status_code == 201
    local_id = create_local.json()["id"]
    ref_resp = client.post(f"/api/v1/providers/{local_id}/models/refresh", headers=hdrs)
    assert ref_resp.status_code == 200
    body = ref_resp.json()
    assert body["status"] == "policy_blocked"
    assert body["error_code"] == "PROVIDER_ORIGIN_NOT_ALLOWED"
    assert body["is_stale"] is True
    assert prov_id != local_id
