"""Separate spendable reserve from goal principal held in the same product."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import ExecutionDraftRecord, FinancialPlan
from app.schemas.planner import ProductId


def earmarked_liquid_vnd(
    db: Session, session_id: str, liquid_balance_vnd: int, non_emergency_vnd: int,
) -> int:
    """Treat named emergency goals as earmarked, including after a plan replacement."""
    if liquid_balance_vnd <= non_emergency_vnd:
        return liquid_balance_vnd

    liquid_product = ProductId.TUI_THAN_TAI.value
    named_emergency_vnd = 0
    executed = db.execute(
        select(FinancialPlan.goals_json, FinancialPlan.goal_contributions_json, ExecutionDraftRecord.payload_json)
        .join(ExecutionDraftRecord, ExecutionDraftRecord.plan_id == FinancialPlan.id)
        .where(ExecutionDraftRecord.demo_session_id == session_id, ExecutionDraftRecord.executed)
    )
    for goals, planned, draft in executed:
        named = {goal["goal_id"] for goal in goals if goal.get("goal_type") == "EMERGENCY"}
        if not named:
            continue

        if (buckets := draft.get("goal_bucket_contributions")) is not None:
            named_emergency_vnd += sum(buckets.get(goal_id, {}).get(liquid_product, 0) for goal_id in named)
            continue

        # Old receipts can lack per-product attribution. Emergency goals use this
        # liquid product, and an installment adjustment supersedes the saved amount.
        contributed = planned or {}
        if adjustment := draft.get("installment_snapshot"):
            contributed = {
                change["goal_id"]: change["proposed_vnd"] for change in adjustment["proposal"]["changes"]
            }
        liquid_transfer = sum(t["amount_vnd"] for t in draft["transfers"] if t["product_id"] == liquid_product)
        named_emergency_vnd += min(liquid_transfer, sum(contributed.get(goal_id, 0) for goal_id in named))

    # Execution's existing non-emergency counter already accounts for other goal types.
    return min(liquid_balance_vnd, non_emergency_vnd + named_emergency_vnd)
