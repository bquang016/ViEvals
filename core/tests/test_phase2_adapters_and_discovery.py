"""Phase 2 Core tests: SSRF guard, REST/Langflow adapters, 5-provider dynamic discovery."""

from __future__ import annotations

import json

import httpx
import pytest

from vieval_core.capabilities import AdapterCapabilities
from vieval_core.network_guard import NetworkPolicy, NetworkPolicyError, validate_destination_url
from vieval_core.provider_adapters import DynamicProviderClient
from vieval_core.target_adapters import (
    LangflowTargetAdapter,
    LangflowTargetConfig,
    RestTargetAdapter,
    RestTargetConfig,
)


def test_network_guard_blocks_metadata_dns_rebinding_and_external_cloud() -> None:
    policy = NetworkPolicy(
        allow_external_cloud=False,
        allowed_origins=["http://127.0.0.1:7860"],
    )

    # Cloud metadata strictly blocked
    for meta_url in (
        "http://169.254.169.254/latest/meta-data/",
        "http://metadata.google.internal/computeMetadata/v1/",
    ):
        with pytest.raises(NetworkPolicyError):
            validate_destination_url(meta_url, policy=policy, is_mock_transport=False)

    # DNS rebinding to link-local IP blocked
    with pytest.raises(NetworkPolicyError, match="forbidden"):
        validate_destination_url(
            "http://evil.rebind.local/api",
            policy=policy,
            is_mock_transport=False,
            resolver=lambda _h, _p: ["169.254.169.254"],
        )

    # External cloud blocked under $0 local-first policy
    with pytest.raises(NetworkPolicyError, match="local-first"):
        validate_destination_url(
            "https://api.openai.com/v1/models",
            policy=policy,
            is_mock_transport=False,
            resolver=lambda _h, _p: ["104.18.7.192"],
        )

    # Explicitly allowlisted local origin permitted
    ok = validate_destination_url(
        "http://127.0.0.1:7860/api/v1/run/flow1",
        policy=policy,
        is_mock_transport=False,
        resolver=lambda _h, _p: ["127.0.0.1"],
    )
    assert ok == "http://127.0.0.1:7860/api/v1/run/flow1"


async def test_rest_and_langflow_target_adapters_with_mock_transport() -> None:
    # 1) REST adapter: dot-path extraction, redirect block, safe retry
    calls = 0

    def rest_handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        assert request.headers.get("Authorization") == "Bearer syn-token-123"
        if calls == 1:
            return httpx.Response(503, json={"error": "temp"})
        return httpx.Response(200, json={"data": {"reply": "Hello from REST"}})

    rest_adapter = RestTargetAdapter(
        config=RestTargetConfig(
            endpoint_url="http://127.0.0.1:8199/chat",
            auth_type="bearer",
            response_text_path="data.reply",
            max_retries=2,
        ),
        secret_value="syn-token-123",
        client=httpx.AsyncClient(transport=httpx.MockTransport(rest_handler)),
    )
    res = await rest_adapter.invoke(payload={"input": "hi"}, session_id="s-1")
    assert res.error_code is None
    assert res.response_text == "Hello from REST"
    assert "trace_missing" in res.missing_evidence_flags
    assert calls == 2

    # Redirect blocked
    redir_adapter = RestTargetAdapter(
        config=RestTargetConfig(endpoint_url="http://127.0.0.1:8199/redir"),
        client=httpx.AsyncClient(
            transport=httpx.MockTransport(
                lambda _r: httpx.Response(302, headers={"Location": "http://evil.example/"})
            )
        ),
    )
    redir_res = await redir_adapter.invoke(payload={"input": "hi"}, session_id="s-2")
    assert redir_res.error_code == "REDIRECT_BLOCKED"

    # Side-effect timeout never replayed
    se_calls = 0

    def timeout_fn(req: httpx.Request) -> httpx.Response:
        nonlocal se_calls
        se_calls += 1
        raise httpx.ReadTimeout("timeout", request=req)

    se_adapter = RestTargetAdapter(
        config=RestTargetConfig(
            endpoint_url="http://127.0.0.1:8199/order",
            max_retries=3,
            capabilities=AdapterCapabilities(
                has_business_side_effects=True, supports_idempotency_key=False
            ),
        ),
        client=httpx.AsyncClient(transport=httpx.MockTransport(timeout_fn)),
    )
    se_res = await se_adapter.invoke(payload={"input": "buy"}, session_id="s-3")
    assert se_res.error_code == "SIDE_EFFECT_OUTCOME_UNCERTAIN"
    assert se_calls == 1

    # 2) Langflow adapter (/api/v1/run/{flow_id}, FoodGo-shaped payload)
    def lf_handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/api/v1/run/foodgo-flow-01"
        assert json.loads(request.content)["input_value"] == "đặt phở bò"
        assert json.loads(request.content)["session_id"] == "s-lf"
        assert request.headers.get("x-api-key") == "syn-lf-key"
        return httpx.Response(
            200,
            json={
                "session_id": "lf-sess-99",
                "outputs": [
                    {
                        "outputs": [
                            {
                                "results": {"message": {"text": "Đơn hàng phở bò đã ghi nhận"}},
                                "logs": {"steps": ["intent", "menu_lookup"]},
                            }
                        ]
                    }
                ],
            },
        )

    lf_adapter = LangflowTargetAdapter(
        config=LangflowTargetConfig(
            base_url="http://127.0.0.1:7860",
            flow_id="foodgo-flow-01",
            auth_type="x_api_key",
        ),
        secret_value="syn-lf-key",
        client=httpx.AsyncClient(transport=httpx.MockTransport(lf_handler)),
    )
    lf_res = await lf_adapter.invoke(payload={"text": "đặt phở bò"}, session_id="s-lf")
    assert lf_res.error_code is None
    assert lf_res.response_text == "Đơn hàng phở bò đã ghi nhận"
    assert lf_res.session_id == "lf-sess-99"
    assert lf_res.normalized_trace == {"steps": ["intent", "menu_lookup"]}
    assert lf_res.missing_evidence_flags == []


async def test_five_first_class_providers_dynamic_discovery_and_edge_cases() -> None:
    # 1) OpenAI
    openai_client = DynamicProviderClient(
        provider_type="openai",
        api_key="syn-openai",
        client=httpx.AsyncClient(
            transport=httpx.MockTransport(
                lambda r: httpx.Response(
                    200,
                    json={
                        "data": [
                            {"id": "gpt-4o-mini", "owned_by": "openai"},
                            {"id": "text-embedding-3-small", "owned_by": "openai"},
                            {"id": "gpt-4o-mini", "owned_by": "openai"},  # duplicate
                        ]
                    },
                )
            )
        ),
    )
    o_res = await openai_client.list_models()
    assert o_res.status == "ok"
    assert [m.model_id for m in o_res.models] == ["gpt-4o-mini", "text-embedding-3-small"]
    assert o_res.models[0].judge_eligible is True
    assert o_res.models[1].judge_eligible is False

    # 2) Anthropic with cursor pagination + headers
    def anthropic_handler(req: httpx.Request) -> httpx.Response:
        assert req.headers.get("x-api-key") == "syn-anth"
        assert req.headers.get("anthropic-version") == "2023-06-01"
        if req.url.params.get("after_id") == "claude-1":
            return httpx.Response(
                200,
                json={
                    "data": [{"id": "claude-2", "display_name": "Claude 2"}],
                    "has_more": False,
                },
            )
        return httpx.Response(
            200,
            json={
                "data": [{"id": "claude-1", "display_name": "Claude 1"}],
                "has_more": True,
                "last_id": "claude-1",
            },
        )

    anth_client = DynamicProviderClient(
        provider_type="anthropic",
        api_key="syn-anth",
        client=httpx.AsyncClient(transport=httpx.MockTransport(anthropic_handler)),
    )
    a_res = await anth_client.list_models()
    assert a_res.status == "ok"
    assert a_res.pages_fetched == 2
    assert [m.model_id for m in a_res.models] == ["claude-1", "claude-2"]

    # 3) Gemini with nextPageToken + supportedGenerationMethods
    def gemini_handler(req: httpx.Request) -> httpx.Response:
        assert req.headers.get("x-goog-api-key") == "syn-gem"
        if req.url.params.get("pageToken") == "p2":
            return httpx.Response(
                200,
                json={
                    "models": [
                        {
                            "name": "models/embedding-001",
                            "displayName": "Embedding 001",
                            "supportedGenerationMethods": ["embedContent"],
                        }
                    ]
                },
            )
        return httpx.Response(
            200,
            json={
                "models": [
                    {
                        "name": "models/gemini-2.0-flash",
                        "displayName": "Gemini 2.0 Flash",
                        "supportedGenerationMethods": ["generateContent"],
                    }
                ],
                "nextPageToken": "p2",
            },
        )

    gem_client = DynamicProviderClient(
        provider_type="gemini",
        api_key="syn-gem",
        client=httpx.AsyncClient(transport=httpx.MockTransport(gemini_handler)),
    )
    g_res = await gem_client.list_models()
    assert g_res.status == "ok"
    assert g_res.pages_fetched == 2
    assert g_res.models[0].model_id == "gemini-2.0-flash"
    assert g_res.models[0].judge_eligible is True
    assert g_res.models[1].model_id == "embedding-001"
    assert g_res.models[1].judge_eligible is False

    # 4) DeepSeek first-class
    ds_client = DynamicProviderClient(
        provider_type="deepseek",
        api_key="syn-ds",
        client=httpx.AsyncClient(
            transport=httpx.MockTransport(
                lambda r: (
                    httpx.Response(
                        200,
                        json={
                            "data": [
                                {"id": "deepseek-chat", "owned_by": "deepseek"},
                                {"id": "deepseek-reasoner", "owned_by": "deepseek"},
                            ]
                        },
                    )
                    if r.url.path == "/models"
                    else httpx.Response(404)
                )
            )
        ),
    )
    d_res = await ds_client.list_models()
    assert d_res.status == "ok"
    assert [m.model_id for m in d_res.models] == ["deepseek-chat", "deepseek-reasoner"]

    # 5) OpenAI-compatible: avoid duplicate /v1 & handle 404 as unsupported
    compat_client = DynamicProviderClient(
        provider_type="openai_compatible",
        base_url="http://127.0.0.1:11434/v1",
        client=httpx.AsyncClient(
            transport=httpx.MockTransport(
                lambda r: httpx.Response(404) if r.url.path == "/v1/models" else httpx.Response(500)
            )
        ),
    )
    c_res = await compat_client.list_models()
    assert c_res.status == "unsupported"

    # Error cases: 401, 429, empty, malformed, timeout
    for code, expected in ((401, "auth_failed"), (429, "rate_limited")):
        err_client = DynamicProviderClient(
            provider_type="openai",
            client=httpx.AsyncClient(
                transport=httpx.MockTransport(lambda _r, c=code: httpx.Response(c))
            ),
        )
        assert (await err_client.list_models()).status == expected

    empty_client = DynamicProviderClient(
        provider_type="openai",
        client=httpx.AsyncClient(
            transport=httpx.MockTransport(lambda _r: httpx.Response(200, json={"data": []}))
        ),
    )
    assert (await empty_client.list_models()).status == "empty"

    bad_client = DynamicProviderClient(
        provider_type="openai",
        client=httpx.AsyncClient(
            transport=httpx.MockTransport(lambda _r: httpx.Response(200, json={"wrong": 1}))
        ),
    )
    assert (await bad_client.list_models()).status == "malformed_response"

    # Fee warning required for minimal_probe & $0 cloud block without mock transport
    fee_outcome, _ = await ds_client.health_check(
        mode="minimal_probe", fee_warning_acknowledged=False
    )
    assert fee_outcome.status == "fee_confirmation_required"

    live_cloud_client = DynamicProviderClient(
        provider_type="deepseek",
        api_key="syn-ds",
        policy=NetworkPolicy(allow_external_cloud=False),
    )
    blocked_outcome, _ = await live_cloud_client.health_check(
        mode="minimal_probe",
        selected_model_id="deepseek-chat",
        fee_warning_acknowledged=True,
    )
    assert blocked_outcome.status == "policy_blocked"
    assert blocked_outcome.verification_level == "not_checked"


async def test_m01_minimal_probe_requires_actual_inference_not_catalog_only() -> None:
    """A01/M01 regression: GET /models alone can NEVER yield inference_verified."""
    # 1) Missing selected_model_id -> fail closed
    no_model_client = DynamicProviderClient(
        provider_type="deepseek",
        api_key="syn-ds",
        client=httpx.AsyncClient(
            transport=httpx.MockTransport(
                lambda _r: httpx.Response(200, json={"data": [{"id": "deepseek-chat"}]})
            )
        ),
    )
    out_missing, _ = await no_model_client.health_check(
        mode="minimal_probe", selected_model_id=None, fee_warning_acknowledged=True
    )
    assert out_missing.status == "model_unavailable"
    assert out_missing.error_code == "SELECTED_MODEL_REQUIRED"
    assert out_missing.verification_level == "not_checked"

    # 2) GET /models succeeds, POST /chat/completions returns 404 -> NOT inference_verified
    def catalog_only_handler(req: httpx.Request) -> httpx.Response:
        if req.method == "GET" and req.url.path == "/models":
            return httpx.Response(200, json={"data": [{"id": "deepseek-chat"}]})
        return httpx.Response(404, json={"error": "not found"})

    cat_only_client = DynamicProviderClient(
        provider_type="deepseek",
        api_key="syn-ds",
        client=httpx.AsyncClient(transport=httpx.MockTransport(catalog_only_handler)),
    )
    out_404, _ = await cat_only_client.health_check(
        mode="minimal_probe", selected_model_id="deepseek-chat", fee_warning_acknowledged=True
    )
    assert out_404.status == "model_unavailable"
    assert out_404.verification_level == "discovered"

    # 3) GET /models ok, POST /chat/completions malformed JSON -> NOT inference_verified
    def malformed_inf_handler(req: httpx.Request) -> httpx.Response:
        if req.method == "GET":
            return httpx.Response(200, json={"data": [{"id": "deepseek-chat"}]})
        return httpx.Response(200, json={"unexpected": True})

    bad_inf_client = DynamicProviderClient(
        provider_type="deepseek",
        api_key="syn-ds",
        client=httpx.AsyncClient(transport=httpx.MockTransport(malformed_inf_handler)),
    )
    out_bad, _ = await bad_inf_client.health_check(
        mode="minimal_probe", selected_model_id="deepseek-chat", fee_warning_acknowledged=True
    )
    assert out_bad.status == "unsupported"
    assert out_bad.error_code == "MALFORMED_INFERENCE_RESPONSE"
    assert out_bad.verification_level == "discovered"

    # 4) GET /models + POST /chat/completions valid inference -> inference_verified (mock_transport)
    seen_methods: list[tuple[str, str]] = []

    def full_probe_handler(req: httpx.Request) -> httpx.Response:
        seen_methods.append((req.method, req.url.path))
        if req.method == "GET" and req.url.path == "/models":
            return httpx.Response(200, json={"data": [{"id": "deepseek-chat"}]})
        if req.method == "POST" and req.url.path == "/chat/completions":
            return httpx.Response(
                200,
                json={"choices": [{"message": {"role": "assistant", "content": "ok"}}]},
            )
        return httpx.Response(404)

    ok_client = DynamicProviderClient(
        provider_type="deepseek",
        api_key="syn-ds",
        client=httpx.AsyncClient(transport=httpx.MockTransport(full_probe_handler)),
    )
    out_ok, _ = await ok_client.health_check(
        mode="minimal_probe", selected_model_id="deepseek-chat", fee_warning_acknowledged=True
    )
    assert out_ok.status == "healthy"
    assert out_ok.verification_level == "inference_verified"
    assert out_ok.provenance == "mock_transport"
    assert ("GET", "/models") in seen_methods
    assert ("POST", "/chat/completions") in seen_methods


async def test_m02_network_guard_destination_binding_ipv6_proxy_and_rebind() -> None:
    """A02/M02/R04 regression: IP pinning, DNS rebinding, IPv4-mapped IPv6, no proxy env."""
    from vieval_core.network_guard import build_safe_async_client

    policy = NetworkPolicy(
        allow_external_cloud=False,
        allowed_origins=["http://local-synth.internal:7860"],
    )

    # Reject IPv4-mapped IPv6 metadata, URL credentials, and non-http schemes
    for bad_url in (
        "http://[::ffff:169.254.169.254]/latest/meta-data/",
        "http://user:pass@local-synth.internal:7860/api",
        "file:///etc/passwd",
        "gopher://127.0.0.1:6379/",
    ):
        with pytest.raises(NetworkPolicyError):
            validate_destination_url(bad_url, policy=policy, is_mock_transport=False)

    # PinnedNetworkTransport binds connect host to resolved IP, preserves Host, disables trust_env
    captured: list[tuple[str, str | None]] = []
    dns_answers = iter([["127.0.0.1"], ["169.254.169.254"]])

    class _CaptureTransport(httpx.AsyncBaseTransport):
        async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
            captured.append((request.url.host, request.headers.get("host")))
            return httpx.Response(200, json={"ok": True})

    client = build_safe_async_client(
        policy=policy,
        resolver=lambda _h, _p: next(dns_answers),
        inner_transport=_CaptureTransport(),
    )
    assert client._trust_env is False  # noqa: SLF001
    async with client:
        resp = await client.get("http://local-synth.internal:7860/api/v1/health")
        assert resp.status_code == 200
        assert captured == [("127.0.0.1", "local-synth.internal:7860")]

        # Second call where DNS rebinds to metadata IP -> blocked before reaching transport!
        with pytest.raises(NetworkPolicyError, match="forbidden"):
            await client.get("http://local-synth.internal:7860/api/v1/health")


def test_m04_credential_safe_target_config_rejects_embedded_secrets() -> None:
    """A04/M04 regression: reject credentials in URL, headers, templates, tweaks, extras."""
    from pydantic import ValidationError

    # Valid non-secret headers & mappings preserved
    ok_cfg = RestTargetConfig(
        endpoint_url="http://127.0.0.1:8199/v1/chat",
        static_headers={"Accept": "application/json", "X-Request-Source": "vieval-qa"},
        input_template={"message": "{{input}}", "session_id": "{{session_id}}"},
    )
    assert ok_cfg.static_headers["X-Request-Source"] == "vieval-qa"

    for bad_kwargs in (
        {"endpoint_url": "http://admin:secret@127.0.0.1:8199/v1/chat"},
        {"endpoint_url": "http://127.0.0.1:8199/v1/chat?api_key=syn-12345"},
        {
            "endpoint_url": "http://127.0.0.1:8199/v1/chat",
            "static_headers": {"Authorization": "Bearer syn-token-12345"},
        },
        {
            "endpoint_url": "http://127.0.0.1:8199/v1/chat",
            "static_headers": {"X-Custom": "Bearer syn-token-12345"},
        },
        {
            "endpoint_url": "http://127.0.0.1:8199/v1/chat",
            "input_template": {"message": "{{input}}", "token": "syn-secret"},
        },
        {
            "endpoint_url": "http://127.0.0.1:8199/v1/chat",
            "extra_sensitive_field": "sk-1234567890abcdef",
        },
    ):
        with pytest.raises(ValidationError):
            RestTargetConfig.model_validate(bad_kwargs)

    with pytest.raises(ValidationError):
        LangflowTargetConfig.model_validate(
            {
                "base_url": "http://127.0.0.1:7860",
                "flow_id": "flow-1",
                "tweaks": {"OpenAIModel-1": {"api_key": "sk-1234567890abcdef"}},
            }
        )


async def test_fh01_all_five_providers_strict_inference_response_validation() -> None:
    """FH01/IA05: positive & negative mock POST validation across all 5 provider types."""
    provider_cases: list[
        tuple[
            str,
            str,
            str,
            dict[str, object],
            list[dict[str, object]],
            list[dict[str, object]],
        ]
    ] = [
        (
            "openai",
            "https://api.openai.com/v1",
            "gpt-4o-mini",
            {"data": [{"id": "gpt-4o-mini"}]},
            [
                {
                    "model": "gpt-4o-mini-2024-07-18",
                    "choices": [{"message": {"role": "assistant", "content": "pong"}}],
                }
            ],
            [
                {"choices": [{}]},
                {"choices": [None]},
                {"choices": [{"message": {"role": "assistant", "content": "   "}}]},
                {"choices": [{"message": {"role": "assistant", "content": "ok"}}, "bad"]},
                {
                    "error": {"message": "bad"},
                    "choices": [{"message": {"role": "assistant", "content": "ok"}}],
                },
                {
                    "model": "different-model",
                    "choices": [{"message": {"role": "assistant", "content": "ok"}}],
                },
            ],
        ),
        (
            "anthropic",
            "https://api.anthropic.com",
            "claude-3-5-haiku",
            {"data": [{"id": "claude-3-5-haiku"}]},
            [
                {
                    "type": "message",
                    "role": "assistant",
                    "model": "claude-3-5-haiku-20241022",
                    "content": [{"type": "text", "text": "pong"}],
                }
            ],
            [
                {"content": [{}]},
                {"content": [None]},
                {"content": [{"type": "text", "text": ""}]},
                {"type": "error", "content": [{"type": "text", "text": "err"}]},
                {
                    "type": "message",
                    "model": "other-claude",
                    "content": [{"type": "text", "text": "pong"}],
                },
            ],
        ),
        (
            "gemini",
            "https://generativelanguage.googleapis.com",
            "gemini-2.0-flash",
            {
                "models": [
                    {
                        "name": "models/gemini-2.0-flash",
                        "supportedGenerationMethods": ["generateContent"],
                    }
                ]
            },
            [
                {
                    "modelVersion": "gemini-2.0-flash",
                    "candidates": [{"content": {"parts": [{"text": "pong"}]}}],
                }
            ],
            [
                {"candidates": [{}]},
                {"candidates": [{"content": {"parts": []}}]},
                {"candidates": [{"content": {"parts": [{"text": "   "}]}}]},
                {"candidates": [{"content": {"parts": [None]}}]},
                {
                    "modelVersion": "gemini-1.0-other",
                    "candidates": [{"content": {"parts": [{"text": "pong"}]}}],
                },
            ],
        ),
        (
            "deepseek",
            "https://api.deepseek.com",
            "deepseek-reasoner",
            {"data": [{"id": "deepseek-reasoner"}]},
            [
                {
                    "model": "deepseek-reasoner",
                    "choices": [{"message": {"role": "assistant", "reasoning_content": "ok"}}],
                }
            ],
            [
                {"choices": [{"message": {"role": "user", "content": "echo"}}]},
                {"choices": [{"message": {"role": "assistant", "content": None}}]},
                {
                    "model": "wrong-ds",
                    "choices": [{"message": {"role": "assistant", "content": "ok"}}],
                },
            ],
        ),
        (
            "openai_compatible",
            "http://127.0.0.1:11434/v1",
            "llama3.2",
            {"data": [{"id": "llama3.2"}]},
            [
                {
                    "model": "llama3.2:latest",
                    "choices": [{"message": {"role": "assistant", "content": "pong"}}],
                }
            ],
            [
                {"choices": []},
                {"choices": ["not-a-dict"]},
                {"choices": [{"message": {"content": ""}}]},
            ],
        ),
    ]

    for ptype, base_url, model_id, disc_json, valid_payloads, invalid_payloads in provider_cases:
        for ok_body in valid_payloads:
            client = DynamicProviderClient(
                provider_type=ptype,  # type: ignore[arg-type]
                base_url=base_url,
                api_key="syn-key-fh01",
                client=httpx.AsyncClient(
                    transport=httpx.MockTransport(
                        lambda req, d=disc_json, b=ok_body: (
                            httpx.Response(200, json=d)
                            if req.method == "GET"
                            else httpx.Response(200, json=b)
                        )
                    )
                ),
            )
            out, _ = await client.health_check(
                mode="minimal_probe",
                selected_model_id=model_id,
                fee_warning_acknowledged=True,
            )
            assert out.status == "healthy", f"{ptype} valid payload failed: {out}"
            assert out.verification_level == "inference_verified"
            assert out.provenance == "mock_transport"

        for bad_body in invalid_payloads:
            client = DynamicProviderClient(
                provider_type=ptype,  # type: ignore[arg-type]
                base_url=base_url,
                api_key="syn-key-fh01",
                client=httpx.AsyncClient(
                    transport=httpx.MockTransport(
                        lambda req, d=disc_json, b=bad_body: (
                            httpx.Response(200, json=d)
                            if req.method == "GET"
                            else httpx.Response(200, json=b)
                        )
                    )
                ),
            )
            out, _ = await client.health_check(
                mode="minimal_probe",
                selected_model_id=model_id,
                fee_warning_acknowledged=True,
            )
            assert out.status == "unsupported", f"{ptype} accepted invalid payload {bad_body}"
            assert out.error_code == "MALFORMED_INFERENCE_RESPONSE"
            assert out.verification_level == "discovered"


async def test_fh04_network_guard_exception_separation_mock_literal_dns_and_sni() -> None:
    """FH04/IA08: NetworkPolicyError != ValueError, mock literal/DNS checks, TLS SNI pinning."""
    from vieval_core.network_guard import build_safe_async_client

    assert not issubclass(NetworkPolicyError, ValueError)
    policy = NetworkPolicy(
        allow_external_cloud=False,
        allowed_origins=["https://local-synth.internal:8443"],
    )

    # Mock transport MUST still block forbidden literal IPs (previously swallowed as ValueError!)
    for forbidden_literal in (
        "http://169.254.169.254/latest/meta-data/",
        "http://169.254.10.20/internal",
        "http://0.0.0.0/admin",
        "http://[::ffff:169.254.169.254]/meta",
    ):
        with pytest.raises(NetworkPolicyError):
            validate_destination_url(forbidden_literal, policy=policy, is_mock_transport=True)

    # Mock transport with explicit resolver also blocks forbidden resolved DNS IPs
    with pytest.raises(NetworkPolicyError, match="forbidden"):
        validate_destination_url(
            "https://local-synth.internal:8443/v1/chat",
            policy=policy,
            is_mock_transport=True,
            resolver=lambda _h, _p: ["169.254.169.254"],
        )

    # HTTPS pinning preserves Host header AND TLS sni_hostname extension while connecting to IP
    captured_https: list[tuple[str, str | None, object]] = []

    class _HttpsCaptureTransport(httpx.AsyncBaseTransport):
        async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
            captured_https.append(
                (
                    request.url.host,
                    request.headers.get("host"),
                    request.extensions.get("sni_hostname"),
                )
            )
            return httpx.Response(200, json={"ok": True})

    client = build_safe_async_client(
        policy=policy,
        resolver=lambda _h, _p: ["127.0.0.1"],
        inner_transport=_HttpsCaptureTransport(),
    )
    assert client._trust_env is False  # noqa: SLF001
    assert client.follow_redirects is False
    async with client:
        resp = await client.get("https://local-synth.internal:8443/v1/models")
        assert resp.status_code == 200
        assert captured_https == [
            ("127.0.0.1", "local-synth.internal:8443", "local-synth.internal")
        ]


def test_fh03_custom_auth_headers_opaque_creds_auth_header_name_and_nested_urls() -> None:
    """FH03/IA07: block custom auth headers, bad auth_header_name, nested URLs/templates/tweaks."""
    from pydantic import ValidationError

    # Valid non-secret static headers and custom safe auth_header_name are preserved
    ok = RestTargetConfig(
        endpoint_url="http://127.0.0.1:8199/v1/chat",
        auth_type="api_key_header",
        auth_header_name="X-Vendor-Key",
        secret_ref_id="sec-ref-1",
        static_headers={"Accept": "application/json", "X-Tenant-Id": "tenant-a"},
        input_template={"message": "{{input}}", "max_tokens": 128, "session_id": "{{session_id}}"},
    )
    assert ok.auth_header_name == "X-Vendor-Key"
    assert ok.static_headers["X-Tenant-Id"] == "tenant-a"

    for bad_cfg in (
        # Opaque credential in custom auth header name
        {
            "endpoint_url": "http://127.0.0.1:8199/chat",
            "static_headers": {"X-Custom-Auth": "opaque-secret-value-123"},
        },
        {
            "endpoint_url": "http://127.0.0.1:8199/chat",
            "static_headers": {"X-Session-Token": "opaque-999"},
        },
        # Unsafe auth_header_name controls
        {
            "endpoint_url": "http://127.0.0.1:8199/chat",
            "auth_header_name": "Host",
        },
        {
            "endpoint_url": "http://127.0.0.1:8199/chat",
            "auth_header_name": "X-Bad\r\nInjected: 1",
        },
        # Nested credential-bearing URL inside input_template
        {
            "endpoint_url": "http://127.0.0.1:8199/chat",
            "input_template": {"callback": "https://user:pass@127.0.0.1:9000/hook"},
        },
        {
            "endpoint_url": "http://127.0.0.1:8199/chat",
            "input_template": {"nested": {"url": "http://127.0.0.1:9000/a?api_key=opaque123"}},
        },
        # Compound credential key name inside input_template
        {
            "endpoint_url": "http://127.0.0.1:8199/chat",
            "input_template": {"nested": {"custom_client_secret": "opaque-xyz"}},
        },
    ):
        with pytest.raises(ValidationError):
            RestTargetConfig.model_validate(bad_cfg)

    # Nested credential-bearing URL in Langflow tweaks
    with pytest.raises(ValidationError):
        LangflowTargetConfig.model_validate(
            {
                "base_url": "http://127.0.0.1:7860",
                "flow_id": "flow-1",
                "tweaks": {
                    "Webhook-1": {"url": "http://127.0.0.1:9999/cb?token=opaque-tweak-secret"}
                },
            }
        )
