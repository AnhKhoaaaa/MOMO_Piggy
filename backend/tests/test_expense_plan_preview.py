"""Choice -> Core projection -> separate expense and contribution confirmations."""
import pytest
from sqlalchemy.orm import Session
from app.services.sandbox_adapter import SandboxAdapter, planning_date
from app.services.semantic_router import SemanticDecision
from app.services.expense_language import LanguageEvidence
from test_expense_chat import chat_gateway, configured_session, BASE

M=1_000_000
ROOT='/api/v1/planner/sessions/expense-plan-preview'

@pytest.fixture
def planned(api_client, db_engine):
    api_client.post(ROOT+'/cashflow/analyze',json={'manual_cashflow':{
        'income_stable_vnd':26*M,'expense_fixed_vnd':9*M,'expense_var_avg_vnd':6*M}}).raise_for_status()
    api_client.post(ROOT+'/sandbox/transactions/simulate',json={'direction':'INFLOW','amount_vnd':40*M}).raise_for_status()
    with Session(db_engine) as db:
        SandboxAdapter(db).account('expense-plan-preview','TUI_THAN_TAI').available_balance_vnd=30*M
        db.commit()
    return api_client.post(ROOT+'/plan/solve',json={'risk_level':3,'goals':[
        {'goal_id':'japan','title':'Đi Nhật','target_amount_vnd':50*M,'horizon_months':12,'priority':'HIGH'},
        {'goal_id':'house','title':'Mua nhà','target_amount_vnd':400*M,'horizon_months':60,'priority':'MEDIUM'}]}).raise_for_status().json()

def create(client,amount=8*M,**terms):
    payload={'amount_vnd':amount,'due_date':planning_date().isoformat(),'calendar_reviewed':True,**terms}
    return client.post(ROOT+'/expense-cases',json=payload).raise_for_status().json()

def project(client,view):
    return client.post(ROOT+'/expense-cases/'+view['case_id']+'/plan-preview',json={'expected_revision':view['revision']})

def state(client):return client.get(ROOT+'/state?include_withdrawal_capacity=true').raise_for_status().json()

def test_selected_projection_uses_core_without_posting_assumed_capital(planned,api_client):
    before=state(api_client); view=create(api_client)
    assert view['review']['plan_preview'] is None
    result=project(api_client,view).raise_for_status().json()
    preview=result['review']['plan_preview']
    assert preview['previous_monthly_vnd']==planned['planned_monthly_vnd']
    assert preview['current_monthly_vnd']<=preview['current_budget_vnd']==3*M
    assert sum(x['proposed_vnd'] for x in preview['changes'])==preview['current_monthly_vnd']
    japan=next(x for x in preview['changes'] if x['goal_id']=='japan')
    assert japan['is_protected'] and japan['proposed_vnd']>0
    assert preview['next_monthly_vnd'] is not None and preview['next_changes']
    after=state(api_client)
    for key in ['wallet_balance_vnd','active_plan','goal_progress','buckets','current_period_contributed_vnd']:
        assert after[key]==before[key]
    last=api_client.get(ROOT+'/chat').json()['messages'][-1]['content']
    assert 'Đề xuất góp kỳ này' in last and 'expense_plan_preview.py' in last
    assert project(api_client,view).status_code==409

def test_expense_and_contribution_require_separate_confirmations(planned,api_client):
    result=project(api_client,create(api_client)).raise_for_status().json(); before=state(api_client)
    path=ROOT+'/expense-cases/'+result['case_id']+'/confirm'
    assert api_client.post(path,json={'expected_revision':result['revision'],'confirm':False}).status_code==422
    confirmed=api_client.post(path,json={'expected_revision':result['revision'],'confirm':True}).raise_for_status().json()
    assert confirmed['receipt']['paid_vnd']==8*M
    assert api_client.post(path,json={'expected_revision':result['revision'],'confirm':True}).json()==confirmed
    after=state(api_client)
    assert after['wallet_balance_vnd']==before['wallet_balance_vnd']-8*M
    assert after['active_plan']['version']==before['active_plan']['version']
    assert after['current_period_contributed_vnd']==0
    proposal=after['installment_proposal']
    assert proposal['proposed_total_vnd']==result['review']['plan_preview']['current_monthly_vnd']
    assert api_client.post(ROOT+'/plan/'+planned['plan_id']+'/execution-draft',params={'proposal_id':proposal['proposal_id']}).status_code==200

def test_defer_preserves_money_and_saved_plan(planned,api_client):
    view=create(api_client); before=state(api_client)
    view=api_client.put(ROOT+'/expense-cases/'+view['case_id'],json={
        'expected_revision':view['revision'],'terms':{**view['terms'],'deferred':True}}).raise_for_status().json()
    assert view['terms']['deferred'] and view['review']['plan_preview'] is None
    assert project(api_client,view).status_code==409
    assert api_client.post(ROOT+'/expense-cases/'+view['case_id']+'/confirm',json={'expected_revision':view['revision'],'confirm':True}).status_code==409
    assert state(api_client)==before

@pytest.mark.parametrize('terms',[{'protected_bill_ids': ["missing-bill"]},{'amount_vnd':100*M}])
def test_incomplete_or_insufficient_source_cannot_produce_plan(planned,api_client,terms):
    assert project(api_client,create(api_client,**terms)).status_code==409
    assert state(api_client)['current_period_contributed_vnd']==0

def test_cross_session_projection_is_rejected(planned,api_client):
    view=create(api_client)
    assert api_client.post('/api/v1/planner/sessions/foreign/expense-cases/'+view['case_id']+'/plan-preview',json={'expected_revision':view['revision']}).status_code==404

def test_expired_next_period_deadline_is_not_extended(planned,api_client):
    api_client.post(ROOT+'/plan/solve',json={'expected_active_plan_id':planned['plan_id'],'risk_level':3,'goals':[
        {'goal_id':'soon','title':'Học phí','target_amount_vnd':10*M,'horizon_months':1}]}).raise_for_status()
    result=project(api_client,create(api_client)).raise_for_status().json()['review']['plan_preview']
    assert result['next_status']=='REQUIRES_NEW_DEADLINE' and result['next_monthly_vnd'] is None

def test_executed_contributions_are_preserved_in_future_projection(planned,api_client):
    draft=api_client.post(ROOT+'/plan/'+planned['plan_id']+'/execution-draft').raise_for_status().json()
    api_client.post(ROOT+'/plan/'+planned['plan_id']+'/execute',json={'draft_id':draft['draft_id'],'confirm':True}).raise_for_status()
    before=state(api_client)
    result=project(api_client,create(api_client,amount=M)).raise_for_status().json()['review']['plan_preview']
    assert result['already_contributed_vnd']==before['current_period_contributed_vnd']
    assert result['changes']==[] and result['current_monthly_vnd']==0
    assert state(api_client)['goal_progress']==before['goal_progress']

def test_nonurgent_purchase_asks_date_then_remembers_amount(configured_session,api_client,chat_gateway):
    chat_gateway.generate_structured.side_effect=[
        SemanticDecision(action='review_urgent_expense'),
        LanguageEvidence(amount_quote='28 triệu',date_quote=None,protected_quote=None,event='PROPOSED',event_quote='muốn mua'),
        SemanticDecision(action='review_urgent_expense'),
        LanguageEvidence(amount_quote=None,date_quote='Hôm nay',protected_quote=None,event='PROPOSED',event_quote='Hôm nay')]
    first=api_client.post(BASE+'/plan/generate',json={'raw_text':'Mình muốn mua điện thoại 28 triệu, cân đối nguồn tiền giúp mình','preview':True}).raise_for_status().json()
    assert first['status']=='NEEDS_CLARIFICATION'
    second=api_client.post(BASE+'/plan/generate',json={'raw_text':'Hôm nay','clarification_id':first['clarification_id'],'preview':True}).raise_for_status().json()
    assert second['status']=='PRODUCT_QA'
    assert second['expense_case']['terms']['amount_vnd']==28*M
    assert second['expense_case']['terms']['allow_reserve'] is False


def test_natural_language_request_recalculates_selected_open_case(planned,api_client,db_engine,chat_gateway):
    from app.services.sandbox_adapter import update_planning_config
    view=create(api_client)
    with Session(db_engine) as db:
        update_planning_config(db,'expense-plan-preview',active_expense_case_id=view['case_id'])
        db.commit()
    quote='tính lại kế hoạch theo phương án này'
    chat_gateway.generate_structured.side_effect=[
        SemanticDecision(action='review_urgent_expense'),
        LanguageEvidence(amount_quote=None,date_quote=None,protected_quote=None,event='UNCLEAR',event_quote=None,request_plan_quote=quote)]
    response=api_client.post(ROOT+'/plan/generate',json={'raw_text':'Vậy '+quote,'preview':True}).raise_for_status().json()
    assert response['expense_case']['review']['plan_preview'] is not None
    assert 'Đã tính lại theo lựa chọn của bạn' in response['ai_explanation']
    assert response['expense_case']['case_id']==view['case_id']
    assert state(api_client)['current_period_contributed_vnd']==0
