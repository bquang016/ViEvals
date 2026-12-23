"""Framework-agnostic dataset export engine supporting XLSX, CSV, JSON, and JSONL (P3.06, DT03).

Ensures lossless round-trip across all 4 formats and neutralizes spreadsheet formula injection.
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


def sanitize_spreadsheet_cell(value: Any) -> Any:
    """Neutralize CSV/XLSX formula injection while keeping numeric literals intact."""
    if value is None or isinstance(value, (int, float, bool)):
        return value
    text = str(value)
    if not text:
        return ""
    if text[0] in _FORMULA_TRIGGERS and not _NUMERIC_RE.match(text):
        return f"'{text}"
    return text


def _flatten_cases_to_rows(cases: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for case in cases:
        turns = sorted(case.get("turns") or [], key=lambda t: int(t.get("turn_index", 1)))
        if not turns:
            continue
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
            rule_codes = (
                turn.get("rule_codes") or (case.get("rule_codes") if idx == 0 else []) or []
            )

            rows.append(
                {
                    "external_case_key": str(case.get("external_case_key", "")),
                    "title": str(case.get("title", "")),
                    "lifecycle_status": str(case.get("lifecycle_status", "draft")),
                    "business_domain": str(case.get("business_domain", "")),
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
                    "rule_codes": ",".join(str(r) for r in rule_codes) if rule_codes else "",
                }
            )
    return rows


def _canonical_nested_cases(cases: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    exported: list[dict[str, Any]] = []
    for case in cases:
        turns = sorted(case.get("turns") or [], key=lambda t: int(t.get("turn_index", 1)))
        exported.append(
            {
                "external_case_key": str(case.get("external_case_key", "")),
                "title": str(case.get("title", "")),
                "lifecycle_status": str(case.get("lifecycle_status", "draft")),
                "business_domain": str(case.get("business_domain", "")),
                "variables": dict(case.get("variables") or {}),
                "case_expected": dict(case.get("case_expected") or {}),
                "rule_codes": [str(r) for r in (case.get("rule_codes") or [])],
                "turns": [
                    {
                        "turn_index": int(t.get("turn_index", 1)),
                        "input_type": str(t.get("input_type", "text")),
                        "input_payload": dict(t.get("input_payload") or {}),
                        "expected_behavior": str(t.get("expected_behavior", "")),
                        "expected_output": t.get("expected_output"),
                        "structured_assertions": list(t.get("structured_assertions") or []),
                        "preconditions": dict(t.get("preconditions") or {}),
                        "rule_codes": [str(r) for r in (t.get("rule_codes") or [])],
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
) -> tuple[bytes, str, str]:
    """Export cases to (raw_bytes, content_type, filename) in xlsx/csv/json/jsonl."""
    if fmt == "json":
        payload = {"cases": _canonical_nested_cases(cases)}
        raw = json.dumps(payload, indent=2, ensure_ascii=False, sort_keys=True).encode("utf-8")
        return raw, "application/json", f"{filename_prefix}.json"

    if fmt == "jsonl":
        nested = _canonical_nested_cases(cases)
        lines = [json.dumps(item, ensure_ascii=False, sort_keys=True) for item in nested]
        raw = ("\n".join(lines) + ("\n" if lines else "")).encode("utf-8")
        return raw, "application/x-ndjson", f"{filename_prefix}.jsonl"

    rows = _flatten_cases_to_rows(cases)

    if fmt == "csv":
        buf = io.StringIO()
        writer = csv.DictWriter(buf, fieldnames=list(CANONICAL_COLUMNS), lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow(
                {k: sanitize_spreadsheet_cell(row.get(k, "")) for k in CANONICAL_COLUMNS}
            )
        return buf.getvalue().encode("utf-8"), "text/csv; charset=utf-8", f"{filename_prefix}.csv"

    # xlsx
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
