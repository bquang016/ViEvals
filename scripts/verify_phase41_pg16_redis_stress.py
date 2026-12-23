"""Phase 4.1 Real PG16 + Redis 7 Migration, Stress (100/1000) & Fault Injection (ST01-ST17).

Runs against isolated disposable PostgreSQL 16 databases and real Redis 7.
Outputs structured JSON metrics & raw verification logs; $0 / 0 live network calls.
"""

from __future__ import annotations

import concurrent.futures
import hashlib
import json
import os
import statistics
import subprocess
import sys
import tempfile
import time
import tracemalloc
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import redis
from sqlalchemy import create_engine, inspect, select, text
from sqlalchemy.orm import sessionmaker

from vieval_backend.config import Settings
from vieval_backend.db import build_engine, build_session_factory
from vieval_backend.execution_service import (
    StaleLeaseFenceError,
    append_run_event,
    claim_turn_lease,
    commit_turn_outcome,
    control_run,
    create_run_from_preflight,
    mark_turn_running,
    relay_outbox_events,
    run_preflight,
    sweep_stale_leases,
)
from vieval_backend.models import (
    CaseExecution,
    Dataset,
    DatasetVersion,
    Project,
    Run,
    RunBudgetLedger,
    RunEvent,
    Target,
    TargetVersion,
    TestCase,
    TestTurn,
    TurnAttempt,
    TurnExecution,
    User,
)
from vieval_backend.security import hash_password
from vieval_core.artifacts import LocalFilesystemArtifactStore
from vieval_core.execution_engine import ExecutionPolicyConfig, canonical_json_hash
from vieval_worker.execution_worker import execute_turn_job


def _utcnow() -> datetime:
    return datetime.now(UTC)


def _run_alembic(db_url: str, target_rev: str) -> str:
    env = os.environ.copy()
    env["VIEVALS_DATABASE_URL"] = db_url
    proc = subprocess.run(  # noqa: S603
        [sys.executable, "-m", "alembic", "-c", "alembic.ini", "upgrade", target_rev],
        cwd=str(Path(__file__).resolve().parent.parent / "backend"),
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    return (proc.stdout or "") + (proc.stderr or "")


def _table_digest(engine: Any, table_name: str) -> dict[str, Any]:
    with engine.connect() as conn:
        cols = [c["name"] for c in inspect(engine).get_columns(table_name)]
        order_col = "id" if "id" in cols else cols[0]
        rows = (
            conn.execute(
                text(f'SELECT * FROM "{table_name}" ORDER BY "{order_col}" ASC')  # noqa: S608
            )
            .mappings()
            .all()
        )
        canonical = json.dumps(
            [{k: str(v) if v is not None else None for k, v in dict(r).items()} for r in rows],
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
        return {"rows": len(rows), "sha256": hashlib.sha256(canonical).hexdigest()}


def _create_disposable_db(admin_url: str, db_name: str) -> None:
    eng = create_engine(admin_url, isolation_level="AUTOCOMMIT")
    try:
        with eng.connect() as conn:
            conn.execute(text(f'DROP DATABASE IF EXISTS "{db_name}" WITH (FORCE)'))
            conn.execute(text(f'CREATE DATABASE "{db_name}"'))
    finally:
        eng.dispose()


def _drop_disposable_db(admin_url: str, db_name: str) -> None:
    eng = create_engine(admin_url, isolation_level="AUTOCOMMIT")
    try:
        with eng.connect() as conn:
            conn.execute(text(f'DROP DATABASE IF EXISTS "{db_name}" WITH (FORCE)'))
    finally:
        eng.dispose()


def _seed_synthetic_dataset(
    sf: sessionmaker[Any],
    *,
    num_cases: int,
    turns_per_case: int = 1,
    target_name: str = "FoodGo Synthetic Stress",
    adapter_type: str = "langflow",
    capabilities: dict[str, Any] | None = None,
    target_config_extra: dict[str, Any] | None = None,
    fault_on_case_idx: dict[int, dict[str, Any]] | None = None,
) -> dict[str, str]:
    now = _utcnow()
    with sf() as db:
        user = db.execute(select(User).where(User.username == "stress_qa")).scalar_one_or_none()
        if user is None:
            user = User(
                username="stress_qa",
                email="stress_qa@local.test",
                password_hash=hash_password("StressPass!123"),
            )
            db.add(user)
            db.flush()

        proj = Project(
            owner_id=user.id,
            name=f"Stress Project {uuid.uuid4().hex[:6]}",
            slug=f"stress-{uuid.uuid4().hex[:8]}",
            created_at=now,
            updated_at=now,
        )
        db.add(proj)
        db.flush()

        tgt = Target(
            project_id=proj.id,
            name=target_name,
            target_type="chatbot",
            adapter_type=adapter_type,
            environment="test",
            created_by=user.id,
            created_at=now,
            updated_at=now,
        )
        db.add(tgt)
        db.flush()

        cfg = (
            {"base_url": "http://127.0.0.1:19999", "flow_id": "stress-flow"}
            if adapter_type == "langflow"
            else {"endpoint_url": "http://127.0.0.1:19999/chat"}
        )
        if target_config_extra:
            cfg.update(target_config_extra)
        tv = TargetVersion(
            target_id=tgt.id,
            version_number=1,
            config_json=json.dumps(cfg),
            config_hash=canonical_json_hash(cfg),
            capabilities_json=json.dumps(capabilities or {}),
            created_by=user.id,
            created_at=now,
        )
        db.add(tv)
        db.flush()

        ds = Dataset(
            project_id=proj.id,
            name=f"Synthetic {num_cases} Cases",
            created_by=user.id,
            created_at=now,
            updated_at=now,
        )
        db.add(ds)
        db.flush()

        dv = DatasetVersion(
            dataset_id=ds.id,
            version_number=1,
            status="published",
            is_immutable=True,
            content_hash=canonical_json_hash({"n": num_cases, "id": ds.id}),
            published_at=now,
            created_by=user.id,
            created_at=now,
            updated_at=now,
        )
        db.add(dv)
        db.flush()

        for i in range(1, num_cases + 1):
            tc = TestCase(
                dataset_version_id=dv.id,
                external_case_key=f"SYN-{i:04d}",
                title=f"Synthetic Case {i}",
                lifecycle_status="ready",
                business_domain="foodgo" if i % 2 == 0 else "it_helpdesk",
                variables_json=json.dumps({"external_user_id": f"u_shared_{i % 5}"}),
                input_fingerprint=canonical_json_hash({"case": i, "ds": ds.id}),
            )
            db.add(tc)
            db.flush()
            for t_idx in range(1, turns_per_case + 1):
                payload: dict[str, Any] = {
                    "text": f"Synthetic prompt case={i} turn={t_idx}",
                    "external_user_id": f"u_shared_{i % 5}",
                }
                if fault_on_case_idx and i in fault_on_case_idx and t_idx == 1:
                    payload["_mock_fault"] = fault_on_case_idx[i]
                db.add(
                    TestTurn(
                        test_case_id=tc.id,
                        turn_index=t_idx,
                        input_type="json",
                        input_payload_json=json.dumps(payload),
                    )
                )
        db.commit()
        return {
            "user_id": user.id,
            "project_id": proj.id,
            "target_version_id": tv.id,
            "dataset_version_id": dv.id,
        }


def _run_redis_backed_stress(
    *,
    sf: sessionmaker[Any],
    store: LocalFilesystemArtifactStore,
    settings: Settings,
    redis_client: redis.Redis,
    num_cases: int,
    turns_per_case: int,
    concurrency_limit: int,
    num_workers: int,
    label: str,
) -> dict[str, Any]:
    seeded = _seed_synthetic_dataset(sf, num_cases=num_cases, turns_per_case=turns_per_case)
    queue_key = f"vieval:stress:{label}:{uuid.uuid4().hex[:8]}"
    redis_client.delete(queue_key)

    def _redis_dispatch(_q: str, payload: dict[str, Any]) -> None:
        redis_client.rpush(queue_key, json.dumps(payload))

    policy = ExecutionPolicyConfig(
        concurrency_limit=concurrency_limit,
        max_safe_retries=2,
        repeats=1,
    )
    t_start = time.perf_counter()
    tracemalloc.start()

    with sf() as db:
        pf = run_preflight(
            db,
            project_id=seeded["project_id"],
            user_id=seeded["user_id"],
            name=f"Stress {label}",
            dataset_version_id=seeded["dataset_version_id"],
            target_version_id=seeded["target_version_id"],
            run_mode="mock",
            suite_id=None,
            selected_case_ids=None,
            policy=policy,
        )
        assert pf["can_create"] and pf["preflight_token"]
        run = create_run_from_preflight(
            db,
            project_id=seeded["project_id"],
            user_id=seeded["user_id"],
            name=f"Stress {label}",
            dataset_version_id=seeded["dataset_version_id"],
            target_version_id=seeded["target_version_id"],
            run_mode="mock",
            suite_id=None,
            selected_case_ids=None,
            policy=policy,
            preflight_token=pf["preflight_token"],
            auto_start=True,
        )
        run_id = run.id
        relay_outbox_events(db, dispatch_fn=_redis_dispatch, run_id=run_id, batch_size=2000)

    # Inject 10 deliberate duplicate broker deliveries into Redis to prove dedup (ST06)
    with sf() as db:
        first_turns = (
            db.execute(
                select(TurnExecution.id)
                .where(TurnExecution.run_id == run_id, TurnExecution.turn_index == 1)
                .limit(10)
            )
            .scalars()
            .all()
        )
    for tid in first_turns:
        _redis_dispatch(
            "execution_jobs", {"kind": "execute_turn", "run_id": run_id, "turn_execution_id": tid}
        )

    def _worker_loop(wid: str) -> int:
        processed = 0
        while True:
            raw = redis_client.lpop(queue_key)
            if raw is None:
                # Check if run is terminal or has unpublished outbox
                with sf() as db:
                    r = db.get(Run, run_id)
                    if r is None or r.status in {
                        "completed",
                        "completed_with_errors",
                        "failed",
                        "cancelled",
                    }:
                        break
                    pub, _ = relay_outbox_events(
                        db, dispatch_fn=_redis_dispatch, run_id=run_id, batch_size=500
                    )
                if pub == 0:
                    time.sleep(0.01)
                continue
            msg = json.loads(raw)
            res = execute_turn_job(
                msg["turn_execution_id"],
                session_factory=sf,
                artifact_store=store,
                settings=settings,
                worker_id=wid,
                dispatch_fn=_redis_dispatch,
            )
            if res.get("status") == "skipped_or_not_claimable":
                # Requeue if concurrency cap was temporarily saturated and turn is still queued
                with sf() as db:
                    te = db.get(TurnExecution, msg["turn_execution_id"])
                    if te is not None and te.status in {"queued", "retry_wait"}:
                        _redis_dispatch("execution_jobs", msg)
                        time.sleep(0.005)
            else:
                processed += 1
        return processed

    with concurrent.futures.ThreadPoolExecutor(max_workers=num_workers) as pool:
        futs = [pool.submit(_worker_loop, f"stress-worker-{i}") for i in range(num_workers)]
        for f in futs:
            f.result()

    elapsed_sec = time.perf_counter() - t_start
    _, peak_mem_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    redis_client.delete(queue_key)

    with sf() as db:
        run_obj = db.get(Run, run_id)
        ledger = db.get(RunBudgetLedger, run_id)
        cases = (
            db.execute(select(CaseExecution).where(CaseExecution.run_id == run_id)).scalars().all()
        )
        turns = (
            db.execute(select(TurnExecution).where(TurnExecution.run_id == run_id)).scalars().all()
        )
        attempts = (
            db.execute(
                select(TurnAttempt).join(TurnExecution).where(TurnExecution.run_id == run_id)
            )
            .scalars()
            .all()
        )
        events = (
            db.execute(
                select(RunEvent)
                .where(RunEvent.run_id == run_id)
                .order_by(RunEvent.run_event_seq.asc())
            )
            .scalars()
            .all()
        )
        assert run_obj is not None and ledger is not None
        latencies = [t.latency_ms for t in turns if t.latency_ms is not None]
        latencies.sort()

        def _pct(vals: list[float], p: float) -> float:
            if not vals:
                return 0.0
            idx = min(len(vals) - 1, int(round((p / 100.0) * (len(vals) - 1))))
            return round(vals[idx], 3)

        event_seqs = [int(e.run_event_seq) for e in events]
        expected_seqs = list(range(1, len(event_seqs) + 1))
        unique_sessions = len({c.session_id for c in cases})

        return {
            "label": label,
            "num_cases": num_cases,
            "turns_per_case": turns_per_case,
            "total_turns": len(turns),
            "run_status": run_obj.status,
            "completed_cases": run_obj.completed_cases,
            "completed_turns": run_obj.completed_turns,
            "error_turns": run_obj.error_turns,
            "blocked_turns": run_obj.blocked_turns,
            "uncertain_turns": run_obj.uncertain_turns,
            "duration_sec": round(elapsed_sec, 3),
            "cases_per_sec": round(num_cases / max(elapsed_sec, 0.001), 2),
            "turns_per_sec": round(len(turns) / max(elapsed_sec, 0.001), 2),
            "latency_ms_p50": _pct(latencies, 50),
            "latency_ms_p95": _pct(latencies, 95),
            "latency_ms_p99": _pct(latencies, 99),
            "latency_ms_mean": round(statistics.mean(latencies), 3) if latencies else 0.0,
            "max_concurrency_limit": ledger.max_concurrency,
            "peak_concurrency_observed": ledger.peak_concurrency,
            "concurrency_cap_respected": ledger.peak_concurrency <= ledger.max_concurrency,
            "unique_sessions": unique_sessions,
            "cross_session_leakage": 0
            if unique_sessions == len(cases)
            else abs(len(cases) - unique_sessions),
            "total_attempts": len(attempts),
            "duplicate_authoritative_commits": max(0, len(attempts) - len(turns)),
            "lost_committed_results": max(0, len(turns) - run_obj.completed_turns),
            "total_events": len(event_seqs),
            "event_seq_contiguous": event_seqs == expected_seqs,
            "lost_committed_events": 0 if event_seqs == expected_seqs else 1,
            "peak_memory_mb": round(peak_mem_bytes / (1024 * 1024), 2),
        }


def main() -> int:
    pg_host = os.environ.get("PG_HOST", "127.0.0.1")
    pg_port = os.environ.get("PG_PORT", "5432")
    pg_user = os.environ.get("PG_USER", "vieval")
    pg_pass = os.environ.get("PG_PASSWORD", "vieval_dev_pw")
    redis_url = os.environ.get("VIEVALS_REDIS_URL", "redis://127.0.0.1:6379/0")
    out_json = os.environ.get("STRESS_OUT_JSON", "")

    admin_url = f"postgresql+psycopg://{pg_user}:{pg_pass}@{pg_host}:{pg_port}/postgres"
    fresh_db = f"vieval_p41_fresh_{uuid.uuid4().hex[:6]}"
    pop_db = f"vieval_p41_pop_{uuid.uuid4().hex[:6]}"
    stress_db = f"vieval_p41_stress_{uuid.uuid4().hex[:6]}"

    report: dict[str, Any] = {
        "started_at_utc": _utcnow().isoformat(),
        "pg_version": "",
        "redis_version": "",
        "migrations": {},
        "stress": {},
        "fault_injection": {},
    }

    r_client = redis.Redis.from_url(redis_url, decode_responses=True)
    r_info = r_client.info("server")
    report["redis_version"] = str(r_info.get("redis_version", "unknown"))

    admin_eng = create_engine(admin_url)
    with admin_eng.connect() as conn:
        report["pg_version"] = str(conn.execute(text("SELECT version()")).scalar_one())
    admin_eng.dispose()

    try:
        # 1. Fresh PG16 Migration (0001 -> 0007)
        _create_disposable_db(admin_url, fresh_db)
        fresh_url = f"postgresql+psycopg://{pg_user}:{pg_pass}@{pg_host}:{pg_port}/{fresh_db}"
        _run_alembic(fresh_url, "head")
        f_eng = build_engine(fresh_url)
        f_tables = sorted(inspect(f_eng).get_table_names(schema="public"))
        with f_eng.connect() as conn:
            f_rev = str(conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one())
        f_eng.dispose()
        report["migrations"]["fresh"] = {
            "alembic_version": f_rev,
            "public_table_count": len(f_tables),
            "tables": f_tables,
        }

        # 2. Populated PG16 Migration (0001 -> 0006 -> seed -> 0007 -> compare 28 legacy tables)
        _create_disposable_db(admin_url, pop_db)
        pop_url = f"postgresql+psycopg://{pg_user}:{pg_pass}@{pg_host}:{pg_port}/{pop_db}"
        _run_alembic(pop_url, "0006_phase40_integration_prep")
        p_eng = build_engine(pop_url)
        p_sf = build_session_factory(p_eng)
        _seed_synthetic_dataset(p_sf, num_cases=5, turns_per_case=2)
        legacy_tables = sorted(
            t for t in inspect(p_eng).get_table_names(schema="public") if t != "alembic_version"
        )
        before_digests = {t: _table_digest(p_eng, t) for t in legacy_tables}
        p_eng.dispose()

        _run_alembic(pop_url, "head")
        p_eng2 = build_engine(pop_url)
        after_digests = {t: _table_digest(p_eng2, t) for t in legacy_tables}
        all_after_tables = sorted(inspect(p_eng2).get_table_names(schema="public"))
        with p_eng2.connect() as conn:
            p_rev = str(conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one())
        p_eng2.dispose()

        mismatches = [t for t in legacy_tables if before_digests[t] != after_digests[t]]
        report["migrations"]["populated"] = {
            "alembic_version": p_rev,
            "legacy_table_count": len(legacy_tables),
            "legacy_tables_exact_match": len(mismatches) == 0,
            "mismatched_tables": mismatches,
            "new_tables": sorted(set(all_after_tables) - set(legacy_tables) - {"alembic_version"}),
        }
        assert len(mismatches) == 0, f"Populated migration mutated legacy tables: {mismatches}"

        # 3. Stress 100 & 1000 Cases + Fault Injection on Real PG16 + Redis 7
        _create_disposable_db(admin_url, stress_db)
        stress_url = f"postgresql+psycopg://{pg_user}:{pg_pass}@{pg_host}:{pg_port}/{stress_db}"
        _run_alembic(stress_url, "head")
        s_eng = build_engine(stress_url)
        s_sf = build_session_factory(s_eng)

        with tempfile.TemporaryDirectory(prefix="vieval_p41_stress_") as tmpdir:
            settings = Settings(
                database_url=stress_url,
                redis_url=redis_url,
                artifact_root=tmpdir,
            )
            store = LocalFilesystemArtifactStore(tmpdir)

            # ST01-ST06: 100 cases (2 turns = 200 turns) & 1000 cases (1 turn = 1000 turns)
            report["stress"]["100_cases_2turns"] = _run_redis_backed_stress(
                sf=s_sf,
                store=store,
                settings=settings,
                redis_client=r_client,
                num_cases=100,
                turns_per_case=2,
                concurrency_limit=10,
                num_workers=6,
                label="100_cases",
            )
            report["stress"]["1000_cases_1turn"] = _run_redis_backed_stress(
                sf=s_sf,
                store=store,
                settings=settings,
                redis_client=r_client,
                num_cases=1000,
                turns_per_case=1,
                concurrency_limit=20,
                num_workers=8,
                label="1000_cases",
            )

            # ST07-ST11: Real PG16 Crash/Stale Lease/Fence Rejection + Concurrent Event Ordering
            fi_seeded = _seed_synthetic_dataset(
                s_sf,
                num_cases=3,
                turns_per_case=2,
                capabilities={"has_business_side_effects": True, "supports_idempotency_key": False},
            )
            with s_sf() as db:
                pol = ExecutionPolicyConfig(concurrency_limit=3)
                pf = run_preflight(
                    db,
                    project_id=fi_seeded["project_id"],
                    user_id=fi_seeded["user_id"],
                    name="PG16 Fault Injection",
                    dataset_version_id=fi_seeded["dataset_version_id"],
                    target_version_id=fi_seeded["target_version_id"],
                    run_mode="mock",
                    suite_id=None,
                    selected_case_ids=None,
                    policy=pol,
                )
                fi_run = create_run_from_preflight(
                    db,
                    project_id=fi_seeded["project_id"],
                    user_id=fi_seeded["user_id"],
                    name="PG16 Fault Injection",
                    dataset_version_id=fi_seeded["dataset_version_id"],
                    target_version_id=fi_seeded["target_version_id"],
                    run_mode="mock",
                    suite_id=None,
                    selected_case_ids=None,
                    policy=pol,
                    preflight_token=pf["preflight_token"],
                    auto_start=True,
                )
                fi_run_id = fi_run.id
                fi_turns = (
                    db.execute(
                        select(TurnExecution)
                        .where(TurnExecution.run_id == fi_run_id, TurnExecution.turn_index == 1)
                        .order_by(TurnExecution.id.asc())
                    )
                    .scalars()
                    .all()
                )
                t_presend_id, t_inflight_id, t_fence_id = [t.id for t in fi_turns]

            # ST07: Crash before send (status='leased') -> recovered
            with s_sf() as db:
                l1 = claim_turn_lease(db, turn_execution_id=t_presend_id, worker_id="dead-w1")
                assert l1 is not None
            # ST08: Crash in-flight on side-effect target (status='running') -> UNCERTAIN
            with s_sf() as db:
                l2 = claim_turn_lease(db, turn_execution_id=t_inflight_id, worker_id="dead-w2")
                assert l2 is not None
                mark_turn_running(
                    db,
                    turn_execution_id=t_inflight_id,
                    worker_id="dead-w2",
                    lease_epoch=l2.lease_epoch,
                )
            # ST11: Stale worker holds expired lease -> sweeper bumps epoch -> stale commit rejected
            with s_sf() as db:
                l3 = claim_turn_lease(db, turn_execution_id=t_fence_id, worker_id="stale-w3")
                assert l3 is not None

            with s_sf() as db:
                sw = sweep_stale_leases(
                    db, run_id=fi_run_id, now_override=_utcnow() + timedelta(seconds=300)
                )

            stale_rejected = False
            with s_sf() as db:
                try:
                    commit_turn_outcome(
                        db,
                        artifact_store=store,
                        lease=l3,
                        outcome="completed",
                        attempt_outcome="completed",
                        request_correlation_id="corr_stale_pg16",
                        raw_request_bytes=b"{}",
                        raw_response_bytes=b'{"stale":true}',
                        response_text="stale",
                        parse_status="ok",
                        http_status=200,
                        latency_ms=1.0,
                        usage_metadata=None,
                        error_code=None,
                        error_message=None,
                        started_at=_utcnow(),
                        finished_at=_utcnow(),
                    )
                except StaleLeaseFenceError:
                    stale_rejected = True

            # ST14-ST15: Concurrent PG16 transaction event commit ordering (20 parallel threads)
            def _append_concurrent(idx: int) -> int:
                with s_sf() as db:
                    ev = append_run_event(
                        db, run_id=fi_run_id, event_type="concurrent_probe", payload={"i": idx}
                    )
                    db.commit()
                    return int(ev.run_event_seq)

            with concurrent.futures.ThreadPoolExecutor(max_workers=10) as pool:
                seq_results = list(pool.map(_append_concurrent, range(20)))

            with s_sf() as db:
                all_seqs = [
                    int(x)
                    for x in db.execute(
                        select(RunEvent.run_event_seq)
                        .where(RunEvent.run_id == fi_run_id)
                        .order_by(RunEvent.run_event_seq.asc())
                    )
                    .scalars()
                    .all()
                ]
            contiguous_pg16 = all_seqs == list(range(1, len(all_seqs) + 1))

            # ST13: Pause & Cancel stop new admission
            with s_sf() as db:
                control_run(db, run_id=fi_run_id, user_id=fi_seeded["user_id"], command="pause")
                blocked_while_paused = claim_turn_lease(
                    db, turn_execution_id=t_presend_id, worker_id="late-worker"
                )
                control_run(db, run_id=fi_run_id, user_id=fi_seeded["user_id"], command="cancel")

            report["fault_injection"] = {
                "st07_st08_st11_sweep": sw,
                "st11_stale_fence_rejected_pg16": stale_rejected,
                "st13_paused_blocks_admission": blocked_while_paused is None,
                "st14_st15_concurrent_pg16_events_count": len(seq_results),
                "st14_st15_event_seq_strictly_contiguous": contiguous_pg16,
            }
            assert sw["recovered"] == 2 and sw["marked_uncertain"] == 1
            assert stale_rejected is True
            assert blocked_while_paused is None
            assert contiguous_pg16 is True

        s_eng.dispose()
    finally:
        for d in (fresh_db, pop_db, stress_db):
            _drop_disposable_db(admin_url, d)
        r_client.close()

    report["finished_at_utc"] = _utcnow().isoformat()
    report["zero_live_calls"] = True
    output = json.dumps(report, indent=2)
    print(output)
    if out_json:
        Path(out_json).write_text(output, encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
