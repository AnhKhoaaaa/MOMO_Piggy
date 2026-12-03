"""Session-isolated Sandbox history and ledger access."""

import csv
import hashlib
import io
import json
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta, timezone

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as postgresql_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from app.database.base import new_id
from app.models import Account, ConsentRecord, DemoSession, Transaction, User
from app.schemas.planner import (
    CashflowTransactionOverride,
    ProductId,
    SimulateTransactionRequest,
)
from app.services.errors import DomainValidationError
from app.services.ledger_service import LedgerService, lock_session, require_vnd

PLANNING_TZ = timezone(timedelta(hours=7))


def planning_date(now: datetime | None = None) -> date:
    """Vietnam calendar date, independent of the deployment host's timezone."""
    return (now or datetime.now(UTC)).astimezone(PLANNING_TZ).date()


def month_start(value: date, offset: int = 0) -> date:
    index = value.year * 12 + value.month - 1 + offset
    return date(index // 12, index % 12 + 1, 1)


def cashflow_calendar_date(today: date, config: dict) -> date:
    simulated_day = config.get("cashflow_simulated_day")
    if simulated_day is None:
        return today
    offset = int(config.get("simulated_month_offset", 0))
    first = month_start(today, offset)
    last = month_start(today, offset + 1) - timedelta(days=1)
    return first.replace(day=min(simulated_day, last.day))


@dataclass(frozen=True)
class ObservedTransaction:
    tx_id: str
    date: date
    direction: str
    amount_vnd: int
    memo: str
    internal: bool = False
    counterparty_number: str = ""


def parse_cashflow_csv(content: str) -> list[CashflowTransactionOverride]:
    reader = csv.DictReader(io.StringIO(content.lstrip("\ufeff")))
    allowed_headers = (
        ["date", "direction", "amount_vnd", "memo"],
        ["date", "direction", "amount_vnd", "memo", "counterparty_ref"],
    )
    if reader.fieldnames not in allowed_headers:
        raise DomainValidationError(
            "CSV columns must be date,direction,amount_vnd,memo in that order"
        )
    has_counterparty = len(reader.fieldnames) == 5
    result = []
    for row in reader:
        if len(result) >= 2000:
            raise DomainValidationError("CSV supports at most 2000 transactions")
        if None in row or any(v is None for v in row.values()):
            raise DomainValidationError("Malformed CSV row")
        amount = row["amount_vnd"]
        if not amount.isascii() or not amount.isdecimal():
            raise DomainValidationError("CSV amount_vnd must contain integer digits")
        digits = amount.lstrip("0") or "0"
        if len(digits) > 19:
            raise DomainValidationError("CSV amount_vnd exceeds BIGINT range")
        counterparty_ref = (row.get("counterparty_ref") or "").strip() or None if has_counterparty else None
        try:
            transaction = CashflowTransactionOverride(
                date=row["date"],
                direction=row["direction"],
                amount_vnd=require_vnd(int(digits), positive=True),
                memo=row["memo"],
                counterparty_ref=counterparty_ref,
            )
        except ValidationError as exc:
            raise DomainValidationError(
                f"Invalid CSV transaction at line {reader.line_num}"
            ) from exc
        result.append(transaction)
    if not result:
        raise DomainValidationError("CSV contains no transactions")
    return result


class SandboxAdapter:
    def __init__(self, db: Session):
        self.db = db

    def ensure_session(self, session_id: str) -> DemoSession:
        if not session_id or len(session_id) > 36:
            raise DomainValidationError("Session ID must contain 1–36 characters")
        row = self.db.get(DemoSession, session_id)
        if row is None:
            # Cashflow and the first chat turn can both open the same Sandbox session.
            insert = (
                postgresql_insert
                if self.db.get_bind().dialect.name == "postgresql"
                else sqlite_insert
            )
            self.db.execute(
                insert(DemoSession)
                .values(
                    id=session_id,
                    display_name="Piggy Sandbox",
                    seed_scenario="custom",
                    expires_at=datetime.now(UTC) + timedelta(days=30),
                )
                .on_conflict_do_nothing(index_elements=[DemoSession.id])
            )
            row = self.db.get(DemoSession, session_id)
        return row

    def account(self, session_id: str, kind: str = "EWALLET") -> Account:
        self.ensure_session(session_id)
        row = self.db.scalar(
            select(Account).where(
                Account.demo_session_id == session_id, Account.account_type == kind
            )
        )
        if row is not None:
            return row
        system = kind == "INTERNAL_SETTLEMENT"
        role = "SYSTEM" if system else "PRIMARY_USER"
        user = self.db.scalar(
            select(User).where(User.demo_session_id == session_id, User.role == role)
        )
        if user is None:
            user = User(demo_session_id=session_id, display_name=role, role=role)
            self.db.add(user)
            self.db.flush()
        row = Account(
            demo_session_id=session_id,
            owner_user_id=user.id,
            account_type=kind,
            display_name=kind,
            account_number=new_id(),
            available_balance_vnd=0,
        )
        self.db.add(row)
        self.db.flush()
        return row

    def counterparty_account(self, session_id: str, counterparty_ref: str) -> Account:
        self.ensure_session(session_id)
        ref = counterparty_ref.strip()[:50]
        row = self.db.scalar(
            select(Account).where(
                Account.demo_session_id == session_id,
                Account.account_type == "COUNTERPARTY",
                Account.account_number == ref,
            )
        )
        if row is not None:
            return row
        user = self.db.scalar(
            select(User).where(User.demo_session_id == session_id, User.role == "SYSTEM")
        )
        if user is None:
            user = User(demo_session_id=session_id, display_name="SYSTEM", role="SYSTEM")
            self.db.add(user)
            self.db.flush()
        row = Account(
            demo_session_id=session_id,
            owner_user_id=user.id,
            account_type="COUNTERPARTY",
            display_name=counterparty_ref.strip()[:100],
            account_number=ref,
            available_balance_vnd=0,
        )
        self.db.add(row)
        self.db.flush()
        return row

    def wallet_balance(self, session_id: str) -> int:
        row = self.db.scalar(
            select(Account).where(
                Account.demo_session_id == session_id, Account.account_type == "EWALLET"
            )
        )
        return row.available_balance_vnd if row else 0

    def bucket_balances(self, session_id: str) -> dict[ProductId, int]:
        rows = self.db.scalars(
            select(Account).where(
                Account.demo_session_id == session_id,
                Account.account_type.in_([p.value for p in ProductId]),
            )
        ).all()
        return {ProductId(row.account_type): row.available_balance_vnd for row in rows}

    def import_history(
        self,
        session_id: str,
        rows: list[CashflowTransactionOverride],
        *,
        source: str | None = None,
    ) -> str:
        digest = hashlib.sha256(
            json.dumps(
                [r.model_dump(mode="json") for r in rows], sort_keys=True
            ).encode()
        ).hexdigest()
        source = source or "IMPORT:" + digest
        exists = self.db.scalar(
            select(Transaction.id)
            .where(
                Transaction.demo_session_id == session_id,
                Transaction.cashflow_source == source,
            )
            .limit(1)
        )
        if exists:
            return source
        clearing = self.account(session_id, "INTERNAL_SETTLEMENT")
        for row in rows:
            require_vnd(row.amount_vnd, positive=True)
            account = self.account(session_id, row.account_type)
            other = (
                self.counterparty_account(session_id, row.counterparty_ref)
                if row.counterparty_ref
                else clearing
            )
            source_id, destination_id = (
                (other.id, account.id)
                if row.direction == "INFLOW"
                else (account.id, other.id)
            )
            self.db.add(
                Transaction(
                    demo_session_id=session_id,
                    source_account_id=source_id,
                    destination_account_id=destination_id,
                    amount_vnd=row.amount_vnd,
                    memo=row.memo,
                    cashflow_source=source,
                    status="IMPORTED",
                    created_at=datetime.combine(row.date, datetime.min.time(), UTC),
                )
            )
        self.db.flush()
        return source

    def history(
        self, session_id: str, start: date, end: date, import_batch: str | None = None,
        *, include_statement: bool = True,
    ) -> list[ObservedTransaction]:
        accounts = {
            a.id: a
            for a in self.db.scalars(
                select(Account).where(Account.demo_session_id == session_id)
            ).all()
        }
        primary_ids = set(
            self.db.scalars(
                select(User.id).where(
                    User.demo_session_id == session_id, User.role == "PRIMARY_USER"
                )
            ).all()
        )
        owned = {a.id for a in accounts.values() if a.owner_user_id in primary_ids}
        tracked = {
            a.id
            for a in accounts.values()
            if a.id in owned
            and a.account_type in ("EWALLET", "SIMULATED_BANK", "SIMULATED_CARD")
        }
        rows = self.db.scalars(
            select(Transaction)
            .where(
                Transaction.demo_session_id == session_id,
                Transaction.status.in_(["SUCCESS", "IMPORTED"]),
                Transaction.created_at
                >= datetime.combine(start, datetime.min.time(), PLANNING_TZ).astimezone(
                    UTC
                ),
                Transaction.created_at
                < datetime.combine(
                    end + timedelta(days=1), datetime.min.time(), PLANNING_TZ
                ).astimezone(UTC),
                Transaction.cashflow_source.in_(
                    ["SANDBOX", import_batch or "SEED"] if include_statement else ["SANDBOX"]
                ),
            )
            .order_by(Transaction.created_at, Transaction.id)
        ).all()
        result = []
        for tx in rows:
            if (
                tx.source_account_id not in tracked
                and tx.destination_account_id not in tracked
            ):
                continue
            outgoing = tx.source_account_id in tracked
            other_id = tx.destination_account_id if outgoing else tx.source_account_id
            result.append(
                ObservedTransaction(
                    tx.id,
                    (
                        tx.created_at
                        if tx.created_at.tzinfo
                        else tx.created_at.replace(tzinfo=UTC)
                    )
                    .astimezone(PLANNING_TZ)
                    .date(),
                    "OUTFLOW" if outgoing else "INFLOW",
                    tx.amount_vnd,
                    tx.memo,
                    tx.source_account_id in owned
                    and tx.destination_account_id in owned,
                    accounts[other_id].account_number if other_id in accounts else "",
                )
            )
        return result

    def record_transaction(
        self,
        session_id: str,
        request: SimulateTransactionRequest,
        *,
        key: str | None = None,
    ) -> Transaction:
        account = self.account(session_id, request.account_type)
        clearing = self.account(session_id, "INTERNAL_SETTLEMENT")
        source, destination = (
            (clearing, account)
            if request.direction == "INFLOW"
            else (account, clearing)
        )
        return LedgerService.execute_transfer(
            self.db,
            session_id,
            source.id,
            destination.id,
            request.amount_vnd,
            idempotency_key=key,
            memo=request.memo,
        )


def get_planning_config(db: Session, session_id: str) -> dict:
    """Read session-scoped planning configuration stored on ConsentRecord(PLANNING)."""
    row = db.scalar(
        select(ConsentRecord)
        .where(
            ConsentRecord.demo_session_id == session_id,
            ConsentRecord.purpose == "PLANNING",
        )
        .execution_options(populate_existing=True)
    )
    config = dict(row.configuration_json or {}) if row else {}
    from app.services.turn_transaction import active_transaction
    tx = active_transaction(db, session_id)
    return tx.overlay(config) if tx else config


def update_planning_config(db: Session, session_id: str, **updates) -> dict:
    """Upsert session-scoped planning settings on ConsentRecord(PLANNING)."""
    from app.services.turn_transaction import active_transaction
    tx = active_transaction(db, session_id)
    if tx is not None and not tx.writing:
        return tx.stage(updates, get_planning_config(db, session_id))
    SandboxAdapter(db).ensure_session(session_id)
    lock_session(db, session_id)
    row = db.scalar(
        select(ConsentRecord)
        .where(
            ConsentRecord.demo_session_id == session_id,
            ConsentRecord.purpose == "PLANNING",
        )
        .execution_options(populate_existing=True)
    )
    if row is None:
        row = ConsentRecord(
            demo_session_id=session_id,
            purpose="PLANNING",
            granted=False,
            configuration_json={},
        )
        db.add(row)
    cfg = dict(row.configuration_json or {})
    cfg.update(updates)
    row.configuration_json = cfg
    db.flush()
    return cfg
