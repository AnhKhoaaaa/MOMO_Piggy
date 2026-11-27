"""Sandbox double-entry transfers; the caller owns commit/rollback."""

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.database.base import utc_now
from app.models import Account, DemoSession, LedgerEntry, Transaction
from app.services.errors import DomainValidationError


class InsufficientFundsError(ValueError):
    pass


class ServiceNotFoundError(LookupError):
    pass


def require_vnd(value: int, *, positive=False) -> int:
    if type(value) is not int or not (1 if positive else 0) <= value <= 2**63 - 1:
        raise DomainValidationError(
            "Expected integer VND with a valid nonnegative amount"
        )
    return value


def lock_session(db: Session, session_id: str) -> DemoSession:
    # A write lock also serializes SQLite writers, which ignores FOR UPDATE.
    result = db.execute(
        update(DemoSession)
        .where(DemoSession.id == session_id)
        .values(status=DemoSession.status)
    )
    if result.rowcount != 1:
        raise ServiceNotFoundError("Sandbox session not found")
    return db.get(DemoSession, session_id, populate_existing=True)


class LedgerService:
    @staticmethod
    def execute_transfer(
        db: Session,
        session_id: str,
        source_account_id: str,
        destination_account_id: str,
        amount_vnd: int,
        fee_vnd: int = 0,
        immediate_discount_vnd: int = 0,
        payment_intent_id: str | None = None,
        idempotency_key: str | None = None,
        *,
        memo: str = "",
    ) -> Transaction:
        require_vnd(amount_vnd, positive=True)
        require_vnd(fee_vnd)
        require_vnd(immediate_discount_vnd)
        if fee_vnd or immediate_discount_vnd:
            raise DomainValidationError(
                "Piggy transfers do not support fees or discounts"
            )
        if source_account_id == destination_account_id:
            raise DomainValidationError("Source and destination must differ")
        lock_session(db, session_id)
        if idempotency_key:
            existing = db.scalar(
                select(Transaction).where(
                    Transaction.demo_session_id == session_id,
                    Transaction.idempotency_key == idempotency_key,
                )
            )
            if existing:
                if (
                    existing.source_account_id,
                    existing.destination_account_id,
                    existing.amount_vnd,
                ) != (source_account_id, destination_account_id, amount_vnd):
                    raise DomainValidationError(
                        "Idempotency key reused with different transfer"
                    )
                return existing
        accounts = db.scalars(
            select(Account)
            .where(
                Account.demo_session_id == session_id,
                Account.id.in_([source_account_id, destination_account_id]),
            )
            .order_by(Account.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        ).all()
        by_id = {a.id: a for a in accounts}
        if len(by_id) != 2 or any(not a.enabled for a in accounts):
            raise ServiceNotFoundError(
                "Account not found or disabled in current session"
            )
        source, destination = by_id[source_account_id], by_id[destination_account_id]
        if (
            source.account_type != "INTERNAL_SETTLEMENT"
            and source.available_balance_vnd < amount_vnd
        ):
            raise InsufficientFundsError("Insufficient Sandbox balance")
        if (
            destination.available_balance_vnd + amount_vnd > 2** 63 - 1
            or source.available_balance_vnd - amount_vnd < -(2**63)
        ):
            raise DomainValidationError("Transfer exceeds BIGINT VND balance range")
        source.available_balance_vnd -= amount_vnd
        destination.available_balance_vnd += amount_vnd
        now = utc_now()
        tx = Transaction(
            demo_session_id=session_id,
            source_account_id=source.id,
            destination_account_id=destination.id,
            amount_vnd=amount_vnd,
            payment_intent_id=payment_intent_id,
            idempotency_key=idempotency_key,
            memo=memo,
            status="SUCCESS",
            created_at=now,
            completed_at=now,
        )
        db.add(tx)
        db.flush()
        db.add_all(
            [
                LedgerEntry(
                    transaction_id=tx.id,
                    account_id=source.id,
                    direction="DEBIT",
                    amount_vnd=amount_vnd,
                ),
                LedgerEntry(
                    transaction_id=tx.id,
                    account_id=destination.id,
                    direction="CREDIT",
                    amount_vnd=amount_vnd,
                ),
            ]
        )
        db.flush()
        return tx
