from decimal import Decimal
from types import SimpleNamespace

import pytest

from app.schemas.planner import GoalProjection, PlanGenerateRequest
from app.services.portfolio_solver import future_value
from app.services.product_qa_service import projection_answer


@pytest.mark.parametrize("month,drawdown,target", [
    (60, "-0.112", 400_000_000),
    (6, "-0.112", 400_000_000),
    (60, "0", 400_000_000),
    (60, "-0.112", 300_000_000),
    (0, "-0.112", 400_000_000),
])
def test_adverse_explanation_uses_saved_assumptions_and_exact_gap(month, drawdown, target):
    goal = GoalProjection(goal_id="house", title="Mua nhà",
        target_amount_vnd=target, horizon_months=60, expected_completion_month=60,
        initial_vnd=0, monthly_vnd=5_300_000, annual_rate=Decimal("0.094"), drawdown=Decimal(drawdown))
    response = projection_answer(SimpleNamespace(goal_projections=[goal]),
        "house", month, PlanGenerateRequest(raw_text="Mua nhà bất lợi bao nhiêu?"))
    value = future_value(0, 5_300_000, Decimal("0.094"), month)
    adverse = int(value * (1 + Decimal(drawdown) * min(month, 12) / 12))
    text = response.ai_explanation
    assert f"{adverse:,}".replace(",", ".") in text
    assert "9,4%/năm" in text
    assert "bình quân gia quyền" in text
    assert "chưa làm tròn" in text
    assert "xác suất" in text
    if adverse < target:
        assert f"{target-adverse:,}".replace(",", ".") in text
        assert "tăng mức góp hoặc kéo dài thời hạn" in text
        assert "số kỳ còn lại" in text
    else:
        assert "chưa cần bù thiếu" in text
    if month == 60 and drawdown == "-0.112" and target == 400_000_000:
        assert "403.972.885" in text and "358.727.922" in text and "41.272.078" in text
        assert "11,2%" in text


def test_legacy_projection_does_not_invent_assumptions():
    goal = GoalProjection(goal_id="house", title="Mua nhà", target_amount_vnd=400_000_000,
        horizon_months=60, expected_completion_month=60)
    old = SimpleNamespace(goal_projections=[goal], goal_allocations=[object()],
        projection_series=[SimpleNamespace(month=60, expected_vnd=410_000_000, pessimistic_vnd=370_000_000)])
    answer = projection_answer(old, "house", 60, PlanGenerateRequest(raw_text="Mua nhà bất lợi?"))
    assert "Bản cũ" in answer.ai_explanation
    assert "30.000.000" in answer.ai_explanation
    assert "%/năm" not in answer.ai_explanation
