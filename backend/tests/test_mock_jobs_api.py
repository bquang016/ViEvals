"""Mock job enqueue, query, and fail-closed endpoint allowlist API tests (P1.5, F01, FA02)."""

from __future__ import annotations

import pytest
from conftest import TEST_ORIGIN, login_client, seed_user
from fastapi.testclient import TestClient


def test_enqueue_and_query_mock_job(client: TestClient) -> None:
    dispatched: list[tuple[str, str]] = []
    client.app.state.mock_job_dispatcher = lambda q, jid: dispatched.append((q, jid))  # type: ignore[attr-defined]

    seed_user(client, username="job_user", email="job@example.local", password="StrongPassword1!")
    csrf = login_client(client, username="job_user", password="StrongPassword1!")
    proj_id = client.post(
        "/api/v1/projects",
        json={"name": "JobProj", "slug": "job-proj"},
        headers={"Origin": TEST_ORIGIN, "X-CSRF-Token": csrf},
    ).json()["id"]

    resp = client.post(
        f"/api/v1/projects/{proj_id}/mock-jobs",
        json={"queue_name": "execution_jobs", "payload": {"message": "ping"}},
        headers={"Origin": TEST_ORIGIN, "X-CSRF-Token": csrf},
    )
    assert resp.status_code == 202
    job_id = resp.json()["id"]
    assert dispatched == [("execution_jobs", job_id)]

    fetched = client.get(f"/api/v1/projects/{proj_id}/mock-jobs/{job_id}")
    assert fetched.status_code == 200
    assert fetched.json()["status"] == "queued"

    # Explicitly configured allowlisted mock endpoint is accepted
    ok_ep = client.post(
        f"/api/v1/projects/{proj_id}/mock-jobs",
        json={
            "queue_name": "execution_jobs",
            "payload": {"mock_endpoint_url": "http://127.0.0.1:8199/mock-chat"},
        },
        headers={"Origin": TEST_ORIGIN, "X-CSRF-Token": csrf},
    )
    assert ok_ep.status_code == 202


@pytest.mark.parametrize(
    "bad_url",
    [
        "http://169.254.169.254/latest/meta-data/",
        "https://api.openai.com/v1/chat/completions",
        "http://127.0.0.1:8100/api/v1/health",
        "file:///etc/passwd",
    ],
)
def test_enqueue_mock_job_rejects_arbitrary_endpoint_urls(client: TestClient, bad_url: str) -> None:
    dispatched: list[tuple[str, str]] = []
    client.app.state.mock_job_dispatcher = lambda q, jid: dispatched.append((q, jid))  # type: ignore[attr-defined]

    seed_user(client, username="ssrf_user", email="ssrf@example.local", password="StrongPassword1!")
    csrf = login_client(client, username="ssrf_user", password="StrongPassword1!")
    proj_id = client.post(
        "/api/v1/projects",
        json={"name": "SsrfProj", "slug": "ssrf-proj"},
        headers={"Origin": TEST_ORIGIN, "X-CSRF-Token": csrf},
    ).json()["id"]

    resp = client.post(
        f"/api/v1/projects/{proj_id}/mock-jobs",
        json={"queue_name": "execution_jobs", "payload": {"mock_endpoint_url": bad_url}},
        headers={"Origin": TEST_ORIGIN, "X-CSRF-Token": csrf},
    )
    assert resp.status_code == 400
    assert resp.json()["error"]["code"] == "MOCK_ENDPOINT_NOT_ALLOWED"
    assert dispatched == []
