"""Reproducible transaction fixtures; financial responses are computed by services."""

from datetime import UTC, date, datetime, timedelta

from sqlalchemy import select

from app.models import Transaction
from app.schemas.planner import CashflowTransactionOverride
from app.services.errors import DomainValidationError
from app.services.sandbox_adapter import SandboxAdapter, month_start

PERSONAS = {
    "minh_anh": (
        "Minh Anh",
        [13_000_000] * 3,
        5_500_000,
        [2_400_000, 1_800_000, 1_300_000],
        0,
    ),
    "tuan_kiet": (
        "Tuấn Kiệt",
        [26_000_000] * 3,
        9_000_000,
        [1_000_000, 2_000_000, 4_000_000],
        45_000_000,
    ),
    "thao_vy": (
        "Thảo Vy",
        [12_000_000, 28_000_000, 15_000_000],
        5_000_000,
        [1_000_000, 1_000_000, 2_000_000],
        0,
    ),
}


def seed_persona(
    adapter: SandboxAdapter, session_id: str, persona_id: str, today: date
) -> None:
    if persona_id not in PERSONAS:
        raise DomainValidationError("Unknown persona")
    session = adapter.ensure_session(session_id)
    if adapter.db.scalar(
        select(Transaction.id).where(Transaction.demo_session_id == session_id).limit(1)
    ):
        if session.seed_scenario not in (persona_id, "custom"):
            raise DomainValidationError("Use a new session to switch personas")
        # Existing custom activity belongs to the session and must not be reseeded.
        return
    name, incomes, fixed, variable, emergency = PERSONAS[persona_id]
    session.display_name, session.seed_scenario = name, persona_id
    rows = []
    for offset, income in zip(range(-2, 1), incomes, strict=True):
        first = month_start(today, offset)
        rows.append(
            CashflowTransactionOverride(
                date=first,
                direction="INFLOW",
                amount_vnd=income,
                memo="Luong thang / salary",
            )
        )
        rows.append(
            CashflowTransactionOverride(
                date=min(first + timedelta(days=2), today),
                direction="OUTFLOW",
                amount_vnd=fixed,
                memo="Gui tien nha co Hoa",
            )
        )
        for amount, memo in zip(
            variable,
            [
                "TT don SP29384 Shopee",
                "Grab Food tra sua",
                "" if persona_id == "tuan_kiet" and offset == 0 else "Sieu thi do dung",
            ],
            strict=True,
        ):
            rows.append(
                CashflowTransactionOverride(
                    date=min(first + timedelta(days=10), today),
                    direction="OUTFLOW",
                    amount_vnd=amount,
                    memo=memo,
                )
            )
    adapter.import_history(session_id, rows, source="SEED")
    wallet, bank = (
        adapter.account(session_id),
        adapter.account(session_id, "SIMULATED_BANK"),
    )
    wallet.available_balance_vnd = 20_000_000
    bank.available_balance_vnd = 5_000_000
    bucket = adapter.account(session_id, "TUI_THAN_TAI")
    bucket.available_balance_vnd = emergency
    # Historical internal transfer (blank memo) must never count as spending.
    adapter.db.add(
        Transaction(
            demo_session_id=session_id,
            source_account_id=bank.id,
            destination_account_id=wallet.id,
            amount_vnd=5_000_000,
            memo="",
            cashflow_source="SEED",
            status="IMPORTED",
            created_at=datetime.combine(month_start(today), datetime.min.time(), UTC),
        )
    )
    adapter.db.flush()
