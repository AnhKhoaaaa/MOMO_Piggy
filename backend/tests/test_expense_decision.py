from datetime import date

import pytest

from app.schemas.planner import CashflowSchedule, CashflowScheduleItem
from app.services.expense_decision import ExpenseTerms, expense_funding

from app.services.errors import DomainValidationError
from app.services.expense_recovery import Commitment, compare_budgets

M = 1_000_000
NOW = date(2026, 12, 2)
DUE = date(2026, 12, 4)


def item(kind, day, amount, settled=False):
    return CashflowScheduleItem(id=f"{kind}-{day}", name=kind, kind=kind, amount_vnd=amount,
                                due_date=date(2026, 12, day), settled=settled)


def evaluate(*items, wallet=4*M, reserve=2*M, **changes):
    fields = dict(amount_vnd=3*M, due_date=DUE, calendar_reviewed=True, allow_reserve=True)
    return expense_funding(ExpenseTerms(**(fields | changes)), NOW, wallet, reserve,
                           CashflowSchedule(month=NOW.replace(day=1), items=list(items)))


@pytest.mark.parametrize("payday,draw", [(3,0), (4,0), (8,M)])
def test_funding_payday_order(payday, draw):
    r = evaluate(item("PAYDAY", payday, M), item("BILL", 5, 2*M))
    assert (r.status, r.from_reserve_vnd, r.from_wallet_vnd) == ("FEASIBLE", draw, 3*M-draw)
    assert r.reserve_after_vnd == 2*M-draw


def test_funding_settled_bill_and_overdue_bill():
    r = evaluate(item("BILL", 1, M), item("BILL", 7, 4*M, True))
    assert r.status == "FEASIBLE" and r.from_reserve_vnd == 0
    assert [b.amount_vnd for b in r.bills] == [M]


@pytest.mark.parametrize("changes", [
    {"due_date": date(2027,1,1)}, {"due_date": date(2026,12,1)}
])
def test_funding_incomplete_calendar(changes):
    assert evaluate(**changes).status == "NEEDS_INPUT"


def test_funding_uncertain_income_and_existing_deficit():
    old_payday = evaluate(item("PAYDAY", 1, 8*M))
    assert old_payday.status == "FEASIBLE"
    assert old_payday.wallet_capacity_vnd == 4*M
    assert evaluate(item("BILL", 5, M, None)).status == "NEEDS_INPUT"
    r = evaluate(item("BILL", 2, 5*M), item("PAYDAY",3,6*M))
    assert r.baseline_shortfall_vnd == M and r.status == "SHORTFALL"


@pytest.mark.parametrize("rent_day, wallet_part, reserve_part, missing", [
    (4, 13_500_000, 8*M, 2_500_000),
    (8, 20*M, 4*M, 0),
])
def test_emergency_uses_only_opening_wallet_and_preserves_bills_by_date(rent_day, wallet_part, reserve_part, missing):
    income = item("PAYDAY", 6, 12*M)
    rent = item("BILL", rent_day, 6_500_000)
    utilities = item("BILL", 10, M)
    r = evaluate(income, rent, utilities, due_date=NOW, wallet=20*M, reserve=8*M,
                 amount_vnd=24*M, calendar_reviewed=False)
    assert (r.from_wallet_vnd, r.from_reserve_vnd, r.missing_vnd) == (wallet_part, reserve_part, missing)
    assert r.status == ("SHORTFALL" if missing else "FEASIBLE")
    assert {event.id: event.status for event in r.schedule_events} == {
        income.id: "EXPECTED", rent.id: "EXPECTED", utilities.id: "EXPECTED",
    }

def test_funding_same_day_income_cannot_cover_earlier_payment():
    r = evaluate(item("PAYDAY", 4, 3*M), wallet=M)
    assert r.from_reserve_vnd == 2*M and r.wallet_after_payment_vnd == 0


@pytest.mark.parametrize("allow, floor, draw, missing", [
    (False, 0, 0, M), (True, 0, M, 0), (True, 1_500_000, 500_000, 500_000),
    (True, 2*M, 0, M),
])
def test_protection_explicit_reserve_choice(allow, floor, draw, missing):
    r = evaluate(item("BILL", 5, 2*M), allow_reserve=allow, reserve_floor_vnd=floor)
    assert (r.from_reserve_vnd, r.missing_vnd) == (draw, missing)
    assert [b.id for b in r.bills] == ["BILL-5"]
    assert r.status == ("SHORTFALL" if missing else "FEASIBLE")


def test_protection_distinct_bills_and_extra_cash_floor():
    r = evaluate(item("BILL", 5, M), item("BILL", 9, M), wallet_floor_vnd=500_000)
    assert len(r.bills) == 2
    assert r.wallet_capacity_vnd == 1_500_000 and r.from_reserve_vnd == 1_500_000


def test_protection_revision_has_no_sticky_permission():
    bill = item("BILL",5,2*M)
    statuses = [evaluate(bill, allow_reserve=permission).status for permission in (False,True,False)]
    assert statuses == ["SHORTFALL","FEASIBLE","SHORTFALL"]




def commitment(gid, left, monthly):
    return Commitment(goal_id=gid, title=gid, remaining_vnd=left, monthly_vnd=monthly)


def compare(draw=M, budget=500_000, goals=None, reserve=None, donor="trip"):
    terms = ExpenseTerms(amount_vnd=3*M, due_date=DUE, flexible_goal_id=donor)
    return compare_budgets(terms, draw, budget,
                           goals if goals is not None else [commitment("trip", 3*M, 500_000)], reserve)


def test_shared_trip_and_refill_cannot_both_use_500k():
    r = compare()
    assert (r.keep.goals[0].contributed_vnd, r.keep.outstanding_vnd) == (M, M)
    assert (r.refill_first.goals[0].contributed_vnd, r.refill_first.outstanding_vnd) == (0, 0)
    assert (r.keep.goals[0].completion_period, r.refill_first.goals[0].completion_period) == (6,8)


def test_shared_only_explicit_donor_changes_and_final_payment_capped():
    r = compare(draw=750_000, budget=M, goals=[commitment("school", 2*M, 500_000), commitment("trip", 2*M, 500_000)])
    assert r.keep.goals[0] == r.refill_first.goals[0]
    assert r.refill_first.goals[1].contributed_vnd == 250_000
    assert r.refill_first.refill_vnd == 750_000


def test_shared_regular_reserve_counts_once():
    r = compare(budget=M, reserve=commitment("reserve", M, 500_000))
    assert r.keep.refill_vnd == M and r.keep.goals[0].contributed_vnd == M
    assert r.keep.refill_completion_period == 2


def test_shared_completed_goal_releases_room_only_next_period():
    r = compare(goals=[commitment("trip",250_000,500_000)])
    assert r.keep.goals[0].contributed_vnd == 250_000
    assert r.keep.refill_vnd == 750_000 and r.keep.outstanding_vnd == 250_000


def test_shared_insufficient_budget_and_unknown_goal():
    r = compare(budget=100_000)
    assert r.commitment_gap_vnd == 400_000 and r.keep is None
    with pytest.raises(DomainValidationError):
        compare(donor="someone-elses-goal")


def test_shared_no_room_no_invented_completion():
    r = compare(budget=0, goals=[], donor=None)
    assert r.keep.refill_completion_period is None and r.keep.outstanding_vnd == M
