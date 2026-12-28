"""Multi-sheet Excel Workbook Inspector, Import Profiles & Session Boundary Compiler (P4.0).

Covers CP01, CP02, CP03, CP04, CP06, CP07 (sheet linkage), CP09.
Generic Core: zero FoodGo/Langfuse/$RESET hardcoding; zero FastAPI/Starlette dependency.
"""

from __future__ import annotations

import hashlib
import io
import json
import re
from collections.abc import Mapping
from typing import Any, Literal

import openpyxl
from pydantic import BaseModel, ConfigDict, Field

from vieval_core.dataset_import import (
    MAX_IMPORT_BYTES,
    MAX_IMPORT_ROWS,
    DatasetImportError,
    _is_dangerous_formula_string,
    _validate_xlsx_zip_bounds,
    unescape_spreadsheet_cell,
)
from vieval_core.dataset_variables import compute_case_input_fingerprint, json_semantic_equal
from vieval_core.metadata_schema import (
    MetadataSchemaConfig,
    PreconditionEntry,
    TraceabilityLinkSpec,
    resolve_layered_metadata,
)


class SheetSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sheet_name: str
    sheet_index: int
    row_count: int
    column_count: int
    detected_headers: list[str] = Field(default_factory=list)
    sample_rows: list[list[Any]] = Field(default_factory=list)


class WorkbookInspectionResult(BaseModel):
    """Multi-sheet workbook inspection result without defaulting to wb.active (CP01, P40-AC01)."""

    model_config = ConfigDict(extra="forbid")

    filename: str
    source_checksum_sha256: str
    sheet_names: list[str]
    sheets: list[SheetSummary]


class SessionBoundaryPolicy(BaseModel):
    """Configurable session boundary & precondition grammar (CP06, P40-AC26-AC33)."""

    model_config = ConfigDict(extra="forbid")

    mode: Literal["marker_in_column", "row_per_case", "explicit_conversation_id"] = (
        "marker_in_column"
    )
    reset_markers: list[str] = Field(default_factory=list)
    marker_match_mode: Literal["token", "line", "exact"] = "token"
    missing_initial_boundary_policy: Literal[
        "require_explicit_policy",
        "start_new_conversation",
        "error",
    ] = "require_explicit_policy"
    continuation_without_marker: Literal["continue_previous", "new_conversation"] = (
        "continue_previous"
    )
    metadata_ref_prefixes: list[str] = Field(default_factory=list)
    unknown_marker_policy: Literal["preserve_and_block_publish", "warn_only"] = (
        "preserve_and_block_publish"
    )


def _default_transforms() -> list[Literal["trim", "normalize_newlines"]]:
    return ["trim", "normalize_newlines"]


class ImportProfileConfig(BaseModel):
    """Reusable versioned Import Profile (CP02, CP03, CP04, P40-AC03-AC08)."""

    model_config = ConfigDict(extra="forbid")

    profile_key: str = Field(min_length=1, max_length=120)
    name: str = Field(min_length=1, max_length=200)
    version_number: int = Field(default=1, ge=1)
    description: str = ""
    source_sheet_aliases: list[str] = Field(default_factory=list)
    preconditions_sheet_aliases: list[str] = Field(default_factory=list)
    traceability_sheet_aliases: list[str] = Field(default_factory=list)
    header_row: int = Field(default=1, ge=1, le=50)
    column_mappings: dict[str, list[str]] = Field(default_factory=dict)
    required_fields: list[str] = Field(default_factory=lambda: ["input_payload"])
    unmapped_behavior: Literal["preserve_raw", "error"] = "preserve_raw"
    transforms: list[Literal["trim", "normalize_newlines"]] = Field(
        default_factory=_default_transforms
    )
    session_boundary_policy: SessionBoundaryPolicy = Field(default_factory=SessionBoundaryPolicy)
    inline_precondition_defs: dict[str, Any] = Field(default_factory=dict)
    inline_traceability_links: list[TraceabilityLinkSpec] = Field(default_factory=list)


class WorkbookRowIssue(BaseModel):
    model_config = ConfigDict(extra="forbid")

    row_number: int
    sheet_name: str
    field: str | None = None
    code: str
    severity: Literal["blocking", "warning"] = "blocking"
    message: str
    raw_value: Any = None


class CompiledTurn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    turn_index: int
    source_row_number: int
    source_sheet: str
    raw_row_key: str | None = None
    section_name: str = ""
    input_type: Literal["text", "json"] = "text"
    input_payload: dict[str, Any] = Field(default_factory=dict)
    expected_behavior: str = ""
    expected_flow: str | None = None
    preconditions_raw: str = ""
    preconditions: list[PreconditionEntry] = Field(default_factory=list)
    resolved_metadata: dict[str, Any] = Field(default_factory=dict)
    traceability_links: list[TraceabilityLinkSpec] = Field(default_factory=list)
    raw_fields: dict[str, Any] = Field(default_factory=dict)
    unmapped_fields: dict[str, Any] = Field(default_factory=dict)


class CompiledConversation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    conversation_key: str
    title: str
    source_sheet: str
    external_user_id: str | None = None
    session_policy: Literal["new_session", "implicit_initial_session"] = "new_session"
    source_row_numbers: list[int] = Field(default_factory=list)
    turns: list[CompiledTurn] = Field(default_factory=list)
    resolved_metadata: dict[str, Any] = Field(default_factory=dict)
    input_fingerprint: str = ""
    has_blocking_issues: bool = False


class RawWorkbookRow(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_row_number: int
    source_sheet: str
    raw_row_key: str | None = None
    raw_fields: dict[str, Any] = Field(default_factory=dict)
    unmapped_fields: dict[str, Any] = Field(default_factory=dict)
    is_valid: bool = True


class WorkbookCompilationPreview(BaseModel):
    """Lossless row-level & conversation-level preview before draft save / publish (CP09)."""

    model_config = ConfigDict(extra="forbid")

    source_filename: str
    source_checksum_sha256: str
    profile_key: str
    profile_version: int
    available_sheets: list[str]
    selected_sheet: str
    preconditions_sheet_used: str | None = None
    traceability_sheet_used: str | None = None
    header_row: int
    detected_columns: list[str] = Field(default_factory=list)
    applied_mapping: dict[str, str] = Field(default_factory=dict)
    unmapped_columns: list[str] = Field(default_factory=list)
    total_rows: int = 0
    valid_row_count: int = 0
    invalid_row_count: int = 0
    conversation_count: int = 0
    blocking_issue_count: int = 0
    warning_count: int = 0
    can_publish: bool = False
    resolved_precondition_refs: dict[str, Any] = Field(default_factory=dict)
    unresolved_precondition_refs: list[str] = Field(default_factory=list)
    compiled_conversations: list[CompiledConversation] = Field(default_factory=list)
    raw_rows: list[RawWorkbookRow] = Field(default_factory=list)
    row_issues: list[WorkbookRowIssue] = Field(default_factory=list)
    payload_validation_summary: dict[str, Any] | None = None


def build_company_six_field_template_profile() -> ImportProfileConfig:
    """Configurable 6-field company workbook template (CP03, CP04, CP06 — config only)."""
    return ImportProfileConfig(
        profile_key="company_qa_six_field_v1",
        name="QA/QC 6-Field Workbook Template (Configurable)",
        version_number=1,
        description=(
            "Configurable template mapping id, section_name, custom_preconds/custom_precond, "
            "custom_nlp_sample, custom_nlp_expected_dialog, and flow with $RESET boundaries."
        ),
        source_sheet_aliases=["Test data"],
        preconditions_sheet_aliases=["PRECONDITIONS", "_PRECONDITIONS"],
        traceability_sheet_aliases=["Traceability"],
        header_row=1,
        column_mappings={
            "raw_row_key": ["id"],
            "section_name": ["section_name"],
            "preconditions_raw": ["custom_preconds", "custom_precond"],
            "input_payload": ["custom_nlp_sample"],
            "expected_behavior": ["custom_nlp_expected_dialog"],
            "expected_flow": ["flow"],
        },
        required_fields=["input_payload"],
        unmapped_behavior="preserve_raw",
        transforms=["trim", "normalize_newlines"],
        session_boundary_policy=SessionBoundaryPolicy(
            mode="marker_in_column",
            reset_markers=["$RESET"],
            marker_match_mode="token",
            missing_initial_boundary_policy="require_explicit_policy",
            continuation_without_marker="continue_previous",
            metadata_ref_prefixes=["_USER_METADATA_"],
            unknown_marker_policy="preserve_and_block_publish",
        ),
    )


def build_structured_uat_workbook_profile() -> ImportProfileConfig:
    """Generic structured multi-turn UAT workbook template (case_key/conversation_key)."""
    return ImportProfileConfig(
        profile_key="structured_uat_workbook_v1",
        name="Structured Multi-Turn UAT Workbook Template",
        version_number=1,
        description=(
            "Generic structured UAT workbook mapping case_key, conversation_key, turn_index, "
            "category, precondition, input_payload, expected_behavior, and traceability_ref "
            "with explicit conversation grouping and $RESET session boundaries."
        ),
        source_sheet_aliases=["Test data", "Test Cases", "Cases"],
        preconditions_sheet_aliases=["PRECONDITIONS", "_PRECONDITIONS"],
        traceability_sheet_aliases=["Traceability"],
        header_row=1,
        column_mappings={
            "conversation_key": ["conversation_key", "conversation_id", "conv_key"],
            "raw_row_key": ["case_key", "external_case_key", "id"],
            "turn_index": ["turn_index", "turn_no", "turn"],
            "section_name": ["category", "section_name"],
            "preconditions_raw": [
                "precondition",
                "preconditions",
                "custom_preconds",
                "custom_precond",
            ],
            "input_payload": ["input_payload", "input", "prompt"],
            "expected_behavior": ["expected_behavior", "expected"],
            "expected_flow": ["expected_flow", "flow"],
            "traceability_ref": ["traceability_ref", "trace_ref"],
        },
        required_fields=["input_payload"],
        unmapped_behavior="preserve_raw",
        transforms=["trim", "normalize_newlines"],
        session_boundary_policy=SessionBoundaryPolicy(
            mode="explicit_conversation_id",
            reset_markers=["$RESET"],
            marker_match_mode="token",
            missing_initial_boundary_policy="start_new_conversation",
            continuation_without_marker="continue_previous",
            metadata_ref_prefixes=["_USER_METADATA_"],
            unknown_marker_policy="preserve_and_block_publish",
        ),
    )


def build_helpdesk_template_profile() -> ImportProfileConfig:
    """Independent synthetic IT Helpdesk Assistant template (CP10, P40-AC33)."""
    return ImportProfileConfig(
        profile_key="it_helpdesk_assistant_v1",
        name="IT Helpdesk Assistant Workbook Template",
        version_number=1,
        description=(
            "Independent JSON target workbook template using custom #NEW_TICKET_SESSION "
            "and _TICKET_CTX_* markers (zero FoodGo/Langfuse/$RESET dependency)."
        ),
        source_sheet_aliases=["Helpdesk Cases", "Test data"],
        preconditions_sheet_aliases=["CONTEXT_PROFILES", "PRECONDITIONS"],
        traceability_sheet_aliases=["Policy Matrix", "Traceability"],
        header_row=1,
        column_mappings={
            "raw_row_key": ["case_ref", "id"],
            "section_name": ["category", "section_name"],
            "preconditions_raw": ["setup_markers", "preconditions"],
            "input_payload": ["employee_query", "input"],
            "expected_behavior": ["expected_resolution", "expected"],
            "expected_flow": ["expected_queue", "flow"],
        },
        required_fields=["input_payload"],
        unmapped_behavior="preserve_raw",
        transforms=["trim", "normalize_newlines"],
        session_boundary_policy=SessionBoundaryPolicy(
            mode="marker_in_column",
            reset_markers=["#NEW_TICKET_SESSION"],
            marker_match_mode="token",
            missing_initial_boundary_policy="require_explicit_policy",
            continuation_without_marker="continue_previous",
            metadata_ref_prefixes=["_TICKET_CTX_"],
            unknown_marker_policy="preserve_and_block_publish",
        ),
    )


def inspect_xlsx_sheets(
    raw_bytes: bytes,
    *,
    filename: str = "workbook.xlsx",
    sample_limit: int = 5,
    max_bytes: int = MAX_IMPORT_BYTES,
) -> WorkbookInspectionResult:
    """List all sheets in an XLSX workbook with headers and sample rows (CP01, P40-AC01)."""
    if not raw_bytes:
        raise DatasetImportError("IMPORT_EMPTY_FILE", "Uploaded workbook is empty.")
    if len(raw_bytes) > max_bytes:
        raise DatasetImportError(
            "IMPORT_FILE_TOO_LARGE",
            f"Uploaded workbook exceeds maximum size of {max_bytes} bytes.",
        )
    _validate_xlsx_zip_bounds(raw_bytes)
    checksum = hashlib.sha256(raw_bytes).hexdigest()
    try:
        wb = openpyxl.load_workbook(io.BytesIO(raw_bytes), read_only=True, data_only=False)
    except Exception as exc:
        raise DatasetImportError("IMPORT_MALFORMED_XLSX", "Unable to parse XLSX workbook.") from exc

    try:
        sheet_names = list(wb.sheetnames)
        if not sheet_names:
            raise DatasetImportError("IMPORT_EMPTY_FILE", "Workbook contains no worksheets.")
        summaries: list[SheetSummary] = []
        for idx, sname in enumerate(sheet_names):
            ws = wb[sname]
            row_count = 0
            col_count = 0
            detected_headers: list[str] = []
            samples: list[list[Any]] = []
            for r_idx, r_vals in enumerate(ws.iter_rows(values_only=True), start=1):
                if r_vals is None:
                    continue
                vals = [unescape_spreadsheet_cell(v) for v in r_vals]
                if not any(v is not None and str(v).strip() != "" for v in vals):
                    continue
                row_count += 1
                col_count = max(col_count, len(vals))
                if not detected_headers:
                    detected_headers = [str(v).strip() if v is not None else "" for v in vals]
                elif len(samples) < sample_limit:
                    samples.append(vals)
                if r_idx > MAX_IMPORT_ROWS + 50:
                    break
            summaries.append(
                SheetSummary(
                    sheet_name=sname,
                    sheet_index=idx,
                    row_count=row_count,
                    column_count=col_count,
                    detected_headers=[h for h in detected_headers if h],
                    sample_rows=samples,
                )
            )
        return WorkbookInspectionResult(
            filename=filename,
            source_checksum_sha256=checksum,
            sheet_names=sheet_names,
            sheets=summaries,
        )
    finally:
        wb.close()


def _find_matching_sheet(available_sheets: list[str], aliases: list[str]) -> str | None:
    lower_map = {s.lower(): s for s in available_sheets}
    for alias in aliases:
        if alias in available_sheets:
            return alias
        if alias.lower() in lower_map:
            return lower_map[alias.lower()]
    return None


def _alloc_unique_col_key(base_key: str, reserved_lower: set[str]) -> str:
    """Allocate a case-insensitively unique internal key that never collides with real headers."""
    if base_key.lower() not in reserved_lower:
        reserved_lower.add(base_key.lower())
        return base_key
    suffix = 1
    while True:
        cand = f"{base_key}_dup{suffix}"
        if cand.lower() not in reserved_lower:
            reserved_lower.add(cand.lower())
            return cand
        suffix += 1


def _read_sheet_table(
    ws: Any,
    *,
    header_row: int,
    sheet_name: str,
) -> tuple[list[str], list[tuple[int, dict[str, Any]]], list[WorkbookRowIssue]]:
    """Read a sheet table losslessly; detect duplicate/ambiguous headers & unheaded data."""
    raw_headers: list[str] = []
    col_keys: list[str] = []
    detected_headers: list[str] = []
    records: list[tuple[int, dict[str, Any]]] = []
    issues: list[WorkbookRowIssue] = []
    reserved_keys_lower: set[str] = set()
    extra_unheaded_keys: dict[int, str] = {}

    for r_idx, r_vals in enumerate(ws.iter_rows(values_only=True), start=1):
        if r_idx < header_row:
            continue
        if r_idx == header_row:
            raw_headers = [str(c).strip() if c is not None else "" for c in (r_vals or ())]
            if not any(raw_headers):
                raise DatasetImportError(
                    "IMPORT_MISSING_HEADERS",
                    f"Header row {header_row} in sheet '{sheet_name}' is empty.",
                )
            # IA403-01: Pre-reserve ALL real headers (normalized) so generated duplicate/unheaded
            # keys can NEVER collide with any real header regardless of column order.
            reserved_keys_lower = {h.lower() for h in raw_headers if h}
            seen_norm: dict[str, tuple[int, str]] = {}
            for col_idx, col_name in enumerate(raw_headers):
                if not col_name:
                    col_keys.append(
                        _alloc_unique_col_key(f"__unheaded_col_{col_idx + 1}", reserved_keys_lower)
                    )
                    continue
                norm = col_name.lower()
                if norm in seen_norm:
                    first_col_idx, first_name = seen_norm[norm]
                    pos_key = _alloc_unique_col_key(
                        f"{col_name}__col_{col_idx + 1}", reserved_keys_lower
                    )
                    col_keys.append(pos_key)
                    detected_headers.append(pos_key)
                    issues.append(
                        WorkbookRowIssue(
                            row_number=header_row,
                            sheet_name=sheet_name,
                            field=col_name,
                            code="DUPLICATE_HEADER",
                            severity="blocking",
                            message=(
                                f"Duplicate/ambiguous header '{col_name}' at column {col_idx + 1} "
                                f"(conflicts with '{first_name}' at column {first_col_idx + 1})."
                            ),
                            raw_value={
                                "header": col_name,
                                "column_index": col_idx + 1,
                                "first_header": first_name,
                                "first_column_index": first_col_idx + 1,
                            },
                        )
                    )
                else:
                    seen_norm[norm] = (col_idx, col_name)
                    col_keys.append(col_name)
                    detected_headers.append(col_name)
            continue
        if len(records) >= MAX_IMPORT_ROWS:
            raise DatasetImportError(
                "IMPORT_ROW_LIMIT_EXCEEDED",
                f"Sheet '{sheet_name}' exceeds maximum of {MAX_IMPORT_ROWS} rows.",
            )
        if r_vals is None or all(v is None or str(v).strip() == "" for v in r_vals):
            continue
        row_dict: dict[str, Any] = {}
        max_len = max(len(raw_headers), len(r_vals))
        for col_idx in range(max_len):
            val = r_vals[col_idx] if col_idx < len(r_vals) else None
            has_val = val is not None and str(val).strip() != ""
            if col_idx < len(raw_headers) and raw_headers[col_idx]:
                row_dict[col_keys[col_idx]] = val
            elif has_val:
                if col_idx < len(col_keys):
                    unheaded_key = col_keys[col_idx]
                else:
                    if col_idx not in extra_unheaded_keys:
                        extra_unheaded_keys[col_idx] = _alloc_unique_col_key(
                            f"__unheaded_col_{col_idx + 1}", reserved_keys_lower
                        )
                    unheaded_key = extra_unheaded_keys[col_idx]
                row_dict[unheaded_key] = val
                issues.append(
                    WorkbookRowIssue(
                        row_number=r_idx,
                        sheet_name=sheet_name,
                        field=unheaded_key,
                        code="UNHEADED_COLUMN_DATA",
                        severity="blocking",
                        message=(
                            f"Non-empty value in unheaded column {col_idx + 1} at row {r_idx} "
                            f"of sheet '{sheet_name}' (preserved raw, blocks publish)."
                        ),
                        raw_value=val,
                    )
                )
        records.append((r_idx, row_dict))
    if not raw_headers:
        raise DatasetImportError(
            "IMPORT_EMPTY_FILE",
            f"Sheet '{sheet_name}' has no header row at index {header_row}.",
        )
    return detected_headers, records, issues


def _extract_preconditions_sheet_refs(
    ws: Any,
    sheet_name: str,
) -> tuple[dict[str, Any], dict[str, str], list[WorkbookRowIssue]]:
    """Extract key -> JSON value lookup from a configurable PRECONDITIONS sheet (CP06, IA402-01)."""
    resolved: dict[str, Any] = {}
    raw_map: dict[str, str] = {}
    issues: list[WorkbookRowIssue] = []

    rows_list = list(ws.iter_rows(values_only=True))
    if not rows_list:
        return resolved, raw_map, issues

    # Detect whether row 1 is a header row (e.g. key/name + value/json/payload)
    first_raw = [str(c).strip() if c is not None else "" for c in (rows_list[0] or ())]
    first_cells = [c.lower() for c in first_raw]
    start_idx = 0
    key_col = 0
    val_col = 1
    if any(h in {"key", "name", "ref", "ref_key", "precondition_key", "id"} for h in first_cells):
        start_idx = 1
        seen_hdrs: dict[str, int] = {}
        for i, h in enumerate(first_cells):
            if h:
                if h in seen_hdrs:
                    issues.append(
                        WorkbookRowIssue(
                            row_number=1,
                            sheet_name=sheet_name,
                            field=first_raw[i],
                            code="DUPLICATE_HEADER",
                            severity="blocking",
                            message=(
                                f"Duplicate header '{first_raw[i]}' in preconditions sheet "
                                f"'{sheet_name}' (columns {seen_hdrs[h] + 1} and {i + 1})."
                            ),
                            raw_value=first_raw[i],
                        )
                    )
                else:
                    seen_hdrs[h] = i
            if h in {"key", "name", "ref", "ref_key", "precondition_key", "id"}:
                key_col = i
            elif h in {
                "value",
                "json",
                "payload",
                "metadata_json",
                "default_metadata_json",
                "definition",
                "content",
            }:
                val_col = i

    seen_ref_norm: dict[str, tuple[int, str]] = {}
    for offset, row_vals in enumerate(rows_list[start_idx:], start=start_idx + 1):
        if row_vals is None or all(v is None or str(v).strip() == "" for v in row_vals):
            continue
        raw_key = row_vals[key_col] if len(row_vals) > key_col else None
        raw_val = row_vals[val_col] if len(row_vals) > val_col else None
        # Check for unheaded/extra populated columns beyond key/value
        for col_i, cell_v in enumerate(row_vals):
            if col_i in (key_col, val_col):
                continue
            if cell_v is not None and str(cell_v).strip() != "":
                hdr_missing = start_idx == 1 and (col_i >= len(first_raw) or not first_raw[col_i])
                if hdr_missing:
                    issues.append(
                        WorkbookRowIssue(
                            row_number=offset,
                            sheet_name=sheet_name,
                            field=f"__unheaded_col_{col_i + 1}",
                            code="UNHEADED_COLUMN_DATA",
                            severity="blocking",
                            message=(
                                f"Non-empty value in unheaded column {col_i + 1} at row {offset} "
                                f"of preconditions sheet '{sheet_name}'."
                            ),
                            raw_value=cell_v,
                        )
                    )

        if raw_key is None or str(raw_key).strip() == "":
            if raw_val is not None and str(raw_val).strip() != "":
                issues.append(
                    WorkbookRowIssue(
                        row_number=offset,
                        sheet_name=sheet_name,
                        field="key",
                        code="PRECONDITION_MISSING_KEY",
                        severity="blocking",
                        message=(
                            f"Row {offset} in preconditions sheet '{sheet_name}' has a value "
                            "without a precondition key."
                        ),
                        raw_value=raw_val,
                    )
                )
            continue

        ref_key = str(unescape_spreadsheet_cell(raw_key)).strip()
        ref_norm = ref_key.lower()
        if ref_norm in seen_ref_norm:
            prev_row, prev_key = seen_ref_norm[ref_norm]
            issues.append(
                WorkbookRowIssue(
                    row_number=offset,
                    sheet_name=sheet_name,
                    field=ref_key,
                    code="DUPLICATE_PRECONDITION_REF",
                    severity="blocking",
                    message=(
                        f"Duplicate precondition reference '{ref_key}' in '{sheet_name}' "
                        f"at row {offset} (conflicts with '{prev_key}' at row {prev_row}). "
                        "First definition preserved; resolve duplicate before publish."
                    ),
                    raw_value=raw_val,
                )
            )
            continue
        seen_ref_norm[ref_norm] = (offset, ref_key)

        if _is_dangerous_formula_string(raw_val):
            issues.append(
                WorkbookRowIssue(
                    row_number=offset,
                    sheet_name=sheet_name,
                    field=ref_key,
                    code="FORMULA_NOT_ALLOWED",
                    severity="blocking",
                    message=f"Formula rejected in preconditions sheet for '{ref_key}'.",
                    raw_value=raw_val,
                )
            )
            continue
        cleaned_val = unescape_spreadsheet_cell(raw_val)
        raw_str = "" if cleaned_val is None else str(cleaned_val)
        raw_map[ref_key] = raw_str
        if isinstance(cleaned_val, (dict, list)):
            resolved[ref_key] = cleaned_val
            continue
        if raw_str.strip() == "":
            issues.append(
                WorkbookRowIssue(
                    row_number=offset,
                    sheet_name=sheet_name,
                    field=ref_key,
                    code="PRECONDITION_REF_EMPTY",
                    severity="blocking",
                    message=(
                        f"Precondition reference '{ref_key}' in '{sheet_name}' has empty value."
                    ),
                    raw_value=raw_str,
                )
            )
            continue
        try:
            parsed = json.loads(raw_str)
            resolved[ref_key] = parsed
        except json.JSONDecodeError as exc:
            issues.append(
                WorkbookRowIssue(
                    row_number=offset,
                    sheet_name=sheet_name,
                    field=ref_key,
                    code="PRECONDITION_REF_INVALID_JSON",
                    severity="blocking",
                    message=(
                        f"Precondition reference '{ref_key}' in '{sheet_name}' is not valid JSON: "
                        f"{exc.msg}"
                    ),
                    raw_value=raw_str,
                )
            )
    return resolved, raw_map, issues


_VALID_TRACE_SCOPES = {"row", "conversation", "flow", "global"}


def _extract_traceability_sheet_links(
    ws: Any,
    sheet_name: str,
) -> tuple[list[TraceabilityLinkSpec], list[WorkbookRowIssue]]:
    """Extract strictly-scoped traceability links without silent skip or implicit broadening."""
    links: list[TraceabilityLinkSpec] = []
    issues: list[WorkbookRowIssue] = []
    try:
        headers, records, table_issues = _read_sheet_table(ws, header_row=1, sheet_name=sheet_name)
    except DatasetImportError as exc:
        issues.append(
            WorkbookRowIssue(
                row_number=1,
                sheet_name=sheet_name,
                field=None,
                code="MALFORMED_TRACEABILITY_SHEET",
                severity="blocking",
                message=f"Malformed traceability sheet '{sheet_name}': {exc.message}",
            )
        )
        return links, issues

    issues.extend(table_issues)
    header_lower = {h.lower(): h for h in headers}

    def _pick(row: Mapping[str, Any], candidates: tuple[str, ...]) -> str | None:
        for cand in candidates:
            actual = header_lower.get(cand)
            if actual and row.get(actual) is not None and str(row[actual]).strip():
                return str(unescape_spreadsheet_cell(row[actual])).strip()
        return None

    for row_no, row in records:
        rule_id = _pick(row, ("rule_id", "rule_code", "rule"))
        req_id = _pick(row, ("requirement_id", "req_id", "requirement"))
        exp_flow = _pick(row, ("flow", "expected_flow", "business_flow"))
        exp_beh = _pick(row, ("expected_behavior", "expected_behavior_ref", "behavior"))
        src_ver = _pick(row, ("version", "source_version", "rule_version")) or "v1"
        row_key = _pick(row, ("case_id", "id", "raw_row_key", "external_case_key"))
        trace_ref = _pick(row, ("traceability_ref", "trace_ref"))
        conv_key = _pick(row, ("conversation_key", "conversation_id", "conv_key"))
        raw_scope = _pick(row, ("scope", "link_scope", "target_scope"))

        if not any((rule_id, req_id, exp_beh)):
            issues.append(
                WorkbookRowIssue(
                    row_number=row_no,
                    sheet_name=sheet_name,
                    field="rule_id",
                    code="TRACEABILITY_EMPTY_RULE_REF",
                    severity="blocking",
                    message=(
                        f"Traceability row {row_no} in '{sheet_name}' must specify at least one "
                        "of rule_id, requirement_id, or expected_behavior."
                    ),
                )
            )
            continue

        scope: Literal["row", "conversation", "flow", "global"]
        target_key: str | None = None
        if raw_scope is not None:
            norm_scope = raw_scope.lower()
            if norm_scope not in _VALID_TRACE_SCOPES:
                issues.append(
                    WorkbookRowIssue(
                        row_number=row_no,
                        sheet_name=sheet_name,
                        field="scope",
                        code="INVALID_TRACEABILITY_SCOPE",
                        severity="blocking",
                        message=(
                            f"Invalid traceability scope '{raw_scope}' at row {row_no} in "
                            f"'{sheet_name}'. Allowed: row, conversation, flow, global."
                        ),
                        raw_value=raw_scope,
                    )
                )
                continue
            scope = norm_scope  # type: ignore[assignment]
            if scope == "row":
                if not row_key:
                    issues.append(
                        WorkbookRowIssue(
                            row_number=row_no,
                            sheet_name=sheet_name,
                            field="case_id",
                            code="TRACEABILITY_MISSING_TARGET_KEY",
                            severity="blocking",
                            message=(
                                f"Row-scoped traceability entry at row {row_no} requires case_id."
                            ),
                        )
                    )
                    continue
                target_key = row_key
            elif scope == "conversation":
                if not conv_key:
                    issues.append(
                        WorkbookRowIssue(
                            row_number=row_no,
                            sheet_name=sheet_name,
                            field="conversation_key",
                            code="TRACEABILITY_MISSING_TARGET_KEY",
                            severity="blocking",
                            message=(
                                f"Conversation-scoped traceability entry at row {row_no} "
                                "requires conversation_key."
                            ),
                        )
                    )
                    continue
                target_key = conv_key
            elif scope == "flow":
                if row_key:
                    issues.append(
                        WorkbookRowIssue(
                            row_number=row_no,
                            sheet_name=sheet_name,
                            field="scope",
                            code="AMBIGUOUS_TRACEABILITY_SCOPE",
                            severity="blocking",
                            message=(
                                f"Traceability row {row_no} declares scope='flow' but also sets "
                                f"case_id='{row_key}'. Clear case_id for flow-wide links or use "
                                "scope='row'."
                            ),
                            raw_value={"scope": raw_scope, "case_id": row_key, "flow": exp_flow},
                        )
                    )
                    continue
                if not exp_flow:
                    issues.append(
                        WorkbookRowIssue(
                            row_number=row_no,
                            sheet_name=sheet_name,
                            field="expected_flow",
                            code="TRACEABILITY_MISSING_TARGET_KEY",
                            severity="blocking",
                            message=(
                                f"Flow-scoped traceability entry at row {row_no} requires "
                                "expected_flow."
                            ),
                        )
                    )
                    continue
                target_key = exp_flow
            else:
                target_key = "*"
        else:
            # No explicit scope column: bind strictly to most specific key ONLY (no implicit leak)
            if row_key:
                scope = "row"
                target_key = row_key
            elif trace_ref:
                scope = "row"
                target_key = trace_ref
            elif conv_key:
                scope = "conversation"
                target_key = conv_key
            elif exp_flow:
                scope = "flow"
                target_key = exp_flow
            else:
                issues.append(
                    WorkbookRowIssue(
                        row_number=row_no,
                        sheet_name=sheet_name,
                        field="case_id",
                        code="TRACEABILITY_MISSING_TARGET_KEY",
                        severity="blocking",
                        message=(
                            f"Traceability row {row_no} in '{sheet_name}' has no target key "
                            "(case_id, traceability_ref, conversation_key, or expected_flow)."
                        ),
                    )
                )
                continue

        links.append(
            TraceabilityLinkSpec(
                scope=scope,
                target_key=target_key,
                rule_id=rule_id,
                requirement_id=req_id,
                expected_flow=exp_flow,
                expected_behavior_ref=exp_beh,
                source_sheet=sheet_name,
                source_version=src_ver,
                provenance={
                    "source_row_number": row_no,
                    "source_sheet": sheet_name,
                    "scope": scope,
                    "target_key": target_key,
                },
            )
        )
    return links, issues


def _apply_transforms(value: Any, transforms: list[Literal["trim", "normalize_newlines"]]) -> Any:
    if not isinstance(value, str):
        return value
    out = value
    if "normalize_newlines" in transforms:
        out = out.replace("\r\n", "\n").replace("\r", "\n")
    if "trim" in transforms:
        out = out.strip()
    return out


def _tokenize_preconditions(raw_text: str, mode: Literal["token", "line", "exact"]) -> list[str]:
    if not raw_text or not raw_text.strip():
        return []
    if mode == "exact":
        return [raw_text.strip()]
    if mode == "line":
        return [ln.strip() for ln in raw_text.splitlines() if ln.strip()]
    return [tok.strip() for tok in re.split(r"[\s,;]+", raw_text) if tok.strip()]


def parse_workbook_with_profile(
    *,
    raw_bytes: bytes,
    filename: str,
    profile: ImportProfileConfig,
    sheet_name: str | None = None,
    header_row: int | None = None,
    metadata_schema: MetadataSchemaConfig | None = None,
    dataset_metadata: Mapping[str, Any] | None = None,
    target_default_metadata: Mapping[str, Any] | None = None,
    known_precondition_refs: Mapping[str, Any] | None = None,
    existing_external_keys: set[str] | None = None,
    max_bytes: int = MAX_IMPORT_BYTES,
) -> WorkbookCompilationPreview:
    """Parse a multi-sheet XLSX workbook with a versioned ImportProfileConfig (CP01-CP09)."""
    if not raw_bytes:
        raise DatasetImportError("IMPORT_EMPTY_FILE", "Uploaded workbook is empty.")
    if len(raw_bytes) > max_bytes:
        raise DatasetImportError(
            "IMPORT_FILE_TOO_LARGE",
            f"Uploaded workbook exceeds maximum size of {max_bytes} bytes.",
        )
    _validate_xlsx_zip_bounds(raw_bytes)
    checksum = hashlib.sha256(raw_bytes).hexdigest()

    try:
        wb = openpyxl.load_workbook(io.BytesIO(raw_bytes), read_only=True, data_only=False)
    except Exception as exc:
        raise DatasetImportError("IMPORT_MALFORMED_XLSX", "Unable to parse XLSX workbook.") from exc

    try:
        available_sheets = list(wb.sheetnames)
        if not available_sheets:
            raise DatasetImportError("IMPORT_EMPTY_FILE", "Workbook contains no worksheets.")

        # CP01: Never silently default to wb.active! Require explicit sheet or profile alias match.
        selected_sheet: str | None = None
        if sheet_name:
            if sheet_name not in available_sheets:
                raise DatasetImportError(
                    "IMPORT_SHEET_NOT_FOUND",
                    f"Selected sheet '{sheet_name}' not found. "
                    f"Available: {', '.join(available_sheets)}.",
                )
            selected_sheet = sheet_name
        else:
            selected_sheet = _find_matching_sheet(available_sheets, profile.source_sheet_aliases)
            if selected_sheet is None:
                raise DatasetImportError(
                    "IMPORT_SHEET_SELECTION_REQUIRED",
                    "No matching source sheet found for profile; select a sheet explicitly.",
                )

        eff_header_row = header_row if header_row is not None else profile.header_row
        detected_cols, raw_records, table_issues = _read_sheet_table(
            wb[selected_sheet],
            header_row=eff_header_row,
            sheet_name=selected_sheet,
        )

        row_issues: list[WorkbookRowIssue] = list(table_issues)

        # Resolve optional PRECONDITIONS sheet (configurable alias) + inline profile preconditions
        precond_sheet = _find_matching_sheet(available_sheets, profile.preconditions_sheet_aliases)
        precond_refs: dict[str, Any] = dict(known_precondition_refs or {})
        if precond_sheet and precond_sheet != selected_sheet:
            sheet_refs, _raw_map, precond_issues = _extract_preconditions_sheet_refs(
                wb[precond_sheet], precond_sheet
            )
            precond_refs.update(sheet_refs)
            row_issues.extend(precond_issues)
        for inline_k, inline_v in (profile.inline_precondition_defs or {}).items():
            if inline_k in precond_refs and not json_semantic_equal(
                precond_refs[inline_k], inline_v
            ):
                row_issues.append(
                    WorkbookRowIssue(
                        row_number=eff_header_row,
                        sheet_name=selected_sheet,
                        field=inline_k,
                        code="DUPLICATE_PRECONDITION_REF",
                        severity="blocking",
                        message=(
                            f"Inline precondition '{inline_k}' conflicts with definition in "
                            f"preconditions sheet '{precond_sheet}'."
                        ),
                        raw_value=inline_v,
                    )
                )
            else:
                precond_refs[inline_k] = inline_v

        # Resolve optional Traceability sheet (configurable alias) + inline profile traceability
        trace_sheet = _find_matching_sheet(available_sheets, profile.traceability_sheet_aliases)
        all_trace_specs: list[TraceabilityLinkSpec] = []
        if trace_sheet and trace_sheet != selected_sheet:
            sheet_trace_links, trace_issues = _extract_traceability_sheet_links(
                wb[trace_sheet], trace_sheet
            )
            all_trace_specs.extend(sheet_trace_links)
            row_issues.extend(trace_issues)
        for inline_lnk in profile.inline_traceability_links or []:
            all_trace_specs.append(inline_lnk)

        trace_by_row: dict[str, list[tuple[int, TraceabilityLinkSpec]]] = {}
        trace_by_conv: dict[str, list[tuple[int, TraceabilityLinkSpec]]] = {}
        trace_by_flow: dict[str, list[tuple[int, TraceabilityLinkSpec]]] = {}
        trace_global: list[tuple[int, TraceabilityLinkSpec]] = []
        for idx_t, tlink in enumerate(all_trace_specs):
            if tlink.scope == "row" and tlink.target_key:
                trace_by_row.setdefault(tlink.target_key, []).append((idx_t, tlink))
            elif tlink.scope == "conversation" and tlink.target_key:
                trace_by_conv.setdefault(tlink.target_key, []).append((idx_t, tlink))
            elif tlink.scope == "flow" and (tlink.target_key or tlink.expected_flow):
                fkey = tlink.target_key or tlink.expected_flow or ""
                trace_by_flow.setdefault(fkey, []).append((idx_t, tlink))
            elif tlink.scope == "global":
                trace_global.append((idx_t, tlink))
        matched_trace_indices: set[int] = set()

        # CP04: Resolve column mappings & detect alias conflicts!
        detected_lower = {c.lower(): c for c in detected_cols}
        applied_mapping: dict[str, str] = {}
        conflicting_canonical_cols: dict[str, list[str]] = {}
        mapped_source_cols: set[str] = set()

        for canonical_field, aliases in profile.column_mappings.items():
            matched_sources: list[str] = []
            for alias in aliases:
                if alias in detected_cols and alias not in matched_sources:
                    matched_sources.append(alias)
                elif alias.lower() in detected_lower:
                    actual = detected_lower[alias.lower()]
                    if actual not in matched_sources:
                        matched_sources.append(actual)
            if len(matched_sources) == 1:
                applied_mapping[canonical_field] = matched_sources[0]
                mapped_source_cols.add(matched_sources[0])
            elif len(matched_sources) > 1:
                conflicting_canonical_cols[canonical_field] = matched_sources
                mapped_source_cols.update(matched_sources)
                row_issues.append(
                    WorkbookRowIssue(
                        row_number=eff_header_row,
                        sheet_name=selected_sheet,
                        field=canonical_field,
                        code="ALIAS_CONFLICT",
                        severity="blocking",
                        message=(
                            f"Multiple alias columns map to '{canonical_field}': "
                            f"{', '.join(matched_sources)}. Resolve conflict explicitly."
                        ),
                        raw_value=matched_sources,
                    )
                )

        unmapped_columns = [c for c in detected_cols if c not in mapped_source_cols]
        if profile.unmapped_behavior == "error" and unmapped_columns:
            row_issues.append(
                WorkbookRowIssue(
                    row_number=eff_header_row,
                    sheet_name=selected_sheet,
                    field=None,
                    code="UNMAPPED_COLUMNS_FORBIDDEN",
                    severity="blocking",
                    message=f"Unmapped columns present: {', '.join(unmapped_columns)}.",
                    raw_value=unmapped_columns,
                )
            )

        policy = profile.session_boundary_policy
        reset_marker_set = set(policy.reset_markers)
        seen_raw_row_keys: set[str] = set(existing_external_keys or set())
        seen_conv_turn_keys: set[tuple[str, int]] = set()
        seen_explicit_conv_keys: set[str] = set()
        raw_rows: list[RawWorkbookRow] = []
        compiled_conversations: list[CompiledConversation] = []
        current_conv: CompiledConversation | None = None
        conv_counter = 0
        unresolved_refs_set: set[str] = set()
        used_resolved_refs: dict[str, Any] = {}
        invalid_row_numbers: set[int] = set()

        for row_no, raw_row in raw_records:
            row_has_blocking = False

            # Formula safety + lossless unescape
            cleaned_row: dict[str, Any] = {}
            for col_k, cell_v in raw_row.items():
                if _is_dangerous_formula_string(cell_v):
                    row_has_blocking = True
                    row_issues.append(
                        WorkbookRowIssue(
                            row_number=row_no,
                            sheet_name=selected_sheet,
                            field=col_k,
                            code="FORMULA_NOT_ALLOWED",
                            severity="blocking",
                            message=f"Spreadsheet formula rejected in column '{col_k}'.",
                            raw_value=cell_v,
                        )
                    )
                    cleaned_row[col_k] = cell_v
                else:
                    cleaned_row[col_k] = _apply_transforms(
                        unescape_spreadsheet_cell(cell_v), profile.transforms
                    )

            # Check row-level alias conflicts if multiple alias columns exist
            for canonical_field, cols in conflicting_canonical_cols.items():
                non_empty_vals = [
                    (c, cleaned_row.get(c))
                    for c in cols
                    if cleaned_row.get(c) is not None and str(cleaned_row.get(c)).strip() != ""
                ]
                if len(non_empty_vals) > 1:
                    row_has_blocking = True
                    row_issues.append(
                        WorkbookRowIssue(
                            row_number=row_no,
                            sheet_name=selected_sheet,
                            field=canonical_field,
                            code="ALIAS_CONFLICT_ROW",
                            severity="blocking",
                            message=(
                                f"Row {row_no} has conflicting values across alias columns "
                                f"{[c for c, _ in non_empty_vals]} for '{canonical_field}'."
                            ),
                            raw_value={c: v for c, v in non_empty_vals},
                        )
                    )

            def _get_field(canonical: str, row_data: Mapping[str, Any] = cleaned_row) -> Any:
                src = applied_mapping.get(canonical)
                if not src:
                    return None
                return row_data.get(src)

            raw_row_key_val = _get_field("raw_row_key")
            raw_row_key = (
                str(raw_row_key_val).strip()
                if raw_row_key_val is not None and str(raw_row_key_val).strip()
                else None
            )
            explicit_conv_val = _get_field("conversation_key")
            explicit_conv_key = (
                str(explicit_conv_val).strip()
                if explicit_conv_val is not None and str(explicit_conv_val).strip()
                else None
            )
            turn_idx_val = _get_field("turn_index")
            parsed_turn_no: int | None = None
            if turn_idx_val is not None and str(turn_idx_val).strip():
                try:
                    parsed_turn_no = int(str(turn_idx_val).strip())
                except ValueError:
                    row_has_blocking = True
                    row_issues.append(
                        WorkbookRowIssue(
                            row_number=row_no,
                            sheet_name=selected_sheet,
                            field="turn_index",
                            code="INVALID_TURN_INDEX",
                            severity="blocking",
                            message=f"Invalid turn_index '{turn_idx_val}' at row {row_no}.",
                            raw_value=turn_idx_val,
                        )
                    )

            if policy.mode == "explicit_conversation_id":
                effective_group_key = explicit_conv_key or raw_row_key
                if effective_group_key:
                    is_same_as_current = (
                        current_conv is not None
                        and current_conv.conversation_key == effective_group_key
                    )
                    if not is_same_as_current:
                        if effective_group_key in seen_explicit_conv_keys or (
                            existing_external_keys and effective_group_key in existing_external_keys
                        ):
                            row_has_blocking = True
                            row_issues.append(
                                WorkbookRowIssue(
                                    row_number=row_no,
                                    sheet_name=selected_sheet,
                                    field="conversation_key",
                                    code="DUPLICATE_EXTERNAL_KEY",
                                    severity="blocking",
                                    message=(
                                        f"Duplicate/non-contiguous conversation key "
                                        f"'{effective_group_key}' at row {row_no}."
                                    ),
                                    raw_value=effective_group_key,
                                )
                            )
                        else:
                            seen_explicit_conv_keys.add(effective_group_key)
                    if parsed_turn_no is not None:
                        ct_sig = (effective_group_key, parsed_turn_no)
                        if ct_sig in seen_conv_turn_keys:
                            row_has_blocking = True
                            row_issues.append(
                                WorkbookRowIssue(
                                    row_number=row_no,
                                    sheet_name=selected_sheet,
                                    field="turn_index",
                                    code="DUPLICATE_TURN_INDEX",
                                    severity="blocking",
                                    message=(
                                        f"Duplicate turn_index {parsed_turn_no} for "
                                        f"conversation '{effective_group_key}' at row {row_no}."
                                    ),
                                    raw_value=parsed_turn_no,
                                )
                            )
                        else:
                            seen_conv_turn_keys.add(ct_sig)
            elif raw_row_key:
                if raw_row_key in seen_raw_row_keys:
                    row_has_blocking = True
                    row_issues.append(
                        WorkbookRowIssue(
                            row_number=row_no,
                            sheet_name=selected_sheet,
                            field="raw_row_key",
                            code="DUPLICATE_EXTERNAL_KEY",
                            severity="blocking",
                            message=f"Duplicate external row key '{raw_row_key}' in scope.",
                            raw_value=raw_row_key,
                        )
                    )
                else:
                    seen_raw_row_keys.add(raw_row_key)

            unmapped_fields = {
                col: cleaned_row.get(col) for col in cleaned_row if col not in mapped_source_cols
            }

            section_name = str(_get_field("section_name") or "").strip()
            input_val = _get_field("input_payload")
            expected_behavior = str(_get_field("expected_behavior") or "").strip()
            expected_flow_val = _get_field("expected_flow")
            expected_flow = (
                str(expected_flow_val).strip()
                if expected_flow_val is not None and str(expected_flow_val).strip()
                else None
            )
            trace_ref_val = _get_field("traceability_ref")
            row_trace_ref = (
                str(trace_ref_val).strip()
                if trace_ref_val is not None and str(trace_ref_val).strip()
                else None
            )
            precond_raw = str(_get_field("preconditions_raw") or "").strip()

            # Required fields check
            for req_field in profile.required_fields:
                v = _get_field(req_field)
                if v is None or (isinstance(v, str) and not v.strip()):
                    row_has_blocking = True
                    row_issues.append(
                        WorkbookRowIssue(
                            row_number=row_no,
                            sheet_name=selected_sheet,
                            field=req_field,
                            code="MISSING_REQUIRED_FIELD",
                            severity="blocking",
                            message=f"Required field '{req_field}' is empty at row {row_no}.",
                        )
                    )

            # Parse input payload (text or JSON)
            input_type: Literal["text", "json"] = "text"
            input_payload: dict[str, Any]
            if isinstance(input_val, dict):
                input_type = "json"
                input_payload = input_val
            elif (
                isinstance(input_val, str) and input_val.startswith("{") and input_val.endswith("}")
            ):
                try:
                    loaded_in = json.loads(input_val)
                    if isinstance(loaded_in, dict):
                        input_type = "json"
                        input_payload = loaded_in
                    else:
                        input_payload = {"text": input_val}
                except json.JSONDecodeError:
                    input_payload = {"text": input_val}
            else:
                input_payload = {"text": "" if input_val is None else str(input_val)}

            # CP06: Parse precondition tokens, session reset marker, metadata refs & unknown markers
            tokens = _tokenize_preconditions(precond_raw, policy.marker_match_mode)
            has_reset_marker = False
            parsed_preconds: list[PreconditionEntry] = []
            row_metadata: dict[str, Any] = {}

            for tok in tokens:
                if tok in reset_marker_set:
                    has_reset_marker = True
                    parsed_preconds.append(
                        PreconditionEntry(
                            kind="session_policy",
                            raw_token=tok,
                            ref_key=tok,
                            params={"action": "new_isolated_session"},
                            status="resolved",
                        )
                    )
                    continue

                matched_prefix = next(
                    (pref for pref in policy.metadata_ref_prefixes if tok.startswith(pref)),
                    None,
                )
                if matched_prefix is not None or tok in precond_refs:
                    if tok in precond_refs:
                        ref_val = precond_refs[tok]
                        used_resolved_refs[tok] = ref_val
                        if isinstance(ref_val, dict):
                            row_metadata.update(ref_val)
                            parsed_preconds.append(
                                PreconditionEntry(
                                    kind="metadata_setup",
                                    raw_token=tok,
                                    ref_key=tok,
                                    resolved_value=ref_val,
                                    status="resolved",
                                )
                            )
                        else:
                            row_has_blocking = True
                            parsed_preconds.append(
                                PreconditionEntry(
                                    kind="metadata_setup",
                                    raw_token=tok,
                                    ref_key=tok,
                                    resolved_value=ref_val,
                                    status="invalid",
                                    message="Metadata reference must resolve to a JSON object.",
                                )
                            )
                            row_issues.append(
                                WorkbookRowIssue(
                                    row_number=row_no,
                                    sheet_name=selected_sheet,
                                    field="preconditions_raw",
                                    code="METADATA_REF_NOT_OBJECT",
                                    severity="blocking",
                                    message=f"Metadata reference '{tok}' must be a JSON object.",
                                    raw_value=tok,
                                )
                            )
                    else:
                        unresolved_refs_set.add(tok)
                        sev: Literal["blocking", "warning"] = (
                            "blocking"
                            if policy.unknown_marker_policy == "preserve_and_block_publish"
                            else "warning"
                        )
                        if sev == "blocking":
                            row_has_blocking = True
                        parsed_preconds.append(
                            PreconditionEntry(
                                kind="metadata_setup",
                                raw_token=tok,
                                ref_key=tok,
                                status="unresolved",
                                message=f"Metadata reference '{tok}' not found in preconditions.",
                            )
                        )
                        row_issues.append(
                            WorkbookRowIssue(
                                row_number=row_no,
                                sheet_name=selected_sheet,
                                field="preconditions_raw",
                                code="UNRESOLVED_METADATA_REF",
                                severity=sev,
                                message=(
                                    f"Metadata reference '{tok}' not found in configured "
                                    f"preconditions sheet."
                                ),
                                raw_value=tok,
                            )
                        )
                    continue

                # Unknown marker/ref: never execute; preserve raw and block publish (PD02, P40-AC14)
                unresolved_refs_set.add(tok)
                sev_unk: Literal["blocking", "warning"] = (
                    "blocking"
                    if policy.unknown_marker_policy == "preserve_and_block_publish"
                    else "warning"
                )
                if sev_unk == "blocking":
                    row_has_blocking = True
                parsed_preconds.append(
                    PreconditionEntry(
                        kind="custom_ref",
                        raw_token=tok,
                        ref_key=tok,
                        status="unresolved",
                        message=f"Unknown precondition marker/reference '{tok}' (not executed).",
                    )
                )
                row_issues.append(
                    WorkbookRowIssue(
                        row_number=row_no,
                        sheet_name=selected_sheet,
                        field="preconditions_raw",
                        code="UNKNOWN_PRECONDITION_REF",
                        severity=sev_unk,
                        message=(
                            f"Unknown precondition marker/reference '{tok}' preserved raw; "
                            f"publish blocked until resolved."
                        ),
                        raw_value=tok,
                    )
                )

            # CP06: Session boundary compilation strictly by sheet row order
            start_new_conv = False
            conv_session_policy: Literal["new_session", "implicit_initial_session"] = "new_session"

            if policy.mode == "row_per_case":
                start_new_conv = True
            elif policy.mode == "marker_in_column":
                if has_reset_marker:
                    start_new_conv = True
                    conv_session_policy = "new_session"
                elif current_conv is None:
                    # First row has no reset marker (P40-AC32)
                    if policy.missing_initial_boundary_policy in (
                        "require_explicit_policy",
                        "error",
                    ):
                        row_has_blocking = True
                        row_issues.append(
                            WorkbookRowIssue(
                                row_number=row_no,
                                sheet_name=selected_sheet,
                                field="preconditions_raw",
                                code="MISSING_INITIAL_BOUNDARY",
                                severity="blocking",
                                message=(
                                    f"First row (row {row_no}) has no session boundary marker "
                                    f"({', '.join(policy.reset_markers) or 'none configured'}). "
                                    f"Configure an explicit initial boundary policy."
                                ),
                                raw_value=precond_raw,
                            )
                        )
                    start_new_conv = True
                    conv_session_policy = "implicit_initial_session"
                elif policy.continuation_without_marker == "new_conversation":
                    start_new_conv = True
                else:
                    start_new_conv = False
            else:
                # explicit_conversation_id mode: group by conversation_key (or raw_row_key)
                target_group = explicit_conv_key or raw_row_key
                if target_group is None:
                    start_new_conv = True
                else:
                    start_new_conv = (
                        current_conv is None or current_conv.conversation_key != target_group
                    )
                if has_reset_marker and not start_new_conv:
                    # Mid-case $RESET boundary (e.g. session isolation test case):
                    # keep in same case/conversation while marking isolated session rotation.
                    row_metadata["has_reset_marker"] = True
                    row_metadata["session_policy"] = "new_session"

            # IA403-02: Compute effective layered metadata AFTER session boundary resolution.
            # New/reset sessions NEVER inherit prior conversation metadata; continuations without
            # new row metadata inherit current_conv.resolved_metadata. Validate even when empty!
            if start_new_conv:
                effective_turn_meta: dict[str, Any] = dict(row_metadata)
            else:
                assert current_conv is not None
                effective_turn_meta = (
                    dict(row_metadata) if row_metadata else dict(current_conv.resolved_metadata)
                )

            if metadata_schema is not None:
                layered_val = resolve_layered_metadata(
                    target_default=target_default_metadata,
                    dataset_metadata=dataset_metadata,
                    case_metadata=effective_turn_meta,
                    schema=metadata_schema,
                )
                effective_turn_meta = layered_val.request_metadata
                for missue in layered_val.issues:
                    row_has_blocking = True
                    row_issues.append(
                        WorkbookRowIssue(
                            row_number=row_no,
                            sheet_name=selected_sheet,
                            field=f"metadata.{missue.path}",
                            code=missue.code,
                            severity="blocking",
                            message=missue.message,
                        )
                    )
            elif dataset_metadata or target_default_metadata:
                layered_no_schema = resolve_layered_metadata(
                    target_default=target_default_metadata,
                    dataset_metadata=dataset_metadata,
                    case_metadata=effective_turn_meta,
                    schema=None,
                )
                effective_turn_meta = layered_no_schema.request_metadata
                for missue in layered_no_schema.issues:
                    row_has_blocking = True
                    row_issues.append(
                        WorkbookRowIssue(
                            row_number=row_no,
                            sheet_name=selected_sheet,
                            field=f"metadata.{missue.path}",
                            code=missue.code,
                            severity="blocking",
                            message=missue.message,
                        )
                    )

            # Also check unmapped user_id column if present (for P40-AC28 visibility)
            ext_user_id: str | None = None
            for uid_key in ("external_user_id", "user_id"):
                if uid_key in effective_turn_meta and effective_turn_meta[uid_key] is not None:
                    ext_user_id = str(effective_turn_meta[uid_key])
                    break
                if uid_key in cleaned_row and cleaned_row[uid_key] is not None:
                    ext_user_id = str(cleaned_row[uid_key]).strip() or None
                    break

            if start_new_conv:
                conv_counter += 1
                if policy.mode == "explicit_conversation_id" and (
                    explicit_conv_key or raw_row_key
                ):
                    conv_key = str(explicit_conv_key or raw_row_key)
                else:
                    conv_key = f"{selected_sheet.replace(' ', '_').lower()}_conv_{conv_counter:04d}"
                current_conv = CompiledConversation(
                    conversation_key=conv_key,
                    title=section_name or raw_row_key or conv_key,
                    source_sheet=selected_sheet,
                    external_user_id=ext_user_id,
                    session_policy=conv_session_policy,
                    resolved_metadata=dict(effective_turn_meta),
                    has_blocking_issues=row_has_blocking,
                )
                compiled_conversations.append(current_conv)
            else:
                assert current_conv is not None
                # Surface mid-conversation metadata change rather than guessing (CP06)
                if not has_reset_marker and row_metadata and current_conv.resolved_metadata:
                    if not json_semantic_equal(current_conv.resolved_metadata, effective_turn_meta):
                        row_issues.append(
                            WorkbookRowIssue(
                                row_number=row_no,
                                sheet_name=selected_sheet,
                                field="preconditions_raw",
                                code="MID_CONVERSATION_METADATA_CHANGE",
                                severity="warning",
                                message=(
                                    f"Row {row_no} changes metadata mid-conversation "
                                    f"('{current_conv.conversation_key}'). Target mid-session "
                                    f"metadata contract is unverified; review before P4.1."
                                ),
                                raw_value=effective_turn_meta,
                            )
                        )
                elif effective_turn_meta and not current_conv.resolved_metadata:
                    current_conv.resolved_metadata = dict(effective_turn_meta)
                if row_has_blocking:
                    current_conv.has_blocking_issues = True

            assert current_conv is not None
            turn_idx = len(current_conv.turns) + 1
            turn_trace_links: list[TraceabilityLinkSpec] = []
            seen_trace_sigs: set[
                tuple[str, str | None, str | None, str | None, str | None, Any]
            ] = set()
            candidate_links: list[tuple[int, TraceabilityLinkSpec]] = []
            if raw_row_key and raw_row_key in trace_by_row:
                candidate_links.extend(trace_by_row[raw_row_key])
            if row_trace_ref and row_trace_ref in trace_by_row:
                candidate_links.extend(trace_by_row[row_trace_ref])
            if current_conv.conversation_key in trace_by_conv:
                candidate_links.extend(trace_by_conv[current_conv.conversation_key])
            if expected_flow and expected_flow in trace_by_flow:
                candidate_links.extend(trace_by_flow[expected_flow])
            if trace_global:
                candidate_links.extend(trace_global)

            for idx_t, base_link in candidate_links:
                matched_trace_indices.add(idx_t)
                sig = (
                    base_link.scope,
                    base_link.target_key,
                    base_link.rule_id,
                    base_link.requirement_id,
                    base_link.expected_flow,
                    base_link.provenance.get("source_row_number"),
                )
                if sig in seen_trace_sigs:
                    continue
                seen_trace_sigs.add(sig)
                turn_trace_links.append(
                    base_link.model_copy(
                        update={
                            "conversation_key": current_conv.conversation_key,
                            "turn_index": turn_idx,
                        }
                    )
                )

            compiled_turn = CompiledTurn(
                turn_index=turn_idx,
                source_row_number=row_no,
                source_sheet=selected_sheet,
                raw_row_key=raw_row_key,
                section_name=section_name,
                input_type=input_type,
                input_payload=input_payload,
                expected_behavior=expected_behavior,
                expected_flow=expected_flow,
                preconditions_raw=precond_raw,
                preconditions=parsed_preconds,
                resolved_metadata=dict(effective_turn_meta),
                traceability_links=turn_trace_links,
                raw_fields=dict(cleaned_row),
                unmapped_fields=unmapped_fields,
            )
            current_conv.turns.append(compiled_turn)
            current_conv.source_row_numbers.append(row_no)

            if row_has_blocking:
                invalid_row_numbers.add(row_no)

            raw_rows.append(
                RawWorkbookRow(
                    source_row_number=row_no,
                    source_sheet=selected_sheet,
                    raw_row_key=raw_row_key,
                    raw_fields=dict(cleaned_row),
                    unmapped_fields=unmapped_fields,
                    is_valid=not row_has_blocking,
                )
            )

        # H02: Surface unresolved traceability references (never silently skip dangling refs)
        for idx_t, tlink in enumerate(all_trace_specs):
            if idx_t not in matched_trace_indices and tlink.scope != "global":
                row_issues.append(
                    WorkbookRowIssue(
                        row_number=int(tlink.provenance.get("source_row_number") or eff_header_row),
                        sheet_name=tlink.source_sheet or trace_sheet or selected_sheet,
                        field="traceability",
                        code="UNRESOLVED_TRACEABILITY_REF",
                        severity="blocking",
                        message=(
                            f"Traceability {tlink.scope}-scoped reference '{tlink.target_key}' "
                            f"(rule={tlink.rule_id or tlink.requirement_id}) matched zero rows "
                            f"in sheet '{selected_sheet}'."
                        ),
                        raw_value={"scope": tlink.scope, "target_key": tlink.target_key},
                    )
                )

        # Compute deterministic fingerprints per conversation
        for conv in compiled_conversations:
            conv.input_fingerprint = compute_case_input_fingerprint(
                [
                    {
                        "turn_index": t.turn_index,
                        "input_type": t.input_type,
                        "input_payload": t.input_payload,
                    }
                    for t in conv.turns
                ]
            )

        blocking_count = sum(1 for i in row_issues if i.severity == "blocking")
        warning_count = sum(1 for i in row_issues if i.severity == "warning")
        total_rows = len(raw_rows)
        invalid_count = len(invalid_row_numbers)

        return WorkbookCompilationPreview(
            source_filename=filename,
            source_checksum_sha256=checksum,
            profile_key=profile.profile_key,
            profile_version=profile.version_number,
            available_sheets=available_sheets,
            selected_sheet=selected_sheet,
            preconditions_sheet_used=precond_sheet,
            traceability_sheet_used=trace_sheet,
            header_row=eff_header_row,
            detected_columns=detected_cols,
            applied_mapping=applied_mapping,
            unmapped_columns=unmapped_columns,
            total_rows=total_rows,
            valid_row_count=total_rows - invalid_count,
            invalid_row_count=invalid_count,
            conversation_count=len(compiled_conversations),
            blocking_issue_count=blocking_count,
            warning_count=warning_count,
            can_publish=blocking_count == 0 and total_rows > 0,
            resolved_precondition_refs=used_resolved_refs,
            unresolved_precondition_refs=sorted(unresolved_refs_set),
            compiled_conversations=compiled_conversations,
            raw_rows=raw_rows,
            row_issues=row_issues,
        )
    finally:
        wb.close()
