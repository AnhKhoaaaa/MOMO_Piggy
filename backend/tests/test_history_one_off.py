"""Historical one-offs: identity, averaging, consent, period budgets and execution."""
from datetime import date

import pytest
from sqlalchemy import func, select

from app.models import AuditEvent, LedgerEntry, Transaction
from app.schemas.planner import CashflowAnalyzeRequest, CashflowTransactionOverride
from app.services.cashflow_service import CashflowService
from app.services.sandbox_adapter import get_planning_config
from test_cashflow_service import history
from test_goal_demo_flow import GOALS, confirm, post_review, prepare, state


def prepare_history(client, sid='history-one-off', budget=10_000_000):
    base='/api/v1/planner/sessions/'+sid
    result=client.post(base+'/cashflow/analyze',json={'persona_id':'tuan_kiet','consent_granted':True}).raise_for_status().json()
    assert result['source_kind']=='HISTORY' and result['safe_surplus_vnd']==10_000_000
    client.post(base+'/plan/solve',json={'goals':GOALS,'monthly_budget_override_vnd':budget,'risk_level':2}).raise_for_status()
    return base


def expense(client, base, key='expense-1', amount=3_000_000, one_off=True, **extra):
    return client.post(base+'/sandbox/transactions/simulate',json={
        'direction':'OUTFLOW','amount_vnd':amount,'memo':'Sửa xe một lần',
        'one_off':one_off,'request_id':key,**extra})


def treatment(client, base, tx_id, one_off=True, **extra):
    return client.post(base+'/cashflow/transactions/'+tx_id+'/treatment',json={'one_off':one_off,'confirm':True,**extra})


def counts(db):
    return tuple(db.scalar(select(func.count()).select_from(model)) for model in (Transaction,LedgerEntry))


def test_historical_one_off_is_subtracted_once_and_not_averaged(api_client,db):
    base=prepare_history(api_client)
    before=state(api_client,base); before_counts=counts(db)
    tx=expense(api_client,base,protected_goal_ids=['japan']).raise_for_status().json()
    cash=tx['updated_cashflow']
    assert (cash['expense_fixed_vnd'],cash['expense_var_avg_vnd'])==(9_000_000,7_000_000)
    assert (cash['safe_surplus_vnd'],cash['regular_safe_surplus_vnd'],cash['one_off_expense_vnd'])==(7_000_000,10_000_000,3_000_000)
    assert tx['new_wallet_balance_vnd']==before['wallet_balance_vnd']-3_000_000
    assert state(api_client,base)['active_plan']==before['active_plan']
    assert counts(db)==(before_counts[0]+1,before_counts[1]+2)
    for _ in range(3):
        assert api_client.post(base+'/cashflow/refresh').raise_for_status().json()==cash
    assert counts(db)==(before_counts[0]+1,before_counts[1]+2)
    assert next(row for row in cash['expense_transactions'] if row['tx_id']==tx['transaction_id'])['one_off']


def test_retry_of_same_request_never_duplicates_expense_or_audit(api_client,db):
    base=prepare_history(api_client,'history-retry')
    first=expense(api_client,base).raise_for_status().json(); snapshot=counts(db)
    second=expense(api_client,base).raise_for_status().json()
    assert (second['transaction_id'],second['new_wallet_balance_vnd'],second['updated_cashflow'])==(first['transaction_id'],first['new_wallet_balance_vnd'],first['updated_cashflow'])
    assert counts(db)==snapshot
    assert db.scalar(select(func.count()).select_from(AuditEvent).where(AuditEvent.demo_session_id=='history-retry',AuditEvent.event_type=='TRANSACTION_SIMULATED'))==1


@pytest.mark.parametrize('change',[{'amount_vnd':4_000_000},{'one_off':False},{'memo':'Khác'},{'direction':'INFLOW','one_off':False}])
def test_reused_request_id_cannot_change_transaction(api_client,db,change):
    base=prepare_history(api_client,'history-conflict')
    expense(api_client,base).raise_for_status(); snapshot=counts(db); wallet=state(api_client,base)['wallet_balance_vnd']
    payload={'direction':'OUTFLOW','amount_vnd':3_000_000,'memo':'Sửa xe một lần','one_off':True,'request_id':'expense-1',**change}
    assert api_client.post(base+'/sandbox/transactions/simulate',json=payload).status_code==422
    assert counts(db)==snapshot and state(api_client,base)['wallet_balance_vnd']==wallet


def test_distinct_transactions_with_same_amount_and_memo_both_count(api_client):
    base=prepare_history(api_client,'history-distinct')
    first=expense(api_client,base,key='a').raise_for_status().json()
    second=expense(api_client,base,key='b').raise_for_status().json()
    assert first['transaction_id']!=second['transaction_id']
    assert second['updated_cashflow']['one_off_expense_vnd']==6_000_000
    assert second['updated_cashflow']['safe_surplus_vnd']==4_000_000
    assert second['updated_cashflow']['regular_safe_surplus_vnd']==10_000_000


def test_classifying_existing_expense_does_not_book_or_debit_again(api_client,db):
    base=prepare_history(api_client,'history-classify')
    booked=expense(api_client,base,one_off=False).raise_for_status().json()
    assert booked['updated_cashflow']['expense_var_avg_vnd']==8_000_000
    assert booked['updated_cashflow']['safe_surplus_vnd']==9_000_000
    snapshot=counts(db)
    changed=treatment(api_client,base,booked['transaction_id'],protected_goal_ids=['japan']).raise_for_status().json()
    assert counts(db)==snapshot and changed['new_wallet_balance_vnd']==booked['new_wallet_balance_vnd']
    assert changed['updated_cashflow']['expense_var_avg_vnd']==7_000_000
    assert changed['updated_cashflow']['safe_surplus_vnd']==7_000_000
    assert changed['plan_review']['protected_goal_ids']==['japan']
    repeated=treatment(api_client,base,booked['transaction_id']).raise_for_status().json()
    assert repeated['updated_cashflow']==changed['updated_cashflow'] and counts(db)==snapshot
    assert db.scalar(select(func.count()).select_from(AuditEvent).where(AuditEvent.demo_session_id=='history-classify',AuditEvent.event_type=='EXPENSE_TREATMENT_CONFIRMED'))==1


def test_reversing_classification_restores_average_and_expires_review(api_client,db):
    base=prepare_history(api_client,'history-reverse')
    tx=expense(api_client,base).raise_for_status().json(); old=tx['plan_review']; snapshot=counts(db)
    reverted=treatment(api_client,base,tx['transaction_id'],False).raise_for_status().json()
    cash=reverted['updated_cashflow']
    assert (cash['expense_var_avg_vnd'],cash['safe_surplus_vnd'],cash['one_off_expense_vnd'])==(8_000_000,9_000_000,0)
    assert counts(db)==snapshot
    assert confirm(api_client,base,old,'KEEP').status_code==409


def test_classification_is_per_transaction_not_a_rule_for_matching_memos(api_client):
    base=prepare_history(api_client,'history-no-rule')
    expense(api_client,base,key='one',one_off=True).raise_for_status()
    second=expense(api_client,base,key='two',one_off=False).raise_for_status().json()
    cash=second['updated_cashflow']
    assert cash['one_off_expense_vnd']==3_000_000
    assert cash['expense_var_avg_vnd']==8_000_000
    assert cash['safe_surplus_vnd']==6_000_000


def test_past_one_off_removed_from_average_but_not_charged_this_month(db):
    today=date(2026,11,26); service=CashflowService(db,today=today)
    rows=history()+[CashflowTransactionOverride(date=date(2026,10,15),direction='OUTFLOW',amount_vnd=3_000_000,memo='Sửa xe')]
    before=service.configure('past',CashflowAnalyzeRequest(consent_granted=True,override_transactions=rows))
    row=next(row for row in before.expense_transactions if row.memo=='Sửa xe')
    after=service.set_expense_treatment('past',row.tx_id,one_off=True,confirm=True)
    assert after.expense_var_avg_vnd==2_000_000
    assert after.safe_surplus_vnd==after.regular_safe_surplus_vnd==5_000_000
    assert after.one_off_expense_vnd==0


def test_only_one_off_in_new_month_does_not_dilute_income_or_expense_denominator(db):
    rows=[row for row in history() if row.date.month in (9,10)]
    rows.append(CashflowTransactionOverride(date=date(2026,11,1),direction='OUTFLOW',amount_vnd=3_000_000,memo='Sửa xe',one_off=True))
    request=CashflowAnalyzeRequest(consent_granted=True,override_transactions=rows)
    service=CashflowService(db,today=date(2026,11,1))
    before=service.configure('new-month',request); snapshot=counts(db)
    assert (before.income_stable_vnd,before.expense_fixed_vnd,before.expense_var_avg_vnd)==(10_000_000,3_000_000,2_000_000)
    assert (before.safe_surplus_vnd,before.regular_safe_surplus_vnd,before.one_off_expense_vnd)==(2_000_000,5_000_000,3_000_000)
    assert service.configure('new-month',request)==before and counts(db)==snapshot


@pytest.mark.parametrize('kind',['foreign','inflow','internal','unknown','old-batch'])
def test_cannot_classify_foreign_internal_inflow_or_inactive_history(api_client,db,kind):
    base=prepare_history(api_client,'history-boundary')
    cash=api_client.post(base+'/cashflow/refresh').raise_for_status().json()
    if kind=='foreign':
        other=prepare_history(api_client,'foreign-history')
        tx_id=expense(api_client,other).raise_for_status().json()['transaction_id']
    elif kind=='inflow':
        tx_id=api_client.post(base+'/sandbox/transactions/simulate',json={'direction':'INFLOW','amount_vnd':1_000_000}).raise_for_status().json()['transaction_id']
    elif kind=='internal':
        tx_id=db.scalar(select(Transaction.id).where(Transaction.demo_session_id=='history-boundary',Transaction.memo.contains('Quỹ')))
        if tx_id is None:
            # Seed's reserve transfer is the only one absent from all expense IDs
            ids={row['tx_id'] for row in cash['expense_transactions']}
            from app.models import CashflowTransactionMeta
            tx_id=db.scalar(select(CashflowTransactionMeta.transaction_id).where(CashflowTransactionMeta.demo_session_id=='history-boundary',CashflowTransactionMeta.category=='INTERNAL_TRANSFER'))
    elif kind=='old-batch':
        tx_id=cash['expense_transactions'][0]['tx_id']
        api_client.post(base+'/cashflow/analyze',json={'consent_granted':True,'override_transactions':[
            {'date':'2026-11-01','direction':'INFLOW','amount_vnd':10_000_000,'memo':'luong'}]}).raise_for_status()
    else: tx_id='does-not-exist'
    assert tx_id
    snapshot=counts(db); before=get_planning_config(db,'history-boundary')
    assert treatment(api_client,base,tx_id).status_code==422
    assert counts(db)==snapshot
    assert get_planning_config(db,'history-boundary')==before


def test_explicit_confirmation_and_history_consent_required(api_client,db):
    base=prepare_history(api_client,'history-consent')
    tx=expense(api_client,base,one_off=False).raise_for_status().json(); snapshot=counts(db)
    assert treatment(api_client,base,tx['transaction_id'],confirm=False).status_code==422
    api_client.delete(base+'/cashflow/consent').raise_for_status()
    assert treatment(api_client,base,tx['transaction_id']).status_code==422
    assert counts(db)==snapshot


def test_manual_source_cannot_reclassify_hidden_history(api_client):
    base=prepare_history(api_client,'history-manual')
    tx=expense(api_client,base).raise_for_status().json()
    api_client.post(base+'/cashflow/analyze',json={'manual_cashflow':{'income_stable_vnd':26_000_000,'expense_fixed_vnd':9_000_000,'expense_var_avg_vnd':7_000_000}}).raise_for_status()
    assert treatment(api_client,base,tx['transaction_id']).status_code==422


def test_chat_hypothetical_is_additional_and_does_not_write_ledger(api_client,db):
    base=prepare_history(api_client,'history-hypo')
    expense(api_client,base).raise_for_status(); snapshot=counts(db)
    result=CashflowService(db).analyze('history-hypo',shock_amount_vnd=2_000_000)
    assert result.one_off_expense_vnd==3_000_000
    assert result.safe_surplus_vnd==5_000_000 and result.regular_safe_surplus_vnd==10_000_000
    assert counts(db)==snapshot


def test_full_history_flow_paid_plan_one_off_review_protect_confirm_and_retry(api_client):
    base=prepare_history(api_client,'history-demo',budget=8_000_000)
    initial=post_review(api_client,base); assert len(initial['options'])==3
    saved=confirm(api_client,base,initial,'RESTORE_BUDGET').raise_for_status().json(); pid=saved['plan_id']
    draft=api_client.post(base+'/plan/'+pid+'/execution-draft',json={}).raise_for_status().json()
    receipt=api_client.post(base+'/plan/'+pid+'/execute',json={'draft_id':draft['draft_id'],'confirm':True}).raise_for_status().json()
    tx=expense(api_client,base,protected_goal_ids=['japan']).raise_for_status().json()
    review=tx['plan_review']; keep=next(o for o in review['options'] if o['option_id']=='KEEP')
    assert review['protection_satisfied'] and keep['available']
    assert keep['simulation']['planned_monthly_vnd']==0
    schedule=keep['simulation']['funding_schedule']
    assert schedule['subsequent_budget_vnd']==9_400_000
    assert schedule['subsequent_planned_vnd']<=9_400_000
    assert all(row['expected_at_deadline_vnd']>=row['target_vnd'] for row in schedule['goals'])
    confirm(api_client,base,review,'KEEP').raise_for_status()
    after=state(api_client,base)
    assert [(g['target_amount_vnd'],g['horizon_months']) for g in after['active_plan']['goals']]==[(50_000_000,13),(400_000_000,60)]
    assert after['wallet_balance_vnd']==receipt['new_wallet_balance_vnd']-3_000_000
    replay=expense(api_client,base,protected_goal_ids=['japan']).raise_for_status().json()
    assert replay['transaction_id']==tx['transaction_id'] and replay['new_wallet_balance_vnd']==after['wallet_balance_vnd']
    assert replay['updated_cashflow']['one_off_expense_vnd']==3_000_000


def test_next_month_one_off_stays_out_of_average_without_current_deduction(api_client,db,monkeypatch):
    from app.services import cashflow_service,plan_review_service
    from app.services.sandbox_adapter import planning_date,month_start
    base=prepare_history(api_client,'history-next-month')
    expense(api_client,base,protected_goal_ids=['japan']).raise_for_status()
    next_month=month_start(planning_date(),1)
    monkeypatch.setattr(cashflow_service,'planning_date',lambda:next_month)
    monkeypatch.setattr(plan_review_service,'planning_date',lambda:next_month)
    cash=api_client.post(base+'/cashflow/refresh').raise_for_status().json()
    assert cash['one_off_expense_vnd']==0 and cash['safe_surplus_vnd']==10_000_000
    assert cash['expense_var_avg_vnd']==7_000_000
    review=post_review(api_client,base)
    assert review['protection_satisfied']
    japan=next(row for row in review['options'][0]['changes'] if row['goal_id']=='japan')
    assert japan['target_after_vnd']==50_000_000 and japan['horizon_after_months']==12


def test_manual_retry_does_not_double_count_existing_manual_shock(api_client):
    base=prepare(api_client,'manual-idempotent',budget=10_000_000)
    first=expense(api_client,base).raise_for_status().json()
    second=expense(api_client,base).raise_for_status().json()
    assert second['transaction_id']==first['transaction_id']
    assert second['updated_cashflow']['safe_surplus_vnd']==7_000_000
    assert second['updated_cashflow']['one_off_expense_vnd']==3_000_000


@pytest.mark.parametrize('payload',[{'direction':'INFLOW','one_off':True},{'direction':'OUTFLOW','one_off':'true'}])
def test_invalid_one_off_input_is_rejected_before_booking(api_client,db,payload):
    base=prepare_history(api_client,'history-invalid')
    snapshot=counts(db)
    assert api_client.post(base+'/sandbox/transactions/simulate',json={'amount_vnd':3_000_000,**payload}).status_code==422
    assert counts(db)==snapshot


def test_import_without_new_flags_keeps_prechange_digest(db):
    import hashlib,json
    rows=history()
    legacy=[row.model_dump(mode='json',exclude={'one_off','request_id'}) for row in rows]
    expected='IMPORT:'+hashlib.sha256(json.dumps(legacy,sort_keys=True).encode()).hexdigest()
    CashflowService(db,today=date(2026,11,26)).configure('legacy-import',CashflowAnalyzeRequest(consent_granted=True,override_transactions=rows))
    assert get_planning_config(db,'legacy-import')['import_batch']==expected


def test_invalid_protected_id_does_not_change_expense_classification(api_client,db):
    base=prepare_history(api_client,'history-bad-protect')
    tx=expense(api_client,base,one_off=False).raise_for_status().json()
    before=get_planning_config(db,'history-bad-protect'); snapshot=counts(db)
    assert treatment(api_client,base,tx['transaction_id'],protected_goal_ids=['foreign-goal']).status_code==422
    assert get_planning_config(db,'history-bad-protect')==before and counts(db)==snapshot


def test_known_fixed_expense_can_be_confirmed_one_off_without_affecting_other_rows(db):
    service=CashflowService(db,today=date(2026,11,26))
    rows=history()+[CashflowTransactionOverride(date=date(2026,11,15),direction='OUTFLOW',amount_vnd=3_000_000,memo='tien nha phat sinh')]
    cash=service.configure('known-expense',CashflowAnalyzeRequest(consent_granted=True,override_transactions=rows))
    row=next(row for row in cash.expense_transactions if row.memo=='tien nha phat sinh')
    assert row.category=='EXPENSE_FIXED'
    after=service.set_expense_treatment('known-expense',row.tx_id,one_off=True,confirm=True)
    assert (after.expense_fixed_vnd,after.expense_var_avg_vnd)==(3_000_000,2_000_000)
    assert after.safe_surplus_vnd==2_000_000 and after.regular_safe_surplus_vnd==5_000_000


def test_saved_plan_keeps_transaction_proof_separate_from_hypothetical_expense(api_client,db):
    from app.services.plan_review_service import PlanReviewService
    base=prepare_history(api_client,'history-proof')
    tx=expense(api_client,base).raise_for_status().json()
    review=tx['plan_review']; choice=next(o for o in review['options'] if o['available'])
    context=choice['simulation']['calculation_context']
    assert context['source_kind']=='HISTORY'
    assert context['one_off_transaction_ids']==[tx['transaction_id']]
    assert context['one_off_expense_vnd']==3_000_000 and context['hypothetical_expense_vnd']==0
    saved=confirm(api_client,base,review,choice['option_id']).raise_for_status().json()
    assert saved['calculation_context']==context
    preview=PlanReviewService(db).review('history-proof',['japan'],shock_amount_vnd=2_000_000,persist=False)
    assert not preview.can_confirm
    candidate=next(option for option in preview.options if option.simulation)
    context=candidate.simulation.calculation_context
    assert context.one_off_expense_vnd==3_000_000 and context.hypothetical_expense_vnd==2_000_000
    assert context.one_off_transaction_ids==[tx['transaction_id']]


@pytest.mark.parametrize('unclassified_expense',[False,True])
def test_paid_installment_is_not_proposed_again_even_before_one_off_classification(api_client,unclassified_expense):
    base=prepare_history(api_client,'history-paid-guard',budget=8_000_000)
    first=post_review(api_client,base)
    saved=confirm(api_client,base,first,'RESTORE_BUDGET').raise_for_status().json(); pid=saved['plan_id']
    draft=api_client.post(base+'/plan/'+pid+'/execution-draft',json={}).raise_for_status().json()
    api_client.post(base+'/plan/'+pid+'/execute',json={'draft_id':draft['draft_id'],'confirm':True}).raise_for_status()
    if unclassified_expense:
        expense(api_client,base,one_off=False).raise_for_status()
    review=post_review(api_client,base)
    assert any(option['available'] for option in review['options'])
    for option in review['options']:
        if option['available']:
            assert option['simulation']['planned_monthly_vnd']==0
            assert option['simulation']['funding_schedule']
