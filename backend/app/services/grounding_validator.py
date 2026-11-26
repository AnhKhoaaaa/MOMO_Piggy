"""Conservative numeric grounding against typed Solver and policy facts."""

import re
from dataclasses import dataclass
from decimal import Decimal

from app.schemas.planner import SimulationResult
from app.services.policy_loader import PlannerPolicy, load_policy

_NUMERIC = re.compile(r"\d|[%％]|\b(?:triệu|tỷ|nghìn|ngàn|củ|lít|cành|trăm|chục|rưỡi|đồng|VND|USD)\b", re.IGNORECASE)


def format_vnd(value: int) -> str:
    return f"{value:,}".replace(",", ".") + " VND"


def solver_explanation(simulation: SimulationResult) -> str:
    return (
        f"Mức góp dự kiến {format_vnd(simulation.planned_monthly_vnd)}/tháng. "
        f"Mức cần để đạt mục tiêu {format_vnd(simulation.total_monthly_required_vnd)}/tháng. "
        f"Chênh lệch ngân sách {format_vnd(simulation.feasibility.gap_vnd)}/tháng."
    )


@dataclass(frozen=True)
class GroundingResult:
    text: str
    used_fallback: bool


def ground_explanation(
    candidate: str, simulation: SimulationResult, policy: PlannerPolicy | None = None,
) -> GroundingResult:
    """Accept numeric prose only when all clauses match approved typed facts.

    This deliberately falls back for valid but unsupported phrasing, spelled-out
    quantities, or additional claims. Matching a number elsewhere in the result
    is insufficient, since the same value can describe a different financial fact.
    """
    fallback = solver_explanation(simulation)
    if not candidate.strip():
        return GroundingResult(fallback, True)
    if not _NUMERIC.search(candidate):
        return GroundingResult(candidate, False)
    policy = policy if policy is not None else load_policy()
    facts = [
        f"Mức góp dự kiến {format_vnd(simulation.planned_monthly_vnd)}/tháng.",
        f"Mức cần để đạt mục tiêu {format_vnd(simulation.total_monthly_required_vnd)}/tháng.",
        f"Chênh lệch ngân sách {format_vnd(simulation.feasibility.gap_vnd)}/tháng.",
        f"Ngân sách khả dụng {format_vnd(simulation.budget_vnd)}/tháng.",
        f"Thặng dư an toàn {format_vnd(simulation.safe_surplus_vnd)}/tháng.",
    ]
    for allocation in simulation.allocations_by_product:
        product = policy.products[allocation.product_id]
        facts.append(f"Phân bổ {product.name} là {format_vnd(allocation.monthly_vnd)}/tháng.")
        for label, value in [
            ("Lãi suất tham chiếu", product.annual_return),
            ("Mức giảm kịch bản xấu", product.max_drawdown_12m),
        ]:
            percent = format(Decimal(str(value)) * 100, "f")
            if "." in percent:
                percent = percent.rstrip("0").rstrip(".")
            percent = percent.replace(".", ",")
            facts.append(f"{label} {product.name} là {percent}%.")
    pattern = "|".join(re.escape(fact) for fact in sorted(facts, key=len, reverse=True))
    remainder = re.sub(pattern, "", candidate, flags=re.IGNORECASE)
    if remainder.strip():
        return GroundingResult(fallback, True)
    return GroundingResult(candidate, False)
