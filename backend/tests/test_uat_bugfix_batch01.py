"""Regression tests for VIEVALS-UAT-BUGFIX-BATCH-01 (BUG-017 P1 & BUG-015)."""

from __future__ import annotations

import base64
import io
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import openpyxl
from fastapi.testclient import TestClient
from sqlalchemy import delete, select

from vieval_backend.app import create_app
from vieval_backend.config import Settings
from vieval_backend.db import Base
from vieval_backend.execution_service import _recompute_case_and_run_completion
from vieval_backend.models import CaseExecution, Run, TurnExecution, User
from vieval_backend.security import hash_password
from vieval_core.workbook_profiles import (
    build_company_six_field_template_profile,
    build_structured_uat_workbook_profile,
    parse_workbook_with_profile,
)


def _make_app_and_client(tmp_path: Path) -> tuple[Any, TestClient, dict[str, str]]:
    db_file = tmp_path / "uat_batch01.db"
    art_dir = tmp_path / "artifacts"
    cfg = Settings(
        database_url=f"sqlite+pysqlite:///{db_file.as_posix()}",
        artifact_root=str(art_dir),
        master_key=base64.b64encode(b"2" * 32).decode("ascii"),
        allowed_origins="http://testserver",
        cookie_secure=False,
    )
    app = create_app(cfg)
    Base.metadata.create_all(bind=app.state.engine)
    app.state.outbox_dispatcher = lambda q, payload: None

    with app.state.session_factory() as db:
        u = User(
            username="qa_batch01",
            email="qa_batch01@local.test",
            password_hash=hash_password("StrongPass!123"),
        )
        db.add(u)
        db.commit()

    client = TestClient(app, base_url="http://testserver")
    csrf = client.get("/api/v1/auth/csrf").json()["csrf_token"]
    login_resp = client.post(
        "/api/v1/auth/login",
        json={"username": "qa_batch01", "password": "StrongPass!123"},
        headers={"X-CSRF-Token": csrf, "Origin": "http://testserver"},
    )
    assert login_resp.status_code == 200
    headers = {"X-CSRF-Token": login_resp.json()["csrf_token"], "Origin": "http://testserver"}
    return app, client, headers


def _seed_multiturn_run(client: TestClient, headers: dict[str, str]) -> tuple[str, str]:
    proj_id = client.post(
        "/api/v1/projects",
        json={"name": "Batch01 Proj", "slug": "batch01-proj", "description": "UAT"},
        headers=headers,
    ).json()["id"]

    ds_id = client.post(
        f"/api/v1/projects/{proj_id}/datasets",
        json={"name": "Batch01 DS"},
        headers=headers,
    ).json()["id"]

    case_resp = client.post(
        f"/api/v1/datasets/{ds_id}/cases",
        json={
            "external_case_key": "FG-MT-01",
            "title": "3-turn multi-turn conversation",
            "lifecycle_status": "ready",
            "turns": [
                {
                    "turn_index": 1,
                    "input_type": "text",
                    "input_payload": {"text": "Turn 1"},
                    "expected_behavior": "Reply 1",
                },
                {
                    "turn_index": 2,
                    "input_type": "text",
                    "input_payload": {"text": "Turn 2"},
                    "expected_behavior": "Reply 2",
                },
                {
                    "turn_index": 3,
                    "input_type": "text",
                    "input_payload": {"text": "Turn 3"},
                    "expected_behavior": "Reply 3",
                },
            ],
        },
        headers=headers,
    )
    assert case_resp.status_code == 201

    pub = client.post(f"/api/v1/datasets/{ds_id}/publish", json={}, headers=headers)
    assert pub.status_code == 200
    dv_id = pub.json()["id"]

    tgt = client.post(
        f"/api/v1/projects/{proj_id}/targets",
        json={
            "name": "Mock Bot",
            "target_type": "chatbot",
            "adapter_type": "rest",
            "environment": "test",
            "initial_config": {"endpoint_url": "http://127.0.0.1:8199/chat", "auth_type": "none"},
        },
        headers=headers,
    )
    assert tgt.status_code == 201
    tgt_id = tgt.json()["id"]
    tv_id = client.get(f"/api/v1/targets/{tgt_id}/versions", headers=headers).json()[0]["id"]

    pre = client.post(
        f"/api/v1/projects/{proj_id}/runs/preflight",
        json={
            "name": "MT Integrity Run",
            "run_mode": "mock",
            "dataset_version_id": dv_id,
            "target_version_id": tv_id,
        },
        headers=headers,
    )
    assert pre.status_code == 200
    pre_token = pre.json()["preflight_token"]

    run_resp = client.post(
        f"/api/v1/projects/{proj_id}/runs",
        json={
            "name": "MT Integrity Run",
            "run_mode": "mock",
            "dataset_version_id": dv_id,
            "target_version_id": tv_id,
            "preflight_token": pre_token,
        },
        headers=headers,
    )
    assert run_resp.status_code == 201
    return proj_id, run_resp.json()["id"]


def test_bug017_case_cannot_complete_while_turn3_pending(tmp_path: Path) -> None:
    """BUG-017 P1: Multi-turn case MUST NOT show completed while turn 3 is still pending."""
    app, client, headers = _make_app_and_client(tmp_path)
    _, run_id = _seed_multiturn_run(client, headers)

    with app.state.session_factory() as db:
        run = db.get(Run, run_id)
        assert run is not None
        ce = db.execute(select(CaseExecution).where(CaseExecution.run_id == run_id)).scalar_one()
        turns = (
            db.execute(
                select(TurnExecution)
                .where(TurnExecution.case_execution_id == ce.id)
                .order_by(TurnExecution.turn_index.asc())
            )
            .scalars()
            .all()
        )
        assert len(turns) == 3

        # Simulate turns 1 & 2 completed, turn 3 still pending + premature ce.status="completed"
        turns[0].status = "completed"
        turns[1].status = "completed"
        turns[2].status = "pending"
        ce.status = "completed"
        db.flush()

        _recompute_case_and_run_completion(db, run=run, ce=ce)
        db.commit()

        assert ce.status == "running"
        assert ce.completed_at is None

    # Verify API returns total_turns=3, completed_turns=2, status="running"
    res = client.get(f"/api/v1/runs/{run_id}/case-executions", headers=headers)
    assert res.status_code == 200
    item = res.json()["items"][0]
    assert item["status"] == "running"
    assert item["total_turns"] == 3
    assert item["completed_turns"] == 2

    # Even if DB row were corrupted to completed while turn 3 is pending, API guards it
    with app.state.session_factory() as db:
        ce = db.execute(select(CaseExecution).where(CaseExecution.run_id == run_id)).scalar_one()
        ce.status = "completed"
        db.commit()

    res_guarded = client.get(f"/api/v1/runs/{run_id}/case-executions", headers=headers)
    assert res_guarded.status_code == 200
    assert res_guarded.json()["items"][0]["status"] == "running"

    # Once turn 3 finishes, case transitions cleanly to completed (3/3)
    with app.state.session_factory() as db:
        run = db.get(Run, run_id)
        assert run is not None
        ce = db.execute(select(CaseExecution).where(CaseExecution.run_id == run_id)).scalar_one()
        turn3 = db.execute(
            select(TurnExecution).where(
                TurnExecution.case_execution_id == ce.id,
                TurnExecution.turn_index == 3,
            )
        ).scalar_one()
        turn3.status = "completed"
        db.flush()
        _recompute_case_and_run_completion(db, run=run, ce=ce)
        db.commit()
        assert ce.status == "completed"

    res_done = client.get(f"/api/v1/runs/{run_id}/case-executions", headers=headers)
    assert res_done.status_code == 200
    item_done = res_done.json()["items"][0]
    assert item_done["status"] == "completed"
    assert item_done["total_turns"] == 3
    assert item_done["completed_turns"] == 3


def test_bug017_missing_turn3_row_2_of_2_cannot_bypass_guard(tmp_path: Path) -> None:
    """BUG-017 P1: Absent turn-3 row (2/2 existing rows completed) MUST NOT bypass guard."""
    app, client, headers = _make_app_and_client(tmp_path)
    _, run_id = _seed_multiturn_run(client, headers)

    with app.state.session_factory() as db:
        run = db.get(Run, run_id)
        assert run is not None
        ce = db.execute(select(CaseExecution).where(CaseExecution.run_id == run_id)).scalar_one()
        # Delete turn 3 execution row so only turns 1 & 2 exist and both are completed
        db.execute(
            delete(TurnExecution).where(
                TurnExecution.case_execution_id == ce.id,
                TurnExecution.turn_index == 3,
            )
        )
        remaining_turns = (
            db.execute(select(TurnExecution).where(TurnExecution.case_execution_id == ce.id))
            .scalars()
            .all()
        )
        assert len(remaining_turns) == 2
        for t in remaining_turns:
            t.status = "completed"
        now = datetime.now(UTC)
        ce.status = "completed"
        ce.completed_at = now
        run.status = "completed"
        run.completed_at = now
        db.flush()

        _recompute_case_and_run_completion(db, run=run, ce=ce)
        db.commit()

        assert ce.status == "running"
        assert ce.completed_at is None
        assert run.status == "running"
        assert run.completed_cases == 0
        assert run.completed_at is None

    # Even if DB row were corrupted back to completed, API enforces immutable TestTurn identity
    with app.state.session_factory() as db:
        ce = db.execute(select(CaseExecution).where(CaseExecution.run_id == run_id)).scalar_one()
        ce.status = "completed"
        ce.completed_at = datetime.now(UTC)
        db.commit()

    res = client.get(f"/api/v1/runs/{run_id}/case-executions", headers=headers)
    assert res.status_code == 200
    item = res.json()["items"][0]
    assert item["status"] == "running"
    assert item["total_turns"] == 3
    assert item["completed_turns"] == 2
    assert item["completed_at"] is None


def test_bug017_zero_turn_rows_cannot_bypass_guard(tmp_path: Path) -> None:
    """BUG-017 P1: Case with 0 TurnExecution rows MUST NOT bypass guard."""
    app, client, headers = _make_app_and_client(tmp_path)
    _, run_id = _seed_multiturn_run(client, headers)

    with app.state.session_factory() as db:
        run = db.get(Run, run_id)
        assert run is not None
        ce = db.execute(select(CaseExecution).where(CaseExecution.run_id == run_id)).scalar_one()
        db.execute(delete(TurnExecution).where(TurnExecution.case_execution_id == ce.id))
        now = datetime.now(UTC)
        ce.status = "completed"
        ce.completed_at = now
        run.status = "completed"
        run.completed_at = now
        db.flush()

        _recompute_case_and_run_completion(db, run=run, ce=ce)
        db.commit()

        assert ce.status == "running"
        assert ce.completed_at is None
        assert run.status == "running"
        assert run.completed_cases == 0
        assert run.completed_at is None

    with app.state.session_factory() as db:
        ce = db.execute(select(CaseExecution).where(CaseExecution.run_id == run_id)).scalar_one()
        ce.status = "completed"
        ce.completed_at = datetime.now(UTC)
        db.commit()

    res = client.get(f"/api/v1/runs/{run_id}/case-executions", headers=headers)
    assert res.status_code == 200
    item = res.json()["items"][0]
    assert item["status"] == "running"
    assert item["total_turns"] == 3
    assert item["completed_turns"] == 0
    assert item["completed_at"] is None


def test_bug015_reset_boundary_grouping_and_midcase_rotation() -> None:
    """BUG-015: Verify $RESET multi-turn grouping & mid-case session rotation semantics."""
    # 1. marker_in_column mode: $RESET starts new conversation; empty rows continue previous
    wb1 = openpyxl.Workbook()
    ws1 = wb1.active
    assert ws1 is not None
    ws1.title = "Test data"
    ws1.append(
        [
            "id",
            "section_name",
            "custom_preconds",
            "custom_nlp_sample",
            "custom_nlp_expected_dialog",
            "flow",
        ]
    )
    ws1.append(["R1", "Order", "$RESET", "Hi, order bun bo", "Greet and ask details", "order"])
    ws1.append(["R2", "Order", "", "2 bowls please", "Confirm 2 bowls", "order"])
    ws1.append(["R3", "FAQ", "$RESET", "Opening hours?", "State hours", "faq"])
    buf1 = io.BytesIO()
    wb1.save(buf1)

    preview1 = parse_workbook_with_profile(
        raw_bytes=buf1.getvalue(),
        filename="six_field.xlsx",
        profile=build_company_six_field_template_profile(),
        sheet_name="Test data",
    )
    assert preview1.blocking_issue_count == 0
    assert preview1.conversation_count == 2
    assert len(preview1.compiled_conversations[0].turns) == 2
    assert preview1.compiled_conversations[0].session_policy == "new_session"
    assert len(preview1.compiled_conversations[1].turns) == 1

    # 2. explicit_conversation_id mode: mid-case $RESET stays in same case & sets rotation flags
    wb2 = openpyxl.Workbook()
    ws2 = wb2.active
    assert ws2 is not None
    ws2.title = "Test data"
    ws2.append(
        [
            "case_key",
            "conversation_key",
            "turn_index",
            "category",
            "precondition",
            "input_payload",
            "expected_behavior",
        ]
    )
    ws2.append(
        ["FG-MT-01", "FG-MT-01", 1, "Multi-turn", "$RESET", "My name is An", "Acknowledge An"]
    )
    ws2.append(
        ["FG-MT-01", "FG-MT-01", 2, "Multi-turn", "$RESET", "What is my name?", "Must not know"]
    )
    buf2 = io.BytesIO()
    wb2.save(buf2)

    preview2 = parse_workbook_with_profile(
        raw_bytes=buf2.getvalue(),
        filename="structured_mt.xlsx",
        profile=build_structured_uat_workbook_profile(),
        sheet_name="Test data",
    )
    assert preview2.blocking_issue_count == 0
    assert preview2.conversation_count == 1
    turns = preview2.compiled_conversations[0].turns
    assert len(turns) == 2
    assert turns[1].resolved_metadata.get("has_reset_marker") is True
    assert turns[1].resolved_metadata.get("session_policy") == "new_session"
