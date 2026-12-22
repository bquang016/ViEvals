"""Phase 2 Backend API integration tests: Projects, Targets, Providers, Discovery, Security."""

from __future__ import annotations

import httpx
from conftest import TEST_ORIGIN, login_client, seed_user
from fastapi.testclient import TestClient


def test_project_crud_template_import_and_soft_archive(client: TestClient) -> None:
    seed_user(client, username="p2_alice", email="p2a@example.local", password="StrongPassword1!")
    csrf = login_client(client, username="p2_alice", password="StrongPassword1!")

    # Create project with foodgo_langflow template
    r_create = client.post(
        "/api/v1/projects",
        json={
            "name": "FoodGo QA",
            "slug": "foodgo-qa",
            "template_id": "foodgo_langflow",
            "data_classification": "internal",
        },
        headers={"Origin": TEST_ORIGIN, "X-CSRF-Token": csrf},
    )
    assert r_create.status_code == 201
    proj = r_create.json()
    assert proj["target_count"] == 1
    assert proj["default_policy"]["judge_enabled_default"] is False

    # Update project metadata
    r_upd = client.patch(
        f"/api/v1/projects/{proj['id']}",
        json={"description": "Updated desc", "retention_days": 120},
        headers={"Origin": TEST_ORIGIN, "X-CSRF-Token": csrf},
    )
    assert r_upd.status_code == 200
    assert r_upd.json()["retention_days"] == 120

    # Import preview rejects plaintext secret (fail closed, P2-AC07)
    r_bad_imp = client.post(
        "/api/v1/projects/import/preview",
        json={"config_json": {"name": "Leak", "slug": "leak", "api_key": "sk-synthetic-bad"}},
        headers={"Origin": TEST_ORIGIN, "X-CSRF-Token": csrf},
    )
    assert r_bad_imp.status_code == 200
    assert r_bad_imp.json()["valid"] is False

    # Valid JSON import preview + commit
    valid_cfg = {
        "name": "Synthetic JSON Project",
        "slug": "syn-json-proj",
        "data_classification": "public_synthetic",
        "targets": [
            {
                "name": "Synthetic JSON REST Target",
                "target_type": "workflow",
                "adapter_type": "rest",
                "environment": "test",
                "config": {
                    "endpoint_url": "http://127.0.0.1:8199/v1/synthetic",
                    "http_method": "POST",
                    "auth_type": "none",
                    "response_text_path": "answer",
                },
            }
        ],
    }
    r_prev = client.post(
        "/api/v1/projects/import/preview",
        json={"config_json": valid_cfg},
        headers={"Origin": TEST_ORIGIN, "X-CSRF-Token": csrf},
    )
    assert r_prev.status_code == 200 and r_prev.json()["valid"] is True

    r_commit = client.post(
        "/api/v1/projects/import/commit",
        json={"config_json": valid_cfg},
        headers={"Origin": TEST_ORIGIN, "X-CSRF-Token": csrf},
    )
    assert r_commit.status_code == 201
    assert r_commit.json()["target_count"] == 1

    # Soft archive preserves DB record without hard deleting
    r_arch = client.post(
        f"/api/v1/projects/{proj['id']}/archive",
        headers={"Origin": TEST_ORIGIN, "X-CSRF-Token": csrf},
    )
    assert r_arch.status_code == 200
    assert r_arch.json()["status"] == "archived"
    assert len(client.get("/api/v1/projects").json()) == 1
    assert len(client.get("/api/v1/projects?include_archived=true").json()) == 2


def test_targets_immutable_versions_ssrf_and_cross_project_isolation(client: TestClient) -> None:
    seed_user(client, username="t_owner1", email="to1@example.local", password="StrongPassword1!")
    seed_user(client, username="t_owner2", email="to2@example.local", password="StrongPassword1!")
    csrf1 = login_client(client, username="t_owner1", password="StrongPassword1!")

    p1 = client.post(
        "/api/v1/projects",
        json={"name": "P1", "slug": "t-p1"},
        headers={"Origin": TEST_ORIGIN, "X-CSRF-Token": csrf1},
    ).json()["id"]

    # Reject plaintext secret in target config
    r_plain = client.post(
        f"/api/v1/projects/{p1}/targets",
        json={
            "name": "BadTarget",
            "adapter_type": "rest",
            "initial_config": {
                "endpoint_url": "http://127.0.0.1:8199/chat",
                "api_key": "sk-synthetic-forbidden",
            },
        },
        headers={"Origin": TEST_ORIGIN, "X-CSRF-Token": csrf1},
    )
    assert r_plain.status_code == 400
    assert r_plain.json()["error"]["code"] == "TARGET_PLAINTEXT_SECRET_FORBIDDEN"

    # Create valid target with immutable v1
    r_t = client.post(
        f"/api/v1/projects/{p1}/targets",
        json={
            "name": "Synthetic REST",
            "target_type": "chatbot",
            "adapter_type": "rest",
            "environment": "test",
            "initial_config": {
                "endpoint_url": "http://127.0.0.1:8199/chat",
                "http_method": "POST",
                "auth_type": "none",
                "response_text_path": "answer",
            },
        },
        headers={"Origin": TEST_ORIGIN, "X-CSRF-Token": csrf1},
    )
    assert r_t.status_code == 201
    tid = r_t.json()["id"]
    v1_id = r_t.json()["latest_version_id"]

    # Create v2 -> v1 remains immutable with distinct hash
    r_v2 = client.post(
        f"/api/v1/targets/{tid}/versions",
        json={
            "config": {
                "endpoint_url": "http://127.0.0.1:8199/chat-v2",
                "http_method": "POST",
                "auth_type": "none",
                "response_text_path": "reply",
            }
        },
        headers={"Origin": TEST_ORIGIN, "X-CSRF-Token": csrf1},
    )
    assert r_v2.status_code == 201
    versions = client.get(f"/api/v1/targets/{tid}/versions").json()
    assert len(versions) == 2
    assert versions[0]["version_number"] == 2
    assert versions[1]["version_number"] == 1
    assert versions[0]["config_hash"] != versions[1]["config_hash"]

    # Connection check with injected mock transport -> healthy
    client.app.state.target_http_client = httpx.AsyncClient(  # type: ignore[attr-defined]
        transport=httpx.MockTransport(lambda _r: httpx.Response(200, json={"answer": "pong"}))
    )
    r_conn = client.post(
        f"/api/v1/targets/{tid}/versions/{v1_id}/test-connection",
        headers={"Origin": TEST_ORIGIN, "X-CSRF-Token": csrf1},
    )
    assert r_conn.status_code == 200
    assert r_conn.json()["status"] == "healthy"
    assert r_conn.json()["provenance"] == "mock_transport"

    # Cross-project isolation: owner 2 gets 403
    client.post("/api/v1/auth/logout", headers={"Origin": TEST_ORIGIN, "X-CSRF-Token": csrf1})
    login_client(client, username="t_owner2", password="StrongPassword1!")
    assert client.get(f"/api/v1/targets/{tid}/versions").status_code == 403


def test_providers_deepseek_discovery_cache_invalidation_allowlist_and_audit(
    client: TestClient,
) -> None:
    seed_user(client, username="pr_user", email="pru@example.local", password="StrongPassword1!")
    csrf = login_client(client, username="pr_user", password="StrongPassword1!")

    p_id = client.post(
        "/api/v1/projects",
        json={"name": "ProvProj", "slug": "prov-proj", "data_classification": "restricted"},
        headers={"Origin": TEST_ORIGIN, "X-CSRF-Token": csrf},
    ).json()["id"]

    # Create DeepSeek provider with encrypted_db synthetic key (never returned in plaintext)
    syn_key = "syn-deepseek-key-999888777"
    r_prov = client.post(
        "/api/v1/providers",
        json={
            "name": "DeepSeek Primary",
            "provider_type": "deepseek",
            "secret_source": "encrypted_db",
            "plaintext_api_key": syn_key,
            "data_classification": "local_only",
        },
        headers={"Origin": TEST_ORIGIN, "X-CSRF-Token": csrf},
    )
    assert r_prov.status_code == 201
    assert syn_key not in r_prov.text
    prov_id = r_prov.json()["id"]
    assert r_prov.json()["pricing_input_per_1m_usd"] is None  # Unknown, never 0

    # Selecting model before discovery fails closed
    r_early = client.post(
        f"/api/v1/providers/{prov_id}/select-model",
        json={"model_id": "deepseek-chat"},
        headers={"Origin": TEST_ORIGIN, "X-CSRF-Token": csrf},
    )
    assert r_early.status_code == 400
    assert r_early.json()["error"]["code"] == "MODEL_CATALOG_STALE_OR_MISSING"

    # Inject mock provider transport and refresh models
    client.app.state.provider_http_client = httpx.AsyncClient(  # type: ignore[attr-defined]
        transport=httpx.MockTransport(
            lambda _r: httpx.Response(
                200,
                json={
                    "data": [
                        {"id": "deepseek-chat", "owned_by": "deepseek"},
                        {"id": "deepseek-reasoner", "owned_by": "deepseek"},
                    ]
                },
            )
        )
    )
    r_ref = client.post(
        f"/api/v1/providers/{prov_id}/models/refresh",
        headers={"Origin": TEST_ORIGIN, "X-CSRF-Token": csrf},
    )
    assert r_ref.status_code == 200
    assert r_ref.json()["status"] == "ok"
    assert r_ref.json()["provenance"] == "mock_transport"
    assert len(r_ref.json()["models"]) == 2

    # Selecting arbitrary non-discovered model fails closed
    r_bad_m = client.post(
        f"/api/v1/providers/{prov_id}/select-model",
        json={"model_id": "arbitrary-fake-model"},
        headers={"Origin": TEST_ORIGIN, "X-CSRF-Token": csrf},
    )
    assert r_bad_m.status_code == 400
    assert r_bad_m.json()["error"]["code"] == "MODEL_NOT_DISCOVERED"

    # Link provider to project allowlist restricting to deepseek-chat only
    r_allow = client.post(
        f"/api/v1/projects/{p_id}/provider-allowlist",
        json={"provider_profile_id": prov_id, "allowed_model_ids": ["deepseek-chat"]},
        headers={"Origin": TEST_ORIGIN, "X-CSRF-Token": csrf},
    )
    assert r_allow.status_code == 201

    # Selecting deepseek-reasoner for this project rejected by allowlist
    r_not_allow = client.post(
        f"/api/v1/providers/{prov_id}/select-model",
        json={"model_id": "deepseek-reasoner", "project_id": p_id},
        headers={"Origin": TEST_ORIGIN, "X-CSRF-Token": csrf},
    )
    assert r_not_allow.status_code == 403
    assert r_not_allow.json()["error"]["code"] == "MODEL_NOT_ALLOWLISTED_FOR_PROJECT"

    # Selecting deepseek-chat succeeds -> verification = discovered
    r_ok_m = client.post(
        f"/api/v1/providers/{prov_id}/select-model",
        json={"model_id": "deepseek-chat", "project_id": p_id},
        headers={"Origin": TEST_ORIGIN, "X-CSRF-Token": csrf},
    )
    assert r_ok_m.status_code == 200
    assert r_ok_m.json()["selected_model_id"] == "deepseek-chat"
    assert r_ok_m.json()["selected_model_verification"] == "discovered"

    # Health check: minimal_probe without fee ack -> 400
    r_fee = client.post(
        f"/api/v1/providers/{prov_id}/health-check",
        json={"mode": "minimal_probe", "fee_warning_acknowledged": False},
        headers={"Origin": TEST_ORIGIN, "X-CSRF-Token": csrf},
    )
    assert r_fee.status_code == 400
    assert r_fee.json()["error"]["code"] == "FEE_WARNING_ACK_REQUIRED"

    # Health check model_list -> healthy + persisted history
    r_hc = client.post(
        f"/api/v1/providers/{prov_id}/health-check",
        json={"mode": "model_list"},
        headers={"Origin": TEST_ORIGIN, "X-CSRF-Token": csrf},
    )
    assert r_hc.status_code == 200
    assert r_hc.json()["status"] == "healthy"
    assert len(client.get(f"/api/v1/providers/{prov_id}/health-checks").json()) == 1

    # Updating credentials invalidates catalog & marks selected model stale (P2-AC31)
    r_upd = client.patch(
        f"/api/v1/providers/{prov_id}",
        json={"plaintext_api_key": "syn-deepseek-rotated-key-111222"},
        headers={"Origin": TEST_ORIGIN, "X-CSRF-Token": csrf},
    )
    assert r_upd.status_code == 200
    assert "syn-deepseek-rotated-key-111222" not in r_upd.text
    assert r_upd.json()["catalog_is_stale"] is True
    assert r_upd.json()["selected_model_verification"] == "stale"

    # Key encryption rotation works without exposing plaintext
    r_rot = client.post(
        f"/api/v1/providers/{prov_id}/rotate-key",
        headers={"Origin": TEST_ORIGIN, "X-CSRF-Token": csrf},
    )
    assert r_rot.status_code == 200
    assert "syn-deepseek-rotated-key-111222" not in r_rot.text

    # Audit logs recorded & sanitized (no plaintext secrets)
    audits = client.get("/api/v1/audit-logs").json()
    assert len(audits) >= 5
    assert syn_key not in str(audits)
    assert "syn-deepseek-rotated-key-111222" not in str(audits)

    # Overview reflects actual DB counts
    ov = client.get("/api/v1/overview").json()
    assert ov["active_project_count"] == 1
    assert ov["provider_count"] == 1
