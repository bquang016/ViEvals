"""Worker startup entrypoint launching Dramatiq + autonomous durable PG->Redis reconciler (H01)."""

from __future__ import annotations

import logging
import os
import subprocess
import sys
import threading

from vieval_backend.config import get_settings
from vieval_backend.db import build_engine, build_session_factory
from vieval_core.logging import configure_structured_logging
from vieval_worker.actors import dispatch_outbox_to_dramatiq
from vieval_worker.broker import EVALUATION_QUEUE, EXECUTION_QUEUE, configure_redis_broker
from vieval_worker.execution_worker import run_worker_housekeeping

logger = logging.getLogger("vieval_worker.main")


def start_reconciler_thread(
    stop_event: threading.Event, *, interval_sec: float = 1.5
) -> threading.Thread:
    """Autonomous durable outbox & stale-lease reconciler recovering lost broker messages (H01)."""
    settings = get_settings()
    engine = build_engine(settings.database_url)
    sf = build_session_factory(engine)

    def _loop() -> None:
        try:
            while not stop_event.wait(interval_sec):
                try:
                    res = run_worker_housekeeping(
                        session_factory=sf,
                        dispatch_fn=dispatch_outbox_to_dramatiq,
                        stale_queued_after_sec=interval_sec,
                    )
                    from vieval_backend.evaluation_service import reconcile_evaluation_jobs

                    with sf() as eval_db:
                        eval_reconciled = reconcile_evaluation_jobs(
                            eval_db, dispatch_fn=dispatch_outbox_to_dramatiq
                        )
                    if (
                        res.get("recovered", 0) > 0
                        or res.get("reconciled_turns", 0) > 0
                        or res.get("outbox_published", 0) > 0
                        or eval_reconciled > 0
                    ):
                        logger.info(
                            "Autonomous reconciler tick: %s eval_reconciled=%s",
                            res,
                            eval_reconciled,
                        )
                except Exception as exc:
                    logger.warning("Autonomous reconciler tick deferred: %s", type(exc).__name__)
        finally:
            engine.dispose()

    t = threading.Thread(target=_loop, name="vieval-durable-reconciler", daemon=True)
    t.start()
    return t


def main() -> int:
    configure_structured_logging()
    configure_redis_broker()
    processes = os.environ.get("VIEVALS_WORKER_PROCESSES", "1")
    threads = os.environ.get("VIEVALS_WORKER_THREADS", "4")
    interval_sec = float(os.environ.get("VIEVALS_RECONCILE_INTERVAL_SEC", "1.5"))

    stop_event = threading.Event()
    reconciler = start_reconciler_thread(stop_event, interval_sec=interval_sec)
    proc: subprocess.Popen[bytes] | None = None
    try:
        cmd = [
            sys.executable,
            "-m",
            "dramatiq",
            "vieval_worker.actors",
            "--queues",
            EXECUTION_QUEUE,
            EVALUATION_QUEUE,
            "--processes",
            str(processes),
            "--threads",
            str(threads),
        ]
        proc = subprocess.Popen(cmd)  # noqa: S603
        pid_file = os.environ.get("VIEVALS_CHILD_PID_FILE")
        if pid_file:
            with open(pid_file, "w", encoding="utf-8") as fh:
                fh.write(str(proc.pid))
        return int(proc.wait())
    except KeyboardInterrupt:
        if proc is not None and proc.poll() is None:
            proc.terminate()
            proc.wait(timeout=5)
        return 0
    finally:
        stop_event.set()
        if proc is not None and proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
        reconciler.join(timeout=3.0)


if __name__ == "__main__":
    raise SystemExit(main())
