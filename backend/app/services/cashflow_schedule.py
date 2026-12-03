"""Current-month cashflow calendar and reconciliation with posted transactions."""

import calendar
import re
from collections import Counter, defaultdict
from datetime import date
from hashlib import sha256

from app.schemas.planner import (
    CashflowCategory,
    CashflowSchedule,
    CashflowScheduleItem,
    ScheduleKind,
    WithdrawalBill,
    WithdrawalCapacity,
)
from app.services.cashflow_taxonomy import normalize, recurring_signature
from app.services.sandbox_adapter import ObservedTransaction, month_start


def _inferred_date(rows: list[ObservedTransaction], month: date) -> date | None:
    dates = [row.date for row in rows]
    if len(dates) < 2:
        return None
    counts = Counter(month_start(day) for day in dates)
    latest, earlier = dates[-1], dates[-2]
    day_close = abs(latest.day - earlier.day) <= 4 or 26 <= abs((latest - earlier).days) <= 35
    if (
        month_start(latest) == month_start(earlier)
        or counts[month_start(earlier)] != 1
        or not day_close
    ):
        return None
    last_day = calendar.monthrange(month.year, month.month)[1]
    return month.replace(day=min(latest.day, last_day))


def _payment_key(kind: ScheduleKind, memo: str, amount_vnd: int) -> tuple[ScheduleKind, str, int]:
    signature = recurring_signature(memo)
    signature = re.sub(r"^(?:(?:ck|tt|chuyen khoan|chuyen tien|thanh toan)\s+)+", "", signature)
    return kind, signature, amount_vnd


def _kind(row: ObservedTransaction) -> ScheduleKind:
    return "PAYDAY" if row.direction == "INFLOW" else "BILL"


def _record_payment(item: CashflowScheduleItem, row: ObservedTransaction) -> CashflowScheduleItem:
    return item.model_copy(update={"settled": True, "settled_on": row.date, "amount_vnd": row.amount_vnd})


def build_schedule(
    today: date,
    config: dict,
    rows: list[ObservedTransaction] | None = None,
    categories: dict[str, CashflowCategory] | None = None,
    *, observed_rows: list[ObservedTransaction] | None = None,
    linked_postings: dict[str, ObservedTransaction] | None = None,
) -> CashflowSchedule:
    month = month_start(today)
    saved = config.get("cashflow_schedule", {})
    decisions = saved.get("items", {}) if saved.get("month") == month.isoformat() else {}
    entries = {
        item_id: CashflowScheduleItem(id=item_id, **(entry | {"settled": False}))
        for item_id, entry in decisions.items()
        if entry is not None
    }
    posted = {
        row.tx_id: row for row in (observed_rows if observed_rows is not None else rows or [])
        if not row.internal and month <= row.date <= today
    }
    categories = categories or {}
    groups = defaultdict(list)
    for row in rows or []:
        if not row.internal and row.date <= today:
            memo_key = recurring_signature(row.memo)
            if not memo_key or categories.get(row.tx_id) == CashflowCategory.UNCATEGORIZED:
                memo_key = row.tx_id
            groups[(row.direction, row.counterparty_number, memo_key)].append(row)

    model_names = config.get("cashflow_model_names", {})
    suggestions = []
    matches: dict[str, ObservedTransaction] = {}
    for key, group in groups.items():
        latest = group[-1]
        category = categories.get(latest.tx_id)
        uncertain = category == CashflowCategory.UNCATEGORIZED or latest.tx_id in model_names
        known = category in {CashflowCategory.INCOME_STABLE, CashflowCategory.EXPENSE_FIXED}
        if not known and not uncertain:
            continue
        if latest.amount_vnd <= 500_000 and category != CashflowCategory.INCOME_STABLE:
            continue
        source = config.get("import_batch", "SEED")
        item_id = sha256(repr((source, key)).encode()).hexdigest()
        current = [posted[row.tx_id] for row in group if row.tx_id in posted]
        payment = current[0] if len(current) == 1 else None
        if item_id in decisions:
            entry = entries.get(item_id)
            if (
                entry and payment and entry.kind == _kind(payment)
                and entry.amount_vnd == payment.amount_vnd
                and (not uncertain or entry.due_date == payment.date)
            ):
                matches[item_id] = payment
            continue
        kind = _kind(latest)
        payday = kind == "PAYDAY"
        name = model_names.get(latest.tx_id) or latest.memo.strip()[:100]
        due_date = _inferred_date(group, month) if known else None
        if payday and not payment and due_date is None:
            continue
        item = CashflowScheduleItem(
            id=item_id,
            kind=kind,
            name=name or ("Khoản thu cần xem lại" if payday else "Khoản chi cần xem lại"),
            amount_vnd=latest.amount_vnd,
            due_date=due_date,
            settled=False if due_date and not uncertain else None,
            last_observed_date=latest.date,
            memo=latest.memo,
            uncertain=uncertain,
        )
        suggestions.append((item, payment, known))

    # Exact identity, amount and direction are required without a linked stream.
    # A posting can settle at most one scheduled entry.
    entry_keys = {
        item_id: _payment_key(item.kind, item.name, item.amount_vnd) for item_id, item in entries.items()
    }
    key_counts = Counter(entry_keys.values())
    used_tx_ids = {row.tx_id for row in matches.values()}
    payments_by_key = defaultdict(list)
    for row in posted.values():
        payments_by_key[_payment_key(_kind(row), row.memo, row.amount_vnd)].append(row)
    for item_id, key in entry_keys.items():
        payments = payments_by_key[key]
        if item_id not in matches and key[1] and key_counts[key] == 1 and len(payments) == 1:
            payment = payments[0]
            if payment.tx_id not in used_tx_ids:
                matches[item_id] = payment
                used_tx_ids.add(payment.tx_id)
    items = [
        _record_payment(item, matches[item_id]) if item_id in matches else item
        for item_id, item in entries.items()
    ]
    needs_review = []
    for item, payment, known in suggestions:
        if payment and payment.tx_id in used_tx_ids:
            continue
        if payment:
            items.append(_record_payment(item, payment))
        else:
            (items if known else needs_review).append(item)
    items.extend(sorted(needs_review, key=lambda item: (-item.amount_vnd, item.id))[:3])
    explicit = linked_postings or {}
    return CashflowSchedule(month=month, as_of=today, items=[
        _record_payment(item, explicit[item.id]) if item.id in explicit else item for item in items
    ])


def carry_unpaid_bills(schedule: CashflowSchedule | None, current_month: date) -> dict:
    if schedule is None or schedule.month != current_month:
        return {}
    return {
        item.id if item.id.startswith("overdue-") else (
            "overdue-" + sha256(f"{item.id}:{item.due_date.isoformat()}".encode()).hexdigest()
        ): {
            "kind": "BILL", "name": item.name, "amount_vnd": item.amount_vnd,
            "due_date": item.due_date.isoformat(),
        }
        for item in schedule.items
        if item.kind == "BILL" and item.settled is False and item.due_date is not None
    }


def withdrawal_capacity(
    schedule: CashflowSchedule | None, *,
    today: date, wallet_vnd: int, remaining_monthly_vnd: int,
) -> WithdrawalCapacity:
    confirmed = [
        item for item in (schedule.items if schedule and schedule.month == month_start(today) else [])
        if item.settled is not None and item.due_date is not None
    ]
    bills_by_day: dict[date, list[WithdrawalBill]] = defaultdict(list)
    income_by_day: dict[date, int] = defaultdict(int)
    for item in confirmed:
        if item.settled or item.due_date is None:
            continue
        if item.kind == "BILL":
            bills_by_day[max(today, item.due_date)].append(
                WithdrawalBill(name=item.name, amount_vnd=item.amount_vnd, due_date=item.due_date)
            )
        elif item.due_date >= today:
            income_by_day[item.due_date] += item.amount_vnd

    balance = minimum = wallet_vnd
    limiting_date = None
    for day in sorted(bills_by_day.keys() | income_by_day.keys()):
        # Without times of day, a same-day credit cannot cover an earlier bill.
        balance -= sum(bill.amount_vnd for bill in bills_by_day.get(day, []))
        if balance < minimum:
            minimum, limiting_date = balance, day
        balance += income_by_day.get(day, 0)

    schedule_limit = max(0, minimum)
    return WithdrawalCapacity(
        available_now_vnd=min(remaining_monthly_vnd, schedule_limit),
        remaining_monthly_vnd=remaining_monthly_vnd,
        schedule_limit_vnd=schedule_limit,
        confirmed_item_count=len(confirmed),
        limiting_date=limiting_date,
        bills=bills_by_day[limiting_date] if limiting_date is not None else [],
        baseline_shortfall_vnd=max(0, -minimum),
    )
