"""Provider-facing semantic choices map deterministically to unchanged Core codes."""
from reviewed_history import reviewed_history
import json
from unittest.mock import AsyncMock,Mock

import pytest
from fastapi import Depends
from pydantic import ValidationError

from app.api.routes.planner import get_agent
from app.database.session import get_db
from app.main import app
from app.services import core_chat_service
from app.services.agent_orchestrator import AgentOrchestrator
from app.services.cashflow_service import CashflowService
from app.services.core_chat_service import CoreChatInput,QUESTIONS
from app.services.execution_service import ExecutionService
from app.services.memory_store import PlannerMemoryStore
from app.services.portfolio_solver import PortfolioSolver
from app.services.semantic_router import ARGUMENT_MODELS,SemanticDecision,SemanticInputReview


EXPECTED={
    "q1_loss_reaction":("assess_risk",{
        "WITHDRAW_ALL":1,"WITHDRAW_PART":2,"HOLD_PLAN":3,"CONSIDER_BUY_MORE":4}),
    "q2_return_volatility":("assess_risk",{
        "RETURN_4_6_NO_PRINCIPAL_LOSS":1,"RETURN_6_8_LOSS_5":2,
        "RETURN_8_11_LOSS_15":3,"RETURN_ABOVE_12_LOSS_25_30":4}),
    "q3_experience":("assess_risk",{
        "SAVINGS_OR_WALLET_ONLY":1,"BONDS_OR_GOLD":2,
        "BALANCED_FUNDS_ETF_OR_RECURRING":3,"STOCKS_OVER_2_YEARS":4}),
    "job_search_buffer":("assess_emergency_fund",{
        "EASY":0,"MODERATE":1,"HARD":2,"VERY_HARD":3}),
}
CASES=[(field,tool,option_id,code) for field,(tool,options) in EXPECTED.items()
       for option_id,code in options.items()]


@pytest.mark.parametrize("field,tool,option_id,code",CASES)
def test_each_provider_semantic_id_maps_to_the_existing_core_code(field,tool,option_id,code):
    decision=SemanticDecision.model_validate_json(json.dumps({"action":tool,"arguments":{"tool":tool,field:option_id}}))
    assert type(getattr(decision.arguments,field)) is int
    assert getattr(decision.arguments,field) == code
    # Serialization sent to the reviewer and Core keeps the original numeric contract.
    assert decision.model_dump(mode="json")["arguments"][field] == code
    core=CoreChatInput.model_validate(decision.arguments.model_dump())
    assert getattr(core,field) == code


@pytest.mark.parametrize("field,tool,option_id,code",CASES)
def test_existing_internal_core_inputs_remain_compatible(field,tool,option_id,code):
    decision=SemanticDecision(action=tool,arguments=CoreChatInput(tool=tool,**{field:code}))
    assert getattr(decision.arguments,field) == code


@pytest.mark.parametrize("field",list(EXPECTED))
def test_provider_validation_schema_only_offers_semantic_string_ids_or_null(field):
    tool,expected=EXPECTED[field]
    schema=SemanticDecision.model_json_schema()
    prop=schema["$defs"][ARGUMENT_MODELS[tool].__name__]["properties"][field]
    assert {choice["type"] for choice in prop["anyOf"]} == {"string","null"}
    enum=next(choice["enum"] for choice in prop["anyOf"] if choice["type"] == "string")
    assert enum == list(expected)
    assert QUESTIONS[field][0] in prop["description"]
    labels={int(label.split(" · ",1)[0]):label for label in QUESTIONS[field][1]}
    for option_id,code in expected.items():
        assert f"{option_id} = {labels[code]}" in prop["description"]


@pytest.mark.parametrize("field",list(EXPECTED))
@pytest.mark.parametrize("invalid",["UNKNOWN","3","very_hard",True,2.0])
def test_unknown_or_noncanonical_semantic_option_is_rejected(field,invalid):
    tool,_=EXPECTED[field]
    with pytest.raises(ValidationError):
        SemanticDecision(action=tool,arguments={"tool":tool,field:invalid})


@pytest.mark.parametrize("field",list(EXPECTED))
def test_unknown_answers_remain_null_instead_of_choosing_a_default(field):
    tool,_=EXPECTED[field]
    decision=SemanticDecision(action=tool,arguments={"tool":tool,field:None})
    assert getattr(decision.arguments,field) is None


def test_semantic_id_for_another_question_is_not_accepted():
    with pytest.raises(ValidationError):
        SemanticDecision(action="assess_risk",arguments={"tool":"assess_risk","q2_return_volatility":"HOLD_PLAN"})
    with pytest.raises(ValidationError):
        SemanticDecision(action="assess_emergency_fund",arguments={"tool":"assess_emergency_fund","job_search_buffer":"WITHDRAW_ALL"})


@pytest.fixture
def semantic_id_gateway():
    gateway=Mock(generate_structured=AsyncMock())
    def override(db=Depends(get_db)):
        return AgentOrchestrator(cashflow=CashflowService(db),solver=PortfolioSolver(),
            memory=PlannerMemoryStore(db),execution=ExecutionService(db),gateway=gateway,
            semantic_routing=True,semantic_contract_checks=True)
    app.dependency_overrides[get_agent]=override
    yield gateway
    app.dependency_overrides.pop(get_agent,None)


def test_very_hard_provider_choice_reaches_core_as_three_without_changing_math(
    api_client,semantic_id_gateway,monkeypatch,
):
    base="/api/v1/planner/sessions/semantic-very-hard"
    reviewed_history(api_client, base+"/cashflow/analyze",json={"persona_id":"tuan_kiet","consent_granted":True}).raise_for_status()
    text="Chi thiết yếu 6,5 triệu mỗi tháng, một nguồn lương, tìm việc rất khó, nghĩa vụ cao."
    semantic_id_gateway.generate_structured.side_effect=[SemanticDecision.model_validate_json(json.dumps({
        "action":"assess_emergency_fund","arguments":{"tool":"assess_emergency_fund",
            "essential_monthly_vnd":6_500_000,"income_structure":"single",
            "job_search_buffer":"VERY_HARD","obligations":"high"},
        "evidence":[{"field":"essential_monthly_vnd","quote":"Chi thiết yếu 6,5 triệu mỗi tháng"}],
    })),SemanticInputReview()]
    real_assessment=core_chat_service.assess_emergency_fund
    results=[]
    def assess(payload):
        result=real_assessment(payload)
        results.append(result)
        return result
    observed=Mock(side_effect=assess)
    monkeypatch.setattr(core_chat_service,"assess_emergency_fund",observed)
    response=api_client.post(base+"/plan/generate",json={"raw_text":text,"preview":True})
    assert response.status_code == 200
    body=response.json()
    assert body["status"] == "NEEDS_CLARIFICATION"
    observed.assert_called_once()
    payload=observed.call_args.args[0]
    assert type(payload.job_search_buffer) is int and payload.job_search_buffer == 3
    result=results[0]
    assert result.target_multiplier == 10.5 and result.target_vnd == 68_250_000 and result.gap_vnd == 23_250_000
    assert "rất khó" in body["clarification_question"] and "68.250.000 VND" in body["clarification_question"]
