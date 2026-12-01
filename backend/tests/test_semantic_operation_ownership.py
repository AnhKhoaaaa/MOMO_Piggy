"""Server-owned planning operations take precedence over invented resume tools."""
import json
from unittest.mock import AsyncMock, Mock

import pytest

from app.schemas.planner import (
    AgentMemoryContext, GoalExtractionResult, PendingClarification,
    PlanGenerateRequest, PlanMemoryContext, SolverGoal,
)
from app.services.semantic_router import SemanticDecision, SemanticInputReview, choose_semantic_action


@pytest.mark.asyncio
@pytest.mark.parametrize("action",["build_roadmap","optimize_portfolio","explain_monthly_contribution"])
async def test_plan_dependent_action_without_saved_plan_delegates_without_inventing_goal(action):
    arguments={"tool":action,"goal_id":"invented-goal"} if action != "explain_monthly_contribution" else None
    gateway=Mock(generate_structured=AsyncMock(return_value=SemanticDecision(
        action=action,conversation_mode="new",arguments=arguments)))
    result=await choose_semantic_action(gateway,PlanGenerateRequest(raw_text="Tôi cần tiền mua máy ảnh sau 20 tháng."),
        AgentMemoryContext(),None,active_plan_state=None,validate_contract=True)
    assert result.action == "delegate_planner"
    assert result.arguments is None
    gateway.generate_structured.assert_awaited_once()


def planning_pending(intent):
    goal=SolverGoal(goal_id="car",title="Mua xe",target_amount_vnd=45_000_000,horizon_months=12)
    pending=PendingClarification(status="NEEDS_CLARIFICATION",clarification_id="planner-horizon",
        clarification_question="Bạn muốn đặt thời hạn bao nhiêu tháng?",
        original_request=PlanGenerateRequest(raw_text="Tôi cần bổ sung thời hạn của mục tiêu."),
        extraction=GoalExtractionResult(intent=intent,goals=[{"title":"Mua xe","target_amount_vnd":45_000_000}]))
    memory=AgentMemoryContext(active_plan=PlanMemoryContext(plan_id="saved-plan",version=2,is_active=True,
        v1_original_summary="Bản gốc của xe",active_goals=[goal]),pending_clarification=pending)
    state={"plan_id":"saved-plan","version":2,"risk_level_input":4,
        "goals":[goal.model_dump(mode="json")],"planned_monthly_vnd":2_000_000,"budget_vnd":2_000_000}
    return memory,state


@pytest.mark.asyncio
@pytest.mark.parametrize("intent",["CREATE_PLAN","ADJUST_PLAN"])
@pytest.mark.parametrize("wrong_action",["build_roadmap","optimize_portfolio","clarify"])
async def test_planner_continuation_with_saved_goal_cannot_be_recast_as_readonly_tool(intent,wrong_action):
    memory,state=planning_pending(intent)
    arguments={"tool":wrong_action,"goal_id":"car"} if wrong_action != "clarify" else None
    gateway=Mock(generate_structured=AsyncMock(side_effect=[
        SemanticDecision(action=wrong_action,conversation_mode="continue",resume_action="build_roadmap",arguments=arguments),
        SemanticInputReview(),
    ]))
    result=await choose_semantic_action(gateway,
        PlanGenerateRequest(raw_text="20 tháng",clarification_id="planner-horizon"),memory,None,
        active_plan_state=state,validate_contract=True)
    assert result.action == "delegate_planner" and result.arguments is None
    assert result.conversation_mode == "continue"
    assert gateway.generate_structured.await_count == 2
    packet=json.loads(gateway.generate_structured.call_args_list[0].kwargs["prompt"])
    assert packet["context"]["pending_origin"] == "planner"
    assert packet["context"]["pending_clarification"]["clarification_id"] == "planner-horizon"
    # The actual review also receives the corrected action, not a stale read-only candidate.
    review=json.loads(gateway.generate_structured.call_args_list[1].kwargs["prompt"])
    assert review["decision"]["action"] == "delegate_planner"
    assert review["decision"]["arguments"] is None


@pytest.mark.asyncio
async def test_explicit_switch_to_risk_can_leave_planner_pending_with_saved_goal():
    memory,state=planning_pending("ADJUST_PLAN")
    gateway=Mock(generate_structured=AsyncMock(side_effect=[
        SemanticDecision(action="assess_risk",conversation_mode="switch",resume_action="build_roadmap",
            arguments={"tool":"assess_risk"}),
        SemanticInputReview(),
    ]))
    result=await choose_semantic_action(gateway,
        PlanGenerateRequest(raw_text="Gác phần thời hạn lại, giờ hỏi tôi vài câu xem chịu lỗ tới đâu.",clarification_id="planner-horizon"),
        memory,None,active_plan_state=state,validate_contract=True)
    assert result.action == "assess_risk" and result.arguments.tool == "assess_risk"
    assert result.conversation_mode == "switch"
    assert gateway.generate_structured.await_count == 2


@pytest.mark.asyncio
@pytest.mark.parametrize("tool",["build_roadmap","optimize_portfolio"])
async def test_no_plan_guard_cannot_be_undone_by_an_old_core_resume_tool(tool):
    pending=PendingClarification(status="NEEDS_CLARIFICATION",clarification_id="no-goal",
        clarification_question="Bạn hãy lập và lưu mục tiêu trước.",
        original_request=PlanGenerateRequest(raw_text="Tôi muốn xem các bước dành tiền."),
        extraction=GoalExtractionResult(intent="ASK_PRODUCT_QA"))
    saved={"clarification_id":"no-goal","field":"goal_id","input":{"tool":tool}}
    gateway=Mock(generate_structured=AsyncMock(side_effect=[
        SemanticDecision(action=tool,conversation_mode="continue",arguments={"tool":tool}),
        SemanticInputReview(),
    ]))
    result=await choose_semantic_action(gateway,
        PlanGenerateRequest(raw_text="Tôi muốn mua máy ảnh 18 triệu sau 20 tháng.",clarification_id="no-goal"),
        AgentMemoryContext(pending_clarification=pending),saved,active_plan_state=None,validate_contract=True)
    assert result.action == "delegate_planner" and result.arguments is None
    gateway.generate_structured.assert_awaited_once()
