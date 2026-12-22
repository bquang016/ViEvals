"""Tests for Dramatiq two-queue setup, async HTTPX mock, and app-owned retry (P1-AC10)."""

from __future__ import annotations

import json
from pathlib import Path

import httpx
from dramatiq.middleware import Retries

from vieval_backend.db import Base, build_engine, build_session_factory
from vieval_backend.models import MockJob, Project, User
from vieval_backend.security import hash_password
from vieval_worker.actors import (
    execute_mock_evaluation_job,
    execute_mock_execution_job,
    run_mock_evaluation_job,
    run_mock_execution_job,
)
from vieval_worker.broker import EVALUATION_QUEUE, EXECUTION_QUEUE, configure_redis_broker


def _setup_db(tmp_path: Path):
    engine = build_engine(f"sqlite+pysqlite:///{(tmp_path / 'worker.db').as_posix()}")
    Base.metadata.create_all(bind=engine)
    sf = build_session_factory(engine)
    with sf() as db:
        u = User(
            username="w_user",
            email="w@example.local",
            password_hash=hash_password("StrongPassword1!"),
        )
        db.add(u)
        db.flush()
        p = Project(owner_id=u.id, name="WProj", slug="w-proj")
        db.add(p)
        db.commit()
        return engine, sf, u.id, p.id


def test_broker_disables_blind_retries_middleware_and_separates_queues() -> None:
    broker = configure_redis_broker("redis://127.0.0.1:6388/0")
    assert not any(isinstance(m, Retries) for m in broker.middleware)
    assert run_mock_execution_job.queue_name == EXECUTION_QUEUE
    assert run_mock_evaluation_job.queue_name == EVALUATION_QUEUE


def test_execution_and_evaluation_mock_jobs_persist_to_db(tmp_path: Path) -> None:
    engine, sf, uid, pid = _setup_db(tmp_path)
    try:
        with sf() as db:
            exec_job = MockJob(
                project_id=pid,
                queue_name=EXECUTION_QUEUE,
                payload_json=json.dumps({"message": "hello"}),
                created_by=uid,
            )
            eval_job = MockJob(
                project_id=pid,
                queue_name=EVALUATION_QUEUE,
                payload_json=json.dumps(
                    {"input": "hi", "response": "Order confirmed", "expected": "confirmed"}
                ),
                created_by=uid,
            )
            db.add_all([exec_job, eval_job])
            db.commit()
            exec_id, eval_id = exec_job.id, eval_job.id

        assert execute_mock_execution_job(exec_id, session_factory=sf) == "completed"
        assert execute_mock_evaluation_job(eval_id, session_factory=sf) == "completed"

        with sf() as db:
            e1 = db.get(MockJob, exec_id)
            e2 = db.get(MockJob, eval_id)
            assert e1 is not None and e1.status == "completed"
            assert e2 is not None and json.loads(e2.result_json or "{}")["verdict"] == "PASS"
    finally:
        engine.dispose()


def test_async_httpx_mock_retries_read_only_but_never_replays_side_effect_timeout(
    tmp_path: Path,
) -> None:
    engine, sf, uid, pid = _setup_db(tmp_path)
    try:
        # 1) Read-only target: transient 503 then 200 -> app-owned retry succeeds on attempt 2
        call_count = 0

        def read_only_handler(_request: httpx.Request) -> httpx.Response:
            nonlocal call_count
            call_count += 1
            if call_count == 1:
                return httpx.Response(503, json={"error": "temporary"})
            return httpx.Response(200, json={"answer": "ok"})

        with sf() as db:
            j1 = MockJob(
                project_id=pid,
                queue_name=EXECUTION_QUEUE,
                payload_json=json.dumps({"mock_endpoint_url": "http://mock.local/chat"}),
                has_business_side_effects=False,
                created_by=uid,
            )
            db.add(j1)
            db.commit()
            j1_id = j1.id

        client_ro = httpx.AsyncClient(transport=httpx.MockTransport(read_only_handler))
        status_ro = execute_mock_execution_job(j1_id, session_factory=sf, http_client=client_ro)
        assert status_ro == "completed"
        assert call_count == 2

        # 2) Side-effect target without idempotency key: timeout -> UNCERTAIN (NO replay!)
        se_calls = 0

        def timeout_handler(request: httpx.Request) -> httpx.Response:
            nonlocal se_calls
            se_calls += 1
            raise httpx.ReadTimeout("simulated unknown timeout", request=request)

        with sf() as db:
            j2 = MockJob(
                project_id=pid,
                queue_name=EXECUTION_QUEUE,
                payload_json=json.dumps({"mock_endpoint_url": "http://mock.local/order"}),
                has_business_side_effects=True,
                created_by=uid,
            )
            db.add(j2)
            db.commit()
            j2_id = j2.id

        client_se = httpx.AsyncClient(transport=httpx.MockTransport(timeout_handler))
        status_se = execute_mock_execution_job(j2_id, session_factory=sf, http_client=client_se)
        assert status_se == "uncertain"
        assert se_calls == 1
        with sf() as db:
            row = db.get(MockJob, j2_id)
            assert row is not None
            assert row.attempt_count == 1
            assert row.error_code == "SIDE_EFFECT_OUTCOME_UNCERTAIN"
    finally:
        engine.dispose()


def test_worker_rejects_unconfigured_endpoint_url_fail_closed(tmp_path: Path) -> None:
    """F01/FA02 defense-in-depth: worker rejects arbitrary endpoint URLs without network I/O."""
    engine, sf, uid, pid = _setup_db(tmp_path)
    try:
        with sf() as db:
            bad_job = MockJob(
                project_id=pid,
                queue_name=EXECUTION_QUEUE,
                payload_json=json.dumps(
                    {"mock_endpoint_url": "http://169.254.169.254/latest/meta-data/"}
                ),
                has_business_side_effects=False,
                created_by=uid,
            )
            db.add(bad_job)
            db.commit()
            bad_id = bad_job.id

        status = execute_mock_execution_job(
            bad_id,
            session_factory=sf,
            allowed_mock_endpoints=[],
        )
        assert status == "error"
        with sf() as db:
            row = db.get(MockJob, bad_id)
            assert row is not None
            assert row.error_code == "MOCK_ENDPOINT_NOT_ALLOWED"
            assert row.attempt_count == 1
    finally:
        engine.dispose()


def test_worker_safe_retry_distinguishes_pre_execution_ambiguous_and_idempotent(
    tmp_path: Path,
) -> None:
    """F06/FA05: retry only when guaranteed not executed or idempotency_key is supported."""
    engine, sf, uid, pid = _setup_db(tmp_path)
    try:
        # 1) Side-effect + NO idempotency + ConnectError (pre-execution) -> safe to retry
        conn_calls = 0

        def connect_err_then_ok(request: httpx.Request) -> httpx.Response:
            nonlocal conn_calls
            conn_calls += 1
            if conn_calls == 1:
                raise httpx.ConnectError("connection refused before send", request=request)
            return httpx.Response(200, json={"answer": "created"})

        with sf() as db:
            j_conn = MockJob(
                project_id=pid,
                queue_name=EXECUTION_QUEUE,
                payload_json=json.dumps({"mock_endpoint_url": "http://mock.local/order"}),
                has_business_side_effects=True,
                created_by=uid,
            )
            db.add(j_conn)
            db.commit()
            j_conn_id = j_conn.id

        res_conn = execute_mock_execution_job(
            j_conn_id,
            session_factory=sf,
            http_client=httpx.AsyncClient(transport=httpx.MockTransport(connect_err_then_ok)),
        )
        assert res_conn == "completed"
        assert conn_calls == 2

        # 2) Side-effect + NO idempotency + RemoteProtocolError -> UNCERTAIN, 1 attempt
        proto_calls = 0

        def proto_err(request: httpx.Request) -> httpx.Response:
            nonlocal proto_calls
            proto_calls += 1
            raise httpx.RemoteProtocolError("server disconnected mid-response", request=request)

        with sf() as db:
            j_proto = MockJob(
                project_id=pid,
                queue_name=EXECUTION_QUEUE,
                payload_json=json.dumps({"mock_endpoint_url": "http://mock.local/order"}),
                has_business_side_effects=True,
                created_by=uid,
            )
            db.add(j_proto)
            db.commit()
            j_proto_id = j_proto.id

        res_proto = execute_mock_execution_job(
            j_proto_id,
            session_factory=sf,
            http_client=httpx.AsyncClient(transport=httpx.MockTransport(proto_err)),
        )
        assert res_proto == "uncertain"
        assert proto_calls == 1

        # 3) Side-effect + NO idempotency + HTTP 504 (gateway timeout) -> UNCERTAIN, 1 attempt
        gw_calls = 0

        def gw_504(_request: httpx.Request) -> httpx.Response:
            nonlocal gw_calls
            gw_calls += 1
            return httpx.Response(504, json={"error": "gateway timeout"})

        with sf() as db:
            j_gw = MockJob(
                project_id=pid,
                queue_name=EXECUTION_QUEUE,
                payload_json=json.dumps({"mock_endpoint_url": "http://mock.local/order"}),
                has_business_side_effects=True,
                created_by=uid,
            )
            db.add(j_gw)
            db.commit()
            j_gw_id = j_gw.id

        res_gw = execute_mock_execution_job(
            j_gw_id,
            session_factory=sf,
            http_client=httpx.AsyncClient(transport=httpx.MockTransport(gw_504)),
        )
        assert res_gw == "uncertain"
        assert gw_calls == 1

        # 4) Side-effect + NO idempotency + HTTP 503 -> error, 1 attempt (no blind replay)
        s503_calls = 0

        def resp_503(_request: httpx.Request) -> httpx.Response:
            nonlocal s503_calls
            s503_calls += 1
            return httpx.Response(503, json={"error": "unavailable"})

        with sf() as db:
            j_503 = MockJob(
                project_id=pid,
                queue_name=EXECUTION_QUEUE,
                payload_json=json.dumps({"mock_endpoint_url": "http://mock.local/order"}),
                has_business_side_effects=True,
                created_by=uid,
            )
            db.add(j_503)
            db.commit()
            j_503_id = j_503.id

        res_503 = execute_mock_execution_job(
            j_503_id,
            session_factory=sf,
            http_client=httpx.AsyncClient(transport=httpx.MockTransport(resp_503)),
        )
        assert res_503 == "error"
        assert s503_calls == 1

        # 5) Side-effect + WITH idempotency key + ReadTimeout -> retries & succeeds
        idem_calls = 0
        seen_keys: list[str | None] = []

        def idem_timeout_then_ok(request: httpx.Request) -> httpx.Response:
            nonlocal idem_calls
            idem_calls += 1
            seen_keys.append(request.headers.get("Idempotency-Key"))
            if idem_calls == 1:
                raise httpx.ReadTimeout("timeout with idempotency", request=request)
            return httpx.Response(200, json={"answer": "idempotent-ok"})

        with sf() as db:
            j_idem = MockJob(
                project_id=pid,
                queue_name=EXECUTION_QUEUE,
                payload_json=json.dumps(
                    {
                        "mock_endpoint_url": "http://mock.local/order",
                        "supports_idempotency_key": True,
                    }
                ),
                has_business_side_effects=True,
                created_by=uid,
            )
            db.add(j_idem)
            db.commit()
            j_idem_id = j_idem.id

        res_idem = execute_mock_execution_job(
            j_idem_id,
            session_factory=sf,
            http_client=httpx.AsyncClient(transport=httpx.MockTransport(idem_timeout_then_ok)),
        )
        assert res_idem == "completed"
        assert idem_calls == 2
        assert seen_keys == [f"idem-{j_idem_id}", f"idem-{j_idem_id}"]
    finally:
        engine.dispose()
