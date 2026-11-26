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
])
def test_unsupported_numeric_claims_fall_back(candidate, simulation):
    result = ground_explanation(candidate, simulation)
    assert result.used_fallback
    assert result.text == solver_explanation(simulation)


def test_swapping_fact_values_is_not_grounded(simulation):
    from app.services.grounding_validator import format_vnd
    text = f"Mức góp dự kiến {format_vnd(simulation.feasibility.gap_vnd)}/tháng."
    assert ground_explanation(text, simulation).used_fallback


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
