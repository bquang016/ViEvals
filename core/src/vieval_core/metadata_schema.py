"""No-code Metadata Schema, Precondition, Traceability & Target Payload Dry-Preview Core (P4.0).

Covers CP05, CP06 (model), CP07, CP08, CP09 (raw JSON parse status).
Zero FastAPI/Starlette dependency and zero network I/O.
"""

from __future__ import annotations

import copy
import json
from collections.abc import Mapping, Sequence
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from vieval_core.dataset_variables import resolve_placeholders
from vieval_core.target_adapters import assert_no_embedded_credentials

MetadataFieldType = Literal[
    "string",
    "number",
    "integer",
    "boolean",
    "null",
    "object",
    "array",
]


class MetadataFieldSpec(BaseModel):
    """Recursive field definition for a No-code Metadata Schema Profile (CP05, P40-AC09-12)."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=120)
    field_type: MetadataFieldType = "string"
    required: bool = False
    nullable: bool = False
    default_value: Any = None
    has_default: bool = False
    description: str = ""
    properties: list[MetadataFieldSpec] = Field(default_factory=list)
    items: MetadataFieldSpec | None = None

    @model_validator(mode="after")
    def _validate_structure(self) -> MetadataFieldSpec:
        if self.field_type != "object" and self.properties:
            raise ValueError(
                f"Field '{self.name}' of type '{self.field_type}' cannot declare nested properties."
            )
        if self.field_type != "array" and self.items is not None:
            raise ValueError(
                f"Field '{self.name}' of type '{self.field_type}' cannot declare array items."
            )
        return self


MetadataFieldSpec.model_rebuild()


class MetadataSchemaConfig(BaseModel):
    """Versioned No-code Metadata Schema Profile (CP05)."""

    model_config = ConfigDict(extra="forbid")

    schema_key: str = Field(min_length=1, max_length=120)
    name: str = Field(min_length=1, max_length=200)
    version_number: int = Field(default=1, ge=1)
    description: str = ""
    allow_additional_properties: bool = True
    fields: list[MetadataFieldSpec] = Field(default_factory=list)


class MetadataValidationIssue(BaseModel):
    model_config = ConfigDict(extra="forbid")

    path: str
    code: str
    message: str


class MetadataValidationResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    is_valid: bool
    normalized_data: dict[str, Any] = Field(default_factory=dict)
    issues: list[MetadataValidationIssue] = Field(default_factory=list)


class LayeredMetadataResult(BaseModel):
    """Result of deterministic metadata layering (PD01: test_case > dataset > target_default).

    Keeps input_metadata, request_metadata, and observed_trace_metadata strictly separated.
    """

    model_config = ConfigDict(extra="forbid")

    input_metadata: dict[str, Any] = Field(default_factory=dict)
    request_metadata: dict[str, Any] = Field(default_factory=dict)
    observed_trace_metadata: dict[str, Any] = Field(default_factory=dict)
    precedence_applied: list[str] = Field(
        default_factory=lambda: ["test_case", "dataset_version", "target_default"]
    )
    issues: list[MetadataValidationIssue] = Field(default_factory=list)

    @property
    def is_valid(self) -> bool:
        return len(self.issues) == 0


def _check_scalar_type(value: Any, expected: MetadataFieldType) -> bool:
    if expected == "null":
        return value is None
    if expected == "boolean":
        return isinstance(value, bool)
    if expected == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if expected == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if expected == "string":
        return isinstance(value, str)
    if expected == "object":
        return isinstance(value, dict)
    if expected == "array":
        return isinstance(value, list)
    return False


def _validate_value_recursive(
    value: Any,
    spec: MetadataFieldSpec,
    path: str,
    issues: list[MetadataValidationIssue],
) -> Any:
    if value is None:
        if spec.nullable or spec.field_type == "null":
            return None
        issues.append(
            MetadataValidationIssue(
                path=path,
                code="METADATA_NULL_NOT_ALLOWED",
                message=f"Field '{path}' does not allow null.",
            )
        )
        return None

    if not _check_scalar_type(value, spec.field_type):
        issues.append(
            MetadataValidationIssue(
                path=path,
                code="METADATA_TYPE_MISMATCH",
                message=(
                    f"Field '{path}' expected type '{spec.field_type}', "
                    f"got '{type(value).__name__}'."
                ),
            )
        )
        return value

    if spec.field_type == "object":
        assert isinstance(value, dict)
        out_obj: dict[str, Any] = dict(value)
        for prop_spec in spec.properties:
            prop_path = f"{path}.{prop_spec.name}"
            if prop_spec.name not in out_obj:
                if prop_spec.has_default:
                    out_obj[prop_spec.name] = copy.deepcopy(prop_spec.default_value)
                elif prop_spec.required:
                    issues.append(
                        MetadataValidationIssue(
                            path=prop_path,
                            code="METADATA_REQUIRED_MISSING",
                            message=f"Required metadata field '{prop_path}' is missing.",
                        )
                    )
            else:
                out_obj[prop_spec.name] = _validate_value_recursive(
                    out_obj[prop_spec.name], prop_spec, prop_path, issues
                )
        return out_obj

    if spec.field_type == "array":
        assert isinstance(value, list)
        if spec.items is None:
            return list(value)
        out_arr: list[Any] = []
        for idx, elem in enumerate(value):
            out_arr.append(_validate_value_recursive(elem, spec.items, f"{path}[{idx}]", issues))
        return out_arr

    return value


def validate_metadata_against_schema(
    data: Mapping[str, Any] | None,
    schema: MetadataSchemaConfig,
) -> MetadataValidationResult:
    """Validate metadata dict against a MetadataSchemaConfig (P40-AC09, AC10, AC12)."""
    issues: list[MetadataValidationIssue] = []
    source = dict(data) if data is not None else {}
    normalized: dict[str, Any] = copy.deepcopy(source)
    declared = {f.name: f for f in schema.fields}

    if not schema.allow_additional_properties:
        for extra_key in sorted(k for k in source if k not in declared):
            issues.append(
                MetadataValidationIssue(
                    path=extra_key,
                    code="METADATA_ADDITIONAL_PROPERTY_FORBIDDEN",
                    message=f"Unexpected metadata field '{extra_key}' is not allowed by schema.",
                )
            )

    for field_spec in schema.fields:
        if field_spec.name not in normalized:
            if field_spec.has_default:
                normalized[field_spec.name] = copy.deepcopy(field_spec.default_value)
            elif field_spec.required:
                issues.append(
                    MetadataValidationIssue(
                        path=field_spec.name,
                        code="METADATA_REQUIRED_MISSING",
                        message=f"Required metadata field '{field_spec.name}' is missing.",
                    )
                )
        else:
            normalized[field_spec.name] = _validate_value_recursive(
                normalized[field_spec.name], field_spec, field_spec.name, issues
            )

    return MetadataValidationResult(
        is_valid=len(issues) == 0,
        normalized_data=normalized,
        issues=issues,
    )


def _field_spec_to_json_schema(spec: MetadataFieldSpec) -> dict[str, Any]:
    node: dict[str, Any] = {}
    if spec.nullable and spec.field_type != "null":
        node["type"] = [spec.field_type, "null"]
    else:
        node["type"] = spec.field_type
    if spec.description:
        node["description"] = spec.description
    if spec.has_default:
        node["default"] = copy.deepcopy(spec.default_value)
    if spec.field_type == "object":
        node["properties"] = {p.name: _field_spec_to_json_schema(p) for p in spec.properties}
        req = [p.name for p in spec.properties if p.required]
        if req:
            node["required"] = req
    if spec.field_type == "array" and spec.items is not None:
        item_node = _field_spec_to_json_schema(spec.items)
        item_node["x-item-name"] = spec.items.name
        node["items"] = item_node
    return node


def metadata_schema_to_json_schema(schema: MetadataSchemaConfig) -> dict[str, Any]:
    """Export MetadataSchemaConfig to standard JSON Schema dict (P40-AC11)."""
    out: dict[str, Any] = {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "title": schema.name,
        "x-schema-key": schema.schema_key,
        "x-version-number": schema.version_number,
        "description": schema.description,
        "type": "object",
        "additionalProperties": schema.allow_additional_properties,
        "properties": {f.name: _field_spec_to_json_schema(f) for f in schema.fields},
        "required": [f.name for f in schema.fields if f.required],
    }
    return out


def _json_schema_to_field_spec(
    name: str, node: Mapping[str, Any], *, is_required: bool
) -> MetadataFieldSpec:
    raw_type = node.get("type", "string")
    nullable = False
    field_type: MetadataFieldType = "string"
    if isinstance(raw_type, list):
        non_null = [t for t in raw_type if t != "null"]
        nullable = "null" in raw_type
        cand = non_null[0] if non_null else "null"
        if cand in ("string", "number", "integer", "boolean", "null", "object", "array"):
            field_type = cand  # type: ignore[assignment]
        else:
            raise ValueError(f"Unsupported JSON schema type '{cand}' for field '{name}'.")
    elif isinstance(raw_type, str):
        if raw_type in ("string", "number", "integer", "boolean", "null", "object", "array"):
            field_type = raw_type  # type: ignore[assignment]
        else:
            raise ValueError(f"Unsupported JSON schema type '{raw_type}' for field '{name}'.")
    else:
        raise ValueError(f"Invalid JSON schema 'type' for field '{name}'.")

    has_default = "default" in node
    default_value = copy.deepcopy(node["default"]) if has_default else None
    props: list[MetadataFieldSpec] = []
    if field_type == "object":
        raw_props = node.get("properties")
        req_set = set(node.get("required") or [])
        if isinstance(raw_props, Mapping):
            for prop_name, prop_node in raw_props.items():
                if isinstance(prop_node, Mapping):
                    props.append(
                        _json_schema_to_field_spec(
                            str(prop_name),
                            prop_node,
                            is_required=str(prop_name) in req_set,
                        )
                    )
    items_spec: MetadataFieldSpec | None = None
    if field_type == "array" and isinstance(node.get("items"), Mapping):
        item_name = str(node["items"].get("x-item-name") or f"{name}_item")
        items_spec = _json_schema_to_field_spec(item_name, node["items"], is_required=False)

    return MetadataFieldSpec(
        name=name,
        field_type=field_type,
        required=is_required,
        nullable=nullable,
        has_default=has_default,
        default_value=default_value,
        description=str(node.get("description") or ""),
        properties=props,
        items=items_spec,
    )


def json_schema_to_metadata_schema(
    json_schema: Mapping[str, Any],
    *,
    schema_key: str | None = None,
    name: str | None = None,
    version_number: int | None = None,
) -> MetadataSchemaConfig:
    """Import standard JSON Schema dict into MetadataSchemaConfig losslessly (P40-AC11)."""
    if json_schema.get("type") not in (None, "object"):
        raise ValueError("Root metadata JSON Schema must have type='object'.")
    raw_props = json_schema.get("properties")
    if raw_props is None:
        raw_props = {}
    if not isinstance(raw_props, Mapping):
        raise ValueError("JSON Schema 'properties' must be an object.")
    req_set = set(json_schema.get("required") or [])
    fields = [
        _json_schema_to_field_spec(str(k), v, is_required=str(k) in req_set)
        for k, v in raw_props.items()
        if isinstance(v, Mapping)
    ]
    resolved_key = schema_key or str(json_schema.get("x-schema-key") or "custom_metadata")
    resolved_name = name or str(json_schema.get("title") or resolved_key)
    resolved_ver = version_number or int(json_schema.get("x-version-number") or 1)
    allow_extra = bool(json_schema.get("additionalProperties", True))
    return MetadataSchemaConfig(
        schema_key=resolved_key,
        name=resolved_name,
        version_number=resolved_ver,
        description=str(json_schema.get("description") or ""),
        allow_additional_properties=allow_extra,
        fields=fields,
    )


def _json_value_kind(val: Any) -> str:
    if val is None:
        return "null"
    if isinstance(val, bool):
        return "boolean"
    if isinstance(val, (int, float)):
        return "number"
    if isinstance(val, str):
        return "string"
    if isinstance(val, dict):
        return "object"
    if isinstance(val, list):
        return "array"
    return type(val).__name__


def _deep_merge_layer(
    base: dict[str, Any],
    override: Mapping[str, Any],
    *,
    layer_name: str,
    path_prefix: str,
    issues: list[MetadataValidationIssue],
) -> dict[str, Any]:
    merged = copy.deepcopy(base)
    for k, v in override.items():
        cur_path = f"{path_prefix}.{k}" if path_prefix else k
        if k not in merged:
            merged[k] = copy.deepcopy(v)
            continue
        existing = merged[k]
        if isinstance(existing, dict) and isinstance(v, Mapping):
            merged[k] = _deep_merge_layer(
                existing,
                v,
                layer_name=layer_name,
                path_prefix=cur_path,
                issues=issues,
            )
            continue
        existing_kind = _json_value_kind(existing)
        new_kind = _json_value_kind(v)
        if existing_kind != new_kind and existing is not None and v is not None:
            issues.append(
                MetadataValidationIssue(
                    path=cur_path,
                    code="METADATA_TYPE_COLLISION",
                    message=(
                        f"Metadata type collision at '{cur_path}' in layer '{layer_name}': "
                        f"lower layer has '{existing_kind}', higher layer has '{new_kind}'."
                    ),
                )
            )
        merged[k] = copy.deepcopy(v)
    return merged


def resolve_layered_metadata(
    *,
    target_default: Mapping[str, Any] | None = None,
    dataset_metadata: Mapping[str, Any] | None = None,
    case_metadata: Mapping[str, Any] | None = None,
    schema: MetadataSchemaConfig | None = None,
) -> LayeredMetadataResult:
    """Resolve metadata using PD01 precedence: test_case > dataset_version > target_default."""
    issues: list[MetadataValidationIssue] = []
    merged: dict[str, Any] = copy.deepcopy(dict(target_default or {}))
    if dataset_metadata:
        merged = _deep_merge_layer(
            merged,
            dataset_metadata,
            layer_name="dataset_version",
            path_prefix="",
            issues=issues,
        )
    if case_metadata:
        merged = _deep_merge_layer(
            merged,
            case_metadata,
            layer_name="test_case",
            path_prefix="",
            issues=issues,
        )

    if schema is not None:
        val_res = validate_metadata_against_schema(merged, schema)
        merged = val_res.normalized_data
        issues.extend(val_res.issues)

    return LayeredMetadataResult(
        input_metadata=copy.deepcopy(dict(case_metadata or {})),
        request_metadata=merged,
        observed_trace_metadata={},
        issues=issues,
    )


# --- CP06 Precondition Model & CP07 Traceability Model ---


class PreconditionEntry(BaseModel):
    """Structured precondition entry for No-code Precondition Builder (CP06, P40-AC13-14)."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["session_policy", "metadata_setup", "variable_fixture", "custom_ref"]
    raw_token: str = Field(min_length=1, max_length=300)
    ref_key: str | None = None
    params: dict[str, Any] = Field(default_factory=dict)
    resolved_value: Any = None
    status: Literal["resolved", "unresolved", "invalid"] = "resolved"
    message: str | None = None


class TraceabilityLinkSpec(BaseModel):
    """Many-to-many versioned traceability link (CP07, PD05, P40-AC15).

    Explicitly keeps expected_flow separate from observed_trace_flow, and enforces
    strict scope boundaries (row | conversation | flow | global) with zero implicit leakage.
    """

    model_config = ConfigDict(extra="forbid")

    scope: Literal["row", "conversation", "flow", "global"] = "row"
    target_key: str | None = None
    rule_id: str | None = None
    requirement_id: str | None = None
    expected_flow: str | None = None
    expected_behavior_ref: str | None = None
    source_sheet: str = ""
    source_version: str = "v1"
    conversation_key: str = ""
    turn_index: int | None = None
    provenance: dict[str, Any] = Field(default_factory=dict)


# --- CP08 Target Payload Mapping & Zero-Network Dry Preview ---


class PayloadFieldMapping(BaseModel):
    """Single target payload field mapping rule (CP08, P40-AC16-17)."""

    model_config = ConfigDict(extra="forbid")

    target_path: str = Field(min_length=1, max_length=200)
    source_kind: Literal[
        "input_text",
        "input_json",
        "session_id_placeholder",
        "metadata_path",
        "variable",
        "static",
    ]
    source_path: str | None = None
    value_type: MetadataFieldType = "string"
    required: bool = False
    nullable: bool = False
    default_value: Any = None
    has_default: bool = False


class TargetPayloadMappingConfig(BaseModel):
    """Versioned Target Payload Mapping linked to Phase 2 REST/Langflow adapters (CP08)."""

    model_config = ConfigDict(extra="forbid")

    mapping_key: str = Field(min_length=1, max_length=120)
    name: str = Field(min_length=1, max_length=200)
    version_number: int = Field(default=1, ge=1)
    adapter_type: Literal["rest", "langflow"] = "rest"
    base_template: dict[str, Any] = Field(default_factory=dict)
    field_mappings: list[PayloadFieldMapping] = Field(default_factory=list)


class PayloadDryPreviewIssue(BaseModel):
    model_config = ConfigDict(extra="forbid")

    target_path: str
    code: str
    message: str


class PayloadDryPreviewResult(BaseModel):
    """Deterministic zero-network dry preview of rendered target request payload (P40-AC16-17)."""

    model_config = ConfigDict(extra="forbid")

    is_valid: bool
    network_calls_made: int = 0
    session_policy: str
    session_placeholder: str
    rendered_payload: dict[str, Any] = Field(default_factory=dict)
    issues: list[PayloadDryPreviewIssue] = Field(default_factory=list)


def _extract_nested(mapping: Mapping[str, Any], dot_path: str | None) -> tuple[bool, Any]:
    if not dot_path:
        return True, dict(mapping)
    cur: Any = mapping
    for part in dot_path.split("."):
        if isinstance(cur, Mapping) and part in cur:
            cur = cur[part]
        else:
            return False, None
    return True, cur


def _set_nested(target: dict[str, Any], dot_path: str, value: Any) -> None:
    parts = [p for p in dot_path.split(".") if p]
    if not parts:
        return
    cur = target
    for part in parts[:-1]:
        nxt = cur.get(part)
        if not isinstance(nxt, dict):
            nxt = {}
            cur[part] = nxt
        cur = nxt
    cur[parts[-1]] = value


def _detect_payload_target_path_collisions(
    field_mappings: list[PayloadFieldMapping],
) -> list[PayloadDryPreviewIssue]:
    """Detect duplicate target_path or parent/child path collisions (IA402-05)."""
    issues: list[PayloadDryPreviewIssue] = []
    seen_parts: list[tuple[str, list[str]]] = []
    for fm in field_mappings:
        parts = [p for p in fm.target_path.split(".") if p]
        if not parts:
            issues.append(
                PayloadDryPreviewIssue(
                    target_path=fm.target_path,
                    code="PAYLOAD_TARGET_PATH_INVALID",
                    message=f"Invalid empty target_path '{fm.target_path}'.",
                )
            )
            continue
        for prev_path, prev_parts in seen_parts:
            if parts == prev_parts:
                issues.append(
                    PayloadDryPreviewIssue(
                        target_path=fm.target_path,
                        code="PAYLOAD_TARGET_PATH_COLLISION",
                        message=f"Duplicate payload target_path '{fm.target_path}'.",
                    )
                )
            else:
                shorter = min(len(parts), len(prev_parts))
                if parts[:shorter] == prev_parts[:shorter]:
                    issues.append(
                        PayloadDryPreviewIssue(
                            target_path=fm.target_path,
                            code="PAYLOAD_TARGET_PATH_COLLISION",
                            message=(
                                f"Payload target_path '{fm.target_path}' collides with "
                                f"ancestor/descendant path '{prev_path}'."
                            ),
                        )
                    )
        seen_parts.append((fm.target_path, parts))
    return issues


def render_target_payload_dry_preview(
    mapping: TargetPayloadMappingConfig,
    *,
    turn_input: Mapping[str, Any],
    resolved_metadata: Mapping[str, Any] | None = None,
    variables: Mapping[str, Any] | None = None,
    session_policy: str = "new_session",
    conversation_key: str = "conv_1",
    turn_index: int = 1,
) -> PayloadDryPreviewResult:
    """Render target request payload in-memory with zero network calls (P40-AC16, P40-AC17)."""
    issues: list[PayloadDryPreviewIssue] = _detect_payload_target_path_collisions(
        mapping.field_mappings
    )
    meta = dict(resolved_metadata or {})
    vars_dict = dict(variables or {})
    session_placeholder = (
        f"{{{{DRY_RUN_SESSION_NEW:{conversation_key}}}}}"
        if session_policy == "new_session"
        else f"{{{{DRY_RUN_SESSION_CONTINUE:{conversation_key}}}}}"
    )

    rendered: dict[str, Any] = copy.deepcopy(mapping.base_template)
    # Resolve any {{var}} placeholders inside base_template deterministically
    var_res = resolve_placeholders(
        rendered,
        dataset_variables=vars_dict,
        case_variables={"session_id": session_placeholder, "turn_index": turn_index},
    )
    if isinstance(var_res.resolved_payload, dict):
        rendered = var_res.resolved_payload

    for fm in mapping.field_mappings:
        found = False
        val: Any = None
        if fm.source_kind == "input_text":
            if "text" in turn_input:
                found, val = True, turn_input["text"]
            elif fm.source_path:
                found, val = _extract_nested(turn_input, fm.source_path)
        elif fm.source_kind == "input_json":
            found, val = _extract_nested(turn_input, fm.source_path)
        elif fm.source_kind == "session_id_placeholder":
            found, val = True, session_placeholder
        elif fm.source_kind == "metadata_path":
            found, val = _extract_nested(meta, fm.source_path)
        elif fm.source_kind == "variable":
            found, val = _extract_nested(vars_dict, fm.source_path)
        elif fm.source_kind == "static":
            found, val = True, copy.deepcopy(fm.default_value)

        if not found:
            if fm.has_default:
                val = copy.deepcopy(fm.default_value)
                found = True
            elif fm.required:
                issues.append(
                    PayloadDryPreviewIssue(
                        target_path=fm.target_path,
                        code="PAYLOAD_REQUIRED_FIELD_MISSING",
                        message=(
                            f"Required payload field '{fm.target_path}' could not be resolved "
                            f"from {fm.source_kind}:{fm.source_path or ''}."
                        ),
                    )
                )
                continue
            else:
                continue

        if val is None:
            if not (fm.nullable or fm.value_type == "null"):
                issues.append(
                    PayloadDryPreviewIssue(
                        target_path=fm.target_path,
                        code="PAYLOAD_NULL_NOT_ALLOWED",
                        message=f"Payload field '{fm.target_path}' does not allow null.",
                    )
                )
        elif not _check_scalar_type(val, fm.value_type):
            issues.append(
                PayloadDryPreviewIssue(
                    target_path=fm.target_path,
                    code="PAYLOAD_TYPE_MISMATCH",
                    message=(
                        f"Payload field '{fm.target_path}' expected '{fm.value_type}', "
                        f"got '{type(val).__name__}'."
                    ),
                )
            )

        _set_nested(rendered, fm.target_path, val)

    try:
        assert_no_embedded_credentials(rendered, "rendered_payload")
    except ValueError as exc:
        issues.append(
            PayloadDryPreviewIssue(
                target_path="rendered_payload",
                code="EMBEDDED_CREDENTIAL_FORBIDDEN",
                message=str(exc),
            )
        )

    return PayloadDryPreviewResult(
        is_valid=len(issues) == 0,
        network_calls_made=0,
        session_policy=session_policy,
        session_placeholder=session_placeholder,
        rendered_payload=rendered,
        issues=issues,
    )


class PayloadTurnValidationIssue(BaseModel):
    model_config = ConfigDict(extra="forbid")

    conversation_key: str
    turn_index: int
    source_row_number: int = 0
    target_path: str
    code: str
    message: str


class PayloadBatchValidationResult(BaseModel):
    """Complete per-conversation/per-turn dry payload validation result (IA402-05)."""

    model_config = ConfigDict(extra="forbid")

    is_valid: bool
    network_calls_made: int = 0
    total_turns_checked: int = 0
    failed_turn_count: int = 0
    issues: list[PayloadTurnValidationIssue] = Field(default_factory=list)


def validate_all_turns_payload_mapping(
    mapping: TargetPayloadMappingConfig,
    *,
    turns: Sequence[Mapping[str, Any]],
) -> PayloadBatchValidationResult:
    """Validate target payload mapping across every conversation and turn (zero network)."""
    all_issues: list[PayloadTurnValidationIssue] = []
    failed_turns: set[tuple[str, int]] = set()
    for item in turns:
        conv_key = str(item.get("conversation_key") or "conv_1")
        turn_idx = int(item.get("turn_index") or 1)
        row_no = int(item.get("source_row_number") or 0)
        session_pol = str(
            item.get("session_policy") or ("new_session" if turn_idx == 1 else "continue_session")
        )
        res = render_target_payload_dry_preview(
            mapping,
            turn_input=item.get("turn_input") or {},
            resolved_metadata=item.get("resolved_metadata") or {},
            variables=item.get("variables") or {},
            session_policy=session_pol,
            conversation_key=conv_key,
            turn_index=turn_idx,
        )
        if not res.is_valid:
            failed_turns.add((conv_key, turn_idx))
            for iss in res.issues:
                all_issues.append(
                    PayloadTurnValidationIssue(
                        conversation_key=conv_key,
                        turn_index=turn_idx,
                        source_row_number=row_no,
                        target_path=iss.target_path,
                        code=iss.code,
                        message=iss.message,
                    )
                )
    return PayloadBatchValidationResult(
        is_valid=len(all_issues) == 0,
        network_calls_made=0,
        total_turns_checked=len(turns),
        failed_turn_count=len(failed_turns),
        issues=all_issues,
    )


# --- CP09 Raw JSON Parse Status Preservation (Malformed Control-Char Contract) ---


class RawJsonParseResult(BaseModel):
    """Preserves raw text + parse status for malformed JSON payloads (CP09)."""

    model_config = ConfigDict(extra="forbid")

    raw_text: str
    parse_status: Literal["valid_json", "malformed_json", "empty"]
    parsed_value: Any = None
    error_message: str | None = None


def parse_raw_json_with_status(raw_text: str | None) -> RawJsonParseResult:
    """Parse JSON while preserving raw text and explicit parse_status on control-char errors."""
    if raw_text is None or raw_text == "":
        return RawJsonParseResult(raw_text="", parse_status="empty")
    try:
        parsed = json.loads(raw_text)
        return RawJsonParseResult(
            raw_text=raw_text,
            parse_status="valid_json",
            parsed_value=parsed,
        )
    except json.JSONDecodeError as exc:
        return RawJsonParseResult(
            raw_text=raw_text,
            parse_status="malformed_json",
            parsed_value=None,
            error_message=f"Malformed JSON at line {exc.lineno} col {exc.colno}: {exc.msg}",
        )
