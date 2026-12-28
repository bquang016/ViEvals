"""Phase 4.1 Execution Worker: active independent heartbeat, lease-fenced turn execution,
capability-based fixture hooks, saturation distinction, outbox relay & Redis wake-up (L02/L03).
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import socket
import threading
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

import httpx
import redis
from sqlalchemy.orm import Session, sessionmaker

from vieval_backend.config import Settings, get_settings
from vieval_backend.db import build_engine, build_session_factory
from vieval_backend.errors import AppError
from vieval_backend.execution_service import (
    ClaimedTurnLease,
    LifecycleAdmissionBlockedError,
    StaleLeaseFenceError,
    admit_fixture_hook,
    claim_turn_lease_detailed,
    commit_turn_outcome,
    heartbeat_turn_lease,
    mark_turn_running,
    reconcile_durable_execution,
    record_fixture_hook_outcome,
    record_fixture_hook_skipped,
    relay_outbox_events,
    sweep_stale_leases,
)
from vieval_backend.target_security import resolve_scoped_target_secret
from vieval_core.artifacts import LocalFilesystemArtifactStore
from vieval_core.capabilities import AdapterCapabilities
from vieval_core.execution_engine import (
    LIVE_EXECUTION_LOCKED_P41,
    SyntheticTargetExecutor,
    decide_execution_retry,
    parse_raw_response_payload,
)
from vieval_core.interfaces import TargetInvocationResult
from vieval_core.network_guard import NetworkPolicy, NetworkPolicyError
from vieval_core.secrets import AesGcmSecretStore, SecretStoreError
from vieval_core.target_adapters import (
    LangflowTargetAdapter,
    LangflowTargetConfig,
    RestTargetAdapter,
    RestTargetConfig,
)

logger = logging.getLogger("vieval_worker.execution")

_SYNTHETIC_EXECUTOR = SyntheticTargetExecutor()
_SESSION_FACTORY_CACHE: dict[str, sessionmaker[Session]] = {}
_CACHE_LOCK = threading.Lock()


def _get_cached_session_factory(database_url: str) -> sessionmaker[Session]:
    """Reuse a single pooled SQLAlchemy engine per DB URL inside worker processes."""
    with _CACHE_LOCK:
        sf = _SESSION_FACTORY_CACHE.get(database_url)
        if sf is None:
            sf = build_session_factory(build_engine(database_url))
            _SESSION_FACTORY_CACHE[database_url] = sf
        return sf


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
        return


def _resolve_explicit_synthetic_kind(target_cfg: dict[str, Any]) -> str:
    """Resolve explicit configured synthetic target kind with zero name/field heuristics (R04)."""
    tpl = target_cfg.get("input_template")
    tpl_kind = tpl.get("_synthetic_target_kind") if isinstance(tpl, dict) else None
    kind = target_cfg.get("synthetic_target_kind") or tpl_kind
    if isinstance(kind, str) and kind in {
        "generic_synthetic",
        "foodgo_synthetic",
        "it_helpdesk_json",
    }:
        return kind
    return "generic_synthetic"


def _invoke_target_for_lease(
    *,
    lease: ClaimedTurnLease,
    settings: Settings,
    synthetic_executor: SyntheticTargetExecutor,
    session_factory: sessionmaker[Session] | None = None,
    http_client: httpx.AsyncClient | None = None,
) -> tuple[TargetInvocationResult, bytes, bytes, dict[str, Any]]:
    """Invoke target safely with truthful evidence provenance (M02, M04)."""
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
    normalized_request_bytes = json.dumps(request_envelope, sort_keys=True, default=str).encode(
        "utf-8"
    )

    if (
        lease.run_mode == "live"
        and LIVE_EXECUTION_LOCKED_P41
        and not settings.allow_limited_live_execution
    ):
        return (
            TargetInvocationResult(
                status_code=None,
                error_code="LIVE_EXECUTION_LOCKED",
                error_message="Live execution is locked in Phase 4.1.",
            ),
            normalized_request_bytes,
            b"",
            {
                "request_provenance": "normalized_reconstructed",
                "response_provenance": "unavailable",
                "raw_wire_request_available": False,
                "raw_wire_response_available": False,
            },
        )

    # Read trusted internal compiled-state strictly from immutable config_snapshot (M02, IA412-03)
    compiled_contract = lease.config_snapshot.get("compiled_execution_contract") or {}
    compiled_by_p40 = (
        bool(compiled_contract.get("payload_compiled_by_p40", False))
        if isinstance(compiled_contract, dict)
        else False
    )
    outbound_payload = (
        dict(lease.resolved_input)
        if compiled_by_p40
        else {**lease.resolved_input, "metadata": dict(lease.request_metadata)}
    )

    use_http_mock = bool(target_cfg.get("use_http_mock", False)) or http_client is not None
    use_limited_live = lease.run_mode == "live" and settings.allow_limited_live_execution
    if (use_http_mock and lease.run_mode == "mock") or use_limited_live:
        policy = NetworkPolicy(
            allow_external_cloud=settings.allow_external_cloud if use_limited_live else False,
            allowed_origins=list(settings.allowed_local_origins_list),
        )
        secret_value: str | None = None
        auth_type = str(target_cfg.get("auth_type", "none"))
        secret_ref_id = target_snap.get("secret_ref_id")
        if (use_limited_live or secret_ref_id) and auth_type != "none":
            if session_factory is None:
                return (
                    TargetInvocationResult(
                        status_code=None,
                        error_code="TARGET_SECRET_RESOLUTION_FAILED",
                        error_message="Worker session factory unavailable for secret resolution.",
                    ),
                    normalized_request_bytes,
                    b"",
                    {
                        "request_provenance": "normalized_reconstructed",
                        "response_provenance": "unavailable",
                        "raw_wire_request_available": False,
                        "raw_wire_response_available": False,
                    },
                )
            try:
                secret_store = AesGcmSecretStore(
                    active_key_b64=settings.master_key,
                    active_key_version=settings.master_key_version,
                    legacy_keys_b64=settings.legacy_master_keys_map,
                    allowed_env_refs=settings.allowed_env_secret_refs_set,
                )
                with session_factory() as sec_db:
                    secret_value = resolve_scoped_target_secret(
                        sec_db,
                        project_id=lease.project_id,
                        secret_ref_id=str(secret_ref_id) if secret_ref_id else None,
                        auth_type=auth_type,
                        secret_store=secret_store,
                    )
            except (AppError, SecretStoreError) as exc:
                err_code = (
                    exc.code if isinstance(exc, AppError) else "TARGET_SECRET_RESOLUTION_FAILED"
                )
                err_msg = exc.message if isinstance(exc, AppError) else str(exc)
                return (
                    TargetInvocationResult(
                        status_code=None,
                        error_code=err_code,
                        error_message=err_msg,
                    ),
                    normalized_request_bytes,
                    b"",
                    {
                        "request_provenance": "normalized_reconstructed",
                        "response_provenance": "unavailable",
                        "raw_wire_request_available": False,
                        "raw_wire_response_available": False,
                    },
                )

        try:
            if use_limited_live:
                # The worker owns request reservations and retries. Each adapter invocation
                # must represent a single outbound request in live mode.
                target_cfg["max_retries"] = 0
            if adapter_type == "langflow":
                lf_cfg = LangflowTargetConfig.model_validate(target_cfg)
                adapter: RestTargetAdapter | LangflowTargetAdapter = LangflowTargetAdapter(
                    config=lf_cfg,
                    policy=policy,
                    secret_value=secret_value,
                    client=http_client,
                )
            else:
                rest_cfg = RestTargetConfig.model_validate(target_cfg)
                adapter = RestTargetAdapter(
                    config=rest_cfg,
                    policy=policy,
                    secret_value=secret_value,
                    client=http_client,
                )
        except NetworkPolicyError as exc:
            return (
                TargetInvocationResult(
                    status_code=None,
                    error_code="NETWORK_POLICY_BLOCKED",
                    error_message=str(exc),
                ),
                normalized_request_bytes,
                b"",
                {
                    "request_provenance": "normalized_reconstructed",
                    "response_provenance": "unavailable",
                    "raw_wire_request_available": False,
                    "raw_wire_response_available": False,
                },
            )

        res = asyncio.run(
            adapter.invoke(
                payload=outbound_payload,
                session_id=lease.session_id,
                idempotency_key=lease.idempotency_key if caps.supports_idempotency_key else None,
                timeout_sec=lease.request_timeout_sec,
            )
        )
        # Truthful wire provenance: raw_wire ONLY when genuine wire bytes exist (M04, IA412-05)
        if res.raw_request_bytes is not None:
            req_bytes = res.raw_request_bytes
            req_prov = "raw_wire"
            raw_req_avail = True
        else:
            req_bytes = normalized_request_bytes
            req_prov = "normalized_reconstructed"
            raw_req_avail = False

        if res.raw_response_bytes is not None:
            raw_resp = res.raw_response_bytes
            resp_prov = "raw_wire" if len(raw_resp) > 0 else "unavailable"
            raw_resp_avail = len(raw_resp) > 0
        elif res.response_json is not None and res.error_code is None:
            # Never pretend normalized JSON is raw wire bytes (M04)
            raw_resp = json.dumps(res.response_json, ensure_ascii=False).encode("utf-8")
            resp_prov = "normalized_reconstructed"
            raw_resp_avail = False
        else:
            raw_resp = b""
            resp_prov = "unavailable"
            raw_resp_avail = False

        return (
            res,
            req_bytes,
            raw_resp,
            {
                "request_provenance": req_prov,
                "response_provenance": resp_prov,
                "raw_wire_request_available": raw_req_avail,
                "raw_wire_response_available": raw_resp_avail,
            },
        )

    # Explicit configured synthetic target execution (zero name/field heuristics — R04, M04)
    target_kind = _resolve_explicit_synthetic_kind(target_cfg)
    tpl = (
        target_cfg.get("input_template")
        if isinstance(target_cfg.get("input_template"), dict)
        else {}
    )
    sim_latency = float(
        target_cfg.get("simulated_latency_ms")
        or (tpl.get("_simulated_latency_ms") if isinstance(tpl, dict) else 0.0)
        or 0.0
    )
    fault_cfg = (
        target_cfg.get("simulated_fault")
        if isinstance(target_cfg.get("simulated_fault"), dict)
        else None
    )
    res, raw_resp = synthetic_executor.invoke(
        target_kind=target_kind,
        adapter_type=adapter_type,
        payload=outbound_payload,
        session_id=lease.session_id,
        turn_index=lease.turn_index,
        attempt_no=lease.attempt_no,
        idempotency_key=lease.idempotency_key if caps.supports_idempotency_key else None,
        simulated_latency_ms=sim_latency,
        fault_config=fault_cfg,
    )
    resp_prov = "synthetic" if len(raw_resp) > 0 else "unavailable"
    return (
        res,
        normalized_request_bytes,
        raw_resp,
        {
            "request_provenance": "synthetic",
            "response_provenance": resp_prov,
            "raw_wire_request_available": False,
            "raw_wire_response_available": False,
            "synthetic_target_kind": target_kind,
        },
    )


def _start_active_heartbeat(
    *,
    session_factory: sessionmaker[Session],
    lease: ClaimedTurnLease,
    worker_id: str,
    stop_event: threading.Event,
    lease_lost_event: threading.Event,
    beat_counter: list[int],
) -> threading.Thread:
    """Spawn an independent daemon heartbeat thread active during invocation (R02, L02)."""
    interval = max(0.2, float(lease.lease_heartbeat_sec))

    def _loop() -> None:
        while not stop_event.wait(interval):
            try:
                with session_factory() as hb_db:
                    ok = heartbeat_turn_lease(
                        hb_db,
                        turn_execution_id=lease.turn_execution_id,
                        worker_id=worker_id,
                        lease_epoch=lease.lease_epoch,
                        lease_duration_sec=lease.lease_duration_sec,
                    )
                if ok:
                    beat_counter[0] += 1
                else:
                    lease_lost_event.set()
                    return
            except Exception:
                return

    t = threading.Thread(target=_loop, name=f"hb-{lease.turn_execution_id[:8]}", daemon=True)
    t.start()
    return t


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
    """Execute a single turn with active heartbeat, fencing, fixture hooks & saturation status."""
    cfg = settings or get_settings()
    sf = session_factory or _get_cached_session_factory(cfg.database_url)
    store = artifact_store or LocalFilesystemArtifactStore(
        cfg.artifact_root, max_bytes=cfg.artifact_max_bytes
    )
    wid = worker_id or default_worker_id()
    syn = synthetic_executor or _SYNTHETIC_EXECUTOR

    # 1. Atomically claim lease + concurrency/request/budget (R01 distinguishes saturated)
    with sf() as db:
        claim = claim_turn_lease_detailed(db, turn_execution_id=turn_execution_id, worker_id=wid)
    if claim.status == "saturated":
        return {"status": "saturated", "turn_execution_id": turn_execution_id}
    if claim.lease is None:
        return {
            "status": "skipped_or_not_claimable",
            "reason": claim.reason,
            "turn_execution_id": turn_execution_id,
        }
    lease = claim.lease

    if fault_hook is not None:
        fault_hook("after_claim", lease)

    # 2. Verify unexpired fence & run lifecycle before target invocation (R02, R03)
    try:
        with sf() as db:
            mark_turn_running(
                db,
                turn_execution_id=lease.turn_execution_id,
                worker_id=wid,
                lease_epoch=lease.lease_epoch,
            )
    except LifecycleAdmissionBlockedError:
        return {"status": "lifecycle_blocked_before_send", "turn_execution_id": turn_execution_id}
    except StaleLeaseFenceError:
        return {"status": "stale_fence_before_send", "turn_execution_id": turn_execution_id}

    # 2b. Capability-based fixture setup with budget admission & fencing BEFORE hook (M03, IA412-04)
    if lease.turn_index == 1 and lease.fixture_status == "setup_pending":
        fx_err: str | None
        with sf() as db:
            admitted, admit_err = admit_fixture_hook(db, lease=lease, phase="setup")
        if not admitted:
            ok, fx_err = False, admit_err or "FIXTURE_ADMISSION_DENIED"
            with sf() as db:
                record_fixture_hook_skipped(
                    db,
                    run_id=lease.run_id,
                    case_execution_id=lease.case_execution_id,
                    phase="setup",
                    reason_code=fx_err,
                )
        else:
            try:
                ok, fx_err = syn.run_fixture_hook(
                    phase="setup", session_id=lease.session_id, spec=lease.fixture_setup_spec
                )
                with sf() as db:
                    record_fixture_hook_outcome(
                        db,
                        run_id=lease.run_id,
                        case_execution_id=lease.case_execution_id,
                        phase="setup",
                        ok=ok,
                        error_code=fx_err,
                    )
            except Exception as exc:
                ok, fx_err = False, f"FIXTURE_SETUP_UNCERTAIN:{type(exc).__name__}"
                with sf() as db:
                    record_fixture_hook_skipped(
                        db,
                        run_id=lease.run_id,
                        case_execution_id=lease.case_execution_id,
                        phase="setup",
                        reason_code=fx_err,
                        uncertain=True,
                    )
        if not ok:
            now_ts = datetime.now(UTC)
            with sf() as db:
                commit_res = commit_turn_outcome(
                    db,
                    artifact_store=store,
                    lease=lease,
                    outcome="blocked",
                    attempt_outcome="blocked",
                    request_correlation_id=f"req_{uuid.uuid4().hex[:12]}",
                    raw_request_bytes=b"{}",
                    raw_response_bytes=b"",
                    response_text=None,
                    parse_status="not_applicable",
                    http_status=None,
                    latency_ms=0.0,
                    usage_metadata={
                        "evidence_provenance": {
                            "request_provenance": "unavailable",
                            "response_provenance": "unavailable",
                            "raw_wire_request_available": False,
                            "raw_wire_response_available": False,
                        }
                    },
                    error_code=fx_err or "FIXTURE_SETUP_FAILED",
                    error_message="Fixture setup failed or denied; blocking dependent turns.",
                    started_at=now_ts,
                    finished_at=now_ts,
                )
            return {"status": "committed", **commit_res}

    if fault_hook is not None:
        fault_hook("before_invoke", lease)

    # 3. Invoke target with active independent heartbeat thread (R02, L02)
    stop_hb = threading.Event()
    lease_lost = threading.Event()
    beat_counter = [0]
    hb_thread = _start_active_heartbeat(
        session_factory=sf,
        lease=lease,
        worker_id=wid,
        stop_event=stop_hb,
        lease_lost_event=lease_lost,
        beat_counter=beat_counter,
    )

    req_corr_id = f"req_{uuid.uuid4().hex[:12]}"
    started_at = datetime.now(UTC)
    try:
        inv_res, raw_req_bytes, raw_resp_bytes, provenance_meta = _invoke_target_for_lease(
            lease=lease,
            settings=cfg,
            synthetic_executor=syn,
            session_factory=sf,
            http_client=http_client,
        )
    finally:
        stop_hb.set()
        hb_thread.join(timeout=2.0)
    finished_at = datetime.now(UTC)

    if lease_lost.is_set():
        return {
            "status": "stale_fence_lost_during_heartbeat",
            "turn_execution_id": turn_execution_id,
        }

    if fault_hook is not None:
        fault_hook("after_invoke_before_commit", lease)

    # 4. Determine outcome via application-owned retry & side-effect safety rules (R13)
    target_snap = lease.config_snapshot.get("target_version") or {}
    caps = AdapterCapabilities.model_validate(target_snap.get("capabilities") or {})

    parsed_body, parse_status = parse_raw_response_payload(raw_resp_bytes)
    if (
        lease.run_mode == "live"
        and target_snap.get("adapter_type") == "langflow"
        and isinstance(parsed_body, dict)
        and isinstance(parsed_body.get("session_id"), str)
        and parsed_body["session_id"] != lease.session_id
    ):
        inv_res.error_code = "LANGFLOW_SESSION_MISMATCH"
        inv_res.error_message = "Langflow returned a different session than the requested session."
        inv_res.response_text = None
    if not raw_resp_bytes and inv_res.error_code is not None:
        # Honest provenance when transport failed with no wire response bytes (H05, H-AC11)
        parse_status = "unavailable"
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

    # Truthful session continuity & optional trace ref observation (R05, IA410-05)
    continuity = "unknown"
    if not caps.supports_session_reset:
        continuity = "not_supported"
    elif isinstance(parsed_body, dict) and parsed_body.get("session_id") == lease.session_id:
        tc_obs = parsed_body.get("session_turn_count")
        if lease.turn_index == 1 or (isinstance(tc_obs, int) and tc_obs >= lease.turn_index):
            continuity = "verified"
        elif isinstance(tc_obs, int):
            continuity = "broken"
    elif isinstance(parsed_body, dict) and isinstance(parsed_body.get("session_id"), str):
        continuity = "broken"

    trace_ref: str | None = None
    trace_status = "not_configured"
    if isinstance(parsed_body, dict) and isinstance(parsed_body.get("trace_id"), str):
        trace_ref = parsed_body["trace_id"]
        trace_status = "captured_ref"

    merged_usage: dict[str, Any] = dict(inv_res.usage_metadata or {})
    merged_usage["evidence_provenance"] = provenance_meta

    # 5. Authoritative fenced commit (rejects stale/expired workers atomically — L02)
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
                usage_metadata=merged_usage,
                error_code=err_code,
                error_message=err_msg,
                started_at=started_at,
                finished_at=finished_at,
                session_continuity_status=continuity,
                trace_ref_id=trace_ref,
                trace_status=trace_status,
            )
    except StaleLeaseFenceError:
        logger.warning(
            "Rejected stale/expired lease commit for turn %s (worker=%s, epoch=%s)",
            lease.turn_execution_id,
            wid,
            lease.lease_epoch,
        )
        return {"status": "stale_fence_rejected", "turn_execution_id": turn_execution_id}

    # 5b. Capability-based fixture teardown with durable skipped/uncertain accounting (M03)
    # Manual-required / manual-acknowledged fixtures must NEVER invoke automatic teardown.
    if (
        lease.is_last_turn
        and final_outcome in {"completed", "error", "uncertain"}
        and lease.fixture_teardown_spec is not None
        and caps.supports_fixture_hooks
        and lease.fixture_status not in {"not_required", "manual_required", "manual_acknowledged"}
    ):
        with sf() as db:
            td_admitted, td_admit_err = admit_fixture_hook(db, lease=lease, phase="teardown")
        if td_admitted:
            try:
                td_ok, td_err = syn.run_fixture_hook(
                    phase="teardown", session_id=lease.session_id, spec=lease.fixture_teardown_spec
                )
                with sf() as db:
                    record_fixture_hook_outcome(
                        db,
                        run_id=lease.run_id,
                        case_execution_id=lease.case_execution_id,
                        phase="teardown",
                        ok=td_ok,
                        error_code=td_err,
                    )
            except Exception as exc:
                with sf() as db:
                    record_fixture_hook_skipped(
                        db,
                        run_id=lease.run_id,
                        case_execution_id=lease.case_execution_id,
                        phase="teardown",
                        reason_code=f"FIXTURE_TEARDOWN_UNCERTAIN:{type(exc).__name__}",
                        uncertain=True,
                    )
        elif td_admit_err != "FIXTURE_MANUAL_ONLY":
            logger.warning("Fixture teardown skipped due to budget/fence: %s", td_admit_err)
            with sf() as db:
                record_fixture_hook_skipped(
                    db,
                    run_id=lease.run_id,
                    case_execution_id=lease.case_execution_id,
                    phase="teardown",
                    reason_code=td_admit_err or "FIXTURE_TEARDOWN_ADMISSION_DENIED",
                )

    if fault_hook is not None:
        fault_hook("after_commit", lease)

    # 6. Best-effort Redis wake-up & outbox relay for any newly enqueued sequential/retry turn
    publish_run_wakeup(cfg.redis_url, lease.run_id, int(commit_res["event_seq"]))
    if dispatch_fn is not None:
        with sf() as db:
            relay_outbox_events(db, dispatch_fn=dispatch_fn, run_id=lease.run_id)

    return {"status": "committed", "heartbeats_sent": beat_counter[0], **commit_res}


def run_worker_housekeeping(
    *,
    session_factory: sessionmaker[Session],
    dispatch_fn: Callable[[str, dict[str, Any]], None],
    run_id: str | None = None,
    stale_queued_after_sec: float = 2.0,
) -> dict[str, Any]:
    """Sweep stale leases and reconcile lost/unpublished outbox events from PG (R01, L02)."""
    with session_factory() as db:
        return reconcile_durable_execution(
            db,
            dispatch_fn=dispatch_fn,
            run_id=run_id,
            stale_queued_after_sec=stale_queued_after_sec,
        )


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


def execute_trace_collection_job(
    turn_execution_id: str,
    *,
    poll_attempt: int = 1,
    trace_job_epoch: int | None = None,
    connector_override_id: str | None = None,
    profile_override_id: str | None = None,
    session_factory: sessionmaker[Session] | None = None,
    artifact_store: LocalFilesystemArtifactStore | None = None,
    settings: Settings | None = None,
    http_client: httpx.Client | None = None,
) -> dict[str, Any]:
    """Collect trace evidence for one turn asynchronously without ever replaying chatbot (P4.2)."""
    from vieval_backend.trace_service import collect_trace_for_turn

    cfg = settings or get_settings()
    sf = session_factory or _get_cached_session_factory(cfg.database_url)
    store = artifact_store or LocalFilesystemArtifactStore(
        cfg.artifact_root, max_bytes=cfg.artifact_max_bytes
    )
    with sf() as db:
        res = collect_trace_for_turn(
            db,
            turn_execution_id=turn_execution_id,
            artifact_store=store,
            poll_attempt=poll_attempt,
            trace_job_epoch=trace_job_epoch,
            connector_override_id=connector_override_id,
            profile_override_id=profile_override_id,
            allowed_local_origins=list(cfg.allowed_local_origins_list),
            http_client=http_client,
        )
    run_id = res.get("run_id")
    if isinstance(run_id, str) and run_id:
        publish_run_wakeup(cfg.redis_url, run_id, 0)
    return res


__all__ = [
    "execute_trace_collection_job",
    "execute_turn_job",
    "extend_worker_heartbeat",
    "get_synthetic_executor",
    "publish_run_wakeup",
    "run_worker_housekeeping",
    "sweep_stale_leases",
]
