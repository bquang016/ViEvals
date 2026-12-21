"""Worker startup entrypoint launching Dramatiq for execution_jobs and evaluation_jobs."""

from __future__ import annotations

import subprocess
import sys

from vieval_core.logging import configure_structured_logging
from vieval_worker.broker import EVALUATION_QUEUE, EXECUTION_QUEUE


def main() -> int:
    configure_structured_logging()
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


if __name__ == "__main__":
    raise SystemExit(main())
