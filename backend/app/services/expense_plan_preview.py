"""Counterfactual plan projections. No ledger, saved goals or posted capital writes."""
from pydantic import Field
from app.schemas.planner import PlannerModel, Vnd, InstallmentChange
from app.services.financial_context import financial_context, remaining_goals
from app.services.portfolio_solver import PortfolioSolver
from app.services.sandbox_adapter import month_start
from app.services.planner_contracts import PlanVersionConflictError


class ExpensePlanPreview(PlannerModel):
    plan_id: str
    plan_version: int
    previous_monthly_vnd: Vnd
    current_monthly_vnd: Vnd
    current_budget_vnd: Vnd
    already_contributed_vnd: Vnd = 0
    protected_goal_id: str | None
    changes: list[InstallmentChange]
    next_monthly_vnd: Vnd | None = None
    next_changes: list[InstallmentChange] = Field(default_factory=list)
    next_status: str
    effective_risk_level: int
    assumptions: str


def build_expense_plan_preview(db, sid, state, cash, terms, funding, capacity):
    plan = state.active_plan
    if not plan:
        return None
    facts = financial_context(db, sid)
    goals = remaining_goals(facts, plan.goals)
    prior = {a.goal_id: a.planned_monthly_vnd for a in plan.simulation.goal_allocations}
    candidates = [g for g in goals if g.goal_id != terms.flexible_goal_id]
    high = [g for g in candidates if g.priority == 'HIGH']
    protected = high[0].goal_id if len(high) == 1 else candidates[0].goal_id if len(candidates) == 1 else None
    scenario = cash.model_copy(deep=True)
    scenario.emergency_fund.current_vnd = funding.reserve_after_vnd
    scenario.emergency_fund.is_sufficient = funding.reserve_after_vnd >= cash.emergency_fund.target_vnd
    solver = PortfolioSolver()
    current, amounts = None, {}
    if plan.status == 'DRAFT' and not state.current_period_contributed_vnd:
        current, amounts = solver.solve_with_details(scenario, facts.solver_inputs(goals),
            plan.requested_risk_level or plan.simulation.effective_risk_level,
            plan.simulation.skip_emergency_fund or False, capacity,
            installment_limits=prior, protected_goal_id=protected)

    def changes(simulation):
        return [InstallmentChange(goal_id=a.goal_id, title=a.title,
            previous_vnd=prior.get(a.goal_id, 0), proposed_vnd=a.planned_monthly_vnd,
            delta_vnd=a.planned_monthly_vnd-prior.get(a.goal_id, 0), is_protected=a.goal_id == protected)
            for a in simulation.goal_allocations]

    # These contributions are assumptions for the next-period projection ONLY.
    # Never save them as actual external savings or posted ledger principal.
    projected = facts.model_copy(deep=True)
    projected.effective_date = month_start(facts.effective_date, 1)
    projected.posted_principal = {gid: facts.posted_principal.get(gid, 0)+amounts.get(gid, 0)
        for gid in {g.goal_id for g in goals}}
    future = None
    remaining = [g for g in goals if g.existing_savings_vnd+projected.posted_principal.get(g.goal_id, 0) < g.target_amount_vnd]
    next_status = 'NO_REMAINING_GOALS'
    if not remaining and not scenario.emergency_fund.is_sufficient:
        next_status = 'RESERVE_REFILL_REQUIRED'
    if remaining:
        try:
            future_goals = remaining_goals(projected, remaining)
        except PlanVersionConflictError:
            next_status = 'REQUIRES_NEW_DEADLINE'
        else:
            # Include any emergency allocation assumed to be contributed this period.
            scenario.emergency_fund.current_vnd += amounts.get('__emergency_fund__', 0)
            scenario.emergency_fund.is_sufficient = scenario.emergency_fund.current_vnd >= scenario.emergency_fund.target_vnd
            future = solver.solve(scenario, projected.solver_inputs(future_goals),
                plan.requested_risk_level or plan.simulation.effective_risk_level,
                plan.simulation.skip_emergency_fund or False,
                terms.future_budget_cap_vnd if terms.future_budget_cap_vnd is not None else plan.simulation.monthly_budget_override_vnd)
            next_status = future.feasibility.status
    return ExpensePlanPreview(plan_id=plan.plan_id, plan_version=plan.version,
        previous_monthly_vnd=plan.simulation.planned_monthly_vnd,
        current_monthly_vnd=current.planned_monthly_vnd if current else 0, current_budget_vnd=capacity,
        already_contributed_vnd=state.current_period_contributed_vnd,
        protected_goal_id=protected, changes=changes(current) if current else [],
        next_monthly_vnd=future.planned_monthly_vnd if future else (0 if next_status == 'NO_REMAINING_GOALS' else None),
        next_changes=changes(future) if future else [], next_status=next_status,
        effective_risk_level=(current or future or plan.simulation).effective_risk_level,
        assumptions='Giả sử bạn xác nhận khoản chi và góp đúng đề xuất kỳ này; thu nhập, chi thường xuyên và lợi suất giả định giữ nguyên. '
            'Mức kỳ sau đã xét thời hạn còn lại và phần góp giả định kỳ này. Đây là mô phỏng, chưa ghi nhận chi, chưa góp tiền hoặc sửa bản lưu.')
