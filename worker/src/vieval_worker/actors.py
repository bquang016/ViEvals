"""Dramatiq actors for execution_jobs and evaluation_jobs queues (P1.5, P1-AC10, F01, F06)."""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import Sequence
from typing import Any

import dramatiq
import httpx
from sqlalchemy.orm import Session, sessionmaker

from vieval_backend.config import get_settings
from vieval_backend.db import build_engine, build_session_factory
from vieval_backend.models import MockJob
from vieval_core.capabilities import AdapterCapabilities
from vieval_core.interfaces import EvaluationContext
from vieval_core.logging import configure_structured_logging
from vieval_core.mock_adapters import (
    ContainsKeywordEvaluator,
    MockEndpointNotAllowedError,
    MockHttpTargetAdapter,
    decide_mock_retry_action,
)
from vieval_worker.broker import EVALUATION_QUEUE, EXECUTION_QUEUE
from vieval_worker.execution_worker import execute_trace_collection_job, execute_turn_job

logger = logging.getLogger("vieval_worker.actors")


def _get_session_factory() -> sessionmaker[Session]:
    settings = get_settings()
    engine = build_engine(settings.database_url)
    return build_session_factory(engine)


def execute_mock_execution_job(
    job_id: str,
    *,
    session_factory: sessionmaker[Session] | None = None,
    http_client: httpx.AsyncClient | None = None,
    allowed_mock_endpoints: Sequence[str] | None = None,
    max_app_retries: int = 2,
) -> str:
    """Process a Phase 1 execution_jobs mock job with fail-closed endpoint guard & safe retry."""
    sf = session_factory or _get_session_factory()
    allowlist = (
        list(allowed_mock_endpoints)
        if allowed_mock_endpoints is not None
        else get_settings().allowed_mock_endpoints_list
    )
    with sf() as db:
        job = db.get(MockJob, job_id)
        if job is None:
            return "not_found"
        if job.status in {"completed", "error", "cancelled", "uncertain"}:
            return job.status

        job.status = "running"
        db.commit()

        payload: dict[str, Any] = json.loads(job.payload_json)
        endpoint_url: str | None = payload.get("mock_endpoint_url")

        if endpoint_url is not None:
            if not isinstance(endpoint_url, str):
                job.attempt_count += 1
                job.status = "error"
                job.error_code = "MOCK_ENDPOINT_NOT_ALLOWED"
                job.result_json = json.dumps({"error": "Invalid mock_endpoint_url type"})
                db.commit()
                return job.status

            caps = AdapterCapabilities(
                has_business_side_effects=job.has_business_side_effects,
                supports_idempotency_key=bool(payload.get("supports_idempotency_key", False)),
            )
            try:
                adapter = MockHttpTargetAdapter(
                    endpoint_url=endpoint_url,
                    capabilities=caps,
                    client=http_client,
                    allowed_endpoints=allowlist,
                )
            except MockEndpointNotAllowedError:
                job.attempt_count += 1
                job.status = "error"
                job.error_code = "MOCK_ENDPOINT_NOT_ALLOWED"
                job.result_json = json.dumps(
                    {"error": "Mock endpoint URL rejected by worker allowlist"}
                )
                db.commit()
                logger.warning("Rejected unconfigured mock endpoint for job %s", job.id)
                return job.status

            async def _run_with_app_retry() -> tuple[str, dict[str, Any] | None, str | None, int]:
                attempts = 0
                while True:
                    attempts += 1
                    res = await adapter.invoke(
                        payload=payload,
                        session_id=f"sess-{job_id}",
                        idempotency_key=f"idem-{job_id}" if caps.supports_idempotency_key else None,
                    )
                    if res.error_code is None:
                        return "completed", res.model_dump(), None, attempts

                    action = decide_mock_retry_action(
                        error_code=res.error_code,
                        capabilities=caps,
                        attempt=attempts,
                        max_app_retries=max_app_retries,
                    )
                    if action == "retry":
                        continue
                    if action == "uncertain":
                        return (
                            "uncertain",
                            res.model_dump(),
                            "SIDE_EFFECT_OUTCOME_UNCERTAIN",
                            attempts,
                        )
                    return "error", res.model_dump(), res.error_code, attempts

            status, result_data, error_code, attempts = asyncio.run(_run_with_app_retry())
            job.status = status
            job.attempt_count += attempts
            job.result_json = json.dumps(result_data)
            job.error_code = error_code
        else:
            job.attempt_count += 1
            job.status = "completed"
            job.result_json = json.dumps(
                {"echo": payload, "queue": EXECUTION_QUEUE, "core_verified": True}
            )
            job.error_code = None

        db.commit()
        logger.info("Finished execution mock job %s -> %s", job.id, job.status)
        return job.status


def execute_mock_evaluation_job(
    job_id: str,
    *,
    session_factory: sessionmaker[Session] | None = None,
) -> str:
    """Process a Phase 1 evaluation_jobs mock job importing vieval_core evaluator."""
    sf = session_factory or _get_session_factory()
    with sf() as db:
        job = db.get(MockJob, job_id)
        if job is None:
            return "not_found"
        if job.status in {"completed", "error", "cancelled"}:
            return job.status

        job.status = "running"
        job.attempt_count += 1
        db.commit()

        payload: dict[str, Any] = json.loads(job.payload_json)
        evaluator = ContainsKeywordEvaluator()
        criterion = evaluator.evaluate(
            EvaluationContext(
                case_id=job.id,
                user_input=payload.get("input", ""),
                bot_response=payload.get("response", ""),
                expected_output=payload.get("expected"),
            )
        )
        job.status = "completed"
        job.result_json = criterion.model_dump_json()
        db.commit()
        logger.info("Finished evaluation mock job %s -> %s", job.id, criterion.verdict)
        return job.status


@dramatiq.actor(queue_name=EXECUTION_QUEUE, max_retries=0)
def run_mock_execution_job(job_id: str) -> None:
    configure_structured_logging()
    execute_mock_execution_job(job_id)


@dramatiq.actor(queue_name=EVALUATION_QUEUE, max_retries=0)
def run_mock_evaluation_job(job_id: str) -> None:
    configure_structured_logging()
    execute_mock_evaluation_job(job_id)


def dispatch_outbox_to_dramatiq(queue_name: str, payload: dict[str, Any]) -> None:
    """Dispatch an OutboxEvent payload to the corresponding Dramatiq Redis actor (P4.1/P4.2)."""
    if queue_name == EXECUTION_QUEUE and payload.get("kind") == "execute_turn":
        run_turn_execution_job.send(str(payload["turn_execution_id"]))
        return
    if queue_name == EXECUTION_QUEUE and payload.get("kind") == "collect_trace":
        run_trace_collection_job.send(
            str(payload["turn_execution_id"]),
            int(payload.get("poll_attempt", 1)),
            payload.get("connector_override_id"),
            payload.get("profile_override_id"),
            payload.get("trace_job_epoch"),
        )
        return
    if queue_name == EVALUATION_QUEUE and payload.get("kind") == "evaluate_run":
        run_evaluation_job.send(str(payload["evaluation_job_id"]))
        return
    raise ValueError(f"Unsupported outbox queue/kind: {queue_name}/{payload.get('kind')}")


@dramatiq.actor(queue_name=EXECUTION_QUEUE, max_retries=0)
def run_turn_execution_job(turn_execution_id: str) -> None:
    """Phase 4.1 Dramatiq actor with app-owned retry, fencing & saturation re-admission."""
    configure_structured_logging()
    res = execute_turn_job(turn_execution_id, dispatch_fn=dispatch_outbox_to_dramatiq)
    if res.get("status") == "saturated":
        # Bounded jittered delayed re-admission directly on the Dramatiq actor (R01, IA410-01)
        run_turn_execution_job.send_with_options(args=(turn_execution_id,), delay=150)


@dramatiq.actor(queue_name=EXECUTION_QUEUE, max_retries=0)
def run_trace_collection_job(
    turn_execution_id: str,
    poll_attempt: int = 1,
    connector_override_id: str | None = None,
    profile_override_id: str | None = None,
    trace_job_epoch: int | None = None,
) -> None:
    """Phase 4.2 Dramatiq actor for bounded async trace polling & re-fetch (no target replay)."""
    configure_structured_logging()
    res = execute_trace_collection_job(
        turn_execution_id,
        poll_attempt=poll_attempt,
        trace_job_epoch=trace_job_epoch,
        connector_override_id=connector_override_id,
        profile_override_id=profile_override_id,
    )
    if res.get("status") == "retry_poll":
        run_trace_collection_job.send_with_options(
            args=(
                turn_execution_id,
                int(res["next_poll_attempt"]),
                res.get("connector_override_id", connector_override_id),
                res.get("profile_override_id", profile_override_id),
                res.get("trace_job_epoch", trace_job_epoch),
            ),
            delay=int(res.get("delay_ms", 250)),
        )


@dramatiq.actor(queue_name=EVALUATION_QUEUE, max_retries=0)
def run_evaluation_job(evaluation_job_id: str) -> None:
    """Phase 5 Dramatiq actor for durable hybrid evaluation (zero target/chatbot replay)."""
    configure_structured_logging()
    from vieval_backend.evaluation_service import execute_evaluation_job_sync
    from vieval_worker.execution_worker import default_worker_id

    sf = _get_session_factory()
    with sf() as db:
        res = execute_evaluation_job_sync(
            db,
            evaluation_job_id=evaluation_job_id,
            worker_id=default_worker_id(),
        )
    logger.info("Finished evaluation job %s -> %s", evaluation_job_id, res.get("status"))
