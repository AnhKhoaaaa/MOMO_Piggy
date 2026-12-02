"""Compare future contributions on one budget, in integer principal (zero yield)."""
from app.schemas.planner import PlannerModel, Vnd
from app.services.errors import DomainValidationError
from app.services.expense_decision import ExpenseTerms
from app.services.portfolio_solver import MAX_MONTHS


class Commitment(PlannerModel):
    goal_id: str
    title: str
    remaining_vnd: Vnd
    monthly_vnd: Vnd


class GoalOutcome(PlannerModel):
    goal_id: str
    title: str
    next_vnd: Vnd
    contributed_vnd: Vnd
    completion_period: int | None


class BudgetScenario(PlannerModel):
    goals: list[GoalOutcome]
    next_refill_vnd: Vnd
    refill_vnd: Vnd
    outstanding_vnd: Vnd
    refill_completion_period: int | None


class RecoveryComparison(PlannerModel):
    budget_vnd: Vnd
    periods: int
    commitment_gap_vnd: Vnd
    keep: BudgetScenario | None = None
    refill_first: BudgetScenario | None = None
    note: str


def compare_budgets(terms: ExpenseTerms, draw: int, budget: int,
                    goals: list[Commitment], regular_reserve: Commitment | None) -> RecoveryComparison:
    donor = terms.flexible_goal_id
    if donor and donor not in {g.goal_id for g in goals}:
        raise DomainValidationError("Mục tiêu cho phép giảm góp đã thay đổi. Vui lòng chọn lại.")
    # The old reserve contribution is also a source for restoring the amount used.
    reserve_monthly = regular_reserve.monthly_vnd if regular_reserve else 0
    reserve_gap = regular_reserve.remaining_vnd if regular_reserve else 0
    required = sum(min(g.monthly_vnd, g.remaining_vnd) for g in goals)
    required += min(reserve_monthly, reserve_gap + draw)
    comparison = RecoveryComparison(
        budget_vnd=budget, periods=terms.periods, commitment_gap_vnd=max(0, required-budget),
        note="Từ kỳ tới, giả sử ngân sách và mức góp giữ nguyên, chưa góp thêm kỳ này. "
             "Mốc đạt tính theo tiền gốc, lãi 0%; số kỳ tính từ kỳ tới.",
    )
    if required > budget:
        comparison.note += " Ngân sách mới thiếu để giữ tất cả mức góp cũ."

    def simulate(flexible: str | None) -> BudgetScenario:
        left = {g.goal_id: g.remaining_vnd for g in goals}
        outcomes = {g.goal_id: GoalOutcome(goal_id=g.goal_id, title=g.title, next_vnd=0,
                    contributed_vnd=0, completion_period=0 if not g.remaining_vnd else None) for g in goals}
        outstanding, gap = draw, reserve_gap + draw
        result = BudgetScenario(goals=[], next_refill_vnd=0, refill_vnd=0, outstanding_vnd=draw,
                                refill_completion_period=0 if not draw else None)
        for period in range(1, MAX_MONTHS + 1):
            payments = {g.goal_id: min(g.monthly_vnd, left[g.goal_id]) for g in goals}
            regular = min(reserve_monthly, gap)
            spare = budget - regular - sum(payments.values())
            if spare < 0:
                # Only the explicitly flexible goal can absorb an income reduction.
                payments[flexible] += spare
                spare = 0
            extra = min(max(0, outstanding-regular), spare)
            if flexible:
                diverted = min(max(0, outstanding-regular-extra), payments[flexible])
                payments[flexible] -= diverted
                extra += diverted
            refill = min(outstanding, regular+extra)
            outstanding -= refill
            gap -= regular+extra
            if period == 1:
                result.next_refill_vnd = refill
            if period <= terms.periods:
                result.refill_vnd += refill
                result.outstanding_vnd = outstanding
            if outstanding == 0 and result.refill_completion_period is None:
                result.refill_completion_period = period
            for gid, amount in payments.items():
                outcome = outcomes[gid]
                left[gid] -= amount
                if period == 1:
                    outcome.next_vnd = amount
                if period <= terms.periods:
                    outcome.contributed_vnd += amount
                if not left[gid] and outcome.completion_period is None:
                    outcome.completion_period = period
            if regular + extra + sum(payments.values()) == 0:
                break
        result.goals = list(outcomes.values())
        return result

    if required <= budget:
        comparison.keep = simulate(None)
    if donor and (draw or required > budget):
        flexible_goal = next(g for g in goals if g.goal_id == donor)
        flexible_amount = min(flexible_goal.monthly_vnd, flexible_goal.remaining_vnd)
        if required - flexible_amount <= budget:
            comparison.refill_first = simulate(donor)
    return comparison
