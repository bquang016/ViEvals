"""Framework-agnostic dataset import parser, validator, and template generator (P3.05-06, P3.1).

Supports .xlsx (via openpyxl), .csv, .json, and .jsonl with bounded upload/zip expansion,
formula rejection, lossless escaped-literal round-trip, explicit case_rule_refs vs turn_rule_refs,
persona_ref & fixture_ref preservation, custom mapping, row-level errors, and exact duplicates.
Zero FastAPI/Starlette dependency.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import re
import zipfile
from collections.abc import Mapping
from typing import Any, Literal

import openpyxl
from pydantic import BaseModel, ConfigDict, Field

from vieval_core.dataset_variables import compute_case_input_fingerprint, json_semantic_equal

ImportFormat = Literal["xlsx", "csv", "json", "jsonl"]

MAX_IMPORT_BYTES = 10 * 1024 * 1024  # 10 MB bounded upload
MAX_IMPORT_ROWS = 5000
MAX_XLSX_UNCOMPRESSED_BYTES = 50 * 1024 * 1024  # 50 MB zip expansion bound
MAX_XLSX_ARCHIVE_ENTRIES = 250

_ALLOWED_LIFECYCLE = {"draft", "ready", "archived"}
_ALLOWED_INPUT_TYPES = {"text", "json"}
_NUMERIC_LITERAL_RE = re.compile(r"^-?\d+(?:\.\d+)?$")
_FORMULA_DANGER_PREFIXES = ("=", "+", "-", "@")
_SPREADSHEET_ESCAPABLE = ("=", "+", "-", "@", "\t", "\r", "'")

CANONICAL_COLUMNS: tuple[str, ...] = (
    "external_case_key",
    "title",
    "lifecycle_status",
    "business_domain",
    "dataset_default_persona_ref",
    "dataset_variables",
    "persona_ref",
    "fixture_ref",
    "turn_index",
    "input_type",
    "input_payload",
    "expected_behavior",
    "expected_output",
    "structured_assertions",
    "preconditions",
    "variables",
    "case_expected",
    "case_rule_refs",
    "turn_rule_refs",
)

_DEFAULT_ALIASES: dict[str, str] = {
    "case_key": "external_case_key",
    "case_id": "external_case_key",
    "id": "external_case_key",
    "name": "title",
    "status": "lifecycle_status",
    "domain": "business_domain",
    "default_persona": "dataset_default_persona_ref",
    "default_persona_ref": "dataset_default_persona_ref",
    "dataset_vars": "dataset_variables",
    "persona": "persona_ref",
    "fixture": "fixture_ref",
    "turn": "turn_index",
    "turn_order": "turn_index",
    "input": "input_payload",
    "prompt": "input_payload",
    "user_input": "input_payload",
    "expected": "expected_behavior",
    "assertions": "structured_assertions",
    "case_rules": "case_rule_refs",
    "turn_rules": "turn_rule_refs",
}


class DatasetImportError(Exception):
    """Raised when the uploaded container/file itself cannot be parsed safely."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class ImportRowError(BaseModel):
    model_config = ConfigDict(extra="forbid")

    row_number: int
    case_key: str | None = None
    field: str | None = None
    code: str
    message: str


class ParsedTurn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    turn_index: int
    input_type: Literal["text", "json"] = "text"
    input_payload: dict[str, Any]
    expected_behavior: str = ""
    expected_output: dict[str, Any] | None = None
    structured_assertions: list[dict[str, Any]] = Field(default_factory=list)
    preconditions: dict[str, Any] = Field(default_factory=dict)
    turn_rule_refs: list[str] = Field(default_factory=list)


class ParsedTestCase(BaseModel):
    model_config = ConfigDict(extra="forbid")

    external_case_key: str
    title: str
    lifecycle_status: Literal["draft", "ready", "archived"] = "draft"
    business_domain: str = ""
    persona_ref: str | None = None
    fixture_ref: str | None = None
    variables: dict[str, Any] = Field(default_factory=dict)
    case_expected: dict[str, Any] = Field(default_factory=dict)
    case_rule_refs: list[str] = Field(default_factory=list)
    turns: list[ParsedTurn]
    input_fingerprint: str
    is_duplicate_in_file: bool = False
    is_duplicate_in_dataset: bool = False
    row_numbers: list[int] = Field(default_factory=list)


class ImportPreviewResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    format: ImportFormat
    payload_sha256: str
    total_rows: int
    valid_case_count: int
    invalid_row_count: int
    duplicate_count: int
    default_persona_ref: str | None = None
    dataset_variables: dict[str, Any] | None = None
    detected_columns: list[str] = Field(default_factory=list)
    applied_mapping: dict[str, str] = Field(default_factory=dict)
    warnings: list[str] = Field(default_factory=list)
    valid_cases: list[ParsedTestCase] = Field(default_factory=list)
    row_errors: list[ImportRowError] = Field(default_factory=list)


def _is_dangerous_formula_string(value: Any) -> bool:
    if not isinstance(value, str):
        return False
    stripped = value.lstrip(" \t\r\n")
    if not stripped:
        return False
    if stripped.startswith("="):
        return True
    if stripped[0] in _FORMULA_DANGER_PREFIXES and not _NUMERIC_LITERAL_RE.match(stripped):
        if stripped[0] in {"+", "@"}:
            return True
        if stripped[0] == "-" and len(stripped) > 1 and stripped[1] in {"=", "+", "@"}:
            return True
    return False


def unescape_spreadsheet_cell(value: Any) -> Any:
    """Reverse single-quote spreadsheet escape emitted by ViEvals export (R03, P31-AC06)."""
    if (
        isinstance(value, str)
        and len(value) > 1
        and value[0] == "'"
        and value[1] in _SPREADSHEET_ESCAPABLE
    ):
        return value[1:]
    return value


def _validate_xlsx_zip_bounds(raw_bytes: bytes) -> None:
    try:
        with zipfile.ZipFile(io.BytesIO(raw_bytes), "r") as zf:
            infos = zf.infolist()
            if len(infos) > MAX_XLSX_ARCHIVE_ENTRIES:
                raise DatasetImportError(
                    "IMPORT_ARCHIVE_TOO_MANY_ENTRIES",
                    "XLSX archive exceeds maximum permitted entry count.",
                )
            total_uncompressed = 0
            for info in infos:
                if info.file_size < 0:
                    raise DatasetImportError(
                        "IMPORT_MALFORMED_XLSX",
                        "XLSX archive contains invalid entry metadata.",
                    )
                total_uncompressed += info.file_size
                if total_uncompressed > MAX_XLSX_UNCOMPRESSED_BYTES:
                    raise DatasetImportError(
                        "IMPORT_ARCHIVE_EXPANSION_LIMIT",
                        "XLSX uncompressed size exceeds safety bound.",
                    )
    except DatasetImportError:
        raise
    except zipfile.BadZipFile as exc:
        raise DatasetImportError(
            "IMPORT_MALFORMED_XLSX",
            "Uploaded file is not a valid XLSX workbook.",
        ) from exc


def _extract_tabular_xlsx(raw_bytes: bytes) -> tuple[list[str], list[tuple[int, dict[str, Any]]]]:
    _validate_xlsx_zip_bounds(raw_bytes)
    try:
        wb = openpyxl.load_workbook(io.BytesIO(raw_bytes), read_only=True, data_only=False)
    except Exception as exc:
        raise DatasetImportError(
            "IMPORT_MALFORMED_XLSX",
            "Unable to parse XLSX workbook.",
        ) from exc

    try:
        sheet = wb.active
        if sheet is None:
            raise DatasetImportError("IMPORT_EMPTY_FILE", "XLSX workbook has no active worksheet.")
        rows_iter = sheet.iter_rows(values_only=True)
        try:
            header_row = next(rows_iter)
        except StopIteration as exc:
            raise DatasetImportError("IMPORT_EMPTY_FILE", "XLSX worksheet is empty.") from exc

        headers = [str(cell).strip() if cell is not None else "" for cell in header_row]
        if not any(headers):
            raise DatasetImportError("IMPORT_MISSING_HEADERS", "XLSX header row is empty.")

        records: list[tuple[int, dict[str, Any]]] = []
        for idx, row_vals in enumerate(rows_iter, start=2):
            if len(records) >= MAX_IMPORT_ROWS:
                raise DatasetImportError(
                    "IMPORT_ROW_LIMIT_EXCEEDED",
                    f"Import exceeds maximum of {MAX_IMPORT_ROWS} rows.",
                )
            if row_vals is None or all(v is None or str(v).strip() == "" for v in row_vals):
                continue
            row_dict: dict[str, Any] = {}
            for col_idx, col_name in enumerate(headers):
                if not col_name:
                    continue
                row_dict[col_name] = row_vals[col_idx] if col_idx < len(row_vals) else None
            records.append((idx, row_dict))
        return [h for h in headers if h], records
    finally:
        wb.close()


def _extract_tabular_csv(raw_bytes: bytes) -> tuple[list[str], list[tuple[int, dict[str, Any]]]]:
    try:
        text = raw_bytes.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise DatasetImportError(
            "IMPORT_INVALID_ENCODING",
            "CSV file must be valid UTF-8.",
        ) from exc

    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        raise DatasetImportError("IMPORT_EMPTY_FILE", "CSV file is empty or missing headers.")

    headers = [h.strip() for h in reader.fieldnames if h and h.strip()]
    records: list[tuple[int, dict[str, Any]]] = []
    for idx, row in enumerate(reader, start=2):
        if len(records) >= MAX_IMPORT_ROWS:
            raise DatasetImportError(
                "IMPORT_ROW_LIMIT_EXCEEDED",
                f"Import exceeds maximum of {MAX_IMPORT_ROWS} rows.",
            )
        if not any(v is not None and str(v).strip() != "" for v in row.values()):
            continue
        cleaned = {k.strip(): v for k, v in row.items() if k is not None and k.strip()}
        records.append((idx, cleaned))
    return headers, records


def _extract_json_or_jsonl(
    raw_bytes: bytes, fmt: Literal["json", "jsonl"]
) -> tuple[
    list[str],
    list[tuple[int, dict[str, Any]]],
    str | None,
    dict[str, Any] | None,
    list[ImportRowError],
]:
    try:
        text = raw_bytes.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise DatasetImportError(
            "IMPORT_INVALID_ENCODING",
            f"{fmt.upper()} file must be valid UTF-8.",
        ) from exc

    records: list[tuple[int, dict[str, Any]]] = []
    detected_cols: list[str] = []
    seen_cols: set[str] = set()
    default_persona_ref: str | None = None
    dataset_variables: dict[str, Any] | None = None
    meta_errors: list[ImportRowError] = []

    if fmt == "json":
        try:
            parsed = json.loads(text)
        except json.JSONDecodeError as exc:
            raise DatasetImportError(
                "IMPORT_MALFORMED_JSON",
                "Uploaded JSON file could not be parsed.",
            ) from exc
        if isinstance(parsed, dict) and isinstance(parsed.get("cases"), list):
            items = parsed["cases"]
            raw_dp = parsed.get("default_persona_ref") or parsed.get("dataset_default_persona_ref")
            if isinstance(raw_dp, str) and raw_dp.strip():
                default_persona_ref = raw_dp.strip()
            if "dataset_variables" in parsed:
                raw_dv = parsed.get("dataset_variables")
                if isinstance(raw_dv, dict):
                    dataset_variables = dict(raw_dv)
                else:
                    meta_errors.append(
                        ImportRowError(
                            row_number=1,
                            field="dataset_variables",
                            code="INVALID_JSON_FIELD",
                            message="Field 'dataset_variables' must be a JSON object.",
                        )
                    )
        elif isinstance(parsed, list):
            items = parsed
        else:
            raise DatasetImportError(
                "IMPORT_MALFORMED_JSON",
                "JSON import must be a list of case/turn objects or an object with a 'cases' list.",
            )
        if len(items) > MAX_IMPORT_ROWS:
            raise DatasetImportError(
                "IMPORT_ROW_LIMIT_EXCEEDED",
                f"Import exceeds maximum of {MAX_IMPORT_ROWS} items.",
            )
        for idx, item in enumerate(items, start=1):
            if not isinstance(item, dict):
                records.append((idx, {"__invalid_item__": True}))
                continue
            for k in item:
                if k not in seen_cols:
                    seen_cols.add(k)
                    detected_cols.append(k)
            records.append((idx, item))
        return detected_cols, records, default_persona_ref, dataset_variables, meta_errors

    for line_no, raw_line in enumerate(text.splitlines(), start=1):
        line = raw_line.strip()
        if not line:
            continue
        if len(records) >= MAX_IMPORT_ROWS:
            raise DatasetImportError(
                "IMPORT_ROW_LIMIT_EXCEEDED",
                f"Import exceeds maximum of {MAX_IMPORT_ROWS} lines.",
            )
        try:
            item = json.loads(line)
        except json.JSONDecodeError:
            records.append((line_no, {"__malformed_jsonl__": True}))
            continue
        if not isinstance(item, dict):
            records.append((line_no, {"__invalid_item__": True}))
            continue
        if item.get("__dataset_meta__") is True:
            raw_dp = item.get("default_persona_ref") or item.get("dataset_default_persona_ref")
            if isinstance(raw_dp, str) and raw_dp.strip():
                cand_dp = raw_dp.strip()
                if default_persona_ref is None:
                    default_persona_ref = cand_dp
                elif default_persona_ref != cand_dp:
                    meta_errors.append(
                        ImportRowError(
                            row_number=line_no,
                            field="dataset_default_persona_ref",
                            code="CONFLICTING_DEFAULT_PERSONA_REF",
                            message=(
                                f"Conflicting default_persona_ref '{cand_dp}' in "
                                f"__dataset_meta__ (previously '{default_persona_ref}')."
                            ),
                        )
                    )
            if "dataset_variables" in item:
                raw_dv = item.get("dataset_variables")
                if not isinstance(raw_dv, dict):
                    meta_errors.append(
                        ImportRowError(
                            row_number=line_no,
                            field="dataset_variables",
                            code="INVALID_JSON_FIELD",
                            message=(
                                "Field 'dataset_variables' in __dataset_meta__ "
                                "must be a JSON object."
                            ),
                        )
                    )
                else:
                    cand_dv = dict(raw_dv)
                    if dataset_variables is None:
                        dataset_variables = cand_dv
                    elif not json_semantic_equal(dataset_variables, cand_dv):
                        meta_errors.append(
                            ImportRowError(
                                row_number=line_no,
                                field="dataset_variables",
                                code="CONFLICTING_DATASET_VARIABLES",
                                message=(
                                    "Conflicting 'dataset_variables' metadata across "
                                    "__dataset_meta__ records in JSONL."
                                ),
                            )
                        )
            continue
        for k in item:
            if k not in seen_cols:
                seen_cols.add(k)
                detected_cols.append(k)
        records.append((line_no, item))
    return detected_cols, records, default_persona_ref, dataset_variables, meta_errors


def _parse_json_field(
    value: Any, *, field_name: str, expect_type: type[Any]
) -> tuple[Any, str | None]:
    if value is None or value == "":
        return (expect_type() if expect_type in (dict, list) else None), None
    if isinstance(value, expect_type):
        return value, None
    if isinstance(value, str):
        stripped = value.strip()
        if not stripped:
            return (expect_type() if expect_type in (dict, list) else None), None
        try:
            loaded = json.loads(stripped)
        except json.JSONDecodeError:
            return None, f"Field '{field_name}' must be valid JSON."
        if not isinstance(loaded, expect_type):
            return None, f"Field '{field_name}' must be a JSON {expect_type.__name__}."
        return loaded, None
    return None, f"Field '{field_name}' must be a {expect_type.__name__}."


def _format_rule_ref_item(item: Any) -> str:
    if isinstance(item, dict):
        if item.get("rule_version_id"):
            return f"id:{str(item['rule_version_id']).strip()}"
        code = str(item.get("rule_code") or "").strip()
        ver = item.get("version_number")
        doc_ver = item.get("document_version_id")
        if code and ver is not None:
            base = f"{code}@v{int(ver)}"
            return f"{base}#doc:{doc_ver}" if doc_ver else base
        return code
    return str(item).strip()


def _parse_rule_refs(value: Any) -> list[str]:
    if value is None or value == "":
        return []
    if isinstance(value, list):
        return [s for s in (_format_rule_ref_item(v) for v in value) if s]
    if isinstance(value, str):
        stripped = value.strip()
        if not stripped:
            return []
        if stripped.startswith("["):
            try:
                loaded = json.loads(stripped)
                if isinstance(loaded, list):
                    return [s for s in (_format_rule_ref_item(v) for v in loaded) if s]
            except json.JSONDecodeError:
                pass
        return [part.strip() for part in stripped.split(",") if part.strip()]
    return []


def _parse_single_ref(value: Any) -> str | None:
    if value is None or value == "":
        return None
    if isinstance(value, dict):
        if value.get("id"):
            return f"id:{str(value['id']).strip()}"
        key = str(value.get("persona_key") or value.get("fixture_key") or "").strip()
        ver = value.get("version_number")
        if key and ver is not None:
            return f"{key}@v{int(ver)}"
        return key or None
    s = str(value).strip()
    return s or None


def _resolve_column_mapping(
    detected_columns: list[str],
    custom_mapping: Mapping[str, str] | None,
) -> tuple[dict[str, str], list[str]]:
    """Return (canonical_field -> source_column mapping, compatibility warnings)."""
    mapping: dict[str, str] = {}
    warnings: list[str] = []
    detected_lower = {c.lower(): c for c in detected_columns}
    for canonical in CANONICAL_COLUMNS:
        if canonical in detected_columns:
            mapping[canonical] = canonical
        elif canonical in detected_lower:
            mapping[canonical] = detected_lower[canonical]
    for alias, canonical in _DEFAULT_ALIASES.items():
        if canonical not in mapping and alias in detected_lower:
            mapping[canonical] = detected_lower[alias]
    if custom_mapping:
        for k, v in custom_mapping.items():
            if k in CANONICAL_COLUMNS and isinstance(v, str) and v.strip():
                mapping[k] = v.strip()
            elif v in CANONICAL_COLUMNS and isinstance(k, str) and k.strip():
                mapping[v] = k.strip()
    # Backward compatibility with legacy Phase 3 'rule_codes' column
    if (
        "case_rule_refs" not in mapping
        and "turn_rule_refs" not in mapping
        and "rule_codes" in detected_lower
    ):
        mapping["case_rule_refs"] = detected_lower["rule_codes"]
        warnings.append(
            "Legacy column 'rule_codes' detected and mapped to 'case_rule_refs'. "
            "Use separate 'case_rule_refs' and 'turn_rule_refs' columns for lossless round-trip."
        )
    return mapping, warnings


def _get_mapped(row: Mapping[str, Any], mapping: Mapping[str, str], canonical: str) -> Any:
    source_col = mapping.get(canonical, canonical)
    return row.get(source_col)


def parse_and_validate_import(
    *,
    raw_bytes: bytes,
    fmt: ImportFormat,
    column_mapping: Mapping[str, str] | None = None,
    existing_fingerprints: set[str] | None = None,
    max_bytes: int = MAX_IMPORT_BYTES,
) -> ImportPreviewResult:
    """Parse and validate all rows/cases from xlsx/csv/json/jsonl without writing to DB."""
    if not raw_bytes:
        raise DatasetImportError("IMPORT_EMPTY_FILE", "Uploaded file is empty.")
    if len(raw_bytes) > max_bytes:
        raise DatasetImportError(
            "IMPORT_FILE_TOO_LARGE",
            f"Uploaded file exceeds maximum size of {max_bytes} bytes.",
        )

    payload_sha256 = hashlib.sha256(raw_bytes).hexdigest()
    default_persona_ref: str | None = None
    dataset_variables: dict[str, Any] | None = None
    meta_errors: list[ImportRowError] = []

    if fmt == "xlsx":
        detected_cols, raw_records = _extract_tabular_xlsx(raw_bytes)
    elif fmt == "csv":
        detected_cols, raw_records = _extract_tabular_csv(raw_bytes)
    else:
        (
            detected_cols,
            raw_records,
            default_persona_ref,
            dataset_variables,
            meta_errors,
        ) = _extract_json_or_jsonl(raw_bytes, fmt)

    applied_mapping, warnings = _resolve_column_mapping(detected_cols, column_mapping)
    row_errors: list[ImportRowError] = []
    invalid_row_numbers: set[int] = set()
    for merr in meta_errors:
        invalid_row_numbers.add(merr.row_number)
        row_errors.append(merr)

    grouped_cases: dict[str, dict[str, Any]] = {}
    ordered_keys: list[str] = []

    for row_no, raw_row in raw_records:
        if raw_row.get("__malformed_jsonl__"):
            invalid_row_numbers.add(row_no)
            row_errors.append(
                ImportRowError(
                    row_number=row_no,
                    code="MALFORMED_JSONL_LINE",
                    message="Line is not valid JSON.",
                )
            )
            continue
        if raw_row.get("__invalid_item__"):
            invalid_row_numbers.add(row_no)
            row_errors.append(
                ImportRowError(
                    row_number=row_no,
                    code="INVALID_RECORD_TYPE",
                    message="Record must be a JSON object.",
                )
            )
            continue

        # Formula injection check + lossless unescape of ViEvals-escaped literal cells (R03)
        if fmt in ("xlsx", "csv"):
            formula_bad = False
            cleaned_row: dict[str, Any] = {}
            for col_k, cell_v in raw_row.items():
                if _is_dangerous_formula_string(cell_v):
                    invalid_row_numbers.add(row_no)
                    row_errors.append(
                        ImportRowError(
                            row_number=row_no,
                            field=col_k,
                            code="FORMULA_NOT_ALLOWED",
                            message=(
                                f"Spreadsheet formula or unsafe prefix rejected in '{col_k}'."
                            ),
                        )
                    )
                    formula_bad = True
                else:
                    cleaned_row[col_k] = unescape_spreadsheet_cell(cell_v)
            if formula_bad:
                continue
            raw_row = cleaned_row

        # Extract dataset-level default persona ref from row/record if present (F01 / IA31-01)
        row_dp_ref = _parse_single_ref(
            _get_mapped(raw_row, applied_mapping, "dataset_default_persona_ref")
            or raw_row.get("dataset_default_persona_ref")
            or raw_row.get("default_persona_ref")
        )
        if row_dp_ref:
            if default_persona_ref is None:
                default_persona_ref = row_dp_ref
            elif default_persona_ref != row_dp_ref:
                invalid_row_numbers.add(row_no)
                row_errors.append(
                    ImportRowError(
                        row_number=row_no,
                        field="dataset_default_persona_ref",
                        code="CONFLICTING_DEFAULT_PERSONA_REF",
                        message=(
                            f"Conflicting dataset_default_persona_ref '{row_dp_ref}' "
                            f"(previously '{default_persona_ref}')."
                        ),
                    )
                )
                continue

        # Extract dataset-level variables from row/record if present (T01 / IA32-01)
        raw_ds_vars = _get_mapped(raw_row, applied_mapping, "dataset_variables")
        if raw_ds_vars is None and "dataset_variables" in raw_row:
            raw_ds_vars = raw_row.get("dataset_variables")
        if raw_ds_vars is not None and not (
            isinstance(raw_ds_vars, str) and raw_ds_vars.strip() == ""
        ):
            parsed_ds_vars, ds_vars_err = _parse_json_field(
                raw_ds_vars, field_name="dataset_variables", expect_type=dict
            )
            if ds_vars_err or not isinstance(parsed_ds_vars, dict):
                invalid_row_numbers.add(row_no)
                row_errors.append(
                    ImportRowError(
                        row_number=row_no,
                        field="dataset_variables",
                        code="INVALID_JSON_FIELD",
                        message=ds_vars_err or "Field 'dataset_variables' must be a JSON object.",
                    )
                )
                continue
            if dataset_variables is None:
                dataset_variables = parsed_ds_vars
            elif not json_semantic_equal(dataset_variables, parsed_ds_vars):
                invalid_row_numbers.add(row_no)
                row_errors.append(
                    ImportRowError(
                        row_number=row_no,
                        field="dataset_variables",
                        code="CONFLICTING_DATASET_VARIABLES",
                        message="Conflicting 'dataset_variables' metadata across rows in file.",
                    )
                )
                continue

        # Nested case object format (JSON/JSONL with "turns": [...])
        if isinstance(raw_row.get("turns"), list):
            case_key_raw = _get_mapped(raw_row, applied_mapping, "external_case_key")
            case_key = str(case_key_raw).strip() if case_key_raw is not None else ""
            if not case_key:
                invalid_row_numbers.add(row_no)
                row_errors.append(
                    ImportRowError(
                        row_number=row_no,
                        field="external_case_key",
                        code="MISSING_REQUIRED_FIELD",
                        message="external_case_key is required.",
                    )
                )
                continue
            title_raw = _get_mapped(raw_row, applied_mapping, "title")
            title = (
                str(title_raw).strip()
                if title_raw is not None and str(title_raw).strip()
                else case_key
            )
            lifecycle_raw = (
                str(_get_mapped(raw_row, applied_mapping, "lifecycle_status") or "draft")
                .strip()
                .lower()
            )
            if lifecycle_raw not in _ALLOWED_LIFECYCLE:
                invalid_row_numbers.add(row_no)
                row_errors.append(
                    ImportRowError(
                        row_number=row_no,
                        case_key=case_key,
                        field="lifecycle_status",
                        code="INVALID_LIFECYCLE_STATUS",
                        message="lifecycle_status must be one of draft, ready, archived.",
                    )
                )
                continue
            vars_val, vars_err = _parse_json_field(
                _get_mapped(raw_row, applied_mapping, "variables"),
                field_name="variables",
                expect_type=dict,
            )
            case_exp_val, case_exp_err = _parse_json_field(
                _get_mapped(raw_row, applied_mapping, "case_expected"),
                field_name="case_expected",
                expect_type=dict,
            )
            if vars_err or case_exp_err:
                invalid_row_numbers.add(row_no)
                if vars_err:
                    row_errors.append(
                        ImportRowError(
                            row_number=row_no,
                            case_key=case_key,
                            field="variables",
                            code="INVALID_JSON_FIELD",
                            message=vars_err,
                        )
                    )
                if case_exp_err:
                    row_errors.append(
                        ImportRowError(
                            row_number=row_no,
                            case_key=case_key,
                            field="case_expected",
                            code="INVALID_JSON_FIELD",
                            message=case_exp_err,
                        )
                    )
                continue

            turns_raw = raw_row.get("turns") or []
            if not turns_raw:
                invalid_row_numbers.add(row_no)
                row_errors.append(
                    ImportRowError(
                        row_number=row_no,
                        case_key=case_key,
                        field="turns",
                        code="EMPTY_TURNS",
                        message="Test case must contain at least one turn.",
                    )
                )
                continue

            parsed_turns: list[ParsedTurn] = []
            seen_turn_indices: set[int] = set()
            turn_failed = False
            for t_pos, t_obj in enumerate(turns_raw, start=1):
                if not isinstance(t_obj, dict):
                    turn_failed = True
                    row_errors.append(
                        ImportRowError(
                            row_number=row_no,
                            case_key=case_key,
                            field=f"turns[{t_pos - 1}]",
                            code="INVALID_TURN_OBJECT",
                            message="Each turn must be a JSON object.",
                        )
                    )
                    continue
                t_idx_raw = t_obj.get("turn_index", t_pos)
                try:
                    t_idx = int(t_idx_raw)
                    if t_idx < 1:
                        raise ValueError
                except (TypeError, ValueError):
                    turn_failed = True
                    row_errors.append(
                        ImportRowError(
                            row_number=row_no,
                            case_key=case_key,
                            field="turn_index",
                            code="INVALID_TURN_INDEX",
                            message="turn_index must be a positive integer.",
                        )
                    )
                    continue
                if t_idx in seen_turn_indices:
                    turn_failed = True
                    row_errors.append(
                        ImportRowError(
                            row_number=row_no,
                            case_key=case_key,
                            field="turn_index",
                            code="DUPLICATE_TURN_INDEX",
                            message=f"Duplicate turn_index {t_idx} in case '{case_key}'.",
                        )
                    )
                    continue
                seen_turn_indices.add(t_idx)

                in_type = str(t_obj.get("input_type", "text")).strip().lower()
                if in_type not in _ALLOWED_INPUT_TYPES:
                    turn_failed = True
                    row_errors.append(
                        ImportRowError(
                            row_number=row_no,
                            case_key=case_key,
                            field="input_type",
                            code="INVALID_INPUT_TYPE",
                            message="input_type must be 'text' or 'json'.",
                        )
                    )
                    continue

                raw_in = t_obj.get("input_payload")
                if raw_in is None or (isinstance(raw_in, str) and not raw_in.strip()):
                    turn_failed = True
                    row_errors.append(
                        ImportRowError(
                            row_number=row_no,
                            case_key=case_key,
                            field="input_payload",
                            code="MISSING_REQUIRED_FIELD",
                            message="input_payload is required.",
                        )
                    )
                    continue
                if in_type == "text":
                    if isinstance(raw_in, dict) and "text" in raw_in:
                        in_payload: dict[str, Any] = {"text": str(raw_in["text"])}
                    else:
                        in_payload = {"text": str(raw_in)}
                else:
                    parsed_in, in_err = _parse_json_field(
                        raw_in, field_name="input_payload", expect_type=dict
                    )
                    if in_err or not isinstance(parsed_in, dict):
                        turn_failed = True
                        row_errors.append(
                            ImportRowError(
                                row_number=row_no,
                                case_key=case_key,
                                field="input_payload",
                                code="INVALID_JSON_FIELD",
                                message=in_err or "JSON input_payload must be a JSON object.",
                            )
                        )
                        continue
                    in_payload = parsed_in

                exp_out, exp_out_err = _parse_json_field(
                    t_obj.get("expected_output"), field_name="expected_output", expect_type=dict
                )
                assertions, assert_err = _parse_json_field(
                    t_obj.get("structured_assertions"),
                    field_name="structured_assertions",
                    expect_type=list,
                )
                precond, pre_err = _parse_json_field(
                    t_obj.get("preconditions"), field_name="preconditions", expect_type=dict
                )
                if exp_out_err or assert_err or pre_err:
                    turn_failed = True
                    for fld, msg in (
                        ("expected_output", exp_out_err),
                        ("structured_assertions", assert_err),
                        ("preconditions", pre_err),
                    ):
                        if msg:
                            row_errors.append(
                                ImportRowError(
                                    row_number=row_no,
                                    case_key=case_key,
                                    field=fld,
                                    code="INVALID_JSON_FIELD",
                                    message=msg,
                                )
                            )
                    continue

                raw_t_rules = (
                    t_obj.get("turn_rule_refs")
                    if "turn_rule_refs" in t_obj
                    else (
                        t_obj.get("rule_refs") if "rule_refs" in t_obj else t_obj.get("rule_codes")
                    )
                )
                parsed_turns.append(
                    ParsedTurn(
                        turn_index=t_idx,
                        input_type="json" if in_type == "json" else "text",
                        input_payload=in_payload,
                        expected_behavior=str(t_obj.get("expected_behavior") or ""),
                        expected_output=(
                            exp_out if t_obj.get("expected_output") not in (None, "") else None
                        ),
                        structured_assertions=assertions or [],
                        preconditions=precond or {},
                        turn_rule_refs=_parse_rule_refs(raw_t_rules),
                    )
                )

            if turn_failed or not parsed_turns:
                invalid_row_numbers.add(row_no)
                continue

            if case_key in grouped_cases:
                invalid_row_numbers.add(row_no)
                row_errors.append(
                    ImportRowError(
                        row_number=row_no,
                        case_key=case_key,
                        field="external_case_key",
                        code="DUPLICATE_CASE_KEY",
                        message=f"Duplicate external_case_key '{case_key}' in nested import.",
                    )
                )
                continue

            raw_c_rules = (
                raw_row.get("case_rule_refs")
                if "case_rule_refs" in raw_row
                else (
                    raw_row.get("rule_refs")
                    if "rule_refs" in raw_row
                    else raw_row.get("rule_codes")
                )
            )
            ordered_keys.append(case_key)
            grouped_cases[case_key] = {
                "external_case_key": case_key,
                "title": title,
                "lifecycle_status": lifecycle_raw,
                "business_domain": str(
                    _get_mapped(raw_row, applied_mapping, "business_domain") or ""
                ),
                "persona_ref": _parse_single_ref(
                    _get_mapped(raw_row, applied_mapping, "persona_ref")
                ),
                "fixture_ref": _parse_single_ref(
                    _get_mapped(raw_row, applied_mapping, "fixture_ref")
                ),
                "variables": vars_val or {},
                "case_expected": case_exp_val or {},
                "case_rule_refs": _parse_rule_refs(raw_c_rules),
                "turns": sorted(parsed_turns, key=lambda x: x.turn_index),
                "has_error": False,
                "row_numbers": [row_no],
            }
            continue

        # Flat row-per-turn format (CSV / XLSX / flat JSON / flat JSONL)
        case_key_raw = _get_mapped(raw_row, applied_mapping, "external_case_key")
        case_key = str(case_key_raw).strip() if case_key_raw is not None else ""
        if not case_key:
            invalid_row_numbers.add(row_no)
            row_errors.append(
                ImportRowError(
                    row_number=row_no,
                    field="external_case_key",
                    code="MISSING_REQUIRED_FIELD",
                    message="external_case_key is required.",
                )
            )
            continue

        title_raw = _get_mapped(raw_row, applied_mapping, "title")
        title = (
            str(title_raw).strip() if title_raw is not None and str(title_raw).strip() else case_key
        )
        lifecycle_raw = (
            str(_get_mapped(raw_row, applied_mapping, "lifecycle_status") or "draft")
            .strip()
            .lower()
        )
        row_has_err = False
        if lifecycle_raw not in _ALLOWED_LIFECYCLE:
            row_has_err = True
            row_errors.append(
                ImportRowError(
                    row_number=row_no,
                    case_key=case_key,
                    field="lifecycle_status",
                    code="INVALID_LIFECYCLE_STATUS",
                    message="lifecycle_status must be one of draft, ready, archived.",
                )
            )

        turn_idx_raw = _get_mapped(raw_row, applied_mapping, "turn_index")
        try:
            turn_idx = 1 if turn_idx_raw in (None, "") else int(str(turn_idx_raw).strip())
            if turn_idx < 1:
                raise ValueError
        except (TypeError, ValueError):
            row_has_err = True
            turn_idx = 0
            row_errors.append(
                ImportRowError(
                    row_number=row_no,
                    case_key=case_key,
                    field="turn_index",
                    code="INVALID_TURN_INDEX",
                    message="turn_index must be a positive integer.",
                )
            )

        in_type = str(_get_mapped(raw_row, applied_mapping, "input_type") or "text").strip().lower()
        if in_type not in _ALLOWED_INPUT_TYPES:
            row_has_err = True
            row_errors.append(
                ImportRowError(
                    row_number=row_no,
                    case_key=case_key,
                    field="input_type",
                    code="INVALID_INPUT_TYPE",
                    message="input_type must be 'text' or 'json'.",
                )
            )

        raw_in = _get_mapped(raw_row, applied_mapping, "input_payload")
        in_payload_flat: dict[str, Any] = {}
        if raw_in is None or (isinstance(raw_in, str) and not raw_in.strip()):
            row_has_err = True
            row_errors.append(
                ImportRowError(
                    row_number=row_no,
                    case_key=case_key,
                    field="input_payload",
                    code="MISSING_REQUIRED_FIELD",
                    message="input_payload is required.",
                )
            )
        elif in_type == "text":
            if isinstance(raw_in, dict) and "text" in raw_in:
                in_payload_flat = {"text": str(raw_in["text"])}
            else:
                in_payload_flat = {"text": str(raw_in)}
        elif in_type == "json":
            parsed_in, in_err = _parse_json_field(
                raw_in, field_name="input_payload", expect_type=dict
            )
            if in_err or not isinstance(parsed_in, dict):
                row_has_err = True
                row_errors.append(
                    ImportRowError(
                        row_number=row_no,
                        case_key=case_key,
                        field="input_payload",
                        code="INVALID_JSON_FIELD",
                        message=in_err or "JSON input_payload must be a JSON object.",
                    )
                )
            else:
                in_payload_flat = parsed_in

        exp_out, exp_out_err = _parse_json_field(
            _get_mapped(raw_row, applied_mapping, "expected_output"),
            field_name="expected_output",
            expect_type=dict,
        )
        assertions, assert_err = _parse_json_field(
            _get_mapped(raw_row, applied_mapping, "structured_assertions"),
            field_name="structured_assertions",
            expect_type=list,
        )
        precond, pre_err = _parse_json_field(
            _get_mapped(raw_row, applied_mapping, "preconditions"),
            field_name="preconditions",
            expect_type=dict,
        )
        vars_val, vars_err = _parse_json_field(
            _get_mapped(raw_row, applied_mapping, "variables"),
            field_name="variables",
            expect_type=dict,
        )
        case_exp_val, case_exp_err = _parse_json_field(
            _get_mapped(raw_row, applied_mapping, "case_expected"),
            field_name="case_expected",
            expect_type=dict,
        )
        for fld, err_msg in (
            ("expected_output", exp_out_err),
            ("structured_assertions", assert_err),
            ("preconditions", pre_err),
            ("variables", vars_err),
            ("case_expected", case_exp_err),
        ):
            if err_msg:
                row_has_err = True
                row_errors.append(
                    ImportRowError(
                        row_number=row_no,
                        case_key=case_key,
                        field=fld,
                        code="INVALID_JSON_FIELD",
                        message=err_msg,
                    )
                )

        row_case_rules = _parse_rule_refs(_get_mapped(raw_row, applied_mapping, "case_rule_refs"))
        row_turn_rules = _parse_rule_refs(_get_mapped(raw_row, applied_mapping, "turn_rule_refs"))
        row_persona_ref = _parse_single_ref(_get_mapped(raw_row, applied_mapping, "persona_ref"))
        row_fixture_ref = _parse_single_ref(_get_mapped(raw_row, applied_mapping, "fixture_ref"))

        if case_key not in grouped_cases:
            ordered_keys.append(case_key)
            grouped_cases[case_key] = {
                "external_case_key": case_key,
                "title": title,
                "lifecycle_status": lifecycle_raw
                if lifecycle_raw in _ALLOWED_LIFECYCLE
                else "draft",
                "business_domain": str(
                    _get_mapped(raw_row, applied_mapping, "business_domain") or ""
                ),
                "persona_ref": row_persona_ref,
                "fixture_ref": row_fixture_ref,
                "variables": vars_val or {},
                "case_expected": case_exp_val or {},
                "case_rule_refs": list(dict.fromkeys(row_case_rules)),
                "turns": [],
                "seen_turns": set(),
                "has_error": False,
                "row_numbers": [],
            }
        else:
            existing_entry = grouped_cases[case_key]
            if row_case_rules:
                existing_entry["case_rule_refs"] = list(
                    dict.fromkeys([*existing_entry["case_rule_refs"], *row_case_rules])
                )
            if row_persona_ref and not existing_entry["persona_ref"]:
                existing_entry["persona_ref"] = row_persona_ref
            if row_fixture_ref and not existing_entry["fixture_ref"]:
                existing_entry["fixture_ref"] = row_fixture_ref

        entry = grouped_cases[case_key]
        entry["row_numbers"].append(row_no)
        if row_has_err:
            invalid_row_numbers.add(row_no)
            entry["has_error"] = True
            continue

        if turn_idx in entry["seen_turns"]:
            invalid_row_numbers.add(row_no)
            entry["has_error"] = True
            row_errors.append(
                ImportRowError(
                    row_number=row_no,
                    case_key=case_key,
                    field="turn_index",
                    code="DUPLICATE_TURN_INDEX",
                    message=f"Duplicate turn_index {turn_idx} for case '{case_key}'.",
                )
            )
            continue

        entry["seen_turns"].add(turn_idx)
        entry["turns"].append(
            ParsedTurn(
                turn_index=turn_idx,
                input_type="json" if in_type == "json" else "text",
                input_payload=in_payload_flat,
                expected_behavior=str(
                    _get_mapped(raw_row, applied_mapping, "expected_behavior") or ""
                ),
                expected_output=(
                    exp_out
                    if _get_mapped(raw_row, applied_mapping, "expected_output") not in (None, "")
                    else None
                ),
                structured_assertions=assertions or [],
                preconditions=precond or {},
                turn_rule_refs=list(dict.fromkeys(row_turn_rules)),
            )
        )

    valid_cases: list[ParsedTestCase] = []
    seen_file_fps: set[str] = set()
    existing_fps = existing_fingerprints or set()
    duplicate_count = 0

    for case_key in ordered_keys:
        entry = grouped_cases[case_key]
        if entry["has_error"] or not entry["turns"]:
            continue
        ordered_turns = sorted(entry["turns"], key=lambda x: x.turn_index)
        fp = compute_case_input_fingerprint([t.model_dump() for t in ordered_turns])
        dup_in_file = fp in seen_file_fps
        dup_in_ds = fp in existing_fps
        seen_file_fps.add(fp)
        if dup_in_file or dup_in_ds:
            duplicate_count += 1
        valid_cases.append(
            ParsedTestCase(
                external_case_key=entry["external_case_key"],
                title=entry["title"],
                lifecycle_status=entry["lifecycle_status"],
                business_domain=entry["business_domain"],
                persona_ref=entry["persona_ref"],
                fixture_ref=entry["fixture_ref"],
                variables=entry["variables"],
                case_expected=entry["case_expected"],
                case_rule_refs=entry["case_rule_refs"],
                turns=ordered_turns,
                input_fingerprint=fp,
                is_duplicate_in_file=dup_in_file,
                is_duplicate_in_dataset=dup_in_ds,
                row_numbers=entry["row_numbers"],
            )
        )

    return ImportPreviewResult(
        format=fmt,
        payload_sha256=payload_sha256,
        total_rows=len(raw_records),
        valid_case_count=len(valid_cases),
        invalid_row_count=len(invalid_row_numbers),
        duplicate_count=duplicate_count,
        default_persona_ref=default_persona_ref,
        dataset_variables=dataset_variables,
        detected_columns=detected_cols,
        applied_mapping=applied_mapping,
        warnings=warnings,
        valid_cases=valid_cases,
        row_errors=row_errors,
    )


def generate_import_template(fmt: ImportFormat) -> tuple[bytes, str, str]:
    """Generate a valid multi-turn + JSON template file for the requested format."""
    from vieval_core.dataset_export import export_dataset_cases

    sample_cases: list[dict[str, Any]] = [
        {
            "external_case_key": "TC-001",
            "title": "FoodGo multi-turn order cancellation",
            "lifecycle_status": "ready",
            "business_domain": "order_support",
            "variables": {"order_id": "ORD-1001"},
            "case_expected": {"policy": "confirm_before_cancel"},
            "case_rule_refs": [],
            "turns": [
                {
                    "turn_index": 1,
                    "input_type": "text",
                    "input_payload": {"text": "Toi muon huy don hang {{order_id}}"},
                    "expected_behavior": "Ask for cancellation reason and verify order status.",
                    "expected_output": {"intent": "cancel_order"},
                    "structured_assertions": [{"type": "contains", "value": "ORD-1001"}],
                    "preconditions": {},
                    "turn_rule_refs": [],
                },
                {
                    "turn_index": 2,
                    "input_type": "text",
                    "input_payload": {"text": "Dat nham dia chi, xac nhan huy giup toi."},
                    "expected_behavior": "Confirm cancellation completed.",
                    "expected_output": {"status": "cancelled"},
                    "structured_assertions": [],
                    "preconditions": {},
                    "turn_rule_refs": [],
                },
            ],
        },
        {
            "external_case_key": "TC-002",
            "title": "Synthetic JSON API single-turn check",
            "lifecycle_status": "draft",
            "business_domain": "api_json",
            "variables": {"currency": "VND"},
            "case_expected": {"schema_valid": True},
            "case_rule_refs": [],
            "turns": [
                {
                    "turn_index": 1,
                    "input_type": "json",
                    "input_payload": {
                        "action": "quote",
                        "amount": 50000,
                        "currency": "{{currency}}",
                    },
                    "expected_behavior": "Return valid JSON quote.",
                    "expected_output": {"currency": "VND"},
                    "structured_assertions": [{"type": "json_key", "key": "currency"}],
                    "preconditions": {},
                    "turn_rule_refs": [],
                }
            ],
        },
    ]
    return export_dataset_cases(sample_cases, fmt=fmt, filename_prefix="vieval_dataset_template")
