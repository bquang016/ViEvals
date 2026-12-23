"""Deterministic safe variable resolution, canonical hashing, and suite filter DSL (P3.07, P3.11).

Zero FastAPI/Starlette dependency. Never uses eval/exec on untrusted input.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Mapping, Sequence
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

_PLACEHOLDER_PATTERN = re.compile(r"\{\{\s*([a-zA-Z_][a-zA-Z0-9_.-]*)\s*\}\}")
_EXACT_PLACEHOLDER_PATTERN = re.compile(r"^\{\{\s*([a-zA-Z_][a-zA-Z0-9_.-]*)\s*\}\}$")
_MAX_RESOLUTION_DEPTH = 8


def json_semantic_equal(left: Any, right: Any) -> bool:
    """Type-aware JSON semantic equality (distinguishes bool vs int/float recursively).

    Ignores object key ordering while preventing Python's `True == 1` / `False == 0` coercion.
    """
    if left is None or right is None:
        return left is right
    if isinstance(left, bool) or isinstance(right, bool):
        return type(left) is type(right) and left is right
    if isinstance(left, (int, float)) and isinstance(right, (int, float)):
        return left == right
    if type(left) is not type(right):
        return False
    if isinstance(left, dict):
        if len(left) != len(right) or left.keys() != right.keys():
            return False
        return all(json_semantic_equal(left[k], right[k]) for k in left)
    if isinstance(left, list):
        if len(left) != len(right):
            return False
        return all(json_semantic_equal(a, b) for a, b in zip(left, right, strict=True))
    return bool(left == right)


class VariableResolutionResult(BaseModel):
    """Result of deterministic placeholder resolution preview for text/JSON inputs."""

    model_config = ConfigDict(extra="forbid")

    resolved_payload: Any
    missing_variables: list[str] = Field(default_factory=list)
    type_errors: list[str] = Field(default_factory=list)
    cycle_errors: list[str] = Field(default_factory=list)
    used_variables: dict[str, Any] = Field(default_factory=dict)

    @property
    def is_valid(self) -> bool:
        return not (self.missing_variables or self.type_errors or self.cycle_errors)


def build_variable_context(
    *,
    dataset_variables: Mapping[str, Any] | None = None,
    case_variables: Mapping[str, Any] | None = None,
    persona_attributes: Mapping[str, Any] | None = None,
    fixture_context: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Build deterministic variable lookup map with explicit precedence.

    Precedence for flat keys (highest -> lowest):
    1. case_variables
    2. dataset_variables
    3. persona_attributes
    4. fixture_context

    Namespaced keys are always available via:
    - case.<key>
    - dataset.<key>
    - persona.<key>
    - fixture.<key>
    """
    ctx: dict[str, Any] = {}
    sources: list[tuple[str, Mapping[str, Any] | None]] = [
        ("fixture", fixture_context),
        ("persona", persona_attributes),
        ("dataset", dataset_variables),
        ("case", case_variables),
    ]
    for ns, mapping in sources:
        if not mapping:
            continue
        for key, value in mapping.items():
            if not isinstance(key, str) or not key:
                continue
            ctx[key] = value
            ctx[f"{ns}.{key}"] = value
    return ctx


def _lookup_key(context: Mapping[str, Any], key: str) -> tuple[bool, Any]:
    if key in context:
        return True, context[key]
    parts = key.split(".")
    if len(parts) > 1:
        # Support nested dict traversal for persona.profile.tier or fixture.env.region
        head_two = f"{parts[0]}.{parts[1]}"
        if head_two in context:
            cur: Any = context[head_two]
            for part in parts[2:]:
                if isinstance(cur, Mapping) and part in cur:
                    cur = cur[part]
                else:
                    return False, None
            return True, cur
        if parts[0] in context:
            cur = context[parts[0]]
            for part in parts[1:]:
                if isinstance(cur, Mapping) and part in cur:
                    cur = cur[part]
                else:
                    return False, None
            return True, cur
    return False, None


def _resolve_string(
    raw: str,
    context: Mapping[str, Any],
    *,
    visiting: frozenset[str],
    depth: int,
    missing: set[str],
    type_errors: list[str],
    cycle_errors: list[str],
    used: dict[str, Any],
) -> Any:
    if depth > _MAX_RESOLUTION_DEPTH:
        cycle_errors.append(
            f"Maximum placeholder resolution depth ({_MAX_RESOLUTION_DEPTH}) exceeded."
        )
        return raw

    exact_match = _EXACT_PLACEHOLDER_PATTERN.match(raw)
    if exact_match:
        var_name = exact_match.group(1)
        if var_name in visiting:
            cycle_errors.append(f"Cyclic variable reference detected for '{var_name}'.")
            return raw
        found, val = _lookup_key(context, var_name)
        if not found:
            missing.add(var_name)
            return raw
        used[var_name] = val
        if isinstance(val, str) and _PLACEHOLDER_PATTERN.search(val):
            return _resolve_string(
                val,
                context,
                visiting=visiting | {var_name},
                depth=depth + 1,
                missing=missing,
                type_errors=type_errors,
                cycle_errors=cycle_errors,
                used=used,
            )
        return val

    def _replace(match: re.Match[str]) -> str:
        var_name = match.group(1)
        if var_name in visiting:
            cycle_errors.append(f"Cyclic variable reference detected for '{var_name}'.")
            return match.group(0)
        found, val = _lookup_key(context, var_name)
        if not found:
            missing.add(var_name)
            return match.group(0)
        used[var_name] = val
        if isinstance(val, str):
            if _PLACEHOLDER_PATTERN.search(val):
                nested = _resolve_string(
                    val,
                    context,
                    visiting=visiting | {var_name},
                    depth=depth + 1,
                    missing=missing,
                    type_errors=type_errors,
                    cycle_errors=cycle_errors,
                    used=used,
                )
                return str(nested)
            return val
        if isinstance(val, (int, float, bool)) or val is None:
            return "" if val is None else str(val)
        type_errors.append(
            f"Variable '{var_name}' has non-scalar type '{type(val).__name__}' "
            "and cannot be embedded inline."
        )
        return match.group(0)

    return _PLACEHOLDER_PATTERN.sub(_replace, raw)


def _resolve_value(
    value: Any,
    context: Mapping[str, Any],
    *,
    visiting: frozenset[str],
    depth: int,
    missing: set[str],
    type_errors: list[str],
    cycle_errors: list[str],
    used: dict[str, Any],
) -> Any:
    if isinstance(value, str):
        return _resolve_string(
            value,
            context,
            visiting=visiting,
            depth=depth,
            missing=missing,
            type_errors=type_errors,
            cycle_errors=cycle_errors,
            used=used,
        )
    if isinstance(value, list):
        return [
            _resolve_value(
                item,
                context,
                visiting=visiting,
                depth=depth,
                missing=missing,
                type_errors=type_errors,
                cycle_errors=cycle_errors,
                used=used,
            )
            for item in value
        ]
    if isinstance(value, dict):
        return {
            str(k): _resolve_value(
                v,
                context,
                visiting=visiting,
                depth=depth,
                missing=missing,
                type_errors=type_errors,
                cycle_errors=cycle_errors,
                used=used,
            )
            for k, v in value.items()
        }
    return value


def resolve_placeholders(
    payload: Any,
    *,
    dataset_variables: Mapping[str, Any] | None = None,
    case_variables: Mapping[str, Any] | None = None,
    persona_attributes: Mapping[str, Any] | None = None,
    fixture_context: Mapping[str, Any] | None = None,
    expected_types: Mapping[str, str] | None = None,
) -> VariableResolutionResult:
    """Deterministically resolve `{{variable}}` placeholders in text or JSON without eval."""
    context = build_variable_context(
        dataset_variables=dataset_variables,
        case_variables=case_variables,
        persona_attributes=persona_attributes,
        fixture_context=fixture_context,
    )
    missing: set[str] = set()
    type_errors: list[str] = []
    cycle_errors: list[str] = []
    used: dict[str, Any] = {}

    if expected_types:
        type_map: dict[str, type[Any] | tuple[type[Any], ...]] = {
            "string": str,
            "str": str,
            "int": int,
            "integer": int,
            "number": (int, float),
            "float": (int, float),
            "bool": bool,
            "boolean": bool,
            "object": dict,
            "dict": dict,
            "array": list,
            "list": list,
        }
        for var_name, expected in expected_types.items():
            found, val = _lookup_key(context, var_name)
            if not found:
                continue
            py_type = type_map.get(expected.lower())
            if py_type is None:
                continue
            # In Python bool is a subclass of int; prevent bool passing as int/number.
            if expected.lower() in {"int", "integer", "number", "float"} and isinstance(val, bool):
                type_errors.append(f"Variable '{var_name}' expected {expected}, got bool.")
            elif not isinstance(val, py_type):
                type_errors.append(
                    f"Variable '{var_name}' expected {expected}, got {type(val).__name__}."
                )

    resolved = _resolve_value(
        payload,
        context,
        visiting=frozenset(),
        depth=0,
        missing=missing,
        type_errors=type_errors,
        cycle_errors=cycle_errors,
        used=used,
    )

    return VariableResolutionResult(
        resolved_payload=resolved,
        missing_variables=sorted(missing),
        type_errors=type_errors,
        cycle_errors=cycle_errors,
        used_variables=used,
    )


def _normalize_turn_payload(input_type: str, input_payload: Any) -> Any:
    if input_type == "text":
        if isinstance(input_payload, Mapping) and "text" in input_payload:
            text_val = str(input_payload["text"])
        elif isinstance(input_payload, str):
            text_val = input_payload
        else:
            text_val = json.dumps(input_payload, sort_keys=True, ensure_ascii=False)
        normalized = text_val.replace("\r\n", "\n").replace("\r", "\n").strip()
        return {"text": normalized}
    return input_payload


def compute_case_input_fingerprint(turns: Sequence[Mapping[str, Any]]) -> str:
    """Compute canonical SHA-256 of ordered normalized turns for exact duplicates (DT14)."""
    ordered = sorted(turns, key=lambda item: int(item.get("turn_index", 0)))
    canonical_turns = [
        {
            "turn_index": int(item.get("turn_index", 0)),
            "input_type": str(item.get("input_type", "text")).strip().lower(),
            "input_payload": _normalize_turn_payload(
                str(item.get("input_type", "text")).strip().lower(),
                item.get("input_payload"),
            ),
        }
        for item in ordered
    ]
    serialized = json.dumps(
        canonical_turns,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


def compute_dataset_content_hash(
    cases_payload: Sequence[Mapping[str, Any]],
    *,
    dataset_variables: Mapping[str, Any] | None = None,
    frozen_refs: Mapping[str, Any] | None = None,
    default_persona_id: str | None = None,
) -> str:
    """Compute canonical SHA-256 hash for an immutable DatasetVersion snapshot (DT06, R04)."""
    canonical: dict[str, Any] = {
        "dataset_variables": dict(dataset_variables or {}),
        "frozen_refs": dict(frozen_refs or {}),
        "cases": sorted(
            [dict(c) for c in cases_payload],
            key=lambda c: (str(c.get("external_case_key", "")), str(c.get("id", ""))),
        ),
    }
    if default_persona_id is not None:
        canonical["default_persona_id"] = default_persona_id
    serialized = json.dumps(
        canonical,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


# --- Safe Typed Suite Filter DSL (P3.10-11, P3-AC14) ---

AllowedFilterField = Literal[
    "lifecycle_status",
    "business_domain",
    "title",
    "external_case_key",
    "persona_id",
    "fixture_id",
    "turn_count",
    "has_multi_turn",
    "rule_version_id",
]
AllowedFilterOp = Literal["eq", "neq", "in", "not_in", "contains", "gte", "lte"]


class SuiteFilterRule(BaseModel):
    model_config = ConfigDict(extra="forbid")

    field: AllowedFilterField
    op: AllowedFilterOp
    value: Any


class SuiteFilterQuery(BaseModel):
    model_config = ConfigDict(extra="forbid")

    match_mode: Literal["all", "any"] = "all"
    rules: list[SuiteFilterRule] = Field(default_factory=list, max_length=25)
    explicit_case_ids: list[str] = Field(default_factory=list, max_length=5000)


def _eval_rule(case_record: Mapping[str, Any], rule: SuiteFilterRule) -> bool:
    field_val = case_record.get(rule.field)
    if rule.field == "rule_version_id":
        rule_ids = case_record.get("rule_version_ids") or []
        if rule.op == "eq":
            return rule.value in rule_ids
        if rule.op == "neq":
            return rule.value not in rule_ids
        if rule.op == "in" and isinstance(rule.value, list):
            return any(rid in rule.value for rid in rule_ids)
        if rule.op == "not_in" and isinstance(rule.value, list):
            return all(rid not in rule.value for rid in rule_ids)
        return False

    if rule.op == "eq":
        return field_val == rule.value
    if rule.op == "neq":
        return field_val != rule.value
    if rule.op == "in":
        return isinstance(rule.value, list) and field_val in rule.value
    if rule.op == "not_in":
        return isinstance(rule.value, list) and field_val not in rule.value
    if rule.op == "contains":
        if field_val is None or rule.value is None:
            return False
        return str(rule.value).lower() in str(field_val).lower()
    if rule.op == "gte":
        return (
            isinstance(field_val, (int, float))
            and isinstance(rule.value, (int, float))
            and field_val >= rule.value
        )
    if rule.op == "lte":
        return (
            isinstance(field_val, (int, float))
            and isinstance(rule.value, (int, float))
            and field_val <= rule.value
        )
    return False


def evaluate_suite_filter(
    cases: Sequence[Mapping[str, Any]],
    query: SuiteFilterQuery,
) -> list[dict[str, Any]]:
    """Deterministically evaluate a safe typed suite filter against case records."""
    explicit_set = set(query.explicit_case_ids)
    matched: list[dict[str, Any]] = []
    for case_rec in cases:
        case_id = str(case_rec.get("id", ""))
        if explicit_set and case_id in explicit_set:
            matched.append(dict(case_rec))
            continue
        if not query.rules:
            if not explicit_set:
                matched.append(dict(case_rec))
            continue
        results = [_eval_rule(case_rec, rule) for rule in query.rules]
        is_match = all(results) if query.match_mode == "all" else any(results)
        if is_match:
            matched.append(dict(case_rec))
    return matched
