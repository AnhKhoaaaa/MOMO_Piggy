"""Policy-driven portfolio math. VND outputs are integers; compounding uses Decimal."""

from bisect import bisect_left
from dataclasses import dataclass, replace
from datetime import date
from decimal import ROUND_CEILING, ROUND_FLOOR, Decimal, localcontext
from fractions import Fraction
from math import ceil

from pydantic import TypeAdapter, ValidationError

from app.schemas.planner import (
    AdjustGoalsOption,
    CashflowAnalyzeResponse,
    CashflowCalculationContext,
    CutLeaksOption,
    ExtendHorizonOption,
    FeasibilityResult,
    GoalAdjustment,
    GoalAllocationBreakdown,
    GoalBucketAllocation,
    GoalFundingBasis,
    GoalProjection,
    GoalProjectionSlice,
    LeakCut,
    PlanCashflowInputs,
    PlannerTrace,
    PrioritizeGoalOption,
    ProductAllocation,
    ProductId,
    ProjectionPoint,
    ReduceTargetOption,
    RiskLevel,
    SimulationBasis,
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
    cashflow: CashflowAnalyzeResponse,
    *,
    policy_version: str,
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
        source_kind=getattr(cashflow, "source_kind", None),
        regular_safe_surplus_vnd=getattr(cashflow, "regular_safe_surplus_vnd", None),
        one_off_expense_vnd=cashflow.one_off_expense_vnd,
        hypothetical_expense_vnd=max(
            0,
            cashflow._basis.additional_expenses_vnd - cashflow.one_off_expense_vnd,
        ) if cashflow._basis else 0,
        one_off_transaction_ids=sorted(
            {
                *(item.tx_id for item in cashflow.one_off_items if item.tx_id),
                *(row.tx_id for row in getattr(cashflow, "expense_transactions", []) if row.one_off),
            }
        ),
    )


def _annuity_factors(rate: Decimal, months: int) -> tuple[Decimal, Decimal]:
    """Return the growth and end-of-month payment factors without subtracting near-equal values."""
    if not rate:
        return ONE, Decimal(months)
    growth, payments = ONE, ZERO
    block_growth, block_payments = ONE + rate, ONE
    while months > 0:
        if months % 2:
            payments += growth * block_payments
            growth *= block_growth
        months //= 2
        if months:
            block_payments *= ONE + block_growth
            block_growth *= block_growth
    return growth, payments


def _exact_annuity_factors(annual_rate: Decimal, months: int) -> tuple[Fraction, Fraction]:
    rate = Fraction(annual_rate) / 12
    growth = (1 + rate) ** months
    return growth, (growth - 1) / rate


def _integer_boundary_tolerance(exponent: int) -> Decimal:
    # With 64 significant digits, leave a margin for compounding and cancellation
    # before using exact arithmetic to decide which side of a whole đồng we are on.
    return ONE.scaleb(max(0, exponent) - 52)


def _projected_vnd(value: Decimal) -> int:
    return max(0, int(value.to_integral_value(rounding=ROUND_FLOOR)))


def future_value(
    initial_vnd: int, monthly_vnd: int, annual_rate: Decimal, months: int
) -> Decimal:
    """End-of-month annuity, including existing capital exactly once."""
    with localcontext() as context:
        context.prec = 64
        growth, payments = _annuity_factors(annual_rate / 12, months)
        value = Decimal(initial_vnd) * growth + Decimal(monthly_vnd) * payments
        rate_affects_value = initial_vnd or (months > 1 and monthly_vnd)
        if (annual_rate and months > 0 and rate_affects_value
                and abs(value - value.to_integral_value()) <= _integer_boundary_tolerance(value.adjusted())):
            exact_growth, exact_payments = _exact_annuity_factors(annual_rate, months)
            exact = Fraction(initial_vnd) * exact_growth + Fraction(monthly_vnd) * exact_payments
            context.rounding = ROUND_FLOOR
            return Decimal(exact.numerator) / Decimal(exact.denominator)
        return value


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
        growth, payments = _annuity_factors(annual_rate / 12, months)
        raw = (Decimal(target) - Decimal(initial) * growth) / payments / unit
        tolerance = _integer_boundary_tolerance(max(Decimal(target).adjusted(), Decimal(initial).adjusted()))
        if annual_rate and raw >= -tolerance and abs(raw - raw.to_integral_value()) <= tolerance:
            exact_growth, exact_payments = _exact_annuity_factors(annual_rate, months)
            exact = (Fraction(target) - Fraction(initial) * exact_growth) / exact_payments / unit
            return max(0, ceil(exact)) * unit
        return max(0, int(raw.to_integral_value(rounding=ROUND_CEILING))) * unit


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
        """Allocate budget waterfall-style by priority tier (HIGH -> MEDIUM -> LOW)."""
        remaining, result = budget, [0] * len(schedules)
        pending = {i for i, state in enumerate(schedules) if state.required}
        for level in ("HIGH", "MEDIUM", "LOW"):
            tier = {i for i in pending if schedules[i].goal.priority == level}
            while tier and remaining:
                weights = {i: schedules[i].required for i in tier}
                total = sum(weights.values())
                exact = {i: Fraction(remaining * weights[i], total) for i in tier}
                proposed = {i: int(exact[i]) for i in tier}
                for i in sorted(tier, key=lambda i: (-(exact[i] - proposed[i]), i))[
                    : remaining - sum(proposed.values())
                ]:
                    proposed[i] += 1
                for i in sorted(tier):
                    addition = min(proposed[i], schedules[i].required - result[i])
                    result[i] += addition
                    remaining -= addition
                tier = {i for i in tier if result[i] < schedules[i].required}
            pending -= {i for i in pending if result[i] >= schedules[i].required}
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
    ) -> SimulationResult:
        return self.solve_with_details(
            cashflow, goals, risk_level, skip_ef, budget_override_vnd
        )[0]

    def solve_with_details(
        self,
        cashflow: CashflowAnalyzeResponse,
        goals: list[SolverGoal],
        risk_level: int,
        skip_ef: bool = False,
        budget_override_vnd: int | None = None,
        *,
        installment_limits: dict[str, int] | None = None,
        protected_goal_id: str | None = None,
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
        if installment_limits is None:
            budgets = self._budgets(goal_schedules, budget - reserve)
        else:
            remaining = budget - reserve
            budgets = [0] * len(goal_schedules)
            for index, state in sorted(
                enumerate(goal_schedules),
                key=lambda item: (item[1].goal.goal_id != protected_goal_id,
                                  -{"HIGH": 3, "MEDIUM": 2, "LOW": 1}[item[1].goal.priority]),
            ):
                amount = min(remaining, installment_limits.get(state.goal.goal_id, 0))
                budgets[index] = amount
                remaining -= sum(self._split(amount, state.weights).values())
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
        projection, milestones = self._projection(schedules)
        completion_by_goal = {m.goal_id: m.expected_completion_month for m in milestones}
        goal_allocations = [
            GoalAllocationBreakdown(
                goal_id=state.goal.goal_id,
                title=state.goal.title,
                required_monthly_vnd=state.required,
                planned_monthly_vnd=contributions.get(state.goal.goal_id, 0),
                expected_completion_month=completion_by_goal.get(state.goal.goal_id),
                buckets=[
                    GoalBucketAllocation(
                        product_id=product_id,
                        product_name=self.policy.products[product_id].name,
                        monthly_vnd=amount_vnd,
                    )
                    for product_id, amount_vnd in sorted((state.allocations or {}).items())
                ],
            )
            for state in schedules
        ]
        simulation = SimulationResult(
            effective_risk_level=max(self._goal_risk(goal, base_risk) for goal in goals),
            risk_cap_reason="EMERGENCY_FUND_INSUFFICIENT" if locked else None,
            total_monthly_required_vnd=total_required,
            safe_surplus_vnd=cashflow.safe_surplus_vnd,
            budget_vnd=budget,
            planned_monthly_vnd=planned,
            feasibility=FeasibilityResult(
                status=status, gap_vnd=gap, options=options,
                suggested_spending_cuts=[
                    LeakCut(category=leak.category, amount_vnd=leak.suggested_cut_vnd)
                    for leak in cashflow.leaks if leak.suggested_cut_vnd > 0
                ] if status == "NO_SURPLUS" and cashflow.safe_surplus_vnd == 0 else [],
            ),
            allocations_by_product=products,
            projection_series=projection,
            goal_projections=milestones,
            goal_allocations=goal_allocations,
            trace=PlannerTrace(tools_used=["estimate_and_solve_portfolio"], policy_version=self.policy.version),
            cashflow_inputs=PlanCashflowInputs.from_cashflow(cashflow),
            calculation_context=cashflow_calculation_context(
                cashflow, policy_version=self.policy.version,
            ),
            skip_emergency_fund=skip_ef,
            monthly_budget_override_vnd=budget_override_vnd,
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
        if len(schedules) > 1:
            options.extend(self._multi_goal_tradeoffs(schedules, budget, emergency_due, risk, locked))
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

    def _multi_goal_tradeoffs(
        self, schedules: list[GoalSchedule], budget: int, emergency_due: int, risk: int, locked: bool,
    ) -> list[TradeoffOption]:
        goal_budget = budget - self._emergency_reserve(
            budget, sum(state.required for state in schedules), emergency_due,
        )
        options: list[TradeoffOption] = []
        for index, state in enumerate(schedules):
            goal = state.goal
            if goal.goal_type == "EMERGENCY" or not state.required:
                continue
            ranked = [
                replace(item, goal=item.goal.model_copy(update={
                    "priority": "HIGH" if item.goal.goal_id == goal.goal_id else "LOW",
                })) if item.goal.goal_type != "EMERGENCY" else item
                for item in schedules
            ]
            share = self._budgets(ranked, goal_budget)[index]
            monthly = sum(self._split(share, state.weights).values())
            if monthly > sum((state.allocations or {}).values()):
                options.append(PrioritizeGoalOption(type="PRIORITIZE_GOAL", goal_id=goal.goal_id, monthly_vnd=monthly))
        adjusted = self._adjust_goals(schedules, goal_budget, budget, emergency_due, risk, locked)
        if adjusted is not None:
            options.append(adjusted)
        return options

    def _adjust_goals(
        self, schedules: list[GoalSchedule], goal_budget: int, budget: int, emergency_due: int,
        risk: int, locked: bool,
    ) -> AdjustGoalsOption | None:
        adjustments: list[GoalAdjustment] = []
        required = 0
        for state, available in zip(schedules, self._budgets(schedules, goal_budget), strict=True):
            if available >= state.required:
                required += state.required
                continue
            if state.goal.goal_type == "EMERGENCY":
                return None
            extended = self._extend_horizon(state.goal, available, risk, locked)
            change: GoalAdjustment
            if extended is not None:
                change = extended
                revised = state.goal.model_copy(update={"horizon_months": extended.new_horizon_months})
                weights = self._goal_weights(revised, risk, locked)
            else:
                reduced = self._reduce_target(state, available)
                if reduced is None or reduced.new_target_vnd < state.initial:
                    return None
                change = reduced
                revised = state.goal.model_copy(update={"target_amount_vnd": reduced.new_target_vnd})
                weights = state.weights
            split = self._split(change.monthly_vnd, weights)
            if sum(split.values()) != change.monthly_vnd or future_value(
                state.initial, change.monthly_vnd, self._rate(split or weights), revised.horizon_months,
            ) < revised.target_amount_vnd:
                return None
            required += change.monthly_vnd
            adjustments.append(change)
        if len(adjustments) < 2:
            return None
        leftover = goal_budget - required
        if leftover >= self.policy.cashflow.rounding_unit_vnd:
            horizon_candidates = [
                (idx, adj)
                for idx, adj in enumerate(adjustments)
                if adj.type == "EXTEND_HORIZON"
            ]
            if horizon_candidates:
                adj_idx, target_adj = max(
                    horizon_candidates,
                    key=lambda item: item[1].new_horizon_months,
                )
                state = next(s for s in schedules if s.goal.goal_id == target_adj.goal_id)
                boosted = self._extend_horizon(
                    state.goal,
                    min(state.required, target_adj.monthly_vnd + leftover),
                    risk,
                    locked,
                )
                if boosted is not None and boosted.monthly_vnd > target_adj.monthly_vnd:
                    revised = state.goal.model_copy(update={"horizon_months": boosted.new_horizon_months})
                    weights = self._goal_weights(revised, risk, locked)
                    split = self._split(boosted.monthly_vnd, weights)
                    if (
                        sum(split.values()) == boosted.monthly_vnd
                        and required - target_adj.monthly_vnd + boosted.monthly_vnd <= goal_budget
                        and future_value(
                            state.initial, boosted.monthly_vnd, self._rate(split or weights), revised.horizon_months,
                        ) >= revised.target_amount_vnd
                    ):
                        required = required - target_adj.monthly_vnd + boosted.monthly_vnd
                        adjustments[adj_idx] = boosted
        return AdjustGoalsOption(
            type="ADJUST_GOALS", adjustments=adjustments,
            monthly_vnd=required + self._emergency_reserve(budget, required, emergency_due),
        )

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
        completion: dict[str, int] = {}
        for month in range(max(s.goal.horizon_months for s in schedules) + 1):
            principal = expected = pessimistic = 0
            goal_slices: list[GoalProjectionSlice] = []
            for state, monthly, rate, drawdown in assumptions:
                elapsed = min(month, state.goal.horizon_months)
                value = future_value(state.initial, monthly, rate, elapsed)
                acc_vnd = _projected_vnd(value)
                if acc_vnd >= state.goal.target_amount_vnd:
                    completion.setdefault(state.goal.goal_id, month)
                principal += state.initial + monthly * elapsed
                expected += acc_vnd
                if drawdown:
                    adverse = value * (ONE + drawdown * Decimal(min(elapsed, 12)) / 12)
                    pessimistic += _projected_vnd(adverse)
                else:
                    pessimistic += acc_vnd
                if state.goal.goal_id != EMERGENCY_GOAL_ID:
                    ratio = min(1.0, acc_vnd / state.goal.target_amount_vnd) if state.goal.target_amount_vnd > 0 else 1.0
                    goal_slices.append(
                        GoalProjectionSlice(
                            goal_id=state.goal.goal_id,
                            title=state.goal.title,
                            accumulated_vnd=acc_vnd,
                            target_amount_vnd=state.goal.target_amount_vnd,
                            progress_ratio=ratio,
                        )
                    )
            series.append(
                ProjectionPoint(
                    month=month,
                    principal_vnd=principal,
                    expected_vnd=expected,
                    pessimistic_vnd=pessimistic,
                    goal_values=goal_slices,
                )
            )
        # Show a later milestone only if the currently allocated payment could
        # reach the target by continuing beyond the simulation's scheduled end.
        for state, monthly, rate, _ in assumptions:
            goal = state.goal
            if goal.goal_id in completion or not monthly or goal.goal_id == EMERGENCY_GOAL_ID:
                continue
            months = range(goal.horizon_months + 1, MAX_MONTHS + 1)
            index = bisect_left(
                months, goal.target_amount_vnd,
                key=lambda m: _projected_vnd(future_value(state.initial, monthly, rate, m)),
            )
            if index < len(months):
                completion[goal.goal_id] = months[index]
        return series, [
            GoalProjection(
                goal_id=state.goal.goal_id, title=state.goal.title,
                target_amount_vnd=state.goal.target_amount_vnd, horizon_months=state.goal.horizon_months,
                expected_completion_month=completion.get(state.goal.goal_id),
                initial_vnd=state.initial, monthly_vnd=monthly, annual_rate=rate, drawdown=drawdown,
            )
            for state, monthly, rate, drawdown in assumptions if state.goal.goal_id != EMERGENCY_GOAL_ID
        ]
