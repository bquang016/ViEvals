"""Health, readiness, correlation ID, and sanitized error schema tests (P1-AC05, F02)."""

from __future__ import annotations

import logging

import pytest
from conftest import TEST_ORIGIN, login_client, seed_user
from fastapi.testclient import TestClient


def test_health_and_readiness(client: TestClient) -> None:
    r1 = client.get("/api/v1/health")
    assert r1.status_code == 200
    assert r1.json()["status"] == "ok"
    assert "x-correlation-id" in r1.headers

    r2 = client.get("/api/v1/health/ready")
    assert r2.status_code == 200
    assert r2.json()["status"] == "ready"
    assert r2.json()["checks"]["database"] == "ok"
    assert r2.json()["checks"]["secret_store"] == "ok"


def test_standardized_error_envelope_on_validation_and_unauth(client: TestClient) -> None:
    r_unauth = client.get("/api/v1/auth/me")
    assert r_unauth.status_code == 401
    body = r_unauth.json()
    assert body["error"]["code"] == "UNAUTHENTICATED"
    assert body["error"]["correlation_id"]


def test_validation_error_never_leaks_sensitive_input_in_response_or_logs(
    client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    csrf = client.get("/api/v1/auth/csrf").json()["csrf_token"]

    # 1) Malformed login payload with synthetic password (missing username)
    synthetic_pw = "SynSuperSecretPassword!987654"
    r_login = client.post(
        "/api/v1/auth/login",
        json={"password": synthetic_pw},
        headers={"Origin": TEST_ORIGIN, "X-CSRF-Token": csrf, "X-Correlation-ID": "corr_f02_login"},
    )
    assert r_login.status_code == 422
    assert synthetic_pw not in r_login.text
    assert r_login.headers.get("x-correlation-id") == "corr_f02_login"
    err = r_login.json()["error"]
    assert err["code"] == "VALIDATION_ERROR"
    assert err["correlation_id"] == "corr_f02_login"
    assert err["details"]["errors"][0]["loc"] == ["body", "username"]
    assert "input" not in err["details"]["errors"][0]
    assert "ctx" not in err["details"]["errors"][0]
    assert synthetic_pw not in caplog.text

    # 2) Malformed secret payload with synthetic API key (invalid secret_source)
    seed_user(client, username="f02_user", email="f02@example.local", password="StrongPassword1!")
    auth_csrf = login_client(client, username="f02_user", password="StrongPassword1!")
    proj_id = client.post(
        "/api/v1/projects",
        json={"name": "F02Proj", "slug": "f02-proj"},
        headers={"Origin": TEST_ORIGIN, "X-CSRF-Token": auth_csrf},
    ).json()["id"]

    synthetic_api_key = "sk-synthetic-leak-guard-999888777"
    r_sec = client.post(
        f"/api/v1/projects/{proj_id}/secrets",
        json={
            "name": "bad_secret",
            "secret_source": "invalid_source_value",
            "plaintext": synthetic_api_key,
        },
        headers={"Origin": TEST_ORIGIN, "X-CSRF-Token": auth_csrf},
    )
    assert r_sec.status_code == 422
    assert synthetic_api_key not in r_sec.text
    assert synthetic_api_key not in caplog.text
