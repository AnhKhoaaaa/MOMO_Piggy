import json
from pathlib import Path

import pytest

from app.schemas.planner import SimulationResult
from app.services.grounding_validator import ground_explanation, solver_explanation
from app.services.execution_service import ExecutionService
from app.services.policy_loader import load_policy


@pytest.fixture
def simulation():
    fixture = json.loads((Path(__file__).parent / "fixtures/planner_contract_v1.json").read_text())
    return SimulationResult.model_validate({
        k: v for k, v in fixture["ready"].items() if k not in {"status", "plan_id"}
    })


@pytest.mark.parametrize("candidate", [
    "Mức góp dự kiến 999.999.999 VND/tháng.",
    "Lợi nhuận chắc chắn 99% mỗi năm.",
    "Bạn sẽ đạt mục tiêu sau 2 tháng.",
    "Lãi suất tham chiếu Quỹ Trái phiếu mở (TCBF / DCIP) là 75%.",
    "Đảm bảo có một tỷ đồng.",
    "Không phải Mức góp dự kiến 999 VND/tháng.",
    "Quỹ này luôn bảo toàn vốn.",
])
def test_unsupported_claims_fall_back(candidate, simulation):
    result = ground_explanation(candidate, simulation)
    assert result.used_fallback
    assert result.text == solver_explanation(simulation)


def test_swapping_fact_values_is_not_grounded(simulation):
    from app.services.grounding_validator import format_vnd
    text = f"Piggy đề xuất góp {format_vnd(simulation.safe_surplus_vnd)}/tháng."
    assert ground_explanation(text, simulation).used_fallback


def test_explanation_distinguishes_required_contribution_and_piggy_proposal(simulation):
    text = solver_explanation(simulation)
    assert "dữ liệu thu chi đang dùng, khoản dư an toàn là 2.000.000 VND/tháng" in text
    assert "Theo mô phỏng, mức cần góp để đạt mục tiêu là 1.000.000 VND/tháng" in text
    assert "Piggy đề xuất góp 1.000.000 VND/tháng" in text
    assert "còn thiếu" not in text


def test_explanation_distinguishes_budget_cap_and_shortfall(simulation):
    constrained = SimulationResult.model_validate({
        **simulation.model_dump(),
        "budget_vnd": 1000000,
        "total_monthly_required_vnd": 1500000,
        "feasibility": {"status": "OVER_BUDGET", "gap_vnd": 500000},
    })
    text = solver_explanation(constrained)
    assert "khoản dư an toàn là 2.000.000 VND/tháng" in text
    assert "Ngân sách dùng để tính là 1.000.000 VND/tháng" in text
    assert "mức cần góp để đạt mục tiêu là 1.500.000 VND/tháng" in text
    assert "Piggy đề xuất góp 1.000.000 VND/tháng" in text
    assert "Ngân sách khả dụng còn thiếu 500.000 VND/tháng" in text
    assert not ground_explanation(text, constrained).used_fallback


def test_solver_clauses_pass_and_negation_is_rejected(simulation):
    text = solver_explanation(simulation)
    assert not ground_explanation(text, simulation).used_fallback
    assert ground_explanation("Không phải " + text, simulation).used_fallback


def test_policy_rate_is_checked_for_the_correct_product(simulation):
    product = load_policy().products[simulation.allocations_by_product[0].product_id]
    from decimal import Decimal
    rate = format(Decimal(str(product.annual_return)) * 100, "f")
    if "." in rate:
        rate = rate.rstrip("0").rstrip(".")
    text = f"Lãi suất tham chiếu {product.name} là {rate.replace('.', ',')}%."
    assert not ground_explanation(text, simulation).used_fallback


def test_execution_entry_point_applies_grounding(db, simulation):
    assert ExecutionService(db).validate_explanation("Góp 999 tỷ nhé", simulation) == solver_explanation(simulation)


def test_no_surplus_explanation_gives_safe_next_step(simulation):
    zero = SimulationResult.model_validate({**simulation.model_dump(), "safe_surplus_vnd": 0,
        "budget_vnd": 0, "planned_monthly_vnd": 0, "allocations_by_product": [],
        "feasibility": {"status": "NO_SURPLUS", "gap_vnd": simulation.total_monthly_required_vnd}})
    text = solver_explanation(zero)
    assert "chưa có khoản dư an toàn để góp" in text
    assert "rà soát thu chi" in text
    assert "tính lại" in text
    assert not ground_explanation(text, zero).used_fallback
