"""Financial labels must distinguish recorded spending from an unpaid scenario."""
import pytest
from unittest.mock import AsyncMock
from app.schemas.planner import GoalExtractionResult
from test_authoritative_turn_context import typed_agent


@pytest.mark.parametrize("new_expense", [0, 3_000_000])
def test_tuan_kiet_budget_explanation_and_draft_preserve_the_three_scopes(api_client, new_expense, typed_agent):
    # Real-provider failure: router says recalculate despite a new unpaid amount.
    typed_agent['operation'] = 'recalculate'
    typed_agent['nlp'].analyze = AsyncMock(return_value=GoalExtractionResult(intent='ADJUST_PLAN', shock_expense_vnd=3_000_000))
    root = f"/api/v1/planner/sessions/budget-labels-{new_expense}"
    flow = api_client.post(root + "/cashflow/analyze", json={
        "consent_granted": True, "persona_id": "tuan_kiet",
    }).raise_for_status().json()
    for item in flow["uncategorized_review_items"]:
        flow = api_client.put(root + "/cashflow/review", json={
            "transaction_id": item["tx_id"],
            "category": "ONE_OFF" if item["amount_vnd"] == 4_000_000 else "EXPENSE_OTHER",
        }).raise_for_status().json()
    assert flow["safe_surplus_vnd"] == 11_100_000
    assert flow["period_budget_vnd"] == 7_100_000
    plan = api_client.post(root + "/plan/solve", json={"risk_level": 3, "skip_emergency_fund": True, "goals": [
        {"goal_id": "jp", "title": "Đi Nhật", "target_amount_vnd": 50_000_000, "horizon_months": 12, "priority": "HIGH"},
        {"goal_id": "house", "title": "Mua nhà", "target_amount_vnd": 400_000_000, "horizon_months": 60},
    ]}).raise_for_status().json()
    state_path = root + "/state?include_withdrawal_capacity=true"
    before = api_client.get(state_path).raise_for_status().json()
    if new_expense:
        response = api_client.post(root + "/plan/generate", json={
            "raw_text": "Tháng này mình phát sinh thêm 3 triệu tiền chi tiêu. Đừng làm ảnh hưởng mục tiêu đi Nhật nhé.",
            "preview": True,
        }).raise_for_status().json()
        proposal = response["installment_proposal"]
        text = response["ai_explanation"]
        assert "Ngân sách góp tháng này theo giao dịch đã ghi nhận là 7.100.000 VND" in text
        assert "Khoản chi dự kiến thêm 3.000.000 VND chưa được ghi nhận hoặc trừ khỏi ví" in text
        assert "Ngân sách còn lại sau chi dự kiến là 4.100.000 VND" in text
        assert "Chi một lần đã ghi nhận trong tháng là 4.000.000 VND" in text
        assert "Chi một lần đã ghi nhận trong tháng là 7.000.000" not in text
        assert "Piggy đề xuất góp tổng cộng 9.400.000 VND/tháng" not in text
        typed_agent['nlp'].analyze.assert_awaited_once()
    else:
        proposal = before["installment_proposal"]
    assert proposal["budget_context"] == {
        "regular_surplus_vnd": 11_100_000,
        "recorded_period_budget_vnd": 7_100_000,
        "additional_planned_expense_vnd": new_expense,
        "scenario_period_budget_vnd": 7_100_000 - new_expense,
    }
    assert proposal["proposed_total_vnd"] == 7_100_000 - new_expense
    changes = {item["goal_id"]: item for item in proposal["changes"]}
    assert changes["jp"]["proposed_vnd"] == changes["jp"]["previous_vnd"] == 4_100_000
    after = api_client.get(state_path).raise_for_status().json()
    assert after["installment_proposal"] == proposal
    assert after["active_plan"] == before["active_plan"]
    assert after["wallet_balance_vnd"] == before["wallet_balance_vnd"]
    assert after["period_budget_vnd"] == 7_100_000
    draft = api_client.post(root + f"/plan/{plan['plan_id']}/execution-draft", params={
        "proposal_id": proposal["proposal_id"],
    }).raise_for_status().json()
    assert draft["total_vnd"] == proposal["proposed_total_vnd"]
    assert api_client.get(state_path).json()["current_period_contributed_vnd"] == 0
