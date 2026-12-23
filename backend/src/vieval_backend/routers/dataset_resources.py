"""Phase 3 Project-Scoped Resources Router: Docs, Rules, Personas, Fixtures, Suites (P3.08-11)."""

from __future__ import annotations

import hashlib
import json
from typing import Annotated, Any

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from vieval_backend.audit import record_audit_event
from vieval_backend.deps import get_current_auth, get_db, get_owned_project, require_session_csrf
from vieval_backend.errors import AppError
from vieval_backend.models import (
    ArtifactRef,
    Dataset,
    DatasetVersion,
    Document,
    DocumentVersion,
    Fixture,
    Persona,
    RuleVersion,
    Suite,
    TestCase,
    TestCaseRuleLink,
    TestTurn,
    User,
    UserSession,
)
from vieval_backend.schemas import (
    DocumentCreateRequest,
    DocumentResponse,
    DocumentVersionCreateRequest,
    DocumentVersionResponse,
    FixtureCreateRequest,
    FixtureResponse,
    PersonaCreateRequest,
    PersonaResponse,
    RuleVersionCreateRequest,
    RuleVersionResponse,
    RuleVersionStatusUpdateRequest,
    SuiteCreateRequest,
    SuiteResolveRequest,
    SuiteResolveResponse,
    SuiteResponse,
    SuiteUpdateRequest,
)
from vieval_core.dataset_variables import SuiteFilterQuery, evaluate_suite_filter

router = APIRouter(tags=["dataset-resources"])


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


def _doc_version_to_response(dv: DocumentVersion) -> DocumentVersionResponse:
    return DocumentVersionResponse(
        id=dv.id,
        document_id=dv.document_id,
        version_number=dv.version_number,
        version_label=dv.version_label,
        artifact_ref_id=dv.artifact_ref_id,
        content_text=dv.content_text,
        checksum=dv.checksum,
        status=dv.status,
        created_at=dv.created_at,
    )


def _doc_to_response(db: Session, doc: Document) -> DocumentResponse:
    versions = (
        db.execute(
            select(DocumentVersion)
            .where(DocumentVersion.document_id == doc.id)
            .order_by(DocumentVersion.version_number.desc())
        )
        .scalars()
        .all()
    )
    return DocumentResponse(
        id=doc.id,
        project_id=doc.project_id,
        title=doc.title,
        description=doc.description,
        status=doc.status,
        versions=[_doc_version_to_response(v) for v in versions],
        created_at=doc.created_at,
        updated_at=doc.updated_at,
    )


def _rule_to_response(rv: RuleVersion) -> RuleVersionResponse:
    sev = rv.severity if rv.severity in ("critical", "major", "minor") else "major"
    return RuleVersionResponse(
        id=rv.id,
        project_id=rv.project_id,
        document_version_id=rv.document_version_id,
        rule_code=rv.rule_code,
        version_number=rv.version_number,
        title=rv.title,
        description=rv.description,
        severity=sev,  # type: ignore[arg-type]
        is_active=rv.is_active,
        created_at=rv.created_at,
    )


def _persona_to_response(p: Persona) -> PersonaResponse:
    return PersonaResponse(
        id=p.id,
        project_id=p.project_id,
        persona_key=p.persona_key,
        name=p.name,
        version_number=p.version_number,
        attributes=_json_loads_dict(p.attributes_json),
        status=p.status,
        created_at=p.created_at,
    )


def _fixture_to_response(f: Fixture) -> FixtureResponse:
    return FixtureResponse(
        id=f.id,
        project_id=f.project_id,
        fixture_key=f.fixture_key,
        name=f.name,
        version_number=f.version_number,
        setup_spec=_json_loads_dict(f.setup_spec_json),
        teardown_spec=_json_loads_dict(f.teardown_spec_json),
        manual_instructions=f.manual_instructions,
        capabilities=_json_loads_dict(f.capabilities_json),
        status=f.status,
        created_at=f.created_at,
    )


def _suite_to_response(s: Suite) -> SuiteResponse:
    stype = (
        s.suite_type
        if s.suite_type in ("business", "smoke", "regression", "guardrail", "custom")
        else "custom"
    )
    return SuiteResponse(
        id=s.id,
        project_id=s.project_id,
        name=s.name,
        description=s.description,
        suite_type=stype,  # type: ignore[arg-type]
        filter_query=_json_loads_dict(s.filter_query_json),
        explicit_case_ids=[str(x) for x in _json_loads_list(s.explicit_case_ids_json)],
        status=s.status,
        created_at=s.created_at,
        updated_at=s.updated_at,
    )


def _resolve_doc_artifact_and_checksum(
    db: Session,
    *,
    project_id: str,
    artifact_ref_id: str | None,
    content_text: str,
) -> tuple[str | None, str]:
    if artifact_ref_id is not None:
        art = db.get(ArtifactRef, artifact_ref_id)
        if art is None or art.project_id != project_id:
            raise AppError(
                status_code=403,
                code="FORBIDDEN_ARTIFACT_REFERENCE",
                message="Artifact reference does not exist or belongs to another project.",
            )
        return art.id, art.sha256
    checksum = hashlib.sha256(content_text.encode("utf-8")).hexdigest()
    return None, checksum


# --- Documents & DocumentVersions (P3.10) ---


@router.get("/projects/{project_id}/documents", response_model=list[DocumentResponse])
def list_documents(
    project_id: str,
    auth: Annotated[tuple[User, UserSession], Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[DocumentResponse]:
    user, _ = auth
    get_owned_project(project_id, db, user)
    docs = (
        db.execute(
            select(Document)
            .where(Document.project_id == project_id)
            .order_by(Document.created_at.desc())
        )
        .scalars()
        .all()
    )
    return [_doc_to_response(db, d) for d in docs]


@router.post("/projects/{project_id}/documents", response_model=DocumentResponse, status_code=201)
def create_document(
    project_id: str,
    payload: DocumentCreateRequest,
    auth: Annotated[tuple[User, UserSession], Depends(require_session_csrf)],
    db: Annotated[Session, Depends(get_db)],
) -> DocumentResponse:
    user, _ = auth
    get_owned_project(project_id, db, user)
    art_id, checksum = _resolve_doc_artifact_and_checksum(
        db,
        project_id=project_id,
        artifact_ref_id=payload.artifact_ref_id,
        content_text=payload.content_text,
    )
    doc = Document(
        project_id=project_id,
        title=payload.title.strip(),
        description=payload.description,
        created_by=user.id,
    )
    db.add(doc)
    db.flush()

    dv = DocumentVersion(
        document_id=doc.id,
        version_number=1,
        version_label=payload.version_label.strip(),
        artifact_ref_id=art_id,
        content_text=payload.content_text,
        checksum=checksum,
        created_by=user.id,
    )
    db.add(dv)
    db.flush()
    record_audit_event(
        db,
        actor_user_id=user.id,
        project_id=project_id,
        entity_type="document",
        entity_id=doc.id,
        action="create",
        summary={"title": doc.title, "version_label": dv.version_label, "checksum": checksum},
    )
    db.commit()
    db.refresh(doc)
    return _doc_to_response(db, doc)


@router.post(
    "/documents/{document_id}/versions",
    response_model=DocumentVersionResponse,
    status_code=201,
)
def create_document_version(
    document_id: str,
    payload: DocumentVersionCreateRequest,
    auth: Annotated[tuple[User, UserSession], Depends(require_session_csrf)],
    db: Annotated[Session, Depends(get_db)],
) -> DocumentVersionResponse:
    user, _ = auth
    doc = db.get(Document, document_id)
    if doc is None:
        raise AppError(status_code=404, code="DOCUMENT_NOT_FOUND", message="Document not found.")
    get_owned_project(doc.project_id, db, user)

    art_id, checksum = _resolve_doc_artifact_and_checksum(
        db,
        project_id=doc.project_id,
        artifact_ref_id=payload.artifact_ref_id,
        content_text=payload.content_text,
    )
    max_ver = (
        db.execute(
            select(func.max(DocumentVersion.version_number)).where(
                DocumentVersion.document_id == doc.id
            )
        ).scalar()
        or 0
    )
    dv = DocumentVersion(
        document_id=doc.id,
        version_number=max_ver + 1,
        version_label=payload.version_label.strip(),
        artifact_ref_id=art_id,
        content_text=payload.content_text,
        checksum=checksum,
        created_by=user.id,
    )
    db.add(dv)
    db.flush()
    record_audit_event(
        db,
        actor_user_id=user.id,
        project_id=doc.project_id,
        entity_type="document_version",
        entity_id=dv.id,
        action="create",
        summary={
            "document_id": doc.id,
            "version_number": dv.version_number,
            "checksum": checksum,
        },
    )
    db.commit()
    db.refresh(dv)
    return _doc_version_to_response(dv)


@router.post("/document-versions/{doc_version_id}/revoke", response_model=DocumentVersionResponse)
def revoke_document_version(
    doc_version_id: str,
    auth: Annotated[tuple[User, UserSession], Depends(require_session_csrf)],
    db: Annotated[Session, Depends(get_db)],
) -> DocumentVersionResponse:
    user, _ = auth
    dv = db.get(DocumentVersion, doc_version_id)
    if dv is None:
        raise AppError(
            status_code=404,
            code="DOCUMENT_VERSION_NOT_FOUND",
            message="Document version not found.",
        )
    doc = db.get(Document, dv.document_id)
    assert doc is not None
    get_owned_project(doc.project_id, db, user)
    dv.status = "revoked"
    record_audit_event(
        db,
        actor_user_id=user.id,
        project_id=doc.project_id,
        entity_type="document_version",
        entity_id=dv.id,
        action="revoke",
        summary={"document_id": doc.id, "version_number": dv.version_number},
    )
    db.commit()
    db.refresh(dv)
    return _doc_version_to_response(dv)


# --- RuleVersions (P3.10) ---


@router.get("/projects/{project_id}/rules", response_model=list[RuleVersionResponse])
def list_rules(
    project_id: str,
    auth: Annotated[tuple[User, UserSession], Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
    include_inactive: bool = False,
) -> list[RuleVersionResponse]:
    user, _ = auth
    get_owned_project(project_id, db, user)
    stmt = select(RuleVersion).where(RuleVersion.project_id == project_id)
    if not include_inactive:
        stmt = stmt.where(RuleVersion.is_active.is_(True))
    rules = (
        db.execute(stmt.order_by(RuleVersion.rule_code.asc(), RuleVersion.version_number.desc()))
        .scalars()
        .all()
    )
    return [_rule_to_response(r) for r in rules]


@router.post("/projects/{project_id}/rules", response_model=RuleVersionResponse, status_code=201)
def create_rule_version(
    project_id: str,
    payload: RuleVersionCreateRequest,
    auth: Annotated[tuple[User, UserSession], Depends(require_session_csrf)],
    db: Annotated[Session, Depends(get_db)],
) -> RuleVersionResponse:
    user, _ = auth
    get_owned_project(project_id, db, user)

    dv = db.get(DocumentVersion, payload.document_version_id)
    if dv is None:
        raise AppError(
            status_code=404,
            code="DOCUMENT_VERSION_NOT_FOUND",
            message="Document version not found.",
        )
    doc = db.get(Document, dv.document_id)
    if doc is None or doc.project_id != project_id:
        raise AppError(
            status_code=403,
            code="CROSS_PROJECT_REFERENCE_FORBIDDEN",
            message="Document version belongs to another project.",
        )
    if dv.status != "active":
        raise AppError(
            status_code=400,
            code="DOCUMENT_VERSION_REVOKED",
            message="Cannot bind rule to a revoked document version.",
        )

    code = payload.rule_code.strip()
    max_ver = (
        db.execute(
            select(func.max(RuleVersion.version_number)).where(
                RuleVersion.project_id == project_id,
                RuleVersion.rule_code == code,
            )
        ).scalar()
        or 0
    )
    rv = RuleVersion(
        project_id=project_id,
        document_version_id=dv.id,
        rule_code=code,
        version_number=max_ver + 1,
        title=payload.title.strip(),
        description=payload.description,
        severity=payload.severity,
        is_active=True,
        created_by=user.id,
    )
    db.add(rv)
    db.flush()
    record_audit_event(
        db,
        actor_user_id=user.id,
        project_id=project_id,
        entity_type="rule_version",
        entity_id=rv.id,
        action="create",
        summary={
            "rule_code": rv.rule_code,
            "version_number": rv.version_number,
            "severity": rv.severity,
        },
    )
    db.commit()
    db.refresh(rv)
    return _rule_to_response(rv)


@router.patch("/rules/{rule_version_id}", response_model=RuleVersionResponse)
def update_rule_version_status(
    rule_version_id: str,
    payload: RuleVersionStatusUpdateRequest,
    auth: Annotated[tuple[User, UserSession], Depends(require_session_csrf)],
    db: Annotated[Session, Depends(get_db)],
) -> RuleVersionResponse:
    user, _ = auth
    rv = db.get(RuleVersion, rule_version_id)
    if rv is None:
        raise AppError(
            status_code=404, code="RULE_VERSION_NOT_FOUND", message="Rule version not found."
        )
    get_owned_project(rv.project_id, db, user)
    rv.is_active = payload.is_active
    record_audit_event(
        db,
        actor_user_id=user.id,
        project_id=rv.project_id,
        entity_type="rule_version",
        entity_id=rv.id,
        action="update_status",
        summary={"rule_code": rv.rule_code, "is_active": rv.is_active},
    )
    db.commit()
    db.refresh(rv)
    return _rule_to_response(rv)


# --- Personas (Versioned, Project-Scoped, P3.08) ---


@router.get("/projects/{project_id}/personas", response_model=list[PersonaResponse])
def list_personas(
    project_id: str,
    auth: Annotated[tuple[User, UserSession], Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
    include_archived: bool = False,
) -> list[PersonaResponse]:
    user, _ = auth
    get_owned_project(project_id, db, user)
    stmt = select(Persona).where(Persona.project_id == project_id)
    if not include_archived:
        stmt = stmt.where(Persona.status == "active")
    rows = (
        db.execute(stmt.order_by(Persona.persona_key.asc(), Persona.version_number.desc()))
        .scalars()
        .all()
    )
    return [_persona_to_response(p) for p in rows]


@router.post("/projects/{project_id}/personas", response_model=PersonaResponse, status_code=201)
def create_persona(
    project_id: str,
    payload: PersonaCreateRequest,
    auth: Annotated[tuple[User, UserSession], Depends(require_session_csrf)],
    db: Annotated[Session, Depends(get_db)],
) -> PersonaResponse:
    user, _ = auth
    get_owned_project(project_id, db, user)
    key = payload.persona_key.strip()
    max_ver = (
        db.execute(
            select(func.max(Persona.version_number)).where(
                Persona.project_id == project_id,
                Persona.persona_key == key,
            )
        ).scalar()
        or 0
    )
    persona = Persona(
        project_id=project_id,
        persona_key=key,
        name=payload.name.strip(),
        version_number=max_ver + 1,
        attributes_json=json.dumps(payload.attributes, sort_keys=True, ensure_ascii=False),
        created_by=user.id,
    )
    db.add(persona)
    db.flush()
    record_audit_event(
        db,
        actor_user_id=user.id,
        project_id=project_id,
        entity_type="persona",
        entity_id=persona.id,
        action="create",
        summary={"persona_key": persona.persona_key, "version_number": persona.version_number},
    )
    db.commit()
    db.refresh(persona)
    return _persona_to_response(persona)


@router.post("/personas/{persona_id}/archive", response_model=PersonaResponse)
def archive_persona(
    persona_id: str,
    auth: Annotated[tuple[User, UserSession], Depends(require_session_csrf)],
    db: Annotated[Session, Depends(get_db)],
) -> PersonaResponse:
    user, _ = auth
    persona = db.get(Persona, persona_id)
    if persona is None:
        raise AppError(status_code=404, code="PERSONA_NOT_FOUND", message="Persona not found.")
    get_owned_project(persona.project_id, db, user)
    persona.status = "archived"
    record_audit_event(
        db,
        actor_user_id=user.id,
        project_id=persona.project_id,
        entity_type="persona",
        entity_id=persona.id,
        action="archive",
        summary={"persona_key": persona.persona_key, "version_number": persona.version_number},
    )
    db.commit()
    db.refresh(persona)
    return _persona_to_response(persona)


# --- Fixtures (Versioned, Project-Scoped, Capability Flags, No Hook Execution, P3.09) ---


@router.get("/projects/{project_id}/fixtures", response_model=list[FixtureResponse])
def list_fixtures(
    project_id: str,
    auth: Annotated[tuple[User, UserSession], Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
    include_archived: bool = False,
) -> list[FixtureResponse]:
    user, _ = auth
    get_owned_project(project_id, db, user)
    stmt = select(Fixture).where(Fixture.project_id == project_id)
    if not include_archived:
        stmt = stmt.where(Fixture.status == "active")
    rows = (
        db.execute(stmt.order_by(Fixture.fixture_key.asc(), Fixture.version_number.desc()))
        .scalars()
        .all()
    )
    return [_fixture_to_response(f) for f in rows]


@router.post("/projects/{project_id}/fixtures", response_model=FixtureResponse, status_code=201)
def create_fixture(
    project_id: str,
    payload: FixtureCreateRequest,
    auth: Annotated[tuple[User, UserSession], Depends(require_session_csrf)],
    db: Annotated[Session, Depends(get_db)],
) -> FixtureResponse:
    user, _ = auth
    get_owned_project(project_id, db, user)
    key = payload.fixture_key.strip()
    max_ver = (
        db.execute(
            select(func.max(Fixture.version_number)).where(
                Fixture.project_id == project_id,
                Fixture.fixture_key == key,
            )
        ).scalar()
        or 0
    )
    # Phase 3 never executes setup/teardown hooks (deferred to Phase 4 runner).
    manual_required = (not payload.supports_automated_setup) or bool(
        payload.manual_instructions.strip()
    )
    capabilities = {
        "supports_automated_setup": payload.supports_automated_setup,
        "manual_required": manual_required,
        "hook_execution_phase": "phase4_deferred",
    }
    fixture = Fixture(
        project_id=project_id,
        fixture_key=key,
        name=payload.name.strip(),
        version_number=max_ver + 1,
        setup_spec_json=json.dumps(payload.setup_spec, sort_keys=True, ensure_ascii=False),
        teardown_spec_json=json.dumps(payload.teardown_spec, sort_keys=True, ensure_ascii=False),
        manual_instructions=payload.manual_instructions,
        capabilities_json=json.dumps(capabilities, sort_keys=True),
        created_by=user.id,
    )
    db.add(fixture)
    db.flush()
    record_audit_event(
        db,
        actor_user_id=user.id,
        project_id=project_id,
        entity_type="fixture",
        entity_id=fixture.id,
        action="create",
        summary={"fixture_key": fixture.fixture_key, "version_number": fixture.version_number},
    )
    db.commit()
    db.refresh(fixture)
    return _fixture_to_response(fixture)


@router.post("/fixtures/{fixture_id}/archive", response_model=FixtureResponse)
def archive_fixture(
    fixture_id: str,
    auth: Annotated[tuple[User, UserSession], Depends(require_session_csrf)],
    db: Annotated[Session, Depends(get_db)],
) -> FixtureResponse:
    user, _ = auth
    fixture = db.get(Fixture, fixture_id)
    if fixture is None:
        raise AppError(status_code=404, code="FIXTURE_NOT_FOUND", message="Fixture not found.")
    get_owned_project(fixture.project_id, db, user)
    fixture.status = "archived"
    record_audit_event(
        db,
        actor_user_id=user.id,
        project_id=fixture.project_id,
        entity_type="fixture",
        entity_id=fixture.id,
        action="archive",
        summary={"fixture_key": fixture.fixture_key, "version_number": fixture.version_number},
    )
    db.commit()
    db.refresh(fixture)
    return _fixture_to_response(fixture)


# --- Suites (Safe Typed Filter DSL + Explicit Membership, P3.11) ---


def _validate_explicit_case_ids(
    db: Session,
    *,
    project_id: str,
    case_ids: list[str],
) -> list[str]:
    unique_ids = list(dict.fromkeys(cid.strip() for cid in case_ids if cid.strip()))
    if not unique_ids:
        return []
    rows = db.execute(
        select(TestCase.id, Dataset.project_id)
        .join(DatasetVersion, TestCase.dataset_version_id == DatasetVersion.id)
        .join(Dataset, DatasetVersion.dataset_id == Dataset.id)
        .where(TestCase.id.in_(unique_ids))
    ).all()
    found_map = {row[0]: row[1] for row in rows}
    for cid in unique_ids:
        if cid not in found_map:
            raise AppError(
                status_code=404,
                code="TEST_CASE_NOT_FOUND",
                message="One or more explicit test_case_ids were not found.",
            )
        if found_map[cid] != project_id:
            raise AppError(
                status_code=403,
                code="CROSS_PROJECT_REFERENCE_FORBIDDEN",
                message="Suite cannot reference test cases belonging to another project.",
            )
    return unique_ids


@router.get("/projects/{project_id}/suites", response_model=list[SuiteResponse])
def list_suites(
    project_id: str,
    auth: Annotated[tuple[User, UserSession], Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
    include_archived: bool = False,
) -> list[SuiteResponse]:
    user, _ = auth
    get_owned_project(project_id, db, user)
    stmt = select(Suite).where(Suite.project_id == project_id)
    if not include_archived:
        stmt = stmt.where(Suite.status == "active")
    rows = db.execute(stmt.order_by(Suite.created_at.desc())).scalars().all()
    return [_suite_to_response(s) for s in rows]


@router.post("/projects/{project_id}/suites", response_model=SuiteResponse, status_code=201)
def create_suite(
    project_id: str,
    payload: SuiteCreateRequest,
    auth: Annotated[tuple[User, UserSession], Depends(require_session_csrf)],
    db: Annotated[Session, Depends(get_db)],
) -> SuiteResponse:
    user, _ = auth
    get_owned_project(project_id, db, user)
    validated_ids = _validate_explicit_case_ids(
        db, project_id=project_id, case_ids=payload.explicit_case_ids
    )
    suite = Suite(
        project_id=project_id,
        name=payload.name.strip(),
        description=payload.description,
        suite_type=payload.suite_type,
        filter_query_json=json.dumps(payload.filter_query.model_dump(), sort_keys=True),
        explicit_case_ids_json=json.dumps(validated_ids),
        created_by=user.id,
    )
    db.add(suite)
    db.flush()
    record_audit_event(
        db,
        actor_user_id=user.id,
        project_id=project_id,
        entity_type="suite",
        entity_id=suite.id,
        action="create",
        summary={"name": suite.name, "suite_type": suite.suite_type},
    )
    db.commit()
    db.refresh(suite)
    return _suite_to_response(suite)


@router.patch("/suites/{suite_id}", response_model=SuiteResponse)
def update_suite(
    suite_id: str,
    payload: SuiteUpdateRequest,
    auth: Annotated[tuple[User, UserSession], Depends(require_session_csrf)],
    db: Annotated[Session, Depends(get_db)],
) -> SuiteResponse:
    user, _ = auth
    suite = db.get(Suite, suite_id)
    if suite is None:
        raise AppError(status_code=404, code="SUITE_NOT_FOUND", message="Suite not found.")
    get_owned_project(suite.project_id, db, user)

    if payload.name is not None:
        suite.name = payload.name.strip()
    if payload.description is not None:
        suite.description = payload.description
    if payload.suite_type is not None:
        suite.suite_type = payload.suite_type
    if payload.filter_query is not None:
        suite.filter_query_json = json.dumps(payload.filter_query.model_dump(), sort_keys=True)
    if payload.explicit_case_ids is not None:
        validated_ids = _validate_explicit_case_ids(
            db, project_id=suite.project_id, case_ids=payload.explicit_case_ids
        )
        suite.explicit_case_ids_json = json.dumps(validated_ids)

    record_audit_event(
        db,
        actor_user_id=user.id,
        project_id=suite.project_id,
        entity_type="suite",
        entity_id=suite.id,
        action="update",
        summary={"name": suite.name, "suite_type": suite.suite_type},
    )
    db.commit()
    db.refresh(suite)
    return _suite_to_response(suite)


@router.post("/suites/{suite_id}/resolve", response_model=SuiteResolveResponse)
def resolve_suite_cases(
    suite_id: str,
    payload: SuiteResolveRequest,
    auth: Annotated[tuple[User, UserSession], Depends(require_session_csrf)],
    db: Annotated[Session, Depends(get_db)],
) -> SuiteResolveResponse:
    user, _ = auth
    suite = db.get(Suite, suite_id)
    if suite is None:
        raise AppError(status_code=404, code="SUITE_NOT_FOUND", message="Suite not found.")
    get_owned_project(suite.project_id, db, user)

    dv = db.get(DatasetVersion, payload.dataset_version_id)
    if dv is None:
        raise AppError(
            status_code=404,
            code="DATASET_VERSION_NOT_FOUND",
            message="Dataset version not found.",
        )
    ds = db.get(Dataset, dv.dataset_id)
    if ds is None or ds.project_id != suite.project_id:
        raise AppError(
            status_code=403,
            code="CROSS_PROJECT_REFERENCE_FORBIDDEN",
            message="Dataset version belongs to another project.",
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
    case_ids = [c.id for c in cases]
    turn_counts: dict[str, int] = {}
    rule_links_map: dict[str, list[str]] = {}
    if case_ids:
        t_rows = db.execute(
            select(TestTurn.test_case_id, func.count(TestTurn.id))
            .where(TestTurn.test_case_id.in_(case_ids))
            .group_by(TestTurn.test_case_id)
        ).all()
        turn_counts = {r[0]: int(r[1]) for r in t_rows}

        r_rows = db.execute(
            select(TestCaseRuleLink.test_case_id, TestCaseRuleLink.rule_version_id).where(
                TestCaseRuleLink.test_case_id.in_(case_ids)
            )
        ).all()
        for cid, rid in r_rows:
            rule_links_map.setdefault(cid, []).append(rid)

    records = [
        {
            "id": c.id,
            "external_case_key": c.external_case_key,
            "title": c.title,
            "lifecycle_status": c.lifecycle_status,
            "business_domain": c.business_domain,
            "persona_id": c.persona_id,
            "fixture_id": c.fixture_id,
            "turn_count": turn_counts.get(c.id, 0),
            "has_multi_turn": turn_counts.get(c.id, 0) > 1,
            "rule_version_ids": rule_links_map.get(c.id, []),
        }
        for c in cases
    ]

    raw_filter = _json_loads_dict(suite.filter_query_json)
    explicit_ids = [str(x) for x in _json_loads_list(suite.explicit_case_ids_json)]
    query_obj = SuiteFilterQuery.model_validate(
        {
            "match_mode": raw_filter.get("match_mode", "all"),
            "rules": raw_filter.get("rules", []),
            "explicit_case_ids": explicit_ids,
        }
    )
    matched = evaluate_suite_filter(records, query_obj)
    return SuiteResolveResponse(
        suite_id=suite.id,
        dataset_version_id=dv.id,
        matched_count=len(matched),
        matched_case_ids=[str(m["id"]) for m in matched],
        matched_case_keys=[str(m["external_case_key"]) for m in matched],
    )
