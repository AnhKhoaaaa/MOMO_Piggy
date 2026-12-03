import asyncio
import json
from unittest.mock import AsyncMock, Mock

import httpx
import pytest
from botocore.exceptions import ClientError
from google import genai

from app.schemas.planner import GoalExtractionResult
from app.services.llm_gateway import LLMGateway, LLMGatewayError, LLMSettings

VALID_JSON = '{"intent":"CREATE_PLAN"}'


def make_gateway(**options) -> LLMGateway:
    settings = {
        "llm_provider": "bedrock",
        "bedrock_model_id": "us.anthropic.claude-haiku-5-5",
        "gemini_model_name": "gemini-3.5-flash-lite",
        "gemini_api_key": None,
        "llm_gemini_fallback_enabled": True,
        "llm_bedrock_timeout_seconds": 4,
        "llm_request_timeout_seconds": 5,
    }
    return LLMGateway(LLMSettings(_env_file=None, **(settings | options)))


async def generate(gateway: LLMGateway, *, allow_fallback: bool = True) -> GoalExtractionResult:
    return await gateway.generate_structured(
        system="Extract goals",
        prompt="User input",
        response_model=GoalExtractionResult,
        allow_fallback=allow_fallback,
    )


async def test_bedrock_uses_converse_json_schema_and_validates_the_response() -> None:
    gateway = make_gateway()
    gateway._bedrock_client = Mock()
    gateway._bedrock_client.converse.return_value = {
        "output": {"message": {"content": [{"text": VALID_JSON}]}},
    }

    result = await generate(gateway)

    request = gateway._bedrock_client.converse.call_args.kwargs
    schema = json.loads(request["outputConfig"]["textFormat"]["structure"]["jsonSchema"]["schema"])
    goal_schema = schema["$defs"]["ExtractedGoal"]
    assert request["modelId"] == "us.anthropic.claude-haiku-5-5"
    assert schema["additionalProperties"] is False
    assert goal_schema["additionalProperties"] is False
    assert set(goal_schema["required"]) == set(goal_schema["properties"])
    assert "exclusiveMinimum" not in goal_schema["properties"]["target_amount_vnd"]["anyOf"][0]
    assert result.intent == "CREATE_PLAN"


async def test_invalid_json_structure_is_retried_once() -> None:
    gateway = make_gateway()
    gateway._bedrock = AsyncMock(side_effect=[
        '{"intent":"CREATE_PLAN","existing_savings_vnd":"5000000"}',
        VALID_JSON,
    ])

    result = await generate(gateway)

    assert result.intent == "CREATE_PLAN"
    assert gateway._bedrock.await_count == 2
    assert gateway._bedrock.call_args.args[1].startswith("User input\n\n")


async def test_invalid_responses_exhaust_one_retry_without_reporting_raw_content() -> None:
    gateway = make_gateway()
    gateway._bedrock = AsyncMock(return_value="Invalid response with confidential text")

    with pytest.raises(LLMGatewayError, match=r"^Structured inference failed \(bedrock: ValidationError\)$"):
        await generate(gateway)

    assert gateway._bedrock.await_count == 2


@pytest.mark.parametrize("error_code", ["ThrottlingException", "ResourceNotFoundException"])
async def test_bedrock_error_falls_back_with_the_same_schema(error_code: str) -> None:
    gateway = make_gateway(gemini_api_key="test-key")
    gateway._bedrock = AsyncMock(side_effect=ClientError(
        {"Error": {"Code": error_code}},
        "Converse",
    ))
    gateway._gemini = AsyncMock(return_value=VALID_JSON)

    assert (await generate(gateway)).intent == "CREATE_PLAN"
    assert gateway._gemini.call_args.args == gateway._bedrock.call_args.args


@pytest.mark.parametrize("provider", ["openai", "bedrock"])
async def test_primary_timeout_starts_gemini(provider) -> None:
    gateway = make_gateway(
        llm_provider=provider,
        gemini_api_key="test-key",
        llm_bedrock_timeout_seconds=0.02,
        llm_openai_timeout_seconds=0.02,
        llm_request_timeout_seconds=1,
    )
    primary_cancelled = asyncio.Event()

    async def slow_primary(*args):
        try:
            await asyncio.Event().wait()
        finally:
            primary_cancelled.set()

    setattr(gateway, f"_{provider}", slow_primary)
    gateway._gemini = AsyncMock(return_value=VALID_JSON)

    assert (await generate(gateway)).intent == "CREATE_PLAN"
    assert primary_cancelled.is_set()
    gateway._gemini.assert_awaited_once()


async def test_gemini_fallback_respects_total_budget() -> None:
    gateway = make_gateway(
        gemini_api_key="test-key",
        llm_bedrock_timeout_seconds=0.02,
        llm_request_timeout_seconds=0.06,
    )

    async def never_finishes(*args):
        await asyncio.Event().wait()

    gateway._bedrock = never_finishes
    gateway._gemini = AsyncMock(side_effect=never_finishes)

    with pytest.raises(LLMGatewayError, match="gemini: TimeoutError"):
        await generate(gateway)

    gateway._gemini.assert_awaited_once()


async def test_gemini_request_is_schema_constrained(monkeypatch: pytest.MonkeyPatch) -> None:
    gateway = make_gateway(llm_provider="gemini", gemini_api_key="test-key")
    requests = []

    def respond(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json={
            "id": "test",
            "status": "completed",
            "steps": [{"type": "model_output", "content": [{"type": "text", "text": VALID_JSON}]}],
        })

    client_factory = genai.Client

    def make_client(*, api_key, http_options):
        http_options.async_client_args = {"transport": httpx.MockTransport(respond)}
        return client_factory(api_key=api_key, http_options=http_options)

    monkeypatch.setattr("app.services.llm_gateway.genai.Client", make_client)

    assert (await generate(gateway)).intent == "CREATE_PLAN"

    assert len(requests) == 1
    request = json.loads(requests[0].content)
    assert request["response_format"]["mime_type"] == "application/json"
    from app.services.llm_gateway import _gemini_schema
    assert request["response_format"]["schema"] == _gemini_schema(GoalExtractionResult.model_json_schema())
    assert request["store"] is False


async def test_smoke_check_can_isolate_bedrock() -> None:
    gateway = make_gateway(gemini_api_key="test-key")
    gateway._bedrock = AsyncMock(side_effect=TimeoutError)
    gateway._gemini = AsyncMock(return_value=VALID_JSON)

    with pytest.raises(LLMGatewayError, match="bedrock: TimeoutError"):
        await generate(gateway, allow_fallback=False)

    gateway._gemini.assert_not_called()


@pytest.mark.parametrize("status_code", [400, 401, 429, 503])
async def test_interactions_http_errors_are_converted_to_gateway_errors(
    monkeypatch: pytest.MonkeyPatch, status_code: int,
) -> None:
    gateway = make_gateway(llm_provider="gemini", gemini_api_key="test-key")
    client_factory = genai.Client

    def make_client(*, api_key, http_options):
        http_options.async_client_args = {"transport": httpx.MockTransport(
            lambda _: httpx.Response(status_code, json={
                "error": {"message": "Provider detail must stay private", "code": "provider_error"},
            })
        )}
        return client_factory(api_key=api_key, http_options=http_options)

    monkeypatch.setattr("app.services.llm_gateway.genai.Client", make_client)
    with pytest.raises(LLMGatewayError, match=f"gemini: HTTP {status_code}") as failure:
        await generate(gateway)
    assert "Provider detail" not in str(failure.value)


def test_bedrock_tool_decision_schema_uses_supported_union():
    from app.services.agent_orchestrator import AgentDecision
    from app.services.llm_gateway import _bedrock_schema

    schema = _bedrock_schema(AgentDecision.model_json_schema())
    action = schema["properties"]["action"]
    assert "anyOf" in action and "oneOf" not in action
    assert "discriminator" not in action
    assert schema["$defs"]["NegotiateTradeoffs"]["additionalProperties"] is False


async def test_meta_posts_schema_and_never_calls_other_providers(monkeypatch):
    gateway = make_gateway(llm_provider="meta", meta_api_key="test-meta-key")
    gateway._bedrock = AsyncMock()
    gateway._gemini = AsyncMock()

    def handle(request):
        assert str(request.url) == "https://api.meta.ai/v1/chat/completions"
        assert request.headers["Authorization"] == "Bearer test-meta-key"
        payload = json.loads(request.content)
        assert payload["model"] == "muse-spark-1.3"
        assert payload["reasoning_effort"] == "minimal"
        schema = payload["response_format"]["json_schema"]["schema"]
        assert "goals" in schema["required"]
        assert payload["response_format"]["json_schema"]["strict"] is True
        return httpx.Response(200, json={
            "choices": [{"finish_reason": "stop", "message": {"content": VALID_JSON}}],
        })

    client_type = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kwargs: client_type(
        transport=httpx.MockTransport(handle), **kwargs,
    ))
    assert (await generate(gateway)).intent == "CREATE_PLAN"
    gateway._bedrock.assert_not_awaited()
    gateway._gemini.assert_not_awaited()


@pytest.mark.parametrize("status, envelope, reason", [
    (401, {"error": {"message": "confidential upstream error"}}, "HTTP 401"),
    (503, {"error": {"message": "confidential upstream error"}}, "HTTP 503"),
    (200, {"choices": []}, "LLMGatewayError"),
    (200, {"choices": [{"finish_reason": "length", "message": {"content": VALID_JSON}}]}, "LLMGatewayError"),
    (200, {"choices": [{"finish_reason": "stop", "message": {"content": None}}]}, "LLMGatewayError"),
])
async def test_meta_normalizes_errors_and_rejects_incomplete_output(
    monkeypatch, status, envelope, reason,
):
    gateway = make_gateway(llm_provider="meta", meta_api_key="test-meta-key")
    client_type = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kwargs: client_type(
        transport=httpx.MockTransport(lambda request: httpx.Response(status, json=envelope)),
        **kwargs,
    ))
    with pytest.raises(LLMGatewayError) as error:
        await generate(gateway)
    assert reason in str(error.value)
    assert "confidential" not in str(error.value)
    assert "test-meta-key" not in str(error.value)


async def test_meta_requires_its_own_key():
    gateway = make_gateway(llm_provider="meta", meta_api_key=None)
    with pytest.raises(LLMGatewayError, match="meta: LLMGatewayError"):
        await generate(gateway)


@pytest.mark.parametrize("first_status, first_choice", [
    (503, None),
    (200, {"finish_reason": "length", "message": {"content": ""}}),
])
async def test_meta_recovers_once_within_request_deadline(monkeypatch, first_status, first_choice):
    gateway = make_gateway(llm_provider="meta", meta_api_key="test-key")
    budgets = []
    def handler(request):
        budgets.append(json.loads(request.content)["max_tokens"])
        if len(budgets) == 1:
            return httpx.Response(first_status, json={"choices": [first_choice]}, headers={"retry-after": "0"})
        return httpx.Response(200, json={"choices": [
            {"finish_reason": "stop", "message": {"content": VALID_JSON}},
        ]})
    client_type = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kwargs: client_type(
        transport=httpx.MockTransport(handler), **kwargs,
    ))
    assert (await generate(gateway)).intent == "CREATE_PLAN"
    assert len(budgets) == 2
    assert budgets[1] == budgets[0] * (2 if first_status == 200 else 1)


async def test_gemini_transient_error_retries_once_with_same_schema(monkeypatch):
    gateway = make_gateway(llm_provider="gemini", gemini_api_key="test-key")
    calls = []
    factory = genai.Client

    def make_client(*, api_key, http_options):
        def handler(request):
            calls.append(request)
            if len(calls) == 1:
                return httpx.Response(503, json={"error": {"message": "temporary"}}, headers={"retry-after": "0"})
            return httpx.Response(200, json={"id": "test", "status": "completed",
                "steps": [{"type": "model_output", "content": [{"type": "text", "text": VALID_JSON}]}]})
        http_options.async_client_args = {"transport": httpx.MockTransport(handler)}
        return factory(api_key=api_key, http_options=http_options)

    monkeypatch.setattr("app.services.llm_gateway.genai.Client", make_client)
    assert (await generate(gateway)).intent == "CREATE_PLAN"
    assert len(calls) == 2
    assert json.loads(calls[0].content) == json.loads(calls[1].content)


async def test_openai_responses_uses_strict_schema_and_stays_primary_on_success(monkeypatch):
    gateway = make_gateway(llm_provider="openai", openai_api_key="test-openai-key", gemini_api_key="test-gemini-key")
    gateway._gemini = AsyncMock()
    gateway._bedrock = AsyncMock()
    calls = []

    def handle(request):
        assert str(request.url) == "https://api.openai.com/v1/responses"
        assert request.headers["Authorization"] == "Bearer test-openai-key"
        payload = json.loads(request.content)
        calls.append(payload)
        assert payload["model"] == "gpt-5.4-mini"
        assert payload["reasoning"] == {"effort": "low"}
        assert payload["store"] is False
        fmt = payload["text"]["format"]
        assert fmt["type"] == "json_schema" and fmt["strict"] is True
        schema = fmt["schema"]
        goal = schema["$defs"]["ExtractedGoal"]
        assert set(schema["required"]) == set(schema["properties"])
        assert set(goal["required"]) == set(goal["properties"])
        assert "default" not in goal["properties"]["target_amount_vnd"]
        if len(calls) == 1:
            return httpx.Response(429, headers={"retry-after": "0"})
        return httpx.Response(200, json={"status": "completed", "output": [
            {"type": "reasoning"},
            {"type": "message", "content": [{"type": "output_text", "text": VALID_JSON}]},
        ]})

    client_type = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kwargs: client_type(
        transport=httpx.MockTransport(handle), **kwargs,
    ))
    assert (await generate(gateway)).intent == "CREATE_PLAN"
    assert len(calls) == 2 and calls[0] == calls[1]
    gateway._bedrock.assert_not_awaited()
    gateway._gemini.assert_not_awaited()


@pytest.mark.parametrize("status, envelope, reason", [
    (401, {"error": {"message": "confidential upstream error"}}, "HTTP 401"),
    (200, {"status": "incomplete", "output": []}, "LLMGatewayError"),
    (200, {"status": "completed", "output": [
        {"type": "message", "content": [{"type": "refusal", "refusal": "confidential text"}]},
    ]}, "LLMGatewayError"),
])
async def test_openai_normalizes_auth_errors_and_unusable_output(monkeypatch, status, envelope, reason):
    gateway = make_gateway(llm_provider="openai", openai_api_key="test-openai-key", gemini_api_key="test-gemini-key")
    gateway._gemini = AsyncMock()
    client_type = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kwargs: client_type(
        transport=httpx.MockTransport(lambda request: httpx.Response(status, json=envelope)),
        **kwargs,
    ))
    with pytest.raises(LLMGatewayError, match=f"openai: {reason}") as error:
        await generate(gateway, allow_fallback=False)
    assert "confidential" not in str(error.value)
    gateway._gemini.assert_not_awaited()


async def test_openai_without_credentials_uses_configured_gemini() -> None:
    gateway = make_gateway(llm_provider="openai", openai_api_key=None, gemini_api_key="test-key")
    gateway._bedrock = AsyncMock()
    gateway._gemini = AsyncMock(return_value=VALID_JSON)

    assert (await generate(gateway)).intent == "CREATE_PLAN"
    gateway._gemini.assert_awaited_once()
    gateway._bedrock.assert_not_awaited()


async def test_bedrock_does_not_use_gemini_without_explicit_opt_in():
    gateway = make_gateway(gemini_api_key="test-gemini-key", llm_gemini_fallback_enabled=False)
    gateway._bedrock = AsyncMock(side_effect=LLMGatewayError("test"))
    gateway._gemini = AsyncMock()
    with pytest.raises(LLMGatewayError, match="bedrock: LLMGatewayError"):
        await generate(gateway)
    gateway._gemini.assert_not_awaited()


async def test_openai_auth_error_uses_gemini_and_records_actual_provider(monkeypatch):
    from app.services.turn_trace import CURRENT_TRACE, TurnTrace
    gateway = make_gateway(llm_provider="openai", openai_api_key="test-openai-key", gemini_api_key="test-gemini-key")
    gateway._gemini = AsyncMock(return_value=VALID_JSON)
    client_type = httpx.AsyncClient
    requests = []
    def rejected(request):
        requests.append(request)
        return httpx.Response(401, json={"error": {"message": "private upstream detail"}})
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kwargs: client_type(transport=httpx.MockTransport(rejected), **kwargs))
    trace = TurnTrace()
    token = CURRENT_TRACE.set(trace)
    try:
        assert (await generate(gateway)).intent == "CREATE_PLAN"
    finally:
        CURRENT_TRACE.reset(token)
    assert len(requests) == 1
    gateway._gemini.assert_awaited_once()
    call = trace.calls[0]
    assert call['provider'] == 'gemini' and call['fallback_used'] is True
    assert [(a['provider'], a['status']) for a in call['attempts']] == [('openai', 'failed'), ('gemini', 'ok')]


async def test_both_providers_unavailable_reports_failure_without_private_details(monkeypatch):
    gateway = make_gateway(llm_provider="openai", openai_api_key="test-openai-key", gemini_api_key="test-gemini-key")
    client_type = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kwargs: client_type(
        transport=httpx.MockTransport(lambda request: httpx.Response(401, json={"error": {"message": "private detail"}})), **kwargs))
    response = httpx.Response(402, request=httpx.Request('POST', 'https://example.com/gemini'))
    gateway._gemini = AsyncMock(side_effect=httpx.HTTPStatusError('private detail', request=response.request, response=response))
    with pytest.raises(LLMGatewayError, match='openai: HTTP 401, gemini: HTTP 402') as error:
        await generate(gateway)
    assert 'private' not in str(error.value)
    gateway._gemini.assert_awaited_once()


def test_gemini_schema_removes_grammar_bounds_without_losing_named_properties():
    from copy import deepcopy
    from app.services.llm_gateway import _gemini_schema
    original = {"type": "object", "properties": {
        "title": {"type": "string", "maxLength": 200},
        "amount": {"type": "integer", "minimum": 1, "maximum": 10**15},
    }, "required": ["title", "amount"], "$defs": {"title": {"type": "string", "pattern": "[a-z]+"}}}
    before = deepcopy(original)
    adapted = _gemini_schema(original)
    assert adapted['properties'] == {'title': {'type': 'string'}, 'amount': {'type': 'integer'}}
    assert adapted['required'] == ['title', 'amount']
    assert adapted['$defs'] == {'title': {'type': 'string'}}
    assert original == before


async def test_original_numeric_validation_still_rejects_invalid_gemini_money():
    from pydantic import BaseModel, Field, StrictInt
    class Amount(BaseModel):
        amount: StrictInt = Field(gt=0, le=100)
    gateway = make_gateway(llm_provider='gemini', gemini_api_key='test-key')
    gateway._gemini = AsyncMock(return_value='{"amount":-1}')
    with pytest.raises(LLMGatewayError, match='ValidationError'):
        await gateway.generate_structured(system='Extract amount', prompt='Test', response_model=Amount)
    assert gateway._gemini.await_count == 2


def test_gemini_discriminated_tool_tags_are_enforced_as_single_value_enums():
    from app.services.llm_gateway import _gemini_schema
    from app.services.semantic_router import ARGUMENT_MODELS, SemanticDecision
    schema = _gemini_schema(SemanticDecision.model_json_schema())
    for name, model in ARGUMENT_MODELS.items():
        tag = schema['$defs'][model.__name__]['properties']['tool']
        assert tag['enum'] == [name]
        assert 'const' not in tag


def test_unknown_planner_argument_tag_is_rejected_not_silently_discarded():
    from pydantic import ValidationError
    from app.services.semantic_router import SemanticDecision
    with pytest.raises(ValidationError, match='union_tag_invalid'):
        SemanticDecision.model_validate({'action':'delegate_planner', 'arguments':{'tool':'delegate_planner'}})
    assert SemanticDecision.model_validate({'action':'delegate_planner','arguments':None}).arguments is None
