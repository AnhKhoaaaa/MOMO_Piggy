"""HTTP integration over real Core services and scripted model decisions."""

import json
from unittest.mock import AsyncMock, Mock

import pytest
from fastapi import Depends
from sqlalchemy import select

from app.api.routes.planner import get_agent
from app.main import app
from app.models import FinancialPlan
from app.schemas.planner import GoalExtractionResult
from app.services.agent_orchestrator import AgentDecision, AgentOrchestrator
from app.services.cashflow_service import CashflowService
from app.services.execution_service import ExecutionService
from app.services.goal_nlp_service import ContextualGoalExtraction
from app.services.llm_gateway import LLMGatewayError
from app.services.memory_store import PlannerMemoryStore
from app.services.portfolio_solver import PortfolioSolver


@pytest.fixture
def scripted_agent():
    def build(db):
        gateway, nlp = Mock(), Mock()

        async def extract(request, *, context):
            if context["active_goals"]:
                goal = context["active_goals"][0]
                return ContextualGoalExtraction(intent="ADJUST_PLAN", goals=[{
                    "title": goal["title"], "goal_id": goal["goal_id"],
                    "horizon_months": 24, "changed_fields": ["horizon_months"],
                }])
            return GoalExtractionResult(intent="CREATE_PLAN", goals=[{
                "title": "Mua xe", "target_amount_vnd": 45_000_000, "horizon_months": 12,
            }])

        def choose(*, prompt, **kwargs):
            context = json.loads(prompt)
            names = ["analyze_cashflow_and_leaks", "estimate_and_solve_portfolio", "finish"]
            return AgentDecision(action={"name": names[len(context["observations"])]})

        nlp.analyze = AsyncMock(side_effect=extract)
        gateway.generate_structured = AsyncMock(side_effect=choose)
        return AgentOrchestrator(
            cashflow=CashflowService(db), solver=PortfolioSolver(),
            memory=PlannerMemoryStore(db), execution=ExecutionService(db),
            nlp=nlp, gateway=gateway,
        )

    return build


def test_http_create_preview_apply_draft_execute_reload(api_client, db, scripted_agent):
    from app.database.session import get_db

    def override(db_session=Depends(get_db)):
        return scripted_agent(db_session)

    app.dependency_overrides[get_agent] = override
    base = "/api/v1/planner/sessions/http-flow"
    try:
        assert api_client.post(base + "/cashflow/analyze", json={
            "persona_id": "tuan_kiet", "consent_granted": True,
        }).status_code == 200
        first = api_client.post(base + "/plan/generate", json={"raw_text": "Mua xe 45 củ trong 12 tháng"})
        assert first.status_code == 200, first.text
        original = db.get(FinancialPlan, first.json()["plan_id"])
        goals_v1 = json.loads(json.dumps(original.goals_json))
        for apply, status, version in [(False, "PREVIEW", 1), (True, "READY", 2)]:
            result = api_client.post(base + f"/plan/generate?apply_changes={str(apply).lower()}",
                                     json={"raw_text": "Đổi kỳ hạn thành 24 tháng"})
            assert result.status_code == 200, result.text
            assert result.json()["status"] == status
            assert api_client.get(base + "/state").json()["active_plan"]["version"] == version
        active_id = result.json()["plan_id"]
        draft = api_client.post(base + f"/plan/{active_id}/execution-draft").json()
        before = api_client.get(base + "/state").json()["wallet_balance_vnd"]
        path = base + f"/plan/{active_id}/execute"
        refused = api_client.post(path, json={"draft_id": draft["draft_id"], "confirm": False})
        assert refused.status_code == 422
        receipt = api_client.post(path, json={"draft_id": draft["draft_id"], "confirm": True})
        assert receipt.status_code == 200, receipt.text
        # HTTP retries return the original receipt and must not debit twice.
        assert api_client.post(path, json={"draft_id": draft["draft_id"], "confirm": True}).json() == receipt.json()
        state = api_client.get(base + "/state").json()
        assert before - state["wallet_balance_vnd"] == draft["total_vnd"]
        db.expire_all()
        assert db.get(FinancialPlan, original.id).goals_json == goals_v1
        assert not db.get(FinancialPlan, original.id).is_active
    finally:
        app.dependency_overrides.pop(get_agent, None)


@pytest.mark.parametrize("error, status", [
    (TimeoutError(), 504),
    (LLMGatewayError("private provider response"), 503),
])
def test_http_failure_rolls_back_plan_and_chat(api_client, db, scripted_agent, error, status):
    from app.database.session import get_db

    def override(db_session=Depends(get_db)):
        agent = scripted_agent(db_session)
        # Fail after save_plan flushes the version, before the turn can commit.
        agent.memory.save_turn = Mock(side_effect=error)
        return agent

    app.dependency_overrides[get_agent] = override
    base = "/api/v1/planner/sessions/http-failure"
    try:
        api_client.post(base + "/cashflow/analyze", json={
            "persona_id": "tuan_kiet", "consent_granted": True,
        }).raise_for_status()
        response = api_client.post(base + "/plan/generate", json={"raw_text": "Mua xe"})
        assert response.status_code == status
        assert "private" not in response.text
        db.expire_all()
        assert db.scalars(select(FinancialPlan).where(
            FinancialPlan.demo_session_id == "http-failure",
        )).all() == []
        assert PlannerMemoryStore(db).load("http-failure").recent_messages == []
    finally:
        app.dependency_overrides.pop(get_agent, None)
