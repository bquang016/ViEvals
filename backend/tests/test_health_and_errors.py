"""Health, readiness, correlation ID, and standardized error schema tests (P1-AC05)."""

from __future__ import annotations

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
