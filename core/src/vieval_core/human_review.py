"""Phase 6 Blind Human Review, Sampling, Calibration Metrics & Split Isolation (HV01-HV06).

Pure Python module with zero FastAPI/Starlette/SQLAlchemy dependencies.
"""

from __future__ import annotations

import hashlib
import json
import random
from dataclasses import asdict, dataclass, field
from typing import Any, Literal

SAMPLING_VERSION = "p6-sampler-v1"
CANONICAL_OJT_MIN_COMPARABLE = 20
CANONICAL_OJT_TARGET_AGREEMENT = 0.80

HumanVerdict = Literal["PASS", "FAIL", "UNKNOWN", "EXCLUDED"]
SampleKind = Literal["random_stratified", "priority_critical_fail"]
SamplingStrategy = Literal["random", "random_stratified", "full"]

VALID_HUMAN_VERDICTS: frozenset[str] = frozenset({"PASS", "FAIL", "UNKNOWN", "EXCLUDED"})
COMPARABLE_VERDICTS: frozenset[str] = frozenset({"PASS", "FAIL"})


@dataclass(frozen=True)
class SampleCandidate:
    """Immutable candidate record from a Run + Evaluation snapshot."""

    case_execution_id: str
    case_key: str
    conversation_key: str
    stratum_key: str = "general"
    is_critical: bool = False
    ai_verdict: str | None = None
    execution_status: str = "completed"


@dataclass(frozen=True)
class SelectedSampleItem:
    """Selected item in a review queue with explicit sample kind & stratum."""

    case_execution_id: str
    case_key: str
    conversation_key: str
    stratum_key: str
    sample_kind: SampleKind
    selection_order: int


@dataclass(frozen=True)
class SamplingManifest:
    """Reproducible, versioned sampling manifest (HV03)."""

    sampling_version: str
    strategy: SamplingStrategy
    seed: str
    config_hash: str
    pool_count: int
    target_size: int
    random_stratified_ids: list[str]
    priority_ids: list[str]
    strata_breakdown: dict[str, int]
    selected_items: list[SelectedSampleItem]

    def to_dict(self) -> dict[str, Any]:
        return {
            "sampling_version": self.sampling_version,
            "strategy": self.strategy,
            "seed": self.seed,
            "config_hash": self.config_hash,
            "pool_count": self.pool_count,
            "target_size": self.target_size,
            "random_stratified_ids": list(self.random_stratified_ids),
            "priority_ids": list(self.priority_ids),
            "strata_breakdown": dict(self.strata_breakdown),
            "selected_items": [asdict(item) for item in self.selected_items],
        }


def _build_deterministic_rng(
    seed: str, strategy: str, target_size: int
) -> tuple[random.Random, str]:
    payload = json.dumps(
        {
            "sampling_version": SAMPLING_VERSION,
            "seed": str(seed),
            "strategy": strategy,
            "target_size": target_size,
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    config_hash = hashlib.sha256(payload.encode("utf-8")).hexdigest()
    seed_int = int(config_hash[:16], 16)
    return random.Random(seed_int), config_hash  # noqa: S311


def generate_review_sample(
    candidates: list[SampleCandidate],
    *,
    target_size: int,
    seed: str,
    strategy: SamplingStrategy = "random_stratified",
    include_priority_critical_fail: bool = True,
    max_priority_size: int | None = None,
) -> SamplingManifest:
    """Generate a reproducible random/stratified sample and separate priority critical/FAIL sample.

    Priority items are strictly tagged `priority_critical_fail` and tracked separately in
    `priority_ids` so they never distort random/stratified calibration metrics.
    """
    if target_size < 0:
        raise ValueError("target_size must be >= 0")

    ordered = sorted(
        candidates,
        key=lambda c: (c.case_key, c.conversation_key, c.case_execution_id),
    )
    rng, config_hash = _build_deterministic_rng(seed, strategy, target_size)

    if strategy == "full" or target_size >= len(ordered):
        primary_selected = list(ordered)
    elif target_size == 0 or not ordered:
        primary_selected = []
    elif strategy == "random":
        shuffled = list(ordered)
        rng.shuffle(shuffled)
        primary_selected = shuffled[:target_size]
    else:
        # Stratified proportional sampling with largest-remainder allocation
        by_stratum: dict[str, list[SampleCandidate]] = {}
        for item in ordered:
            key = (item.stratum_key or "general").strip() or "general"
            by_stratum.setdefault(key, []).append(item)

        total_pool = len(ordered)
        quotas: dict[str, int] = {}
        remainders: list[tuple[float, str]] = []
        allocated = 0
        for stratum in sorted(by_stratum.keys()):
            group = by_stratum[stratum]
            exact = (len(group) * target_size) / total_pool
            base = min(len(group), int(exact))
            quotas[stratum] = base
            allocated += base
            remainders.append((exact - base, stratum))

        # Sort remainders deterministically (largest remainder first, then stratum name)
        remainders.sort(key=lambda pair: (-pair[0], pair[1]))
        remaining = target_size - allocated
        idx = 0
        while remaining > 0 and remainders:
            _, stratum = remainders[idx % len(remainders)]
            if quotas[stratum] < len(by_stratum[stratum]):
                quotas[stratum] += 1
                remaining -= 1
            idx += 1
            if idx > len(remainders) * 2 and remaining > 0:
                break

        primary_selected = []
        for stratum in sorted(by_stratum.keys()):
            group = list(by_stratum[stratum])
            rng.shuffle(group)
            primary_selected.extend(group[: quotas[stratum]])

    primary_ids = {c.case_execution_id for c in primary_selected}

    priority_selected: list[SampleCandidate] = []
    if include_priority_critical_fail:
        priority_pool = [
            c
            for c in ordered
            if c.case_execution_id not in primary_ids
            and (c.is_critical or (c.ai_verdict or "").upper() == "FAIL")
        ]
        if max_priority_size is not None and max_priority_size >= 0:
            priority_pool = priority_pool[:max_priority_size]
        priority_selected = priority_pool

    selected_items: list[SelectedSampleItem] = []
    strata_breakdown: dict[str, int] = {}
    tagged_pool: list[tuple[SampleCandidate, SampleKind]] = []
    for cand in primary_selected:
        stratum = (cand.stratum_key or "general").strip() or "general"
        strata_breakdown[stratum] = strata_breakdown.get(stratum, 0) + 1
        tagged_pool.append((cand, "random_stratified"))

    for cand in priority_selected:
        tagged_pool.append((cand, "priority_critical_fail"))

    # IA601-01: Reproducibly mix presentation order so priority items are not clustered at the end
    rng.shuffle(tagged_pool)
    for order_no, (cand, kind) in enumerate(tagged_pool, start=1):
        stratum = (cand.stratum_key or "general").strip() or "general"
        selected_items.append(
            SelectedSampleItem(
                case_execution_id=cand.case_execution_id,
                case_key=cand.case_key,
                conversation_key=cand.conversation_key,
                stratum_key=stratum,
                sample_kind=kind,
                selection_order=order_no,
            )
        )

    return SamplingManifest(
        sampling_version=SAMPLING_VERSION,
        strategy=strategy,
        seed=str(seed),
        config_hash=config_hash,
        pool_count=len(ordered),
        target_size=target_size,
        random_stratified_ids=[c.case_execution_id for c in primary_selected],
        priority_ids=[c.case_execution_id for c in priority_selected],
        strata_breakdown=strata_breakdown,
        selected_items=selected_items,
    )


@dataclass(frozen=True)
class ReviewObservation:
    """Single item observation combining blind/QC human verdict and frozen AI verdict."""

    case_execution_id: str
    sample_kind: SampleKind
    human_verdict: str | None
    ai_verdict: str | None
    execution_status: str = "completed"
    review_status: str = "pending"
    case_key: str = ""
    conversation_key: str = ""


@dataclass(frozen=True)
class ConfusionMatrix:
    tp_pass_pass: int
    fp_false_pass: int
    fn_false_fail: int
    tn_fail_fail: int


@dataclass(frozen=True)
class CalibrationMetrics:
    """Agreement, confusion matrix, false pass/fail with explicit denominators & coverage (HV04)."""

    total_pool_cases: int
    sampled_cases: int
    reviewed_cases: int
    unreviewed_cases: int
    excluded_cases: int
    unknown_cases: int
    comparable_cases: int
    agreement_count: int
    agreement_rate: float | None
    false_pass_count: int
    false_pass_rate: float | None
    false_pass_among_human_fail_denominator: int
    false_pass_among_human_fail_rate: float | None
    false_fail_count: int
    false_fail_rate: float | None
    coverage_rate: float | None
    comparable_coverage_rate: float | None
    confusion_matrix: ConfusionMatrix


def compute_calibration_metrics(
    observations: list[ReviewObservation],
    *,
    total_pool_cases: int | None = None,
) -> CalibrationMetrics:
    """Compute exact calibration metrics with zero-denominator safety."""
    sampled_cases = len(observations)
    pool = total_pool_cases if total_pool_cases is not None else sampled_cases

    reviewed_cases = 0
    unreviewed_cases = 0
    excluded_cases = 0
    unknown_cases = 0

    tp = 0
    fp = 0
    fn = 0
    tn = 0

    for obs in observations:
        hv = (obs.human_verdict or "").upper().strip()
        av = (obs.ai_verdict or "").upper().strip()

        if not hv or obs.review_status == "pending":
            unreviewed_cases += 1
            continue

        if hv == "EXCLUDED" or obs.review_status == "excluded":
            excluded_cases += 1
            reviewed_cases += 1
            continue

        reviewed_cases += 1
        if hv not in COMPARABLE_VERDICTS or av not in COMPARABLE_VERDICTS:
            unknown_cases += 1
            continue

        if hv == "PASS" and av == "PASS":
            tp += 1
        elif hv == "FAIL" and av == "PASS":
            fp += 1
        elif hv == "PASS" and av == "FAIL":
            fn += 1
        elif hv == "FAIL" and av == "FAIL":
            tn += 1

    comparable_cases = tp + fp + fn + tn
    agreement_count = tp + tn
    human_fail_total = fp + tn

    agreement_rate = (agreement_count / comparable_cases) if comparable_cases > 0 else None
    false_pass_rate = (fp / comparable_cases) if comparable_cases > 0 else None
    false_pass_among_human_fail_rate = (fp / human_fail_total) if human_fail_total > 0 else None
    false_fail_rate = (fn / comparable_cases) if comparable_cases > 0 else None
    coverage_rate = (reviewed_cases / sampled_cases) if sampled_cases > 0 else None
    comparable_coverage_rate = (comparable_cases / sampled_cases) if sampled_cases > 0 else None

    return CalibrationMetrics(
        total_pool_cases=pool,
        sampled_cases=sampled_cases,
        reviewed_cases=reviewed_cases,
        unreviewed_cases=unreviewed_cases,
        excluded_cases=excluded_cases,
        unknown_cases=unknown_cases,
        comparable_cases=comparable_cases,
        agreement_count=agreement_count,
        agreement_rate=agreement_rate,
        false_pass_count=fp,
        false_pass_rate=false_pass_rate,
        false_pass_among_human_fail_denominator=human_fail_total,
        false_pass_among_human_fail_rate=false_pass_among_human_fail_rate,
        false_fail_count=fn,
        false_fail_rate=false_fail_rate,
        coverage_rate=coverage_rate,
        comparable_coverage_rate=comparable_coverage_rate,
        confusion_matrix=ConfusionMatrix(
            tp_pass_pass=tp,
            fp_false_pass=fp,
            fn_false_fail=fn,
            tn_fail_fail=tn,
        ),
    )


@dataclass(frozen=True)
class OjtGateSummary:
    status: Literal["pending", "pass", "fail"]
    target_agreement: float
    min_comparable_cases: int
    observed_comparable_cases: int
    observed_agreement_rate: float | None
    false_pass_count: int
    sample_size_limit_note: str
    technical_vs_business_note: str


@dataclass(frozen=True)
class SplitCalibrationReport:
    """Separates random/stratified metrics from priority critical/FAIL metrics (HV03-06)."""

    random_stratified: CalibrationMetrics
    priority_critical_fail: CalibrationMetrics
    overall: CalibrationMetrics
    ojt_gate: OjtGateSummary


def compute_split_calibration_report(
    observations: list[ReviewObservation],
    *,
    total_pool_cases: int | None = None,
) -> SplitCalibrationReport:
    """Compute metrics separately for random/stratified and priority critical/FAIL samples.

    Official OJT gate uses canonical thresholds (min 20 unique comparable cases, >= 80% agreement)
    and deduplicates repeats of the same case/conversation (IA601-03).
    """
    rs_obs = [o for o in observations if o.sample_kind == "random_stratified"]
    pr_obs = [o for o in observations if o.sample_kind == "priority_critical_fail"]

    rs_metrics = compute_calibration_metrics(rs_obs, total_pool_cases=total_pool_cases)
    pr_metrics = compute_calibration_metrics(pr_obs, total_pool_cases=len(pr_obs))
    all_metrics = compute_calibration_metrics(observations, total_pool_cases=total_pool_cases)

    # IA601-03: Deduplicate same case/conversation repeats for official OJT gate
    seen_identities: set[str] = set()
    deduped_rs: list[ReviewObservation] = []
    for o in rs_obs:
        ident = (o.conversation_key or o.case_key or o.case_execution_id).strip()
        if ident in seen_identities:
            continue
        seen_identities.add(ident)
        deduped_rs.append(o)
    ojt_metrics = compute_calibration_metrics(deduped_rs, total_pool_cases=total_pool_cases)

    ojt_min_comparable = CANONICAL_OJT_MIN_COMPARABLE
    ojt_target_agreement = CANONICAL_OJT_TARGET_AGREEMENT

    if ojt_metrics.comparable_cases < ojt_min_comparable or ojt_metrics.agreement_rate is None:
        gate_status: Literal["pending", "pass", "fail"] = "pending"
    elif ojt_metrics.agreement_rate >= ojt_target_agreement:
        gate_status = "pass"
    else:
        gate_status = "fail"

    return SplitCalibrationReport(
        random_stratified=rs_metrics,
        priority_critical_fail=pr_metrics,
        overall=all_metrics,
        ojt_gate=OjtGateSummary(
            status=gate_status,
            target_agreement=ojt_target_agreement,
            min_comparable_cases=ojt_min_comparable,
            observed_comparable_cases=ojt_metrics.comparable_cases,
            observed_agreement_rate=ojt_metrics.agreement_rate,
            false_pass_count=ojt_metrics.false_pass_count,
            sample_size_limit_note=(
                f"OJT threshold (>= {int(ojt_target_agreement * 100)}% agreement on "
                f"~{ojt_min_comparable} independent blind-reviewed cases) indicates calibration "
                "readiness on the sampled subset, not a full-dataset guarantee (HV06/RES10)."
            ),
            technical_vs_business_note=(
                "Technical execution status (HTTP 200 / completed) is distinct from business "
                "PASS verdict; only comparable PASS/FAIL human vs AI verdicts enter the "
                "agreement denominator."
            ),
        ),
    )


@dataclass(frozen=True)
class CalibrationItemRef:
    case_key: str
    conversation_key: str
    prompt_fingerprint: str | None = None


@dataclass(frozen=True)
class SplitValidationResult:
    valid: bool
    errors: list[str] = field(default_factory=list)
    overlapping_case_keys: list[str] = field(default_factory=list)
    overlapping_conversation_keys: list[str] = field(default_factory=list)
    overlapping_fingerprints: list[str] = field(default_factory=list)


def compute_prompt_fingerprint(text: str) -> str:
    normalized = " ".join((text or "").lower().split())
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def validate_calibration_heldout_split(
    calibration_items: list[CalibrationItemRef],
    heldout_items: list[CalibrationItemRef],
    *,
    calibration_evaluator_hash: str | None = None,
    heldout_evaluator_hash: str | None = None,
) -> SplitValidationResult:
    """Enforce zero overlap / leakage between calibration and held-out sets (HV05, RES10)."""
    errors: list[str] = []

    cal_cases = {item.case_key for item in calibration_items if item.case_key}
    held_cases = {item.case_key for item in heldout_items if item.case_key}
    overlap_cases = sorted(cal_cases & held_cases)
    if overlap_cases:
        errors.append(f"LEAKAGE_OVERLAP_CASE_KEYS: {len(overlap_cases)} overlapping case(s)")

    cal_convs = {item.conversation_key for item in calibration_items if item.conversation_key}
    held_convs = {item.conversation_key for item in heldout_items if item.conversation_key}
    overlap_convs = sorted(cal_convs & held_convs)
    if overlap_convs:
        errors.append(
            f"LEAKAGE_OVERLAP_CONVERSATION_KEYS: {len(overlap_convs)} overlapping conversation(s)"
        )

    cal_fps = {item.prompt_fingerprint for item in calibration_items if item.prompt_fingerprint}
    held_fps = {item.prompt_fingerprint for item in heldout_items if item.prompt_fingerprint}
    overlap_fps = sorted(cal_fps & held_fps)
    if overlap_fps:
        errors.append(
            f"LEAKAGE_OVERLAP_PROMPT_FINGERPRINTS: {len(overlap_fps)} identical prompt(s)"
        )

    if (
        calibration_evaluator_hash
        and heldout_evaluator_hash
        and calibration_evaluator_hash != heldout_evaluator_hash
    ):
        errors.append("FROZEN_EVALUATOR_MISMATCH: calibration and held-out evaluator hashes differ")

    return SplitValidationResult(
        valid=len(errors) == 0,
        errors=errors,
        overlapping_case_keys=overlap_cases,
        overlapping_conversation_keys=overlap_convs,
        overlapping_fingerprints=overlap_fps,
    )
