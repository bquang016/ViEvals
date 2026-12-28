"""Phase 4.2 Real PG16 + Redis 7 + Real Dramatiq OS Worker Integration & 100/1000 Stress Verifier.

Covers AC08, AC09, AC10, R08, R09, R12:
1. Isolated PG16 fresh migration 0001 -> 0008_phase42_trace_collection (39 tables).
2. Isolated PG16 populated migration 0007 -> 0008_phase42_trace_collection (36/36 legacy tables
   exact row-count & SHA-256 preservation).
3. Real `python -m vieval_worker.main` OS worker process + Redis 7:
   - 100 cases offline/mock trace collection (missing_every_n=20 -> 95 collected + 5 explicit missing)
   - 1,000 cases offline/mock trace collection (missing_every_n=100 -> 990 collected + 10 missing)
   - Reconciles 100% unique matched trace_ids, zero lost/duplicate collected evidence
   - Verifies re-fetch without chatbot replay (TurnAttempt count unchanged, history preserved)
   - $0 / zero live cloud calls, Judge OFF.
"""

from __future__ import annotations

import base64
import concurrent.futures
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import redis
from sqlalchemy import create_engine, func, inspect, select, text

from vieval_backend.db import build_engine, build_session_factory
from vieval_backend.execution_service import (
    create_run_from_preflight,
    reconcile_durable_execution,
    relay_outbox_events,
    run_preflight,
)
from vieval_backend.models import (
    CaseExecution,
    Dataset,
    DatasetVersion,
    Project,
    Run,
    Target,
    TargetVersion,
    TestCase,
    TestTurn,
    TurnAttempt,
    TurnExecution,
    TurnTraceEvidence,
    User,
)
from vieval_backend.security import hash_password
from vieval_backend.trace_service import (
    collect_trace_for_turn,
    commit_offline_trace_import,
    create_trace_connector,
    create_trace_extraction_profile_version,
    get_run_trace_summary,
    preview_offline_trace_import,
    request_trace_refetch_for_turn,
    update_trace_connector,
)
from vieval_core.artifacts import LocalFilesystemArtifactStore
from vieval_core.execution_engine import ExecutionPolicyConfig, canonical_json_hash
from vieval_core.trace_collector import build_default_langfuse_extraction_profile
from vieval_worker.actors import dispatch_outbox_to_dramatiq
from vieval_worker.broker import configure_redis_broker


def _run_alembic(db_url: str, target_rev: str) -> None:
    env = os.environ.copy()
    env["VIEVALS_DATABASE_URL"] = db_url
    subprocess.run(  # noqa: S603
        [sys.executable, "-m", "alembic", "-c", "alembic.ini", "upgrade", target_rev],
        cwd=str(Path(__file__).resolve().parent.parent / "backend"),
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )


def _create_db(admin_url: str, db_name: str) -> None:
    eng = create_engine(admin_url, isolation_level="AUTOCOMMIT")
    try:
        with eng.connect() as conn:
            conn.execute(text(f'DROP DATABASE IF EXISTS "{db_name}" WITH (FORCE)'))
            conn.execute(text(f'CREATE DATABASE "{db_name}"'))
    finally:
        eng.dispose()


def _drop_db(admin_url: str, db_name: str) -> None:
    eng = create_engine(admin_url, isolation_level="AUTOCOMMIT")
    try:
        with eng.connect() as conn:
            conn.execute(text(f'DROP DATABASE IF EXISTS "{db_name}" WITH (FORCE)'))
    finally:
        eng.dispose()


def _snapshot_table_hashes(db_url: str) -> dict[str, tuple[int, str]]:
    eng = create_engine(db_url)
    out: dict[str, tuple[int, str]] = {}
    try:
        insp = inspect(eng)
        tables = sorted(t for t in insp.get_table_names() if t != "alembic_version")
        with eng.connect() as conn:
            for tbl in tables:
                rows = conn.execute(text(f'SELECT * FROM "{tbl}"')).mappings().all()
                canonical = sorted(json.dumps(dict(r), sort_keys=True, default=str) for r in rows)
                digest = hashlib.sha256("\n".join(canonical).encode("utf-8")).hexdigest()
                out[tbl] = (len(rows), digest)
    finally:
        eng.dispose()
    return out


def _seed_stress_dataset(
    sf: Any,
    *,
    num_cases: int,
    missing_every_n: int,
    label: str,
) -> tuple[str, str, str, str, str, str]:
    with sf() as db:
        user = User(
            username=f"stress_{label}_{int(time.time())}",
            email=f"stress_{label}@local.test",
            password_hash=hash_password("StressPass!123"),
        )
        db.add(user)
        db.flush()

        proj = Project(
            name=f"P42 Stress {label}",
            slug=f"p42-stress-{label}-{int(time.time())}",
            owner_id=user.id,
        )
        db.add(proj)
        db.flush()

        tgt = Target(
            project_id=proj.id,
            name=f"Synthetic Target {label}",
            target_type="chatbot",
            adapter_type="rest",
            environment="test",
            created_by=user.id,
        )
        db.add(tgt)
        db.flush()

        t_cfg = {
            "endpoint_url": "http://127.0.0.1:19999/chat",
            "auth_type": "none",
            "input_template": {"_synthetic_target_kind": "generic_synthetic"},
        }
        tv = TargetVersion(
            target_id=tgt.id,
            version_number=1,
            config_json=json.dumps(t_cfg),
            config_hash=canonical_json_hash(t_cfg),
            capabilities_json=json.dumps({}),
            created_by=user.id,
        )
        db.add(tv)
        db.flush()

        ds = Dataset(project_id=proj.id, name=f"Stress Dataset {label}", created_by=user.id)
        db.add(ds)
        db.flush()

        dv = DatasetVersion(
            dataset_id=ds.id,
            version_number=1,
            status="published",
            is_immutable=True,
            content_hash=canonical_json_hash({"label": label, "n": num_cases}),
            created_by=user.id,
        )
        db.add(dv)
        db.flush()

        for i in range(1, num_cases + 1):
            tc = TestCase(
                dataset_version_id=dv.id,
                external_case_key=f"STRESS-{i:04d}",
                title=f"Stress Case {i}",
                lifecycle_status="ready",
                variables_json=json.dumps({"user_id": f"shared-user-{i % 5}"}),
            )
            db.add(tc)
            db.flush()
            db.add(
                TestTurn(
                    test_case_id=tc.id,
                    turn_index=1,
                    input_type="text",
                    input_payload_json=json.dumps({"text": f"Synthetic prompt #{i}"}),
                    expected_behavior=f"Expected turn 1 for case {i}",
                )
            )
        db.commit()

        conn = create_trace_connector(
            db,
            project_id=proj.id,
            user_id=user.id,
            name=f"Mock Langfuse Stress {label}",
            connector_type="langfuse_mock",
            base_url=None,
            secret_ref_id=None,
            config={
                "max_poll_attempts": 1,
                "poll_backoff_sec": 0.05,
                "mock_behavior": {
                    "missing_every_n": missing_every_n,
                    "inject_cross_session_decoy": True,
                },
            },
        )
        prof = create_trace_extraction_profile_version(
            db,
            project_id=proj.id,
            user_id=user.id,
            profile_key=f"stress_profile_{label}",
            name=f"Stress Profile {label}",
            description="Default Langfuse preset for stress test",
            config=build_default_langfuse_extraction_profile().model_dump(mode="json"),
        )
        return user.id, proj.id, tv.id, dv.id, conn.id, prof.id


def _run_stress_batch(
    *,
    sf: Any,
    store: LocalFilesystemArtifactStore,
    num_cases: int,
    missing_every_n: int,
    label: str,
    timeout_sec: float,
) -> dict[str, Any]:
    user_id, proj_id, tv_id, dv_id, conn_id, prof_id = _seed_stress_dataset(
        sf, num_cases=num_cases, missing_every_n=missing_every_n, label=label
    )
    policy = ExecutionPolicyConfig(
        concurrency_limit=20,
        max_safe_retries=0,
        repeats=1,
        max_requests=num_cases + 100,
    )
    t0 = time.perf_counter()
    with sf() as db:
        pre = run_preflight(
            db,
            project_id=proj_id,
            user_id=user_id,
            name=f"P42 Stress Run {num_cases}",
            dataset_version_id=dv_id,
            target_version_id=tv_id,
            run_mode="mock",
            suite_id=None,
            selected_case_ids=None,
            policy=policy,
            trace_connector_id=conn_id,
            trace_extraction_profile_id=prof_id,
        )
        assert pre["can_create"] is True, pre
        run = create_run_from_preflight(
            db,
            project_id=proj_id,
            user_id=user_id,
            name=f"P42 Stress Run {num_cases}",
            dataset_version_id=dv_id,
            target_version_id=tv_id,
            run_mode="mock",
            suite_id=None,
            selected_case_ids=None,
            policy=policy,
            preflight_token=pre["preflight_token"],
            auto_start=True,
            trace_connector_id=conn_id,
            trace_extraction_profile_id=prof_id,
        )
        run_id = run.id
        relay_outbox_events(
            db, dispatch_fn=dispatch_outbox_to_dramatiq, run_id=run_id, batch_size=2000
        )

    deadline = time.perf_counter() + timeout_sec
    summary: dict[str, Any] = {}
    while time.perf_counter() < deadline:
        with sf() as db:
            # Relay any newly committed trace outbox events to Dramatiq
            relay_outbox_events(
                db, dispatch_fn=dispatch_outbox_to_dramatiq, run_id=run_id, batch_size=2000
            )
            summary = get_run_trace_summary(db, run_id=run_id)
        sc = summary["status_counts"]
        terminal_traces = sc["collected"] + sc["partial"] + sc["missing"] + sc["error"]
        if terminal_traces >= num_cases:
            break
        time.sleep(0.3)

    elapsed = round(time.perf_counter() - t0, 3)
    expected_missing = num_cases // missing_every_n
    expected_collected = num_cases - expected_missing
    sc = summary["status_counts"]
    assert sc["collected"] == expected_collected, (
        f"{label}: expected {expected_collected}, got {sc}"
    )
    assert sc["missing"] == expected_missing, f"{label}: expected {expected_missing}, got {sc}"
    assert summary["unique_matched_trace_ids"] == expected_collected, (
        f"{label}: unique trace_ids mismatch: {summary}"
    )

    # Verify zero duplicate current evidence rows
    with sf() as db:
        curr_count = int(
            db.execute(
                select(func.count())
                .select_from(TurnTraceEvidence)
                .where(TurnTraceEvidence.run_id == run_id, TurnTraceEvidence.is_current.is_(True))
            ).scalar_one()
        )
        assert curr_count == num_cases, (
            f"{label}: expected {num_cases} current evidence, got {curr_count}"
        )

    # Verify Re-fetch idempotency & zero chatbot replay at BOTH 100 and 1,000 scales (F05, F-AC05)
    with sf() as db:
        run_obj = db.get(Run, run_id)
        assert run_obj is not None
        first_turn = db.execute(
            select(TurnExecution)
            .where(TurnExecution.run_id == run_id, TurnExecution.trace_status == "collected")
            .limit(1)
        ).scalar_one()
        att_before = int(
            db.execute(
                select(func.count())
                .select_from(TurnAttempt)
                .where(TurnAttempt.turn_execution_id == first_turn.id)
            ).scalar_one()
        )
        rf = request_trace_refetch_for_turn(
            db,
            run=run_obj,
            turn_execution_id=first_turn.id,
            artifact_store=store,
            execute_sync=True,
        )
        att_after = int(
            db.execute(
                select(func.count())
                .select_from(TurnAttempt)
                .where(TurnAttempt.turn_execution_id == first_turn.id)
            ).scalar_one()
        )
        assert rf["chatbot_replayed"] is False
        assert rf["idempotent_noop"] is True
        assert att_before == att_after

    return {
        "cases": num_cases,
        "elapsed_sec": elapsed,
        "collected": sc["collected"],
        "missing": sc["missing"],
        "unique_matched_trace_ids": summary["unique_matched_trace_ids"],
        "zero_lost_or_duplicate": True,
        "refetch_idempotent_no_replay": True,
    }


def _verify_pg16_concurrency_and_redis_loss_recovery(
    *, sf: Any, store: LocalFilesystemArtifactStore, redis_url: str
) -> dict[str, Any]:
    """Verify F-AC02 (PG16 concurrent worker + offline import) & F-AC04 (Redis loss recovery)."""
    user_id, proj_id, tv_id, dv_id, conn_id, prof_id = _seed_stress_dataset(
        sf, num_cases=2, missing_every_n=99, label="fault"
    )
    policy = ExecutionPolicyConfig(concurrency_limit=2, max_safe_retries=0, repeats=1)
    with sf() as db:
        pre = run_preflight(
            db,
            project_id=proj_id,
            user_id=user_id,
            name="P42 Concurrency & Recovery",
            dataset_version_id=dv_id,
            target_version_id=tv_id,
            run_mode="mock",
            suite_id=None,
            selected_case_ids=None,
            policy=policy,
            trace_connector_id=conn_id,
            trace_extraction_profile_id=prof_id,
        )
        run = create_run_from_preflight(
            db,
            project_id=proj_id,
            user_id=user_id,
            name="P42 Concurrency & Recovery",
            dataset_version_id=dv_id,
            target_version_id=tv_id,
            run_mode="mock",
            suite_id=None,
            selected_case_ids=None,
            policy=policy,
            preflight_token=pre["preflight_token"],
            auto_start=True,
            trace_connector_id=conn_id,
            trace_extraction_profile_id=prof_id,
        )
        run_id = run.id
        relay_outbox_events(db, dispatch_fn=dispatch_outbox_to_dramatiq, run_id=run_id)

    # Wait for both turns to finish
    deadline = time.perf_counter() + 30.0
    while time.perf_counter() < deadline:
        with sf() as db:
            relay_outbox_events(db, dispatch_fn=dispatch_outbox_to_dramatiq, run_id=run_id)
            s = get_run_trace_summary(db, run_id=run_id)
            if s["status_counts"]["collected"] >= 2:
                break
        time.sleep(0.2)

    with sf() as db:
        t_rows = db.execute(
            select(TurnExecution, CaseExecution)
            .join(CaseExecution, TurnExecution.case_execution_id == CaseExecution.id)
            .where(TurnExecution.run_id == run_id)
        ).all()
        t1_id = t_rows[0][0].id
        t1_trace_ref = t_rows[0][0].trace_ref_id or "pg16-concurrent-off-1"
        s1 = t_rows[0][1].session_id
        t2_id = t_rows[1][0].id

    # 1. PG16 concurrent worker re-fetch + offline trace import on the exact same turn (F-AC02)
    offline_payload = json.dumps(
        [
            {
                "id": t1_trace_ref,
                "sessionId": s1,
                "turn_index": 1,
                "output": {"response_text": "Concurrent offline trace"},
            }
        ]
    ).encode("utf-8")

    def _run_offline_commit() -> dict[str, Any]:
        with sf() as db:
            r = db.get(Run, run_id)
            assert r is not None
            return commit_offline_trace_import(
                db, run=r, raw_bytes=offline_payload, artifact_store=store
            )

    def _run_worker_collect() -> dict[str, Any]:
        with sf() as db:
            return collect_trace_for_turn(db, turn_execution_id=t1_id, artifact_store=store)

    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(_run_offline_commit)
        f2 = pool.submit(_run_worker_collect)
        res_off = f1.result(timeout=15)
        res_wrk = f2.result(timeout=15)

    with sf() as db:
        curr_cnt = int(
            db.execute(
                select(func.count())
                .select_from(TurnTraceEvidence)
                .where(
                    TurnTraceEvidence.turn_execution_id == t1_id,
                    TurnTraceEvidence.is_current.is_(True),
                )
            ).scalar_one()
        )
        all_attempts = list(
            db.execute(
                select(TurnTraceEvidence.collection_attempt_no)
                .where(TurnTraceEvidence.turn_execution_id == t1_id)
                .order_by(TurnTraceEvidence.collection_attempt_no.asc())
            )
            .scalars()
            .all()
        )
    assert curr_cnt == 1, f"Expected exactly 1 current evidence on PG16, got {curr_cnt}"
    assert all_attempts == list(range(1, len(all_attempts) + 1))

    # 2. Redis FLUSHALL durable bounded polling + frozen override recovery (F-AC04)
    with sf() as db:
        ov_conn = create_trace_connector(
            db,
            project_id=proj_id,
            user_id=user_id,
            name="Delayed Override PG16",
            connector_type="langfuse_mock",
            base_url=None,
            secret_ref_id=None,
            config={"max_poll_attempts": 3, "mock_behavior": {"delay_until_attempt": 2}},
        )
        r = db.get(Run, run_id)
        assert r is not None
        rf = request_trace_refetch_for_turn(
            db,
            run=r,
            turn_execution_id=t2_id,
            artifact_store=store,
            connector_override_id=ov_conn.id,
            execute_sync=False,
        )
        ep = rf["trace_job_epoch"]
        # Execute attempt 1 -> retry_poll, then MUTATE connector in PG AND FLUSHALL Redis!
        r1 = collect_trace_for_turn(
            db, turn_execution_id=t2_id, artifact_store=store, poll_attempt=1, trace_job_epoch=ep
        )
        assert r1["status"] == "retry_poll"
        assert r1["next_poll_attempt"] == 2

        # F03: Mutate TraceConnector in PG after poll 1 (would fail poll 2 if not frozen per epoch!)
        update_trace_connector(
            db,
            project_id=proj_id,
            connector_id=ov_conn.id,
            config={
                "max_poll_attempts": 1,
                "mock_behavior": {"delay_until_attempt": 99},
            },
        )
        att_before_t2 = int(
            db.execute(
                select(func.count())
                .select_from(TurnAttempt)
                .where(TurnAttempt.turn_execution_id == t2_id)
            ).scalar_one()
        )

    rc = redis.Redis.from_url(redis_url)
    try:
        rc.flushall()
    finally:
        rc.close()

    # Reconcile after Redis FLUSHALL and let real Dramatiq worker finish attempt 2 (FROZEN config)!
    with sf() as db:
        reconcile_durable_execution(
            db,
            dispatch_fn=dispatch_outbox_to_dramatiq,
            run_id=run_id,
            stale_queued_after_sec=0.0,
        )
    deadline2 = time.perf_counter() + 25.0
    recovered_status = ""
    while time.perf_counter() < deadline2:
        with sf() as db:
            t2 = db.get(TurnExecution, t2_id)
            assert t2 is not None
            recovered_status = t2.trace_status
            if recovered_status == "collected":
                break
        time.sleep(0.25)
    assert recovered_status == "collected", (
        f"Expected collected after edit + FLUSHALL (frozen epoch), got {recovered_status}"
    )

    # F03: Start a NEW re-fetch epoch -> MUST pick up mutated connector config (missing) & 0 replay
    with sf() as db:
        r = db.get(Run, run_id)
        assert r is not None
        rf_new = request_trace_refetch_for_turn(
            db,
            run=r,
            turn_execution_id=t2_id,
            artifact_store=store,
            connector_override_id=ov_conn.id,
            execute_sync=False,
            dispatch_fn=dispatch_outbox_to_dramatiq,
        )
        assert rf_new["trace_job_epoch"] == ep + 1
    deadline3 = time.perf_counter() + 25.0
    new_epoch_status = ""
    while time.perf_counter() < deadline3:
        with sf() as db:
            t2 = db.get(TurnExecution, t2_id)
            assert t2 is not None
            new_epoch_status = t2.trace_status
            if new_epoch_status == "missing":
                break
        time.sleep(0.25)
    assert new_epoch_status == "missing", (
        f"Expected new epoch to use mutated connector config (missing), got {new_epoch_status}"
    )
    with sf() as db:
        att_after_t2 = int(
            db.execute(
                select(func.count())
                .select_from(TurnAttempt)
                .where(TurnAttempt.turn_execution_id == t2_id)
            ).scalar_one()
        )
        assert att_after_t2 == att_before_t2, "Chatbot target was replayed during trace refetch!"

        # F02 on PG16: verify offline commit rejects trace_id owned by another turn in same run
        t2_ev = db.execute(
            select(TurnTraceEvidence)
            .where(
                TurnTraceEvidence.turn_execution_id == t2_id,
                TurnTraceEvidence.matched_trace_id.is_not(None),
            )
            .limit(1)
        ).scalar_one()
        stolen_payload = json.dumps(
            [
                {
                    "id": t2_ev.matched_trace_id,
                    "turn_execution_id": t1_id,
                    "sessionId": s1,
                    "turn_index": 1,
                    "output": {"response_text": "PG16 cross-turn trace steal attempt"},
                }
            ]
        ).encode("utf-8")
        r = db.get(Run, run_id)
        assert r is not None
        steal_res = commit_offline_trace_import(
            db, run=r, raw_bytes=stolen_payload, artifact_store=store
        )
        assert steal_res["imported_count"] == 0
        assert steal_res["skipped_unmatched"] == 1
        assert steal_res["rejected_records"][0]["reason"] in {
            "contradictory_trace_id",
            "trace_id_owned_by_other_turn",
        }

    return {
        "pg16_concurrent_exact_one_current": True,
        "pg16_concurrent_attempts": all_attempts,
        "concurrent_outcomes": {
            "offline": res_off.get("imported_count"),
            "worker": res_wrk.get("status"),
        },
        "pg16_cross_turn_trace_id_rejected": True,
        "redis_flushall_durable_frozen_epoch_recovered": True,
        "mutable_connector_edit_isolated_from_inflight_epoch": True,
        "new_refetch_epoch_picked_up_mutated_config": True,
        "zero_chatbot_replay": True,
    }


def _verify_pg16_atomic_cross_turn_trace_ownership(
    *, sf: Any, store: LocalFilesystemArtifactStore
) -> dict[str, Any]:
    """Verify H01 (preview/commit parity) & H02 (PG16 synchronized cross-turn ownership race)."""
    user_id, proj_id, tv_id, dv_id, _, prof_id = _seed_stress_dataset(
        sf, num_cases=4, missing_every_n=99, label="h02race"
    )
    with sf() as db:
        http_conn = create_trace_connector(
            db,
            project_id=proj_id,
            user_id=user_id,
            name="H02 Competing Collector PG16",
            connector_type="langfuse_mock",
            base_url="http://127.0.0.1:19992",
            secret_ref_id=None,
            config={"max_poll_attempts": 1, "use_http_mock": True},
        )
        http_conn_id = http_conn.id

    policy = ExecutionPolicyConfig(concurrency_limit=4, max_safe_retries=0, repeats=1)
    with sf() as db:
        pre = run_preflight(
            db,
            project_id=proj_id,
            user_id=user_id,
            name="P42 H01 H02 Atomic Ownership",
            dataset_version_id=dv_id,
            target_version_id=tv_id,
            run_mode="mock",
            suite_id=None,
            selected_case_ids=None,
            policy=policy,
        )
        run = create_run_from_preflight(
            db,
            project_id=proj_id,
            user_id=user_id,
            name="P42 H01 H02 Atomic Ownership",
            dataset_version_id=dv_id,
            target_version_id=tv_id,
            run_mode="mock",
            suite_id=None,
            selected_case_ids=None,
            policy=policy,
            preflight_token=pre["preflight_token"],
            auto_start=True,
        )
        run_id = run.id
        relay_outbox_events(db, dispatch_fn=dispatch_outbox_to_dramatiq, run_id=run_id)

    # Wait for all 4 turns to finish execution (no trace connector configured -> unassigned!)
    deadline = time.perf_counter() + 30.0
    while time.perf_counter() < deadline:
        with sf() as db:
            done_cnt = int(
                db.execute(
                    select(func.count())
                    .select_from(TurnExecution)
                    .where(TurnExecution.run_id == run_id, TurnExecution.status == "succeeded")
                ).scalar_one()
            )
            if done_cnt >= 4:
                break
        time.sleep(0.2)

    with sf() as db:
        t_rows = db.execute(
            select(TurnExecution, CaseExecution)
            .join(CaseExecution, TurnExecution.case_execution_id == CaseExecution.id)
            .where(TurnExecution.run_id == run_id)
            .order_by(CaseExecution.external_case_key.asc())
        ).all()
        assert len(t_rows) == 4
        for t, _ in t_rows:
            t.trace_ref_id = None
        db.commit()
        turns_info = [(t.id, ce.session_id, t.turn_index) for t, ce in t_rows]

    (t0_id, s0, i0), (t1_id, s1, i1), (t2_id, s2, i2), (t3_id, s3, i3) = turns_info

    # 1. H01 on PG16: duplicate unassigned trace_id across distinct turns -> preview & commit agree
    dup_bundle = json.dumps(
        [
            {"id": "pg16-dup-X", "turn_execution_id": t0_id, "sessionId": s0, "turn_index": i0},
            {"id": "pg16-dup-X", "turn_execution_id": t1_id, "sessionId": s1, "turn_index": i1},
        ]
    ).encode("utf-8")
    with sf() as db:
        r = db.get(Run, run_id)
        assert r is not None
        p_dup = preview_offline_trace_import(db, run=r, raw_bytes=dup_bundle)
        c_dup = commit_offline_trace_import(db, run=r, raw_bytes=dup_bundle, artifact_store=store)
    assert p_dup["matched_count"] == 0 and p_dup["ambiguous_count"] == 2
    assert c_dup["imported_count"] == 0 and c_dup["skipped_ambiguous"] == 2

    # 2. H02 Offline vs Offline synchronized PG16 race on two different turns claiming same trace_id
    barrier_off = threading.Barrier(2)
    payload_a = json.dumps(
        [
            {
                "id": "pg16-atomic-race-1",
                "turn_execution_id": t0_id,
                "sessionId": s0,
                "turn_index": i0,
                "output": {"response_text": "tx A"},
            }
        ]
    ).encode("utf-8")
    payload_b = json.dumps(
        [
            {
                "id": "pg16-atomic-race-1",
                "turn_execution_id": t1_id,
                "sessionId": s1,
                "turn_index": i1,
                "output": {"response_text": "tx B"},
            }
        ]
    ).encode("utf-8")

    def _race_offline(payload: bytes) -> dict[str, Any]:
        with sf() as db:
            r = db.get(Run, run_id)
            assert r is not None
            barrier_off.wait(timeout=10)
            return commit_offline_trace_import(db, run=r, raw_bytes=payload, artifact_store=store)

    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        fa = pool.submit(_race_offline, payload_a)
        fb = pool.submit(_race_offline, payload_b)
        ra = fa.result(timeout=15)
        rb = fb.result(timeout=15)

    assert ra["imported_count"] + rb["imported_count"] == 1, f"Expected 1 winner: {ra} vs {rb}"
    assert ra["skipped_unmatched"] + rb["skipped_unmatched"] == 1
    with sf() as db:
        te_owners = list(
            db.execute(
                select(TurnExecution.id).where(
                    TurnExecution.run_id == run_id,
                    TurnExecution.trace_ref_id == "pg16-atomic-race-1",
                )
            )
            .scalars()
            .all()
        )
        ev_owners = list(
            db.execute(
                select(TurnTraceEvidence.turn_execution_id)
                .where(
                    TurnTraceEvidence.run_id == run_id,
                    TurnTraceEvidence.matched_trace_id == "pg16-atomic-race-1",
                )
                .distinct()
            )
            .scalars()
            .all()
        )
    assert len(te_owners) == 1 and len(ev_owners) == 1 and te_owners == ev_owners

    # 3. H02 Offline vs Collector synchronized PG16 race on two different turns claiming same trace
    barrier_mix = threading.Barrier(2)
    payload_c = json.dumps(
        [
            {
                "id": "pg16-atomic-race-2",
                "turn_execution_id": t2_id,
                "sessionId": s2,
                "turn_index": i2,
                "output": {"response_text": "offline C"},
            }
        ]
    ).encode("utf-8")

    def _race_offline_c() -> dict[str, Any]:
        with sf() as db:
            r = db.get(Run, run_id)
            assert r is not None
            barrier_mix.wait(timeout=10)
            return commit_offline_trace_import(db, run=r, raw_bytes=payload_c, artifact_store=store)

    def _race_collector_d() -> dict[str, Any]:
        def _handler(_req: httpx.Request) -> httpx.Response:
            return httpx.Response(
                200,
                json={
                    "data": [
                        {
                            "id": "pg16-atomic-race-2",
                            "sessionId": s3,
                            "metadata": {"turn_index": i3, "attempt_no": 1},
                            "output": {"response_text": "collector D"},
                        }
                    ]
                },
            )

        hc = httpx.Client(transport=httpx.MockTransport(_handler))
        try:
            with sf() as db:
                barrier_mix.wait(timeout=10)
                return collect_trace_for_turn(
                    db,
                    turn_execution_id=t3_id,
                    artifact_store=store,
                    connector_override_id=http_conn_id,
                    profile_override_id=prof_id,
                    allowed_local_origins=["http://127.0.0.1:19992"],
                    http_client=hc,
                )
        finally:
            hc.close()

    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        fc = pool.submit(_race_offline_c)
        fd = pool.submit(_race_collector_d)
        rc_res = fc.result(timeout=15)
        rd_res = fd.result(timeout=15)

    with sf() as db:
        te_owners_2 = list(
            db.execute(
                select(TurnExecution.id).where(
                    TurnExecution.run_id == run_id,
                    TurnExecution.trace_ref_id == "pg16-atomic-race-2",
                )
            )
            .scalars()
            .all()
        )
        ev_owners_2 = list(
            db.execute(
                select(TurnTraceEvidence.turn_execution_id)
                .where(
                    TurnTraceEvidence.run_id == run_id,
                    TurnTraceEvidence.matched_trace_id == "pg16-atomic-race-2",
                )
                .distinct()
            )
            .scalars()
            .all()
        )
        # Verify at most 1 current evidence per turn across all 4 turns
        for tid_check, _, _ in turns_info:
            cc = int(
                db.execute(
                    select(func.count())
                    .select_from(TurnTraceEvidence)
                    .where(
                        TurnTraceEvidence.turn_execution_id == tid_check,
                        TurnTraceEvidence.is_current.is_(True),
                    )
                ).scalar_one()
            )
            assert cc <= 1, f"Turn {tid_check} has {cc} current evidences!"

    assert len(te_owners_2) == 1 and len(ev_owners_2) == 1 and te_owners_2 == ev_owners_2

    return {
        "h01_pg16_preview_commit_parity": True,
        "h02_offline_vs_offline_exact_one_owner": True,
        "h02_offline_vs_offline_winner_turn_id": te_owners[0],
        "h02_offline_vs_offline_outcomes": {
            "tx_a_imported": ra["imported_count"],
            "tx_b_imported": rb["imported_count"],
        },
        "h02_offline_vs_collector_exact_one_owner": True,
        "h02_offline_vs_collector_winner_turn_id": te_owners_2[0],
        "h02_offline_vs_collector_outcomes": {
            "offline_imported": rc_res["imported_count"],
            "collector_status": rd_res["status"],
        },
    }


def main() -> int:
    admin_url = os.environ["VIEVALS_PG_ADMIN_URL"]
    base_url = os.environ["VIEVALS_PG_BASE_URL"]
    redis_url = os.environ["VIEVALS_REDIS_URL"]
    os.environ["VIEVALS_REDIS_URL"] = redis_url

    fresh_db = f"vieval_p42_fresh_{int(time.time())}"
    pop_db = f"vieval_p42_pop_{int(time.time())}"
    fresh_url = f"{base_url}/{fresh_db}"
    pop_url = f"{base_url}/{pop_db}"

    results: dict[str, Any] = {"timestamp_utc": datetime.now(UTC).isoformat(), "live_calls": 0}
    worker_proc: subprocess.Popen[bytes] | None = None

    with tempfile.TemporaryDirectory(prefix="vieval_p42_verify_") as tmp_dir:
        try:
            # 1. Fresh PG16 migration 0001 -> 0008
            _create_db(admin_url, fresh_db)
            _run_alembic(fresh_url, "0008_phase42_trace_collection")
            fresh_tables = _snapshot_table_hashes(fresh_url)
            assert len(fresh_tables) == 39, f"Expected 39 tables, got {len(fresh_tables)}"
            results["pg16_fresh_0001_to_0008"] = {
                "passed": True,
                "table_count": len(fresh_tables),
                "new_tables": [
                    "trace_connectors",
                    "trace_extraction_profiles",
                    "turn_trace_evidences",
                ],
            }

            # 2. Populated PG16 migration 0007 -> 0008
            _create_db(admin_url, pop_db)
            _run_alembic(pop_url, "0007_phase41_execution_engine")
            pop_sf = build_session_factory(build_engine(pop_url))
            with pop_sf() as db:
                u = User(
                    username="legacy_p41",
                    email="legacy@local.test",
                    password_hash=hash_password("LegacyPass!123"),
                )
                db.add(u)
                db.flush()
                db.add(Project(name="Legacy Project", slug="legacy-proj", owner_id=u.id))
                db.commit()
            before_hashes = _snapshot_table_hashes(pop_url)
            assert len(before_hashes) == 36
            _run_alembic(pop_url, "0008_phase42_trace_collection")
            after_hashes = _snapshot_table_hashes(pop_url)
            assert len(after_hashes) == 39
            for tbl, val in before_hashes.items():
                assert after_hashes[tbl] == val, f"Legacy table {tbl} changed during 0007->0008!"
            results["pg16_populated_0007_to_0008"] = {
                "passed": True,
                "legacy_tables_verified": len(before_hashes),
                "exact_sha256_match": True,
            }

            # 3. Start real Dramatiq OS worker process on fresh_url + Redis 7
            os.environ["VIEVALS_DATABASE_URL"] = fresh_url
            os.environ["VIEVALS_ARTIFACT_ROOT"] = tmp_dir
            os.environ["VIEVALS_MASTER_KEY"] = base64.b64encode(b"4" * 32).decode("ascii")
            configure_redis_broker()

            worker_env = os.environ.copy()
            worker_env["VIEVALS_WORKER_PROCESSES"] = "1"
            worker_env["VIEVALS_WORKER_THREADS"] = "8"
            worker_env["VIEVALS_RECONCILE_INTERVAL_SEC"] = "1.0"
            worker_proc = subprocess.Popen(  # noqa: S603
                [sys.executable, "-m", "vieval_worker.main"],
                env=worker_env,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )
            time.sleep(2.5)
            assert worker_proc.poll() is None, "Real Dramatiq worker exited prematurely!"

            sf = build_session_factory(build_engine(fresh_url))
            store = LocalFilesystemArtifactStore(tmp_dir)

            results["pg16_concurrency_and_redis_recovery"] = (
                _verify_pg16_concurrency_and_redis_loss_recovery(
                    sf=sf, store=store, redis_url=redis_url
                )
            )
            results["pg16_atomic_cross_turn_trace_ownership"] = (
                _verify_pg16_atomic_cross_turn_trace_ownership(sf=sf, store=store)
            )
            if "--skip-stress" not in sys.argv:
                results["stress_100_cases"] = _run_stress_batch(
                    sf=sf,
                    store=store,
                    num_cases=100,
                    missing_every_n=20,
                    label="c100",
                    timeout_sec=90.0,
                )
                results["stress_1000_cases"] = _run_stress_batch(
                    sf=sf,
                    store=store,
                    num_cases=1000,
                    missing_every_n=100,
                    label="c1000",
                    timeout_sec=240.0,
                )
            else:
                results["stress_skipped_per_ac04"] = True
            results["worker_pid"] = worker_proc.pid
            results["all_passed"] = True
            print(json.dumps(results, indent=2))
            return 0
        finally:
            if worker_proc is not None and worker_proc.poll() is None:
                worker_proc.terminate()
                try:
                    worker_proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    worker_proc.kill()
            _drop_db(admin_url, fresh_db)
            _drop_db(admin_url, pop_db)


if __name__ == "__main__":
    raise SystemExit(main())
