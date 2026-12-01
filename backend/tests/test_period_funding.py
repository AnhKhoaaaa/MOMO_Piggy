"""Period funding: independent arithmetic, bounded spending, approval and rollover."""
from datetime import date
from decimal import Decimal

import pytest
from pydantic import ValidationError

from app.schemas.planner import SimulationResult
from app.services.policy_loader import PlannerPolicy, load_policy
from app.services.portfolio_solver import PortfolioSolver
from test_planner_solver import cashflow, goal
from test_goal_demo_flow import prepare, post_review, confirm, state


def zero_solver():
    data = load_policy().model_dump()
    for product in data['products'].values():
        product['annual_return'] = 0
    return PortfolioSolver(PlannerPolicy.model_validate(data))


def test_one_off_does_not_become_permanent_reduced_income():
    solver = zero_solver()
    result, amounts = solver.solve_period_schedule(cashflow(500_000), [goal(12_000_000, 12)], 1,
        current_budget_vnd=500_000, subsequent_budget_vnd=1_100_000, protected_goal_ids={'g'})
    schedule = result.funding_schedule
    assert result.feasibility.status == 'FEASIBLE'
    assert amounts == {'g': 500_000}
    assert schedule.goals[0].subsequent_monthly_vnd == 1_050_000
    assert schedule.goals[0].expected_at_deadline_vnd == 12_050_000
    # Independent zero-interest calendar sum: one payment now, eleven later.
    assert result.projection_series[-1].principal_vnd == 500_000 + 11 * 1_050_000
    assert result.projection_series[-1].expected_vnd == 12_050_000


def test_future_payments_must_fit_verified_future_budget():
    result, _ = zero_solver().solve_period_schedule(cashflow(500_000), [goal(12_000_000, 12)], 1,
        current_budget_vnd=500_000, subsequent_budget_vnd=1_000_000, protected_goal_ids={'g'})
    assert result.feasibility.status == 'OVER_BUDGET'
    assert result.feasibility.gap_vnd == 50_000


def test_deadline_this_month_cannot_be_repaired_with_future_income():
    result, _ = zero_solver().solve_period_schedule(cashflow(500_000), [goal(1_000_000, 1)], 1,
        current_budget_vnd=500_000, subsequent_budget_vnd=100_000_000, protected_goal_ids={'g'})
    assert result.feasibility.status == 'OVER_BUDGET'
    assert result.funding_schedule.goals[0].expected_at_deadline_vnd == 500_000


@pytest.mark.parametrize('months', [1, 11, 12, 35, 36, 60, 61, 1200])
@pytest.mark.parametrize('risk', [1, 2, 3, 4, 5])
def test_period_boundaries_exact_sums_and_deadline_proof(months, risk):
    solver = PortfolioSolver()
    result, _ = solver.solve_period_schedule(cashflow(1_000_000), [goal(2_000_000, months)], risk,
        current_budget_vnd=1_000_000, subsequent_budget_vnd=2_000_000)
    row = result.funding_schedule.goals[0]
    assert result.planned_monthly_vnd <= 1_000_000
    assert result.planned_monthly_vnd == sum(p.monthly_vnd for p in result.allocations_by_product)
    assert result.projection_series[-1].principal_vnd == row.current_vnd + (months - 1) * row.subsequent_monthly_vnd
    # Independently grow each month's balance using the products actually selected.
    weights = solver._goal_weights(goal(2_000_000, months), risk, False)
    first = solver._split(row.current_vnd, weights)
    later = solver._split(row.subsequent_monthly_vnd, weights)
    first_rate = solver._rate(first or weights)
    later_rate = solver._rate(later or weights)
    first_balance, later_balance = Decimal(row.current_vnd), Decimal(0)
    for _ in range(months - 1):
        first_balance *= 1 + first_rate / 12
        later_balance = later_balance * (1 + later_rate / 12) + row.subsequent_monthly_vnd
    balance = first_balance + later_balance
    assert abs(int(balance) - row.expected_at_deadline_vnd) <= 1
    if result.feasibility.status == 'FEASIBLE':
        assert row.expected_at_deadline_vnd >= row.target_vnd
        assert row.subsequent_monthly_vnd <= 2_000_000
    assert first_rate >= 0


def test_real_flow_keeps_both_deadlines_after_paid_installment_and_one_off(api_client):
    base = prepare(api_client, 'period-paid', budget=10_000_000)
    plan = state(api_client, base)['active_plan']
    draft = api_client.post(base+'/plan/'+plan['plan_id']+'/execution-draft',json={}).raise_for_status().json()
    api_client.post(base+'/plan/'+plan['plan_id']+'/execute',json={'draft_id':draft['draft_id'],'confirm':True}).raise_for_status()
    tx = api_client.post(base+'/sandbox/transactions/simulate',json={'direction':'OUTFLOW','amount_vnd':3_000_000,'protected_goal_ids':['japan']}).raise_for_status().json()
    review = tx['plan_review']
    keep = next(o for o in review['options'] if o['option_id']=='KEEP')
    assert keep['available'] and review['protection_satisfied']
    schedule = keep['simulation']['funding_schedule']
    assert keep['simulation']['planned_monthly_vnd'] == 0  # already paid this month
    assert schedule['subsequent_budget_vnd'] == 10_000_000
    assert schedule['subsequent_planned_vnd'] <= 10_000_000
    assert [(g['horizon_before_months'], g['horizon_after_months']) for g in keep['changes']] == [(13,13),(60,60)]
    wallet = state(api_client,base)['wallet_balance_vnd']
    saved = confirm(api_client,base,review,'KEEP').raise_for_status().json()
    assert state(api_client,base)['wallet_balance_vnd'] == wallet
    assert api_client.post(base+'/plan/'+saved['plan_id']+'/execution-draft',json={}).status_code == 422
    repeated = post_review(api_client,base)
    assert repeated['options'][0]['simulation']['funding_schedule'] == schedule


def test_unpaid_period_schedule_executes_only_current_installment_once(api_client):
    base = prepare(api_client, 'period-unpaid', budget=10_000_000)
    tx = api_client.post(base+'/sandbox/transactions/simulate',json={'direction':'OUTFLOW','amount_vnd':3_000_000,'protected_goal_ids':['japan']}).raise_for_status().json()
    review = tx['plan_review']; keep = next(o for o in review['options'] if o['available'])
    assert keep['simulation']['planned_monthly_vnd'] <= 7_000_000
    saved = confirm(api_client,base,review,keep['option_id']).raise_for_status().json()
    pid = saved['plan_id']; wallet = state(api_client,base)['wallet_balance_vnd']
    draft = api_client.post(base+'/plan/'+pid+'/execution-draft',json={}).raise_for_status().json()
    assert draft['total_vnd'] == saved['planned_monthly_vnd']
    receipt = api_client.post(base+'/plan/'+pid+'/execute',json={'draft_id':draft['draft_id'],'confirm':True}).raise_for_status().json()
    assert receipt['new_wallet_balance_vnd'] == wallet - draft['total_vnd']
    assert api_client.post(base+'/plan/'+pid+'/execute',json={'draft_id':draft['draft_id'],'confirm':True}).raise_for_status().json() == receipt


def test_old_month_schedule_cannot_execute_without_new_review(api_client,monkeypatch):
    from app.services import execution_service
    base = prepare(api_client, 'period-rollover', budget=10_000_000)
    api_client.post(base+'/sandbox/transactions/simulate',json={'direction':'OUTFLOW','amount_vnd':3_000_000}).raise_for_status()
    review = post_review(api_client,base); choice = next(o for o in review['options'] if o['available'])
    saved = confirm(api_client,base,review,choice['option_id']).raise_for_status().json()
    month = date.fromisoformat(saved['funding_schedule']['current_month'])
    next_month = date(month.year + (month.month==12), month.month%12+1, 1)
    monkeypatch.setattr(execution_service,'planning_date',lambda: next_month)
    assert api_client.post(base+'/plan/'+saved['plan_id']+'/execution-draft',json={}).status_code == 409


def test_schema_rejects_fictitious_feasible_future():
    result, _ = zero_solver().solve_period_schedule(cashflow(500_000), [goal(12_000_000,12)], 1,
        current_budget_vnd=500_000, subsequent_budget_vnd=1_100_000)
    data = result.model_dump(); data['funding_schedule']['subsequent_budget_vnd'] = 1
    with pytest.raises(ValidationError,match='future capacity'):
        SimulationResult.model_validate(data)


def test_repeated_one_offs_reduce_only_current_month_without_eroding_future_cap(api_client):
    base = prepare(api_client, 'period-two-shocks', budget=10_000_000)
    for amount in [3_000_000, 1_000_000]:
        api_client.post(base+'/sandbox/transactions/simulate',json={'direction':'OUTFLOW','amount_vnd':amount}).raise_for_status()
        review = post_review(api_client,base)
        choice = next(o for o in review['options'] if o['available'])
        confirm(api_client,base,review,choice['option_id']).raise_for_status()
    result = state(api_client,base)['active_plan']['simulation']
    assert result['safe_surplus_vnd'] == 6_000_000
    assert result['planned_monthly_vnd'] <= 6_000_000
    assert result['funding_schedule']['subsequent_budget_vnd'] == 10_000_000


def test_next_month_restores_regular_budget_and_keeps_original_deadlines(api_client,monkeypatch):
    from app.services import cashflow_service, plan_review_service
    base = prepare(api_client, 'period-next-month', budget=10_000_000)
    api_client.post(base+'/sandbox/transactions/simulate',json={'direction':'OUTFLOW','amount_vnd':3_000_000}).raise_for_status()
    review = post_review(api_client,base)
    choice = next(o for o in review['options'] if o['available'])
    saved = confirm(api_client,base,review,choice['option_id']).raise_for_status().json()
    month = date.fromisoformat(saved['funding_schedule']['current_month'])
    next_month = date(month.year + (month.month==12), month.month%12+1, 1)
    monkeypatch.setattr(cashflow_service,'planning_date',lambda: next_month)
    monkeypatch.setattr(plan_review_service,'planning_date',lambda: next_month)
    review = post_review(api_client,base)
    keep = next(o for o in review['options'] if o['option_id']=='KEEP')
    assert keep['available']
    assert keep['simulation']['safe_surplus_vnd'] == 10_000_000
    assert keep['simulation']['budget_vnd'] == 10_000_000
    assert [(g['target_after_vnd'],g['horizon_after_months']) for g in keep['changes']] == [(50_000_000,12),(400_000_000,59)]


def test_cannot_execute_if_verified_future_income_has_decreased(api_client):
    base = prepare(api_client, 'period-future-stale', budget=10_000_000)
    api_client.post(base+'/sandbox/transactions/simulate',json={'direction':'OUTFLOW','amount_vnd':3_000_000}).raise_for_status()
    review = post_review(api_client,base); choice = next(o for o in review['options'] if o['available'])
    saved = confirm(api_client,base,review,choice['option_id']).raise_for_status().json()
    api_client.post(base+'/cashflow/analyze',json={'consent_granted':True,'manual_cashflow':{
        'income_stable_vnd':24_000_000,'expense_fixed_vnd':9_000_000,'expense_var_avg_vnd':7_000_000}}).raise_for_status()
    assert api_client.post(base+'/plan/'+saved['plan_id']+'/execution-draft',json={}).status_code == 409


def test_can_offer_explicit_future_cap_increase_even_if_old_cap_cannot_protect(api_client):
    base = prepare(api_client, 'period-small-cap', budget=100_000)
    api_client.post(base+'/sandbox/transactions/simulate',json={'direction':'OUTFLOW','amount_vnd':3_000_000}).raise_for_status()
    review = post_review(api_client,base)
    assert not review['protection_satisfied']
    restore = next(o for o in review['options'] if o['option_id']=='RESTORE_BUDGET')
    assert restore['available']
    assert restore['simulation']['funding_schedule']['subsequent_budget_vnd'] <= 10_000_000
    japan = next(g for g in restore['changes'] if g['goal_id']=='japan')
    assert japan['target_after_vnd'] == 50_000_000 and japan['horizon_after_months'] == 13
    confirm(api_client,base,review,'RESTORE_BUDGET').raise_for_status()
