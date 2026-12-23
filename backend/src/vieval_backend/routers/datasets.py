"""Phase 3 Datasets, Versions, TestCases, TestTurns, Import/Export & Variable Preview Router."""

from __future__ import annotations

import base64
import binascii
import hashlib
import json
import re
import secrets
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy import func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from vieval_backend.audit import record_audit_event
from vieval_backend.deps import get_current_auth, get_db, get_owned_project, require_session_csrf
from vieval_backend.errors import AppError
from vieval_backend.models import (
    Dataset,
    DatasetImportPreview,
    DatasetIntegrationConfig,
    DatasetVersion,
    DocumentVersion,
    Fixture,
    ImportProfile,
    MetadataSchemaProfile,
    Persona,
    RuleVersion,
    TargetPayloadMapping,
    TestCase,
    TestCaseRuleLink,
    TestTurn,
    User,
    UserSession,
)
from vieval_backend.schemas import (
    DatasetCreateRequest,
    DatasetDraftVariablesUpdateRequest,
    DatasetNewDraftRequest,
    DatasetPublishRequest,
    DatasetResponse,
    DatasetUpdateRequest,
    DatasetVersionResponse,
    ExactDuplicateGroupResponse,
    ImportCommitRequest,
    ImportCommitResponse,
    ImportFormatLiteral,
    ImportPreviewCaseSummary,
    ImportPreviewRequest,
    ImportPreviewResponse,
    ImportRowErrorResponse,
    ResolvedCasePreview,
    ResolvedTurnPreview,
    TestCaseCreateRequest,
    TestCasePageResponse,
    TestCaseResponse,
    TestCaseUpdateRequest,
    TestTurnInput,
    TestTurnResponse,
    TestTurnUpdateRequest,
    VariablePreviewRequest,
    VariablePreviewResponse,
)
from vieval_core.dataset_export import export_dataset_cases
from vieval_core.dataset_import import (
    MAX_IMPORT_BYTES,
    DatasetImportError,
    generate_import_template,
    parse_and_validate_import,
)
from vieval_core.dataset_variables import (
    compute_case_input_fingerprint,
    compute_dataset_content_hash,
    json_semantic_equal,
    resolve_placeholders,
)

router = APIRouter(tags=["datasets"])

_PREVIEW_TOKEN_TTL_MINUTES = 15


def _utcnow() -> datetime:
    return datetime.now(UTC)


def _json_loads_dict(raw: str | None) -> dict[str, Any]:
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, dict) else {}
    except json.JSONDecodeError:
        return {}


def _json_loads_list(raw: str | None) -> list[Any]:
    if not raw:
        return []
    try:
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, list) else []
    except json.JSONDecodeError:
        return []


def _get_owned_dataset(db: Session, dataset_id: str, user: User) -> Dataset:
    ds = db.get(Dataset, dataset_id)
    if ds is None:
        raise AppError(status_code=404, code="DATASET_NOT_FOUND", message="Dataset not found.")
    get_owned_project(ds.project_id, db, user)
    return ds


def _get_owned_dataset_version(
    db: Session, version_id: str, user: User
) -> tuple[Dataset, DatasetVersion]:
    dv = db.get(DatasetVersion, version_id)
    if dv is None:
        raise AppError(
            status_code=404,
            code="DATASET_VERSION_NOT_FOUND",
            message="Dataset version not found.",
        )
    ds = _get_owned_dataset(db, dv.dataset_id, user)
    return ds, dv


def _ensure_mutable_draft(dv: DatasetVersion) -> None:
    if dv.is_immutable or dv.status != "draft":
        raise AppError(
            status_code=409,
            code="DATASET_VERSION_IMMUTABLE",
            message="Published dataset versions are immutable and cannot be modified.",
        )


def _bump_draft_revision_occ(
    db: Session,
    dv: DatasetVersion,
    expected_revision: int | None = None,
) -> int:
    """Atomically increment draft_revision with OCC check (P3.02, P3.13)."""
    _ensure_mutable_draft(dv)
    target_rev = expected_revision if expected_revision is not None else dv.draft_revision
    res = db.execute(
        update(DatasetVersion)
        .where(
            DatasetVersion.id == dv.id,
            DatasetVersion.status == "draft",
            DatasetVersion.is_immutable.is_(False),
            DatasetVersion.draft_revision == target_rev,
        )
        .values(draft_revision=DatasetVersion.draft_revision + 1, updated_at=_utcnow())
    )
    if res.rowcount != 1:  # type: ignore[attr-defined]
        raise AppError(
            status_code=409,
            code="DRAFT_REVISION_CONFLICT",
            message="Draft revision changed concurrently or version is no longer mutable.",
        )
    db.flush()
    db.refresh(dv)
    return dv.draft_revision


def _validate_case_references(
    db: Session,
    *,
    project_id: str,
    persona_id: str | None,
    fixture_id: str | None,
    rule_version_ids: list[str],
) -> None:
    if persona_id is not None:
        persona = db.get(Persona, persona_id)
        if persona is None:
            raise AppError(status_code=404, code="PERSONA_NOT_FOUND", message="Persona not found.")
        if persona.project_id != project_id:
            raise AppError(
                status_code=403,
                code="CROSS_PROJECT_REFERENCE_FORBIDDEN",
                message="Persona belongs to another project.",
            )
        if persona.status != "active":
            raise AppError(
                status_code=400,
                code="ARCHIVED_REFERENCE_FORBIDDEN",
                message="Cannot reference an archived persona in a draft case.",
            )

    if fixture_id is not None:
        fixture = db.get(Fixture, fixture_id)
        if fixture is None:
            raise AppError(status_code=404, code="FIXTURE_NOT_FOUND", message="Fixture not found.")
        if fixture.project_id != project_id:
            raise AppError(
                status_code=403,
                code="CROSS_PROJECT_REFERENCE_FORBIDDEN",
                message="Fixture belongs to another project.",
            )
        if fixture.status != "active":
            raise AppError(
                status_code=400,
                code="ARCHIVED_REFERENCE_FORBIDDEN",
                message="Cannot reference an archived fixture in a draft case.",
            )

    if rule_version_ids:
        unique_rids = list(dict.fromkeys(rule_version_ids))
        rules = (
            db.execute(select(RuleVersion).where(RuleVersion.id.in_(unique_rids))).scalars().all()
        )
        found = {r.id: r for r in rules}
        for rid in unique_rids:
            rv = found.get(rid)
            if rv is None:
                raise AppError(
                    status_code=404,
                    code="RULE_VERSION_NOT_FOUND",
                    message="Referenced rule version not found.",
                )
            if rv.project_id != project_id:
                raise AppError(
                    status_code=403,
                    code="CROSS_PROJECT_REFERENCE_FORBIDDEN",
                    message="Rule version belongs to another project.",
                )
            if not rv.is_active:
                raise AppError(
                    status_code=400,
                    code="INACTIVE_RULE_REFERENCE_FORBIDDEN",
                    message="Cannot bind an inactive/revoked rule version.",
                )


def _turn_to_response(turn: TestTurn) -> TestTurnResponse:
    in_type = "json" if turn.input_type == "json" else "text"
    return TestTurnResponse(
        id=turn.id,
        test_case_id=turn.test_case_id,
        turn_index=turn.turn_index,
        input_type=in_type,  # type: ignore[arg-type]
        input_payload=_json_loads_dict(turn.input_payload_json),
        expected_behavior=turn.expected_behavior,
        expected_output=_json_loads_dict(turn.expected_output_json)
        if turn.expected_output_json
        else None,
        structured_assertions=_json_loads_list(turn.structured_assertions_json),
        preconditions=_json_loads_dict(turn.preconditions_json),
        rule_version_ids=[str(x) for x in _json_loads_list(turn.rule_version_ids_json)],
        created_at=turn.created_at,
        updated_at=turn.updated_at,
    )


def _cases_to_responses(
    db: Session,
    cases: list[TestCase],
    *,
    duplicate_fingerprints: set[str] | None = None,
) -> list[TestCaseResponse]:
    if not cases:
        return []
    case_ids = [c.id for c in cases]
    turns_rows = (
        db.execute(
            select(TestTurn)
            .where(TestTurn.test_case_id.in_(case_ids))
            .order_by(TestTurn.test_case_id.asc(), TestTurn.turn_index.asc())
        )
        .scalars()
        .all()
    )
    turns_by_case: dict[str, list[TestTurnResponse]] = {}
    for t in turns_rows:
        turns_by_case.setdefault(t.test_case_id, []).append(_turn_to_response(t))

    links_rows = db.execute(
        select(TestCaseRuleLink.test_case_id, TestCaseRuleLink.rule_version_id).where(
            TestCaseRuleLink.test_case_id.in_(case_ids)
        )
    ).all()
    rules_by_case: dict[str, list[str]] = {}
    for cid, rid in links_rows:
        rules_by_case.setdefault(cid, []).append(rid)

    dup_fps = duplicate_fingerprints or set()
    out: list[TestCaseResponse] = []
    for c in cases:
        status = (
            c.lifecycle_status if c.lifecycle_status in ("draft", "ready", "archived") else "draft"
        )
        out.append(
            TestCaseResponse(
                id=c.id,
                dataset_version_id=c.dataset_version_id,
                external_case_key=c.external_case_key,
                title=c.title,
                lifecycle_status=status,  # type: ignore[arg-type]
                business_domain=c.business_domain,
                persona_id=c.persona_id,
                fixture_id=c.fixture_id,
                variables=_json_loads_dict(c.variables_json),
                case_expected=_json_loads_dict(c.case_expected_json),
                rule_version_ids=rules_by_case.get(c.id, []),
                input_fingerprint=c.input_fingerprint,
                is_exact_duplicate=bool(c.input_fingerprint and c.input_fingerprint in dup_fps),
                turns=turns_by_case.get(c.id, []),
                created_at=c.created_at,
                updated_at=c.updated_at,
            )
        )
    return out


def _get_duplicate_fingerprints(db: Session, dataset_version_id: str) -> set[str]:
    rows = db.execute(
        select(TestCase.input_fingerprint)
        .where(
            TestCase.dataset_version_id == dataset_version_id,
            TestCase.input_fingerprint != "",
        )
        .group_by(TestCase.input_fingerprint)
        .having(func.count(TestCase.id) > 1)
    ).all()
    return {str(r[0]) for r in rows}


def _dataset_to_response(db: Session, ds: Dataset) -> DatasetResponse:
    draft_count = 0
    if ds.current_draft_version_id:
        draft_count = (
            db.execute(
                select(func.count(TestCase.id)).where(
                    TestCase.dataset_version_id == ds.current_draft_version_id
                )
            ).scalar()
            or 0
        )
    pub_count = (
        db.execute(
            select(func.count(DatasetVersion.id)).where(
                DatasetVersion.dataset_id == ds.id,
                DatasetVersion.status == "published",
            )
        ).scalar()
        or 0
    )
    return DatasetResponse(
        id=ds.id,
        project_id=ds.project_id,
        name=ds.name,
        description=ds.description,
        status=ds.status,
        current_draft_version_id=ds.current_draft_version_id,
        latest_published_version_id=ds.latest_published_version_id,
        draft_case_count=int(draft_count),
        published_version_count=int(pub_count),
        created_at=ds.created_at,
        updated_at=ds.updated_at,
    )


def _version_to_response(db: Session, dv: DatasetVersion) -> DatasetVersionResponse:
    total_cases = (
        db.execute(
            select(func.count(TestCase.id)).where(TestCase.dataset_version_id == dv.id)
        ).scalar()
        or 0
    )
    ready_cases = (
        db.execute(
            select(func.count(TestCase.id)).where(
                TestCase.dataset_version_id == dv.id,
                TestCase.lifecycle_status == "ready",
            )
        ).scalar()
        or 0
    )
    st = "published" if dv.status == "published" else "draft"
    return DatasetVersionResponse(
        id=dv.id,
        dataset_id=dv.dataset_id,
        version_number=dv.version_number,
        status=st,  # type: ignore[arg-type]
        is_immutable=dv.is_immutable,
        draft_revision=dv.draft_revision,
        default_persona_id=dv.default_persona_id,
        variables=_json_loads_dict(dv.variables_json),
        frozen_refs=_json_loads_dict(dv.frozen_refs_json) if dv.frozen_refs_json else None,
        content_hash=dv.content_hash,
        parent_version_id=dv.parent_version_id,
        case_count=int(total_cases),
        ready_case_count=int(ready_cases),
        published_at=dv.published_at,
        created_at=dv.created_at,
        updated_at=dv.updated_at,
    )


def _recompute_case_fingerprint(db: Session, case: TestCase) -> None:
    turns = (
        db.execute(
            select(TestTurn)
            .where(TestTurn.test_case_id == case.id)
            .order_by(TestTurn.turn_index.asc())
        )
        .scalars()
        .all()
    )
    case.input_fingerprint = compute_case_input_fingerprint(
        [
            {
                "turn_index": t.turn_index,
                "input_type": t.input_type,
                "input_payload": _json_loads_dict(t.input_payload_json),
            }
            for t in turns
        ]
    )


# --- Dataset CRUD & Archive (P3.02) ---


@router.get("/projects/{project_id}/datasets", response_model=list[DatasetResponse])
def list_datasets(
    project_id: str,
    auth: Annotated[tuple[User, UserSession], Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
    include_archived: bool = False,
) -> list[DatasetResponse]:
    user, _ = auth
    get_owned_project(project_id, db, user)
    stmt = select(Dataset).where(Dataset.project_id == project_id)
    if not include_archived:
        stmt = stmt.where(Dataset.status == "active")
    rows = db.execute(stmt.order_by(Dataset.created_at.desc())).scalars().all()
    return [_dataset_to_response(db, ds) for ds in rows]


@router.post("/projects/{project_id}/datasets", response_model=DatasetResponse, status_code=201)
def create_dataset(
    project_id: str,
    payload: DatasetCreateRequest,
    auth: Annotated[tuple[User, UserSession], Depends(require_session_csrf)],
    db: Annotated[Session, Depends(get_db)],
) -> DatasetResponse:
    user, _ = auth
    get_owned_project(project_id, db, user)
    if payload.default_persona_id is not None:
        _validate_case_references(
            db,
            project_id=project_id,
            persona_id=payload.default_persona_id,
            fixture_id=None,
            rule_version_ids=[],
        )
    ds = Dataset(
        project_id=project_id,
        name=payload.name.strip(),
        description=payload.description,
        created_by=user.id,
    )
    db.add(ds)
    db.flush()

    draft = DatasetVersion(
        dataset_id=ds.id,
        version_number=1,
        status="draft",
        is_immutable=False,
        draft_revision=1,
        default_persona_id=payload.default_persona_id,
        variables_json=json.dumps(payload.variables, sort_keys=True, ensure_ascii=False),
        created_by=user.id,
    )
    db.add(draft)
    db.flush()
    ds.current_draft_version_id = draft.id

    record_audit_event(
        db,
        actor_user_id=user.id,
        project_id=project_id,
        entity_type="dataset",
        entity_id=ds.id,
        action="create",
        summary={"name": ds.name, "initial_draft_version_id": draft.id},
    )
    db.commit()
    db.refresh(ds)
    return _dataset_to_response(db, ds)


@router.get("/datasets/{dataset_id}", response_model=DatasetResponse)
def get_dataset(
    dataset_id: str,
    auth: Annotated[tuple[User, UserSession], Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> DatasetResponse:
    user, _ = auth
    ds = _get_owned_dataset(db, dataset_id, user)
    return _dataset_to_response(db, ds)


@router.patch("/datasets/{dataset_id}", response_model=DatasetResponse)
def update_dataset(
    dataset_id: str,
    payload: DatasetUpdateRequest,
    auth: Annotated[tuple[User, UserSession], Depends(require_session_csrf)],
    db: Annotated[Session, Depends(get_db)],
) -> DatasetResponse:
    user, _ = auth
    ds = _get_owned_dataset(db, dataset_id, user)
    if payload.name is not None:
        ds.name = payload.name.strip()
    if payload.description is not None:
        ds.description = payload.description
    record_audit_event(
        db,
        actor_user_id=user.id,
        project_id=ds.project_id,
        entity_type="dataset",
        entity_id=ds.id,
        action="update",
        summary={"name": ds.name},
    )
    db.commit()
    db.refresh(ds)
    return _dataset_to_response(db, ds)


@router.delete("/datasets/{dataset_id}", response_model=DatasetResponse)
def archive_dataset(
    dataset_id: str,
    auth: Annotated[tuple[User, UserSession], Depends(require_session_csrf)],
    db: Annotated[Session, Depends(get_db)],
) -> DatasetResponse:
    user, _ = auth
    ds = _get_owned_dataset(db, dataset_id, user)
    ds.status = "archived"
    record_audit_event(
        db,
        actor_user_id=user.id,
        project_id=ds.project_id,
        entity_type="dataset",
        entity_id=ds.id,
        action="archive",
        summary={"name": ds.name},
    )
    db.commit()
    db.refresh(ds)
    return _dataset_to_response(db, ds)


# --- Dataset Versions, Publish Immutable Snapshot, Copy-on-Write New Draft (P3.02) ---


@router.get("/datasets/{dataset_id}/versions", response_model=list[DatasetVersionResponse])
def list_dataset_versions(
    dataset_id: str,
    auth: Annotated[tuple[User, UserSession], Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[DatasetVersionResponse]:
    user, _ = auth
    ds = _get_owned_dataset(db, dataset_id, user)
    versions = (
        db.execute(
            select(DatasetVersion)
            .where(DatasetVersion.dataset_id == ds.id)
            .order_by(DatasetVersion.version_number.desc())
        )
        .scalars()
        .all()
    )
    return [_version_to_response(db, v) for v in versions]


@router.patch("/datasets/{dataset_id}/draft/variables", response_model=DatasetVersionResponse)
def update_draft_variables(
    dataset_id: str,
    payload: DatasetDraftVariablesUpdateRequest,
    auth: Annotated[tuple[User, UserSession], Depends(require_session_csrf)],
    db: Annotated[Session, Depends(get_db)],
) -> DatasetVersionResponse:
    user, _ = auth
    ds = _get_owned_dataset(db, dataset_id, user)
    if not ds.current_draft_version_id:
        raise AppError(
            status_code=409,
            code="NO_ACTIVE_DRAFT",
            message="Dataset has no active draft; create a new draft first.",
        )
    dv = db.get(DatasetVersion, ds.current_draft_version_id)
    assert dv is not None
    if payload.default_persona_id is not None and not payload.clear_default_persona:
        _validate_case_references(
            db,
            project_id=ds.project_id,
            persona_id=payload.default_persona_id,
            fixture_id=None,
            rule_version_ids=[],
        )
    _bump_draft_revision_occ(db, dv, expected_revision=payload.expected_draft_revision)
    if payload.variables is not None:
        dv.variables_json = json.dumps(payload.variables, sort_keys=True, ensure_ascii=False)
    if payload.clear_default_persona:
        dv.default_persona_id = None
    elif payload.default_persona_id is not None:
        dv.default_persona_id = payload.default_persona_id
    record_audit_event(
        db,
        actor_user_id=user.id,
        project_id=ds.project_id,
        entity_type="dataset_version",
        entity_id=dv.id,
        action="update_variables",
        summary={
            "draft_revision": dv.draft_revision,
            "var_count": len(_json_loads_dict(dv.variables_json)),
            "default_persona_id": dv.default_persona_id,
        },
    )
    db.commit()
    db.refresh(dv)
    return _version_to_response(db, dv)


@router.post("/datasets/{dataset_id}/publish", response_model=DatasetVersionResponse)
def publish_dataset_draft(
    dataset_id: str,
    payload: DatasetPublishRequest,
    auth: Annotated[tuple[User, UserSession], Depends(require_session_csrf)],
    db: Annotated[Session, Depends(get_db)],
) -> DatasetVersionResponse:
    user, _ = auth
    ds = _get_owned_dataset(db, dataset_id, user)
    if not ds.current_draft_version_id:
        raise AppError(
            status_code=409,
            code="NO_ACTIVE_DRAFT",
            message="Dataset has no active draft to publish.",
        )
    dv = db.get(DatasetVersion, ds.current_draft_version_id)
    assert dv is not None
    _ensure_mutable_draft(dv)
    if (
        payload.expected_draft_revision is not None
        and dv.draft_revision != payload.expected_draft_revision
    ):
        raise AppError(
            status_code=409,
            code="DRAFT_REVISION_CONFLICT",
            message="Draft revision changed before publish.",
        )

    cases = (
        db.execute(
            select(TestCase)
            .where(TestCase.dataset_version_id == dv.id)
            .order_by(TestCase.external_case_key.asc())
        )
        .scalars()
        .all()
    )
    if not cases:
        raise AppError(
            status_code=400,
            code="DATASET_EMPTY_FOR_PUBLISH",
            message="Cannot publish an empty dataset draft.",
        )

    case_responses = _cases_to_responses(db, list(cases))

    # Freeze all referenced personas (including dataset default_persona_id), fixtures, and rules
    persona_ids = {c.persona_id for c in cases if c.persona_id}
    if dv.default_persona_id:
        persona_ids.add(dv.default_persona_id)
    fixture_ids = {c.fixture_id for c in cases if c.fixture_id}
    rule_ids: set[str] = set()
    for cr in case_responses:
        rule_ids.update(cr.rule_version_ids)
        for tr in cr.turns:
            rule_ids.update(tr.rule_version_ids)

    frozen_personas: dict[str, Any] = {}
    if persona_ids:
        for p in db.execute(select(Persona).where(Persona.id.in_(persona_ids))).scalars().all():
            frozen_personas[p.id] = {
                "id": p.id,
                "persona_key": p.persona_key,
                "name": p.name,
                "version_number": p.version_number,
                "attributes": _json_loads_dict(p.attributes_json),
            }

    frozen_fixtures: dict[str, Any] = {}
    if fixture_ids:
        for f in db.execute(select(Fixture).where(Fixture.id.in_(fixture_ids))).scalars().all():
            frozen_fixtures[f.id] = {
                "id": f.id,
                "fixture_key": f.fixture_key,
                "name": f.name,
                "version_number": f.version_number,
                "setup_spec": _json_loads_dict(f.setup_spec_json),
                "teardown_spec": _json_loads_dict(f.teardown_spec_json),
                "manual_instructions": f.manual_instructions,
                "capabilities": _json_loads_dict(f.capabilities_json),
            }

    frozen_rules: dict[str, Any] = {}
    if rule_ids:
        for rv in (
            db.execute(select(RuleVersion).where(RuleVersion.id.in_(rule_ids))).scalars().all()
        ):
            frozen_rules[rv.id] = {
                "id": rv.id,
                "document_version_id": rv.document_version_id,
                "rule_code": rv.rule_code,
                "version_number": rv.version_number,
                "title": rv.title,
                "severity": rv.severity,
            }

    # Phase 4.0 CP09 / P40-AC19-AC20 + IA402-03/05:
    # Defensive ownership recheck, authoritative current-draft validation & exact effective freeze
    int_cfg = db.execute(
        select(DatasetIntegrationConfig).where(DatasetIntegrationConfig.dataset_version_id == dv.id)
    ).scalar_one_or_none()
    if int_cfg is not None and int_cfg.blocking_issue_count > 0:
        raise AppError(
            status_code=409,
            code="DATASET_BLOCKING_ISSUES_PRESENT",
            message=(
                f"Cannot publish dataset draft while {int_cfg.blocking_issue_count} "
                "blocking workbook/precondition/metadata issue(s) remain."
            ),
        )

    frozen_integration_prep: dict[str, Any] | None = None
    if int_cfg is not None:
        from vieval_core.metadata_schema import (
            MetadataSchemaConfig,
            TargetPayloadMappingConfig,
            resolve_layered_metadata,
            validate_all_turns_payload_mapping,
        )

        compiled_preview_dict = _json_loads_dict(int_cfg.compiled_preview_json)
        raw_eff = compiled_preview_dict.get("_effective_configs")
        eff_cfgs: dict[str, Any] = raw_eff if isinstance(raw_eff, dict) else {}

        # IA402-03: Defensive project-ownership recheck on all persisted integration IDs
        prof_snap: dict[str, Any] | None = None
        if int_cfg.import_profile_id:
            prof_rec = db.get(ImportProfile, int_cfg.import_profile_id)
            if prof_rec is None or prof_rec.project_id != ds.project_id:
                raise AppError(
                    status_code=404,
                    code="IMPORT_PROFILE_NOT_FOUND",
                    message="Referenced import profile not found in project.",
                )
            prof_snap = {
                "source": "persisted",
                "id": prof_rec.id,
                "profile_key": prof_rec.profile_key,
                "version_number": prof_rec.version_number,
                "config": _json_loads_dict(prof_rec.config_json),
            }
        elif isinstance(eff_cfgs.get("import_profile"), dict):
            prof_snap = dict(eff_cfgs["import_profile"])

        schema_snap: dict[str, Any] | None = None
        eff_schema_obj: MetadataSchemaConfig | None = None
        if int_cfg.metadata_schema_id:
            schema_rec = db.get(MetadataSchemaProfile, int_cfg.metadata_schema_id)
            if schema_rec is None or schema_rec.project_id != ds.project_id:
                raise AppError(
                    status_code=404,
                    code="METADATA_SCHEMA_NOT_FOUND",
                    message="Referenced metadata schema profile not found in project.",
                )
            eff_schema_obj = MetadataSchemaConfig.model_validate_json(schema_rec.schema_json)
            schema_snap = {
                "source": "persisted",
                "id": schema_rec.id,
                "schema_key": schema_rec.schema_key,
                "version_number": schema_rec.version_number,
                "schema": eff_schema_obj.model_dump(),
            }
        elif isinstance(eff_cfgs.get("metadata_schema"), dict):
            schema_snap = dict(eff_cfgs["metadata_schema"])
            if isinstance(schema_snap.get("schema"), dict):
                eff_schema_obj = MetadataSchemaConfig.model_validate(schema_snap["schema"])

        pmap_snap: dict[str, Any] | None = None
        eff_pmap_obj: TargetPayloadMappingConfig | None = None
        if int_cfg.payload_mapping_id:
            pmap_rec = db.get(TargetPayloadMapping, int_cfg.payload_mapping_id)
            if pmap_rec is None or pmap_rec.project_id != ds.project_id:
                raise AppError(
                    status_code=404,
                    code="PAYLOAD_MAPPING_NOT_FOUND",
                    message="Referenced target payload mapping not found in project.",
                )
            eff_pmap_obj = TargetPayloadMappingConfig.model_validate_json(pmap_rec.mapping_json)
            pmap_snap = {
                "source": "persisted",
                "id": pmap_rec.id,
                "mapping_key": pmap_rec.mapping_key,
                "version_number": pmap_rec.version_number,
                "mapping": eff_pmap_obj.model_dump(),
            }
        elif isinstance(eff_cfgs.get("payload_mapping"), dict):
            pmap_snap = dict(eff_cfgs["payload_mapping"])
            if isinstance(pmap_snap.get("mapping"), dict):
                eff_pmap_obj = TargetPayloadMappingConfig.model_validate(pmap_snap["mapping"])

        # IA402-05: Authoritative current-draft validation across ALL cases & turns (0 network)
        ds_vars_cur = _json_loads_dict(dv.variables_json)
        turns_for_payload_val: list[dict[str, Any]] = []
        for cr in case_responses:
            case_vars = cr.variables if isinstance(cr.variables, dict) else {}
            case_meta = (
                case_vars.get("input_metadata")
                if isinstance(case_vars.get("input_metadata"), dict)
                else {}
            )
            case_session_policy = str(case_vars.get("session_policy") or "new_session")
            for tr in cr.turns:
                precond_dict = tr.preconditions if isinstance(tr.preconditions, dict) else {}
                entries = precond_dict.get("entries")
                if isinstance(entries, list):
                    for entry in entries:
                        if isinstance(entry, dict) and entry.get("status") in (
                            "unresolved",
                            "invalid",
                        ):
                            raise AppError(
                                status_code=409,
                                code="DATASET_BLOCKING_ISSUES_PRESENT",
                                message=(
                                    f"Cannot publish: case '{cr.external_case_key}' turn "
                                    f"{tr.turn_index} has unresolved/invalid precondition "
                                    f"'{entry.get('raw_token', '')}'."
                                ),
                            )
                turn_meta = (
                    precond_dict.get("resolved_metadata")
                    if isinstance(precond_dict.get("resolved_metadata"), dict)
                    else case_meta
                )
                # IA403-02: Always validate effective layered metadata even when empty {}
                if eff_schema_obj is not None:
                    layered_val = resolve_layered_metadata(
                        dataset_metadata=ds_vars_cur,
                        case_metadata=turn_meta,
                        schema=eff_schema_obj,
                    )
                    if not layered_val.is_valid:
                        first_m = layered_val.issues[0]
                        raise AppError(
                            status_code=409,
                            code="DATASET_BLOCKING_ISSUES_PRESENT",
                            message=(
                                f"Cannot publish: metadata validation failed on case "
                                f"'{cr.external_case_key}' turn {tr.turn_index} "
                                f"({first_m.path}: {first_m.message})"
                            ),
                        )
                    turn_meta = layered_val.request_metadata
                turns_for_payload_val.append(
                    {
                        "conversation_key": cr.external_case_key,
                        "turn_index": tr.turn_index,
                        "source_row_number": int(
                            (tr.expected_output or {}).get("source_row_number") or 0
                        ),
                        "session_policy": (
                            case_session_policy if tr.turn_index == 1 else "continue_session"
                        ),
                        "turn_input": tr.input_payload,
                        "resolved_metadata": turn_meta,
                        "variables": ds_vars_cur,
                    }
                )

        authoritative_payload_summary: dict[str, Any] | None = None
        if eff_pmap_obj is not None:
            batch_val = validate_all_turns_payload_mapping(
                eff_pmap_obj, turns=turns_for_payload_val
            )
            authoritative_payload_summary = batch_val.model_dump()
            if not batch_val.is_valid:
                first_p = batch_val.issues[0]
                raise AppError(
                    status_code=409,
                    code="DATASET_PAYLOAD_VALIDATION_FAILED",
                    message=(
                        f"Cannot publish: payload mapping validation failed on "
                        f"{batch_val.failed_turn_count}/{batch_val.total_turns_checked} turn(s) "
                        f"(first: {first_p.conversation_key} T{first_p.turn_index} "
                        f"{first_p.target_path}: {first_p.message})"
                    ),
                )

        frozen_integration_prep = {
            "source_filename": int_cfg.source_filename,
            "source_checksum_sha256": int_cfg.source_checksum_sha256,
            "source_artifact_ref_id": int_cfg.source_artifact_ref_id,
            "selected_sheet": int_cfg.selected_sheet,
            "header_row": int_cfg.header_row,
            "import_profile": prof_snap,
            "metadata_schema": schema_snap,
            "payload_mapping": pmap_snap,
            "payload_validation_summary": authoritative_payload_summary,
            "compiled_preview": compiled_preview_dict,
        }

    frozen_refs: dict[str, Any] = {
        "personas": frozen_personas,
        "fixtures": frozen_fixtures,
        "rules": frozen_rules,
    }
    if frozen_integration_prep is not None:
        frozen_refs["integration_prep"] = frozen_integration_prep
    cases_canonical = [
        {
            "id": cr.id,
            "external_case_key": cr.external_case_key,
            "title": cr.title,
            "lifecycle_status": cr.lifecycle_status,
            "business_domain": cr.business_domain,
            "persona_id": cr.persona_id,
            "fixture_id": cr.fixture_id,
            "variables": cr.variables,
            "case_expected": cr.case_expected,
            "rule_version_ids": sorted(cr.rule_version_ids),
            "input_fingerprint": cr.input_fingerprint,
            "turns": [
                {
                    "turn_index": tr.turn_index,
                    "input_type": tr.input_type,
                    "input_payload": tr.input_payload,
                    "expected_behavior": tr.expected_behavior,
                    "expected_output": tr.expected_output,
                    "structured_assertions": tr.structured_assertions,
                    "preconditions": tr.preconditions,
                    "rule_version_ids": sorted(tr.rule_version_ids),
                }
                for tr in cr.turns
            ],
        }
        for cr in case_responses
    ]
    ds_vars = _json_loads_dict(dv.variables_json)
    content_hash = compute_dataset_content_hash(
        cases_canonical,
        dataset_variables=ds_vars,
        frozen_refs=frozen_refs,
        default_persona_id=dv.default_persona_id,
    )

    now = _utcnow()
    res = db.execute(
        update(DatasetVersion)
        .where(
            DatasetVersion.id == dv.id,
            DatasetVersion.status == "draft",
            DatasetVersion.is_immutable.is_(False),
            DatasetVersion.draft_revision == dv.draft_revision,
        )
        .values(
            status="published",
            is_immutable=True,
            frozen_refs_json=json.dumps(frozen_refs, sort_keys=True, ensure_ascii=False),
            content_hash=content_hash,
            published_at=now,
            updated_at=now,
        )
    )
    if res.rowcount != 1:  # type: ignore[attr-defined]
        raise AppError(
            status_code=409,
            code="DRAFT_REVISION_CONFLICT",
            message="Draft modified concurrently during publish.",
        )

    if int_cfg is not None and frozen_integration_prep is not None:
        int_cfg.frozen_snapshot_json = json.dumps(
            frozen_integration_prep, sort_keys=True, ensure_ascii=False
        )
        int_cfg.is_immutable = True
        int_cfg.updated_at = now

    ds.latest_published_version_id = dv.id
    ds.current_draft_version_id = None
    record_audit_event(
        db,
        actor_user_id=user.id,
        project_id=ds.project_id,
        entity_type="dataset_version",
        entity_id=dv.id,
        action="publish",
        summary={
            "dataset_id": ds.id,
            "version_number": dv.version_number,
            "content_hash": content_hash,
            "case_count": len(cases),
        },
    )
    db.commit()
    db.refresh(dv)
    return _version_to_response(db, dv)


@router.post(
    "/datasets/{dataset_id}/drafts", response_model=DatasetVersionResponse, status_code=201
)
def create_new_draft_copy_on_write(
    dataset_id: str,
    payload: DatasetNewDraftRequest,
    auth: Annotated[tuple[User, UserSession], Depends(require_session_csrf)],
    db: Annotated[Session, Depends(get_db)],
) -> DatasetVersionResponse:
    """Create a new mutable Draft by copy-on-write cloning an existing published version (P3.02)."""
    user, _ = auth
    ds = _get_owned_dataset(db, dataset_id, user)
    if ds.current_draft_version_id is not None:
        raise AppError(
            status_code=409,
            code="DRAFT_ALREADY_EXISTS",
            message="Dataset already has an active draft version.",
        )

    source_id = payload.source_version_id or ds.latest_published_version_id
    source_ver: DatasetVersion | None = None
    if source_id:
        source_ver = db.get(DatasetVersion, source_id)
        if source_ver is None or source_ver.dataset_id != ds.id:
            raise AppError(
                status_code=404,
                code="DATASET_VERSION_NOT_FOUND",
                message="Source dataset version not found.",
            )

    max_ver = (
        db.execute(
            select(func.max(DatasetVersion.version_number)).where(
                DatasetVersion.dataset_id == ds.id
            )
        ).scalar()
        or 0
    )
    new_draft = DatasetVersion(
        dataset_id=ds.id,
        version_number=max_ver + 1,
        status="draft",
        is_immutable=False,
        draft_revision=1,
        default_persona_id=source_ver.default_persona_id if source_ver else None,
        variables_json=source_ver.variables_json if source_ver else "{}",
        parent_version_id=source_ver.id if source_ver else None,
        created_by=user.id,
    )
    db.add(new_draft)
    db.flush()

    if source_ver is not None:
        src_cases = (
            db.execute(
                select(TestCase)
                .where(TestCase.dataset_version_id == source_ver.id)
                .order_by(TestCase.external_case_key.asc())
            )
            .scalars()
            .all()
        )
        src_case_ids = [c.id for c in src_cases]
        turns_by_src: dict[str, list[TestTurn]] = {}
        rules_by_src: dict[str, list[str]] = {}
        if src_case_ids:
            for t in (
                db.execute(
                    select(TestTurn)
                    .where(TestTurn.test_case_id.in_(src_case_ids))
                    .order_by(TestTurn.turn_index.asc())
                )
                .scalars()
                .all()
            ):
                turns_by_src.setdefault(t.test_case_id, []).append(t)
            for cid, rid in db.execute(
                select(TestCaseRuleLink.test_case_id, TestCaseRuleLink.rule_version_id).where(
                    TestCaseRuleLink.test_case_id.in_(src_case_ids)
                )
            ).all():
                rules_by_src.setdefault(cid, []).append(rid)

        for sc in src_cases:
            cloned_case = TestCase(
                dataset_version_id=new_draft.id,
                external_case_key=sc.external_case_key,
                title=sc.title,
                lifecycle_status=sc.lifecycle_status,
                business_domain=sc.business_domain,
                persona_id=sc.persona_id,
                fixture_id=sc.fixture_id,
                variables_json=sc.variables_json,
                case_expected_json=sc.case_expected_json,
                input_fingerprint=sc.input_fingerprint,
            )
            db.add(cloned_case)
            db.flush()
            for st in turns_by_src.get(sc.id, []):
                db.add(
                    TestTurn(
                        test_case_id=cloned_case.id,
                        turn_index=st.turn_index,
                        input_type=st.input_type,
                        input_payload_json=st.input_payload_json,
                        expected_behavior=st.expected_behavior,
                        expected_output_json=st.expected_output_json,
                        structured_assertions_json=st.structured_assertions_json,
                        preconditions_json=st.preconditions_json,
                        rule_version_ids_json=st.rule_version_ids_json,
                    )
                )
            for rid in rules_by_src.get(sc.id, []):
                db.add(TestCaseRuleLink(test_case_id=cloned_case.id, rule_version_id=rid))

        # IA402-04: Clone DatasetIntegrationConfig onto new mutable draft (parent stays immutable)
        src_int_cfg = db.execute(
            select(DatasetIntegrationConfig).where(
                DatasetIntegrationConfig.dataset_version_id == source_ver.id
            )
        ).scalar_one_or_none()
        if src_int_cfg is not None:
            db.add(
                DatasetIntegrationConfig(
                    dataset_version_id=new_draft.id,
                    import_profile_id=src_int_cfg.import_profile_id,
                    metadata_schema_id=src_int_cfg.metadata_schema_id,
                    payload_mapping_id=src_int_cfg.payload_mapping_id,
                    source_artifact_ref_id=src_int_cfg.source_artifact_ref_id,
                    source_filename=src_int_cfg.source_filename,
                    source_checksum_sha256=src_int_cfg.source_checksum_sha256,
                    selected_sheet=src_int_cfg.selected_sheet,
                    header_row=src_int_cfg.header_row,
                    blocking_issue_count=src_int_cfg.blocking_issue_count,
                    compiled_preview_json=src_int_cfg.compiled_preview_json,
                    frozen_snapshot_json=None,
                    is_immutable=False,
                )
            )

    ds.current_draft_version_id = new_draft.id
    record_audit_event(
        db,
        actor_user_id=user.id,
        project_id=ds.project_id,
        entity_type="dataset_version",
        entity_id=new_draft.id,
        action="create_draft_cow",
        summary={
            "dataset_id": ds.id,
            "version_number": new_draft.version_number,
            "parent_version_id": new_draft.parent_version_id,
        },
    )
    db.commit()
    db.refresh(new_draft)
    return _version_to_response(db, new_draft)


# --- Test Cases CRUD & Grid Listing (P3.03-04) ---


@router.get("/datasets/{dataset_id}/cases", response_model=TestCasePageResponse)
def list_dataset_cases(
    dataset_id: str,
    auth: Annotated[tuple[User, UserSession], Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
    version_id: str | None = None,
    lifecycle_status: str | None = None,
    business_domain: str | None = None,
    search: str | None = None,
    duplicates_only: bool = False,
    sort_by: str = "external_case_key",
    sort_dir: str = "asc",
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=1000),
) -> TestCasePageResponse:
    user, _ = auth
    ds = _get_owned_dataset(db, dataset_id, user)
    target_ver_id = version_id or ds.current_draft_version_id or ds.latest_published_version_id
    if not target_ver_id:
        raise AppError(
            status_code=404,
            code="DATASET_VERSION_NOT_FOUND",
            message="Dataset has no available version.",
        )
    dv = db.get(DatasetVersion, target_ver_id)
    if dv is None or dv.dataset_id != ds.id:
        raise AppError(
            status_code=404,
            code="DATASET_VERSION_NOT_FOUND",
            message="Dataset version not found for this dataset.",
        )

    dup_fps = _get_duplicate_fingerprints(db, dv.id)
    stmt = select(TestCase).where(TestCase.dataset_version_id == dv.id)

    if lifecycle_status and lifecycle_status != "all":
        stmt = stmt.where(TestCase.lifecycle_status == lifecycle_status)
    if business_domain:
        stmt = stmt.where(TestCase.business_domain == business_domain)
    if search and search.strip():
        like = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                TestCase.external_case_key.ilike(like),
                TestCase.title.ilike(like),
                TestCase.business_domain.ilike(like),
            )
        )
    if duplicates_only:
        if dup_fps:
            stmt = stmt.where(TestCase.input_fingerprint.in_(dup_fps))
        else:
            return TestCasePageResponse(
                items=[],
                total=0,
                page=page,
                page_size=page_size,
                dataset_version_id=dv.id,
                draft_revision=dv.draft_revision,
                is_immutable=dv.is_immutable,
            )

    total = db.execute(select(func.count()).select_from(stmt.subquery())).scalar() or 0

    sort_col_map = {
        "external_case_key": TestCase.external_case_key,
        "title": TestCase.title,
        "lifecycle_status": TestCase.lifecycle_status,
        "business_domain": TestCase.business_domain,
        "updated_at": TestCase.updated_at,
    }
    sort_col = sort_col_map.get(sort_by, TestCase.external_case_key)
    order_expr = sort_col.desc() if sort_dir.lower() == "desc" else sort_col.asc()

    rows = (
        db.execute(stmt.order_by(order_expr).offset((page - 1) * page_size).limit(page_size))
        .scalars()
        .all()
    )
    return TestCasePageResponse(
        items=_cases_to_responses(db, list(rows), duplicate_fingerprints=dup_fps),
        total=int(total),
        page=page,
        page_size=page_size,
        dataset_version_id=dv.id,
        draft_revision=dv.draft_revision,
        is_immutable=dv.is_immutable,
    )


@router.post("/datasets/{dataset_id}/cases", response_model=TestCaseResponse, status_code=201)
def create_test_case(
    dataset_id: str,
    payload: TestCaseCreateRequest,
    auth: Annotated[tuple[User, UserSession], Depends(require_session_csrf)],
    db: Annotated[Session, Depends(get_db)],
) -> TestCaseResponse:
    user, _ = auth
    ds = _get_owned_dataset(db, dataset_id, user)
    if not ds.current_draft_version_id:
        raise AppError(
            status_code=409,
            code="DATASET_VERSION_IMMUTABLE",
            message="Dataset has no active draft; create a new draft before adding cases.",
        )
    dv = db.get(DatasetVersion, ds.current_draft_version_id)
    assert dv is not None
    _bump_draft_revision_occ(db, dv, expected_revision=payload.expected_draft_revision)

    seen_turn_indices: set[int] = set()
    all_rule_ids = list(payload.rule_version_ids)
    for t in payload.turns:
        if t.turn_index in seen_turn_indices:
            raise AppError(
                status_code=400,
                code="DUPLICATE_TURN_INDEX",
                message=f"Duplicate turn_index {t.turn_index}.",
            )
        seen_turn_indices.add(t.turn_index)
        all_rule_ids.extend(t.rule_version_ids)

    _validate_case_references(
        db,
        project_id=ds.project_id,
        persona_id=payload.persona_id,
        fixture_id=payload.fixture_id,
        rule_version_ids=all_rule_ids,
    )

    ordered_turns = sorted(payload.turns, key=lambda item: item.turn_index)
    fp = compute_case_input_fingerprint([t.model_dump() for t in ordered_turns])
    case = TestCase(
        dataset_version_id=dv.id,
        external_case_key=payload.external_case_key.strip(),
        title=payload.title.strip(),
        lifecycle_status=payload.lifecycle_status,
        business_domain=payload.business_domain.strip(),
        persona_id=payload.persona_id,
        fixture_id=payload.fixture_id,
        variables_json=json.dumps(payload.variables, sort_keys=True, ensure_ascii=False),
        case_expected_json=json.dumps(payload.case_expected, sort_keys=True, ensure_ascii=False),
        input_fingerprint=fp,
    )
    db.add(case)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise AppError(
            status_code=409,
            code="DUPLICATE_CASE_KEY",
            message="A test case with this external_case_key already exists in the draft.",
        ) from exc

    for t in ordered_turns:
        db.add(
            TestTurn(
                test_case_id=case.id,
                turn_index=t.turn_index,
                input_type=t.input_type,
                input_payload_json=json.dumps(t.input_payload, sort_keys=True, ensure_ascii=False),
                expected_behavior=t.expected_behavior,
                expected_output_json=(
                    json.dumps(t.expected_output, sort_keys=True, ensure_ascii=False)
                    if t.expected_output is not None
                    else None
                ),
                structured_assertions_json=json.dumps(
                    t.structured_assertions, sort_keys=True, ensure_ascii=False
                ),
                preconditions_json=json.dumps(t.preconditions, sort_keys=True, ensure_ascii=False),
                rule_version_ids_json=json.dumps(list(dict.fromkeys(t.rule_version_ids))),
            )
        )
    for rid in dict.fromkeys(payload.rule_version_ids):
        db.add(TestCaseRuleLink(test_case_id=case.id, rule_version_id=rid))

    record_audit_event(
        db,
        actor_user_id=user.id,
        project_id=ds.project_id,
        entity_type="test_case",
        entity_id=case.id,
        action="create",
        summary={
            "dataset_id": ds.id,
            "external_case_key": case.external_case_key,
            "turn_count": len(ordered_turns),
        },
    )
    db.commit()
    dup_fps = _get_duplicate_fingerprints(db, dv.id)
    return _cases_to_responses(db, [case], duplicate_fingerprints=dup_fps)[0]


@router.get("/datasets/{dataset_id}/cases/{case_id}", response_model=TestCaseResponse)
def get_test_case(
    dataset_id: str,
    case_id: str,
    auth: Annotated[tuple[User, UserSession], Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> TestCaseResponse:
    user, _ = auth
    ds = _get_owned_dataset(db, dataset_id, user)
    case = db.get(TestCase, case_id)
    if case is None:
        raise AppError(status_code=404, code="TEST_CASE_NOT_FOUND", message="Test case not found.")
    dv = db.get(DatasetVersion, case.dataset_version_id)
    if dv is None or dv.dataset_id != ds.id:
        raise AppError(status_code=404, code="TEST_CASE_NOT_FOUND", message="Test case not found.")
    dup_fps = _get_duplicate_fingerprints(db, dv.id)
    return _cases_to_responses(db, [case], duplicate_fingerprints=dup_fps)[0]


@router.patch("/datasets/{dataset_id}/cases/{case_id}", response_model=TestCaseResponse)
def update_test_case(
    dataset_id: str,
    case_id: str,
    payload: TestCaseUpdateRequest,
    auth: Annotated[tuple[User, UserSession], Depends(require_session_csrf)],
    db: Annotated[Session, Depends(get_db)],
) -> TestCaseResponse:
    user, _ = auth
    ds = _get_owned_dataset(db, dataset_id, user)
    case = db.get(TestCase, case_id)
    if case is None:
        raise AppError(status_code=404, code="TEST_CASE_NOT_FOUND", message="Test case not found.")
    dv = db.get(DatasetVersion, case.dataset_version_id)
    if dv is None or dv.dataset_id != ds.id:
        raise AppError(status_code=404, code="TEST_CASE_NOT_FOUND", message="Test case not found.")

    _bump_draft_revision_occ(db, dv, expected_revision=payload.expected_draft_revision)

    next_persona = None if payload.clear_persona else (payload.persona_id or case.persona_id)
    next_fixture = None if payload.clear_fixture else (payload.fixture_id or case.fixture_id)
    all_rule_ids = list(payload.rule_version_ids or [])
    if payload.turns is not None:
        seen_turn_indices: set[int] = set()
        for t in payload.turns:
            if t.turn_index in seen_turn_indices:
                raise AppError(
                    status_code=400,
                    code="DUPLICATE_TURN_INDEX",
                    message=f"Duplicate turn_index {t.turn_index}.",
                )
            seen_turn_indices.add(t.turn_index)
            all_rule_ids.extend(t.rule_version_ids)

    _validate_case_references(
        db,
        project_id=ds.project_id,
        persona_id=payload.persona_id if not payload.clear_persona else None,
        fixture_id=payload.fixture_id if not payload.clear_fixture else None,
        rule_version_ids=all_rule_ids,
    )

    if payload.external_case_key is not None:
        case.external_case_key = payload.external_case_key.strip()
    if payload.title is not None:
        case.title = payload.title.strip()
    if payload.lifecycle_status is not None:
        if payload.lifecycle_status == "ready":
            t_count = (
                len(payload.turns)
                if payload.turns is not None
                else (
                    db.execute(
                        select(func.count(TestTurn.id)).where(TestTurn.test_case_id == case.id)
                    ).scalar()
                    or 0
                )
            )
            if t_count < 1:
                raise AppError(
                    status_code=400,
                    code="READY_CASE_REQUIRES_TURN",
                    message="A test case must have at least one turn before marking Ready.",
                )
        case.lifecycle_status = payload.lifecycle_status
    if payload.business_domain is not None:
        case.business_domain = payload.business_domain.strip()
    if payload.clear_persona or payload.persona_id is not None:
        case.persona_id = next_persona
    if payload.clear_fixture or payload.fixture_id is not None:
        case.fixture_id = next_fixture
    if payload.variables is not None:
        case.variables_json = json.dumps(payload.variables, sort_keys=True, ensure_ascii=False)
    if payload.case_expected is not None:
        case.case_expected_json = json.dumps(
            payload.case_expected, sort_keys=True, ensure_ascii=False
        )
    if payload.rule_version_ids is not None:
        existing_links = (
            db.execute(select(TestCaseRuleLink).where(TestCaseRuleLink.test_case_id == case.id))
            .scalars()
            .all()
        )
        for lk in existing_links:
            db.delete(lk)
        db.flush()
        for rid in dict.fromkeys(payload.rule_version_ids):
            db.add(TestCaseRuleLink(test_case_id=case.id, rule_version_id=rid))

    if payload.turns is not None:
        existing_turns = (
            db.execute(select(TestTurn).where(TestTurn.test_case_id == case.id)).scalars().all()
        )
        for et in existing_turns:
            db.delete(et)
        db.flush()
        ordered_turns = sorted(payload.turns, key=lambda item: item.turn_index)
        for t in ordered_turns:
            db.add(
                TestTurn(
                    test_case_id=case.id,
                    turn_index=t.turn_index,
                    input_type=t.input_type,
                    input_payload_json=json.dumps(
                        t.input_payload, sort_keys=True, ensure_ascii=False
                    ),
                    expected_behavior=t.expected_behavior,
                    expected_output_json=(
                        json.dumps(t.expected_output, sort_keys=True, ensure_ascii=False)
                        if t.expected_output is not None
                        else None
                    ),
                    structured_assertions_json=json.dumps(
                        t.structured_assertions, sort_keys=True, ensure_ascii=False
                    ),
                    preconditions_json=json.dumps(
                        t.preconditions, sort_keys=True, ensure_ascii=False
                    ),
                    rule_version_ids_json=json.dumps(list(dict.fromkeys(t.rule_version_ids))),
                )
            )
        db.flush()
        _recompute_case_fingerprint(db, case)

    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise AppError(
            status_code=409,
            code="DUPLICATE_CASE_KEY",
            message="external_case_key already exists in this draft.",
        ) from exc

    record_audit_event(
        db,
        actor_user_id=user.id,
        project_id=ds.project_id,
        entity_type="test_case",
        entity_id=case.id,
        action="update",
        summary={
            "external_case_key": case.external_case_key,
            "lifecycle_status": case.lifecycle_status,
        },
    )
    db.commit()
    dup_fps = _get_duplicate_fingerprints(db, dv.id)
    return _cases_to_responses(db, [case], duplicate_fingerprints=dup_fps)[0]


@router.delete("/datasets/{dataset_id}/cases/{case_id}", response_model=TestCaseResponse)
def archive_test_case(
    dataset_id: str,
    case_id: str,
    auth: Annotated[tuple[User, UserSession], Depends(require_session_csrf)],
    db: Annotated[Session, Depends(get_db)],
) -> TestCaseResponse:
    user, _ = auth
    ds = _get_owned_dataset(db, dataset_id, user)
    case = db.get(TestCase, case_id)
    if case is None:
        raise AppError(status_code=404, code="TEST_CASE_NOT_FOUND", message="Test case not found.")
    dv = db.get(DatasetVersion, case.dataset_version_id)
    if dv is None or dv.dataset_id != ds.id:
        raise AppError(status_code=404, code="TEST_CASE_NOT_FOUND", message="Test case not found.")

    _bump_draft_revision_occ(db, dv)
    case.lifecycle_status = "archived"
    record_audit_event(
        db,
        actor_user_id=user.id,
        project_id=ds.project_id,
        entity_type="test_case",
        entity_id=case.id,
        action="archive",
        summary={"external_case_key": case.external_case_key},
    )
    db.commit()
    dup_fps = _get_duplicate_fingerprints(db, dv.id)
    return _cases_to_responses(db, [case], duplicate_fingerprints=dup_fps)[0]


# --- Test Turns CRUD (P3.03-04) ---


def _get_owned_case_and_version(
    db: Session, case_id: str, user: User
) -> tuple[Dataset, DatasetVersion, TestCase]:
    case = db.get(TestCase, case_id)
    if case is None:
        raise AppError(status_code=404, code="TEST_CASE_NOT_FOUND", message="Test case not found.")
    ds, dv = _get_owned_dataset_version(db, case.dataset_version_id, user)
    return ds, dv, case


@router.get("/cases/{case_id}/turns", response_model=list[TestTurnResponse])
def list_case_turns(
    case_id: str,
    auth: Annotated[tuple[User, UserSession], Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[TestTurnResponse]:
    user, _ = auth
    _, _, case = _get_owned_case_and_version(db, case_id, user)
    turns = (
        db.execute(
            select(TestTurn)
            .where(TestTurn.test_case_id == case.id)
            .order_by(TestTurn.turn_index.asc())
        )
        .scalars()
        .all()
    )
    return [_turn_to_response(t) for t in turns]


@router.post("/cases/{case_id}/turns", response_model=TestTurnResponse, status_code=201)
def create_case_turn(
    case_id: str,
    payload: TestTurnInput,
    auth: Annotated[tuple[User, UserSession], Depends(require_session_csrf)],
    db: Annotated[Session, Depends(get_db)],
) -> TestTurnResponse:
    user, _ = auth
    ds, dv, case = _get_owned_case_and_version(db, case_id, user)
    _bump_draft_revision_occ(db, dv)
    _validate_case_references(
        db,
        project_id=ds.project_id,
        persona_id=None,
        fixture_id=None,
        rule_version_ids=payload.rule_version_ids,
    )
    turn = TestTurn(
        test_case_id=case.id,
        turn_index=payload.turn_index,
        input_type=payload.input_type,
        input_payload_json=json.dumps(payload.input_payload, sort_keys=True, ensure_ascii=False),
        expected_behavior=payload.expected_behavior,
        expected_output_json=(
            json.dumps(payload.expected_output, sort_keys=True, ensure_ascii=False)
            if payload.expected_output is not None
            else None
        ),
        structured_assertions_json=json.dumps(
            payload.structured_assertions, sort_keys=True, ensure_ascii=False
        ),
        preconditions_json=json.dumps(payload.preconditions, sort_keys=True, ensure_ascii=False),
        rule_version_ids_json=json.dumps(list(dict.fromkeys(payload.rule_version_ids))),
    )
    db.add(turn)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise AppError(
            status_code=409,
            code="DUPLICATE_TURN_INDEX",
            message=f"turn_index {payload.turn_index} already exists on this case.",
        ) from exc

    _recompute_case_fingerprint(db, case)
    record_audit_event(
        db,
        actor_user_id=user.id,
        project_id=ds.project_id,
        entity_type="test_turn",
        entity_id=turn.id,
        action="create",
        summary={"case_id": case.id, "turn_index": turn.turn_index},
    )
    db.commit()
    db.refresh(turn)
    return _turn_to_response(turn)


@router.patch("/cases/{case_id}/turns/{turn_id}", response_model=TestTurnResponse)
def update_case_turn(
    case_id: str,
    turn_id: str,
    payload: TestTurnUpdateRequest,
    auth: Annotated[tuple[User, UserSession], Depends(require_session_csrf)],
    db: Annotated[Session, Depends(get_db)],
) -> TestTurnResponse:
    user, _ = auth
    ds, dv, case = _get_owned_case_and_version(db, case_id, user)
    turn = db.get(TestTurn, turn_id)
    if turn is None or turn.test_case_id != case.id:
        raise AppError(status_code=404, code="TEST_TURN_NOT_FOUND", message="Test turn not found.")

    _bump_draft_revision_occ(db, dv, expected_revision=payload.expected_draft_revision)
    if payload.rule_version_ids is not None:
        _validate_case_references(
            db,
            project_id=ds.project_id,
            persona_id=None,
            fixture_id=None,
            rule_version_ids=payload.rule_version_ids,
        )
        turn.rule_version_ids_json = json.dumps(list(dict.fromkeys(payload.rule_version_ids)))
    if payload.turn_index is not None:
        turn.turn_index = payload.turn_index
    if payload.input_type is not None:
        turn.input_type = payload.input_type
    if payload.input_payload is not None:
        turn.input_payload_json = json.dumps(
            payload.input_payload, sort_keys=True, ensure_ascii=False
        )
    if payload.expected_behavior is not None:
        turn.expected_behavior = payload.expected_behavior
    if payload.expected_output is not None:
        turn.expected_output_json = json.dumps(
            payload.expected_output, sort_keys=True, ensure_ascii=False
        )
    if payload.structured_assertions is not None:
        turn.structured_assertions_json = json.dumps(
            payload.structured_assertions, sort_keys=True, ensure_ascii=False
        )
    if payload.preconditions is not None:
        turn.preconditions_json = json.dumps(
            payload.preconditions, sort_keys=True, ensure_ascii=False
        )

    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise AppError(
            status_code=409,
            code="DUPLICATE_TURN_INDEX",
            message="turn_index conflicts with an existing turn.",
        ) from exc

    _recompute_case_fingerprint(db, case)
    record_audit_event(
        db,
        actor_user_id=user.id,
        project_id=ds.project_id,
        entity_type="test_turn",
        entity_id=turn.id,
        action="update",
        summary={"case_id": case.id, "turn_index": turn.turn_index},
    )
    db.commit()
    db.refresh(turn)
    return _turn_to_response(turn)


@router.delete("/cases/{case_id}/turns/{turn_id}", status_code=204)
def delete_case_turn(
    case_id: str,
    turn_id: str,
    auth: Annotated[tuple[User, UserSession], Depends(require_session_csrf)],
    db: Annotated[Session, Depends(get_db)],
) -> Response:
    user, _ = auth
    ds, dv, case = _get_owned_case_and_version(db, case_id, user)
    turn = db.get(TestTurn, turn_id)
    if turn is None or turn.test_case_id != case.id:
        raise AppError(status_code=404, code="TEST_TURN_NOT_FOUND", message="Test turn not found.")

    _bump_draft_revision_occ(db, dv)
    remaining = (
        db.execute(select(func.count(TestTurn.id)).where(TestTurn.test_case_id == case.id)).scalar()
        or 0
    )
    if remaining <= 1:
        raise AppError(
            status_code=400,
            code="CASE_REQUIRES_AT_LEAST_ONE_TURN",
            message="A test case must retain at least one turn.",
        )

    db.delete(turn)
    db.flush()
    _recompute_case_fingerprint(db, case)
    record_audit_event(
        db,
        actor_user_id=user.id,
        project_id=ds.project_id,
        entity_type="test_turn",
        entity_id=turn_id,
        action="delete",
        summary={"case_id": case.id},
    )
    db.commit()
    return Response(status_code=204)


# --- Exact Duplicates Detection (P3.11, DT14) ---


@router.get(
    "/dataset-versions/{ver_id}/duplicates",
    response_model=list[ExactDuplicateGroupResponse],
)
def list_exact_duplicates(
    ver_id: str,
    auth: Annotated[tuple[User, UserSession], Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[ExactDuplicateGroupResponse]:
    user, _ = auth
    _, dv = _get_owned_dataset_version(db, ver_id, user)
    dup_fps = _get_duplicate_fingerprints(db, dv.id)
    if not dup_fps:
        return []
    cases = (
        db.execute(
            select(TestCase)
            .where(
                TestCase.dataset_version_id == dv.id,
                TestCase.input_fingerprint.in_(dup_fps),
            )
            .order_by(TestCase.input_fingerprint.asc(), TestCase.external_case_key.asc())
        )
        .scalars()
        .all()
    )
    groups: dict[str, list[TestCase]] = {}
    for c in cases:
        groups.setdefault(c.input_fingerprint, []).append(c)
    return [
        ExactDuplicateGroupResponse(
            input_fingerprint=fp,
            case_ids=[c.id for c in items],
            external_case_keys=[c.external_case_key for c in items],
            count=len(items),
        )
        for fp, items in groups.items()
    ]


# --- Import Template, Preview (Scoped Expiring Token), Commit (Atomic) & Export (P3.05-06) ---


@router.get("/datasets/import/template")
def download_import_template(
    auth: Annotated[tuple[User, UserSession], Depends(get_current_auth)],
    format: ImportFormatLiteral = "xlsx",
) -> Response:
    _ = auth
    raw_bytes, content_type, filename = generate_import_template(format)
    return Response(
        content=raw_bytes,
        media_type=content_type,
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "X-Content-Type-Options": "nosniff",
        },
    )


_VERSIONED_REF_RE = re.compile(r"^(.+?)@v(\d+)(?:#doc:([^\s]+))?$")


def _resolve_rule_ref_strict(
    db: Session,
    *,
    project_id: str,
    raw_ref: str,
    resolutions: dict[str, str],
) -> tuple[str | None, str | None, str | None]:
    """Resolve an exact rule reference to (rule_version_id, error_code, error_message).

    Never silently remaps to latest active version or drops unknown/revoked/cross-project refs.
    """
    ref = resolutions.get(raw_ref, raw_ref).strip()
    if not ref:
        return None, None, None

    rv: RuleVersion | None = None
    if ref.startswith("id:"):
        target_id = ref[3:].strip()
        rv = db.get(RuleVersion, target_id)
        if rv is None:
            return None, "UNKNOWN_RULE_REF", f"Rule reference '{raw_ref}' was not found."
        if rv.project_id != project_id:
            return (
                None,
                "CROSS_PROJECT_REF",
                f"Rule reference '{raw_ref}' belongs to another project.",
            )
    else:
        m = _VERSIONED_REF_RE.match(ref)
        if m:
            code, ver_str, doc_ver_id = m.group(1).strip(), m.group(2), m.group(3)
            ver_num = int(ver_str)
            stmt = select(RuleVersion).where(
                RuleVersion.project_id == project_id,
                RuleVersion.rule_code == code,
                RuleVersion.version_number == ver_num,
            )
            if doc_ver_id:
                stmt = stmt.where(RuleVersion.document_version_id == doc_ver_id)
            rv = db.execute(stmt).scalars().first()
            if rv is None:
                # Check if rule_code@vN exists in another project
                other = (
                    db.execute(
                        select(RuleVersion).where(
                            RuleVersion.rule_code == code,
                            RuleVersion.version_number == ver_num,
                        )
                    )
                    .scalars()
                    .first()
                )
                if other is not None and other.project_id != project_id:
                    return (
                        None,
                        "CROSS_PROJECT_REF",
                        f"Rule reference '{raw_ref}' belongs to another project.",
                    )
                return None, "UNKNOWN_RULE_REF", f"Rule reference '{raw_ref}' was not found."
        else:
            # Check raw UUID first
            by_id = db.get(RuleVersion, ref)
            if by_id is not None:
                if by_id.project_id != project_id:
                    return (
                        None,
                        "CROSS_PROJECT_REF",
                        f"Rule reference '{raw_ref}' belongs to another project.",
                    )
                rv = by_id
            else:
                matches = (
                    db.execute(
                        select(RuleVersion).where(
                            RuleVersion.project_id == project_id,
                            RuleVersion.rule_code == ref,
                        )
                    )
                    .scalars()
                    .all()
                )
                if not matches:
                    return None, "UNKNOWN_RULE_REF", f"Rule reference '{raw_ref}' was not found."
                active_matches = [r for r in matches if r.is_active]
                if len(active_matches) > 1:
                    return (
                        None,
                        "AMBIGUOUS_RULE_VERSION",
                        f"Rule '{raw_ref}' has {len(active_matches)} active versions; "
                        "specify exact version (e.g. CODE@v1).",
                    )
                rv = active_matches[0] if len(active_matches) == 1 else matches[0]

    assert rv is not None
    if not rv.is_active:
        return (
            None,
            "INACTIVE_RULE_REF",
            f"Rule '{rv.rule_code}@v{rv.version_number}' is inactive.",
        )
    doc_ver = db.get(DocumentVersion, rv.document_version_id)
    if doc_ver is None or doc_ver.status != "active":
        return (
            None,
            "REVOKED_RULE_REF",
            f"DocumentVersion for rule '{rv.rule_code}@v{rv.version_number}' is revoked.",
        )
    return rv.id, None, None


def _resolve_persona_ref_strict(
    db: Session,
    *,
    project_id: str,
    raw_ref: str | None,
    resolutions: dict[str, str],
) -> tuple[str | None, str | None, str | None]:
    if not raw_ref:
        return None, None, None
    ref = resolutions.get(raw_ref, raw_ref).strip()
    if not ref:
        return None, None, None

    p: Persona | None = None
    if ref.startswith("id:"):
        p = db.get(Persona, ref[3:].strip())
    else:
        m = _VERSIONED_REF_RE.match(ref)
        if m:
            p = (
                db.execute(
                    select(Persona).where(
                        Persona.project_id == project_id,
                        Persona.persona_key == m.group(1).strip(),
                        Persona.version_number == int(m.group(2)),
                    )
                )
                .scalars()
                .first()
            )
            if p is None:
                other_p = (
                    db.execute(
                        select(Persona).where(
                            Persona.persona_key == m.group(1).strip(),
                            Persona.version_number == int(m.group(2)),
                        )
                    )
                    .scalars()
                    .first()
                )
                if other_p is not None and other_p.project_id != project_id:
                    return (
                        None,
                        "CROSS_PROJECT_REF",
                        f"Persona '{raw_ref}' belongs to another project.",
                    )
        else:
            by_id = db.get(Persona, ref)
            if by_id is not None:
                p = by_id
            else:
                matches = (
                    db.execute(
                        select(Persona).where(
                            Persona.project_id == project_id,
                            Persona.persona_key == ref,
                        )
                    )
                    .scalars()
                    .all()
                )
                active_m = [x for x in matches if x.status == "active"]
                if len(active_m) > 1:
                    return (
                        None,
                        "AMBIGUOUS_PERSONA_VERSION",
                        f"Persona '{raw_ref}' has multiple active versions; specify key@vN.",
                    )
                p = active_m[0] if active_m else (matches[0] if matches else None)

    if p is None:
        return None, "UNKNOWN_PERSONA_REF", f"Persona reference '{raw_ref}' was not found."
    if p.project_id != project_id:
        return None, "CROSS_PROJECT_REF", f"Persona '{raw_ref}' belongs to another project."
    if p.status != "active":
        return (
            None,
            "ARCHIVED_PERSONA_REF",
            f"Persona '{p.persona_key}@v{p.version_number}' is archived.",
        )
    return p.id, None, None


def _resolve_fixture_ref_strict(
    db: Session,
    *,
    project_id: str,
    raw_ref: str | None,
    resolutions: dict[str, str],
) -> tuple[str | None, str | None, str | None]:
    if not raw_ref:
        return None, None, None
    ref = resolutions.get(raw_ref, raw_ref).strip()
    if not ref:
        return None, None, None

    f: Fixture | None = None
    if ref.startswith("id:"):
        f = db.get(Fixture, ref[3:].strip())
    else:
        m = _VERSIONED_REF_RE.match(ref)
        if m:
            f = (
                db.execute(
                    select(Fixture).where(
                        Fixture.project_id == project_id,
                        Fixture.fixture_key == m.group(1).strip(),
                        Fixture.version_number == int(m.group(2)),
                    )
                )
                .scalars()
                .first()
            )
        else:
            by_id = db.get(Fixture, ref)
            if by_id is not None:
                f = by_id
            else:
                matches = (
                    db.execute(
                        select(Fixture).where(
                            Fixture.project_id == project_id,
                            Fixture.fixture_key == ref,
                        )
                    )
                    .scalars()
                    .all()
                )
                active_m = [x for x in matches if x.status == "active"]
                if len(active_m) > 1:
                    return (
                        None,
                        "AMBIGUOUS_FIXTURE_VERSION",
                        f"Fixture '{raw_ref}' has multiple active versions; specify key@vN.",
                    )
                f = active_m[0] if active_m else (matches[0] if matches else None)

    if f is None:
        return None, "UNKNOWN_FIXTURE_REF", f"Fixture reference '{raw_ref}' was not found."
    if f.project_id != project_id:
        return None, "CROSS_PROJECT_REF", f"Fixture '{raw_ref}' belongs to another project."
    if f.status != "active":
        return (
            None,
            "ARCHIVED_FIXTURE_REF",
            f"Fixture '{f.fixture_key}@v{f.version_number}' is archived.",
        )
    return f.id, None, None


@router.post("/datasets/{dataset_id}/import/preview", response_model=ImportPreviewResponse)
def preview_dataset_import(
    dataset_id: str,
    payload: ImportPreviewRequest,
    auth: Annotated[tuple[User, UserSession], Depends(require_session_csrf)],
    db: Annotated[Session, Depends(get_db)],
) -> ImportPreviewResponse:
    user, _ = auth
    ds = _get_owned_dataset(db, dataset_id, user)
    if not ds.current_draft_version_id:
        raise AppError(
            status_code=409,
            code="DATASET_VERSION_IMMUTABLE",
            message="Dataset has no active draft to import into.",
        )
    dv = db.get(DatasetVersion, ds.current_draft_version_id)
    assert dv is not None
    _ensure_mutable_draft(dv)

    try:
        raw_bytes = base64.b64decode(payload.content_base64, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise AppError(
            status_code=400,
            code="IMPORT_INVALID_BASE64",
            message="Uploaded import payload is not valid base64.",
        ) from exc

    existing_fps = {
        str(r[0])
        for r in db.execute(
            select(TestCase.input_fingerprint).where(
                TestCase.dataset_version_id == dv.id,
                TestCase.input_fingerprint != "",
            )
        ).all()
    }

    try:
        preview = parse_and_validate_import(
            raw_bytes=raw_bytes,
            fmt=payload.format,
            column_mapping=payload.column_mapping,
            existing_fingerprints=existing_fps,
            max_bytes=MAX_IMPORT_BYTES,
        )
    except DatasetImportError as exc:
        raise AppError(status_code=400, code=exc.code, message=exc.message) from exc

    # Strict resolution of RuleVersion, Persona, and Fixture references (R02, R04, P31-AC04/05)
    resolutions = payload.ref_resolutions or {}
    unresolved_refs: list[ImportRowErrorResponse] = []
    combined_errors: list[ImportRowErrorResponse] = [
        ImportRowErrorResponse(
            row_number=e.row_number,
            case_key=e.case_key,
            field=e.field,
            code=e.code,
            message=e.message,
        )
        for e in preview.row_errors
    ]
    resolved_valid_payloads: list[dict[str, Any]] = []
    resolved_valid_summaries: list[ImportPreviewCaseSummary] = []
    extra_invalid_rows: set[int] = set()

    for c in preview.valid_cases:
        case_row_no = c.row_numbers[0] if c.row_numbers else 1
        case_ref_failed = False

        persona_id, p_err_code, p_err_msg = _resolve_persona_ref_strict(
            db, project_id=ds.project_id, raw_ref=c.persona_ref, resolutions=resolutions
        )
        if p_err_code and p_err_msg:
            case_ref_failed = True
            err_item = ImportRowErrorResponse(
                row_number=case_row_no,
                case_key=c.external_case_key,
                field="persona_ref",
                code=p_err_code,
                message=p_err_msg,
            )
            unresolved_refs.append(err_item)
            combined_errors.append(err_item)

        fixture_id, f_err_code, f_err_msg = _resolve_fixture_ref_strict(
            db, project_id=ds.project_id, raw_ref=c.fixture_ref, resolutions=resolutions
        )
        if f_err_code and f_err_msg:
            case_ref_failed = True
            err_item = ImportRowErrorResponse(
                row_number=case_row_no,
                case_key=c.external_case_key,
                field="fixture_ref",
                code=f_err_code,
                message=f_err_msg,
            )
            unresolved_refs.append(err_item)
            combined_errors.append(err_item)

        resolved_case_rids: list[str] = []
        for rref in c.case_rule_refs:
            rid, r_err_code, r_err_msg = _resolve_rule_ref_strict(
                db, project_id=ds.project_id, raw_ref=rref, resolutions=resolutions
            )
            if r_err_code and r_err_msg:
                case_ref_failed = True
                err_item = ImportRowErrorResponse(
                    row_number=case_row_no,
                    case_key=c.external_case_key,
                    field="case_rule_refs",
                    code=r_err_code,
                    message=r_err_msg,
                )
                unresolved_refs.append(err_item)
                combined_errors.append(err_item)
            elif rid:
                resolved_case_rids.append(rid)

        resolved_turns_payload: list[dict[str, Any]] = []
        for idx_t, t in enumerate(c.turns):
            turn_row_no = c.row_numbers[idx_t] if idx_t < len(c.row_numbers) else case_row_no
            resolved_turn_rids: list[str] = []
            for tref in t.turn_rule_refs:
                rid, r_err_code, r_err_msg = _resolve_rule_ref_strict(
                    db, project_id=ds.project_id, raw_ref=tref, resolutions=resolutions
                )
                if r_err_code and r_err_msg:
                    case_ref_failed = True
                    err_item = ImportRowErrorResponse(
                        row_number=turn_row_no,
                        case_key=c.external_case_key,
                        field="turn_rule_refs",
                        code=r_err_code,
                        message=r_err_msg,
                    )
                    unresolved_refs.append(err_item)
                    combined_errors.append(err_item)
                elif rid:
                    resolved_turn_rids.append(rid)
            t_dict = t.model_dump()
            t_dict["resolved_turn_rule_ids"] = list(dict.fromkeys(resolved_turn_rids))
            resolved_turns_payload.append(t_dict)

        if case_ref_failed:
            extra_invalid_rows.update(c.row_numbers or [case_row_no])
            continue

        c_dict = c.model_dump()
        c_dict["resolved_persona_id"] = persona_id
        c_dict["resolved_fixture_id"] = fixture_id
        c_dict["resolved_case_rule_ids"] = list(dict.fromkeys(resolved_case_rids))
        c_dict["turns"] = resolved_turns_payload
        resolved_valid_payloads.append(c_dict)
        resolved_valid_summaries.append(
            ImportPreviewCaseSummary(
                external_case_key=c.external_case_key,
                title=c.title,
                lifecycle_status=c.lifecycle_status,
                business_domain=c.business_domain,
                turn_count=len(c.turns),
                input_fingerprint=c.input_fingerprint,
                is_duplicate_in_file=c.is_duplicate_in_file,
                is_duplicate_in_dataset=c.is_duplicate_in_dataset,
            )
        )

    # Strict resolution of dataset-level default_persona_ref (F01 / IA31-01)
    imported_dp_ref = preview.default_persona_ref
    imported_dp_id: str | None = None
    dp_unresolved = False
    if imported_dp_ref:
        dp_id, dp_err_code, dp_err_msg = _resolve_persona_ref_strict(
            db, project_id=ds.project_id, raw_ref=imported_dp_ref, resolutions=resolutions
        )
        if dp_err_code and dp_err_msg:
            dp_unresolved = True
            err_item = ImportRowErrorResponse(
                row_number=1,
                case_key=None,
                field="dataset_default_persona_ref",
                code=dp_err_code,
                message=dp_err_msg,
            )
            unresolved_refs.append(err_item)
            combined_errors.append(err_item)
        else:
            imported_dp_id = dp_id

    default_persona_conflict = bool(
        imported_dp_id is not None
        and dv.default_persona_id is not None
        and imported_dp_id != dv.default_persona_id
    )
    warnings = list(preview.warnings)
    if default_persona_conflict:
        warnings.append(
            "Imported dataset default persona differs from current dataset default persona; "
            "explicit confirmation (overwrite_default or keep_existing) is required before commit."
        )

    # Dataset-level variables metadata diff & conflict detection (T01 / T02 / H01 / H02)
    current_ds_vars = _json_loads_dict(dv.variables_json)
    imported_ds_vars = preview.dataset_variables
    dp_metadata_invalid = any(e.field == "dataset_default_persona_ref" for e in preview.row_errors)
    ds_vars_metadata_invalid = any(e.field == "dataset_variables" for e in preview.row_errors)
    dataset_variables_conflict = bool(
        imported_ds_vars is not None
        and bool(current_ds_vars)
        and not json_semantic_equal(imported_ds_vars, current_ds_vars)
    )
    ds_vars_diff: dict[str, list[str]] = {}
    if imported_ds_vars is not None:
        imp_keys = set(imported_ds_vars.keys())
        cur_keys = set(current_ds_vars.keys())
        ds_vars_diff = {
            "added": sorted(imp_keys - cur_keys),
            "removed": sorted(cur_keys - imp_keys),
            "changed": sorted(
                k
                for k in (imp_keys & cur_keys)
                if not json_semantic_equal(imported_ds_vars[k], current_ds_vars[k])
            ),
        }
    if dataset_variables_conflict:
        warnings.append(
            "Imported dataset variables differ from current dataset variables; "
            "explicit confirmation (keep_existing, overwrite_variables, "
            "merge_prefer_imported, or merge_prefer_existing) is required before commit."
        )

    total_invalid_rows = preview.invalid_row_count + len(extra_invalid_rows)
    preview_token: str | None = None
    expires_at: datetime | None = None
    if (
        resolved_valid_payloads
        and not dp_unresolved
        and not dp_metadata_invalid
        and not ds_vars_metadata_invalid
    ):
        raw_token = f"imp_{secrets.token_urlsafe(32)}"
        token_hash = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
        mapping_hash = hashlib.sha256(
            json.dumps(
                {"mapping": preview.applied_mapping, "resolutions": resolutions},
                sort_keys=True,
            ).encode("utf-8")
        ).hexdigest()
        expires_at = _utcnow() + timedelta(minutes=_PREVIEW_TOKEN_TTL_MINUTES)

        token_row = DatasetImportPreview(
            token_hash=token_hash,
            user_id=user.id,
            project_id=ds.project_id,
            dataset_id=ds.id,
            dataset_version_id=dv.id,
            expected_draft_revision=dv.draft_revision,
            format=payload.format,
            mapping_hash=mapping_hash,
            payload_sha256=preview.payload_sha256,
            valid_cases_json=json.dumps(resolved_valid_payloads, ensure_ascii=False),
            summary_json=json.dumps(
                {
                    "total_rows": preview.total_rows,
                    "valid_case_count": len(resolved_valid_payloads),
                    "invalid_row_count": total_invalid_rows,
                    "duplicate_count": preview.duplicate_count,
                    "imported_default_persona_ref": imported_dp_ref,
                    "imported_default_persona_id": imported_dp_id,
                    "has_imported_dataset_variables": imported_ds_vars is not None,
                    "imported_dataset_variables": imported_ds_vars,
                },
                ensure_ascii=False,
            ),
            expires_at=expires_at,
        )
        db.add(token_row)
        db.commit()
        preview_token = raw_token

    return ImportPreviewResponse(
        preview_token=preview_token,
        expires_at=expires_at,
        dataset_version_id=dv.id,
        expected_draft_revision=dv.draft_revision,
        format=preview.format,
        payload_sha256=preview.payload_sha256,
        total_rows=preview.total_rows,
        valid_case_count=len(resolved_valid_payloads),
        invalid_row_count=total_invalid_rows,
        duplicate_count=preview.duplicate_count,
        imported_default_persona_ref=imported_dp_ref,
        imported_default_persona_id=imported_dp_id,
        current_default_persona_id=dv.default_persona_id,
        default_persona_conflict=default_persona_conflict,
        default_persona_action_required=default_persona_conflict,
        imported_dataset_variables=imported_ds_vars,
        current_dataset_variables=current_ds_vars,
        dataset_variables_conflict=dataset_variables_conflict,
        dataset_variables_action_required=dataset_variables_conflict,
        dataset_variables_diff=ds_vars_diff,
        detected_columns=preview.detected_columns,
        applied_mapping=preview.applied_mapping,
        warnings=warnings,
        valid_cases=resolved_valid_summaries,
        row_errors=combined_errors,
        unresolved_refs=unresolved_refs,
    )


@router.post("/datasets/{dataset_id}/import/commit", response_model=ImportCommitResponse)
def commit_dataset_import(
    dataset_id: str,
    payload: ImportCommitRequest,
    auth: Annotated[tuple[User, UserSession], Depends(require_session_csrf)],
    db: Annotated[Session, Depends(get_db)],
) -> ImportCommitResponse:
    user, _ = auth
    ds = _get_owned_dataset(db, dataset_id, user)

    token_hash = hashlib.sha256(payload.preview_token.encode("utf-8")).hexdigest()
    preview_row = (
        db.execute(
            select(DatasetImportPreview).where(DatasetImportPreview.token_hash == token_hash)
        )
        .scalars()
        .first()
    )
    if preview_row is None:
        raise AppError(
            status_code=400,
            code="IMPORT_TOKEN_INVALID",
            message="Import preview token is invalid or tampered.",
        )
    if (
        preview_row.user_id != user.id
        or preview_row.project_id != ds.project_id
        or preview_row.dataset_id != ds.id
    ):
        raise AppError(
            status_code=403,
            code="IMPORT_TOKEN_SCOPE_MISMATCH",
            message="Import preview token does not match the current user, project, or dataset.",
        )
    if preview_row.consumed_at is not None:
        raise AppError(
            status_code=409,
            code="IMPORT_TOKEN_REPLAYED",
            message="Import preview token has already been consumed.",
        )

    now = _utcnow()
    exp = preview_row.expires_at
    if exp.tzinfo is None:
        exp = exp.replace(tzinfo=UTC)
    if exp < now:
        raise AppError(
            status_code=410,
            code="IMPORT_TOKEN_EXPIRED",
            message="Import preview token has expired; please run preview again.",
        )

    dv = db.get(DatasetVersion, preview_row.dataset_version_id)
    if dv is None or dv.dataset_id != ds.id:
        raise AppError(
            status_code=404,
            code="DATASET_VERSION_NOT_FOUND",
            message="Target draft version no longer exists.",
        )

    # Validate dataset default_persona_id policy BEFORE consuming token (F01 / IA31-01)
    summary_meta = _json_loads_dict(preview_row.summary_json)
    imported_dp_id = summary_meta.get("imported_default_persona_id")
    if isinstance(imported_dp_id, str) and imported_dp_id:
        if dv.default_persona_id is not None and dv.default_persona_id != imported_dp_id:
            if payload.default_persona_policy == "apply_if_unset":
                raise AppError(
                    status_code=409,
                    code="DEFAULT_PERSONA_CONFLICT",
                    message=(
                        "Dataset already has a different default persona. Explicitly choose "
                        "default_persona_policy='overwrite_default' or 'keep_existing'."
                    ),
                )
        if payload.default_persona_policy != "keep_existing" and (
            dv.default_persona_id is None or payload.default_persona_policy == "overwrite_default"
        ):
            _validate_case_references(
                db,
                project_id=ds.project_id,
                persona_id=imported_dp_id,
                fixture_id=None,
                rule_version_ids=[],
            )

    # Validate dataset_variables policy BEFORE consuming token (T01 / T02 / H01)
    has_imported_ds_vars = bool(summary_meta.get("has_imported_dataset_variables"))
    imported_ds_vars = summary_meta.get("imported_dataset_variables")
    current_ds_vars = _json_loads_dict(dv.variables_json)
    if (
        has_imported_ds_vars
        and isinstance(imported_ds_vars, dict)
        and bool(current_ds_vars)
        and not json_semantic_equal(imported_ds_vars, current_ds_vars)
        and payload.dataset_variables_policy == "apply_if_unset"
    ):
        raise AppError(
            status_code=409,
            code="DATASET_VARIABLES_CONFLICT",
            message=(
                "Dataset already has different variables. Explicitly choose "
                "dataset_variables_policy='keep_existing', 'overwrite_variables', "
                "'merge_prefer_imported', or 'merge_prefer_existing'."
            ),
        )

    # Atomic single-use claim on token + OCC bump on draft_revision
    consume_res = db.execute(
        update(DatasetImportPreview)
        .where(
            DatasetImportPreview.id == preview_row.id,
            DatasetImportPreview.consumed_at.is_(None),
        )
        .values(consumed_at=now)
    )
    if consume_res.rowcount != 1:  # type: ignore[attr-defined]
        db.rollback()
        raise AppError(
            status_code=409,
            code="IMPORT_TOKEN_REPLAYED",
            message="Import preview token has already been consumed.",
        )

    new_rev = _bump_draft_revision_occ(
        db, dv, expected_revision=preview_row.expected_draft_revision
    )

    if isinstance(imported_dp_id, str) and imported_dp_id:
        if dv.default_persona_id is None and payload.default_persona_policy in (
            "apply_if_unset",
            "overwrite_default",
        ):
            dv.default_persona_id = imported_dp_id
        elif (
            dv.default_persona_id is not None
            and dv.default_persona_id != imported_dp_id
            and payload.default_persona_policy == "overwrite_default"
        ):
            dv.default_persona_id = imported_dp_id

    if has_imported_ds_vars and isinstance(imported_ds_vars, dict):
        if payload.dataset_variables_policy == "apply_if_unset":
            if not current_ds_vars:
                dv.variables_json = json.dumps(imported_ds_vars, sort_keys=True, ensure_ascii=False)
        elif payload.dataset_variables_policy == "overwrite_variables":
            dv.variables_json = json.dumps(imported_ds_vars, sort_keys=True, ensure_ascii=False)
        elif payload.dataset_variables_policy == "merge_prefer_imported":
            merged = {**current_ds_vars, **imported_ds_vars}
            dv.variables_json = json.dumps(merged, sort_keys=True, ensure_ascii=False)
        elif payload.dataset_variables_policy == "merge_prefer_existing":
            merged = {**imported_ds_vars, **current_ds_vars}
            dv.variables_json = json.dumps(merged, sort_keys=True, ensure_ascii=False)
        # keep_existing -> leave dv.variables_json untouched

    existing_keys = {
        str(r[0])
        for r in db.execute(
            select(TestCase.external_case_key).where(TestCase.dataset_version_id == dv.id)
        ).all()
    }
    valid_cases = json.loads(preview_row.valid_cases_json)
    imported_ids: list[str] = []
    skipped_dups = 0

    try:
        for item in valid_cases:
            if payload.skip_duplicates and (
                item.get("is_duplicate_in_file") or item.get("is_duplicate_in_dataset")
            ):
                skipped_dups += 1
                continue
            ext_key = str(item["external_case_key"]).strip()
            if ext_key in existing_keys:
                suffix = 1
                while f"{ext_key}__{suffix}" in existing_keys:
                    suffix += 1
                ext_key = f"{ext_key}__{suffix}"
            existing_keys.add(ext_key)

            case = TestCase(
                dataset_version_id=dv.id,
                external_case_key=ext_key,
                title=str(item["title"]).strip(),
                lifecycle_status=str(item.get("lifecycle_status", "draft")),
                business_domain=str(item.get("business_domain", "")),
                persona_id=item.get("resolved_persona_id"),
                fixture_id=item.get("resolved_fixture_id"),
                variables_json=json.dumps(
                    item.get("variables") or {}, sort_keys=True, ensure_ascii=False
                ),
                case_expected_json=json.dumps(
                    item.get("case_expected") or {}, sort_keys=True, ensure_ascii=False
                ),
                input_fingerprint=str(item.get("input_fingerprint", "")),
            )
            db.add(case)
            db.flush()
            imported_ids.append(case.id)

            case_rule_ids = [str(rid) for rid in (item.get("resolved_case_rule_ids") or []) if rid]
            for rid in dict.fromkeys(case_rule_ids):
                db.add(TestCaseRuleLink(test_case_id=case.id, rule_version_id=rid))

            for t in item.get("turns") or []:
                turn_rule_ids = [str(rid) for rid in (t.get("resolved_turn_rule_ids") or []) if rid]
                db.add(
                    TestTurn(
                        test_case_id=case.id,
                        turn_index=int(t["turn_index"]),
                        input_type=str(t.get("input_type", "text")),
                        input_payload_json=json.dumps(
                            t.get("input_payload") or {}, sort_keys=True, ensure_ascii=False
                        ),
                        expected_behavior=str(t.get("expected_behavior") or ""),
                        expected_output_json=(
                            json.dumps(t["expected_output"], sort_keys=True, ensure_ascii=False)
                            if t.get("expected_output") is not None
                            else None
                        ),
                        structured_assertions_json=json.dumps(
                            t.get("structured_assertions") or [], sort_keys=True, ensure_ascii=False
                        ),
                        preconditions_json=json.dumps(
                            t.get("preconditions") or {}, sort_keys=True, ensure_ascii=False
                        ),
                        rule_version_ids_json=json.dumps(list(dict.fromkeys(turn_rule_ids))),
                    )
                )

        record_audit_event(
            db,
            actor_user_id=user.id,
            project_id=ds.project_id,
            entity_type="dataset_version",
            entity_id=dv.id,
            action="import_commit",
            summary={
                "format": preview_row.format,
                "payload_sha256": preview_row.payload_sha256,
                "imported_case_count": len(imported_ids),
                "skipped_duplicate_count": skipped_dups,
                "new_draft_revision": new_rev,
            },
        )
        db.commit()
    except Exception as exc:
        db.rollback()
        if isinstance(exc, AppError):
            raise
        raise AppError(
            status_code=500,
            code="IMPORT_COMMIT_FAILED",
            message="Atomic import commit failed; no cases were written.",
        ) from exc

    return ImportCommitResponse(
        dataset_id=ds.id,
        dataset_version_id=dv.id,
        new_draft_revision=new_rev,
        imported_case_count=len(imported_ids),
        skipped_duplicate_count=skipped_dups,
        default_persona_id=dv.default_persona_id,
        dataset_variables=_json_loads_dict(dv.variables_json),
        imported_case_ids=imported_ids,
    )


@router.get("/dataset-versions/{ver_id}/export")
def export_dataset_version(
    ver_id: str,
    auth: Annotated[tuple[User, UserSession], Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
    format: ImportFormatLiteral = "json",
) -> Response:
    user, _ = auth
    ds, dv = _get_owned_dataset_version(db, ver_id, user)
    cases = (
        db.execute(
            select(TestCase)
            .where(TestCase.dataset_version_id == dv.id)
            .order_by(TestCase.external_case_key.asc())
        )
        .scalars()
        .all()
    )
    case_responses = _cases_to_responses(db, list(cases))

    # Resolve exact versioned rule, persona, and fixture refs for lossless round-trip (R01-R04)
    all_rids: set[str] = set()
    all_pids: set[str] = set()
    all_fids: set[str] = set()
    if dv.default_persona_id:
        all_pids.add(dv.default_persona_id)
    for cr in case_responses:
        all_rids.update(cr.rule_version_ids)
        if cr.persona_id:
            all_pids.add(cr.persona_id)
        if cr.fixture_id:
            all_fids.add(cr.fixture_id)
        for tr in cr.turns:
            all_rids.update(tr.rule_version_ids)

    rid_to_ref: dict[str, str] = {}
    pid_to_ref: dict[str, str] = {}
    fid_to_ref: dict[str, str] = {}

    if dv.is_immutable and dv.frozen_refs_json:
        frozen = _json_loads_dict(dv.frozen_refs_json)
        for rid, rinfo in (frozen.get("rules") or {}).items():
            if isinstance(rinfo, dict) and rinfo.get("rule_code"):
                vnum = int(rinfo.get("version_number", 1))
                dvid = rinfo.get("document_version_id")
                rid_to_ref[str(rid)] = (
                    f"{rinfo['rule_code']}@v{vnum}#doc:{dvid}"
                    if dvid
                    else f"{rinfo['rule_code']}@v{vnum}"
                )
        for pid, pinfo in (frozen.get("personas") or {}).items():
            if isinstance(pinfo, dict) and pinfo.get("persona_key"):
                pid_to_ref[str(pid)] = (
                    f"{pinfo['persona_key']}@v{int(pinfo.get('version_number', 1))}"
                )
        for fid, finfo in (frozen.get("fixtures") or {}).items():
            if isinstance(finfo, dict) and finfo.get("fixture_key"):
                fid_to_ref[str(fid)] = (
                    f"{finfo['fixture_key']}@v{int(finfo.get('version_number', 1))}"
                )
    else:
        if all_rids:
            for rv in (
                db.execute(select(RuleVersion).where(RuleVersion.id.in_(all_rids))).scalars().all()
            ):
                rid_to_ref[rv.id] = (
                    f"{rv.rule_code}@v{rv.version_number}#doc:{rv.document_version_id}"
                )
        if all_pids:
            for p in db.execute(select(Persona).where(Persona.id.in_(all_pids))).scalars().all():
                pid_to_ref[p.id] = f"{p.persona_key}@v{p.version_number}"
        if all_fids:
            for f in db.execute(select(Fixture).where(Fixture.id.in_(all_fids))).scalars().all():
                fid_to_ref[f.id] = f"{f.fixture_key}@v{f.version_number}"

    export_payload = [
        {
            "external_case_key": cr.external_case_key,
            "title": cr.title,
            "lifecycle_status": cr.lifecycle_status,
            "business_domain": cr.business_domain,
            "persona_ref": pid_to_ref.get(cr.persona_id) if cr.persona_id else None,
            "fixture_ref": fid_to_ref.get(cr.fixture_id) if cr.fixture_id else None,
            "variables": cr.variables,
            "case_expected": cr.case_expected,
            "case_rule_refs": [rid_to_ref[r] for r in cr.rule_version_ids if r in rid_to_ref],
            "turns": [
                {
                    "turn_index": tr.turn_index,
                    "input_type": tr.input_type,
                    "input_payload": tr.input_payload,
                    "expected_behavior": tr.expected_behavior,
                    "expected_output": tr.expected_output,
                    "structured_assertions": tr.structured_assertions,
                    "preconditions": tr.preconditions,
                    "turn_rule_refs": [
                        rid_to_ref[r] for r in tr.rule_version_ids if r in rid_to_ref
                    ],
                }
                for tr in cr.turns
            ],
        }
        for cr in case_responses
    ]

    safe_prefix = f"dataset_v{dv.version_number}_{ds.id[:8]}"
    default_persona_ref = pid_to_ref.get(dv.default_persona_id) if dv.default_persona_id else None
    ds_vars_export = _json_loads_dict(dv.variables_json)
    raw_bytes, content_type, filename = export_dataset_cases(
        export_payload,
        fmt=format,
        filename_prefix=safe_prefix,
        default_persona_ref=default_persona_ref,
        dataset_variables=ds_vars_export,
    )
    return Response(
        content=raw_bytes,
        media_type=content_type,
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "X-Content-Type-Options": "nosniff",
        },
    )


# --- Deterministic Variable / Persona / Fixture Preview (P3.07-09) ---


@router.post("/dataset-versions/{ver_id}/preview-variables", response_model=VariablePreviewResponse)
def preview_dataset_variables(
    ver_id: str,
    payload: VariablePreviewRequest,
    auth: Annotated[tuple[User, UserSession], Depends(require_session_csrf)],
    db: Annotated[Session, Depends(get_db)],
) -> VariablePreviewResponse:
    user, _ = auth
    _, dv = _get_owned_dataset_version(db, ver_id, user)

    stmt = select(TestCase).where(TestCase.dataset_version_id == dv.id)
    if payload.case_id:
        stmt = stmt.where(TestCase.id == payload.case_id)
    cases = db.execute(stmt.order_by(TestCase.external_case_key.asc())).scalars().all()
    if payload.case_id and not cases:
        raise AppError(
            status_code=404,
            code="TEST_CASE_NOT_FOUND",
            message="Test case not found in this dataset version.",
        )

    case_responses = _cases_to_responses(db, list(cases))
    ds_vars = _json_loads_dict(dv.variables_json)
    ds_vars.update(payload.override_variables)

    frozen_refs = _json_loads_dict(dv.frozen_refs_json) if dv.is_immutable else {}
    raw_fp = frozen_refs.get("personas")
    frozen_personas: dict[str, Any] = raw_fp if isinstance(raw_fp, dict) else {}
    raw_ff = frozen_refs.get("fixtures")
    frozen_fixtures: dict[str, Any] = raw_ff if isinstance(raw_ff, dict) else {}

    live_personas: dict[str, Persona] = {}
    live_fixtures: dict[str, Fixture] = {}
    if not dv.is_immutable:
        pids = {c.persona_id for c in cases if c.persona_id}
        if dv.default_persona_id:
            pids.add(dv.default_persona_id)
        fids = {c.fixture_id for c in cases if c.fixture_id}
        if pids:
            live_personas = {
                p.id: p
                for p in db.execute(select(Persona).where(Persona.id.in_(pids))).scalars().all()
            }
        if fids:
            live_fixtures = {
                f.id: f
                for f in db.execute(select(Fixture).where(Fixture.id.in_(fids))).scalars().all()
            }

    preview_cases: list[ResolvedCasePreview] = []
    all_valid = True

    for cr in case_responses:
        persona_attrs: dict[str, Any] = {}
        fixture_ctx: dict[str, Any] = {}
        fixture_caps: dict[str, Any] | None = None
        fixture_manual_req = False

        effective_persona_id = cr.persona_id or dv.default_persona_id
        if effective_persona_id:
            if dv.is_immutable and effective_persona_id in frozen_personas:
                persona_attrs = dict(frozen_personas[effective_persona_id].get("attributes") or {})
            elif effective_persona_id in live_personas:
                persona_attrs = _json_loads_dict(
                    live_personas[effective_persona_id].attributes_json
                )

        if cr.fixture_id:
            if dv.is_immutable and cr.fixture_id in frozen_fixtures:
                fx = frozen_fixtures[cr.fixture_id]
                fixture_ctx = dict(fx.get("setup_spec") or {})
                fixture_caps = dict(fx.get("capabilities") or {})
                fixture_manual_req = bool(fixture_caps.get("manual_required", False))
            elif cr.fixture_id in live_fixtures:
                fx_obj = live_fixtures[cr.fixture_id]
                fixture_ctx = _json_loads_dict(fx_obj.setup_spec_json)
                fixture_caps = _json_loads_dict(fx_obj.capabilities_json)
                fixture_manual_req = bool(fixture_caps.get("manual_required", False))

        resolved_turns: list[ResolvedTurnPreview] = []
        case_valid = True
        for tr in cr.turns:
            res = resolve_placeholders(
                tr.input_payload,
                dataset_variables=ds_vars,
                case_variables=cr.variables,
                persona_attributes=persona_attrs,
                fixture_context=fixture_ctx,
                expected_types=payload.expected_types or None,
            )
            if not res.is_valid:
                case_valid = False
                all_valid = False
            resolved_turns.append(
                ResolvedTurnPreview(
                    turn_index=tr.turn_index,
                    input_type=tr.input_type,
                    resolved_input=(
                        res.resolved_payload
                        if isinstance(res.resolved_payload, dict)
                        else {"value": res.resolved_payload}
                    ),
                    missing_variables=res.missing_variables,
                    type_errors=res.type_errors,
                    cycle_errors=res.cycle_errors,
                    used_variables=res.used_variables,
                )
            )
        preview_cases.append(
            ResolvedCasePreview(
                case_id=cr.id,
                external_case_key=cr.external_case_key,
                title=cr.title,
                is_valid=case_valid,
                fixture_manual_required=fixture_manual_req,
                fixture_capabilities=fixture_caps,
                turns=resolved_turns,
            )
        )

    return VariablePreviewResponse(
        dataset_version_id=dv.id,
        is_immutable=dv.is_immutable,
        all_valid=all_valid,
        cases=preview_cases,
    )
