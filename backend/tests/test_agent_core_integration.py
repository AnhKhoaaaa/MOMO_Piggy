"""Run automatically once the reviewed Core MemoryStore implementation is available."""

from unittest.mock import AsyncMock, Mock

from reviewed_history import review_service_history
import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

pytest.importorskip("app.services.memory_store")

from app.database.base import Base
from app.models import FinancialPlan
from app.schemas.planner import CashflowAnalyzeRequest, GoalExtractionResult, PlanGenerateRequest
from app.services.agent_orchestrator import AgentDecision, AgentOrchestrator
from app.services.cashflow_service import CashflowService
from app.services.execution_service import ExecutionService
from app.services.goal_nlp_service import ContextualGoalExtraction
from app.services.memory_store import PlannerMemoryStore
from app.services.portfolio_solver import PortfolioSolver


async def test_agent_versions_survive_sqlite_reload(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'agent.db'}")
    Base.metadata.create_all(engine)
    gateway = Mock()
    nlp = Mock()
    nlp.analyze = AsyncMock(return_value=GoalExtractionResult(
        intent="CREATE_PLAN",
        goals=[
            {"title":"Mua xe", "target_amount_vnd":45000000, "horizon_months":12},
            {"title":"Mua nhà", "target_amount_vnd":500000000, "horizon_months":72},
        ],
    ))
    try:
        with Session(engine) as db:
            cashflow = CashflowService(db)
            cashflow.configure("agent-session", CashflowAnalyzeRequest(
                persona_id="tuan_kiet", consent_granted=True,
            ))
            db.commit()
            agent = AgentOrchestrator(rule_routing=False, cashflow=cashflow, solver=PortfolioSolver(),
                memory=PlannerMemoryStore(db), execution=ExecutionService(db),
                gateway=gateway, nlp=nlp)
            gateway.generate_structured = AsyncMock(side_effect=[
                AgentDecision(action={"name":name})
                for _ in range(2)
                for name in ("analyze_cashflow_and_leaks", "estimate_and_solve_portfolio", "finish")
            ])
            first = await agent.generate("agent-session", PlanGenerateRequest(raw_text="Mua xe 45 củ trong 1 năm"))
            db.commit()
            original_record = db.get(FinancialPlan, first.response.plan_id)
            original_goals = list(original_record.goals_json)
            original_projection = list(original_record.projection_json)
            nlp.analyze.return_value = ContextualGoalExtraction(
                intent="ADJUST_PLAN", shock_expense_vnd=3000000, goals=[{
                    "goal_id": original_goals[0]["goal_id"], "title":"Đổi xe máy",
                    "horizon_months":24, "changed_fields":["title","horizon_months"],
                }],
            )
            second = await agent.generate("agent-session",
                PlanGenerateRequest(raw_text="Lỡ tiêu lố 3 củ, áp dụng kế hoạch điều chỉnh"), apply_changes=True)
            db.commit()

        with Session(engine) as db:
            original = db.get(FinancialPlan, first.response.plan_id)
            active = db.get(FinancialPlan, second.response.plan_id)
            assert original.version == 1 and not original.is_active
            assert original.goals_json == original_goals
            assert original.projection_json == original_projection
            assert active.version == 2 and active.is_active
            assert active.parent_plan_id == original.id
            assert len(active.goals_json) == 2
            assert active.goals_json[0]["goal_id"] == original_goals[0]["goal_id"]
            assert active.goals_json[0]["title"] == "Đổi xe máy"
            assert active.goals_json[0]["horizon_months"] == 24
            assert active.goals_json[1] == original_goals[1]
            assert len(db.scalars(select(FinancialPlan)).all()) == 2
            memory = PlannerMemoryStore(db).load("agent-session")
            assert memory.active_plan.version == 2
            assert len(memory.recent_messages) == 4
    finally:
        engine.dispose()


async def test_provider_failure_after_draft_rolls_back_the_entire_turn(tmp_path):
    from app.models import ExecutionDraftRecord
    from app.services.llm_gateway import LLMGatewayError

    engine = create_engine(f"sqlite:///{tmp_path / 'rollback.db'}")
    Base.metadata.create_all(engine)
    try:
        with Session(engine) as db:
            cashflow = CashflowService(db)
            cashflow.configure("rollback-session", CashflowAnalyzeRequest(
                persona_id="tuan_kiet", consent_granted=True,
            ))
            db.commit()
            gateway, nlp = Mock(), Mock()
            nlp.analyze = AsyncMock(return_value=GoalExtractionResult(
                intent="CREATE_PLAN",
                goals=[{"title":"Mua xe", "target_amount_vnd":45000000, "horizon_months":12}],
            ))
            gateway.generate_structured = AsyncMock(side_effect=[
                AgentDecision(action={"name":"analyze_cashflow_and_leaks"}),
                AgentDecision(action={"name":"estimate_and_solve_portfolio"}),
                AgentDecision(action={"name":"prepare_execution_draft"}),
                LLMGatewayError("Simulated provider unavailable"),
            ])
            review_service_history(cashflow, "rollback-session", cashflow.analyze("rollback-session"))
            db.commit()
            execution = ExecutionService(db)
            initial_wallet = execution.state("rollback-session").wallet_balance_vnd
            agent = AgentOrchestrator(rule_routing=False,
                cashflow=cashflow, solver=PortfolioSolver(), memory=PlannerMemoryStore(db),
                execution=execution, gateway=gateway, nlp=nlp,
            )
            with pytest.raises(LLMGatewayError):
                await agent.generate("rollback-session", PlanGenerateRequest(
                    raw_text="Mua xe 45 củ trong 1 năm",
                ), allow_draft=True)
            db.rollback()

        with Session(engine) as db:
            assert db.scalars(select(FinancialPlan)).all() == []
            assert db.scalars(select(ExecutionDraftRecord)).all() == []
            state = ExecutionService(db).state("rollback-session")
            assert state.active_plan is None
            assert state.wallet_balance_vnd == initial_wallet
    finally:
        engine.dispose()


async def test_negotiated_priority_changes_real_monthly_allocation(tmp_path):
    import json

    engine = create_engine(f"sqlite:///{tmp_path / 'priority.db'}")
    Base.metadata.create_all(engine)
    try:
        with Session(engine) as db:
            cashflow = CashflowService(db)
            cashflow.configure("priority-session", CashflowAnalyzeRequest(
                persona_id="tuan_kiet", consent_granted=True,
            ))
            # AI turns read committed facts; setup is a separate transaction.
            db.commit()
            nlp, gateway = Mock(), Mock()
            nlp.analyze = AsyncMock(return_value=GoalExtractionResult(
                intent="CREATE_PLAN", goals=[
                    {"title": title, "target_amount_vnd": 45_000_000, "horizon_months": 12}
                    for title in ("Mua xe", "Đi Nhật")
                ],
            ))
            def choose_action(*, prompt, **kwargs):
                context = json.loads(prompt)
                calls = len(context["observations"])
                names = ["analyze_cashflow_and_leaks", "estimate_and_solve_portfolio",
                         "negotiate_goal_tradeoffs", "finish"]
                action = {"name": names[calls]}
                if calls == 2:
                    action["priority_order"] = [g["goal_id"] for g in reversed(context["goals"])]
                return AgentDecision(action=action)

            gateway.generate_structured = AsyncMock(side_effect=choose_action)
            solver = PortfolioSolver()
            traced_solver = Mock(wraps=solver)
            agent = AgentOrchestrator(rule_routing=False,
                cashflow=cashflow, solver=traced_solver, memory=PlannerMemoryStore(db),
                execution=ExecutionService(db), gateway=gateway, nlp=nlp,
            )
            result = await agent.generate("priority-session", PlanGenerateRequest(
                raw_text="Ưu tiên đi Nhật trước mua xe", monthly_budget_override_vnd=1_000_000,
                skip_emergency_fund=True, preview=True,
            ))
            assert result.response.status == "PREVIEW"
            before, after = traced_solver.solve.call_args_list
            first, second = [goal.goal_id for goal in before.args[1]]
            for call, expected in [
                (before, {first: 500_000, second: 500_000}),
                (after, {first: 0, second: 1_000_000}),
            ]:
                _, by_goal = solver.solve_with_details(*call.args, **call.kwargs)
                assert by_goal == expected
    finally:
        engine.dispose()
