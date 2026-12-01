"""Policy-driven portfolio math. VND outputs are integers; compounding uses Decimal."""

from bisect import bisect_left
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_CEILING, ROUND_FLOOR, Decimal, localcontext
from fractions import Fraction

from pydantic import TypeAdapter, ValidationError

from app.schemas.planner import (
    SimulationBasis, GoalFundingBasis, PeriodFundingSchedule, PeriodGoalFunding,
    CashflowAnalyzeResponse,
    CashflowCalculationContext,
    CutLeaksOption,
    ExtendHorizonOption,
    FeasibilityResult,
    LeakCut,
    ProductAllocation,
    ProductId,
    ProjectionPoint,
    ReduceTargetOption,
    RiskLevel,
    SimulationResult,
    SolverGoal,
    TradeoffOption,
)
from app.services.errors import DomainValidationError
from app.services.ledger_service import require_vnd
from app.services.policy_loader import PlannerPolicy, load_policy
from app.services.sandbox_adapter import planning_date
from app.services.suitability_service import capacity_cap_for_horizon

MAX_MONTHS = 1200
HORIZON_BANDS = ((1, 11), (12, 35), (36, 60), (61, MAX_MONTHS))
EMERGENCY_GOAL_ID = "__emergency_fund__"
ZERO = Decimal(0)
ONE = Decimal(1)


def cashflow_calculation_context(
    cashflow: CashflowAnalyzeResponse, *, policy_version: str,
    calculation_date: date | None = None,
) -> CashflowCalculationContext:
    """Persist the actual numeric inputs, independently of their net surplus."""
    return CashflowCalculationContext(
        income_stable_vnd=cashflow.income_stable_vnd,
        expense_fixed_vnd=cashflow.expense_fixed_vnd,
        expense_var_avg_vnd=cashflow.expense_var_avg_vnd,
        emergency_target_vnd=cashflow.emergency_fund.target_vnd,
        emergency_current_vnd=cashflow.emergency_fund.current_vnd,
        policy_version=policy_version,
        calculation_date=calculation_date or planning_date(),
        source_kind=cashflow.source_kind,
        regular_safe_surplus_vnd=cashflow.regular_safe_surplus_vnd,
        one_off_expense_vnd=cashflow.one_off_expense_vnd,
        hypothetical_expense_vnd=max(0, cashflow._basis.additional_expenses_vnd - cashflow.one_off_expense_vnd) if cashflow._basis else 0,
        one_off_transaction_ids=sorted(row.tx_id for row in cashflow.expense_transactions if row.one_off),
    )


def future_value(
    initial_vnd: int | Decimal, monthly_vnd: int, annual_rate: Decimal, months: int
) -> Decimal:
    """End-of-month annuity, including existing capital exactly once."""
    with localcontext() as context:
        context.prec = 64
        r = annual_rate / 12
        growth = (1 + r) ** months
        return Decimal(initial_vnd) * growth + Decimal(monthly_vnd) * (
            (growth - 1) / r if r else months
        )


def monthly_payment(
    target: int, initial: int, annual_rate: Decimal, months: int, unit: int = 100_000
) -> int:
    if type(months) is not int or not 1 <= months <= MAX_MONTHS:
        raise DomainValidationError(
            f"Horizon must be between 1 and {MAX_MONTHS} months"
        )
    if type(unit) is not int or unit <= 0:
        raise DomainValidationError("Rounding unit must be positive")
    with localcontext() as context:
        context.prec = 64
        r = annual_rate / 12
        growth = (1 + r) ** months
        gap = max(ZERO, Decimal(target) - Decimal(initial) * growth)
        raw = gap / months if (not r or months == 1) else gap * r / (growth - 1)
        return int((raw / unit).to_integral_value(rounding=ROUND_CEILING)) * unit


@dataclass
class GoalSchedule:
    goal: SolverGoal
    weights: dict[ProductId, float]
    required: int
    initial: int
    allocations: dict[ProductId, int] | None = None


@dataclass(frozen=True)
class AcceleratedHorizon:
    months: int
    extra_monthly_vnd: int
    baseline_monthly_vnd: int


class PortfolioSolver:
    def __init__(self, policy: PlannerPolicy | None = None):
        self.policy = policy or load_policy()

    def _rounding_unit(self, amount_vnd: int) -> int:
        """BR-04: use 50k rounding below 3M VND/month and policy 100k step at/above 3M."""
        default_unit = self.policy.cashflow.rounding_unit_vnd
        return 50_000 if 0 < amount_vnd < 3_000_000 else default_unit

    def _weights(
        self, months: int, risk: int, safety_locked: bool
    ) -> dict[ProductId, float]:
        matrix = self.policy.allocation_matrix
        band = (
            matrix.lt_12m
            if months < 12
            else matrix.m12_to_35m
            if months < 36
            else matrix.m36_to_60m
            if months <= 60
            else matrix.gt_60m
        )
        weights = (
            band.default
            if months < 12
            else band.risk_1
            if risk == 1
            else band.risk_2
            if risk == 2
            else band.risk_3
            if risk == 3
            else band.risk_4_5
        )
        if safety_locked:
            filtered = {
                p: w
                for p, w in weights.items()
                if self.policy.products[p].group
                in ("LIQUIDITY", "SAVINGS_SHORT", "SAVINGS_MED")
            }
            total = sum(filtered.values())
            if total > 0:
                weights = {p: w / total for p, w in filtered.items()}
            else:
                weights = {}
        return dict(weights) or (
            {ProductId.TIET_KIEM_6M: 1.0}
            if months >= 12
            else {ProductId.TIET_KIEM_NGAN: 1.0}
        )

    def _rate(self, weights: dict[ProductId, int | float]) -> Decimal:
        total = sum(Decimal(str(w)) for w in weights.values())
        if not total:
            return ZERO
        return (
            sum(
                (
                    Decimal(str(w))
                    * Decimal(str(self.policy.products[p].annual_return))
                    for p, w in weights.items()
                ),
                ZERO,
            )
            / total
        )

    def _goal_risk(self, goal: SolverGoal, risk: int) -> int:
        return 1 if goal.goal_type == "EMERGENCY" else min(
            risk, capacity_cap_for_horizon(goal.horizon_months)
        )

    def _goal_weights(
        self, goal: SolverGoal, risk: int, locked: bool
    ) -> dict[ProductId, float]:
        if goal.goal_type == "EMERGENCY":
            return {ProductId.TUI_THAN_TAI: 1.0}
        return self._weights(goal.horizon_months, self._goal_risk(goal, risk), locked)

    def _goal_schedules(
        self, goals: list[SolverGoal], risk: int, locked: bool
    ) -> list[GoalSchedule]:
        schedules = []
        for goal in goals:
            weights = self._goal_weights(goal, risk, locked)
            schedules.append(
                GoalSchedule(
                    goal,
                    weights,
                    self._required(goal, weights),
                    goal.existing_savings_vnd,
                )
            )
        return schedules

    def _emergency_reserve(
        self, budget: int, goal_required: int, emergency_due: int
    ) -> int:
        unit = self.policy.cashflow.rounding_unit_vnd
        ratio = Fraction(str(self.policy.emergency_fund.multi_goal_reserve_ratio))
        if goal_required <= budget:
            # Never let automatic emergency reserve push an otherwise affordable goal over budget.
            max_reserve = ((budget - goal_required) // unit) * unit
        else:
            # Keep one whole installment available to user goals when any still need funding.
            max_reserve = max(0, budget // unit - bool(goal_required)) * unit
        desired = -(-budget * ratio // unit) * unit
        reserve = min(desired, max_reserve, emergency_due)
        return (
            reserve
            if reserve >= self.policy.products[ProductId.TUI_THAN_TAI].min_order_vnd
            else 0
        )

    def _emergency_schedule(
        self, target: int, current: int, reserve: int
    ) -> GoalSchedule:
        horizon = min(MAX_MONTHS, max(1, (target - current + reserve - 1) // reserve))
        goal = SolverGoal(
            goal_id=EMERGENCY_GOAL_ID,
            title="Quỹ khẩn cấp",
            target_amount_vnd=target,
            existing_savings_vnd=current,
            horizon_months=horizon,
            priority="HIGH",
            goal_type="EMERGENCY",
        )
        # The automatic reserve is a contribution policy. User goals drive affordability.
        return GoalSchedule(goal, {ProductId.TUI_THAN_TAI: 1.0}, reserve, current)

    def _split(
        self, amount: int, weights: dict[ProductId, float]
    ) -> dict[ProductId, int]:
        if not amount:
            return {}
        ratios = {p: Fraction(str(w)) for p, w in weights.items() if w > 0}
        total = sum(ratios.values())
        if not total:
            ratios, total = {ProductId.TUI_THAN_TAI: Fraction(1)}, Fraction(1)
        exact = {p: Fraction(amount) * w / total for p, w in ratios.items()}
        split = {p: int(v) for p, v in exact.items()}
        for p in sorted(split, key=lambda p: (-(exact[p] - split[p]), p.value))[
            : amount - sum(split.values())
        ]:
            split[p] += 1
        pool = 0
        popped_drawdowns: list[float] = []
        for p in list(split):
            if split[p] < self.policy.products[p].min_order_vnd:
                popped_drawdowns.append(abs(self.policy.products[p].max_drawdown_12m))
                pool += split.pop(p)
        if pool:
            max_popped_dd = max(popped_drawdowns)
            same_or_lower_risk = [
                p
                for p in split
                if abs(self.policy.products[p].max_drawdown_12m) <= max_popped_dd
            ]
            if same_or_lower_risk:
                best = max(
                    same_or_lower_risk,
                    key=lambda p: (self.policy.products[p].annual_return, p.value),
                )
                split[best] += pool
            else:
                fallback = ProductId.TUI_THAN_TAI
                if (
                    pool + split.get(fallback, 0)
                    >= self.policy.products[fallback].min_order_vnd
                ):
                    split[fallback] = split.get(fallback, 0) + pool
                else:
                    eligible = [
                        p
                        for p in split
                        if self.policy.products[p].group
                        in ("LIQUIDITY", "SAVINGS_SHORT", "SAVINGS_MED")
                    ]
                    if eligible:
                        p = max(
                            eligible,
                            key=lambda p: (self.policy.products[p].annual_return, p.value),
                        )
                        split[p] += pool
        return {p: n for p, n in split.items() if n > 0}

    def _required(self, goal: SolverGoal, weights: dict[ProductId, float]) -> int:
        raw = monthly_payment(
            goal.target_amount_vnd,
            goal.existing_savings_vnd,
            self._rate(weights),
            goal.horizon_months,
            1,
        )
        if raw == 0:
            return 0
        unit = self._rounding_unit(raw)
        candidate = ((raw + unit - 1) // unit) * unit
        seen = set()
        for _ in range(16):
            allocated = self._split(candidate, weights)
            rate = self._rate(allocated) if allocated else self._rate(weights)
            raw_needed = monthly_payment(
                goal.target_amount_vnd,
                goal.existing_savings_vnd,
                rate,
                goal.horizon_months,
                1,
            )
            needed_unit = self._rounding_unit(raw_needed)
            needed = (
                ((raw_needed + needed_unit - 1) // needed_unit) * needed_unit
                if raw_needed
                else 0
            )
            if needed == candidate:
                return candidate
            seen.add(candidate)
            if needed in seen:
                return max(candidate, needed)
            candidate = needed
        raise ValueError("Portfolio minimum-order allocation did not converge")

    @staticmethod
    def _budgets(schedules: list[GoalSchedule], budget: int) -> list[int]:
        remaining, result = budget, [0] * len(schedules)
        pending = {i for i, state in enumerate(schedules) if state.required}
        priority = {"HIGH": 3, "MEDIUM": 2, "LOW": 1}
        while pending and remaining:
            weights = {
                i: schedules[i].required * priority[schedules[i].goal.priority]
                for i in pending
            }
            total = sum(weights.values())
            exact = {i: Fraction(remaining * weights[i], total) for i in pending}
            proposed = {i: int(exact[i]) for i in pending}
            for i in sorted(pending, key=lambda i: (-(exact[i] - proposed[i]), i))[
                : remaining - sum(proposed.values())
            ]:
                proposed[i] += 1
            for i in sorted(pending):
                addition = min(proposed[i], schedules[i].required - result[i])
                result[i] += addition
                remaining -= addition
            pending = {i for i in pending if result[i] < schedules[i].required}
        return result

    def _allocate_goals(
        self, schedules: list[GoalSchedule], budgets: list[int]
    ) -> tuple[dict[ProductId, int], dict[str, int]]:
        allocations: dict[ProductId, int] = {}
        contributions: dict[str, int] = {}
        for state, amount in zip(schedules, budgets, strict=True):
            state.allocations = self._split(amount, state.weights)
            contributions[state.goal.goal_id] = sum(state.allocations.values())
            for product, value in state.allocations.items():
                allocations[product] = allocations.get(product, 0) + value
        return allocations, contributions

    def recover_goal_contributions(
        self, goals: list[SolverGoal], simulation: SimulationResult
    ) -> dict[str, int] | None:
        """Recover attribution for a saved Contract v1 result from this solver."""
        goals = [goal.model_copy(update={"existing_savings_vnd": goal.existing_savings_vnd + simulation.funded_principal_by_goal.get(goal.goal_id, 0)}) for goal in goals]
        locked = simulation.risk_cap_reason == "EMERGENCY_FUND_INSUFFICIENT"
        schedules = self._goal_schedules(goals, simulation.effective_risk_level, locked)
        goal_required = sum(state.required for state in schedules)
        ef_required = simulation.total_monthly_required_vnd - goal_required
        if ef_required < 0 or (
            ef_required
            and (not locked or any(goal.goal_type == "EMERGENCY" for goal in goals))
        ):
            return None

        # The snapshot contains the original reserve through the required total.
        # Reusing it avoids depending on today's cashflow or wallet balances.
        reserve = min(simulation.budget_vnd, ef_required)
        budgets = self._budgets(schedules, simulation.budget_vnd - reserve)
        products, contributions = self._allocate_goals(schedules, budgets)
        if reserve:
            product = ProductId.TUI_THAN_TAI
            emergency = self._split(reserve, {product: 1.0}).get(product, 0)
            contributions[EMERGENCY_GOAL_ID] = emergency
            if emergency:
                products[product] = products.get(product, 0) + emergency
        saved = {
            item.product_id: item.monthly_vnd
            for item in simulation.allocations_by_product
        }
        if (
            products != saved
            or sum(contributions.values()) != simulation.planned_monthly_vnd
        ):
            return None
        return contributions

    def estimate_accelerated_horizon(
        self, cashflow: CashflowAnalyzeResponse, goals: list[SolverGoal],
        goal_id: str, extra_monthly_vnd: int, risk_level: int, skip_ef: bool = False,
        budget_override_vnd: int | None = None,
    ) -> AcceleratedHorizon:
        extra = require_vnd(extra_monthly_vnd, positive=True)
        if extra > cashflow.expense_var_avg_vnd:
            raise ValueError("Spending cut exceeds variable spending")
        simulation, contributions = self.solve_with_details(
            cashflow, goals, risk_level, skip_ef, budget_override_vnd,
        )
        selected = next((g for g in goals if g.goal_id == goal_id), None)
        if selected is None:
            raise ValueError("Unknown goal")
        monthly = contributions[goal_id] + extra
        locked = simulation.risk_cap_reason is not None
        base_risk = (
            min(risk_level, self.policy.emergency_fund.insufficient_risk_cap)
            if locked
            else risk_level
        )
        for months in range(1, selected.horizon_months + 1):
            proposed = selected.model_copy(update={"horizon_months": months})
            weights = self._goal_weights(proposed, base_risk, locked)
            required = self._required(proposed, weights)
            if required > monthly:
                continue
            updated = [proposed if g.goal_id == goal_id else g for g in goals]
            scenario = cashflow.model_copy(update={
                "safe_surplus_vnd": cashflow.safe_surplus_vnd + extra,
                "expense_var_avg_vnd": cashflow.expense_var_avg_vnd - extra,
            })
            _, actual = self.solve_with_details(
                scenario, updated, risk_level, skip_ef, budget_override_vnd,
            )
            if actual[goal_id] >= required:
                return AcceleratedHorizon(
                    months=months, extra_monthly_vnd=extra,
                    baseline_monthly_vnd=contributions[goal_id],
                )
        raise ValueError("This spending cut is insufficient for the current target")

    def solve(
        self,
        cashflow: CashflowAnalyzeResponse,
        goals: list[SolverGoal],
        risk_level: int,
        skip_ef: bool = False,
        budget_override_vnd: int | None = None,
        *, protected_goal_ids: set[str] | None = None,
    ) -> SimulationResult:
        return self.solve_with_details(
            cashflow, goals, risk_level, skip_ef, budget_override_vnd, protected_goal_ids=protected_goal_ids
        )[0]

    def solve_with_details(
        self,
        cashflow: CashflowAnalyzeResponse,
        goals: list[SolverGoal],
        risk_level: int,
        skip_ef: bool = False,
        budget_override_vnd: int | None = None,
        *, protected_goal_ids: set[str] | None = None, defer_protected: bool = False,
    ) -> tuple[SimulationResult, dict[str, int]]:
        try:
            risk_level = TypeAdapter(RiskLevel).validate_python(risk_level)
        except ValidationError as exc:
            raise DomainValidationError(
                "Risk level must be an integer between 1 and 5"
            ) from exc
        if type(skip_ef) is not bool:
            raise DomainValidationError("skip_ef must be Boolean")
        if not goals or len({g.goal_id for g in goals}) != len(goals):
            raise DomainValidationError(
                "Goals must be nonempty with unique goal_id values"
            )
        if len(goals) > 20:
            raise DomainValidationError("At most 20 goals are supported")
        for goal in goals:
            if goal.goal_id == EMERGENCY_GOAL_ID:
                raise DomainValidationError("Reserved emergency goal ID")
            require_vnd(goal.target_amount_vnd, positive=True)
            require_vnd(goal.existing_savings_vnd)
            if goal.horizon_months > MAX_MONTHS:
                raise DomainValidationError(f"Horizon exceeds {MAX_MONTHS} months")
        protected_goal_ids = protected_goal_ids or set()
        if protected_goal_ids - {goal.goal_id for goal in goals}:
            raise DomainValidationError("Protected goals must belong to the current plan")
        budget = cashflow.safe_surplus_vnd
        if budget_override_vnd is not None:
            budget = min(budget, require_vnd(budget_override_vnd))
        ef_target = cashflow.emergency_fund.target_vnd
        ef_current = cashflow.emergency_fund.current_vnd
        locked = ef_current < ef_target
        base_risk = (
            min(risk_level, self.policy.emergency_fund.insufficient_risk_cap)
            if locked
            else risk_level
        )
        goal_schedules = self._goal_schedules(goals, base_risk, locked)
        goal_required = sum(state.required for state in goal_schedules)
        emergency_due = 0
        if (
            locked
            and not skip_ef
            and not any(g.goal_type == "EMERGENCY" for g in goals)
        ):
            emergency_due = monthly_payment(
                ef_target,
                ef_current,
                self._rate({ProductId.TUI_THAN_TAI: 1.0}),
                1,
                self.policy.cashflow.rounding_unit_vnd,
            )
        reserve = self._emergency_reserve(budget, goal_required, emergency_due)
        schedules = goal_schedules
        available = budget - reserve
        protected = [state for state in goal_schedules if state.goal.goal_id in protected_goal_ids]
        unprotected = [state for state in goal_schedules if state.goal.goal_id not in protected_goal_ids]
        protected_total = sum(state.required for state in protected)
        if protected_total > available and not defer_protected:
            raise DomainValidationError("Current budget cannot fully fund the protected goals")
        if protected and protected_total > available:
            protected_budgets = dict(zip((state.goal.goal_id for state in protected), self._budgets(protected, available), strict=True))
            budgets = [protected_budgets.get(state.goal.goal_id, 0) for state in goal_schedules]
        elif protected:
            rest = iter(self._budgets(unprotected, available - protected_total))
            budgets = [state.required if state.goal.goal_id in protected_goal_ids else next(rest) for state in goal_schedules]
        else:
            budgets = self._budgets(goal_schedules, available)
        if reserve:
            schedules = [
                self._emergency_schedule(ef_target, ef_current, reserve),
                *goal_schedules,
            ]
            budgets = [reserve, *budgets]
        total_required = goal_required + reserve
        gap = max(0, total_required - budget)
        status = "FEASIBLE" if not gap else "OVER_BUDGET" if budget else "NO_SURPLUS"
        allocations, contributions = self._allocate_goals(schedules, budgets)
        planned = sum(allocations.values())
        options = (
            self._tradeoffs(
                goal_schedules,
                cashflow,
                budget,
                total_required,
                emergency_due,
                base_risk,
                locked,
            )
            if status == "OVER_BUDGET"
            else []
        )
        if protected_goal_ids:
            options = [option for option in options if getattr(option, "goal_id", None) not in protected_goal_ids]
        products = [
            ProductAllocation(
                product_id=p,
                name=self.policy.products[p].name,
                monthly_vnd=value,
                ratio=value / planned,
                annual_return=self.policy.products[p].annual_return,
                max_drawdown_12m=self.policy.products[p].max_drawdown_12m,
                liquidity_days=self.policy.products[p].liquidity_days,
            )
            for p, value in sorted(allocations.items())
        ]
        simulation = SimulationResult(
            effective_risk_level=max(self._goal_risk(goal, base_risk) for goal in goals),
            risk_cap_reason="EMERGENCY_FUND_INSUFFICIENT" if locked else None,
            total_monthly_required_vnd=total_required,
            safe_surplus_vnd=cashflow.safe_surplus_vnd,
            budget_vnd=budget,
            planned_monthly_vnd=planned,
            feasibility=FeasibilityResult(status=status, gap_vnd=gap, options=options),
            allocations_by_product=products,
            projection_series=self._projection(schedules),
            calculation_context=cashflow_calculation_context(cashflow, policy_version=self.policy.version),
        )
        simulation._basis = SimulationBasis(
            policy_version=self.policy.version,
            rounding_unit_vnd=self.policy.cashflow.rounding_unit_vnd,
            goals=tuple(GoalFundingBasis(
                goal=s.goal, required_vnd=s.required, planned_vnd=contributions[s.goal.goal_id],
                planned_annual_rate=self._rate(s.allocations) if s.allocations else None,
            ) for s in schedules),
        )
        return simulation, contributions

    def solve_period_schedule(self, cashflow: CashflowAnalyzeResponse, goals: list[SolverGoal],
                              risk_level: int, *, current_budget_vnd: int,
                              subsequent_budget_vnd: int, protected_goal_ids: set[str] | None = None
                              ) -> tuple[SimulationResult, dict[str, int]]:
        """One reduced installment, then constant payments; never annualize a one-off.

        Product rounding and actual post-rounding rates apply to both phases.
        Current product allocations are the only executable installment.
        """
        require_vnd(subsequent_budget_vnd)
        current, amounts = self.solve_with_details(cashflow, goals, risk_level,
            budget_override_vnd=current_budget_vnd, protected_goal_ids=protected_goal_ids, defer_protected=True)
        rows, required, later_vectors = [], 0, {}
        deadline_shortfall = 0
        for basis in current._basis.goals:
            goal = basis.goal
            locked = current.risk_cap_reason == "EMERGENCY_FUND_INSUFFICIENT"
            weights = ({ProductId.TUI_THAN_TAI: 1.0} if goal.goal_id == EMERGENCY_GOAL_ID
                       else self._goal_weights(goal, risk_level if not locked else min(risk_level, self.policy.emergency_fund.insufficient_risk_cap), locked))
            first = amounts[goal.goal_id]
            first_vector = self._split(first, weights)
            first_rate = self._rate(first_vector or weights)
            first_value = future_value(goal.existing_savings_vnd, first, first_rate, 1)
            later = 0
            if goal.horizon_months > 1:
                # Existing/first capital stays in its original product mix.
                # New installments can round into a different mix; do not
                # silently rebalance the first capital at the future rate.
                residual = Decimal(goal.target_amount_vnd) - future_value(first_value, 0, first_rate, goal.horizon_months - 1)
                if residual > 0:
                    remaining = goal.model_copy(update={"existing_savings_vnd": 0,
                        "target_amount_vnd": int(residual.to_integral_value(rounding=ROUND_CEILING)),
                        "horizon_months": goal.horizon_months - 1})
                    later = self._required(remaining, weights)
            vector = self._split(later, weights)
            later = sum(vector.values())
            later_rate = self._rate(vector or weights)
            expected = (future_value(first_value, 0, first_rate, goal.horizon_months - 1)
                + future_value(0, later, later_rate, goal.horizon_months - 1))
            shortfall = max(0, goal.target_amount_vnd - int(expected.to_integral_value(rounding=ROUND_FLOOR)))
            deadline_shortfall += shortfall
            required += later
            later_vectors[goal.goal_id] = (goal, first, first_value, later, later_rate, first_rate, first_vector, vector)
            rows.append(PeriodGoalFunding(goal_id=goal.goal_id, current_vnd=first,
                subsequent_monthly_vnd=later, horizon_months=goal.horizon_months,
                target_vnd=goal.target_amount_vnd,
                expected_at_deadline_vnd=int(expected.to_integral_value(rounding=ROUND_FLOOR))))
        gap = max(0, required - subsequent_budget_vnd, deadline_shortfall)
        # Legacy totals describe current executable affordability. The schedule
        # carries the separate future requirement and deadline proofs.
        data = current.model_dump()
        data.update(total_monthly_required_vnd=current.budget_vnd + gap if gap else current.planned_monthly_vnd,
            feasibility=FeasibilityResult(status=("OVER_BUDGET" if current.budget_vnd else "NO_SURPLUS") if gap else "FEASIBLE",
                gap_vnd=gap, options=current.feasibility.options if gap else []),
            funding_schedule=PeriodFundingSchedule(current_month=planning_date().replace(day=1),
                subsequent_budget_vnd=subsequent_budget_vnd, subsequent_planned_vnd=required, goals=rows,
                assumption="Chi phát sinh chỉ áp dụng tháng hiện tại; thu chi định kỳ và lợi suất giả định không đổi. Chưa tự động chuyển tiền các tháng sau."))
        series = []
        for month in range(max(g.horizon_months for g in goals) + 1):
            principal, expected, pessimistic = 0, ZERO, ZERO
            for goal, first, first_value, later, rate, first_rate, first_vector, vector in later_vectors.values():
                elapsed = min(month, goal.horizon_months)
                value = Decimal(goal.existing_savings_vnd) if not elapsed else (
                    future_value(first_value, 0, first_rate, elapsed - 1) + future_value(0, later, rate, elapsed - 1))
                principal += goal.existing_savings_vnd + (first + later * (elapsed - 1) if elapsed else 0)
                expected += value
                weights = vector or first_vector or {ProductId.TUI_THAN_TAI: 1}
                drawdown = sum(Decimal(str(w)) * Decimal(str(self.policy.products[p].max_drawdown_12m)) for p,w in weights.items()) / sum(Decimal(str(w)) for w in weights.values())
                original_weights = first_vector or weights
                first_drawdown = sum(Decimal(str(w)) * Decimal(str(self.policy.products[p].max_drawdown_12m)) for p,w in original_weights.items()) / sum(Decimal(str(w)) for w in original_weights.values())
                drawdown = min(drawdown, first_drawdown)
                pessimistic += value * (ONE + drawdown * Decimal(min(elapsed, 12)) / 12)
            series.append(ProjectionPoint(month=month, principal_vnd=principal,
                expected_vnd=max(0, int(expected.to_integral_value(rounding=ROUND_FLOOR))),
                pessimistic_vnd=max(0, int(pessimistic.to_integral_value(rounding=ROUND_FLOOR)))))
        data["projection_series"] = series
        return SimulationResult.model_validate(data), amounts

    def _extend_horizon(
        self, goal: SolverGoal, available: int, risk: int, locked: bool
    ) -> ExtendHorizonOption | None:
        # Search each band separately: a longer horizon may introduce a lower return.
        for first, last in HORIZON_BANDS:
            candidates = range(max(first, goal.horizon_months + 1), last + 1)
            if not candidates:
                continue

            def required(months: int) -> int:
                revised = goal.model_copy(update={"horizon_months": months})
                return self._required(
                    revised, self._goal_weights(revised, risk, locked)
                )

            index = bisect_left(
                candidates, True, key=lambda months: required(months) <= available
            )
            if index < len(candidates):
                months = candidates[index]
                return ExtendHorizonOption(
                    type="EXTEND_HORIZON",
                    goal_id=goal.goal_id,
                    new_horizon_months=months,
                    monthly_vnd=required(months),
                )
        return None

    def _reduce_target(
        self, state: GoalSchedule, available: int
    ) -> ReduceTargetOption | None:
        goal = state.goal

        def required(target: int) -> int:
            return self._required(
                goal.model_copy(update={"target_amount_vnd": target}), state.weights
            )

        index = bisect_left(
            range(1, goal.target_amount_vnd),
            True,
            key=lambda target: required(target) > available,
        )
        if index == 0:
            return None
        return ReduceTargetOption(
            type="REDUCE_TARGET",
            goal_id=goal.goal_id,
            new_target_vnd=index,
            monthly_vnd=required(index),
        )

    def _cut_leaks(
        self,
        cashflow: CashflowAnalyzeResponse,
        budget: int,
        goal_required: int,
        total_required: int,
        emergency_due: int,
    ) -> CutLeaksOption | None:
        # Per-category maxima are aggregated once even if a caller duplicates leak labels.
        by_category = {}
        for leak in cashflow.leaks:
            maximum = min(leak.monthly_avg_vnd, leak.suggested_cut_vnd)
            by_category[leak.category] = max(by_category.get(leak.category, 0), maximum)
        # At whole rounding units, flexible EF keeps total_required == goal_required whenever goal_required <= revised.
        unit = self._rounding_unit(goal_required)
        first = (max(goal_required, budget) + unit - 1) // unit
        last = (budget + sum(by_category.values())) // unit
        candidates = range(first, last + 1)

        def affordable(units: int) -> bool:
            revised = units * unit
            return (
                goal_required
                + self._emergency_reserve(revised, goal_required, emergency_due)
                <= revised
            )

        index = bisect_left(candidates, True, key=affordable)
        if index == len(candidates):
            return None
        revised_budget = candidates[index] * unit
        remaining = revised_budget - budget
        cuts = []
        for category, maximum in sorted(by_category.items()):
            cut = min(remaining, maximum)
            if cut:
                cuts.append(LeakCut(category=category, amount_vnd=cut))
                remaining -= cut
        return CutLeaksOption(
            type="CUT_LEAKS",
            cut_vnd=revised_budget - budget,
            monthly_vnd=revised_budget,
            cuts=cuts,
        )

    def _tradeoffs(
        self,
        schedules: list[GoalSchedule],
        cashflow: CashflowAnalyzeResponse,
        budget: int,
        total_required: int,
        emergency_due: int,
        risk: int,
        locked: bool,
    ) -> list[TradeoffOption]:
        options: list[TradeoffOption] = []
        for state in schedules:
            # Each option must fit while every other goal keeps its full commitment.
            available = budget - (total_required - state.required)
            if available < 0:
                continue
            extended = self._extend_horizon(state.goal, available, risk, locked)
            if extended is not None:
                options.append(extended)
            reduced = self._reduce_target(state, available)
            if reduced is not None:
                options.append(reduced)
        cut = self._cut_leaks(
            cashflow,
            budget,
            sum(state.required for state in schedules),
            total_required,
            emergency_due,
        )
        if cut is not None:
            options.append(cut)
        return options

    def _projection(self, schedules):
        assumptions = []
        for state in schedules:
            vector = state.allocations or {}
            weights = {p: Decimal(str(w)) for p, w in (vector or state.weights).items()}
            drawdown = sum(
                (
                    w * Decimal(str(self.policy.products[p].max_drawdown_12m))
                    for p, w in weights.items()
                ),
                ZERO,
            ) / sum(weights.values())
            assumptions.append(
                (
                    state,
                    sum(vector.values()),
                    self._rate(vector or state.weights),
                    drawdown,
                )
            )
        series = []
        for month in range(max(s.goal.horizon_months for s in schedules) + 1):
            principal, expected, pessimistic = 0, ZERO, ZERO
            for state, monthly, rate, drawdown in assumptions:
                elapsed = min(month, state.goal.horizon_months)
                value = future_value(state.initial, monthly, rate, elapsed)
                principal += state.initial + monthly * elapsed
                expected += value
                pessimistic += value * (ONE + drawdown * Decimal(min(elapsed, 12)) / 12)
            series.append(
                ProjectionPoint(
                    month=month,
                    principal_vnd=principal,
                    expected_vnd=max(
                        0, int(expected.to_integral_value(rounding=ROUND_FLOOR))
                    ),
                    pessimistic_vnd=max(
                        0, int(pessimistic.to_integral_value(rounding=ROUND_FLOOR))
                    ),
                )
            )
        return series
