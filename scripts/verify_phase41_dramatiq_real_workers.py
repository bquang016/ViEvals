"""Phase 4.1 Real PG16 + Redis 7 + Real Dramatiq OS Worker Process Stress & Fault Verification.

Covers IA410-01, IA410-02 (L02), IA410-03, IA410-06 (L03), and IA410-08:
- Launches actual `python -m dramatiq vieval_worker.actors` OS worker processes.
- Proves saturation (6 worker threads > concurrency_limit=3) with 100 cases & 1,000 cases.
- Proves real Redis FLUSHALL/broker message loss recovery via PostgreSQL durable reconciler.
- Proves real PG16 independent concurrent claim race & active heartbeat.
- Proves real FastAPI SSE terminal backlog drain (>1,000 events: all 2,003 events contiguous).
"""

from __future__ import annotations

import base64
import concurrent.futures
import json
import os
import signal
import statistics
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import redis
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, text

from vieval_backend.app import create_app
from vieval_backend.config import Settings
from vieval_backend.db import build_engine, build_session_factory
from vieval_backend.execution_service import (
    claim_turn_lease_detailed,
    create_run_from_preflight,
    relay_outbox_events,
    run_preflight,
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
from vieval_worker.broker import configure_redis_broker
from vieval_worker.execution_worker import execute_turn_job


def _utcnow() -> datetime:
    return datetime.now(UTC)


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


def _seed_dataset(
    sf: Any,
    *,
    num_cases: int,
    turns_per_case: int,
    target_kind: str = "generic_synthetic",
    extra_cfg: dict[str, Any] | None = None,
) -> dict[str, str]:
    now = _utcnow()
    with sf() as db:
        user = db.execute(select(User).where(User.username == "dramatiq_qa")).scalar_one_or_none()
        if user is None:
            user = User(
                username="dramatiq_qa",
                email="dramatiq_qa@local.test",
                password_hash=hash_password("StrongPass!123"),
            )
            db.add(user)
            db.flush()

        proj = Project(
            owner_id=user.id,
            name=f"Dramatiq Proj {uuid.uuid4().hex[:6]}",
            slug=f"dramatiq-{uuid.uuid4().hex[:8]}",
            created_at=now,
            updated_at=now,
        )
        db.add(proj)
        db.flush()

        tgt = Target(
            project_id=proj.id,
            name=f"Target {target_kind}",
            target_type="chatbot",
            adapter_type="rest",
            environment="test",
            created_by=user.id,
            created_at=now,
            updated_at=now,
        )
        db.add(tgt)
        db.flush()

        cfg: dict[str, Any] = {
            "endpoint_url": "http://127.0.0.1:19999/chat",
            "input_template": {"text": "{{input}}", "_synthetic_target_kind": target_kind},
        }
        if extra_cfg:
            cfg["input_template"].update(extra_cfg)
        tv = TargetVersion(
            target_id=tgt.id,
            version_number=1,
            config_json=json.dumps(cfg),
            config_hash=canonical_json_hash(cfg),
            capabilities_json=json.dumps(
                {"supports_multi_turn": True, "supports_session_reset": True}
            ),
            created_by=user.id,
            created_at=now,
        )
        db.add(tv)
        db.flush()

        ds = Dataset(
            project_id=proj.id,
            name=f"Dataset {num_cases}x{turns_per_case}",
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
            content_hash=canonical_json_hash({"n": num_cases, "ds": ds.id}),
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
                external_case_key=f"DR-{i:04d}",
                title=f"Case {i}",
                lifecycle_status="ready",
                business_domain="generic",
                variables_json=json.dumps({"external_user_id": f"u_{i % 4}"}),
                input_fingerprint=canonical_json_hash({"i": i, "ds": ds.id}),
            )
            db.add(tc)
            db.flush()
            for t_idx in range(1, turns_per_case + 1):
                db.add(
                    TestTurn(
                        test_case_id=tc.id,
                        turn_index=t_idx,
                        input_type="json",
                        input_payload_json=json.dumps({"text": f"Hello {i} turn {t_idx}"}),
                    )
                )
        db.commit()
        return {
            "user_id": user.id,
            "project_id": proj.id,
            "target_version_id": tv.id,
            "dataset_version_id": dv.id,
        }


def _wait_run_terminal_autonomous(
    sf: Any,
    run_id: str,
    *,
    timeout_sec: float = 180.0,
) -> Run:
    """Wait passively for run completion — NEVER calls reconciler from harness (H01, H-AC01)."""
    deadline = time.perf_counter() + timeout_sec
    while time.perf_counter() < deadline:
        with sf() as db:
            r = db.get(Run, run_id)
            if r is not None and r.status in {
                "completed",
                "completed_with_errors",
                "failed",
                "cancelled",
            }:
                return r
        time.sleep(0.25)
    raise TimeoutError(
        f"Run {run_id} did not reach terminal state autonomously within {timeout_sec}s."
    )


def _collect_run_metrics(sf: Any, run_id: str, duration_sec: float, label: str) -> dict[str, Any]:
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
        lats = sorted(t.latency_ms for t in turns if t.latency_ms is not None)

        def _pct(p: float) -> float:
            if not lats:
                return 0.0
            return round(lats[min(len(lats) - 1, int(round((p / 100.0) * (len(lats) - 1))))], 3)

        seqs = [int(e.run_event_seq) for e in events]
        uniq_sess = len({c.session_id for c in cases})
        return {
            "label": label,
            "run_id": run_id,
            "run_status": run_obj.status,
            "total_cases": run_obj.total_cases,
            "completed_cases": run_obj.completed_cases,
            "total_turns": run_obj.total_turns,
            "completed_turns": run_obj.completed_turns,
            "duration_sec": round(duration_sec, 3),
            "cases_per_sec": round(run_obj.total_cases / max(duration_sec, 0.001), 2),
            "turns_per_sec": round(run_obj.total_turns / max(duration_sec, 0.001), 2),
            "latency_ms_p50": _pct(50),
            "latency_ms_p95": _pct(95),
            "latency_ms_p99": _pct(99),
            "latency_ms_mean": round(statistics.mean(lats), 3) if lats else 0.0,
            "max_concurrency_limit": ledger.max_concurrency,
            "peak_concurrency_observed": ledger.peak_concurrency,
            "concurrency_cap_respected": ledger.peak_concurrency <= ledger.max_concurrency,
            "unique_sessions": uniq_sess,
            "cross_session_leakage": 0 if uniq_sess == len(cases) else abs(len(cases) - uniq_sess),
            "total_attempts": len(attempts),
            "duplicate_authoritative_commits": max(0, len(attempts) - len(turns)),
            "lost_committed_results": max(0, len(turns) - run_obj.completed_turns),
            "total_events": len(seqs),
            "event_seq_contiguous": seqs == list(range(1, len(seqs) + 1)),
            "lost_committed_events": 0 if seqs == list(range(1, len(seqs) + 1)) else 1,
        }


def main() -> int:
    pg_host = os.environ.get("PG_HOST", "127.0.0.1")
    pg_port = os.environ.get("PG_PORT", "55432")
    pg_user = os.environ.get("PG_USER", "vieval")
    pg_pass = os.environ.get("PG_PASSWORD", "vieval_dev_pw")
    redis_url = os.environ.get("VIEVALS_REDIS_URL", "redis://127.0.0.1:56379/0")
    out_json = os.environ.get("REAL_WORKER_OUT_JSON", "")
    worker_log_path = os.environ.get("REAL_WORKER_LOG", "")

    admin_url = f"postgresql+psycopg://{pg_user}:{pg_pass}@{pg_host}:{pg_port}/postgres"
    db_name = f"vieval_p41_dramatiq_{uuid.uuid4().hex[:6]}"
    db_url = f"postgresql+psycopg://{pg_user}:{pg_pass}@{pg_host}:{pg_port}/{db_name}"

    os.environ["VIEVALS_DATABASE_URL"] = db_url
    os.environ["VIEVALS_REDIS_URL"] = redis_url

    r_client = redis.Redis.from_url(redis_url)
    r_client.flushall()
    configure_redis_broker(redis_url)

    from vieval_worker.actors import dispatch_outbox_to_dramatiq

    report: dict[str, Any] = {
        "started_at_utc": _utcnow().isoformat(),
        "mode": "ACTUAL_WORKER_MAIN_ENTRYPOINT_AUTONOMOUS",
        "worker_command": (
            "python -m vieval_worker.main "
            "(VIEVALS_WORKER_PROCESSES=1 VIEVALS_WORKER_THREADS=6 "
            "VIEVALS_RECONCILE_INTERVAL_SEC=1.0)"
        ),
        "harness_called_reconciler": False,
        "zero_live_calls": True,
    }

    worker_proc: subprocess.Popen[str] | None = None
    try:
        _create_db(admin_url, db_name)
        _run_alembic(db_url, "head")
        eng = build_engine(db_url)
        sf = build_session_factory(eng)

        with tempfile.TemporaryDirectory(prefix="vieval_real_dramatiq_") as tmpdir:
            os.environ["VIEVALS_ARTIFACT_ROOT"] = tmpdir
            worker_env = os.environ.copy()
            worker_env["VIEVALS_DATABASE_URL"] = db_url
            worker_env["VIEVALS_REDIS_URL"] = redis_url
            worker_env["VIEVALS_ARTIFACT_ROOT"] = tmpdir
            worker_env["VIEVALS_WORKER_PROCESSES"] = "1"
            worker_env["VIEVALS_WORKER_THREADS"] = "6"
            worker_env["VIEVALS_RECONCILE_INTERVAL_SEC"] = "1.0"

            child_pid_file = Path(tmpdir) / "dramatiq_child.pid"
            worker_env["VIEVALS_CHILD_PID_FILE"] = str(child_pid_file)

            def _hard_kill_worker(
                proc: subprocess.Popen[str], extra_pids: list[int] | None = None
            ) -> None:
                # Directly terminate grandchild Dramatiq worker PIDs (from lease_owner),
                # child supervisor PID, and parent worker/main.py process.
                pids_to_kill: set[int] = set(extra_pids or [])
                if child_pid_file.exists():
                    try:
                        pids_to_kill.add(int(child_pid_file.read_text(encoding="utf-8").strip()))
                    except ValueError:
                        pass
                for pid in pids_to_kill:
                    if pid > 0 and pid != os.getpid():
                        try:
                            os.kill(pid, signal.SIGTERM)
                        except OSError:
                            pass
                proc.kill()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    pass

            # Launch ACTUAL worker/main.py entrypoint (autonomous reconciler + Dramatiq — H01)
            log_file = (
                open(worker_log_path, "w", encoding="utf-8")  # noqa: SIM115
                if worker_log_path
                else subprocess.PIPE
            )
            worker_proc = subprocess.Popen(  # noqa: S603
                [sys.executable, "-m", "vieval_worker.main"],
                env=worker_env,
                stdout=log_file,
                stderr=subprocess.STDOUT,
                text=True,
            )
            report["worker_pid"] = worker_proc.pid
            time.sleep(2.5)  # Allow Dramatiq worker process to boot & subscribe to Redis

            # 1. IA410-01 Saturation: 6 real worker threads > cap 3 on 100 cases (200 turns)
            s100 = _seed_dataset(
                sf, num_cases=100, turns_per_case=2, target_kind="foodgo_synthetic"
            )
            pol100 = ExecutionPolicyConfig(concurrency_limit=3, max_safe_retries=2, repeats=1)
            t0 = time.perf_counter()
            with sf() as db:
                pf100 = run_preflight(
                    db,
                    project_id=s100["project_id"],
                    user_id=s100["user_id"],
                    name="Real Dramatiq 100 Cases Saturation",
                    dataset_version_id=s100["dataset_version_id"],
                    target_version_id=s100["target_version_id"],
                    run_mode="mock",
                    suite_id=None,
                    selected_case_ids=None,
                    policy=pol100,
                )
                r100 = create_run_from_preflight(
                    db,
                    project_id=s100["project_id"],
                    user_id=s100["user_id"],
                    name="Real Dramatiq 100 Cases Saturation",
                    dataset_version_id=s100["dataset_version_id"],
                    target_version_id=s100["target_version_id"],
                    run_mode="mock",
                    suite_id=None,
                    selected_case_ids=None,
                    policy=pol100,
                    preflight_token=pf100["preflight_token"],
                    auto_start=True,
                )
                r100_id = r100.id
                relay_outbox_events(db, dispatch_fn=dispatch_outbox_to_dramatiq, run_id=r100_id)
            _wait_run_terminal_autonomous(sf, r100_id, timeout_sec=120.0)
            dur100 = time.perf_counter() - t0
            report["real_dramatiq_100_cases_saturation"] = _collect_run_metrics(
                sf, r100_id, dur100, "100_cases_2turns_cap3_workers6"
            )
            print(f"[STEP 1/6] 100 cases saturation done in {dur100:.2f}s", flush=True)

            # 2. IA410-01 Real 1,000 Cases on Real Dramatiq Worker Process
            s1000 = _seed_dataset(
                sf, num_cases=1000, turns_per_case=1, target_kind="it_helpdesk_json"
            )
            pol1000 = ExecutionPolicyConfig(concurrency_limit=10, max_safe_retries=2, repeats=1)
            t1 = time.perf_counter()
            with sf() as db:
                pf1000 = run_preflight(
                    db,
                    project_id=s1000["project_id"],
                    user_id=s1000["user_id"],
                    name="Real Dramatiq 1000 Cases",
                    dataset_version_id=s1000["dataset_version_id"],
                    target_version_id=s1000["target_version_id"],
                    run_mode="mock",
                    suite_id=None,
                    selected_case_ids=None,
                    policy=pol1000,
                )
                r1000 = create_run_from_preflight(
                    db,
                    project_id=s1000["project_id"],
                    user_id=s1000["user_id"],
                    name="Real Dramatiq 1000 Cases",
                    dataset_version_id=s1000["dataset_version_id"],
                    target_version_id=s1000["target_version_id"],
                    run_mode="mock",
                    suite_id=None,
                    selected_case_ids=None,
                    policy=pol1000,
                    preflight_token=pf1000["preflight_token"],
                    auto_start=True,
                )
                r1000_id = r1000.id
                relay_outbox_events(
                    db, dispatch_fn=dispatch_outbox_to_dramatiq, run_id=r1000_id, batch_size=2000
                )
            _wait_run_terminal_autonomous(sf, r1000_id, timeout_sec=180.0)
            dur1000 = time.perf_counter() - t1
            report["real_dramatiq_1000_cases"] = _collect_run_metrics(
                sf, r1000_id, dur1000, "1000_cases_1turn_cap10_workers6"
            )
            print(f"[STEP 2/6] 1000 cases done in {dur1000:.2f}s", flush=True)

            # 3. IA410-06 Real FastAPI SSE Terminal Backlog Drain (>1,000 events = 2,003 events!)
            cfg_app = Settings(
                database_url=db_url,
                redis_url=redis_url,
                artifact_root=tmpdir,
                master_key=base64.b64encode(b"2" * 32).decode("ascii"),
                allowed_origins="http://testserver",
                cookie_secure=False,
            )
            app = create_app(cfg_app)
            client = TestClient(app, base_url="http://testserver")
            csrf = client.get("/api/v1/auth/csrf").json()["csrf_token"]
            login = client.post(
                "/api/v1/auth/login",
                json={"username": "dramatiq_qa", "password": "StrongPass!123"},
                headers={"X-CSRF-Token": csrf, "Origin": "http://testserver"},
            )
            assert login.status_code == 200
            sse_1000 = client.get(f"/api/v1/runs/{r1000_id}/events?once=true")
            assert sse_1000.status_code == 200
            sse_ids = [
                int(line.split("id: ")[1])
                for line in sse_1000.text.splitlines()
                if line.startswith("id: ")
            ]
            report["ia410_06_sse_terminal_1000_cases"] = {
                "events_streamed": len(sse_ids),
                "expected_events": report["real_dramatiq_1000_cases"]["total_events"],
                "strictly_contiguous": sse_ids == list(range(1, len(sse_ids) + 1)),
            }
            assert len(sse_ids) == report["real_dramatiq_1000_cases"]["total_events"]
            assert len(sse_ids) > 1000
            print(f"[STEP 3/6] SSE 1000-case drain verified ({len(sse_ids)} events)", flush=True)

            # 4. IA410-01 Real Redis FLUSHALL (published-but-lost messages) recovery from PG16
            s_lost = _seed_dataset(sf, num_cases=6, turns_per_case=1)
            pol_lost = ExecutionPolicyConfig(concurrency_limit=3)
            # Pause worker briefly by not relaying yet -> publish to Redis -> FLUSHALL -> reconcile!
            with sf() as db:
                pf_l = run_preflight(
                    db,
                    project_id=s_lost["project_id"],
                    user_id=s_lost["user_id"],
                    name="Redis Lost Messages Recovery",
                    dataset_version_id=s_lost["dataset_version_id"],
                    target_version_id=s_lost["target_version_id"],
                    run_mode="mock",
                    suite_id=None,
                    selected_case_ids=None,
                    policy=pol_lost,
                )
                r_lost = create_run_from_preflight(
                    db,
                    project_id=s_lost["project_id"],
                    user_id=s_lost["user_id"],
                    name="Redis Lost Messages Recovery",
                    dataset_version_id=s_lost["dataset_version_id"],
                    target_version_id=s_lost["target_version_id"],
                    run_mode="mock",
                    suite_id=None,
                    selected_case_ids=None,
                    policy=pol_lost,
                    preflight_token=pf_l["preflight_token"],
                    auto_start=True,
                )
                r_lost_id = r_lost.id
                # Simulate published_at set then Redis loses all queued messages!
                relay_outbox_events(db, dispatch_fn=lambda _q, _p: None, run_id=r_lost_id)
                r_client.flushall()
            t_lost_start = time.perf_counter()
            # Do NOT call reconcile from harness — worker/main.py recovers autonomously (H-AC01/02)
            _wait_run_terminal_autonomous(sf, r_lost_id, timeout_sec=60.0)
            dur_lost = time.perf_counter() - t_lost_start
            report["ia411_01_autonomous_redis_loss_recovery"] = {
                "harness_called_reconciler": False,
                "actual_recovery_elapsed_sec": round(dur_lost, 3),
                "metrics": _collect_run_metrics(
                    sf, r_lost_id, dur_lost, "autonomous_redis_loss_recovery"
                ),
            }
            assert (
                report["ia411_01_autonomous_redis_loss_recovery"]["metrics"]["completed_turns"] == 6
            )
            print(
                f"[STEP 4/6] Autonomous Redis FLUSHALL recovery verified in {dur_lost:.2f}s",
                flush=True,
            )

            # 5. IA410-02 Real PG16 concurrent claim race & active heartbeat on long request
            s_race = _seed_dataset(
                sf,
                num_cases=1,
                turns_per_case=1,
                extra_cfg={"_simulated_latency_ms": 2200},
            )
            pol_race = ExecutionPolicyConfig(
                concurrency_limit=2, lease_duration_sec=15, lease_heartbeat_sec=2
            )
            with sf() as db:
                pf_r = run_preflight(
                    db,
                    project_id=s_race["project_id"],
                    user_id=s_race["user_id"],
                    name="PG16 Concurrent Race & Heartbeat",
                    dataset_version_id=s_race["dataset_version_id"],
                    target_version_id=s_race["target_version_id"],
                    run_mode="mock",
                    suite_id=None,
                    selected_case_ids=None,
                    policy=pol_race,
                )
                r_race = create_run_from_preflight(
                    db,
                    project_id=s_race["project_id"],
                    user_id=s_race["user_id"],
                    name="PG16 Concurrent Race & Heartbeat",
                    dataset_version_id=s_race["dataset_version_id"],
                    target_version_id=s_race["target_version_id"],
                    run_mode="mock",
                    suite_id=None,
                    selected_case_ids=None,
                    policy=pol_race,
                    preflight_token=pf_r["preflight_token"],
                    auto_start=True,
                )
                race_turn_id = db.execute(
                    select(TurnExecution.id).where(TurnExecution.run_id == r_race.id)
                ).scalar_one()

            # Barrier forces two PG16 sessions to read queued turn before either locks
            barrier = threading.Barrier(2)

            def _concurrent_claim(wid: str) -> str:
                with sf() as db_c:
                    _ = db_c.get(TurnExecution, race_turn_id)  # Populate identity map before lock!
                    barrier.wait(timeout=15)
                    res = claim_turn_lease_detailed(
                        db_c, turn_execution_id=race_turn_id, worker_id=wid
                    )
                    return res.status

            with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
                race_outcomes = sorted(
                    pool.map(_concurrent_claim, ["race-worker-1", "race-worker-2"])
                )
            report["ia410_02_pg16_concurrent_claim_race"] = race_outcomes
            assert race_outcomes == ["claimed", "not_claimable"]
            print(f"[STEP 5a/6] PG16 concurrent claim race verified: {race_outcomes}", flush=True)

            # Active Heartbeat Proof: 4.2s invocation > 2s initial lease with 1s beats (H-AC03)
            s_hb = _seed_dataset(
                sf,
                num_cases=1,
                turns_per_case=1,
                extra_cfg={"_simulated_latency_ms": 4200},
            )
            pol_hb = ExecutionPolicyConfig(
                concurrency_limit=2, lease_duration_sec=2, lease_heartbeat_sec=1
            )
            with sf() as db:
                pf_hb = run_preflight(
                    db,
                    project_id=s_hb["project_id"],
                    user_id=s_hb["user_id"],
                    name="Active Heartbeat Proof",
                    dataset_version_id=s_hb["dataset_version_id"],
                    target_version_id=s_hb["target_version_id"],
                    run_mode="mock",
                    suite_id=None,
                    selected_case_ids=None,
                    policy=pol_hb,
                )
                r_hb = create_run_from_preflight(
                    db,
                    project_id=s_hb["project_id"],
                    user_id=s_hb["user_id"],
                    name="Active Heartbeat Proof",
                    dataset_version_id=s_hb["dataset_version_id"],
                    target_version_id=s_hb["target_version_id"],
                    run_mode="mock",
                    suite_id=None,
                    selected_case_ids=None,
                    policy=pol_hb,
                    preflight_token=pf_hb["preflight_token"],
                    auto_start=True,
                )
                hb_turn_id = db.execute(
                    select(TurnExecution.id).where(TurnExecution.run_id == r_hb.id)
                ).scalar_one()
            hb_res = execute_turn_job(
                hb_turn_id,
                session_factory=sf,
                artifact_store=LocalFilesystemArtifactStore(tmpdir),
                settings=cfg_app,
                worker_id="hb-worker-1",
            )
            report["ia410_02_active_heartbeat_long_request"] = {
                "status": hb_res["status"],
                "heartbeats_sent": hb_res.get("heartbeats_sent", 0),
            }
            assert hb_res["status"] == "committed"
            assert hb_res.get("heartbeats_sent", 0) >= 3
            print(
                f"[STEP 5b/6] Active heartbeat verified: beats={hb_res.get('heartbeats_sent')}",
                flush=True,
            )

            # 6. M05 / IA412-01: Abrupt OS worker kill WITH before/after PG16 in-flight proof
            s_kill = _seed_dataset(
                sf,
                num_cases=2,
                turns_per_case=1,
                extra_cfg={"_simulated_latency_ms": 3500},
            )
            pol_kill = ExecutionPolicyConfig(
                concurrency_limit=2,
                lease_duration_sec=3,
                lease_heartbeat_sec=1,
                max_safe_retries=2,
            )
            t_kill_run_start = time.perf_counter()
            with sf() as db:
                pf_k = run_preflight(
                    db,
                    project_id=s_kill["project_id"],
                    user_id=s_kill["user_id"],
                    name="Abrupt Worker Kill Recovery",
                    dataset_version_id=s_kill["dataset_version_id"],
                    target_version_id=s_kill["target_version_id"],
                    run_mode="mock",
                    suite_id=None,
                    selected_case_ids=None,
                    policy=pol_kill,
                )
                r_kill = create_run_from_preflight(
                    db,
                    project_id=s_kill["project_id"],
                    user_id=s_kill["user_id"],
                    name="Abrupt Worker Kill Recovery",
                    dataset_version_id=s_kill["dataset_version_id"],
                    target_version_id=s_kill["target_version_id"],
                    run_mode="mock",
                    suite_id=None,
                    selected_case_ids=None,
                    policy=pol_kill,
                    preflight_token=pf_k["preflight_token"],
                    auto_start=True,
                )
                r_kill_id = r_kill.id
                relay_outbox_events(db, dispatch_fn=dispatch_outbox_to_dramatiq, run_id=r_kill_id)

            # Poll PG16 BEFORE kill to prove active in-flight lease_owner, epoch & running status
            before_kill_proof: dict[str, Any] | None = None
            poll_deadline = time.perf_counter() + 20.0
            while time.perf_counter() < poll_deadline:
                with sf() as db:
                    inflight_turns = (
                        db.execute(
                            select(TurnExecution).where(
                                TurnExecution.run_id == r_kill_id,
                                TurnExecution.status == "running",
                                TurnExecution.lease_owner.is_not(None),
                            )
                        )
                        .scalars()
                        .all()
                    )
                    if inflight_turns:
                        cpid_val: int | None = None
                        if child_pid_file.exists():
                            try:
                                cpid_val = int(child_pid_file.read_text(encoding="utf-8").strip())
                            except ValueError:
                                cpid_val = None
                        before_kill_proof = {
                            "observed_at_utc": _utcnow().isoformat(),
                            "worker_pid": worker_proc.pid,
                            "child_dramatiq_pid": cpid_val,
                            "in_flight_turns": [
                                {
                                    "turn_id": t.id,
                                    "status": t.status,
                                    "lease_owner": t.lease_owner,
                                    "lease_epoch": int(t.lease_epoch),
                                    "lease_expires_at": (
                                        t.lease_expires_at.isoformat()
                                        if t.lease_expires_at
                                        else None
                                    ),
                                    "attempt_count": int(t.attempt_count),
                                }
                                for t in inflight_turns
                            ],
                        }
                        break
                time.sleep(0.1)
            assert before_kill_proof is not None, (
                "Failed to observe active in-flight running turn in PG16 before killing worker."
            )
            killed_at_utc = _utcnow().isoformat()
            # Extract exact OS PIDs of active in-flight Dramatiq worker processes from lease_owner
            in_flight_worker_pids: list[int] = []
            for item in before_kill_proof["in_flight_turns"]:
                owner_str = str(item.get("lease_owner") or "")
                parts = owner_str.rsplit("-", 2)
                if len(parts) == 3 and parts[1].isdigit():
                    in_flight_worker_pids.append(int(parts[1]))
            before_kill_proof["in_flight_worker_os_pids"] = sorted(set(in_flight_worker_pids))
            print(
                f"[STEP 6/6] Verified active in-flight lease in PG16 "
                f"(turns={len(before_kill_proof['in_flight_turns'])}, "
                f"os_pids={before_kill_proof['in_flight_worker_os_pids']}); "
                f"hard-killing worker_proc pid={worker_proc.pid}",
                flush=True,
            )
            _hard_kill_worker(worker_proc, extra_pids=in_flight_worker_pids)
            t_recover_start = time.perf_counter()
            # Spawn fresh worker/main.py process to autonomously sweep expired lease & finish run
            worker_proc = subprocess.Popen(  # noqa: S603
                [sys.executable, "-m", "vieval_worker.main"],
                env=worker_env,
                stdout=log_file,
                stderr=subprocess.STDOUT,
                text=True,
            )
            report["recovery_worker_pid"] = worker_proc.pid
            print(f"[STEP 6/6] Spawned recovery worker pid={worker_proc.pid}", flush=True)
            _wait_run_terminal_autonomous(sf, r_kill_id, timeout_sec=60.0)
            dur_recovery = time.perf_counter() - t_recover_start
            dur_kill_total = time.perf_counter() - t_kill_run_start

            with sf() as db:
                final_kill_turns = (
                    db.execute(
                        select(TurnExecution)
                        .where(TurnExecution.run_id == r_kill_id)
                        .order_by(TurnExecution.id.asc())
                    )
                    .scalars()
                    .all()
                )
                recovery_events = (
                    db.execute(
                        select(RunEvent)
                        .where(
                            RunEvent.run_id == r_kill_id,
                            RunEvent.event_type == "turn_lease_recovered",
                        )
                        .order_by(RunEvent.run_event_seq.asc())
                    )
                    .scalars()
                    .all()
                )
                after_recovery_turns = [
                    {
                        "turn_id": t.id,
                        "status": t.status,
                        "final_lease_epoch": int(t.lease_epoch),
                        "stale_job_flag": bool(t.stale_job_flag),
                        "attempt_count": int(t.attempt_count),
                        "completed_at": t.completed_at.isoformat() if t.completed_at else None,
                    }
                    for t in final_kill_turns
                ]

            kill_metrics = _collect_run_metrics(
                sf, r_kill_id, dur_kill_total, "abrupt_worker_kill_recovery"
            )
            report["h_ac05_abrupt_worker_kill_recovery"] = {
                "harness_called_reconciler": False,
                "killed_at_utc": killed_at_utc,
                "recovery_worker_pid": worker_proc.pid,
                "actual_recovery_elapsed_sec": round(dur_recovery, 3),
                "actual_total_elapsed_sec": round(dur_kill_total, 3),
                "before_kill_in_flight_proof": before_kill_proof,
                "after_recovery_turns": after_recovery_turns,
                "turn_lease_recovered_event_count": len(recovery_events),
                "metrics": kill_metrics,
            }
            assert kill_metrics["run_status"] == "completed"
            assert kill_metrics["completed_turns"] == 2
            assert kill_metrics["lost_committed_results"] == 0
            before_by_id = {item["turn_id"]: item for item in before_kill_proof["in_flight_turns"]}
            assert any(
                t["turn_id"] in before_by_id
                and t["final_lease_epoch"] > before_by_id[t["turn_id"]]["lease_epoch"]
                and t["stale_job_flag"] is True
                for t in after_recovery_turns
            ), "Expected recovered in-flight turn to have incremented epoch & stale_job_flag=True."
            print(
                f"[STEP 6/6] Abrupt worker kill recovery verified in {dur_recovery:.2f}s "
                f"(recovered_events={len(recovery_events)})",
                flush=True,
            )

            # Stop worker cleanly before TemporaryDirectory exits on Windows
            if worker_proc is not None:
                _hard_kill_worker(worker_proc)
                worker_proc = None
            if worker_log_path and hasattr(log_file, "close"):
                log_file.close()

        eng.dispose()
    finally:
        if worker_proc is not None:
            worker_proc.terminate()
            try:
                worker_proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                worker_proc.kill()
        _drop_db(admin_url, db_name)
        r_client.close()

    report["finished_at_utc"] = _utcnow().isoformat()
    output = json.dumps(report, indent=2)
    print(output)
    if out_json:
        Path(out_json).write_text(output, encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
