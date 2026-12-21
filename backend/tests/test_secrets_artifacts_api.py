"""API tests for AES-256-GCM SecretStore and ArtifactStore (P1-AC08, P1-AC09)."""

from __future__ import annotations

import base64

from conftest import TEST_ORIGIN, login_client, seed_user
from fastapi.testclient import TestClient


def test_secret_store_api_no_plaintext_and_rotation(client: TestClient) -> None:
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


def test_artifact_api_ownership_and_raw_access_guard(client: TestClient) -> None:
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

    dl = client.get(f"/api/v1/artifacts/{art_id}")
    assert dl.status_code == 200
    assert dl.content == b'{"hello":"world"}'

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
    assert client.get(f"/api/v1/artifacts/{art_id}").status_code == 403
