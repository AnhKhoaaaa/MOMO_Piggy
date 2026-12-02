"""Attribute actual emergency reserve deposits once, oldest approved expense first."""
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.models import ExpenseCase


def pending_cases(db: Session, sid: str) -> list[ExpenseCase]:
    rows = db.scalars(select(ExpenseCase).where(
        ExpenseCase.demo_session_id == sid, ExpenseCase.receipt.is_not(None))).all()
    return sorted((row for row in rows if outstanding(row) > 0),
                  key=lambda row: (row.receipt["recorded_at"],row.id))


def outstanding(case: ExpenseCase) -> int:
    return case.receipt["reserve_used_vnd"] - sum(x["amount_vnd"] for x in case.refills)


def allocate_reserve_deposit(db: Session, sid: str, tx_id: str, amount: int) -> None:
    # Called by first-installment execution inside its lock and transaction.
    for case in pending_cases(db,sid):
        applied = min(amount, outstanding(case))
        case.refills = [*case.refills, {"transaction_id":tx_id,"amount_vnd":applied}]
        amount -= applied
        if not amount:
            break
