"""Real HTTP/SQL/Core with scripted semantic choices; live language is tested separately."""
from reviewed_history import reviewed_history
import json
from unittest.mock import AsyncMock, Mock

import pytest
from fastapi import Depends
from sqlalchemy.orm import Session

from app.api.routes.planner import get_agent
from app.database.session import get_db
from app.main import app
from app.schemas.planner import ContextualGoalExtraction, GoalExtractionResult, PendingClarification
from app.services import agent_orchestrator as orch
from app.services.agent_orchestrator import AgentOrchestrator
from app.services.cashflow_service import CashflowService
from app.services.core_chat_service import CoreChatInput
from app.services.execution_service import ExecutionService
from app.services.llm_gateway import LLMGatewayError
from app.services.memory_store import PlannerMemoryStore
from app.services.portfolio_solver import PortfolioSolver
from app.services.preview_task_graph import KEY, STORE_KEY, PreviewTaskRegistry, PreviewTaskTurn
from app.services.preview_task_router import TaskRoutingDecision, TaskRoutingReview, task_label
from app.services.sandbox_adapter import get_planning_config
from app.services.semantic_router import SemanticDecision, SemanticInputReview, PreviewRecalculationReview
from app.services.commitment_planning import CommitmentIntent, CommitmentIntentReview

CAR = {"title":"Mua xe", "target_amount_vnd":45_000_000, "horizon_months":12}
LAPTOP = {"title":"Mua laptop", "target_amount_vnd":25_000_000, "horizon_months":6}


@pytest.fixture
def multi_agent():
    controls = {"route":"current", "number":None, "goals":[CAR], "edit":None, "ambiguous":False,
        "foreign_id":None, "contexts":[], "packets":[], "fail":False, "navigation":False, "cancel_core":False, "cancel_scope":"preview_task"}
    def override(db=Depends(get_db)):
        controls["request_db"]=db
        gateway, nlp = Mock(), Mock()
        async def generate(*, prompt, response_model, **kwargs):
            packet = json.loads(prompt)
            controls["packets"].append((response_model.__name__, packet))
            if response_model is CommitmentIntent:
                target=next((c["task_id"]for c in packet["catalog"]if c["number"]==controls.get("number")),packet["active_task_id"])
                return CommitmentIntent(action=controls.get("commitment_action","add"),quote=packet["user_message"],task_id=target,
                    fixed_existing_contribution=controls.get("fixed_existing",False),budget_scope=controls.get("budget_scope","not_stated"))
            if response_model is CommitmentIntentReview:
                return CommitmentIntentReview(supported=controls.get("scope_supported",True),ambiguous=not controls.get("scope_supported",True),quote=packet["user_message"],
                    budget_scope=controls.get("budget_scope","not_stated"),budget_quote=packet["user_message"]if controls.get("budget_scope","not_stated")!="not_stated"else None,
                    fixed_existing_contribution=controls.get("fixed_existing",False),fixed_contribution_quote=packet["user_message"]if controls.get("fixed_existing")else None)
            if response_model is TaskRoutingDecision:
                catalog = packet["catalog"]
                target = next((c["task_id"] for c in catalog if c["number"] == controls["number"]), None)
                return TaskRoutingDecision(action=controls["route"], task_id=controls["foreign_id"] or target,
                    reference_quote=packet["user_message"], has_new_inputs=bool(controls["edit"]),
                    navigation_only=controls["navigation"], candidates=[c["task_id"] for c in catalog])
            if response_model is TaskRoutingReview:
                return TaskRoutingReview(supported=not controls["ambiguous"], ambiguous=controls["ambiguous"],
                    has_new_inputs=bool(controls["edit"]), reference_quote=packet["user_message"],
                    cancellation_scope=controls["cancel_scope"],
                    candidates=[c["task_id"] for c in packet["catalog"]])
            if response_model is PreviewRecalculationReview:
                return PreviewRecalculationReview(explicit_current_recalculation=False,
                    has_new_goal_or_money_inputs=bool(controls["edit"]))
            if response_model is SemanticInputReview:
                return SemanticInputReview()
            assert response_model is SemanticDecision
            if controls["cancel_core"]:
                return SemanticDecision(action="cancel")
            return (SemanticDecision(action="explain_planning_terms", terms=["pmt"])
                if controls["route"] == "none" else SemanticDecision(action="delegate_planner", preview_task_relation="resume"))

        async def extract(request, *, context):
            controls["contexts"].append(context)
            if context.get("pending_clarification"):
                goals = context["pending_clarification"]["extraction"]["goals"]
                goals = [{**goal, **(controls["edit"] or {})} for goal in goals]
                result = GoalExtractionResult(intent="CREATE_PLAN", goals=goals)
            elif context["active_goals"]:
                goals = context["active_goals"]
                chosen=goals[controls.get("edit_goal_index",0)]
                changed = controls["edit"] or {}
                return ContextualGoalExtraction(intent="ADJUST_PLAN", goals=[{
                    "title":chosen["title"], "goal_id":chosen["goal_id"],
                    **changed, "changed_fields":list(changed),
                }])
            else:
                result = GoalExtractionResult(intent="CREATE_PLAN", goals=controls["goals"], risk_hint=controls.get("pending_risk"))
            if controls.get("force_adjust"):
                result=result.model_copy(update={"intent":"ADJUST_PLAN"})
            if any(not g.target_amount_vnd or not g.horizon_months for g in result.goals):
                return PendingClarification(status="NEEDS_CLARIFICATION", clarification_id="q-"+str(len(controls["contexts"])),
                    clarification_question="Bạn chọn số tiền và hạn cho bản này thế nào?", original_request=request, extraction=result)
            return result
        gateway.generate_structured = AsyncMock(side_effect=generate)
        nlp.analyze = AsyncMock(side_effect=extract)
        memory = PlannerMemoryStore(db)
        if controls["fail"]:
            memory.save_turn = Mock(side_effect=RuntimeError("rollback task bank"))
        return AgentOrchestrator(cashflow=CashflowService(db), solver=PortfolioSolver(), memory=memory,
            execution=ExecutionService(db), gateway=gateway, nlp=nlp, semantic_routing=True,
            semantic_contract_checks=True, preview_task_graph=True, multi_task_graph=True,
            commitment_planning=controls.get("commitments",False))
    app.dependency_overrides[get_agent] = override
    yield controls
    app.dependency_overrides.pop(get_agent, None)


def setup(client, sid="multi"):
    base = "/api/v1/planner/sessions/"+sid
    reviewed_history(client, base+"/cashflow/analyze", json={"persona_id":"tuan_kiet","consent_granted":True}).raise_for_status()
    return base


def send(client, base, text, **updates):
    return client.post(base+"/plan/generate", params={"apply_changes":"true"},
        json={"raw_text":text,"preview":True,**updates})


def bank(engine, sid="multi"):
    with Session(engine) as db:
        return PreviewTaskRegistry.model_validate(get_planning_config(db,sid)[STORE_KEY])


def by_number(registry, number):
    return next(t for t in registry.tasks.values() if t.ordinal == number)


def create_pair(client, base, controls):
    a=send(client,base,"Mua xe 45 triệu trong 12 tháng").json()
    assert a["status"]=="PREVIEW",a
    controls.update(route="new",goals=[LAPTOP],number=None)
    b=send(client,base,"Giữ bản xe, lập riêng laptop 25 triệu trong 6 tháng",
        risk_level=2,risk_level_explicit=True,monthly_budget_override_vnd=4_000_000).json()
    assert b["status"]=="PREVIEW",b
    return a,b


def test_switches_restore_pending_risk_budget_and_stable_goal_ids(api_client,db_engine,multi_agent):
    c=multi_agent;base=setup(api_client)
    c["goals"]=[{**CAR,"horizon_months":None}]
    first=send(api_client,base,"Mình muốn mua xe 45 triệu").json()
    assert first["status"]=="NEEDS_CLARIFICATION"
    c.update(route="new",goals=[LAPTOP])
    assert send(api_client,base,"Lập riêng laptop 25 triệu trong 6 tháng",risk_level=2,risk_level_explicit=True,
        monthly_budget_override_vnd=4_000_000).json()["status"]=="PREVIEW"
    b=by_number(bank(db_engine),2);b_goal=b.goals[0].goal_id
    c.update(route="resume",number=1,navigation=True)
    resumed=send(api_client,base,"Quay lại bản xe").json()
    assert resumed["clarification_id"]==first["clarification_id"]
    c.update(route="current",navigation=False,edit={"horizon_months":12})
    assert send(api_client,base,"12 tháng",clarification_id=resumed["clarification_id"]).json()["status"]=="PREVIEW"
    a=by_number(bank(db_engine),1)
    assert (a.goals[0].target_amount_vnd,a.goals[0].horizon_months)==(45_000_000,12)
    assert "laptop" not in json.dumps(c["contexts"][-1],ensure_ascii=False).casefold()
    c.update(route="resume",number=2,navigation=True,edit=None)
    before_calls=len(c["contexts"])
    assert send(api_client,base,"Quay lại bản laptop").json()["status"]=="PREVIEW"
    assert len(c["contexts"])==before_calls
    restored=by_number(bank(db_engine),2)
    assert restored.goals[0].goal_id==b_goal
    assert restored.risk_level==2 and restored.requested_budget_vnd==4_000_000
    assert by_number(bank(db_engine),1).goals==a.goals
    assert api_client.get(base+"/state").json()["active_plan"] is None


def test_multiple_tasks_survive_more_than_message_window(api_client,db_engine,multi_agent):
    c=multi_agent;base=setup(api_client);create_pair(api_client,base,c)
    c.update(route="none",number=None)
    for i in range(12):
        assert send(api_client,base,f"PMT nghĩa là gì? {i}").json()["status"]=="PRODUCT_QA"
    c.update(route="resume",number=1,navigation=True)
    assert send(api_client,base,"Quay lại bản xe").json()["status"]=="PREVIEW"
    assert by_number(bank(db_engine),1).goals[0].target_amount_vnd==45_000_000
    assert by_number(bank(db_engine),2).goals[0].target_amount_vnd==25_000_000


@pytest.mark.parametrize("number",[1,2])
def test_ambiguous_selection_does_not_apply_money_and_quick_option_resolves(api_client,db_engine,multi_agent,number):
    c=multi_agent;base=setup(api_client);create_pair(api_client,base,c)
    before=bank(db_engine)
    c.update(route="resume",number=1,ambiguous=True)
    response=send(api_client,base,"Quay lại bản kia, 50 triệu").json()
    assert response["status"]=="NEEDS_CLARIFICATION" and len(response["quick_options"])==2
    after=bank(db_engine)
    assert after.active_task_id==before.active_task_id
    assert [t.goals for t in after.tasks.values()]==[t.goals for t in before.tasks.values()]
    # Backend-issued exact choices do not depend on another model guess.
    # JSONB can reorder the registry's keys. The chosen issued label, rather
    # than its position in the list, identifies the task being confirmed.
    option=next(value for value in response["quick_options"]if value.startswith(f"Tiếp tục Bản {number} —"))
    selected=send(api_client,base,option,clarification_id=response["clarification_id"])
    assert selected.status_code==200,selected.text
    assert selected.json()["status"]=="PREVIEW"
    assert bank(db_engine).active_task_id==by_number(after,number).task_id


def test_cancel_one_task_keeps_other_task_and_blocks_old_approval(api_client,db_engine,multi_agent):
    c=multi_agent;base=setup(api_client);a,b=create_pair(api_client,base,c)
    second=by_number(bank(db_engine),2)
    c.update(route="cancel",number=1)
    assert send(api_client,base,"Hủy bản xe").json()["status"]=="PRODUCT_QA"
    result=bank(db_engine)
    assert by_number(result,1).status=="CANCELLED"
    assert result.active_task_id==second.task_id and by_number(result,2).goals==second.goals
    assert send(api_client,base,"Lưu kế hoạch",preview=False,reviewed_preview_id=a["preview_id"]).status_code==409
    c.update(route="resume",foreign_id=by_number(result,1).task_id)
    assert send(api_client,base,"Mở bản xe đã hủy").json()["status"]=="NEEDS_CLARIFICATION"
    assert by_number(bank(db_engine),1).status=="CANCELLED"


@pytest.mark.parametrize("commitment_enabled",[False,True])
def test_saved_task_and_paused_task_are_both_retained_and_rebased_safely(api_client,db_engine,multi_agent,commitment_enabled):
    c=multi_agent;base=setup(api_client);a,b=create_pair(api_client,base,c)
    saved=send(api_client,base,"Lưu kế hoạch",preview=False,reviewed_preview_id=b["preview_id"])
    assert saved.status_code==200,saved.text
    plan_id=saved.json()["plan_id"]
    assert by_number(bank(db_engine),2).status=="SAVED"
    c.update(route="resume",number=1,navigation=True,commitments=commitment_enabled,commitment_action="continue")
    reopened=send(api_client,base,"Quay lại bản xe").json()
    assert reopened["status"]=="PREVIEW"
    assert reopened["preview_id"]!=a["preview_id"]
    assert by_number(bank(db_engine),1).base_plan_id==plan_id
    assert by_number(bank(db_engine),2).saved_plan_id==plan_id
    assert api_client.get(base+"/state").json()["active_plan"]["plan_id"]==plan_id
    assert send(api_client,base,"Lưu kế hoạch",preview=False,reviewed_preview_id=b["preview_id"]).status_code==409


def test_reply_to_paused_task_question_uses_its_original_amount(api_client,db_engine,multi_agent):
    c=multi_agent;base=setup(api_client)
    c["goals"]=[{**CAR,"horizon_months":None}]
    a=send(api_client,base,"Mua xe 45 triệu").json()
    c.update(route="new",goals=[{**LAPTOP,"horizon_months":None}])
    b=send(api_client,base,"Lập riêng laptop 25 triệu").json()
    c.update(route="current",number=1,edit={"horizon_months":12})
    response=send(api_client,base,"12 tháng",clarification_id=a["clarification_id"])
    assert response.status_code==200,response.text
    assert response.json()["status"]=="PREVIEW"
    router_packet=next(p for name,p in reversed(c["packets"]) if name=="TaskRoutingDecision")
    assert router_packet["clarification_task_id"]==by_number(bank(db_engine),1).task_id
    assert by_number(bank(db_engine),2).pending.clarification_id==b["clarification_id"]
    assert by_number(bank(db_engine),1).goals[0].target_amount_vnd==45_000_000


def test_failed_turn_rolls_back_selection_and_all_task_snapshots(api_client,db_engine,multi_agent):
    c=multi_agent;base=setup(api_client);create_pair(api_client,base,c)
    before=bank(db_engine).model_dump(mode="json")
    c.update(route="resume",number=1,navigation=True,fail=True)
    with pytest.raises(RuntimeError,match="rollback task bank"):
        send(api_client,base,"Quay lại bản xe")
    assert bank(db_engine).model_dump(mode="json")==before


def test_foreign_task_and_unknown_clarification_are_not_accepted(api_client,db_engine,multi_agent):
    c=multi_agent;base=setup(api_client);create_pair(api_client,base,c)
    foreign=by_number(bank(db_engine),1).task_id
    other=setup(api_client,"other-multi");c.update(route="new",goals=[LAPTOP])
    send(api_client,other,"Lập mục tiêu laptop").raise_for_status()
    c.update(route="resume",foreign_id=foreign)
    answer=send(api_client,other,"Mở bản ở phiên khác").json()
    assert answer["status"]=="NEEDS_CLARIFICATION"
    assert foreign not in json.dumps(answer)
    assert send(api_client,other,"12 tháng",clarification_id="foreign-question").status_code==422


def test_v1_migrates_without_changing_identity_or_financial_state(db):
    from app.services.preview_task_graph import PreviewTask
    from app.schemas.planner import SolverGoal
    from app.services.sandbox_adapter import SandboxAdapter,update_planning_config
    SandboxAdapter(db).ensure_session("legacy-bank")
    task=PreviewTask(task_id="legacy-task",goals=[SolverGoal(goal_id="car",**CAR)],risk_level=2,budget_vnd=10_000_000)
    update_planning_config(db,"legacy-bank",**{KEY:task.model_dump(mode="json",exclude={"ordinal","status","label","original_goals","messages","semantic_pending","saved_plan_id"})})
    db.commit()
    turn=PreviewTaskTurn(db,"legacy-bank",None);turn.persist();db.commit()
    migrated=PreviewTaskTurn(db,"legacy-bank",None)
    assert migrated.task.task_id=="legacy-task" and migrated.task.goals==task.goals
    assert migrated.task.ordinal==1
    assert ExecutionService(db).state("legacy-bank").active_plan is None


def test_pause_keeps_tasks_without_choosing_another_implicitly(api_client,db_engine,multi_agent):
    c=multi_agent;base=setup(api_client);create_pair(api_client,base,c)
    c.update(route="pause",number=2)
    assert send(api_client,base,"Tạm gác bản laptop").json()["status"]=="PRODUCT_QA"
    result=bank(db_engine)
    assert result.active_task_id is None
    assert len(result.tasks)==2 and all(t.status=="PAUSED" for t in result.tasks.values())
    c.update(route="clarify",number=None)
    answer=send(api_client,base,"50 triệu").json()
    assert answer["status"]=="NEEDS_CLARIFICATION" and len(answer["quick_options"])==2
    assert bank(db_engine).active_task_id is None


def test_cancel_core_question_does_not_cancel_preview_task(api_client,db_engine,multi_agent):
    c=multi_agent;base=setup(api_client);create_pair(api_client,base,c)
    current=bank(db_engine).active_task_id
    c.update(route="none",cancel_core=True)
    assert send(api_client,base,"Hủy bảng hỏi rủi ro, không hủy bản laptop").json()["status"]=="PRODUCT_QA"
    assert bank(db_engine).active_task_id==current
    assert bank(db_engine).tasks[current].status=="OPEN"


def test_cancellation_scope_review_repairs_actor_target(api_client,db_engine,multi_agent):
    c=multi_agent;base=setup(api_client);create_pair(api_client,base,c)
    before=bank(db_engine)
    c.update(route="cancel",number=2,cancel_core=True,cancel_scope="questionnaire")
    assert send(api_client,base,"Hủy bảng hỏi rủi ro thôi, giữ nguyên các bản kế hoạch.").json()["status"]=="PRODUCT_QA"
    after=bank(db_engine)
    assert after.active_task_id==before.active_task_id
    assert [t.status for t in after.tasks.values()]==[t.status for t in before.tasks.values()]


def test_separate_process_loads_all_tasks_from_sql(api_client,db_engine,multi_agent):
    import os,subprocess,sys
    from pathlib import Path
    base=setup(api_client);create_pair(api_client,base,multi_agent)
    env={**os.environ,"PIGGY_TASK_RESTART_URL":db_engine.url.render_as_string(hide_password=False)}
    program="""
import os,json
from sqlalchemy.orm import Session
from app.database.session import create_db_engine
from app.services.preview_task_graph import PreviewTaskTurn
engine=create_db_engine(os.environ['PIGGY_TASK_RESTART_URL'])
with Session(engine) as db:
    bank=PreviewTaskTurn(db,'multi',None).registry
    print(json.dumps(sorted((t.ordinal,t.goals[0].target_amount_vnd,t.requested_budget_vnd) for t in bank.tasks.values())))
engine.dispose()
"""
    output=subprocess.check_output([sys.executable,"-c",program],cwd=Path(__file__).resolve().parents[1],env=env,text=True)
    assert json.loads(output)==[[1,45_000_000,None],[2,25_000_000,4_000_000]]


def test_bank_limit_rejects_new_task_without_evicting_old_data(db):
    from app.services.preview_task_graph import MAX_TASKS,PreviewTask
    from app.services.planner_contracts import PlanVersionConflictError
    turn=PreviewTaskTurn(db,"unwritten-limit",None)
    turn.registry.tasks={str(i):PreviewTask(task_id=str(i),ordinal=i+1) for i in range(MAX_TASKS)}
    before=turn.registry.model_dump()
    with pytest.raises(PlanVersionConflictError):
        turn.transition("replace")
    assert turn.registry.model_dump()==before


def test_adding_goal_keeps_same_task_and_its_preferences(api_client,db_engine,multi_agent):
    c=multi_agent;base=setup(api_client)
    send(api_client,base,"Mua xe 45 triệu trong 12 tháng",risk_level=2,risk_level_explicit=True,
        monthly_budget_override_vnd=4_000_000).raise_for_status()
    c.update(route="current",number=1,goals=[{"title":"Học phí","target_amount_vnd":20_000_000,"horizon_months":24}])
    response=send(api_client,base,"Thêm mục tiêu học phí 20 triệu trong 24 tháng vào cùng bản xe.")
    assert response.status_code==200,response.text
    assert response.json()["status"]=="PREVIEW"
    result=bank(db_engine)
    assert len(result.tasks)==1
    task=by_number(result,1)
    assert sorted(g.target_amount_vnd for g in task.goals)==[20_000_000,45_000_000]
    assert task.risk_level==2 and task.requested_budget_vnd==4_000_000


def test_partial_task_keeps_text_risk_choice_even_if_later_extraction_omits_it(api_client,db_engine,multi_agent):
    c=multi_agent;base=setup(api_client)
    c.update(goals=[{**CAR,"horizon_months":None}],pending_risk=2)
    send(api_client,base,"Mua xe 45 triệu, dùng mức rủi ro 2",monthly_budget_override_vnd=5_000_000).raise_for_status()
    c.update(route="new",goals=[LAPTOP],pending_risk=None)
    send(api_client,base,"Lập riêng bản laptop",risk_level=4,risk_level_explicit=True).raise_for_status()
    c.update(route="resume",number=1,navigation=True)
    resumed=send(api_client,base,"Quay lại bản xe").json()
    c.update(route="current",edit={"horizon_months":12},navigation=False)
    assert send(api_client,base,"12 tháng",clarification_id=resumed["clarification_id"]).json()["status"]=="PREVIEW"
    result=bank(db_engine)
    assert by_number(result,1).risk_level==2 and by_number(result,1).requested_budget_vnd==5_000_000
    assert by_number(result,2).risk_level==4


def test_concurrent_edits_to_different_tasks_cannot_overwrite_the_bank(api_client,db_engine,multi_agent):
    from app.services.planner_contracts import PlanVersionConflictError
    base=setup(api_client);create_pair(api_client,base,multi_agent)
    initial=bank(db_engine)
    with Session(db_engine) as first_db, Session(db_engine) as second_db:
        first=PreviewTaskTurn(first_db,"multi",None)
        second=PreviewTaskTurn(second_db,"multi",None)
        first.transition("select",target_id=by_number(initial,1).task_id)
        second.transition("cancel",target_id=by_number(initial,2).task_id)
        first.persist();first_db.commit()
        with pytest.raises(PlanVersionConflictError):
            second.persist()
        second_db.rollback()
    result=bank(db_engine)
    assert result.active_task_id==by_number(initial,1).task_id
    assert by_number(result,2).status=="PAUSED"
    assert all(result.tasks[key].goals==task.goals for key,task in initial.tasks.items())


def test_multi_task_default_and_explicit_setting(db,monkeypatch):
    from app.services.llm_gateway import LLMSettings
    monkeypatch.delenv("LLM_MULTI_TASK_GRAPH_ENABLED",raising=False)
    assert LLMSettings(_env_file=None).llm_multi_task_graph_enabled is True
    monkeypatch.setenv("LLM_MULTI_TASK_GRAPH_ENABLED","false")
    assert get_agent(db).multi_task_graph is False


@pytest.mark.asyncio
async def test_actor_cannot_offer_unresolved_money_roles_and_delegate_at_once():
    from app.schemas.planner import AgentMemoryContext,PlanGenerateRequest
    from app.services.semantic_router import choose_semantic_action
    gateway=Mock()
    gateway.generate_structured=AsyncMock(side_effect=[
        SemanticDecision(action="delegate_planner",preview_task_relation="resume",
            clarification_question="Đây là tiền mục tiêu hay mức góp mỗi tháng?",
            clarification_options=["Tiền mục tiêu","Mức góp mỗi tháng"]),
        PreviewRecalculationReview(explicit_current_recalculation=False,has_new_goal_or_money_inputs=True),
    ])
    decision=await choose_semantic_action(gateway,PlanGenerateRequest(raw_text="50 triệu"),
        AgentMemoryContext(),None,preview_task={"goals":[CAR],"pending":None})
    assert decision.action=="clarify" and decision.resume_action=="delegate_planner"
    assert len(decision.clarification_options)==2


def test_new_partial_task_never_inherits_saved_plan_even_if_nlp_says_adjust(api_client,db_engine,multi_agent):
    c=multi_agent;base=setup(api_client)
    original=send(api_client,base,"Mua xe 45 triệu trong 12 tháng",risk_level=4,risk_level_explicit=True,
        monthly_budget_override_vnd=8_000_000).json()
    saved=send(api_client,base,"Lưu kế hoạch",preview=False,reviewed_preview_id=original["preview_id"])
    assert saved.status_code==200,saved.text
    original_state=api_client.get(base+"/state").json()
    c.update(route="new",goals=[{**LAPTOP,"target_amount_vnd":None}],force_adjust=True)
    pending=send(api_client,base,"Lập riêng laptop trong 6 tháng, chưa chốt tiền",risk_level=2,risk_level_explicit=True,
        monthly_budget_override_vnd=4_000_000).json()
    assert pending["status"]=="NEEDS_CLARIFICATION"
    assert by_number(bank(db_engine),2).pending.extraction.intent=="CREATE_PLAN"
    c.update(route="current",number=2,edit={"target_amount_vnd":25_000_000})
    done=send(api_client,base,"25 triệu",clarification_id=pending["clarification_id"])
    assert done.status_code==200 and done.json()["status"]=="PREVIEW",done.text
    task=by_number(bank(db_engine),2)
    assert [(g.target_amount_vnd,g.horizon_months)for g in task.goals]==[(25_000_000,6)]
    assert task.risk_level==2 and task.requested_budget_vnd==4_000_000
    assert api_client.get(base+"/state").json()["active_plan"]==original_state["active_plan"]
    assert c["contexts"][-1]["active_goals"]==[]


def test_first_preview_of_saved_plan_edit_still_uses_its_authorized_context(api_client,db_engine,multi_agent):
    c=multi_agent;base=setup(api_client)
    saved=api_client.post(base+"/plan/solve",json={"goals":[{"goal_id":"saved-car",**CAR}]})
    assert saved.status_code==200,saved.text
    original=api_client.get(base+"/state").json()["active_plan"]
    c.update(route="current",edit={"horizon_months":18})
    response=send(api_client,base,"Xem thử sửa hạn bản đã lưu thành 18 tháng")
    assert response.status_code==200 and response.json()["status"]=="PREVIEW",response.text
    task=by_number(bank(db_engine),1)
    assert [(g.target_amount_vnd,g.horizon_months)for g in task.goals]==[(45_000_000,18)]
    assert api_client.get(base+"/state").json()["active_plan"]==original


def test_resume_preserves_semantic_question(api_client, db_engine, multi_agent, monkeypatch):
    base = setup(api_client)
    create_pair(api_client, base, multi_agent)
    monkeypatch.setattr(orch, "choose_semantic_action", AsyncMock(side_effect=[
        SemanticDecision(action="clarify", clarification_question="50 triệu cho xe dùng làm gì?",
                         clarification_options=["Đổi giá xe", "Vốn đã có"]),
        SemanticDecision(action="clarify", clarification_question="30 triệu cho laptop dùng làm gì?"),
    ]))
    multi_agent.update(route="current", number=1)
    car = send(api_client, base, "Xe: 50 triệu").json()
    assert car["status"] == "NEEDS_CLARIFICATION", car
    multi_agent.update(route="current", number=2)
    laptop = send(api_client, base, "Laptop: 30 triệu").json()
    assert laptop["status"] == "NEEDS_CLARIFICATION", laptop
    multi_agent.update(route="resume", number=1, navigation=True)
    resumed = send(api_client, base, "Quay lại bản xe").json()
    assert resumed["clarification_id"] == car["clarification_id"], resumed
    assert resumed["quick_options"] == car["quick_options"]
    registry = bank(db_engine)
    assert by_number(registry, 1).semantic_pending["clarification_id"] == car["clarification_id"]
    assert by_number(registry, 2).semantic_pending["clarification_id"] == laptop["clarification_id"]


def test_exact_assessment_confirm_does_not_call_llm(api_client, multi_agent, monkeypatch):
    base = setup(api_client)
    create_pair(api_client, base, multi_agent)
    multi_agent.update(route="none", number=None)
    monkeypatch.setattr(orch, "choose_semantic_action", AsyncMock(return_value=SemanticDecision(
        action="assess_risk", arguments=CoreChatInput(tool="assess_risk", q1_loss_reaction=1, q2_return_volatility=1, q3_experience=1)
    )))
    question = send(api_client, base, "Đánh giá rủi ro, cả ba chọn 1").json()
    assert question["quick_options"] == ["Xác nhận lưu đánh giá"], question
    router = AsyncMock(side_effect=LLMGatewayError("offline"))
    monkeypatch.setattr(orch, "choose_preview_task", router)
    response = send(api_client, base, "Xác nhận lưu đánh giá", clarification_id=question["clarification_id"], preview=False)
    assert response.status_code == 200, response.text
    router.assert_not_awaited()
    assert api_client.get(base + "/suitability").json()["willingness_level"] == 1


def test_cannot_save_preview_after_semantic_edit_needs_clarification(api_client, multi_agent, monkeypatch):
    base = setup(api_client)
    old = send(api_client, base, "Mua xe 45 triệu trong 12 tháng").json()
    assert old["status"] == "PREVIEW", old
    monkeypatch.setattr(orch, "choose_semantic_action", AsyncMock(return_value=SemanticDecision(
        action="clarify", clarification_question="50 triệu là giá xe mới hay tiền đang có?"
    )))
    clarification = send(api_client, base, "Đổi bản xe: 50 triệu").json()
    assert clarification["status"] == "NEEDS_CLARIFICATION", clarification
    response = send(api_client, base, "Lưu kế hoạch", reviewed_preview_id=old["preview_id"], preview=False)
    assert response.status_code == 409, response.text
    assert api_client.get(base + "/state").json()["active_plan"] is None


def test_preview_of_saved_plan_edit_does_not_overwrite_unrelated_task(api_client, db_engine, multi_agent, monkeypatch):
    base = setup(api_client)
    car = send(api_client, base, "Mua xe 45 triệu trong 12 tháng").json()
    saved = send(api_client, base, "Lưu kế hoạch", preview=False, reviewed_preview_id=car["preview_id"])
    assert saved.json()["status"] == "READY", saved.text
    multi_agent.update(route="new", goals=[LAPTOP])
    laptop = send(api_client, base, "Lập riêng bản laptop").json()
    assert laptop["status"] == "PREVIEW", laptop
    before = by_number(bank(db_engine), 2)
    multi_agent.update(route="none", number=None, edit={"target_amount_vnd": 50_000_000})
    monkeypatch.setattr(orch, "choose_semantic_action", AsyncMock(return_value=SemanticDecision(
        action="delegate_planner", preview_task_relation="unrelated"
    )))
    recalculated = send(api_client, base, "Tính thử nếu sửa mục tiêu xe trong kế hoạch đang lưu thành 50 triệu").json()
    assert recalculated["status"] == "PREVIEW", recalculated
    assert recalculated["reviewed_goals"][0]["target_amount_vnd"] == 50_000_000
    after = by_number(bank(db_engine), 2)
    assert after == before
    updated = send(api_client, base, "Lưu kế hoạch", preview=False, reviewed_preview_id=recalculated["preview_id"])
    assert updated.json()["status"] == "READY", updated.text
    assert by_number(bank(db_engine), 2) == before
    goals = api_client.get(base + "/state").json()["active_plan"]["goals"]
    assert [(goal["title"], goal["target_amount_vnd"]) for goal in goals] == [("Mua xe", 50_000_000)]


@pytest.mark.parametrize("include_active", [False, True])
def test_two_seven_million_sources_share_one_cashflow_cap(api_client, db_engine, multi_agent, include_active):
    base = "/api/v1/planner/sessions/multi"
    cashflow = {
        "income_stable_vnd": 26_300_000,
        "expense_fixed_vnd": 9_000_000,
        "expense_var_avg_vnd": 7_000_000,
    }
    api_client.post(base + "/cashflow/analyze", json={"manual_cashflow": cashflow}).raise_for_status()
    multi_agent.update(goals=[{**CAR, "target_amount_vnd": 120_000_000}])
    car = send(api_client, base, "Mua xe", monthly_budget_override_vnd=7_000_000).json()
    assert car["status"] == "PREVIEW" and car["planned_monthly_vnd"] == 7_000_000, car

    active_id = None
    if include_active:
        saved = send(api_client, base, "Lưu kế hoạch", preview=False, reviewed_preview_id=car["preview_id"])
        assert saved.json()["status"] == "READY", saved.text
        active_id = saved.json()["plan_id"]
    multi_agent.update(route="new", goals=[{**LAPTOP, "target_amount_vnd": 60_000_000}])
    laptop = send(api_client, base, "Lập riêng bản laptop", monthly_budget_override_vnd=7_000_000).json()
    assert laptop["status"] == "PREVIEW" and laptop["planned_monthly_vnd"] == 7_000_000, laptop
    preview_ids = [laptop["preview_id"]] if include_active else [car["preview_id"], laptop["preview_id"]]
    catalog = api_client.get(base + "/plan/combine-sources").json()
    assert {entry["preview_id"] for entry in catalog} == set(preview_ids)

    request = {
        "include_active_plan": include_active,
        "expected_active_plan_id": active_id,
        "sources": [{"kind": "task", "preview_id": preview_id} for preview_id in preview_ids],
    }
    initial_state = api_client.get(base + "/state").json()
    initial_tasks = bank(db_engine)
    response = api_client.post(base + "/plan/combine", json=request)
    assert response.status_code == 200, response.text
    preview = response.json()
    assert preview["source_monthly_vnd"] == [7_000_000, 7_000_000]
    assert preview["requested_monthly_vnd"] == 14_000_000
    assert preview["budget_shortfall_vnd"] == 3_700_000
    assert preview["plan"]["status"] == "PREVIEW"
    assert preview["plan"]["budget_vnd"] == 10_300_000
    assert preview["plan"]["planned_monthly_vnd"] <= 10_300_000
    assert api_client.get(base + "/state").json() == initial_state
    assert bank(db_engine) == initial_tasks

    confirm = {**request, "review_token": preview["review_token"]}
    saved = api_client.post(base + "/plan/combine", json=confirm)
    assert saved.status_code == 200 and saved.json()["plan"]["status"] == "READY", saved.text
    state = api_client.get(base + "/state").json()
    assert {goal["goal_id"] for goal in state["active_plan"]["goals"]} == {goal["goal_id"] for goal in preview["goals"]}
    assert state["active_plan"]["simulation"]["planned_monthly_vnd"] <= 10_300_000
    assert state["wallet_balance_vnd"] == initial_state["wallet_balance_vnd"]
    assert bank(db_engine) == initial_tasks
    assert api_client.post(base + "/plan/combine", json=confirm).status_code == 409


def test_combined_drafts_require_a_fresh_review_when_cashflow_changes(api_client):
    base = setup(api_client, "combined-drafts")
    car = {"kind": "draft", "goals": [{"goal_id": "car", **CAR}], "planned_monthly_vnd": 7_000_000, "risk_level": 2}
    laptop = {"kind": "draft", "goals": [{"goal_id": "laptop", **LAPTOP}], "planned_monthly_vnd": 7_000_000, "risk_level": 3}
    request = {"include_active_plan": False, "expected_active_plan_id": None, "sources": [car, laptop]}
    assert api_client.post(base + "/plan/combine", json={**request, "sources": [car, car]}).status_code == 422
    preview = api_client.post(base + "/plan/combine", json=request)
    assert preview.status_code == 200, preview.text
    reviewed_history(api_client, base + "/cashflow/analyze", json={"manual_cashflow": {
        "income_stable_vnd": 24_000_000, "expense_fixed_vnd": 9_000_000, "expense_var_avg_vnd": 7_000_000,
    }}).raise_for_status()

    saved = api_client.post(base + "/plan/combine", json={**request, "review_token": preview.json()["review_token"]})
    assert saved.status_code == 409, saved.text
    assert api_client.get(base + "/state").json()["active_plan"] is None
