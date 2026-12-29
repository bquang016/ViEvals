"""Phase 5 Hybrid Evaluation Service: profiles, durable jobs, idempotency, workers (R01-R10).

Strictly separated from target execution — zero chatbot replay ever.
Remediated for IA501-03 (full artifact/scope/provenance), IA501-04 (fail-closed provider
governance & frozen config), and IA501-05 (row-locked CAS, lease fencing, rollback-safe error
handling, bounded retries, terminal run & evidence snapshot consistency).
"""

from __future__ import annotations

import asyncio
import json
import logging
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any, Literal
from urllib.parse import urlsplit

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from vieval_backend.config import Settings, get_settings
from vieval_backend.errors import AppError
from vieval_backend.models import (
    ArtifactRef,
    CaseExecution,
    EvaluationJob,
    EvaluationResult,
    EvaluatorProfile,
    OutboxEvent,
    Project,
    ProjectProviderAllowlist,
    ProviderProfile,
    Run,
    TestCase,
    TestTurn,
    TurnAttempt,
    TurnExecution,
    TurnTraceEvidence,
)
from vieval_core.artifacts import LocalFilesystemArtifactStore
from vieval_core.capabilities import AdapterCapabilities
from vieval_core.evaluation_engine import (
    LIVE_JUDGE_LOCKED_P5,
    EvaluatorProfileConfig,
    JudgeBudgetPolicy,
    JudgeBudgetTracker,
    JudgeMode,
    aggregate_case_verdict,
    aggregate_run_summary,
    canonical_eval_hash,
    evaluate_scoped_criteria,
    evaluate_turn_criteria,
)
from vieval_core.interfaces import EvaluationContext
from vieval_core.network_guard import NetworkPolicy
from vieval_core.provider_adapters import (
    DEFAULT_PROVIDER_BASE_URLS,
    DynamicProviderClient,
    ProviderType,
)
from vieval_core.secrets import AesGcmSecretStore, EncryptedSecretRecord, SecretStoreError
from vieval_core.target_adapters import LangflowTargetAdapter

logger = logging.getLogger("vieval_backend.evaluation")

TERMINAL_RUN_STATUSES: frozenset[str] = frozenset(
    {"completed", "completed_with_errors", "failed", "cancelled"}
)


def _utcnow() -> datetime:
    return datetime.now(UTC)


def _as_utc(dt: datetime) -> datetime:
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=UTC)


def _is_postgres(db: Session) -> bool:
    bind = db.get_bind()
    return bind is not None and bind.dialect.name == "postgresql"


def _lock_row(db: Session, model: Any, pk_col: Any, pk_val: Any) -> Any:
    stmt = select(model).where(pk_col == pk_val).execution_options(populate_existing=True)
    if _is_postgres(db):
        stmt = stmt.with_for_update()
    return db.execute(stmt).scalar_one_or_none()


def create_evaluator_profile(
    db: Session,
    *,
    project_id: str,
    user_id: str,
    name: str,
    description: str,
    config: dict[str, Any],
) -> EvaluatorProfile:
    """Create a new versioned immutable EvaluatorProfile (R01, R05, EV09)."""
    proj = db.get(Project, project_id)
    if proj is None:
        raise AppError(status_code=404, code="PROJECT_NOT_FOUND", message="Project not found.")

    validated = EvaluatorProfileConfig.model_validate({**config, "profile_name": name})
    max_ver = db.execute(
        select(func.max(EvaluatorProfile.version_number)).where(
            EvaluatorProfile.project_id == project_id,
            EvaluatorProfile.name == name,
        )
    ).scalar_one_or_none()
    next_ver = int(max_ver or 0) + 1
    cfg_dump = validated.model_dump(mode="json")
    cfg_hash = canonical_eval_hash(cfg_dump)

    row = EvaluatorProfile(
        id=str(uuid.uuid4()),
        project_id=project_id,
        name=name,
        version_number=next_ver,
        description=description,
        judge_enabled_default=bool(validated.judge_enabled),
        config_json=json.dumps(cfg_dump, ensure_ascii=False, sort_keys=True),
        config_hash=cfg_hash,
        is_active=True,
        created_by=user_id,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def list_evaluator_profiles(db: Session, *, project_id: str) -> list[EvaluatorProfile]:
    return list(
        db.execute(
            select(EvaluatorProfile)
            .where(EvaluatorProfile.project_id == project_id, EvaluatorProfile.is_active.is_(True))
            .order_by(EvaluatorProfile.created_at.desc())
        )
        .scalars()
        .all()
    )


def _resolve_judge_provider_status(
    db: Session,
    *,
    project_id: str,
    provider_profile_id: str | None,
    requested_model_id: str | None,
    allow_default_fallback: bool = True,
) -> tuple[bool, str | None, str | None]:
    """Fail-closed provider governance (R04 / IA501-04 / IA502-02)."""
    if not provider_profile_id:
        return False, None, "JUDGE_PROVIDER_NOT_SELECTED"

    allow = db.execute(
        select(ProjectProviderAllowlist).where(
            ProjectProviderAllowlist.project_id == project_id,
            ProjectProviderAllowlist.provider_profile_id == provider_profile_id,
        )
    ).scalar_one_or_none()
    if allow is None:
        return False, None, "JUDGE_PROVIDER_NOT_ALLOWLISTED"

    pp = db.get(ProviderProfile, provider_profile_id)
    if pp is None or not pp.is_enabled:
        return False, None, "JUDGE_PROVIDER_DISABLED_OR_MISSING"

    # Parse discovered catalog strictly: ONLY judge_eligible is True, never bypass selected_model_id
    try:
        catalog_raw = json.loads(pp.discovered_catalog_json or "[]")
    except (json.JSONDecodeError, ValueError):
        return False, None, "JUDGE_CATALOG_MALFORMED"

    items: list[Any] = []
    if isinstance(catalog_raw, list):
        items = catalog_raw
    elif isinstance(catalog_raw, dict) and isinstance(catalog_raw.get("models"), list):
        items = catalog_raw["models"]

    discovered_eligible_ids: set[str] = set()
    for item in items:
        if isinstance(item, dict):
            mid = str(item.get("id") or item.get("model_id") or "").strip()
            if mid and item.get("judge_eligible") is True:
                discovered_eligible_ids.add(mid)

    if not discovered_eligible_ids:
        return False, None, "JUDGE_CATALOG_EMPTY_OR_NO_ELIGIBLE_MODELS"

    if allow_default_fallback:
        chosen = (requested_model_id or pp.selected_model_id or "").strip() or None
    else:
        chosen = (requested_model_id or "").strip() or None
    if not chosen:
        return False, None, "JUDGE_MODEL_NOT_SELECTED"
    if chosen not in discovered_eligible_ids:
        return False, None, "JUDGE_MODEL_NOT_DISCOVERED_OR_INELIGIBLE"

    try:
        allowed_models_raw = json.loads(allow.allowed_model_ids_json or "[]")
    except (json.JSONDecodeError, ValueError):
        return False, None, "JUDGE_ALLOWLIST_MALFORMED"

    if not isinstance(allowed_models_raw, list) or not all(
        isinstance(x, str) and x.strip() for x in allowed_models_raw
    ):
        return False, None, "JUDGE_ALLOWLIST_MALFORMED"

    if len(allowed_models_raw) > 0 and chosen not in allowed_models_raw:
        return False, None, "JUDGE_MODEL_NOT_ALLOWLISTED"

    return True, chosen, None


def _is_lease_active(
    job: EvaluationJob | None,
    *,
    worker_id: str,
    claimed_epoch: int,
    now: datetime,
) -> bool:
    """Strict CAS + expiry fencing check used on both commit and exception paths (IA502-03)."""
    return (
        job is not None
        and job.status == "running"
        and job.lease_epoch == claimed_epoch
        and job.lease_owner == worker_id
        and job.lease_expires_at is not None
        and _as_utc(job.lease_expires_at) > now
    )


def _compute_run_evidence_snapshot_hash(db: Session, run: Run, *, lock_turns: bool = False) -> str:
    """Compute a fresh deterministic fingerprint of the run's terminal observed & trace evidence."""
    turn_stmt = (
        select(TurnExecution)
        .where(TurnExecution.run_id == run.id)
        .order_by(TurnExecution.id.asc())
        .execution_options(populate_existing=True)
    )
    if lock_turns and _is_postgres(db):
        turn_stmt = turn_stmt.with_for_update()
    turns = list(db.execute(turn_stmt).scalars().all())
    turns.sort(key=lambda t: (t.case_execution_id, t.turn_index))
    traces = {
        tr.turn_execution_id: (tr.id, tr.status, tr.normalized_sha256)
        for tr in db.execute(
            select(TurnTraceEvidence)
            .where(
                TurnTraceEvidence.run_id == run.id,
                TurnTraceEvidence.is_current.is_(True),
            )
            .execution_options(populate_existing=True)
        )
        .scalars()
        .all()
    }
    payload = {
        "run_id": run.id,
        "run_status": run.status,
        "run_snapshot_hash": run.snapshot_hash,
        "last_event_seq": run.last_event_seq,
        "turns": [
            {
                "id": t.id,
                "status": t.status,
                "attempt_count": t.attempt_count,
                "raw_response_artifact_id": t.raw_response_artifact_id,
                "response_size_bytes": t.response_size_bytes,
                "response_preview_sha": canonical_eval_hash(t.response_preview or "")[:16],
                "trace": traces.get(t.id),
            }
            for t in turns
        ],
    }
    return canonical_eval_hash(payload)


def _resolve_turn_observed_response(
    db: Session,
    *,
    run: Run,
    te: TurnExecution,
    artifact_store: LocalFilesystemArtifactStore,
) -> tuple[
    str | None,
    Literal["complete", "truncated", "artifact_unavailable"],
    str | None,
    str,
    str | None,
]:
    """Load full authorized response artifact when attached; fail-closed on truncated preview."""
    if te.raw_response_artifact_id:
        art = db.get(ArtifactRef, te.raw_response_artifact_id)
        if art is None or art.project_id != run.project_id:
            return (
                None,
                "artifact_unavailable",
                f"Authorized response artifact '{te.raw_response_artifact_id}' not in project.",
                "artifact_unavailable",
                None,
            )
        try:
            raw_bytes = artifact_store.read_bytes(
                relative_uri=art.artifact_uri,
                expected_sha256=art.sha256,
            )
            full_text = raw_bytes.decode("utf-8")
            target = json.loads(run.config_snapshot_json or "{}").get("target_version") or {}
            if run.run_mode == "live" and target.get("adapter_type") == "langflow":
                body = json.loads(full_text)
                text, _ = LangflowTargetAdapter._extract_langflow_text(body)
                if text is None:
                    return (
                        None,
                        "artifact_unavailable",
                        "Langflow chat output missing.",
                        "artifact_unavailable",
                        art.sha256,
                    )
                full_text = text
            return full_text, "complete", None, "authorized_raw_artifact", art.sha256
        except Exception as exc:
            return (
                None,
                "artifact_unavailable",
                f"Failed to read verified full response artifact '{art.id}': {type(exc).__name__}",
                "artifact_unavailable",
                art.sha256,
            )

    preview = te.response_preview or ""
    preview_bytes = len(preview.encode("utf-8"))
    if (
        te.response_size_bytes is not None and te.response_size_bytes > preview_bytes
    ) or preview.endswith("...[truncated]"):
        return (
            preview,
            "truncated",
            (
                f"Response preview ({preview_bytes} bytes) is truncated relative to full "
                f"response ({te.response_size_bytes} bytes) and no full artifact is attached."
            ),
            "truncated_preview_only",
            None,
        )
    return preview, "complete", None, "response_preview_complete", None


def _extract_origin(url: str) -> str:
    parsed = urlsplit(url.strip())
    if not parsed.scheme or not parsed.netloc:
        return ""
    return f"{parsed.scheme.lower()}://{parsed.netloc.lower()}"


def _build_secret_store_from_settings(settings: Settings) -> AesGcmSecretStore | None:
    if not settings.master_key:
        return None
    try:
        return AesGcmSecretStore(
            active_key_b64=settings.master_key,
            active_key_version=settings.master_key_version,
            legacy_keys_b64=settings.legacy_master_keys_map,
            allowed_env_refs=settings.allowed_env_secret_refs_set,
        )
    except SecretStoreError:
        return None


def _decrypt_provider_api_key(
    pp: ProviderProfile, secret_store: AesGcmSecretStore | None
) -> tuple[str | None, str | None]:
    """Resolve provider credential via SecretStore without logging plaintext (P5.1 R02)."""
    if pp.secret_source == "none":  # noqa: S105
        return None, "JUDGE_SECRET_NOT_CONFIGURED"
    if secret_store is None:
        return None, "JUDGE_SECRET_STORE_UNAVAILABLE"
    try:
        if pp.secret_source == "env_ref":  # noqa: S105
            if not pp.secret_ref:
                return None, "JUDGE_SECRET_REF_MISSING"
            return secret_store.resolve_env_ref(pp.secret_ref), None
        if pp.secret_source == "encrypted_db":  # noqa: S105
            if not (pp.ciphertext_b64 and pp.nonce_b64 and pp.aad):
                return None, "JUDGE_SECRET_RECORD_INCOMPLETE"
            rec = EncryptedSecretRecord(
                ciphertext_b64=pp.ciphertext_b64,
                nonce_b64=pp.nonce_b64,
                key_version=pp.key_version,
                masked_preview=pp.masked_key_preview,
            )
            return secret_store.decrypt_secret(rec, aad=pp.aad), None
    except SecretStoreError:
        return None, "JUDGE_SECRET_DECRYPT_FAILED"
    return None, "JUDGE_SECRET_SOURCE_UNSUPPORTED"


def _validate_live_judge_gates(
    *,
    settings: Settings,
    pp: ProviderProfile | None,
    fee_warning_acknowledged: bool,
    max_judge_requests: int | None,
    secret_store: AesGcmSecretStore | None,
    bypass_origin_for_mock_transport: bool = False,
) -> tuple[bool, str | None, int, str | None, str | None]:
    """Fail-closed 6-point gate for Live LLM-as-Judge opt-in (P5.1 R02-R03).

    Returns (ok, error_code, http_status, effective_base_url, decrypted_api_key).
    """
    if not settings.allow_limited_live_judge:
        return False, "LIVE_JUDGE_DISABLED_BY_POLICY", 403, None, None
    if not fee_warning_acknowledged:
        return False, "LIVE_JUDGE_FEE_ACK_REQUIRED", 400, None, None
    if max_judge_requests is None or max_judge_requests < 1:
        return False, "LIVE_JUDGE_MAX_REQUESTS_REQUIRED", 400, None, None
    if pp is None or not pp.is_enabled:
        return False, "JUDGE_PROVIDER_DISABLED_OR_MISSING", 400, None, None

    ptype = str(pp.provider_type)
    default_url = {str(k): v for k, v in DEFAULT_PROVIDER_BASE_URLS.items()}.get(ptype, "")
    eff_base_url = (pp.base_url or default_url or "").strip().rstrip("/")
    if not eff_base_url:
        return False, "LIVE_JUDGE_BASE_URL_MISSING", 400, None, None

    if not bypass_origin_for_mock_transport:
        origin = _extract_origin(eff_base_url)
        allowed_origins = {_extract_origin(o) for o in settings.live_judge_allowed_origins_list}
        allowed_origins.discard("")
        if (allowed_origins or not settings.allow_external_cloud) and origin not in allowed_origins:
            return False, "LIVE_JUDGE_ORIGIN_NOT_ALLOWED", 403, eff_base_url, None

    api_key, sec_err = _decrypt_provider_api_key(pp, secret_store)
    if sec_err is not None or not api_key:
        return False, sec_err or "JUDGE_SECRET_UNAVAILABLE", 400, eff_base_url, None

    return True, None, 200, eff_base_url, api_key


def create_evaluation_job(
    db: Session,
    *,
    run_id: str,
    user_id: str,
    evaluator_profile_id: str | None = None,
    inline_config: dict[str, Any] | None = None,
    judge_enabled: bool = False,
    judge_mode: JudgeMode | None = None,
    judge_provider_profile_id: str | None = None,
    judge_model_id: str | None = None,
    fee_warning_acknowledged: bool = False,
    max_judge_requests: int | None = None,
    max_judge_cost_usd: float | None = None,
    max_output_tokens: int = 512,
    force_re_evaluate: bool = False,
    settings: Settings | None = None,
    secret_store: AesGcmSecretStore | None = None,
) -> tuple[EvaluationJob, bool]:
    """Create & enqueue a durable EvaluationJob via Outbox (terminal runs only, zero replay)."""
    run = _lock_row(db, Run, Run.id, run_id)
    if run is None:
        raise AppError(status_code=404, code="RUN_NOT_FOUND", message="Run not found.")

    if run.status not in TERMINAL_RUN_STATUSES:
        raise AppError(
            status_code=409,
            code="RUN_NOT_TERMINAL",
            message=(
                f"Run '{run.id}' must be in a terminal state before evaluation "
                f"(current status: '{run.status}')."
            ),
        )

    profile_row: EvaluatorProfile | None = None
    if evaluator_profile_id:
        profile_row = db.get(EvaluatorProfile, evaluator_profile_id)
        if profile_row is None or profile_row.project_id != run.project_id:
            raise AppError(
                status_code=404,
                code="EVALUATOR_PROFILE_NOT_FOUND",
                message="Evaluator profile not found in this project.",
            )
        raw_cfg = json.loads(profile_row.config_json or "{}")
    elif inline_config is not None:
        raw_cfg = dict(inline_config)
    else:
        raise AppError(
            status_code=400,
            code="EVALUATOR_CONFIG_REQUIRED",
            message="Either evaluator_profile_id or inline_config is required.",
        )

    raw_mode = judge_mode if judge_mode is not None else raw_cfg.get("judge_mode")
    if raw_mode == "live":
        eff_mode: JudgeMode = "live"
        eff_judge = True
    elif raw_mode == "mock" or (raw_mode in (None, "off") and bool(judge_enabled)):
        eff_mode = "mock"
        eff_judge = True
    else:
        eff_mode = "off"
        eff_judge = False

    eff_provider = judge_provider_profile_id or raw_cfg.get("judge_provider_profile_id")
    eff_model = judge_model_id or raw_cfg.get("judge_model_id")
    raw_budget = (
        raw_cfg.get("judge_budget") if isinstance(raw_cfg.get("judge_budget"), dict) else {}
    )
    eff_fee_ack = bool(
        fee_warning_acknowledged or raw_budget.get("fee_warning_acknowledged", False)
    )
    eff_max_req = (
        max_judge_requests
        if max_judge_requests is not None
        else raw_budget.get("max_judge_requests")
    )
    if eff_mode == "live" and eff_max_req is None:
        # Keep an internal bounded request budget even when the operator leaves it blank.
        criteria = raw_cfg.get("criteria") or []
        judge_criteria = sum(c.get("evaluator_type") == "llm_judge" for c in criteria)
        eff_max_req = min(500, max(1, run.total_turns * max(1, judge_criteria)))
    eff_max_cost = (
        max_judge_cost_usd
        if max_judge_cost_usd is not None
        else raw_budget.get("max_judge_cost_usd")
    )
    eff_max_tok = int(
        max_output_tokens
        if max_output_tokens is not None
        else raw_budget.get("max_output_tokens", 512)
    )
    budget_policy = JudgeBudgetPolicy(
        max_judge_requests=int(eff_max_req) if eff_max_req is not None else None,
        max_output_tokens=eff_max_tok,
        max_judge_cost_usd=float(eff_max_cost) if eff_max_cost is not None else None,
        fee_warning_acknowledged=eff_fee_ack,
    )
    merged_cfg = EvaluatorProfileConfig.model_validate(
        {
            **raw_cfg,
            "judge_enabled": eff_judge,
            "judge_mode": eff_mode,
            "judge_provider_profile_id": eff_provider,
            "judge_model_id": eff_model,
            "judge_budget": budget_policy.model_dump(mode="json"),
        }
    )

    # Freeze provider/model governance snapshot at job creation time (IA501-04 / P5.1)
    init_provider_ok = False
    init_resolved_model: str | None = None
    init_authz_err: str | None = None
    provider_type: str | None = None
    provider_state_gen: int | None = None
    provider_base_url: str | None = None
    pp_snap: ProviderProfile | None = None
    if eff_judge:
        init_provider_ok, init_resolved_model, init_authz_err = _resolve_judge_provider_status(
            db,
            project_id=run.project_id,
            provider_profile_id=str(eff_provider) if eff_provider else None,
            requested_model_id=str(eff_model) if eff_model else None,
        )
        if eff_provider:
            pp_snap = db.get(ProviderProfile, str(eff_provider))
            if pp_snap is not None:
                provider_type = pp_snap.provider_type
                provider_state_gen = pp_snap.state_generation
                provider_base_url = pp_snap.base_url

    if eff_mode == "live":
        if not init_provider_ok:
            raise AppError(
                status_code=403 if "ALLOWLIST" in (init_authz_err or "") else 400,
                code=init_authz_err or "LIVE_JUDGE_PROVIDER_INVALID",
                message=f"Live LLM-as-Judge denied: {init_authz_err or 'provider invalid'}.",
            )
        app_settings = settings or get_settings()
        sec_store = secret_store or _build_secret_store_from_settings(app_settings)
        live_ok, live_err, live_http, live_base_url, _live_key = _validate_live_judge_gates(
            settings=app_settings,
            pp=pp_snap,
            fee_warning_acknowledged=budget_policy.fee_warning_acknowledged,
            max_judge_requests=budget_policy.max_judge_requests,
            secret_store=sec_store,
        )
        if not live_ok:
            raise AppError(
                status_code=live_http,
                code=live_err or "LIVE_JUDGE_DENIED",
                message=f"Live LLM-as-Judge opt-in blocked ({live_err}).",
            )
        provider_base_url = live_base_url

    evidence_snapshot_hash = _compute_run_evidence_snapshot_hash(db, run)
    judge_provider_snapshot = {
        "provider_profile_id": str(eff_provider) if eff_provider else None,
        "provider_type": provider_type,
        "provider_base_url": provider_base_url,
        "provider_state_generation": provider_state_gen,
        "requested_model_id": str(eff_model) if eff_model else None,
        "resolved_model_id": init_resolved_model if init_provider_ok else None,
        "creation_authz_ok": init_provider_ok,
        "creation_authz_error": init_authz_err,
    }
    frozen_dict = merged_cfg.model_dump(mode="json")
    if eff_judge:
        frozen_dict["judge_model_id"] = (
            init_resolved_model if init_provider_ok else (str(eff_model) if eff_model else None)
        )
    frozen_mode_label = (
        "live_authorized"
        if eff_mode == "live"
        else ("offline_mock" if eff_mode == "mock" else "disabled")
    )
    frozen_dict["_frozen_metadata"] = {
        "evidence_snapshot_hash": evidence_snapshot_hash,
        "evaluator_profile_id": profile_row.id if profile_row else None,
        "evaluator_profile_version": (
            profile_row.version_number if profile_row else merged_cfg.profile_version
        ),
        "judge_mode": frozen_mode_label,
        "judge_mode_raw": eff_mode,
        "live_judge_locked": LIVE_JUDGE_LOCKED_P5 if eff_mode != "live" else False,
        "judge_provider_snapshot": judge_provider_snapshot,
    }
    cfg_hash = canonical_eval_hash(
        {
            "config": merged_cfg.model_dump(mode="json"),
            "evaluator_profile_id": profile_row.id if profile_row else None,
            "evaluator_profile_version": (
                profile_row.version_number if profile_row else merged_cfg.profile_version
            ),
            "judge_provider_snapshot": judge_provider_snapshot if eff_judge else None,
            "evidence_snapshot_hash": evidence_snapshot_hash,
        }
    )

    # DB-authoritative idempotency keyed on (run_id, config + evidence snapshot hash)
    existing_jobs = list(
        db.execute(
            select(EvaluationJob)
            .where(EvaluationJob.run_id == run_id)
            .order_by(EvaluationJob.evaluation_attempt_no.desc())
        )
        .scalars()
        .all()
    )
    if not force_re_evaluate:
        for ej in existing_jobs:
            if ej.config_hash == cfg_hash and ej.status in {"queued", "running", "completed"}:
                return ej, True

    # Mark prior jobs non-current while preserving immutable history (R10)
    for ej in existing_jobs:
        if ej.is_current:
            ej.is_current = False

    next_attempt_no = (existing_jobs[0].evaluation_attempt_no + 1) if existing_jobs else 1
    job = EvaluationJob(
        id=str(uuid.uuid4()),
        project_id=run.project_id,
        run_id=run.id,
        evaluator_profile_id=profile_row.id if profile_row else None,
        evaluation_attempt_no=next_attempt_no,
        is_current=True,
        status="queued",
        frozen_config_json=json.dumps(frozen_dict, ensure_ascii=False, sort_keys=True),
        config_hash=cfg_hash,
        judge_enabled=eff_judge,
        judge_provider_profile_id=str(eff_provider) if eff_provider else None,
        judge_model_id=init_resolved_model if eff_judge else None,
        same_model_disclosure=False,
        created_by=user_id,
    )
    db.add(job)
    db.flush()

    # Durable transactional outbox event for Dramatiq EVALUATION_QUEUE (R09)
    outbox = OutboxEvent(
        run_id=run.id,
        queue_name="evaluation_jobs",
        payload_json=json.dumps(
            {"kind": "evaluate_run", "evaluation_job_id": job.id, "run_id": run.id}
        ),
        dedupe_key=f"eval_job:{job.id}:attempt:{job.evaluation_attempt_no}",
    )
    db.add(outbox)
    db.commit()
    db.refresh(job)
    return job, False


def _renew_evaluation_job_lease(
    db: Session,
    *,
    evaluation_job_id: str,
    claimed_epoch: int,
    worker_id: str,
    lease_duration_sec: int,
) -> bool:
    """Extend lease_expires_at during long-running Live LLM Judge loops to avoid false expiry."""
    now = _utcnow()
    job_hb = _lock_row(db, EvaluationJob, EvaluationJob.id, evaluation_job_id)
    if (
        job_hb is None
        or job_hb.status != "running"
        or job_hb.lease_epoch != claimed_epoch
        or job_hb.lease_owner != worker_id
    ):
        db.rollback()
        return False
    job_hb.lease_expires_at = now + timedelta(seconds=lease_duration_sec)
    job_hb.updated_at = now
    db.commit()
    return True


def execute_evaluation_job_sync(
    db: Session,
    *,
    evaluation_job_id: str,
    worker_id: str = "eval-worker-local",
    lease_duration_sec: int = 90,
    max_attempts: int = 3,
    artifact_root: str | None = None,
    settings: Settings | None = None,
    secret_store: AesGcmSecretStore | None = None,
    _live_judge_client_override: Any = None,
    _before_commit_hook: Any = None,
) -> dict[str, Any]:
    """Claim lease with CAS fencing, evaluate offline (0 replay), persist immutable evidence."""
    job = _lock_row(db, EvaluationJob, EvaluationJob.id, evaluation_job_id)
    if job is None:
        return {"status": "not_found", "evaluation_job_id": evaluation_job_id}
    if job.status in {"completed", "failed"}:
        return {"status": "already_terminal", "job_status": job.status, "evaluation_job_id": job.id}

    now = _utcnow()
    if job.status == "running" and job.lease_expires_at is not None:
        if _as_utc(job.lease_expires_at) > now:
            return {"status": "already_leased", "evaluation_job_id": job.id}

    if (
        job.status == "running"
        and json.loads(job.frozen_config_json or "{}").get("judge_mode") == "live"
    ):
        job.status = "failed"
        job.lease_epoch += 1
        job.lease_owner = None
        job.lease_expires_at = None
        job.error_code = "LIVE_JUDGE_OUTCOME_UNCERTAIN"
        job.error_message = (
            "Live Judge worker stopped before committing results. Review usage before retrying."
        )
        job.completed_at = now
        db.commit()
        return {"status": "failed", "evaluation_job_id": job.id}

    if job.attempt_count >= max_attempts:
        job.status = "failed"
        job.lease_epoch += 1
        job.error_code = "EVALUATION_MAX_RETRIES_EXHAUSTED"
        job.error_message = f"Exceeded bounded retries ({max_attempts})."
        job.lease_owner = None
        job.lease_expires_at = None
        db.commit()
        return {"status": "max_retries_exhausted", "evaluation_job_id": job.id}

    # Claim monotonic lease (invalidates any prior worker epoch)
    job.status = "running"
    job.lease_owner = worker_id
    job.lease_epoch += 1
    job.lease_expires_at = now + timedelta(seconds=lease_duration_sec)
    job.attempt_count += 1
    claimed_epoch = job.lease_epoch
    db.commit()

    try:
        run = db.get(Run, job.run_id)
        if run is None:
            raise ValueError("Run not found for evaluation job.")
        if run.status not in TERMINAL_RUN_STATUSES:
            raise ValueError(f"Run is not in terminal state (status={run.status}).")

        frozen_raw = json.loads(job.frozen_config_json or "{}")
        frozen_meta = (
            frozen_raw.get("_frozen_metadata")
            if isinstance(frozen_raw.get("_frozen_metadata"), dict)
            else {}
        )
        expected_ev_hash = frozen_meta.get("evidence_snapshot_hash")
        current_ev_hash = _compute_run_evidence_snapshot_hash(db, run)
        if expected_ev_hash and current_ev_hash != expected_ev_hash:
            raise ValueError(
                "Run evidence snapshot drifted between job creation and execution; "
                "refusing inconsistent evaluation."
            )

        profile = EvaluatorProfileConfig.model_validate(frozen_raw)
        run_snap = json.loads(run.config_snapshot_json or "{}")
        target_snap = run_snap.get("target_version") or {}
        target_caps = AdapterCapabilities.model_validate(target_snap.get("capabilities") or {})
        target_model_id = str(target_snap.get("config_non_secret", {}).get("model") or "") or None

        # Fail-closed frozen judge governance enforcement (IA501-04 / IA502-02 / P5.1 Live Opt-in)
        provider_ok = False
        resolved_model: str | None = None
        judge_authz_error: str | None = None
        live_judge_caller: Any = None
        budget_tracker: JudgeBudgetTracker | None = None
        judge_snap = (
            frozen_meta.get("judge_provider_snapshot")
            if isinstance(frozen_meta.get("judge_provider_snapshot"), dict)
            else None
        )
        eff_judge_mode: JudgeMode = (
            profile.judge_mode
            if profile.judge_mode in {"mock", "live"}
            else ("mock" if profile.judge_enabled else "off")
        )
        judge_mode_label = (
            "live_authorized"
            if eff_judge_mode == "live"
            else ("offline_mock" if eff_judge_mode == "mock" else "disabled")
        )
        if profile.judge_enabled:
            if judge_snap is None or judge_snap.get("creation_authz_ok") is not True:
                provider_ok = False
                resolved_model = None
                judge_authz_error = (
                    str(judge_snap.get("creation_authz_error"))
                    if isinstance(judge_snap, dict) and judge_snap.get("creation_authz_error")
                    else "JUDGE_CREATION_AUTHZ_DENIED"
                )
            else:
                frozen_provider_id = judge_snap.get("provider_profile_id")
                frozen_model_id = judge_snap.get("resolved_model_id")
                if not frozen_provider_id or not frozen_model_id:
                    provider_ok = False
                    resolved_model = None
                    judge_authz_error = "JUDGE_FROZEN_MODEL_MISSING"
                else:
                    provider_ok, resolved_model, judge_authz_error = _resolve_judge_provider_status(
                        db,
                        project_id=job.project_id,
                        provider_profile_id=str(frozen_provider_id),
                        requested_model_id=str(frozen_model_id),
                        allow_default_fallback=False,
                    )
                    if provider_ok and eff_judge_mode == "live":
                        app_settings = settings or get_settings()
                        sec_store = secret_store or _build_secret_store_from_settings(app_settings)
                        pp_rt = db.get(ProviderProfile, str(frozen_provider_id))
                        live_ok, live_err, _http_c, live_base_url, live_api_key = (
                            _validate_live_judge_gates(
                                settings=app_settings,
                                pp=pp_rt,
                                fee_warning_acknowledged=profile.judge_budget.fee_warning_acknowledged,
                                max_judge_requests=profile.judge_budget.max_judge_requests,
                                secret_store=sec_store,
                                bypass_origin_for_mock_transport=(
                                    _live_judge_client_override is not None
                                ),
                            )
                        )
                        if not live_ok or not live_base_url or pp_rt is None:
                            provider_ok = False
                            resolved_model = None
                            judge_authz_error = live_err or "LIVE_JUDGE_RUNTIME_DENIED"
                        else:
                            budget_tracker = JudgeBudgetTracker(
                                max_requests=profile.judge_budget.max_judge_requests,
                                max_output_tokens=profile.judge_budget.max_output_tokens,
                                max_cost_usd=profile.judge_budget.max_judge_cost_usd,
                            )
                            net_policy = NetworkPolicy(
                                allow_external_cloud=app_settings.allow_external_cloud,
                                allowed_origins=list(app_settings.allowed_local_origins_list)
                                + list(app_settings.live_judge_allowed_origins_list),
                            )
                            p_type_rt: ProviderType = pp_rt.provider_type  # type: ignore[assignment]
                            d_client = DynamicProviderClient(
                                provider_type=p_type_rt,
                                base_url=live_base_url,
                                api_key=live_api_key,
                                policy=net_policy,
                                client=_live_judge_client_override,
                            )

                            def _call_live_judge(
                                *,
                                model_id: str,
                                system_prompt: str,
                                untrusted_payload: str,
                                max_output_tokens: int,
                            ) -> Any:
                                return asyncio.run(
                                    d_client.complete_structured_judge(
                                        model_id=model_id,
                                        system_prompt=system_prompt,
                                        untrusted_payload=untrusted_payload,
                                        max_output_tokens=max_output_tokens,
                                    )
                                )

                            live_judge_caller = _call_live_judge
            profile.judge_model_id = resolved_model if provider_ok else None

        same_model = bool(
            profile.judge_enabled
            and provider_ok
            and resolved_model
            and target_model_id
            and resolved_model.casefold() == target_model_id.casefold()
        )

        art_root = artifact_root or get_settings().artifact_root
        artifact_store = LocalFilesystemArtifactStore(art_root)

        cases = list(
            db.execute(
                select(CaseExecution)
                .where(CaseExecution.run_id == run.id)
                .order_by(CaseExecution.external_case_key.asc())
            )
            .scalars()
            .all()
        )
        turns = list(
            db.execute(
                select(TurnExecution)
                .where(TurnExecution.run_id == run.id)
                .order_by(TurnExecution.case_execution_id.asc(), TurnExecution.turn_index.asc())
            )
            .scalars()
            .all()
        )
        turns_by_case: dict[str, list[TurnExecution]] = {}
        for t in turns:
            turns_by_case.setdefault(t.case_execution_id, []).append(t)

        # Load frozen TestCase & TestTurn expected data
        tc_ids = [c.test_case_id for c in cases if c.test_case_id]
        tc_map: dict[str, TestCase] = {}
        if tc_ids:
            for tc in db.execute(select(TestCase).where(TestCase.id.in_(tc_ids))).scalars().all():
                tc_map[tc.id] = tc

        tt_ids = [t.test_turn_id for t in turns if t.test_turn_id]
        tt_map: dict[str, TestTurn] = {}
        if tt_ids:
            for tt in db.execute(select(TestTurn).where(TestTurn.id.in_(tt_ids))).scalars().all():
                tt_map[tt.id] = tt

        # Load latest TurnAttempt per turn for exact per-turn session_id
        turn_ids = [t.id for t in turns]
        attempt_session_map: dict[str, str] = {}
        if turn_ids:
            for ta in (
                db.execute(
                    select(TurnAttempt)
                    .where(TurnAttempt.turn_execution_id.in_(turn_ids))
                    .order_by(TurnAttempt.attempt_no.asc())
                )
                .scalars()
                .all()
            ):
                attempt_session_map[ta.turn_execution_id] = ta.session_id

        # Load current P4.2 TurnTraceEvidence strictly scoped to this run (never cross-session!)
        trace_map: dict[str, TurnTraceEvidence] = {}
        if turn_ids:
            for te_ev in (
                db.execute(
                    select(TurnTraceEvidence).where(
                        TurnTraceEvidence.run_id == run.id,
                        TurnTraceEvidence.is_current.is_(True),
                    )
                )
                .scalars()
                .all()
            ):
                trace_map[te_ev.turn_execution_id] = te_ev

        spec_by_code = {c.criterion_code: c for c in profile.criteria if c.enabled}
        has_case_specs = any(c.enabled and c.scope == "case" for c in profile.criteria)
        has_conv_specs = any(c.enabled and c.scope == "conversation" for c in profile.criteria)

        result_rows: list[EvaluationResult] = []
        case_verdicts_for_run: list[dict[str, Any]] = []

        for ce in cases:
            ce_turns = turns_by_case.get(ce.id, [])
            tc_row = tc_map.get(ce.test_case_id) if ce.test_case_id else None
            case_expected = (
                json.loads(tc_row.case_expected_json)
                if (tc_row and tc_row.case_expected_json)
                else None
            )

            turn_aggs: list[dict[str, Any]] = []
            conv_turn_records: list[dict[str, Any]] = []
            case_tools_called: list[Any] = []
            case_worst_ev_status: Literal["complete", "truncated", "artifact_unavailable"] = (
                "complete"
            )
            case_worst_ev_error: str | None = None
            last_completed_response: str | None = None
            last_completed_expected_behavior: str | None = None
            last_completed_expected_output: Any = None
            has_any_trace = False

            for te in ce_turns:
                tt_row: TestTurn | None = tt_map.get(te.test_turn_id) if te.test_turn_id else None
                preconds = json.loads(tt_row.preconditions_json or "{}") if tt_row else {}
                has_reset = bool(
                    isinstance(preconds, dict)
                    and (
                        preconds.get("has_reset_marker")
                        or preconds.get("session_policy") == "new_session"
                        or "$RESET" in str(preconds.get("raw", ""))
                    )
                )
                turn_sess = attempt_session_map.get(te.id, ce.session_id)
                resolved_resp, ev_status, ev_err, resp_source, art_sha = (
                    _resolve_turn_observed_response(
                        db, run=run, te=te, artifact_store=artifact_store
                    )
                )
                if ev_status == "artifact_unavailable":
                    case_worst_ev_status = "artifact_unavailable"
                    case_worst_ev_error = ev_err
                elif ev_status == "truncated" and case_worst_ev_status == "complete":
                    case_worst_ev_status = "truncated"
                    case_worst_ev_error = ev_err

                user_input_obj = json.loads(te.resolved_input_json or "{}")
                conv_turn_records.append(
                    {
                        "turn_index": te.turn_index,
                        "session_id": turn_sess,
                        "has_reset_marker": has_reset,
                        "execution_status": te.status,
                        "user_input": user_input_obj,
                        "response_text": resolved_resp,
                        "response_source": resp_source,
                        "response_evidence_status": ev_status,
                    }
                )

                trace_row = trace_map.get(te.id)
                norm_trace: dict[str, Any] | None = None
                if trace_row is not None and trace_row.status in {
                    "collected",
                    "partial",
                    "imported_offline",
                }:
                    parsed_ev = json.loads(trace_row.normalized_evidence_json or "{}")
                    if isinstance(parsed_ev, dict):
                        norm_trace = {**parsed_ev, "_trace_status": trace_row.status}
                        has_any_trace = True
                        t_tools = (
                            parsed_ev.get("last_turn_tools")
                            or parsed_ev.get("tools_called")
                            or parsed_ev.get("tool_calls")
                            or []
                        )
                        if isinstance(t_tools, list):
                            case_tools_called.extend(t_tools)
                elif trace_row is not None:
                    norm_trace = {"_trace_status": trace_row.status}

                exp_out = (
                    json.loads(tt_row.expected_output_json)
                    if (tt_row and tt_row.expected_output_json)
                    else None
                )
                exp_beh = tt_row.expected_behavior if tt_row else None
                if te.status == "completed":
                    last_completed_response = resolved_resp
                    last_completed_expected_behavior = exp_beh
                    last_completed_expected_output = exp_out

                expected_sha = canonical_eval_hash(
                    {"expected_behavior": exp_beh, "expected_output": exp_out}
                )
                ctx = EvaluationContext(
                    case_id=ce.external_case_key,
                    turn_index=te.turn_index,
                    user_input=user_input_obj,
                    bot_response=resolved_resp,
                    expected_behavior=exp_beh,
                    expected_output=exp_out,
                    case_expected=case_expected,
                    normalized_trace=norm_trace,
                    capabilities=target_caps,
                    response_evidence_status=ev_status,
                    response_evidence_error=ev_err,
                )
                crit_results, turn_agg = evaluate_turn_criteria(
                    context=ctx,
                    profile=profile,
                    execution_status=te.status,
                    provider_available=provider_ok,
                    target_model_id=target_model_id,
                    live_judge_caller=live_judge_caller,
                    budget_tracker=budget_tracker,
                )
                turn_aggs.append(turn_agg)

                if live_judge_caller is not None:
                    _renew_evaluation_job_lease(
                        db,
                        evaluation_job_id=evaluation_job_id,
                        claimed_epoch=claimed_epoch,
                        worker_id=worker_id,
                        lease_duration_sec=lease_duration_sec,
                    )

                provenance_base = {
                    "run_id": run.id,
                    "dataset_version_id": run.dataset_version_id,
                    "case_execution_id": ce.id,
                    "test_case_id": ce.test_case_id,
                    "turn_execution_id": te.id,
                    "test_turn_id": te.test_turn_id,
                    "session_id": turn_sess,
                    "execution_status": te.status,
                    "response_source": resp_source,
                    "response_evidence_status": ev_status,
                    "raw_response_artifact_id": te.raw_response_artifact_id,
                    "raw_response_sha256": art_sha,
                    "expected_sha256": expected_sha,
                    "trace_evidence_id": trace_row.id if trace_row else None,
                    "trace_status": trace_row.status if trace_row else te.trace_status,
                    "config_hash": job.config_hash,
                    "evidence_snapshot_hash": current_ev_hash,
                    "profile_version": profile.profile_version,
                    "judge_enabled": profile.judge_enabled,
                    "judge_mode": judge_mode_label,
                    "judge_model_id": resolved_model
                    if (profile.judge_enabled and provider_ok)
                    else None,
                    "judge_authz_error": judge_authz_error,
                    "same_model_disclosure": same_model,
                    "separated_from_expected_and_observed": True,
                }

                for cr in crit_results:
                    spec_obj = spec_by_code.get(cr.criterion_code)
                    ev_ver = spec_obj.evaluator_version if spec_obj else "1.0.0"
                    ev_type = spec_obj.evaluator_type if spec_obj else cr.evaluator_kind
                    result_rows.append(
                        EvaluationResult(
                            id=str(uuid.uuid4()),
                            evaluation_job_id=job.id,
                            run_id=run.id,
                            case_execution_id=ce.id,
                            turn_execution_id=te.id,
                            scope="criterion",
                            criterion_code=cr.criterion_code,
                            evaluator_kind=cr.evaluator_kind,
                            evaluator_version=ev_ver,
                            requirement_level=cr.requirement_level,
                            verdict=cr.verdict,
                            numeric_score=cr.numeric_score,
                            categorical_label=cr.categorical_label,
                            reason=cr.reason,
                            reason_code=cr.reason_code,
                            evidence_json=json.dumps(cr.evidence, ensure_ascii=False),
                            provenance_json=json.dumps(
                                {
                                    **provenance_base,
                                    "evaluator_type": ev_type,
                                    "evaluator_version": ev_ver,
                                },
                                ensure_ascii=False,
                            ),
                        )
                    )

                result_rows.append(
                    EvaluationResult(
                        id=str(uuid.uuid4()),
                        evaluation_job_id=job.id,
                        run_id=run.id,
                        case_execution_id=ce.id,
                        turn_execution_id=te.id,
                        scope="turn",
                        criterion_code="__turn_aggregate__",
                        evaluator_kind="deterministic",
                        evaluator_version=profile.profile_version,
                        requirement_level="required",
                        verdict=str(turn_agg["verdict"]),
                        numeric_score=turn_agg.get("numeric_score"),
                        categorical_label=None,
                        reason=str(turn_agg.get("reason", "")),
                        reason_code=turn_agg.get("reason_code"),
                        evidence_json="[]",
                        provenance_json=json.dumps(provenance_base, ensure_ascii=False),
                    )
                )

            case_provenance_base = {
                "run_id": run.id,
                "dataset_version_id": run.dataset_version_id,
                "case_execution_id": ce.id,
                "test_case_id": ce.test_case_id,
                "session_ids": sorted({str(r["session_id"]) for r in conv_turn_records}),
                "config_hash": job.config_hash,
                "evidence_snapshot_hash": current_ev_hash,
                "profile_version": profile.profile_version,
                "judge_enabled": profile.judge_enabled,
                "judge_mode": judge_mode_label,
                "judge_model_id": resolved_model
                if (profile.judge_enabled and provider_ok)
                else None,
                "judge_authz_error": judge_authz_error,
                "same_model_disclosure": same_model,
            }

            # Case-scope criteria (R03 / IA501-03: never silently skipped!)
            case_results = []
            if has_case_specs:
                case_trace: dict[str, Any] | None = (
                    {
                        "_trace_status": "collected",
                        "tools_called": case_tools_called,
                        "_conversation_turns": conv_turn_records,
                    }
                    if has_any_trace
                    else {"_trace_status": "missing", "_conversation_turns": conv_turn_records}
                )
                case_exp_beh = (
                    case_expected.get("expected_behavior")
                    if isinstance(case_expected, dict) and case_expected.get("expected_behavior")
                    else last_completed_expected_behavior
                )
                case_exp_out = (
                    case_expected.get("expected_output")
                    if isinstance(case_expected, dict) and "expected_output" in case_expected
                    else (
                        case_expected
                        if case_expected is not None
                        else last_completed_expected_output
                    )
                )
                case_ctx = EvaluationContext(
                    case_id=ce.external_case_key,
                    turn_index=None,
                    user_input=[r["user_input"] for r in conv_turn_records],
                    bot_response=last_completed_response,
                    expected_behavior=str(case_exp_beh) if case_exp_beh is not None else None,
                    expected_output=case_exp_out,
                    case_expected=case_expected,
                    normalized_trace=case_trace,
                    capabilities=target_caps,
                    response_evidence_status=case_worst_ev_status,
                    response_evidence_error=case_worst_ev_error,
                )
                case_results = evaluate_scoped_criteria(
                    scope="case",
                    context=case_ctx,
                    profile=profile,
                    provider_available=provider_ok,
                    target_model_id=target_model_id,
                    live_judge_caller=live_judge_caller,
                    budget_tracker=budget_tracker,
                )
                for cr in case_results:
                    spec_obj = spec_by_code.get(cr.criterion_code)
                    ev_ver = spec_obj.evaluator_version if spec_obj else "1.0.0"
                    ev_type = spec_obj.evaluator_type if spec_obj else cr.evaluator_kind
                    result_rows.append(
                        EvaluationResult(
                            id=str(uuid.uuid4()),
                            evaluation_job_id=job.id,
                            run_id=run.id,
                            case_execution_id=ce.id,
                            turn_execution_id=None,
                            scope="case_criterion",
                            criterion_code=cr.criterion_code,
                            evaluator_kind=cr.evaluator_kind,
                            evaluator_version=ev_ver,
                            requirement_level=cr.requirement_level,
                            verdict=cr.verdict,
                            numeric_score=cr.numeric_score,
                            categorical_label=cr.categorical_label,
                            reason=cr.reason,
                            reason_code=cr.reason_code,
                            evidence_json=json.dumps(cr.evidence, ensure_ascii=False),
                            provenance_json=json.dumps(
                                {
                                    **case_provenance_base,
                                    "evaluator_type": ev_type,
                                    "evaluator_version": ev_ver,
                                },
                                ensure_ascii=False,
                            ),
                        )
                    )

            # Conversation-scope criteria (IA501-03: frozen judge config & strict case isolation)
            conv_results = []
            if has_conv_specs:
                transcript_lines: list[str] = []
                for rec in conv_turn_records:
                    reset_tag = " [$RESET]" if rec.get("has_reset_marker") else ""
                    transcript_lines.append(
                        f"Turn {rec['turn_index']} (session={rec['session_id']}{reset_tag}): "
                        f"{rec.get('response_text') or ''}"
                    )
                conv_transcript = "\n".join(transcript_lines) if transcript_lines else None
                conv_ctx = EvaluationContext(
                    case_id=ce.external_case_key,
                    turn_index=None,
                    user_input=[r["user_input"] for r in conv_turn_records],
                    bot_response=conv_transcript,
                    case_expected=case_expected,
                    normalized_trace={"_conversation_turns": conv_turn_records},
                    capabilities=target_caps,
                    response_evidence_status=case_worst_ev_status,
                    response_evidence_error=case_worst_ev_error,
                )
                conv_results = evaluate_scoped_criteria(
                    scope="conversation",
                    context=conv_ctx,
                    profile=profile,
                    provider_available=provider_ok,
                    target_model_id=target_model_id,
                    live_judge_caller=live_judge_caller,
                    budget_tracker=budget_tracker,
                )
                for cr in conv_results:
                    spec_obj = spec_by_code.get(cr.criterion_code)
                    ev_ver = spec_obj.evaluator_version if spec_obj else "1.0.0"
                    ev_type = spec_obj.evaluator_type if spec_obj else cr.evaluator_kind
                    result_rows.append(
                        EvaluationResult(
                            id=str(uuid.uuid4()),
                            evaluation_job_id=job.id,
                            run_id=run.id,
                            case_execution_id=ce.id,
                            turn_execution_id=None,
                            scope="conversation",
                            criterion_code=cr.criterion_code,
                            evaluator_kind=cr.evaluator_kind,
                            evaluator_version=ev_ver,
                            requirement_level=cr.requirement_level,
                            verdict=cr.verdict,
                            numeric_score=cr.numeric_score,
                            categorical_label=cr.categorical_label,
                            reason=cr.reason,
                            reason_code=cr.reason_code,
                            evidence_json=json.dumps(cr.evidence, ensure_ascii=False),
                            provenance_json=json.dumps(
                                {
                                    **case_provenance_base,
                                    "evaluator_type": ev_type,
                                    "evaluator_version": ev_ver,
                                },
                                ensure_ascii=False,
                            ),
                        )
                    )

            case_agg = aggregate_case_verdict(
                turn_aggs,
                conversation_results=conv_results,
                case_results=case_results,
            )
            case_verdicts_for_run.append(case_agg)
            result_rows.append(
                EvaluationResult(
                    id=str(uuid.uuid4()),
                    evaluation_job_id=job.id,
                    run_id=run.id,
                    case_execution_id=ce.id,
                    turn_execution_id=None,
                    scope="case",
                    criterion_code="__case_aggregate__",
                    evaluator_kind="deterministic",
                    evaluator_version=profile.profile_version,
                    requirement_level="required",
                    verdict=str(case_agg["verdict"]),
                    numeric_score=case_agg.get("numeric_score"),
                    categorical_label=None,
                    reason=str(case_agg.get("reason", "")),
                    reason_code=case_agg.get("reason_code"),
                    evidence_json="[]",
                    provenance_json=json.dumps(case_provenance_base, ensure_ascii=False),
                )
            )

        run_summary = aggregate_run_summary(case_verdicts_for_run)
        run_summary["judge_enabled"] = profile.judge_enabled
        run_summary["judge_mode"] = judge_mode_label
        run_summary["live_judge_locked"] = (
            LIVE_JUDGE_LOCKED_P5 if eff_judge_mode != "live" else False
        )
        run_summary["judge_model_id"] = (
            resolved_model if (profile.judge_enabled and provider_ok) else None
        )
        run_summary["judge_authz_error"] = judge_authz_error
        run_summary["same_model_disclosure"] = same_model
        run_summary["evidence_snapshot_hash"] = current_ev_hash
        run_summary["frozen_resolved_model_id"] = (
            judge_snap.get("resolved_model_id") if isinstance(judge_snap, dict) else None
        )
        run_summary["frozen_provider_state_generation"] = (
            judge_snap.get("provider_state_generation") if isinstance(judge_snap, dict) else None
        )
        run_summary["creation_authz_ok"] = (
            bool(judge_snap.get("creation_authz_ok")) if isinstance(judge_snap, dict) else False
        )
        if budget_tracker is not None:
            run_summary["live_judge_usage"] = budget_tracker.to_summary()
        run_summary["chatbot_replayed"] = False

        if callable(_before_commit_hook):
            _before_commit_hook()

        # Re-lock job, verify CAS + expiry, then lock Run/Turns for commit snapshot (IA502-03)
        job_commit = _lock_row(db, EvaluationJob, EvaluationJob.id, evaluation_job_id)
        commit_now = _utcnow()
        if (
            not _is_lease_active(
                job_commit, worker_id=worker_id, claimed_epoch=claimed_epoch, now=commit_now
            )
            or job_commit is None
        ):
            db.rollback()
            return {
                "status": "stale_lease_ignored",
                "evaluation_job_id": evaluation_job_id,
                "claimed_epoch": claimed_epoch,
            }

        run_commit = _lock_row(db, Run, Run.id, job_commit.run_id)
        commit_ev_hash = (
            _compute_run_evidence_snapshot_hash(db, run_commit, lock_turns=True)
            if run_commit is not None
            else None
        )
        if (
            run_commit is None
            or run_commit.status not in TERMINAL_RUN_STATUSES
            or commit_ev_hash != current_ev_hash
            or (expected_ev_hash and commit_ev_hash != expected_ev_hash)
        ):
            job_commit.status = "failed"
            job_commit.lease_epoch += 1
            job_commit.error_code = "EVIDENCE_SNAPSHOT_DRIFT"
            job_commit.error_message = (
                "Run evidence snapshot drifted before commit; refused to persist stale verdicts."
            )
            job_commit.lease_owner = None
            job_commit.lease_expires_at = None
            db.commit()
            return {
                "status": "evidence_snapshot_drift",
                "evaluation_job_id": job_commit.id,
                "evaluated_hash": current_ev_hash,
                "commit_hash": commit_ev_hash,
            }

        # Idempotent guard: never duplicate EvaluationResult rows for the same job
        existing_res_cnt = db.execute(
            select(func.count(EvaluationResult.id)).where(
                EvaluationResult.evaluation_job_id == job_commit.id
            )
        ).scalar_one()
        if int(existing_res_cnt or 0) == 0:
            db.add_all(result_rows)

        job_commit.status = "completed"
        job_commit.judge_model_id = (
            resolved_model if (profile.judge_enabled and provider_ok) else None
        )
        job_commit.same_model_disclosure = same_model
        job_commit.summary_json = json.dumps(run_summary, ensure_ascii=False)
        job_commit.completed_at = commit_now
        job_commit.lease_owner = None
        job_commit.lease_expires_at = None
        db.commit()

        return {
            "status": "completed",
            "evaluation_job_id": job_commit.id,
            "summary": run_summary,
            "results_count": len(result_rows),
        }
    except Exception as exc:
        # Rollback failed txn BEFORE re-locking and verify active non-expired lease (IA502-03)
        db.rollback()
        job_err = _lock_row(db, EvaluationJob, EvaluationJob.id, evaluation_job_id)
        if (
            _is_lease_active(
                job_err, worker_id=worker_id, claimed_epoch=claimed_epoch, now=_utcnow()
            )
            and job_err is not None
        ):
            job_err.status = "failed"
            job_err.lease_epoch += 1
            job_err.error_code = "EVALUATION_JOB_FAILED"
            job_err.error_message = f"{type(exc).__name__}: {exc}"[:1000]
            job_err.lease_owner = None
            job_err.lease_expires_at = None
            db.commit()
            return {"status": "failed", "evaluation_job_id": evaluation_job_id, "error": str(exc)}
        db.rollback()
        return {
            "status": "stale_lease_error_ignored",
            "evaluation_job_id": evaluation_job_id,
            "claimed_epoch": claimed_epoch,
            "error": str(exc),
        }


def get_run_evaluation_overview(
    db: Session, *, run_id: str, reviewer_user_id: str | None = None
) -> dict[str, Any]:
    """Return latest + historical evaluation jobs and case/turn/criterion/conv results for UI."""
    from vieval_backend.review_service import get_blind_locked_case_ids_for_user

    locked_case_ids = (
        get_blind_locked_case_ids_for_user(db, run_id=run_id, user_id=reviewer_user_id)
        if reviewer_user_id
        else set()
    )
    jobs = list(
        db.execute(
            select(EvaluationJob)
            .where(EvaluationJob.run_id == run_id)
            .order_by(EvaluationJob.evaluation_attempt_no.desc())
        )
        .scalars()
        .all()
    )
    if not jobs:
        return {
            "run_id": run_id,
            "has_evaluation": False,
            "latest_job": None,
            "jobs": [],
            "case_results": {},
            "turn_results": {},
            "criteria_by_turn": {},
            "case_criteria_by_case": {},
            "conversation_criteria_by_case": {},
        }

    latest = jobs[0]
    res_rows = list(
        db.execute(
            select(EvaluationResult)
            .where(EvaluationResult.evaluation_job_id == latest.id)
            .order_by(EvaluationResult.created_at.asc())
        )
        .scalars()
        .all()
    )

    case_results: dict[str, dict[str, Any]] = {}
    turn_results: dict[str, dict[str, Any]] = {}
    criteria_by_turn: dict[str, list[dict[str, Any]]] = {}
    case_criteria_by_case: dict[str, list[dict[str, Any]]] = {}
    conv_by_case: dict[str, list[dict[str, Any]]] = {}

    for r in res_rows:
        is_blind_locked = bool(r.case_execution_id and r.case_execution_id in locked_case_ids)
        item: dict[str, Any]
        if is_blind_locked:
            item = {
                "id": r.id,
                "scope": r.scope,
                "criterion_code": r.criterion_code,
                "evaluator_kind": r.evaluator_kind,
                "evaluator_version": r.evaluator_version,
                "requirement_level": r.requirement_level,
                "verdict": "BLIND_LOCKED",
                "numeric_score": None,
                "categorical_label": None,
                "reason": "[Hidden during active blind review]",
                "reason_code": "BLIND_LOCKED",
                "evidence": [],
                "provenance": {"blind_locked": True},
            }
        else:
            item = {
                "id": r.id,
                "scope": r.scope,
                "criterion_code": r.criterion_code,
                "evaluator_kind": r.evaluator_kind,
                "evaluator_version": r.evaluator_version,
                "requirement_level": r.requirement_level,
                "verdict": r.verdict,
                "numeric_score": r.numeric_score,
                "categorical_label": r.categorical_label,
                "reason": r.reason,
                "reason_code": r.reason_code,
                "evidence": json.loads(r.evidence_json or "[]"),
                "provenance": json.loads(r.provenance_json or "{}"),
            }
        if r.scope == "case" and r.case_execution_id:
            case_results[r.case_execution_id] = item
        elif r.scope == "turn" and r.turn_execution_id:
            turn_results[r.turn_execution_id] = item
        elif r.scope == "criterion" and r.turn_execution_id:
            criteria_by_turn.setdefault(r.turn_execution_id, []).append(item)
        elif r.scope == "case_criterion" and r.case_execution_id:
            case_criteria_by_case.setdefault(r.case_execution_id, []).append(item)
        elif r.scope == "conversation" and r.case_execution_id:
            conv_by_case.setdefault(r.case_execution_id, []).append(item)

    def _ser_job(j: EvaluationJob) -> dict[str, Any]:
        j_sum = json.loads(j.summary_json or "{}")
        frozen_cfg = json.loads(j.frozen_config_json or "{}")
        frozen_mode = frozen_cfg.get("judge_mode")
        fallback_mode = (
            "live_authorized"
            if frozen_mode == "live"
            else ("offline_mock" if j.judge_enabled else "disabled")
        )
        j_mode = j_sum.get("judge_mode") or fallback_mode
        if locked_case_ids:
            j_sum = {"blind_locked": True, "blind_locked_cases": len(locked_case_ids)}
        return {
            "id": j.id,
            "run_id": j.run_id,
            "evaluator_profile_id": j.evaluator_profile_id,
            "evaluation_attempt_no": j.evaluation_attempt_no,
            "is_current": j.is_current,
            "status": j.status,
            "config_hash": j.config_hash,
            "judge_enabled": j.judge_enabled,
            "judge_mode": j_mode,
            "judge_provider_profile_id": j.judge_provider_profile_id,
            "judge_model_id": j.judge_model_id,
            "same_model_disclosure": j.same_model_disclosure,
            "attempt_count": j.attempt_count,
            "lease_epoch": j.lease_epoch,
            "summary": j_sum,
            "error_code": j.error_code,
            "error_message": j.error_message,
            "created_at": j.created_at.isoformat() if j.created_at else None,
            "completed_at": j.completed_at.isoformat() if j.completed_at else None,
        }

    return {
        "run_id": run_id,
        "has_evaluation": True,
        "latest_job": _ser_job(latest),
        "jobs": [_ser_job(j) for j in jobs],
        "case_results": case_results,
        "turn_results": turn_results,
        "criteria_by_turn": criteria_by_turn,
        "case_criteria_by_case": case_criteria_by_case,
        "conversation_criteria_by_case": conv_by_case,
    }


def reconcile_evaluation_jobs(
    db: Session,
    *,
    dispatch_fn: Any,
    max_attempts: int = 3,
) -> int:
    """Row-locked CAS reconciler: fences stale leases via lease_epoch and bounds retries."""
    now = _utcnow()
    reconciled = 0
    # Runs carry the requested evaluator profile in their immutable execution snapshot.
    # Reconcile terminal runs independently of the browser and Redis delivery.
    ready_ids = list(
        db.scalars(
            select(Run.id).where(
                Run.status.in_(TERMINAL_RUN_STATUSES - {"cancelled"}),
                ~select(EvaluationJob.id).where(EvaluationJob.run_id == Run.id).exists(),
            )
        )
    )
    for run_id in ready_ids:
        run = _lock_row(db, Run, Run.id, run_id)
        if run is None or db.scalar(
            select(EvaluationJob.id).where(EvaluationJob.run_id == run_id).limit(1)
        ):
            db.rollback()
            continue
        snapshot = json.loads(run.config_snapshot_json or "{}")
        refs = snapshot.get("evaluator_profile_refs", [])
        if not snapshot.get("policy", {}).get("auto_evaluate") or len(refs) != 1:
            db.rollback()
            continue
        if db.scalar(
            select(TurnExecution.id)
            .where(
                TurnExecution.run_id == run_id,
                TurnExecution.trace_status.in_(["pending", "polling"]),
            )
            .limit(1)
        ):
            db.rollback()
            continue
        try:
            create_evaluation_job(
                db, run_id=run.id, user_id=run.created_by, evaluator_profile_id=refs[0]
            )
        except AppError as exc:
            # Persist a visible failure instead of repeatedly attempting a denied request.
            db.rollback()
            run = _lock_row(db, Run, Run.id, run_id)
            if run is not None and not db.scalar(
                select(EvaluationJob.id).where(EvaluationJob.run_id == run_id).limit(1)
            ):
                db.add(
                    EvaluationJob(
                        project_id=run.project_id,
                        run_id=run.id,
                        status="failed",
                        error_code=exc.code,
                        error_message=exc.message,
                        created_by=run.created_by,
                        completed_at=now,
                    )
                )
                db.commit()
            else:
                db.rollback()
    candidate_ids = list(
        db.execute(select(EvaluationJob.id).where(EvaluationJob.status.in_(["queued", "running"])))
        .scalars()
        .all()
    )
    for job_id in candidate_ids:
        j = _lock_row(db, EvaluationJob, EvaluationJob.id, job_id)
        if j is None or j.status not in {"queued", "running"}:
            db.rollback()
            continue

        should_dispatch = False
        run_id = j.run_id

        if j.status == "running":
            if j.lease_expires_at is not None and _as_utc(j.lease_expires_at) > now:
                db.rollback()
                continue
            # Always fence out the expired worker by incrementing lease_epoch!
            j.lease_epoch += 1
            j.lease_owner = None
            j.lease_expires_at = None
            frozen = json.loads(j.frozen_config_json or "{}")
            if frozen.get("judge_mode") == "live":
                # Requests may already have been billed. The in-memory budget cannot
                # safely be reconstructed after the worker died.
                j.status = "failed"
                j.error_code = "LIVE_JUDGE_OUTCOME_UNCERTAIN"
                j.error_message = (
                    "Live Judge worker stopped before committing results. "
                    "Review usage before retrying."
                )
                j.completed_at = now
                db.commit()
                continue
            if j.attempt_count >= max_attempts:
                j.status = "failed"
                j.error_code = "EVALUATION_MAX_RETRIES_EXHAUSTED"
                j.error_message = f"Exceeded bounded retries ({max_attempts}) after stale lease."
                db.commit()
                continue
            j.status = "queued"
            db.commit()
            should_dispatch = True
        elif j.status == "queued":
            if j.attempt_count >= max_attempts:
                j.status = "failed"
                j.lease_epoch += 1
                j.error_code = "EVALUATION_MAX_RETRIES_EXHAUSTED"
                j.error_message = f"Exceeded bounded retries ({max_attempts}) while queued."
                db.commit()
                continue
            db.commit()
            should_dispatch = True

        if should_dispatch:
            try:
                dispatch_fn(
                    "evaluation_jobs",
                    {"kind": "evaluate_run", "evaluation_job_id": job_id, "run_id": run_id},
                )
                reconciled += 1
            except Exception as exc:
                logger.warning(
                    "Deferred evaluation job %s dispatch: %s", job_id, type(exc).__name__
                )
                continue
    return reconciled
