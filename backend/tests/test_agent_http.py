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


def test_http_never_returns_a_fabricated_numeric_explanation(
    api_client, scripted_agent, monkeypatch,
):
    import app.services.agent_orchestrator as module
    from app.database.session import get_db

    def override(db_session=Depends(get_db)):
        return scripted_agent(db_session)

    monkeypatch.setattr(module, "solver_explanation", lambda _: "Bạn chắc chắn nhận 999 tỷ, lãi 75%.")
    app.dependency_overrides[get_agent] = override
    base = "/api/v1/planner/sessions/http-grounding"
    try:
        api_client.post(base + "/cashflow/analyze", json={
            "persona_id": "tuan_kiet", "consent_granted": True,
        }).raise_for_status()
        result = api_client.post(base + "/plan/generate", json={"raw_text": "Mua xe 45 củ"})
        assert result.status_code == 200
        body = result.json()
        assert "999" not in body["ai_explanation"]
        assert "75%" not in body["ai_explanation"]
        from app.schemas.planner import SimulationResult
        from app.services.grounding_validator import solver_explanation
        simulation = SimulationResult.model_validate({
            k: v for k, v in body.items() if k not in {"status", "plan_id", "ai_explanation"}
        })
        assert body["ai_explanation"] == solver_explanation(simulation)
    finally:
        app.dependency_overrides.pop(get_agent, None)


def test_rule_scenarios_and_citations_use_http_without_extra_inference(api_client, db):
    from app.database.session import get_db

    gateway = Mock()
    gateway.generate_structured = AsyncMock(side_effect=AssertionError("Unnecessary inference"))

    def override(db_session=Depends(get_db)):
        return AgentOrchestrator(
            cashflow=CashflowService(db_session), solver=PortfolioSolver(),
            memory=PlannerMemoryStore(db_session), execution=ExecutionService(db_session),
            gateway=gateway,
        )

    app.dependency_overrides[get_agent] = override
    base = "/api/v1/planner/sessions/rule-scenarios"
    try:
        configured = api_client.post(base + "/cashflow/analyze", json={
            "persona_id": "tuan_kiet", "consent_granted": True,
        }).json()
        original = api_client.post(base + "/plan/solve", json={"goals": [
            {"goal_id": "car", "title": "Mua xe", "target_amount_vnd": 45_000_000, "horizon_months": 12},
            {"goal_id": "house", "title": "Mua nhà", "target_amount_vnd": 500_000_000, "horizon_months": 72},
        ]})
        original.raise_for_status()
        before = db.get(FinancialPlan, original.json()["plan_id"])
        snapshot = json.loads(json.dumps(before.goals_json))
        shock = api_client.post(base + "/plan/generate", json={
            "raw_text": "Tôi lỡ tiêu lố 3 củ, điều chỉnh kế hoạch",
        })
        shock.raise_for_status()
        assert shock.json()["status"] == "PREVIEW"
        assert shock.json()["safe_surplus_vnd"] == configured["safe_surplus_vnd"] - 3_000_000
        cut = api_client.post(base + "/plan/generate?apply_changes=true", json={
            "raw_text": "Nếu mỗi tháng mình cắt bớt 1 triệu tiền mua sắm thì bao lâu mua được xe?",
        })
        cut.raise_for_status()
        assert cut.json()["status"] == "PREVIEW"
        assert "giảm chi 1.000.000 VND/tháng" in cut.json()["ai_explanation"]
        assert "tháng" in cut.json()["ai_explanation"]
        for question in ["TCBF rút tiền mất mấy ngày và phí bán thế nào?",
                         "Nếu chứng khoán sập thì mua nhà mất tối đa bao nhiêu tiền?"]:
            answer = api_client.post(base + "/plan/generate", json={"raw_text": question})
            answer.raise_for_status()
            assert answer.json()["status"] == "PRODUCT_QA"
            assert answer.json()["sources"]
        db.expire_all()
        assert db.get(FinancialPlan, before.id).goals_json == snapshot
        assert api_client.get(base + "/state").json()["active_plan"]["version"] == 1
        gateway.generate_structured.assert_not_awaited()
    finally:
        app.dependency_overrides.pop(get_agent, None)
