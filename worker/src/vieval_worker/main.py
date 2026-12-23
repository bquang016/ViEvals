"""Worker startup entrypoint launching Dramatiq + periodic durable PG->Redis reconciler (R01)."""

from __future__ import annotations

import logging
import subprocess
import sys
import threading

from vieval_backend.config import get_settings
from vieval_backend.db import build_engine, build_session_factory
from vieval_core.logging import configure_structured_logging
from vieval_worker.actors import dispatch_outbox_to_dramatiq
from vieval_worker.broker import EVALUATION_QUEUE, EXECUTION_QUEUE
from vieval_worker.execution_worker import run_worker_housekeeping

logger = logging.getLogger("vieval_worker.main")


def start_reconciler_thread(
    stop_event: threading.Event, *, interval_sec: float = 2.0
) -> threading.Thread:
    """Background durable outbox & stale-lease reconciler recovering lost broker messages (R01)."""
    settings = get_settings()
    sf = build_session_factory(build_engine(settings.database_url))

    def _loop() -> None:
        while not stop_event.wait(interval_sec):
            try:
                run_worker_housekeeping(
                    session_factory=sf,
                    dispatch_fn=dispatch_outbox_to_dramatiq,
                    stale_queued_after_sec=interval_sec,
                )
            except Exception as exc:
                logger.warning("Reconciler tick deferred: %s", type(exc).__name__)

    t = threading.Thread(target=_loop, name="vieval-durable-reconciler", daemon=True)
    t.start()
    return t


def main() -> int:
    configure_structured_logging()
    stop_event = threading.Event()
    reconciler = start_reconciler_thread(stop_event)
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
            "1",
            "--threads",
            "4",
        ]
        return subprocess.call(cmd)  # noqa: S603
    finally:
        stop_event.set()
        reconciler.join(timeout=2.0)


if __name__ == "__main__":
    raise SystemExit(main())
