from datetime import date

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import (
    Account,
    CashflowTransactionMeta,
    ConsentRecord,
    LedgerEntry,
    Transaction,
)
from app.schemas.planner import (
    CashflowAnalyzeRequest,
    CashflowCategory,
    CashflowTransactionOverride,
    SimulateTransactionRequest,
)
from app.services.cashflow_service import CashflowService
from app.services.ledger_service import InsufficientFundsError, LedgerService
from app.services.planner_contracts import CashflowNotConfiguredError
from app.services.sandbox_adapter import SandboxAdapter, parse_cashflow_csv

TODAY = date(2026, 11, 26)


def history(incomes=(10_000_000,) * 3, fixed=3_000_000, variable=2_000_000):
    rows = []
    for month, income in zip((9, 10, 11), incomes, strict=True):
        if income:
            rows.append(
                CashflowTransactionOverride(
                    date=date(2026, month, 1),
                    direction="INFLOW",
                    amount_vnd=income,
                    memo="luong",
                )
            )
        if fixed:
            rows.append(
                CashflowTransactionOverride(
                    date=date(2026, month, 2),
                    direction="OUTFLOW",
                    amount_vnd=fixed,
                    memo="tien nha",
                )
            )
        if variable:
            rows.append(
                CashflowTransactionOverride(
                    date=date(2026, month, 3),
                    direction="OUTFLOW",
                    amount_vnd=variable,
                    memo="shopee",
                )
            )
    return rows


def configure(db, rows, **kwargs):
    service = CashflowService(db, today=TODAY, **kwargs)
    result = service.configure(
        "a", CashflowAnalyzeRequest(consent_granted=True, override_transactions=rows)
    )
    return service, result


@pytest.mark.parametrize(
    ("persona", "income", "fixed", "variable", "safe", "volatile", "ef"),
    [
        ("minh_anh", 13_000_000, 5_500_000, 5_500_000, 2_000_000, False, 0),
        ("tuan_kiet", 26_000_000, 9_000_000, 7_000_000, 10_000_000, False, 45_000_000),
        ("thao_vy", 15_000_000, 5_000_000, 4_000_000, 6_000_000, True, 0),
    ],
)
def test_three_personas_are_computed_and_seed_is_idempotent(
    db, persona, income, fixed, variable, safe, volatile, ef
):
    service = CashflowService(db, today=TODAY)
    request = CashflowAnalyzeRequest(persona_id=persona, consent_granted=True)
    result = service.configure("a", request)
    assert (
        result.income_stable_vnd,
        result.expense_fixed_vnd,
        result.expense_var_avg_vnd,
        result.safe_surplus_vnd,
        result.volatility_flag,
        result.emergency_fund.current_vnd,
    ) == (income, fixed, variable, safe, volatile, ef)
    before = db.scalar(select(func.count()).select_from(Transaction))
    assert service.configure("a", request) == result
    assert db.scalar(select(func.count()).select_from(Transaction)) == before == 16
    if persona == "tuan_kiet":
        assert result.leaks == []
        assert [item.amount_vnd for item in result.uncategorized_review_items] == [
            4_000_000
        ]
    assert (
        db.scalar(
            select(func.count())
            .select_from(CashflowTransactionMeta)
            .where(CashflowTransactionMeta.category == "INTERNAL_TRANSFER")
        )
        == 1
    )


@pytest.mark.parametrize(
    ("incomes", "stable", "volatile"),
    [
        ((7_000_000, 8_000_000, 9_000_000), 8_000_000, True),  # BR-01: exactly 25% triggers volatility_flag
        ((6_999_999, 8_000_000, 9_000_001), 8_000_000, True),
        ((0, 0, 0), 0, False),
        ((10_000_000, 0, 10_000_000), 10_000_000, True),
        ((10_000_001, 10_000_002, 10_000_002), 10_000_002, False),
    ],
)
def test_income_threshold_missing_month_zero_and_integer_mean(
    db, incomes, stable, volatile
):
    _, result = configure(db, history(incomes))
    assert result.income_stable_vnd == stable
    assert result.volatility_flag is volatile
    raw_safe = max(0, stable - 5_000_000)
    step = 50_000 if 0 < raw_safe < 3_000_000 else 100_000
    assert result.safe_surplus_vnd == raw_safe // step * step


def test_worst_month_shock_rounding_and_oneoff_income(db):
    rows = history(incomes=(10_099_999,) * 3)
    rows += [
        CashflowTransactionOverride(
            date=TODAY, direction="OUTFLOW", amount_vnd=100_001, memo="concert"
        ),
        CashflowTransactionOverride(
            date=TODAY, direction="INFLOW", amount_vnd=50_000_000, memo="thuong du an"
        ),
    ]
    service, result = configure(db, rows)
    assert result.income_stable_vnd == 10_099_999
    assert result.expense_var_avg_vnd == 2_033_334
    assert result.safe_surplus_vnd == 5_000_000
    assert service.analyze("a", shock_amount_vnd=123_456).safe_surplus_vnd == 4_900_000
    assert service.analyze("a", shock_amount_vnd=50_000_000).safe_surplus_vnd == 0
    assert service.analyze("a") == result  # shock is hypothetical, never persisted


def test_consent_denial_manual_precedence_revoke_and_restart(db, monkeypatch):
    service = CashflowService(db, today=TODAY)

    def forbidden(*args, **kwargs):
        raise AssertionError("Denied/manual flow accessed wallet history")

    monkeypatch.setattr(service.adapter, "history", forbidden)
    monkeypatch.setattr(service.adapter, "bucket_balances", forbidden)
    assert (
        service.configure("a", CashflowAnalyzeRequest()).status
        == "MANUAL_CASHFLOW_REQUIRED"
    )
    with pytest.raises(CashflowNotConfiguredError):
        service.analyze("a")
    manual = {
        "income_stable_vnd": 9_999_999,
        "expense_fixed_vnd": 3_000_000,
        "expense_var_avg_vnd": 2_000_000,
    }
    denied_manual = service.configure(
        "a", CashflowAnalyzeRequest(manual_cashflow=manual, consent_granted=False)
    )
    assert denied_manual.safe_surplus_vnd == 4_900_000
    assert denied_manual.emergency_fund.current_vnd == 0
    monkeypatch.undo()
    monkeypatch.setattr(service.adapter, "history", forbidden)
    result = service.configure(
        "a", CashflowAnalyzeRequest(manual_cashflow=manual, consent_granted=True)
    )
    assert result.safe_surplus_vnd == 4_900_000
    db.commit()
    with Session(db.bind) as fresh:
        assert CashflowService(fresh).analyze("a") == result
    service.configure("a", CashflowAnalyzeRequest())
    with pytest.raises(CashflowNotConfiguredError):
        service.analyze("a")
    assert db.scalar(select(func.count()).select_from(Account)) == 0


def test_leak_thresholds_and_non_overlapping_suggested_cuts(db):
    service, result = configure(db, history(variable=1_500_000))
    assert result.leaks == []  # exactly 15% is not over threshold
    leaks = service._leaks(
        10_000_000,
        {
            CashflowCategory.EXPENSE_DINING: 1_200_000,
            CashflowCategory.EXPENSE_SHOPPING: 1_200_000,
            CashflowCategory.EXPENSE_OTHER: 1_200_001,
        },
    )
    assert sum(item.suggested_cut_vnd for item in leaks) == 100_001  # total-only >35%
    leaks = service._leaks(
        10_000_000,
        {
            CashflowCategory.EXPENSE_DINING: 3_000_000,
            CashflowCategory.EXPENSE_SHOPPING: 4_000_000,
        },
    )
    assert (
        sum(item.suggested_cut_vnd for item in leaks) == 4_000_000
    )  # no double counting
    assert all(0 < item.suggested_cut_vnd <= item.monthly_avg_vnd for item in leaks)
    assert all(
        item.ratio == 0.0
        for item in service._leaks(0, {CashflowCategory.EXPENSE_OTHER: 1_000_000})
    )


def test_single_llm_batch_invalid_labels_low_confidence_and_empty_memo(db):
    rows = history()
    rows += [
        CashflowTransactionOverride(
            date=TODAY, direction="OUTFLOW", amount_vnd=amount, memo=memo
        )
        for amount, memo in [
            (600_000, "ambiguous a"),
            (700_000, "ambiguous b"),
            (800_000, "ambiguous c"),
            (900_000, ""),
            (1_000_000, "ambiguous d"),
        ]
    ]
    calls = []

    def categorize(items):
        calls.append(items)
        answers = [
            ("EXPENSE_OTHER", 0.7),
            ("EXPENSE_SHOPPING", 0.69),
            ("INCOME_STABLE", 1.0),
            ("EXPENSE_OTHER", float("nan")),
        ]
        return {
            item.tx_id: answers[int(ord(item.memo[-1]) - ord("a"))] for item in items
        }

    service, result = configure(db, rows, categorizer=categorize)
    assert len(calls) == 1 and len(calls[0]) == 4
    assert all(item.memo for item in calls[0])
    assert result.expense_var_avg_vnd == 3_333_334
    assert result.safe_surplus_vnd == 3_600_000
    assert len(result.uncategorized_review_items) == 3
    service.analyze("a")
    assert len(calls) == 2
    assert {row.memo for row in calls[1]} == {
        "ambiguous b",
        "ambiguous c",
        "ambiguous d",
    }


def test_llm_retries_cached_unknown_without_overwriting_user_or_blank_memos(db):
    rows = history() + [
        CashflowTransactionOverride(
            date=TODAY, direction=direction, amount_vnd=amount, memo=memo
        )
        for direction, amount, memo in [
            ("OUTFLOW", 600_000, "ambiguous"),
            ("OUTFLOW", 700_000, "user choice"),
            ("OUTFLOW", 800_000, ""),
            ("INFLOW", 20_000_000, "unknown income"),
        ]
    ]
    _, before = configure(db, rows)
    assert {item.memo for item in before.uncategorized_review_items} == {
        "ambiguous",
        "user choice",
        "",
    }
    meta = db.scalar(
        select(CashflowTransactionMeta)
        .join(Transaction)
        .where(Transaction.memo == "user choice")
    )
    meta.user_overridden = True
    db.commit()
    batches = []

    def categorize(items):
        batches.append({item.memo for item in items})
        return {
            item.tx_id: (
                "EXPENSE_FIXED" if item.direction == "OUTFLOW" else "INCOME_ONEOFF",
                0.9,
            )
            for item in items
        }

    with Session(db.bind) as fresh:
        service = CashflowService(fresh, today=TODAY, categorizer=categorize)
        after = service.analyze("a")
        assert service.analyze("a") == after
        assert after.expense_fixed_vnd == before.expense_fixed_vnd + 200_000
        assert after.income_stable_vnd == before.income_stable_vnd
        assert {item.memo for item in after.uncategorized_review_items} == {
            "user choice",
            "",
        }
    assert batches == [{"ambiguous", "unknown income"}]


@pytest.mark.parametrize(
    ("variable", "cut"), [(2_000_000, 0), (3_500_000, 0), (3_500_001, 1)]
)
def test_manual_leaks_use_aggregate_threshold(db, variable, cut):
    result = CashflowService(db, today=TODAY).configure(
        "a",
        CashflowAnalyzeRequest(
            manual_cashflow={
                "income_stable_vnd": 10_000_000,
                "expense_fixed_vnd": 1_000_000,
                "expense_var_avg_vnd": variable,
            }
        ),
    )
    assert len(result.leaks) == bool(cut)
    assert sum(leak.suggested_cut_vnd for leak in result.leaks) == cut


def test_reconfigure_preserves_conversation_and_selected_custom_import(db):
    service, original = configure(db, history())
    consent = db.scalar(select(ConsentRecord))
    config = {
        "conversation_summary": "Mục tiêu",
        "pending_clarification": {"kind": "goal"},
    }
    consent.configuration_json = {**consent.configuration_json, **config}
    count = db.scalar(select(func.count()).select_from(Transaction))
    assert (
        service.configure("a", CashflowAnalyzeRequest()).status
        == "MANUAL_CASHFLOW_REQUIRED"
    )
    assert (
        service.configure(
            "a", CashflowAnalyzeRequest(consent_granted=True, persona_id="tuan_kiet")
        )
        == original
    )
    assert db.scalar(select(func.count()).select_from(Transaction)) == count
    assert service.adapter.wallet_balance("a") == 0
    assert all(
        consent.configuration_json[key] == value for key, value in config.items()
    )


def test_persona_does_not_replace_existing_custom_wallet_activity(db):
    service = CashflowService(db, today=TODAY)
    service.adapter.record_transaction(
        "a",
        SimulateTransactionRequest(
            direction="INFLOW", amount_vnd=123_456, memo="bonus"
        ),
    )
    service.configure(
        "a", CashflowAnalyzeRequest(consent_granted=True, persona_id="tuan_kiet")
    )
    assert service.adapter.wallet_balance("a") == 123_456
    assert db.scalar(select(func.count()).select_from(Transaction)) == 1


def test_llm_failure_falls_back_to_safe_unknown(db):
    def broken(items):
        raise TimeoutError("LLM offline")

    rows = history() + [
        CashflowTransactionOverride(
            date=TODAY, direction="OUTFLOW", amount_vnd=3_000_000, memo="XYZ"
        )
    ]
    _, result = configure(db, rows, categorizer=broken)
    assert result.safe_surplus_vnd == 4_000_000
    assert result.uncategorized_review_items[0].amount_vnd == 3_000_000


def test_import_batches_do_not_duplicate_or_fund_wallet_and_sessions_are_isolated(db):
    service, a = configure(db, history())
    count = db.scalar(select(func.count()).select_from(Transaction))
    assert (
        service.configure(
            "a",
            CashflowAnalyzeRequest(
                consent_granted=True, override_transactions=history()
            ),
        )
        == a
    )
    assert db.scalar(select(func.count()).select_from(Transaction)) == count
    assert service.adapter.wallet_balance("a") == 0
    b = service.configure(
        "b",
        CashflowAnalyzeRequest(
            consent_granted=True, override_transactions=history((20_000_000,) * 3)
        ),
    )
    assert b.safe_surplus_vnd == 15_000_000
    assert service.analyze("a") == a
    changed = history((12_000_000,) * 3)
    assert (
        service.configure(
            "a",
            CashflowAnalyzeRequest(consent_granted=True, override_transactions=changed),
        ).safe_surplus_vnd
        == 7_000_000
    )


@pytest.mark.parametrize(
    "content",
    [
        "date,direction,amount_vnd,memo\n",
        "date,amount_vnd,direction,memo\n2026-11-01,1,INFLOW,x",
        "date,direction,amount_vnd,memo\n2026-11-01,INFLOW,1.0,x",
        "date,direction,amount_vnd,memo\n2026-11-01,OUTFLOW,-1,x",
        "date,direction,amount_vnd,memo\n2026-11-01,INFLOW,0,x",
        "date,direction,amount_vnd,memo\ninvalid,INFLOW,10,x",
        "date,direction,amount_vnd,memo\n2026-11-01,INFLOW,10",
        "date,direction,amount_vnd,memo\n2026-11-01,INFLOW,10,x,extra",
    ],
)
def test_csv_rejects_malformed_inputs(content):
    with pytest.raises(ValueError):
        parse_cashflow_csv(content)


def test_csv_bom_quoted_memos_future_dates_and_api(db, api_client):
    parsed = parse_cashflow_csv(
        '\ufeffdate,direction,amount_vnd,memo\n2026-11-01,INFLOW,10000000,"Luong, tháng 11"'
    )
    assert parsed[0].memo == "Luong, tháng 11"
    service = CashflowService(db, today=TODAY)
    with pytest.raises(ValueError, match="future"):
        service.configure(
            "a",
            CashflowAnalyzeRequest(
                consent_granted=True,
                override_transactions=[
                    CashflowTransactionOverride(
                        date=date(2026, 11, 27), direction="INFLOW", amount_vnd=1
                    )
                ],
            ),
        )
    path = "/api/v1/planner/sessions/csv/cashflow/import-csv"
    content = "date,direction,amount_vnd,memo\n2026-11-01,INFLOW,10000000,luong"
    assert (
        api_client.post(
            path, content=content, headers={"content-type": "text/csv"}
        ).status_code
        == 403
    )
    assert (
        api_client.post(
            path + "?consent_granted=true",
            content=content,
            headers={"content-type": "text/csv"},
        ).status_code
        == 200
    )
    invalid = api_client.post(
        path + "?consent_granted=true",
        content=content.replace("2026-11-01", "not-a-date"),
        headers={"content-type": "text/csv"},
    )
    assert invalid.status_code == 422


def test_internal_value_error_is_not_misreported_as_bad_cashflow_input(
    api_client, monkeypatch
):
    path = "/api/v1/planner/sessions/domain-errors/cashflow/analyze"
    invalid = api_client.post(
        path, json={"consent_granted": True, "persona_id": "missing"}
    )
    assert invalid.status_code == 422
    assert invalid.json()["detail"] == "Unknown persona"

    def broken(*args, **kwargs):
        raise ValueError("Internal classifier state")

    monkeypatch.setattr(CashflowService, "configure", broken)
    with pytest.raises(ValueError, match="Internal classifier state"):
        api_client.post(path, json={"consent_granted": True})


def test_ledger_balanced_insufficient_funds_retry_and_cross_session(db):
    adapter = SandboxAdapter(db)
    income = SimulateTransactionRequest(
        direction="INFLOW", amount_vnd=5_000_000, memo="salary"
    )
    tx = adapter.record_transaction("a", income, key="income")
    assert adapter.record_transaction("a", income, key="income").id == tx.id
    assert adapter.wallet_balance("a") == 5_000_000
    entries = db.scalars(
        select(LedgerEntry).where(LedgerEntry.transaction_id == tx.id)
    ).all()
    assert (
        sum(e.amount_vnd * (1 if e.direction == "CREDIT" else -1) for e in entries) == 0
    )
    with pytest.raises(InsufficientFundsError):
        adapter.record_transaction(
            "a", SimulateTransactionRequest(direction="OUTFLOW", amount_vnd=5_000_001)
        )
    assert adapter.wallet_balance("a") == 5_000_000
    foreign = adapter.account("b")
    with pytest.raises(LookupError):
        LedgerService.execute_transfer(db, "a", adapter.account("a").id, foreign.id, 1)
    with pytest.raises(ValueError, match="Idempotency"):
        adapter.record_transaction(
            "a",
            SimulateTransactionRequest(direction="INFLOW", amount_vnd=1),
            key="income",
        )


@pytest.mark.parametrize("shock", [-1, 1.0, True, "100000"])
def test_service_rejects_invalid_money(db, shock):
    service, _ = configure(db, history())
    with pytest.raises(ValueError):
        service.analyze("a", shock)


def test_month_rollover_stale_history_empty_history_and_bad_persona(db):
    service = CashflowService(db, today=date(2027, 1, 1))
    with pytest.raises(ValueError, match="Unknown persona"):
        service.configure(
            "a", CashflowAnalyzeRequest(consent_granted=True, persona_id="missing")
        )
    result = service.configure(
        "b", CashflowAnalyzeRequest(consent_granted=True, persona_id="minh_anh")
    )
    assert result.safe_surplus_vnd == 2_000_000
    _, stale = configure(
        db,
        [
            CashflowTransactionOverride(
                date=date(2025, 1, 1),
                direction="INFLOW",
                amount_vnd=99_000_000,
                memo="luong",
            )
        ],
    )
    assert stale.income_stable_vnd == stale.safe_surplus_vnd == 0
    with pytest.raises(CashflowNotConfiguredError):
        service.analyze("never-configured")


def test_ledger_exact_balance_disabled_self_and_overflow(db):
    adapter = SandboxAdapter(db)
    wallet = adapter.account("a")
    wallet.available_balance_vnd = 500_000
    adapter.record_transaction(
        "a", SimulateTransactionRequest(direction="OUTFLOW", amount_vnd=500_000)
    )
    assert adapter.wallet_balance("a") == 0
    with pytest.raises(ValueError, match="differ"):
        LedgerService.execute_transfer(db, "a", wallet.id, wallet.id, 1)
    clearing = adapter.account("a", "INTERNAL_SETTLEMENT")
    wallet.enabled = False
    db.flush()
    with pytest.raises(LookupError):
        adapter.record_transaction(
            "a", SimulateTransactionRequest(direction="INFLOW", amount_vnd=1)
        )
    wallet.enabled = True
    wallet.available_balance_vnd = 2**63 - 1
    db.flush()
    with pytest.raises(ValueError, match="BIGINT"):
        adapter.record_transaction(
            "a", SimulateTransactionRequest(direction="INFLOW", amount_vnd=1)
        )
    with pytest.raises(ValueError):
        LedgerService.execute_transfer(db, "a", clearing.id, wallet.id, 2**63)


def test_recurring_ambiguous_memo_is_fixed_before_llm_but_blank_memo_stays_unknown(db):
    rows = history(fixed=0)
    for month, amount in [(9, 1_000_000), (10, 1_050_000), (11, 1_000_000)]:
        rows.append(
            CashflowTransactionOverride(
                date=date(2026, month, 5),
                direction="OUTFLOW",
                amount_vnd=amount,
                memo="CK CO HOA",
            )
        )
        rows.append(
            CashflowTransactionOverride(
                date=date(2026, month, 5),
                direction="OUTFLOW",
                amount_vnd=600_000,
                memo="",
            )
        )

    calls = []

    def unexpected(items):
        calls.append(items)
        raise AssertionError("Recurring and blank memos should not need an LLM")

    _, result = configure(db, rows, categorizer=unexpected)
    assert calls == []
    assert result.expense_fixed_vnd == 1_016_667
    assert result.expense_var_avg_vnd == 2_600_000
    assert len(result.uncategorized_review_items) == 3


def test_vietnam_calendar_date_at_midnight_and_year_rollover():
    from datetime import UTC, datetime

    from app.services.sandbox_adapter import planning_date

    assert planning_date(datetime(2026, 12, 31, 16, 59, 59, tzinfo=UTC)) == date(
        2026, 12, 31
    )
    assert planning_date(datetime(2026, 12, 31, 17, 0, 0, tzinfo=UTC)) == date(
        2027, 1, 1
    )


def test_history_window_and_dates_use_vietnam_midnight_on_both_databases(db):
    from datetime import UTC, datetime

    adapter = SandboxAdapter(db)
    adapter.record_transaction(
        "a", SimulateTransactionRequest(direction="INFLOW", amount_vnd=100)
    )
    first = adapter.record_transaction(
        "a", SimulateTransactionRequest(direction="OUTFLOW", amount_vnd=1)
    )
    second = adapter.record_transaction(
        "a", SimulateTransactionRequest(direction="OUTFLOW", amount_vnd=2)
    )
    third = adapter.record_transaction(
        "a", SimulateTransactionRequest(direction="OUTFLOW", amount_vnd=3)
    )
    first.created_at = datetime(2026, 10, 31, 17, 0, 0, tzinfo=UTC)
    second.created_at = datetime(2026, 11, 1, 16, 59, 59, tzinfo=UTC)
    third.created_at = datetime(2026, 11, 1, 17, 0, 0, tzinfo=UTC)
    db.flush()
    observed = adapter.history("a", date(2026, 11, 1), date(2026, 11, 1))
    assert {row.tx_id for row in observed} == {first.id, second.id}
    assert {row.date for row in observed} == {date(2026, 11, 1)}


def test_oneoff_outflow_and_manual_ef_balance_and_expanded_vietnamese_keywords(db):
    from app.services.sandbox_service import SandboxService

    # Use the same live clock as SandboxService and its newly recorded transaction.
    CashflowService(db).configure(
        "shock", CashflowAnalyzeRequest(consent_granted=True, persona_id="minh_anh")
    )
    shocked = SandboxService(db).simulate_transaction(
        "shock",
        SimulateTransactionRequest(
            direction="OUTFLOW", amount_vnd=3_000_000, memo="CK mua ve concert"
        ),
    )
    assert shocked.updated_cashflow.expense_var_avg_vnd == 6_500_000
    assert shocked.updated_cashflow.safe_surplus_vnd == 1_000_000

    manual_service = CashflowService(db, today=TODAY)
    adapter = SandboxAdapter(db)
    adapter.account("manual-ef", "TUI_THAN_TAI").available_balance_vnd = 4_500_000
    manual_res = manual_service.configure(
        "manual-ef",
        CashflowAnalyzeRequest(
            consent_granted=True,
            manual_cashflow={
                "income_stable_vnd": 15_000_000,
                "expense_fixed_vnd": 5_000_000,
                "expense_var_avg_vnd": 3_000_000,
            },
        ),
    )
    assert manual_res.emergency_fund.current_vnd == 4_500_000
    assert manual_res.emergency_fund.target_vnd == 15_000_000
    assert manual_res.emergency_fund.is_sufficient is False

    kw_rows = history(fixed=0) + [
        CashflowTransactionOverride(
            date=TODAY, direction="OUTFLOW", amount_vnd=600_000, memo="Tien dien thang 11"
        ),
        CashflowTransactionOverride(
            date=TODAY, direction="OUTFLOW", amount_vnd=650_000, memo="Ca phe sang"
        ),
        CashflowTransactionOverride(
            date=TODAY, direction="OUTFLOW", amount_vnd=700_000, memo="Lazada don hang"
        ),
    ]
    kw_res = CashflowService(db, today=TODAY).configure(
        "kw", CashflowAnalyzeRequest(consent_granted=True, override_transactions=kw_rows)
    )
    assert kw_res.uncategorized_review_items == []
    assert kw_res.expense_fixed_vnd == 200_000
