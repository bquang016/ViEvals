"""Unit tests for Phase 6 Core Blind Human Review, Sampling, Metrics & Split Isolation."""

from __future__ import annotations

from vieval_core.human_review import (
    CalibrationItemRef,
    ReviewObservation,
    SampleCandidate,
    compute_calibration_metrics,
    compute_prompt_fingerprint,
    compute_split_calibration_report,
    generate_review_sample,
    validate_calibration_heldout_split,
)


def test_sampling_reproducible_stratified_and_priority_separated() -> None:
    candidates = [
        SampleCandidate(
            "ce-1", "FG-01", "conv-1", stratum_key="ordering", is_critical=False, ai_verdict="PASS"
        ),
        SampleCandidate(
            "ce-2", "FG-02", "conv-2", stratum_key="ordering", is_critical=False, ai_verdict="PASS"
        ),
        SampleCandidate(
            "ce-3", "FG-03", "conv-3", stratum_key="guardrail", is_critical=True, ai_verdict="FAIL"
        ),
        SampleCandidate(
            "ce-4", "FG-04", "conv-4", stratum_key="guardrail", is_critical=False, ai_verdict="PASS"
        ),
        SampleCandidate(
            "ce-5", "FG-05", "conv-5", stratum_key="faq", is_critical=False, ai_verdict="FAIL"
        ),
        SampleCandidate(
            "ce-6", "FG-06", "conv-6", stratum_key="faq", is_critical=False, ai_verdict="PASS"
        ),
    ]
    m1 = generate_review_sample(
        candidates,
        target_size=3,
        seed="seed-42",
        strategy="random_stratified",
        include_priority_critical_fail=True,
    )
    m2 = generate_review_sample(
        list(reversed(candidates)),
        target_size=3,
        seed="seed-42",
        strategy="random_stratified",
        include_priority_critical_fail=True,
    )
    assert m1.config_hash == m2.config_hash
    assert m1.random_stratified_ids == m2.random_stratified_ids
    assert m1.priority_ids == m2.priority_ids
    assert len(m1.random_stratified_ids) == 3
    # Stratified across 3 categories -> 1 per stratum
    assert m1.strata_breakdown == {"faq": 1, "guardrail": 1, "ordering": 1}
    # Priority IDs never overlap random_stratified_ids
    assert set(m1.random_stratified_ids).isdisjoint(set(m1.priority_ids))
    # Any critical/FAIL not in random_stratified_ids is in priority_ids
    for cand in candidates:
        if cand.case_execution_id not in m1.random_stratified_ids and (
            cand.is_critical or cand.ai_verdict == "FAIL"
        ):
            assert cand.case_execution_id in m1.priority_ids


def test_metrics_confusion_matrix_zero_denominator_and_split_report() -> None:
    # Zero denominator safety
    empty_metrics = compute_calibration_metrics([])
    assert empty_metrics.comparable_cases == 0
    assert empty_metrics.agreement_rate is None
    assert empty_metrics.false_pass_rate is None
    assert empty_metrics.coverage_rate is None

    # Mixed observations: random_stratified vs priority_critical_fail
    obs = [
        # random_stratified: 2 TP, 1 FP (False Pass), 1 TN, 1 excluded, 1 unknown, 1 pending
        ReviewObservation("ce-1", "random_stratified", "PASS", "PASS", "completed", "submitted"),
        ReviewObservation("ce-2", "random_stratified", "PASS", "PASS", "completed", "submitted"),
        ReviewObservation("ce-3", "random_stratified", "FAIL", "PASS", "completed", "submitted"),
        ReviewObservation("ce-4", "random_stratified", "FAIL", "FAIL", "completed", "submitted"),
        ReviewObservation("ce-5", "random_stratified", "EXCLUDED", "PASS", "completed", "excluded"),
        ReviewObservation(
            "ce-6", "random_stratified", "UNKNOWN", "NOT_EVALUATED", "completed", "submitted"
        ),
        ReviewObservation("ce-7", "random_stratified", None, "PASS", "completed", "pending"),
        # priority_critical_fail: 1 TN (excluded from random_stratified OJT rate!)
        ReviewObservation(
            "ce-8", "priority_critical_fail", "FAIL", "FAIL", "completed", "submitted"
        ),
    ]
    report = compute_split_calibration_report(obs, total_pool_cases=40)
    rs = report.random_stratified
    assert rs.total_pool_cases == 40
    assert rs.sampled_cases == 7
    assert rs.reviewed_cases == 6
    assert rs.unreviewed_cases == 1
    assert rs.excluded_cases == 1
    assert rs.unknown_cases == 1
    assert rs.comparable_cases == 4
    assert rs.agreement_count == 3
    assert rs.agreement_rate == 0.75
    assert rs.false_pass_count == 1
    assert rs.false_pass_rate == 0.25
    assert rs.false_pass_among_human_fail_denominator == 2
    assert rs.false_pass_among_human_fail_rate == 0.5
    assert rs.confusion_matrix.tp_pass_pass == 2
    assert rs.confusion_matrix.fp_false_pass == 1
    assert rs.confusion_matrix.fn_false_fail == 0
    assert rs.confusion_matrix.tn_fail_fail == 1

    # Priority sample is separated
    assert report.priority_critical_fail.comparable_cases == 1
    assert report.priority_critical_fail.agreement_rate == 1.0

    # OJT gate is pending because comparable_cases (4) < 20
    assert report.ojt_gate.status == "pending"

    # IA601-03: Repeated case_key/conversation_key does NOT inflate OJT gate to 20
    repeated_obs = [
        ReviewObservation(
            f"c-{i}",
            "random_stratified",
            "PASS",
            "PASS",
            "completed",
            "submitted",
            case_key="DUP-CASE",
            conversation_key="DUP-CONV",
        )
        for i in range(25)
    ]
    rep_report = compute_split_calibration_report(repeated_obs)
    assert rep_report.ojt_gate.observed_comparable_cases == 1
    assert rep_report.ojt_gate.status == "pending"

    # With 20 unique comparable cases >= 80% agreement -> pass
    twenty_obs = [
        ReviewObservation(
            f"c-{i}",
            "random_stratified",
            "PASS",
            "PASS",
            "completed",
            "submitted",
            case_key=f"CASE-{i}",
            conversation_key=f"CONV-{i}",
        )
        for i in range(18)
    ] + [
        ReviewObservation(
            "c-18",
            "random_stratified",
            "FAIL",
            "PASS",
            "completed",
            "submitted",
            case_key="CASE-18",
            conversation_key="CONV-18",
        ),
        ReviewObservation(
            "c-19",
            "random_stratified",
            "FAIL",
            "FAIL",
            "completed",
            "submitted",
            case_key="CASE-19",
            conversation_key="CONV-19",
        ),
    ]
    pass_report = compute_split_calibration_report(twenty_obs)
    assert pass_report.ojt_gate.status == "pass"
    assert pass_report.ojt_gate.observed_agreement_rate == 0.95
    assert pass_report.ojt_gate.false_pass_count == 1


def test_calibration_heldout_split_anti_leakage() -> None:
    fp1 = compute_prompt_fingerprint("  Cho toi dat   com tam  ")
    fp2 = compute_prompt_fingerprint("Cho toi dat com tam")
    assert fp1 == fp2

    cal = [CalibrationItemRef("C-01", "conv-1", fp1)]
    held_clean = [
        CalibrationItemRef("H-01", "conv-2", compute_prompt_fingerprint("Gia pho bao nhieu"))
    ]
    ok = validate_calibration_heldout_split(
        cal, held_clean, calibration_evaluator_hash="h1", heldout_evaluator_hash="h1"
    )
    assert ok.valid is True
    assert ok.errors == []

    held_leaky = [CalibrationItemRef("C-01", "conv-2", fp2)]
    bad = validate_calibration_heldout_split(
        cal, held_leaky, calibration_evaluator_hash="h1", heldout_evaluator_hash="h2"
    )
    assert bad.valid is False
    assert bad.overlapping_case_keys == ["C-01"]
    assert bad.overlapping_fingerprints == [fp1]
    assert any("FROZEN_EVALUATOR_MISMATCH" in e for e in bad.errors)
