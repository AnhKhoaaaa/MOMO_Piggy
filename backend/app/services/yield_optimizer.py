"""Mathematically verifiable Risk-Adjusted Yield Optimizer and 6-Metric Benchmark."""

from decimal import ROUND_FLOOR, Decimal, localcontext
from fractions import Fraction
from itertools import combinations, product
from math import lcm

from pydantic import StrictBool

from app.schemas.planner import (
    CashflowAnalyzeResponse,
    PlannerModel,
    ProductId,
    RiskLevel,
    SolverGoal,
    Vnd,
)
from app.services.policy_loader import PlannerPolicy, load_policy
from app.services.portfolio_solver import PortfolioSolver, future_value, monthly_payment
from app.services.suitability_service import capacity_cap_for_horizon

GRID_STEPS = 20  # 5% granularity per portfolio weight
REDEMPTION_TAX_RATE = Decimal("0.001")
FUND_GROUPS = {"BOND_FUND", "BALANCED_FUND", "EQUITY_FUND"}


class OptimizePlanRequest(PlannerModel):
    goal: SolverGoal
    risk_level: RiskLevel = 3
    skip_emergency_fund: StrictBool = False
    monthly_budget_override_vnd: Vnd | None = None
    include_glide_path: StrictBool = True


class OptimizedAllocationItem(PlannerModel):
    product_id: ProductId
    name: str
    weight: float
    monthly_vnd: Vnd
    annual_return_pct: float
    max_drawdown_12m_pct: float


class StrategyComparison(PlannerModel):
    strategy: str
    label: str
    annual_return_pct: float
    max_drawdown_12m_pct: float
    monthly_planned_vnd: Vnd
    projected_value_vnd: Vnd
    pessimistic_value_vnd: Vnd
    estimated_redemption_tax_vnd: Vnd
    net_projected_value_vnd: Vnd


class VerificationCertificate(PlannerModel):
    constraints_passed: bool
    is_pareto_efficient: bool
    evaluated_candidates: int
    dominating_candidates: int
    lp_max_annual_return_pct: float
    selected_annual_return_pct: float
    selected_drawdown_pct: float
    max_drawdown_allowed_pct: float
    optimality_gap_bps: float
    summary: str


class BenchmarkMetrics(PlannerModel):
    wealth_uplift_vs_cash_vnd: int
    wealth_uplift_vs_savings_vnd: int
    wealth_uplift_vs_static_vnd: int
    is_pareto_efficient: bool
    optimality_gap_bps: float
    calmar_ratio: float | None = None
    capital_utilization_ratio: float
    months_saved_vs_cash: int
    monthly_contribution_saved_vs_cash_vnd: int
    pessimistic_coverage_ratio: float


class OptimizePlanResponse(PlannerModel):
    effective_risk_level: RiskLevel
    risk_cap_reason: str | None = None
    monthly_required_vnd: Vnd
    monthly_budget_vnd: Vnd
    monthly_planned_vnd: Vnd
    emergency_reserve_vnd: Vnd = 0
    optimized_allocations: list[OptimizedAllocationItem]
    strategies: list[StrategyComparison]
    metrics: BenchmarkMetrics
    certificate: VerificationCertificate


def drawdown_limit(risk_level: int, months: int, safety_locked: bool) -> Fraction:
    """Maximum allowed 12-month drawdown aligned with BR-12."""
    if safety_locked or months < 12 or risk_level <= 1:
        return Fraction(0)
    return {
        2: Fraction("0.05"),
        3: Fraction("0.15"),
        4: Fraction("0.20"),
        5: Fraction("0.25"),
    }[risk_level]


def product_caps(
    months: int, risk_level: int, safety_locked: bool
) -> dict[ProductId, Fraction]:
    """Horizon, risk, and concentration limits matching Piggy banking rules."""
    funds_allowed = not safety_locked and months >= 12 and risk_level >= 2
    equity_allowed = not safety_locked and months >= 36 and risk_level >= 3
    return {
        ProductId.TUI_THAN_TAI: Fraction(1) if months < 6 else Fraction("0.30"),
        ProductId.TIET_KIEM_NGAN: Fraction(1),
        ProductId.TIET_KIEM_6M: Fraction(1) if months >= 6 else Fraction(0),
        ProductId.QUY_TRAI_PHIEU: Fraction("0.70") if funds_allowed else Fraction(0),
        ProductId.QUY_CAN_BANG: (
            Fraction(0)
            if not funds_allowed
            else Fraction("0.20")
            if months < 36
            else Fraction("0.30")
            if risk_level == 2
            else Fraction("0.50")
        ),
        ProductId.QUY_CO_PHIEU: (
            Fraction(0)
            if not equity_allowed
            else Fraction("0.30")
            if risk_level == 3
            else Fraction("0.50")
        ),
    }


def solve_continuous_lp_bound(
    returns: dict[ProductId, Fraction],
    drawdowns: dict[ProductId, Fraction],
    caps: dict[ProductId, Fraction],
    max_drawdown: Fraction,
) -> Fraction:
    """Exact rational extreme-point solver for the 2-constraint bounded LP."""
    products = list(ProductId)
    best_return = Fraction(-1)

    def _check_feasible(weights: dict[ProductId, Fraction]) -> None:
        nonlocal best_return
        if sum(weights.values()) != Fraction(1):
            return
        if any(weights[p] < 0 or weights[p] > caps[p] for p in products):
            return
        if sum(weights[p] * drawdowns[p] for p in products) > max_drawdown:
            return
        ret = sum(weights[p] * returns[p] for p in products)
        if ret > best_return:
            best_return = ret

    # Case 1: Single free variable (sum(w)=1 determines w_a; drawdown checked directly)
    for free_p in products:
        other_ps = [p for p in products if p != free_p]
        for bound_bits in product((0, 1), repeat=len(other_ps)):
            w = {
                p: (caps[p] if bit else Fraction(0))
                for p, bit in zip(other_ps, bound_bits, strict=True)
            }
            w[free_p] = Fraction(1) - sum(w.values())
            _check_feasible(w)

    # Case 2: Two free variables where drawdown constraint binds strictly (sum w_i d_i == D_max)
    for p1, p2 in combinations(products, 2):
        d_diff = drawdowns[p1] - drawdowns[p2]
        if d_diff == 0:
            continue
        other_ps = [p for p in products if p not in (p1, p2)]
        for bound_bits in product((0, 1), repeat=len(other_ps)):
            w = {
                p: (caps[p] if bit else Fraction(0))
                for p, bit in zip(other_ps, bound_bits, strict=True)
            }
            rem_weight = Fraction(1) - sum(w.values())
            if rem_weight < 0:
                continue
            rem_dd = max_drawdown - sum(w[p] * drawdowns[p] for p in other_ps)
            w1 = (rem_dd - rem_weight * drawdowns[p2]) / d_diff
            w2 = rem_weight - w1
            w[p1] = w1
            w[p2] = w2
            _check_feasible(w)

    return max(Fraction(0), best_return)


def _solve_grid(
    policy: PlannerPolicy,
    returns: dict[ProductId, Fraction],
    drawdowns: dict[ProductId, Fraction],
    caps: dict[ProductId, Fraction],
    d_max: Fraction,
) -> tuple[dict[ProductId, Fraction], list[tuple[int, ...]]]:
    products = list(ProductId)
    scale = lcm(*(n.denominator for n in (*returns.values(), *drawdowns.values(), d_max)))
    ret_int = [int(returns[p] * scale) for p in products]
    dd_int = [int(drawdowns[p] * scale) for p in products]
    liq_int = [int(policy.products[p].liquidity_days) for p in products]
    d_max_scaled = int(d_max * scale) * GRID_STEPS
    max_units = [int(caps[p] * GRID_STEPS) for p in products]

    best_units: list[int] | None = None
    best_ret_scaled = -1
    best_dd_scaled = 10**9
    best_liq_scaled = 10**9
    candidates: list[tuple[int, ...]] = []

    def _recurse(idx: int, rem_units: int, current: list[int], dd_acc: int) -> None:
        nonlocal best_units, best_ret_scaled, best_dd_scaled, best_liq_scaled
        if dd_acc > d_max_scaled:
            return
        if idx == len(products) - 1:
            if 0 <= rem_units <= max_units[idx]:
                dd_total = dd_acc + rem_units * dd_int[idx]
                if dd_total <= d_max_scaled:
                    current.append(rem_units)
                    ret_total = sum(u * r for u, r in zip(current, ret_int, strict=True))
                    liq_total = sum(u * l for u, l in zip(current, liq_int, strict=True))
                    candidates.append(tuple(current))
                    if (
                        ret_total > best_ret_scaled
                        or (ret_total == best_ret_scaled and dd_total < best_dd_scaled)
                        or (
                            ret_total == best_ret_scaled
                            and dd_total == best_dd_scaled
                            and liq_total < best_liq_scaled
                        )
                    ):
                        best_units = list(current)
                        best_ret_scaled = ret_total
                        best_dd_scaled = dd_total
                        best_liq_scaled = liq_total
                    current.pop()
            return
        limit = min(rem_units, max_units[idx])
        dd_i = dd_int[idx]
        for u in range(limit + 1):
            current.append(u)
            _recurse(idx + 1, rem_units - u, current, dd_acc + u * dd_i)
            current.pop()

    _recurse(0, GRID_STEPS, [], 0)
    assert best_units is not None
    best_weights = {
        p: Fraction(u, GRID_STEPS)
        for p, u in zip(products, best_units, strict=True)
    }
    return best_weights, candidates


def _orders_from_units(
    units: tuple[int, ...] | list[int], amount: int, products: list[ProductId]
) -> list[int]:
    """Allocate integer VND orders using the same largest-remainder rule as PortfolioSolver._split."""
    totals = [unit * amount for unit in units]
    orders = [total // GRID_STEPS for total in totals]
    remainder = amount - sum(orders)
    if remainder:
        by_remainder = sorted(
            range(len(products)),
            key=lambda i: (-(totals[i] % GRID_STEPS), products[i].value),
        )
        for i in by_remainder[:remainder]:
            orders[i] += 1
    return orders


def _executable_grid_params(
    policy: PlannerPolicy,
    returns: dict[ProductId, Fraction],
    drawdowns: dict[ProductId, Fraction],
    caps: dict[ProductId, Fraction],
    d_max: Fraction,
    amount: int,
):
    products = list(ProductId)
    scale = lcm(*(n.denominator for n in (*returns.values(), *drawdowns.values(), d_max)))
    rates = [int(returns[p] * scale) for p in products]
    risks = [int(drawdowns[p] * scale) for p in products]
    liqs = [int(policy.products[p].liquidity_days) for p in products]
    limits = [int(caps[p] * amount) for p in products]
    minimums = [policy.products[p].min_order_vnd for p in products]
    max_dd = int(d_max * scale * amount)
    return products, scale, rates, risks, liqs, limits, minimums, max_dd


def _orders_valid(
    orders: list[int], risk: int, minimums: list[int], limits: list[int], max_dd: int
) -> bool:
    return risk <= max_dd and all(
        order == 0 or minimum <= order <= limit
        for order, minimum, limit in zip(orders, minimums, limits, strict=True)
    )


def _select_executable_weights(
    policy: PlannerPolicy,
    candidates: list[tuple[int, ...]],
    returns: dict[ProductId, Fraction],
    drawdowns: dict[ProductId, Fraction],
    caps: dict[ProductId, Fraction],
    d_max: Fraction,
    amount: int,
) -> dict[ProductId, float] | None:
    """Pick the yield-optimal 5%-grid weights that stay valid after min-order & cap enforcement at `amount`."""
    if amount <= 0:
        return None
    products, _, rates, risks, liqs, limits, minimums, max_dd = _executable_grid_params(
        policy, returns, drawdowns, caps, d_max, amount
    )
    best_units: tuple[int, ...] | None = None
    best_key: tuple[int, int, int] | None = None
    for units in candidates:
        orders = _orders_from_units(units, amount, products)
        dd = sum(order * risk for order, risk in zip(orders, risks, strict=True))
        if not _orders_valid(orders, dd, minimums, limits, max_dd):
            continue
        ret = sum(order * rate for order, rate in zip(orders, rates, strict=True))
        liq = sum(order * l for order, l in zip(orders, liqs, strict=True))
        key = (ret, -dd, -liq)
        if best_key is None or key > best_key:
            best_key = key
            best_units = units
    if best_units is None:
        return None
    return {
        p: float(Fraction(u, GRID_STEPS))
        for p, u in zip(products, best_units, strict=True)
        if u > 0
    }


def _verify_amount(
    policy: PlannerPolicy,
    candidates: list[tuple[int, ...]],
    returns: dict[ProductId, Fraction],
    drawdowns: dict[ProductId, Fraction],
    caps: dict[ProductId, Fraction],
    d_max: Fraction,
    lp_max: Fraction,
    amount: int,
    split: dict[ProductId, int],
    *,
    opt_req_zero: bool = False,
) -> VerificationCertificate:
    """Compare the selected orders with executable portfolios on the 5% grid."""
    products, scale, rates, risks, _, limits, minimums, max_dd = _executable_grid_params(
        policy, returns, drawdowns, caps, d_max, amount
    )

    if amount == 0 and opt_req_zero:
        return VerificationCertificate(
            constraints_passed=True,
            is_pareto_efficient=True,
            evaluated_candidates=0,
            dominating_candidates=0,
            lp_max_annual_return_pct=float(round(lp_max * 100, 3)),
            selected_annual_return_pct=0.0,
            selected_drawdown_pct=0.0,
            max_drawdown_allowed_pct=float(round(d_max * 100, 2)),
            optimality_gap_bps=0.0,
            summary="Mục tiêu đã đạt từ vốn sẵn có (0 đ cần góp thêm).",
        )

    actual = [split.get(p, 0) for p in products]
    actual_ret = sum(order * rate for order, rate in zip(actual, rates, strict=True))
    actual_dd = sum(order * risk for order, risk in zip(actual, risks, strict=True))
    constraints_ok = (
        amount > 0
        and sum(actual) == amount
        and _orders_valid(actual, actual_dd, minimums, limits, max_dd)
    )
    evaluated = dominating = 0
    if amount > 0:
        for units in candidates:
            orders = _orders_from_units(units, amount, products)
            dd = sum(order * risk for order, risk in zip(orders, risks, strict=True))
            if not _orders_valid(orders, dd, minimums, limits, max_dd):
                continue
            evaluated += 1
            ret = sum(order * rate for order, rate in zip(orders, rates, strict=True))
            if ret >= actual_ret and dd <= actual_dd and (ret > actual_ret or dd < actual_dd):
                dominating += 1

    selected_ret = Fraction(actual_ret, scale * amount) if amount else Fraction(0)
    selected_dd = Fraction(actual_dd, scale * amount) if amount else Fraction(0)
    gap_bps = max(0.0, float(round((lp_max - selected_ret) * 10_000, 2)))
    if not split:
        summary = "Chưa có lệnh góp để kiểm chứng danh mục thực tế."
    else:
        status = "Đạt ràng buộc" if constraints_ok else "Phân bổ không đạt ràng buộc"
        summary = (
            f"{status}. So sánh với {evaluated} danh mục hợp lệ trên lưới 5% "
            f"ở cùng mức góp; {dominating} phương án trội hơn. Chênh lệch cận LP: {gap_bps:.2f} bps."
        )
    return VerificationCertificate(
        constraints_passed=constraints_ok,
        is_pareto_efficient=constraints_ok and dominating == 0,
        evaluated_candidates=evaluated,
        dominating_candidates=dominating,
        lp_max_annual_return_pct=float(round(lp_max * 100, 3)),
        selected_annual_return_pct=float(round(selected_ret * 100, 3)),
        selected_drawdown_pct=float(round(selected_dd * 100, 2)),
        max_drawdown_allowed_pct=float(round(d_max * 100, 2)),
        optimality_gap_bps=gap_bps,
        summary=summary,
    )


def _project_trajectory(
    policy: PlannerPolicy,
    solver: PortfolioSolver,
    initial_vnd: int,
    monthly_vnd: int,
    effective_weights: dict[ProductId, float],
    annual_rate: Decimal,
    drawdown: Decimal,
    horizon_months: int,
    use_glide: bool,
) -> tuple[int, int, int]:
    """Simulate expected FV, worst-case pessimistic FV, and 0.1% redemption tax."""
    fund_share = sum(
        (
            Decimal(str(w))
            for p, w in effective_weights.items()
            if policy.products[p].group in FUND_GROUPS
        ),
        Decimal(0),
    )
    if use_glide:
        glide_threshold = policy.glide_path.rebalance_when_months_left_lte
        safe_rate = solver._rate(policy.glide_path.target_safe_split)
        ttt_rate = Decimal(str(policy.products[ProductId.TUI_THAN_TAI].annual_return))
        glide_start = horizon_months - glide_threshold + 1
        with localcontext() as ctx:
            ctx.prec = 64
            pre_months = max(0, glide_start - 1)
            bal_pre = future_value(initial_vnd, monthly_vnd, annual_rate, pre_months)
            tax_dec = (bal_pre * fund_share * REDEMPTION_TAX_RATE).to_integral_value(
                rounding=ROUND_FLOOR
            )
            shock_months = Decimal(min(pre_months, 12)) / Decimal(12)
            pess_safe = bal_pre * (Decimal(1) + drawdown * shock_months)

            safe_bal = bal_pre
            ttt_new_bal = Decimal(0)
            pess_ttt = Decimal(0)
            r_p3 = safe_rate / Decimal(12)
            r_ttt = ttt_rate / Decimal(12)
            for m in range(glide_start, horizon_months + 1):
                if horizon_months - m + 1 <= 6:
                    safe_bal = safe_bal * (Decimal(1) + r_p3)
                    pess_safe = pess_safe * (Decimal(1) + r_p3)
                    ttt_new_bal = ttt_new_bal * (Decimal(1) + r_ttt) + Decimal(monthly_vnd)
                    pess_ttt = pess_ttt * (Decimal(1) + r_ttt) + Decimal(monthly_vnd)
                else:
                    safe_bal = safe_bal * (Decimal(1) + r_p3) + Decimal(monthly_vnd)
                    pess_safe = pess_safe * (Decimal(1) + r_p3) + Decimal(monthly_vnd)
            fv_dec = safe_bal + ttt_new_bal
            pess_dec = pess_safe + pess_ttt
    else:
        fv_dec = future_value(initial_vnd, monthly_vnd, annual_rate, horizon_months)
        pess_dec = fv_dec * (
            Decimal(1) + drawdown * Decimal(min(horizon_months, 12)) / Decimal(12)
        )
        tax_dec = Decimal(max(0, int(fv_dec.to_integral_value(rounding=ROUND_FLOOR)))) * fund_share * REDEMPTION_TAX_RATE
        tax_dec = tax_dec.to_integral_value(rounding=ROUND_FLOOR)

    fv = max(0, int(fv_dec.to_integral_value(rounding=ROUND_FLOOR)))
    pess = max(0, int(pess_dec.to_integral_value(rounding=ROUND_FLOOR)))
    tax = max(0, int(tax_dec))
    return fv, pess, tax


def _effective_params_for_amount(
    policy: PlannerPolicy,
    solver: PortfolioSolver,
    planned_vnd: int,
    weights: dict[ProductId, float],
    horizon_months: int,
    include_glide_path: bool,
) -> tuple[dict[ProductId, int], dict[ProductId, float], Decimal, Decimal, bool]:
    split = solver._split(planned_vnd, weights) if planned_vnd > 0 else {}
    if planned_vnd > 0 and not split:
        # Un-investable micro contribution below smallest min_order_vnd stays unallocated (0% return).
        return {}, {}, Decimal(0), Decimal(0), False
    effective_weights = (
        {p: amt / planned_vnd for p, amt in split.items()}
        if planned_vnd > 0 and split
        else weights
    )
    annual_rate = solver._rate(effective_weights)
    drawdown = sum(
        (
            Decimal(str(w)) * Decimal(str(policy.products[p].max_drawdown_12m))
            for p, w in effective_weights.items()
        ),
        Decimal(0),
    )
    has_funds = any(
        policy.products[p].group in FUND_GROUPS
        for p, w in effective_weights.items()
        if w > 0
    )
    glide_threshold = policy.glide_path.rebalance_when_months_left_lte
    use_glide = (
        include_glide_path
        and horizon_months > glide_threshold
        and has_funds
    )
    return split, effective_weights, annual_rate, drawdown, use_glide


def _required_monthly_contribution(
    policy: PlannerPolicy,
    solver: PortfolioSolver,
    goal: SolverGoal,
    weights: dict[ProductId, float],
    include_glide_path: bool,
) -> int:
    """Compute required monthly contribution, accounting for BR-11 glide path rate step-down."""
    base_req = solver._required(goal, weights)
    if not include_glide_path:
        return base_req
    glide_threshold = policy.glide_path.rebalance_when_months_left_lte
    if goal.horizon_months <= glide_threshold:
        return base_req
    has_funds = any(
        policy.products[p].group in FUND_GROUPS for p, w in weights.items() if w > 0
    )
    if not has_funds:
        return base_req

    def _idx_to_vnd(idx: int) -> int:
        return idx * 50_000 if idx < 60 else 3_000_000 + (idx - 60) * 100_000

    def _vnd_to_idx(amount: int) -> int:
        if amount <= 0:
            return 0
        if amount < 3_000_000:
            return (amount + 49_999) // 50_000
        return 60 + (amount - 3_000_000 + 99_999) // 100_000

    def _hits_target(amount: int) -> bool:
        _, eff_w, rate, dd, use_glide = _effective_params_for_amount(
            policy, solver, amount, weights, goal.horizon_months, include_glide_path
        )
        fv, _, tax = _project_trajectory(
            policy,
            solver,
            goal.existing_savings_vnd,
            amount,
            eff_w,
            rate,
            dd,
            goal.horizon_months,
            use_glide,
        )
        return fv - tax >= goal.target_amount_vnd

    if base_req == 0 and _hits_target(0):
        return 0
    gap = max(0, goal.target_amount_vnd - goal.existing_savings_vnd)
    cash_hi = (gap + goal.horizon_months - 1) // goal.horizon_months
    lo = 0
    hi = max(_vnd_to_idx(cash_hi), _vnd_to_idx(base_req))
    while not _hits_target(_idx_to_vnd(hi)):
        hi += max(10, hi // 2)
    while lo < hi:
        mid = (lo + hi) // 2
        if _hits_target(_idx_to_vnd(mid)):
            hi = mid
        else:
            lo = mid + 1
    while not _hits_target(_idx_to_vnd(lo)):
        lo += 1
    return _idx_to_vnd(lo)


def _simulate_strategy(
    policy: PlannerPolicy,
    solver: PortfolioSolver,
    goal: SolverGoal,
    budget: int,
    weights: dict[ProductId, float],
    include_glide_path: bool,
    strategy_key: str,
    label: str,
    fixed_monthly_vnd: int | None = None,
    precomputed_req: int | None = None,
) -> StrategyComparison:
    # Use 0% pure cash math for cash_only
    if strategy_key == "cash_only":
        gap = max(0, goal.target_amount_vnd - goal.existing_savings_vnd)
        raw = (gap + goal.horizon_months - 1) // goal.horizon_months
        unit = solver._rounding_unit(raw)
        req = ((raw + unit - 1) // unit) * unit if raw else 0
        planned = fixed_monthly_vnd if fixed_monthly_vnd is not None else min(budget, req)
        fv = goal.existing_savings_vnd + planned * goal.horizon_months
        return StrategyComparison(
            strategy=strategy_key,
            label=label,
            annual_return_pct=0.0,
            max_drawdown_12m_pct=0.0,
            monthly_planned_vnd=planned,
            projected_value_vnd=fv,
            pessimistic_value_vnd=fv,
            estimated_redemption_tax_vnd=0,
            net_projected_value_vnd=fv,
        )

    planned = fixed_monthly_vnd
    if planned is None:
        req = (
            precomputed_req
            if precomputed_req is not None
            else _required_monthly_contribution(
                policy, solver, goal, weights, include_glide_path
            )
        )
        planned = min(budget, req)
    _, effective_weights, annual_rate, drawdown, use_glide = _effective_params_for_amount(
        policy, solver, planned, weights, goal.horizon_months, include_glide_path
    )
    fv, pess, tax = _project_trajectory(
        policy,
        solver,
        goal.existing_savings_vnd,
        planned,
        effective_weights,
        annual_rate,
        drawdown,
        goal.horizon_months,
        use_glide,
    )
    return StrategyComparison(
        strategy=strategy_key,
        label=label,
        annual_return_pct=float(round(annual_rate * 100, 2)),
        max_drawdown_12m_pct=float(round(drawdown * 100, 2)),
        monthly_planned_vnd=planned,
        projected_value_vnd=fv,
        pessimistic_value_vnd=pess,
        estimated_redemption_tax_vnd=tax,
        net_projected_value_vnd=max(0, fv - tax),
    )


def optimize_goal_plan(
    cashflow: CashflowAnalyzeResponse,
    payload: OptimizePlanRequest,
    policy: PlannerPolicy | None = None,
    *,
    suitability_cap: int | None = None,
) -> OptimizePlanResponse:
    """Solve for risk-adjusted yield-optimal allocation with LP proof and 6 metrics."""
    policy = policy or load_policy()
    solver = PortfolioSolver(policy)
    goal = payload.goal

    budget = cashflow.safe_surplus_vnd
    if payload.monthly_budget_override_vnd is not None:
        budget = min(budget, payload.monthly_budget_override_vnd)

    ef_target = cashflow.emergency_fund.target_vnd
    ef_current = cashflow.emergency_fund.current_vnd
    locked = ef_current < policy.emergency_fund.reserve_floor_for_funds(ef_target)
    returns = {p: Fraction(str(policy.products[p].annual_return)) for p in ProductId}
    drawdowns = {
        p: abs(Fraction(str(policy.products[p].max_drawdown_12m))) for p in ProductId
    }

    if goal.goal_type == "EMERGENCY":
        effective_risk = 1
        caps = {p: Fraction(p == ProductId.TUI_THAN_TAI) for p in ProductId}
        d_max = Fraction(0)
        include_glide = False
    else:
        effective_risk = payload.risk_level
        if suitability_cap is not None:
            effective_risk = min(effective_risk, suitability_cap)
        effective_risk = min(effective_risk, capacity_cap_for_horizon(goal.horizon_months))
        if locked:
            effective_risk = min(
                effective_risk, policy.emergency_fund.insufficient_risk_cap
            )
        caps = product_caps(goal.horizon_months, effective_risk, locked)
        d_max = drawdown_limit(effective_risk, goal.horizon_months, locked)
        include_glide = payload.include_glide_path

    opt_weights_frac, candidates = _solve_grid(policy, returns, drawdowns, caps, d_max)
    lp_max = solve_continuous_lp_bound(returns, drawdowns, caps, d_max)
    opt_weights = {p: float(w) for p, w in opt_weights_frac.items() if w > 0}
    opt_req = _required_monthly_contribution(
        policy, solver, goal, opt_weights, include_glide
    )

    reserve = 0
    if ef_current < ef_target and not payload.skip_emergency_fund and goal.goal_type != "EMERGENCY":
        emergency_due = monthly_payment(
            ef_target,
            ef_current,
            solver._rate({ProductId.TUI_THAN_TAI: 1.0}),
            1,
            policy.cashflow.rounding_unit_vnd,
        )
        reserve = solver._emergency_reserve(budget, opt_req, emergency_due)
    goal_budget = max(0, budget - reserve)

    static_weights = solver._goal_weights(goal, effective_risk, locked)
    savings_product = (
        ProductId.TUI_THAN_TAI
        if goal.goal_type == "EMERGENCY"
        else ProductId.TIET_KIEM_6M
        if goal.horizon_months >= 6
        else ProductId.TIET_KIEM_NGAN
    )
    savings_weights = {savings_product: 1.0}

    # First solve optimized plan to anchor monthly contribution, then refine on executable grid if needed
    opt_cmp = _simulate_strategy(
        policy,
        solver,
        goal,
        goal_budget,
        opt_weights,
        include_glide,
        "optimized",
        "Tối ưu lãi suất kiểm chứng LP",
        precomputed_req=opt_req,
    )
    anchor_monthly = opt_cmp.monthly_planned_vnd
    if goal.goal_type != "EMERGENCY" and anchor_monthly > 0:
        for _ in range(2):
            best_exec = _select_executable_weights(
                policy, candidates, returns, drawdowns, caps, d_max, anchor_monthly
            )
            if best_exec is None or best_exec == opt_weights:
                break
            opt_weights = best_exec
            opt_req = _required_monthly_contribution(
                policy, solver, goal, opt_weights, include_glide
            )
            if locked and not payload.skip_emergency_fund:
                reserve = solver._emergency_reserve(budget, opt_req, emergency_due)
                goal_budget = max(0, budget - reserve)
            opt_cmp = _simulate_strategy(
                policy,
                solver,
                goal,
                goal_budget,
                opt_weights,
                include_glide,
                "optimized",
                "Tối ưu lãi suất kiểm chứng LP",
                precomputed_req=opt_req,
            )
            anchor_monthly = opt_cmp.monthly_planned_vnd
    cash_cmp = _simulate_strategy(
        policy,
        solver,
        goal,
        goal_budget,
        {},
        False,
        "cash_only",
        "Giữ tiền mặt (0%)",
        fixed_monthly_vnd=anchor_monthly,
    )
    sav_cmp = _simulate_strategy(
        policy,
        solver,
        goal,
        goal_budget,
        savings_weights,
        False,
        "savings_only",
        "100% Tiền gửi tiết kiệm",
        fixed_monthly_vnd=anchor_monthly,
    )
    static_cmp = _simulate_strategy(
        policy,
        solver,
        goal,
        goal_budget,
        static_weights,
        include_glide,
        "static_policy",
        "Bảng tỷ trọng tĩnh (Baseline)",
        fixed_monthly_vnd=anchor_monthly,
    )
    # Also compute cash_req for true monthly contribution savings vs zero-interest cash
    gap_cash = max(0, goal.target_amount_vnd - goal.existing_savings_vnd)
    raw_cash_req = (gap_cash + goal.horizon_months - 1) // goal.horizon_months
    cash_unit = solver._rounding_unit(raw_cash_req)
    cash_req = ((raw_cash_req + cash_unit - 1) // cash_unit) * cash_unit if raw_cash_req else 0

    # Build item breakdown & re-verify certificate strictly against post-split execution portfolio
    split = (
        solver._split(anchor_monthly, opt_weights)
        if anchor_monthly > 0
        else {}
    )
    cert = _verify_amount(
        policy,
        candidates,
        returns,
        drawdowns,
        caps,
        d_max,
        lp_max,
        anchor_monthly,
        split,
        opt_req_zero=(opt_req == 0),
    )

    alloc_items: list[OptimizedAllocationItem] = []
    for p, amt in sorted(split.items(), key=lambda kv: (-kv[1], kv[0].value)):
        prod = policy.products[p]
        alloc_items.append(
            OptimizedAllocationItem(
                product_id=p,
                name=prod.name,
                weight=round(amt / anchor_monthly, 4),
                monthly_vnd=amt,
                annual_return_pct=round(prod.annual_return * 100, 2),
                max_drawdown_12m_pct=round(prod.max_drawdown_12m * 100, 2),
            )
        )

    safe_ref = Decimal(str(policy.products[savings_product].annual_return)) * 100
    dd_abs = abs(opt_cmp.max_drawdown_12m_pct)
    calmar = (
        round((opt_cmp.annual_return_pct - float(safe_ref)) / dd_abs, 3)
        if dd_abs > 0
        else None
    )
    allocated_total = sum(split.values()) if anchor_monthly > 0 else 0
    cap_denom = min(goal_budget, opt_req)
    utilization = (
        round(allocated_total / cap_denom, 4)
        if cap_denom > 0
        else (1.0 if opt_req == 0 else 0.0)
    )
    if opt_cmp.net_projected_value_vnd < goal.target_amount_vnd or opt_cmp.monthly_planned_vnd <= 0:
        months_saved = 0
    else:
        cash_needed_months = (
            max(0, goal.target_amount_vnd - goal.existing_savings_vnd)
            + opt_cmp.monthly_planned_vnd
            - 1
        ) // opt_cmp.monthly_planned_vnd
        months_saved = max(0, cash_needed_months - goal.horizon_months)
    contrib_saved = max(0, cash_req - opt_req)
    pess_cov = round(opt_cmp.pessimistic_value_vnd / goal.target_amount_vnd, 4)

    metrics = BenchmarkMetrics(
        wealth_uplift_vs_cash_vnd=opt_cmp.projected_value_vnd - cash_cmp.projected_value_vnd,
        wealth_uplift_vs_savings_vnd=opt_cmp.projected_value_vnd - sav_cmp.projected_value_vnd,
        wealth_uplift_vs_static_vnd=opt_cmp.projected_value_vnd - static_cmp.projected_value_vnd,
        is_pareto_efficient=cert.is_pareto_efficient,
        optimality_gap_bps=cert.optimality_gap_bps,
        calmar_ratio=calmar,
        capital_utilization_ratio=utilization,
        months_saved_vs_cash=months_saved,
        monthly_contribution_saved_vs_cash_vnd=contrib_saved,
        pessimistic_coverage_ratio=pess_cov,
    )

    return OptimizePlanResponse(
        effective_risk_level=effective_risk,
        risk_cap_reason="EMERGENCY_FUND_INSUFFICIENT" if locked else None,
        monthly_required_vnd=opt_req,
        monthly_budget_vnd=budget,
        monthly_planned_vnd=opt_cmp.monthly_planned_vnd,
        emergency_reserve_vnd=reserve,
        optimized_allocations=alloc_items,
        strategies=[cash_cmp, sav_cmp, static_cmp, opt_cmp],
        metrics=metrics,
        certificate=cert,
    )
