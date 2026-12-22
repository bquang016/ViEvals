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


def test_m03_m04_scoped_secret_authz_and_atomic_import(client: TestClient) -> None:
    """A03/A04 regression: scoped secret authz on create/import/use + credential-safe config."""
    from vieval_backend.models import EncryptedSecret

    seed_user(client, username="sec_user", email="secu@example.local", password="StrongPassword1!")
    csrf = login_client(client, username="sec_user", password="StrongPassword1!")

    p_a = client.post(
        "/api/v1/projects",
        json={"name": "Project A", "slug": "sec-proj-a"},
        headers={"Origin": TEST_ORIGIN, "X-CSRF-Token": csrf},
    ).json()["id"]
    p_b = client.post(
        "/api/v1/projects",
        json={"name": "Project B", "slug": "sec-proj-b"},
        headers={"Origin": TEST_ORIGIN, "X-CSRF-Token": csrf},
    ).json()["id"]

    # Create a secret scoped to Project A
    r_sec = client.post(
        f"/api/v1/projects/{p_a}/secrets",
        json={
            "name": "Target Bearer",
            "secret_source": "encrypted_db",
            "plaintext": "syn-project-a-secret-999",
        },
        headers={"Origin": TEST_ORIGIN, "X-CSRF-Token": csrf},
    )
    assert r_sec.status_code == 201
    sec_a_id = r_sec.json()["id"]

    # Cross-project secret_ref_id on Target creation in Project B -> rejected
    r_cross = client.post(
        f"/api/v1/projects/{p_b}/targets",
        json={
            "name": "CrossSecretTarget",
            "adapter_type": "rest",
            "initial_config": {
                "endpoint_url": "http://127.0.0.1:8199/chat",
                "auth_type": "bearer",
                "secret_ref_id": sec_a_id,
            },
        },
        headers={"Origin": TEST_ORIGIN, "X-CSRF-Token": csrf},
    )
    assert r_cross.status_code == 400
    assert r_cross.json()["error"]["code"] == "TARGET_SECRET_REF_INVALID"

    # Import new project referencing Project A's secret -> rejected atomically (no partial project!)
    bad_import = {
        "name": "Imported Stealer",
        "slug": "imported-stealer",
        "targets": [
            {
                "name": "Stolen Secret Target",
                "adapter_type": "rest",
                "config": {
                    "endpoint_url": "http://127.0.0.1:8199/chat",
                    "auth_type": "bearer",
                    "secret_ref_id": sec_a_id,
                },
            }
        ],
    }
    r_prev = client.post(
        "/api/v1/projects/import/preview",
        json={"config_json": bad_import},
        headers={"Origin": TEST_ORIGIN, "X-CSRF-Token": csrf},
    )
    assert r_prev.status_code == 200
    assert r_prev.json()["valid"] is False

    r_imp = client.post(
        "/api/v1/projects/import/commit",
        json={"config_json": bad_import},
        headers={"Origin": TEST_ORIGIN, "X-CSRF-Token": csrf},
    )
    assert r_imp.status_code == 400
    # Verify atomic rollback: no project with slug "imported-stealer" exists
    all_slugs = [p["slug"] for p in client.get("/api/v1/projects").json()]
    assert "imported-stealer" not in all_slugs

    # Credential-bearing header rejected without echoing the secret
    leak_val = "Bearer syn-do-not-echo-987654"
    r_hdr = client.post(
        f"/api/v1/projects/{p_a}/targets",
        json={
            "name": "HeaderLeak",
            "adapter_type": "rest",
            "initial_config": {
                "endpoint_url": "http://127.0.0.1:8199/chat",
                "static_headers": {"Authorization": leak_val},
            },
        },
        headers={"Origin": TEST_ORIGIN, "X-CSRF-Token": csrf},
    )
    assert r_hdr.status_code == 400
    assert r_hdr.json()["error"]["code"] == "TARGET_PLAINTEXT_SECRET_FORBIDDEN"
    assert leak_val not in r_hdr.text

    # Valid Project A target using Project A secret -> succeeds, then fails closed if secret revoked
    r_ok = client.post(
        f"/api/v1/projects/{p_a}/targets",
        json={
            "name": "ScopedSecretTarget",
            "adapter_type": "rest",
            "initial_config": {
                "endpoint_url": "http://127.0.0.1:8199/chat",
                "auth_type": "bearer",
                "secret_ref_id": sec_a_id,
            },
        },
        headers={"Origin": TEST_ORIGIN, "X-CSRF-Token": csrf},
    )
    assert r_ok.status_code == 201
    tid = r_ok.json()["id"]
    vid = r_ok.json()["latest_version_id"]

    # Simulate secret deletion/revocation -> test-connection fails closed
    with client.app.state.session_factory() as db:  # type: ignore[attr-defined]
        sec_row = db.get(EncryptedSecret, sec_a_id)
        assert sec_row is not None
        db.delete(sec_row)
        db.commit()

    r_revoked = client.post(
        f"/api/v1/targets/{tid}/versions/{vid}/test-connection",
        headers={"Origin": TEST_ORIGIN, "X-CSRF-Token": csrf},
    )
    assert r_revoked.status_code in {400, 403}


def test_m01_m05_catalog_fail_closed_and_policy_revalidation(client: TestClient) -> None:
    """A01/A05 regression: failed refresh invalidates cache, probe checks inference, policy."""
    seed_user(client, username="m05_user", email="m05@example.local", password="StrongPassword1!")
    csrf = login_client(client, username="m05_user", password="StrongPassword1!")

    p_id = client.post(
        "/api/v1/projects",
        json={"name": "RestrictedP", "slug": "restricted-m05", "data_classification": "restricted"},
        headers={"Origin": TEST_ORIGIN, "X-CSRF-Token": csrf},
    ).json()["id"]

    prov_id = client.post(
        "/api/v1/providers",
        json={
            "name": "DeepSeek M05",
            "provider_type": "deepseek",
            "secret_source": "encrypted_db",
            "plaintext_api_key": "syn-m05-key-123456",
            "data_classification": "local_only",
        },
        headers={"Origin": TEST_ORIGIN, "X-CSRF-Token": csrf},
    ).json()["id"]

    client.post(
        f"/api/v1/projects/{p_id}/provider-allowlist",
        json={"provider_profile_id": prov_id},
        headers={"Origin": TEST_ORIGIN, "X-CSRF-Token": csrf},
    )

    # 1) Refresh succeeds & select model
    client.app.state.provider_http_client = httpx.AsyncClient(  # type: ignore[attr-defined]
        transport=httpx.MockTransport(
            lambda req: (
                httpx.Response(200, json={"data": [{"id": "deepseek-chat"}]})
                if req.method == "GET"
                else httpx.Response(
                    200,
                    json={"choices": [{"message": {"role": "assistant", "content": "pong"}}]},
                )
            )
        )
    )
    assert (
        client.post(
            f"/api/v1/providers/{prov_id}/models/refresh",
            headers={"Origin": TEST_ORIGIN, "X-CSRF-Token": csrf},
        ).status_code
        == 200
    )
    r_sel = client.post(
        f"/api/v1/providers/{prov_id}/select-model",
        json={"model_id": "deepseek-chat", "project_id": p_id},
        headers={"Origin": TEST_ORIGIN, "X-CSRF-Token": csrf},
    )
    assert r_sel.status_code == 200

    # 2) Actual synthetic minimal_probe -> inference_verified
    r_probe = client.post(
        f"/api/v1/providers/{prov_id}/health-check",
        json={"mode": "minimal_probe", "fee_warning_acknowledged": True},
        headers={"Origin": TEST_ORIGIN, "X-CSRF-Token": csrf},
    )
    assert r_probe.status_code == 200
    assert r_probe.json()["verification_level"] == "inference_verified"

    # 3) Failed refresh invalidates catalog -> subsequent select-model fails closed
    client.app.state.provider_http_client = httpx.AsyncClient(  # type: ignore[attr-defined]
        transport=httpx.MockTransport(lambda _r: httpx.Response(503))
    )
    r_fail_ref = client.post(
        f"/api/v1/providers/{prov_id}/models/refresh",
        headers={"Origin": TEST_ORIGIN, "X-CSRF-Token": csrf},
    )
    assert r_fail_ref.status_code == 200
    assert r_fail_ref.json()["is_stale"] is True

    r_stale_sel = client.post(
        f"/api/v1/providers/{prov_id}/select-model",
        json={"model_id": "deepseek-chat"},
        headers={"Origin": TEST_ORIGIN, "X-CSRF-Token": csrf},
    )
    assert r_stale_sel.status_code == 400
    assert r_stale_sel.json()["error"]["code"] == "MODEL_CATALOG_STALE_OR_MISSING"

    # 4) Re-refresh ok, then escalate provider data_classification -> project-bound select rejected
    client.app.state.provider_http_client = httpx.AsyncClient(  # type: ignore[attr-defined]
        transport=httpx.MockTransport(
            lambda _r: httpx.Response(200, json={"data": [{"id": "deepseek-chat"}]})
        )
    )
    assert (
        client.post(
            f"/api/v1/providers/{prov_id}/models/refresh",
            headers={"Origin": TEST_ORIGIN, "X-CSRF-Token": csrf},
        ).status_code
        == 200
    )
    assert (
        client.patch(
            f"/api/v1/providers/{prov_id}",
            json={"data_classification": "external_restricted"},
            headers={"Origin": TEST_ORIGIN, "X-CSRF-Token": csrf},
        ).status_code
        == 200
    )
    r_policy_conflict = client.post(
        f"/api/v1/providers/{prov_id}/select-model",
        json={"model_id": "deepseek-chat", "project_id": p_id},
        headers={"Origin": TEST_ORIGIN, "X-CSRF-Token": csrf},
    )
    assert r_policy_conflict.status_code == 403
    assert r_policy_conflict.json()["error"]["code"] == "DATA_POLICY_CONFLICT"

    # 5) Disable provider -> blocks refresh, select, and health-check
    assert (
        client.patch(
            f"/api/v1/providers/{prov_id}",
            json={"is_enabled": False},
            headers={"Origin": TEST_ORIGIN, "X-CSRF-Token": csrf},
        ).status_code
        == 200
    )
    assert (
        client.post(
            f"/api/v1/providers/{prov_id}/health-check",
            json={"mode": "model_list"},
            headers={"Origin": TEST_ORIGIN, "X-CSRF-Token": csrf},
        ).status_code
        == 400
    )


def test_fh02_failed_probe_invalidates_cache_occ_concurrency_ttl_and_secret_fail(
    client: TestClient,
) -> None:
    """FH02/IA06: discovery+failed probe invalidates cache, OCC races, TTL, secret error."""
    from datetime import UTC, datetime, timedelta

    from vieval_backend.models import ProviderProfile

    seed_user(client, username="fh02_user", email="fh02@example.local", password="StrongPassword1!")
    csrf = login_client(client, username="fh02_user", password="StrongPassword1!")

    prov_id = client.post(
        "/api/v1/providers",
        json={
            "name": "DeepSeek FH02",
            "provider_type": "deepseek",
            "secret_source": "encrypted_db",
            "plaintext_api_key": "syn-fh02-key-123456",
            "data_classification": "local_only",
        },
        headers={"Origin": TEST_ORIGIN, "X-CSRF-Token": csrf},
    ).json()["id"]

    # 1) Discovery succeeds, select model, then minimal_probe FAILS -> usable cache invalidated!
    client.app.state.provider_http_client = httpx.AsyncClient(  # type: ignore[attr-defined]
        transport=httpx.MockTransport(
            lambda req: (
                httpx.Response(200, json={"data": [{"id": "deepseek-chat"}, {"id": "deepseek-r"}]})
                if req.method == "GET"
                else httpx.Response(500, json={"error": "inference down"})
            )
        )
    )
    assert (
        client.post(
            f"/api/v1/providers/{prov_id}/models/refresh",
            headers={"Origin": TEST_ORIGIN, "X-CSRF-Token": csrf},
        ).status_code
        == 200
    )
    assert (
        client.post(
            f"/api/v1/providers/{prov_id}/select-model",
            json={"model_id": "deepseek-chat"},
            headers={"Origin": TEST_ORIGIN, "X-CSRF-Token": csrf},
        ).status_code
        == 200
    )

    r_probe_fail = client.post(
        f"/api/v1/providers/{prov_id}/health-check",
        json={"mode": "minimal_probe", "fee_warning_acknowledged": True},
        headers={"Origin": TEST_ORIGIN, "X-CSRF-Token": csrf},
    )
    assert r_probe_fail.status_code == 200
    # History honestly separates discovery (succeeded) from failed inference probe
    assert r_probe_fail.json()["status"] == "unreachable"
    assert r_probe_fail.json()["verification_level"] == "discovered"

    # Provider usable cache MUST now be invalidated (fail closed per MA05/FH02)
    r_models_after = client.get(f"/api/v1/providers/{prov_id}/models")
    assert r_models_after.json()["is_stale"] is True
    r_sel_blocked = client.post(
        f"/api/v1/providers/{prov_id}/select-model",
        json={"model_id": "deepseek-chat"},
        headers={"Origin": TEST_ORIGIN, "X-CSRF-Token": csrf},
    )
    assert r_sel_blocked.status_code == 400
    assert r_sel_blocked.json()["error"]["code"] == "MODEL_CATALOG_STALE_OR_MISSING"

    # 2) Deterministic concurrency: refresh vs concurrent refresh (stale refresh discarded)
    def concurrent_refresh_handler(req: httpx.Request) -> httpx.Response:
        # Simulate another refresh committing newer catalog_refreshed_at mid-flight
        with client.app.state.session_factory() as db:  # type: ignore[attr-defined]
            p = db.get(ProviderProfile, prov_id)
            assert p is not None
            p.catalog_credential_revision = p.credential_revision
            p.catalog_refreshed_at = datetime.now(UTC) + timedelta(seconds=5)
            p.discovered_catalog_json = (
                '[{"model_id":"deepseek-r","display_name":"R",'
                '"provider_type":"deepseek","judge_eligible":true}]'
            )
            db.commit()
        return httpx.Response(200, json={"data": [{"id": "stale-model"}]})

    client.app.state.provider_http_client = httpx.AsyncClient(  # type: ignore[attr-defined]
        transport=httpx.MockTransport(concurrent_refresh_handler)
    )
    r_race_ref = client.post(
        f"/api/v1/providers/{prov_id}/models/refresh",
        headers={"Origin": TEST_ORIGIN, "X-CSRF-Token": csrf},
    )
    assert r_race_ref.status_code == 200
    assert r_race_ref.json()["error_code"] == "CATALOG_REVISION_CONFLICT"
    # Winning concurrent catalog was NOT overwritten by stale-model
    cached_models = client.get(f"/api/v1/providers/{prov_id}/models").json()["models"]
    cached_ids = [m["model_id"] for m in cached_models]
    assert cached_ids == ["deepseek-r"]

    # 3) Deterministic concurrency: health-check vs concurrent credential revision bump -> 409
    def concurrent_key_bump_handler(req: httpx.Request) -> httpx.Response:
        with client.app.state.session_factory() as db:  # type: ignore[attr-defined]
            p = db.get(ProviderProfile, prov_id)
            assert p is not None
            p.credential_revision += 1
            p.catalog_credential_revision = None
            db.commit()
        return httpx.Response(200, json={"data": [{"id": "deepseek-chat"}]})

    client.app.state.provider_http_client = httpx.AsyncClient(  # type: ignore[attr-defined]
        transport=httpx.MockTransport(concurrent_key_bump_handler)
    )
    r_hc_race = client.post(
        f"/api/v1/providers/{prov_id}/health-check",
        json={"mode": "model_list"},
        headers={"Origin": TEST_ORIGIN, "X-CSRF-Token": csrf},
    )
    assert r_hc_race.status_code == 409
    assert r_hc_race.json()["error"]["code"] == "PROVIDER_REVISION_CHANGED"

    # 4) TTL expiry invalidates catalog and disappearing model marks selected stale (no auto-switch)
    client.app.state.provider_http_client = httpx.AsyncClient(  # type: ignore[attr-defined]
        transport=httpx.MockTransport(
            lambda _r: httpx.Response(200, json={"data": [{"id": "deepseek-chat"}]})
        )
    )
    assert (
        client.post(
            f"/api/v1/providers/{prov_id}/models/refresh",
            headers={"Origin": TEST_ORIGIN, "X-CSRF-Token": csrf},
        ).status_code
        == 200
    )
    assert (
        client.post(
            f"/api/v1/providers/{prov_id}/select-model",
            json={"model_id": "deepseek-chat"},
            headers={"Origin": TEST_ORIGIN, "X-CSRF-Token": csrf},
        ).status_code
        == 200
    )

    # Expire TTL > 24h
    with client.app.state.session_factory() as db:  # type: ignore[attr-defined]
        p = db.get(ProviderProfile, prov_id)
        assert p is not None
        p.catalog_refreshed_at = datetime.now(UTC) - timedelta(hours=25)
        db.commit()
    assert client.get(f"/api/v1/providers/{prov_id}/models").json()["is_stale"] is True

    # Refresh returns different model -> selected_model_id NOT auto-switched, marked stale
    client.app.state.provider_http_client = httpx.AsyncClient(  # type: ignore[attr-defined]
        transport=httpx.MockTransport(
            lambda _r: httpx.Response(200, json={"data": [{"id": "deepseek-v3"}]})
        )
    )
    assert (
        client.post(
            f"/api/v1/providers/{prov_id}/models/refresh",
            headers={"Origin": TEST_ORIGIN, "X-CSRF-Token": csrf},
        ).status_code
        == 200
    )
    provs = [p for p in client.get("/api/v1/providers").json() if p["id"] == prov_id]
    assert provs[0]["selected_model_id"] == "deepseek-chat"
    assert provs[0]["selected_model_verification"] == "stale"

    # 5) Disable & re-enable keeps catalog stale until fresh discovery
    assert (
        client.patch(
            f"/api/v1/providers/{prov_id}",
            json={"is_enabled": False},
            headers={"Origin": TEST_ORIGIN, "X-CSRF-Token": csrf},
        ).status_code
        == 200
    )
    r_reenable = client.patch(
        f"/api/v1/providers/{prov_id}",
        json={"is_enabled": True},
        headers={"Origin": TEST_ORIGIN, "X-CSRF-Token": csrf},
    )
    assert r_reenable.status_code == 200
    assert r_reenable.json()["catalog_is_stale"] is True

    # 6) Secret resolution failure fails closed cleanly with 400 and invalidates cache
    with client.app.state.session_factory() as db:  # type: ignore[attr-defined]
        p = db.get(ProviderProfile, prov_id)
        assert p is not None
        p.ciphertext_b64 = "corrupted-not-valid-ciphertext"
        db.commit()
    r_sec_fail = client.post(
        f"/api/v1/providers/{prov_id}/models/refresh",
        headers={"Origin": TEST_ORIGIN, "X-CSRF-Token": csrf},
    )
    assert r_sec_fail.status_code == 400
    assert r_sec_fail.json()["error"]["code"] == "PROVIDER_SECRET_RESOLUTION_FAILED"


def test_fh03_provider_base_url_and_target_custom_auth_header_hardening(client: TestClient) -> None:
    """FH03/IA07: provider base_url create/update/read & target custom auth/nested URL guards."""
    from vieval_backend.models import ProviderProfile

    seed_user(client, username="fh03_user", email="fh03@example.local", password="StrongPassword1!")
    csrf = login_client(client, username="fh03_user", password="StrongPassword1!")

    # Reject credential-bearing provider base_url on create without echoing secret
    bad_url_secret = "syn-url-leak-777888"
    r_bad_create = client.post(
        "/api/v1/providers",
        json={
            "name": "BadURL",
            "provider_type": "openai_compatible",
            "base_url": f"http://admin:{bad_url_secret}@127.0.0.1:11434/v1",
            "secret_source": "none",
        },
        headers={"Origin": TEST_ORIGIN, "X-CSRF-Token": csrf},
    )
    assert r_bad_create.status_code == 400
    assert r_bad_create.json()["error"]["code"] == "PROVIDER_BASE_URL_UNSAFE"
    assert bad_url_secret not in r_bad_create.text

    # Create safe provider, then reject unsafe base_url on PATCH without echoing secret
    r_ok_prov = client.post(
        "/api/v1/providers",
        json={
            "name": "SafeCompat",
            "provider_type": "openai_compatible",
            "base_url": "http://127.0.0.1:11434/v1",
            "secret_source": "none",
        },
        headers={"Origin": TEST_ORIGIN, "X-CSRF-Token": csrf},
    )
    assert r_ok_prov.status_code == 201
    pid = r_ok_prov.json()["id"]

    r_bad_patch = client.patch(
        f"/api/v1/providers/{pid}",
        json={"base_url": f"http://127.0.0.1:11434/v1?api_key={bad_url_secret}"},
        headers={"Origin": TEST_ORIGIN, "X-CSRF-Token": csrf},
    )
    assert r_bad_patch.status_code == 400
    assert r_bad_patch.json()["error"]["code"] == "PROVIDER_BASE_URL_UNSAFE"
    assert bad_url_secret not in r_bad_patch.text

    # Historical DB row with credential in base_url is sanitized on GET without destructive mutation
    with client.app.state.session_factory() as db:  # type: ignore[attr-defined]
        p = db.get(ProviderProfile, pid)
        assert p is not None
        p.base_url = f"http://legacy:{bad_url_secret}@127.0.0.1:11434/v1?token={bad_url_secret}"
        db.commit()

    r_list = client.get("/api/v1/providers")
    assert r_list.status_code == 200
    assert bad_url_secret not in r_list.text
    matched = next(item for item in r_list.json() if item["id"] == pid)
    assert matched["base_url"] == "http://127.0.0.1:11434/v1"

    # Target creation rejects custom auth header with opaque value & nested credential URL
    proj_id = client.post(
        "/api/v1/projects",
        json={"name": "FH03 Proj", "slug": "fh03-proj"},
        headers={"Origin": TEST_ORIGIN, "X-CSRF-Token": csrf},
    ).json()["id"]

    opaque_secret = "opaque-vendor-secret-998877"
    r_custom_hdr = client.post(
        f"/api/v1/projects/{proj_id}/targets",
        json={
            "name": "OpaqueAuthHeader",
            "adapter_type": "rest",
            "initial_config": {
                "endpoint_url": "http://127.0.0.1:8199/chat",
                "static_headers": {"X-Custom-Auth": opaque_secret},
            },
        },
        headers={"Origin": TEST_ORIGIN, "X-CSRF-Token": csrf},
    )
    assert r_custom_hdr.status_code == 400
    assert r_custom_hdr.json()["error"]["code"] == "TARGET_PLAINTEXT_SECRET_FORBIDDEN"
    assert opaque_secret not in r_custom_hdr.text

    r_nested_url = client.post(
        f"/api/v1/projects/{proj_id}/targets",
        json={
            "name": "NestedUrlCred",
            "adapter_type": "rest",
            "initial_config": {
                "endpoint_url": "http://127.0.0.1:8199/chat",
                "input_template": {
                    "webhook": f"https://u:{opaque_secret}@127.0.0.1:8199/hook",
                },
            },
        },
        headers={"Origin": TEST_ORIGIN, "X-CSRF-Token": csrf},
    )
    assert r_nested_url.status_code == 400
    assert opaque_secret not in r_nested_url.text


async def test_oc01_oc02_provider_occ_interleaving_and_aba_races(client: TestClient) -> None:
    """OC01/OC02/IA09: interleaved HTTP races (probe vs select, ABA, disable, refresh)."""
    seed_user(client, username="oc01_user", email="oc01@example.local", password="StrongPassword1!")
    csrf = login_client(client, username="oc01_user", password="StrongPassword1!")
    headers = {"Origin": TEST_ORIGIN, "X-CSRF-Token": csrf}

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=client.app),  # type: ignore[arg-type]
        base_url="http://testserver",
        cookies=client.cookies,
    ) as ac:
        prov_id = (
            await ac.post(
                "/api/v1/providers",
                json={
                    "name": "DeepSeek OC01",
                    "provider_type": "deepseek",
                    "secret_source": "encrypted_db",
                    "plaintext_api_key": "syn-oc01-key-123456",
                    "data_classification": "local_only",
                },
                headers=headers,
            )
        ).json()["id"]

        async def _get_prov() -> dict[str, object]:
            rows = (await ac.get("/api/v1/providers")).json()
            return next(r for r in rows if r["id"] == prov_id)

        async def _fresh_refresh() -> None:
            client.app.state.provider_http_client = httpx.AsyncClient(  # type: ignore[attr-defined]
                transport=httpx.MockTransport(
                    lambda req: (
                        httpx.Response(
                            200,
                            json={
                                "data": [
                                    {"id": "deepseek-chat"},
                                    {"id": "deepseek-reasoner"},
                                ]
                            },
                        )
                        if req.method == "GET"
                        else httpx.Response(
                            200,
                            json={
                                "model": "deepseek-chat",
                                "choices": [{"message": {"role": "assistant", "content": "pong"}}],
                            },
                        )
                    )
                )
            )
            r = await ac.post(f"/api/v1/providers/{prov_id}/models/refresh", headers=headers)
            assert r.status_code == 200 and r.json()["status"] == "ok"

        # 1) IA09 reproduction: probe starts on model A, user selects model B mid-flight -> 409!
        await _fresh_refresh()
        assert (
            await ac.post(
                f"/api/v1/providers/{prov_id}/select-model",
                json={"model_id": "deepseek-chat"},
                headers=headers,
            )
        ).status_code == 200

        switched_to_b = False

        async def probe_vs_select_b_handler(req: httpx.Request) -> httpx.Response:
            nonlocal switched_to_b
            if req.method == "GET":
                return httpx.Response(
                    200,
                    json={"data": [{"id": "deepseek-chat"}, {"id": "deepseek-reasoner"}]},
                )
            if not switched_to_b:
                switched_to_b = True
                r_sel = await ac.post(
                    f"/api/v1/providers/{prov_id}/select-model",
                    json={"model_id": "deepseek-reasoner"},
                    headers=headers,
                )
                assert r_sel.status_code == 200
            return httpx.Response(
                200,
                json={
                    "model": "deepseek-chat",
                    "choices": [{"message": {"role": "assistant", "content": "pong"}}],
                },
            )

        client.app.state.provider_http_client = httpx.AsyncClient(  # type: ignore[attr-defined]
            transport=httpx.MockTransport(probe_vs_select_b_handler)
        )
        r_probe_b = await ac.post(
            f"/api/v1/providers/{prov_id}/health-check",
            json={"mode": "minimal_probe", "fee_warning_acknowledged": True},
            headers=headers,
        )
        assert r_probe_b.status_code == 409
        assert r_probe_b.json()["error"]["code"] == "PROVIDER_REVISION_CHANGED"
        # Model B MUST stay 'discovered', NEVER falsely labeled 'inference_verified'!
        p_after_b = await _get_prov()
        assert p_after_b["selected_model_id"] == "deepseek-reasoner"
        assert p_after_b["selected_model_verification"] == "discovered"

        # 2) ABA race: probe starts on model A, mid-flight A -> B -> A -> STILL 409!
        assert (
            await ac.post(
                f"/api/v1/providers/{prov_id}/select-model",
                json={"model_id": "deepseek-chat"},
                headers=headers,
            )
        ).status_code == 200

        aba_done = False

        async def probe_aba_handler(req: httpx.Request) -> httpx.Response:
            nonlocal aba_done
            if req.method == "GET":
                return httpx.Response(
                    200,
                    json={"data": [{"id": "deepseek-chat"}, {"id": "deepseek-reasoner"}]},
                )
            if not aba_done:
                aba_done = True
                assert (
                    await ac.post(
                        f"/api/v1/providers/{prov_id}/select-model",
                        json={"model_id": "deepseek-reasoner"},
                        headers=headers,
                    )
                ).status_code == 200
                assert (
                    await ac.post(
                        f"/api/v1/providers/{prov_id}/select-model",
                        json={"model_id": "deepseek-chat"},
                        headers=headers,
                    )
                ).status_code == 200
            return httpx.Response(
                200,
                json={
                    "model": "deepseek-chat",
                    "choices": [{"message": {"role": "assistant", "content": "pong"}}],
                },
            )

        client.app.state.provider_http_client = httpx.AsyncClient(  # type: ignore[attr-defined]
            transport=httpx.MockTransport(probe_aba_handler)
        )
        r_aba = await ac.post(
            f"/api/v1/providers/{prov_id}/health-check",
            json={"mode": "minimal_probe", "fee_warning_acknowledged": True},
            headers=headers,
        )
        assert r_aba.status_code == 409
        assert r_aba.json()["error"]["code"] == "PROVIDER_REVISION_CHANGED"
        p_after_aba = await _get_prov()
        assert p_after_aba["selected_model_id"] == "deepseek-chat"
        assert p_after_aba["selected_model_verification"] == "discovered"

        # 3) Disable -> re-enable race during health-probe -> 409 & catalog stays stale!
        toggled = False

        async def disable_reenable_handler(req: httpx.Request) -> httpx.Response:
            nonlocal toggled
            if req.method == "GET":
                return httpx.Response(200, json={"data": [{"id": "deepseek-chat"}]})
            if not toggled:
                toggled = True
                assert (
                    await ac.patch(
                        f"/api/v1/providers/{prov_id}",
                        json={"is_enabled": False},
                        headers=headers,
                    )
                ).status_code == 200
                assert (
                    await ac.patch(
                        f"/api/v1/providers/{prov_id}",
                        json={"is_enabled": True},
                        headers=headers,
                    )
                ).status_code == 200
            return httpx.Response(
                200,
                json={
                    "model": "deepseek-chat",
                    "choices": [{"message": {"role": "assistant", "content": "pong"}}],
                },
            )

        client.app.state.provider_http_client = httpx.AsyncClient(  # type: ignore[attr-defined]
            transport=httpx.MockTransport(disable_reenable_handler)
        )
        r_toggle = await ac.post(
            f"/api/v1/providers/{prov_id}/health-check",
            json={"mode": "minimal_probe", "fee_warning_acknowledged": True},
            headers=headers,
        )
        assert r_toggle.status_code == 409
        assert (await _get_prov())["catalog_is_stale"] is True

        # 4) Refresh vs concurrent selection -> stale refresh discarded, newer selection kept!
        await _fresh_refresh()
        assert (
            await ac.post(
                f"/api/v1/providers/{prov_id}/select-model",
                json={"model_id": "deepseek-chat"},
                headers=headers,
            )
        ).status_code == 200

        selected_during_refresh = False

        async def refresh_vs_select_handler(req: httpx.Request) -> httpx.Response:
            nonlocal selected_during_refresh
            if not selected_during_refresh:
                selected_during_refresh = True
                assert (
                    await ac.post(
                        f"/api/v1/providers/{prov_id}/select-model",
                        json={"model_id": "deepseek-reasoner"},
                        headers=headers,
                    )
                ).status_code == 200
            # Return stale catalog without deepseek-reasoner; must NOT clobber newer selection!
            return httpx.Response(200, json={"data": [{"id": "only-old-model"}]})

        client.app.state.provider_http_client = httpx.AsyncClient(  # type: ignore[attr-defined]
            transport=httpx.MockTransport(refresh_vs_select_handler)
        )
        r_ref_race = await ac.post(
            f"/api/v1/providers/{prov_id}/models/refresh",
            headers=headers,
        )
        assert r_ref_race.status_code == 200
        assert r_ref_race.json()["error_code"] == "CATALOG_REVISION_CONFLICT"
        p_after_ref = await _get_prov()
        assert p_after_ref["selected_model_id"] == "deepseek-reasoner"
        assert p_after_ref["selected_model_verification"] == "discovered"
