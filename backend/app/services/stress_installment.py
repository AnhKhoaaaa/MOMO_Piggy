"""Translate a verified normal-month stress schedule into executable installments."""

from collections import defaultdict

from app.schemas.planner import (
    GoalAllocationBreakdown,
    GoalBucketAllocation,
    ProductAllocation,
    ProductId,
    SavedStressPlan,
    SimulationResult,
)
from app.services.planner_contracts import PlanVersionConflictError
from app.services.policy_loader import PlannerPolicy
from app.services.portfolio_solver import EMERGENCY_GOAL_ID


def apply_stress_installment(
    simulation: SimulationResult,
    schedule: SavedStressPlan,
    month: int | None,
    policy: PlannerPolicy,
) -> tuple[SimulationResult, dict[str, int]]:
    """Use the verified transfers for this month or restore regular amounts after the schedule."""
    goals = {goal.goal_id: goal for goal in schedule.baseline_goal_allocations}
    if month is None:
        transfers = {
            goal_id: {bucket.product_id: bucket.monthly_vnd for bucket in goal.buckets}
            for goal_id, goal in goals.items()
        }
    else:
        point = schedule.monthly_schedule[month - 1]
        transfers = point.goal_transfers
        if sum(sum(buckets.values()) for buckets in transfers.values()) != point.total_contribution_vnd:
            raise PlanVersionConflictError("Lịch góp chưa có đủ phân bổ. Hãy tính lại trước khi lưu.")
    if EMERGENCY_GOAL_ID in transfers and EMERGENCY_GOAL_ID not in goals:
        goals[EMERGENCY_GOAL_ID] = GoalAllocationBreakdown(
            goal_id=EMERGENCY_GOAL_ID, title="Quỹ dự phòng", required_monthly_vnd=0, planned_monthly_vnd=0,
        )
    if set(transfers) - goals.keys():
        raise PlanVersionConflictError("Mục tiêu đã thay đổi. Hãy kiểm tra lại lịch góp.")

    totals: dict[ProductId, int] = defaultdict(int)
    contributions: dict[str, int] = {}
    allocations = []
    for goal_id, goal in goals.items():
        buckets = []
        for product, amount in sorted(transfers.get(goal_id, {}).items()):
            if amount:
                totals[product] += amount
                buckets.append(GoalBucketAllocation(
                    product_id=product, product_name=policy.products[product].name, monthly_vnd=amount,
                ))
        contributions[goal_id] = sum(bucket.monthly_vnd for bucket in buckets)
        allocations.append(goal.model_copy(update={
            "planned_monthly_vnd": contributions[goal_id], "buckets": buckets,
        }))
    planned = sum(totals.values())
    products = [
        ProductAllocation(
            product_id=pid, name=policy.products[pid].name, monthly_vnd=amount,
            ratio=amount / planned, annual_return=policy.products[pid].annual_return,
            max_drawdown_12m=policy.products[pid].max_drawdown_12m, liquidity_days=policy.products[pid].liquidity_days,
        )
        for pid, amount in sorted(totals.items())
    ]
    updated = simulation.model_dump() | {
        "planned_monthly_vnd": planned, "goal_allocations": allocations, "allocations_by_product": products,
        "saved_stress_plan": schedule, "stress_schedule_month": month,
    }
    return SimulationResult.model_validate(updated), contributions
