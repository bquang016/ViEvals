"""Pytest fixtures for Phase 1 Backend integration tests."""

from __future__ import annotations

import base64
import json
import os
from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from vieval_backend.app import create_app
from vieval_backend.config import Settings
from vieval_backend.db import Base
from vieval_backend.models import User
from vieval_backend.security import hash_password

TEST_ORIGIN = "http://127.0.0.1:5178"


def _gen_key_b64() -> str:
    return base64.urlsafe_b64encode(os.urandom(32)).decode("ascii")


@pytest.fixture()
def test_settings(tmp_path: Path) -> Settings:
    db_file = tmp_path / "test_phase1.db"
    key_v1 = _gen_key_b64()
    key_v2 = _gen_key_b64()
    return Settings(
        env="test",
        database_url=f"sqlite+pysqlite:///{db_file.as_posix()}",
        redis_url="redis://127.0.0.1:6388/0",
        master_key=key_v2,
        master_key_version=2,
        legacy_master_keys=json.dumps({"1": key_v1}),
        allowed_env_secret_refs="SYNTHETIC_ALLOWED_PROVIDER_KEY",
        cookie_secure=False,
        session_idle_minutes=30,
        session_absolute_hours=12,
        allowed_origins=TEST_ORIGIN,
        artifact_root=str(tmp_path / "artifacts"),
        artifact_max_bytes=4096,
        allowed_mock_endpoints="http://127.0.0.1:8199/mock-chat",
    )


@pytest.fixture()
def client(test_settings: Settings) -> Generator[TestClient, None, None]:
    app = create_app(test_settings)
    app.state.skip_redis_health = True
    Base.metadata.create_all(bind=app.state.engine)
    with TestClient(app) as tc:
        yield tc
    app.state.engine.dispose()


def seed_user(
    client: TestClient,
    *,
    username: str,
    email: str,
    password: str,
    can_read_raw_artifacts: bool = False,
) -> User:
    session_factory = client.app.state.session_factory  # type: ignore[attr-defined]
    with session_factory() as db:
        user = User(
            username=username,
            email=email,
            password_hash=hash_password(password),
            is_active=True,
            preferred_locale="vi",
            can_read_raw_artifacts=can_read_raw_artifacts,
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        return user


def login_client(client: TestClient, *, username: str, password: str) -> str:
    csrf_resp = client.get("/api/v1/auth/csrf")
    assert csrf_resp.status_code == 200
    pre_csrf = csrf_resp.json()["csrf_token"]
    resp = client.post(
        "/api/v1/auth/login",
        json={"username": username, "password": password},
        headers={"Origin": TEST_ORIGIN, "X-CSRF-Token": pre_csrf},
    )
    assert resp.status_code == 200
    rotated_csrf: str = resp.json()["csrf_token"]
    assert rotated_csrf != pre_csrf
    return rotated_csrf
