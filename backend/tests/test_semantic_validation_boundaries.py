"""Independent regressions for validation, repair, and pending trust boundaries."""
from reviewed_history import reviewed_history
from unittest.mock import AsyncMock, Mock

import pytest
from fastapi import Depends

from app.api.routes.planner import get_agent
from app.database.session import get_db
from app.main import app
from app.services import core_chat_service
from app.services.agent_orchestrator import AgentOrchestrator
from app.services.cashflow_service import CashflowService
from app.services.execution_service import ExecutionService
from app.services.memory_store import PlannerMemoryStore
from app.services.portfolio_solver import PortfolioSolver
from app.services.sandbox_adapter import get_planning_config
from app.services.semantic_router import SemanticDecision, SemanticInputReview, interpret_input_review


def test_current_correction_is_not_ignored_when_candidate_copies_inherited_value():
    text = "Sửa chi thiết yếu thành 8 triệu mỗi tháng."
    decision = SemanticDecision(action="assess_emergency_fund", arguments={
        "tool":"assess_emergency_fund","essential_monthly_vnd":6_000_000})
    review = SemanticInputReview(parameter_issues=[{
        "field":"essential_monthly_vnd","kind":"OMITTED","quote":text,
        "reason":"Người dùng thay 6 triệu bằng 8 triệu nhưng candidate giữ giá trị cũ."}])
    redirect, fields, problem = interpret_input_review(review,decision,text,
        {"tool":"assess_emergency_fund","essential_monthly_vnd":6_000_000})
    assert redirect is None and fields == ["essential_monthly_vnd"] and problem


@pytest.mark.parametrize("reverse",[False,True])
def test_unsupported_fixed_actual_constraint_wins_independently_of_issue_order(reverse):
    text = "Đổi hạn mua xe thành 24 tháng nhưng phải giữ nguyên số thực góp 3 triệu mỗi tháng."
    issues = [
        {"kind":"GOAL_CHANGE","quote":text,"reason":"Roadmap không sửa hạn của goal."},
        {"kind":"FIXED_ACTUAL_CONTRIBUTION","quote":text,"reason":"Planner chưa khóa được actual contribution."},
    ]
    if reverse:
        issues.reverse()
    decision = SemanticDecision(action="build_roadmap",arguments={"tool":"build_roadmap"})
    redirect, fields, problem = interpret_input_review(SemanticInputReview(unhandled_inputs=issues),decision,text,{})
    assert redirect.action == "clarify" and redirect.resume_action == "build_roadmap"
    assert "chưa khóa" in redirect.clarification_question
    assert fields == [] and problem is None


def test_redirect_cannot_bypass_quote_validation_of_a_later_unhandled_item():
    text = "Đổi hạn mua xe thành 24 tháng."
    decision = SemanticDecision(action="build_roadmap",arguments={"tool":"build_roadmap"})
    review = SemanticInputReview(unhandled_inputs=[
        {"kind":"GOAL_CHANGE","quote":text,"reason":"Cần planner sửa hạn."},
        {"kind":"FIXED_ACTUAL_CONTRIBUTION","quote":"Nguồn không có trong user message","reason":"Không có bằng chứng."},
    ])
    redirect, _, problem = interpret_input_review(review,decision,text,{})
    assert redirect is None and problem


@pytest.fixture
def boundary_gateway():
    gateway = Mock(generate_structured=AsyncMock())
    def override(db=Depends(get_db)):
        return AgentOrchestrator(cashflow=CashflowService(db),solver=PortfolioSolver(),
            memory=PlannerMemoryStore(db),execution=ExecutionService(db),gateway=gateway,
            semantic_routing=True,semantic_contract_checks=True)
    app.dependency_overrides[get_agent] = override
    yield gateway
    app.dependency_overrides.pop(get_agent,None)


def test_failed_repair_does_not_promote_unreviewed_budget_into_pending(
    api_client,db,boundary_gateway,monkeypatch,
):
    base = "/api/v1/planner/sessions/validation-boundary"
    reviewed_history(api_client, base+"/cashflow/analyze",json={"persona_id":"tuan_kiet","consent_granted":True}).raise_for_status()
    api_client.post(base+"/plan/solve",json={"goals":[{
        "goal_id":"car","title":"Mua xe","target_amount_vnd":45_000_000,"horizon_months":12}]}).raise_for_status()
    text = "Chia các chặng cho xe, góp 2 triệu mỗi tháng, mức rủi ro 2."
    def decision(budget,risk):
        return SemanticDecision(action="build_roadmap",arguments={
            "tool":"build_roadmap","monthly_budget_vnd":budget,"risk_level":risk},
            evidence=[{"field":"monthly_budget_vnd","quote":"góp 2 triệu mỗi tháng"}])
    boundary_gateway.generate_structured.side_effect = [
        decision(2_000_000,5),
        SemanticInputReview(parameter_issues=[{"field":"risk_level","kind":"UNSUPPORTED",
            "quote":"mức rủi ro 2","reason":"Candidate chọn 5 nhưng người dùng chọn 2."}]),
        decision(9_000_000,2),  # New money fails before its semantic review can run.
        decision(2_000_000,2),SemanticInputReview(),
    ]
    observed = Mock(wraps=core_chat_service.build_roadmap)
    monkeypatch.setattr(core_chat_service,"build_roadmap",observed)
    first = api_client.post(base+"/plan/generate",json={"raw_text":text,"preview":True})
    assert first.status_code == 200
    first = first.json()
    assert first["status"] == "NEEDS_CLARIFICATION"
    observed.assert_not_called()
    pending = get_planning_config(db,"validation-boundary")["core_chat_pending"]["input"]
    assert pending["monthly_budget_vnd"] is None and pending["risk_level"] is None
    second = api_client.post(base+"/plan/generate",json={"raw_text":text,"preview":True,
        "clarification_id":first["clarification_id"]})
    assert second.status_code == 200 and second.json()["status"] == "PRODUCT_QA"
    observed.assert_called_once()
    payload = observed.call_args.args[1]
    assert payload.monthly_budget_vnd == 2_000_000 and payload.risk_level == 2


def test_failed_money_candidate_cannot_make_an_explicitly_replaced_inherited_risk_trusted(
    api_client,db,boundary_gateway,monkeypatch,
):
    base = "/api/v1/planner/sessions/validation-inherited-residual"
    reviewed_history(api_client, base+"/cashflow/analyze",json={"persona_id":"tuan_kiet","consent_granted":True}).raise_for_status()
    api_client.post(base+"/plan/solve",json={"risk_level":5,"goals":[
        {"goal_id":"car","title":"Mua xe","target_amount_vnd":45_000_000,"horizon_months":12},
        {"goal_id":"house","title":"Mua nhà","target_amount_vnd":500_000_000,"horizon_months":72},
    ]}).raise_for_status()
    def decision(budget=None,risk=None,goal=None):
        return SemanticDecision(action="build_roadmap",conversation_mode="continue",arguments={
            "tool":"build_roadmap","goal_id":goal,"monthly_budget_vnd":budget,"risk_level":risk},
            evidence=[{"field":"monthly_budget_vnd","quote":"góp 2 triệu mỗi tháng"}] if budget else [])
    boundary_gateway.generate_structured.side_effect = [
        decision(risk=4),SemanticInputReview(),
        decision(9_000_000,4,"car"),decision(9_000_000,4,"car"),
        decision(2_000_000,goal="car"),SemanticInputReview(),
        decision(risk=2),SemanticInputReview(),
    ]
    observed = Mock(wraps=core_chat_service.build_roadmap)
    monkeypatch.setattr(core_chat_service,"build_roadmap",observed)
    def send(text,pending=None):
        reply=api_client.post(base+"/plan/generate",json={"raw_text":text,"preview":True,"clarification_id":pending})
        assert reply.status_code == 200
        return reply.json()
    first=send("Cho tôi xem các chặng dành tiền, dùng mức rủi ro 4.")
    assert first["status"] == "NEEDS_CLARIFICATION"
    second=send("Cho mua xe: góp 2 triệu mỗi tháng, đổi mức rủi ro thành 2.",first["clarification_id"])
    assert second["status"] == "NEEDS_CLARIFICATION"
    observed.assert_not_called()
    third=send("Mua xe, góp 2 triệu mỗi tháng.",second["clarification_id"])
    assert third["status"] == "NEEDS_CLARIFICATION" and "rủi ro" in third["clarification_question"]
    observed.assert_not_called()
    pending=get_planning_config(db,"validation-inherited-residual")["core_chat_pending"]
    assert pending["unresolved_fields"] == ["risk_level"]
    assert pending["input"]["risk_level"] is None
    assert pending["input"]["goal_id"] == "car"
    assert pending["input"]["monthly_budget_vnd"] == 2_000_000
    final=send("Mức rủi ro 2.",third["clarification_id"])
    assert final["status"] == "PRODUCT_QA"
    observed.assert_called_once()
    assert observed.call_args.args[1].risk_level == 2
    assert observed.call_args.args[1].monthly_budget_vnd == 2_000_000
