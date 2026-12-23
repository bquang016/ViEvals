"""Phase 4.0 QA/QC Workbook Format & Integration Preparation Router (CP01-CP10).

Provides:
- Built-in configurable templates & dual synthetic mock bundles (FoodGo-style + IT Helpdesk JSON)
- Multi-sheet XLSX inspector (never defaults to wb.active)
- Versioned Import Profiles, Metadata Schema Profiles, and Target Payload Mappings
- Metadata Schema lossless JSON round-trip & layered validation (PD01)
- Zero-network Target Payload Dry-Preview (P40-AC16, P40-AC17)
- Multi-sheet workbook compilation preview & lossless draft commit (PD02, PD03, PD06)
- Immutable published integration snapshot readback (P40-AC20)
"""

from __future__ import annotations

import base64
import binascii
import json
from datetime import UTC, datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from vieval_backend.audit import record_audit_event
from vieval_backend.deps import get_current_auth, get_db, get_owned_project, require_session_csrf
from vieval_backend.errors import AppError
from vieval_backend.models import (
    ArtifactRef,
    Dataset,
    DatasetIntegrationConfig,
    DatasetVersion,
    ImportProfile,
    MetadataSchemaProfile,
    Target,
    TargetPayloadMapping,
    TestCase,
    TestTurn,
    User,
    UserSession,
)
from vieval_core.dataset_import import MAX_IMPORT_BYTES, DatasetImportError
from vieval_core.metadata_schema import (
    LayeredMetadataResult,
    MetadataSchemaConfig,
    PayloadDryPreviewResult,
    TargetPayloadMappingConfig,
    json_schema_to_metadata_schema,
    metadata_schema_to_json_schema,
    render_target_payload_dry_preview,
    resolve_layered_metadata,
    validate_all_turns_payload_mapping,
)
from vieval_core.synthetic_fixtures import (
    P7_REPORT_13_COLUMNS,
    build_synthetic_foodgo_mock_bundle,
    build_synthetic_foodgo_workbook_bytes,
    build_synthetic_it_helpdesk_mock_bundle,
    build_synthetic_it_helpdesk_workbook_bytes,
)
from vieval_core.workbook_profiles import (
    ImportProfileConfig,
    WorkbookCompilationPreview,
    WorkbookInspectionResult,
    WorkbookRowIssue,
    inspect_xlsx_sheets,
    parse_workbook_with_profile,
)

router = APIRouter(tags=["integration-prep"])


def _utcnow() -> datetime:
    return datetime.now(UTC)


def _decode_b64_xlsx(content_base64: str) -> bytes:
    try:
        raw = base64.b64decode(content_base64, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise AppError(
            status_code=400,
            code="INVALID_BASE64",
            message="Uploaded workbook content must be valid base64.",
        ) from exc
    if not raw:
        raise AppError(
            status_code=400,
            code="IMPORT_EMPTY_FILE",
            message="Uploaded workbook is empty.",
        )
    if len(raw) > MAX_IMPORT_BYTES:
        raise AppError(
            status_code=400,
            code="IMPORT_FILE_TOO_LARGE",
            message=f"Uploaded workbook exceeds maximum size of {MAX_IMPORT_BYTES} bytes.",
        )
    return raw


def _get_owned_dataset_for_prep(db: Session, dataset_id: str, user: User) -> Dataset:
    ds = db.get(Dataset, dataset_id)
    if ds is None:
        raise AppError(status_code=404, code="DATASET_NOT_FOUND", message="Dataset not found.")
    get_owned_project(ds.project_id, db, user)
    return ds


# --- Request / Response Schemas ---


class WorkbookInspectRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    filename: str = Field(default="workbook.xlsx", min_length=1, max_length=255)
    content_base64: str = Field(min_length=1)


class ImportProfileCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    config: ImportProfileConfig


class ImportProfileResponse(BaseModel):
    id: str
    project_id: str
    profile_key: str
    name: str
    version_number: int
    config: ImportProfileConfig
    status: str
    created_at: datetime


class MetadataSchemaCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_config: MetadataSchemaConfig


class MetadataSchemaResponse(BaseModel):
    id: str
    project_id: str
    schema_key: str
    name: str
    version_number: int
    schema_config: MetadataSchemaConfig
    json_schema: dict[str, Any]
    status: str
    created_at: datetime


class MetadataRoundtripRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mode: Literal["to_json_schema", "from_json_schema", "validate_layered"]
    schema_config: MetadataSchemaConfig | None = None
    json_schema: dict[str, Any] | None = None
    target_default: dict[str, Any] = Field(default_factory=dict)
    dataset_metadata: dict[str, Any] = Field(default_factory=dict)
    case_metadata: dict[str, Any] = Field(default_factory=dict)


class MetadataRoundtripResponse(BaseModel):
    schema_config: MetadataSchemaConfig | None = None
    json_schema: dict[str, Any] | None = None
    layered_result: LayeredMetadataResult | None = None


class TargetPayloadMappingCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    target_id: str | None = None
    mapping_config: TargetPayloadMappingConfig


class TargetPayloadMappingResponse(BaseModel):
    id: str
    project_id: str
    target_id: str | None = None
    mapping_key: str
    name: str
    version_number: int
    adapter_type: str
    mapping_config: TargetPayloadMappingConfig
    status: str
    created_at: datetime


class PayloadDryPreviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mapping_id: str | None = None
    mapping_config: TargetPayloadMappingConfig | None = None
    turn_input: dict[str, Any] = Field(default_factory=lambda: {"text": "Synthetic test prompt"})
    resolved_metadata: dict[str, Any] = Field(default_factory=dict)
    variables: dict[str, Any] = Field(default_factory=dict)
    session_policy: str = "new_session"
    conversation_key: str = "conv_0001"
    turn_index: int = Field(default=1, ge=1)


class WorkbookPreviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    filename: str = Field(default="workbook.xlsx", min_length=1, max_length=255)
    content_base64: str = Field(min_length=1)
    import_profile_id: str | None = None
    profile_config: ImportProfileConfig | None = None
    metadata_schema_id: str | None = None
    metadata_schema_config: MetadataSchemaConfig | None = None
    payload_mapping_id: str | None = None
    payload_mapping_config: TargetPayloadMappingConfig | None = None
    sheet_name: str | None = None
    header_row: int | None = Field(default=None, ge=1, le=50)


class WorkbookCommitDraftRequest(WorkbookPreviewRequest):
    replace_existing_cases: bool = False


class DatasetIntegrationConfigResponse(BaseModel):
    id: str
    dataset_version_id: str
    import_profile_id: str | None = None
    metadata_schema_id: str | None = None
    payload_mapping_id: str | None = None
    source_artifact_ref_id: str | None = None
    source_filename: str
    source_checksum_sha256: str
    selected_sheet: str
    header_row: int
    blocking_issue_count: int
    can_publish: bool
    is_immutable: bool
    compiled_preview: dict[str, Any]
    frozen_snapshot: dict[str, Any] | None = None
    updated_at: datetime


class IntegrationTemplatesResponse(BaseModel):
    foodgo_synthetic_bundle: dict[str, Any]
    it_helpdesk_synthetic_bundle: dict[str, Any]
    foodgo_sample_workbook_base64: str
    it_helpdesk_sample_workbook_base64: str
    p7_report_columns: list[str]


# --- Routes ---


@router.get("/integration-prep/templates", response_model=IntegrationTemplatesResponse)
def get_integration_prep_templates(
    auth: Annotated[tuple[User, UserSession], Depends(get_current_auth)],
) -> IntegrationTemplatesResponse:
    """Return built-in configurable templates & dual synthetic mock bundles (CP03, CP10)."""
    _ = auth
    fg_bytes = build_synthetic_foodgo_workbook_bytes()
    hd_bytes = build_synthetic_it_helpdesk_workbook_bytes()
    return IntegrationTemplatesResponse(
        foodgo_synthetic_bundle=build_synthetic_foodgo_mock_bundle(),
        it_helpdesk_synthetic_bundle=build_synthetic_it_helpdesk_mock_bundle(),
        foodgo_sample_workbook_base64=base64.b64encode(fg_bytes).decode("ascii"),
        it_helpdesk_sample_workbook_base64=base64.b64encode(hd_bytes).decode("ascii"),
        p7_report_columns=list(P7_REPORT_13_COLUMNS),
    )


@router.post(
    "/projects/{project_id}/workbook/inspect",
    response_model=WorkbookInspectionResult,
)
def inspect_project_workbook(
    project_id: str,
    payload: WorkbookInspectRequest,
    auth: Annotated[tuple[User, UserSession], Depends(require_session_csrf)],
    db: Annotated[Session, Depends(get_db)],
) -> WorkbookInspectionResult:
    """Inspect all sheets in an uploaded XLSX workbook without defaulting to wb.active (CP01)."""
    user, _ = auth
    get_owned_project(project_id, db, user)
    raw = _decode_b64_xlsx(payload.content_base64)
    try:
        return inspect_xlsx_sheets(raw, filename=payload.filename)
    except DatasetImportError as exc:
        raise AppError(status_code=400, code=exc.code, message=exc.message) from exc


@router.get(
    "/projects/{project_id}/import-profiles",
    response_model=list[ImportProfileResponse],
)
def list_import_profiles(
    project_id: str,
    auth: Annotated[tuple[User, UserSession], Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[ImportProfileResponse]:
    user, _ = auth
    get_owned_project(project_id, db, user)
    rows = (
        db.execute(
            select(ImportProfile)
            .where(ImportProfile.project_id == project_id)
            .order_by(ImportProfile.profile_key.asc(), ImportProfile.version_number.desc())
        )
        .scalars()
        .all()
    )
    return [
        ImportProfileResponse(
            id=r.id,
            project_id=r.project_id,
            profile_key=r.profile_key,
            name=r.name,
            version_number=r.version_number,
            config=ImportProfileConfig.model_validate_json(r.config_json),
            status=r.status,
            created_at=r.created_at,
        )
        for r in rows
    ]


@router.post(
    "/projects/{project_id}/import-profiles",
    response_model=ImportProfileResponse,
    status_code=201,
)
def create_import_profile(
    project_id: str,
    payload: ImportProfileCreateRequest,
    auth: Annotated[tuple[User, UserSession], Depends(require_session_csrf)],
    db: Annotated[Session, Depends(get_db)],
) -> ImportProfileResponse:
    """Create a new versioned Import Profile (auto-increments version_number per profile_key)."""
    user, _ = auth
    get_owned_project(project_id, db, user)
    cfg = payload.config
    max_ver = db.execute(
        select(func.max(ImportProfile.version_number)).where(
            ImportProfile.project_id == project_id,
            ImportProfile.profile_key == cfg.profile_key,
        )
    ).scalar()
    next_ver = (int(max_ver) if max_ver is not None else 0) + 1
    versioned_cfg = cfg.model_copy(update={"version_number": next_ver})
    rec = ImportProfile(
        project_id=project_id,
        profile_key=versioned_cfg.profile_key,
        name=versioned_cfg.name,
        version_number=next_ver,
        config_json=versioned_cfg.model_dump_json(),
        status="active",
        created_by=user.id,
    )
    db.add(rec)
    db.flush()
    record_audit_event(
        db,
        actor_user_id=user.id,
        project_id=project_id,
        entity_type="import_profile",
        entity_id=rec.id,
        action="create",
        summary={"profile_key": rec.profile_key, "version_number": next_ver},
    )
    db.commit()
    db.refresh(rec)
    return ImportProfileResponse(
        id=rec.id,
        project_id=rec.project_id,
        profile_key=rec.profile_key,
        name=rec.name,
        version_number=rec.version_number,
        config=versioned_cfg,
        status=rec.status,
        created_at=rec.created_at,
    )


@router.get(
    "/projects/{project_id}/metadata-schemas",
    response_model=list[MetadataSchemaResponse],
)
def list_metadata_schemas(
    project_id: str,
    auth: Annotated[tuple[User, UserSession], Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[MetadataSchemaResponse]:
    user, _ = auth
    get_owned_project(project_id, db, user)
    rows = (
        db.execute(
            select(MetadataSchemaProfile)
            .where(MetadataSchemaProfile.project_id == project_id)
            .order_by(
                MetadataSchemaProfile.schema_key.asc(),
                MetadataSchemaProfile.version_number.desc(),
            )
        )
        .scalars()
        .all()
    )
    out: list[MetadataSchemaResponse] = []
    for r in rows:
        sc = MetadataSchemaConfig.model_validate_json(r.schema_json)
        out.append(
            MetadataSchemaResponse(
                id=r.id,
                project_id=r.project_id,
                schema_key=r.schema_key,
                name=r.name,
                version_number=r.version_number,
                schema_config=sc,
                json_schema=metadata_schema_to_json_schema(sc),
                status=r.status,
                created_at=r.created_at,
            )
        )
    return out


@router.post(
    "/projects/{project_id}/metadata-schemas",
    response_model=MetadataSchemaResponse,
    status_code=201,
)
def create_metadata_schema(
    project_id: str,
    payload: MetadataSchemaCreateRequest,
    auth: Annotated[tuple[User, UserSession], Depends(require_session_csrf)],
    db: Annotated[Session, Depends(get_db)],
) -> MetadataSchemaResponse:
    """Create a versioned No-code Metadata Schema Profile (CP05)."""
    user, _ = auth
    get_owned_project(project_id, db, user)
    sc = payload.schema_config
    max_ver = db.execute(
        select(func.max(MetadataSchemaProfile.version_number)).where(
            MetadataSchemaProfile.project_id == project_id,
            MetadataSchemaProfile.schema_key == sc.schema_key,
        )
    ).scalar()
    next_ver = (int(max_ver) if max_ver is not None else 0) + 1
    versioned_sc = sc.model_copy(update={"version_number": next_ver})
    rec = MetadataSchemaProfile(
        project_id=project_id,
        schema_key=versioned_sc.schema_key,
        name=versioned_sc.name,
        version_number=next_ver,
        schema_json=versioned_sc.model_dump_json(),
        status="active",
        created_by=user.id,
    )
    db.add(rec)
    db.flush()
    record_audit_event(
        db,
        actor_user_id=user.id,
        project_id=project_id,
        entity_type="metadata_schema_profile",
        entity_id=rec.id,
        action="create",
        summary={"schema_key": rec.schema_key, "version_number": next_ver},
    )
    db.commit()
    db.refresh(rec)
    return MetadataSchemaResponse(
        id=rec.id,
        project_id=rec.project_id,
        schema_key=rec.schema_key,
        name=rec.name,
        version_number=rec.version_number,
        schema_config=versioned_sc,
        json_schema=metadata_schema_to_json_schema(versioned_sc),
        status=rec.status,
        created_at=rec.created_at,
    )


@router.post(
    "/projects/{project_id}/metadata-schemas/roundtrip",
    response_model=MetadataRoundtripResponse,
)
def metadata_schema_roundtrip(
    project_id: str,
    payload: MetadataRoundtripRequest,
    auth: Annotated[tuple[User, UserSession], Depends(require_session_csrf)],
    db: Annotated[Session, Depends(get_db)],
) -> MetadataRoundtripResponse:
    """Lossless No-code <-> JSON Schema round-trip and layered metadata validation (CP05)."""
    user, _ = auth
    get_owned_project(project_id, db, user)
    if payload.mode == "to_json_schema":
        if payload.schema_config is None:
            raise AppError(
                status_code=400,
                code="SCHEMA_CONFIG_REQUIRED",
                message="schema_config is required for to_json_schema mode.",
            )
        return MetadataRoundtripResponse(
            schema_config=payload.schema_config,
            json_schema=metadata_schema_to_json_schema(payload.schema_config),
        )
    if payload.mode == "from_json_schema":
        if payload.json_schema is None:
            raise AppError(
                status_code=400,
                code="JSON_SCHEMA_REQUIRED",
                message="json_schema is required for from_json_schema mode.",
            )
        try:
            restored = json_schema_to_metadata_schema(payload.json_schema)
        except ValueError as exc:
            raise AppError(status_code=400, code="INVALID_JSON_SCHEMA", message=str(exc)) from exc
        return MetadataRoundtripResponse(
            schema_config=restored,
            json_schema=metadata_schema_to_json_schema(restored),
        )
    layered = resolve_layered_metadata(
        target_default=payload.target_default,
        dataset_metadata=payload.dataset_metadata,
        case_metadata=payload.case_metadata,
        schema=payload.schema_config,
    )
    return MetadataRoundtripResponse(
        schema_config=payload.schema_config,
        layered_result=layered,
    )


@router.get(
    "/projects/{project_id}/payload-mappings",
    response_model=list[TargetPayloadMappingResponse],
)
def list_payload_mappings(
    project_id: str,
    auth: Annotated[tuple[User, UserSession], Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[TargetPayloadMappingResponse]:
    user, _ = auth
    get_owned_project(project_id, db, user)
    rows = (
        db.execute(
            select(TargetPayloadMapping)
            .where(TargetPayloadMapping.project_id == project_id)
            .order_by(
                TargetPayloadMapping.mapping_key.asc(),
                TargetPayloadMapping.version_number.desc(),
            )
        )
        .scalars()
        .all()
    )
    return [
        TargetPayloadMappingResponse(
            id=r.id,
            project_id=r.project_id,
            target_id=r.target_id,
            mapping_key=r.mapping_key,
            name=r.name,
            version_number=r.version_number,
            adapter_type=r.adapter_type,
            mapping_config=TargetPayloadMappingConfig.model_validate_json(r.mapping_json),
            status=r.status,
            created_at=r.created_at,
        )
        for r in rows
    ]


@router.post(
    "/projects/{project_id}/payload-mappings",
    response_model=TargetPayloadMappingResponse,
    status_code=201,
)
def create_payload_mapping(
    project_id: str,
    payload: TargetPayloadMappingCreateRequest,
    auth: Annotated[tuple[User, UserSession], Depends(require_session_csrf)],
    db: Annotated[Session, Depends(get_db)],
) -> TargetPayloadMappingResponse:
    """Create a versioned Target Payload Mapping (CP08)."""
    user, _ = auth
    get_owned_project(project_id, db, user)
    if payload.target_id:
        tgt = db.get(Target, payload.target_id)
        if tgt is None or tgt.project_id != project_id:
            raise AppError(
                status_code=404,
                code="TARGET_NOT_FOUND",
                message="Target not found in project.",
            )
    mc = payload.mapping_config
    max_ver = db.execute(
        select(func.max(TargetPayloadMapping.version_number)).where(
            TargetPayloadMapping.project_id == project_id,
            TargetPayloadMapping.mapping_key == mc.mapping_key,
        )
    ).scalar()
    next_ver = (int(max_ver) if max_ver is not None else 0) + 1
    versioned_mc = mc.model_copy(update={"version_number": next_ver})
    rec = TargetPayloadMapping(
        project_id=project_id,
        target_id=payload.target_id,
        mapping_key=versioned_mc.mapping_key,
        name=versioned_mc.name,
        version_number=next_ver,
        adapter_type=versioned_mc.adapter_type,
        mapping_json=versioned_mc.model_dump_json(),
        status="active",
        created_by=user.id,
    )
    db.add(rec)
    db.flush()
    record_audit_event(
        db,
        actor_user_id=user.id,
        project_id=project_id,
        entity_type="target_payload_mapping",
        entity_id=rec.id,
        action="create",
        summary={"mapping_key": rec.mapping_key, "version_number": next_ver},
    )
    db.commit()
    db.refresh(rec)
    return TargetPayloadMappingResponse(
        id=rec.id,
        project_id=rec.project_id,
        target_id=rec.target_id,
        mapping_key=rec.mapping_key,
        name=rec.name,
        version_number=rec.version_number,
        adapter_type=rec.adapter_type,
        mapping_config=versioned_mc,
        status=rec.status,
        created_at=rec.created_at,
    )


@router.post(
    "/projects/{project_id}/payload-mappings/dry-preview",
    response_model=PayloadDryPreviewResult,
)
def dry_preview_payload_mapping(
    project_id: str,
    payload: PayloadDryPreviewRequest,
    auth: Annotated[tuple[User, UserSession], Depends(require_session_csrf)],
    db: Annotated[Session, Depends(get_db)],
) -> PayloadDryPreviewResult:
    """Zero-network deterministic target payload dry preview (P40-AC16, P40-AC17, IA402-03)."""
    user, _ = auth
    get_owned_project(project_id, db, user)
    mc = _resolve_payload_mapping_strict(
        db,
        project_id,
        mapping_id=payload.mapping_id,
        mapping_config=payload.mapping_config,
        required=True,
    )
    assert mc is not None
    return render_target_payload_dry_preview(
        mc,
        turn_input=payload.turn_input,
        resolved_metadata=payload.resolved_metadata,
        variables=payload.variables,
        session_policy=payload.session_policy,
        conversation_key=payload.conversation_key,
        turn_index=payload.turn_index,
    )


def _resolve_payload_mapping_strict(
    db: Session,
    project_id: str,
    *,
    mapping_id: str | None,
    mapping_config: TargetPayloadMappingConfig | None,
    required: bool = False,
) -> TargetPayloadMappingConfig | None:
    persisted_cfg: TargetPayloadMappingConfig | None = None
    if mapping_id:
        rec = db.get(TargetPayloadMapping, mapping_id)
        if rec is None or rec.project_id != project_id:
            raise AppError(
                status_code=404,
                code="PAYLOAD_MAPPING_NOT_FOUND",
                message="Target payload mapping not found in project.",
            )
        if rec.target_id:
            tgt = db.get(Target, rec.target_id)
            if tgt is None or tgt.project_id != project_id:
                raise AppError(
                    status_code=404,
                    code="TARGET_NOT_FOUND",
                    message="Referenced target not found in project.",
                )
        persisted_cfg = TargetPayloadMappingConfig.model_validate_json(rec.mapping_json)
        if mapping_config is not None and persisted_cfg.model_dump() != mapping_config.model_dump():
            raise AppError(
                status_code=409,
                code="PAYLOAD_MAPPING_CONFLICT",
                message=(
                    "Inline payload_mapping_config conflicts with persisted payload_mapping_id; "
                    "omit payload_mapping_id or save a new mapping version."
                ),
            )
        return persisted_cfg
    if mapping_config is not None:
        return mapping_config
    if required:
        raise AppError(
            status_code=400,
            code="PAYLOAD_MAPPING_REQUIRED",
            message="Either mapping_id or mapping_config must be provided.",
        )
    return None


def _resolve_profile_and_schema(
    db: Session,
    project_id: str,
    payload: WorkbookPreviewRequest,
) -> tuple[
    ImportProfileConfig,
    MetadataSchemaConfig | None,
    TargetPayloadMappingConfig | None,
]:
    """Strictly validate ownership & inline/ID equivalence for all integration refs (IA402-03)."""
    profile_cfg: ImportProfileConfig | None = None
    if payload.import_profile_id:
        rec = db.get(ImportProfile, payload.import_profile_id)
        if rec is None or rec.project_id != project_id:
            raise AppError(
                status_code=404,
                code="IMPORT_PROFILE_NOT_FOUND",
                message="Import profile not found in project.",
            )
        persisted_prof = ImportProfileConfig.model_validate_json(rec.config_json)
        if (
            payload.profile_config is not None
            and persisted_prof.model_dump() != payload.profile_config.model_dump()
        ):
            raise AppError(
                status_code=409,
                code="IMPORT_PROFILE_CONFLICT",
                message=(
                    "Inline profile_config conflicts with persisted import_profile_id; "
                    "omit import_profile_id or save a new profile version."
                ),
            )
        profile_cfg = persisted_prof
    elif payload.profile_config is not None:
        profile_cfg = payload.profile_config

    if profile_cfg is None:
        raise AppError(
            status_code=400,
            code="IMPORT_PROFILE_REQUIRED",
            message="Either import_profile_id or profile_config must be provided.",
        )

    schema_cfg: MetadataSchemaConfig | None = None
    if payload.metadata_schema_id:
        srec = db.get(MetadataSchemaProfile, payload.metadata_schema_id)
        if srec is None or srec.project_id != project_id:
            raise AppError(
                status_code=404,
                code="METADATA_SCHEMA_NOT_FOUND",
                message="Metadata schema profile not found in project.",
            )
        persisted_schema = MetadataSchemaConfig.model_validate_json(srec.schema_json)
        if (
            payload.metadata_schema_config is not None
            and persisted_schema.model_dump() != payload.metadata_schema_config.model_dump()
        ):
            raise AppError(
                status_code=409,
                code="METADATA_SCHEMA_CONFLICT",
                message=(
                    "Inline metadata_schema_config conflicts with persisted metadata_schema_id; "
                    "omit metadata_schema_id or save a new schema version."
                ),
            )
        schema_cfg = persisted_schema
    elif payload.metadata_schema_config is not None:
        schema_cfg = payload.metadata_schema_config

    payload_cfg = _resolve_payload_mapping_strict(
        db,
        project_id,
        mapping_id=payload.payload_mapping_id,
        mapping_config=payload.payload_mapping_config,
        required=False,
    )
    return profile_cfg, schema_cfg, payload_cfg


def _attach_per_turn_payload_validation(
    preview: WorkbookCompilationPreview,
    payload_mapping_cfg: TargetPayloadMappingConfig | None,
) -> WorkbookCompilationPreview:
    """Validate target payload mapping across EVERY compiled conversation & turn (IA402-05)."""
    if payload_mapping_cfg is None:
        return preview
    turns_input: list[dict[str, Any]] = []
    for conv in preview.compiled_conversations:
        for trn in conv.turns:
            turns_input.append(
                {
                    "conversation_key": conv.conversation_key,
                    "turn_index": trn.turn_index,
                    "source_row_number": trn.source_row_number,
                    "session_policy": (
                        conv.session_policy if trn.turn_index == 1 else "continue_session"
                    ),
                    "turn_input": trn.input_payload,
                    "resolved_metadata": trn.resolved_metadata,
                    "variables": {},
                }
            )
    batch_res = validate_all_turns_payload_mapping(payload_mapping_cfg, turns=turns_input)
    preview.payload_validation_summary = batch_res.model_dump()
    if not batch_res.is_valid:
        failed_rows: set[int] = set()
        for piss in batch_res.issues:
            preview.row_issues.append(
                WorkbookRowIssue(
                    row_number=piss.source_row_number,
                    sheet_name=preview.selected_sheet,
                    field=f"payload.{piss.target_path}",
                    code=piss.code,
                    severity="blocking",
                    message=(f"[{piss.conversation_key} T{piss.turn_index}] {piss.message}"),
                )
            )
            if piss.source_row_number > 0:
                failed_rows.add(piss.source_row_number)
        for rr in preview.raw_rows:
            if rr.source_row_number in failed_rows:
                rr.is_valid = False
        preview.blocking_issue_count = sum(
            1 for i in preview.row_issues if i.severity == "blocking"
        )
        preview.invalid_row_count = sum(1 for rr in preview.raw_rows if not rr.is_valid)
        preview.valid_row_count = preview.total_rows - preview.invalid_row_count
        preview.can_publish = preview.blocking_issue_count == 0 and preview.total_rows > 0
    return preview


@router.post(
    "/datasets/{dataset_id}/workbook/preview",
    response_model=WorkbookCompilationPreview,
)
def preview_dataset_workbook(
    dataset_id: str,
    payload: WorkbookPreviewRequest,
    auth: Annotated[tuple[User, UserSession], Depends(require_session_csrf)],
    db: Annotated[Session, Depends(get_db)],
) -> WorkbookCompilationPreview:
    """Compile multi-sheet workbook with profile, metadata & payload validation (0 network)."""
    user, _ = auth
    ds = _get_owned_dataset_for_prep(db, dataset_id, user)
    raw = _decode_b64_xlsx(payload.content_base64)
    profile_cfg, schema_cfg, payload_cfg = _resolve_profile_and_schema(db, ds.project_id, payload)
    ds_meta: dict[str, Any] | None = None
    if ds.current_draft_version_id:
        dv_cur = db.get(DatasetVersion, ds.current_draft_version_id)
        if dv_cur is not None and dv_cur.variables_json:
            loaded_vars = json.loads(dv_cur.variables_json)
            if isinstance(loaded_vars, dict) and loaded_vars:
                ds_meta = loaded_vars
    try:
        preview = parse_workbook_with_profile(
            raw_bytes=raw,
            filename=payload.filename,
            profile=profile_cfg,
            sheet_name=payload.sheet_name,
            header_row=payload.header_row,
            metadata_schema=schema_cfg,
            dataset_metadata=ds_meta,
        )
    except DatasetImportError as exc:
        raise AppError(status_code=400, code=exc.code, message=exc.message) from exc
    return _attach_per_turn_payload_validation(preview, payload_cfg)


@router.post(
    "/datasets/{dataset_id}/workbook/commit-draft",
    response_model=DatasetIntegrationConfigResponse,
)
def commit_dataset_workbook_draft(
    dataset_id: str,
    payload: WorkbookCommitDraftRequest,
    request: Request,
    auth: Annotated[tuple[User, UserSession], Depends(require_session_csrf)],
    db: Annotated[Session, Depends(get_db)],
) -> DatasetIntegrationConfigResponse:
    """Save lossless workbook draft + local source artifact + compiled conversations (CP09)."""
    user, _ = auth
    ds = _get_owned_dataset_for_prep(db, dataset_id, user)
    if not ds.current_draft_version_id:
        raise AppError(
            status_code=409,
            code="NO_ACTIVE_DRAFT",
            message="Dataset has no active mutable draft version.",
        )
    dv = db.get(DatasetVersion, ds.current_draft_version_id)
    if dv is None or dv.is_immutable or dv.status != "draft":
        raise AppError(
            status_code=409,
            code="DATASET_VERSION_IMMUTABLE",
            message="Target dataset version is immutable.",
        )

    raw = _decode_b64_xlsx(payload.content_base64)
    # IA402-03: Validate ALL integration IDs & inline equivalence BEFORE any artifact/DB write!
    profile_cfg, schema_cfg, payload_cfg = _resolve_profile_and_schema(db, ds.project_id, payload)
    ds_vars_dict: dict[str, Any] | None = None
    if dv.variables_json:
        loaded_dv_vars = json.loads(dv.variables_json)
        if isinstance(loaded_dv_vars, dict) and loaded_dv_vars:
            ds_vars_dict = loaded_dv_vars
    try:
        preview = parse_workbook_with_profile(
            raw_bytes=raw,
            filename=payload.filename,
            profile=profile_cfg,
            sheet_name=payload.sheet_name,
            header_row=payload.header_row,
            metadata_schema=schema_cfg,
            dataset_metadata=ds_vars_dict,
        )
    except DatasetImportError as exc:
        raise AppError(status_code=400, code=exc.code, message=exc.message) from exc
    preview = _attach_per_turn_payload_validation(preview, payload_cfg)

    # PD06: Persist local synthetic workbook source + SHA-256 checksum via ArtifactStore
    artifact_store = request.app.state.artifact_store
    saved = artifact_store.write_bytes(
        project_id=ds.project_id,
        run_id=f"workbook_{dv.id}",
        artifact_id=f"src_{preview.source_checksum_sha256[:16]}",
        data=raw,
        content_type="application/octet-stream",
    )
    art_ref = ArtifactRef(
        project_id=ds.project_id,
        storage_backend="filesystem",
        artifact_uri=saved.relative_uri,
        content_type=saved.content_type,
        byte_size=saved.byte_size,
        sha256=saved.sha256,
        is_raw_sensitive=False,
        created_by=user.id,
    )
    db.add(art_ref)
    db.flush()

    if payload.replace_existing_cases:
        existing_cases = (
            db.execute(select(TestCase).where(TestCase.dataset_version_id == dv.id)).scalars().all()
        )
        for ec in existing_cases:
            db.delete(ec)
        db.flush()

    existing_keys = {
        k
        for (k,) in db.execute(
            select(TestCase.external_case_key).where(TestCase.dataset_version_id == dv.id)
        ).all()
    }

    for conv in preview.compiled_conversations:
        ext_key = conv.conversation_key
        if ext_key in existing_keys:
            ext_key = f"{ext_key}_{preview.source_checksum_sha256[:6]}"
        existing_keys.add(ext_key)

        tc = TestCase(
            dataset_version_id=dv.id,
            external_case_key=ext_key,
            title=conv.title[:300],
            lifecycle_status="draft",
            business_domain=conv.source_sheet[:120],
            variables_json=json.dumps(
                {
                    "input_metadata": conv.resolved_metadata,
                    "session_policy": conv.session_policy,
                    "source_sheet": conv.source_sheet,
                    "source_row_numbers": conv.source_row_numbers,
                },
                sort_keys=True,
                ensure_ascii=False,
            ),
            case_expected_json=json.dumps(
                {
                    "expected_flows": sorted(
                        {t.expected_flow for t in conv.turns if t.expected_flow}
                    ),
                    "traceability_links": [
                        lnk.model_dump() for t in conv.turns for lnk in t.traceability_links
                    ],
                },
                sort_keys=True,
                ensure_ascii=False,
            ),
            input_fingerprint=conv.input_fingerprint,
        )
        db.add(tc)
        db.flush()

        for turn in conv.turns:
            db.add(
                TestTurn(
                    test_case_id=tc.id,
                    turn_index=turn.turn_index,
                    input_type=turn.input_type,
                    input_payload_json=json.dumps(
                        turn.input_payload, sort_keys=True, ensure_ascii=False
                    ),
                    expected_behavior=turn.expected_behavior,
                    expected_output_json=json.dumps(
                        {
                            "expected_flow": turn.expected_flow,
                            "raw_row_key": turn.raw_row_key,
                            "source_row_number": turn.source_row_number,
                            "unmapped_fields": turn.unmapped_fields,
                        },
                        sort_keys=True,
                        ensure_ascii=False,
                    ),
                    structured_assertions_json="[]",
                    preconditions_json=json.dumps(
                        {
                            "raw": turn.preconditions_raw,
                            "entries": [p.model_dump() for p in turn.preconditions],
                            "resolved_metadata": turn.resolved_metadata,
                        },
                        sort_keys=True,
                        ensure_ascii=False,
                    ),
                    rule_version_ids_json="[]",
                )
            )

    existing_cfg = db.execute(
        select(DatasetIntegrationConfig).where(DatasetIntegrationConfig.dataset_version_id == dv.id)
    ).scalar_one_or_none()
    if existing_cfg is None:
        existing_cfg = DatasetIntegrationConfig(dataset_version_id=dv.id)
        db.add(existing_cfg)

    existing_cfg.import_profile_id = payload.import_profile_id
    existing_cfg.metadata_schema_id = payload.metadata_schema_id
    existing_cfg.payload_mapping_id = payload.payload_mapping_id
    existing_cfg.source_artifact_ref_id = art_ref.id
    existing_cfg.source_filename = preview.source_filename
    existing_cfg.source_checksum_sha256 = preview.source_checksum_sha256
    existing_cfg.selected_sheet = preview.selected_sheet
    existing_cfg.header_row = preview.header_row
    existing_cfg.blocking_issue_count = preview.blocking_issue_count

    # IA402-05: Persist exact effective inline/saved configs so publish never null-drops them
    preview_payload = preview.model_dump()
    preview_payload["_effective_configs"] = {
        "import_profile": {
            "source": "persisted" if payload.import_profile_id else "inline",
            "id": payload.import_profile_id,
            "profile_key": profile_cfg.profile_key,
            "version_number": profile_cfg.version_number,
            "config": profile_cfg.model_dump(),
        },
        "metadata_schema": (
            {
                "source": "persisted" if payload.metadata_schema_id else "inline",
                "id": payload.metadata_schema_id,
                "schema_key": schema_cfg.schema_key,
                "version_number": schema_cfg.version_number,
                "schema": schema_cfg.model_dump(),
            }
            if schema_cfg is not None
            else None
        ),
        "payload_mapping": (
            {
                "source": "persisted" if payload.payload_mapping_id else "inline",
                "id": payload.payload_mapping_id,
                "mapping_key": payload_cfg.mapping_key,
                "version_number": payload_cfg.version_number,
                "mapping": payload_cfg.model_dump(),
            }
            if payload_cfg is not None
            else None
        ),
    }
    existing_cfg.compiled_preview_json = json.dumps(
        preview_payload, sort_keys=True, ensure_ascii=False
    )
    existing_cfg.updated_at = _utcnow()
    dv.draft_revision += 1
    dv.updated_at = _utcnow()
    db.flush()

    record_audit_event(
        db,
        actor_user_id=user.id,
        project_id=ds.project_id,
        entity_type="dataset_integration_config",
        entity_id=existing_cfg.id,
        action="commit_workbook_draft",
        summary={
            "dataset_id": ds.id,
            "dataset_version_id": dv.id,
            "selected_sheet": preview.selected_sheet,
            "conversation_count": preview.conversation_count,
            "blocking_issue_count": preview.blocking_issue_count,
            "source_checksum_sha256": preview.source_checksum_sha256,
        },
    )
    db.commit()
    db.refresh(existing_cfg)

    return DatasetIntegrationConfigResponse(
        id=existing_cfg.id,
        dataset_version_id=existing_cfg.dataset_version_id,
        import_profile_id=existing_cfg.import_profile_id,
        metadata_schema_id=existing_cfg.metadata_schema_id,
        payload_mapping_id=existing_cfg.payload_mapping_id,
        source_artifact_ref_id=existing_cfg.source_artifact_ref_id,
        source_filename=existing_cfg.source_filename,
        source_checksum_sha256=existing_cfg.source_checksum_sha256,
        selected_sheet=existing_cfg.selected_sheet,
        header_row=existing_cfg.header_row,
        blocking_issue_count=existing_cfg.blocking_issue_count,
        can_publish=existing_cfg.blocking_issue_count == 0,
        is_immutable=existing_cfg.is_immutable,
        compiled_preview=json.loads(existing_cfg.compiled_preview_json),
        frozen_snapshot=(
            json.loads(existing_cfg.frozen_snapshot_json)
            if existing_cfg.frozen_snapshot_json
            else None
        ),
        updated_at=existing_cfg.updated_at,
    )


@router.get(
    "/dataset-versions/{version_id}/integration-config",
    response_model=DatasetIntegrationConfigResponse | None,
)
def get_dataset_version_integration_config(
    version_id: str,
    auth: Annotated[tuple[User, UserSession], Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> DatasetIntegrationConfigResponse | None:
    """Read draft or immutable published Phase 4.0 integration config snapshot (P40-AC20)."""
    user, _ = auth
    dv = db.get(DatasetVersion, version_id)
    if dv is None:
        raise AppError(
            status_code=404,
            code="DATASET_VERSION_NOT_FOUND",
            message="Dataset version not found.",
        )
    _get_owned_dataset_for_prep(db, dv.dataset_id, user)
    cfg = db.execute(
        select(DatasetIntegrationConfig).where(DatasetIntegrationConfig.dataset_version_id == dv.id)
    ).scalar_one_or_none()
    if cfg is None:
        return None
    return DatasetIntegrationConfigResponse(
        id=cfg.id,
        dataset_version_id=cfg.dataset_version_id,
        import_profile_id=cfg.import_profile_id,
        metadata_schema_id=cfg.metadata_schema_id,
        payload_mapping_id=cfg.payload_mapping_id,
        source_artifact_ref_id=cfg.source_artifact_ref_id,
        source_filename=cfg.source_filename,
        source_checksum_sha256=cfg.source_checksum_sha256,
        selected_sheet=cfg.selected_sheet,
        header_row=cfg.header_row,
        blocking_issue_count=cfg.blocking_issue_count,
        can_publish=cfg.blocking_issue_count == 0,
        is_immutable=cfg.is_immutable,
        compiled_preview=json.loads(cfg.compiled_preview_json),
        frozen_snapshot=(
            json.loads(cfg.frozen_snapshot_json) if cfg.frozen_snapshot_json else None
        ),
        updated_at=cfg.updated_at,
    )
