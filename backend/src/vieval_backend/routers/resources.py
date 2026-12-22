"""Project Management, Templates/Import, Provider Allowlist & Overview APIs (P1.4, P2.2, P2.7)."""

from __future__ import annotations

import hashlib
import json
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from vieval_backend.audit import record_audit_event
from vieval_backend.deps import get_current_auth, get_db, get_owned_project, require_session_csrf
from vieval_backend.errors import AppError
from vieval_backend.models import (
    AuditLog,
    MockJob,
    Project,
    ProjectProviderAllowlist,
    ProviderProfile,
    Target,
    TargetVersion,
    User,
    UserSession,
)
from vieval_backend.schemas import (
    AuditLogResponse,
    MockJobResponse,
    OverviewSummaryResponse,
    ProjectImportPreviewRequest,
    ProjectImportPreviewResponse,
    ProjectProviderAllowlistRequest,
    ProjectProviderAllowlistResponse,
    ProjectUpdateRequest,
    SyntheticProjectCreateRequest,
    SyntheticProjectResponse,
)
from vieval_backend.target_security import (
    validate_safe_target_config,
    validate_scoped_secret_ref,
)
from vieval_core.target_adapters import validate_target_config

router = APIRouter(tags=["projects"])

_DEFAULT_POLICY: dict[str, Any] = {
    "concurrency": 4,
    "timeout_sec": 15,
    "max_retries": 1,
    "judge_enabled_default": False,
}

_DEFAULT_QUALITY_GATE: dict[str, Any] = {
    "require_zero_critical_fail": True,
    "min_pass_rate": None,
    "min_coverage": None,
}


def _serialize_project(db: Session, p: Project) -> SyntheticProjectResponse:
    target_count = (
        db.scalar(
            select(func.count(Target.id)).where(
                Target.project_id == p.id, Target.status != "archived"
            )
        )
        or 0
    )
    allow_count = (
        db.scalar(
            select(func.count(ProjectProviderAllowlist.id)).where(
                ProjectProviderAllowlist.project_id == p.id
            )
        )
        or 0
    )
    return SyntheticProjectResponse(
        id=p.id,
        owner_id=p.owner_id,
        name=p.name,
        slug=p.slug,
        description=p.description,
        status=p.status,
        data_classification=p.data_classification,
        retention_days=p.retention_days,
        default_policy=json.loads(p.default_policy_json or "{}"),
        quality_gate=json.loads(p.quality_gate_json or "{}"),
        target_count=int(target_count),
        allowed_provider_count=int(allow_count),
        created_at=p.created_at,
        updated_at=p.updated_at,
    )


def _seed_template_target(db: Session, *, project: Project, user: User, template_id: str) -> None:
    if template_id == "foodgo_langflow":
        t = Target(
            project_id=project.id,
            name="FoodGo Langflow (Local Template)",
            description="Template cấu hình FoodGo Langflow cục bộ (mock/verified local only).",
            target_type="chatbot",
            adapter_type="langflow",
            environment="test",
            allow_production_run=False,
            created_by=user.id,
        )
        cfg = validate_target_config(
            "langflow",
            {
                "base_url": "http://127.0.0.1:7860",
                "flow_id": "foodgo-local-flow-placeholder",
                "auth_type": "none",
                "input_type": "chat",
                "output_type": "chat",
            },
        )
    elif template_id == "synthetic_json_rest":
        t = Target(
            project_id=project.id,
            name="Synthetic JSON REST Target",
            description="Target REST JSON giả lập độc lập chứng minh khả năng tái sử dụng.",
            target_type="workflow",
            adapter_type="rest",
            environment="test",
            allow_production_run=False,
            created_by=user.id,
        )
        cfg = validate_target_config(
            "rest",
            {
                "endpoint_url": "http://127.0.0.1:8199/v1/synthetic-chat",
                "http_method": "POST",
                "auth_type": "none",
                "response_text_path": "answer",
                "trace_path": "trace",
            },
        )
    else:
        return

    db.add(t)
    db.flush()
    canonical = json.dumps(cfg.model_dump(), sort_keys=True)
    digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    tv = TargetVersion(
        target_id=t.id,
        version_number=1,
        config_json=canonical,
        config_hash=digest,
        capabilities_json=cfg.capabilities.model_dump_json(),
        secret_ref_id=None,
        created_by=user.id,
    )
    db.add(tv)


@router.get("/overview", response_model=OverviewSummaryResponse)
def get_workspace_overview(
    db: Annotated[Session, Depends(get_db)],
    auth: Annotated[tuple[User, UserSession], Depends(get_current_auth)],
) -> OverviewSummaryResponse:
    """Return actual DB overview metrics for the Workspace Overview page (UX04, P2.1)."""
    user, _ = auth
    proj_ids = list(db.scalars(select(Project.id).where(Project.owner_id == user.id)).all())
    active_proj_count = (
        db.scalar(
            select(func.count(Project.id)).where(
                Project.owner_id == user.id, Project.status == "active"
            )
        )
        or 0
    )
    target_count = (
        db.scalar(
            select(func.count(Target.id)).where(
                Target.project_id.in_(proj_ids), Target.status != "archived"
            )
        )
        if proj_ids
        else 0
    ) or 0
    provider_count = (
        db.scalar(select(func.count(ProviderProfile.id)).where(ProviderProfile.owner_id == user.id))
        or 0
    )
    enabled_provider_count = (
        db.scalar(
            select(func.count(ProviderProfile.id)).where(
                ProviderProfile.owner_id == user.id, ProviderProfile.is_enabled.is_(True)
            )
        )
        or 0
    )

    recent_jobs = (
        db.scalars(
            select(MockJob)
            .where(MockJob.project_id.in_(proj_ids))
            .order_by(MockJob.created_at.desc())
            .limit(10)
        ).all()
        if proj_ids
        else []
    )
    recent_audits = db.scalars(
        select(AuditLog)
        .where(AuditLog.actor_user_id == user.id)
        .order_by(AuditLog.created_at.desc())
        .limit(15)
    ).all()

    return OverviewSummaryResponse(
        project_count=len(proj_ids),
        active_project_count=int(active_proj_count),
        target_count=int(target_count),
        provider_count=int(provider_count),
        enabled_provider_count=int(enabled_provider_count),
        recent_mock_jobs=[
            MockJobResponse(
                id=j.id,
                project_id=j.project_id,
                queue_name=j.queue_name,
                status=j.status,
                payload=json.loads(j.payload_json),
                result=json.loads(j.result_json) if j.result_json else None,
                attempt_count=j.attempt_count,
                has_business_side_effects=j.has_business_side_effects,
                error_code=j.error_code,
                created_at=j.created_at,
                updated_at=j.updated_at,
            )
            for j in recent_jobs
        ],
        recent_audit_logs=[
            AuditLogResponse(
                id=a.id,
                actor_user_id=a.actor_user_id,
                project_id=a.project_id,
                entity_type=a.entity_type,
                entity_id=a.entity_id,
                action=a.action,
                correlation_id=a.correlation_id,
                summary=json.loads(a.summary_json or "{}"),
                created_at=a.created_at,
            )
            for a in recent_audits
        ],
    )


@router.get("/audit-logs", response_model=list[AuditLogResponse])
def list_audit_logs(
    db: Annotated[Session, Depends(get_db)],
    auth: Annotated[tuple[User, UserSession], Depends(get_current_auth)],
    project_id: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
) -> list[AuditLogResponse]:
    user, _ = auth
    stmt = select(AuditLog).where(AuditLog.actor_user_id == user.id)
    if project_id:
        get_owned_project(project_id, db, user)
        stmt = stmt.where(AuditLog.project_id == project_id)
    rows = db.scalars(stmt.order_by(AuditLog.created_at.desc()).limit(limit)).all()
    return [
        AuditLogResponse(
            id=a.id,
            actor_user_id=a.actor_user_id,
            project_id=a.project_id,
            entity_type=a.entity_type,
            entity_id=a.entity_id,
            action=a.action,
            correlation_id=a.correlation_id,
            summary=json.loads(a.summary_json or "{}"),
            created_at=a.created_at,
        )
        for a in rows
    ]


@router.get("/projects", response_model=list[SyntheticProjectResponse])
def list_owned_projects(
    db: Annotated[Session, Depends(get_db)],
    auth: Annotated[tuple[User, UserSession], Depends(get_current_auth)],
    include_archived: bool = Query(default=False),
) -> list[SyntheticProjectResponse]:
    user, _ = auth
    stmt = select(Project).where(Project.owner_id == user.id)
    if not include_archived:
        stmt = stmt.where(Project.status != "archived")
    rows = db.scalars(stmt.order_by(Project.created_at.desc())).all()
    return [_serialize_project(db, p) for p in rows]


@router.post("/projects", response_model=SyntheticProjectResponse, status_code=201)
def create_project(
    payload: SyntheticProjectCreateRequest,
    db: Annotated[Session, Depends(get_db)],
    auth: Annotated[tuple[User, UserSession], Depends(require_session_csrf)],
) -> SyntheticProjectResponse:
    user, _ = auth
    existing = db.scalar(select(Project).where(Project.slug == payload.slug))
    if existing is not None:
        raise AppError(
            status_code=409,
            code="PROJECT_SLUG_CONFLICT",
            message="Project slug already exists.",
        )

    policy = dict(_DEFAULT_POLICY)
    if payload.default_policy:
        policy.update(payload.default_policy)
    # Optional Judge must stay OFF by default unless explicitly enabled per run (FIN05)
    policy.setdefault("judge_enabled_default", False)

    qgate = dict(_DEFAULT_QUALITY_GATE)
    if payload.quality_gate:
        qgate.update(payload.quality_gate)

    project = Project(
        owner_id=user.id,
        name=payload.name,
        slug=payload.slug,
        description=payload.description,
        status="active",
        data_classification=payload.data_classification,
        retention_days=payload.retention_days,
        default_policy_json=json.dumps(policy, sort_keys=True),
        quality_gate_json=json.dumps(qgate, sort_keys=True),
    )
    db.add(project)
    db.flush()

    if payload.template_id and payload.template_id != "blank":
        _seed_template_target(db, project=project, user=user, template_id=payload.template_id)

    record_audit_event(
        db,
        actor_user_id=user.id,
        project_id=project.id,
        entity_type="project",
        entity_id=project.id,
        action="created",
        summary={
            "name": project.name,
            "slug": project.slug,
            "template_id": payload.template_id,
            "data_classification": project.data_classification,
        },
    )
    db.commit()
    db.refresh(project)
    return _serialize_project(db, project)


def _validate_import_payload(
    raw: dict[str, Any], db: Session | None = None
) -> tuple[list[str], dict[str, Any] | None]:
    errors: list[str] = []
    # Reject any plaintext secrets in imported config (fail closed, P2-AC07, M04)
    serialized_lower = json.dumps(raw).lower()
    for forbidden_key in ("api_key", "plaintext", "password", "secret_value", "bearer_token"):
        if f'"{forbidden_key}"' in serialized_lower:
            errors.append(
                f"Plaintext secret field '{forbidden_key}' is forbidden in config import."
            )

    name = raw.get("name")
    slug = raw.get("slug")
    if not isinstance(name, str) or not name.strip():
        errors.append("Project 'name' must be a non-empty string.")
    if not isinstance(slug, str) or not slug.strip():
        errors.append("Project 'slug' must be a non-empty string.")

    data_cls = raw.get("data_classification", "internal")
    if data_cls not in {"internal", "restricted", "public_synthetic"}:
        errors.append("Invalid 'data_classification' value.")

    retention = raw.get("retention_days", 90)
    if not isinstance(retention, int) or retention < 1 or retention > 3650:
        errors.append("'retention_days' must be an integer between 1 and 3650.")

    raw_targets = raw.get("targets", [])
    if not isinstance(raw_targets, list):
        errors.append("'targets' must be a list.")
        raw_targets = []

    validated_targets: list[dict[str, Any]] = []
    for idx, t_item in enumerate(raw_targets):
        if not isinstance(t_item, dict):
            errors.append(f"targets[{idx}] must be an object.")
            continue
        t_name = t_item.get("name")
        adapter_type = t_item.get("adapter_type", "rest")
        target_type = t_item.get("target_type", "chatbot")
        env = t_item.get("environment", "test")
        if not isinstance(t_name, str) or not t_name.strip():
            errors.append(f"targets[{idx}].name is required.")
        if adapter_type not in {"rest", "langflow"}:
            errors.append(f"targets[{idx}].adapter_type must be 'rest' or 'langflow'.")
            continue
        if target_type not in {"chatbot", "agent", "rag", "workflow"}:
            errors.append(f"targets[{idx}].target_type is invalid.")
        if env not in {"test", "staging", "production"}:
            errors.append(f"targets[{idx}].environment is invalid.")
        cfg_raw = t_item.get("config")
        if not isinstance(cfg_raw, dict):
            errors.append(f"targets[{idx}].config must be an object.")
            continue
        try:
            validated_cfg = validate_safe_target_config(adapter_type, cfg_raw)
            if db is not None:
                validate_scoped_secret_ref(
                    db,
                    project_id=None,
                    secret_ref_id=validated_cfg.secret_ref_id,
                    auth_type=validated_cfg.auth_type,
                    is_new_project_import=True,
                )
            elif validated_cfg.secret_ref_id or validated_cfg.auth_type != "none":
                errors.append(
                    f"targets[{idx}].config cannot bind cross-project secret_ref_id on import."
                )
                continue
            validated_targets.append(
                {
                    "name": str(t_name).strip(),
                    "description": str(t_item.get("description", "")),
                    "target_type": target_type,
                    "adapter_type": adapter_type,
                    "environment": env,
                    "config": validated_cfg.model_dump(),
                }
            )
        except AppError as exc:
            errors.append(f"targets[{idx}].config invalid: {exc.code}")
        except Exception as exc:
            errors.append(f"targets[{idx}].config invalid: {type(exc).__name__}")

    if errors:
        return errors, None

    return [], {
        "name": str(name).strip(),
        "slug": str(slug).strip(),
        "description": str(raw.get("description", "")),
        "data_classification": data_cls,
        "retention_days": retention,
        "default_policy": raw.get("default_policy") or _DEFAULT_POLICY,
        "quality_gate": raw.get("quality_gate") or _DEFAULT_QUALITY_GATE,
        "targets": validated_targets,
    }


@router.post("/projects/import/preview", response_model=ProjectImportPreviewResponse)
def preview_project_import(
    payload: ProjectImportPreviewRequest,
    db: Annotated[Session, Depends(get_db)],
    auth: Annotated[tuple[User, UserSession], Depends(require_session_csrf)],
) -> ProjectImportPreviewResponse:
    """Validate project JSON config import before commit (UX05, P2.2, P2-AC07, M03/M04)."""
    _ = auth
    errors, normalized = _validate_import_payload(payload.config_json, db=db)
    return ProjectImportPreviewResponse(
        valid=len(errors) == 0,
        errors=errors,
        normalized_project=normalized,
        target_count=len(normalized["targets"]) if normalized else 0,
    )


@router.post("/projects/import/commit", response_model=SyntheticProjectResponse, status_code=201)
def commit_project_import(
    payload: ProjectImportPreviewRequest,
    db: Annotated[Session, Depends(get_db)],
    auth: Annotated[tuple[User, UserSession], Depends(require_session_csrf)],
) -> SyntheticProjectResponse:
    """Create project + initial target versions from validated JSON config atomically."""
    user, _ = auth
    errors, normalized = _validate_import_payload(payload.config_json, db=db)
    if errors or normalized is None:
        raise AppError(
            status_code=400,
            code="PROJECT_IMPORT_INVALID",
            message="Project import JSON failed validation.",
            details={"errors": errors},
        )

    existing = db.scalar(select(Project).where(Project.slug == normalized["slug"]))
    if existing is not None:
        raise AppError(
            status_code=409,
            code="PROJECT_SLUG_CONFLICT",
            message="Project slug already exists.",
        )

    project = Project(
        owner_id=user.id,
        name=normalized["name"],
        slug=normalized["slug"],
        description=normalized["description"],
        status="active",
        data_classification=normalized["data_classification"],
        retention_days=normalized["retention_days"],
        default_policy_json=json.dumps(normalized["default_policy"], sort_keys=True),
        quality_gate_json=json.dumps(normalized["quality_gate"], sort_keys=True),
    )
    db.add(project)
    db.flush()

    for t_def in normalized["targets"]:
        t = Target(
            project_id=project.id,
            name=t_def["name"],
            description=t_def["description"],
            target_type=t_def["target_type"],
            adapter_type=t_def["adapter_type"],
            environment=t_def["environment"],
            allow_production_run=False,
            created_by=user.id,
        )
        db.add(t)
        db.flush()
        canonical = json.dumps(t_def["config"], sort_keys=True)
        digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
        caps = t_def["config"].get("capabilities", {})
        db.add(
            TargetVersion(
                target_id=t.id,
                version_number=1,
                config_json=canonical,
                config_hash=digest,
                capabilities_json=json.dumps(caps, sort_keys=True),
                secret_ref_id=t_def["config"].get("secret_ref_id"),
                created_by=user.id,
            )
        )

    record_audit_event(
        db,
        actor_user_id=user.id,
        project_id=project.id,
        entity_type="project",
        entity_id=project.id,
        action="imported",
        summary={"slug": project.slug, "target_count": len(normalized["targets"])},
    )
    db.commit()
    db.refresh(project)
    return _serialize_project(db, project)


@router.get("/projects/{project_id}", response_model=SyntheticProjectResponse)
def get_project(
    project_id: str,
    db: Annotated[Session, Depends(get_db)],
    auth: Annotated[tuple[User, UserSession], Depends(get_current_auth)],
) -> SyntheticProjectResponse:
    user, _ = auth
    project = get_owned_project(project_id, db, user)
    return _serialize_project(db, project)


@router.patch("/projects/{project_id}", response_model=SyntheticProjectResponse)
def update_project(
    project_id: str,
    payload: ProjectUpdateRequest,
    db: Annotated[Session, Depends(get_db)],
    auth: Annotated[tuple[User, UserSession], Depends(require_session_csrf)],
) -> SyntheticProjectResponse:
    user, _ = auth
    project = get_owned_project(project_id, db, user)
    changed: list[str] = []
    if payload.name is not None:
        project.name = payload.name
        changed.append("name")
    if payload.description is not None:
        project.description = payload.description
        changed.append("description")
    if payload.data_classification is not None:
        project.data_classification = payload.data_classification
        changed.append("data_classification")
    if payload.retention_days is not None:
        project.retention_days = payload.retention_days
        changed.append("retention_days")
    if payload.default_policy is not None:
        project.default_policy_json = json.dumps(payload.default_policy, sort_keys=True)
        changed.append("default_policy")
    if payload.quality_gate is not None:
        project.quality_gate_json = json.dumps(payload.quality_gate, sort_keys=True)
        changed.append("quality_gate")

    record_audit_event(
        db,
        actor_user_id=user.id,
        project_id=project.id,
        entity_type="project",
        entity_id=project.id,
        action="updated",
        summary={"changed_fields": changed},
    )
    db.commit()
    db.refresh(project)
    return _serialize_project(db, project)


@router.post("/projects/{project_id}/archive", response_model=SyntheticProjectResponse)
def archive_project(
    project_id: str,
    db: Annotated[Session, Depends(get_db)],
    auth: Annotated[tuple[User, UserSession], Depends(require_session_csrf)],
) -> SyntheticProjectResponse:
    """Soft-archive project without hard-deleting history (P2.2)."""
    user, _ = auth
    project = get_owned_project(project_id, db, user)
    project.status = "archived"
    record_audit_event(
        db,
        actor_user_id=user.id,
        project_id=project.id,
        entity_type="project",
        entity_id=project.id,
        action="archived",
        summary={"status": "archived"},
    )
    db.commit()
    db.refresh(project)
    return _serialize_project(db, project)


@router.get(
    "/projects/{project_id}/provider-allowlist",
    response_model=list[ProjectProviderAllowlistResponse],
)
def list_project_provider_allowlist(
    project_id: str,
    db: Annotated[Session, Depends(get_db)],
    auth: Annotated[tuple[User, UserSession], Depends(get_current_auth)],
) -> list[ProjectProviderAllowlistResponse]:
    user, _ = auth
    get_owned_project(project_id, db, user)
    rows = db.scalars(
        select(ProjectProviderAllowlist).where(ProjectProviderAllowlist.project_id == project_id)
    ).all()
    out: list[ProjectProviderAllowlistResponse] = []
    for row in rows:
        prov = db.get(ProviderProfile, row.provider_profile_id)
        if prov is None:
            continue
        out.append(
            ProjectProviderAllowlistResponse(
                id=row.id,
                project_id=row.project_id,
                provider_profile_id=row.provider_profile_id,
                provider_name=prov.name,
                provider_type=prov.provider_type,  # type: ignore[arg-type]
                allowed_model_ids=(
                    json.loads(row.allowed_model_ids_json) if row.allowed_model_ids_json else None
                ),
                created_at=row.created_at,
            )
        )
    return out


@router.post(
    "/projects/{project_id}/provider-allowlist",
    response_model=ProjectProviderAllowlistResponse,
    status_code=201,
)
def upsert_project_provider_allowlist(
    project_id: str,
    payload: ProjectProviderAllowlistRequest,
    db: Annotated[Session, Depends(get_db)],
    auth: Annotated[tuple[User, UserSession], Depends(require_session_csrf)],
) -> ProjectProviderAllowlistResponse:
    """Link a shared provider profile to a project allowlist (SEC04, P2.2, P2-AC17)."""
    user, _ = auth
    project = get_owned_project(project_id, db, user)
    prov = db.get(ProviderProfile, payload.provider_profile_id)
    if prov is None or prov.owner_id != user.id:
        raise AppError(
            status_code=404,
            code="PROVIDER_NOT_FOUND",
            message="Provider profile not found.",
        )
    if not prov.is_enabled:
        raise AppError(
            status_code=400,
            code="PROVIDER_DISABLED",
            message="Disabled provider profile cannot be added to project allowlist.",
        )

    # Enforce data classification compatibility (SEC04, P2-AC17)
    if (
        project.data_classification == "restricted"
        and prov.data_classification == "external_restricted"
    ):
        raise AppError(
            status_code=403,
            code="DATA_POLICY_CONFLICT",
            message="Restricted project cannot allow external_restricted provider profile.",
        )

    existing = db.scalar(
        select(ProjectProviderAllowlist).where(
            ProjectProviderAllowlist.project_id == project_id,
            ProjectProviderAllowlist.provider_profile_id == prov.id,
        )
    )
    allowed_json = (
        json.dumps(payload.allowed_model_ids) if payload.allowed_model_ids is not None else None
    )
    if existing is not None:
        existing.allowed_model_ids_json = allowed_json
        row = existing
    else:
        row = ProjectProviderAllowlist(
            project_id=project_id,
            provider_profile_id=prov.id,
            allowed_model_ids_json=allowed_json,
            created_by=user.id,
        )
        db.add(row)

    record_audit_event(
        db,
        actor_user_id=user.id,
        project_id=project_id,
        entity_type="project_provider_allowlist",
        entity_id=prov.id,
        action="allowlist_updated",
        summary={"provider_profile_id": prov.id, "allowed_model_ids": payload.allowed_model_ids},
    )
    db.commit()
    db.refresh(row)
    return ProjectProviderAllowlistResponse(
        id=row.id,
        project_id=row.project_id,
        provider_profile_id=row.provider_profile_id,
        provider_name=prov.name,
        provider_type=prov.provider_type,  # type: ignore[arg-type]
        allowed_model_ids=(
            json.loads(row.allowed_model_ids_json) if row.allowed_model_ids_json else None
        ),
        created_at=row.created_at,
    )


@router.delete("/projects/{project_id}/provider-allowlist/{provider_profile_id}", status_code=204)
def remove_project_provider_allowlist(
    project_id: str,
    provider_profile_id: str,
    db: Annotated[Session, Depends(get_db)],
    auth: Annotated[tuple[User, UserSession], Depends(require_session_csrf)],
) -> None:
    user, _ = auth
    get_owned_project(project_id, db, user)
    row = db.scalar(
        select(ProjectProviderAllowlist).where(
            ProjectProviderAllowlist.project_id == project_id,
            ProjectProviderAllowlist.provider_profile_id == provider_profile_id,
        )
    )
    if row is None:
        raise AppError(
            status_code=404,
            code="ALLOWLIST_ENTRY_NOT_FOUND",
            message="Provider is not in this project allowlist.",
        )
    db.delete(row)
    record_audit_event(
        db,
        actor_user_id=user.id,
        project_id=project_id,
        entity_type="project_provider_allowlist",
        entity_id=provider_profile_id,
        action="allowlist_removed",
        summary={"provider_profile_id": provider_profile_id},
    )
    db.commit()
