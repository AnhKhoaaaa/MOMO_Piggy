"""Core execution integration and adversarial state tests; no live LLM is required."""

from reviewed_history import reviewed_history
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from shutil import which
from subprocess import run
from threading import Barrier

from reviewed_history import review_service_history
import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import (
    AuditEvent,
    ConsentRecord,
    DemoSession,
    ExecutionDraftRecord,
    FinancialPlan,
    LedgerEntry,
    Transaction,
)
from app.schemas.planner import (
    CashflowAnalyzeRequest,
    ChatMessage,
    PendingClarification,
    PlanExecuteRequest,
    SimulateTransactionRequest,
    SolverGoal,
)
from app.services.cashflow_service import CashflowService
from app.services.execution_service import ExecutionService
from app.services.ledger_service import InsufficientFundsError, LedgerService
from app.services.memory_store import PlannerMemoryStore
from app.services.planner_contracts import (
    CashflowNotConfiguredError,
    PlanVersionConflictError,
)
from app.services.portfolio_solver import PortfolioSolver
from app.services.sandbox_adapter import SandboxAdapter
from app.services.sandbox_service import SandboxService
from app.services.suitability_service import save_session_suitability_cap


def prepare(db, session="a", *, budget=None, months=12, initial=0):
    CashflowService(db).configure(
        session, CashflowAnalyzeRequest(persona_id="tuan_kiet", consent_granted=True)
    )
    SandboxAdapter(db).account(session, "TUI_THAN_TAI").available_balance_vnd = 45_000_000
    db.flush()
    cashflow = CashflowService(db).analyze(session)
    cashflow = review_service_history(CashflowService(db), session, cashflow)
    save_session_suitability_cap(db, session, 3)
    goals = [
        SolverGoal(
            goal_id="g",
            title="Mục tiêu",
            target_amount_vnd=63_000_000,
            horizon_months=months,
            existing_savings_vnd=initial,
        )
    ]
    simulation, contributions = PortfolioSolver().solve_with_details(
        cashflow, goals, 3, budget_override_vnd=budget
    )
    memory = PlannerMemoryStore(db).save_plan(
        session,
        expected_active_plan_id=None,
        goals=goals,
        simulation=simulation,
        risk_level_input=3,
        goal_contributions=contributions,
    )
    db.commit()
    return memory.plan_id, goals, simulation, contributions


def draft_for(db, plan_id, session="a"):
    draft = ExecutionService(db).create_draft(session, plan_id)
    db.commit()
    return draft


def test_full_execution_balanced_ledger_audit_receipt_and_reload(db, db_engine):
    plan_id, goals, simulation, _ = prepare(db)
    draft = draft_for(db, plan_id)
    assert SandboxAdapter(db).wallet_balance("a") == 20_000_000  # draft never debits
    assert len(draft.transfers) == 3
    assert draft.extra_allocations[0].goal_id == "__emergency_fund__"
    receipt = ExecutionService(db).execute(
        "a", plan_id, PlanExecuteRequest(draft_id=draft.draft_id, confirm=True)
    )
    db.commit()
    assert receipt.debited_wallet_vnd == simulation.planned_monthly_vnd + draft.extra_allocations[0].amount_vnd
    assert receipt.new_wallet_balance_vnd == 20_000_000 - receipt.debited_wallet_vnd
    with Session(db_engine) as fresh:
        service = ExecutionService(fresh)
        assert (
            service.execute(
                "a", plan_id, PlanExecuteRequest(draft_id=draft.draft_id, confirm=True)
            )
            == receipt
        )
        state = service.state("a")
        assert state.active_plan.status == "EXECUTED"
        assert state.active_plan.progress_ratio == pytest.approx(
            simulation.planned_monthly_vnd / goals[0].target_amount_vnd
        )
        assert state.wallet_balance_vnd == receipt.new_wallet_balance_vnd
        buckets = {b.product_id: b.balance_vnd for b in state.buckets}
        for transfer in receipt.transactions:
            opening = 45_000_000 if transfer.product_id == "TUI_THAN_TAI" else 0
            assert buckets[transfer.product_id] == opening + transfer.amount_vnd
            entries = fresh.scalars(
                select(LedgerEntry).where(
                    LedgerEntry.transaction_id == transfer.transaction_id
                )
            ).all()
            assert len(entries) == 2
            assert (
                sum(
                    e.amount_vnd * (1 if e.direction == "CREDIT" else -1)
                    for e in entries
                )
                == 0
            )
        audit = fresh.scalar(
            select(AuditEvent).where(AuditEvent.event_type == "PLAN_EXECUTED")
        )
        assert audit.metadata_json["total_vnd"] == receipt.debited_wallet_vnd
        assert audit.metadata_json["transaction_ids"] == [
            t.transaction_id for t in receipt.transactions
        ]
        assert (
            fresh.scalar(
                select(func.count())
                .select_from(Transaction)
                .where(Transaction.status == "SUCCESS")
            )
            == len(draft.transfers)
        )


def test_two_drafts_only_one_can_debit_and_receipt_retry_survives_new_version(db):
    plan_id, goals, simulation, contributions = prepare(db)
    first, second = draft_for(db, plan_id), draft_for(db, plan_id)
    service = ExecutionService(db)
    receipt = service.execute(
        "a", plan_id, PlanExecuteRequest(draft_id=first.draft_id, confirm=True)
    )
    db.commit()
    with pytest.raises(PlanVersionConflictError):
        service.execute(
            "a", plan_id, PlanExecuteRequest(draft_id=second.draft_id, confirm=True)
        )
    db.rollback()
    next_plan = PlannerMemoryStore(db).save_plan(
        "a",
        expected_active_plan_id=plan_id,
        goals=goals,
        simulation=simulation,
        goal_contributions=contributions,
    )
    db.commit()
    assert next_plan.version == 2
    assert (
        service.execute(
            "a", plan_id, PlanExecuteRequest(draft_id=first.draft_id, confirm=True)
        )
        == receipt
    )
    assert service.state("a").active_plan.progress_ratio == pytest.approx(
        simulation.planned_monthly_vnd / 63_000_000
    )


def test_stale_draft_wrong_plan_wrong_session_and_unknown_draft(db):
    plan_id, goals, simulation, contributions = prepare(db)
    draft = draft_for(db, plan_id)
    next_plan = PlannerMemoryStore(db).save_plan(
        "a",
        expected_active_plan_id=plan_id,
        goals=goals,
        simulation=simulation,
        goal_contributions=contributions,
    )
    db.commit()
    with pytest.raises(PlanVersionConflictError):
        ExecutionService(db).execute(
            "a", plan_id, PlanExecuteRequest(draft_id=draft.draft_id, confirm=True)
        )
    db.rollback()
    SandboxAdapter(db).ensure_session("b")
    db.commit()
    for session, plan, draft_id in [
        ("b", plan_id, draft.draft_id),
        ("a", next_plan.plan_id, draft.draft_id),
        ("a", next_plan.plan_id, "missing"),
    ]:
        with pytest.raises(LookupError):
            ExecutionService(db).execute(
                session, plan, PlanExecuteRequest(draft_id=draft_id, confirm=True)
            )
        db.rollback()
    assert SandboxAdapter(db).wallet_balance("a") == 20_000_000


@pytest.mark.parametrize("funding", [None, -1, 0, 1])
def test_insufficient_and_exact_wallet_balance(db, funding):
    plan_id, _, simulation, _ = prepare(db)
    draft = draft_for(db, plan_id)
    wallet = SandboxAdapter(db).account("a")
    wallet.available_balance_vnd = (
        0 if funding is None else simulation.planned_monthly_vnd + funding
    )
    db.commit()
    if funding is None or funding < 0:
        with pytest.raises(InsufficientFundsError):
            ExecutionService(db).execute(
                "a", plan_id, PlanExecuteRequest(draft_id=draft.draft_id, confirm=True)
            )
        db.rollback()
        assert db.scalar(select(func.count()).select_from(LedgerEntry)) == 0
    else:
        with pytest.raises(PlanVersionConflictError, match="phiếu góp mới"):
            ExecutionService(db).execute("a", plan_id, PlanExecuteRequest(draft_id=draft.draft_id, confirm=True))
        draft = draft_for(db, plan_id)
        receipt = ExecutionService(db).execute("a", plan_id, PlanExecuteRequest(draft_id=draft.draft_id, confirm=True))
        assert receipt.new_wallet_balance_vnd == funding


@pytest.mark.parametrize("fail_at", [1, 2])
def test_http_batch_failure_rolls_back_every_transfer_bucket_audit_and_receipt(
    db, db_engine, api_client, monkeypatch, fail_at
):
    plan_id, _, _, _ = prepare(db)
    draft = draft_for(db, plan_id)
    original, calls = LedgerService.execute_transfer, []

    def failing(*args, **kwargs):
        calls.append(1)
        if len(calls) == fail_at:
            raise InsufficientFundsError("Injected transfer failure")
        return original(*args, **kwargs)

    monkeypatch.setattr(LedgerService, "execute_transfer", failing)
    response = api_client.post(
        f"/api/v1/planner/sessions/a/plan/{plan_id}/execute",
        json={"draft_id": draft.draft_id, "confirm": True},
    )
    assert response.status_code == 400
    with Session(db_engine) as fresh:
        assert SandboxAdapter(fresh).wallet_balance("a") == 20_000_000
        assert fresh.get(FinancialPlan, plan_id).status == "DRAFT"
        assert fresh.get(ExecutionDraftRecord, draft.draft_id).executed is False
        assert fresh.scalar(select(func.count()).select_from(LedgerEntry)) == 0
        assert fresh.scalar(select(func.count()).select_from(AuditEvent)) == 0
        assert SandboxAdapter(fresh).bucket_balances("a") == {
            "TUI_THAN_TAI": 45_000_000
        }


@pytest.mark.parametrize("same_draft", [True, False])
def test_concurrent_confirmation_serializes_debits_on_real_database(
    db, db_engine, same_draft
):
    plan_id, _, simulation, _ = prepare(db)
    first = draft_for(db, plan_id)
    second = first if same_draft else draft_for(db, plan_id)
    barrier = Barrier(2)

    def worker(draft_id):
        with Session(db_engine) as session:
            barrier.wait(timeout=10)
            try:
                receipt = ExecutionService(session).execute(
                    "a", plan_id, PlanExecuteRequest(draft_id=draft_id, confirm=True)
                )
                session.commit()
                return receipt.model_dump()
            except PlanVersionConflictError:
                session.rollback()
                return "CONFLICT"

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(worker, [first.draft_id, second.draft_id]))
    assert (
        (results[0] == results[1]) if same_draft else (results.count("CONFLICT") == 1)
    )
    with Session(db_engine) as fresh:
        assert (
            SandboxAdapter(fresh).wallet_balance("a")
            == 20_000_000 - first.total_vnd
        )
        assert (
            fresh.scalar(
                select(func.count())
                .select_from(Transaction)
                .where(Transaction.status == "SUCCESS")
            )
            == len(first.transfers)
        )
        assert (
            fresh.scalar(
                select(func.count())
                .select_from(ExecutionDraftRecord)
                .where(ExecutionDraftRecord.executed)
            )
            == 1
        )


def test_version_save_race_preserves_original_and_one_active_version(db, db_engine):
    plan_id, goals, simulation, contributions = prepare(db)
    original = db.get(FinancialPlan, plan_id).simulation_json
    db.rollback()
    barrier = Barrier(2)

    def worker(_):
        with Session(db_engine) as session:
            barrier.wait(timeout=10)
            try:
                result = PlannerMemoryStore(session).save_plan(
                    "a",
                    expected_active_plan_id=plan_id,
                    goals=goals,
                    simulation=simulation,
                    goal_contributions=contributions,
                )
                session.commit()
                return result.version
            except PlanVersionConflictError:
                return "CONFLICT"

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(worker, range(2)))
    assert sorted(map(str, results)) == ["2", "CONFLICT"]
    with Session(db_engine) as fresh:
        assert fresh.get(FinancialPlan, plan_id).simulation_json == original
        assert (
            fresh.scalar(
                select(func.count())
                .select_from(FinancialPlan)
                .where(FinancialPlan.is_active)
            )
            == 1
        )
        assert fresh.scalar(select(func.count()).select_from(FinancialPlan)) == 2


def test_new_transaction_updates_cashflow_and_rejects_old_draft_without_double_shock(
    db,
):
    plan_id, _, _, _ = prepare(db)
    baseline_surplus = CashflowService(db).analyze("a").safe_surplus_vnd
    draft = draft_for(db, plan_id)
    result = SandboxService(db).simulate_transaction(
        "a",
        SimulateTransactionRequest(
            direction="OUTFLOW", amount_vnd=15_000_000, memo="concert", one_off=True
        ),
    )
    db.commit()
    assert result.new_wallet_balance_vnd == 5_000_000
    assert result.updated_cashflow.safe_surplus_vnd == baseline_surplus
    assert result.updated_cashflow.period_budget_vnd == 0
    assert CashflowService(db).analyze("a").period_budget_vnd == 0
    with pytest.raises(PlanVersionConflictError, match="Cashflow"):
        ExecutionService(db).execute(
            "a", plan_id, PlanExecuteRequest(draft_id=draft.draft_id, confirm=True)
        )
    db.rollback()
    assert (
        db.scalar(
            select(func.count())
            .select_from(Transaction)
            .where(Transaction.status == "SUCCESS")
        )
        == 1
    )


def test_manual_source_simulation_persists_oneoff_shock_without_reading_history(
    db, monkeypatch
):
    service = CashflowService(db)
    manual = {
        "income_stable_vnd": 13_000_000,
        "expense_fixed_vnd": 5_000_000,
        "expense_var_avg_vnd": 3_000_000,
    }
    service.configure("a", CashflowAnalyzeRequest(manual_cashflow=manual))
    SandboxAdapter(db).record_transaction(
        "a", SimulateTransactionRequest(direction="INFLOW", amount_vnd=10_000_000)
    )
    db.commit()

    def forbidden(*args, **kwargs):
        raise AssertionError("Manual analysis read history")

    monkeypatch.setattr(SandboxAdapter, "history", forbidden)
    result = SandboxService(db).simulate_transaction(
        "a", SimulateTransactionRequest(direction="OUTFLOW", amount_vnd=3_000_000)
    )
    db.commit()
    assert result.updated_cashflow.safe_surplus_vnd == 5_000_000
    assert result.updated_cashflow.period_budget_vnd == 2_000_000
    assert service.analyze("a").period_budget_vnd == 2_000_000
    ordinary = SandboxService(db).simulate_transaction("a", SimulateTransactionRequest(
        direction="OUTFLOW", amount_vnd=1_000_000, memo="Hóa đơn điện", one_off=False,
    )).updated_cashflow
    db.commit()
    assert ordinary.safe_surplus_vnd == 5_000_000
    assert ordinary.one_off_expense_vnd == 3_000_000
    assert ordinary.manual_period_spending_vnd == 1_000_000
    assert ordinary.period_budget_vnd == 1_000_000
    repeated = service.analyze("a", shock_amount_vnd=1_000_000, shock_text="Vừa chi 1 triệu hóa đơn điện")
    assert repeated.period_budget_vnd == 1_000_000
    assert "chỉ tính một lần" in repeated._basis.shock_note
    next_month = service.today.replace(year=service.today.year + 1, month=1, day=1)
    assert (
        CashflowService(db, today=next_month).analyze("a").period_budget_vnd == 5_000_000
    )


def test_no_surplus_zero_payment_and_tampered_draft_rejected(db):
    plan_id, _, _, _ = prepare(db, budget=0)
    with pytest.raises(ValueError, match="zero"):
        ExecutionService(db).create_draft("a", plan_id)
    db.rollback()
    plan = db.get(FinancialPlan, plan_id)
    simulation = PortfolioSolver().solve(
        CashflowService(db).analyze("a"),
        [SolverGoal.model_validate(g) for g in plan.goals_json],
        3,
    )
    plan.simulation_json = simulation.model_dump(mode="json")
    db.commit()
    draft = draft_for(db, plan_id)
    record = db.get(ExecutionDraftRecord, draft.draft_id)
    record.payload_json = {**record.payload_json, "plan_version": 999}
    db.commit()
    with pytest.raises(PlanVersionConflictError):
        ExecutionService(db).execute(
            "a", plan_id, PlanExecuteRequest(draft_id=draft.draft_id, confirm=True)
        )


def test_memory_recent_turns_pending_clarification_and_session_isolation(db):
    prepare(db)
    prepare(db, "b")
    store = PlannerMemoryStore(db)
    pending = PendingClarification(
        status="NEEDS_CLARIFICATION",
        clarification_id="clarify",
        clarification_question="Bao lâu?",
        original_request={"raw_text": "Mua xe 45 củ"},
        extraction={
            "intent": "CREATE_PLAN",
            "goals": [{"title": "Xe", "target_amount_vnd": 45_000_000}],
        },
    )
    for i in range(7):
        store.save_turn(
            "a",
            user_message=ChatMessage(role="USER", content=f"U{i}"),
            assistant_message=ChatMessage(role="ASSISTANT", content=f"A{i}"),
            pending_clarification=pending,
            conversation_summary="Tóm tắt",
        )
    db.commit()
    context = store.load("a")
    assert len(context.recent_messages) == 10
    assert context.recent_messages[0].content == "U2"
    assert context.recent_messages[-1].content == "A6"
    assert context.pending_clarification == pending
    assert context.conversation_summary == "Tóm tắt"
    assert store.load("b").recent_messages == []
    store.save_turn(
        "a",
        user_message=ChatMessage(role="USER", content="12 tháng"),
        assistant_message=ChatMessage(role="ASSISTANT", content="Đã rõ"),
        pending_clarification=None,
    )
    assert store.load("a").pending_clarification is None


def save_first_turn(db, session_id):
    pending = PendingClarification(
        status="NEEDS_CLARIFICATION",
        clarification_id="first-turn",
        clarification_question="Bạn muốn mua xe trong bao lâu?",
        original_request={"raw_text": "Mua xe 45 củ"},
        extraction={"intent": "CREATE_PLAN"},
    )
    PlannerMemoryStore(db).save_turn(
        session_id,
        user_message=ChatMessage(role="USER", content="Mua xe 45 củ"),
        assistant_message=ChatMessage(
            role="ASSISTANT", content=pending.clarification_question
        ),
        pending_clarification=pending,
        conversation_summary="Đang làm rõ kỳ hạn mua xe.",
    )
    return pending


def test_first_turn_is_saved_without_consent_then_restored_after_configure(
    db, db_engine
):
    pending = save_first_turn(db, "new-chat")
    db.commit()
    consent = db.scalar(select(ConsentRecord))
    assert consent.granted is False
    with pytest.raises(CashflowNotConfiguredError):
        CashflowService(db).analyze("new-chat")
    with Session(db_engine) as fresh:
        cashflow = CashflowService(fresh)
        assert (
            cashflow.configure("new-chat", CashflowAnalyzeRequest()).status
            == "MANUAL_CASHFLOW_REQUIRED"
        )
        cashflow.configure("new-chat", CashflowAnalyzeRequest(consent_granted=True))
        fresh.commit()
    with Session(db_engine) as fresh:
        memory = PlannerMemoryStore(fresh).load("new-chat")
        assert memory.pending_clarification == pending
        assert memory.conversation_summary == "Đang làm rõ kỳ hạn mua xe."
        assert [turn.role for turn in memory.recent_messages] == ["USER", "ASSISTANT"]
        assert fresh.scalar(select(ConsentRecord)).granted is True


def test_first_chat_and_cashflow_can_concurrently_create_one_session(db_engine):
    barrier = Barrier(2)

    def write(kind):
        with Session(db_engine) as db:
            barrier.wait(timeout=10)
            if kind == "chat":
                save_first_turn(db, "race-chat")
            else:
                CashflowService(db).configure(
                    "race-chat", CashflowAnalyzeRequest(consent_granted=True)
                )
            db.commit()

    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(write, ("chat", "cashflow")))
    with Session(db_engine) as db:
        assert db.scalar(select(func.count()).select_from(DemoSession)) == 1
        assert db.scalar(select(func.count()).select_from(ConsentRecord)) == 1
        assert db.scalar(select(ConsentRecord)).granted is True
        assert (
            PlannerMemoryStore(db)
            .load("race-chat")
            .pending_clarification.clarification_id
            == "first-turn"
        )
        assert CashflowService(db).analyze("race-chat").safe_surplus_vnd == 2_000_000


def test_http_full_flow_preview_reload_shock_and_confirmation_validation(api_client):
    base = "/api/v1/planner/sessions/http"
    assert api_client.get(base + "/state").status_code == 404
    cash = reviewed_history(api_client,
        base + "/cashflow/analyze",
        json={"consent_granted": True, "persona_id": "tuan_kiet"},
    )
    assert cash.status_code == 200
    baseline_surplus = cash.json()["safe_surplus_vnd"]
    assert 10_000_000 <= baseline_surplus <= 11_500_000
    goal = {
        "goal_id": "g",
        "title": "Mục tiêu ngẫu nhiên",
        "target_amount_vnd": 63_123_457,
        "horizon_months": 11,
    }
    preview = api_client.post(
        base + "/plan/solve", json={"goals": [goal], "preview": True}
    )
    assert preview.status_code == 200 and preview.json()["status"] == "PREVIEW"
    assert api_client.get(base + "/state").json()["active_plan"] is None
    plan = api_client.post(base + "/plan/solve", json={"goals": [goal]}).json()
    assert plan["status"] == "READY"
    assert (
        api_client.post(base + "/plan/solve", json={"goals": [goal]}).status_code == 409
    )
    plan_id = plan["plan_id"]
    draft = api_client.post(base + f"/plan/{plan_id}/execution-draft").json()
    for confirm in [False, "true", 1, None]:
        assert (
            api_client.post(
                base + f"/plan/{plan_id}/execute",
                json={"draft_id": draft["draft_id"], "confirm": confirm},
            ).status_code
            == 422
        )
    request = {"draft_id": draft["draft_id"], "confirm": True}
    receipt = api_client.post(base + f"/plan/{plan_id}/execute", json=request)
    assert receipt.status_code == 200
    assert (
        api_client.post(base + f"/plan/{plan_id}/execute", json=request).json()
        == receipt.json()
    )
    state = api_client.get(base + "/state").json()
    assert state["wallet_balance_vnd"] == receipt.json()["new_wallet_balance_vnd"]
    assert state["active_plan"]["status"] == "EXECUTED"
    shock = api_client.post(
        base + "/sandbox/transactions/simulate",
        json={"direction": "OUTFLOW", "amount_vnd": 3_000_000, "memo": "concert"},
    )
    assert shock.status_code == 200
    updated_surplus = shock.json()["updated_cashflow"]["safe_surplus_vnd"]
    assert updated_surplus == baseline_surplus - 500_000
    assert shock.json()["agent_alert"] == (
        f"Ngân sách góp kỳ này là {updated_surplus:,} VND. "
        f"Khoản dư dự kiến dài hạn là {updated_surplus:,} VND/tháng."
    )
    assert api_client.get("/test-ui").status_code == 200


def test_http_remaining_monthly_budget_across_plan_versions(api_client, monkeypatch):
    # One minute before the next month in Vietnam, still the same UTC day.
    now = datetime(2026, 11, 30, 16, 59, tzinfo=UTC)
    monkeypatch.setattr("app.services.execution_service.utc_now", lambda: now)
    base = "/api/v1/planner/sessions/monthly-budget"
    assert (
        api_client.post(
            base + "/cashflow/analyze",
            json={"consent_granted": True, "persona_id": "tuan_kiet"},
        ).status_code
        == 200
    )

    def set_cashflow(variable_expense):
        response = api_client.post(
            base + "/cashflow/analyze",
            json={
                "consent_granted": True,
                "manual_cashflow": {
                    "income_stable_vnd": 10_000_000,
                    "expense_fixed_vnd": 5_000_000,
                    "expense_var_avg_vnd": variable_expense,
                },
            },
        )
        assert response.status_code == 200

    set_cashflow(3_000_000)
    active_plan_id = None

    def save_plan(monthly_budget):
        nonlocal active_plan_id
        response = api_client.post(
            base + "/plan/solve",
            json={
                "expected_active_plan_id": active_plan_id,
                "monthly_budget_override_vnd": monthly_budget,
                "goals": [
                    {
                        "goal_id": "g",
                        "title": "Mục tiêu",
                        "target_amount_vnd": 63_000_000,
                        "horizon_months": 12,
                    }
                ],
            },
        )
        assert response.status_code == 200
        assert response.json()["planned_monthly_vnd"] == monthly_budget
        active_plan_id = response.json()["plan_id"]
        return f"{base}/plan/{active_plan_id}"

    first_plan = save_plan(1_000_000)
    draft = api_client.post(first_plan + "/execution-draft")
    assert draft.status_code == 200
    first_confirmation = {"draft_id": draft.json()["draft_id"], "confirm": True}
    first_receipt = api_client.post(first_plan + "/execute", json=first_confirmation)
    assert first_receipt.status_code == 200

    too_large = save_plan(2_000_000)
    assert api_client.post(too_large + "/execution-draft").status_code == 409

    exact = save_plan(1_000_000)
    draft = api_client.post(exact + "/execution-draft")
    assert draft.status_code == 200
    confirmation = {"draft_id": draft.json()["draft_id"], "confirm": True}
    set_cashflow(3_500_000)
    response = api_client.post(exact + "/execute", json=confirmation)
    assert response.status_code == 409
    state = api_client.get(base + "/state").json()
    assert state["wallet_balance_vnd"] == 19_000_000
    assert state["active_plan"]["status"] == "DRAFT"

    set_cashflow(3_000_000)
    receipt = api_client.post(exact + "/execute", json=confirmation)
    assert receipt.status_code == 200
    assert receipt.json()["new_wallet_balance_vnd"] == 18_000_000

    next_plan = save_plan(2_000_000)
    assert api_client.post(next_plan + "/execution-draft").status_code == 409
    retry = api_client.post(first_plan + "/execute", json=first_confirmation)
    assert retry.status_code == 200
    assert retry.json() == first_receipt.json()
    assert api_client.get(base + "/state").json()["wallet_balance_vnd"] == 18_000_000

    now = datetime(2026, 11, 30, 17, 0, tzinfo=UTC)
    draft = api_client.post(next_plan + "/execution-draft")
    assert draft.status_code == 200
    receipt = api_client.post(
        next_plan + "/execute",
        json={"draft_id": draft.json()["draft_id"], "confirm": True},
    )
    assert receipt.status_code == 200
    assert receipt.json()["new_wallet_balance_vnd"] == 16_000_000


def test_http_confirmed_calendar_limits_drafts_and_rechecks_confirmation(api_client, db, monkeypatch):
    from datetime import date

    now = datetime(2026, 11, 15, 5, tzinfo=UTC)
    monkeypatch.setattr("app.services.execution_service.utc_now", lambda: now)
    monkeypatch.setattr("app.services.cashflow_service.planning_date", lambda: date(2026, 11, 15))
    session_id = "calendar-guard"
    base = f"/api/v1/planner/sessions/{session_id}"
    assert api_client.post(base + "/cashflow/analyze", json={
        "consent_granted": True, "persona_id": "tuan_kiet",
    }).status_code == 200
    assert api_client.post(base + "/cashflow/analyze", json={
        "consent_granted": False,
        "manual_cashflow": {
            "income_stable_vnd": 10_000_000,
            "expense_fixed_vnd": 5_000_000,
            "expense_var_avg_vnd": 3_000_000,
        },
    }).status_code == 200
    SandboxAdapter(db).account(session_id).available_balance_vnd = 4_000_000
    db.commit()
    plan = api_client.post(base + "/plan/solve", json={"goals": [{
        "goal_id": "g", "title": "Mục tiêu", "target_amount_vnd": 63_000_000,
        "horizon_months": 12,
    }]})
    assert plan.status_code == 200
    assert plan.json()["planned_monthly_vnd"] == 2_000_000
    plan_url = base + "/plan/" + plan.json()["plan_id"]
    rent_id = "manual-" + "a" * 32
    salary_id = "manual-" + "b" * 32

    def set_schedule(item_id, *, new=False, kind, name, amount, due_date, settled=False):
        response = api_client.put(base + "/cashflow/schedule", json={
            "month": "2026-11-01",
            "new_item_id" if new else "item_id": item_id,
            "entry": {
                "kind": kind, "name": name, "amount_vnd": amount,
                "due_date": due_date, "settled": settled,
            },
        })
        assert response.status_code == 200

    def get_capacity():
        response = api_client.get(base + "/state", params={"include_withdrawal_capacity": True})
        assert response.status_code == 200
        return response.json()["withdrawal_capacity"]

    assert get_capacity()["available_now_vnd"] == 2_000_000
    draft = api_client.post(plan_url + "/execution-draft")
    assert draft.status_code == 200
    confirmation = {"draft_id": draft.json()["draft_id"], "confirm": True}
    set_schedule(rent_id, new=True, kind="BILL", name="Tiền nhà", amount=5_000_000, due_date="2026-11-17")
    set_schedule(salary_id, new=True, kind="PAYDAY", name="Lương", amount=10_000_000, due_date="2026-11-20")

    capacity = get_capacity()
    assert capacity["available_now_vnd"] == 0
    assert capacity["remaining_monthly_vnd"] == 2_000_000
    assert capacity["baseline_shortfall_vnd"] == 1_000_000
    assert capacity["limiting_date"] == "2026-11-17"
    assert capacity["bills"] == [{"name": "Tiền nhà", "due_date": "2026-11-17", "amount_vnd": 5_000_000}]
    for response in (
        api_client.post(plan_url + "/execution-draft"),
        api_client.post(plan_url + "/execute", json=confirmation),
    ):
        assert response.status_code == 409
        assert response.json()["code"] == "WITHDRAWAL_SCHEDULE"
        assert all(text in response.json()["detail"] for text in ("17/11/2026", "3000000", "Tiền nhà"))
    assert api_client.get(base + "/state").json()["wallet_balance_vnd"] == 4_000_000
    assert db.scalar(select(func.count()).select_from(LedgerEntry)) == 0
    assert db.scalar(select(func.count()).select_from(ExecutionDraftRecord)) == 1
    db.rollback()

    set_schedule(salary_id, kind="PAYDAY", name="Lương", amount=10_000_000, due_date="2026-11-17")
    assert get_capacity()["available_now_vnd"] == 0  # Bills first on a shared date.
    set_schedule(salary_id, kind="PAYDAY", name="Lương", amount=10_000_000, due_date="2026-11-16")
    assert get_capacity()["available_now_vnd"] == 2_000_000
    set_schedule(salary_id, kind="PAYDAY", name="Lương", amount=10_000_000, due_date="2026-11-16", settled=True)
    assert get_capacity()["available_now_vnd"] == 2_000_000  # A legacy flag does not post salary.
    set_schedule(rent_id, kind="BILL", name="Tiền nhà", amount=5_000_000, due_date="2026-11-13")
    assert get_capacity()["limiting_date"] == "2026-11-15"  # Reserve an overdue unpaid bill now.
    for item_id in (salary_id, rent_id):
        api_client.post(base + "/cashflow/schedule/record", json={
            "month": "2026-11-01", "item_id": item_id,
        }).raise_for_status()
    assert get_capacity()["available_now_vnd"] == 2_000_000
    receipt = api_client.post(plan_url + "/execute", json=confirmation)
    assert receipt.status_code == 200
    assert receipt.json()["new_wallet_balance_vnd"] == 7_000_000

    set_schedule("manual-" + "c" * 32, new=True, kind="BILL", name="Tiền điện", amount=500_000,
                 due_date="2026-11-17")
    retry = api_client.post(plan_url + "/execute", json=confirmation)
    assert retry.status_code == 200
    assert retry.json() == receipt.json()
    assert api_client.get(base + "/state").json()["wallet_balance_vnd"] == 7_000_000


def test_ui_restores_only_the_pending_draft_for_the_active_plan():
    node = which("node")
    if node is None:
        pytest.skip("Node.js is required to exercise /test-ui JavaScript")
    checked = run(
        [node, "--test", str(Path(__file__).with_name("ui_restore.test.mjs"))],
        check=False,
        capture_output=True,
        encoding="utf-8",
        timeout=15,
    )
    assert checked.returncode == 0, checked.stdout + checked.stderr


def test_emergency_reserve_never_counts_as_goal_progress(db):
    cashflow = CashflowService(db).configure(
        "a", CashflowAnalyzeRequest(consent_granted=True, persona_id="minh_anh")
    )
    cashflow = review_service_history(CashflowService(db), "a", cashflow)
    goals = [
        SolverGoal(
            goal_id="bike", title="Xe", target_amount_vnd=45_000_000, horizon_months=12
        )
    ]
    simulation, contributions = PortfolioSolver().solve_with_details(cashflow, goals, 5)
    plan = PlannerMemoryStore(db).save_plan(
        "a",
        expected_active_plan_id=None,
        goals=goals,
        simulation=simulation,
        goal_contributions=contributions,
    )
    db.commit()
    draft = draft_for(db, plan.plan_id)
    ExecutionService(db).execute(
        "a", plan.plan_id, PlanExecuteRequest(draft_id=draft.draft_id, confirm=True)
    )
    db.commit()
    assert contributions["__emergency_fund__"] > 0
    assert ExecutionService(db).state("a").active_plan.progress_ratio == pytest.approx(
        contributions["bike"] / 45_000_000
    )


@pytest.mark.parametrize("persona", ["minh_anh", "tuan_kiet"])
def test_contract_only_plan_restores_exact_multigoal_progress_from_saved_snapshot(
    db, api_client, persona
):
    profile = CashflowService(db).configure(
        "a", CashflowAnalyzeRequest(consent_granted=True, persona_id=persona)
    )
    save_session_suitability_cap(db, "a", 5)
    profile = review_service_history(CashflowService(db), "a", profile)
    goals = [
        SolverGoal(
            goal_id="bike",
            title="Xe",
            target_amount_vnd=45_000_000,
            horizon_months=12,
            priority="HIGH",
            existing_savings_vnd=1_000_000,
        ),
        SolverGoal(
            goal_id="course",
            title="Khóa học",
            target_amount_vnd=12_000_000,
            horizon_months=12,
            priority="LOW",
        ),
    ]
    solver = PortfolioSolver()
    simulation = solver.solve(profile, goals, 5, budget_override_vnd=2_000_000)
    _, expected = solver.solve_with_details(
        profile, goals, 5, budget_override_vnd=2_000_000
    )
    plan = PlannerMemoryStore(db).save_plan(
        "a", expected_active_plan_id=None, goals=goals, simulation=simulation
    )
    db.commit()
    record = db.get(FinancialPlan, plan.plan_id)
    assert record.goal_contributions_json == {}
    draft = draft_for(db, plan.plan_id)
    ExecutionService(db).execute(
        "a", plan.plan_id, PlanExecuteRequest(draft_id=draft.draft_id, confirm=True)
    )
    db.commit()
    assert record.goal_contributions_json == expected

    # A previously executed plan may still have an empty attribution map.
    record.goal_contributions_json = {}
    db.commit()
    response = api_client.get("/api/v1/planner/sessions/a/state")
    assert response.status_code == 200
    assert response.json()["active_plan"]["progress_ratio"] == pytest.approx(
        (1_000_000 + expected["bike"] + expected["course"]) / 57_000_000
    )


def test_revised_initial_savings_do_not_use_unexecuted_v1_baseline(db, api_client):
    original_id, goals, _, _ = prepare(db, initial=1_000_000)
    revised_goals = [goals[0].model_copy(update={"existing_savings_vnd": 10_000_000})]
    simulation, contributions = PortfolioSolver().solve_with_details(
        CashflowService(db).analyze("a"), revised_goals, 3
    )
    new_plan = PlannerMemoryStore(db).save_plan(
        "a",
        expected_active_plan_id=original_id,
        goals=revised_goals,
        simulation=simulation,
        goal_contributions=contributions,
    )
    db.commit()
    assert api_client.get("/api/v1/planner/sessions/a/state").json()["active_plan"][
        "progress_ratio"
    ] == pytest.approx(10_000_000 / 63_000_000)
    draft = draft_for(db, new_plan.plan_id)
    ExecutionService(db).execute(
        "a", new_plan.plan_id, PlanExecuteRequest(draft_id=draft.draft_id, confirm=True)
    )
    db.commit()
    assert api_client.get("/api/v1/planner/sessions/a/state").json()["active_plan"][
        "progress_ratio"
    ] == pytest.approx((10_000_000 + contributions["g"]) / 63_000_000)
    assert (
        db.get(FinancialPlan, original_id).goals_json[0]["existing_savings_vnd"]
        == 1_000_000
    )


@pytest.mark.parametrize("amount", [0, -1, 1.0, True, "100000", 2**63])
def test_simulation_rejects_invalid_money_without_writes(
    db, db_engine, api_client, amount
):
    prepare(db)
    response = api_client.post(
        "/api/v1/planner/sessions/a/sandbox/transactions/simulate",
        json={"direction": "OUTFLOW", "amount_vnd": amount},
    )
    assert response.status_code == 422
    with Session(db_engine) as fresh:
        assert SandboxAdapter(fresh).wallet_balance("a") == 20_000_000
        assert fresh.scalar(select(func.count()).select_from(LedgerEntry)) == 0


def test_policy_change_revoked_consent_and_disabled_wallet_block_execution(db):
    plan_id, _, _, _ = prepare(db)
    draft = draft_for(db, plan_id)
    service = ExecutionService(db)
    service.policy.version = "future-policy"
    request = PlanExecuteRequest(draft_id=draft.draft_id, confirm=True)
    with pytest.raises(PlanVersionConflictError, match="Policy"):
        service.execute("a", plan_id, request)
    db.rollback()
    CashflowService(db).configure("a", CashflowAnalyzeRequest())
    db.commit()
    from app.services.planner_contracts import CashflowNotConfiguredError

    with pytest.raises(CashflowNotConfiguredError):
        ExecutionService(db).execute("a", plan_id, request)
    db.rollback()
    CashflowService(db).configure(
        "a", CashflowAnalyzeRequest(persona_id="tuan_kiet", consent_granted=True)
    )
    review_service_history(CashflowService(db), "a", CashflowService(db).analyze("a"))
    SandboxAdapter(db).account("a").enabled = False
    db.commit()
    with pytest.raises(LookupError):
        ExecutionService(db).execute("a", plan_id, request)
    db.rollback()
    assert db.scalar(select(func.count()).select_from(LedgerEntry)) == 0


def test_preview_of_existing_plan_and_failed_simulation_leave_state_unchanged(
    db, db_engine, api_client
):
    plan_id, goals, _, _ = prepare(db)
    before = api_client.get("/api/v1/planner/sessions/a/state").json()
    preview = api_client.post(
        "/api/v1/planner/sessions/a/plan/solve",
        json={
            "goals": [g.model_dump(mode="json") for g in goals],
            "preview": True,
            "monthly_budget_override_vnd": 100_000,
        },
    )
    assert (
        preview.status_code == 200 and preview.json()["planned_monthly_vnd"] <= 100_000
    )
    assert api_client.get("/api/v1/planner/sessions/a/state").json() == before
    failed = api_client.post(
        "/api/v1/planner/sessions/a/sandbox/transactions/simulate",
        json={"direction": "OUTFLOW", "amount_vnd": 20_000_001},
    )
    assert failed.status_code == 400
    assert api_client.get("/api/v1/planner/sessions/a/state").json() == before
    with Session(db_engine) as fresh:
        assert fresh.get(FinancialPlan, plan_id).is_active is True
        assert (
            fresh.scalar(
                select(func.count())
                .select_from(Transaction)
                .where(Transaction.status == "SUCCESS")
            )
            == 0
        )


def test_execution_migration_downgrade_preserves_executed_ledger_and_wallet(
    db, db_engine
):
    from pathlib import Path

    from alembic.config import Config
    from sqlalchemy import inspect

    from alembic import command

    plan_id, _, _, _ = prepare(db)
    draft = draft_for(db, plan_id)
    receipt = ExecutionService(db).execute(
        "a", plan_id, PlanExecuteRequest(draft_id=draft.draft_id, confirm=True)
    )
    db.commit()
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    with db_engine.begin() as connection:
        config.attributes["connection"] = connection
        command.downgrade(config, "0003_cashflow_sources")
    assert "execution_drafts" not in inspect(db_engine).get_table_names()
    with Session(db_engine) as fresh:
        assert (
            SandboxAdapter(fresh).wallet_balance("a") == receipt.new_wallet_balance_vnd
        )
        assert fresh.scalar(select(func.count()).select_from(LedgerEntry)) == 2 * len(draft.transfers)
        assert (
            fresh.scalar(
                select(func.count())
                .select_from(AuditEvent)
                .where(AuditEvent.event_type == "PLAN_EXECUTED")
            )
            == 1
        )
    with db_engine.begin() as connection:
        config.attributes["connection"] = connection
        command.upgrade(config, "head")


@pytest.mark.parametrize(
    "contributions", [{"unknown": 1}, {"g": True}, {"g": -1}, {"g": 1}]
)
def test_invalid_progress_attribution_cannot_replace_active_plan(db, contributions):
    plan_id, goals, simulation, _ = prepare(db)
    with pytest.raises(ValueError):
        PlannerMemoryStore(db).save_plan(
            "a",
            expected_active_plan_id=plan_id,
            goals=goals,
            simulation=simulation,
            goal_contributions=contributions,
        )
    assert db.get(FinancialPlan, plan_id).is_active is True
def test_shock_proposal_keeps_named_goal_and_requires_confirmation(api_client):
    root = "/api/v1/planner/sessions/shock-priority"
    state_path = root + "/state?include_withdrawal_capacity=true"
    reviewed_history(api_client, root + "/cashflow/analyze", json={
        "consent_granted": True, "persona_id": "thao_vy",
    }).raise_for_status()
    plan = api_client.post(root + "/plan/solve", json={"goals": [
        {"goal_id": "jp", "title": "Đi Nhật", "target_amount_vnd": 50_000_000, "horizon_months": 12},
        {"goal_id": "house", "title": "Mua nhà", "target_amount_vnd": 400_000_000, "horizon_months": 60},
    ]}).raise_for_status().json()
    before = api_client.get(state_path).raise_for_status().json()
    result = api_client.post(root + "/plan/generate", json={
        "raw_text": "Tháng này mình phát sinh thêm 3 triệu tiền chi tiêu. Đừng làm ảnh hưởng mục tiêu đi Nhật nhé.",
        "preview": True,
    }).raise_for_status().json()
    assert result["status"] == "PREVIEW"
    proposal = result["installment_proposal"]
    assert proposal["protected_goal_id"] == "jp"
    changes = {change["goal_id"]: change for change in proposal["changes"]}
    assert changes["jp"]["previous_vnd"] == changes["jp"]["proposed_vnd"] > 0
    assert changes["house"]["proposed_vnd"] < changes["house"]["previous_vnd"]
    assert proposal["proposed_total_vnd"] <= proposal["available_now_vnd"] == 3_000_000
    after = api_client.get(state_path).raise_for_status().json()
    assert after["wallet_balance_vnd"] == before["wallet_balance_vnd"]
    assert after["active_plan"] == before["active_plan"]
    assert after["installment_proposal"] == proposal
    prefix = root + "/plan/" + plan["plan_id"]
    draft = api_client.post(prefix + "/execution-draft", params={
        "proposal_id": proposal["proposal_id"],
    }).raise_for_status().json()
    assert draft["total_vnd"] == proposal["proposed_total_vnd"]
    assert api_client.post(prefix + "/execute", json={"draft_id": draft["draft_id"], "confirm": False}).status_code == 422
    receipt = api_client.post(prefix + "/execute", json={"draft_id": draft["draft_id"], "confirm": True}).raise_for_status().json()
    assert receipt["debited_wallet_vnd"] == draft["total_vnd"]
    assert api_client.post(prefix + "/execute", json={"draft_id": draft["draft_id"], "confirm": True}).json() == receipt
    final = api_client.get(state_path).raise_for_status().json()["active_plan"]
    assert final["version"] == before["active_plan"]["version"]
    assert final["simulation"] == before["active_plan"]["simulation"]


def test_recorded_outflow_proposes_a_review_and_invalidates_the_old_draft(api_client):
    root = "/api/v1/planner/sessions/recorded-shock"
    reviewed_history(api_client, root + "/cashflow/analyze", json={
        "consent_granted": True, "persona_id": "thao_vy",
    }).raise_for_status()
    plan = api_client.post(root + "/plan/solve", json={"goals": [
        {"goal_id": "jp", "title": "Đi Nhật", "target_amount_vnd": 80_000_000, "horizon_months": 12, "priority": "HIGH"},
    ]}).raise_for_status().json()
    tx = {"direction": "OUTFLOW", "amount_vnd": 3_000_000, "one_off": True, "memo": "chi tiêu phát sinh"}
    result = api_client.post(root + "/sandbox/transactions/simulate", json=tx).raise_for_status().json()
    proposal = result["installment_proposal"]
    assert proposal["protected_goal_id"] == "jp"
    assert proposal["available_now_vnd"] == 3_000_000
    prefix = root + "/plan/" + plan["plan_id"]
    draft = api_client.post(prefix + "/execution-draft", params={
        "proposal_id": proposal["proposal_id"],
    }).raise_for_status().json()
    api_client.post(root + "/sandbox/transactions/simulate", json={**tx, "amount_vnd": 1_000_000}).raise_for_status()
    assert api_client.post(prefix + "/execute", json={
        "draft_id": draft["draft_id"], "confirm": True,
    }).status_code == 409
