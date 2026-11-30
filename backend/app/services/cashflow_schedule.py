"""Review candidates for the current month's cashflow calendar."""

import calendar
import re
import unicodedata
from collections import Counter, defaultdict
from datetime import date
from hashlib import sha256

from app.schemas.planner import (
    CashflowCategory,
    CashflowSchedule,
    CashflowScheduleItem,
    WithdrawalBill,
    WithdrawalCapacity,
)
from app.services.sandbox_adapter import ObservedTransaction, month_start


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKD", text.lower().replace("đ", "d"))
    return " ".join(
        re.sub(
            r"[^a-z0-9]+", " ", "".join(c for c in text if not unicodedata.combining(c))
        ).split()
    )


def _inferred_date(rows: list[ObservedTransaction], month: date) -> date | None:
    dates = [row.date for row in rows]
    if len(dates) < 2:
        return None
    counts = Counter(month_start(day) for day in dates)
    latest, earlier = dates[-1], dates[-2]
    if (
        month_start(latest) == month_start(earlier)
        or counts[month_start(earlier)] != 1
        or abs(latest.day - earlier.day) > 3
    ):
        return None
    last_day = calendar.monthrange(month.year, month.month)[1]
    return month.replace(day=min(latest.day, last_day))


def build_schedule(
    today: date,
    config: dict,
    rows: list[ObservedTransaction] | None = None,
    categories: dict[str, CashflowCategory] | None = None,
) -> CashflowSchedule:
    month = month_start(today)
    saved = config.get("cashflow_schedule", {})
    decisions = saved.get("items", {}) if saved.get("month") == month.isoformat() else {}
    items = [
        CashflowScheduleItem(id=item_id, **entry)
        for item_id, entry in decisions.items()
        if entry is not None
    ]
    if not rows or categories is None:
        return CashflowSchedule(month=month, items=items)

    groups = defaultdict(list)
    for row in rows:
        if not row.internal:
            memo_key = re.sub(
                r"\bthang (?:0?[1-9]|1[0-2])(?: nam 20\d\d)?$", "", normalize(row.memo)
            ).strip()
            if not memo_key or categories[row.tx_id] == CashflowCategory.UNCATEGORIZED:
                memo_key = row.tx_id
            groups[(row.direction, row.counterparty_number, memo_key)].append(row)

    model_names = config.get("cashflow_model_names", {})
    needs_review = []
    for key, group in groups.items():
        latest = group[-1]
        category = categories[latest.tx_id]
        uncertain = category == CashflowCategory.UNCATEGORIZED or latest.tx_id in model_names
        known = category in {CashflowCategory.INCOME_STABLE, CashflowCategory.EXPENSE_FIXED}
        if not known and not uncertain:
            continue
        if latest.amount_vnd <= 500_000 and category != CashflowCategory.INCOME_STABLE:
            continue
        source = config.get("import_batch", "SEED")
        item_id = sha256(repr((source, key)).encode()).hexdigest()
        if item_id in decisions:
            continue
        payday = latest.direction == "INFLOW"
        name = model_names.get(latest.tx_id) or latest.memo.strip()[:100]
        item = CashflowScheduleItem(
            id=item_id,
            kind="PAYDAY" if payday else "BILL",
            name=name or ("Khoản thu cần xem lại" if payday else "Khoản chi cần xem lại"),
            amount_vnd=latest.amount_vnd,
            due_date=_inferred_date(group, month) if known else None,
            last_observed_date=latest.date,
            memo=latest.memo,
            uncertain=uncertain,
        )
        (items if known else needs_review).append(item)

    items.extend(sorted(needs_review, key=lambda item: (-item.amount_vnd, item.id))[:3])
    return CashflowSchedule(month=month, items=items)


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
