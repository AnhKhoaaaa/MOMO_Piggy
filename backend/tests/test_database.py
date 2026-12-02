"""Run against Alembic-created SQLite (local) and PostgreSQL (CI)."""

import json
import os
from datetime import UTC, datetime, timedelta
from io import StringIO
from pathlib import Path

import pytest
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from fastapi.testclient import TestClient
from sqlalchemy import BigInteger, MetaData, Table, delete, inspect, select, text
from sqlalchemy.exc import IntegrityError, StatementError
from sqlalchemy.orm import Session

from alembic import command
from app.database.base import Base
from app.database.session import create_db_engine, get_db
from app.main import app
from app.models import (
    Account,
    AuditEvent,
    CashflowTransactionMeta,
    ChatMessage,
    ConsentRecord,
    DemoSession,
    FinancialPlan,
    LedgerEntry,
    Transaction,
    User,
    UserCategoryRule,
    UserMemoryFact,
)

BACKEND = Path(__file__).resolve().parents[1]
CORE_TABLES = {
    "demo_sessions",
    "users",
    "accounts",
    "transactions",
    "ledger_entries",
    "audit_events",
}
PLANNER_TABLES = {
    "consent_records",
    "cashflow_transactions_meta",
    "user_category_rules",
    "financial_plans",
    "chat_messages",
    "user_memory_facts",
}


def migrate(engine, target="head", *, downgrade=False):
    config = Config(str(BACKEND / "alembic.ini"))
    with engine.begin() as connection:
        config.attributes["connection"] = connection
        (command.downgrade if downgrade else command.upgrade)(config, target)


@pytest.fixture
def engine(tmp_path):
    # TEST_DATABASE_URL must point to a dedicated, disposable test database.
    url = os.getenv("TEST_DATABASE_URL", f"sqlite:///{tmp_path / 'planner.db'}")
    db_engine = create_db_engine(url)
    yield db_engine
    migrate(db_engine, "base", downgrade=True)
    db_engine.dispose()


@pytest.fixture
def migrated_engine(engine):
    migrate(engine)
    return engine


def seed_core(db, legacy=False):
    now = datetime.now(UTC)
    db.add(
        DemoSession(
            id="session-a", display_name="Test", expires_at=now + timedelta(days=1)
        )
    )
    db.flush()
    db.add(User(id="user-a", demo_session_id="session-a", display_name="Test user"))
    db.flush()
    db.add_all(
        [
            Account(
                id="wallet",
                demo_session_id="session-a",
                owner_user_id="user-a",
                account_type="EWALLET",
                display_name="Ví MoMo",
                account_number="001",
                available_balance_vnd=9_876_543_210,
            ),
            Account(
                id="bucket",
                demo_session_id="session-a",
                owner_user_id="user-a",
                account_type="INVESTMENT_BUCKET",
                display_name="Túi Thần Tài",
                account_number="002",
            ),
        ]
    )
    db.flush()
    if legacy:
        tx_table = Table("transactions", MetaData(), autoload_with=db.connection())
        db.execute(
            tx_table.insert().values(
                id="tx-a",
                demo_session_id="session-a",
                source_account_id="wallet",
                destination_account_id="bucket",
                amount_vnd=123_456,
                fee_vnd=0,
                status="SUCCESS",
                created_at=now,
            )
        )
        return
    db.add(
        Transaction(
            id="tx-a",
            demo_session_id="session-a",
            source_account_id="wallet",
            destination_account_id="bucket",
            amount_vnd=123_456,
        )
    )
    db.flush()


def plan(**overrides):
    values = {
        "demo_session_id": "session-a",
        "policy_version": "2026.11.v3",
        "risk_level_input": 5,
        "effective_risk_level": 2,
        "safe_surplus_vnd": 2_000_000,
    }
    values.update(overrides)
    return FinancialPlan(**values)


def test_migrations_match_models(migrated_engine):
    assert set(
        inspect(migrated_engine).get_table_names()
    ) == CORE_TABLES | PLANNER_TABLES | {"alembic_version", "execution_drafts", "sandbox_transaction_receipts", "expense_cases", "command_receipts"}
    with migrated_engine.connect() as connection:
        context = MigrationContext.configure(
            connection, opts={"compare_type": True, "compare_server_default": True}
        )
        assert compare_metadata(context, Base.metadata) == []
    for table in Base.metadata.tables.values():
        for column in table.columns:
            if column.name.endswith("_vnd"):
                assert isinstance(column.type.impl, BigInteger)


def test_upgrade_and_downgrade_preserve_sandbox_data(engine):
    migrate(engine, "0001_sandbox_core")
    with Session(engine) as db:
        seed_core(db, legacy=True)
        db.add_all(
            [
                LedgerEntry(
                    transaction_id="tx-a",
                    account_id="wallet",
                    direction="DEBIT",
                    amount_vnd=123_456,
                ),
                LedgerEntry(
                    transaction_id="tx-a",
                    account_id="bucket",
                    direction="CREDIT",
                    amount_vnd=123_456,
                ),
                AuditEvent(
                    demo_session_id="session-a",
                    actor_type="USER",
                    actor_id="user-a",
                    event_type="TRANSFER",
                    entity_type="TRANSACTION",
                    entity_id="tx-a",
                    metadata_json={"amount_vnd": 123_456},
                ),
            ]
        )
        db.commit()
    migrate(engine)
    with Session(engine) as db:
        db.add(plan(id="v1", is_active=False))
        db.flush()
        db.add(plan(id="v2", version=2, parent_plan_id="v1"))
        db.commit()
    migrate(engine, "0001_sandbox_core", downgrade=True)
    assert set(inspect(engine).get_table_names()) == CORE_TABLES | {"alembic_version"}
    with Session(engine) as db:
        assert db.get(Account, "wallet").available_balance_vnd == 9_876_543_210
        assert (
            db.scalar(select(Transaction.amount_vnd).where(Transaction.id == "tx-a"))
            == 123_456
        )
        assert len(db.scalars(select(LedgerEntry)).all()) == 2
        assert db.scalar(select(AuditEvent)).metadata_json == {"amount_vnd": 123_456}
    migrate(engine, "base", downgrade=True)
    assert set(inspect(engine).get_table_names()) <= {"alembic_version"}
    migrate(engine)
    assert PLANNER_TABLES <= set(inspect(engine).get_table_names())


def test_all_planner_records_survive_reopening_session(migrated_engine):
    examples = json.loads(
        (BACKEND / "tests/fixtures/planner_contract_v1.json").read_text(
            encoding="utf-8"
        )
    )
    ready = examples["ready"]
    goals = examples["assigned_solver_goals"]
    with Session(migrated_engine) as db:
        seed_core(db)
        db.add_all(
            [
                ConsentRecord(demo_session_id="session-a", granted=True),
                CashflowTransactionMeta(
                    demo_session_id="session-a",
                    transaction_id="tx-a",
                    category="INTERNAL_TRANSFER",
                    confidence=1.0,
                    is_overspending=False,
                ),
                UserCategoryRule(
                    demo_session_id="session-a",
                    match_account_number="002",
                    assigned_category="EXPENSE_FIXED",
                    amount_min_vnd=50_000,
                    amount_max_vnd=100_000,
                ),
                ChatMessage(
                    demo_session_id="session-a",
                    role="USER",
                    content="Mua xe 45 củ",
                    conversation_summary="Ưu tiên mua xe",
                ),
                UserMemoryFact(
                    demo_session_id="session-a",
                    fact_type="PRIORITY",
                    content="Mua xe trước",
                ),
                plan(
                    id="v1",
                    goals_json=goals,
                    allocation_json=ready["allocations_by_product"],
                    projection_json=ready["projection_series"],
                ),
            ]
        )
        db.commit()
    with Session(migrated_engine) as db:
        original = db.get(FinancialPlan, "v1")
        original.is_active = False
        db.flush()  # release the one-active-plan constraint before inserting v2
        db.add(
            plan(
                id="v2",
                version=2,
                parent_plan_id=original.id,
                change_reason="Chi thêm 3 triệu",
            )
        )
        db.commit()
    with Session(migrated_engine) as db:
        assert db.get(FinancialPlan, "v1").goals_json == goals
        assert (
            db.get(FinancialPlan, "v1").allocation_json
            == ready["allocations_by_product"]
        )
        assert db.get(FinancialPlan, "v1").projection_json == ready["projection_series"]
        assert db.get(FinancialPlan, "v1").is_active is False
        assert (
            db.scalar(select(FinancialPlan).where(FinancialPlan.is_active)).version == 2
        )
        assert db.scalar(select(ConsentRecord)).granted is True
        assert (
            db.scalar(select(CashflowTransactionMeta)).category == "INTERNAL_TRANSFER"
        )
        assert db.scalar(select(UserCategoryRule)).amount_max_vnd == 100_000
        assert db.scalar(select(ChatMessage)).content == "Mua xe 45 củ"
        assert db.scalar(select(UserMemoryFact)).status == "ACTIVE"


@pytest.mark.parametrize(
    "override",
    [
        {"version": 2},  # two active plans
        {"version": 1, "is_active": False},  # duplicated version
        {"version": 0, "is_active": False},
        {"version": 2, "is_active": False, "effective_risk_level": 6},
        {"version": 2, "is_active": False, "safe_surplus_vnd": -1},
        {"version": 2, "is_active": False, "status": "UNKNOWN"},
        {"version": 2, "is_active": False, "parent_plan_id": "missing"},
        {"id": "self", "version": 2, "is_active": False, "parent_plan_id": "self"},
    ],
)
def test_database_rejects_invalid_plan_versions(migrated_engine, override):
    with Session(migrated_engine) as db:
        seed_core(db)
        db.add(plan(id="v1"))
        db.commit()
        db.add(plan(**override))
        with pytest.raises(IntegrityError):
            db.commit()


def test_cross_session_parents_and_metadata_are_rejected(migrated_engine):
    with Session(migrated_engine) as db:
        seed_core(db)
        db.add(
            DemoSession(
                id="session-b", display_name="Other", expires_at=datetime.now(UTC)
            )
        )
        db.add(plan(id="v1"))
        db.commit()
        db.add(plan(demo_session_id="session-b", parent_plan_id="v1"))
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()
        db.add(
            CashflowTransactionMeta(demo_session_id="session-b", transaction_id="tx-a")
        )
        with pytest.raises(IntegrityError):
            db.commit()


@pytest.mark.parametrize("value", [1.5, 2.0, True, "100000"])
def test_money_rejects_coercion_before_storage(migrated_engine, value):
    with Session(migrated_engine) as db:
        seed_core(db)
        db.commit()
        db.add(plan(safe_surplus_vnd=value))
        with pytest.raises(StatementError, match="VND amounts must be integers"):
            db.commit()


def test_foreign_keys_and_session_cascade(migrated_engine):
    with Session(migrated_engine) as db:
        db.add(ConsentRecord(demo_session_id="unknown"))
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()
        seed_core(db)
        db.add(plan(id="v1", is_active=False))
        db.flush()
        db.add_all(
            [
                plan(id="v2", parent_plan_id="v1", version=2),
                ConsentRecord(demo_session_id="session-a"),
                CashflowTransactionMeta(
                    demo_session_id="session-a", transaction_id="tx-a"
                ),
                ChatMessage(
                    demo_session_id="session-a", role="ASSISTANT", content="Đã ghi nhận"
                ),
                UserMemoryFact(
                    demo_session_id="session-a", fact_type="PRIORITY", content="Mua nhà"
                ),
                UserCategoryRule(
                    demo_session_id="session-a",
                    match_account_number="001",
                    assigned_category="INCOME_STABLE",
                ),
            ]
        )
        db.commit()
        db.execute(delete(DemoSession).where(DemoSession.id == "session-a"))
        db.commit()
        for table in Base.metadata.sorted_tables:
            assert db.execute(select(table)).all() == []


def test_request_dependency_rolls_back_and_closes(migrated_engine, monkeypatch):
    monkeypatch.setattr("app.database.session.get_engine", lambda: migrated_engine)
    dependency = get_db()
    db = next(dependency)
    db.add(
        DemoSession(
            id="uncommitted", display_name="Temporary", expires_at=datetime.now(UTC)
        )
    )
    db.flush()
    with pytest.raises(RuntimeError, match="abort"):
        dependency.throw(RuntimeError("abort"))
    with Session(migrated_engine) as fresh:
        assert fresh.get(DemoSession, "uncommitted") is None
    dependency = get_db()
    db = next(dependency)
    db.add(
        DemoSession(id="committed", display_name="Saved", expires_at=datetime.now(UTC))
    )
    db.commit()
    dependency.close()
    with Session(migrated_engine) as fresh:
        assert fresh.get(DemoSession, "committed") is not None


def test_seven_routes_accept_session_dependency_without_changing_contract(
    migrated_engine,
    monkeypatch,
):
    from unittest.mock import AsyncMock

    from app.schemas.planner import UnavailablePlanResponse
    from app.services.agent_orchestrator import AgentOrchestrator, AgentTurnResult

    monkeypatch.setattr(
        AgentOrchestrator,
        "generate",
        AsyncMock(
            return_value=AgentTurnResult(
                response=UnavailablePlanResponse(
                    status="OUT_OF_SCOPE_REJECTED",
                    ai_explanation="Test refusal",
                )
            )
        ),
    )
    opened, closed = [], []

    def override_db():
        with Session(migrated_engine) as db:
            assert db.scalar(text("SELECT 1")) == 1
            opened.append(db)
            try:
                yield db
            finally:
                closed.append(db)

    app.dependency_overrides[get_db] = override_db
    prefix = "/api/v1/planner/sessions/session-a"
    routes = [
        ("POST", "/cashflow/analyze", {}),
        ("POST", "/plan/generate", {"raw_text": "Mua xe 45 củ"}),
        ("GET", "/state", None),
        ("POST", "/plan/v1/simulate-event", {"event_type": "MARKET_DROP_20"}),
        ("POST", "/plan/v1/execution-draft", None),
        ("POST", "/plan/v1/execute", {"draft_id": "draft-a", "confirm": True}),
        (
            "POST",
            "/sandbox/transactions/simulate",
            {"direction": "OUTFLOW", "amount_vnd": 3_000_000},
        ),
    ]
    try:
        with TestClient(app) as client:
            for method, path, payload in routes:
                expected = (
                    200
                    if path in ("/cashflow/analyze", "/state", "/plan/generate")
                    else 501
                    if path == "/plan/v1/simulate-event"
                    else 409
                    if path.endswith("transactions/simulate")
                    else 404
                )
                assert (
                    client.request(method, prefix + path, json=payload).status_code
                    == expected
                )
            schema = client.get("/openapi.json").json()
        assert opened == closed
        assert len(opened) == 7
        for path in schema["paths"].values():
            for operation in path.values():
                assert all(p["name"] != "db" for p in operation.get("parameters", []))
    finally:
        app.dependency_overrides.pop(get_db, None)


def test_postgresql_offline_sql_uses_portable_defaults(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://test:test@localhost/test")
    output = StringIO()
    config = Config(str(BACKEND / "alembic.ini"), output_buffer=output)
    command.upgrade(config, "head", sql=True)
    ddl = output.getvalue()
    assert "granted BOOLEAN DEFAULT false" in ddl
    assert "is_active BOOLEAN DEFAULT true" in ddl
    assert "CREATE UNIQUE INDEX uq_financial_plans_active_session" in ddl
    assert "WHERE is_active" in ddl
