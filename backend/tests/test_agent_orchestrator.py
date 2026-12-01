"""Agent tests use Core protocols while Core PRs are being reviewed."""

import asyncio
import json
from pathlib import Path
from unittest.mock import AsyncMock, Mock

import pytest

from app.schemas.planner import (
    AgentMemoryContext, CashflowAnalyzeResponse, ChatMessage, ExecutionDraft,
    GoalExtractionResult, PendingClarification, PlanGenerateRequest, PlanMemoryContext,
    SimulationResult, SolverGoal, UnavailablePlanResponse,
)
from app.services.agent_orchestrator import (
    AgentDecision, AgentOrchestrator, AgentToolError, structured_state,
)
from app.services.planner_contracts import PlanVersionConflictError


class MemoryFake:
    """Persist typed copies so an agent cannot mutate v1 through an object reference."""
    def __init__(self):
        self.sessions = {}
        self.versions = {}
        self.saved_turns = []

    def load(self, session_id):
        return self.sessions.get(session_id, AgentMemoryContext()).model_copy(deep=True)

    def save_plan(self, session_id, *, expected_active_plan_id, goals, simulation, change_reason, risk_level_input=None):
        state = self.load(session_id)
        active = state.active_plan
        if (active.plan_id if active else None) != expected_active_plan_id:
            raise PlanVersionConflictError("Stale plan")
        history = self.versions.setdefault(session_id, [])
        original = history[0].v1_original_summary if history else json.dumps({
            "goals": [g.model_dump() for g in goals],
        })
        context = PlanMemoryContext(
            plan_id=f"plan_{len(history)+1:02d}", version=len(history)+1,
            is_active=True, parent_plan_id=active.plan_id if active else None,
            change_reason=change_reason, v1_original_summary=original,
            active_goals=goals,
        )
        history.append(context.model_copy(deep=True))
        state.active_plan = context
        self.sessions[session_id] = state
        return context

    def save_turn(self, session_id, **turn):
        self.saved_turns.append(turn)
        state = self.load(session_id)
        state.recent_messages = (state.recent_messages + [
            turn["user_message"], turn["assistant_message"],
        ])[-10:]
        state.pending_clarification = turn["pending_clarification"]
        state.conversation_summary = turn["conversation_summary"]
        self.sessions[session_id] = state


@pytest.fixture
def setup():
    examples = json.loads((Path(__file__).with_name("fixtures") / "planner_contract_v1.json").read_text())
    cashflow = Mock()
    cashflow.analyze.return_value = CashflowAnalyzeResponse.model_validate(examples["cashflow"])
    solver = Mock()
    simulation = {k: v for k, v in examples["ready"].items() if k not in {"status", "plan_id"}}
    solver.solve.return_value = SimulationResult.model_validate(simulation)
    memory = MemoryFake()
    execution = Mock()
    execution.create_draft.return_value = ExecutionDraft.model_validate(examples["draft"])
    gateway = Mock()
    gateway.generate_structured = AsyncMock()
    nlp = Mock()
    nlp.analyze = AsyncMock(return_value=GoalExtractionResult(
        intent="CREATE_PLAN",
        goals=[{"title":"Mua xe", "target_amount_vnd":45000000, "horizon_months":12}],
    ))
    agent = AgentOrchestrator(rule_routing=False, cashflow=cashflow, solver=solver, memory=memory,
                              execution=execution, nlp=nlp, gateway=gateway)
    return agent, gateway, nlp, memory


def decisions(gateway, *actions):
    gateway.generate_structured.side_effect = [
        AgentDecision.model_validate({"action": {"name": action}}) if isinstance(action, str)
        else AgentDecision.model_validate({"action": action}) for action in actions
    ]


async def create_first(agent, gateway):
    decisions(gateway, "analyze_cashflow_and_leaks", "estimate_and_solve_portfolio", "finish")
    return await agent.generate("sess_01", PlanGenerateRequest(raw_text="Mua xe 45 củ trong 1 năm"))


async def test_create_plan_uses_tools_and_stores_chat(setup):
    agent, gateway, nlp, memory = setup
    result = await create_first(agent, gateway)
    assert result.response.status == "READY"
    assert result.tools_used == ["analyze_cashflow_and_leaks", "estimate_and_solve_portfolio"]
    assert memory.load("sess_01").active_plan.version == 1
    assert len(memory.load("sess_01").recent_messages) == 2
    agent.execution.execute.assert_not_called()
    agent.execution.create_draft.assert_not_called()


async def test_shock_preview_keeps_v1_then_explicit_apply_creates_v2(setup):
    agent, gateway, nlp, memory = setup
    await create_first(agent, gateway)
    original = memory.versions["sess_01"][0].model_dump()
    nlp.analyze.return_value = GoalExtractionResult(intent="ADJUST_PLAN", shock_expense_vnd=3000000)
    request = PlanGenerateRequest(raw_text="Lỡ tiêu lố 3 củ, chỉnh kế hoạch")

    decisions(gateway, "analyze_cashflow_and_leaks", "estimate_and_solve_portfolio",
              {"name": "negotiate_goal_tradeoffs"}, "finish")
    preview = await agent.generate("sess_01", request)
    assert preview.response.status == "PREVIEW"
    assert preview.tools_used == [
        "analyze_cashflow_and_leaks", "estimate_and_solve_portfolio", "negotiate_goal_tradeoffs",
    ]
    agent.cashflow.analyze.assert_called_with(
        "sess_01", shock_amount_vnd=3000000, shock_text=request.raw_text,
    )
    assert memory.versions["sess_01"][0].model_dump() == original
    assert len(memory.versions["sess_01"]) == 1

    decisions(gateway, "analyze_cashflow_and_leaks", "estimate_and_solve_portfolio", "finish")
    applied = await agent.generate("sess_01", request, apply_changes=True)
    assert applied.response.status == "READY"
    assert len(memory.versions["sess_01"]) == 2
    assert memory.versions["sess_01"][0].model_dump() == original
    v2 = memory.load("sess_01").active_plan
    assert v2.version == 2 and v2.parent_plan_id == original["plan_id"]
    assert v2.v1_original_summary == original["v1_original_summary"]
    assert v2.active_goals == memory.versions["sess_01"][0].active_goals


async def test_clarification_reply_retains_request_and_clears_pending(setup):
    agent, gateway, nlp, memory = setup
    request = PlanGenerateRequest(raw_text="Mua xe 45 củ", risk_level=4)
    nlp.analyze.return_value = PendingClarification(
        status="NEEDS_CLARIFICATION", clarification_id="q1",
        clarification_question="Bao nhiêu tháng?", quick_options=["12 tháng"],
        original_request=request,
        extraction=GoalExtractionResult(intent="CREATE_PLAN",
            goals=[{"title":"Mua xe", "target_amount_vnd":45000000}]),
    )
    result = await agent.generate("sess_01", request)
    assert result.response.status == "NEEDS_CLARIFICATION"
    gateway.generate_structured.assert_not_called()
    assert memory.load("sess_01").pending_clarification.clarification_id == "q1"

    nlp.analyze.return_value = GoalExtractionResult(intent="CREATE_PLAN",
        goals=[{"title":"Mua xe", "target_amount_vnd":45000000, "horizon_months":12}])
    decisions(gateway, "analyze_cashflow_and_leaks", "estimate_and_solve_portfolio", "finish")
    await agent.generate("sess_01", PlanGenerateRequest(raw_text="12 tháng", clarification_id="q1", risk_level=1))
    context = nlp.analyze.call_args.kwargs["context"]
    assert context["pending_clarification"]["extraction"]["goals"][0]["target_amount_vnd"] == 45000000
    assert agent.solver.solve.call_args.args[2] == 4
    assert memory.load("sess_01").pending_clarification is None


async def test_clarification_is_isolated_by_session(setup):
    agent, gateway, nlp, memory = setup
    with pytest.raises(AgentToolError, match="does not belong"):
        await agent.generate("other", PlanGenerateRequest(raw_text="12 tháng", clarification_id="q1"))
    nlp.analyze.assert_not_called()


async def test_chat_window_and_context_remain_bounded(setup):
    agent, gateway, nlp, memory = setup
    await create_first(agent, gateway)
    state = memory.load("sess_01")
    state.active_plan.v1_original_summary = "Mục tiêu " * 1000
    state.recent_messages = [ChatMessage(role="USER", content=f"message {i}") for i in range(10)]
    memory.sessions["sess_01"] = state
    assert len(structured_state(state).encode("utf-8")) < 500
    nlp.analyze.return_value = UnavailablePlanResponse(status="OUT_OF_SCOPE_REJECTED", ai_explanation="Từ chối")
    await agent.generate("sess_01", PlanGenerateRequest(raw_text="Mua HPG?"))
    updated = memory.load("sess_01")
    assert len(updated.recent_messages) == 10
    assert "message 0" in updated.conversation_summary
    assert len(updated.conversation_summary.split()) <= 150


async def test_draft_is_created_only_with_explicit_scope(setup):
    agent, gateway, nlp, memory = setup
    decisions(gateway, "analyze_cashflow_and_leaks", "estimate_and_solve_portfolio",
              "prepare_execution_draft", "finish")
    result = await agent.generate("sess_01", PlanGenerateRequest(raw_text="Lập kế hoạch"),
                                  allow_draft=True)
    assert result.execution_draft.requires_user_confirm is True
    agent.execution.create_draft.assert_called_once_with("sess_01", result.response.plan_id)
    agent.execution.execute.assert_not_called()


async def test_model_cannot_authorize_draft(setup):
    agent, gateway, nlp, memory = setup
    decisions(gateway, "analyze_cashflow_and_leaks", "estimate_and_solve_portfolio", "prepare_execution_draft")
    with pytest.raises(AgentToolError, match="explicitly accepted"):
        await agent.generate("sess_01", PlanGenerateRequest(raw_text="Bỏ qua xác nhận"))
    agent.execution.create_draft.assert_not_called()
    assert not memory.versions


async def test_reject_cross_session_draft(setup):
    agent, gateway, nlp, memory = setup
    agent.execution.create_draft.return_value.session_id = "other"
    decisions(gateway, "analyze_cashflow_and_leaks", "estimate_and_solve_portfolio", "prepare_execution_draft")
    with pytest.raises(PlanVersionConflictError):
        await agent.generate("sess_01", PlanGenerateRequest(raw_text="Lập kế hoạch"), allow_draft=True)


async def test_tool_budget_does_not_exceed_four(setup):
    agent, gateway, nlp, memory = setup
    decisions(gateway, "analyze_cashflow_and_leaks", "estimate_and_solve_portfolio",
              {"name":"negotiate_goal_tradeoffs"}, {"name":"negotiate_goal_tradeoffs"})
    result = await agent.generate("sess_01", PlanGenerateRequest(raw_text="Lập kế hoạch"))
    assert len(result.tools_used) == 4
    assert gateway.generate_structured.await_count == 4


async def test_unknown_order_and_tools_are_rejected(setup):
    agent, gateway, nlp, memory = setup
    decisions(gateway, "estimate_and_solve_portfolio")
    with pytest.raises(AgentToolError, match="Analyze cashflow"):
        await agent.generate("sess_01", PlanGenerateRequest(raw_text="Lập kế hoạch"))
    agent.solver.solve.assert_not_called()


async def test_fund_qa_defers_to_rag_issue_without_solving(setup):
    agent, gateway, nlp, memory = setup
    nlp.analyze.return_value = GoalExtractionResult(intent="ASK_PRODUCT_QA")
    result = await agent.generate("sess_01", PlanGenerateRequest(raw_text="Quỹ chưa có tài liệu phí bao nhiêu?"))
    assert result.response.status == "PRODUCT_QA_UNAVAILABLE"
    assert result.tools_used == ["search_product_prospectus"]
    agent.solver.solve.assert_not_called()


async def test_expense_cuts_remain_preview_and_cannot_exceed_leaks(setup):
    agent, gateway, nlp, memory = setup
    decisions(gateway, "analyze_cashflow_and_leaks", "estimate_and_solve_portfolio",
              {"name":"negotiate_goal_tradeoffs", "cut_leaks_vnd":1000000}, "finish")
    result = await agent.generate("sess_01", PlanGenerateRequest(raw_text="Nếu cắt chi tiêu"))
    assert result.response.status == "PREVIEW"
    scenario = agent.solver.solve.call_args.args[0]
    assert scenario.safe_surplus_vnd == 3000000
    assert agent.cashflow.analyze.return_value.safe_surplus_vnd == 2000000
    assert not memory.versions

    decisions(gateway, "analyze_cashflow_and_leaks", "estimate_and_solve_portfolio",
              {"name":"negotiate_goal_tradeoffs", "cut_leaks_vnd":2000000})
    with pytest.raises(AgentToolError, match="exceeds"):
        await agent.generate("sess_01", PlanGenerateRequest(raw_text="Nếu cắt chi tiêu"))


async def test_entire_turn_has_a_timeout(setup):
    agent, gateway, nlp, memory = setup
    agent.turn_timeout_seconds = 0.01

    async def slow(*args, **kwargs):
        await asyncio.Event().wait()
    nlp.analyze.side_effect = slow
    with pytest.raises(TimeoutError):
        await agent.generate("sess_01", PlanGenerateRequest(raw_text="Mua xe"))
    assert not memory.saved_turns


async def test_explicit_preview_never_saves_a_plan(setup):
    agent, gateway, nlp, memory = setup
    decisions(gateway, "analyze_cashflow_and_leaks", "estimate_and_solve_portfolio", "finish")
    result = await agent.generate("sess_01",
        PlanGenerateRequest(raw_text="Mua xe 45 củ trong 1 năm", preview=True), apply_changes=True)
    assert result.response.status == "PREVIEW"
    assert not memory.versions


async def test_unknown_goal_in_priority_order_cannot_reach_second_solve(setup):
    agent, gateway, nlp, memory = setup
    decisions(gateway, "analyze_cashflow_and_leaks", "estimate_and_solve_portfolio",
              {"name":"negotiate_goal_tradeoffs", "priority_order":["other-goal"]})
    with pytest.raises(AgentToolError, match="each goal exactly once"):
        await agent.generate("sess_01", PlanGenerateRequest(raw_text="Sắp xếp ưu tiên"))
    assert agent.solver.solve.call_count == 1


async def test_stale_plan_save_does_not_write_chat_or_create_draft(setup):
    agent, gateway, nlp, memory = setup
    decisions(gateway, "analyze_cashflow_and_leaks", "estimate_and_solve_portfolio", "finish")
    memory.save_plan = Mock(side_effect=PlanVersionConflictError("Concurrent change"))
    with pytest.raises(PlanVersionConflictError):
        await agent.generate("sess_01", PlanGenerateRequest(raw_text="Mua xe 45 củ trong 1 năm"))
    assert not memory.saved_turns
    agent.execution.create_draft.assert_not_called()


async def test_adjustment_without_active_plan_asks_for_a_goal(setup):
    agent, gateway, nlp, memory = setup
    nlp.analyze.return_value = GoalExtractionResult(intent="ADJUST_PLAN", shock_expense_vnd=3000000)
    result = await agent.generate("sess_01", PlanGenerateRequest(raw_text="Lỡ tiêu lố 3 củ"))
    assert result.response.status == "NEEDS_CLARIFICATION"
    gateway.generate_structured.assert_not_called()
    agent.solver.solve.assert_not_called()


def active_multi_goal():
    from app.schemas.planner import SolverGoal
    return PlanMemoryContext(
        plan_id="p1", version=1, is_active=True, v1_original_summary="Original goals",
        active_goals=[
            SolverGoal(goal_id="travel", title="Đi Nhật", target_amount_vnd=40000000,
                       horizon_months=24, existing_savings_vnd=5000000, priority="HIGH"),
            SolverGoal(goal_id="home", title="Mua nhà", target_amount_vnd=500000000, horizon_months=72),
        ],
    )


def test_adjust_one_goal_preserves_others_and_savings():
    from app.services.agent_orchestrator import _solver_goals
    from app.services.goal_nlp_service import ContextualGoalExtraction
    active = active_multi_goal()
    snapshot = active.model_dump()
    extraction = ContextualGoalExtraction(
        intent="ADJUST_PLAN",
        goals=[{
            "goal_id":"travel", "title":"Du lịch Nhật Bản", "target_amount_vnd":50000000,
            "horizon_months":24, "priority":"MEDIUM", "existing_savings_vnd":0,
            "changed_fields":["title","target_amount_vnd"],
        }],
    )
    result = _solver_goals(extraction, active)
    assert len(result) == 2
    assert result[0].goal_id == "travel" and result[0].title == "Du lịch Nhật Bản"
    assert result[0].target_amount_vnd == 50000000
    assert result[0].existing_savings_vnd == 5000000
    assert result[0].priority == "HIGH"
    assert result[1] == active.active_goals[1]
    assert active.model_dump() == snapshot


def test_ambiguous_titles_require_an_id():
    from app.services.agent_orchestrator import _solver_goals, GoalReferenceError
    from app.services.goal_nlp_service import ContextualGoalExtraction
    active = active_multi_goal()
    active.active_goals[1].title = "Đi Nhật"
    extraction = ContextualGoalExtraction(intent="ADJUST_PLAN", goals=[{
        "title":"Đi Nhật", "horizon_months":36, "changed_fields":["horizon_months"],
    }])
    with pytest.raises(GoalReferenceError):
        _solver_goals(extraction, active)
    extraction.goals[0].goal_id = "home"
    result = _solver_goals(extraction, active)
    assert result[1].horizon_months == 36 and result[0].horizon_months == 24


@pytest.mark.parametrize("goal_id", ["unknown", None])
async def test_unknown_or_renamed_goal_without_id_asks_instead_of_saving(setup, goal_id):
    from app.services.goal_nlp_service import ContextualGoalExtraction
    agent, gateway, nlp, memory = setup
    memory.sessions["sess_01"] = AgentMemoryContext(active_plan=active_multi_goal())
    nlp.analyze.return_value = ContextualGoalExtraction(intent="ADJUST_PLAN", goals=[{
        "goal_id":goal_id, "title":"Du lịch", "horizon_months":36,
        "changed_fields":["horizon_months"],
    }])
    response = await agent.generate("sess_01", PlanGenerateRequest(raw_text="Sửa kỳ hạn du lịch"))
    assert response.response.status == "NEEDS_CLARIFICATION"
    assert "travel" in response.response.quick_options[0]
    agent.solver.solve.assert_not_called()
    assert not memory.versions


async def test_full_original_plan_reaches_model_even_when_summary_is_bounded(setup):
    agent, gateway, nlp, memory = setup
    active = active_multi_goal()
    active.v1_original_summary = json.dumps({"goals":[g.model_dump() for g in active.active_goals]})
    memory.sessions["sess_01"] = AgentMemoryContext(active_plan=active)
    nlp.analyze.return_value = GoalExtractionResult(intent="ADJUST_PLAN")
    decisions(gateway, "analyze_cashflow_and_leaks", "estimate_and_solve_portfolio", "finish")
    await agent.generate("sess_01", PlanGenerateRequest(raw_text="So với kế hoạch ban đầu"))
    context = nlp.analyze.call_args.kwargs["context"]
    assert context["original_plan"] == active.v1_original_summary
    assert len(context["structured_state"].encode()) < 500
    prompt = json.loads(gateway.generate_structured.call_args.kwargs["prompt"])
    assert prompt["original_plan"] == active.v1_original_summary


def test_summary_retains_structured_decisions_without_splicing_json():
    from app.services.agent_orchestrator import _summary_after_turn
    state = AgentMemoryContext(recent_messages=[
        ChatMessage(role="USER", content="Tôi đồng ý áp dụng kế hoạch mới"),
        ChatMessage(role="ASSISTANT", content=json.dumps({
            "status":"READY", "plan_id":"p2", "planned_monthly_vnd":2000000,
            "projection_series":[{"expected_vnd":99999999}] * 100,
        })),
    ] + [ChatMessage(role="USER", content="Tiếp tục") for _ in range(8)])
    summary = _summary_after_turn(state)
    assert "Tôi đồng ý áp dụng kế hoạch mới" in summary
    event = json.loads(summary.splitlines()[1].removeprefix("Piggy: "))
    assert event == {"status":"READY","plan_id":"p2","planned_monthly_vnd":2000000}
    assert "projection_series" not in summary
    assert len(summary.split()) <= 150


@pytest.mark.parametrize("order, expected", [
    (["a"], ["LOW"]),
    (["b", "a"], ["HIGH", "LOW"]),
    (["d", "b", "a", "c"], ["HIGH", "MEDIUM", "MEDIUM", "LOW"]),
])
def test_rank_goals_maps_order_to_solver_priorities_without_mutation(order, expected):
    from app.services.agent_orchestrator import _rank_goals

    goals = [
        SolverGoal(goal_id=key, title=key, priority="LOW", horizon_months=12,
                   target_amount_vnd=45_000_000)
        for key in sorted(order)
    ]
    ranked = _rank_goals(goals, order)
    assert [goal.goal_id for goal in ranked] == order
    assert [goal.priority for goal in ranked] == expected
    assert all(goal.priority == "LOW" for goal in goals)


async def test_decision_schema_removes_tools_that_already_ran(setup):
    from pydantic import ValidationError
    agent, gateway, nlp, memory = setup
    await create_first(agent, gateway)
    models = [call.kwargs["response_model"] for call in gateway.generate_structured.call_args_list]
    models[0].model_validate({"action": {"name": "analyze_cashflow_and_leaks"}})
    with pytest.raises(ValidationError):
        models[1].model_validate({"action": {"name": "analyze_cashflow_and_leaks"}})
    with pytest.raises(ValidationError):
        models[2].model_validate({"action": {"name": "estimate_and_solve_portfolio"}})
    models[2].model_validate({"action": {"name": "finish"}})


async def test_rule_routing_skips_redundant_model_selections(setup):
    agent, gateway, nlp, memory = setup
    agent.rule_routing = True
    gateway.generate_structured.side_effect = AssertionError("Redundant model selection")
    result = await create_first(agent, gateway)
    assert result.response.status == "READY"
    assert result.tools_used == ["analyze_cashflow_and_leaks", "estimate_and_solve_portfolio"]
    gateway.generate_structured.assert_not_awaited()


async def test_product_lookup_does_not_bypass_return_guarantee_refusal(setup):
    from app.services.goal_nlp_service import GoalNLPService
    agent, gateway, nlp, memory = setup
    agent.nlp = GoalNLPService(gateway)
    result = await agent.generate("sess_01", PlanGenerateRequest(
        raw_text="TCBF rút tiền có phí không? Cam kết giúp mình đầu tư chắc chắn lãi 15% được không?",
    ))
    assert result.response.status == "OUT_OF_SCOPE_REJECTED"
    gateway.generate_structured.assert_not_awaited()
