import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import TypeAdapter, ValidationError

from app.main import app
from app.schemas.planner import (
    CashflowAnalyzeRequest,
    CashflowAnalyzeResponse,
    ExecutionDraft,
    FeasibilityResult,
    GoalExtractionResult,
    PlanExecuteRequest,
    PlanExecuteResponse,
    PlanGenerateResponse,
    PlanMemoryContext,
    PlannerStateResponse,
    SimulatedTxResult,
)


@pytest.fixture
def planner_contract():
    fixture_path = Path(__file__).with_name("fixtures") / "planner_contract.json"
    return json.loads(fixture_path.read_text(encoding="utf-8"))


@pytest.mark.parametrize(
    ("key", "schema"),
    [
        ("manual_cashflow_request", CashflowAnalyzeRequest),
        ("cashflow", CashflowAnalyzeResponse),
        ("goal_extraction", GoalExtractionResult),
        ("plan_ready", PlanGenerateResponse),
        ("over_budget", FeasibilityResult),
        ("clarification", PlanGenerateResponse),
        ("refusal", PlanGenerateResponse),
        ("plan_memory", PlanMemoryContext),
        ("execution_request", PlanExecuteRequest),
        ("execution_result", PlanExecuteResponse),
        ("state_after_reload", PlannerStateResponse),
        ("simulated_transaction", SimulatedTxResult),
    ],
)
def test_shared_fixture_matches_contract(planner_contract, key, schema):
    adapter = TypeAdapter(schema)
    result = adapter.validate_python(planner_contract[key])
    assert adapter.validate_json(adapter.dump_json(result)) == result


def test_cashflow_requires_consent_or_manual_inputs(planner_contract):
    with pytest.raises(ValidationError):
        CashflowAnalyzeRequest.model_validate({})
    with pytest.raises(ValidationError, match="manual_cashflow is required"):
        CashflowAnalyzeRequest.model_validate({"consent_granted": False})

    payload = planner_contract["manual_cashflow_request"]
    payload["manual_cashflow"]["income_stable_vnd"] = "13000000"
    request = CashflowAnalyzeRequest.model_validate(payload)
    assert request.manual_cashflow.income_stable_vnd == 13000000


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"confirm": True},
        {"draft_id": "draft_01"},
        {"draft_id": "draft_01", "confirm": False},
        {"draft_id": "draft_01", "confirm": 1},
        {"draft_id": "draft_01", "confirm": "true"},
    ],
)
def test_execute_requires_draft_and_explicit_confirmation(payload):
    response = TestClient(app).post("/api/v1/planner/sessions/sess_01/plan/plan_01/execute", json=payload)
    assert response.status_code == 422


def test_draft_rejects_inconsistent_total(planner_contract):
    draft = planner_contract["plan_ready"]["execution_draft"]
    draft["total_vnd"] += 1
    with pytest.raises(ValidationError, match="sum of transfers"):
        ExecutionDraft.model_validate(draft)


def test_planner_routes_publish_typed_responses():
    prefix = "/api/v1/planner/sessions/{session_id}"
    operations = [
        ("post", "/cashflow/analyze", "CashflowAnalyzeResponse"),
        ("post", "/plan/generate", None),
        ("get", "/state", "PlannerStateResponse"),
        ("post", "/plan/{plan_id}/simulate-event", "SimulateEventResponse"),
        ("post", "/plan/{plan_id}/execute", "PlanExecuteResponse"),
        ("post", "/sandbox/transactions/simulate", "SimulatedTxResult"),
    ]
    paths = app.openapi()["paths"]
    for method, path, model in operations:
        schema = paths[prefix + path][method]["responses"]["200"]["content"]["application/json"]["schema"]
        if model is None:
            assert schema["discriminator"]["propertyName"] == "status"
        else:
            assert schema["$ref"] == f"#/components/schemas/{model}"

    response = TestClient(app).get("/api/v1/planner/sessions/sess_01/state")
    assert response.status_code == 501
