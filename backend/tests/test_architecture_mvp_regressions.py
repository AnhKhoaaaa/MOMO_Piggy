"""Financial semantics and production-path regressions, independent of live models."""
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.schemas.planner import CashflowAnalyzeRequest, GoalExtractionResult, PlanGenerateRequest, SolverGoal
from app.services.agent_factory import build_agent
from app.services.agent_orchestrator import AgentOrchestrator
from app.services.cashflow_service import CashflowService
from app.services.grounding_validator import deterministic_tradeoff_explanations
from app.services.llm_gateway import LLMGateway, LLMGatewayError, LLMSettings
from app.services.plan_read_context import resolve_plan_read, ReadReferenceUnclear
from app.services.portfolio_solver import PortfolioSolver
from app.services.turn_trace import CURRENT_TRACE, TurnTrace, LAST_USAGE
from scripts.release_gate import require_passed


@pytest.fixture
def snapshots(db):
    cf = CashflowService(db).configure('read-binding', CashflowAnalyzeRequest(persona_id='thao_vy', consent_granted=True))
    goals = [SolverGoal(goal_id='trip', title='Đi Nhật', target_amount_vnd=50_000_000, horizon_months=13),
             SolverGoal(goal_id='house', title='Mua nhà', target_amount_vnd=400_000_000, horizon_months=60)]
    sim = PortfolioSolver().solve(cf, goals, 3, skip_ef=True)
    alternative = PortfolioSolver().solve(cf, [goals[1].model_copy(update={'target_amount_vnd':300_000_000})], 3, skip_ef=True)
    saved = SimpleNamespace(id='saved-plan', version=2, simulation_json=sim.model_dump(mode='json'))
    review = SimpleNamespace(active_plan_id='saved-plan', preview_id='preview-1', simulation=alternative)
    return saved, review, sim, goals


@pytest.mark.parametrize('text,model_source,expected', [
    ('Mua nhà trong kế hoạch đang lưu tháng 60?', 'preview', 'saved'),
    ('Mua nhà trong bản xem thử, cuối năm thứ 5?', 'saved', 'preview'),
    ('Mua nhà trong bản vừa xem?', 'current', 'preview'),
])
def test_explicit_read_source_wins_over_model_suggestion(snapshots,text,model_source,expected):
    saved, review, sim, _ = snapshots
    result = resolve_plan_read(request=PlanGenerateRequest(raw_text=text), action='read_projection',
                               saved=saved,review=review,source=model_source,goal_id='trip',month=1)
    assert result.source == expected
    assert result.goal_id == 'house'
    assert result.simulation.goal_projections[-1].target_amount_vnd == (400_000_000 if expected=='saved' else 300_000_000)
    if '60' in text or '5' in text:
        assert result.month == 60


@pytest.mark.parametrize('mode', ['missing_preview','stale_preview','foreign_goal','both_sources','missing_saved'])
def test_ambiguous_read_never_silently_falls_back(snapshots, mode):
    saved, review, _, _ = snapshots
    source, gid, text = 'preview', None, 'Cho tôi xem dự phóng'
    if mode=='missing_preview': review=None
    if mode=='stale_preview': review.active_plan_id='old-plan'
    if mode=='foreign_goal': gid='goal-from-another-plan'
    if mode=='both_sources': text='So bản xem thử và kế hoạch đang lưu'
    if mode=='missing_saved': saved=None;source='saved'
    with pytest.raises(ReadReferenceUnclear):
        resolve_plan_read(request=PlanGenerateRequest(raw_text=text),action='read_projection',saved=saved,review=review,source=source,goal_id=gid)


def test_period_impact_binds_saved_plan_not_unrelated_preview(snapshots):
    saved, review, _, _ = snapshots
    result=resolve_plan_read(request=PlanGenerateRequest(raw_text='Đóng ít hơn đợt vừa rồi thì có trễ hạn không?'),
                            action='assess_installment_impact',saved=saved,review=review)
    assert result.source=='saved' and result.plan_id==saved.id


@pytest.mark.asyncio
async def test_tradeoff_meaning_cannot_be_rewritten_by_model(snapshots):
    _, _, sim, goals=snapshots
    gateway=SimpleNamespace(generate_structured=AsyncMock(return_value={
        'summary':'Đi Nhật 400 triệu; Mua nhà 50 triệu. Bảo đảm đạt mục tiêu không rủi ro.'}))
    agent=AgentOrchestrator(cashflow=None,solver=None,memory=None,execution=None,gateway=gateway)
    result=await agent._build_tradeoff_explanations(sim,goals)
    assert result and result==deterministic_tradeoff_explanations(sim,goals)
    gateway.generate_structured.assert_not_awaited()


def test_factory_matches_api_and_honors_all_settings(db):
    settings=LLMSettings(_env_file=None,llm_semantic_routing_enabled=True,llm_semantic_narration_enabled=True,
                         llm_preview_task_graph_enabled=True,llm_multi_task_graph_enabled=True,
                         llm_commitment_planning_enabled=True,llm_turn_timeout_seconds=17)
    agent=build_agent(db,settings=settings)
    assert agent.semantic_routing and agent.semantic_narration and agent.preview_task_graph
    assert agent.multi_task_graph and agent.commitment_planning and agent.turn_timeout_seconds==17
    assert agent.gateway.settings is settings
    off=build_agent(db,settings=settings.model_copy(update={'llm_semantic_routing_enabled':False}))
    assert not off.semantic_routing


@pytest.mark.asyncio
async def test_trace_attributes_success_to_actual_fallback_without_stale_usage():
    settings=LLMSettings(_env_file=None,llm_provider='openai',openai_api_key='test',gemini_api_key='test')
    gateway=LLMGateway(settings)
    async def fail(*args):
        LAST_USAGE.set({'input_tokens':99})
        raise LLMGatewayError('injected primary failure')
    gateway._openai=fail
    gateway._gemini=AsyncMock(return_value='{"intent":"CREATE_PLAN"}')
    trace=TurnTrace();token=CURRENT_TRACE.set(trace)
    try:
        await gateway.generate_structured(system='test',prompt='{}',response_model=GoalExtractionResult)
    finally:
        CURRENT_TRACE.reset(token)
    row=trace.calls[0]
    assert row['provider']=='gemini' and row['model']==settings.gemini_model_name
    assert row['configured_provider']=='openai' and row['fallback_used'] is True
    assert [a['status'] for a in row['attempts']]==['failed','ok']
    assert row['usage'] is None
    assert row['attempts'][0]['usage']=={'input_tokens':99}


@pytest.mark.parametrize('rows',[[],[{'outcome':'FAIL'}],[{'outcome':'UNAVAILABLE'}],[{'outcome':'PASS'},{'outcome':'DEPENDENCY_BLOCKED'}]])
def test_release_gate_blocks_false_green(rows):
    with pytest.raises(SystemExit): require_passed(rows)


def test_release_gate_accepts_verified_turns():
    require_passed([{'outcome':'PASS'}])


from test_semantic_router import semantic_gateway, send
from reviewed_history import reviewed_history
from app.services.semantic_router import SemanticDecision


def test_semantic_impact_paraphrase_recalculates_without_new_writes(api_client, semantic_gateway):
    base='/api/v1/planner/sessions/semantic-impact'
    reviewed_history(api_client,base+'/cashflow/analyze',json={'persona_id':'tuan_kiet','consent_granted':True})
    api_client.post(base+'/plan/solve',json={'risk_level':1,'skip_emergency_fund':True,'goals':[
        {'goal_id':'tuition','title':'Học phí','target_amount_vnd':12_000_000,'horizon_months':12}]}).raise_for_status()
    tx=api_client.post(base+'/sandbox/transactions/simulate',json={
        'direction':'OUTFLOW','amount_vnd':9_900_000,'one_off':True,'memo':'Sửa xe'}).raise_for_status().json()
    shortfall=tx['installment_proposal']['long_term_impacts'][0]['shortfall_vnd']
    assert shortfall>0
    before=api_client.get(base+'/state').json()
    semantic_gateway.generate_structured.return_value=SemanticDecision(action='assess_installment_impact')
    answer=send(api_client,base,'Đóng ít hơn đợt vừa rồi thì có trễ hạn không?')
    assert answer['trace']['tools_used']==['assess_installment_impact']
    assert f'{shortfall:,}'.replace(',','.') in answer['ai_explanation']
    assert api_client.get(base+'/state').json()==before


@pytest.mark.asyncio
async def test_router_clarification_keeps_original_goals_when_starting_task(db, monkeypatch):
    from app.services.memory_store import PlannerMemoryStore
    from app.services.execution_service import ExecutionService
    from app.services.sandbox_adapter import update_planning_config
    from app.schemas.planner import PendingClarification
    sid='semantic-to-planner'
    cash=CashflowService(db)
    cash.configure(sid,CashflowAnalyzeRequest(persona_id='tuan_kiet',consent_granted=True))
    original=PlanGenerateRequest(raw_text='Đi Nhật 24 triệu trong 12 tháng và Mua nhà 400 triệu trong 60 tháng',preview=True)
    question={'clarification_id':'router-question','question':'Bạn muốn xem mục tiêu nào?',
              'quick_options':['Cả hai'],'original_request':original.model_dump(mode='json'),'resume_action':'delegate_planner'}
    from app.services.core_chat_service import pending_response
    pending=pending_response(original,question['question'],question['quick_options']).model_copy(update={'clarification_id':'router-question'})
    update_planning_config(db,sid,semantic_chat_pending=question,pending_clarification=pending.model_dump(mode='json'))
    db.commit()
    gateway=SimpleNamespace(generate_structured=AsyncMock(return_value=SemanticDecision(action='delegate_planner',conversation_mode='continue')))
    nlp=SimpleNamespace(analyze=AsyncMock(side_effect=RuntimeError('stop after checking input')))
    agent=AgentOrchestrator(cashflow=cash,solver=PortfolioSolver(),memory=PlannerMemoryStore(db),execution=ExecutionService(db),
                            gateway=gateway,nlp=nlp,semantic_routing=True,preview_task_graph=True,multi_task_graph=True,commitment_planning=False)
    try:
        await agent.generate(sid,PlanGenerateRequest(raw_text='Cả hai',clarification_id='router-question',preview=True))
    except RuntimeError as exc:
        assert str(exc)=='stop after checking input'
    nlp.analyze.assert_awaited_once()
    args=nlp.analyze.call_args
    request=args.args[0] if args.args else args.kwargs['request']
    assert original.raw_text in request.raw_text and 'Cả hai' in request.raw_text
