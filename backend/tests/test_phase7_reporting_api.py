"""Phase 7 Reporting Dashboard, Dynamic Field Discovery, Export & Blind Guard API tests."""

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
    HumanReview,
    Project,
    ReviewQueue,
    ReviewQueueItem,
    Run,
    TestCase,
    TestTurn,
    TurnExecution,
    TurnTraceEvidence,
)
from vieval_core.reporting import MENTOR_13_HEADERS


@pytest.fixture()
def report_client(test_settings: Settings, tmp_path: Path):
    """TestClient with 10 MiB artifact limit so real .xlsx exports succeed."""
    cfg = test_settings.model_copy(
        update={
            "artifact_max_bytes": 10 * 1024 * 1024,
            "artifact_root": str(tmp_path / "p7_artifacts"),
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
    csrf = resp.json()["csrf_token"]
    return {"Origin": TEST_ORIGIN, "X-CSRF-Token": csrf}


def _seed_project_and_run(
    client: TestClient,
    *,
    user_id: str,
    run_name: str = "FoodGo OJT Run",
    with_pending_blind: bool = False,
    with_extra_trace_field: bool = True,
) -> dict[str, str]:
    sf = client.app.state.session_factory  # type: ignore[attr-defined]
    with sf() as db:
        proj = Project(
            owner_id=user_id,
            name="FoodGo QA",
            slug=f"foodgo-{run_name.lower().replace(' ', '-')}-{with_pending_blind}",
            description="OJT Chatbot",
        )
        db.add(proj)
        db.flush()

        ds = Dataset(project_id=proj.id, name="FoodGo Dataset", created_by=user_id)
        db.add(ds)
        db.flush()

        dsv = DatasetVersion(
            dataset_id=ds.id,
            version_number=1,
            status="published",
            is_immutable=True,
            created_by=user_id,
        )
        db.add(dsv)
        db.flush()

        tc1 = TestCase(
            dataset_version_id=dsv.id,
            external_case_key="FG-001",
            title="Dat bun bo Hue",
            business_domain="DatMon",
            variables_json=json.dumps(
                {
                    "user_id": "u_fg_001",
                    "section_name": "DatMon",
                    "custom_precond": "Da dang nhap",
                    "sheet_name": "OJT_Sheet",
                }
            ),
        )
        tc2 = TestCase(
            dataset_version_id=dsv.id,
            external_case_key="FG-002",
            title="Hoi phi ship",
            business_domain="GiaoHang",
            variables_json=json.dumps(
                {
                    "user_id": "u_fg_002",
                    "section_name": "GiaoHang",
                    "custom_precond": "Khach moi",
                    "sheet_name": "OJT_Sheet",
                }
            ),
        )
        db.add_all([tc1, tc2])
        db.flush()

        tt1 = TestTurn(
            test_case_id=tc1.id,
            turn_index=1,
            input_payload_json=json.dumps({"text": "Cho toi dat 2 phan bun bo Hue"}),
            expected_behavior="Xac nhan mon an",
        )
        tt2 = TestTurn(
            test_case_id=tc2.id,
            turn_index=1,
            input_payload_json=json.dumps({"text": "Phi giao hang bao nhieu?"}),
            expected_behavior="Bao phi giao hang 15k",
        )
        db.add_all([tt1, tt2])
        db.flush()

        run = Run(
            project_id=proj.id,
            name=run_name,
            run_mode="mock",
            status="completed",
            dataset_version_id=dsv.id,
            config_snapshot_json="{}",
            snapshot_hash=hashlib.sha256(run_name.encode()).hexdigest(),
            total_cases=2,
            total_turns=2,
            completed_cases=2,
            completed_turns=2,
            created_by=user_id,
        )
        db.add(run)
        db.flush()

        ce1 = CaseExecution(
            run_id=run.id,
            test_case_id=tc1.id,
            external_case_key="FG-001",
            conversation_key="FG-001",
            session_id=f"sess-1-{run.id}",
            status="completed",
        )
        ce2 = CaseExecution(
            run_id=run.id,
            test_case_id=tc2.id,
            external_case_key="FG-002",
            conversation_key="FG-002",
            session_id=f"sess-2-{run.id}",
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
            idempotency_key=f"idem-1-{run.id}",
            request_fingerprint="fp1",
            resolved_input_json=json.dumps({"text": "Cho toi dat 2 phan bun bo Hue"}),
            response_preview="Da ghi nhan 2 phan bun bo Hue a!",
            latency_ms=145.0,
            parse_status="ok",
            cost_classification="synthetic_zero",
            trace_status="collected",
        )
        te2 = TurnExecution(
            run_id=run.id,
            case_execution_id=ce2.id,
            test_turn_id=tt2.id,
            turn_index=1,
            status="completed",
            idempotency_key=f"idem-2-{run.id}",
            request_fingerprint="fp2",
            resolved_input_json=json.dumps({"text": "Phi giao hang bao nhieu?"}),
            response_preview="=HYPERLINK(\"http://evil\") Phi giao hang 15.000d",
            latency_ms=320.0,
            parse_status="ok",
            cost_classification="unknown",
            trace_status="missing",
        )
        db.add_all([te1, te2])
        db.flush()

        trace_payload = {"intent": "order_food", "model_name": "gpt-4o-mini"}
        if with_extra_trace_field:
            trace_payload["custom_branch_code"] = "HN-01"
        tr1 = TurnTraceEvidence(
            run_id=run.id,
            case_execution_id=ce1.id,
            turn_execution_id=te1.id,
            collection_attempt_no=1,
            is_current=True,
            status="collected",
            provenance="live_langflow",
            matched_trace_id="ext-trace-fg-001",
            normalized_evidence_json=json.dumps(trace_payload),
        )
        db.add(tr1)

        ej = EvaluationJob(
            project_id=proj.id,
            run_id=run.id,
            evaluation_attempt_no=1,
            is_current=True,
            status="completed",
            config_hash="a" * 64,
            created_by=user_id,
        )
        db.add(ej)
        db.flush()

        er1 = EvaluationResult(
            evaluation_job_id=ej.id,
            run_id=run.id,
            case_execution_id=ce1.id,
            turn_execution_id=te1.id,
            scope="turn",
            criterion_code="overall_hybrid",
            evaluator_kind="hybrid",
            verdict="PASS",
            numeric_score=0.95,
            reason="Bot tra loi dung mon an",
        )
        er2 = EvaluationResult(
            evaluation_job_id=ej.id,
            run_id=run.id,
            case_execution_id=ce2.id,
            turn_execution_id=te2.id,
            scope="turn",
            criterion_code="overall_hybrid",
            evaluator_kind="hybrid",
            verdict="FAIL",
            numeric_score=0.1,
            reason="SECRET_AI_FAIL_REASON_DO_NOT_LEAK",
        )
        db.add_all([er1, er2])

        rq = ReviewQueue(
            project_id=proj.id,
            run_id=run.id,
            name="QC Queue",
            sampling_seed="seed-1",
            created_by=user_id,
        )
        db.add(rq)
        db.flush()

        rqi1 = ReviewQueueItem(
            queue_id=rq.id,
            project_id=proj.id,
            run_id=run.id,
            case_execution_id=ce1.id,
            case_key="FG-001",
            conversation_key="FG-001",
            review_status="submitted",
        )
        db.add(rqi1)
        db.flush()

        hr1 = HumanReview(
            queue_item_id=rqi1.id,
            project_id=proj.id,
            run_id=run.id,
            case_execution_id=ce1.id,
            reviewer_user_id=user_id,
            reviewer_name="Lan QC",
            review_kind="qc_final",
            is_original_blind=False,
            human_verdict="PASS",
            reason="QC xac nhan dat chuan",
        )
        db.add(hr1)

        if with_pending_blind:
            rqi2 = ReviewQueueItem(
                queue_id=rq.id,
                project_id=proj.id,
                run_id=run.id,
                case_execution_id=ce2.id,
                case_key="FG-002",
                conversation_key="FG-002",
                review_status="pending",
            )
            db.add(rqi2)

        db.commit()
        return {"project_id": proj.id, "run_id": run.id}


def test_reporting_dashboard_discovery_templates_export_and_reuse(
    report_client: TestClient,
) -> None:
    user = seed_user(
        report_client,
        username="p7user",
        email="p7@example.com",
        password="Password123!",
    )
    headers = _login(report_client, "p7user", "Password123!")
    seeded = _seed_project_and_run(report_client, user_id=user.id, with_pending_blind=False)
    proj_id = seeded["project_id"]
    run_id = seeded["run_id"]

    # 1. Dashboard report metrics
    rep = report_client.get(f"/api/v1/runs/{run_id}/report")
    assert rep.status_code == 200, rep.text
    body = rep.json()
    assert body["metrics"]["total_items"] == 2
    assert body["metrics"]["evaluated_count"] == 2
    assert body["metrics"]["pass_count"] == 1
    assert body["metrics"]["trace_coverage"]["collected"] == 1
    assert body["metrics"]["trace_coverage"]["missing"] == 1
    assert body["metrics"]["cost_and_tokens"]["cost_usd"]["status"] == "partial"

    # 2. Dynamic Field Discovery (R11-R12)
    disc = report_client.get(f"/api/v1/runs/{run_id}/report/discover-fields")
    assert disc.status_code == 200, disc.text
    disc_paths = {f["path"] for f in disc.json()["fields"]}
    assert "trace.extracted.custom_branch_code" in disc_paths

    # 3. Export Mentor 13-col preset and verify .xlsx read-back (P7-AC05, AC07)
    exp_resp = report_client.post(
        f"/api/v1/runs/{run_id}/report/export",
        json={"template_id": "builtin:mentor_13_columns"},
        headers=headers,
    )
    assert exp_resp.status_code == 201, exp_resp.text
    exp = exp_resp.json()
    assert exp["column_count"] == 13
    assert exp["row_count"] == 2

    dl = report_client.get(f"/api/v1/report-exports/{exp['id']}/download")
    assert dl.status_code == 200
    assert dl.headers["x-content-type-options"] == "nosniff"
    wb = openpyxl.load_workbook(io.BytesIO(dl.content), read_only=True)
    ws = wb["Report"]
    rows = list(ws.iter_rows(values_only=True))
    wb.close()
    assert list(rows[0]) == list(MENTOR_13_HEADERS)
    # QC override on turn row has explicit (QC cấp Case) label
    assert "(QC cấp Case)" in rows[1][11]
    # Formula injection neutralized in row 2 actual_chatbot_response
    assert rows[2][6].startswith("'=HYPERLINK")

    # 4. Save an expanded (13+N) template as project default & clone (P7-AC03, R13-R14)
    templates = report_client.get(f"/api/v1/projects/{proj_id}/report-templates").json()["items"]
    mentor_cfg = templates[0]["config"]
    expanded_cfg = {
        **mentor_cfg,
        "builder_mode": "expanded_13_plus",
        "columns": [
            *mentor_cfg["columns"],
            {
                "key": "branch_code",
                "header": "Ma Chi Nhanh",
                "field_path": "trace.extracted.custom_branch_code",
                "enabled": True,
                "formatter": "auto",
                "fallback": "N/A",
            },
        ],
    }
    create_tpl = report_client.post(
        f"/api/v1/projects/{proj_id}/report-templates",
        json={
            "name": "OJT 13 + Branch",
            "description": "Expanded template",
            "is_default": True,
            "config": expanded_cfg,
        },
        headers=headers,
    )
    assert create_tpl.status_code == 201, create_tpl.text
    tpl_id = create_tpl.json()["id"]

    # Reuse saved template on another run that lacks custom_branch_code -> safe fallback + warning
    run2 = _seed_project_and_run(
        report_client,
        user_id=user.id,
        run_name="FoodGo Run 2",
        with_pending_blind=False,
        with_extra_trace_field=False,
    )
    # Move template lookup by exporting with the same config on run2
    prev2 = report_client.post(
        f"/api/v1/runs/{run2['run_id']}/report/preview",
        json={"template_config": expanded_cfg},
        headers=headers,
    )
    assert prev2.status_code == 200, prev2.text
    assert prev2.json()["headers"][-1] == "Ma Chi Nhanh"
    assert len(prev2.json()["diagnostics"]["missing_fields"]) >= 1

    # Clone & archive template
    cloned = report_client.post(
        f"/api/v1/projects/{proj_id}/report-templates/{tpl_id}/clone",
        json={"name": "Cloned Template"},
        headers=headers,
    )
    assert cloned.status_code == 201
    del_resp = report_client.delete(
        f"/api/v1/projects/{proj_id}/report-templates/{cloned.json()['id']}",
        headers=headers,
    )
    assert del_resp.status_code == 204


def test_blind_review_zero_leakage_across_all_reporting_and_artifact_routes(
    report_client: TestClient,
) -> None:
    user = seed_user(
        report_client,
        username="blinduser",
        email="blind@example.com",
        password="Password123!",
    )
    headers = _login(report_client, "blinduser", "Password123!")
    seeded = _seed_project_and_run(
        report_client,
        user_id=user.id,
        run_name="Blind Run",
        with_pending_blind=True,
    )
    run_id = seeded["run_id"]

    # 1. Dashboard report masks pending blind case AI verdict
    rep = report_client.get(f"/api/v1/runs/{run_id}/report")
    assert rep.status_code == 200
    assert rep.json()["blind_review"]["is_active"] is True
    assert "SECRET_AI_FAIL_REASON_DO_NOT_LEAK" not in rep.text
    # FG-002 must be PENDING, not FAIL
    assert rep.json()["metrics"]["fail_count"] == 0

    # 2. Rows endpoint + filter by status=FAIL must NOT return the pending blind case
    rows_fail = report_client.get(f"/api/v1/runs/{run_id}/report/rows?status=FAIL")
    assert rows_fail.status_code == 200
    assert rows_fail.json()["total"] == 0
    assert "SECRET_AI_FAIL_REASON_DO_NOT_LEAK" not in rows_fail.text

    # 3. Discovery must strip eval.* and verdict.* paths
    disc = report_client.get(f"/api/v1/runs/{run_id}/report/discover-fields")
    assert disc.status_code == 200
    assert not any(
        f["path"].startswith(("eval.", "verdict.")) for f in disc.json()["fields"]
    )

    # 4. Preview must mask AI verdict and set blind_export_blocked=True
    prev = report_client.post(
        f"/api/v1/runs/{run_id}/report/preview",
        json={"template_id": "builtin:mentor_13_columns"},
        headers=headers,
    )
    assert prev.status_code == 200
    assert prev.json()["blind_export_blocked"] is True
    assert "SECRET_AI_FAIL_REASON_DO_NOT_LEAK" not in prev.text

    # 5. Export with AI verdict source MUST return 403 BLIND_REVIEW_PENDING
    exp_blocked = report_client.post(
        f"/api/v1/runs/{run_id}/report/export",
        json={"template_id": "builtin:mentor_13_columns"},
        headers=headers,
    )
    assert exp_blocked.status_code == 403
    assert exp_blocked.json()["error"]["code"] == "BLIND_REVIEW_PENDING"

    # 6. Project summary endpoint must also mask pending blind AI counts
    summary = report_client.get(f"/api/v1/projects/{seeded['project_id']}/reports/summary")
    assert summary.status_code == 200
    assert "SECRET_AI_FAIL_REASON_DO_NOT_LEAK" not in summary.text
    run_sum = next(i for i in summary.json()["items"] if i["run_id"] == run_id)
    assert run_sum["is_blind_active"] is True
    assert run_sum["status_counts"]["FAIL"] == 0

    # 7. Export history, direct export download, AND direct /api/v1/artifacts/{id} MUST block
    # an unmasked AI export if a blind review item becomes pending on that run!
    non_blind = _seed_project_and_run(
        report_client,
        user_id=user.id,
        run_name="Blind Later Run",
        with_pending_blind=False,
    )
    exp_ok = report_client.post(
        f"/api/v1/runs/{non_blind['run_id']}/report/export",
        json={"template_id": "builtin:mentor_13_columns"},
        headers=headers,
    )
    assert exp_ok.status_code == 201
    export_id = exp_ok.json()["id"]
    artifact_id = exp_ok.json()["artifact_ref_id"]

    # Add a pending blind review item to non_blind run
    sf = report_client.app.state.session_factory  # type: ignore[attr-defined]
    with sf() as db:
        from sqlalchemy import select

        rq = db.execute(
            select(ReviewQueue).where(ReviewQueue.run_id == non_blind["run_id"])
        ).scalar_one()
        ce2 = db.execute(
            select(CaseExecution).where(
                CaseExecution.run_id == non_blind["run_id"],
                CaseExecution.external_case_key == "FG-002",
            )
        ).scalar_one()
        db.add(
            ReviewQueueItem(
                queue_id=rq.id,
                project_id=non_blind["project_id"],
                run_id=non_blind["run_id"],
                case_execution_id=ce2.id,
                case_key="FG-002",
                conversation_key="FG-002",
                review_status="pending",
            )
        )
        db.commit()

    hist = report_client.get(f"/api/v1/runs/{non_blind['run_id']}/report/exports")
    assert hist.status_code == 200
    assert hist.json()["items"][0]["download_blocked_by_blind"] is True

    dl_blocked = report_client.get(f"/api/v1/report-exports/{export_id}/download")
    assert dl_blocked.status_code == 403
    assert dl_blocked.json()["error"]["code"] == "BLIND_REVIEW_PENDING"

    art_blocked = report_client.get(f"/api/v1/artifacts/{artifact_id}")
    assert art_blocked.status_code == 403
    assert art_blocked.json()["error"]["code"] == "BLIND_REVIEW_PENDING"


def test_tenant_isolation_csrf_strict_vs_fallback_full_response_and_zero_outbound_http(
    report_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import httpx

    owner = seed_user(
        report_client,
        username="owner_p7",
        email="owner_p7@example.com",
        password="Password123!",
    )
    other = seed_user(
        report_client,
        username="other_p7",
        email="other_p7@example.com",
        password="Password123!",
    )
    owner_headers = _login(report_client, "owner_p7", "Password123!")
    seeded = _seed_project_and_run(
        report_client,
        user_id=owner.id,
        run_name="Strict Full Resp Run",
        with_pending_blind=False,
    )
    run_id = seeded["run_id"]
    proj_id = seeded["project_id"]

    # Attach a real full response artifact to turn 1 so full_text != truncated response_preview
    sf = report_client.app.state.session_factory  # type: ignore[attr-defined]
    store = report_client.app.state.artifact_store  # type: ignore[attr-defined]
    with sf() as db:
        import uuid

        from sqlalchemy import select

        from vieval_backend.models import ArtifactRef

        te1 = db.execute(
            select(TurnExecution).where(
                TurnExecution.run_id == run_id,
                TurnExecution.turn_index == 1,
            )
        ).scalars().first()
        assert te1 is not None
        art_id = str(uuid.uuid4())
        full_payload = json.dumps(
            {
                "actual_chatbot_response": "FULL_ARTIFACT_RESPONSE_TEXT_LONGER_THAN_PREVIEW",
                "api_key": "sk-must-not-leak-in-discovery",
            }
        ).encode("utf-8")
        meta = store.write_bytes(
            project_id=proj_id,
            run_id=run_id,
            artifact_id=art_id,
            data=full_payload,
            content_type="application/json",
        )
        db.add(
            ArtifactRef(
                id=art_id,
                project_id=proj_id,
                storage_backend="filesystem",
                artifact_uri=meta.relative_uri,
                content_type=meta.content_type,
                byte_size=meta.byte_size,
                sha256=meta.sha256,
                is_raw_sensitive=False,
                created_by=owner.id,
            )
        )
        te1.raw_response_artifact_id = art_id
        db.commit()

    # Assert ZERO outbound HTTP calls to target or LLM Judge during all reporting operations
    orig_send = httpx.Client.send
    outbound_calls: list[str] = []

    def _forbid_outbound_sync(self, request, *args, **kwargs):
        if request.url.host != "testserver":
            outbound_calls.append(str(request.url))
            raise AssertionError(f"Outbound HTTP forbidden during reporting: {request.url}")
        return orig_send(self, request, *args, **kwargs)

    def _forbid_outbound_async(self, request, *args, **kwargs):
        outbound_calls.append(str(request.url))
        raise AssertionError(f"Outbound async HTTP forbidden during reporting: {request.url}")

    monkeypatch.setattr(httpx.Client, "send", _forbid_outbound_sync)
    monkeypatch.setattr(httpx.AsyncClient, "send", _forbid_outbound_async)

    # Strict QC-final vs QC-override-or-AI
    rep_strict = report_client.get(
        f"/api/v1/runs/{run_id}/report?verdict_source=qc_final_strict&row_granularity=turn"
    )
    assert rep_strict.status_code == 200
    assert rep_strict.json()["metrics"]["pass_count"] == 1
    assert rep_strict.json()["metrics"]["status_counts"]["NOT_EVALUATED"] == 1

    # Secret keys stripped from discovery
    disc = report_client.get(f"/api/v1/runs/{run_id}/report/discover-fields")
    assert disc.status_code == 200
    assert not any("api_key" in f["path"] for f in disc.json()["fields"])

    # Fully custom (non-13-col) export with full_text vs preview & source_manifest immutability
    custom_cfg = {
        "schema_version": "1.0",
        "name": "Fully Custom 4-Col",
        "builder_mode": "custom",
        "row_granularity": "turn",
        "verdict_source": "qc_override_or_ai",
        "columns": [
            {"key": "c_key", "header": "Case Key", "field_path": "case.external_case_key"},
            {"key": "c_full", "header": "Full Response", "field_path": "response.full_text"},
            {"key": "c_tr", "header": "Trace", "field_path": "trace.trace_id"},
            {"key": "c_br", "header": "Branch", "field_path": "trace.extracted.custom_branch_code"},
        ],
    }
    exp_custom = report_client.post(
        f"/api/v1/runs/{run_id}/report/export",
        json={"template_config": custom_cfg},
        headers=owner_headers,
    )
    assert exp_custom.status_code == 201, exp_custom.text
    exp_data = exp_custom.json()
    assert exp_data["column_count"] == 4
    assert len(exp_data["source_manifest_hash"]) == 64
    assert len(exp_data["file_sha256"]) == 64

    dl = report_client.get(f"/api/v1/report-exports/{exp_data['id']}/download")
    assert dl.status_code == 200
    wb = openpyxl.load_workbook(io.BytesIO(dl.content), read_only=True)
    rows = list(wb["Report"].iter_rows(values_only=True))
    wb.close()
    assert list(rows[0]) == ["Case Key", "Full Response", "Trace", "Branch"]
    assert rows[1][1] == "FULL_ARTIFACT_RESPONSE_TEXT_LONGER_THAN_PREVIEW"
    assert rows[1][2] == "ext-trace-fg-001"
    assert rows[2][2] in (None, "")  # never falls back to internal turn.id

    # Missing CSRF token rejected with 403
    no_csrf = report_client.post(
        f"/api/v1/runs/{run_id}/report/export",
        json={"template_id": "builtin:mentor_13_columns"},
        headers={"Origin": TEST_ORIGIN},
    )
    assert no_csrf.status_code == 403

    # Cross-tenant isolation: other user cannot access owner's run/report/export/templates
    _ = other
    other_headers = _login(report_client, "other_p7", "Password123!")
    assert report_client.get(f"/api/v1/runs/{run_id}/report").status_code == 403
    assert report_client.get(f"/api/v1/runs/{run_id}/report/discover-fields").status_code == 403
    assert (
        report_client.post(
            f"/api/v1/runs/{run_id}/report/preview",
            json={"template_id": "builtin:mentor_13_columns"},
            headers=other_headers,
        ).status_code
        == 403
    )
    assert report_client.get(f"/api/v1/report-exports/{exp_data['id']}/download").status_code == 403
    assert report_client.get(f"/api/v1/projects/{proj_id}/report-templates").status_code == 403
    assert outbound_calls == []
