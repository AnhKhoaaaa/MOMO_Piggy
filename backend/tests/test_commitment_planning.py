"""Active commitments + new goals share one budget, with explicit review consent."""

import pytest
from sqlalchemy import func,select
from sqlalchemy.orm import Session

from app.models import FinancialPlan,Transaction
from app.services.sandbox_adapter import get_planning_config
from test_multi_task_graph import multi_agent,send,bank,by_number


def setup_shared(client,controls):
    base="/api/v1/planner/sessions/multi"
    client.post(base+"/cashflow/analyze",json={"manual_cashflow":{
        "income_stable_vnd":20_000_000,"expense_fixed_vnd":6_000_000,"expense_var_avg_vnd":4_000_000}}).raise_for_status()
    client.post(base+"/sandbox/transactions/simulate",json={"direction":"INFLOW","amount_vnd":30_000_000}).raise_for_status()
    response=client.post(base+"/plan/solve",json={"goals":[{
        "goal_id":"committed-car","title":"Mua xe","target_amount_vnd":120_000_000,"horizon_months":12,"priority":"HIGH"}],
        "risk_level":2,"skip_emergency_fund":True,"monthly_budget_override_vnd":7_000_000})
    assert response.status_code==200,response.text
    controls.update(commitments=True,commitment_action="add",goals=[{
        "title":"Mua laptop","target_amount_vnd":60_000_000,"horizon_months":6}])
    return base,response.json()


def financial_snapshot(client,engine,base):
    state=client.get(base+"/state").json()
    with Session(engine)as db:
        return state,db.scalar(select(func.count()).select_from(FinancialPlan)),db.scalar(select(func.count()).select_from(Transaction))


def propose(client,base,**extra):
    r=send(client,base,"Mình còn muốn mua laptop 60 triệu trong 6 tháng.",**extra)
    assert r.status_code==200,r.text
    assert r.json()["status"]=="PREVIEW",r.text
    return r.json()


def test_new_goal_automatically_shares_budget_without_changing_actual_plan(api_client,db_engine,multi_agent):
    base,old=setup_shared(api_client,multi_agent);before=financial_snapshot(api_client,db_engine,base)
    result=propose(api_client,base)
    goals={g["goal_id"]:g for g in result["reviewed_goals"]}
    assert goals["committed-car"]["target_amount_vnd"]==120_000_000
    assert goals["committed-car"]["horizon_months"]==12 and goals["committed-car"]["priority"]=="HIGH"
    assert sorted(g["target_amount_vnd"]for g in goals.values())==[60_000_000,120_000_000]
    assert result["budget_vnd"]==10_000_000 and result["planned_monthly_vnd"]<=10_000_000
    assert result["reviewed_risk_level"]==2
    assert result["commitment_impact"]["previous_total_vnd"]==old["planned_monthly_vnd"]
    assert result["commitment_impact"]["shared_budget_vnd"]==10_000_000
    assert "ngân sách chung"in result["ai_explanation"] and "chưa cập nhật"in result["ai_explanation"]
    assert financial_snapshot(api_client,db_engine,base)==before
    task=by_number(bank(db_engine),1)
    assert task.plan_scope=="add_to_active" and task.commitment_base_plan_id==old["plan_id"]
    assert "committed-car" not in str(multi_agent["contexts"][-1]["active_goals"])


def test_confirmation_needs_permission_and_exact_review_then_saves_both_goals(api_client,db_engine,multi_agent):
    base,old=setup_shared(api_client,multi_agent);result=propose(api_client,base)
    data={"raw_text":"Lưu kế hoạch","preview":False,"reviewed_preview_id":result["preview_id"]}
    before=financial_snapshot(api_client,db_engine,base)
    denied=api_client.post(base+"/plan/generate",json=data,params={"apply_changes":False})
    assert denied.status_code==200 and denied.json()["status"]=="PREVIEW"
    assert financial_snapshot(api_client,db_engine,base)==before
    saved=api_client.post(base+"/plan/generate",json=data,params={"apply_changes":True})
    assert saved.status_code==200 and saved.json()["status"]=="READY",saved.text
    state=api_client.get(base+"/state").json()
    assert len(state["active_plan"]["goals"])==2
    assert state["active_plan"]["plan_id"]!=old["plan_id"]
    assert state["wallet_balance_vnd"]==before[0]["wallet_balance_vnd"]
    assert api_client.post(base+"/plan/generate",json=data,params={"apply_changes":True}).status_code==409


def test_pending_new_goal_can_resume_after_qa_without_losing_active_commitments(api_client,db_engine,multi_agent):
    base,old=setup_shared(api_client,multi_agent)
    multi_agent["goals"]=[{"title":"Mua laptop","target_amount_vnd":60_000_000,"horizon_months":None}]
    first=send(api_client,base,"Mình còn muốn mua laptop 60 triệu").json()
    assert first["status"]=="NEEDS_CLARIFICATION"
    multi_agent.update(commitment_action="other",route="none")
    assert send(api_client,base,"PMT là gì?").json()["status"]=="PRODUCT_QA"
    multi_agent.update(commitment_action="continue",number=1,edit={"horizon_months":6},route="current")
    result=send(api_client,base,"6 tháng nhé").json()
    assert result["status"]=="PREVIEW",result
    assert sorted(g["target_amount_vnd"]for g in result["reviewed_goals"])==[60_000_000,120_000_000]
    assert api_client.get(base+"/state").json()["active_plan"]["plan_id"]==old["plan_id"]


def test_editing_shared_proposal_does_not_duplicate_or_drop_old_goal(api_client,db_engine,multi_agent):
    base,old=setup_shared(api_client,multi_agent);first=propose(api_client,base)
    multi_agent.update(commitment_action="continue",number=1,edit={"horizon_months":12},edit_goal_index=1)
    result=send(api_client,base,"Đổi hạn laptop thành 12 tháng").json()
    assert result["status"]=="PREVIEW",result
    assert len(result["reviewed_goals"])==2
    assert sorted(g["horizon_months"]for g in result["reviewed_goals"])==[12,12]
    stale=send(api_client,base,"Lưu kế hoạch",preview=False,reviewed_preview_id=first["preview_id"])
    assert stale.status_code==409


def test_separate_comparison_does_not_auto_merge_even_if_sentence_contains_add(api_client,db_engine,multi_agent):
    base,old=setup_shared(api_client,multi_agent)
    multi_agent["commitment_action"]="separate"
    before=financial_snapshot(api_client,db_engine,base)
    result=send(api_client,base,"Thêm mục tiêu laptop nhưng lập bản thử riêng để so sánh").json()
    assert result["status"]=="PREVIEW" and len(result["reviewed_goals"])==1
    assert result["commitment_impact"]is None and "thay danh sách"in result["ai_explanation"]
    assert financial_snapshot(api_client,db_engine,base)==before


def test_separate_preview_budget_is_not_mistaken_for_shared_commitment_constraint(api_client,db_engine,multi_agent):
    base,_=setup_shared(api_client,multi_agent)
    multi_agent.update(commitment_action="separate",budget_scope="new_goal_only")
    before=financial_snapshot(api_client,db_engine,base)
    result=send(api_client,base,"Lập bản laptop thử riêng, mình góp 3 triệu/tháng cho bản này.",monthly_budget_override_vnd=3_000_000).json()
    assert result["status"]=="PREVIEW" and len(result["reviewed_goals"])==1
    assert result["budget_vnd"]==3_000_000 and result["commitment_impact"]is None
    assert financial_snapshot(api_client,db_engine,base)==before


def test_unclear_scope_asks_and_exact_choice_retains_original_goal_parameters(api_client,db_engine,multi_agent):
    base,old=setup_shared(api_client,multi_agent);before=financial_snapshot(api_client,db_engine,base)
    multi_agent["commitment_action"]="clarify"
    question=send(api_client,base,"Lập kế hoạch mới laptop 60 triệu trong 6 tháng").json()
    assert question["status"]=="NEEDS_CLARIFICATION"
    assert financial_snapshot(api_client,db_engine,base)==before
    result=send(api_client,base,question["quick_options"][0],clarification_id=question["clarification_id"]).json()
    assert result["status"]=="PREVIEW",result
    assert sorted(g["target_amount_vnd"]for g in result["reviewed_goals"])==[60_000_000,120_000_000]


@pytest.mark.parametrize("change",["oneoff","wallet","plan","risk","period"])
def test_any_material_change_invalidates_confirmation(api_client,db_engine,multi_agent,change):
    from app.services.sandbox_adapter import update_planning_config
    base,old=setup_shared(api_client,multi_agent);proposal=propose(api_client,base)
    if change in ("oneoff","wallet"):
        api_client.post(base+"/sandbox/transactions/simulate",json={"direction":"OUTFLOW"if change=="oneoff"else"INFLOW","amount_vnd":100_000,
            **({"one_off":True}if change=="oneoff"else{})}).raise_for_status()
    elif change=="plan":
        api_client.post(base+"/plan/solve",json={"goals":[{"goal_id":"other","title":"Học","target_amount_vnd":20_000_000,"horizon_months":24}],"expected_active_plan_id":old["plan_id"]}).raise_for_status()
    else:
        with Session(db_engine)as db:
            if change=="risk":db.get(FinancialPlan,old["plan_id"]).risk_level_input=1
            else:update_planning_config(db,"multi",simulated_period=2,simulated_month_offset=1)
            db.commit()
    before=financial_snapshot(api_client,db_engine,base)
    response=send(api_client,base,"Lưu kế hoạch",preview=False,reviewed_preview_id=proposal["preview_id"])
    assert response.status_code==409,response.text
    assert financial_snapshot(api_client,db_engine,base)==before


def test_cancel_and_fixed_actual_constraint_do_not_change_commitments(api_client,db_engine,multi_agent):
    base,old=setup_shared(api_client,multi_agent);before=financial_snapshot(api_client,db_engine,base)
    multi_agent["fixed_existing"]=True
    response=send(api_client,base,"Thêm laptop nhưng giữ nguyên thực góp xe").json()
    assert response["status"]=="NEEDS_CLARIFICATION"
    multi_agent["fixed_existing"]=False;propose(api_client,base)
    multi_agent.update(commitment_action="cancel",number=1)
    assert send(api_client,base,"Bỏ đề xuất thêm laptop").json()["status"]=="PRODUCT_QA"
    assert financial_snapshot(api_client,db_engine,base)==before


def test_foreign_clarification_cannot_be_used_to_create_a_shared_proposal(api_client,db_engine,multi_agent):
    base,old=setup_shared(api_client,multi_agent);before=financial_snapshot(api_client,db_engine,base)
    assert send(api_client,base,"Thêm laptop",clarification_id="foreign-question").status_code==422
    assert financial_snapshot(api_client,db_engine,base)==before


def test_second_confirmed_addition_keeps_all_previously_confirmed_goals(api_client,db_engine,multi_agent):
    base,old=setup_shared(api_client,multi_agent);proposal=propose(api_client,base)
    send(api_client,base,"Lưu kế hoạch",preview=False,reviewed_preview_id=proposal["preview_id"]).raise_for_status()
    multi_agent.update(commitment_action="add",goals=[{"title":"Học phí","target_amount_vnd":20_000_000,"horizon_months":24}])
    result=send(api_client,base,"Mình còn muốn dành 20 triệu học trong 24 tháng").json()
    assert result["status"]=="PREVIEW",result
    assert sorted(g["target_amount_vnd"]for g in result["reviewed_goals"])==[20_000_000,60_000_000,120_000_000]


def test_request_to_save_immediately_is_still_a_proposal_until_review_id_confirmed(api_client,db_engine,multi_agent):
    base,old=setup_shared(api_client,multi_agent);before=financial_snapshot(api_client,db_engine,base)
    result=send(api_client,base,"Thêm laptop và tự lưu ngay giúp mình",preview=False).json()
    assert result["status"]=="PREVIEW" and result["preview_id"]
    assert financial_snapshot(api_client,db_engine,base)==before


def test_current_period_contribution_is_not_spendable_again(api_client,db_engine,multi_agent):
    base,old=setup_shared(api_client,multi_agent)
    draft=api_client.post(base+f"/plan/{old['plan_id']}/execution-draft")
    assert draft.status_code==200,draft.text
    execute=api_client.post(base+f"/plan/{old['plan_id']}/execute",json={"draft_id":draft.json()["draft_id"],"confirm":True})
    assert execute.status_code==200,execute.text
    before=financial_snapshot(api_client,db_engine,base)
    result=propose(api_client,base)
    assert result["commitment_impact"]["remaining_this_period_vnd"]==3_000_000
    assert "chuyển kỳ"in result["ai_explanation"]
    response=send(api_client,base,"Lưu kế hoạch",preview=False,reviewed_preview_id=result["preview_id"])
    assert response.status_code==409,response.text
    assert financial_snapshot(api_client,db_engine,base)==before
    assert before[0]["active_plan"]["status"]=="EXECUTED"


def test_rollback_keeps_entire_proposal_and_financial_state_atomic(api_client,db_engine,multi_agent):
    base,old=setup_shared(api_client,multi_agent);before=financial_snapshot(api_client,db_engine,base)
    with Session(db_engine)as db:config=get_planning_config(db,"multi")
    multi_agent["fail"]=True
    with pytest.raises(RuntimeError,match="rollback task bank"):propose(api_client,base)
    assert financial_snapshot(api_client,db_engine,base)==before
    with Session(db_engine)as db:assert get_planning_config(db,"multi")==config


def test_mid_calculation_financial_mutation_is_rejected_and_rolled_back(api_client,db_engine,multi_agent,monkeypatch):
    from app.services.portfolio_solver import PortfolioSolver
    from app.services.sandbox_service import SandboxService
    from app.schemas.planner import SimulateTransactionRequest
    base,old=setup_shared(api_client,multi_agent);before=financial_snapshot(api_client,db_engine,base)
    original=PortfolioSolver.solve
    def concurrent(self,*args,**kwargs):
        result=original(self,*args,**kwargs)
        # The request may already hold Core's writer lock. Inject an accidental
        # tool mutation within that transaction instead of deadlocking a second
        # writer; freshness must catch it and the request must roll it all back.
        SandboxService(multi_agent["request_db"]).simulate_transaction("multi",SimulateTransactionRequest(direction="INFLOW",amount_vnd=100_000))
        return result
    monkeypatch.setattr(PortfolioSolver,"solve",concurrent)
    response=send(api_client,base,"Thêm laptop 60 triệu trong 6 tháng")
    assert response.status_code==409,response.text
    after=financial_snapshot(api_client,db_engine,base)
    assert after==before
