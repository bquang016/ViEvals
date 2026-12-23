"""Framework-agnostic dataset export engine supporting XLSX, CSV, JSON, and JSONL (P3.06, P3.1).

Ensures lossless round-trip across all 4 formats (R01-R04) with separate case_rule_refs and
turn_rule_refs, persona_ref/fixture_ref preservation, and reversible spreadsheet formula defense.
Zero FastAPI/Starlette dependency.
"""

from __future__ import annotations

import csv
import io
import json
import re
from collections.abc import Mapping, Sequence
from typing import Any

import openpyxl

from vieval_core.dataset_import import CANONICAL_COLUMNS, ImportFormat

_NUMERIC_RE = re.compile(r"^-?\d+(?:\.\d+)?$")
_FORMULA_TRIGGERS = ("=", "+", "-", "@", "\t", "\r")
_SPREADSHEET_ESCAPABLE = ("=", "+", "-", "@", "\t", "\r", "'")


def sanitize_spreadsheet_cell(value: Any) -> Any:
    """Neutralize CSV/XLSX formula injection reversibly while keeping numeric literals intact.

    - Strings starting with formula triggers (=, +, -, @, tab, CR) unless numeric get a leading `'`.
    - Strings already starting with `'` followed by an escapable char also get a leading `'`
      so unescape_spreadsheet_cell() restores exact original business content losslessly (R03).
    """
    if value is None or isinstance(value, (int, float, bool)):
        return value
    text = str(value)
    if not text:
        return ""
    if text[0] == "'" and len(text) > 1 and text[1] in _SPREADSHEET_ESCAPABLE:
        return f"'{text}"
    if text[0] in _FORMULA_TRIGGERS and not _NUMERIC_RE.match(text):
        return f"'{text}"
    return text


def _normalize_ref_list(raw: Any) -> list[str]:
    if not raw:
        return []
    if isinstance(raw, list):
        out: list[str] = []
        for item in raw:
            if isinstance(item, Mapping):
                if item.get("rule_code") and item.get("version_number") is not None:
                    base = f"{item['rule_code']}@v{int(item['version_number'])}"
                    if item.get("document_version_id"):
                        out.append(f"{base}#doc:{item['document_version_id']}")
                    else:
                        out.append(base)
                elif item.get("rule_version_id"):
                    out.append(f"id:{item['rule_version_id']}")
            elif str(item).strip():
                out.append(str(item).strip())
        return out
    return [str(raw).strip()] if str(raw).strip() else []


def _flatten_cases_to_rows(
    cases: Sequence[Mapping[str, Any]],
    *,
    default_persona_ref: str | None = None,
    dataset_variables: Mapping[str, Any] | None = None,
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    default_persona_emitted = False
    dataset_vars_emitted = False
    for case in cases:
        turns = sorted(case.get("turns") or [], key=lambda t: int(t.get("turn_index", 1)))
        if not turns:
            continue
        case_rules = _normalize_ref_list(
            case.get("case_rule_refs")
            if "case_rule_refs" in case
            else (case.get("rule_refs") if "rule_refs" in case else case.get("rule_codes"))
        )
        persona_ref = str(case.get("persona_ref") or "")
        fixture_ref = str(case.get("fixture_ref") or "")

        for idx, turn in enumerate(turns):
            in_type = str(turn.get("input_type", "text"))
            raw_in = turn.get("input_payload")
            if in_type == "text":
                if isinstance(raw_in, Mapping) and "text" in raw_in:
                    in_cell: Any = str(raw_in["text"])
                else:
                    in_cell = str(raw_in or "")
            else:
                in_cell = json.dumps(raw_in or {}, ensure_ascii=False, sort_keys=True)

            exp_out = turn.get("expected_output")
            assertions = turn.get("structured_assertions") or []
            precond = turn.get("preconditions") or {}
            variables = case.get("variables") or {}
            case_expected = case.get("case_expected") or {}
            turn_rules = _normalize_ref_list(
                turn.get("turn_rule_refs")
                if "turn_rule_refs" in turn
                else (turn.get("rule_refs") if "rule_refs" in turn else turn.get("rule_codes"))
            )
            dp_cell = ""
            if default_persona_ref and not default_persona_emitted:
                dp_cell = default_persona_ref
                default_persona_emitted = True
            dv_cell = ""
            if dataset_variables is not None and not dataset_vars_emitted:
                dv_cell = json.dumps(dict(dataset_variables), ensure_ascii=False, sort_keys=True)
                dataset_vars_emitted = True

            rows.append(
                {
                    "external_case_key": str(case.get("external_case_key", "")),
                    "title": str(case.get("title", "")),
                    "lifecycle_status": str(case.get("lifecycle_status", "draft")),
                    "business_domain": str(case.get("business_domain", "")),
                    "dataset_default_persona_ref": dp_cell,
                    "dataset_variables": dv_cell,
                    "persona_ref": persona_ref if idx == 0 else "",
                    "fixture_ref": fixture_ref if idx == 0 else "",
                    "turn_index": int(turn.get("turn_index", idx + 1)),
                    "input_type": in_type,
                    "input_payload": in_cell,
                    "expected_behavior": str(turn.get("expected_behavior", "")),
                    "expected_output": (
                        json.dumps(exp_out, ensure_ascii=False, sort_keys=True)
                        if exp_out is not None
                        else ""
                    ),
                    "structured_assertions": (
                        json.dumps(assertions, ensure_ascii=False, sort_keys=True)
                        if assertions
                        else ""
                    ),
                    "preconditions": (
                        json.dumps(precond, ensure_ascii=False, sort_keys=True) if precond else ""
                    ),
                    "variables": (
                        json.dumps(variables, ensure_ascii=False, sort_keys=True)
                        if idx == 0 and variables
                        else ""
                    ),
                    "case_expected": (
                        json.dumps(case_expected, ensure_ascii=False, sort_keys=True)
                        if idx == 0 and case_expected
                        else ""
                    ),
                    "case_rule_refs": (",".join(case_rules) if idx == 0 and case_rules else ""),
                    "turn_rule_refs": ",".join(turn_rules) if turn_rules else "",
                }
            )
    return rows


def _canonical_nested_cases(cases: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    exported: list[dict[str, Any]] = []
    for case in cases:
        turns = sorted(case.get("turns") or [], key=lambda t: int(t.get("turn_index", 1)))
        case_rules = _normalize_ref_list(
            case.get("case_rule_refs")
            if "case_rule_refs" in case
            else (case.get("rule_refs") if "rule_refs" in case else case.get("rule_codes"))
        )
        exported.append(
            {
                "external_case_key": str(case.get("external_case_key", "")),
                "title": str(case.get("title", "")),
                "lifecycle_status": str(case.get("lifecycle_status", "draft")),
                "business_domain": str(case.get("business_domain", "")),
                "persona_ref": case.get("persona_ref") or None,
                "fixture_ref": case.get("fixture_ref") or None,
                "variables": dict(case.get("variables") or {}),
                "case_expected": dict(case.get("case_expected") or {}),
                "case_rule_refs": case_rules,
                "turns": [
                    {
                        "turn_index": int(t.get("turn_index", 1)),
                        "input_type": str(t.get("input_type", "text")),
                        "input_payload": dict(t.get("input_payload") or {}),
                        "expected_behavior": str(t.get("expected_behavior", "")),
                        "expected_output": t.get("expected_output"),
                        "structured_assertions": list(t.get("structured_assertions") or []),
                        "preconditions": dict(t.get("preconditions") or {}),
                        "turn_rule_refs": _normalize_ref_list(
                            t.get("turn_rule_refs")
                            if "turn_rule_refs" in t
                            else (t.get("rule_refs") if "rule_refs" in t else t.get("rule_codes"))
                        ),
                    }
                    for t in turns
                ],
            }
        )
    return exported


def export_dataset_cases(
    cases: Sequence[Mapping[str, Any]],
    *,
    fmt: ImportFormat,
    filename_prefix: str = "dataset_export",
    default_persona_ref: str | None = None,
    dataset_variables: Mapping[str, Any] | None = None,
) -> tuple[bytes, str, str]:
    """Export cases to (raw_bytes, content_type, filename) in xlsx/csv/json/jsonl."""
    if fmt == "json":
        payload: dict[str, Any] = {"cases": _canonical_nested_cases(cases)}
        if default_persona_ref:
            payload["default_persona_ref"] = default_persona_ref
        if dataset_variables is not None:
            payload["dataset_variables"] = dict(dataset_variables)
        raw = json.dumps(payload, indent=2, ensure_ascii=False, sort_keys=True).encode("utf-8")
        return raw, "application/json", f"{filename_prefix}.json"

    if fmt == "jsonl":
        nested = _canonical_nested_cases(cases)
        lines: list[str] = []
        if default_persona_ref or dataset_variables is not None:
            if nested:
                first = dict(nested[0])
                if default_persona_ref:
                    first["dataset_default_persona_ref"] = default_persona_ref
                if dataset_variables is not None:
                    first["dataset_variables"] = dict(dataset_variables)
                nested[0] = first
            else:
                meta: dict[str, Any] = {"__dataset_meta__": True}
                if default_persona_ref:
                    meta["default_persona_ref"] = default_persona_ref
                if dataset_variables is not None:
                    meta["dataset_variables"] = dict(dataset_variables)
                lines.append(json.dumps(meta, ensure_ascii=False, sort_keys=True))
        lines.extend(json.dumps(item, ensure_ascii=False, sort_keys=True) for item in nested)
        raw = ("\n".join(lines) + ("\n" if lines else "")).encode("utf-8")
        return raw, "application/x-ndjson", f"{filename_prefix}.jsonl"

    rows = _flatten_cases_to_rows(
        cases,
        default_persona_ref=default_persona_ref,
        dataset_variables=dataset_variables,
    )

    if fmt == "csv":
        buf = io.StringIO()
        writer = csv.DictWriter(buf, fieldnames=list(CANONICAL_COLUMNS), lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow(
                {k: sanitize_spreadsheet_cell(row.get(k, "")) for k in CANONICAL_COLUMNS}
            )
        return buf.getvalue().encode("utf-8"), "text/csv; charset=utf-8", f"{filename_prefix}.csv"

    wb = openpyxl.Workbook()
    ws = wb.active
    assert ws is not None
    ws.title = "test_cases"
    ws.append(list(CANONICAL_COLUMNS))
    for row in rows:
        ws.append([sanitize_spreadsheet_cell(row.get(k, "")) for k in CANONICAL_COLUMNS])
    out = io.BytesIO()
    wb.save(out)
    wb.close()
    return (
        out.getvalue(),
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        f"{filename_prefix}.xlsx",
    )
