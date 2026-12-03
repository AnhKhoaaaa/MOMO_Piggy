import asyncio
import json
from datetime import UTC, date, datetime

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
from app.services.errors import DomainValidationError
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


def configure(db, rows, *, ai_consent=None, **kwargs):
    service = CashflowService(db, today=TODAY, **kwargs)
    result = service.configure(
        "a", CashflowAnalyzeRequest(
            consent_granted=True, override_transactions=rows,
            ai_categorization_granted=ai_consent if ai_consent is not None else "categorizer" in kwargs,
        ),
    )
    return service, result


@pytest.mark.parametrize(
    ("persona", "income", "fixed", "variable", "safe", "volatile", "ef"),
    [
        ("minh_anh", 13_000_000, 5_500_000, 5_500_000, 2_000_000, False, 0),
        ("tuan_kiet", 26_000_000, 9_128_167, 6_606_500, 10_200_000, False, 8_000_000),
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
    assert before > 16
    assert service.configure("a", request) == result
    assert db.scalar(select(func.count()).select_from(Transaction)) == before
    if persona == "tuan_kiet":
        assert result.leaks == []
        assert [item.amount_vnd for item in result.uncategorized_review_items] == [
            4_000_000,
            1_200_000,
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
    shock = service.analyze("a", shock_amount_vnd=123_456)
    assert shock.safe_surplus_vnd == 5_000_000
    assert shock.period_budget_vnd == 4_900_000
    assert service.analyze("a", shock_amount_vnd=50_000_000).period_budget_vnd == 0
    assert service.analyze("a") == result  # shock is hypothetical, never persisted


def test_consent_denial_manual_precedence_revoke_and_restart(db, monkeypatch):
    service = CashflowService(db, today=TODAY)

    def forbidden(*args, **kwargs):
        raise AssertionError("Denied/manual flow accessed wallet history")

    monkeypatch.setattr(service.adapter, "history", forbidden)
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
    result = service.configure(
        "a", CashflowAnalyzeRequest(manual_cashflow=manual, consent_granted=True)
    )
    assert result.safe_surplus_vnd == 4_900_000
    db.commit()
    with Session(db.bind) as fresh:
        assert CashflowService(fresh, today=TODAY).analyze("a") == result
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
    _, before = configure(db, rows, ai_consent=True)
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
            "a", CashflowAnalyzeRequest(consent_granted=True)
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
    with pytest.raises(DomainValidationError, match="new session"):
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


def test_http_category_totals_and_transaction_details(api_client, monkeypatch):
    monkeypatch.setattr("app.services.cashflow_service.planning_date", lambda: date(2026, 11, 15))
    root = "/api/v1/planner/sessions/category-report/cashflow"
    csv = (
        "date,direction,amount_vnd,memo\n"
        "2026-09-01,INFLOW,10000000,Luong\n"
        "2026-09-02,OUTFLOW,1800000,GrabFood\n"
        "2026-09-03,OUTFLOW,5000000,Tien nha\n"
        "2026-11-01,INFLOW,12000000,Luong\n"
        "2026-11-02,INFLOW,500000,Khach hang A\n"
        "2026-11-03,OUTFLOW,700000,GrabFood\n"
        "2026-11-04,OUTFLOW,500000,Cafe\n"
        "2026-11-05,OUTFLOW,3000000,Sua xe\n"
        "2026-11-06,OUTFLOW,800000,CK A\n"
    )
    report = api_client.post(
        root + "/import-csv?consent_granted=true", content=csv, headers={"Content-Type": "text/csv"},
    ).raise_for_status().json()["category_breakdown"]
    assert report["month"] == "2026-11-01"
    assert report["observed_month_count"] == 2  # October has no observed transactions.
    assert report["monthly_totals"] == [
        {"month": "2026-09-01", "inflow_vnd": 10_000_000, "recurring_outflow_vnd": 6_800_000, "one_off_outflow_vnd": 0},
        {"month": "2026-11-01", "inflow_vnd": 12_500_000, "recurring_outflow_vnd": 2_000_000, "one_off_outflow_vnd": 3_000_000},
    ]
    monthly_categories = {
        (row["month"], row["direction"], row["category"]): row["amount_vnd"]
        for row in report["monthly_categories"]
    }
    assert monthly_categories["2026-09-01", "OUTFLOW", "EXPENSE_DINING"] == 1_800_000
    assert monthly_categories["2026-11-01", "OUTFLOW", "EXPENSE_DINING"] == 1_200_000
    assert monthly_categories["2026-11-01", "OUTFLOW", "ONE_OFF"] == 3_000_000
    assert monthly_categories["2026-11-01", "INFLOW", "INCOME_STABLE"] == 12_000_000
    for month in report["monthly_totals"]:
        assert sum(amount for (m, direction, _), amount in monthly_categories.items()
                   if m == month["month"] and direction == "INFLOW") == month["inflow_vnd"]
        assert sum(amount for (m, direction, _), amount in monthly_categories.items()
                   if m == month["month"] and direction == "OUTFLOW") == month["recurring_outflow_vnd"] + month["one_off_outflow_vnd"]
    groups = {(row["direction"], row["category"]): row for row in report["groups"]}
    expected = {
        ("INFLOW", "INCOME_STABLE"): (12_000_000, 11_000_000, 2),
        ("INFLOW", "UNCATEGORIZED"): (500_000, 250_000, 1),
        ("OUTFLOW", "UNCATEGORIZED"): (800_000, 400_000, 1),
        ("OUTFLOW", "EXPENSE_DINING"): (1_200_000, 1_500_000, 3),
        ("OUTFLOW", "EXPENSE_FIXED"): (0, 2_500_000, 1),
        ("OUTFLOW", "ONE_OFF"): (3_000_000, 1_500_000, 1),
    }
    assert {
        key: (row["current_month_vnd"], row["monthly_average_vnd"], row["transaction_count"])
        for key, row in groups.items()
    } == expected

    dining = root + "/categories/OUTFLOW/EXPENSE_DINING"
    latest = api_client.get(dining, params={"limit": 1}).raise_for_status().json()
    assert latest["total_count"] == 3
    assert [row["memo"] for row in latest["transactions"]] == ["Cafe"]
    page = api_client.get(dining, params={"offset": 1}).raise_for_status().json()
    assert [row["date"] for row in page["transactions"]] == ["2026-11-03", "2026-09-02"]
    unknown_in = api_client.get(root + "/categories/INFLOW/UNCATEGORIZED").raise_for_status().json()
    assert [row["memo"] for row in unknown_in["transactions"]] == ["Khach hang A"]
    repair = api_client.get(root + "/categories/OUTFLOW/ONE_OFF").raise_for_status().json()["transactions"][0]
    assert repair["amount_vnd"] == 3_000_000
    changed = api_client.put(root + "/one-off", json={
        "transaction_id": repair["tx_id"], "one_off": False,
    }).raise_for_status().json()
    assert all(row["category"] != "ONE_OFF" for row in changed["category_breakdown"]["groups"])
    assert changed["category_breakdown"]["monthly_totals"][-1]["recurring_outflow_vnd"] == 5_000_000
    assert changed["category_breakdown"]["monthly_totals"][-1]["one_off_outflow_vnd"] == 0
    assert api_client.get(root + "/categories/OUTFLOW/ONE_OFF").json()["total_count"] == 0

    manual_root = "/api/v1/planner/sessions/category-manual/cashflow"
    manual = api_client.post(manual_root + "/analyze", json={
        "manual_cashflow": {"income_stable_vnd": 10_000_000, "expense_fixed_vnd": 5_000_000, "expense_var_avg_vnd": 2_000_000},
    }).raise_for_status().json()
    assert manual["category_breakdown"] is None
    assert api_client.get(dining.replace(root, manual_root)).status_code == 409
    assert api_client.delete(root + "/consent").status_code == 200
    assert api_client.get(dining).status_code == 409


def test_http_statement_batch_reaches_gemini_after_bedrock_timeout(api_client, monkeypatch):
    from app.services.llm_gateway import LLMGateway

    monkeypatch.setenv("LLM_PROVIDER", "bedrock")
    monkeypatch.setenv("LLM_GEMINI_FALLBACK_ENABLED", "true")
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setenv("LLM_BEDROCK_TIMEOUT_SECONDS", "0.02")
    monkeypatch.setenv("LLM_REQUEST_TIMEOUT_SECONDS", "1")
    monkeypatch.setattr("app.services.cashflow_service.planning_date", lambda: date(2026, 11, 15))
    calls = []

    async def bedrock(self, system, prompt, schema):
        calls.append(("bedrock", json.loads(prompt)))
        await asyncio.sleep(5)

    async def gemini(self, system, prompt, schema):
        rows = json.loads(prompt)
        calls.append(("gemini", rows))
        return json.dumps({"predictions": [
            {"row": 0, "name": "Chăm sóc thú cưng", "confidence": 0.9, "category": "EXPENSE_OTHER"},
            {"row": 1, "name": "Chưa rõ", "confidence": 0.69, "category": "EXPENSE_SHOPPING"},
        ]})

    monkeypatch.setattr(LLMGateway, "_bedrock", bedrock)
    monkeypatch.setattr(LLMGateway, "_gemini", gemini)
    response = api_client.post(
        "/api/v1/planner/sessions/batch-fallback/cashflow/import-csv?consent_granted=true&ai_categorization_granted=true",
        content=(
            "date,direction,amount_vnd,memo\n"
            "2026-11-01,OUTFLOW,900000,Thanh toan goi thu cung\n"
            "2026-11-02,OUTFLOW,800000,Thanh toan goi thu cung\n"
            "2026-11-03,OUTFLOW,750000,TT phi dich vu ABC\n"
        ),
        headers={"Content-Type": "text/csv"},
    )
    data = response.raise_for_status().json()
    rows = [
        {"row": 0, "direction": "OUTFLOW", "memo": "goi thu cung"},
        {"row": 1, "direction": "OUTFLOW", "memo": "phi dich vu abc"},
    ]
    assert calls == [("bedrock", rows), ("gemini", rows)]
    assert {item["category"]: item["current_month_vnd"] for item in data["category_breakdown"]["groups"]} == {
        "EXPENSE_OTHER": 1_700_000,
        "UNCATEGORIZED": 750_000,
    }


def test_http_ai_categorization_requires_separate_permission_and_can_be_revoked(api_client, monkeypatch):
    from unittest.mock import Mock

    categorize = Mock(return_value={})
    monkeypatch.setattr("app.api.routes.planner.categorize_transactions", categorize)
    monkeypatch.setattr("app.services.cashflow_service.planning_date", lambda: TODAY)
    root = "/api/v1/planner/sessions/ai-permission"
    payload = {"consent_granted": True, "override_transactions": [
        {"date": TODAY.isoformat(), "direction": "OUTFLOW", "amount_vnd": 3_000_000, "memo": "phi dich vu"},
    ]}
    api_client.post(root + "/cashflow/analyze", json=payload).raise_for_status()
    categorize.assert_not_called()
    api_client.post(root + "/cashflow/analyze", json={
        **payload, "ai_categorization_granted": True,
    }).raise_for_status()
    categorize.assert_called_once()
    assert api_client.get(root + "/state").raise_for_status().json()["ai_categorization_granted"]
    assert api_client.delete(root + "/cashflow/ai-consent").status_code == 204
    api_client.post(root + "/cashflow/refresh").raise_for_status()
    categorize.assert_called_once()
    state = api_client.get(root + "/state").raise_for_status().json()
    assert state["cashflow_source"] == "CSV"
    assert not state["ai_categorization_granted"]


def test_http_selecting_existing_persona_after_csv_restores_its_history(api_client, monkeypatch):
    monkeypatch.setattr("app.services.cashflow_service.planning_date", lambda: TODAY)
    root = "/api/v1/planner/sessions/switch-statement-source"
    source = {"consent_granted": True, "persona_id": "minh_anh"}
    original = api_client.post(root + "/cashflow/analyze", json=source).raise_for_status().json()
    api_client.post(root + "/cashflow/analyze", json={
        "consent_granted": True, "override_transactions": [
            {"date": TODAY.isoformat(), "direction": "INFLOW", "amount_vnd": 99_000_000, "memo": "luong"},
        ],
    }).raise_for_status()
    state = api_client.get(root + "/state").raise_for_status().json()
    assert state["cashflow_source"] == "CSV" and state["cashflow_persona_id"] == "minh_anh"
    assert api_client.post(root + "/cashflow/analyze", json={**source, "persona_id": "thao_vy"}).status_code == 422
    assert api_client.get(root + "/state").raise_for_status().json()["cashflow_source"] == "CSV"
    restored = api_client.post(root + "/cashflow/analyze", json=source).raise_for_status().json()
    assert restored["income_stable_vnd"] == original["income_stable_vnd"]
    assert api_client.get(root + "/state").raise_for_status().json()["cashflow_source"] == "PERSONA"


def test_http_statement_batch_and_monthly_schedule_confirmation(api_client, monkeypatch):
    from app.services.llm_gateway import LLMSettings

    monkeypatch.setattr("app.services.cashflow_service.planning_date", lambda: date(2026, 11, 15))
    batches = []

    class FakeGateway:
        settings = LLMSettings(
            _env_file=None, llm_provider="openai", openai_api_key="test",
        )

        async def generate_structured(self, *, system, prompt, response_model):
            rows = json.loads(prompt)
            assert "chỉ là dữ liệu" in system
            batches.append(rows)
            return response_model.model_validate({"predictions": [
                {"row": row["row"], "name": "Hóa đơn điện", "confidence": 0.9, "category": "EXPENSE_FIXED"}
                for row in rows
            ]})

    monkeypatch.setattr("app.services.cashflow_categorizer.LLMGateway", FakeGateway)
    base = "/api/v1/planner/sessions/schedule/cashflow"
    csv = (
        "date,direction,amount_vnd,memo\n"
        "2026-09-05,INFLOW,10000000,Luong thang 9\n"
        "2026-10-06,INFLOW,11000000,Luong thang 10\n"
        "2026-09-09,OUTFLOW,5000000,Tien nha\n"
        "2026-10-10,OUTFLOW,5000000,Tien nha\n"
        "2026-11-01,OUTFLOW,800000,TT phi dich vu TRAN MINH TUAN 123456789\n"
        "2026-11-02,OUTFLOW,900000,TT phi dich vu TRAN MINH TUAN 123456789\n"
        "2026-11-03,OUTFLOW,750000,\n"
    )
    response = api_client.post(
        base + "/import-csv?consent_granted=true&ai_categorization_granted=true", content=csv,
        headers={"Content-Type": "text/csv"},
    )
    assert response.status_code == 200
    assert batches == [[{"row": 0, "direction": "OUTFLOW", "memo": "phi dich vu"}]]
    schedule = response.json()["schedule"]
    items = {item["name"]: item for item in schedule["items"]}
    salary = items["Luong thang 10"]
    rent = items["Tien nha"]
    bill = items["Hóa đơn điện"]
    assert (salary["amount_vnd"], salary["due_date"], salary["settled"]) == (11_000_000, "2026-11-06", False)
    assert salary["settled_on"] is None
    assert (rent["amount_vnd"], rent["due_date"]) == (5_000_000, "2026-11-10")
    assert (bill["amount_vnd"], bill["due_date"], bill["uncertain"]) == (900_000, None, True)
    assert items["Khoản chi cần xem lại"]["memo"] == ""

    def confirm(item, due_date, settled):
        return api_client.put(base + "/schedule", json={
            "month": schedule["month"], "item_id": item["id"],
            "entry": {
                "kind": item["kind"], "name": item["name"], "amount_vnd": item["amount_vnd"],
                "due_date": due_date, "settled": settled,
            },
        })

    assert confirm(salary, "2026-11-07", True).status_code == 200
    assert confirm(bill, "2026-12-01", False).status_code == 422
    assert confirm(bill, "2026-11-20", False).status_code == 200
    manual = {
        "month": "2026-11-01", "new_item_id": "manual-" + "a" * 32,
        "entry": {
            "kind": "BILL", "name": "Học phí", "amount_vnd": 2_000_000,
            "due_date": "2026-11-26", "settled": False,
        },
    }
    for _ in range(2):
        assert api_client.put(base + "/schedule", json=manual).status_code == 200
    restored = api_client.post(base + "/refresh")
    assert restored.status_code == 200
    items = restored.json()["schedule"]["items"]
    restored_by_id = {item["id"]: item for item in items}
    assert restored_by_id[salary["id"]]["due_date"] == "2026-11-07"
    assert restored_by_id[salary["id"]]["settled"] is False
    assert restored_by_id[salary["id"]]["settled_on"] is None
    assert restored_by_id[bill["id"]]["due_date"] == "2026-11-20"
    assert restored_by_id[bill["id"]]["settled"] is False
    assert [item["name"] for item in items].count("Học phí") == 1
    assert len(batches) == 1
    assert api_client.delete(base + "/consent").status_code == 200
    assert api_client.post(base + "/refresh").status_code == 409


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


def test_oneoff_outflow_and_manual_ef_balance_and_expanded_vietnamese_keywords(db, monkeypatch):
    from datetime import UTC, datetime

    from app.services.sandbox_service import SandboxService

    monkeypatch.setattr("app.services.cashflow_service.planning_date", lambda: TODAY)
    posted_at = datetime(TODAY.year, TODAY.month, TODAY.day, 12, tzinfo=UTC)
    monkeypatch.setattr("app.services.ledger_service.utc_now", lambda: posted_at)
    CashflowService(db, today=TODAY).configure(
        "shock", CashflowAnalyzeRequest(consent_granted=True, persona_id="minh_anh")
    )
    shocked = SandboxService(db).simulate_transaction(
        "shock",
        SimulateTransactionRequest(
            direction="OUTFLOW", amount_vnd=3_000_000, memo="CK mua ve concert"
        ),
    )
    assert shocked.updated_cashflow.expense_var_avg_vnd == 5_500_000
    assert shocked.updated_cashflow.safe_surplus_vnd == 2_000_000
    assert shocked.updated_cashflow.one_off_expense_vnd == 3_000_000
    assert shocked.updated_cashflow.period_budget_vnd == 0

    manual_service = CashflowService(db, today=TODAY)
    adapter = SandboxAdapter(db)
    adapter.account("manual-ef", "TUI_THAN_TAI").available_balance_vnd = 4_500_000
    manual_res = manual_service.configure(
        "manual-ef",
        CashflowAnalyzeRequest(
            consent_granted=False,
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


def test_seeded_personas_exercise_rules_recurring_llm_and_user_review(db):
    # Tier 1b: non-keyword recurring expenses still classify as EXPENSE_FIXED even on day 1.
    day_one = date(2026, 11, 1)
    for persona, recurring_memo, expected_fixed in [
        ("minh_anh", "CK ME NGUYEN THI LAN", 5_500_000),
        ("tuan_kiet", "CK PHAM THI HONG", 9_115_000),
        ("thao_vy", "ADOBE CREATIVE CLOUD VN", 5_000_000),
    ]:
        sid = f"day1-{persona}"
        res = CashflowService(db, today=day_one).configure(
            sid, CashflowAnalyzeRequest(persona_id=persona, consent_granted=True)
        )
        assert res.expense_fixed_vnd == expected_fixed
        metas = db.scalars(
            select(CashflowTransactionMeta).where(
                CashflowTransactionMeta.demo_session_id == sid,
                CashflowTransactionMeta.category == CashflowCategory.EXPENSE_FIXED.value,
            )
        ).all()
        assert len(metas) >= 9
        start_day = date(2026, 6, 1) if persona == "tuan_kiet" else date(2026, 9, 1)
        tx_memos = {
            row.tx_id: row.memo
            for row in SandboxAdapter(db).history(sid, start_day, day_one)
        }
        assert any(recurring_memo in tx_memos[m.transaction_id] for m in metas)

    # Tier 2 (LLM) + Tier 3 (user review) on Minh Anh & Thao Vy.
    seen_memos_by_persona: dict[str, set[str]] = {}
    for persona, expected_review_memo, expected_review_amt in [
        ("minh_anh", "CK TRAN MINH TUAN", 850_000),
        ("thao_vy", "CK PHAM HOANG NAM", 1_200_000),
    ]:
        seen: list[str] = []

        def fake_llm(rows, _seen=seen):
            out = {}
            for row in rows:
                _seen.append(row.memo)
                if row.memo in {"CK TRAN MINH TUAN", "CK PHAM HOANG NAM"}:
                    # Low confidence / uncertain -> stays UNCATEGORIZED for user review.
                    out[row.tx_id] = (CashflowCategory.UNCATEGORIZED.value, 0.45, "Chuyen khoan ca nhan")
                elif "CGV" in row.memo or "Uniqlo" in row.memo or "Figma" in row.memo or "Midjourney" in row.memo:
                    out[row.tx_id] = (CashflowCategory.EXPENSE_OTHER.value, 0.92, "Chi khac")
                else:
                    out[row.tx_id] = (CashflowCategory.EXPENSE_DINING.value, 0.9, "Do uong")
            return out

        sid = f"llm-{persona}"
        res = CashflowService(db, today=TODAY, categorizer=fake_llm).configure(
            sid, CashflowAnalyzeRequest(
                persona_id=persona, consent_granted=True, ai_categorization_granted=True,
            ),
        )
        seen_memos_by_persona[persona] = set(seen)
        assert [item.memo for item in res.uncategorized_review_items] == [expected_review_memo]
        assert res.uncategorized_review_items[0].amount_vnd == expected_review_amt

    assert {"CGV ve xem phim cuoi tuan", "Highlands 2 ly freeze", "Uniqlo mua ao thun", "Katinat o long sua", "CK TRAN MINH TUAN"} <= seen_memos_by_persona["minh_anh"]
    assert {"Figma Pro subscription", "Midjourney goi thang", "CK PHAM HOANG NAM"} <= seen_memos_by_persona["thao_vy"]


def test_cashflow_review_updates_amount_category_and_surplus(api_client, monkeypatch):
    monkeypatch.setattr("app.services.cashflow_service.planning_date", lambda: TODAY)
    root = "/api/v1/planner/sessions/edit-expense/cashflow"
    csv = (
        "date,direction,amount_vnd,memo\n"
        "2026-11-01,INFLOW,10000000,Luong\n"
        "2026-11-02,OUTFLOW,2000000,Tien nha\n"
        "2026-11-03,OUTFLOW,1000000,GrabFood\n"
    )
    before = api_client.post(root + "/import-csv?consent_granted=true", content=csv,
                             headers={"Content-Type": "text/csv"}).raise_for_status().json()
    assert before["safe_surplus_vnd"] == before["period_budget_vnd"] == 7_000_000
    dining = root + "/categories/OUTFLOW/EXPENSE_DINING"
    one_off = root + "/categories/OUTFLOW/ONE_OFF"
    tx = api_client.get(dining).raise_for_status().json()["transactions"][0]
    edited = api_client.put(root + "/review", json={
        "transaction_id": tx["tx_id"], "category": "ONE_OFF", "amount_vnd": 1_500_000,
    }).raise_for_status().json()
    assert edited["safe_surplus_vnd"] == 8_000_000
    assert edited["period_budget_vnd"] == 6_500_000
    assert edited["category_breakdown"]["monthly_totals"][-1]["one_off_outflow_vnd"] == 1_500_000
    assert api_client.get(dining).raise_for_status().json()["total_count"] == 0
    assert api_client.get(one_off).raise_for_status().json()["transactions"] == [{**tx, "amount_vnd": 1_500_000}]

    for invalid in (0, "2000000"):
        response = api_client.put(root + "/review", json={"transaction_id": tx["tx_id"], "amount_vnd": invalid})
        assert response.status_code == 422
    updated = api_client.put(root + "/review", json={
        "transaction_id": tx["tx_id"], "amount_vnd": 2_000_000,
    }).raise_for_status().json()
    assert updated["period_budget_vnd"] == 6_000_000
    assert api_client.post(root + "/refresh").raise_for_status().json()["period_budget_vnd"] == 6_000_000
    assert api_client.get(one_off).raise_for_status().json()["transactions"][0]["amount_vnd"] == 2_000_000


def test_cashflow_review_endpoint_resolves_uncategorized_item(api_client):
    # Tier 3 HTTP confirmation: resolve minh_anh's CK TRAN MINH TUAN as ONE_OFF,
    # and thao_vy's CK PHAM HOANG NAM as EXPENSE_FIXED, then re-analyze to confirm persistence.
    ma_res = api_client.post(
        "/api/v1/planner/sessions/http-ma/cashflow/analyze",
        json={"persona_id": "minh_anh", "consent_granted": True},
    ).json()
    ma_review = next(
        item for item in ma_res["uncategorized_review_items"] if item["memo"] == "CK TRAN MINH TUAN"
    )
    ma_resolved = api_client.put(
        "/api/v1/planner/sessions/http-ma/cashflow/review",
        json={"transaction_id": ma_review["tx_id"], "category": "ONE_OFF"},
    )
    assert ma_resolved.status_code == 200
    ma_body = ma_resolved.json()
    assert all(item["tx_id"] != ma_review["tx_id"] for item in ma_body["uncategorized_review_items"])
    assert ma_body["one_off_expense_vnd"] == 850_000
    assert ma_body["period_budget_vnd"] < ma_body["safe_surplus_vnd"]
    ma_refreshed = api_client.post("/api/v1/planner/sessions/http-ma/cashflow/refresh").json()
    assert all(item["tx_id"] != ma_review["tx_id"] for item in ma_refreshed["uncategorized_review_items"])

    tv_res = api_client.post(
        "/api/v1/planner/sessions/http-tv/cashflow/analyze",
        json={"persona_id": "thao_vy", "consent_granted": True},
    ).json()
    tv_review = next(
        item for item in tv_res["uncategorized_review_items"] if item["memo"] == "CK PHAM HOANG NAM"
    )
    tv_resolved = api_client.put(
        "/api/v1/planner/sessions/http-tv/cashflow/review",
        json={"transaction_id": tv_review["tx_id"], "category": "EXPENSE_FIXED"},
    )
    assert tv_resolved.status_code == 200
    tv_body = tv_resolved.json()
    assert all(item["tx_id"] != tv_review["tx_id"] for item in tv_body["uncategorized_review_items"])
    assert tv_body["expense_fixed_vnd"] == 5_400_000
    tv_refreshed = api_client.post("/api/v1/planner/sessions/http-tv/cashflow/refresh").json()
    assert tv_refreshed["expense_fixed_vnd"] == 5_400_000


def test_recurring_noise_stripping_month_boundary_jitter_and_pii_redaction(db):
    from app.services.cashflow_taxonomy import redact_memo_for_ai, recurring_signature

    # 1. Dirty bank refs & month tags collapse to the same recurring signature, while channel-only memos vanish.
    assert recurring_signature("MBVCB.829104.CK PHAM THI HONG") == "ck pham thi hong"
    assert recurring_signature("FT26182904 IBFT NAPAS CK PHAM THI HONG T08") == "ck pham thi hong"
    assert recurring_signature("FT2633509120 IBFT NAPAS") == ""

    # 2. PII redaction strips names and account digits while preserving merchant semantics for AI.
    assert redact_memo_for_ai("TT phi dich vu TRAN MINH TUAN 123456789") == "phi dich vu"
    assert redact_memo_for_ai("CK TRAN QUOC BAO") == ""
    assert redact_memo_for_ai("FT2633509120 IBFT NAPAS") == ""
    assert redact_memo_for_ai("QR PHUC LONG TEA COFFEE") == "phuc long tea coffee"
    assert redact_memo_for_ai("POS NHA THUOC LONG CHAU Q9") == "nha thuoc long chau q9"
    assert redact_memo_for_ai("VETC NAP TIEN GIAO THONG") == "vetc nap tien giao thong"
    assert redact_memo_for_ai("CK TIEN SAN CAU LONG TOI T5") == "tien san cau long toi"

    # 3. Month-boundary date jitter (day 31 -> day 1 -> day 2) & dirty bank refs match recurring EXPENSE_FIXED without LLM.
    rows = history(fixed=0) + [
        CashflowTransactionOverride(
            date=date(2026, 8, 31),
            direction="OUTFLOW",
            amount_vnd=1_000_000,
            memo="MBVCB.829104.CK PHAM THI HONG T08",
            counterparty_ref="970436-PHAMTHIHONG",
        ),
        CashflowTransactionOverride(
            date=date(2026, 10, 1),
            direction="OUTFLOW",
            amount_vnd=1_000_000,
            memo="FT2627401122 IBFT NAPAS CK PHAM THI HONG T09",
            counterparty_ref="970436-PHAMTHIHONG",
        ),
        CashflowTransactionOverride(
            date=date(2026, 11, 2),
            direction="OUTFLOW",
            amount_vnd=1_000_000,
            memo="MBVCB.991234.CK PHAM THI HONG T11",
            counterparty_ref="970436-PHAMTHIHONG",
        ),
    ]
    _, result = configure(db, rows, categorizer=lambda _: (_ for _ in ()).throw(AssertionError("No LLM expected")))
    assert result.uncategorized_review_items == []
    assert result.expense_fixed_vnd > 0
    assert any(
        item.kind == "BILL" and "PHAM THI HONG" in item.memo and item.due_date is not None
        for item in result.schedule.items
    )


def test_schedule_matches_posted_statement_without_subtracting_it_twice(api_client, monkeypatch):
    today = date(2026, 11, 15)
    monkeypatch.setattr("app.services.cashflow_service.planning_date", lambda: today)
    monkeypatch.setattr("app.services.expense_case_service.planning_date", lambda: today)
    monkeypatch.setattr("app.services.execution_service.utc_now", lambda: datetime(2026, 11, 15, 5, tzinfo=UTC))
    root = "/api/v1/planner/sessions/auto-statement"
    rows = [
        {"date": day, "direction": direction, "amount_vnd": amount, "memo": memo}
        for day, direction, amount, memo in [
            ("2026-09-03", "INFLOW", 12_000_000, "Luong thang 9"),
            ("2026-10-03", "INFLOW", 12_000_000, "Luong thang 10"),
            ("2026-11-03", "INFLOW", 12_000_000, "Luong thang 11"),
            ("2026-10-10", "INFLOW", 750_000, "Luong freelance du an thiet ke"),
            ("2026-09-05", "OUTFLOW", 700_000, "TT hoa don EVN HCM T9"),
            ("2026-10-05", "OUTFLOW", 750_000, "TT hoa don EVN HCM T10"),
            ("2026-11-05", "OUTFLOW", 785_000, "TT hoa don EVN HCM T11"),
            ("2026-09-20", "OUTFLOW", 3_000_000, "Tien nha"),
            ("2026-10-20", "OUTFLOW", 3_000_000, "Tien nha"),
        ]
    ]
    result = api_client.post(root + "/cashflow/analyze", json={
        "consent_granted": True, "override_transactions": rows,
    }).raise_for_status().json()
    items = result["schedule"]["items"]
    electricity, = [item for item in items if "EVN" in item["name"]]
    salary, = [item for item in items if item["kind"] == "PAYDAY"]
    rent, = [item for item in items if item["name"] == "Tien nha"]
    assert (electricity["settled_on"], electricity["settled"], electricity["amount_vnd"]) == (
        "2026-11-05", True, 785_000,
    )
    assert (salary["settled_on"], salary["settled"]) == ("2026-11-03", True)
    assert (rent["due_date"], rent["settled"]) == ("2026-11-20", False)
    # Imported history is calendar evidence, not a credit to the sandbox wallet.
    context = api_client.get(root + "/expense-cases/context").raise_for_status().json()
    assert (context["wallet_vnd"], context["available_today_vnd"]) == (0, 0)
    assert [(bill["name"], bill["amount_vnd"]) for bill in context["bills"]] == [("Tien nha", 3_000_000)]


def test_manual_bill_follows_wallet_history_without_a_status_input(api_client):
    from app.services.sandbox_adapter import planning_date

    today = planning_date()
    root = "/api/v1/planner/sessions/auto-manual"
    api_client.post(root + "/cashflow/analyze", json={"manual_cashflow": {
        "income_stable_vnd": 10_000_000, "expense_fixed_vnd": 3_000_000, "expense_var_avg_vnd": 0,
    }}).raise_for_status()
    simulate = root + "/sandbox/transactions/simulate"
    api_client.post(simulate, json={"direction": "INFLOW", "amount_vnd": 10_000_000}).raise_for_status()
    entry = {"kind": "BILL", "name": "Tiền thuê nhà", "amount_vnd": 3_000_000, "due_date": today.isoformat()}
    request = {"month": today.replace(day=1).isoformat(), "new_item_id": "manual-" + "a" * 32, "entry": entry}
    saved = api_client.put(root + "/cashflow/schedule", json=request).raise_for_status().json()
    assert saved["schedule"]["items"][0]["settled"] is False

    def balances():
        context = api_client.get(root + "/expense-cases/context").raise_for_status().json()
        return context["wallet_vnd"], context["available_today_vnd"]

    assert balances() == (10_000_000, 7_000_000)
    api_client.post(simulate, json={
        "direction": "OUTFLOW", "amount_vnd": 3_000_000, "memo": "Mua máy tính",
    }).raise_for_status()
    assert balances() == (7_000_000, 4_000_000)
    api_client.post(simulate, json={
        "direction": "OUTFLOW", "amount_vnd": 3_000_000, "memo": "TT tiền thuê nhà",
    }).raise_for_status()
    assert balances() == (4_000_000, 4_000_000)
    refreshed = api_client.post(root + "/cashflow/refresh").raise_for_status().json()
    item, = refreshed["schedule"]["items"]
    assert (item["settled"], item["settled_on"]) == (True, today.isoformat())


def test_schedule_does_not_match_ambiguous_or_nonposted_movements():
    from app.services.cashflow_schedule import build_schedule
    from app.services.sandbox_adapter import ObservedTransaction

    first = {"kind": "BILL", "name": "Học phí", "amount_vnd": 1_500_000, "due_date": "2026-11-05"}
    config = {"cashflow_schedule": {"month": "2026-11-01", "items": {
        "a": first, "b": {**first, "due_date": "2026-11-26"},
        "c": {**first, "kind": "PAYDAY"},
    }}}
    today = date(2026, 11, 15)
    posted = ObservedTransaction("payment", today, "OUTFLOW", 1_500_000, "TT hoc phi")
    results = build_schedule(today, config, observed_rows=[
        posted,
        ObservedTransaction("internal", today, "INFLOW", 1_500_000, "hoc phi", internal=True),
        ObservedTransaction("future", date(2026, 11, 26), "INFLOW", 1_500_000, "hoc phi"),
    ])
    assert [(item.id, item.settled, item.settled_on) for item in results.items] == [
        ("a", False, None), ("b", False, None), ("c", False, None),
    ]

    previous = ObservedTransaction("previous", date(2026, 10, 5), "OUTFLOW", 1_500_000, "Học phí")
    categories = {
        "previous": CashflowCategory.EXPENSE_FIXED, "partial": CashflowCategory.EXPENSE_FIXED,
    }
    prior, = build_schedule(today, {}, [previous], categories).items
    config["cashflow_schedule"]["items"] = {prior.id: first}
    partial = ObservedTransaction("partial", date(2026, 11, 5), "OUTFLOW", 800_000, "Học phí")
    saved, = build_schedule(today, config, [previous, partial], categories).items
    assert (saved.settled, saved.settled_on, saved.amount_vnd) == (False, None, 1_500_000)
