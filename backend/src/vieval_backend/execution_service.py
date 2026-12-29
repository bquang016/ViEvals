"""Phase 4.1 Execution Engine service: preflight, immutable snapshots, transactional outbox,
monotonic lease fencing, atomic budget/concurrency reservation, lifecycle control, rerun lineage,
durable commit-ordered run events, and offline response import (R01-R26, L02, L03).
"""

from __future__ import annotations

import base64
import json
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any, Literal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from vieval_backend.audit import record_audit_event
from vieval_backend.config import get_settings
from vieval_backend.errors import AppError
from vieval_backend.models import (
    ArtifactRef,
    CaseExecution,
    DatasetIntegrationConfig,
    DatasetVersion,
    EvaluatorProfile,
    Fixture,
    OutboxEvent,
    Persona,
    PreflightToken,
    Project,
    Run,
    RunBudgetLedger,
    RunEvent,
    Suite,
    Target,
    TargetVersion,
    TestCase,
    TestTurn,
    TurnAttempt,
    TurnExecution,
)
from vieval_core.artifacts import LocalFilesystemArtifactStore
from vieval_core.capabilities import AdapterCapabilities
from vieval_core.dataset_variables import resolve_placeholders
from vieval_core.execution_engine import (
    DEFAULT_CONCURRENCY,
    DEFAULT_LEASE_DURATION_SEC,
    DEFAULT_LEASE_HEARTBEAT_SEC,
    DEFAULT_MAX_SAFE_RETRIES,
    DEFAULT_REPEATS,
    DEFAULT_REQUEST_TIMEOUT_SEC,
    LIVE_EXECUTION_LOCKED_P41,
    MAX_EXPANDED_CASE_INSTANCES_PER_RUN,
    TERMINAL_CASE_STATUSES,
    TERMINAL_RUN_STATUSES,
    TERMINAL_TURN_STATUSES,
    ExecutionPolicyConfig,
    OfflineImportMapping,
    RunMode,
    canonical_json_hash,
    classify_target_cost,
    compute_retry_backoff_sec,
    make_isolated_session_id,
    parse_offline_responses,
    redact_preview_text,
    validate_run_lifecycle_transition,
)
from vieval_core.metadata_schema import (
    MetadataSchemaConfig,
    TargetPayloadMappingConfig,
    render_target_payload_dry_preview,
    resolve_layered_metadata,
)


def _utcnow() -> datetime:
    return datetime.now(UTC)


def _as_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=UTC)


def _is_postgres(db: Session) -> bool:
    bind = db.get_bind()
    return bind is not None and bind.dialect.name == "postgresql"


def _deep_merge_dicts(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    """Recursively deep-merge nested metadata dicts without clobbering sibling keys (M02)."""
    merged = dict(base)
    for k, v in override.items():
        if isinstance(v, dict) and isinstance(merged.get(k), dict):
            merged[k] = _deep_merge_dicts(merged[k], v)
        else:
            merged[k] = v
    return merged


def _extract_p40_integration_contracts(
    integration_cfg: DatasetIntegrationConfig | None,
) -> tuple[MetadataSchemaConfig | None, TargetPayloadMappingConfig | None, list[str]]:
    """Extract authoritative P4.0 metadata schema, payload mapping & reset markers (M02).

    Supports both P4.0 publish keys (`schema`/`mapping`) and legacy (`config`), failing closed
    if a configured node is malformed or unparseable.
    """
    reset_markers: list[str] = ["$RESET"]
    if integration_cfg is None or not integration_cfg.frozen_snapshot_json:
        return None, None, reset_markers

    frozen_p40 = json.loads(integration_cfg.frozen_snapshot_json)
    if not isinstance(frozen_p40, dict):
        raise ValueError("frozen_snapshot_json must be a JSON object.")
    p40_eff = frozen_p40.get("frozen_integration_prep") or frozen_p40
    if not isinstance(p40_eff, dict):
        raise ValueError("frozen_integration_prep must be a JSON object.")

    # Extract configured reset markers from import profile (no FoodGo hardcoding)
    imp_node = p40_eff.get("import_profile")
    if isinstance(imp_node, dict):
        prof = imp_node.get("profile") or imp_node.get("config") or imp_node
        if isinstance(prof, dict):
            sp = prof.get("session_policy")
            if isinstance(sp, dict) and isinstance(sp.get("reset_markers"), list):
                markers = [str(m).strip() for m in sp["reset_markers"] if str(m).strip()]
                if markers:
                    reset_markers = markers

    p40_meta_schema: MetadataSchemaConfig | None = None
    ms_node = p40_eff.get("metadata_schema")
    if ms_node is not None:
        if not isinstance(ms_node, dict):
            raise ValueError("metadata_schema snapshot must be an object.")
        if ms_node:
            ms_raw = ms_node.get("schema")
            if ms_raw is None:
                ms_raw = ms_node.get("config")
            if ms_raw is None and "fields" in ms_node and "schema_key" in ms_node:
                ms_raw = ms_node
            if not isinstance(ms_raw, dict):
                raise ValueError("Configured metadata_schema is missing a valid schema object.")
            p40_meta_schema = MetadataSchemaConfig.model_validate(ms_raw)

    p40_payload_mapping: TargetPayloadMappingConfig | None = None
    pm_node = p40_eff.get("payload_mapping")
    if pm_node is not None:
        if not isinstance(pm_node, dict):
            raise ValueError("payload_mapping snapshot must be an object.")
        if pm_node:
            pm_raw = pm_node.get("mapping")
            if pm_raw is None:
                pm_raw = pm_node.get("config")
            if pm_raw is None and "mapping_key" in pm_node:
                pm_raw = pm_node
            if not isinstance(pm_raw, dict):
                raise ValueError("Configured payload_mapping is missing a valid mapping object.")
            p40_payload_mapping = TargetPayloadMappingConfig.model_validate(pm_raw)

    return p40_meta_schema, p40_payload_mapping, reset_markers


def _build_case_turn_metadata(
    case_vars: dict[str, Any], preconds: dict[str, Any]
) -> dict[str, Any]:
    """Deep-merge case variables, P4.0 input_metadata, and turn precondition metadata (M02)."""
    base: dict[str, Any] = {}
    for k, v in case_vars.items():
        if k == "input_metadata" and isinstance(v, dict):
            base = _deep_merge_dicts(base, v)
        else:
            base[k] = v
    precond_meta = preconds.get("metadata") if isinstance(preconds, dict) else None
    if isinstance(precond_meta, dict):
        base = _deep_merge_dicts(base, precond_meta)
    return base


def _turn_requests_session_reset(
    turn_index: int, preconds: dict[str, Any], reset_markers: list[str]
) -> bool:
    """Return True if this turn starts a new isolated session via explicit reset marker (M02)."""
    if turn_index == 1:
        return True
    if not isinstance(preconds, dict):
        return False
    if preconds.get("session_policy") == "new_session":
        return True
    if preconds.get("has_reset_marker") is True:
        return True
    marker_set = {m.strip() for m in reset_markers if m.strip()}
    if not marker_set:
        return False
    tokens = preconds.get("tokens")
    if isinstance(tokens, list) and any(str(t).strip() in marker_set for t in tokens):
        return True
    for raw_key in ("raw", "precondition_raw", "reset_marker"):
        raw_val = preconds.get(raw_key)
        if isinstance(raw_val, str) and any(tok in marker_set for tok in raw_val.split()):
            return True
    return False


def _classify_fixture_admission(
    fx: Fixture | None, capabilities: AdapterCapabilities
) -> tuple[str, str | None]:
    """Classify fixture under MVP safe-limits policy (M03, IA412-04).

    Basic supported hooks return ('setup_pending', None). Hooks that are unsupported,
    manual_required, have uncertain/external side effects, or require deferred autonomous
    durable fixture recovery return ('manual_required', reason_code).
    """
    if fx is None:
        return "not_required", None
    fx_caps = json.loads(fx.capabilities_json or "{}")
    if fx_caps.get("manual_required"):
        return "manual_required", "FIXTURE_MANUAL_REQUIRED"
    if not capabilities.supports_fixture_hooks:
        return "manual_required", "TARGET_FIXTURE_HOOKS_UNSUPPORTED"
    if fx_caps.get("requires_autonomous_recovery"):
        return "manual_required", "FIXTURE_AUTONOMOUS_RECOVERY_DEFERRED_MVP"
    if fx_caps.get("uncertain_side_effects") or fx_caps.get("has_external_side_effects"):
        return "manual_required", "FIXTURE_UNCERTAIN_SIDE_EFFECT_MANUAL_REQUIRED"
    return "setup_pending", None


def _recompute_run_counters(db: Session, run: Run) -> None:
    """Recompute authoritative Run case/turn counters directly from persisted rows (M01)."""
    run.completed_cases = int(
        db.execute(
            select(func.count())
            .select_from(CaseExecution)
            .where(
                CaseExecution.run_id == run.id,
                CaseExecution.status.in_(list(TERMINAL_CASE_STATUSES)),
            )
        ).scalar_one()
    )
    rows = db.execute(
        select(TurnExecution.status, func.count())
        .where(TurnExecution.run_id == run.id)
        .group_by(TurnExecution.status)
    ).all()
    counts = {str(status): int(cnt) for status, cnt in rows}
    run.completed_turns = counts.get("completed", 0)
    run.error_turns = counts.get("error", 0)
    run.blocked_turns = counts.get("blocked", 0)
    run.uncertain_turns = counts.get("uncertain", 0)
    run.cancelled_turns = counts.get("cancelled", 0)


def _lock_row(db: Session, model: Any, pk_col: Any, pk_val: Any) -> Any:
    stmt = select(model).where(pk_col == pk_val).execution_options(populate_existing=True)
    if _is_postgres(db):
        stmt = stmt.with_for_update()
    return db.execute(stmt).scalar_one_or_none()


class StaleLeaseFenceError(Exception):
    """Raised when a worker attempts to mutate state with an obsolete/expired lease (L02)."""


class LifecycleAdmissionBlockedError(Exception):
    """Raised when a run paused/cancelled after claim before target invocation (R03)."""


@dataclass
class ClaimedTurnLease:
    run_id: str
    project_id: str
    case_execution_id: str
    turn_execution_id: str
    turn_index: int
    lease_epoch: int
    worker_id: str
    session_id: str
    idempotency_key: str
    resolved_input: dict[str, Any]
    request_metadata: dict[str, Any]
    target_version_id: str | None
    run_mode: str
    config_snapshot: dict[str, Any]
    request_timeout_sec: float
    max_safe_retries: int
    lease_duration_sec: int
    lease_heartbeat_sec: int
    attempt_no: int
    unit_cost_usd: Decimal | None
    cost_classification: str
    fixture_status: str = "not_required"
    fixture_setup_spec: dict[str, Any] | None = None
    fixture_teardown_spec: dict[str, Any] | None = None
    is_last_turn: bool = False


@dataclass
class ClaimLeaseOutcome:
    """Distinguishes temporary concurrency saturation from terminal/duplicate skips (R01)."""

    status: Literal["claimed", "saturated", "not_claimable"]
    lease: ClaimedTurnLease | None = None
    reason: str = ""


def append_run_event(
    db: Session,
    *,
    run_id: str,
    event_type: str,
    payload: dict[str, Any],
    run_locked: Run | None = None,
) -> RunEvent:
    """Append a commit-order-safe durable RunEvent using row-level lock on Run (L03, P41-AC30)."""
    run = run_locked if run_locked is not None else _lock_row(db, Run, Run.id, run_id)
    if run is None:
        raise AppError(status_code=404, code="RUN_NOT_FOUND", message="Run not found.")
    run.last_event_seq = int(run.last_event_seq) + 1
    ev = RunEvent(
        run_id=run_id,
        run_event_seq=run.last_event_seq,
        event_type=event_type,
        payload_json=json.dumps(payload, default=str),
        created_at=_utcnow(),
    )
    db.add(ev)
    db.flush()
    return ev


def enqueue_outbox_turn(
    db: Session,
    *,
    run_id: str,
    turn_execution_id: str,
    dedupe_suffix: str,
    queue_name: str = "execution_jobs",
) -> OutboxEvent | None:
    """Insert a transactional OutboxEvent in the current DB transaction (L02, R10)."""
    dedupe_key = f"turn:{turn_execution_id}:{dedupe_suffix}"
    existing = db.execute(
        select(OutboxEvent).where(OutboxEvent.dedupe_key == dedupe_key)
    ).scalar_one_or_none()
    if existing is not None:
        return existing
    ev = OutboxEvent(
        run_id=run_id,
        queue_name=queue_name,
        payload_json=json.dumps(
            {"kind": "execute_turn", "run_id": run_id, "turn_execution_id": turn_execution_id}
        ),
        dedupe_key=dedupe_key,
        created_at=_utcnow(),
    )
    db.add(ev)
    db.flush()
    return ev


def _store_artifact(
    db: Session,
    artifact_store: LocalFilesystemArtifactStore,
    *,
    project_id: str,
    run_id: str,
    created_by: str,
    data: bytes,
    content_type: str = "application/json",
    is_raw_sensitive: bool = True,
) -> ArtifactRef:
    art_id = str(uuid.uuid4())
    meta = artifact_store.write_bytes(
        project_id=project_id,
        run_id=run_id,
        artifact_id=art_id,
        data=data,
        content_type=content_type,
    )
    ref = ArtifactRef(
        id=art_id,
        project_id=project_id,
        storage_backend="filesystem",
        artifact_uri=meta.relative_uri,
        content_type=content_type,
        byte_size=meta.byte_size,
        sha256=meta.sha256,
        is_raw_sensitive=is_raw_sensitive,
        created_by=created_by,
        created_at=_utcnow(),
    )
    db.add(ref)
    db.flush()
    return ref


def _resolve_selected_cases(
    db: Session,
    *,
    dataset_version_id: str,
    project_id: str,
    suite_id: str | None,
    selected_case_ids: list[str] | None,
) -> tuple[list[TestCase], dict[str, Any]]:
    all_cases = (
        db.execute(
            select(TestCase)
            .where(
                TestCase.dataset_version_id == dataset_version_id,
                TestCase.lifecycle_status != "archived",
            )
            .order_by(TestCase.external_case_key.asc(), TestCase.id.asc())
        )
        .scalars()
        .all()
    )
    selection_meta: dict[str, Any] = {"mode": "all_non_archived"}

    if suite_id:
        suite = db.get(Suite, suite_id)
        if suite is None or suite.project_id != project_id:
            raise AppError(
                status_code=404,
                code="SUITE_NOT_FOUND",
                message="Suite not found in this project.",
            )
        explicit_ids = set(json.loads(suite.explicit_case_ids_json or "[]"))
        filter_q = json.loads(suite.filter_query_json or "{}")
        filtered: list[TestCase] = []
        for tc in all_cases:
            if explicit_ids and tc.id in explicit_ids:
                filtered.append(tc)
                continue
            if filter_q:
                dom = filter_q.get("business_domain")
                lc = filter_q.get("lifecycle_status")
                if dom and tc.business_domain != dom:
                    continue
                if lc and tc.lifecycle_status != lc:
                    continue
                filtered.append(tc)
            elif not explicit_ids:
                filtered.append(tc)
        all_cases = filtered
        selection_meta = {
            "mode": "suite",
            "suite_id": suite.id,
            "suite_name": suite.name,
            "filter_query": filter_q,
            "explicit_case_ids": sorted(explicit_ids),
        }

    if selected_case_ids is not None:
        wanted = set(selected_case_ids)
        by_id = {tc.id: tc for tc in all_cases}
        missing = sorted(wanted - set(by_id.keys()))
        if missing:
            raise AppError(
                status_code=400,
                code="SELECTED_CASES_INVALID",
                message=(
                    "One or more selected cases do not belong to the published dataset version."
                ),
                details={"missing_case_ids": missing[:20]},
            )
        all_cases = [tc for tc in all_cases if tc.id in wanted]
        selection_meta = {"mode": "selected_cases", "selected_case_ids": sorted(wanted)}

    return list(all_cases), selection_meta


def run_preflight(
    db: Session,
    *,
    project_id: str,
    user_id: str,
    name: str,
    dataset_version_id: str,
    target_version_id: str | None,
    run_mode: RunMode,
    suite_id: str | None,
    selected_case_ids: list[str] | None,
    policy: ExecutionPolicyConfig,
    trace_connector_id: str | None = None,
    trace_extraction_profile_id: str | None = None,
) -> dict[str, Any]:
    """Zero-network all-turn preflight validation returning preflight_token + config_fingerprint."""
    project = db.get(Project, project_id)
    if project is None:
        raise AppError(status_code=404, code="PROJECT_NOT_FOUND", message="Project not found.")

    blocking_issues: list[dict[str, str]] = []
    warnings: list[dict[str, str]] = []

    if policy.auto_evaluate:
        refs = policy.evaluator_profile_refs
        profile = db.get(EvaluatorProfile, refs[0]) if len(refs) == 1 else None
        if profile is None or profile.project_id != project_id:
            blocking_issues.append(
                {
                    "code": "AUTO_EVALUATOR_PROFILE_REQUIRED",
                    "message": "Select one saved evaluator profile belonging to this project.",
                }
            )

    if run_mode == "live" and LIVE_EXECUTION_LOCKED_P41:
        if not get_settings().allow_limited_live_execution:
            blocking_issues.append(
                {
                    "code": "LIVE_EXECUTION_LOCKED_P41",
                    "message": (
                        "Live target execution is disabled by "
                        "VIEVALS_ALLOW_LIMITED_LIVE_EXECUTION=false."
                    ),
                }
            )

    dv = db.get(DatasetVersion, dataset_version_id)
    if dv is None:
        raise AppError(
            status_code=404, code="DATASET_VERSION_NOT_FOUND", message="Dataset version not found."
        )
    from vieval_backend.models import Dataset

    ds = db.get(Dataset, dv.dataset_id)
    if ds is None or ds.project_id != project_id:
        raise AppError(
            status_code=404,
            code="DATASET_VERSION_NOT_FOUND",
            message="Dataset version does not belong to this project.",
        )
    if dv.status != "published" or not dv.is_immutable:
        blocking_issues.append(
            {
                "code": "DATASET_VERSION_NOT_PUBLISHED",
                "message": "Runs must reference an immutable published DatasetVersion.",
            }
        )

    tv: TargetVersion | None = None
    target: Target | None = None
    target_config: dict[str, Any] = {}
    capabilities = AdapterCapabilities()
    if run_mode != "offline":
        if not target_version_id:
            blocking_issues.append(
                {
                    "code": "TARGET_VERSION_REQUIRED",
                    "message": "target_version_id is required for mock/live runs.",
                }
            )
        else:
            tv = db.get(TargetVersion, target_version_id)
            if tv is None:
                raise AppError(
                    status_code=404,
                    code="TARGET_VERSION_NOT_FOUND",
                    message="Target version not found.",
                )
            target = db.get(Target, tv.target_id)
            if target is None or target.project_id != project_id:
                raise AppError(
                    status_code=404,
                    code="TARGET_VERSION_NOT_FOUND",
                    message="Target version does not belong to this project.",
                )
            target_config = json.loads(tv.config_json or "{}")
            capabilities = AdapterCapabilities.model_validate(
                json.loads(tv.capabilities_json or "{}")
            )
            if target.environment == "production" and not target.allow_production_run:
                blocking_issues.append(
                    {
                        "code": "PRODUCTION_TARGET_BLOCKED",
                        "message": "Target is marked production and allow_production_run is false.",
                    }
                )

    cases, selection_meta = _resolve_selected_cases(
        db,
        dataset_version_id=dv.id,
        project_id=project_id,
        suite_id=suite_id,
        selected_case_ids=selected_case_ids,
    )
    if not cases:
        blocking_issues.append(
            {
                "code": "NO_CASES_SELECTED",
                "message": "No eligible non-archived test cases matched the selection.",
            }
        )

    expanded_cases = len(cases) * policy.repeats
    if expanded_cases > MAX_EXPANDED_CASE_INSTANCES_PER_RUN:
        blocking_issues.append(
            {
                "code": "MAX_EXPANDED_CASES_EXCEEDED",
                "message": (
                    f"Expanded case instances ({expanded_cases}) exceeds Phase 4.1 limit of "
                    f"{MAX_EXPANDED_CASE_INSTANCES_PER_RUN} per run."
                ),
            }
        )

    ds_vars: dict[str, Any] = json.loads(dv.variables_json or "{}")
    default_persona_attrs: dict[str, Any] = {}
    if dv.default_persona_id:
        dp = db.get(Persona, dv.default_persona_id)
        if dp is not None:
            default_persona_attrs = json.loads(dp.attributes_json or "{}")

    integration_cfg = db.execute(
        select(DatasetIntegrationConfig).where(DatasetIntegrationConfig.dataset_version_id == dv.id)
    ).scalar_one_or_none()
    p40_meta_schema: MetadataSchemaConfig | None = None
    p40_payload_mapping: TargetPayloadMappingConfig | None = None
    reset_markers: list[str] = ["$RESET"]
    try:
        p40_meta_schema, p40_payload_mapping, reset_markers = _extract_p40_integration_contracts(
            integration_cfg
        )
    except Exception as exc:
        blocking_issues.append(
            {
                "code": "P40_FROZEN_CONFIG_INVALID",
                "message": f"Invalid P4.0 frozen integration config: {type(exc).__name__}: {exc}",
            }
        )
    target_default_meta = (
        target_config.get("default_metadata", {})
        if isinstance(target_config.get("default_metadata"), dict)
        else {}
    )

    total_turns_per_repeat = 0
    manual_fixture_cases: list[str] = []
    auto_fixture_cases: list[str] = []
    multi_turn_cases = 0

    for tc in cases:
        turns = (
            db.execute(
                select(TestTurn)
                .where(TestTurn.test_case_id == tc.id)
                .order_by(TestTurn.turn_index.asc())
            )
            .scalars()
            .all()
        )
        if not turns:
            blocking_issues.append(
                {
                    "code": "CASE_HAS_NO_TURNS",
                    "message": f"Case '{tc.external_case_key}' has zero turns.",
                }
            )
            continue
        if len(turns) > 1:
            multi_turn_cases += 1
        total_turns_per_repeat += len(turns)

        if tc.fixture_id:
            fx = db.get(Fixture, tc.fixture_id)
            fx_cls, _fx_reason = _classify_fixture_admission(fx, capabilities)
            if fx_cls == "manual_required":
                manual_fixture_cases.append(tc.external_case_key)
            elif fx_cls == "setup_pending":
                auto_fixture_cases.append(tc.external_case_key)

        persona_attrs = dict(default_persona_attrs)
        if tc.persona_id:
            p = db.get(Persona, tc.persona_id)
            if p is not None:
                persona_attrs.update(json.loads(p.attributes_json or "{}"))

        case_vars = json.loads(tc.variables_json or "{}")
        for trn in turns:
            raw_in = json.loads(trn.input_payload_json or "{}")
            resolved = resolve_placeholders(
                raw_in,
                dataset_variables=ds_vars,
                case_variables=case_vars,
                persona_attributes=persona_attrs,
                fixture_context={},
            )
            if resolved.missing_variables:
                blocking_issues.append(
                    {
                        "code": "UNRESOLVED_PLACEHOLDER",
                        "message": (
                            f"Case '{tc.external_case_key}' turn {trn.turn_index} has unresolved "
                            f"variables: {', '.join(resolved.missing_variables)}"
                        ),
                    }
                )
            resolved_payload = (
                resolved.resolved_payload
                if isinstance(resolved.resolved_payload, dict)
                else {"text": str(resolved.resolved_payload)}
            )
            preconds = json.loads(trn.preconditions_json or "{}")
            case_turn_meta = _build_case_turn_metadata(case_vars, preconds)
            layered = resolve_layered_metadata(
                target_default=target_default_meta,
                dataset_metadata=ds_vars,
                case_metadata=case_turn_meta,
                schema=p40_meta_schema,
            )
            for m_iss in layered.issues:
                blocking_issues.append(
                    {
                        "code": "P40_METADATA_VALIDATION_FAILED",
                        "message": (
                            f"Case '{tc.external_case_key}' turn {trn.turn_index}: "
                            f"[{m_iss.code}] {m_iss.message}"
                        ),
                    }
                )
            if p40_payload_mapping is not None:
                is_reset_turn = _turn_requests_session_reset(
                    trn.turn_index, preconds, reset_markers
                )
                mapped = render_target_payload_dry_preview(
                    p40_payload_mapping,
                    turn_input=resolved_payload,
                    resolved_metadata=layered.request_metadata,
                    variables={**ds_vars, **case_vars, **persona_attrs},
                    session_policy="new_session" if is_reset_turn else "continue_session",
                    conversation_key=tc.external_case_key,
                    turn_index=trn.turn_index,
                )
                for p_iss in mapped.issues:
                    blocking_issues.append(
                        {
                            "code": "P40_PAYLOAD_MAPPING_FAILED",
                            "message": (
                                f"Case '{tc.external_case_key}' turn {trn.turn_index}: "
                                f"[{p_iss.code}] {p_iss.message}"
                            ),
                        }
                    )

    if multi_turn_cases > 0 and run_mode != "offline" and not capabilities.supports_multi_turn:
        blocking_issues.append(
            {
                "code": "TARGET_MULTI_TURN_UNSUPPORTED",
                "message": "Selected target does not support multi-turn conversations.",
            }
        )

    if manual_fixture_cases and not policy.manual_fixture_acknowledged:
        blocking_issues.append(
            {
                "code": "MANUAL_FIXTURE_ACK_REQUIRED",
                "message": (
                    f"{len(manual_fixture_cases)} case(s) require manual fixture setup or target "
                    "lacks automated fixture hooks; explicit manual_fixture_acknowledged=true "
                    "is required."
                ),
            }
        )

    total_planned_turns = total_turns_per_repeat * policy.repeats
    estimated_max_requests = total_planned_turns * (1 + policy.max_safe_retries) + (
        len(auto_fixture_cases) * policy.repeats * 2
    )
    effective_max_requests = (
        policy.max_requests if policy.max_requests is not None else max(1, estimated_max_requests)
    )

    cost_classification, unit_cost_usd = classify_target_cost(
        run_mode=run_mode, adapter_config=target_config
    )
    estimated_cost_usd: str | None = None
    if cost_classification == "unknown":
        if not policy.unknown_cost_opt_in or (run_mode == "mock" and policy.max_requests is None):
            blocking_issues.append(
                {
                    "code": "UNKNOWN_COST_OPT_IN_REQUIRED",
                    "message": "Target cost is unknown. Confirm the cost warning before running.",
                }
            )
        if run_mode == "live" and not policy.unknown_cost_opt_in and policy.max_requests is None:
            blocking_issues.append(
                {
                    "code": "LIVE_MAX_REQUESTS_REQUIRED",
                    "message": (
                        "Confirm the cost warning to use the "
                        "automatically calculated request limit."
                    ),
                }
            )
        warnings.append(
            {
                "code": "UNKNOWN_COST_NO_HARD_MONETARY_CAP",
                "message": (
                    "Target monetary cost is Unknown; execution limit is "
                    f"{effective_max_requests} requests."
                ),
            }
        )
    elif unit_cost_usd is not None:
        est = unit_cost_usd * Decimal(total_planned_turns)
        estimated_cost_usd = str(est.quantize(Decimal("0.000001")))
        if policy.execution_budget_cap_usd is not None and est > policy.execution_budget_cap_usd:
            warnings.append(
                {
                    "code": "ESTIMATE_EXCEEDS_EXECUTION_BUDGET",
                    "message": (
                        f"Estimated execution cost (${estimated_cost_usd}) exceeds "
                        f"execution_budget_cap_usd (${policy.execution_budget_cap_usd}); "
                        "run will stop admitting new turns when cap is reached."
                    ),
                }
            )

    integration_cfg = db.execute(
        select(DatasetIntegrationConfig).where(DatasetIntegrationConfig.dataset_version_id == dv.id)
    ).scalar_one_or_none()
    if integration_cfg and integration_cfg.blocking_issue_count > 0:
        blocking_issues.append(
            {
                "code": "DATASET_INTEGRATION_BLOCKING_ISSUES",
                "message": (
                    "DatasetVersion integration config still has blocking validation issues."
                ),
            }
        )

    if trace_connector_id == "none":
        pass
    elif trace_connector_id or trace_extraction_profile_id:
        from vieval_backend.trace_service import build_run_trace_config_snapshot

        try:
            build_run_trace_config_snapshot(
                db,
                project_id=project_id,
                trace_connector_id=trace_connector_id,
                trace_extraction_profile_id=trace_extraction_profile_id,
            )
        except AppError as exc:
            blocking_issues.append({"code": exc.code, "message": exc.message})

    fingerprint_payload = {
        "project_id": project_id,
        "name": name,
        "dataset_version_id": dv.id,
        "dataset_content_hash": dv.content_hash,
        "target_version_id": tv.id if tv else None,
        "target_config_hash": tv.config_hash if tv else None,
        "run_mode": run_mode,
        "suite_id": suite_id,
        "selected_case_ids": sorted(selected_case_ids) if selected_case_ids is not None else None,
        "trace_connector_id": trace_connector_id,
        "trace_extraction_profile_id": trace_extraction_profile_id,
        "policy": policy.model_dump(mode="json"),
    }
    config_fingerprint = canonical_json_hash(fingerprint_payload)
    can_create = len(blocking_issues) == 0

    result_payload: dict[str, Any] = {
        "can_create": can_create,
        "config_fingerprint": config_fingerprint,
        "preflight_token": None,
        "expires_at": None,
        "run_mode": run_mode,
        "judge_enabled": False,
        "expanded_cases": expanded_cases,
        "planned_turns": total_planned_turns,
        "estimated_max_requests": estimated_max_requests,
        "effective_max_requests": effective_max_requests,
        "cost_classification": cost_classification,
        "estimated_cost_usd": estimated_cost_usd,
        "manual_fixture_cases": manual_fixture_cases,
        "blocking_issues": blocking_issues,
        "warnings": warnings,
        "selection_meta": selection_meta,
        "zero_network_verified": True,
    }

    if can_create:
        expires_at = _utcnow() + timedelta(minutes=10)
        token_row = PreflightToken(
            project_id=project_id,
            config_fingerprint=config_fingerprint,
            preflight_result_json=json.dumps(result_payload, default=str),
            expires_at=expires_at,
            created_by=user_id,
            created_at=_utcnow(),
        )
        db.add(token_row)
        db.commit()
        result_payload["preflight_token"] = token_row.id
        result_payload["expires_at"] = expires_at.isoformat()

    return result_payload


def create_run_from_preflight(
    db: Session,
    *,
    project_id: str,
    user_id: str,
    name: str,
    dataset_version_id: str,
    target_version_id: str | None,
    run_mode: RunMode,
    suite_id: str | None,
    selected_case_ids: list[str] | None,
    policy: ExecutionPolicyConfig,
    preflight_token: str,
    auto_start: bool = True,
    parent_run_id: str | None = None,
    trace_connector_id: str | None = None,
    trace_extraction_profile_id: str | None = None,
) -> Run:
    """Create an immutable Run + expanded Case/Turn executions + Budget Ledger (+ atomic Outbox)."""
    if run_mode == "live" and LIVE_EXECUTION_LOCKED_P41:
        if not get_settings().allow_limited_live_execution:
            raise AppError(
                status_code=400,
                code="LIVE_EXECUTION_LOCKED_P41",
                message="Live execution is disabled by VIEVALS_ALLOW_LIMITED_LIVE_EXECUTION=false.",
            )

    token_row = _lock_row(db, PreflightToken, PreflightToken.id, preflight_token)
    if token_row is None or token_row.project_id != project_id:
        raise AppError(
            status_code=400,
            code="PREFLIGHT_TOKEN_INVALID",
            message="Preflight token is invalid or does not belong to this project.",
        )
    if token_row.consumed_by_run_id is not None:
        raise AppError(
            status_code=409,
            code="PREFLIGHT_TOKEN_REPLAYED",
            message="Preflight token has already been consumed.",
        )
    exp = _as_utc(token_row.expires_at)
    if exp is not None and exp < _utcnow():
        raise AppError(
            status_code=400,
            code="PREFLIGHT_TOKEN_EXPIRED",
            message="Preflight token has expired; please re-run preflight.",
        )

    dv = db.get(DatasetVersion, dataset_version_id)
    if dv is None or dv.status != "published" or not dv.is_immutable:
        raise AppError(
            status_code=400,
            code="DATASET_VERSION_NOT_PUBLISHED",
            message="Published immutable DatasetVersion is required.",
        )

    tv: TargetVersion | None = None
    target: Target | None = None
    target_config: dict[str, Any] = {}
    capabilities = AdapterCapabilities()
    if run_mode != "offline":
        if not target_version_id:
            raise AppError(
                status_code=400,
                code="TARGET_VERSION_REQUIRED",
                message="target_version_id is required.",
            )
        tv = db.get(TargetVersion, target_version_id)
        if tv is None:
            raise AppError(
                status_code=404,
                code="TARGET_VERSION_NOT_FOUND",
                message="Target version not found.",
            )
        target = db.get(Target, tv.target_id)
        if target is None or target.project_id != project_id:
            raise AppError(
                status_code=404,
                code="TARGET_VERSION_NOT_FOUND",
                message="Target version does not belong to this project.",
            )
        target_config = json.loads(tv.config_json or "{}")
        capabilities = AdapterCapabilities.model_validate(json.loads(tv.capabilities_json or "{}"))

    fingerprint_payload = {
        "project_id": project_id,
        "name": name,
        "dataset_version_id": dv.id,
        "dataset_content_hash": dv.content_hash,
        "target_version_id": tv.id if tv else None,
        "target_config_hash": tv.config_hash if tv else None,
        "run_mode": run_mode,
        "suite_id": suite_id,
        "selected_case_ids": sorted(selected_case_ids) if selected_case_ids is not None else None,
        "trace_connector_id": trace_connector_id,
        "trace_extraction_profile_id": trace_extraction_profile_id,
        "policy": policy.model_dump(mode="json"),
    }
    expected_fp = canonical_json_hash(fingerprint_payload)
    if expected_fp != token_row.config_fingerprint:
        raise AppError(
            status_code=409,
            code="PREFLIGHT_FINGERPRINT_MISMATCH",
            message="Run configuration changed since preflight; please re-run preflight.",
        )

    cases, selection_meta = _resolve_selected_cases(
        db,
        dataset_version_id=dv.id,
        project_id=project_id,
        suite_id=suite_id,
        selected_case_ids=selected_case_ids,
    )

    integration_cfg = db.execute(
        select(DatasetIntegrationConfig).where(DatasetIntegrationConfig.dataset_version_id == dv.id)
    ).scalar_one_or_none()

    cost_classification, unit_cost_usd = classify_target_cost(
        run_mode=run_mode, adapter_config=target_config
    )

    # Freeze immutable run snapshot (strictly non-secret refs only — R03, P41-AC04..05)
    safe_target_snapshot: dict[str, Any] | None = None
    if tv is not None and target is not None:
        safe_target_snapshot = {
            "target_id": target.id,
            "target_name": target.name,
            "target_type": target.target_type,
            "adapter_type": target.adapter_type,
            "environment": target.environment,
            "target_version_id": tv.id,
            "target_version_number": tv.version_number,
            "config_hash": tv.config_hash,
            "config_non_secret": target_config,
            "secret_ref_id": tv.secret_ref_id,
            "capabilities": capabilities.model_dump(mode="json"),
        }

    trace_config_snap: dict[str, Any] | None = None
    if trace_connector_id == "none":
        trace_config_snap = None
    elif trace_connector_id or trace_extraction_profile_id:
        from vieval_backend.trace_service import build_run_trace_config_snapshot

        trace_config_snap = build_run_trace_config_snapshot(
            db,
            project_id=project_id,
            trace_connector_id=trace_connector_id,
            trace_extraction_profile_id=trace_extraction_profile_id,
        )
    elif run_mode == "live":
        from vieval_backend.trace_service import build_auto_trace_config_snapshot

        trace_config_snap = build_auto_trace_config_snapshot(
            db,
            project_id=project_id,
            run_mode=run_mode,
            target_snapshot=safe_target_snapshot,
            trace_extraction_profile_id=trace_extraction_profile_id,
        )

    config_snapshot = {
        "schema_version": "p42.1" if trace_config_snap is not None else "p41.1",
        "project_id": project_id,
        "run_mode": run_mode,
        "parent_run_id": parent_run_id,
        "dataset_version": {
            "id": dv.id,
            "dataset_id": dv.dataset_id,
            "version_number": dv.version_number,
            "content_hash": dv.content_hash,
            "frozen_refs": json.loads(dv.frozen_refs_json or "{}"),
            "variables": json.loads(dv.variables_json or "{}"),
            "integration_snapshot": (
                json.loads(integration_cfg.frozen_snapshot_json)
                if integration_cfg and integration_cfg.frozen_snapshot_json
                else None
            ),
        },
        "target_version": safe_target_snapshot,
        "trace_config": trace_config_snap,
        "selection": selection_meta,
        "policy": policy.model_dump(mode="json"),
        "cost_classification": cost_classification,
        "unit_cost_usd": str(unit_cost_usd) if unit_cost_usd is not None else None,
        "evaluator_profile_refs": policy.evaluator_profile_refs,
        "judge_enabled": False,
    }
    snapshot_hash = canonical_json_hash(config_snapshot)

    now = _utcnow()
    run = Run(
        project_id=project_id,
        parent_run_id=parent_run_id,
        name=name.strip() or f"Run {now.strftime('%Y-%m-%d %H:%M')}",
        run_mode=run_mode,
        status="running" if auto_start else "draft",
        dataset_version_id=dv.id,
        target_version_id=tv.id if tv else None,
        suite_id=suite_id,
        config_snapshot_json=json.dumps(config_snapshot, sort_keys=True, default=str),
        snapshot_hash=snapshot_hash,
        judge_enabled=False,
        unknown_cost_opt_in=policy.unknown_cost_opt_in,
        concurrency_limit=policy.concurrency_limit,
        request_timeout_sec=policy.request_timeout_sec,
        max_safe_retries=policy.max_safe_retries,
        lease_duration_sec=policy.lease_duration_sec,
        lease_heartbeat_sec=policy.lease_heartbeat_sec,
        repeats=policy.repeats,
        started_at=now if auto_start else None,
        created_by=user_id,
        created_at=now,
        updated_at=now,
    )
    db.add(run)
    db.flush()

    ds_vars: dict[str, Any] = json.loads(dv.variables_json or "{}")
    default_persona_attrs: dict[str, Any] = {}
    if dv.default_persona_id:
        dp = db.get(Persona, dv.default_persona_id)
        if dp is not None:
            default_persona_attrs = json.loads(dp.attributes_json or "{}")

    total_cases = 0
    total_turns = 0
    auto_fixture_case_instances = 0
    first_turn_ids: list[str] = []
    turn_session_overrides: dict[str, str] = {}

    try:
        p40_meta_schema, p40_payload_mapping, reset_markers = _extract_p40_integration_contracts(
            integration_cfg
        )
    except Exception as exc:
        raise AppError(
            status_code=400,
            code="P40_FROZEN_CONFIG_INVALID",
            message=f"Invalid P4.0 frozen integration config: {type(exc).__name__}: {exc}",
        ) from exc

    target_default_meta = (
        target_config.get("default_metadata", {})
        if isinstance(target_config.get("default_metadata"), dict)
        else {}
    )

    for repeat_idx in range(1, policy.repeats + 1):
        for tc in cases:
            turns = (
                db.execute(
                    select(TestTurn)
                    .where(TestTurn.test_case_id == tc.id)
                    .order_by(TestTurn.turn_index.asc())
                )
                .scalars()
                .all()
            )
            if not turns:
                continue

            fixture_status = "not_required"
            if tc.fixture_id:
                fx = db.get(Fixture, tc.fixture_id)
                fx_cls, _fx_reason = _classify_fixture_admission(fx, capabilities)
                if fx_cls == "manual_required":
                    fixture_status = (
                        "manual_acknowledged"
                        if policy.manual_fixture_acknowledged
                        else "manual_required"
                    )
                elif fx_cls == "setup_pending":
                    fixture_status = "setup_pending"
                    auto_fixture_case_instances += 1

            ce_id = str(uuid.uuid4())
            session_id = make_isolated_session_id(
                run_id=run.id, case_exec_id=ce_id, repeat_index=repeat_idx
            )
            ce = CaseExecution(
                id=ce_id,
                run_id=run.id,
                test_case_id=tc.id,
                external_case_key=tc.external_case_key,
                conversation_key=f"{tc.external_case_key}#r{repeat_idx}",
                repeat_index=repeat_idx,
                session_id=session_id,
                reset_policy_applied="isolated_new_session",
                fixture_status=fixture_status,
                status="pending",
                created_at=now,
                updated_at=now,
            )
            db.add(ce)
            total_cases += 1

            persona_attrs = dict(default_persona_attrs)
            if tc.persona_id:
                p = db.get(Persona, tc.persona_id)
                if p is not None:
                    persona_attrs.update(json.loads(p.attributes_json or "{}"))
            case_vars = json.loads(tc.variables_json or "{}")
            current_session_id = session_id

            for trn in turns:
                raw_in = json.loads(trn.input_payload_json or "{}")
                resolved = resolve_placeholders(
                    raw_in,
                    dataset_variables=ds_vars,
                    case_variables=case_vars,
                    persona_attributes=persona_attrs,
                    fixture_context={},
                )
                resolved_payload = (
                    resolved.resolved_payload
                    if isinstance(resolved.resolved_payload, dict)
                    else {"text": str(resolved.resolved_payload)}
                )
                preconds = json.loads(trn.preconditions_json or "{}")
                is_reset_turn = _turn_requests_session_reset(
                    trn.turn_index, preconds, reset_markers
                )
                te_id = str(uuid.uuid4())
                if trn.turn_index > 1 and is_reset_turn:
                    current_session_id = make_isolated_session_id(
                        run_id=run.id,
                        case_exec_id=f"{ce_id[:6]}t{trn.turn_index}",
                        repeat_index=repeat_idx,
                    )
                if current_session_id != session_id:
                    turn_session_overrides[te_id] = current_session_id

                case_turn_meta = _build_case_turn_metadata(case_vars, preconds)
                layered = resolve_layered_metadata(
                    target_default=target_default_meta,
                    dataset_metadata=ds_vars,
                    case_metadata=case_turn_meta,
                    schema=p40_meta_schema,
                )
                if layered.issues:
                    raise AppError(
                        status_code=400,
                        code="P40_METADATA_VALIDATION_FAILED",
                        message=layered.issues[0].message,
                    )
                # Pure user/layered metadata only; never inject internal flags here (M02)
                req_meta = layered.request_metadata
                if p40_payload_mapping is not None:
                    mapped = render_target_payload_dry_preview(
                        p40_payload_mapping,
                        turn_input=resolved_payload,
                        resolved_metadata=req_meta,
                        variables={**ds_vars, **case_vars, **persona_attrs},
                        session_policy="new_session" if is_reset_turn else "continue_session",
                        conversation_key=ce.conversation_key,
                        turn_index=trn.turn_index,
                    )
                    if mapped.issues:
                        raise AppError(
                            status_code=400,
                            code="P40_PAYLOAD_MAPPING_FAILED",
                            message=mapped.issues[0].message,
                        )
                    # Preserve valid empty compiled payload `{}` (M02, IA412-03)!
                    mapped_json = json.dumps(mapped.rendered_payload, default=str)
                    mapped_json = mapped_json.replace(
                        f"{{{{DRY_RUN_SESSION_NEW:{ce.conversation_key}}}}}", current_session_id
                    ).replace(
                        f"{{{{DRY_RUN_SESSION_CONTINUE:{ce.conversation_key}}}}}",
                        current_session_id,
                    )
                    resolved_payload = json.loads(mapped_json)
                idem_key = f"idem_{run.id[:8]}_{ce_id[:8]}_t{trn.turn_index}"
                req_fp = canonical_json_hash(
                    {
                        "resolved_input": resolved_payload,
                        "request_metadata": req_meta,
                        "session_id": current_session_id,
                        "target_version_id": tv.id if tv else None,
                    }
                )
                te = TurnExecution(
                    id=te_id,
                    run_id=run.id,
                    case_execution_id=ce_id,
                    test_turn_id=trn.id,
                    turn_index=trn.turn_index,
                    status="queued" if (auto_start and trn.turn_index == 1) else "pending",
                    idempotency_key=idem_key,
                    request_fingerprint=req_fp,
                    session_continuity_status=(
                        "unknown" if capabilities.supports_session_reset else "not_supported"
                    ),
                    resolved_input_json=json.dumps(resolved_payload, default=str),
                    request_metadata_json=json.dumps(req_meta, default=str),
                    cost_classification=cost_classification,
                    trace_status="not_configured",
                    created_at=now,
                    updated_at=now,
                )
                db.add(te)
                total_turns += 1
                if trn.turn_index == 1:
                    first_turn_ids.append(te_id)

    # Persist trusted internal compiled-state strictly inside immutable config_snapshot (M02)
    config_snapshot["compiled_execution_contract"] = {
        "payload_compiled_by_p40": p40_payload_mapping is not None,
        "metadata_schema_applied": p40_meta_schema is not None,
        "reset_markers": reset_markers,
        "turn_session_overrides": turn_session_overrides,
    }
    snapshot_hash = canonical_json_hash(config_snapshot)
    run.config_snapshot_json = json.dumps(config_snapshot, sort_keys=True, default=str)
    run.snapshot_hash = snapshot_hash

    run.total_cases = total_cases
    run.total_turns = total_turns

    # Reconcile default request cap with run_preflight (includes auto fixture hooks — M03)
    estimated_max_requests = total_turns * (1 + policy.max_safe_retries) + (
        auto_fixture_case_instances * 2
    )
    effective_max_requests = (
        policy.max_requests if policy.max_requests is not None else max(1, estimated_max_requests)
    )
    ledger = RunBudgetLedger(
        run_id=run.id,
        cost_classification=cost_classification,
        execution_budget_cap_usd=policy.execution_budget_cap_usd,
        evaluation_budget_cap_usd=policy.evaluation_budget_cap_usd,
        total_budget_cap_usd=policy.total_budget_cap_usd,
        max_requests=effective_max_requests,
        max_concurrency=policy.concurrency_limit,
        updated_at=now,
    )
    db.add(ledger)

    token_row.consumed_by_run_id = run.id
    db.flush()

    append_run_event(
        db,
        run_id=run.id,
        event_type="run_created",
        payload={
            "run_id": run.id,
            "status": run.status,
            "total_cases": total_cases,
            "total_turns": total_turns,
            "snapshot_hash": snapshot_hash,
            "parent_run_id": parent_run_id,
        },
        run_locked=run,
    )

    if auto_start:
        for te_id in first_turn_ids:
            enqueue_outbox_turn(db, run_id=run.id, turn_execution_id=te_id, dedupe_suffix="initial")
        append_run_event(
            db,
            run_id=run.id,
            event_type="run_started",
            payload={"run_id": run.id, "enqueued_turns": len(first_turn_ids)},
            run_locked=run,
        )

    record_audit_event(
        db,
        project_id=project_id,
        actor_user_id=user_id,
        entity_type="run",
        entity_id=run.id,
        action="run_created",
        summary={
            "run_mode": run_mode,
            "status": run.status,
            "total_cases": total_cases,
            "total_turns": total_turns,
            "snapshot_hash": snapshot_hash[:16],
        },
    )
    db.commit()
    db.refresh(run)
    return run


def control_run(
    db: Session,
    *,
    run_id: str,
    user_id: str,
    command: Literal["start", "pause", "resume", "cancel"],
) -> tuple[Run, bool]:
    """Idempotent run lifecycle control enforcing ownership & transition invariants (R05, R14)."""
    run = _lock_row(db, Run, Run.id, run_id)
    if run is None:
        raise AppError(status_code=404, code="RUN_NOT_FOUND", message="Run not found.")

    try:
        next_status, changed = validate_run_lifecycle_transition(run.status, command)
    except ValueError as exc:
        raise AppError(
            status_code=409,
            code="INVALID_RUN_TRANSITION",
            message=str(exc),
        ) from exc

    if not changed:
        return run, False

    now = _utcnow()
    run.status = next_status
    run.updated_at = now

    enqueued = 0
    cancelled_count = 0

    if command in {"start", "resume"}:
        if run.started_at is None:
            run.started_at = now
        # Enqueue ready turns (turn 1 or turn N whose turn N-1 is completed)
        cases = (
            db.execute(
                select(CaseExecution).where(
                    CaseExecution.run_id == run.id,
                    CaseExecution.status.in_(["pending", "running"]),
                )
            )
            .scalars()
            .all()
        )
        for ce in cases:
            turns = (
                db.execute(
                    select(TurnExecution)
                    .where(TurnExecution.case_execution_id == ce.id)
                    .order_by(TurnExecution.turn_index.asc())
                )
                .scalars()
                .all()
            )
            for idx, trn in enumerate(turns):
                if trn.status in {"pending", "queued", "retry_wait"}:
                    prev_ok = idx == 0 or turns[idx - 1].status == "completed"
                    if prev_ok:
                        # Preserve retry_wait & durable retry deadline across pause/resume (M01)
                        if trn.status == "pending":
                            trn.status = "queued"
                            trn.updated_at = now
                        enqueue_outbox_turn(
                            db,
                            run_id=run.id,
                            turn_execution_id=trn.id,
                            dedupe_suffix=f"{command}_{int(run.last_event_seq)}",
                        )
                        enqueued += 1
                    break

    elif command == "cancel":
        run.completed_at = now
        pending_turns = (
            db.execute(
                select(TurnExecution).where(
                    TurnExecution.run_id == run.id,
                    TurnExecution.status.in_(["pending", "queued", "retry_wait"]),
                )
            )
            .scalars()
            .all()
        )
        for trn in pending_turns:
            trn.status = "cancelled"
            trn.completed_at = now
            trn.updated_at = now
            cancelled_count += 1
        db.flush()
        pending_cases = (
            db.execute(
                select(CaseExecution).where(
                    CaseExecution.run_id == run.id,
                    CaseExecution.status.in_(["pending", "running"]),
                )
            )
            .scalars()
            .all()
        )
        for ce in pending_cases:
            has_inflight = (
                db.execute(
                    select(func.count())
                    .select_from(TurnExecution)
                    .where(
                        TurnExecution.case_execution_id == ce.id,
                        TurnExecution.status.in_(["leased", "running"]),
                    )
                ).scalar_one()
                > 0
            )
            if not has_inflight:
                _recompute_case_and_run_completion(db, run=run, ce=ce)
        _recompute_run_counters(db, run)

    append_run_event(
        db,
        run_id=run.id,
        event_type=f"run_{command}ed" if not command.endswith("e") else f"run_{command}d",
        payload={
            "run_id": run.id,
            "status": run.status,
            "enqueued_turns": enqueued,
            "cancelled_turns": cancelled_count,
        },
        run_locked=run,
    )
    record_audit_event(
        db,
        project_id=run.project_id,
        actor_user_id=user_id,
        entity_type="run",
        entity_id=run.id,
        action=f"run_{command}",
        summary={"status": run.status, "enqueued": enqueued, "cancelled": cancelled_count},
    )
    db.commit()
    db.refresh(run)
    return run, True


def rerun_run(
    db: Session,
    *,
    source_run_id: str,
    user_id: str,
    scope: Literal["errors", "blocked", "uncertain", "selected", "all", "failed"],
    selected_case_ids: list[str] | None = None,
    name: str | None = None,
    auto_start: bool = True,
) -> Run:
    """Create a child Run (new lineage & fresh sessions) without mutating parent run (R16)."""
    if scope == "failed":
        raise AppError(
            status_code=400,
            code="NO_EVALUATION_VERDICTS_IN_P41",
            message=(
                "Cannot filter rerun by evaluation FAIL because no Phase 5 evaluation verdicts "
                "exist for this run; use 'errors', 'blocked', 'uncertain', 'selected', or 'all'."
            ),
        )

    src = db.get(Run, source_run_id)
    if src is None:
        raise AppError(status_code=404, code="RUN_NOT_FOUND", message="Source run not found.")
    if src.run_mode == "offline":
        raise AppError(
            status_code=400,
            code="OFFLINE_RUN_CANNOT_RERUN",
            message="Offline imported runs have no executable target version to rerun.",
        )

    src_cases = (
        db.execute(select(CaseExecution).where(CaseExecution.run_id == src.id)).scalars().all()
    )
    target_tc_ids: list[str] = []
    if scope == "all":
        target_tc_ids = sorted({c.test_case_id for c in src_cases})
    elif scope == "errors":
        target_tc_ids = sorted({c.test_case_id for c in src_cases if c.status == "error"})
    elif scope == "blocked":
        target_tc_ids = sorted({c.test_case_id for c in src_cases if c.status == "blocked"})
    elif scope == "uncertain":
        target_tc_ids = sorted({c.test_case_id for c in src_cases if c.status == "uncertain"})
    elif scope == "selected":
        if not selected_case_ids:
            raise AppError(
                status_code=400,
                code="SELECTED_CASES_REQUIRED",
                message="selected_case_ids is required when scope='selected'.",
            )
        target_tc_ids = sorted(set(selected_case_ids))

    if not target_tc_ids:
        raise AppError(
            status_code=400,
            code="RERUN_EMPTY_SELECTION",
            message=f"No cases in source run matched rerun scope '{scope}'.",
        )

    snap = json.loads(src.config_snapshot_json or "{}")
    pol_raw = snap.get("policy", {})
    policy = ExecutionPolicyConfig.model_validate(
        {
            "concurrency_limit": pol_raw.get("concurrency_limit", src.concurrency_limit),
            "request_timeout_sec": pol_raw.get("request_timeout_sec", src.request_timeout_sec),
            "max_safe_retries": pol_raw.get("max_safe_retries", src.max_safe_retries),
            "repeats": pol_raw.get("repeats", DEFAULT_REPEATS),
            "lease_duration_sec": pol_raw.get("lease_duration_sec", DEFAULT_LEASE_DURATION_SEC),
            "lease_heartbeat_sec": pol_raw.get("lease_heartbeat_sec", DEFAULT_LEASE_HEARTBEAT_SEC),
            "execution_budget_cap_usd": pol_raw.get("execution_budget_cap_usd"),
            "evaluation_budget_cap_usd": pol_raw.get("evaluation_budget_cap_usd"),
            "total_budget_cap_usd": pol_raw.get("total_budget_cap_usd"),
            "max_requests": pol_raw.get("max_requests"),
            "unknown_cost_opt_in": bool(
                pol_raw.get("unknown_cost_opt_in", src.unknown_cost_opt_in)
            ),
            "manual_fixture_acknowledged": bool(pol_raw.get("manual_fixture_acknowledged", False)),
            "judge_enabled": False,
            "evaluator_profile_refs": pol_raw.get("evaluator_profile_refs", []),
            "auto_evaluate": bool(pol_raw.get("auto_evaluate", False)),
        }
    )

    child_name = name or f"{src.name} (Rerun: {scope})"
    preflight = run_preflight(
        db,
        project_id=src.project_id,
        user_id=user_id,
        name=child_name,
        dataset_version_id=src.dataset_version_id,
        target_version_id=src.target_version_id,
        run_mode="mock" if src.run_mode == "mock" else "live",
        suite_id=None,
        selected_case_ids=target_tc_ids,
        policy=policy,
    )
    if not preflight["can_create"] or not preflight["preflight_token"]:
        raise AppError(
            status_code=400,
            code="RERUN_PREFLIGHT_BLOCKED",
            message="Rerun preflight failed.",
            details={"blocking_issues": preflight["blocking_issues"]},
        )

    return create_run_from_preflight(
        db,
        project_id=src.project_id,
        user_id=user_id,
        name=child_name,
        dataset_version_id=src.dataset_version_id,
        target_version_id=src.target_version_id,
        run_mode="mock" if src.run_mode == "mock" else "live",
        suite_id=None,
        selected_case_ids=target_tc_ids,
        policy=policy,
        preflight_token=preflight["preflight_token"],
        auto_start=auto_start,
        parent_run_id=src.id,
    )


def relay_outbox_events(
    db: Session,
    *,
    dispatch_fn: Callable[[str, dict[str, Any]], None],
    run_id: str | None = None,
    batch_size: int = 200,
) -> tuple[int, int]:
    """Publish pending OutboxEvents to broker; returns (published_count, failed_count)."""
    stmt = select(OutboxEvent).where(OutboxEvent.published_at.is_(None))
    if run_id is not None:
        stmt = stmt.where(OutboxEvent.run_id == run_id)
    stmt = stmt.order_by(OutboxEvent.id.asc()).limit(batch_size)
    events = db.execute(stmt).scalars().all()

    published = 0
    failed = 0
    for ev in events:
        payload = json.loads(ev.payload_json)
        try:
            dispatch_fn(ev.queue_name, payload)
        except Exception as exc:
            ev.publish_attempts += 1
            ev.last_error = f"{type(exc).__name__}: {str(exc)[:300]}"
            failed += 1
            db.commit()
            continue
        ev.publish_attempts += 1
        ev.published_at = _utcnow()
        ev.last_error = None
        published += 1
        db.commit()

    return published, failed


def claim_turn_lease_detailed(
    db: Session,
    *,
    turn_execution_id: str,
    worker_id: str,
    now_override: datetime | None = None,
) -> ClaimLeaseOutcome:
    """Atomically claim lease + concurrency + request + budget reservation (L02, R01-R03, M01)."""
    te_probe = db.get(TurnExecution, turn_execution_id)
    if te_probe is None:
        return ClaimLeaseOutcome(status="not_claimable", reason="turn_not_found")

    # Deterministic lock order: Run -> RunBudgetLedger -> CaseExecution -> TurnExecution
    run = _lock_row(db, Run, Run.id, te_probe.run_id)
    if run is None or run.status != "running":
        return ClaimLeaseOutcome(status="not_claimable", reason="run_not_running")

    ledger = _lock_row(db, RunBudgetLedger, RunBudgetLedger.run_id, run.id)
    ce = _lock_row(db, CaseExecution, CaseExecution.id, te_probe.case_execution_id)
    te = _lock_row(db, TurnExecution, TurnExecution.id, turn_execution_id)
    if ledger is None or ce is None or te is None:
        return ClaimLeaseOutcome(status="not_claimable", reason="entities_missing")

    if te.status not in {"pending", "queued", "retry_wait"}:
        return ClaimLeaseOutcome(status="not_claimable", reason=f"turn_status_{te.status}")

    now_check = now_override or _utcnow()

    # Durable exponential backoff check preserved across pause/resume/stale recovery (M01)
    if te.status == "retry_wait" or te.attempt_count > 0:
        latest_att = db.execute(
            select(TurnAttempt)
            .where(TurnAttempt.turn_execution_id == te.id)
            .order_by(TurnAttempt.attempt_no.desc())
            .limit(1)
        ).scalar_one_or_none()
        if latest_att is not None and latest_att.outcome == "transient_error":
            backoff_sec = compute_retry_backoff_sec(int(latest_att.attempt_no))
            att_fin = _as_utc(latest_att.finished_at)
            if att_fin is not None and now_check < att_fin + timedelta(seconds=backoff_sec):
                return ClaimLeaseOutcome(status="saturated", reason="retry_backoff_pending")
        elif te.status == "retry_wait" and te.attempt_count > 0:
            backoff_sec = compute_retry_backoff_sec(int(te.attempt_count))
            upd = _as_utc(te.updated_at)
            if upd is not None and now_check < upd + timedelta(seconds=backoff_sec):
                return ClaimLeaseOutcome(status="saturated", reason="retry_backoff_pending")

    # Strict turn sequential invariant (R06, P41-AC08)
    if te.turn_index > 1:
        prev = db.execute(
            select(TurnExecution)
            .where(
                TurnExecution.case_execution_id == ce.id,
                TurnExecution.turn_index == te.turn_index - 1,
            )
            .execution_options(populate_existing=True)
        ).scalar_one_or_none()
        if prev is None or prev.status != "completed":
            return ClaimLeaseOutcome(status="not_claimable", reason="prior_turn_incomplete")

    # Concurrency cap check: temporary saturation is DISTINCT from terminal/duplicate (R01)!
    if ledger.active_concurrency >= ledger.max_concurrency:
        return ClaimLeaseOutcome(status="saturated", reason="concurrency_cap_saturated")

    snap = json.loads(run.config_snapshot_json or "{}")
    unit_cost_raw = snap.get("unit_cost_usd")
    unit_cost = Decimal(str(unit_cost_raw)) if unit_cost_raw is not None else None
    cost_class = str(snap.get("cost_classification", ledger.cost_classification))

    # Request cap check (R17, P41-AC24)
    if ledger.reserved_requests >= ledger.max_requests:
        _block_turn_and_dependents(
            db,
            run=run,
            ce=ce,
            te=te,
            reason_code="MAX_REQUESTS_CAP_REACHED",
            reason_msg=f"Run max_requests cap ({ledger.max_requests}) reached.",
        )
        db.commit()
        return ClaimLeaseOutcome(status="not_claimable", reason="max_requests_cap_reached")

    # Monetary budget cap check including uncertain_reserved_usd without double-count (R03)
    if unit_cost is not None and unit_cost > Decimal("0"):
        projected_exec = (
            ledger.actual_execution_usd
            + ledger.reserved_execution_usd
            + ledger.uncertain_reserved_usd
            + unit_cost
        )
        projected_total = (
            projected_exec + ledger.actual_evaluation_usd + ledger.reserved_evaluation_usd
        )
        if (
            ledger.execution_budget_cap_usd is not None
            and projected_exec > ledger.execution_budget_cap_usd
        ) or (
            ledger.total_budget_cap_usd is not None
            and projected_total > ledger.total_budget_cap_usd
        ):
            _block_turn_and_dependents(
                db,
                run=run,
                ce=ce,
                te=te,
                reason_code="BUDGET_CAP_EXCEEDED",
                reason_msg="Run monetary budget cap reached; stopped admitting new turns.",
            )
            db.commit()
            return ClaimLeaseOutcome(status="not_claimable", reason="budget_cap_exceeded")

    now = _utcnow()
    ledger.active_concurrency += 1
    if ledger.active_concurrency > ledger.peak_concurrency:
        ledger.peak_concurrency = ledger.active_concurrency
    ledger.reserved_requests += 1
    if unit_cost is not None:
        ledger.reserved_execution_usd += unit_cost
    ledger.updated_at = now

    te.lease_epoch = int(te.lease_epoch) + 1
    te.lease_owner = worker_id
    te.lease_expires_at = now + timedelta(seconds=run.lease_duration_sec)
    te.status = "leased"
    te.attempt_count = int(te.attempt_count) + 1
    if te.started_at is None:
        te.started_at = now
    te.updated_at = now

    if ce.status == "pending":
        ce.status = "running"
        ce.started_at = now
        ce.updated_at = now

    # Load fixture specs and determine whether this is the final turn of the case
    fx_setup: dict[str, Any] | None = None
    fx_teardown: dict[str, Any] | None = None
    tc = db.get(TestCase, ce.test_case_id)
    if tc is not None and tc.fixture_id:
        fx = db.get(Fixture, tc.fixture_id)
        if fx is not None:
            fx_setup = json.loads(fx.setup_spec_json or "{}")
            fx_teardown = json.loads(fx.teardown_spec_json or "{}")

    max_turn_idx = db.execute(
        select(func.max(TurnExecution.turn_index)).where(TurnExecution.case_execution_id == ce.id)
    ).scalar_one()
    is_last_turn = int(max_turn_idx or te.turn_index) == te.turn_index

    append_run_event(
        db,
        run_id=run.id,
        event_type="turn_leased",
        payload={
            "turn_execution_id": te.id,
            "case_execution_id": ce.id,
            "turn_index": te.turn_index,
            "lease_epoch": te.lease_epoch,
            "attempt_no": te.attempt_count,
            "worker_id": worker_id,
        },
        run_locked=run,
    )
    db.commit()

    compiled_contract = snap.get("compiled_execution_contract") or {}
    session_overrides = (
        compiled_contract.get("turn_session_overrides")
        if isinstance(compiled_contract, dict)
        else None
    )
    effective_session_id = (
        str(session_overrides[te.id])
        if isinstance(session_overrides, dict) and te.id in session_overrides
        else ce.session_id
    )

    lease = ClaimedTurnLease(
        run_id=run.id,
        project_id=run.project_id,
        case_execution_id=ce.id,
        turn_execution_id=te.id,
        turn_index=te.turn_index,
        lease_epoch=te.lease_epoch,
        worker_id=worker_id,
        session_id=effective_session_id,
        idempotency_key=te.idempotency_key,
        resolved_input=json.loads(te.resolved_input_json or "{}"),
        request_metadata=json.loads(te.request_metadata_json or "{}"),
        target_version_id=run.target_version_id,
        run_mode=run.run_mode,
        config_snapshot=snap,
        request_timeout_sec=run.request_timeout_sec,
        max_safe_retries=run.max_safe_retries,
        lease_duration_sec=run.lease_duration_sec,
        lease_heartbeat_sec=run.lease_heartbeat_sec,
        attempt_no=te.attempt_count,
        unit_cost_usd=unit_cost,
        cost_classification=cost_class,
        fixture_status=ce.fixture_status,
        fixture_setup_spec=fx_setup,
        fixture_teardown_spec=fx_teardown,
        is_last_turn=is_last_turn,
    )
    return ClaimLeaseOutcome(status="claimed", lease=lease)


def claim_turn_lease(
    db: Session,
    *,
    turn_execution_id: str,
    worker_id: str,
) -> ClaimedTurnLease | None:
    """Backwards-compatible wrapper returning ClaimedTurnLease or None."""
    return claim_turn_lease_detailed(
        db, turn_execution_id=turn_execution_id, worker_id=worker_id
    ).lease


def mark_turn_running(
    db: Session,
    *,
    turn_execution_id: str,
    worker_id: str,
    lease_epoch: int,
    now_override: datetime | None = None,
) -> None:
    """Verify monotonic fence, post-lock expiry & run lifecycle before invocation (H02/M01)."""
    te_probe = db.get(TurnExecution, turn_execution_id)
    if te_probe is None:
        raise StaleLeaseFenceError("Turn execution missing.")
    # Deterministic lock order: Run -> RunBudgetLedger -> CaseExecution -> TurnExecution
    run = _lock_row(db, Run, Run.id, te_probe.run_id)
    ledger = _lock_row(db, RunBudgetLedger, RunBudgetLedger.run_id, te_probe.run_id)
    ce = _lock_row(db, CaseExecution, CaseExecution.id, te_probe.case_execution_id)
    te = _lock_row(db, TurnExecution, TurnExecution.id, turn_execution_id)
    # Capture current time STRICTLY AFTER acquiring row locks to defeat lock-wait races (H02)
    now = now_override or _utcnow()
    if run is None or ledger is None or ce is None or te is None:
        raise StaleLeaseFenceError("Execution entities missing.")
    exp = _as_utc(te.lease_expires_at)
    if (
        te.lease_owner != worker_id
        or int(te.lease_epoch) != lease_epoch
        or te.status != "leased"
        or exp is None
        or now >= exp
    ):
        raise StaleLeaseFenceError("Stale or expired lease fence rejected before invocation.")

    # Lifecycle admission guard after lease before send (R03, M01)
    if run.status != "running":
        snap = json.loads(run.config_snapshot_json or "{}")
        unit_cost_raw = snap.get("unit_cost_usd")
        unit_cost = Decimal(str(unit_cost_raw)) if unit_cost_raw is not None else None
        ledger.active_concurrency = max(0, int(ledger.active_concurrency) - 1)
        ledger.reserved_requests = max(0, int(ledger.reserved_requests) - 1)
        if unit_cost is not None:
            ledger.reserved_execution_usd = max(
                Decimal("0"), ledger.reserved_execution_usd - unit_cost
            )
        ledger.updated_at = now
        te.lease_owner = None
        te.lease_expires_at = None
        te.attempt_count = max(0, int(te.attempt_count) - 1)
        if run.status == "cancelled":
            te.status = "cancelled"
            te.completed_at = now
            te.updated_at = now
            # Also cancel any remaining non-terminal turns of this case so no orphan survives
            rem_turns = (
                db.execute(
                    select(TurnExecution).where(
                        TurnExecution.case_execution_id == ce.id,
                        TurnExecution.status.notin_(list(TERMINAL_TURN_STATUSES)),
                    )
                )
                .scalars()
                .all()
            )
            for rt in rem_turns:
                rt.status = "cancelled"
                rt.completed_at = now
                rt.updated_at = now
            db.flush()
            _recompute_case_and_run_completion(db, run=run, ce=ce)
            append_run_event(
                db,
                run_id=run.id,
                event_type="turn_cancelled",
                payload={
                    "turn_execution_id": te.id,
                    "case_execution_id": ce.id,
                    "reason": "cancelled_before_send",
                },
                run_locked=run,
            )
        else:
            # Preserve retry_wait if this turn had prior transient attempts; else queued
            prior_att = db.execute(
                select(TurnAttempt)
                .where(TurnAttempt.turn_execution_id == te.id)
                .order_by(TurnAttempt.attempt_no.desc())
                .limit(1)
            ).scalar_one_or_none()
            te.status = (
                "retry_wait"
                if (
                    prior_att is not None and prior_att.outcome in {"transient_error", "lease_lost"}
                )
                else "queued"
            )
            te.updated_at = now
        db.commit()
        raise LifecycleAdmissionBlockedError(
            f"Run transitioned to '{run.status}' before target invocation; released lease cleanly."
        )

    te.status = "running"
    te.updated_at = now
    db.commit()


def heartbeat_turn_lease(
    db: Session,
    *,
    turn_execution_id: str,
    worker_id: str,
    lease_epoch: int,
    lease_duration_sec: int = DEFAULT_LEASE_DURATION_SEC,
    now_override: datetime | None = None,
) -> bool:
    """Extend lease only if worker holds active unexpired monotonic epoch post-lock (H02, L02)."""
    te = _lock_row(db, TurnExecution, TurnExecution.id, turn_execution_id)
    now = now_override or _utcnow()
    if te is None:
        return False
    exp = _as_utc(te.lease_expires_at)
    if (
        te.lease_owner != worker_id
        or int(te.lease_epoch) != lease_epoch
        or te.status not in {"leased", "running"}
        or exp is None
        or now >= exp
    ):
        return False
    te.lease_expires_at = now + timedelta(seconds=lease_duration_sec)
    te.updated_at = now
    db.commit()
    return True


def admit_fixture_hook(
    db: Session,
    *,
    lease: ClaimedTurnLease,
    phase: Literal["setup", "teardown"],
    now_override: datetime | None = None,
) -> tuple[bool, str | None]:
    """Fence and admit fixture budget/request reservation BEFORE running hook (H05, H-AC10)."""
    run = _lock_row(db, Run, Run.id, lease.run_id)
    ledger = _lock_row(db, RunBudgetLedger, RunBudgetLedger.run_id, lease.run_id)
    ce = _lock_row(db, CaseExecution, CaseExecution.id, lease.case_execution_id)
    te = _lock_row(db, TurnExecution, TurnExecution.id, lease.turn_execution_id)
    now = now_override or _utcnow()
    if run is None or ledger is None or ce is None or te is None:
        return False, "FIXTURE_ENTITIES_MISSING"
    if ce.fixture_status in {"not_required", "manual_required", "manual_acknowledged"}:
        return False, "FIXTURE_MANUAL_ONLY"
    if phase == "setup" and ce.fixture_status != "setup_pending":
        return False, "FIXTURE_SETUP_NOT_PENDING"
    tc = db.get(TestCase, ce.test_case_id)
    fx = db.get(Fixture, tc.fixture_id) if (tc is not None and tc.fixture_id) else None
    target_snap = json.loads(run.config_snapshot_json or "{}").get("target_version") or {}
    caps = AdapterCapabilities.model_validate(target_snap.get("capabilities") or {})
    fx_cls, _fx_reason = _classify_fixture_admission(fx, caps)
    if fx_cls != "setup_pending":
        return False, "FIXTURE_MANUAL_ONLY"
    if phase == "setup":
        exp = _as_utc(te.lease_expires_at)
        if (
            te.lease_owner != lease.worker_id
            or int(te.lease_epoch) != lease.lease_epoch
            or te.status != "running"
            or exp is None
            or now >= exp
        ):
            return False, "FIXTURE_STALE_LEASE_FENCE"
    if ledger.reserved_requests >= ledger.max_requests:
        return False, "FIXTURE_BUDGET_CAP_EXCEEDED"
    ledger.reserved_requests += 1
    ledger.updated_at = now
    db.commit()
    return True, None


def record_fixture_hook_outcome(
    db: Session,
    *,
    run_id: str,
    case_execution_id: str,
    phase: Literal["setup", "teardown"],
    ok: bool,
    error_code: str | None = None,
) -> str:
    """Persist truthful fixture setup/teardown outcome & reconcile request ledger (H05)."""
    run = _lock_row(db, Run, Run.id, run_id)
    ledger = _lock_row(db, RunBudgetLedger, RunBudgetLedger.run_id, run_id)
    ce = _lock_row(db, CaseExecution, CaseExecution.id, case_execution_id)
    if run is None or ledger is None or ce is None:
        return "not_required"
    now = _utcnow()
    ledger.completed_requests += 1
    ledger.updated_at = now
    if phase == "setup":
        ce.fixture_status = "setup_ok" if ok else "setup_failed"
    else:
        ce.fixture_status = "teardown_ok" if ok else "teardown_failed"
    ce.updated_at = now
    append_run_event(
        db,
        run_id=run.id,
        event_type=f"fixture_{phase}_{'ok' if ok else 'failed'}",
        payload={
            "case_execution_id": ce.id,
            "fixture_status": ce.fixture_status,
            "error_code": error_code,
        },
        run_locked=run,
    )
    db.commit()
    return ce.fixture_status


def record_fixture_hook_skipped(
    db: Session,
    *,
    run_id: str,
    case_execution_id: str,
    phase: Literal["setup", "teardown"],
    reason_code: str,
    uncertain: bool = False,
) -> str:
    """Persist durable skipped/uncertain fixture status & event — never silently skip (M03)."""
    run = _lock_row(db, Run, Run.id, run_id)
    ce = _lock_row(db, CaseExecution, CaseExecution.id, case_execution_id)
    if run is None or ce is None:
        return "not_required"
    if ce.fixture_status in {"manual_required", "manual_acknowledged"}:
        return ce.fixture_status
    now = _utcnow()
    if uncertain:
        ce.fixture_status = "fixture_uncertain"
        ev_type = f"fixture_{phase}_uncertain"
    else:
        ce.fixture_status = "setup_skipped" if phase == "setup" else "teardown_skipped"
        ev_type = f"fixture_{phase}_skipped"
    ce.updated_at = now
    append_run_event(
        db,
        run_id=run.id,
        event_type=ev_type,
        payload={
            "case_execution_id": ce.id,
            "fixture_status": ce.fixture_status,
            "error_code": reason_code,
        },
        run_locked=run,
    )
    db.commit()
    return ce.fixture_status


def _block_turn_and_dependents(
    db: Session,
    *,
    run: Run,
    ce: CaseExecution,
    te: TurnExecution,
    reason_code: str,
    reason_msg: str,
) -> None:
    now = _utcnow()
    if te.status not in TERMINAL_TURN_STATUSES:
        te.status = "blocked"
        te.error_code = reason_code
        te.blocked_reason = reason_msg
        te.completed_at = now
        te.updated_at = now
        run.blocked_turns += 1

    later_turns = (
        db.execute(
            select(TurnExecution).where(
                TurnExecution.case_execution_id == ce.id,
                TurnExecution.turn_index > te.turn_index,
                TurnExecution.status.notin_(list(TERMINAL_TURN_STATUSES)),
            )
        )
        .scalars()
        .all()
    )
    for lt in later_turns:
        lt.status = "blocked"
        lt.error_code = "DEPENDENT_PRIOR_TURN_FAILED"
        lt.blocked_reason = f"Blocked because turn {te.turn_index} ended with {reason_code}."
        lt.completed_at = now
        lt.updated_at = now
        run.blocked_turns += 1

    _recompute_case_and_run_completion(db, run=run, ce=ce)


def _recompute_case_and_run_completion(
    db: Session,
    *,
    run: Run,
    ce: CaseExecution,
) -> None:
    now = _utcnow()
    turns = (
        db.execute(select(TurnExecution).where(TurnExecution.case_execution_id == ce.id))
        .scalars()
        .all()
    )
    expected_turn_ids = set(
        db.execute(select(TestTurn.id).where(TestTurn.test_case_id == ce.test_case_id))
        .scalars()
        .all()
    )
    actual_turn_ids = {t.test_turn_id for t in turns}
    all_expected_turns_present = (
        bool(turns)
        and bool(expected_turn_ids)
        and expected_turn_ids.issubset(actual_turn_ids)
    )
    if all_expected_turns_present and all(t.status in TERMINAL_TURN_STATUSES for t in turns):
        statuses = {t.status for t in turns}
        if "uncertain" in statuses:
            ce.status = "uncertain"
        elif "error" in statuses:
            ce.status = "error"
        elif "blocked" in statuses:
            ce.status = "blocked"
        elif "cancelled" in statuses:
            ce.status = "cancelled"
        else:
            ce.status = "completed"
        ce.completed_at = ce.completed_at or now
        ce.updated_at = now
        db.flush()
    elif ce.status == "completed":
        ce.status = "running"
        ce.completed_at = None
        ce.updated_at = now
        db.flush()

    _recompute_run_counters(db, run)

    # Check if all cases in the run are terminal (and revert premature run completion if not)
    if run.total_cases > 0:
        remaining = int(
            db.execute(
                select(func.count())
                .select_from(CaseExecution)
                .where(
                    CaseExecution.run_id == run.id,
                    CaseExecution.status.notin_(list(TERMINAL_CASE_STATUSES)),
                )
            ).scalar_one()
        )
        terminal_turn_total = (
            run.completed_turns
            + run.error_turns
            + run.blocked_turns
            + run.uncertain_turns
            + run.cancelled_turns
        )
        all_run_turns_terminal = run.total_turns == 0 or terminal_turn_total >= run.total_turns
        if (remaining > 0 or not all_run_turns_terminal) and run.status in (
            "completed",
            "completed_with_errors",
        ):
            run.status = "running"
            run.completed_at = None
            run.updated_at = now
        elif (
            run.status not in TERMINAL_RUN_STATUSES
            and remaining == 0
            and all_run_turns_terminal
        ):
            has_issues = (
                run.error_turns > 0
                or run.blocked_turns > 0
                or run.uncertain_turns > 0
                or run.cancelled_turns > 0
            )
            run.status = "completed_with_errors" if has_issues else "completed"
            run.completed_at = now
            run.updated_at = now
            append_run_event(
                db,
                run_id=run.id,
                event_type="run_finished",
                payload={
                    "run_id": run.id,
                    "status": run.status,
                    "completed_cases": run.completed_cases,
                    "completed_turns": run.completed_turns,
                    "error_turns": run.error_turns,
                    "blocked_turns": run.blocked_turns,
                    "uncertain_turns": run.uncertain_turns,
                },
                run_locked=run,
            )


def commit_turn_outcome(
    db: Session,
    *,
    artifact_store: LocalFilesystemArtifactStore,
    lease: ClaimedTurnLease,
    outcome: Literal[
        "completed",
        "retry_wait",
        "error",
        "uncertain",
        "blocked",
        "cancelled",
    ],
    attempt_outcome: Literal[
        "completed",
        "transient_error",
        "fatal_error",
        "timeout_unknown",
        "lease_lost",
        "blocked",
        "cancelled",
    ],
    request_correlation_id: str,
    raw_request_bytes: bytes,
    raw_response_bytes: bytes,
    response_text: str | None,
    parse_status: str,
    http_status: int | None,
    latency_ms: float | None,
    usage_metadata: dict[str, Any] | None,
    error_code: str | None,
    error_message: str | None,
    started_at: datetime,
    finished_at: datetime,
    session_continuity_status: str | None = None,
    trace_ref_id: str | None = None,
    trace_status: str | None = None,
    now_override: datetime | None = None,
) -> dict[str, Any]:
    """Atomically verify unexpired lease fence post-lock and commit turn & event (H02/H03)."""
    run = _lock_row(db, Run, Run.id, lease.run_id)
    if run is None:
        raise StaleLeaseFenceError("Run no longer exists.")
    ledger = _lock_row(db, RunBudgetLedger, RunBudgetLedger.run_id, run.id)
    ce = _lock_row(db, CaseExecution, CaseExecution.id, lease.case_execution_id)
    te = _lock_row(db, TurnExecution, TurnExecution.id, lease.turn_execution_id)
    # Evaluate current time STRICTLY AFTER acquiring all row locks (H02, H-AC04)
    now = now_override or _utcnow()
    if ledger is None or ce is None or te is None:
        raise StaleLeaseFenceError("Execution entities missing.")

    # MONOTONIC LEASE FENCING + POST-LOCK EXPIRY CHECK EVEN BEFORE SWEEP (L02, H02)
    exp = _as_utc(te.lease_expires_at)
    if (
        te.lease_owner != lease.worker_id
        or int(te.lease_epoch) != lease.lease_epoch
        or te.status not in {"leased", "running"}
        or exp is None
        or now >= exp
    ):
        raise StaleLeaseFenceError(
            f"Stale or expired lease rejected for turn {te.id}: worker={lease.worker_id} "
            f"epoch={lease.lease_epoch} vs current owner={te.lease_owner} epoch={te.lease_epoch}"
        )

    # Prevent orphan retry_wait under a cancelled run (H03, H-AC06)!
    if run.status == "cancelled" and outcome == "retry_wait":
        outcome = "cancelled"

    req_art = _store_artifact(
        db,
        artifact_store,
        project_id=run.project_id,
        run_id=run.id,
        created_by=run.created_by,
        data=raw_request_bytes,
        content_type="application/json",
    )
    resp_art: ArtifactRef | None = None
    if raw_response_bytes:
        resp_art = _store_artifact(
            db,
            artifact_store,
            project_id=run.project_id,
            run_id=run.id,
            created_by=run.created_by,
            data=raw_response_bytes,
            content_type="application/json" if parse_status == "ok" else "text/plain",
        )

    actual_cost = lease.unit_cost_usd if lease.cost_classification != "unknown" else None

    attempt = TurnAttempt(
        turn_execution_id=te.id,
        attempt_no=lease.attempt_no,
        lease_epoch=lease.lease_epoch,
        worker_id=lease.worker_id,
        request_correlation_id=request_correlation_id,
        target_version_id=lease.target_version_id,
        session_id=lease.session_id,
        outcome=attempt_outcome,
        http_status=http_status,
        latency_ms=latency_ms,
        response_size_bytes=len(raw_response_bytes),
        parse_status=parse_status,
        raw_request_artifact_id=req_art.id,
        raw_response_artifact_id=resp_art.id if resp_art else None,
        usage_metadata_json=json.dumps(usage_metadata) if usage_metadata is not None else None,
        cost_usd=actual_cost,
        error_code=error_code,
        error_message=error_message,
        started_at=started_at,
        finished_at=finished_at,
    )
    db.add(attempt)

    # Reconcile concurrency & budget ledger atomically
    ledger.active_concurrency = max(0, int(ledger.active_concurrency) - 1)
    ledger.completed_requests += 1
    if lease.unit_cost_usd is not None:
        ledger.reserved_execution_usd = max(
            Decimal("0"), ledger.reserved_execution_usd - lease.unit_cost_usd
        )
        if outcome == "uncertain":
            ledger.uncertain_reserved_usd += lease.unit_cost_usd
        else:
            ledger.actual_execution_usd += lease.unit_cost_usd
    if lease.cost_classification == "unknown":
        ledger.unknown_cost_requests_count += 1
    ledger.updated_at = finished_at

    # Update TurnExecution
    te.status = outcome
    te.lease_owner = None
    te.lease_expires_at = None
    te.raw_request_artifact_id = req_art.id
    if resp_art is not None:
        te.raw_response_artifact_id = resp_art.id
    te.response_preview = redact_preview_text(response_text)
    te.parse_status = parse_status
    te.http_status = http_status
    te.latency_ms = latency_ms
    te.response_size_bytes = len(raw_response_bytes)
    te.usage_metadata_json = json.dumps(usage_metadata) if usage_metadata is not None else None
    te.cost_usd = actual_cost
    te.error_code = error_code
    te.error_message = error_message
    if session_continuity_status is not None:
        te.session_continuity_status = session_continuity_status
    if trace_ref_id is not None:
        te.trace_ref_id = trace_ref_id
    if trace_status is not None:
        te.trace_status = trace_status
    te.updated_at = finished_at

    next_turn_enqueued: str | None = None
    if outcome == "retry_wait":
        if run.status == "running":
            enqueue_outbox_turn(
                db,
                run_id=run.id,
                turn_execution_id=te.id,
                dedupe_suffix=f"retry_{lease.attempt_no}",
            )
    else:
        te.completed_at = finished_at
        if outcome == "completed":
            run.completed_turns += 1
            # Enqueue next sequential turn in the same transaction if run is still running
            next_turn = db.execute(
                select(TurnExecution).where(
                    TurnExecution.case_execution_id == ce.id,
                    TurnExecution.turn_index == te.turn_index + 1,
                )
            ).scalar_one_or_none()
            if next_turn is not None and next_turn.status == "pending":
                if run.status == "running":
                    next_turn.status = "queued"
                    next_turn.updated_at = finished_at
                    enqueue_outbox_turn(
                        db,
                        run_id=run.id,
                        turn_execution_id=next_turn.id,
                        dedupe_suffix=f"seq_after_t{te.turn_index}",
                    )
                    next_turn_enqueued = next_turn.id

            # Phase 4.2: enqueue async trace collection when trace connector is configured
            run_snap_for_trace = json.loads(run.config_snapshot_json or "{}")
            trace_cfg_node = (
                run_snap_for_trace.get("trace_config")
                if isinstance(run_snap_for_trace, dict)
                else None
            )
            if isinstance(trace_cfg_node, dict) and trace_cfg_node.get("enabled"):
                from vieval_backend.trace_service import (
                    enqueue_outbox_trace_collection,
                    init_trace_poll_state,
                )

                conn_node = trace_cfg_node.get("connector") or {}
                prof_node = trace_cfg_node.get("extraction_profile")
                conn_cfg_dict = conn_node.get("config") if isinstance(conn_node, dict) else {}
                max_polls = (
                    int(conn_cfg_dict.get("max_poll_attempts", 3))
                    if isinstance(conn_cfg_dict, dict)
                    else 3
                )
                pstate = init_trace_poll_state(
                    te,
                    max_poll_attempts=max_polls,
                    frozen_connector_snapshot=(
                        dict(conn_node) if isinstance(conn_node, dict) and conn_node else None
                    ),
                    frozen_profile_snapshot=(
                        dict(prof_node) if isinstance(prof_node, dict) else None
                    ),
                )
                te.trace_status = "pending"
                enqueue_outbox_trace_collection(
                    db,
                    run_id=run.id,
                    turn_execution_id=te.id,
                    dedupe_suffix=f"after_commit_a{lease.attempt_no}_e{pstate['trace_job_epoch']}",
                    poll_attempt=1,
                    trace_job_epoch=int(pstate["trace_job_epoch"]),
                )
        elif outcome == "error":
            run.error_turns += 1
            _block_turn_and_dependents(
                db,
                run=run,
                ce=ce,
                te=te,
                reason_code=error_code or "EXECUTION_ERROR",
                reason_msg=error_message or "Execution failed.",
            )
        elif outcome == "uncertain":
            run.uncertain_turns += 1
            _block_turn_and_dependents(
                db,
                run=run,
                ce=ce,
                te=te,
                reason_code=error_code or "SIDE_EFFECT_OUTCOME_UNCERTAIN",
                reason_msg=error_message or "In-flight side-effect outcome uncertain.",
            )
        elif outcome == "blocked":
            run.blocked_turns += 1
            _block_turn_and_dependents(
                db,
                run=run,
                ce=ce,
                te=te,
                reason_code=error_code or "TURN_BLOCKED",
                reason_msg=error_message or "Turn blocked.",
            )
        elif outcome == "cancelled":
            run.cancelled_turns += 1

        # If run was cancelled while this turn was in flight, ensure no pending turns remain on ce
        db.flush()
        if run.status == "cancelled":
            rem_turns = (
                db.execute(
                    select(TurnExecution).where(
                        TurnExecution.case_execution_id == ce.id,
                        TurnExecution.id != te.id,
                        TurnExecution.status.notin_(list(TERMINAL_TURN_STATUSES)),
                    )
                )
                .scalars()
                .all()
            )
            for rt in rem_turns:
                rt.status = "cancelled"
                rt.completed_at = finished_at
                rt.updated_at = finished_at
            db.flush()

        _recompute_case_and_run_completion(db, run=run, ce=ce)

    ev = append_run_event(
        db,
        run_id=run.id,
        event_type=f"turn_{outcome}",
        payload={
            "turn_execution_id": te.id,
            "case_execution_id": ce.id,
            "turn_index": te.turn_index,
            "attempt_no": lease.attempt_no,
            "lease_epoch": lease.lease_epoch,
            "status": te.status,
            "http_status": http_status,
            "latency_ms": latency_ms,
            "parse_status": parse_status,
            "error_code": error_code,
            "next_turn_enqueued": next_turn_enqueued,
            "run_status": run.status,
            "completed_turns": run.completed_turns,
            "total_turns": run.total_turns,
        },
        run_locked=run,
    )
    db.commit()
    return {
        "turn_status": te.status,
        "run_status": run.status,
        "event_seq": ev.run_event_seq,
        "next_turn_enqueued": next_turn_enqueued,
    }


def sweep_stale_leases(
    db: Session,
    *,
    run_id: str | None = None,
    now_override: datetime | None = None,
) -> dict[str, int]:
    """Recover expired leases safely: retry if pre-send/safe, else mark UNCERTAIN (L02, ST10-11)."""
    now = now_override or _utcnow()
    stmt = select(TurnExecution).where(
        TurnExecution.status.in_(["leased", "running"]),
        TurnExecution.lease_expires_at.is_not(None),
        TurnExecution.lease_expires_at < now,
    )
    if run_id is not None:
        stmt = stmt.where(TurnExecution.run_id == run_id)
    expired = db.execute(stmt).scalars().all()

    recovered = 0
    marked_uncertain = 0
    for te_probe in expired:
        run = _lock_row(db, Run, Run.id, te_probe.run_id)
        if run is None:
            continue
        ledger = _lock_row(db, RunBudgetLedger, RunBudgetLedger.run_id, run.id)
        ce = _lock_row(db, CaseExecution, CaseExecution.id, te_probe.case_execution_id)
        te = _lock_row(db, TurnExecution, TurnExecution.id, te_probe.id)
        if ledger is None or ce is None or te is None:
            continue
        exp_ts = _as_utc(te.lease_expires_at)
        if te.status not in {"leased", "running"} or exp_ts is None or exp_ts >= now:
            continue

        snap = json.loads(run.config_snapshot_json or "{}")
        caps_dict = (snap.get("target_version") or {}).get("capabilities") or {}
        caps = AdapterCapabilities.model_validate(caps_dict)
        unit_cost_raw = snap.get("unit_cost_usd")
        unit_cost = Decimal(str(unit_cost_raw)) if unit_cost_raw is not None else None

        was_in_flight = te.status == "running"
        ledger.active_concurrency = max(0, int(ledger.active_concurrency) - 1)
        if not was_in_flight:
            # Crashed in `leased` before send: release unused request & attempt slot (M01)
            ledger.reserved_requests = max(0, int(ledger.reserved_requests) - 1)
            te.attempt_count = max(0, int(te.attempt_count) - 1)
        else:
            # Crashed in `running`: request reservation was consumed
            ledger.completed_requests += 1
        if unit_cost is not None:
            ledger.reserved_execution_usd = max(
                Decimal("0"), ledger.reserved_execution_usd - unit_cost
            )
        ledger.updated_at = now

        # Increment lease_epoch to permanently fence out the stale worker!
        te.lease_epoch = int(te.lease_epoch) + 1
        te.lease_owner = None
        te.lease_expires_at = None
        te.stale_job_flag = True
        te.updated_at = now

        if was_in_flight and caps.has_business_side_effects and not caps.supports_idempotency_key:
            te.status = "uncertain"
            te.error_code = "STALE_LEASE_SIDE_EFFECT_UNCERTAIN"
            te.error_message = (
                "Worker lease expired while request was in flight on a side-effect target "
                "without idempotency support; auto-replay blocked."
            )
            te.completed_at = now
            run.uncertain_turns += 1
            if unit_cost is not None:
                ledger.uncertain_reserved_usd += unit_cost
            _block_turn_and_dependents(
                db,
                run=run,
                ce=ce,
                te=te,
                reason_code="STALE_LEASE_SIDE_EFFECT_UNCERTAIN",
                reason_msg=te.error_message,
            )
            append_run_event(
                db,
                run_id=run.id,
                event_type="turn_uncertain",
                payload={
                    "turn_execution_id": te.id,
                    "new_lease_epoch": te.lease_epoch,
                    "reason": "stale_lease_in_flight_side_effect",
                },
                run_locked=run,
            )
            marked_uncertain += 1
        elif run.status == "cancelled":
            te.status = "cancelled"
            te.completed_at = now
            rem_turns = (
                db.execute(
                    select(TurnExecution).where(
                        TurnExecution.case_execution_id == ce.id,
                        TurnExecution.status.notin_(list(TERMINAL_TURN_STATUSES)),
                    )
                )
                .scalars()
                .all()
            )
            for rt in rem_turns:
                rt.status = "cancelled"
                rt.completed_at = now
                rt.updated_at = now
            db.flush()
            _recompute_case_and_run_completion(db, run=run, ce=ce)
            append_run_event(
                db,
                run_id=run.id,
                event_type="turn_cancelled",
                payload={
                    "turn_execution_id": te.id,
                    "new_lease_epoch": te.lease_epoch,
                    "reason": "stale_lease_on_cancelled_run",
                },
                run_locked=run,
            )
            recovered += 1
        elif te.attempt_count >= run.max_safe_retries + 1:
            # Enforce bounded retry limit on recovery (R03, IA410-03)
            te.status = "error"
            te.error_code = "STALE_LEASE_RETRIES_EXHAUSTED"
            te.error_message = (
                f"Worker lease expired after {te.attempt_count} attempts "
                f"(max_safe_retries={run.max_safe_retries} exhausted)."
            )
            te.completed_at = now
            run.error_turns += 1
            _block_turn_and_dependents(
                db,
                run=run,
                ce=ce,
                te=te,
                reason_code="STALE_LEASE_RETRIES_EXHAUSTED",
                reason_msg=te.error_message,
            )
            append_run_event(
                db,
                run_id=run.id,
                event_type="turn_error",
                payload={
                    "turn_execution_id": te.id,
                    "new_lease_epoch": te.lease_epoch,
                    "reason": "stale_lease_retries_exhausted",
                },
                run_locked=run,
            )
        else:
            # Preserve retry_wait if prior transient_error exists; else re-queue immediately
            has_transient = (
                db.execute(
                    select(TurnAttempt.id)
                    .where(
                        TurnAttempt.turn_execution_id == te.id,
                        TurnAttempt.outcome == "transient_error",
                    )
                    .limit(1)
                ).scalar_one_or_none()
                is not None
            )
            te.status = "retry_wait" if (not was_in_flight and has_transient) else "queued"
            if run.status == "running":
                enqueue_outbox_turn(
                    db,
                    run_id=run.id,
                    turn_execution_id=te.id,
                    dedupe_suffix=f"stale_recover_ep{te.lease_epoch}",
                )
            append_run_event(
                db,
                run_id=run.id,
                event_type="turn_lease_recovered",
                payload={
                    "turn_execution_id": te.id,
                    "new_lease_epoch": te.lease_epoch,
                    "was_in_flight": was_in_flight,
                },
                run_locked=run,
            )
            recovered += 1
        db.commit()

    return {"recovered": recovered, "marked_uncertain": marked_uncertain}


def reconcile_durable_execution(
    db: Session,
    *,
    dispatch_fn: Callable[[str, dict[str, Any]], None],
    run_id: str | None = None,
    stale_queued_after_sec: float = 2.0,
) -> dict[str, int]:
    """Periodic durable dispatcher & broker-loss reconciler from PostgreSQL (R01, IA410-01).

    Sweeps expired leases, detects queued/retry_wait turns whose broker message may have been
    lost (e.g. Redis restart/flush) or held back by saturation, enqueues durable OutboxEvents,
    and relays unpublished outbox rows to Dramatiq.
    """
    sweep = sweep_stale_leases(db, run_id=run_id)
    now = _utcnow()

    run_stmt = select(Run).where(Run.status == "running")
    if run_id is not None:
        run_stmt = run_stmt.where(Run.id == run_id)
    active_runs = db.execute(run_stmt).scalars().all()

    reconciled_turns = 0
    for r in active_runs:
        ledger = db.get(RunBudgetLedger, r.id)
        active_conc = int(ledger.active_concurrency) if ledger is not None else 0
        max_conc = int(ledger.max_concurrency) if ledger is not None else 5

        if stale_queued_after_sec > 0.0:
            # If unpublished outbox rows already exist for this run, relay them first
            has_unpublished = (
                db.execute(
                    select(OutboxEvent.id)
                    .where(OutboxEvent.run_id == r.id, OutboxEvent.published_at.is_(None))
                    .limit(1)
                ).scalar_one_or_none()
                is not None
            )
            if has_unpublished:
                continue

            if active_conc > 0:
                # Workers are actively processing this run; avoid queue amplification by only
                # re-enqueuing if a slot is idle and turns have been untouched for a long cooldown.
                if active_conc >= max_conc:
                    continue
                eff_stale_sec = max(stale_queued_after_sec * 15.0, 30.0)
                limit_n = max(1, max_conc - active_conc)
            else:
                # No active workers on this running run (e.g. Redis FLUSHALL / broker loss)
                eff_stale_sec = stale_queued_after_sec
                limit_n = max(max_conc * 2, 20)
        else:
            eff_stale_sec = 0.0
            limit_n = 200

        run_cutoff = now - timedelta(seconds=eff_stale_sec)
        bucket = int(now.timestamp() // max(1, int(eff_stale_sec)))
        waiting = (
            db.execute(
                select(TurnExecution)
                .where(
                    TurnExecution.run_id == r.id,
                    TurnExecution.status.in_(["queued", "retry_wait"]),
                    TurnExecution.updated_at <= run_cutoff,
                )
                .order_by(TurnExecution.turn_index.asc(), TurnExecution.id.asc())
                .limit(limit_n)
            )
            .scalars()
            .all()
        )
        for te in waiting:
            if te.turn_index > 1:
                prev = db.execute(
                    select(TurnExecution).where(
                        TurnExecution.case_execution_id == te.case_execution_id,
                        TurnExecution.turn_index == te.turn_index - 1,
                    )
                ).scalar_one_or_none()
                if prev is None or prev.status != "completed":
                    continue
            enqueue_outbox_turn(
                db,
                run_id=r.id,
                turn_execution_id=te.id,
                dedupe_suffix=f"reconcile_b{bucket}",
            )
            reconciled_turns += 1
        if reconciled_turns > 0:
            db.commit()

    # Reconcile pending/polling trace jobs preserving durable poll state & overrides (F04)
    trace_stale_sec = max(stale_queued_after_sec, 0.0)
    trace_cutoff = now - timedelta(seconds=trace_stale_sec)
    trace_bucket = int(now.timestamp() // max(1, int(max(trace_stale_sec, 1.0))))
    trace_stmt = select(TurnExecution.id).where(
        TurnExecution.status == "completed",
        TurnExecution.trace_status.in_(["pending", "polling"]),
        TurnExecution.updated_at <= trace_cutoff,
    )
    if run_id is not None:
        trace_stmt = trace_stmt.where(TurnExecution.run_id == run_id)
    pending_trace_ids = list(db.execute(trace_stmt.limit(200)).scalars().all())
    reconciled_traces = 0
    if pending_trace_ids:
        from vieval_backend.trace_service import (
            enqueue_outbox_trace_collection,
            finalize_trace_poll_state,
            get_trace_poll_state,
        )

        for pt_id in sorted(pending_trace_ids):
            pt = _lock_row(db, TurnExecution, TurnExecution.id, pt_id)
            if pt is None or pt.trace_status not in {"pending", "polling"}:
                continue
            pstate = get_trace_poll_state(pt)
            if bool(pstate.get("terminal", False)):
                continue
            attempts_used = int(pstate.get("attempts_used") or 0)
            max_polls = int(pstate.get("max_poll_attempts") or 3)
            epoch = int(pstate.get("trace_job_epoch") or 1)
            conn_ov = pstate.get("connector_override_id")
            prof_ov = pstate.get("profile_override_id")
            if attempts_used >= max_polls:
                # Bounded retry budget already exhausted -> do NOT reset to 1; mark missing!
                pt.trace_status = "missing"
                finalize_trace_poll_state(pt, attempts_used=attempts_used)
                continue
            enqueue_outbox_trace_collection(
                db,
                run_id=pt.run_id,
                turn_execution_id=pt.id,
                dedupe_suffix=f"reconcile_trace_e{epoch}_a{attempts_used + 1}_b{trace_bucket}",
                poll_attempt=attempts_used + 1,
                trace_job_epoch=epoch,
                connector_override_id=str(conn_ov) if conn_ov else None,
                profile_override_id=str(prof_ov) if prof_ov else None,
            )
            reconciled_traces += 1
        db.commit()

    pub, fail = relay_outbox_events(db, dispatch_fn=dispatch_fn, run_id=run_id, batch_size=500)
    return {
        **sweep,
        "reconciled_turns": reconciled_turns,
        "reconciled_traces": reconciled_traces,
        "outbox_published": pub,
        "outbox_failed": fail,
    }


# --- Offline Response Import (R22, P41-AC28) ---


def preview_offline_import(
    db: Session,
    *,
    project_id: str,
    dataset_version_id: str,
    filename: str,
    file_format: Literal["json", "jsonl", "csv", "xlsx"],
    content_b64: str,
    mapping: OfflineImportMapping,
) -> dict[str, Any]:
    """Validate offline response file against published DatasetVersion with zero target calls."""
    from vieval_backend.models import Dataset

    dv = db.get(DatasetVersion, dataset_version_id)
    if dv is None:
        raise AppError(
            status_code=404, code="DATASET_VERSION_NOT_FOUND", message="Dataset version not found."
        )
    ds = db.get(Dataset, dv.dataset_id)
    if ds is None or ds.project_id != project_id:
        raise AppError(
            status_code=404,
            code="DATASET_VERSION_NOT_FOUND",
            message="Dataset version does not belong to this project.",
        )
    if dv.status != "published" or not dv.is_immutable:
        raise AppError(
            status_code=400,
            code="DATASET_VERSION_NOT_PUBLISHED",
            message="Offline import requires an immutable published DatasetVersion.",
        )

    try:
        file_bytes = base64.b64decode(content_b64, validate=True)
    except Exception as exc:
        raise AppError(
            status_code=400, code="INVALID_BASE64", message="Invalid base64 file content."
        ) from exc

    cases = db.execute(select(TestCase).where(TestCase.dataset_version_id == dv.id)).scalars().all()
    valid_pairs: set[tuple[str, int]] = set()
    for tc in cases:
        turns = db.execute(select(TestTurn).where(TestTurn.test_case_id == tc.id)).scalars().all()
        for trn in turns:
            valid_pairs.add((tc.external_case_key, trn.turn_index))

    parsed = parse_offline_responses(
        file_bytes=file_bytes,
        file_format=file_format,
        mapping=mapping,
        valid_case_turn_keys=valid_pairs,
    )
    blocking_count = sum(1 for i in parsed.issues if i.severity == "blocking")
    return {
        "can_import": blocking_count == 0 and len(parsed.rows) > 0,
        "filename": filename,
        "file_format": file_format,
        "source_sha256": parsed.source_sha256,
        "detected_columns": parsed.detected_columns,
        "matched_rows": len(parsed.rows),
        "blocking_issue_count": blocking_count,
        "issues": [i.model_dump() for i in parsed.issues],
        "sample_rows": [r.model_dump() for r in parsed.rows[:10]],
        "zero_target_calls": True,
    }


def import_offline_run(
    db: Session,
    *,
    artifact_store: LocalFilesystemArtifactStore,
    project_id: str,
    user_id: str,
    name: str,
    dataset_version_id: str,
    filename: str,
    file_format: Literal["json", "jsonl", "csv", "xlsx"],
    content_b64: str,
    mapping: OfflineImportMapping,
    provenance_label: str = "offline_import",
) -> Run:
    """Import offline responses into an immutable Run with true provenance."""
    from vieval_backend.models import Dataset

    dv = db.get(DatasetVersion, dataset_version_id)
    if dv is None:
        raise AppError(
            status_code=404, code="DATASET_VERSION_NOT_FOUND", message="Dataset version not found."
        )
    ds = db.get(Dataset, dv.dataset_id)
    if ds is None or ds.project_id != project_id:
        raise AppError(
            status_code=404,
            code="DATASET_VERSION_NOT_FOUND",
            message="Dataset version does not belong to this project.",
        )
    if dv.status != "published" or not dv.is_immutable:
        raise AppError(
            status_code=400,
            code="DATASET_VERSION_NOT_PUBLISHED",
            message="Offline import requires an immutable published DatasetVersion.",
        )

    try:
        file_bytes = base64.b64decode(content_b64, validate=True)
    except Exception as exc:
        raise AppError(
            status_code=400, code="INVALID_BASE64", message="Invalid base64 file content."
        ) from exc

    cases = db.execute(select(TestCase).where(TestCase.dataset_version_id == dv.id)).scalars().all()
    case_by_key: dict[str, TestCase] = {tc.external_case_key: tc for tc in cases}
    turn_by_pair: dict[tuple[str, int], TestTurn] = {}
    for tc in cases:
        turns = db.execute(select(TestTurn).where(TestTurn.test_case_id == tc.id)).scalars().all()
        for trn in turns:
            turn_by_pair[(tc.external_case_key, trn.turn_index)] = trn

    parsed = parse_offline_responses(
        file_bytes=file_bytes,
        file_format=file_format,
        mapping=mapping,
        valid_case_turn_keys=set(turn_by_pair.keys()),
    )
    blocking = [i for i in parsed.issues if i.severity == "blocking"]
    if blocking or not parsed.rows:
        raise AppError(
            status_code=400,
            code="OFFLINE_IMPORT_BLOCKED",
            message="Offline response import blocked by validation errors.",
            details={"issues": [i.model_dump() for i in blocking[:25]]},
        )

    now = _utcnow()
    run_id = str(uuid.uuid4())
    source_art = _store_artifact(
        db,
        artifact_store,
        project_id=project_id,
        run_id=run_id,
        created_by=user_id,
        data=file_bytes,
        content_type="application/octet-stream",
    )

    provenance = {
        "import_source_type": file_format,
        "filename": filename,
        "imported_file_artifact_id": source_art.id,
        "imported_file_sha256": parsed.source_sha256,
        "field_mapping": mapping.model_dump(),
        "provenance_label": provenance_label,
        "zero_target_calls": True,
    }
    config_snapshot = {
        "schema_version": "p41.1",
        "project_id": project_id,
        "run_mode": "offline",
        "dataset_version_id": dv.id,
        "dataset_content_hash": dv.content_hash,
        "target_version": None,
        "offline_provenance": provenance,
        "judge_enabled": False,
    }
    snapshot_hash = canonical_json_hash(config_snapshot)

    by_case: dict[str, list[Any]] = {}
    for row in parsed.rows:
        by_case.setdefault(row.external_case_key, []).append(row)

    run = Run(
        id=run_id,
        project_id=project_id,
        name=name.strip() or f"Offline Import {now.strftime('%Y-%m-%d %H:%M')}",
        run_mode="offline",
        status="completed",
        dataset_version_id=dv.id,
        target_version_id=None,
        config_snapshot_json=json.dumps(config_snapshot, sort_keys=True, default=str),
        snapshot_hash=snapshot_hash,
        offline_provenance_json=json.dumps(provenance, sort_keys=True, default=str),
        judge_enabled=False,
        concurrency_limit=DEFAULT_CONCURRENCY,
        request_timeout_sec=DEFAULT_REQUEST_TIMEOUT_SEC,
        max_safe_retries=DEFAULT_MAX_SAFE_RETRIES,
        repeats=1,
        total_cases=len(by_case),
        total_turns=len(parsed.rows),
        completed_cases=len(by_case),
        completed_turns=len(parsed.rows),
        started_at=now,
        completed_at=now,
        created_by=user_id,
        created_at=now,
        updated_at=now,
    )
    db.add(run)

    ledger = RunBudgetLedger(
        run_id=run.id,
        cost_classification="synthetic_zero",
        max_requests=0,
        max_concurrency=0,
        updated_at=now,
    )
    db.add(ledger)

    for case_key, rows in sorted(by_case.items()):
        tc = case_by_key[case_key]
        ce_id = str(uuid.uuid4())
        # Never fabricate live session_id for offline import — explicit offline provenance
        ce = CaseExecution(
            id=ce_id,
            run_id=run.id,
            test_case_id=tc.id,
            external_case_key=case_key,
            conversation_key=f"{case_key}#offline",
            repeat_index=1,
            session_id=f"offline_{run.id[:8]}_{ce_id[:8]}",
            reset_policy_applied="offline_imported_not_executed",
            fixture_status="not_required",
            status="completed",
            started_at=now,
            completed_at=now,
            created_at=now,
            updated_at=now,
        )
        db.add(ce)
        for row in sorted(rows, key=lambda r: r.turn_index):
            trn = turn_by_pair[(case_key, row.turn_index)]
            raw_bytes = row.raw_payload.encode("utf-8")
            resp_art = _store_artifact(
                db,
                artifact_store,
                project_id=project_id,
                run_id=run.id,
                created_by=user_id,
                data=raw_bytes,
                content_type="application/json" if row.parse_status == "ok" else "text/plain",
            )
            te = TurnExecution(
                run_id=run.id,
                case_execution_id=ce_id,
                test_turn_id=trn.id,
                turn_index=row.turn_index,
                status="completed",
                idempotency_key=f"offline_{run.id[:8]}_{ce_id[:8]}_t{row.turn_index}",
                request_fingerprint=canonical_json_hash(
                    {"offline_row": row.row_number, "case": case_key}
                ),
                attempt_count=0,
                session_continuity_status="not_applicable",
                resolved_input_json=trn.input_payload_json,
                request_metadata_json="{}",
                response_preview=redact_preview_text(row.response_text),
                parse_status=row.parse_status,
                http_status=row.http_status,
                latency_ms=None,  # Never fabricate latency for offline imports (R22)
                response_size_bytes=len(raw_bytes),
                cost_usd=None,
                cost_classification="synthetic_zero",
                raw_response_artifact_id=resp_art.id,
                trace_ref_id=row.trace_ref_id,
                trace_status="captured_ref" if row.trace_ref_id else "not_configured",
                external_verdict_raw=row.external_verdict_raw,
                external_verdict_provenance=(
                    "imported_external_unknown" if row.external_verdict_raw else None
                ),
                started_at=now,
                completed_at=now,
                created_at=now,
                updated_at=now,
            )
            db.add(te)

    db.flush()
    append_run_event(
        db,
        run_id=run.id,
        event_type="run_offline_imported",
        payload={
            "run_id": run.id,
            "matched_rows": len(parsed.rows),
            "source_sha256": parsed.source_sha256,
        },
        run_locked=run,
    )
    record_audit_event(
        db,
        project_id=project_id,
        actor_user_id=user_id,
        entity_type="run",
        entity_id=run.id,
        action="run_offline_imported",
        summary={"filename": filename, "matched_rows": len(parsed.rows)},
    )
    db.commit()
    db.refresh(run)
    return run
