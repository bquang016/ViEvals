"""Dramatiq Redis broker setup with app-owned retry policy (DR-02, P1-AC10)."""

from __future__ import annotations

import os

import dramatiq
from dramatiq.brokers.redis import RedisBroker
from dramatiq.middleware import Retries

from vieval_backend.config import get_settings

EXECUTION_QUEUE = "execution_jobs"
EVALUATION_QUEUE = "evaluation_jobs"


def configure_redis_broker(redis_url: str | None = None) -> RedisBroker:
    """Configure Dramatiq RedisBroker with default Retries middleware removed (app-owned retry)."""
    url = redis_url or os.environ.get("VIEVALS_REDIS_URL") or get_settings().redis_url
    broker = RedisBroker(url=url)
    # Remove built-in blind Retries middleware so app-level side-effect rules control retries
    broker.middleware = [m for m in broker.middleware if not isinstance(m, Retries)]
    dramatiq.set_broker(broker)
    return broker


broker = configure_redis_broker()
