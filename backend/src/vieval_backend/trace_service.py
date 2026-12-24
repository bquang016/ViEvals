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

import json
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

import httpx
from pydantic import ValidationError
from sqlalchemy import func, select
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
    LIVE_TRACE_LOCKED_P42,
    TraceConnectorConfig,
    TraceCorrelationQuery,
    TraceExtractionProfileConfig,
    build_default_langfuse_extraction_profile,
    build_trace_connector,
    compute_extraction_profile_hash,
    extract_and_normalize_trace,
    parse_offline_trace_import,
)


def _utcnow() -> datetime:
    return datetime.now(UTC)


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
    if cfg.allow_live_calls and LIVE_TRACE_LOCKED_P42:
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
    policy = NetworkPolicy(
        allow_external_cloud=False,
        allowed_origins=list(allowed_local_origins or []),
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
        if cfg.allow_live_calls and LIVE_TRACE_LOCKED_P42:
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
) -> ArtifactRef:
    art_id = f"trace_{turn_execution_id[:12]}_a{attempt_no}_{uuid.uuid4().hex[:8]}"
    content_type = "application/json" if is_valid_json else "text/plain"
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


# --- Outbox Helper for Trace Collection Jobs ---


def enqueue_outbox_trace_collection(
    db: Session,
    *,
    run_id: str,
    turn_execution_id: str,
    dedupe_suffix: str,
    poll_attempt: int = 1,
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


# --- Core Trace Collection Execution for One Turn (R03, R06-R09, AC01-AC07) ---


def collect_trace_for_turn(
    db: Session,
    *,
    turn_execution_id: str,
    artifact_store: LocalFilesystemArtifactStore,
    poll_attempt: int = 1,
    connector_override_id: str | None = None,
    profile_override_id: str | None = None,
    allowed_local_origins: list[str] | None = None,
    http_client: httpx.Client | None = None,
) -> dict[str, Any]:
    """Collect, correlate, extract, and persist immutable trace evidence for a single turn.

    - NEVER invokes TargetAdapter or replays the chatbot!
    - Preserves previous TurnTraceEvidence rows (flips is_current=False, inserts new attempt).
    - Idempotent when identical raw_trace_sha256 + extraction_profile_hash already current.
    - Bounded polling: returns {'status': 'retry_poll', ...} when delayed and poll_attempt < max.
    """
    turn = _lock_row(db, TurnExecution, TurnExecution.id, turn_execution_id)
    if turn is None:
        return {"status": "not_found", "turn_execution_id": turn_execution_id}

    run = db.get(Run, turn.run_id)
    case_exec = db.get(CaseExecution, turn.case_execution_id)
    if run is None or case_exec is None:
        return {"status": "not_found", "turn_execution_id": turn_execution_id}

    run_snap = json.loads(run.config_snapshot_json or "{}")
    trace_cfg_snap = run_snap.get("trace_config") if isinstance(run_snap, dict) else None

    # Resolve connector config (override or frozen run snapshot)
    connector_id: str | None = None
    connector_cfg: TraceConnectorConfig | None = None
    if connector_override_id:
        conn_row = db.get(TraceConnector, connector_override_id)
        if conn_row is None or conn_row.project_id != run.project_id:
            raise AppError(
                status_code=404,
                code="TRACE_CONNECTOR_NOT_FOUND",
                message="Trace connector not found in this project.",
            )
        connector_id = conn_row.id
        connector_cfg = TraceConnectorConfig.model_validate(
            json.loads(conn_row.config_json or "{}")
        )
    elif isinstance(trace_cfg_snap, dict) and isinstance(trace_cfg_snap.get("connector"), dict):
        conn_node = trace_cfg_snap["connector"]
        connector_id = conn_node.get("connector_id")
        connector_cfg = TraceConnectorConfig.model_validate(conn_node.get("config") or {})

    if connector_cfg is None or connector_cfg.connector_type == "none":
        turn.trace_status = "not_configured"
        db.commit()
        return {"status": "not_configured", "turn_execution_id": turn_execution_id}

    # Resolve extraction profile (override or frozen run snapshot or default preset)
    profile_id: str | None = None
    profile_cfg: TraceExtractionProfileConfig
    if profile_override_id:
        prof_row = db.get(TraceExtractionProfile, profile_override_id)
        if prof_row is None or prof_row.project_id != run.project_id:
            raise AppError(
                status_code=404,
                code="TRACE_PROFILE_NOT_FOUND",
                message="Trace extraction profile not found in this project.",
            )
        profile_id = prof_row.id
        profile_cfg = TraceExtractionProfileConfig.model_validate(
            json.loads(prof_row.config_json or "{}")
        )
    elif isinstance(trace_cfg_snap, dict) and isinstance(
        trace_cfg_snap.get("extraction_profile"), dict
    ):
        prof_node = trace_cfg_snap["extraction_profile"]
        profile_id = prof_node.get("profile_id")
        profile_cfg = TraceExtractionProfileConfig.model_validate(prof_node.get("config") or {})
    else:
        profile_cfg = build_default_langfuse_extraction_profile()

    profile_hash = compute_extraction_profile_hash(profile_cfg)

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

    query = TraceCorrelationQuery(
        run_id=run.id,
        case_execution_id=case_exec.id,
        turn_execution_id=turn.id,
        turn_index=turn.turn_index,
        attempt_no=latest_attempt.attempt_no
        if latest_attempt is not None
        else max(1, turn.attempt_count),
        session_id=case_exec.session_id,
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

    policy = NetworkPolicy(
        allow_external_cloud=False,
        allowed_origins=list(allowed_local_origins or []),
    )
    connector = build_trace_connector(connector_cfg, policy=policy, http_client=http_client)
    fetch_res = connector.fetch_trace(
        query,
        poll_attempt=poll_attempt,
        turn_context={
            "response_preview": turn.response_preview,
            "user_input_text": user_input_text,
            "case_ordinal": case_ordinal,
            "synthetic_target_kind": syn_kind or "generic_synthetic",
        },
    )

    # Bounded async polling when trace is delayed
    if fetch_res.outcome == "pending_retry":
        if poll_attempt < connector_cfg.max_poll_attempts:
            turn.trace_status = "polling"
            db.commit()
            delay_ms = int(connector_cfg.poll_backoff_sec * 1000 * (2 ** (poll_attempt - 1)))
            return {
                "status": "retry_poll",
                "turn_execution_id": turn.id,
                "run_id": run.id,
                "next_poll_attempt": poll_attempt + 1,
                "max_poll_attempts": connector_cfg.max_poll_attempts,
                "delay_ms": min(delay_ms, 30_000),
                "error_code": fetch_res.error_code,
            }
        # Exhausted bounded retries -> persist explicit 'missing' snapshot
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
            poll_attempts=poll_attempt,
            error_code=fetch_res.error_code or "TRACE_POLL_EXHAUSTED",
            error_message=fetch_res.error_message
            or f"Trace not found after {poll_attempt} bounded poll attempt(s).",
            event_type="trace_missing",
        )

    if fetch_res.outcome in {"ambiguous", "error", "missing"}:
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
            matched_trace_id=fetch_res.matched_trace_id,
            correlation_proof=fetch_res.correlation_proof,
            raw_artifact_id=None,
            raw_sha256=None,
            parse_status="unavailable",
            normalized_evidence={},
            normalized_sha256=None,
            missing_flags=[f.field_key for f in profile_cfg.fields if f.enabled and f.required],
            redaction_summary={},
            poll_attempts=poll_attempt,
            error_code=fetch_res.error_code or "TRACE_COLLECTION_ERROR",
            error_message=fetch_res.error_message or "Trace collection failed.",
            event_type="trace_missing" if final_status == "missing" else "trace_error",
        )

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

    raw_art_id: str | None = None
    if fetch_res.raw_trace_bytes is not None and profile_cfg.preserve_raw_trace:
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
        correlation_proof=fetch_res.correlation_proof,
        raw_artifact_id=raw_art_id,
        raw_sha256=norm.raw_sha256,
        parse_status=norm.parse_status,
        normalized_evidence=norm.normalized_evidence,
        normalized_sha256=norm.normalized_sha256,
        missing_flags=norm.missing_evidence_flags,
        redaction_summary=norm.redaction_summary,
        poll_attempts=poll_attempt,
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
    """Re-fetch trace for a single turn WITHOUT replaying the chatbot target."""
    turn = db.get(TurnExecution, turn_execution_id)
    if turn is None or turn.run_id != run.id:
        raise AppError(
            status_code=404,
            code="TURN_EXECUTION_NOT_FOUND",
            message="Turn execution not found in this run.",
        )

    if execute_sync:
        # Bounded sync loop for immediate local execution / deterministic testing
        poll = 1
        while True:
            res = collect_trace_for_turn(
                db,
                turn_execution_id=turn.id,
                artifact_store=artifact_store,
                poll_attempt=poll,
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
                **res,
            }

    turn.trace_status = "pending"
    nonce = uuid.uuid4().hex[:10]
    enqueue_outbox_trace_collection(
        db,
        run_id=run.id,
        turn_execution_id=turn.id,
        dedupe_suffix=f"refetch:{nonce}",
        poll_attempt=1,
        connector_override_id=connector_override_id,
        profile_override_id=profile_override_id,
    )
    append_run_event(
        db,
        run_id=run.id,
        event_type="trace_refetch_requested",
        payload={"turn_execution_id": turn.id, "chatbot_replayed": False},
    )
    db.commit()
    published, failed = (0, 0)
    if dispatch_fn is not None:
        published, failed = relay_outbox_events(db, run_id=run.id, dispatch_fn=dispatch_fn)
    return {
        "mode": "async",
        "status": "pending",
        "turn_execution_id": turn.id,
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
    for t in turns:
        t.trace_status = "pending"
        enqueue_outbox_trace_collection(
            db,
            run_id=run.id,
            turn_execution_id=t.id,
            dedupe_suffix=f"bulk_refetch:{nonce}",
            poll_attempt=1,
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


# --- Offline JSON / JSONL Trace Import Preview & Commit (R10) ---


def _build_run_turn_lookup(
    db: Session, run_id: str
) -> tuple[
    dict[str, tuple[TurnExecution, CaseExecution]],
    dict[str, list[tuple[TurnExecution, CaseExecution]]],
    dict[str, list[tuple[TurnExecution, CaseExecution]]],
    dict[tuple[str, int], list[tuple[TurnExecution, CaseExecution]]],
    dict[tuple[str, int], list[tuple[TurnExecution, CaseExecution]]],
]:
    rows = db.execute(
        select(TurnExecution, CaseExecution)
        .join(CaseExecution, TurnExecution.case_execution_id == CaseExecution.id)
        .where(TurnExecution.run_id == run_id)
    ).all()

    by_turn_id: dict[str, tuple[TurnExecution, CaseExecution]] = {}
    by_trace_id: dict[str, list[tuple[TurnExecution, CaseExecution]]] = {}
    by_corr_id: dict[str, list[tuple[TurnExecution, CaseExecution]]] = {}
    by_session_turn: dict[tuple[str, int], list[tuple[TurnExecution, CaseExecution]]] = {}
    by_case_turn: dict[tuple[str, int], list[tuple[TurnExecution, CaseExecution]]] = {}

    turn_ids = [t.id for t, _ in rows]
    attempts_by_turn: dict[str, list[str]] = {}
    if turn_ids:
        att_rows = db.execute(
            select(TurnAttempt.turn_execution_id, TurnAttempt.request_correlation_id).where(
                TurnAttempt.turn_execution_id.in_(turn_ids)
            )
        ).all()
        for tid, cid in att_rows:
            attempts_by_turn.setdefault(str(tid), []).append(str(cid))

    for turn, case_exec in rows:
        pair = (turn, case_exec)
        by_turn_id[turn.id] = pair
        if turn.trace_ref_id:
            by_trace_id.setdefault(turn.trace_ref_id, []).append(pair)
        for cid in attempts_by_turn.get(turn.id, []):
            by_corr_id.setdefault(cid, []).append(pair)
        by_session_turn.setdefault((case_exec.session_id, turn.turn_index), []).append(pair)
        by_case_turn.setdefault((case_exec.external_case_key, turn.turn_index), []).append(pair)

    return by_turn_id, by_trace_id, by_corr_id, by_session_turn, by_case_turn


def _match_offline_record(
    rec: Any,
    lookups: tuple[
        dict[str, tuple[TurnExecution, CaseExecution]],
        dict[str, list[tuple[TurnExecution, CaseExecution]]],
        dict[str, list[tuple[TurnExecution, CaseExecution]]],
        dict[tuple[str, int], list[tuple[TurnExecution, CaseExecution]]],
        dict[tuple[str, int], list[tuple[TurnExecution, CaseExecution]]],
    ],
) -> tuple[str, tuple[TurnExecution, CaseExecution] | None, str]:
    by_turn_id, by_trace_id, by_corr_id, by_session_turn, by_case_turn = lookups
    if rec.parse_status != "ok":
        return "malformed", None, "malformed_json"

    if rec.turn_execution_id and rec.turn_execution_id in by_turn_id:
        return "matched", by_turn_id[rec.turn_execution_id], "turn_execution_id"

    if rec.trace_id and rec.trace_id in by_trace_id:
        matches = by_trace_id[rec.trace_id]
        if len(matches) == 1:
            return "matched", matches[0], "trace_id"
        return "ambiguous", None, "ambiguous_trace_id"

    if rec.request_correlation_id and rec.request_correlation_id in by_corr_id:
        matches = by_corr_id[rec.request_correlation_id]
        if len(matches) == 1:
            return "matched", matches[0], "request_correlation_id"
        return "ambiguous", None, "ambiguous_request_correlation_id"

    if rec.session_id and rec.turn_index is not None:
        matches = by_session_turn.get((rec.session_id, rec.turn_index), [])
        if len(matches) == 1:
            return "matched", matches[0], "session_id_and_turn_index"
        if len(matches) > 1:
            return "ambiguous", None, "ambiguous_session_turn"

    if rec.external_case_key and rec.turn_index is not None:
        matches = by_case_turn.get((rec.external_case_key, rec.turn_index), [])
        if len(matches) == 1:
            return "matched", matches[0], "external_case_key_and_turn_index"
        if len(matches) > 1:
            return "ambiguous", None, "ambiguous_case_turn"

    return "unmatched", None, "no_strict_correlation_match"


def preview_offline_trace_import(
    db: Session,
    *,
    run: Run,
    raw_bytes: bytes,
) -> dict[str, Any]:
    """Zero-write preview of offline JSON/JSONL trace import against run turns (R10)."""
    parsed = parse_offline_trace_import(raw_bytes)
    lookups = _build_run_turn_lookup(db, run.id)

    matched_count = 0
    unmatched_count = 0
    ambiguous_count = 0
    malformed_count = 0
    preview_items: list[dict[str, Any]] = []

    for rec in parsed.records:
        outcome, pair, matched_by = _match_offline_record(rec, lookups)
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
                    "turn_execution_id": pair[0].id if pair else rec.turn_execution_id,
                    "external_case_key": pair[1].external_case_key
                    if pair
                    else rec.external_case_key,
                    "turn_index": pair[0].turn_index if pair else rec.turn_index,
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
    """Commit offline JSON/JSONL trace import with immutable history & raw preservation (R10)."""
    parsed = parse_offline_trace_import(raw_bytes)
    lookups = _build_run_turn_lookup(db, run.id)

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
    skipped_unmatched = 0
    skipped_ambiguous = 0
    skipped_malformed = 0

    for rec in parsed.records:
        outcome, pair, matched_by = _match_offline_record(rec, lookups)
        if outcome != "matched" or pair is None:
            if outcome == "ambiguous":
                skipped_ambiguous += 1
            elif outcome == "malformed":
                skipped_malformed += 1
            else:
                skipped_unmatched += 1
            continue

        turn, case_exec = pair
        norm = extract_and_normalize_trace(rec.raw_bytes, profile_cfg)
        final_status = (
            "partial"
            if norm.parse_status != "ok" or len(norm.missing_evidence_flags) > 0
            else "imported_offline"
        )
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
                "matched_session_id": case_exec.session_id,
                "matched_turn_index": turn.turn_index,
                "user_id_inference_used": False,
                "offline_import_file_sha256": parsed.file_sha256,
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
        if final_status == "partial":
            partial_count += 1
        else:
            imported_count += 1

    return {
        "run_id": run.id,
        "file_sha256": parsed.file_sha256,
        "imported_count": imported_count,
        "partial_count": partial_count,
        "skipped_unmatched": skipped_unmatched,
        "skipped_ambiguous": skipped_ambiguous,
        "skipped_malformed": skipped_malformed,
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
