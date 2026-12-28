"""Offline unit tests for Phase 4.3 Limited Live Execution opt-in ($0 / 0 live calls)."""

from __future__ import annotations

import base64
import json
import os
from decimal import Decimal
from pathlib import Path

import httpx
import pytest

from vieval_backend.config import Settings, get_settings
from vieval_backend.db import Base, build_engine, build_session_factory
from vieval_backend.execution_service import create_run_from_preflight, run_preflight
from vieval_backend.models import (
    Dataset,
    DatasetVersion,
    EncryptedSecret,
    Project,
    Target,
    TargetVersion,
    TestCase,
    TestTurn,
    User,
)
from vieval_core.artifacts import LocalFilesystemArtifactStore
from vieval_core.execution_engine import ExecutionPolicyConfig
from vieval_core.secrets import AesGcmSecretStore
from vieval_worker.execution_worker import execute_turn_job


def _setup_fixture(tmp_path: Path):
    db_path = tmp_path / "p43_unit.db"
    engine = build_engine(f"sqlite+pysqlite:///{db_path}")
    Base.metadata.create_all(engine)
    sf = build_session_factory(engine)
    master_key = base64.b64encode(os.urandom(32)).decode("ascii")
    secret_store = AesGcmSecretStore(active_key_b64=master_key, active_key_version=1)
    art_store = LocalFilesystemArtifactStore(root_dir=tmp_path / "artifacts")

    with sf() as db:
        user = User(
            id="u-p43",
            username="p43qa",
            email="p43qa@example.local",
            password_hash="x",
            is_active=True,
        )
        db.add(user)
        proj = Project(
            id="p-p43", name="P43 Live Gate Test", slug="p43-live-gate-test", owner_id=user.id
        )
        db.add(proj)

        rec = secret_store.encrypt_secret("lf-local-test-key-1234", aad="target:t-p43")
        sec = EncryptedSecret(
            id="sec-p43",
            project_id=proj.id,
            name="Langflow local key",
            secret_source="encrypted_db",
            ciphertext_b64=rec.ciphertext_b64,
            nonce_b64=rec.nonce_b64,
            aad="target:t-p43",
            key_version=1,
            masked_key_preview=rec.masked_preview,
            created_by=user.id,
        )
        db.add(sec)

        target = Target(
            id="t-p43",
            project_id=proj.id,
            name="FoodGo Local Langflow",
            target_type="langflow",
            adapter_type="langflow",
            environment="local",
            created_by=user.id,
        )
        db.add(target)

        tv = TargetVersion(
            id="tv-p43",
            target_id=target.id,
            version_number=1,
            config_json=json.dumps(
                {
                    "base_url": "http://127.0.0.1:7860",
                    "flow_id": "flow-demo-1",
                    "auth_type": "x_api_key",
                    "input_type": "chat",
                    "output_type": "chat",
                    "timeout_sec": 30.0,
                    "max_retries": 0,
                }
            ),
            capabilities_json=json.dumps(
                {
                    "supports_multi_turn": True,
                    "supports_session_reset": True,
                    "supports_idempotency_key": False,
                    "has_business_side_effects": True,
                }
            ),
            secret_ref_id=sec.id,
            config_hash="hash-p43",
            created_by=user.id,
        )
        db.add(tv)

        ds = Dataset(id="ds-p43", project_id=proj.id, name="FoodGo E2E", created_by=user.id)
        db.add(ds)
        dv = DatasetVersion(
            id="dv-p43",
            dataset_id=ds.id,
            version_number=1,
            status="published",
            is_immutable=True,
            content_hash="ds-hash-p43",
            created_by=user.id,
        )
        db.add(dv)
        tc = TestCase(
            id="tc-p43-1",
            dataset_version_id=dv.id,
            external_case_key="FG-01",
            title="Search Pho",
            lifecycle_status="ready",
        )
        db.add(tc)
        trn = TestTurn(
            id="trn-p43-1",
            test_case_id=tc.id,
            turn_index=1,
            input_payload_json=json.dumps({"input": "Tìm quán phở ở Hà Nội"}),
        )
        db.add(trn)
        db.commit()

    return sf, art_store, master_key


def test_live_execution_locked_by_default(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("VIEVALS_ALLOW_LIMITED_LIVE_EXECUTION", raising=False)
    get_settings.cache_clear()
    sf, _, _ = _setup_fixture(tmp_path)
    with sf() as db:
        pf = run_preflight(
            db,
            project_id="p-p43",
            user_id="u-p43",
            name="P43 Live Test",
            dataset_version_id="dv-p43",
            target_version_id="tv-p43",
            run_mode="live",
            suite_id=None,
            selected_case_ids=None,
            policy=ExecutionPolicyConfig(
                max_requests=5,
                unknown_cost_opt_in=True,
                max_safe_retries=0,
                total_budget_cap_usd=Decimal("1.00"),
            ),
        )
    codes = {i["code"] for i in pf["blocking_issues"]}
    assert "LIVE_EXECUTION_LOCKED_P41" in codes
    assert pf["can_create"] is False
    get_settings.cache_clear()


def test_limited_live_requires_max_requests_and_opt_in(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("VIEVALS_ALLOW_LIMITED_LIVE_EXECUTION", "true")
    get_settings.cache_clear()
    sf, _, _ = _setup_fixture(tmp_path)
    try:
        with sf() as db:
            pf = run_preflight(
                db,
                project_id="p-p43",
                user_id="u-p43",
                name="P43 Live Test",
                dataset_version_id="dv-p43",
                target_version_id="tv-p43",
                run_mode="live",
                suite_id=None,
                selected_case_ids=None,
                policy=ExecutionPolicyConfig(max_safe_retries=0),
            )
        codes = {i["code"] for i in pf["blocking_issues"]}
        assert "LIVE_EXECUTION_LOCKED_P41" not in codes
        assert "LIVE_MAX_REQUESTS_REQUIRED" in codes
        assert "UNKNOWN_COST_OPT_IN_REQUIRED" in codes
        assert pf["can_create"] is False
    finally:
        monkeypatch.delenv("VIEVALS_ALLOW_LIMITED_LIVE_EXECUTION", raising=False)
        get_settings.cache_clear()


def test_limited_live_worker_resolves_secret_and_calls_langflow_mock_transport(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("VIEVALS_ALLOW_LIMITED_LIVE_EXECUTION", "true")
    get_settings.cache_clear()
    sf, art_store, master_key = _setup_fixture(tmp_path)
    seen_headers: dict[str, str] = {}
    seen_body: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen_headers.update(dict(request.headers))
        seen_body.update(json.loads(request.content.decode("utf-8")))
        return httpx.Response(
            200,
            json={
                "session_id": seen_body.get("session_id"),
                "outputs": [
                    {
                        "outputs": [
                            {
                                "results": {"message": {"text": "Gợi ý Quán Sen Hà Nội"}},
                                "logs": {"agent": {"model": "gemini-3.5-flash"}},
                            }
                        ]
                    }
                ],
            },
        )

    try:
        policy = ExecutionPolicyConfig(
            max_requests=5,
            unknown_cost_opt_in=True,
            max_safe_retries=0,
            total_budget_cap_usd=Decimal("1.00"),
        )
        with sf() as db:
            pf = run_preflight(
                db,
                project_id="p-p43",
                user_id="u-p43",
                name="P43 Live Test",
                dataset_version_id="dv-p43",
                target_version_id="tv-p43",
                run_mode="live",
                suite_id=None,
                selected_case_ids=None,
                policy=policy,
            )
            assert pf["can_create"] is True, pf["blocking_issues"]
            run = create_run_from_preflight(
                db,
                project_id="p-p43",
                user_id="u-p43",
                name="P43 Live Test",
                dataset_version_id="dv-p43",
                target_version_id="tv-p43",
                run_mode="live",
                suite_id=None,
                selected_case_ids=None,
                policy=policy,
                preflight_token=pf["preflight_token"],
                auto_start=True,
            )
            from vieval_backend.models import TurnExecution

            turn_id = db.query(TurnExecution).filter(TurnExecution.run_id == run.id).first().id

        worker_settings = Settings(
            master_key=master_key,
            allowed_local_origins="http://127.0.0.1:7860",
            allow_external_cloud=False,
            allow_limited_live_execution=True,
        )
        mock_client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        res = execute_turn_job(
            turn_execution_id=turn_id,
            session_factory=sf,
            artifact_store=art_store,
            settings=worker_settings,
            http_client=mock_client,
        )
        assert res["status"] == "committed"
        assert res["turn_status"] == "completed"
        assert seen_headers.get("x-api-key") == "lf-local-test-key-1234"
        assert seen_body.get("input_value") == "Tìm quán phở ở Hà Nội"
    finally:
        monkeypatch.delenv("VIEVALS_ALLOW_LIMITED_LIVE_EXECUTION", raising=False)
        get_settings.cache_clear()
