"""Backend configuration using Pydantic Settings (P1.3, L06)."""

from __future__ import annotations

import json
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="VIEVALS_",
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    env: str = "development"
    log_level: str = "INFO"

    database_url: str = "sqlite+pysqlite:///./.vieval_data/dev.db"
    redis_url: str = "redis://127.0.0.1:6388/0"

    master_key: str = ""
    master_key_version: int = 1
    legacy_master_keys: str = "{}"
    allowed_env_secret_refs: str = ""

    cookie_secure: bool = False
    session_cookie_name: str = "vieval_session"
    csrf_cookie_name: str = "vieval_csrf"
    session_idle_minutes: int = 60
    session_absolute_hours: int = 24
    allowed_origins: str = "http://127.0.0.1:5178,http://localhost:5178"

    artifact_root: str = "./.vieval_data/artifacts"
    artifact_max_bytes: int = 10 * 1024 * 1024  # 10 MiB default cap (F04)

    allowed_mock_endpoints: str = ""  # Fail-closed allowlist for Phase 1 mock HTTP targets (F01)
    allow_external_cloud: bool = False  # Phase 2 $0 local-first guard (DR04-C, P2-AC33)
    allowed_local_origins: str = ""  # Explicit authorized local/internal origins (P2.7, DR04-B)
    # Opt-in fail-closed gate for bounded live target runs (P4.3)
    allow_limited_live_execution: bool = False
    # Opt-in fail-closed gate for bounded live LLM-as-Judge runs (P5.1, default False)
    allow_limited_live_judge: bool = False
    live_judge_allowed_origins: str = ""

    @property
    def allowed_origins_list(self) -> list[str]:
        return [o.strip().rstrip("/") for o in self.allowed_origins.split(",") if o.strip()]

    @property
    def allowed_local_origins_list(self) -> list[str]:
        return [o.strip().rstrip("/") for o in self.allowed_local_origins.split(",") if o.strip()]

    @property
    def live_judge_allowed_origins_list(self) -> list[str]:
        return [
            o.strip().rstrip("/") for o in self.live_judge_allowed_origins.split(",") if o.strip()
        ]

    @property
    def allowed_env_secret_refs_set(self) -> frozenset[str]:
        return frozenset(
            item.strip() for item in self.allowed_env_secret_refs.split(",") if item.strip()
        )

    @property
    def allowed_mock_endpoints_list(self) -> list[str]:
        return [u.strip() for u in self.allowed_mock_endpoints.split(",") if u.strip()]

    @property
    def legacy_master_keys_map(self) -> dict[int, str]:
        raw = self.legacy_master_keys.strip() or "{}"
        parsed = json.loads(raw)
        return {int(k): str(v) for k, v in parsed.items()}


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
