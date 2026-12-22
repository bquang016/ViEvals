"""Full L06 Auth, Session Lifecycle, CSRF, and Ownership Authz tests (P1-AC06, P1-AC07)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from conftest import TEST_ORIGIN, login_client, seed_user
from fastapi.testclient import TestClient

from vieval_backend.models import UserSession


def test_auth_login_rotation_logout_and_password_change_revocation(client: TestClient) -> None:
    seed_user(client, username="qa_alice", email="alice@example.local", password="StrongPassword1!")

    # Pre-login CSRF required
    csrf_resp = client.get("/api/v1/auth/csrf")
    pre_csrf = csrf_resp.json()["csrf_token"]

    # Missing CSRF header rejected
    bad_login = client.post(
        "/api/v1/auth/login",
        json={"username": "qa_alice", "password": "StrongPassword1!"},
        headers={"Origin": TEST_ORIGIN},
    )
    assert bad_login.status_code == 403
    assert bad_login.json()["error"]["code"] == "CSRF_TOKEN_INVALID"

    # Bad Origin rejected
    bad_origin = client.post(
        "/api/v1/auth/login",
        json={"username": "qa_alice", "password": "StrongPassword1!"},
        headers={"Origin": "http://evil.example", "X-CSRF-Token": pre_csrf},
    )
    assert bad_origin.status_code == 403
    assert bad_origin.json()["error"]["code"] == "CSRF_ORIGIN_REJECTED"

    # Valid login rotates CSRF and sets HttpOnly session cookie
    ok_login = client.post(
        "/api/v1/auth/login",
        json={"username": "qa_alice", "password": "StrongPassword1!"},
        headers={"Origin": TEST_ORIGIN, "X-CSRF-Token": pre_csrf},
    )
    assert ok_login.status_code == 200
    rotated_csrf = ok_login.json()["csrf_token"]
    assert rotated_csrf != pre_csrf
    first_session_id = client.cookies.get("vieval_session")
    assert first_session_id

    # /me succeeds
    me = client.get("/api/v1/auth/me")
    assert me.status_code == 200
    assert me.json()["username"] == "qa_alice"

    # Old pre-login CSRF token fails after rotation
    stale_csrf = client.post(
        "/api/v1/projects",
        json={"name": "P1", "slug": "p1"},
        headers={"Origin": TEST_ORIGIN, "X-CSRF-Token": pre_csrf},
    )
    assert stale_csrf.status_code == 403

    # Change password revokes old session & rotates session + CSRF
    pw_resp = client.post(
        "/api/v1/auth/change-password",
        json={"current_password": "StrongPassword1!", "new_password": "NewStrongPassword2!"},
        headers={"Origin": TEST_ORIGIN, "X-CSRF-Token": rotated_csrf},
    )
    assert pw_resp.status_code == 200
    new_csrf = pw_resp.json()["csrf_token"]
    new_session_id = client.cookies.get("vieval_session")
    assert new_session_id != first_session_id
    assert new_csrf != rotated_csrf

    # Logout revokes current session
    out = client.post(
        "/api/v1/auth/logout",
        headers={"Origin": TEST_ORIGIN, "X-CSRF-Token": new_csrf},
    )
    assert out.status_code == 200
    assert client.get("/api/v1/auth/me").status_code == 401


def test_session_idle_and_absolute_expiry(client: TestClient) -> None:
    seed_user(client, username="qa_bob", email="bob@example.local", password="StrongPassword1!")
    login_client(client, username="qa_bob", password="StrongPassword1!")
    sid = client.cookies.get("vieval_session")
    assert sid

    # Force idle timeout in DB
    sf = client.app.state.session_factory  # type: ignore[attr-defined]
    with sf() as db:
        sess = db.get(UserSession, sid)
        assert sess is not None
        sess.last_seen_at = datetime.now(UTC) - timedelta(minutes=120)
        db.commit()

    r_idle = client.get("/api/v1/auth/me")
    assert r_idle.status_code == 401
    assert r_idle.json()["error"]["code"] == "SESSION_IDLE_EXPIRED"


def test_project_ownership_authorization_positive_and_negative(client: TestClient) -> None:
    seed_user(client, username="owner_1", email="o1@example.local", password="StrongPassword1!")
    seed_user(client, username="owner_2", email="o2@example.local", password="StrongPassword1!")

    csrf_1 = login_client(client, username="owner_1", password="StrongPassword1!")
    created = client.post(
        "/api/v1/projects",
        json={"name": "Owner1 Project", "slug": "owner1-proj"},
        headers={"Origin": TEST_ORIGIN, "X-CSRF-Token": csrf_1},
    )
    assert created.status_code == 201
    proj_id = created.json()["id"]

    # Positive: owner_1 can read own project
    assert client.get(f"/api/v1/projects/{proj_id}").status_code == 200

    # Logout owner_1, login owner_2
    client.post(
        "/api/v1/auth/logout",
        headers={"Origin": TEST_ORIGIN, "X-CSRF-Token": csrf_1},
    )
    login_client(client, username="owner_2", password="StrongPassword1!")

    # Negative: owner_2 receives 403 on owner_1's project
    forbidden = client.get(f"/api/v1/projects/{proj_id}")
    assert forbidden.status_code == 403
    assert forbidden.json()["error"]["code"] == "FORBIDDEN_RESOURCE"


def test_csrf_bootstrap_preserves_active_session_for_multi_tab_safety(client: TestClient) -> None:
    """Calling GET /auth/csrf while authenticated must not clobber active session CSRF (F05)."""
    seed_user(client, username="tab_user", email="tab@example.local", password="StrongPassword1!")
    session_csrf = login_client(client, username="tab_user", password="StrongPassword1!")

    # Simulate a second tab calling GET /auth/csrf while session cookie is active
    second_tab_csrf = client.get("/api/v1/auth/csrf").json()["csrf_token"]
    assert second_tab_csrf == session_csrf

    # First tab's subsequent state-changing request still succeeds
    created = client.post(
        "/api/v1/projects",
        json={"name": "MultiTabProj", "slug": "multitab-proj"},
        headers={"Origin": TEST_ORIGIN, "X-CSRF-Token": session_csrf},
    )
    assert created.status_code == 201


def test_session_absolute_expiry_revokes_session(client: TestClient) -> None:
    seed_user(client, username="abs_user", email="abs@example.local", password="StrongPassword1!")
    login_client(client, username="abs_user", password="StrongPassword1!")
    sid = client.cookies.get("vieval_session")
    assert sid

    sf = client.app.state.session_factory  # type: ignore[attr-defined]
    with sf() as db:
        sess = db.get(UserSession, sid)
        assert sess is not None
        sess.expires_at = datetime.now(UTC) - timedelta(minutes=1)
        db.commit()

    r_exp = client.get("/api/v1/auth/me")
    assert r_exp.status_code == 401
    assert r_exp.json()["error"]["code"] == "SESSION_EXPIRED"
