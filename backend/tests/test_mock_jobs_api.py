"""Mock job enqueue & query API tests (P1.5)."""

from __future__ import annotations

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
