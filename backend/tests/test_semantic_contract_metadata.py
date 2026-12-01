"""Canonical questionnaire meaning must reach extraction, review and the user."""
import json
from unittest.mock import AsyncMock, Mock

import pytest
from fastapi import Depends

from app.api.routes.planner import get_agent
from app.database.session import get_db
from app.main import app
from app.schemas.planner import AgentMemoryContext, PlanGenerateRequest
from app.services import core_chat_service
from app.services.agent_orchestrator import AgentOrchestrator
from app.services.cashflow_service import CashflowService
from app.services.core_chat_service import QUESTIONS
from app.services.execution_service import ExecutionService
from app.services.memory_store import PlannerMemoryStore
from app.services.portfolio_solver import PortfolioSolver
from app.services.semantic_router import (
    ARGUMENT_MODELS, SemanticDecision, SemanticInputReview, choose_semantic_action,
)


@pytest.mark.asyncio
async def test_initial_risk_turn_contains_all_canonical_questions_and_choices_before_pending_exists():
    gateway=Mock(generate_structured=AsyncMock(side_effect=[
        SemanticDecision(action="assess_risk"),SemanticInputReview(),
    ]))
    await choose_semantic_action(gateway,
        PlanGenerateRequest(raw_text="Tôi cần biết mức dao động nào hợp với bản thân."),
        AgentMemoryContext(),None,validate_contract=True)
    extraction=json.loads(gateway.generate_structured.call_args_list[0].kwargs["prompt"])
    review=json.loads(gateway.generate_structured.call_args_list[1].kwargs["prompt"])
    canonical=json.loads(json.dumps(QUESTIONS,ensure_ascii=False))
    assert extraction["context"]["pending_field"] is None
    assert extraction["context"]["pending_clarification"] is None
    assert extraction["context"]["field_questions"] == canonical
    assert review["field_questions"] == canonical
    assert review["context"]["field_questions"] == canonical
    # Both expected returns and losses must be available, not just answer IDs.
    q2=extraction["context"]["field_questions"]["q2_return_volatility"][1]
    assert "6–8%" in q2[1] and "âm 5%" in q2[1]
    assert "8–11%" in q2[2] and "âm 15%" in q2[2]
    assert "trên 12%" in q2[3] and "âm 25–30%" in q2[3]


QUESTION_FIELDS=[(tool,field) for tool,model in ARGUMENT_MODELS.items()
                 for field in model.model_fields if field in QUESTIONS]


@pytest.mark.parametrize("tool,field",QUESTION_FIELDS)
def test_generated_provider_json_schema_carries_canonical_field_meaning(tool,field):
    schema=SemanticDecision.model_json_schema()
    argument_schema=schema["$defs"][ARGUMENT_MODELS[tool].__name__]
    description=argument_schema["properties"][field]["description"]
    question,options=QUESTIONS[field]
    assert question in description
    for option in options:
        assert option in description
    assert "null" in description


@pytest.fixture
def metadata_gateway():
    gateway=Mock(generate_structured=AsyncMock())
    def override(db=Depends(get_db)):
        return AgentOrchestrator(cashflow=CashflowService(db),solver=PortfolioSolver(),
            memory=PlannerMemoryStore(db),execution=ExecutionService(db),gateway=gateway,
            semantic_routing=True,semantic_contract_checks=True)
    app.dependency_overrides[get_agent]=override
    yield gateway
    app.dependency_overrides.pop(get_agent,None)


@pytest.mark.parametrize("answers",[(3,2,1),(1,4,4),(4,3,2)])
def test_http_risk_preview_displays_canonical_selected_labels_from_actual_core_input(
    api_client,metadata_gateway,monkeypatch,answers,
):
    fields=("q1_loss_reaction","q2_return_volatility","q3_experience")
    selected=dict(zip(fields,answers,strict=True))
    metadata_gateway.generate_structured.side_effect=[
        SemanticDecision(action="assess_risk",arguments={"tool":"assess_risk",**selected}),
        SemanticInputReview(),
    ]
    observed=Mock(wraps=core_chat_service.assess_suitability)
    monkeypatch.setattr(core_chat_service,"assess_suitability",observed)
    text="; ".join(QUESTIONS[field][1][answer-1].split(" · ",1)[-1]
                  for field,answer in selected.items())
    base="/api/v1/planner/sessions/metadata-risk-"+"".join(map(str,answers))
    response=api_client.post(base+"/plan/generate",json={"raw_text":text,"preview":True})
    assert response.status_code == 200
    body=response.json()
    assert body["status"] == "NEEDS_CLARIFICATION"
    assert body["quick_options"] == ["Xác nhận lưu đánh giá"]
    observed.assert_called_once()
    core_input=observed.call_args.args[0]
    preview=body["clarification_question"]
    score_position=preview.index("Điểm rủi ro")
    for field in fields:
        assert getattr(core_input,field) == selected[field]
        label=QUESTIONS[field][1][getattr(core_input,field)-1].split(" · ",1)[-1]
        assert label in preview[:score_position]
    assert f"Điểm rủi ro {sum(answers)}/12" in preview
    assert api_client.get(base+"/suitability").json() is None
    assert metadata_gateway.generate_structured.await_count == 2
