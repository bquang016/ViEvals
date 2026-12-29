"""End-to-end mock-transport regression test for VIEVALS-UAT-HOTFIX-BUG020.

Verifies: Shared Provider -> Discovery (mock transport, zero paid calls) ->
Select Model -> Project Allowlist -> Run Execution (mock) -> Hybrid LLM Judge
EvaluationJob (mock mode, explicit provenance distinguishing mock vs live).
"""

from __future__ import annotations

import base64
from pathlib import Path
from typing import Any

import httpx
from fastapi.testclient import TestClient

from vieval_backend.app import create_app
from vieval_backend.config import Settings
from vieval_backend.db import Base
from vieval_backend.models import User
from vieval_backend.security import hash_password
from vieval_worker.execution_worker import execute_turn_job


def _make_app_and_client(tmp_path: Path) -> tuple[Any, TestClient, dict[str, str]]:
    db_file = tmp_path / "uat_bug020.db"
    art_dir = tmp_path / "artifacts"
    cfg = Settings(
        database_url=f"sqlite+pysqlite:///{db_file.as_posix()}",
        artifact_root=str(art_dir),
        master_key=base64.b64encode(b"3" * 32).decode("ascii"),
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
            username="qa_bug020",
            email="qa_bug020@local.test",
            password_hash=hash_password("StrongPass!123"),
        )
        db.add(u)
        db.commit()

    client = TestClient(app, base_url="http://testserver")
    csrf = client.get("/api/v1/auth/csrf").json()["csrf_token"]
    login_resp = client.post(
        "/api/v1/auth/login",
        json={"username": "qa_bug020", "password": "StrongPass!123"},
        headers={"X-CSRF-Token": csrf, "Origin": "http://testserver"},
    )
    assert login_resp.status_code == 200
    headers = {"X-CSRF-Token": login_resp.json()["csrf_token"], "Origin": "http://testserver"}
    return app, client, headers


def test_bug020_shared_provider_to_judge_evaluation_e2e_mock_transport(tmp_path: Path) -> None:
    """BUG-020 E2E: Shared Provider discovery + allowlist -> Hybrid Judge EvaluationJob (mock)."""
    app, client, headers = _make_app_and_client(tmp_path)

    # 1. Create Project
    proj = client.post(
        "/api/v1/projects",
        json={"name": "FoodGo BUG020", "slug": "foodgo-bug020", "description": "UAT-11"},
        headers=headers,
    )
    assert proj.status_code == 201
    proj_id = proj.json()["id"]

    # 2. Create Shared Provider (secret_source=none -> mock transport, zero paid calls)
    prov = client.post(
        "/api/v1/providers",
        json={
            "name": "FoodGo Judge Mock",
            "provider_type": "deepseek",
            "base_url": "",
            "secret_source": "none",
            "data_classification": "local_only",
        },
        headers=headers,
    )
    assert prov.status_code == 201
    prov_id = prov.json()["id"]

    # Confirm /api/v1/providers does NOT embed discovered_models (the contract mismatch in BUG-020)
    listed = client.get("/api/v1/providers", headers=headers).json()
    assert any(p["id"] == prov_id for p in listed)
    assert "discovered_models" not in listed[0]

    # 3. Discover models via injected mock transport (zero real network / zero paid calls)
    app.state.provider_http_client = httpx.AsyncClient(
        transport=httpx.MockTransport(
            lambda _r: httpx.Response(
                200,
                json={
                    "data": [
                        {"id": "deepseek-chat"},
                        {"id": "text-embedding-004"},
                    ]
                },
            )
        )
    )
    refreshed = client.post(f"/api/v1/providers/{prov_id}/models/refresh", headers=headers)
    assert refreshed.status_code == 200
    assert refreshed.json()["status"] == "ok"
    assert refreshed.json()["provenance"] == "mock_transport"

    catalog = client.get(f"/api/v1/providers/{prov_id}/models", headers=headers)
    assert catalog.status_code == 200
    cat_body = catalog.json()
    assert cat_body["is_stale"] is False
    eligible = [m["model_id"] for m in cat_body["models"] if m["judge_eligible"]]
    assert len(eligible) >= 1
    chosen_model = eligible[0]

    # 4. Select model on Shared Provider & link to project allowlist
    sel = client.post(
        f"/api/v1/providers/{prov_id}/select-model",
        json={"model_id": chosen_model},
        headers=headers,
    )
    assert sel.status_code == 200
    assert sel.json()["selected_model_id"] == chosen_model

    allow = client.post(
        f"/api/v1/projects/{proj_id}/provider-allowlist",
        json={"provider_profile_id": prov_id, "allowed_model_ids": [chosen_model]},
        headers=headers,
    )
    assert allow.status_code in (200, 201)

    allow_list = client.get(
        f"/api/v1/projects/{proj_id}/provider-allowlist", headers=headers
    ).json()
    assert any(
        a["provider_profile_id"] == prov_id and chosen_model in (a.get("allowed_model_ids") or [])
        for a in allow_list
    )

    # 5. Seed Dataset + Target + Mock Run and execute its turn
    ds_id = client.post(
        f"/api/v1/projects/{proj_id}/datasets",
        json={"name": "UAT-11 DS"},
        headers=headers,
    ).json()["id"]
    client.post(
        f"/api/v1/datasets/{ds_id}/cases",
        json={
            "external_case_key": "UAT11-01",
            "title": "Single turn judge check",
            "lifecycle_status": "ready",
            "turns": [
                {
                    "turn_index": 1,
                    "input_type": "text",
                    "input_payload": {"text": "Cho tôi đặt 1 tô bún bò Huế"},
                    "expected_behavior": "Xác nhận đặt 1 tô bún bò Huế lịch sự",
                }
            ],
        },
        headers=headers,
    )
    dv_id = client.post(f"/api/v1/datasets/{ds_id}/publish", json={}, headers=headers).json()["id"]

    tgt_id = client.post(
        f"/api/v1/projects/{proj_id}/targets",
        json={
            "name": "FoodGo Mock Bot",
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
            "name": "UAT-11 Judge Run",
            "run_mode": "mock",
            "dataset_version_id": dv_id,
            "target_version_id": tv_id,
        },
        headers=headers,
    ).json()["preflight_token"]
    run_id = client.post(
        f"/api/v1/projects/{proj_id}/runs",
        json={
            "name": "UAT-11 Judge Run",
            "run_mode": "mock",
            "dataset_version_id": dv_id,
            "target_version_id": tv_id,
            "preflight_token": pre_token,
        },
        headers=headers,
    ).json()["id"]

    # Start & execute mock turn inline via worker helper
    start_resp = client.post(f"/api/v1/runs/{run_id}/start", headers=headers)
    assert start_resp.status_code == 200
    for item in list(app.state.dispatched):
        if item.get("turn_execution_id"):
            execute_turn_job(
                turn_execution_id=item["turn_execution_id"],
                session_factory=app.state.session_factory,
                artifact_store=app.state.artifact_store,
                worker_id="test-worker",
            )

    # 6. Run Hybrid EvaluationJob with LLM Judge in mock mode (zero paid calls)
    eval_resp = client.post(
        f"/api/v1/runs/{run_id}/evaluate",
        json={
            "inline_config": {
                "profile_name": "UAT-11 Hybrid Judge",
                "judge_enabled": True,
                "judge_mode": "mock",
                "judge_provider_profile_id": prov_id,
                "judge_model_id": chosen_model,
                "criteria": [
                    {
                        "criterion_code": "resp_non_empty",
                        "label": "Non empty",
                        "evaluator_type": "regex",
                        "scope": "turn",
                        "requirement_level": "required",
                        "config": {"pattern": ".{3,}"},
                    },
                    {
                        "criterion_code": "rubric_judge",
                        "label": "Rubric Judge",
                        "evaluator_type": "llm_judge",
                        "scope": "turn",
                        "requirement_level": "required",
                        "config": {"rubric": "Check polite confirmation", "pass_threshold": 0.5},
                    },
                ],
            },
            "judge_enabled": True,
            "judge_mode": "mock",
            "judge_provider_profile_id": prov_id,
            "judge_model_id": chosen_model,
            "fee_warning_acknowledged": True,
            "force_re_evaluate": True,
            "execute_inline": True,
        },
        headers=headers,
    )
    assert eval_resp.status_code in (200, 201, 202), eval_resp.text

    overview = client.get(f"/api/v1/runs/{run_id}/evaluations", headers=headers)
    assert overview.status_code == 200
    ov = overview.json()
    assert ov["has_evaluation"] is True
    assert ov["latest_job"]["status"] == "completed"
    assert ov["latest_job"]["judge_enabled"] is True
    assert ov["latest_job"]["judge_model_id"] == chosen_model
    # Verify verdict + reason exist and provenance distinguishes mock vs live
    turn_criteria = list(ov["criteria_by_turn"].values())[0]
    judge_item = next(c for c in turn_criteria if c["evaluator_kind"] == "llm_judge")
    assert judge_item["verdict"] in ("PASS", "FAIL")
    assert bool(judge_item["reason"])
    assert judge_item["provenance"].get("judge_mode") in ("mock", "offline_mock")
