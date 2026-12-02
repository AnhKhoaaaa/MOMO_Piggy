"""End-to-end verification of the generalized 6-month cashflow pipeline and Tuan Kiet profile."""

import json
from datetime import date

from sqlalchemy import select

from app.models import CashflowTransactionMeta, Transaction
from app.schemas.planner import CashflowAnalyzeRequest, CashflowCategory
from app.services.cashflow_service import CashflowService
from app.services.llm_gateway import LLMSettings
from app.services.persona_seed import _build_persona_rows

FIXED_TODAY = date(2026, 11, 26)


def test_tuan_kiet_6month_statement_all_5_tiers(api_client, db, monkeypatch):
    monkeypatch.setattr("app.services.cashflow_service.planning_date", lambda: FIXED_TODAY)

    # Verify generated statement realism: >= 180 tx, all >= 50k, non-identical monthly behavior.
    raw_rows = _build_persona_rows("tuan_kiet", FIXED_TODAY)
    assert len(raw_rows) >= 180
    assert min(row.amount_vnd for row in raw_rows) >= 50_000

    # Mock LLM Gateway to inspect exact redacted prompts sent in Tier 2.
    sent_batches: list[list[dict]] = []

    class FakeGateway:
        settings = LLMSettings(_env_file=None, llm_provider="openai", openai_api_key="test")

        async def generate_structured(self, *, system, prompt, response_model):
            assert "chỉ là dữ liệu" in system
            items = json.loads(prompt)
            sent_batches.append(items)
            predictions = []
            for item in items:
                memo = item["memo"]
                if not memo:
                    predictions.append({"row": item["row"], "name": "Chưa rõ", "confidence": 0.3, "category": "UNCATEGORIZED"})
                elif any(brand in memo for brand in ("phuc long", "katinat", "highlands", "koi")):
                    predictions.append({"row": item["row"], "name": "Cà phê & đồ uống", "confidence": 0.92, "category": "EXPENSE_DINING"})
                else:
                    predictions.append({"row": item["row"], "name": "Chi tiêu sinh hoạt", "confidence": 0.9, "category": "EXPENSE_OTHER"})
            return response_model.model_validate({"predictions": predictions})

    monkeypatch.setattr("app.services.cashflow_categorizer.LLMGateway", FakeGateway)

    base = "/api/v1/planner/sessions/tk-6m-tiers"
    cf = api_client.post(
        base + "/cashflow/analyze",
        json={"persona_id": "tuan_kiet", "consent_granted": True, "ai_categorization_granted": True},
    ).raise_for_status().json()

    assert cf["income_stable_vnd"] == 26_000_000
    assert 8_800_000 <= cf["expense_fixed_vnd"] <= 9_500_000
    assert 10_000_000 <= cf["safe_surplus_vnd"] <= 11_200_000
    assert cf["volatility_flag"] is False
    assert cf["leaks"] == []
    assert cf["emergency_fund"]["current_vnd"] == 45_000_000

    breakdown = cf["category_breakdown"]
    assert breakdown["observed_month_count"] == 6
    totals = breakdown["monthly_totals"]
    assert len(totals) == 6
    assert len({m["recurring_outflow_vnd"] for m in totals}) >= 4  # Non-robotic monthly spending
    assert any(m["inflow_vnd"] == 32_000_000 for m in totals)  # M-2 6M bonus is INCOME_ONEOFF, baseline stays 26M

    # Tier 3 leaves exactly the 2 intended ambiguous M0 review items.
    assert [item["amount_vnd"] for item in cf["uncategorized_review_items"]] == [4_000_000, 1_200_000]
    assert [item["memo"] for item in cf["uncategorized_review_items"]] == [
        "FT2633509120 IBFT NAPAS",
        "CK LE MINH DUC",
    ]

    # Tier 1B recurring streams classified as EXPENSE_FIXED without LLM.
    fixed_tx_memos = [
        memo
        for (memo,) in db.execute(
            select(Transaction.memo)
            .join(CashflowTransactionMeta, CashflowTransactionMeta.transaction_id == Transaction.id)
            .where(
                Transaction.demo_session_id == "tk-6m-tiers",
                CashflowTransactionMeta.category == CashflowCategory.EXPENSE_FIXED.value,
            )
        ).all()
    ]
    for marker in ("PHAM THI HONG", "BQL VINHOMES GP", "APPLE.COM/BILL", "SPOTIFY VN"):
        assert any(marker in m for m in fixed_tx_memos)

    # Verify PII redaction and real-brand forwarding in Tier 2 AI batch.
    assert len(sent_batches) == 1
    sent_memos = {entry["memo"] for entry in sent_batches[0]}
    joined_prompts = " ".join(sent_memos)
    for forbidden_pii in ("le minh duc", "pham thi hong", "ft26", "mbvcb"):
        assert forbidden_pii not in joined_prompts
    for expected_brand in (
        "phuc long tea",
        "katinat saigon kafe",
        "highlands freeze tra xanh",
        "nha thuoc long chau q9",
        "vetc nap tien giao thong",
        "cgv cinema vincom thao dien",
        "fahasa bookstore q1",
        "decathlon vn thao dien",
        "tien san cau long toi",
    ):
        assert expected_brand in sent_memos

    # Day 1 of month still identifies Tier 1B recurring streams cleanly (Apple subscription on day 18 is skipped before Nov 18).
    day1 = CashflowService(db, today=date(2026, 11, 1)).configure(
        "tk-day1", CashflowAnalyzeRequest(persona_id="tuan_kiet", consent_granted=True),
    )
    assert day1.income_stable_vnd == 26_000_000
    assert 9_000_000 <= day1.expense_fixed_vnd <= cf["expense_fixed_vnd"]


def test_generalized_unseen_vietnamese_bank_csv_pipeline(api_client, monkeypatch):
    monkeypatch.setattr("app.services.cashflow_service.planning_date", lambda: FIXED_TODAY)

    sent_prompts: list[str] = []

    class FakeGateway:
        settings = LLMSettings(_env_file=None, llm_provider="openai", openai_api_key="test")

        async def generate_structured(self, *, system, prompt, response_model):
            items = json.loads(prompt)
            for item in items:
                sent_prompts.append(item["memo"])
            predictions = []
            for item in items:
                memo = item["memo"]
                if "highlands" in memo:
                    predictions.append({"row": item["row"], "name": "Cà phê", "confidence": 0.91, "category": "EXPENSE_DINING"})
                else:
                    predictions.append({"row": item["row"], "name": "Khác", "confidence": 0.88, "category": "EXPENSE_OTHER"})
            return response_model.model_validate({"predictions": predictions})

    monkeypatch.setattr("app.services.cashflow_categorizer.LLMGateway", FakeGateway)

    csv_lines = [
        "date,direction,amount_vnd,memo,counterparty_ref",
        # Salary across 6 months with dirty refs
        "2026-06-01,INFLOW,18000000,FT26152001 PAYROLL CONG TY XYZ T06,XYZ-PAY",
        "2026-07-01,INFLOW,18000000,MBVCB.26182002.PAYROLL CONG TY XYZ T07,XYZ-PAY",
        "2026-08-03,INFLOW,18000000,FT26215003 PAYROLL CONG TY XYZ T08,XYZ-PAY",
        "2026-09-01,INFLOW,18000000,FT26244004 PAYROLL CONG TY XYZ T09,XYZ-PAY",
        "2026-10-01,INFLOW,18000000,MBVCB.26274005.PAYROLL CONG TY XYZ T10,XYZ-PAY",
        "2026-11-02,INFLOW,18000000,FT26306006 PAYROLL CONG TY XYZ T11,XYZ-PAY",
        # Unseen P2P recurring transfer (no rent keyword) with date jitter across all 6 months
        "2026-06-02,OUTFLOW,4500000,MBVCB.441022.CK NGUYEN THI HOA T06,970422-NGUYENTHIHOA",
        "2026-07-03,OUTFLOW,4500000,FT26212991 IBFT NAPAS CK NGUYEN THI HOA T07,970422-NGUYENTHIHOA",
        "2026-08-01,OUTFLOW,4500000,MBVCB.551099.CK NGUYEN THI HOA T08,970422-NGUYENTHIHOA",
        "2026-09-03,OUTFLOW,4500000,FT26274882 IBFT NAPAS CK NGUYEN THI HOA T09,970422-NGUYENTHIHOA",
        "2026-10-02,OUTFLOW,4500000,MBVCB.661033.CK NGUYEN THI HOA T10,970422-NGUYENTHIHOA",
        "2026-11-01,OUTFLOW,4500000,FT26305112 IBFT NAPAS CK NGUYEN THI HOA T11,970422-NGUYENTHIHOA",
        # Unseen brands sent to Tier 2 LLM
        "2026-09-12,OUTFLOW,125000,QR HIGHLANDS LANDMARK 81,HIGHLANDS-LM81",
        "2026-10-15,OUTFLOW,420000,POS MEDLATEC HA NOI,MEDLATEC-HN",
        "2026-11-10,OUTFLOW,260000,BHD STAR CINEPLEX,BHD-CINEMA",
        # Ambiguous P2P transfer in current month requiring user review
        "2026-11-18,OUTFLOW,2500000,FT2699112233 CK VO MINH HUNG,970407-VOMINHHUNG",
    ]
    res = api_client.post(
        "/api/v1/planner/sessions/unseen-csv-6m/cashflow/import-csv?consent_granted=true&ai_categorization_granted=true",
        content="\n".join(csv_lines),
        headers={"Content-Type": "text/csv"},
    ).raise_for_status().json()

    assert res["income_stable_vnd"] == 18_000_000
    assert res["expense_fixed_vnd"] == 4_500_000
    assert [item["memo"] for item in res["uncategorized_review_items"]] == [
        "FT2699112233 CK VO MINH HUNG"
    ]
    assert set(sent_prompts) == {"highlands landmark 81", "medlatec ha noi", "bhd star cineplex"}
    assert "nguyen thi hoa" not in " ".join(sent_prompts)
    assert "vo minh hung" not in " ".join(sent_prompts)
