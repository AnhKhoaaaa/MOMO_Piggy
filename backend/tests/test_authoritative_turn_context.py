"""Behavioral regressions: money provenance, context, multiple turns and retries."""
import asyncio
import json
from unittest.mock import AsyncMock, Mock

import pytest
from fastapi import Depends
from sqlalchemy import event, func, select
from sqlalchemy.orm import Session

from app.api.routes.planner import get_agent
from app.database.session import get_db
from app.main import app
from app.models import ChatMessage, ExpenseCase, FinancialPlan, Transaction
from app.services.agent_orchestrator import AgentOrchestrator
from app.services.cashflow_service import CashflowService
from app.services.execution_service import ExecutionService
from app.services.memory_store import PlannerMemoryStore
from app.services.portfolio_solver import PortfolioSolver
from app.services.semantic_router import (SemanticDecision, SemanticInputReview,
    ScenarioAdjustment, RecordedExpenseReference)
from app.services.commitment_planning import CommitmentIntent
from app.services.preview_task_router import TaskRoutingDecision
from app.services.sandbox_adapter import get_planning_config, planning_date
from test_multi_task_graph import multi_agent, setup, send
from test_commitment_planning import setup_shared, propose
from test_expense_chat import configured_session, BASE, SESSION

M = 1_000_000


@pytest.fixture
def typed_agent():
    controls = {'reference': None, 'scenario': None, 'action': 'delegate_planner', 'operation': 'edit'}
    gateway, nlp = Mock(), Mock()
    nlp.analyze = AsyncMock(side_effect=AssertionError('Validated read/scenario command must not ask NLP for known fields'))
    async def choose(*, prompt, response_model, **kwargs):
        packet = json.loads(prompt)
        if response_model is CommitmentIntent:
            return CommitmentIntent(action='other', quote=packet['user_message'])
        if response_model is TaskRoutingDecision:
            return TaskRoutingDecision(action='none')
        if response_model is SemanticDecision:
            return SemanticDecision(action=controls['action'], preview_operation=controls['operation'], expense_reference=controls['reference'],
                scenario_adjustment=controls['scenario'], contribution_semantics='delta_needs_total' if controls['scenario'] else 'unspecified')
        if response_model is SemanticInputReview:
            return SemanticInputReview()
        raise AssertionError(response_model)
    gateway.generate_structured = AsyncMock(side_effect=choose)
    def override(db=Depends(get_db)):
        return AgentOrchestrator(cashflow=CashflowService(db), solver=PortfolioSolver(), memory=PlannerMemoryStore(db),
            execution=ExecutionService(db), gateway=gateway, nlp=nlp, semantic_routing=True,
            semantic_contract_checks=True, preview_task_graph=True, multi_task_graph=True, commitment_planning=True)
    app.dependency_overrides[get_agent] = override
    controls['nlp'] = nlp
    yield controls
    app.dependency_overrides.pop(get_agent, None)


def counts(engine):
    with Session(engine) as db:
        return tuple(db.scalar(select(func.count()).select_from(t)) for t in (Transaction, FinancialPlan, ExpenseCase))


def confirmed_case(client, base, amount):
    case = client.post(base+'/expense-cases', json={'amount_vnd': amount, 'due_date': planning_date().isoformat(),
        'allow_reserve': True, 'calendar_reviewed': True}).raise_for_status().json()
    return client.post(base+'/expense-cases/'+case['case_id']+'/confirm', json={
        'confirm': True, 'expected_revision': case['revision']}).raise_for_status().json()


@pytest.mark.parametrize('question', [
    'Sau khoản phẫu thuật vừa rồi thì mục tiêu của mình giờ còn góp được bao nhiêu?',
    'Chi xong rồi, kỳ này còn dành cho du lịch được mấy đồng?',
    'Vừa thanh toán khoản đó, tính lại phần tiền còn góp được nhé.',
])
def test_recorded_expense_followup_uses_receipt_without_redebit(configured_session, api_client, db_engine, typed_agent, question):
    paid = confirmed_case(api_client, BASE, 3*M)
    before = counts(db_engine)
    typed_agent['reference'] = RecordedExpenseReference(mode='latest', purpose='period_capacity', quote=question)
    response = send(api_client, BASE, question)
    assert response.status_code == 200, response.text
    result = response.json()
    assert result['status'] == 'PREVIEW'
    assert result['installment_proposal']['proposed_total_vnd'] == 0
    assert result['installment_proposal']['shock_amount_vnd'] == 3*M
    with Session(db_engine) as db:
        assert CashflowService(db).analyze(SESSION).one_off_expense_vnd == 3*M
    assert 'Kế hoạch dài hạn vẫn giữ nguyên' in result['ai_explanation']
    assert counts(db_engine) == before
    assert api_client.get(BASE+'/state').json()['wallet_balance_vnd'] == paid['receipt']['wallet_after_vnd']
    # A new client/page can reload the exact grounded result, not just a transient answer.
    chat = api_client.get(BASE+'/chat').json()['messages']
    assert json.loads(chat[-1]['content'])['installment_proposal']['proposed_total_vnd'] == 0
    typed_agent['nlp'].analyze.assert_not_awaited()


def test_multiple_recorded_expenses_require_reference_then_resolve(configured_session, api_client, db_engine, typed_agent):
    first = confirmed_case(api_client, BASE, M)
    confirmed_case(api_client, BASE, 500_000)
    before = counts(db_engine)
    question = 'Sau mấy khoản vừa rồi còn góp được bao nhiêu?'
    typed_agent['reference'] = RecordedExpenseReference(mode='ambiguous', purpose='period_capacity', quote=question)
    ambiguous = send(api_client, BASE, question).json()
    assert ambiguous['status'] == 'NEEDS_CLARIFICATION'
    assert first['case_id'] in str(ambiguous['quick_options'])
    answer = 'Tính gộp các khoản đã chi kỳ này'
    typed_agent['reference'] = RecordedExpenseReference(mode='current_period', purpose='period_capacity', quote=answer)
    resolved = send(api_client, BASE, answer).json()
    assert resolved['status'] == 'PREVIEW'
    assert counts(db_engine) == before


def test_foreign_receipt_reference_cannot_use_other_session(configured_session, api_client, typed_agent):
    confirmed_case(api_client, BASE, M)
    question = 'Tính lại sau khoản vừa rồi'
    typed_agent['reference'] = RecordedExpenseReference(mode='specific', purpose='period_capacity', case_id='foreign-case', quote=question)
    r = send(api_client, BASE, question).json()
    assert r['status'] == 'NEEDS_CLARIFICATION'
    typed_agent['nlp'].analyze.assert_not_awaited()


@pytest.mark.parametrize('question,amount_quote', [
    ('Nếu mình cắt bớt 1 triệu tiền chi linh hoạt mỗi tháng thì máy tính có nhanh hơn không?', '1 triệu'),
    ('Giả sử mỗi tháng mình tiêu ít đi một triệu, dùng phần đó mua máy tính thì sao?', 'một triệu'),
    ('Thử dành thêm 1tr/tháng từ tiền ăn chơi cho máy tính xem được sớm hơn không.', '1tr'),
])
def test_recurring_hypothesis_uses_known_base_and_never_writes_cashflow(api_client, db_engine, typed_agent, question, amount_quote):
    base = '/api/v1/planner/sessions/cut'
    api_client.post(base+'/cashflow/analyze', json={'manual_cashflow':{'income_stable_vnd':15*M,
        'expense_fixed_vnd':5*M, 'expense_var_avg_vnd':4*M}}).raise_for_status()
    api_client.post(base+'/plan/solve', json={'goals':[{'goal_id':'computer','title':'Máy tính',
        'target_amount_vnd':40*M,'horizon_months':10}],'risk_level':4}).raise_for_status()
    before = counts(db_engine)
    typed_agent['scenario'] = ScenarioAdjustment(kind='spending_cut', amount_vnd=M, amount_quote=amount_quote,
        scope_quote=question, recurring=True, hypothetical=True, goal_id='computer')
    r = send(api_client, base, question)
    assert r.status_code == 200, r.text
    data = r.json()
    assert data['status'] == 'PREVIEW', data
    assert data['safe_surplus_vnd'] == 7*M
    assert data['goal_allocations']
    assert next(g for g in data['goal_projections'] if g['goal_id']=='computer')['expected_completion_month'] <= 8
    assert counts(db_engine) == before
    with Session(db_engine) as db:
        assert get_planning_config(db, 'cut')['manual']['expense_var_avg_vnd'] == 4*M


@pytest.mark.parametrize('recurring,hypothetical', [(False,True),(True,False),(False,False)])
def test_oneoff_or_recorded_cut_is_not_a_monthly_hypothesis(api_client, typed_agent, recurring, hypothetical):
    base = '/api/v1/planner/sessions/cut-negative'
    api_client.post(base+'/cashflow/analyze',json={'manual_cashflow':{'income_stable_vnd':10*M,'expense_fixed_vnd':3*M,'expense_var_avg_vnd':3*M}}).raise_for_status()
    api_client.post(base+'/plan/solve',json={'goals':[{'goal_id':'car','title':'Xe','target_amount_vnd':30*M,'horizon_months':12}]}).raise_for_status()
    question = 'Tháng trước mình bớt 1 triệu tiền mua sắm, chỉ lần đó thôi'
    typed_agent['scenario'] = ScenarioAdjustment(kind='spending_cut',amount_vnd=M,amount_quote='1 triệu',scope_quote=question,
        recurring=recurring,hypothetical=hypothetical)
    r = send(api_client,base,question).json()
    assert r['status']=='NEEDS_CLARIFICATION'
    typed_agent['nlp'].analyze.assert_not_awaited()


def test_posted_principal_and_deadline_survive_advance_save_and_add_again(api_client, db_engine, multi_agent, monkeypatch):
    base, old = setup_shared(api_client, multi_agent)
    draft = api_client.post(base+f"/plan/{old['plan_id']}/execution-draft").json()
    api_client.post(base+f"/plan/{old['plan_id']}/execute",json={'draft_id':draft['draft_id'],'confirm':True}).raise_for_status()
    api_client.post(base+'/sandbox/advance-period').raise_for_status()
    seen=[]; original=PortfolioSolver.solve
    def capture(self,cash,goals,*a,**kw):
        seen.extend(g.model_dump() for g in goals if g.goal_id=='committed-car')
        return original(self,cash,goals,*a,**kw)
    monkeypatch.setattr(PortfolioSolver,'solve',capture)
    preview=propose(api_client,base)
    assert seen[-1]['existing_savings_vnd']==7*M
    assert seen[-1]['horizon_months']==11
    saved=send(api_client,base,'Lưu kế hoạch',preview=False,reviewed_preview_id=preview['preview_id'])
    assert saved.status_code==200,saved.text
    state=api_client.get(base+'/state').json()
    car=next(g for g in state['goal_progress'] if g['goal_id']=='committed-car')
    assert car['existing_savings_vnd']==0 and car['contributed_vnd']==7*M and car['total_funded_vnd']==7*M
    multi_agent.update(commitment_action='add',goals=[{'title':'Học phí','target_amount_vnd':20*M,'horizon_months':24}])
    next_preview=send(api_client,base,'Mình còn muốn dành 20 triệu học trong24 tháng').json()
    assert next_preview['status']=='PREVIEW'
    assert seen[-1]['existing_savings_vnd']==7*M and seen[-1]['horizon_months']==11


def test_no_write_at_nlp_and_concurrent_financial_change_is_rejected(api_client,db_engine,multi_agent,monkeypatch):
    from app.models import Account
    base,_=setup_shared(api_client,multi_agent)
    original=AgentOrchestrator.__init__
    def wrap(self,*a,**kw):
        original(self,*a,**kw);analyze=self.nlp.analyze
        async def changed(*args,**kwargs):
            # SQLite defers read transactions; PostgreSQL begins one on SELECT.
            # Verify no writes before NLP; a read transaction is allowed.
            assert writes == []
            with Session(db_engine) as other:
                wallet=other.scalar(select(Account).where(Account.demo_session_id=='multi',Account.account_type=='EWALLET'))
                wallet.available_balance_vnd+=100_000;other.commit()
            return await analyze(*args,**kwargs)
        self.nlp.analyze=changed
    monkeypatch.setattr(AgentOrchestrator,'__init__',wrap)
    before=counts(db_engine)
    writes=[]
    def watch(conn,cursor,sql,*args):
        if sql.lstrip().upper().startswith(('UPDATE ', 'INSERT ', 'DELETE ')):
            writes.append(sql)
    event.listen(db_engine,'before_cursor_execute',watch)
    try:
        r=send(api_client,base,'Mình còn muốn mua laptop60 triệu trong6 tháng')
    finally:
        event.remove(db_engine,'before_cursor_execute',watch)
    assert r.status_code==409,r.text
    assert counts(db_engine)==before
    assert api_client.get(base+'/state').json()['wallet_balance_vnd']==30*M+100_000


def test_state_get_has_no_write_even_with_capacity(api_client,db_engine,multi_agent):
    base,_=setup_shared(api_client,multi_agent)
    writes=[]
    def watch(conn,cursor,sql,*args):
        if sql.lstrip().upper().startswith(('UPDATE ','INSERT ','DELETE ')): writes.append(sql)
    event.listen(db_engine,'before_cursor_execute',watch)
    try:response=api_client.get(base+'/state',params={'include_withdrawal_capacity':True})
    finally:event.remove(db_engine,'before_cursor_execute',watch)
    assert response.status_code==200 and writes==[]


def test_expense_command_replay_is_distinct_from_identical_new_expense(configured_session,api_client,db_engine):
    terms={'amount_vnd':M,'due_date':planning_date().isoformat(),'calendar_reviewed':True}
    first=api_client.post(BASE+'/expense-cases',json=terms,headers={'Idempotency-Key':'expense-A'}).json()
    retry=api_client.post(BASE+'/expense-cases',json=terms,headers={'Idempotency-Key':'expense-A'}).json()
    assert retry==first
    changed=api_client.post(BASE+'/expense-cases',json={**terms,'amount_vnd':2*M},headers={'Idempotency-Key':'expense-A'})
    assert changed.status_code==409
    second=api_client.post(BASE+'/expense-cases',json=terms,headers={'Idempotency-Key':'expense-B'}).json()
    assert first['case_id']!=second['case_id']


def test_chat_retry_replays_without_new_model_work_or_messages(api_client,db_engine,multi_agent):
    base=setup(api_client)
    body={'raw_text':'Mua xe45 triệu trong12 tháng','preview':True}
    first=api_client.post(base+'/plan/generate',json=body,headers={'Idempotency-Key':'turn-A'})
    assert first.status_code==200,first.text
    n=len(multi_agent['contexts'])
    second=api_client.post(base+'/plan/generate',json=body,headers={'Idempotency-Key':'turn-A'})
    assert first.json()==second.json() and len(multi_agent['contexts'])==n
    with Session(db_engine) as db:
        assert db.scalar(select(func.count()).select_from(ChatMessage).where(ChatMessage.demo_session_id=='multi'))==2


def test_chat_history_pagination_is_independent_of_model_window(api_client,db_engine,multi_agent):
    base=setup(api_client)
    for _ in range(8):
        response=send(api_client,base,'Mua xe45 triệu trong12 tháng')
        assert response.status_code==200,response.text
    first=api_client.get(base+'/chat',params={'limit':7}).json()
    assert len(first['messages'])==7 and first['next_cursor']
    second=api_client.get(base+'/chat',params={'limit':7,'before':first['next_cursor']}).json()
    third=api_client.get(base+'/chat',params={'limit':7,'before':second['next_cursor']}).json()
    assert len(second['messages'])==7 and len(third['messages'])==2 and third['next_cursor'] is None
    assert len(api_client.get(base+'/chat').json()['messages'])==16
    with Session(db_engine) as db: assert len(PlannerMemoryStore(db).load('multi').recent_messages)==10
    assert api_client.get('/api/v1/planner/sessions/other/chat',params={'before':first['next_cursor']}).status_code==404


def test_slow_nlp_does_not_block_other_session_state(api_client,db_engine,multi_agent,monkeypatch):
    import threading
    from concurrent.futures import ThreadPoolExecutor
    base,_=setup_shared(api_client,multi_agent)
    other='/api/v1/planner/sessions/reader'
    api_client.post(other+'/cashflow/analyze',json={'manual_cashflow':{'income_stable_vnd':10*M,'expense_fixed_vnd':3*M,'expense_var_avg_vnd':3*M}}).raise_for_status()
    entered,release=threading.Event(),threading.Event();original=AgentOrchestrator.__init__
    def wrap(self,*a,**kw):
        original(self,*a,**kw);analyze=self.nlp.analyze
        async def slow(*args,**kwargs):
            entered.set();await asyncio.to_thread(release.wait,5)
            return await analyze(*args,**kwargs)
        self.nlp.analyze=slow
    monkeypatch.setattr(AgentOrchestrator,'__init__',wrap)
    with ThreadPoolExecutor(max_workers=2) as pool:
        turn=pool.submit(send,api_client,base,'Thêm laptop60 triệu trong6 tháng')
        assert entered.wait(5)
        try:
            read=pool.submit(api_client.get,other+'/state').result(timeout=2)
            assert read.status_code==200
        finally:release.set()
        result=turn.result(timeout=10)
        assert result.status_code==200,result.text


def test_saved_preview_rejects_changed_budget_even_when_same_plan_id(api_client,db_engine,multi_agent):
    base=setup(api_client)
    preview=send(api_client,base,'Mua xe45 triệu trong12 tháng').json()
    api_client.post(base+'/sandbox/transactions/simulate',json={'direction':'OUTFLOW','amount_vnd':100_000,'one_off':True}).raise_for_status()
    result=send(api_client,base,'Lưu kế hoạch',preview=False,reviewed_preview_id=preview['preview_id'])
    assert result.status_code==409


@pytest.mark.parametrize('scope,expected_external,expected_solver', [
    ('TOTAL_CURRENT_CAPITAL',3*M,10*M), ('EXTERNAL_SAVINGS',10*M,17*M),
])
def test_new_capital_role_does_not_double_count_posted_money(scope,expected_external,expected_solver):
    from app.schemas.planner import ContextualGoalExtraction
    from app.services.financial_context import FinancialContext,bind_external_capital
    facts=FinancialContext(effective_date=planning_date(),period=2,posted_principal={'car':7*M})
    extraction=ContextualGoalExtraction(intent='ADJUST_PLAN',goals=[{'goal_id':'car','title':'Xe',
        'existing_savings_vnd':10*M,'changed_fields':['existing_savings_vnd']}],
        capital_roles=[{'goal_id':'car','scope':scope,'quote':'10 triệu'}])
    bound=bind_external_capital(facts,extraction,'Mình có 10 triệu')
    assert bound.goals[0].existing_savings_vnd==expected_external
    from app.schemas.planner import SolverGoal
    goal=SolverGoal(goal_id='car',title='Xe',target_amount_vnd=120*M,horizon_months=11,existing_savings_vnd=bound.goals[0].existing_savings_vnd)
    assert facts.solver_inputs([goal])[0].existing_savings_vnd==expected_solver
    assert extraction.goals[0].existing_savings_vnd==10*M


def test_unbound_existing_capital_requires_clarification():
    from app.schemas.planner import ContextualGoalExtraction
    from app.services.financial_context import FinancialContext,bind_external_capital,CapitalRoleUnclear
    facts=FinancialContext(effective_date=planning_date(),period=2,posted_principal={'car':7*M})
    extraction=ContextualGoalExtraction(intent='ADJUST_PLAN',goals=[{'goal_id':'car','title':'Xe','existing_savings_vnd':10*M,
        'changed_fields':['existing_savings_vnd']}])
    with pytest.raises(CapitalRoleUnclear):bind_external_capital(facts,extraction,'Giờ mình có10 triệu')


def test_recalculation_always_shows_period_capacity_when_model_omits_receipt_reference(configured_session,api_client,db_engine,typed_agent):
    confirmed_case(api_client, BASE, 3*M)
    before=counts(db_engine)
    typed_agent['operation']='recalculate'
    # Real-provider regression: correct high-level recalculate, optional reference omitted.
    result=send(api_client,BASE,'Sau khoản chi vừa rồi còn góp được bao nhiêu?').json()
    assert result['status']=='PREVIEW'
    assert result['installment_proposal']['proposed_total_vnd']==0
    assert result['installment_proposal']['shock_amount_vnd']==3*M
    assert counts(db_engine)==before
    typed_agent['nlp'].analyze.assert_not_awaited()


def test_nlp_inherited_goals_after_spending_still_returns_period_view(configured_session,api_client,db_engine,typed_agent):
    from app.schemas.planner import GoalExtractionResult
    confirmed_case(api_client, BASE, 3*M)
    typed_agent['nlp'].analyze=AsyncMock(return_value=GoalExtractionResult(intent='ADJUST_PLAN'))
    result=send(api_client,BASE,'Sau khoản chi vừa rồi còn góp được bao nhiêu?').json()
    assert result['status']=='PREVIEW'
    assert result['installment_proposal']['proposed_total_vnd']==0
    with Session(db_engine) as db: assert CashflowService(db).analyze(SESSION).one_off_expense_vnd==3*M
