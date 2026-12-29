"""Phase 4.2 Backend Trace Integration & Evidence Collection Service (R01-R12, TC01-TC14).

Provides:
- Project-scoped TraceConnector management (decoupled from TargetAdapter, secret-safe)
- Versioned TraceExtractionProfile management (immutable versions, No-code <-> JSON parity)
- Bounded async trace collection & re-fetch WITHOUT replaying target chatbot
- Immutable TurnTraceEvidence history preservation & idempotency
- Offline JSON/JSONL trace import preview & commit
- Run trace summary & per-turn trace history reads
"""

from __future__ import annotations

import hashlib
import json
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

import httpx
from pydantic import ValidationError
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from vieval_backend.errors import AppError
from vieval_backend.execution_service import _lock_row, append_run_event, relay_outbox_events
from vieval_backend.models import (
    ArtifactRef,
    CaseExecution,
    EncryptedSecret,
    OutboxEvent,
    Run,
    TraceConnector,
    TraceExtractionProfile,
    TurnAttempt,
    TurnExecution,
    TurnTraceEvidence,
)
from vieval_core.artifacts import LocalFilesystemArtifactStore
from vieval_core.network_guard import NetworkPolicy
from vieval_core.trace_collector import (
    LIVE_TRACE_CONNECTOR_TYPES,
    LIVE_TRACE_LOCKED_P42,
    TraceConnectorConfig,
    TraceCorrelationQuery,
    TraceExtractionProfileConfig,
    build_default_langfuse_extraction_profile,
    build_trace_connector,
    compute_extraction_profile_hash,
    extract_and_normalize_trace,
    parse_offline_trace_import,
    sha256_bytes,
)


def _utcnow() -> datetime:
    return datetime.now(UTC)


def _acquire_trace_ownership_lock(db: Session, *, run_id: str, trace_id: str | None) -> None:
    """Serialize cross-turn ownership claims for (run_id, trace_id) via PG advisory xact lock (H02).

    Lock ordering invariant across all callers:
    1. Row lock on TurnExecution (`_lock_row`)
    2. Transaction-scoped advisory lock on `(run_id, trace_id)`
    Automatically released on COMMIT or ROLLBACK; zero schema changes required.
    """
    if not trace_id:
        return
    bind = db.get_bind()
    if bind is not None and bind.dialect.name == "postgresql":
        digest = hashlib.sha256(f"vieval:trace_owner:{run_id}:{trace_id}".encode()).digest()
        lock_key = int.from_bytes(digest[:8], "big", signed=True)
        db.execute(text("SELECT pg_advisory_xact_lock(:lock_key)"), {"lock_key": lock_key})


def _check_trace_id_ownership_conflict(
    db: Session,
    *,
    run_id: str,
    turn: TurnExecution,
    trace_id: str | None,
    allow_self_rebind: bool = False,
) -> str | None:
    """Verify under lock that `trace_id` does not contradict `turn` or belong to another turn."""
    if not trace_id:
        return None
    if not allow_self_rebind and turn.trace_ref_id and turn.trace_ref_id != trace_id:
        return "contradictory_trace_id"
    other_turn_owner = db.execute(
        select(TurnExecution.id)
        .where(
            TurnExecution.run_id == run_id,
            TurnExecution.id != turn.id,
            TurnExecution.trace_ref_id == trace_id,
        )
        .limit(1)
    ).scalar_one_or_none()
    if other_turn_owner is not None:
        return "trace_id_owned_by_other_turn"
    other_ev_owner = db.execute(
        select(TurnTraceEvidence.turn_execution_id)
        .where(
            TurnTraceEvidence.run_id == run_id,
            TurnTraceEvidence.turn_execution_id != turn.id,
            TurnTraceEvidence.matched_trace_id == trace_id,
        )
        .limit(1)
    ).scalar_one_or_none()
    if other_ev_owner is not None:
        return "trace_id_owned_by_other_turn"
    return None


def _validate_project_secret_ref(
    db: Session, *, project_id: str, secret_ref_id: str | None
) -> EncryptedSecret | None:
    if not secret_ref_id:
        return None
    sec = db.get(EncryptedSecret, secret_ref_id)
    if sec is None or sec.project_id != project_id:
        raise AppError(
            status_code=400,
            code="TRACE_SECRET_REF_INVALID",
            message="Referenced secret does not exist in this project.",
        )
    return sec


def validate_trace_connector_config(raw: dict[str, Any]) -> TraceConnectorConfig:
    try:
        cfg = TraceConnectorConfig.model_validate(raw)
    except ValidationError as exc:
        safe_locs = [
            ".".join(str(p) for p in err.get("loc", ())) or "config" for err in exc.errors()
        ]
        raise AppError(
            status_code=422,
            code="TRACE_CONNECTOR_CONFIG_INVALID",
            message="Trace connector configuration validation failed.",
            details={"fields": safe_locs[:10], "error_count": len(exc.errors())},
        ) from exc
    if (
        cfg.connector_type not in LIVE_TRACE_CONNECTOR_TYPES
        and cfg.allow_live_calls
        and LIVE_TRACE_LOCKED_P42
    ):
        raise AppError(
            status_code=400,
            code="LIVE_TRACE_LOCKED_P42",
            message="Live Langfuse/cloud trace calls are locked in Phase 4.2 ($0 policy).",
        )
    return cfg


def validate_trace_extraction_profile_config(raw: dict[str, Any]) -> TraceExtractionProfileConfig:
    try:
        return TraceExtractionProfileConfig.model_validate(raw)
    except ValidationError as exc:
        safe_locs = [
            ".".join(str(p) for p in err.get("loc", ())) or "config" for err in exc.errors()
        ]
        raise AppError(
            status_code=422,
            code="TRACE_PROFILE_CONFIG_INVALID",
            message="Trace extraction profile configuration validation failed.",
            details={"fields": safe_locs[:10], "error_count": len(exc.errors())},
        ) from exc


# --- TraceConnector CRUD ---


def create_trace_connector(
    db: Session,
    *,
    project_id: str,
    user_id: str,
    name: str,
    connector_type: str,
    base_url: str | None,
    secret_ref_id: str | None,
    config: dict[str, Any],
) -> TraceConnector:
    _validate_project_secret_ref(db, project_id=project_id, secret_ref_id=secret_ref_id)
    merged_cfg = dict(config)
    merged_cfg["connector_type"] = connector_type
    if base_url is not None:
        merged_cfg["base_url"] = base_url
    validated = validate_trace_connector_config(merged_cfg)

    row = TraceConnector(
        project_id=project_id,
        name=name.strip(),
        connector_type=validated.connector_type,
        base_url=validated.base_url,
        secret_ref_id=secret_ref_id,
        config_json=validated.model_dump_json(),
        is_active=True,
        created_by=user_id,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def update_trace_connector(
    db: Session,
    *,
    project_id: str,
    connector_id: str,
    name: str | None = None,
    base_url: str | None = None,
    secret_ref_id: str | None = None,
    clear_secret_ref: bool = False,
    config: dict[str, Any] | None = None,
    is_active: bool | None = None,
) -> TraceConnector:
    row = db.get(TraceConnector, connector_id)
    if row is None or row.project_id != project_id:
        raise AppError(
            status_code=404,
            code="TRACE_CONNECTOR_NOT_FOUND",
            message="Trace connector not found in this project.",
        )

    existing_cfg = json.loads(row.config_json or "{}")
    if config is not None:
        merged_cfg = {**existing_cfg, **config}
    else:
        merged_cfg = dict(existing_cfg)
    if base_url is not None:
        merged_cfg["base_url"] = base_url
    merged_cfg["connector_type"] = merged_cfg.get("connector_type", row.connector_type)
    validated = validate_trace_connector_config(merged_cfg)

    if clear_secret_ref:
        row.secret_ref_id = None
    elif secret_ref_id is not None:
        _validate_project_secret_ref(db, project_id=project_id, secret_ref_id=secret_ref_id)
        row.secret_ref_id = secret_ref_id

    if name is not None:
        row.name = name.strip()
    row.connector_type = validated.connector_type
    row.base_url = validated.base_url
    row.config_json = validated.model_dump_json()
    if is_active is not None:
        row.is_active = is_active
    row.updated_at = _utcnow()
    db.commit()
    db.refresh(row)
    return row


def check_trace_connector_health(
    db: Session,
    *,
    project_id: str,
    connector_id: str,
    allowed_local_origins: list[str] | None = None,
) -> dict[str, Any]:
    row = db.get(TraceConnector, connector_id)
    if row is None or row.project_id != project_id:
        raise AppError(
            status_code=404,
            code="TRACE_CONNECTOR_NOT_FOUND",
            message="Trace connector not found in this project.",
        )
    cfg = TraceConnectorConfig.model_validate(json.loads(row.config_json or "{}"))
    is_live = cfg.connector_type in LIVE_TRACE_CONNECTOR_TYPES
    origins = list(allowed_local_origins or [])
    if is_live and cfg.base_url:
        origins.append(cfg.base_url)
    policy = NetworkPolicy(
        allow_external_cloud=is_live,
        allowed_origins=origins,
    )
    connector = build_trace_connector(cfg, policy=policy)
    result = connector.health_check()
    result["connector_id"] = row.id
    result["connector_name"] = row.name
    result["has_secret_ref"] = row.secret_ref_id is not None
    return result


# --- Versioned TraceExtractionProfile CRUD ---


def create_trace_extraction_profile_version(
    db: Session,
    *,
    project_id: str,
    user_id: str,
    profile_key: str,
    name: str,
    description: str,
    config: dict[str, Any],
) -> TraceExtractionProfile:
    """Create a new immutable TraceExtractionProfile version (auto-increment version_number)."""
    validated = validate_trace_extraction_profile_config(config)
    cfg_hash = compute_extraction_profile_hash(validated)
    key = profile_key.strip()

    max_ver = db.execute(
        select(func.max(TraceExtractionProfile.version_number)).where(
            TraceExtractionProfile.project_id == project_id,
            TraceExtractionProfile.profile_key == key,
        )
    ).scalar_one()
    next_ver = int(max_ver or 0) + 1

    row = TraceExtractionProfile(
        project_id=project_id,
        profile_key=key,
        version_number=next_ver,
        name=name.strip(),
        description=description.strip(),
        config_json=validated.model_dump_json(),
        config_hash=cfg_hash,
        is_active=True,
        created_by=user_id,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


# --- Helper: Resolve Frozen Trace Config for a Run ---


def build_run_trace_config_snapshot(
    db: Session,
    *,
    project_id: str,
    trace_connector_id: str | None,
    trace_extraction_profile_id: str | None,
) -> dict[str, Any] | None:
    """Resolve and freeze TraceConnector + TraceExtractionProfile into Run.config_snapshot_json."""
    if not trace_connector_id and not trace_extraction_profile_id:
        return None

    connector_snap: dict[str, Any] | None = None
    if trace_connector_id:
        conn = db.get(TraceConnector, trace_connector_id)
        if conn is None or conn.project_id != project_id or not conn.is_active:
            raise AppError(
                status_code=404,
                code="TRACE_CONNECTOR_NOT_FOUND",
                message="Selected trace connector does not exist or is inactive in this project.",
            )
        cfg = TraceConnectorConfig.model_validate(json.loads(conn.config_json or "{}"))
        if (
            cfg.connector_type not in LIVE_TRACE_CONNECTOR_TYPES
            and cfg.allow_live_calls
            and LIVE_TRACE_LOCKED_P42
        ):
            raise AppError(
                status_code=400,
                code="LIVE_TRACE_LOCKED_P42",
                message="Live Langfuse/cloud trace calls are locked in Phase 4.2 ($0 policy).",
            )
        connector_snap = {
            "connector_id": conn.id,
            "name": conn.name,
            "connector_type": conn.connector_type,
            "has_secret_ref": conn.secret_ref_id is not None,
            "config": cfg.model_dump(mode="json"),
        }

    profile_snap: dict[str, Any]
    if trace_extraction_profile_id:
        prof = db.get(TraceExtractionProfile, trace_extraction_profile_id)
        if prof is None or prof.project_id != project_id:
            raise AppError(
                status_code=404,
                code="TRACE_PROFILE_NOT_FOUND",
                message="Selected trace extraction profile does not exist in this project.",
            )
        p_cfg = TraceExtractionProfileConfig.model_validate(json.loads(prof.config_json or "{}"))
        profile_snap = {
            "profile_id": prof.id,
            "profile_key": prof.profile_key,
            "version_number": prof.version_number,
            "name": prof.name,
            "config_hash": prof.config_hash,
            "config": p_cfg.model_dump(mode="json"),
        }
    else:
        default_prof = build_default_langfuse_extraction_profile()
        profile_snap = {
            "profile_id": None,
            "profile_key": "default_langfuse_preset",
            "version_number": 1,
            "name": "Default Langfuse Extraction Preset",
            "config_hash": compute_extraction_profile_hash(default_prof),
            "config": default_prof.model_dump(mode="json"),
        }

    return {
        "enabled": connector_snap is not None and connector_snap["connector_type"] != "none",
        "connector": connector_snap,
        "extraction_profile": profile_snap,
    }


def build_auto_trace_config_snapshot(
    db: Session,
    *,
    project_id: str,
    run_mode: str,
    target_snapshot: dict[str, Any] | None,
    trace_extraction_profile_id: str | None = None,
) -> dict[str, Any] | None:
    """Zero-config auto-trace for live runs.

    Derives Langflow Monitor from Target or inherits the project's live connector.
    """
    if run_mode != "live":
        return None

    connector_snap: dict[str, Any] | None = None

    # 1. Auto-derive Langflow Monitor directly from a Langflow target's base_url + flow_id
    if isinstance(target_snapshot, dict) and target_snapshot.get("adapter_type") == "langflow":
        cfg_ns = target_snapshot.get("config_non_secret")
        if isinstance(cfg_ns, dict):
            raw_base = str(cfg_ns.get("base_url") or cfg_ns.get("endpoint_url") or "").strip()
            flow_id = str(cfg_ns.get("flow_id") or "").strip() or None
            if "/api/v1/run/" in raw_base:
                parts = raw_base.split("/api/v1/run/", 1)
                raw_base = parts[0].rstrip("/")
                if not flow_id and parts[1]:
                    flow_id = parts[1].strip("/").split("/", 1)[0] or None
            if raw_base:
                try:
                    auto_cfg = TraceConnectorConfig(
                        connector_type="langflow_monitor",
                        base_url=raw_base,
                        project_key=flow_id,
                        correlation_strategy="trace_id_then_session_turn",
                        max_poll_attempts=3,
                        allow_live_calls=True,
                    )
                    target_label = target_snapshot.get("target_name") or "Langflow"
                    connector_snap = {
                        "connector_id": None,
                        "name": f"{target_label} (Auto Monitor)",
                        "connector_type": "langflow_monitor",
                        "has_secret_ref": bool(target_snapshot.get("secret_ref_id")),
                        "auto_derived": True,
                        "config": auto_cfg.model_dump(mode="json"),
                    }
                except Exception:
                    connector_snap = None

    # 2. For non-Langflow live targets, inherit the project's most recent active live TraceConnector
    if connector_snap is None:
        live_conn = db.execute(
            select(TraceConnector)
            .where(
                TraceConnector.project_id == project_id,
                TraceConnector.is_active.is_(True),
                TraceConnector.connector_type.in_(sorted(LIVE_TRACE_CONNECTOR_TYPES)),
            )
            .order_by(TraceConnector.updated_at.desc())
            .limit(1)
        ).scalar_one_or_none()
        if live_conn is not None:
            return build_run_trace_config_snapshot(
                db,
                project_id=project_id,
                trace_connector_id=live_conn.id,
                trace_extraction_profile_id=trace_extraction_profile_id,
            )

    if connector_snap is None:
        return None

    default_prof = build_default_langfuse_extraction_profile()
    profile_snap: dict[str, Any]
    if trace_extraction_profile_id:
        prof = db.get(TraceExtractionProfile, trace_extraction_profile_id)
        if prof is not None and prof.project_id == project_id:
            raw_cfg = json.loads(prof.config_json or "{}")
            p_cfg = TraceExtractionProfileConfig.model_validate(raw_cfg)
            profile_snap = {
                "profile_id": prof.id,
                "profile_key": prof.profile_key,
                "version_number": prof.version_number,
                "name": prof.name,
                "config_hash": prof.config_hash,
                "config": p_cfg.model_dump(mode="json"),
            }
        else:
            profile_snap = {
                "profile_id": None,
                "profile_key": "default_langfuse_preset",
                "version_number": 1,
                "name": "Default Full Trace Preset",
                "config_hash": compute_extraction_profile_hash(default_prof),
                "config": default_prof.model_dump(mode="json"),
            }
    else:
        profile_snap = {
            "profile_id": None,
            "profile_key": "default_langfuse_preset",
            "version_number": 1,
            "name": "Default Full Trace Preset",
            "config_hash": compute_extraction_profile_hash(default_prof),
            "config": default_prof.model_dump(mode="json"),
        }

    return {
        "enabled": True,
        "auto_derived": True,
        "connector": connector_snap,
        "extraction_profile": profile_snap,
    }


# --- Helper: Store Raw Trace Artifact ---


def _store_raw_trace_artifact(
    db: Session,
    *,
    artifact_store: LocalFilesystemArtifactStore,
    project_id: str,
    run_id: str,
    user_id: str,
    turn_execution_id: str,
    attempt_no: int,
    raw_bytes: bytes,
    is_valid_json: bool = True,
    prefix: str = "trace",
) -> ArtifactRef:
    art_id = f"{prefix}_{turn_execution_id[:12]}_a{attempt_no}_{uuid.uuid4().hex[:8]}"
    if is_valid_json:
        content_type = "application/json"
    else:
        try:
            raw_bytes.decode("utf-8")
            content_type = "text/plain"
        except UnicodeDecodeError:
            content_type = "application/octet-stream"
    meta = artifact_store.write_bytes(
        project_id=project_id,
        run_id=run_id,
        artifact_id=art_id,
        data=raw_bytes,
        content_type=content_type,
    )
    art = ArtifactRef(
        project_id=project_id,
        storage_backend="filesystem",
        artifact_uri=meta.relative_uri,
        content_type=meta.content_type,
        byte_size=meta.byte_size,
        sha256=meta.sha256,
        is_raw_sensitive=True,
        created_by=user_id,
    )
    db.add(art)
    db.flush()
    return art


# --- Durable Trace Polling State & Epoch Fencing Helpers (F04, IA420-04) ---


def _read_usage_meta(turn: TurnExecution) -> dict[str, Any]:
    if not turn.usage_metadata_json:
        return {}
    try:
        parsed = json.loads(turn.usage_metadata_json)
        return parsed if isinstance(parsed, dict) else {}
    except Exception:
        return {}


def get_trace_poll_state(turn: TurnExecution) -> dict[str, Any]:
    meta = _read_usage_meta(turn)
    state = meta.get("_trace_poll_state")
    return dict(state) if isinstance(state, dict) else {}


def _write_trace_poll_state(turn: TurnExecution, state: dict[str, Any]) -> None:
    meta = _read_usage_meta(turn)
    meta["_trace_poll_state"] = state
    turn.usage_metadata_json = json.dumps(meta, ensure_ascii=False, default=str)


def _build_frozen_epoch_snapshots(
    db: Session,
    *,
    run: Run,
    connector_override_id: str | None = None,
    profile_override_id: str | None = None,
) -> tuple[dict[str, Any] | None, dict[str, Any]]:
    """Freeze connector config & extraction profile snapshot for one collection epoch (F03)."""
    run_snap = json.loads(run.config_snapshot_json or "{}")
    trace_cfg_snap = run_snap.get("trace_config") if isinstance(run_snap, dict) else None

    frozen_connector: dict[str, Any] | None = None
    if connector_override_id:
        conn_row = db.get(TraceConnector, connector_override_id)
        if conn_row is None or conn_row.project_id != run.project_id:
            raise AppError(
                status_code=404,
                code="TRACE_CONNECTOR_NOT_FOUND",
                message="Trace connector not found in this project.",
            )
        cfg = TraceConnectorConfig.model_validate(json.loads(conn_row.config_json or "{}"))
        if (
            cfg.connector_type not in LIVE_TRACE_CONNECTOR_TYPES
            and cfg.allow_live_calls
            and LIVE_TRACE_LOCKED_P42
        ):
            raise AppError(
                status_code=400,
                code="LIVE_TRACE_LOCKED_P42",
                message="Live Langfuse/cloud trace calls are locked in Phase 4.2 ($0 policy).",
            )
        frozen_connector = {
            "connector_id": conn_row.id,
            "name": conn_row.name,
            "connector_type": conn_row.connector_type,
            "has_secret_ref": conn_row.secret_ref_id is not None,
            "config": cfg.model_dump(mode="json"),
        }
    elif isinstance(trace_cfg_snap, dict) and isinstance(trace_cfg_snap.get("connector"), dict):
        conn_node = trace_cfg_snap["connector"]
        cfg = TraceConnectorConfig.model_validate(conn_node.get("config") or {})
        if (
            cfg.connector_type not in LIVE_TRACE_CONNECTOR_TYPES
            and cfg.allow_live_calls
            and LIVE_TRACE_LOCKED_P42
        ):
            raise AppError(
                status_code=400,
                code="LIVE_TRACE_LOCKED_P42",
                message="Live Langfuse/cloud trace calls are locked in Phase 4.2 ($0 policy).",
            )
        frozen_connector = {
            "connector_id": conn_node.get("connector_id"),
            "name": conn_node.get("name"),
            "connector_type": conn_node.get("connector_type") or cfg.connector_type,
            "has_secret_ref": bool(conn_node.get("has_secret_ref", False)),
            "config": cfg.model_dump(mode="json"),
        }

    frozen_profile: dict[str, Any]
    if profile_override_id:
        prof_row = db.get(TraceExtractionProfile, profile_override_id)
        if prof_row is None or prof_row.project_id != run.project_id:
            raise AppError(
                status_code=404,
                code="TRACE_PROFILE_NOT_FOUND",
                message="Trace extraction profile not found in this project.",
            )
        p_cfg = TraceExtractionProfileConfig.model_validate(
            json.loads(prof_row.config_json or "{}")
        )
        frozen_profile = {
            "profile_id": prof_row.id,
            "profile_key": prof_row.profile_key,
            "version_number": prof_row.version_number,
            "name": prof_row.name,
            "config_hash": prof_row.config_hash or compute_extraction_profile_hash(p_cfg),
            "config": p_cfg.model_dump(mode="json"),
        }
    elif isinstance(trace_cfg_snap, dict) and isinstance(
        trace_cfg_snap.get("extraction_profile"), dict
    ):
        prof_node = trace_cfg_snap["extraction_profile"]
        p_cfg = TraceExtractionProfileConfig.model_validate(prof_node.get("config") or {})
        frozen_profile = {
            "profile_id": prof_node.get("profile_id"),
            "profile_key": prof_node.get("profile_key"),
            "version_number": prof_node.get("version_number"),
            "name": prof_node.get("name"),
            "config_hash": prof_node.get("config_hash") or compute_extraction_profile_hash(p_cfg),
            "config": p_cfg.model_dump(mode="json"),
        }
    else:
        default_prof = build_default_langfuse_extraction_profile()
        frozen_profile = {
            "profile_id": None,
            "profile_key": "default_langfuse_preset",
            "version_number": 1,
            "name": "Default Langfuse Extraction Preset",
            "config_hash": compute_extraction_profile_hash(default_prof),
            "config": default_prof.model_dump(mode="json"),
        }

    return frozen_connector, frozen_profile


def init_trace_poll_state(
    turn: TurnExecution,
    *,
    max_poll_attempts: int = 3,
    connector_override_id: str | None = None,
    profile_override_id: str | None = None,
    frozen_connector_snapshot: dict[str, Any] | None = None,
    frozen_profile_snapshot: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Increment monotonic trace_job_epoch and persist frozen epoch snapshots & budget (F03)."""
    prev = get_trace_poll_state(turn)
    new_epoch = int(prev.get("trace_job_epoch") or 0) + 1
    state = {
        "trace_job_epoch": new_epoch,
        "attempts_used": 0,
        "max_poll_attempts": max(1, min(10, int(max_poll_attempts))),
        "connector_override_id": connector_override_id,
        "profile_override_id": profile_override_id,
        "frozen_connector_snapshot": frozen_connector_snapshot,
        "frozen_profile_snapshot": frozen_profile_snapshot,
        "terminal": False,
        "updated_at": _utcnow().isoformat(),
    }
    _write_trace_poll_state(turn, state)
    return state


def finalize_trace_poll_state(
    turn: TurnExecution,
    *,
    bump_epoch: bool = False,
    attempts_used: int | None = None,
) -> dict[str, Any]:
    state = get_trace_poll_state(turn)
    epoch = int(state.get("trace_job_epoch") or 0)
    if bump_epoch:
        epoch += 1
    state["trace_job_epoch"] = max(1, epoch)
    if attempts_used is not None:
        state["attempts_used"] = attempts_used
    state["terminal"] = True
    state["updated_at"] = _utcnow().isoformat()
    _write_trace_poll_state(turn, state)
    return state


def _resolve_turn_session_id(
    run_snap: dict[str, Any],
    case_exec: CaseExecution,
    turn: TurnExecution,
    latest_attempt: TurnAttempt | None,
) -> str:
    """Resolve actual per-turn session identity including mid-case $RESET overrides (IA420-02)."""
    if latest_attempt is not None and latest_attempt.session_id:
        return latest_attempt.session_id
    compiled = run_snap.get("compiled_execution_contract")
    if isinstance(compiled, dict):
        overrides = compiled.get("turn_session_overrides")
        if isinstance(overrides, dict) and overrides.get(turn.id):
            return str(overrides[turn.id])
    return case_exec.session_id


# --- Outbox Helper for Trace Collection Jobs ---


def enqueue_outbox_trace_collection(
    db: Session,
    *,
    run_id: str,
    turn_execution_id: str,
    dedupe_suffix: str,
    poll_attempt: int = 1,
    trace_job_epoch: int | None = None,
    connector_override_id: str | None = None,
    profile_override_id: str | None = None,
    queue_name: str = "execution_jobs",
) -> OutboxEvent | None:
    """Enqueue an async trace collection job atomically via OutboxEvent (never replays target)."""
    dedupe_key = f"trace:{run_id}:{turn_execution_id}:{dedupe_suffix}"
    existing = db.execute(
        select(OutboxEvent).where(OutboxEvent.dedupe_key == dedupe_key)
    ).scalar_one_or_none()
    if existing is not None:
        return existing
    payload: dict[str, Any] = {
        "kind": "collect_trace",
        "run_id": run_id,
        "turn_execution_id": turn_execution_id,
        "poll_attempt": poll_attempt,
    }
    if trace_job_epoch is not None:
        payload["trace_job_epoch"] = trace_job_epoch
    if connector_override_id:
        payload["connector_override_id"] = connector_override_id
    if profile_override_id:
        payload["profile_override_id"] = profile_override_id
    ev = OutboxEvent(
        run_id=run_id,
        queue_name=queue_name,
        payload_json=json.dumps(payload),
        dedupe_key=dedupe_key,
        created_at=_utcnow(),
    )
    db.add(ev)
    db.flush()
    return ev


# --- Core Trace Collection Execution for One Turn (R03, R06-R09, AC01-AC07, IA420-03/04) ---


def collect_trace_for_turn(
    db: Session,
    *,
    turn_execution_id: str,
    artifact_store: LocalFilesystemArtifactStore,
    poll_attempt: int = 1,
    trace_job_epoch: int | None = None,
    connector_override_id: str | None = None,
    profile_override_id: str | None = None,
    allowed_local_origins: list[str] | None = None,
    http_client: httpx.Client | None = None,
) -> dict[str, Any]:
    """Collect, correlate, extract, and persist immutable trace evidence for a single turn.

    - NEVER invokes TargetAdapter or replays the chatbot!
    - Enforces monotonic trace_job_epoch fencing so stale jobs never supersede newer evidence.
    - Tracks durable attempts_used & frozen overrides in PG so worker restarts cannot reset retries.
    - Always persists mandatory lossless raw evidence whenever raw bytes exist (IA420-03).
    """
    turn = _lock_row(db, TurnExecution, TurnExecution.id, turn_execution_id)
    if turn is None:
        return {"status": "not_found", "turn_execution_id": turn_execution_id}

    run = db.get(Run, turn.run_id)
    case_exec = db.get(CaseExecution, turn.case_execution_id)
    if run is None or case_exec is None:
        return {"status": "not_found", "turn_execution_id": turn_execution_id}

    # Durable poll state & stale job fencing (F04, IA420-04)
    poll_state = get_trace_poll_state(turn)
    current_epoch = int(poll_state.get("trace_job_epoch") or 0)
    if trace_job_epoch is not None and current_epoch > 0:
        if trace_job_epoch < current_epoch:
            return {
                "status": "stale_ignored",
                "reason": "stale_trace_job_epoch",
                "turn_execution_id": turn.id,
                "expected_epoch": trace_job_epoch,
                "current_epoch": current_epoch,
            }
        if trace_job_epoch == current_epoch and bool(poll_state.get("terminal", False)):
            return {
                "status": "stale_ignored",
                "reason": "trace_job_already_terminal",
                "turn_execution_id": turn.id,
                "current_epoch": current_epoch,
            }

    # Preserve frozen connector/profile snapshots from durable epoch state across restarts (F03)
    eff_connector_override = connector_override_id or poll_state.get("connector_override_id")
    eff_profile_override = profile_override_id or poll_state.get("profile_override_id")

    run_snap = json.loads(run.config_snapshot_json or "{}")

    frozen_conn_snap = (
        poll_state.get("frozen_connector_snapshot")
        if current_epoch > 0 and isinstance(poll_state.get("frozen_connector_snapshot"), dict)
        else None
    )
    frozen_prof_snap = (
        poll_state.get("frozen_profile_snapshot")
        if current_epoch > 0 and isinstance(poll_state.get("frozen_profile_snapshot"), dict)
        else None
    )

    if frozen_conn_snap is None or frozen_prof_snap is None:
        resolved_conn, resolved_prof = _build_frozen_epoch_snapshots(
            db,
            run=run,
            connector_override_id=eff_connector_override,
            profile_override_id=eff_profile_override,
        )
        if frozen_conn_snap is None:
            frozen_conn_snap = resolved_conn
        if frozen_prof_snap is None:
            frozen_prof_snap = resolved_prof

    connector_id: str | None = None
    connector_cfg: TraceConnectorConfig | None = None
    if isinstance(frozen_conn_snap, dict):
        connector_id = frozen_conn_snap.get("connector_id")
        connector_cfg = TraceConnectorConfig.model_validate(frozen_conn_snap.get("config") or {})
        if (
            connector_cfg.connector_type not in LIVE_TRACE_CONNECTOR_TYPES
            and connector_cfg.allow_live_calls
            and LIVE_TRACE_LOCKED_P42
        ):
            raise AppError(
                status_code=400,
                code="LIVE_TRACE_LOCKED_P42",
                message="Live Langfuse/cloud trace calls are locked in Phase 4.2 ($0 policy).",
            )

    if connector_cfg is None or connector_cfg.connector_type == "none":
        turn.trace_status = "not_configured"
        db.commit()
        return {"status": "not_configured", "turn_execution_id": turn_execution_id}

    profile_id: str | None = frozen_prof_snap.get("profile_id")
    profile_cfg = TraceExtractionProfileConfig.model_validate(frozen_prof_snap.get("config") or {})
    profile_hash = str(
        frozen_prof_snap.get("config_hash") or compute_extraction_profile_hash(profile_cfg)
    )

    if run.run_mode == "live" and connector_cfg.connector_type in {
        "langfuse_mock",
        "generic_json_mock",
    }:
        finalize_trace_poll_state(turn, attempts_used=0)
        return _persist_evidence_snapshot(
            db,
            run=run,
            case_exec=case_exec,
            turn=turn,
            status="missing",
            provenance="none",
            connector_id=connector_id,
            profile_id=profile_id,
            profile_hash=profile_hash,
            matched_trace_id=None,
            correlation_proof={},
            raw_artifact_id=None,
            raw_sha256=None,
            parse_status="unavailable",
            normalized_evidence={},
            normalized_sha256=None,
            missing_flags=[f.field_key for f in profile_cfg.fields if f.enabled and f.required],
            redaction_summary={},
            poll_attempts=0,
            error_code="LIVE_TRACE_SOURCE_REQUIRED",
            error_message=(
                "A live run needs trace evidence from its real target. "
                "The configured connector only supplies mock traces."
            ),
            event_type="trace_missing",
        )

    # Fetch latest TurnAttempt for strict request_correlation_id & attempt_no
    latest_attempt = db.execute(
        select(TurnAttempt)
        .where(TurnAttempt.turn_execution_id == turn.id)
        .order_by(TurnAttempt.attempt_no.desc())
        .limit(1)
    ).scalar_one_or_none()

    req_meta = json.loads(turn.request_metadata_json or "{}")
    resolved_in = json.loads(turn.resolved_input_json or "{}")
    user_input_text = ""
    if isinstance(resolved_in, dict):
        user_input_text = str(
            resolved_in.get("message")
            or resolved_in.get("query")
            or resolved_in.get("input")
            or resolved_in.get("text")
            or ""
        )

    # Extract optional user_id strictly for audit/decoy testing — NEVER for correlation!
    audit_user_id = None
    if isinstance(req_meta, dict):
        audit_user_id = (
            req_meta.get("user_id")
            or req_meta.get("external_user_id")
            or (
                req_meta.get("ticket_context", {}).get("employee_id")
                if isinstance(req_meta.get("ticket_context"), dict)
                else None
            )
        )

    # Authoritative durable attempt counter (survives worker restart / Redis loss — IA420-04, F03)
    if current_epoch == 0:
        poll_state = init_trace_poll_state(
            turn,
            max_poll_attempts=connector_cfg.max_poll_attempts,
            connector_override_id=eff_connector_override,
            profile_override_id=eff_profile_override,
            frozen_connector_snapshot=frozen_conn_snap,
            frozen_profile_snapshot=frozen_prof_snap,
        )
        current_epoch = int(poll_state["trace_job_epoch"])
    else:
        if not isinstance(poll_state.get("frozen_connector_snapshot"), dict):
            poll_state["frozen_connector_snapshot"] = frozen_conn_snap
        if not isinstance(poll_state.get("frozen_profile_snapshot"), dict):
            poll_state["frozen_profile_snapshot"] = frozen_prof_snap
    durable_attempts_used = int(poll_state.get("attempts_used") or 0)
    effective_poll_attempt = max(int(poll_attempt), durable_attempts_used + 1)
    max_polls = int(poll_state.get("max_poll_attempts") or connector_cfg.max_poll_attempts)

    effective_session_id = _resolve_turn_session_id(run_snap, case_exec, turn, latest_attempt)

    query = TraceCorrelationQuery(
        run_id=run.id,
        case_execution_id=case_exec.id,
        turn_execution_id=turn.id,
        turn_index=turn.turn_index,
        attempt_no=latest_attempt.attempt_no
        if latest_attempt is not None
        else max(1, turn.attempt_count),
        session_id=effective_session_id,
        request_correlation_id=(
            latest_attempt.request_correlation_id if latest_attempt is not None else None
        ),
        trace_ref_id=turn.trace_ref_id,
        external_case_key=case_exec.external_case_key,
        conversation_key=case_exec.conversation_key,
        user_id_for_audit_only=str(audit_user_id) if audit_user_id is not None else None,
    )

    # Compute deterministic case ordinal for stress-test missing_every_n simulation
    case_ordinal = 0
    if case_exec.external_case_key:
        digits = "".join(ch for ch in case_exec.external_case_key if ch.isdigit())
        if digits:
            case_ordinal = int(digits[-6:])

    target_snap = run_snap.get("target_version") if isinstance(run_snap, dict) else {}
    target_cfg_non_secret = (
        target_snap.get("config_non_secret") if isinstance(target_snap, dict) else {}
    )
    syn_kind = (
        target_cfg_non_secret.get("synthetic_target_kind")
        if isinstance(target_cfg_non_secret, dict)
        else None
    )

    is_live = connector_cfg.connector_type in LIVE_TRACE_CONNECTOR_TYPES
    origins = list(allowed_local_origins or [])
    if is_live and connector_cfg.base_url:
        origins.append(connector_cfg.base_url)
    policy = NetworkPolicy(
        allow_external_cloud=is_live,
        allowed_origins=origins,
    )
    connector = build_trace_connector(connector_cfg, policy=policy, http_client=http_client)
    fetch_res = connector.fetch_trace(
        query,
        poll_attempt=effective_poll_attempt,
        turn_context={
            "response_preview": turn.response_preview,
            "user_input_text": user_input_text,
            "case_ordinal": case_ordinal,
            "synthetic_target_kind": syn_kind or "generic_synthetic",
        },
    )

    # Persist durable attempt count BEFORE deciding retry vs terminal (IA420-04)
    poll_state["attempts_used"] = effective_poll_attempt
    poll_state["max_poll_attempts"] = max_polls
    poll_state["connector_override_id"] = eff_connector_override
    poll_state["profile_override_id"] = eff_profile_override
    poll_state["updated_at"] = _utcnow().isoformat()

    # Bounded async polling when trace is delayed
    if fetch_res.outcome == "pending_retry":
        if effective_poll_attempt < max_polls:
            turn.trace_status = "polling"
            poll_state["terminal"] = False
            _write_trace_poll_state(turn, poll_state)
            db.commit()
            delay_ms = int(
                connector_cfg.poll_backoff_sec * 1000 * (2 ** (effective_poll_attempt - 1))
            )
            return {
                "status": "retry_poll",
                "turn_execution_id": turn.id,
                "run_id": run.id,
                "trace_job_epoch": current_epoch,
                "next_poll_attempt": effective_poll_attempt + 1,
                "max_poll_attempts": max_polls,
                "connector_override_id": eff_connector_override,
                "profile_override_id": eff_profile_override,
                "delay_ms": min(delay_ms, 30_000),
                "error_code": fetch_res.error_code,
            }
        # Exhausted bounded retries -> persist explicit 'missing' snapshot & mark terminal
        finalize_trace_poll_state(turn, attempts_used=effective_poll_attempt)
        return _persist_evidence_snapshot(
            db,
            run=run,
            case_exec=case_exec,
            turn=turn,
            status="missing",
            provenance=fetch_res.provenance,
            connector_id=connector_id,
            profile_id=profile_id,
            profile_hash=profile_hash,
            matched_trace_id=None,
            correlation_proof=fetch_res.correlation_proof,
            raw_artifact_id=None,
            raw_sha256=None,
            parse_status="unavailable",
            normalized_evidence={},
            normalized_sha256=None,
            missing_flags=[f.field_key for f in profile_cfg.fields if f.enabled and f.required],
            redaction_summary={},
            poll_attempts=effective_poll_attempt,
            error_code=fetch_res.error_code or "TRACE_POLL_EXHAUSTED",
            error_message=fetch_res.error_message
            or f"Trace not found after {effective_poll_attempt} bounded poll attempt(s).",
            event_type="trace_missing",
        )

    if fetch_res.outcome in {"ambiguous", "error", "missing"}:
        finalize_trace_poll_state(turn, attempts_used=effective_poll_attempt)
        final_status = "missing" if fetch_res.outcome == "missing" else "error"
        return _persist_evidence_snapshot(
            db,
            run=run,
            case_exec=case_exec,
            turn=turn,
            status=final_status,
            provenance=fetch_res.provenance,
            connector_id=connector_id,
            profile_id=profile_id,
            profile_hash=profile_hash,
            matched_trace_id=None,
            correlation_proof=fetch_res.correlation_proof,
            raw_artifact_id=None,
            raw_sha256=None,
            parse_status="unavailable",
            normalized_evidence={},
            normalized_sha256=None,
            missing_flags=[f.field_key for f in profile_cfg.fields if f.enabled and f.required],
            redaction_summary={},
            poll_attempts=effective_poll_attempt,
            error_code=fetch_res.error_code or "TRACE_COLLECTION_ERROR",
            error_message=fetch_res.error_message or "Trace collection failed.",
            event_type="trace_missing" if final_status == "missing" else "trace_error",
        )

    # H02: Serialize cross-turn ownership of (run_id, matched_trace_id) across collector & offline.
    # Langflow Monitor uses distinct ID namespaces across HTTP responses, /monitor/transactions,
    # and /monitor/traces (full Span Tree). Allow upgrading the same turn's trace_ref_id while
    # still strictly enforcing cross-turn ownership (trace_id_owned_by_other_turn).
    allow_self_rebind = fetch_res.provenance == "langflow_monitor_live"
    effective_correlation_proof = dict(fetch_res.correlation_proof)
    if fetch_res.matched_trace_id:
        _acquire_trace_ownership_lock(db, run_id=run.id, trace_id=fetch_res.matched_trace_id)
        ownership_err = _check_trace_id_ownership_conflict(
            db,
            run_id=run.id,
            turn=turn,
            trace_id=fetch_res.matched_trace_id,
            allow_self_rebind=allow_self_rebind,
        )
        if ownership_err is not None:
            finalize_trace_poll_state(turn, attempts_used=effective_poll_attempt)
            return _persist_evidence_snapshot(
                db,
                run=run,
                case_exec=case_exec,
                turn=turn,
                status="error",
                provenance=fetch_res.provenance,
                connector_id=connector_id,
                profile_id=profile_id,
                profile_hash=profile_hash,
                matched_trace_id=None,
                correlation_proof={
                    **effective_correlation_proof,
                    "rejected_trace_id": fetch_res.matched_trace_id,
                    "ownership_conflict": ownership_err,
                },
                raw_artifact_id=None,
                raw_sha256=None,
                parse_status="unavailable",
                normalized_evidence={},
                normalized_sha256=None,
                missing_flags=[f.field_key for f in profile_cfg.fields if f.enabled and f.required],
                redaction_summary={},
                poll_attempts=effective_poll_attempt,
                error_code=ownership_err.upper(),
                error_message=(
                    f"Trace ID '{fetch_res.matched_trace_id}' rejected due to {ownership_err}."
                ),
                event_type="trace_error",
            )
        if (
            allow_self_rebind
            and turn.trace_ref_id
            and turn.trace_ref_id != fetch_res.matched_trace_id
        ):
            effective_correlation_proof["previous_trace_ref_id"] = turn.trace_ref_id

    # Found raw trace payload -> extract & normalize
    norm = extract_and_normalize_trace(fetch_res.raw_trace_bytes, profile_cfg)
    final_status = (
        "partial"
        if norm.parse_status in {"malformed_json", "empty", "unavailable"}
        or len(norm.missing_evidence_flags) > 0
        else "collected"
    )

    # Check idempotency against existing current evidence snapshot (AC06)
    existing_curr = db.execute(
        select(TurnTraceEvidence)
        .where(
            TurnTraceEvidence.turn_execution_id == turn.id,
            TurnTraceEvidence.is_current.is_(True),
        )
        .limit(1)
    ).scalar_one_or_none()

    if (
        existing_curr is not None
        and existing_curr.raw_trace_sha256 == norm.raw_sha256
        and existing_curr.extraction_profile_hash == profile_hash
        and existing_curr.status == final_status
        and existing_curr.matched_trace_id == fetch_res.matched_trace_id
    ):
        finalize_trace_poll_state(turn, attempts_used=effective_poll_attempt)
        turn.trace_status = final_status
        if fetch_res.matched_trace_id:
            turn.trace_ref_id = fetch_res.matched_trace_id
        db.commit()
        return {
            "status": final_status,
            "evidence_id": existing_curr.id,
            "collection_attempt_no": existing_curr.collection_attempt_no,
            "idempotent_noop": True,
            "matched_trace_id": existing_curr.matched_trace_id,
            "turn_execution_id": turn.id,
        }

    # Compute next collection attempt number
    max_att = db.execute(
        select(func.max(TurnTraceEvidence.collection_attempt_no)).where(
            TurnTraceEvidence.turn_execution_id == turn.id
        )
    ).scalar_one()
    next_att = int(max_att or 0) + 1

    # Mandatory lossless raw evidence preservation (IA420-03: preserve_raw_trace=False never omits)
    raw_art_id: str | None = None
    if fetch_res.raw_trace_bytes is not None:
        art = _store_raw_trace_artifact(
            db,
            artifact_store=artifact_store,
            project_id=run.project_id,
            run_id=run.id,
            user_id=run.created_by,
            turn_execution_id=turn.id,
            attempt_no=next_att,
            raw_bytes=fetch_res.raw_trace_bytes,
            is_valid_json=(norm.parse_status == "ok"),
        )
        raw_art_id = art.id

    finalize_trace_poll_state(turn, attempts_used=effective_poll_attempt)
    return _persist_evidence_snapshot(
        db,
        run=run,
        case_exec=case_exec,
        turn=turn,
        status=final_status,
        provenance=fetch_res.provenance,
        connector_id=connector_id,
        profile_id=profile_id,
        profile_hash=profile_hash,
        matched_trace_id=fetch_res.matched_trace_id,
        correlation_proof=effective_correlation_proof,
        raw_artifact_id=raw_art_id,
        raw_sha256=norm.raw_sha256,
        parse_status=norm.parse_status,
        normalized_evidence=norm.normalized_evidence,
        normalized_sha256=norm.normalized_sha256,
        missing_flags=norm.missing_evidence_flags,
        redaction_summary=norm.redaction_summary,
        poll_attempts=effective_poll_attempt,
        error_code=norm.error_code,
        error_message=norm.error_message,
        event_type="trace_collected",
        next_attempt_override=next_att,
    )


def _persist_evidence_snapshot(
    db: Session,
    *,
    run: Run,
    case_exec: CaseExecution,
    turn: TurnExecution,
    status: str,
    provenance: str,
    connector_id: str | None,
    profile_id: str | None,
    profile_hash: str | None,
    matched_trace_id: str | None,
    correlation_proof: dict[str, Any],
    raw_artifact_id: str | None,
    raw_sha256: str | None,
    parse_status: str,
    normalized_evidence: dict[str, Any],
    normalized_sha256: str | None,
    missing_flags: list[str],
    redaction_summary: dict[str, Any],
    poll_attempts: int,
    error_code: str | None,
    error_message: str | None,
    event_type: str,
    next_attempt_override: int | None = None,
) -> dict[str, Any]:
    # Preserve all previous evidence snapshots by flipping is_current=False (R12, AC06)
    prev_rows = (
        db.execute(
            select(TurnTraceEvidence).where(
                TurnTraceEvidence.turn_execution_id == turn.id,
                TurnTraceEvidence.is_current.is_(True),
            )
        )
        .scalars()
        .all()
    )
    for pr in prev_rows:
        pr.is_current = False

    if next_attempt_override is not None:
        next_att = next_attempt_override
    else:
        max_att = db.execute(
            select(func.max(TurnTraceEvidence.collection_attempt_no)).where(
                TurnTraceEvidence.turn_execution_id == turn.id
            )
        ).scalar_one()
        next_att = int(max_att or 0) + 1

    ev_row = TurnTraceEvidence(
        run_id=run.id,
        case_execution_id=case_exec.id,
        turn_execution_id=turn.id,
        collection_attempt_no=next_att,
        is_current=True,
        status=status,
        provenance=provenance,
        connector_id=connector_id,
        extraction_profile_id=profile_id,
        extraction_profile_hash=profile_hash,
        matched_trace_id=matched_trace_id,
        correlation_proof_json=json.dumps(correlation_proof, default=str),
        raw_trace_artifact_id=raw_artifact_id,
        raw_trace_sha256=raw_sha256,
        parse_status=parse_status,
        normalized_evidence_json=json.dumps(normalized_evidence, ensure_ascii=False, default=str),
        normalized_sha256=normalized_sha256,
        missing_evidence_flags_json=json.dumps(missing_flags),
        redaction_summary_json=json.dumps(redaction_summary),
        poll_attempts=poll_attempts,
        idempotent_noop=False,
        error_code=error_code,
        error_message=error_message,
        created_at=_utcnow(),
    )
    db.add(ev_row)
    db.flush()

    turn.trace_status = status
    if matched_trace_id:
        turn.trace_ref_id = matched_trace_id

    append_run_event(
        db,
        run_id=run.id,
        event_type=event_type,
        payload={
            "turn_execution_id": turn.id,
            "case_execution_id": case_exec.id,
            "turn_index": turn.turn_index,
            "trace_status": status,
            "evidence_id": ev_row.id,
            "collection_attempt_no": next_att,
            "matched_trace_id": matched_trace_id,
            "missing_evidence_count": len(missing_flags),
            "error_code": error_code,
        },
    )
    db.commit()
    return {
        "status": status,
        "evidence_id": ev_row.id,
        "collection_attempt_no": next_att,
        "idempotent_noop": False,
        "matched_trace_id": matched_trace_id,
        "turn_execution_id": turn.id,
    }


# --- Re-fetch Without Chatbot Replay (R08, AC06) ---


def _resolve_max_poll_attempts(db: Session, *, run: Run, connector_override_id: str | None) -> int:
    if connector_override_id:
        c = db.get(TraceConnector, connector_override_id)
        if c is not None and c.project_id == run.project_id:
            cfg = TraceConnectorConfig.model_validate(json.loads(c.config_json or "{}"))
            return cfg.max_poll_attempts
    snap = json.loads(run.config_snapshot_json or "{}")
    tc = snap.get("trace_config") if isinstance(snap, dict) else None
    if isinstance(tc, dict) and isinstance(tc.get("connector"), dict):
        cfg = TraceConnectorConfig.model_validate(tc["connector"].get("config") or {})
        return cfg.max_poll_attempts
    return 3


def request_trace_refetch_for_turn(
    db: Session,
    *,
    run: Run,
    turn_execution_id: str,
    artifact_store: LocalFilesystemArtifactStore,
    connector_override_id: str | None = None,
    profile_override_id: str | None = None,
    execute_sync: bool = False,
    dispatch_fn: Callable[[str, dict[str, Any]], None] | None = None,
    allowed_local_origins: list[str] | None = None,
) -> dict[str, Any]:
    """Re-fetch trace for a single turn WITHOUT replaying the chatbot target (F04, IA420-04)."""
    turn = _lock_row(db, TurnExecution, TurnExecution.id, turn_execution_id)
    if turn is None or turn.run_id != run.id:
        raise AppError(
            status_code=404,
            code="TURN_EXECUTION_NOT_FOUND",
            message="Turn execution not found in this run.",
        )

    frozen_conn, frozen_prof = _build_frozen_epoch_snapshots(
        db,
        run=run,
        connector_override_id=connector_override_id,
        profile_override_id=profile_override_id,
    )
    max_polls = (
        int(frozen_conn["config"].get("max_poll_attempts", 3))
        if isinstance(frozen_conn, dict) and isinstance(frozen_conn.get("config"), dict)
        else 3
    )
    poll_state = init_trace_poll_state(
        turn,
        max_poll_attempts=max_polls,
        connector_override_id=connector_override_id,
        profile_override_id=profile_override_id,
        frozen_connector_snapshot=frozen_conn,
        frozen_profile_snapshot=frozen_prof,
    )
    new_epoch = int(poll_state["trace_job_epoch"])

    if execute_sync:
        db.commit()
        poll = 1
        while True:
            res = collect_trace_for_turn(
                db,
                turn_execution_id=turn.id,
                artifact_store=artifact_store,
                poll_attempt=poll,
                trace_job_epoch=new_epoch,
                connector_override_id=connector_override_id,
                profile_override_id=profile_override_id,
                allowed_local_origins=allowed_local_origins,
            )
            if res.get("status") == "retry_poll":
                poll = int(res["next_poll_attempt"])
                continue
            return {
                "mode": "sync",
                "chatbot_replayed": False,
                "trace_job_epoch": new_epoch,
                **res,
            }

    turn.trace_status = "pending"
    nonce = uuid.uuid4().hex[:10]
    enqueue_outbox_trace_collection(
        db,
        run_id=run.id,
        turn_execution_id=turn.id,
        dedupe_suffix=f"refetch:e{new_epoch}:{nonce}",
        poll_attempt=1,
        trace_job_epoch=new_epoch,
        connector_override_id=connector_override_id,
        profile_override_id=profile_override_id,
    )
    append_run_event(
        db,
        run_id=run.id,
        event_type="trace_refetch_requested",
        payload={
            "turn_execution_id": turn.id,
            "trace_job_epoch": new_epoch,
            "chatbot_replayed": False,
        },
    )
    db.commit()
    published, failed = (0, 0)
    if dispatch_fn is not None:
        published, failed = relay_outbox_events(db, run_id=run.id, dispatch_fn=dispatch_fn)
    return {
        "mode": "async",
        "status": "pending",
        "turn_execution_id": turn.id,
        "trace_job_epoch": new_epoch,
        "chatbot_replayed": False,
        "outbox_published": published,
        "outbox_failed": failed,
    }


def request_trace_refetch_for_run(
    db: Session,
    *,
    run: Run,
    artifact_store: LocalFilesystemArtifactStore,
    scope: str = "missing_or_error",
    connector_override_id: str | None = None,
    profile_override_id: str | None = None,
    execute_sync: bool = False,
    dispatch_fn: Callable[[str, dict[str, Any]], None] | None = None,
    allowed_local_origins: list[str] | None = None,
) -> dict[str, Any]:
    """Bulk re-fetch traces for a run WITHOUT replaying any chatbot turn."""
    stmt = select(TurnExecution).where(TurnExecution.run_id == run.id)
    if scope == "missing_or_error":
        stmt = stmt.where(
            TurnExecution.trace_status.in_(
                ["missing", "error", "partial", "pending", "not_configured"]
            )
        )
    turns = db.execute(stmt.order_by(TurnExecution.created_at.asc())).scalars().all()
    if not turns:
        return {
            "run_id": run.id,
            "targeted_turns": 0,
            "chatbot_replayed": False,
            "mode": "sync" if execute_sync else "async",
            "results": [],
        }

    if execute_sync:
        results: list[dict[str, Any]] = []
        for t in turns:
            results.append(
                request_trace_refetch_for_turn(
                    db,
                    run=run,
                    turn_execution_id=t.id,
                    artifact_store=artifact_store,
                    connector_override_id=connector_override_id,
                    profile_override_id=profile_override_id,
                    execute_sync=True,
                    allowed_local_origins=allowed_local_origins,
                )
            )
        return {
            "run_id": run.id,
            "targeted_turns": len(turns),
            "chatbot_replayed": False,
            "mode": "sync",
            "results": results,
        }

    nonce = uuid.uuid4().hex[:10]
    frozen_conn, frozen_prof = _build_frozen_epoch_snapshots(
        db,
        run=run,
        connector_override_id=connector_override_id,
        profile_override_id=profile_override_id,
    )
    max_polls = (
        int(frozen_conn["config"].get("max_poll_attempts", 3))
        if isinstance(frozen_conn, dict) and isinstance(frozen_conn.get("config"), dict)
        else 3
    )
    for t in sorted(turns, key=lambda x: x.id):
        locked_t = _lock_row(db, TurnExecution, TurnExecution.id, t.id)
        if locked_t is None:
            continue
        pstate = init_trace_poll_state(
            locked_t,
            max_poll_attempts=max_polls,
            connector_override_id=connector_override_id,
            profile_override_id=profile_override_id,
            frozen_connector_snapshot=frozen_conn,
            frozen_profile_snapshot=frozen_prof,
        )
        new_epoch = int(pstate["trace_job_epoch"])
        locked_t.trace_status = "pending"
        enqueue_outbox_trace_collection(
            db,
            run_id=run.id,
            turn_execution_id=locked_t.id,
            dedupe_suffix=f"bulk_refetch:e{new_epoch}:{nonce}",
            poll_attempt=1,
            trace_job_epoch=new_epoch,
            connector_override_id=connector_override_id,
            profile_override_id=profile_override_id,
        )
    append_run_event(
        db,
        run_id=run.id,
        event_type="trace_bulk_refetch_requested",
        payload={"targeted_turns": len(turns), "scope": scope, "chatbot_replayed": False},
    )
    db.commit()
    published, failed = (0, 0)
    if dispatch_fn is not None:
        published, failed = relay_outbox_events(db, run_id=run.id, dispatch_fn=dispatch_fn)
    return {
        "run_id": run.id,
        "targeted_turns": len(turns),
        "chatbot_replayed": False,
        "mode": "async",
        "outbox_published": published,
        "outbox_failed": failed,
    }


# --- Offline JSON / JSONL Trace Import Preview & Commit (R10, F02 IA420-02, F03 IA420-03) ---

_TurnLookupEntry = tuple[
    TurnExecution,
    CaseExecution,
    str,
    dict[int, str],
    set[str],
    int | None,
]

_RunTurnLookups = tuple[
    dict[str, _TurnLookupEntry],
    dict[str, list[_TurnLookupEntry]],
    dict[str, list[_TurnLookupEntry]],
    dict[tuple[str, int], list[_TurnLookupEntry]],
    dict[tuple[str, int], list[_TurnLookupEntry]],
    dict[str, set[str]],
]


def _build_run_turn_lookup(db: Session, run: Run) -> _RunTurnLookups:
    run_snap = json.loads(run.config_snapshot_json or "{}")
    rows = db.execute(
        select(TurnExecution, CaseExecution)
        .join(CaseExecution, TurnExecution.case_execution_id == CaseExecution.id)
        .where(TurnExecution.run_id == run.id)
    ).all()

    by_turn_id: dict[str, _TurnLookupEntry] = {}
    by_trace_id: dict[str, list[_TurnLookupEntry]] = {}
    by_corr_id: dict[str, list[_TurnLookupEntry]] = {}
    by_session_turn: dict[tuple[str, int], list[_TurnLookupEntry]] = {}
    by_case_turn: dict[tuple[str, int], list[_TurnLookupEntry]] = {}
    trace_id_owners: dict[str, set[str]] = {}

    turn_ids = [t.id for t, _ in rows]
    attempts_by_turn: dict[str, list[TurnAttempt]] = {}
    if turn_ids:
        att_rows = (
            db.execute(
                select(TurnAttempt)
                .where(TurnAttempt.turn_execution_id.in_(turn_ids))
                .order_by(TurnAttempt.attempt_no.desc())
            )
            .scalars()
            .all()
        )
        for att in att_rows:
            attempts_by_turn.setdefault(att.turn_execution_id, []).append(att)

    ev_trace_rows = db.execute(
        select(TurnTraceEvidence.turn_execution_id, TurnTraceEvidence.matched_trace_id).where(
            TurnTraceEvidence.run_id == run.id,
            TurnTraceEvidence.matched_trace_id.is_not(None),
        )
    ).all()
    for ev_tid, ev_trace_id in ev_trace_rows:
        if ev_trace_id:
            trace_id_owners.setdefault(str(ev_trace_id), set()).add(str(ev_tid))

    for turn, case_exec in rows:
        atts = attempts_by_turn.get(turn.id, [])
        latest_att = atts[0] if atts else None
        actual_session_id = _resolve_turn_session_id(run_snap, case_exec, turn, latest_att)
        attempt_corr_by_attempt: dict[int, str] = {}
        corr_ids: set[str] = set()
        for a in atts:
            if a.request_correlation_id:
                attempt_corr_by_attempt[int(a.attempt_no)] = a.request_correlation_id
                corr_ids.add(a.request_correlation_id)
        latest_attempt_no = latest_att.attempt_no if latest_att is not None else None
        entry: _TurnLookupEntry = (
            turn,
            case_exec,
            actual_session_id,
            attempt_corr_by_attempt,
            corr_ids,
            latest_attempt_no,
        )

        by_turn_id[turn.id] = entry
        if turn.trace_ref_id:
            trace_id_owners.setdefault(turn.trace_ref_id, set()).add(turn.id)
            by_trace_id.setdefault(turn.trace_ref_id, []).append(entry)
        for cid in corr_ids:
            by_corr_id.setdefault(cid, []).append(entry)
        by_session_turn.setdefault((actual_session_id, turn.turn_index), []).append(entry)
        by_case_turn.setdefault((case_exec.external_case_key, turn.turn_index), []).append(entry)

    # Ensure evidence-owned trace_ids also appear in by_trace_id (without duplicates per turn)
    for trace_id_val, owner_tids in trace_id_owners.items():
        existing_turn_ids = {e[0].id for e in by_trace_id.get(trace_id_val, [])}
        for otid in sorted(owner_tids):
            if otid in by_turn_id and otid not in existing_turn_ids:
                by_trace_id.setdefault(trace_id_val, []).append(by_turn_id[otid])

    return by_turn_id, by_trace_id, by_corr_id, by_session_turn, by_case_turn, trace_id_owners


def _validate_offline_record_contradictions(
    rec: Any,
    entry: _TurnLookupEntry,
    trace_id_owners: dict[str, set[str]],
) -> str | None:
    """Reject ANY contradictory supplied identity, cross-turn trace_id, or mismatched pair (F02)."""
    turn, case_exec, actual_session_id, attempt_corr_by_attempt, corr_ids, latest_attempt_no = entry
    if rec.run_id and rec.run_id != turn.run_id:
        return "contradictory_run_id"
    if rec.case_execution_id and rec.case_execution_id != turn.case_execution_id:
        return "contradictory_case_execution_id"
    if rec.turn_execution_id and rec.turn_execution_id != turn.id:
        return "contradictory_turn_execution_id"
    if rec.session_id and rec.session_id != actual_session_id:
        return "contradictory_session_id"
    if rec.external_case_key and rec.external_case_key != case_exec.external_case_key:
        return "contradictory_external_case_key"
    if rec.turn_index is not None and rec.turn_index != turn.turn_index:
        return "contradictory_turn_index"
    if rec.trace_id:
        if turn.trace_ref_id and rec.trace_id != turn.trace_ref_id:
            return "contradictory_trace_id"
        owners = trace_id_owners.get(rec.trace_id, set())
        if any(owner_tid != turn.id for owner_tid in owners):
            return "trace_id_owned_by_other_turn"
    if rec.attempt_no is not None and latest_attempt_no is not None:
        if rec.attempt_no != latest_attempt_no:
            return "contradictory_attempt_no"
    if rec.request_correlation_id:
        if corr_ids and rec.request_correlation_id not in corr_ids:
            return "contradictory_request_correlation_id"
        if rec.attempt_no is not None:
            expected_corr = attempt_corr_by_attempt.get(int(rec.attempt_no))
            if expected_corr is not None and rec.request_correlation_id != expected_corr:
                return "contradictory_attempt_correlation_pair"
            if expected_corr is None and corr_ids:
                return "contradictory_attempt_correlation_pair"
    return None


def _match_offline_record(
    rec: Any,
    lookups: _RunTurnLookups,
) -> tuple[str, _TurnLookupEntry | None, str]:
    by_turn_id, by_trace_id, by_corr_id, by_session_turn, by_case_turn, trace_id_owners = lookups
    if rec.parse_status != "ok":
        return "malformed", None, "malformed_json"
    if getattr(rec, "conflicting_identity_fields", None):
        return "unmatched", None, f"conflicting_{rec.conflicting_identity_fields[0]}_aliases"
    if getattr(rec, "invalid_identity_fields", None):
        return "malformed", None, f"invalid_{rec.invalid_identity_fields[0]}"

    def _verify(
        entry: _TurnLookupEntry, matched_by: str
    ) -> tuple[str, _TurnLookupEntry | None, str]:
        contradiction = _validate_offline_record_contradictions(rec, entry, trace_id_owners)
        if contradiction is not None:
            return "unmatched", None, contradiction
        return "matched", entry, matched_by

    if rec.turn_execution_id:
        if rec.turn_execution_id in by_turn_id:
            return _verify(by_turn_id[rec.turn_execution_id], "turn_execution_id")
        return "unmatched", None, "turn_execution_id_not_found"

    if rec.trace_id and rec.trace_id in by_trace_id:
        matches = by_trace_id[rec.trace_id]
        if len(matches) == 1:
            return _verify(matches[0], "trace_id")
        return "ambiguous", None, "ambiguous_trace_id"

    if rec.request_correlation_id and rec.request_correlation_id in by_corr_id:
        matches = by_corr_id[rec.request_correlation_id]
        if len(matches) == 1:
            return _verify(matches[0], "request_correlation_id")
        return "ambiguous", None, "ambiguous_request_correlation_id"

    if rec.session_id:
        if rec.turn_index is None:
            return "unmatched", None, "missing_turn_index_for_session"
        matches = by_session_turn.get((rec.session_id, rec.turn_index), [])
        if len(matches) == 1:
            return _verify(matches[0], "session_id_and_turn_index")
        if len(matches) > 1:
            return "ambiguous", None, "ambiguous_session_turn"
        # NEVER fall back to external_case_key when supplied session_id did not match (IA420-02)
        return "unmatched", None, "session_id_mismatch"

    if rec.external_case_key and rec.turn_index is not None:
        matches = by_case_turn.get((rec.external_case_key, rec.turn_index), [])
        if len(matches) == 1:
            return _verify(matches[0], "external_case_key_and_turn_index")
        if len(matches) > 1:
            return "ambiguous", None, "ambiguous_case_turn"

    return "unmatched", None, "no_strict_correlation_match"


def _evaluate_offline_import_batch(
    records: list[Any],
    lookups: _RunTurnLookups,
) -> list[tuple[Any, str, _TurnLookupEntry | None, str]]:
    """Shared deterministic batch matching for preview & commit (H01, IA420-FINAL-01).

    Policy: if two or more distinct turns in the same uploaded bundle claim the same
    unassigned `trace_id`, reject ALL conflicting claims deterministically as `ambiguous`
    (`duplicate_trace_id_across_turns_in_bundle`) rather than guessing a winner. Same-turn
    duplicates remain allowed (idempotent). Unrelated valid records in the bundle are preserved.
    """
    initial: list[tuple[Any, str, _TurnLookupEntry | None, str]] = []
    claimed_turns_by_trace_id: dict[str, set[str]] = {}

    for rec in records:
        outcome, entry, matched_by = _match_offline_record(rec, lookups)
        initial.append((rec, outcome, entry, matched_by))
        if outcome == "matched" and entry is not None and rec.trace_id:
            claimed_turns_by_trace_id.setdefault(rec.trace_id, set()).add(entry[0].id)

    conflicting_bundle_trace_ids = {
        tid for tid, turn_ids in claimed_turns_by_trace_id.items() if len(turn_ids) > 1
    }
    if not conflicting_bundle_trace_ids:
        return initial

    resolved: list[tuple[Any, str, _TurnLookupEntry | None, str]] = []
    for rec, outcome, entry, matched_by in initial:
        if outcome == "matched" and rec.trace_id in conflicting_bundle_trace_ids:
            resolved.append((rec, "ambiguous", None, "duplicate_trace_id_across_turns_in_bundle"))
        else:
            resolved.append((rec, outcome, entry, matched_by))
    return resolved


def preview_offline_trace_import(
    db: Session,
    *,
    run: Run,
    raw_bytes: bytes,
) -> dict[str, Any]:
    """Zero-write preview of offline JSON/JSONL trace import against run turns (R10, H01)."""
    parsed = parse_offline_trace_import(raw_bytes)
    lookups = _build_run_turn_lookup(db, run)
    evaluated = _evaluate_offline_import_batch(parsed.records, lookups)

    matched_count = 0
    unmatched_count = 0
    ambiguous_count = 0
    malformed_count = 0
    preview_items: list[dict[str, Any]] = []

    for rec, outcome, entry, matched_by in evaluated:
        if outcome == "matched":
            matched_count += 1
        elif outcome == "ambiguous":
            ambiguous_count += 1
        elif outcome == "malformed":
            malformed_count += 1
        else:
            unmatched_count += 1

        if len(preview_items) < 50:
            preview_items.append(
                {
                    "record_index": rec.record_index,
                    "outcome": outcome,
                    "matched_by": matched_by,
                    "trace_id": rec.trace_id,
                    "turn_execution_id": entry[0].id if entry else rec.turn_execution_id,
                    "external_case_key": entry[1].external_case_key
                    if entry
                    else rec.external_case_key,
                    "turn_index": entry[0].turn_index if entry else rec.turn_index,
                    "raw_byte_provenance": rec.raw_byte_provenance,
                    "error_message": rec.error_message,
                }
            )

    return {
        "run_id": run.id,
        "file_sha256": parsed.file_sha256,
        "format_detected": parsed.format_detected,
        "total_records": len(parsed.records),
        "matched_count": matched_count,
        "unmatched_count": unmatched_count,
        "ambiguous_count": ambiguous_count,
        "malformed_count": malformed_count,
        "can_commit": matched_count > 0,
        "preview_items": preview_items,
    }


def commit_offline_trace_import(
    db: Session,
    *,
    run: Run,
    raw_bytes: bytes,
    artifact_store: LocalFilesystemArtifactStore,
    extraction_profile_id: str | None = None,
) -> dict[str, Any]:
    """Commit offline JSON/JSONL trace import with lossless raw bundle & PG16 concurrency safety."""
    parsed = parse_offline_trace_import(raw_bytes)
    lookups = _build_run_turn_lookup(db, run)

    # Always preserve the exact original uploaded raw bundle bytes verbatim (F03, IA420-03)
    bundle_is_valid_json = False
    try:
        json.loads(raw_bytes.decode("utf-8"))
        bundle_is_valid_json = True
    except Exception:
        bundle_is_valid_json = False
    bundle_art = _store_raw_trace_artifact(
        db,
        artifact_store=artifact_store,
        project_id=run.project_id,
        run_id=run.id,
        user_id=run.created_by,
        turn_execution_id=run.id,
        attempt_no=1,
        raw_bytes=raw_bytes,
        is_valid_json=bundle_is_valid_json,
        prefix="offline_bundle",
    )
    db.commit()

    profile_id: str | None = None
    if extraction_profile_id:
        prof = db.get(TraceExtractionProfile, extraction_profile_id)
        if prof is None or prof.project_id != run.project_id:
            raise AppError(
                status_code=404,
                code="TRACE_PROFILE_NOT_FOUND",
                message="Trace extraction profile not found in this project.",
            )
        profile_id = prof.id
        profile_cfg = TraceExtractionProfileConfig.model_validate(
            json.loads(prof.config_json or "{}")
        )
    else:
        run_snap = json.loads(run.config_snapshot_json or "{}")
        tc = run_snap.get("trace_config") if isinstance(run_snap, dict) else None
        if isinstance(tc, dict) and isinstance(tc.get("extraction_profile"), dict):
            profile_id = tc["extraction_profile"].get("profile_id")
            profile_cfg = TraceExtractionProfileConfig.model_validate(
                tc["extraction_profile"].get("config") or {}
            )
        else:
            profile_cfg = build_default_langfuse_extraction_profile()

    profile_hash = compute_extraction_profile_hash(profile_cfg)

    imported_count = 0
    partial_count = 0
    idempotent_noop_count = 0
    skipped_unmatched = 0
    skipped_ambiguous = 0
    skipped_malformed = 0
    rejected_records: list[dict[str, Any]] = []

    matched_batch: list[tuple[Any, _TurnLookupEntry, str]] = []
    for rec, outcome, entry, matched_by in _evaluate_offline_import_batch(parsed.records, lookups):
        if outcome != "matched" or entry is None:
            if outcome == "ambiguous":
                skipped_ambiguous += 1
            elif outcome == "malformed":
                skipped_malformed += 1
            else:
                skipped_unmatched += 1
            rejected_records.append(
                {
                    "record_index": rec.record_index,
                    "outcome": outcome,
                    "reason": matched_by,
                    "raw_slice_sha256": sha256_bytes(rec.raw_bytes),
                    "raw_byte_provenance": rec.raw_byte_provenance,
                    "error_message": rec.error_message,
                }
            )
            continue
        matched_batch.append((rec, entry, matched_by))

    # Deterministic turn-ID order + row lock + PG advisory xact lock on (run_id, trace_id) (H02)
    matched_batch.sort(key=lambda item: (item[1][0].id, item[0].record_index))
    claimed_trace_ids_in_batch: dict[str, str] = {}

    for rec, entry, matched_by in matched_batch:
        turn_ref, case_exec, actual_session_id, _, _, _ = entry
        turn = _lock_row(db, TurnExecution, TurnExecution.id, turn_ref.id)
        if turn is None:
            continue

        # Re-verify trace_id ownership atomically under (run_id, trace_id) lock (H02)
        lock_rejection: str | None = None
        if rec.trace_id:
            _acquire_trace_ownership_lock(db, run_id=run.id, trace_id=rec.trace_id)
            if (
                rec.trace_id in claimed_trace_ids_in_batch
                and claimed_trace_ids_in_batch[rec.trace_id] != turn.id
            ):
                lock_rejection = "trace_id_owned_by_other_turn"
            else:
                lock_rejection = _check_trace_id_ownership_conflict(
                    db, run_id=run.id, turn=turn, trace_id=rec.trace_id
                )

        if lock_rejection is None and (rec.attempt_no is not None or rec.request_correlation_id):
            live_atts = (
                db.execute(
                    select(TurnAttempt)
                    .where(TurnAttempt.turn_execution_id == turn.id)
                    .order_by(TurnAttempt.attempt_no.desc())
                )
                .scalars()
                .all()
            )
            live_latest_no = live_atts[0].attempt_no if live_atts else None
            live_attempt_corr = {
                int(a.attempt_no): a.request_correlation_id
                for a in live_atts
                if a.request_correlation_id
            }
            live_corr_ids = set(live_attempt_corr.values())
            if (
                rec.attempt_no is not None
                and live_latest_no is not None
                and rec.attempt_no != live_latest_no
            ):
                lock_rejection = "contradictory_attempt_no"
            elif rec.request_correlation_id:
                if live_corr_ids and rec.request_correlation_id not in live_corr_ids:
                    lock_rejection = "contradictory_request_correlation_id"
                elif rec.attempt_no is not None:
                    exp_corr = live_attempt_corr.get(int(rec.attempt_no))
                    if exp_corr is not None and rec.request_correlation_id != exp_corr:
                        lock_rejection = "contradictory_attempt_correlation_pair"
                    elif exp_corr is None and live_corr_ids:
                        lock_rejection = "contradictory_attempt_correlation_pair"

        if lock_rejection is not None:
            db.rollback()
            skipped_unmatched += 1
            rejected_records.append(
                {
                    "record_index": rec.record_index,
                    "outcome": "unmatched",
                    "reason": lock_rejection,
                    "raw_slice_sha256": sha256_bytes(rec.raw_bytes),
                    "raw_byte_provenance": rec.raw_byte_provenance,
                    "error_message": rec.error_message,
                }
            )
            continue

        norm = extract_and_normalize_trace(rec.raw_bytes, profile_cfg)
        final_status = (
            "partial"
            if norm.parse_status != "ok" or len(norm.missing_evidence_flags) > 0
            else "imported_offline"
        )

        # Idempotency check under lock (prevents duplicate logical evidence on concurrent import)
        existing_curr = db.execute(
            select(TurnTraceEvidence)
            .where(
                TurnTraceEvidence.turn_execution_id == turn.id,
                TurnTraceEvidence.is_current.is_(True),
            )
            .limit(1)
        ).scalar_one_or_none()
        if (
            existing_curr is not None
            and existing_curr.raw_trace_sha256 == norm.raw_sha256
            and existing_curr.extraction_profile_hash == profile_hash
            and existing_curr.status == final_status
            and existing_curr.matched_trace_id == rec.trace_id
        ):
            if rec.trace_id:
                claimed_trace_ids_in_batch[rec.trace_id] = turn.id
            finalize_trace_poll_state(turn, bump_epoch=True)
            db.commit()
            idempotent_noop_count += 1
            continue

        max_att = db.execute(
            select(func.max(TurnTraceEvidence.collection_attempt_no)).where(
                TurnTraceEvidence.turn_execution_id == turn.id
            )
        ).scalar_one()
        next_att = int(max_att or 0) + 1

        art = _store_raw_trace_artifact(
            db,
            artifact_store=artifact_store,
            project_id=run.project_id,
            run_id=run.id,
            user_id=run.created_by,
            turn_execution_id=turn.id,
            attempt_no=next_att,
            raw_bytes=rec.raw_bytes,
            is_valid_json=(norm.parse_status == "ok"),
        )
        # Bump trace_job_epoch & mark terminal so any stale in-flight worker poll is fenced out
        finalize_trace_poll_state(turn, bump_epoch=True)
        _persist_evidence_snapshot(
            db,
            run=run,
            case_exec=case_exec,
            turn=turn,
            status=final_status,
            provenance="offline_json_import",
            connector_id=None,
            profile_id=profile_id,
            profile_hash=profile_hash,
            matched_trace_id=rec.trace_id,
            correlation_proof={
                "matched_by": matched_by,
                "matched_trace_id": rec.trace_id,
                "matched_session_id": actual_session_id,
                "matched_turn_index": turn.turn_index,
                "user_id_inference_used": False,
                "offline_import_file_sha256": parsed.file_sha256,
                "raw_bundle_artifact_id": bundle_art.id,
                "raw_byte_provenance": rec.raw_byte_provenance,
                "record_index": rec.record_index,
            },
            raw_artifact_id=art.id,
            raw_sha256=norm.raw_sha256,
            parse_status=norm.parse_status,
            normalized_evidence=norm.normalized_evidence,
            normalized_sha256=norm.normalized_sha256,
            missing_flags=norm.missing_evidence_flags,
            redaction_summary=norm.redaction_summary,
            poll_attempts=0,
            error_code=norm.error_code,
            error_message=norm.error_message,
            event_type="trace_offline_imported",
            next_attempt_override=next_att,
        )
        if rec.trace_id:
            claimed_trace_ids_in_batch[rec.trace_id] = turn.id
        if final_status == "partial":
            partial_count += 1
        else:
            imported_count += 1

    return {
        "run_id": run.id,
        "file_sha256": parsed.file_sha256,
        "raw_bundle_artifact_id": bundle_art.id,
        "imported_count": imported_count,
        "partial_count": partial_count,
        "idempotent_noop_count": idempotent_noop_count,
        "skipped_unmatched": skipped_unmatched,
        "skipped_ambiguous": skipped_ambiguous,
        "skipped_malformed": skipped_malformed,
        "rejected_records": rejected_records[:100],
        "chatbot_replayed": False,
    }


# --- Query Helpers: Run Trace Summary & Turn Trace Evidence History ---


def get_run_trace_summary(db: Session, *, run_id: str) -> dict[str, Any]:
    status_rows = db.execute(
        select(TurnExecution.trace_status, func.count())
        .where(TurnExecution.run_id == run_id)
        .group_by(TurnExecution.trace_status)
    ).all()
    counts = {str(st): int(cnt) for st, cnt in status_rows}
    total_turns = sum(counts.values())

    unique_trace_ids = int(
        db.execute(
            select(func.count(func.distinct(TurnTraceEvidence.matched_trace_id))).where(
                TurnTraceEvidence.run_id == run_id,
                TurnTraceEvidence.is_current.is_(True),
                TurnTraceEvidence.matched_trace_id.is_not(None),
            )
        ).scalar_one()
        or 0
    )

    current_evidences = (
        db.execute(
            select(TurnTraceEvidence.missing_evidence_flags_json).where(
                TurnTraceEvidence.run_id == run_id,
                TurnTraceEvidence.is_current.is_(True),
            )
        )
        .scalars()
        .all()
    )
    turns_with_missing_flags = sum(
        1 for raw in current_evidences if raw and raw != "[]" and len(json.loads(raw)) > 0
    )

    return {
        "run_id": run_id,
        "total_turns": total_turns,
        "status_counts": {
            "not_configured": counts.get("not_configured", 0),
            "pending": counts.get("pending", 0),
            "polling": counts.get("polling", 0),
            "collected": counts.get("collected", 0),
            "partial": counts.get("partial", 0),
            "missing": counts.get("missing", 0),
            "error": counts.get("error", 0),
            "imported_offline": counts.get("imported_offline", 0),
        },
        "unique_matched_trace_ids": unique_trace_ids,
        "turns_with_missing_flags": turns_with_missing_flags,
    }


def serialize_trace_evidence(row: TurnTraceEvidence) -> dict[str, Any]:
    return {
        "id": row.id,
        "run_id": row.run_id,
        "case_execution_id": row.case_execution_id,
        "turn_execution_id": row.turn_execution_id,
        "collection_attempt_no": row.collection_attempt_no,
        "is_current": row.is_current,
        "status": row.status,
        "provenance": row.provenance,
        "connector_id": row.connector_id,
        "extraction_profile_id": row.extraction_profile_id,
        "extraction_profile_hash": row.extraction_profile_hash,
        "matched_trace_id": row.matched_trace_id,
        "correlation_proof": json.loads(row.correlation_proof_json or "{}"),
        "raw_trace_artifact_id": row.raw_trace_artifact_id,
        "raw_trace_sha256": row.raw_trace_sha256,
        "parse_status": row.parse_status,
        "normalized_evidence": json.loads(row.normalized_evidence_json or "{}"),
        "normalized_sha256": row.normalized_sha256,
        "missing_evidence_flags": json.loads(row.missing_evidence_flags_json or "[]"),
        "redaction_summary": json.loads(row.redaction_summary_json or "{}"),
        "poll_attempts": row.poll_attempts,
        "idempotent_noop": row.idempotent_noop,
        "error_code": row.error_code,
        "error_message": row.error_message,
        "created_at": row.created_at.isoformat(),
    }


def list_turn_trace_evidences(db: Session, *, turn_execution_id: str) -> list[dict[str, Any]]:
    rows = (
        db.execute(
            select(TurnTraceEvidence)
            .where(TurnTraceEvidence.turn_execution_id == turn_execution_id)
            .order_by(TurnTraceEvidence.collection_attempt_no.desc())
        )
        .scalars()
        .all()
    )
    return [serialize_trace_evidence(r) for r in rows]
