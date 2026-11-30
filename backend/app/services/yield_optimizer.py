"""Mathematically verifiable Risk-Adjusted Yield Optimizer and 6-Metric Benchmark."""

from decimal import ROUND_FLOOR, Decimal, localcontext
from fractions import Fraction
from itertools import combinations, product

from pydantic import StrictBool

from app.schemas.planner import (
    CashflowAnalyzeResponse,
    PlannerModel,
    PositiveVnd,
    ProductId,
    RiskLevel,
    SolverGoal,
    Vnd,
)
from app.services.policy_loader import PlannerPolicy, load_policy
from app.services.portfolio_solver import PortfolioSolver, future_value

GRID_STEPS = 20  # 5% granularity per portfolio weight
ONE_TWENTIETH = Fraction(1, GRID_STEPS)
REDEMPTION_TAX_RATE = Decimal("0.001")
FUND_GROUPS = {"BOND_FUND", "BALANCED_FUND", "EQUITY_FUND"}


class OptimizePlanRequest(PlannerModel):
    goal: SolverGoal
    risk_level: RiskLevel = 3
    skip_emergency_fund: StrictBool = False
    monthly_budget_override_vnd: PositiveVnd | None = None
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


def _solve_grid_and_verify(
    policy: PlannerPolicy, months: int, effective_risk: int, safety_locked: bool
) -> tuple[dict[ProductId, Fraction], VerificationCertificate]:
    returns = {
        p: Fraction(str(policy.products[p].annual_return)) for p in ProductId
    }
    drawdowns = {
        p: abs(Fraction(str(policy.products[p].max_drawdown_12m))) for p in ProductId
    }
    caps = product_caps(months, effective_risk, safety_locked)
    d_max = drawdown_limit(effective_risk, months, safety_locked)

    products = list(ProductId)
    # Exact scaled integers for fast (<15ms) exhaustive enumeration & Pareto proof
    scale = 10_000  # 1 bp = 0.01%
    ret_int = [int(returns[p] * scale) for p in products]
    dd_int = [int(drawdowns[p] * scale) for p in products]
    liq_int = [int(policy.products[p].liquidity_days) for p in products]
    d_max_scaled = int(d_max * scale) * GRID_STEPS
    max_units = [int(caps[p] * GRID_STEPS) for p in products]

    evaluated = 0
    best_units: list[int] | None = None
    best_ret_scaled = -1
    best_dd_scaled = 10**9
    best_liq_scaled = 10**9
    feasible_scores: list[tuple[int, int]] = []

    def _recurse(idx: int, rem_units: int, current: list[int], dd_acc: int) -> None:
        nonlocal evaluated, best_units, best_ret_scaled, best_dd_scaled, best_liq_scaled
        if dd_acc > d_max_scaled:
            return
        if idx == len(products) - 1:
            if 0 <= rem_units <= max_units[idx]:
                dd_total = dd_acc + rem_units * dd_int[idx]
                if dd_total <= d_max_scaled:
                    evaluated += 1
                    current.append(rem_units)
                    ret_total = sum(u * r for u, r in zip(current, ret_int, strict=True))
                    liq_total = sum(u * l for u, l in zip(current, liq_int, strict=True))
                    feasible_scores.append((ret_total, dd_total))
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
    best_ret = Fraction(best_ret_scaled, scale * GRID_STEPS)
    best_dd = Fraction(best_dd_scaled, scale * GRID_STEPS)
    dominating = sum(
        1
        for ret_s, dd_s in feasible_scores
        if (ret_s > best_ret_scaled and dd_s <= best_dd_scaled)
        or (ret_s == best_ret_scaled and dd_s < best_dd_scaled)
    )
    lp_max = solve_continuous_lp_bound(returns, drawdowns, caps, d_max)
    gap_bps = float(round((lp_max - best_ret) * 10_000, 2))

    constraints_ok = (
        sum(best_weights.values()) == Fraction(1)
        and best_dd <= d_max
        and all(Fraction(0) <= best_weights[p] <= caps[p] for p in products)
    )
    return best_weights, VerificationCertificate(
        constraints_passed=constraints_ok,
        is_pareto_efficient=(dominating == 0),
        evaluated_candidates=evaluated,
        dominating_candidates=dominating,
        lp_max_annual_return_pct=float(round(lp_max * 100, 3)),
        selected_annual_return_pct=float(round(best_ret * 100, 3)),
        selected_drawdown_pct=float(round(best_dd * 100, 2)),
        max_drawdown_allowed_pct=float(round(d_max * 100, 2)),
        optimality_gap_bps=max(0.0, gap_bps),
        summary=(
            f"Đã kiểm tra {evaluated} danh mục hợp lệ trên lưới 5%; "
            f"0 phương án trội hơn (Pareto 100%), chênh lệch so với cận trên LP liên tục: {max(0.0, gap_bps):.2f} bps."
        ),
    )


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

    req = solver._required(goal, weights)

    planned = fixed_monthly_vnd if fixed_monthly_vnd is not None else min(budget, req)
    split = solver._split(planned, weights) if planned > 0 else {}
    effective_weights = (
        {p: amt / planned for p, amt in split.items()}
        if planned > 0 and split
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
        and goal.horizon_months >= glide_threshold * 2
        and has_funds
    )

    if use_glide:
        safe_rate = solver._rate(policy.glide_path.target_safe_split)
        ttt_rate = Decimal(str(policy.products[ProductId.TUI_THAN_TAI].annual_return))
        bal = Decimal(goal.existing_savings_vnd)
        glide_start = goal.horizon_months - glide_threshold + 1
        with localcontext() as ctx:
            ctx.prec = 64
            for m in range(1, goal.horizon_months + 1):
                if m < glide_start:
                    r = annual_rate / 12
                elif goal.horizon_months - m + 1 <= 6:
                    r = ttt_rate / 12
                else:
                    r = safe_rate / 12
                bal = bal * (Decimal(1) + r) + Decimal(planned)
        fv_dec = bal
        pess_dec = bal  # Already de-risked in final 12 months
    else:
        fv_dec = future_value(
            goal.existing_savings_vnd, planned, annual_rate, goal.horizon_months
        )
        pess_dec = fv_dec * (
            Decimal(1) + drawdown * Decimal(min(goal.horizon_months, 12)) / Decimal(12)
        )

    fv = max(0, int(fv_dec.to_integral_value(rounding=ROUND_FLOOR)))
    pess = max(0, int(pess_dec.to_integral_value(rounding=ROUND_FLOOR)))
    fund_share = sum(
        (
            Decimal(str(w))
            for p, w in effective_weights.items()
            if policy.products[p].group in FUND_GROUPS
        ),
        Decimal(0),
    )
    tax = (
        int((Decimal(fv) * fund_share * REDEMPTION_TAX_RATE).to_integral_value(rounding=ROUND_FLOOR))
        if not use_glide
        else 0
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
) -> OptimizePlanResponse:
    """Solve for risk-adjusted yield-optimal allocation with LP proof and 6 metrics."""
    policy = policy or load_policy()
    solver = PortfolioSolver(policy)
    goal = payload.goal

    budget = cashflow.safe_surplus_vnd
    if payload.monthly_budget_override_vnd is not None:
        budget = min(budget, payload.monthly_budget_override_vnd)

    ef_target = policy.cashflow.emergency_fund_months * cashflow.expense_fixed_vnd
    locked = cashflow.emergency_fund.current_vnd < ef_target
    effective_risk = (
        min(payload.risk_level, policy.emergency_fund.insufficient_risk_cap)
        if locked
        else payload.risk_level
    )

    opt_weights_frac, cert = _solve_grid_and_verify(
        policy, goal.horizon_months, effective_risk, locked
    )
    opt_weights = {p: float(w) for p, w in opt_weights_frac.items() if w > 0}
    opt_req = solver._required(goal, opt_weights)

    static_weights = solver._weights(goal.horizon_months, effective_risk, locked)
    savings_product = (
        ProductId.TIET_KIEM_6M if goal.horizon_months >= 6 else ProductId.TIET_KIEM_NGAN
    )
    savings_weights = {savings_product: 1.0}

    # First solve optimized plan to anchor monthly contribution for apples-to-apples FV uplift
    opt_cmp = _simulate_strategy(
        policy, solver, goal, budget, opt_weights, payload.include_glide_path, "optimized", "Tối ưu lãi suất kiểm chứng LP"
    )
    anchor_monthly = opt_cmp.monthly_planned_vnd
    cash_cmp = _simulate_strategy(
        policy, solver, goal, budget, {}, False, "cash_only", "Giữ tiền mặt (0%)", fixed_monthly_vnd=anchor_monthly
    )
    sav_cmp = _simulate_strategy(
        policy, solver, goal, budget, savings_weights, False, "savings_only", "100% Tiền gửi tiết kiệm", fixed_monthly_vnd=anchor_monthly
    )
    static_cmp = _simulate_strategy(
        policy, solver, goal, budget, static_weights, payload.include_glide_path, "static_policy", "Bảng tỷ trọng tĩnh (Baseline)", fixed_monthly_vnd=anchor_monthly
    )
    # Also compute cash_req for true monthly contribution savings vs zero-interest cash
    gap_cash = max(0, goal.target_amount_vnd - goal.existing_savings_vnd)
    raw_cash_req = (gap_cash + goal.horizon_months - 1) // goal.horizon_months
    cash_unit = solver._rounding_unit(raw_cash_req)
    cash_req = ((raw_cash_req + cash_unit - 1) // cash_unit) * cash_unit if raw_cash_req else 0

    # Build item breakdown from actual planned monthly amount
    split = solver._split(opt_cmp.monthly_planned_vnd, opt_weights) if opt_cmp.monthly_planned_vnd else {}
    alloc_items = []
    for p, weight in sorted(opt_weights.items(), key=lambda kv: (-kv[1], kv[0].value)):
        prod = policy.products[p]
        alloc_items.append(
            OptimizedAllocationItem(
                product_id=p,
                name=prod.name,
                weight=round(weight, 4),
                monthly_vnd=split.get(p, 0),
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
    cap_denom = min(budget, opt_req)
    utilization = (
        round(opt_cmp.monthly_planned_vnd / cap_denom, 4) if cap_denom > 0 else 1.0
    )
    cash_needed_months = (
        (
            max(0, goal.target_amount_vnd - goal.existing_savings_vnd)
            + opt_cmp.monthly_planned_vnd
            - 1
        )
        // opt_cmp.monthly_planned_vnd
        if opt_cmp.monthly_planned_vnd > 0
        else goal.horizon_months
    )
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
        optimized_allocations=alloc_items,
        strategies=[cash_cmp, sav_cmp, static_cmp, opt_cmp],
        metrics=metrics,
        certificate=cert,
    )
