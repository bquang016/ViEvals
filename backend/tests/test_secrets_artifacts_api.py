"""API tests for AES-256-GCM SecretStore and ArtifactStore (P1-AC08, P1-AC09, F03, F04)."""

from __future__ import annotations

import base64

import pytest
from conftest import TEST_ORIGIN, login_client, seed_user
from fastapi.testclient import TestClient

from vieval_backend.models import ArtifactRef


def test_secret_store_api_no_plaintext_rotation_and_env_ref_allowlist(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    seed_user(client, username="sec_user", email="sec@example.local", password="StrongPassword1!")
    csrf = login_client(client, username="sec_user", password="StrongPassword1!")
    proj_id = client.post(
        "/api/v1/projects",
        json={"name": "SecProj", "slug": "sec-proj"},
        headers={"Origin": TEST_ORIGIN, "X-CSRF-Token": csrf},
    ).json()["id"]

    synthetic_key = "syn-provider-key-xyz987654"
    create_resp = client.post(
        f"/api/v1/projects/{proj_id}/secrets",
        json={
            "name": "synthetic_judge_key",
            "secret_source": "encrypted_db",
            "plaintext": synthetic_key,
        },
        headers={"Origin": TEST_ORIGIN, "X-CSRF-Token": csrf},
    )
    assert create_resp.status_code == 201
    assert synthetic_key not in create_resp.text
    secret_id = create_resp.json()["id"]
    assert create_resp.json()["key_version"] == 2

    get_resp = client.get(f"/api/v1/projects/{proj_id}/secrets/{secret_id}")
    assert get_resp.status_code == 200
    assert synthetic_key not in get_resp.text

    rot_resp = client.post(
        f"/api/v1/projects/{proj_id}/secrets/{secret_id}/rotate",
        headers={"Origin": TEST_ORIGIN, "X-CSRF-Token": csrf},
    )
    assert rot_resp.status_code == 200
    assert synthetic_key not in rot_resp.text

    # F03: env_ref allowlist positive + negative
    monkeypatch.setenv("SYNTHETIC_ALLOWED_PROVIDER_KEY", "syn-env-ref-secret-555555")
    ok_env = client.post(
        f"/api/v1/projects/{proj_id}/secrets",
        json={
            "name": "allowed_env_secret",
            "secret_source": "env_ref",
            "env_var_name": "SYNTHETIC_ALLOWED_PROVIDER_KEY",
        },
        headers={"Origin": TEST_ORIGIN, "X-CSRF-Token": csrf},
    )
    assert ok_env.status_code == 201
    assert "syn-env-ref-secret-555555" not in ok_env.text

    for forbidden_ref in ("VIEVALS_MASTER_KEY", "POSTGRES_PASSWORD", "PATH", "UNLISTED_KEY"):
        bad_env = client.post(
            f"/api/v1/projects/{proj_id}/secrets",
            json={
                "name": f"bad_{forbidden_ref}",
                "secret_source": "env_ref",
                "env_var_name": forbidden_ref,
            },
            headers={"Origin": TEST_ORIGIN, "X-CSRF-Token": csrf},
        )
        assert bad_env.status_code == 400
        assert bad_env.json()["error"]["code"] == "ENV_REF_NOT_ALLOWED"


def test_artifact_api_ownership_safe_download_limits_and_checksum(client: TestClient) -> None:
    seed_user(
        client,
        username="art_owner",
        email="art1@example.local",
        password="StrongPassword1!",
        can_read_raw_artifacts=False,
    )
    seed_user(
        client,
        username="art_other",
        email="art2@example.local",
        password="StrongPassword1!",
        can_read_raw_artifacts=True,
    )

    csrf = login_client(client, username="art_owner", password="StrongPassword1!")
    proj_id = client.post(
        "/api/v1/projects",
        json={"name": "ArtProj", "slug": "art-proj"},
        headers={"Origin": TEST_ORIGIN, "X-CSRF-Token": csrf},
    ).json()["id"]

    payload_b64 = base64.b64encode(b'{"hello":"world"}').decode("ascii")
    ok_art = client.post(
        f"/api/v1/projects/{proj_id}/artifacts",
        json={"content_base64": payload_b64, "is_raw_sensitive": False},
        headers={"Origin": TEST_ORIGIN, "X-CSRF-Token": csrf},
    )
    assert ok_art.status_code == 201
    art_id = ok_art.json()["id"]

    # Safe download headers (F04)
    dl = client.get(f"/api/v1/artifacts/{art_id}")
    assert dl.status_code == 200
    assert dl.content == b'{"hello":"world"}'
    assert dl.headers.get("x-content-type-options") == "nosniff"
    assert "attachment" in (dl.headers.get("content-disposition") or "")

    # Disallowed content type rejected (F04)
    html_b64 = base64.b64encode(b"<html><script>alert(1)</script></html>").decode("ascii")
    bad_ct = client.post(
        f"/api/v1/projects/{proj_id}/artifacts",
        json={"content_base64": html_b64, "content_type": "text/html"},
        headers={"Origin": TEST_ORIGIN, "X-CSRF-Token": csrf},
    )
    assert bad_ct.status_code == 400
    assert bad_ct.json()["error"]["code"] == "ARTIFACT_VALIDATION_FAILED"

    # Malformed JSON claiming application/json rejected (F04)
    bad_json = client.post(
        f"/api/v1/projects/{proj_id}/artifacts",
        json={"content_base64": html_b64, "content_type": "application/json"},
        headers={"Origin": TEST_ORIGIN, "X-CSRF-Token": csrf},
    )
    assert bad_json.status_code == 400

    # Oversized upload rejected with 413 (F04, test_settings cap is 4096 bytes)
    big_b64 = base64.b64encode(b"x" * 5000).decode("ascii")
    oversized = client.post(
        f"/api/v1/projects/{proj_id}/artifacts",
        json={"content_base64": big_b64, "content_type": "text/plain"},
        headers={"Origin": TEST_ORIGIN, "X-CSRF-Token": csrf},
    )
    assert oversized.status_code == 413
    assert oversized.json()["error"]["code"] == "ARTIFACT_TOO_LARGE"

    # Tampered blob on disk fails checksum verification on download (F04)
    sf = client.app.state.session_factory  # type: ignore[attr-defined]
    store = client.app.state.artifact_store  # type: ignore[attr-defined]
    with sf() as db:
        row = db.get(ArtifactRef, art_id)
        assert row is not None
        (store.root_dir / row.artifact_uri).write_bytes(b'{"tampered":true}')
    tampered_dl = client.get(f"/api/v1/artifacts/{art_id}")
    assert tampered_dl.status_code == 500
    assert tampered_dl.json()["error"]["code"] == "ARTIFACT_INTEGRITY_FAILED"

    # Raw sensitive artifact forbidden for user without can_read_raw_artifacts
    raw_art = client.post(
        f"/api/v1/projects/{proj_id}/artifacts",
        json={"content_base64": payload_b64, "is_raw_sensitive": True},
        headers={"Origin": TEST_ORIGIN, "X-CSRF-Token": csrf},
    ).json()["id"]
    assert client.get(f"/api/v1/artifacts/{raw_art}").status_code == 403

    # Other user cannot access owner's artifact
    client.post(
        "/api/v1/auth/logout",
        headers={"Origin": TEST_ORIGIN, "X-CSRF-Token": csrf},
    )
    login_client(client, username="art_other", password="StrongPassword1!")
    assert client.get(f"/api/v1/artifacts/{raw_art}").status_code == 403
