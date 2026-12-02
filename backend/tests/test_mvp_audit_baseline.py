"""Known failures remain explicit strict xfails until root fixes land; never count as passes."""
import json
from pathlib import Path
import pytest
from app.schemas.planner import SimulationResult
from app.services.sandbox_adapter import update_planning_config
from app.services.vi_financial_itn import normalize_vi_financial_text
FIXTURES=Path(__file__).parent/'fixtures'

def test_life_dataset_has_distinct_situations_and_multiturn_cases():
    cases=json.loads((FIXTURES/'mvp_life_audit_v1.json').read_text())
    assert len(cases)==len({c['id'] for c in cases})>=26
    assert len({c['category'] for c in cases})>=10
    assert sum(len(c['turns'])>1 for c in cases)>=6
    assert all(c['user_need'] and c['turns'] for c in cases)

def test_explicit_amount_and_literal_object_normalization():
    assert normalize_vi_financial_text('ba triệu rưỡi')=='3500000 VND'
    assert normalize_vi_financial_text('ba chai nước')=='ba chai nước'

def test_slang_must_not_partially_consume_numeric_tail():
    normalized=normalize_vi_financial_text('3 củ 5')
    assert normalized in ('3 củ 5','3500000 VND')

@pytest.mark.xfail(strict=True,reason='AUD-MIGRATION: new schema rejects old funded principal and schedule fields')
def test_old_saved_plan_remains_readable():
    SimulationResult.model_validate(json.loads((FIXTURES/'legacy_a1a4202_plan.json').read_text()))

@pytest.mark.xfail(strict=True,reason='AUD-MIGRATION: migrate confirmed one-off IDs before using new labels')
def test_old_confirmed_expense_is_not_put_back_in_recurring_average(api_client,db):
    sid='audit-legacy';base='/api/v1/planner/sessions/'+sid
    api_client.post(base+'/cashflow/analyze',json={'persona_id':'tuan_kiet','consent_granted':True}).raise_for_status()
    tx=api_client.post(base+'/sandbox/transactions/simulate',json={'direction':'OUTFLOW','amount_vnd':3_000_000,'memo':'Khoản riêng đã xác nhận','one_off':False}).raise_for_status().json()
    update_planning_config(db,sid,cashflow_one_off={},one_off_transaction_ids=[tx['transaction_id']]);db.commit()
    cash=api_client.post(base+'/cashflow/refresh').raise_for_status().json()
    assert cash['one_off_expense_vnd']==3_000_000
    assert cash['period_budget_vnd']==7_000_000

@pytest.mark.xfail(strict=True,reason='AUD-IDEMPOTENCY: restore a stable identifier for retries of expense writes')
def test_same_request_can_retry_without_second_debit(api_client):
    base='/api/v1/planner/sessions/audit-retry'
    api_client.post(base+'/cashflow/analyze',json={'persona_id':'tuan_kiet','consent_granted':True}).raise_for_status()
    payload={'direction':'OUTFLOW','amount_vnd':100_000,'memo':'Audit retry','one_off':True,'request_id':'same-operation'}
    a=api_client.post(base+'/sandbox/transactions/simulate',json=payload);assert a.status_code==200
    b=api_client.post(base+'/sandbox/transactions/simulate',json=payload);assert b.status_code==200
    assert a.json()['transaction_id']==b.json()['transaction_id']
    assert a.json()['new_wallet_balance_vnd']==b.json()['new_wallet_balance_vnd']
