"""Tests for Wave 1 Product Handoff business rules (BR-01..BR-20)."""

from datetime import date
from unittest.mock import AsyncMock

import pytest

from app.schemas.planner import GoalExtractionResult, PendingClarification, PlanGenerateRequest, ProductId
from app.services.budget_reference import budget_query, static_fallback_range
from app.services.goal_nlp_service import GoalNLPService
from app.services.policy_loader import load_policy
from app.services.product_qa_service import prospectus_answer
from app.services.suitability_service import SuitabilityRequest, assess_suitability


def test_br09_br10_br16_br17_policy_labels_and_rates() -> None:
    policy = load_policy()
    assert policy.products[ProductId.TUI_THAN_TAI].min_order_vnd == 20_000
    assert "Hợp tác kinh doanh" in policy.products[ProductId.TUI_THAN_TAI].name
    assert policy.products[ProductId.TIET_KIEM_NGAN].annual_return == pytest.approx(0.0475)
    assert policy.products[ProductId.TIET_KIEM_6M].annual_return == pytest.approx(0.066)
    assert policy.products[ProductId.QUY_CO_PHIEU].annual_return == pytest.approx(0.12)
    for pid in (ProductId.QUY_TRAI_PHIEU, ProductId.QUY_CAN_BANG, ProductId.QUY_CO_PHIEU):
        name = policy.products[pid].name
        for ticker in ("TCBF", "DCIP", "VIBF", "VESAF", "DCDS"):
            assert ticker not in name
    assert policy.allocation_matrix.lt_12m.default == {ProductId.TIET_KIEM_NGAN: 1.0}
    assert policy.allocation_matrix.m12_to_35m.risk_1 == {ProductId.TIET_KIEM_6M: 1.0}
    assert policy.allocation_matrix.m12_to_35m.risk_2 == {
        ProductId.TIET_KIEM_6M: 0.50,
        ProductId.QUY_TRAI_PHIEU: 0.50,
    }


@pytest.mark.parametrize(
    ("q1", "q2", "q3", "horizon", "expected_willingness", "expected_final", "expected_vetoes"),
    [
        (1, 4, 4, 60, 1, 1, ["ABSOLUTE_LOSS_AVERSION"]),
        (4, 1, 4, 60, 1, 1, ["ABSOLUTE_LOSS_AVERSION"]),
        (4, 4, 1, 60, 3, 3, ["FIRST_TIME_INVESTOR_CAP"]),
        (4, 4, 4, 60, 5, 5, []),
        (4, 4, 4, 24, 5, 3, []),
        (4, 4, 4, 10, 5, 1, []),
        (2, 2, 2, None, 2, 2, []),
    ],
)
def test_br12_suitability_scoring_vetoes_and_capacity_cap(
    q1, q2, q3, horizon, expected_willingness, expected_final, expected_vetoes,
) -> None:
    res = assess_suitability(
        SuitabilityRequest(
            q1_loss_reaction=q1,
            q2_return_volatility=q2,
            q3_experience=q3,
            horizon_months=horizon,
        ),
        today=date(2026, 11, 30),
    )
    assert res.willingness_level == expected_willingness
    assert res.final_risk_level == expected_final
    assert res.veto_reasons == expected_vetoes
    assert res.allowed_manual_levels == list(range(1, expected_final + 1))


def test_br12_suitability_http_endpoint(api_client) -> None:
    resp = api_client.post(
        "/api/v1/planner/suitability/assess",
        json={"q1_loss_reaction": 3, "q2_return_volatility": 3, "q3_experience": 1, "horizon_months": 48},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["final_risk_level"] == 3
    assert body["veto_reasons"] == ["FIRST_TIME_INVESTOR_CAP"]


def test_br20_expanded_product_qa_and_unverified_rejection() -> None:
    ttt = prospectus_answer("Bản chất và rút tiền Túi Thần Tài thế nào?")
    assert ttt is not None and ttt.status == "PRODUCT_QA"
    assert "Finsight" in ttt.ai_explanation and "T+0" in ttt.ai_explanation

    vibf = prospectus_answer("Phí bán VIBF và ngày tiền về ra sao?")
    assert vibf is not None and vibf.status == "PRODUCT_QA"
    assert "0,1%" in vibf.ai_explanation and "T+4" in vibf.ai_explanation and "Gắn Kết" in vibf.ai_explanation

    vesaf = prospectus_answer("Bán VESAF bao lâu nhận tiền?")
    assert vesaf is not None and vesaf.status == "PRODUCT_QA"
    assert "T+2" in vesaf.ai_explanation and "Tăng trưởng Chiến lược" in vesaf.ai_explanation

    mixed = prospectus_answer("Phí bán VIBF và DCIP có giống nhau không?")
    assert mixed is not None and mixed.status == "PRODUCT_QA_UNAVAILABLE"


async def test_br19_ef_excluded_from_web_search_and_static_fallback_for_motorbike() -> None:
    assert budget_query("Quỹ dự phòng khẩn cấp", "Mình muốn lập quỹ khẩn cấp 6 tháng") is None
    assert static_fallback_range("Quỹ khẩn cấp", date(2026, 11, 30)) is None

    gateway = AsyncMock()
    gateway.search_budget_range.return_value = None
    gateway.generate_structured.return_value = GoalExtractionResult(
        intent="CREATE_PLAN",
        goals=[{"title": "Mua xe máy", "target_amount_vnd": None, "horizon_months": 12}],
    )
    res = await GoalNLPService(gateway, rule_extraction=False).analyze(
        PlanGenerateRequest(raw_text="Mình muốn mua xe máy trong 1 năm")
    )
    assert isinstance(res, PendingClarification)
    assert res.budget_range is not None
    assert res.budget_range.low.amount_vnd == 25_000_000
    assert res.budget_range.high.amount_vnd == 55_000_000
    gateway.search_budget_range.assert_awaited_once()
