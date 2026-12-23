"""Phase 4.1 Execution Worker: lease-fenced turn execution, adapter dispatch, bounded safe retries,
raw artifact evidence capture, outbox relay, and Redis wake-up signals (L02, L03, R06-R23).
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import socket
import threading
import time
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

import httpx
import redis
from sqlalchemy.orm import Session, sessionmaker

from vieval_backend.config import Settings, get_settings
from vieval_backend.db import build_engine, build_session_factory
from vieval_backend.execution_service import (
    ClaimedTurnLease,
    StaleLeaseFenceError,
    claim_turn_lease,
    commit_turn_outcome,
    heartbeat_turn_lease,
    mark_turn_running,
    relay_outbox_events,
    sweep_stale_leases,
)
from vieval_core.artifacts import LocalFilesystemArtifactStore
from vieval_core.capabilities import AdapterCapabilities
from vieval_core.execution_engine import (
    LIVE_EXECUTION_LOCKED_P41,
    SyntheticTargetExecutor,
    decide_execution_retry,
    parse_raw_response_payload,
)
from vieval_core.interfaces import TargetInvocationResult
from vieval_core.network_guard import NetworkPolicy
from vieval_core.target_adapters import (
    LangflowTargetAdapter,
    LangflowTargetConfig,
    RestTargetAdapter,
    RestTargetConfig,
)

logger = logging.getLogger("vieval_worker.execution")

# Shared per-process synthetic executor preserving isolated session state keyed by session_id
_SYNTHETIC_EXECUTOR = SyntheticTargetExecutor()


def get_synthetic_executor() -> SyntheticTargetExecutor:
    return _SYNTHETIC_EXECUTOR


def default_worker_id() -> str:
    return f"worker-{socket.gethostname()}-{os.getpid()}-{threading.get_ident()}"


def publish_run_wakeup(redis_url: str, run_id: str, event_seq: int) -> None:
    """Best-effort Redis pub/sub wake-up signal; PostgreSQL run_events is source of truth."""
    try:
        client = redis.Redis.from_url(redis_url, socket_connect_timeout=0.5, socket_timeout=0.5)
        try:
            client.publish(f"vieval:run_events:{run_id}", str(event_seq))
        finally:
            client.close()
    except Exception:
        # Wake-up failure must NEVER affect durability or commit state (L03)
        return


def _invoke_target_for_lease(
    *,
    lease: ClaimedTurnLease,
    settings: Settings,
    synthetic_executor: SyntheticTargetExecutor,
    http_client: httpx.AsyncClient | None = None,
) -> tuple[TargetInvocationResult, bytes, bytes]:
    """Invoke target safely (synthetic zero-network or authorized local mock HTTPX).

    Returns (invocation_result, raw_request_bytes, raw_response_bytes).
    """
    target_snap = lease.config_snapshot.get("target_version") or {}
    adapter_type = str(target_snap.get("adapter_type", "rest"))
    target_cfg = dict(target_snap.get("config_non_secret") or {})
    caps = AdapterCapabilities.model_validate(target_snap.get("capabilities") or {})

    request_envelope: dict[str, Any] = {
        "session_id": lease.session_id,
        "turn_index": lease.turn_index,
        "idempotency_key": lease.idempotency_key if caps.supports_idempotency_key else None,
        "input": lease.resolved_input,
        "metadata": lease.request_metadata,
    }
    raw_request_bytes = json.dumps(request_envelope, sort_keys=True, default=str).encode("utf-8")

    if lease.run_mode == "live" and LIVE_EXECUTION_LOCKED_P41:
        return (
            TargetInvocationResult(
                status_code=None,
                error_code="LIVE_EXECUTION_LOCKED",
                error_message="Live execution is locked in Phase 4.1.",
            ),
            raw_request_bytes,
            b"",
        )

    use_http_mock = bool(target_cfg.get("use_http_mock", False)) or http_client is not None
    if use_http_mock and lease.run_mode == "mock":
        policy = NetworkPolicy(
            allow_external_cloud=False,  # Strictly locked in P4.1 ($0)
            allowed_origins=list(settings.allowed_local_origins_list),
        )
        if adapter_type == "langflow":
            lf_cfg = LangflowTargetConfig.model_validate(target_cfg)
            adapter: RestTargetAdapter | LangflowTargetAdapter = LangflowTargetAdapter(
                config=lf_cfg,
                policy=policy,
                client=http_client,
            )
        else:
            rest_cfg = RestTargetConfig.model_validate(target_cfg)
            adapter = RestTargetAdapter(
                config=rest_cfg,
                policy=policy,
                client=http_client,
            )

        res = asyncio.run(
            adapter.invoke(
                payload={**lease.resolved_input, "metadata": lease.request_metadata},
                session_id=lease.session_id,
                idempotency_key=lease.idempotency_key if caps.supports_idempotency_key else None,
                timeout_sec=lease.request_timeout_sec,
            )
        )
        raw_resp = (
            json.dumps(res.response_json, ensure_ascii=False).encode("utf-8")
            if res.response_json is not None
            else (res.response_text or "").encode("utf-8")
        )
        return res, raw_request_bytes, raw_resp

    # Default Phase 4.1 deterministic synthetic target execution (FoodGo-style or IT Helpdesk JSON)
    target_name = str(target_snap.get("target_name", "")).lower()
    target_kind = str(target_cfg.get("synthetic_target_kind", ""))
    if not target_kind:
        if "helpdesk" in target_name or "ticket_context" in lease.resolved_input:
            target_kind = "it_helpdesk_json"
        else:
            target_kind = "foodgo_synthetic"

    sim_latency = float(target_cfg.get("simulated_latency_ms", 0.0))
    fault_cfg = (
        target_cfg.get("simulated_fault")
        if isinstance(target_cfg.get("simulated_fault"), dict)
        else None
    )
    merged_payload = {**lease.resolved_input, "metadata": lease.request_metadata}
    res, raw_resp = synthetic_executor.invoke(
        target_kind=target_kind,
        adapter_type=adapter_type,
        payload=merged_payload,
        session_id=lease.session_id,
        turn_index=lease.turn_index,
        attempt_no=lease.attempt_no,
        idempotency_key=lease.idempotency_key if caps.supports_idempotency_key else None,
        simulated_latency_ms=sim_latency,
        fault_config=fault_cfg,
    )
    return res, raw_request_bytes, raw_resp


def execute_turn_job(
    turn_execution_id: str,
    *,
    session_factory: sessionmaker[Session] | None = None,
    artifact_store: LocalFilesystemArtifactStore | None = None,
    settings: Settings | None = None,
    worker_id: str | None = None,
    dispatch_fn: Callable[[str, dict[str, Any]], None] | None = None,
    synthetic_executor: SyntheticTargetExecutor | None = None,
    http_client: httpx.AsyncClient | None = None,
    fault_hook: Callable[[str, ClaimedTurnLease], None] | None = None,
) -> dict[str, Any]:
    """Execute a single turn with monotonic lease fencing, retry safety, and outbox relay."""
    cfg = settings or get_settings()
    sf = session_factory or build_session_factory(build_engine(cfg.database_url))
    store = artifact_store or LocalFilesystemArtifactStore(
        cfg.artifact_root, max_bytes=cfg.artifact_max_bytes
    )
    wid = worker_id or default_worker_id()
    syn = synthetic_executor or _SYNTHETIC_EXECUTOR

    # 1. Atomically claim lease + concurrency/request/budget reservation
    with sf() as db:
        lease = claim_turn_lease(db, turn_execution_id=turn_execution_id, worker_id=wid)
    if lease is None:
        return {"status": "skipped_or_not_claimable", "turn_execution_id": turn_execution_id}

    if fault_hook is not None:
        fault_hook("after_claim", lease)

    # 2. Verify fence & transition leased -> running right before external/mock invocation
    try:
        with sf() as db:
            mark_turn_running(
                db,
                turn_execution_id=lease.turn_execution_id,
                worker_id=wid,
                lease_epoch=lease.lease_epoch,
            )
    except StaleLeaseFenceError:
        return {"status": "stale_fence_before_send", "turn_execution_id": turn_execution_id}

    if fault_hook is not None:
        fault_hook("before_invoke", lease)

    # 3. Invoke target (with optional heartbeat extension check)
    req_corr_id = f"req_{uuid.uuid4().hex[:12]}"
    started_at = datetime.now(UTC)
    inv_res, raw_req_bytes, raw_resp_bytes = _invoke_target_for_lease(
        lease=lease,
        settings=cfg,
        synthetic_executor=syn,
        http_client=http_client,
    )
    finished_at = datetime.now(UTC)

    if fault_hook is not None:
        fault_hook("after_invoke_before_commit", lease)

    # 4. Determine outcome via application-owned retry & side-effect safety rules (R13)
    target_snap = lease.config_snapshot.get("target_version") or {}
    caps = AdapterCapabilities.model_validate(target_snap.get("capabilities") or {})

    _, parse_status = parse_raw_response_payload(raw_resp_bytes)
    if inv_res.error_code is None:
        final_outcome: Any = "completed"
        attempt_outcome: Any = "completed"
        err_code = None
        err_msg = None
    else:
        decision = decide_execution_retry(
            error_code=inv_res.error_code,
            http_status=inv_res.status_code,
            capabilities=caps,
            attempt_no=lease.attempt_no,
            max_safe_retries=lease.max_safe_retries,
            proven_not_sent=inv_res.error_code
            in {"NETWORK_POLICY_BLOCKED", "LIVE_EXECUTION_LOCKED"},
        )
        if decision.action == "retry":
            final_outcome = "retry_wait"
            attempt_outcome = "transient_error"
            err_code = inv_res.error_code
            err_msg = inv_res.error_message
            if decision.backoff_sec > 0:
                time.sleep(min(decision.backoff_sec, 0.25))
        elif decision.action == "uncertain":
            final_outcome = "uncertain"
            attempt_outcome = "timeout_unknown"
            err_code = decision.reason_code
            err_msg = decision.reason_message
        else:
            final_outcome = "error"
            attempt_outcome = "fatal_error"
            err_code = inv_res.error_code
            err_msg = inv_res.error_message

    # 5. Authoritative fenced commit (rejects stale workers atomically — L02)
    try:
        with sf() as db:
            commit_res = commit_turn_outcome(
                db,
                artifact_store=store,
                lease=lease,
                outcome=final_outcome,
                attempt_outcome=attempt_outcome,
                request_correlation_id=req_corr_id,
                raw_request_bytes=raw_req_bytes,
                raw_response_bytes=raw_resp_bytes,
                response_text=inv_res.response_text,
                parse_status=parse_status,
                http_status=inv_res.status_code,
                latency_ms=inv_res.latency_ms,
                usage_metadata=inv_res.usage_metadata,
                error_code=err_code,
                error_message=err_msg,
                started_at=started_at,
                finished_at=finished_at,
            )
    except StaleLeaseFenceError:
        logger.warning(
            "Rejected stale lease commit for turn %s (worker=%s, epoch=%s)",
            lease.turn_execution_id,
            wid,
            lease.lease_epoch,
        )
        return {"status": "stale_fence_rejected", "turn_execution_id": turn_execution_id}

    if fault_hook is not None:
        fault_hook("after_commit", lease)

    # 6. Best-effort Redis wake-up & outbox relay for any newly enqueued sequential/retry turn
    publish_run_wakeup(cfg.redis_url, lease.run_id, int(commit_res["event_seq"]))
    if dispatch_fn is not None:
        with sf() as db:
            relay_outbox_events(db, dispatch_fn=dispatch_fn, run_id=lease.run_id)

    return {"status": "committed", **commit_res}


def run_worker_housekeeping(
    *,
    session_factory: sessionmaker[Session],
    dispatch_fn: Callable[[str, dict[str, Any]], None],
    run_id: str | None = None,
) -> dict[str, Any]:
    """Sweep stale leases and relay unpublished outbox events (Redis & crash recovery)."""
    with session_factory() as db:
        sweep_res = sweep_stale_leases(db, run_id=run_id)
        published, failed = relay_outbox_events(db, dispatch_fn=dispatch_fn, run_id=run_id)
    return {**sweep_res, "outbox_published": published, "outbox_failed": failed}


def extend_worker_heartbeat(
    *,
    session_factory: sessionmaker[Session],
    turn_execution_id: str,
    worker_id: str,
    lease_epoch: int,
    lease_duration_sec: int,
) -> bool:
    with session_factory() as db:
        return heartbeat_turn_lease(
            db,
            turn_execution_id=turn_execution_id,
            worker_id=worker_id,
            lease_epoch=lease_epoch,
            lease_duration_sec=lease_duration_sec,
        )
