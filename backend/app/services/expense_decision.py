"""Date-aware expense decisions, independent of the monthly contribution cap."""
from collections import defaultdict
from datetime import date
from typing import Annotated, Literal

from pydantic import Field, StrictBool, StrictInt
from app.schemas.planner import CashflowSchedule, PlannerModel, ScheduleKind, Vnd
from app.services.sandbox_adapter import month_start

InputCash = Annotated[StrictInt, Field(ge=0, le=2**53-1)]


class ExpenseTerms(PlannerModel):
    amount_vnd: Annotated[InputCash, Field(gt=0)]
    due_date: date
    wallet_floor_vnd: InputCash = 0
    reserve_floor_vnd: InputCash = 0
    allow_reserve: StrictBool = False
    calendar_reviewed: StrictBool = False  # Accepted from older clients; postings determine status.
    protected_bill_ids: list[Annotated[str, Field(min_length=1,max_length=128)]] = Field(default_factory=list,max_length=100)
    keep_current_contributions: StrictBool = False
    future_budget_cap_vnd: InputCash | None = None
    flexible_goal_id: str | None = None
    periods: Annotated[StrictInt, Field(ge=1, le=12)] = 2
    plan_adjustment_requested: StrictBool = False
    deferred: StrictBool = False


class DueBill(PlannerModel):
    id: str
    name: str
    amount_vnd: Vnd
    due_date: date


class FundingScheduleEvent(PlannerModel):
    id: str
    name: str
    kind: ScheduleKind
    amount_vnd: Vnd
    due_date: date | None
    recorded_on: date | None
    status: Literal["POSTED", "EXPECTED", "OVERDUE", "UNVERIFIED"]


class ExpenseFunding(PlannerModel):
    status: Literal["FEASIBLE", "SHORTFALL", "NEEDS_INPUT"]
    questions: list[str]
    bills: list[DueBill]
    wallet_capacity_vnd: Vnd
    from_wallet_vnd: Vnd
    from_reserve_vnd: Vnd
    missing_vnd: Vnd
    baseline_shortfall_vnd: Vnd
    reserve_after_vnd: Vnd
    wallet_after_payment_vnd: Vnd | None
    available_after_payment_vnd: Vnd | None = None
    limiting_date: date | None
    schedule_events: list[FundingScheduleEvent] = Field(default_factory=list)
    depends_on_expected_income: bool = False


def expense_funding(terms: ExpenseTerms, today: date, wallet: int, reserve: int,
                    schedule: CashflowSchedule | None) -> ExpenseFunding:
    questions = []
    if terms.due_date < today:
        questions.append("Hạn đã qua. Khoản này đã trả hay cần chi hôm nay?")
    if schedule is None or schedule.month != month_start(today) or month_start(terms.due_date) != month_start(today):
        questions.append("Lịch thu chi chưa phủ đúng kỳ cần trả. Hãy kiểm tra lại hạn và lịch.")
    bills = []
    schedule_events: list[FundingScheduleEvent] = []
    debits: dict[date, int] = defaultdict(int)
    credits: dict[date, int] = defaultdict(int)
    for item in schedule.items if schedule and schedule.month == month_start(today) else []:
        if item.settled is True:
            status = "POSTED"
        elif item.due_date is None or item.settled is None:
            status = "UNVERIFIED"
        elif item.due_date < today:
            status = "OVERDUE"
        else:
            status = "EXPECTED"
        schedule_events.append(FundingScheduleEvent(
            id=item.id, name=item.name, kind=item.kind, amount_vnd=item.amount_vnd,
            due_date=item.due_date, recorded_on=item.settled_on, status=status,
        ))
        if status == "POSTED":
            continue
        if item.due_date is None or item.settled is None:
            if item.kind == "BILL":
                questions.append(f"Bổ sung ngày đến hạn cho «{item.name}» trong lịch thu chi.")
            continue
        if item.kind == "BILL":
            bills.append(DueBill(id=item.id, name=item.name, amount_vnd=item.amount_vnd, due_date=item.due_date))
            debits[max(item.due_date, today)] += item.amount_vnd
        elif item.due_date >= today:
            credits[item.due_date] += item.amount_vnd

    known = {item.id for item in schedule.items if item.kind == "BILL" and item.settled is not None} if schedule else set()
    if set(terms.protected_bill_ids) - known:
        questions.append("Khoản cần giữ chưa khớp hóa đơn đã xác nhận. Hãy chọn lại trong lịch thu chi.")

    # Today's payment can use only the posted wallet. Future scheduled credits
    # are forecasts used to cover later obligations, with bills debited before
    # credits on the same day.
    balance = wallet
    baseline_min = wallet
    capacity = None
    wallet_on_due = wallet
    limiting_date = None
    for day in sorted(set(debits) | set(credits) | {terms.due_date}):
        balance -= debits[day]
        baseline_min = min(baseline_min, balance)
        if day == terms.due_date:
            wallet_on_due = balance
        room = balance - terms.wallet_floor_vnd
        if day >= terms.due_date and (capacity is None or room < capacity):
            capacity, limiting_date = room, day
        balance += credits[day]
    capacity = max(0, capacity or 0)
    prior_gap = max(0, terms.wallet_floor_vnd - baseline_min)
    available_reserve = max(0, reserve - terms.reserve_floor_vnd) if terms.allow_reserve else 0
    wallet_part = min(terms.amount_vnd, capacity)
    reserve_part = min(terms.amount_vnd - wallet_part, available_reserve)
    missing = terms.amount_vnd - wallet_part - reserve_part
    status = "NEEDS_INPUT" if questions else "SHORTFALL" if missing or prior_gap else "FEASIBLE"
    wallet_without_forecast = max(0, wallet - sum(debits.values()) - terms.wallet_floor_vnd)
    wallet_before_payment = wallet if terms.due_date == today else wallet_on_due
    return ExpenseFunding(
        status=status, questions=questions, bills=bills, wallet_capacity_vnd=capacity,
        from_wallet_vnd=wallet_part, from_reserve_vnd=reserve_part, missing_vnd=missing,
        baseline_shortfall_vnd=prior_gap, reserve_after_vnd=reserve-reserve_part,
        wallet_after_payment_vnd=wallet_before_payment-wallet_part if status == "FEASIBLE" else None,
        available_after_payment_vnd=capacity - wallet_part if status == "FEASIBLE" else None,
        limiting_date=limiting_date,
        schedule_events=schedule_events,
        depends_on_expected_income=bool(credits) and wallet_part > wallet_without_forecast,
    )
