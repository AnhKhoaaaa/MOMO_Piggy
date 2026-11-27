"""Policy-driven portfolio math. VND outputs are integers; compounding uses Decimal."""

from dataclasses import dataclass
from decimal import ROUND_CEILING, ROUND_FLOOR, Decimal, localcontext
from fractions import Fraction

from pydantic import TypeAdapter

from app.schemas.planner import (
    CashflowAnalyzeResponse,
    CutLeaksOption,
    ExtendHorizonOption,
    FeasibilityResult,
    GoalFundingBasis,
    LeakCut,
    ProductAllocation,
    ProductId,
    ProjectionPoint,
    ReduceTargetOption,
    RiskLevel,
    SimulationBasis,
    SimulationResult,
    SolverGoal,
)
from app.services.ledger_service import require_vnd
from app.services.policy_loader import PlannerPolicy, load_policy

MAX_MONTHS = 1200
ZERO = Decimal(0)
ONE = Decimal(1)


def future_value(
    initial_vnd: int, monthly_vnd: int, annual_rate: Decimal, months: int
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
        raise ValueError(f"Horizon must be between 1 and {MAX_MONTHS} months")
    if type(unit) is not int or unit <= 0:
        raise ValueError("Rounding unit must be positive")
    with localcontext() as context:
        context.prec = 64
        r = annual_rate / 12
        growth = (1 + r) ** months
        gap = max(ZERO, Decimal(target) - Decimal(initial) * growth)
        raw = gap * r / (growth - 1) if r else gap / months
        return int((raw / unit).to_integral_value(rounding=ROUND_CEILING)) * unit


@dataclass
class GoalSchedule:
    goal: SolverGoal
    weights: dict[ProductId, float]
    required: int
    initial: int
    emergency: bool = False
    allocations: dict[ProductId, int] | None = None


@dataclass(frozen=True)
class AcceleratedHorizon:
    months: int
    extra_monthly_vnd: int
    baseline_monthly_vnd: int


class PortfolioSolver:
    def __init__(self, policy: PlannerPolicy | None = None):
        self.policy = policy or load_policy()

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
            if months < 36
            else band.risk_1_2
            if risk <= 2
            else band.risk_3
            if risk == 3
            else band.risk_4_5
        )
        if safety_locked:
            weights = {
                p: w
                for p, w in weights.items()
                if self.policy.products[p].group
                in ("LIQUIDITY", "SAVINGS_SHORT", "SAVINGS_MED")
            }
        return dict(weights) or {ProductId.TUI_THAN_TAI: 1.0}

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
        for p in list(split):
            if split[p] < self.policy.products[p].min_order_vnd:
                pool += split.pop(p)
        if pool:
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
                    p = min(
                        eligible, key=lambda p: self.policy.products[p].annual_return
                    )
                    split[p] += pool
        return {p: n for p, n in split.items() if n > 0}

    def _required(self, goal: SolverGoal, weights: dict[ProductId, float]) -> int:
        unit = self.policy.cashflow.rounding_unit_vnd
        candidate = monthly_payment(
            goal.target_amount_vnd,
            goal.existing_savings_vnd,
            self._rate(weights),
            goal.horizon_months,
            unit,
        )
        seen = set()
        for _ in range(16):
            allocated = self._split(candidate, weights)
            rate = self._rate(allocated) if allocated else self._rate(weights)
            needed = monthly_payment(
                goal.target_amount_vnd,
                goal.existing_savings_vnd,
                rate,
                goal.horizon_months,
                unit,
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
        for months in range(1, selected.horizon_months + 1):
            proposed = selected.model_copy(update={"horizon_months": months})
            weights = self._weights(months, simulation.effective_risk_level,
                                    simulation.risk_cap_reason is not None)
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
    ) -> tuple[SimulationResult, dict[str, int]]:
        risk_level = TypeAdapter(RiskLevel).validate_python(risk_level)
        if type(skip_ef) is not bool:
            raise ValueError("skip_ef must be Boolean")
        if not goals or len({g.goal_id for g in goals}) != len(goals):
            raise ValueError("Goals must be nonempty with unique goal_id values")
        if len(goals) > 20:
            raise ValueError("At most 20 goals are supported")
        for goal in goals:
            require_vnd(goal.target_amount_vnd, positive=True)
            require_vnd(goal.existing_savings_vnd)
            if goal.horizon_months > MAX_MONTHS:
                raise ValueError(f"Horizon exceeds {MAX_MONTHS} months")
        budget = cashflow.safe_surplus_vnd
        if budget_override_vnd is not None:
            budget = min(budget, require_vnd(budget_override_vnd))
        ef_target = (
            self.policy.cashflow.emergency_fund_months * cashflow.expense_fixed_vnd
        )
        ef_current = cashflow.emergency_fund.current_vnd
        locked = ef_current < ef_target
        effective_risk = (
            min(risk_level, self.policy.emergency_fund.insufficient_risk_cap)
            if locked
            else risk_level
        )
        schedules = [
            GoalSchedule(
                goal,
                {ProductId.TUI_THAN_TAI: 1.0}
                if goal.goal_type == "EMERGENCY"
                else self._weights(goal.horizon_months, effective_risk, locked),
                0,
                goal.existing_savings_vnd,
            )
            for goal in goals
        ]
        for state in schedules:
            state.required = self._required(state.goal, state.weights)
        reserve = 0
        if (
            locked
            and not skip_ef
            and not any(g.goal_type == "EMERGENCY" for g in goals)
        ):
            if any(g.goal_id == "__emergency_fund__" for g in goals):
                raise ValueError("Reserved emergency goal ID")
            unit = self.policy.cashflow.rounding_unit_vnd
            reserve = min(
                budget,
                int(
                    (
                        Decimal(budget)
                        * Decimal(
                            str(self.policy.emergency_fund.multi_goal_reserve_ratio)
                        )
                        / unit
                    ).to_integral_value(rounding=ROUND_CEILING)
                )
                * unit,
            )
            horizon = min(g.horizon_months for g in goals)
            if reserve:
                horizon = min(
                    MAX_MONTHS,
                    max(1, (ef_target - ef_current + reserve - 1) // reserve),
                )
            ef_goal = SolverGoal(
                goal_id="__emergency_fund__",
                title="Quỹ khẩn cấp",
                target_amount_vnd=ef_target,
                existing_savings_vnd=ef_current,
                horizon_months=horizon,
                priority="HIGH",
                goal_type="EMERGENCY",
            )
            weights = {ProductId.TUI_THAN_TAI: 1.0}
            required = self._required(ef_goal, weights)
            schedules.insert(
                0, GoalSchedule(ef_goal, weights, required, ef_current, True)
            )
            reserve = min(budget, max(reserve, min(required, budget)))
        total_required = sum(s.required for s in schedules)
        gap = max(0, total_required - budget)
        status = "FEASIBLE" if not gap else "OVER_BUDGET" if budget else "NO_SURPLUS"
        budgets = [s.required for s in schedules]
        if gap:
            if schedules[0].emergency:
                budgets = [min(reserve, schedules[0].required)] + self._budgets(
                    schedules[1:], max(0, budget - min(reserve, schedules[0].required))
                )
            else:
                budgets = self._budgets(schedules, budget)
        allocations = {}
        for state, amount in zip(schedules, budgets, strict=True):
            state.allocations = self._split(amount, state.weights)
            for product, value in state.allocations.items():
                allocations[product] = allocations.get(product, 0) + value
        planned = sum(allocations.values())
        options = (
            self._tradeoffs(schedules, budgets, cashflow, budget, gap)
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
        simulation = SimulationResult(
            effective_risk_level=effective_risk,
            risk_cap_reason="EMERGENCY_FUND_INSUFFICIENT" if locked else None,
            total_monthly_required_vnd=total_required,
            safe_surplus_vnd=cashflow.safe_surplus_vnd,
            budget_vnd=budget,
            planned_monthly_vnd=planned,
            feasibility=FeasibilityResult(status=status, gap_vnd=gap, options=options),
            allocations_by_product=products,
            projection_series=self._projection(schedules),
        )
        contributions = {
            s.goal.goal_id: sum((s.allocations or {}).values()) for s in schedules
        }
        simulation._basis = SimulationBasis(
            policy_version=self.policy.version,
            rounding_unit_vnd=self.policy.cashflow.rounding_unit_vnd,
            goals=tuple(GoalFundingBasis(
                goal=s.goal, required_vnd=s.required, planned_vnd=contributions[s.goal.goal_id],
                planned_annual_rate=self._rate(s.allocations) if s.allocations else None,
            ) for s in schedules),
        )
        return simulation, contributions

    def _tradeoffs(self, schedules, budgets, cashflow, budget, gap):
        options = []
        for state, available in zip(schedules, budgets, strict=True):
            goal = state.goal
            if state.required <= available or not available:
                continue
            # Keep the actual product vector fixed when evaluating each counterfactual.
            vector = self._split(available, state.weights)
            actual = sum(vector.values())
            if not actual:
                continue
            rate = self._rate(vector)
            low, high = goal.horizon_months + 1, MAX_MONTHS
            if (
                future_value(state.initial, actual, rate, high)
                >= goal.target_amount_vnd
            ):
                while low < high:
                    mid = (low + high) // 2
                    if (
                        future_value(state.initial, actual, rate, mid)
                        >= goal.target_amount_vnd
                    ):
                        high = mid
                    else:
                        low = mid + 1
                options.append(
                    ExtendHorizonOption(
                        type="EXTEND_HORIZON",
                        goal_id=goal.goal_id,
                        new_horizon_months=low,
                        monthly_vnd=actual,
                    )
                )
            reduced = int(
                future_value(
                    state.initial, actual, rate, goal.horizon_months
                ).to_integral_value(rounding=ROUND_FLOOR)
            )
            if reduced > 0:
                options.append(
                    ReduceTargetOption(
                        type="REDUCE_TARGET",
                        goal_id=goal.goal_id,
                        new_target_vnd=min(goal.target_amount_vnd, reduced),
                        monthly_vnd=actual,
                    )
                )
        remaining, cuts = gap, []
        # Per-category maxima are aggregated once even if a caller duplicates leak labels.
        by_category = {}
        for leak in cashflow.leaks:
            maximum = min(leak.monthly_avg_vnd, leak.suggested_cut_vnd)
            by_category[leak.category] = max(by_category.get(leak.category, 0), maximum)
        if sum(by_category.values()) >= gap:
            for category, maximum in sorted(by_category.items()):
                cut = min(remaining, maximum)
                if cut:
                    cuts.append(LeakCut(category=category, amount_vnd=cut))
                    remaining -= cut
            options.append(
                CutLeaksOption(
                    type="CUT_LEAKS", cut_vnd=gap, monthly_vnd=budget + gap, cuts=cuts
                )
            )
        return options

    def _projection(self, schedules):
        series = []
        for month in range(max(s.goal.horizon_months for s in schedules) + 1):
            principal, expected, pessimistic = 0, ZERO, ZERO
            for state in schedules:
                elapsed = min(month, state.goal.horizon_months)
                vector = state.allocations or {}
                monthly = sum(vector.values())
                rate = self._rate(vector or state.weights)
                value = future_value(state.initial, monthly, rate, elapsed)
                weight = sum(vector.values())
                drawdown = (
                    sum(
                        (
                            Decimal(value)
                            * Decimal(str(self.policy.products[p].max_drawdown_12m))
                            for p, value in vector.items()
                        ),
                        ZERO,
                    )
                    / weight
                    if weight
                    else ZERO
                )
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
