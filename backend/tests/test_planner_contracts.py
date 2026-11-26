import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import TypeAdapter, ValidationError

from app.main import app
from app.schemas.planner import (
    AgentMemoryContext,
    CashflowAnalyzeRequest,
    CashflowAnalyzeResponse,
    CashflowSetupResponse,
    ExecutionDraft,
    FeasibilityResult,
    GoalExtractionResult,
    PendingClarification,
    PlanExecuteRequest,
    PlanExecuteResponse,
    PlanGenerateRequest,
    PlanGenerateResponse,
    PlannerStateResponse,
    SimulateEventResponse,
    SimulationResult,
    SimulatedTxResponse,
    SimulatedTxResult,
    SolverGoal,
)


@pytest.fixture
def examples() -> dict:
    path = Path(__file__).with_name("fixtures") / "planner_contract_v1.json"
    return json.loads(path.read_text(encoding="utf-8"))


def test_ready_plan_and_no_surplus(examples: dict) -> None:
    adapter = TypeAdapter(PlanGenerateResponse)
    ready = adapter.validate_python(examples["ready"])
    assert ready.plan_id == "plan_01"
    assert ready.planned_monthly_vnd == sum(item.monthly_vnd for item in ready.allocations_by_product)

    no_surplus = SimulationResult.model_validate(examples["no_surplus"])
    assert no_surplus.feasibility.status == "NO_SURPLUS"
    assert no_surplus.allocations_by_product == []

    with pytest.raises(ValidationError, match="allocations must sum"):
        adapter.validate_python({**examples["ready"], "planned_monthly_vnd": 1500000})


def test_plan_response_branches(examples: dict) -> None:
    adapter = TypeAdapter(PlanGenerateResponse)
    for status in ("OUT_OF_SCOPE_REJECTED", "PRODUCT_QA_UNAVAILABLE"):
        reply = adapter.validate_python({"status": status, "ai_explanation": "Phản hồi"})
        assert reply.status == status
        with pytest.raises(ValidationError):
            adapter.validate_python({**reply.model_dump(), "plan_id": "unexpected"})

    simulation = examples["ready"].copy()
    simulation.pop("plan_id")
    assert adapter.validate_python({**simulation, "status": "PREVIEW"}).status == "PREVIEW"
    with pytest.raises(ValidationError):
        adapter.validate_python(simulation)


def test_clarification_keeps_the_first_turn(examples: dict) -> None:
    reply = TypeAdapter(PlanGenerateResponse).validate_python(examples["clarification"])
    pending = PendingClarification(
        **reply.model_dump(),
        original_request=PlanGenerateRequest.model_validate(examples["first_turn"]),
        extraction=GoalExtractionResult.model_validate(examples["first_extraction"]),
    )
    memory = AgentMemoryContext(pending_clarification=pending)
    second = PlanGenerateRequest.model_validate(examples["second_turn"])
    assert second.clarification_id == memory.pending_clarification.clarification_id
    assert memory.pending_clarification.extraction.goals[0].target_amount_vnd == 100000000
    assert memory.pending_clarification.extraction.goals[0].horizon_months is None
    with pytest.raises(ValidationError, match="horizon_months"):
        SolverGoal(**memory.pending_clarification.extraction.goals[0].model_dump(), goal_id="car")


def test_multi_goal_savings_are_assigned_once(examples: dict) -> None:
    extraction = GoalExtractionResult.model_validate(examples["multi_goal_extraction"])
    goals = TypeAdapter(list[SolverGoal]).validate_python(examples["assigned_solver_goals"])
    assert [goal.existing_savings_vnd for goal in goals] == [20000000, 0]
    assert sum(goal.existing_savings_vnd for goal in goals) == extraction.existing_savings_vnd


def test_cashflow_requires_consent_or_manual_values(examples: dict) -> None:
    cashflow = CashflowAnalyzeResponse.model_validate(examples["cashflow"])
    assert "ONE_OFF" in cashflow.uncategorized_review_items[0].suggested_options
    request = CashflowAnalyzeRequest(
        manual_cashflow={
            "income_stable_vnd": 13000000,
            "expense_fixed_vnd": 5500000,
            "expense_var_avg_vnd": 5500000,
        }
    )
    assert request.consent_granted is False
    assert CashflowAnalyzeRequest(consent_granted=True).manual_cashflow is None
    assert CashflowAnalyzeRequest().consent_granted is False
    denied = TypeAdapter(CashflowSetupResponse).validate_python(
        {
            "status": "MANUAL_CASHFLOW_REQUIRED",
            "session_id": "sess_01",
        }
    )
    assert denied.status == "MANUAL_CASHFLOW_REQUIRED"
    with pytest.raises(ValidationError, match="Transaction overrides require consent"):
        CashflowAnalyzeRequest.model_validate(
            {
                "override_transactions": [{"direction": "OUTFLOW", "date": "2026-11-12", "amount_vnd": 10000}],
            }
        )
    with pytest.raises(ValidationError, match="integer"):
        CashflowAnalyzeResponse.model_validate({**examples["cashflow"], "safe_surplus_vnd": 2.0})


def test_tradeoff_options_require_their_own_fields() -> None:
    result = FeasibilityResult.model_validate(
        {
            "status": "OVER_BUDGET",
            "gap_vnd": 1000000,
            "options": [
                {
                    "type": "EXTEND_HORIZON",
                    "goal_id": "car",
                    "new_horizon_months": 24,
                    "monthly_vnd": 2000000,
                }
            ],
        }
    )
    assert result.options[0].new_horizon_months == 24
    with pytest.raises(ValidationError, match="cut_vnd"):
        FeasibilityResult.model_validate(
            {
                "status": "OVER_BUDGET",
                "gap_vnd": 1000000,
                "options": [{"type": "CUT_LEAKS", "monthly_vnd": 3000000}],
            }
        )


def test_execution_contract_preserves_retry_identity(examples: dict) -> None:
    draft = ExecutionDraft.model_validate(examples["draft"])
    first_request = PlanExecuteRequest.model_validate(examples["execution_request"])
    retry = PlanExecuteRequest.model_validate_json(first_request.model_dump_json())
    receipt = PlanExecuteResponse.model_validate(examples["execution_receipt"])
    assert first_request == retry
    assert draft.draft_id == first_request.draft_id == receipt.draft_id
    assert draft.total_vnd == receipt.debited_wallet_vnd == examples["ready"]["planned_monthly_vnd"]


@pytest.mark.parametrize("values", [{}, {"confirm": False}, {"confirm": "true"}, {"confirm": 1}])
def test_execute_route_requires_an_explicit_boolean_confirmation(values: dict) -> None:
    client = TestClient(app)
    response = client.post(
        "/api/v1/planner/sessions/sess_01/plan/plan_01/execute",
        json={"draft_id": "draft_01", **values},
    )
    assert response.status_code == 422


def test_simulated_transaction_and_state_contracts(examples: dict) -> None:
    core = SimulatedTxResult(
        transaction_id="simulated_01",
        new_wallet_balance_vnd=10000000,
        updated_cashflow=CashflowAnalyzeResponse.model_validate(examples["cashflow"]),
    )
    public = SimulatedTxResponse(**core.model_dump(), agent_alert="Giao dịch đã cập nhật dòng tiền.")
    assert public.updated_cashflow == core.updated_cashflow

    event = SimulateEventResponse.model_validate(examples["simulate_event"])
    assert event.recommended_action == "REBALANCE_TO_SAFE"

    state = PlannerStateResponse.model_validate(examples["state_after_reload"])
    assert state.active_plan is not None
    assert state.active_plan.status == "EXECUTED"


def test_openapi_matches_public_contracts(api_client) -> None:
    schema = TestClient(app).get("/openapi.json").json()
    prefix = "/api/v1/planner/sessions/{session_id}"
    paths = schema["paths"]
    plan_response = paths[f"{prefix}/plan/generate"]["post"]["responses"]["200"]
    assert plan_response["content"]["application/json"]["schema"]["discriminator"]["propertyName"] == "status"
    assert paths[f"{prefix}/state"]["get"]["responses"]["200"]["content"]["application/json"]["schema"]["$ref"] == (
        "#/components/schemas/PlannerStateResponse"
    )
    assert paths[f"{prefix}/plan/{{plan_id}}/simulate-event"]["post"]["responses"]["200"]["content"][
        "application/json"
    ]["schema"]["$ref"] == "#/components/schemas/SimulateEventResponse"
    assert f"{prefix}/plan/{{plan_id}}/execution-draft" in paths

    response = api_client.get("/api/v1/planner/sessions/sess_01/state")
    assert response.status_code == 404
