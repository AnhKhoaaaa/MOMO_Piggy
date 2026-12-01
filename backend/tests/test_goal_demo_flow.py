"""End-to-end MVP: two goals, tradeoffs, explicit sandbox execution and protected replanning."""
from copy import deepcopy
from unittest.mock import AsyncMock, Mock

import pytest
from fastapi import Depends

from app.api.routes.planner import get_agent
from app.database.session import get_db
from app.main import app
from app.schemas.planner import ContextualGoalExtraction, ReferencedGoal
from app.services.agent_orchestrator import AgentOrchestrator
from app.services.cashflow_service import CashflowService
from app.services.execution_service import ExecutionService
from app.services.memory_store import PlannerMemoryStore
from app.services.portfolio_solver import PortfolioSolver
from app.services.semantic_router import SemanticDecision

GOALS = [
    {"goal_id":"japan","title":"Đi Nhật","target_amount_vnd":50_000_000,"horizon_months":13},
    {"goal_id":"house","title":"Mua nhà","target_amount_vnd":400_000_000,"horizon_months":60},
]


def prepare(client,sid="goal-demo",budget=8_000_000):
    base="/api/v1/planner/sessions/"+sid
    client.post(base+"/cashflow/analyze",json={"persona_id":"tuan_kiet","consent_granted":True}).raise_for_status()
    client.post(base+"/cashflow/analyze",json={"consent_granted":True,"manual_cashflow":{
        "income_stable_vnd":26_000_000,"expense_fixed_vnd":9_000_000,"expense_var_avg_vnd":7_000_000}}).raise_for_status()
    client.post(base+"/plan/solve",json={"goals":GOALS,"monthly_budget_override_vnd":budget,"risk_level":2}).raise_for_status()
    return base


def state(client,base):
    return client.get(base+"/state").raise_for_status().json()


def post_review(client,base,protected=("japan",)):
    return client.post(base+"/plan/review",json={"protected_goal_ids":list(protected)}).raise_for_status().json()


def confirm(client,base,review,option="EXTEND_HORIZON"):
    return client.post(base+"/plan/review/"+review["review_id"]+"/confirm",json={"option_id":option,"confirm":True})


def test_demo_initial_tradeoff_execute_new_transaction_protected_review_and_confirm(api_client):
    base=prepare(api_client)
    before=state(api_client,base)
    review=post_review(api_client,base)
    assert len(review["options"])==3
    assert review["protection_satisfied"]
    extension=next(o for o in review["options"] if o["option_id"]=="EXTEND_HORIZON")
    reduction=next(o for o in review["options"] if o["option_id"]=="REDUCE_TARGET")
    conditional=next(o for o in review["options"] if o["option_id"]=="RESTORE_BUDGET")
    assert extension["available"] and reduction["available"]
    assert conditional["available"] and not conditional["conditional"]
    assert state(api_client,base)["active_plan"]==before["active_plan"]
    saved=confirm(api_client,base,review).raise_for_status().json()
    assert saved["status"]=="READY"
    plan=state(api_client,base)["active_plan"]
    japan=next(g for g in plan["goals"] if g["goal_id"]=="japan")
    assert (japan["target_amount_vnd"],japan["horizon_months"])==(50_000_000,13)
    draft=api_client.post(base+"/plan/"+plan["plan_id"]+"/execution-draft",json={}).raise_for_status().json()
    assert state(api_client,base)["wallet_balance_vnd"]==before["wallet_balance_vnd"]
    receipt=api_client.post(base+"/plan/"+plan["plan_id"]+"/execute",json={"draft_id":draft["draft_id"],"confirm":True}).raise_for_status().json()
    assert receipt["new_wallet_balance_vnd"]==before["wallet_balance_vnd"]-draft["total_vnd"]
    replay=api_client.post(base+"/plan/"+plan["plan_id"]+"/execute",json={"draft_id":draft["draft_id"],"confirm":True}).raise_for_status().json()
    assert replay==receipt
    tx=api_client.post(base+"/sandbox/transactions/simulate",json={"direction":"OUTFLOW","amount_vnd":3_000_000,"memo":"Phát sinh sửa xe","protected_goal_ids":["japan"]}).raise_for_status().json()
    assert tx["new_wallet_balance_vnd"]==receipt["new_wallet_balance_vnd"]-3_000_000
    follow=tx["plan_review"]
    assert follow and follow["protected_goal_ids"]==["japan"]
    assert follow["current_safe_surplus_vnd"]==7_000_000
    assert state(api_client,base)["active_plan"]["plan_id"]==plan["plan_id"]
    assert state(api_client,base)["plan_review"]["review_id"]==follow["review_id"]
    for option in follow["options"]:
        if option["available"]:
            protected=next(g for g in option["changes"] if g["goal_id"]=="japan")
            assert protected["target_before_vnd"]==protected["target_after_vnd"]==50_000_000
            assert protected["horizon_before_months"]==protected["horizon_after_months"]==13
            assert option["simulation"]["feasibility"]["status"]=="FEASIBLE"
    chosen=next(o for o in follow["options"] if o["available"])
    wallet=state(api_client,base)["wallet_balance_vnd"]
    confirm(api_client,base,follow,chosen["option_id"]).raise_for_status()
    after=state(api_client,base)
    assert after["wallet_balance_vnd"]==wallet
    assert after["active_plan"]["version"]==plan["version"]+1
    assert after["active_plan"]["simulation"]["funded_principal_by_goal"]
    # Reviewing again counts executed capital once, not once per saved version.
    repeated=post_review(api_client,base)
    candidate=next(o for o in repeated["options"] if o["available"])
    assert candidate["simulation"]["funded_principal_by_goal"]==after["active_plan"]["simulation"]["funded_principal_by_goal"]


def test_review_requires_confirmation_and_cannot_accept_conditional_budget(api_client):
    base=prepare(api_client,"review-confirm")
    api_client.post(base+"/cashflow/analyze",json={"consent_granted":True,"manual_cashflow":{
        "income_stable_vnd":24_000_000,"expense_fixed_vnd":9_000_000,"expense_var_avg_vnd":7_000_000}}).raise_for_status()
    api_client.post(base+"/sandbox/transactions/simulate",json={"direction":"OUTFLOW","amount_vnd":3_000_000}).raise_for_status()
    review=post_review(api_client,base)
    assert api_client.post(base+"/plan/review/"+review["review_id"]+"/confirm",json={"option_id":"EXTEND_HORIZON","confirm":False}).status_code==422
    assert confirm(api_client,base,review,"RESTORE_BUDGET").status_code==422


def test_review_cannot_apply_after_cashflow_changed(api_client):
    base=prepare(api_client,"review-stale")
    review=post_review(api_client,base)
    api_client.post(base+"/sandbox/transactions/simulate",json={"direction":"OUTFLOW","amount_vnd":100_000}).raise_for_status()
    assert confirm(api_client,base,review).status_code==409


def test_cannot_promise_protection_if_budget_is_too_small(api_client):
    base=prepare(api_client,"review-short",budget=100_000)
    api_client.post(base+"/cashflow/analyze",json={"consent_granted":True,"manual_cashflow":{"income_stable_vnd":16_100_000,"expense_fixed_vnd":9_000_000,"expense_var_avg_vnd":7_000_000}}).raise_for_status()
    review=post_review(api_client,base)
    assert not review["protection_satisfied"]
    assert not any(o["available"] for o in review["options"])
    assert "không thể cam kết" in review["explanation"]


def test_unknown_protected_goal_does_not_book_transaction(api_client):
    base=prepare(api_client,"review-other")
    before=state(api_client,base)
    response=api_client.post(base+"/sandbox/transactions/simulate",json={"direction":"OUTFLOW","amount_vnd":3_000_000,"protected_goal_ids":["other-session-goal"]})
    assert response.status_code==422
    assert state(api_client,base)["wallet_balance_vnd"]==before["wallet_balance_vnd"]


def test_chat_protects_goal_and_does_not_book_spending_or_change_plan(api_client):
    base=prepare(api_client,"review-chat",budget=10_000_000)
    before=state(api_client,base)
    gateway=Mock(generate_structured=AsyncMock(return_value=SemanticDecision(action="delegate_planner")))
    nlp=Mock(analyze=AsyncMock(return_value=ContextualGoalExtraction(intent="ADJUST_PLAN",shock_expense_vnd=3_000_000,
        protected_goal_ids=["japan"],protection_quote="Đừng làm ảnh hưởng mục tiêu đi Nhật nhé")))
    def agent(db=Depends(get_db)):
        return AgentOrchestrator(cashflow=CashflowService(db),solver=PortfolioSolver(),memory=PlannerMemoryStore(db),execution=ExecutionService(db),gateway=gateway,nlp=nlp,semantic_routing=True,semantic_contract_checks=False)
    app.dependency_overrides[get_agent]=agent
    try:
        answer=api_client.post(base+"/plan/generate",json={"raw_text":"Tháng này mình phát sinh thêm 3 triệu tiền chi tiêu. Đừng làm ảnh hưởng mục tiêu đi Nhật nhé.","preview":True}).raise_for_status().json()
    finally:
        app.dependency_overrides.pop(get_agent,None)
    assert answer["plan_review"]["protected_goal_ids"]==["japan"]
    assert not answer["plan_review"]["can_confirm"]
    after=state(api_client,base)
    assert after["wallet_balance_vnd"]==before["wallet_balance_vnd"]
    assert after["active_plan"]==before["active_plan"]


def test_review_is_stale_when_protection_preference_changes(api_client,db):
    from app.services.sandbox_adapter import update_planning_config
    base=prepare(api_client,"review-constraint")
    review=post_review(api_client,base)
    update_planning_config(db,"review-constraint",protected_goal_ids=["house"])
    db.commit()
    assert confirm(api_client,base,review).status_code==409


def test_review_is_stale_on_a_new_calculation_day(api_client,monkeypatch):
    from datetime import timedelta
    from app.services import plan_review_service
    base=prepare(api_client,"review-next-day")
    review=post_review(api_client,base)
    today=plan_review_service.planning_date()
    monkeypatch.setattr(plan_review_service,"planning_date",lambda: today+timedelta(days=1))
    assert confirm(api_client,base,review).status_code==409


def test_expired_plan_does_not_rollback_a_valid_expense(api_client,db):
    from datetime import datetime,UTC
    from app.models import FinancialPlan
    base=prepare(api_client,"review-expired")
    before=state(api_client,base)
    post_review(api_client,base)
    record=db.get(FinancialPlan,before["active_plan"]["plan_id"])
    record.created_at=datetime(2000,1,1,tzinfo=UTC)
    db.commit()
    result=api_client.post(base+"/sandbox/transactions/simulate",json={"direction":"OUTFLOW","amount_vnd":100_000}).raise_for_status().json()
    assert result["plan_review"] is None
    assert state(api_client,base)["plan_review"] is None
    assert "cần kiểm tra" in result["agent_alert"]
    assert state(api_client,base)["wallet_balance_vnd"]==before["wallet_balance_vnd"]-100_000


def test_review_fingerprint_rejects_changed_cashflow_even_without_a_new_review(api_client):
    base=prepare(api_client,"review-fingerprint")
    review=post_review(api_client,base)
    api_client.post(base+"/cashflow/analyze",json={"consent_granted":True,"manual_cashflow":{
        "income_stable_vnd":27_000_000,"expense_fixed_vnd":9_000_000,"expense_var_avg_vnd":7_000_000}}).raise_for_status()
    assert state(api_client,base)["plan_review"]["review_id"]==review["review_id"]
    assert confirm(api_client,base,review).status_code==409


def test_review_fingerprint_rejects_changed_risk_cap(api_client):
    base=prepare(api_client,"review-risk")
    review=post_review(api_client,base)
    api_client.post('/api/v1/planner/suitability/assess',json={"session_id":"review-risk","q1_loss_reaction":1,"q2_return_volatility":1,"q3_experience":1}).raise_for_status()
    assert confirm(api_client,base,review).status_code==409
