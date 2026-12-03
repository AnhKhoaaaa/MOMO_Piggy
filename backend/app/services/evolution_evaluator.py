"""Deterministic scenario compilation, schedule adaptation, and matrix evaluation for Idea #15."""

import hashlib
import json
from decimal import ROUND_FLOOR, Decimal, localcontext
from typing import Literal

from app.schemas.evolution import (
    CandidateSchedule,
    CompiledMonthlyDelta,
    EvidenceStatus,
    EvolutionRecalculateResult,
    GateViolation,
    GoalOutcome,
    MagnitudeBand,
    MonthlyContributionAllocation,
    MonthlyContributionEntry,
    MonthlySchedulePoint,
    MonthlyTracePoint,
    OpportunityResult,
    PhasedSchedulePhase,
    PhasedScheduleSummary,
    PlanComparisonDeltas,
    PlanEvaluation,
    PlanPatch,
    PlanningSnapshot,
    ScenarioComparisonItem,
    ScenarioEvaluation,
    ScenarioEventSpec,
    ScenarioSource,
    ScenarioSpec,
)
from app.schemas.planner import ProductId, SolverGoal
from app.services.errors import DomainValidationError
from app.services.policy_loader import PlannerPolicy
from app.services.portfolio_solver import EMERGENCY_GOAL_ID, PortfolioSolver
from app.services.yield_optimizer import OptimizePlanRequest, optimize_goal_plan

ZERO = Decimal(0)
ONE = Decimal(1)

ADVERSE_TYPES = {
    "UNEXPECTED_EXPENSE",
    "TEMP_INCOME_DROP",
    "ESSENTIAL_EXPENSE_RISE",
}
OPPORTUNITY_TYPES = {
    "ONE_OFF_BONUS",
    "SALARY_RAISE",
    "JOB_SWITCH_RAISE",
}


def _round_band_vnd(amount_vnd: int, step: int = 500_000, minimum: int = 500_000) -> int:
    if amount_vnd <= 0:
        return minimum
    return max(minimum, ((amount_vnd + step // 2) // step) * step)


def _ceil_unit(amount: int, unit: int) -> int:
    if amount <= 0:
        return 0
    return ((amount + unit - 1) // unit) * unit


def _floor_unit(amount: int, unit: int) -> int:
    if amount <= 0:
        return 0
    return (amount // unit) * unit


def _rounding_step(amount_vnd: int, policy: PlannerPolicy) -> int:
    return 50_000 if 0 < amount_vnd < 3_000_000 else policy.cashflow.rounding_unit_vnd


def map_event_magnitude_vnd(
    snapshot: PlanningSnapshot,
    event: ScenarioEventSpec,
) -> int:
    """Map Band enum deterministically to integer VND from PlanningSnapshot."""
    band_ratio = {
        "UNEXPECTED_EXPENSE": {"LOW": 0.25, "MEDIUM": 0.40, "HIGH": 0.70},
        "TEMP_INCOME_DROP": {"LOW": 0.15, "MEDIUM": 0.25, "HIGH": 0.40},
        "ESSENTIAL_EXPENSE_RISE": {"LOW": 0.10, "MEDIUM": 0.20, "HIGH": 0.30},
        "ONE_OFF_BONUS": {"LOW": 0.70, "MEDIUM": 1.00, "HIGH": 1.50},
        "SALARY_RAISE": {"LOW": 0.10, "MEDIUM": 0.15, "HIGH": 0.25},
        "JOB_SWITCH_RAISE": {"LOW": 0.15, "MEDIUM": 0.25, "HIGH": 0.35},
    }[event.event_type][event.magnitude_band]

    if event.event_type == "UNEXPECTED_EXPENSE":
        base = snapshot.expense_fixed_vnd if snapshot.expense_fixed_vnd > 0 else max(
            snapshot.income_stable_vnd // 2, 4_000_000
        )
        return _round_band_vnd(round(base * band_ratio), step=500_000, minimum=1_000_000)

    if event.event_type == "TEMP_INCOME_DROP":
        raw = _round_band_vnd(round(snapshot.income_stable_vnd * band_ratio), step=100_000, minimum=500_000)
        return min(snapshot.income_stable_vnd, raw)

    if event.event_type == "ESSENTIAL_EXPENSE_RISE":
        base = max(snapshot.expense_fixed_vnd, 3_000_000)
        return _round_band_vnd(round(base * band_ratio), step=100_000, minimum=500_000)

    if event.event_type == "ONE_OFF_BONUS":
        signal_map = {s.signal_id: s for s in snapshot.signals}
        bonus_signal = next(
            (
                signal_map[eid]
                for eid in event.evidence_ids
                if eid in signal_map and signal_map[eid].signal_type == "HISTORICAL_BONUS"
            ),
            None,
        )
        base_bonus = (
            bonus_signal.amount_band_vnd
            if bonus_signal is not None
            else _round_band_vnd(round(snapshot.income_stable_vnd * 0.20), step=500_000, minimum=1_500_000)
        )
        return _round_band_vnd(round(base_bonus * band_ratio), step=500_000, minimum=1_000_000)

    # SALARY_RAISE / JOB_SWITCH_RAISE
    return _round_band_vnd(round(snapshot.income_stable_vnd * band_ratio), step=100_000, minimum=500_000)


def compile_scenario(
    snapshot: PlanningSnapshot,
    *,
    scenario_id: str,
    category: Literal["BASE", "ADVERSE", "OPPORTUNITY"],
    source: ScenarioSource,
    title_vi: str,
    events: list[ScenarioEventSpec],
) -> ScenarioSpec:
    """Validate and compile ScenarioEventSpec list into canonical monthly deltas."""
    horizon = snapshot.horizon_months
    signal_map = {s.signal_id: s for s in snapshot.signals}

    if category == "BASE":
        if events:
            raise DomainValidationError("BASE scenario must not contain events")
        return ScenarioSpec(
            scenario_id=scenario_id,
            fingerprint="BASE",
            category="BASE",
            source=source,
            title_vi=title_vi,
            evidence_status="CONFIRMED",
            evidence_ids=[],
            events=[],
            monthly_deltas=[CompiledMonthlyDelta(month_index=m) for m in range(1, horizon + 1)],
        )

    if not events or len(events) > 2:
        raise DomainValidationError("Non-base scenario requires 1 or 2 events")

    seen_type_month: set[tuple[str, int]] = set()
    income_by_m = [0] * horizon
    essential_by_m = [0] * horizon
    unexpected_by_m = [0] * horizon
    all_evidence_ids: list[str] = []

    for event in events:
        if category == "ADVERSE" and event.event_type not in ADVERSE_TYPES:
            raise DomainValidationError(f"Adverse scenario cannot include {event.event_type}")
        if category == "OPPORTUNITY" and event.event_type not in OPPORTUNITY_TYPES:
            raise DomainValidationError(f"Opportunity scenario cannot include {event.event_type}")
        if event.start_month > horizon:
            raise DomainValidationError(
                f"Event start_month {event.start_month} exceeds simulation horizon {horizon}"
            )
        if event.event_type in ("UNEXPECTED_EXPENSE", "ONE_OFF_BONUS") and event.duration_months > 1:
            raise DomainValidationError(f"{event.event_type} must have duration_months == 1")
        key = (event.event_type, event.start_month)
        if key in seen_type_month:
            raise DomainValidationError("Duplicate event in scenario")
        seen_type_month.add(key)

        for eid in event.evidence_ids:
            if eid not in signal_map:
                raise DomainValidationError(f"Unknown evidence_id: {eid}")
            if eid not in all_evidence_ids:
                all_evidence_ids.append(eid)

        amount_vnd = map_event_magnitude_vnd(snapshot, event)
        if event.event_type in ("SALARY_RAISE", "JOB_SWITCH_RAISE") and event.duration_months == 1:
            # Recurring raises persist from start_month through the simulation horizon.
            end_month = horizon
        else:
            end_month = min(horizon, event.start_month + event.duration_months - 1)

        for m in range(event.start_month, end_month + 1):
            idx = m - 1
            if event.event_type == "UNEXPECTED_EXPENSE":
                unexpected_by_m[idx] += amount_vnd
            elif event.event_type == "TEMP_INCOME_DROP":
                income_by_m[idx] -= amount_vnd
                # Clamp cumulative negative income shock at -income_stable_vnd.
                if snapshot.income_stable_vnd + income_by_m[idx] < 0:
                    income_by_m[idx] = -snapshot.income_stable_vnd
            elif event.event_type == "ESSENTIAL_EXPENSE_RISE":
                essential_by_m[idx] += amount_vnd
            elif event.event_type in ("ONE_OFF_BONUS", "SALARY_RAISE", "JOB_SWITCH_RAISE"):
                income_by_m[idx] += amount_vnd

    # Reject contradictory same-month directions within the same scenario.
    deltas = [
        CompiledMonthlyDelta(
            month_index=m,
            income_delta_vnd=income_by_m[m - 1],
            essential_expense_delta_vnd=essential_by_m[m - 1],
            unexpected_expense_vnd=unexpected_by_m[m - 1],
        )
        for m in range(1, horizon + 1)
    ]

    fp_payload = {
        "category": category,
        "deltas": [
            (d.month_index, d.income_delta_vnd, d.essential_expense_delta_vnd, d.unexpected_expense_vnd)
            for d in deltas
            if d.income_delta_vnd or d.essential_expense_delta_vnd or d.unexpected_expense_vnd
        ],
    }
    fingerprint = hashlib.sha256(json.dumps(fp_payload, sort_keys=True).encode("utf-8")).hexdigest()[:16]

    evidence_status: EvidenceStatus = "CONFIRMED"
    confirmation_prompt: str | None = None
    if category == "OPPORTUNITY":
        # Historical one-off bonus only yields HYPOTHESIS for ONE_OFF_BONUS; recurring raises stay ASSUMED.
        bonus_refs = [
            eid for eid in all_evidence_ids if signal_map[eid].signal_type == "HISTORICAL_BONUS"
        ]
        has_one_off_bonus = any(ev.event_type == "ONE_OFF_BONUS" for ev in events)
        has_recurring_raise = any(ev.event_type in ("SALARY_RAISE", "JOB_SWITCH_RAISE") for ev in events)
        if bonus_refs and has_one_off_bonus and not has_recurring_raise:
            evidence_status = "HYPOTHESIS"
            amt = sum(d.income_delta_vnd for d in deltas)
            confirmation_prompt = (
                f"Piggy ghi nhận tín hiệu thưởng/thu nhập một lần trong lịch sử (ước tính {amt:,} đ). "
                "Khoản này có chắc chắn lặp lại hoặc có mức cụ thể để cập nhật vào kế hoạch không?"
            ).replace(",", ".")
        else:
            evidence_status = "ASSUMED"
            confirmation_prompt = (
                "Cơ hội tăng thu nhập đang gắn nhãn giả định minh họa. "
                "Nếu bạn đã có hợp đồng/mức thưởng xác nhận, hãy cập nhật nguồn thu nhập để tính lại."
            )

    return ScenarioSpec(
        scenario_id=scenario_id,
        fingerprint=fingerprint,
        category=category,
        source=source,
        title_vi=title_vi,
        evidence_status=evidence_status,
        evidence_ids=all_evidence_ids,
        confirmation_prompt_vi=confirmation_prompt,
        events=events,
        monthly_deltas=deltas,
        confirmed_amount_vnd=None,
    )


def build_baseline_schedule(
    snapshot: PlanningSnapshot,
    policy: PlannerPolicy,
) -> CandidateSchedule:
    """Convert snapshot P0 SimulationResult into a monthly CandidateSchedule."""
    horizon = snapshot.horizon_months
    sim = snapshot.baseline_simulation
    goal_alloc_map = {ga.goal_id: ga for ga in sim.goal_allocations}
    solver = PortfolioSolver(policy)

    monthly_entries: list[MonthlyContributionEntry] = []
    for m in range(1, horizon + 1):
        contrib_by_goal: dict[str, int] = {}
        rates_by_goal: dict[str, float] = {}
        allocs: list[MonthlyContributionAllocation] = []
        ef_res = 0
        for g in snapshot.goals:
            if m <= g.horizon_months:
                amt = snapshot.baseline_goal_contributions.get(g.goal_id, 0)
                if amt > 0:
                    contrib_by_goal[g.goal_id] = amt
                ga = goal_alloc_map.get(g.goal_id)
                if ga and ga.buckets:
                    rate_dec = solver._rate({b.product_id: b.monthly_vnd for b in ga.buckets})
                    rates_by_goal[g.goal_id] = float(rate_dec * 100)
                    for b in ga.buckets:
                        if b.monthly_vnd > 0:
                            allocs.append(
                                MonthlyContributionAllocation(
                                    goal_id=g.goal_id,
                                    product_id=b.product_id,
                                    amount_vnd=b.monthly_vnd,
                                )
                            )
        ef_amt = snapshot.baseline_goal_contributions.get(EMERGENCY_GOAL_ID, 0)
        if ef_amt > 0:
            ef_res = ef_amt
        total = sum(contrib_by_goal.values()) + ef_res
        monthly_entries.append(
            MonthlyContributionEntry(
                month_index=m,
                total_contribution_vnd=total,
                ef_reserve_vnd=ef_res,
                variable_spending_trim_vnd=0,
                goal_contributions=contrib_by_goal,
                goal_annual_rates_pct=rates_by_goal,
                allocations=allocs,
            )
        )

    return CandidateSchedule(
        schedule_id="P0_BASELINE",
        label_vi="Kế hoạch gốc P0",
        is_baseline=True,
        patch=None,
        horizon_months=horizon,
        adjusted_goals=list(snapshot.goals),
        approved_variable_trim_vnd=0,
        monthly_entries=monthly_entries,
        has_phased_schedule=False,
    )


def _compute_variable_trim_vnd(snapshot: PlanningSnapshot, band: MagnitudeBand, policy: PlannerPolicy) -> int:
    """Map variable spending trim band strictly within observed variable expenses/leaks."""
    max_leak_cut = sum(leak.suggested_cut_vnd for leak in snapshot.leaks)
    max_var_cap = min(
        snapshot.expense_var_avg_vnd,
        max(max_leak_cut, round(snapshot.expense_var_avg_vnd * 0.30)),
    )
    if max_var_cap <= 0:
        return 0
    mult = {"LOW": 0.4, "MEDIUM": 0.7, "HIGH": 1.0}[band]
    step = _rounding_step(max_var_cap, policy)
    trimmed = _floor_unit(round(max_var_cap * mult), step)
    if trimmed == 0 and max_var_cap >= 50_000:
        trimmed = 50_000
    return min(max_var_cap, trimmed)


def _patch_canonical_key(patch: PlanPatch) -> str:
    ops_dump = [op.model_dump(mode="json") for op in patch.ops]
    ops_dump.sort(key=lambda item: (item["op"], item.get("goal_id", "")))
    return hashlib.sha256(json.dumps(ops_dump, sort_keys=True).encode("utf-8")).hexdigest()[:12]


def build_candidate_schedule(
    snapshot: PlanningSnapshot,
    patch: PlanPatch,
    policy: PlannerPolicy,
) -> CandidateSchedule | None:
    """Adapt a validated PlanPatch (1-2 ops) into a concrete monthly CandidateSchedule."""
    horizon = snapshot.horizon_months
    solver = PortfolioSolver(policy)
    goal_map = {g.goal_id: g for g in snapshot.goals}
    locked_set = set(snapshot.locked_goal_ids)

    # Validate goal references up front.
    for op in patch.ops:
        gid = getattr(op, "goal_id", None)
        if gid is not None and gid not in goal_map:
            return None
        if op.op == "SHIFT_FLEXIBLE_GOAL" and op.goal_id in locked_set:
            return None

    approved_trim_vnd = 0
    adjusted_goals = [g.model_copy(deep=True) for g in snapshot.goals]
    phased_ops = []
    boost_ef_band: MagnitudeBand | None = None
    yield_opt_goal_ids: set[str] = set()

    for op in patch.ops:
        if op.op == "TRIM_VARIABLE_SPENDING":
            trim = _compute_variable_trim_vnd(snapshot, op.trim_band, policy)
            if trim <= 0:
                return None
            approved_trim_vnd = trim
        elif op.op == "SHIFT_FLEXIBLE_GOAL":
            adjusted_goals = [
                g.model_copy(update={"horizon_months": min(1200, g.horizon_months + op.extra_months)})
                if g.goal_id == op.goal_id
                else g
                for g in adjusted_goals
            ]
        elif op.op == "PHASED_CONTRIBUTION":
            phased_ops.append(op)
        elif op.op == "BOOST_EF_RESERVE":
            boost_ef_band = op.reserve_band
        elif op.op == "OPTIMIZE_YIELD_ALLOCATION":
            yield_opt_goal_ids.add(op.goal_id)

    # Run deterministic PortfolioSolver for base flat allocation under adjusted goals & trim.
    base_budget = snapshot.safe_surplus_vnd + approved_trim_vnd
    if snapshot.monthly_budget_override_vnd is not None:
        budget_override = min(base_budget, snapshot.monthly_budget_override_vnd + approved_trim_vnd)
    else:
        budget_override = None

    synthetic_cashflow = snapshot.baseline_simulation.cashflow_inputs
    # Reconstruct CashflowAnalyzeResponse minimally for PortfolioSolver.
    from app.schemas.planner import CashflowAnalyzeResponse, EmergencyFundStatus

    cf_req = CashflowAnalyzeResponse(
        session_id=snapshot.session_id,
        income_stable_vnd=snapshot.income_stable_vnd,
        expense_fixed_vnd=snapshot.expense_fixed_vnd,
        expense_var_avg_vnd=max(0, snapshot.expense_var_avg_vnd - approved_trim_vnd),
        safe_surplus_vnd=base_budget,
        volatility_flag=snapshot.volatility_flag,
        emergency_fund=EmergencyFundStatus(
            target_vnd=snapshot.ef_soft_target_vnd,
            current_vnd=snapshot.initial_ef_vnd,
            is_sufficient=snapshot.initial_ef_vnd >= snapshot.ef_soft_target_vnd,
        ),
        leaks=snapshot.leaks if approved_trim_vnd == 0 else [],
    )
    sim, contributions = solver.solve_with_details(
        cf_req,
        adjusted_goals,
        snapshot.risk_level,
        snapshot.skip_emergency_fund,
        budget_override,
    )

    # Optional yield optimization for >= 12m goals when EF is sufficient.
    yield_overrides: dict[str, tuple[int, dict[ProductId, int], float]] = {}
    for gid in yield_opt_goal_ids:
        goal = next((g for g in adjusted_goals if g.goal_id == gid), None)
        if goal is None or goal.horizon_months < 12 or snapshot.initial_ef_vnd < snapshot.ef_soft_target_vnd:
            return None
        try:
            opt_res = optimize_goal_plan(
                cf_req,
                OptimizePlanRequest(
                    goal=goal,
                    risk_level=snapshot.risk_level,
                    skip_emergency_fund=snapshot.skip_emergency_fund,
                    monthly_budget_override_vnd=sim.budget_vnd,
                ),
            )
            if opt_res.monthly_planned_vnd <= sim.budget_vnd and opt_res.optimized_allocations:
                buckets = {item.product_id: item.monthly_vnd for item in opt_res.optimized_allocations if item.monthly_vnd > 0}
                if sum(buckets.values()) == opt_res.monthly_planned_vnd:
                    rate_pct = opt_res.certificate.selected_annual_return_pct
                    yield_overrides[gid] = (opt_res.monthly_planned_vnd, buckets, rate_pct)
        except Exception:
            return None

    # Build monthly baseline matrix from flat solve (+ yield overrides).
    goal_alloc_map = {ga.goal_id: ga for ga in sim.goal_allocations}
    monthly_goal_amt: dict[int, dict[str, int]] = {m: {} for m in range(1, horizon + 1)}
    goal_weights_map: dict[str, dict[ProductId, float]] = {}
    goal_rate_pct: dict[str, float] = {}
    ef_locked = snapshot.initial_ef_vnd < snapshot.ef_soft_target_vnd
    base_risk = (
        min(snapshot.risk_level, policy.emergency_fund.insufficient_risk_cap)
        if ef_locked
        else snapshot.risk_level
    )

    for g in adjusted_goals:
        if g.goal_id in yield_overrides:
            amt, buckets, rate_pct = yield_overrides[g.goal_id]
            total_b = sum(buckets.values())
            goal_weights_map[g.goal_id] = {p: v / total_b for p, v in buckets.items()} if total_b else {ProductId.TIET_KIEM_NGAN: 1.0}
            goal_rate_pct[g.goal_id] = rate_pct
        else:
            amt = contributions.get(g.goal_id, 0)
            ga = goal_alloc_map.get(g.goal_id)
            if ga and ga.buckets:
                total_b = sum(b.monthly_vnd for b in ga.buckets)
                goal_weights_map[g.goal_id] = {b.product_id: b.monthly_vnd / total_b for b in ga.buckets}
                goal_rate_pct[g.goal_id] = float(solver._rate({b.product_id: b.monthly_vnd for b in ga.buckets}) * 100)
            else:
                w = solver._goal_weights(g, base_risk, ef_locked)
                goal_weights_map[g.goal_id] = w
                goal_rate_pct[g.goal_id] = float(solver._rate(w) * 100)

        for m in range(1, min(horizon, g.horizon_months) + 1):
            if amt > 0:
                monthly_goal_amt[m][g.goal_id] = amt

    monthly_ef_res: dict[int, int] = {
        m: contributions.get(EMERGENCY_GOAL_ID, 0) for m in range(1, horizon + 1)
    }

    # Apply BOOST_EF_RESERVE: temporarily shift un-locked goal surplus in months 1..min(3, H-1) if room exists.
    if boost_ef_band is not None and horizon >= 2:
        boost_ratio = {"LOW": 0.25, "MEDIUM": 0.50, "HIGH": 0.75}[boost_ef_band]
        shift_months = min(2, horizon - 1)
        flexible_goals = [g for g in adjusted_goals if g.goal_id not in locked_set and g.goal_id in monthly_goal_amt[1]]
        if not flexible_goals:
            # If user has only 1 goal and didn't explicitly forbid phasing, boost requires flexible goal.
            flexible_goals = []
        shifted_any = False
        for g in flexible_goals:
            orig = monthly_goal_amt[1].get(g.goal_id, 0)
            step = _rounding_step(orig, policy)
            early_amt = _floor_unit(round(orig * (1.0 - boost_ratio)), step)
            goal_end = min(horizon, g.horizon_months)
            rem_months = goal_end - shift_months
            if rem_months <= 0:
                continue
            catchup = orig + _ceil_unit(((orig - early_amt) * shift_months + rem_months - 1) // rem_months, step)
            for m in range(1, shift_months + 1):
                monthly_goal_amt[m][g.goal_id] = early_amt
                monthly_ef_res[m] += orig - early_amt
            for m in range(shift_months + 1, goal_end + 1):
                monthly_goal_amt[m][g.goal_id] = catchup
            shifted_any = True
        if not shifted_any and approved_trim_vnd == 0:
            return None

    # Apply PHASED_CONTRIBUTION operations.
    has_phased = bool(phased_ops)
    for op in phased_ops:
        g = next((item for item in adjusted_goals if item.goal_id == op.goal_id), None)
        if g is None:
            return None
        goal_end = min(horizon, g.horizon_months)
        if goal_end < 2 or op.early_months >= goal_end:
            return None
        orig = monthly_goal_amt[1].get(g.goal_id, 0)
        if orig <= 0:
            return None
        ratio = {"PAUSE": 0.0, "QUARTER": 0.25, "HALF": 0.50}[op.early_ratio_band]
        step = _rounding_step(orig, policy)
        early_amt = 0 if ratio == 0.0 else _floor_unit(round(orig * ratio), step)
        if early_amt == orig:
            return None
        rem_months = goal_end - op.early_months
        deficit = (orig - early_amt) * op.early_months
        extra_per_month = _ceil_unit((deficit + rem_months - 1) // rem_months, step)
        catchup_amt = orig + extra_per_month

        # When a goal matures beyond simulation horizon H, prevent tiny compounding lag
        # from failing base-case progress preservation if one rounding step fits.
        if g.horizon_months > horizon and goal_rate_pct.get(g.goal_id, 0.0) > 0:
            r_m = (Decimal(str(goal_rate_pct[g.goal_id])) / Decimal(100)) / Decimal(12)
            with localcontext() as ctx:
                ctx.prec = 64
                p0_bal = Decimal(g.existing_savings_vnd)
                ph_bal = Decimal(g.existing_savings_vnd)
                for mm in range(1, goal_end + 1):
                    p0_bal = p0_bal * (ONE + r_m) + Decimal(orig)
                    c_mm = early_amt if mm <= op.early_months else catchup_amt
                    ph_bal = ph_bal * (ONE + r_m) + Decimal(c_mm)
                target_cap = min(Decimal(g.target_amount_vnd), p0_bal)
                if ph_bal < target_cap:
                    catchup_amt += step

        for m in range(1, op.early_months + 1):
            monthly_goal_amt[m][g.goal_id] = early_amt
        for m in range(op.early_months + 1, goal_end + 1):
            monthly_goal_amt[m][g.goal_id] = catchup_amt

    # Validate monthly budgets, min order splits, and assemble entries.
    effective_budget_cap = sim.budget_vnd
    monthly_entries: list[MonthlyContributionEntry] = []
    for m in range(1, horizon + 1):
        contrib_by_goal: dict[str, int] = {}
        rates_by_goal: dict[str, float] = {}
        allocs: list[MonthlyContributionAllocation] = []

        for g in adjusted_goals:
            amt = monthly_goal_amt[m].get(g.goal_id, 0)
            if amt > 0:
                split = solver._split(amt, goal_weights_map[g.goal_id])
                if sum(split.values()) != amt:
                    return None
                contrib_by_goal[g.goal_id] = amt
                rates_by_goal[g.goal_id] = goal_rate_pct[g.goal_id]
                for pid, p_amt in sorted(split.items()):
                    if p_amt > 0:
                        if p_amt < policy.products[pid].min_order_vnd:
                            return None
                        allocs.append(
                            MonthlyContributionAllocation(
                                goal_id=g.goal_id,
                                product_id=pid,
                                amount_vnd=p_amt,
                            )
                        )
        ef_res = monthly_ef_res[m]
        total_out = sum(contrib_by_goal.values()) + ef_res
        if total_out > effective_budget_cap:
            return None
        monthly_entries.append(
            MonthlyContributionEntry(
                month_index=m,
                total_contribution_vnd=total_out,
                ef_reserve_vnd=ef_res,
                variable_spending_trim_vnd=approved_trim_vnd,
                goal_contributions=contrib_by_goal,
                goal_annual_rates_pct=rates_by_goal,
                allocations=allocs,
            )
        )

    schedule = CandidateSchedule(
        schedule_id=f"CAND_{patch.patch_id}",
        label_vi="Phương án điều chỉnh",
        is_baseline=False,
        patch=patch,
        horizon_months=horizon,
        adjusted_goals=adjusted_goals,
        approved_variable_trim_vnd=approved_trim_vnd,
        monthly_entries=monthly_entries,
        has_phased_schedule=has_phased,
    )
    changes_vi = describe_patch_changes_vi(snapshot, schedule)
    if changes_vi:
        schedule = schedule.model_copy(update={"label_vi": " ".join(changes_vi)})
    return schedule


def describe_patch_changes_vi(
    snapshot: PlanningSnapshot,
    schedule: CandidateSchedule | None,
) -> list[str]:
    """Build deterministic, jargon-free Vietnamese bullet points from structured PatchOps."""
    if schedule is None or schedule.patch is None:
        return []
    goal_map = {g.goal_id: g for g in snapshot.goals}
    lines: list[str] = []
    for op in schedule.patch.ops:
        if op.op == "PHASED_CONTRIBUTION":
            g = goal_map.get(op.goal_id)
            title = g.title if g else "mục tiêu"
            early_amt = schedule.monthly_entries[0].goal_contributions.get(op.goal_id, 0) if schedule.monthly_entries else 0
            catchup_idx = min(len(schedule.monthly_entries) - 1, op.early_months)
            catchup_amt = (
                schedule.monthly_entries[catchup_idx].goal_contributions.get(op.goal_id, 0)
                if schedule.monthly_entries
                else 0
            )
            lines.append(
                (
                    f"Trong {op.early_months} tháng đầu, tạm giảm mức góp «{title}» xuống {early_amt:,} đ/tháng để giữ đệm dự phòng; "
                    f"từ tháng {op.early_months + 1} trở đi tăng lên {catchup_amt:,} đ/tháng để vẫn đạt mục tiêu đúng hạn."
                ).replace(",", ".")
            )
        elif op.op == "TRIM_VARIABLE_SPENDING":
            lines.append(
                f"Tiết giảm khoảng {schedule.approved_variable_trim_vnd:,} đ/tháng chi tiêu linh hoạt để bổ sung vào quỹ dự phòng.".replace(",", ".")
            )
        elif op.op == "SHIFT_FLEXIBLE_GOAL":
            g = goal_map.get(op.goal_id)
            title = g.title if g else "mục tiêu linh hoạt"
            lines.append(f"Giãn kỳ hạn mục tiêu «{title}» thêm {op.extra_months} tháng để giảm áp lực góp mỗi tháng.")
        elif op.op == "BOOST_EF_RESERVE":
            lines.append("Tạm ưu tiên giữ tiền mặt trong quỹ dự phòng ở 2 tháng đầu, rồi góp bù lại cho mục tiêu linh hoạt.")
        elif op.op == "OPTIMIZE_YIELD_ALLOCATION":
            g = goal_map.get(op.goal_id)
            title = g.title if g else "mục tiêu"
            lines.append(f"Điều chỉnh tỷ trọng kênh tích lũy phù hợp cho mục tiêu «{title}» trong ngưỡng rủi ro đã chọn.")
    return lines


def evaluate_schedule_on_scenario(
    snapshot: PlanningSnapshot,
    schedule: CandidateSchedule,
    scenario: ScenarioSpec,
    policy: PlannerPolicy,
    *,
    baseline_locked_contributions: dict[str, int] | None = None,
) -> ScenarioEvaluation:
    """Pure-Python deterministic monthly trajectory evaluator with hard gates and soft metrics."""
    horizon = snapshot.horizon_months
    delta_map = {d.month_index: d for d in scenario.monthly_deltas}
    entry_map = {e.month_index: e for e in schedule.monthly_entries}
    locked_set = set(snapshot.locked_goal_ids)

    ef_balance = snapshot.initial_ef_vnd
    goal_balances: dict[str, Decimal] = {
        g.goal_id: Decimal(g.existing_savings_vnd) for g in snapshot.goals
    }
    goal_locked_totals: dict[str, int] = {g.goal_id: 0 for g in snapshot.goals}

    monthly_trace: list[MonthlyTracePoint] = []
    violations: list[GateViolation] = []
    worst_ef_shortfall = 0
    total_ef_shortfall = 0
    min_ef_balance = ef_balance
    first_affected_month: int | None = None

    with localcontext() as ctx:
        ctx.prec = 64
        for m in range(1, horizon + 1):
            delta = delta_map.get(m)
            income_delta = delta.income_delta_vnd if delta else 0
            essential_delta = delta.essential_expense_delta_vnd if delta else 0
            unexpected = delta.unexpected_expense_vnd if delta else 0

            entry = entry_map[m]
            income_m = max(0, snapshot.income_stable_vnd + income_delta)
            essential_m = max(0, snapshot.expense_fixed_vnd + essential_delta)
            variable_m = max(0, snapshot.expense_var_avg_vnd - entry.variable_spending_trim_vnd)

            goal_outflow = sum(entry.goal_contributions.values())
            starting_liquid = ef_balance

            # Hard gate: check invalid negative/excess allocation or sub-min-order.
            max_allowed = snapshot.safe_surplus_vnd + entry.variable_spending_trim_vnd
            if snapshot.monthly_budget_override_vnd is not None:
                max_allowed = min(
                    max_allowed,
                    snapshot.monthly_budget_override_vnd + entry.variable_spending_trim_vnd,
                )
            if goal_outflow < 0 or (goal_outflow + entry.ef_reserve_vnd) > max_allowed:
                violations.append(
                    GateViolation(
                        gate_code="INVALID_ALLOCATION",
                        first_month=m,
                        shortfall_vnd=max(0, goal_outflow + entry.ef_reserve_vnd - max_allowed),
                        actual_vnd=goal_outflow + entry.ef_reserve_vnd,
                        threshold_vnd=max_allowed,
                        message_vi=f"Tháng {m}: tổng mức góp vượt trần khả dụng.",
                    )
                )

            if ef_balance + income_m < essential_m:
                short = essential_m - (ef_balance + income_m)
                violations.append(
                    GateViolation(
                        gate_code="ESSENTIAL_OBLIGATION_MISSED",
                        first_month=m,
                        shortfall_vnd=short,
                        actual_vnd=ef_balance + income_m,
                        threshold_vnd=essential_m,
                        message_vi=f"Tháng {m}: không đủ trang trải chi thiết yếu ({short:,} đ thiếu).".replace(",", "."),
                    )
                )

            ef_end = ef_balance + income_m - essential_m - variable_m - unexpected - goal_outflow
            if ef_end < 0:
                violations.append(
                    GateViolation(
                        gate_code="LIQUIDITY_NEGATIVE",
                        first_month=m,
                        shortfall_vnd=abs(ef_end),
                        actual_vnd=ef_end,
                        threshold_vnd=0,
                        message_vi=f"Tháng {m}: thanh khoản âm {abs(ef_end):,} đ.".replace(",", "."),
                    )
                )
            elif ef_end < snapshot.ef_hard_floor_vnd:
                short_floor = snapshot.ef_hard_floor_vnd - ef_end
                violations.append(
                    GateViolation(
                        gate_code="EF_HARD_FLOOR_BREACH",
                        first_month=m,
                        shortfall_vnd=short_floor,
                        actual_vnd=ef_end,
                        threshold_vnd=snapshot.ef_hard_floor_vnd,
                        message_vi=(
                            f"Tháng {m}: dự phòng còn {ef_end:,} đ, dưới sàn tối thiểu {snapshot.ef_hard_floor_vnd:,} đ."
                        ).replace(",", "."),
                    )
                )

            ef_shortfall = max(0, snapshot.ef_soft_target_vnd - max(0, ef_end))
            worst_ef_shortfall = max(worst_ef_shortfall, ef_shortfall)
            total_ef_shortfall += ef_shortfall
            min_ef_balance = min(min_ef_balance, ef_end)

            if first_affected_month is None and (
                ef_shortfall > 0 or ef_end < snapshot.ef_hard_floor_vnd or ef_end < 0
            ):
                first_affected_month = m

            for g in snapshot.goals:
                c_amt = entry.goal_contributions.get(g.goal_id, 0)
                if m <= g.horizon_months:
                    goal_locked_totals[g.goal_id] += c_amt
                annual_rate = Decimal(str(entry.goal_annual_rates_pct.get(g.goal_id, 0.0))) / Decimal(100)
                r_m = annual_rate / Decimal(12)
                if m <= max(g.horizon_months, horizon):
                    goal_balances[g.goal_id] = goal_balances[g.goal_id] * (ONE + r_m) + Decimal(c_amt)

            ef_balance = ef_end
            goal_total = sum(
                max(0, int(bal.to_integral_value(rounding=ROUND_FLOOR)))
                for bal in goal_balances.values()
            )
            monthly_trace.append(
                MonthlyTracePoint(
                    month_index=m,
                    starting_liquid_vnd=starting_liquid,
                    income_vnd=income_m,
                    essential_expense_vnd=essential_m,
                    variable_expense_vnd=variable_m,
                    unexpected_expense_vnd=unexpected,
                    planned_contribution_vnd=goal_outflow,
                    ef_balance_vnd=ef_end,
                    ef_shortfall_vnd=ef_shortfall,
                    liquid_cash_end_vnd=ef_end,
                    goal_total_balance_vnd=goal_total,
                )
            )

    # Check locked goal preservation.
    if baseline_locked_contributions is not None:
        adjusted_horizon_map = {g.goal_id: g.horizon_months for g in schedule.adjusted_goals}
        for g in snapshot.goals:
            if g.goal_id in locked_set:
                if adjusted_horizon_map.get(g.goal_id, g.horizon_months) != g.horizon_months:
                    violations.append(
                        GateViolation(
                            gate_code="LOCKED_GOAL_BREACHED",
                            first_month=1,
                            shortfall_vnd=1,
                            actual_vnd=adjusted_horizon_map.get(g.goal_id, g.horizon_months),
                            threshold_vnd=g.horizon_months,
                            message_vi=f"Mục tiêu khóa «{g.title}» bị thay đổi kỳ hạn.",
                        )
                    )
                expected_total = baseline_locked_contributions.get(g.goal_id, 0) * min(horizon, g.horizon_months)
                if goal_locked_totals[g.goal_id] < expected_total:
                    violations.append(
                        GateViolation(
                            gate_code="LOCKED_GOAL_BREACHED",
                            first_month=1,
                            shortfall_vnd=expected_total - goal_locked_totals[g.goal_id],
                            actual_vnd=goal_locked_totals[g.goal_id],
                            threshold_vnd=expected_total,
                            message_vi=f"Mục tiêu khóa «{g.title}» bị giảm tổng góp.",
                        )
                    )

    # Deduplicate violations keeping earliest month per gate_code.
    earliest_by_code: dict[str, GateViolation] = {}
    for v in violations:
        if v.gate_code not in earliest_by_code or v.first_month < earliest_by_code[v.gate_code].first_month:
            earliest_by_code[v.gate_code] = v
    dedup_violations = list(earliest_by_code.values())

    goal_outcomes: list[GoalOutcome] = []
    total_goal_shortfall = 0
    for g in snapshot.goals:
        eval_m = min(horizon, g.horizon_months)
        bal = goal_balances[g.goal_id]
        # Recompute exact value at eval_m if g.horizon_months < horizon.
        if g.horizon_months < horizon:
            with localcontext() as ctx:
                ctx.prec = 64
                b_tmp = Decimal(g.existing_savings_vnd)
                for mm in range(1, eval_m + 1):
                    ent = entry_map[mm]
                    c_amt = ent.goal_contributions.get(g.goal_id, 0)
                    r_m = (Decimal(str(ent.goal_annual_rates_pct.get(g.goal_id, 0.0))) / Decimal(100)) / Decimal(12)
                    b_tmp = b_tmp * (ONE + r_m) + Decimal(c_amt)
                bal = b_tmp
        proj_vnd = max(0, int(bal.to_integral_value(rounding=ROUND_FLOOR)))
        ratio = min(1.0, proj_vnd / g.target_amount_vnd) if g.target_amount_vnd > 0 else 1.0
        milestone_target = (
            g.target_amount_vnd
            if g.horizon_months <= horizon
            else min(
                g.target_amount_vnd,
                g.existing_savings_vnd + round((g.target_amount_vnd - g.existing_savings_vnd) * eval_m / g.horizon_months),
            )
        )
        shortfall_vnd = max(0, milestone_target - proj_vnd)
        total_goal_shortfall += shortfall_vnd
        goal_outcomes.append(
            GoalOutcome(
                goal_id=g.goal_id,
                title=g.title,
                original_target_vnd=g.target_amount_vnd,
                original_horizon_months=g.horizon_months,
                evaluated_month=eval_m,
                projected_balance_vnd=proj_vnd,
                completion_ratio=ratio,
                shortfall_vnd=shortfall_vnd,
            )
        )

    return ScenarioEvaluation(
        scenario_id=scenario.scenario_id,
        category=scenario.category,
        source=scenario.source,
        title_vi=scenario.title_vi,
        all_hard_gates_passed=not dedup_violations,
        gate_violations=dedup_violations,
        first_affected_month=first_affected_month,
        worst_ef_shortfall_vnd=worst_ef_shortfall,
        total_ef_shortfall_vnd=total_ef_shortfall,
        min_ef_balance_vnd=min_ef_balance,
        total_goal_shortfall_vnd=total_goal_shortfall,
        goal_outcomes=goal_outcomes,
        monthly_trace=monthly_trace,
    )


def evaluate_plan_matrix(
    snapshot: PlanningSnapshot,
    schedule: CandidateSchedule,
    base_scenario: ScenarioSpec,
    adverse_scenarios: list[ScenarioSpec],
    policy: PlannerPolicy,
    *,
    baseline_evaluation: PlanEvaluation | None = None,
) -> tuple[PlanEvaluation, int]:
    """Evaluate CandidateSchedule across Base + all locked Adverse scenarios."""
    sims = 0
    locked_ref = snapshot.baseline_goal_contributions if not schedule.is_baseline else None
    base_eval = evaluate_schedule_on_scenario(
        snapshot, schedule, base_scenario, policy, baseline_locked_contributions=locked_ref
    )
    sims += 1

    adverse_evals: list[ScenarioEvaluation] = []
    for adv in adverse_scenarios:
        adverse_evals.append(
            evaluate_schedule_on_scenario(
                snapshot, schedule, adv, policy, baseline_locked_contributions=locked_ref
            )
        )
        sims += 1

    preserves_base = True
    if baseline_evaluation is not None:
        base_p0_map = {o.goal_id: o for o in baseline_evaluation.base_evaluation.goal_outcomes}
        for outcome in base_eval.goal_outcomes:
            p0_out = base_p0_map.get(outcome.goal_id)
            if p0_out is not None and outcome.completion_ratio + 1e-9 < p0_out.completion_ratio:
                preserves_base = False
                break

    passed_all = base_eval.all_hard_gates_passed and all(e.all_hard_gates_passed for e in adverse_evals)
    is_eligible = passed_all and preserves_base

    if adverse_evals:
        worst_eval = max(
            adverse_evals,
            key=lambda e: (e.worst_ef_shortfall_vnd, e.total_ef_shortfall_vnd, e.total_goal_shortfall_vnd),
        )
        worst_ef = worst_eval.worst_ef_shortfall_vnd
        total_ef = sum(e.total_ef_shortfall_vnd for e in adverse_evals)
        worst_scenario_id = worst_eval.scenario_id
        first_affected = min(
            (e.first_affected_month for e in adverse_evals if e.first_affected_month is not None),
            default=None,
        )
        # Aggregate goal shortfalls ordered by goal priority (HIGH -> MEDIUM -> LOW).
        priority_rank = {"HIGH": 0, "MEDIUM": 1, "LOW": 2}
        ordered_goal_ids = [
            g.goal_id
            for g in sorted(snapshot.goals, key=lambda item: (priority_rank[item.priority], item.goal_id))
        ]
        shortfall_by_goal = []
        for gid in ordered_goal_ids:
            s_sum = sum(
                next((o.shortfall_vnd for o in e.goal_outcomes if o.goal_id == gid), 0)
                for e in adverse_evals
            )
            shortfall_by_goal.append(s_sum)
        total_adv_goal = sum(shortfall_by_goal)
    else:
        worst_ef = 0
        total_ef = 0
        worst_scenario_id = None
        first_affected = None
        shortfall_by_goal = [0] * len(snapshot.goals)
        total_adv_goal = 0

    # Schedule L1 change relative to baseline P0.
    p0_total_by_m = {
        m: sum(
            snapshot.baseline_goal_contributions.get(g.goal_id, 0)
            for g in snapshot.goals
            if m <= g.horizon_months
        )
        for m in range(1, snapshot.horizon_months + 1)
    }
    l1_change = sum(
        abs(sum(entry.goal_contributions.values()) - p0_total_by_m[entry.month_index])
        + entry.variable_spending_trim_vnd
        for entry in schedule.monthly_entries
    )

    return (
        PlanEvaluation(
            schedule_id=schedule.schedule_id,
            label_vi=schedule.label_vi,
            is_baseline=schedule.is_baseline,
            patch=schedule.patch,
            passed_all_hard_gates=passed_all,
            preserves_base_goals=preserves_base,
            is_eligible=is_eligible,
            worst_adverse_ef_shortfall_vnd=worst_ef,
            total_adverse_ef_shortfall_vnd=total_ef,
            adverse_goal_shortfall_by_priority=shortfall_by_goal,
            total_adverse_goal_shortfall_vnd=total_adv_goal,
            schedule_change_l1_vnd=l1_change,
            first_affected_month=first_affected,
            worst_adverse_scenario_id=worst_scenario_id,
            base_evaluation=base_eval,
            adverse_evaluations=adverse_evals,
        ),
        sims,
    )


def ranking_key(ev: PlanEvaluation) -> tuple:
    """Exact lexicographic ranking specified in Idea #15 Section 3.3."""
    return (
        ev.worst_adverse_ef_shortfall_vnd,
        ev.total_adverse_ef_shortfall_vnd,
        tuple(ev.adverse_goal_shortfall_by_priority),
        ev.schedule_change_l1_vnd,
        0 if ev.is_baseline else 1,
        ev.schedule_id,
    )


def strictly_better_than_baseline(cand: PlanEvaluation, p0: PlanEvaluation) -> bool:
    """Candidate replaces baseline only if it is eligible and genuinely improves safety or fixes a failure."""
    if not cand.is_eligible:
        return False
    if not p0.is_eligible:
        return True
    # When baseline already passes all safety rules with 0 EF shortfall everywhere,
    # avoid emitting cosmetic recommendations that alter budget for 0 đ gain.
    if p0.worst_adverse_ef_shortfall_vnd == 0 and p0.total_adverse_ef_shortfall_vnd == 0:
        return False
    cand_first_three = (
        cand.worst_adverse_ef_shortfall_vnd,
        cand.total_adverse_ef_shortfall_vnd,
        tuple(cand.adverse_goal_shortfall_by_priority),
    )
    p0_first_three = (
        p0.worst_adverse_ef_shortfall_vnd,
        p0.total_adverse_ef_shortfall_vnd,
        tuple(p0.adverse_goal_shortfall_by_priority),
    )
    return cand_first_three < p0_first_three


def evaluate_opportunity(
    snapshot: PlanningSnapshot,
    schedule: CandidateSchedule,
    opp_scenario: ScenarioSpec,
    policy: PlannerPolicy,
) -> OpportunityResult:
    """Evaluate an opportunity scenario strictly separately after base/adverse selection."""
    eval_res = evaluate_schedule_on_scenario(snapshot, schedule, opp_scenario, policy)
    total_extra_inflow = sum(
        max(0, d.income_delta_vnd) for d in opp_scenario.monthly_deltas
    )
    start_m = min((ev.start_month for ev in opp_scenario.events), default=1)
    is_recurring_raise = any(
        ev.event_type in ("SALARY_RAISE", "JOB_SWITCH_RAISE") for ev in opp_scenario.events
    )
    event_amount_vnd = (
        opp_scenario.monthly_deltas[start_m - 1].income_delta_vnd
        if is_recurring_raise and 1 <= start_m <= len(opp_scenario.monthly_deltas)
        else total_extra_inflow
    )
    safe_step = _rounding_step(event_amount_vnd or total_extra_inflow, policy)
    extra_safe = _floor_unit(round((event_amount_vnd if is_recurring_raise else total_extra_inflow) * 0.70), safe_step)

    # Pick the primary goal that benefits most (or first goal) to compute clear months-saved impact.
    primary_goal = snapshot.goals[0]
    best_months_saved = 0
    best_orig_m = primary_goal.horizon_months
    best_acc_m = primary_goal.horizon_months

    for g in snapshot.goals:
        planned_monthly = schedule.monthly_entries[0].goal_contributions.get(g.goal_id, 0) if schedule.monthly_entries else 0
        if planned_monthly <= 0:
            continue
        r_pct = schedule.monthly_entries[0].goal_annual_rates_pct.get(g.goal_id, 0.0)
        r_m = (Decimal(str(r_pct)) / Decimal(100)) / Decimal(12)
        with localcontext() as ctx:
            ctx.prec = 64
            bal_base = Decimal(g.existing_savings_vnd)
            orig_reached = g.horizon_months
            for m in range(1, g.horizon_months + 1):
                entry_amt = (
                    schedule.monthly_entries[m - 1].goal_contributions.get(g.goal_id, 0)
                    if m <= len(schedule.monthly_entries)
                    else planned_monthly
                )
                bal_base = bal_base * (ONE + r_m) + Decimal(entry_amt)
                if bal_base >= Decimal(g.target_amount_vnd):
                    orig_reached = m
                    break

            bal_opp = Decimal(g.existing_savings_vnd)
            acc_reached = g.horizon_months
            for m in range(1, g.horizon_months + 1):
                entry_amt = (
                    schedule.monthly_entries[m - 1].goal_contributions.get(g.goal_id, 0)
                    if m <= len(schedule.monthly_entries)
                    else planned_monthly
                )
                extra_m = (
                    extra_safe
                    if (is_recurring_raise and m >= start_m)
                    else (extra_safe if m == start_m else 0)
                )
                bal_opp = bal_opp * (ONE + r_m) + Decimal(entry_amt + extra_m)
                if bal_opp >= Decimal(g.target_amount_vnd):
                    acc_reached = m
                    break
            saved = max(0, orig_reached - acc_reached)
            if saved > best_months_saved or (g.goal_id == primary_goal.goal_id and best_months_saved == 0):
                primary_goal = g
                best_months_saved = saved
                best_orig_m = orig_reached
                best_acc_m = acc_reached

    months_saved = best_months_saved
    if is_recurring_raise:
        actionable_summary_vi = (
            f"Nếu thu nhập tăng thêm {event_amount_vnd:,} đ/tháng từ tháng {start_m}, "
            f"bạn có thể góp thêm {extra_safe:,} đ mỗi tháng mà vẫn giữ an toàn dự phòng"
            + (
                f" — giúp mục tiêu «{primary_goal.title}» về đích sớm hơn {months_saved} tháng (tháng {best_acc_m} thay vì tháng {best_orig_m})."
                if months_saved > 0
                else f" để tăng tốc quỹ mục tiêu «{primary_goal.title}»."
            )
        ).replace(",", ".")
    else:
        actionable_summary_vi = (
            f"Nếu có khoản thưởng khoảng {event_amount_vnd:,} đ vào tháng {start_m}, "
            f"bạn có thể trích thêm {extra_safe:,} đ góp vào «{primary_goal.title}»"
            + (
                f" để hoàn thành sớm hơn {months_saved} tháng (tháng {best_acc_m} thay vì tháng {best_orig_m})."
                if months_saved > 0
                else " mà vẫn giữ nguyên lớp đệm dự phòng."
            )
        ).replace(",", ".")

    condition_vi = (
        f"Khoản này chưa được cộng vào kế hoạch chính để tránh hụt tiền nếu không về đúng hẹn (từ tháng {start_m})."
    )
    return OpportunityResult(
        scenario_id=opp_scenario.scenario_id,
        title_vi=opp_scenario.title_vi,
        source=opp_scenario.source,
        evidence_status=opp_scenario.evidence_status,
        evidence_ids=opp_scenario.evidence_ids,
        condition_vi=condition_vi,
        confirmation_prompt_vi=opp_scenario.confirmation_prompt_vi,
        extra_safe_contribution_vnd=extra_safe,
        months_saved=months_saved,
        target_goal_title=primary_goal.title,
        event_amount_vnd=event_amount_vnd,
        event_start_month=start_m,
        original_completion_month=best_orig_m,
        accelerated_completion_month=best_acc_m,
        actionable_summary_vi=actionable_summary_vi,
        evaluation=eval_res,
    )


def build_phased_summary(schedule: CandidateSchedule | None) -> PhasedScheduleSummary | None:
    if schedule is None or not schedule.has_phased_schedule or len(schedule.monthly_entries) < 2:
        return None
    totals = [sum(e.goal_contributions.values()) for e in schedule.monthly_entries]
    first_val = totals[0]
    split_idx = 0
    for idx, val in enumerate(totals):
        if val != first_val:
            split_idx = idx
            break
    if split_idx == 0:
        return None
    second_val = totals[split_idx]
    return PhasedScheduleSummary(
        phase_one_months=split_idx,
        phase_one_monthly_vnd=first_val,
        phase_two_monthly_vnd=second_val,
        description_vi=(
            f"Tháng 1–{split_idx}: góp {first_val:,} đ/tháng để giữ đệm dự phòng; "
            f"từ tháng {split_idx + 1} trở đi: góp {second_val:,} đ/tháng."
        ).replace(",", "."),
    )


def build_comparison_deltas(
    baseline: PlanEvaluation,
    recommended: PlanEvaluation | None,
    baseline_schedule: CandidateSchedule,
    recommended_schedule: CandidateSchedule | None,
    horizon_months: int,
) -> PlanComparisonDeltas:
    target = recommended or baseline
    p0_first = baseline_schedule.monthly_entries[0].total_contribution_vnd if baseline_schedule.monthly_entries else 0
    rec_first = (
        recommended_schedule.monthly_entries[0].total_contribution_vnd
        if recommended_schedule and recommended_schedule.monthly_entries
        else p0_first
    )
    return PlanComparisonDeltas(
        worst_ef_shortfall_reduction_vnd=baseline.worst_adverse_ef_shortfall_vnd - target.worst_adverse_ef_shortfall_vnd,
        total_ef_shortfall_reduction_vnd=baseline.total_adverse_ef_shortfall_vnd - target.total_adverse_ef_shortfall_vnd,
        adverse_goal_shortfall_reduction_vnd=baseline.total_adverse_goal_shortfall_vnd - target.total_adverse_goal_shortfall_vnd,
        first_month_contribution_delta_vnd=rec_first - p0_first,
        monthly_resolution_note_vi=(
            f"Mô phỏng theo kỳ tháng (1–{horizon_months} tháng) theo đúng quy ước của bộ giải Piggy."
        ),
    )


def _fmt_vnd(amount: int) -> str:
    return f"{amount:,}".replace(",", ".")


def evaluate_stress_schedule_on_scenario(
    snapshot: PlanningSnapshot,
    schedule: CandidateSchedule,
    scenario: ScenarioSpec,
    policy: PlannerPolicy,
) -> ScenarioEvaluation:
    """Two-step stress evaluator: keeps goal contributions active during shocks, never dumps unallocated surplus into EF, and marks FAIL strictly when EF < 0."""
    horizon = snapshot.horizon_months
    delta_map = {d.month_index: d for d in scenario.monthly_deltas}
    entry_map = {e.month_index: e for e in schedule.monthly_entries}

    ef_balance = snapshot.initial_ef_vnd
    goal_balances: dict[str, Decimal] = {
        g.goal_id: Decimal(g.existing_savings_vnd) for g in snapshot.goals
    }

    monthly_trace: list[MonthlyTracePoint] = []
    violations: list[GateViolation] = []
    worst_ef_shortfall = 0
    total_ef_shortfall = 0
    min_ef_balance = ef_balance
    first_fail_month: int | None = None

    with localcontext() as ctx:
        ctx.prec = 64
        for m in range(1, horizon + 1):
            delta = delta_map.get(m)
            income_delta = delta.income_delta_vnd if delta else 0
            essential_delta = delta.essential_expense_delta_vnd if delta else 0
            unexpected = delta.unexpected_expense_vnd if delta else 0

            entry = entry_map[m]
            income_m = max(0, snapshot.income_stable_vnd + income_delta)
            essential_m = max(0, snapshot.expense_fixed_vnd + essential_delta)
            variable_m = max(0, snapshot.expense_var_avg_vnd - entry.variable_spending_trim_vnd)
            goal_outflow = sum(entry.goal_contributions.values())
            starting_liquid = ef_balance

            shock_cash_impact = (essential_m + variable_m + unexpected + goal_outflow) - income_m
            if shock_cash_impact > 0:
                ef_end = ef_balance - shock_cash_impact
            else:
                ef_end = ef_balance + min(entry.ef_reserve_vnd, -shock_cash_impact)

            if ef_end < 0:
                short = abs(ef_end)
                if first_fail_month is None:
                    first_fail_month = m
                    violations.append(
                        GateViolation(
                            gate_code="LIQUIDITY_NEGATIVE",
                            first_month=m,
                            shortfall_vnd=short,
                            actual_vnd=ef_end,
                            threshold_vnd=0,
                            message_vi=f"Tháng {m}: quỹ dự phòng âm {short:,} đ.".replace(",", "."),
                        )
                    )

            deficit = max(0, -ef_end)
            worst_ef_shortfall = max(worst_ef_shortfall, deficit)
            total_ef_shortfall += deficit
            min_ef_balance = min(min_ef_balance, ef_end)

            for g in snapshot.goals:
                c_amt = entry.goal_contributions.get(g.goal_id, 0)
                annual_rate = Decimal(str(entry.goal_annual_rates_pct.get(g.goal_id, 0.0))) / Decimal(100)
                r_m = annual_rate / Decimal(12)
                if m <= max(g.horizon_months, horizon):
                    goal_balances[g.goal_id] = goal_balances[g.goal_id] * (ONE + r_m) + Decimal(c_amt)

            ef_balance = ef_end
            goal_total = sum(
                max(0, int(bal.to_integral_value(rounding=ROUND_FLOOR)))
                for bal in goal_balances.values()
            )
            monthly_trace.append(
                MonthlyTracePoint(
                    month_index=m,
                    starting_liquid_vnd=starting_liquid,
                    income_vnd=income_m,
                    essential_expense_vnd=essential_m,
                    variable_expense_vnd=variable_m,
                    unexpected_expense_vnd=unexpected,
                    planned_contribution_vnd=goal_outflow,
                    ef_balance_vnd=ef_end,
                    ef_shortfall_vnd=deficit,
                    liquid_cash_end_vnd=ef_end,
                    goal_total_balance_vnd=goal_total,
                )
            )

    goal_outcomes: list[GoalOutcome] = []
    total_goal_shortfall = 0
    for g in snapshot.goals:
        eval_m = min(horizon, g.horizon_months)
        bal = goal_balances[g.goal_id]
        if g.horizon_months < horizon:
            with localcontext() as ctx:
                ctx.prec = 64
                b_tmp = Decimal(g.existing_savings_vnd)
                for mm in range(1, eval_m + 1):
                    ent = entry_map[mm]
                    c_amt = ent.goal_contributions.get(g.goal_id, 0)
                    r_m = (Decimal(str(ent.goal_annual_rates_pct.get(g.goal_id, 0.0))) / Decimal(100)) / Decimal(12)
                    b_tmp = b_tmp * (ONE + r_m) + Decimal(c_amt)
                bal = b_tmp
        proj_vnd = max(0, int(bal.to_integral_value(rounding=ROUND_FLOOR)))
        ratio = min(1.0, proj_vnd / g.target_amount_vnd) if g.target_amount_vnd > 0 else 1.0
        milestone_target = (
            g.target_amount_vnd
            if g.horizon_months <= horizon
            else min(
                g.target_amount_vnd,
                g.existing_savings_vnd + round((g.target_amount_vnd - g.existing_savings_vnd) * eval_m / g.horizon_months),
            )
        )
        shortfall_vnd = max(0, milestone_target - proj_vnd)
        total_goal_shortfall += shortfall_vnd
        goal_outcomes.append(
            GoalOutcome(
                goal_id=g.goal_id,
                title=g.title,
                original_target_vnd=g.target_amount_vnd,
                original_horizon_months=g.horizon_months,
                evaluated_month=eval_m,
                projected_balance_vnd=proj_vnd,
                completion_ratio=ratio,
                shortfall_vnd=shortfall_vnd,
            )
        )

    return ScenarioEvaluation(
        scenario_id=scenario.scenario_id,
        category=scenario.category,
        source=scenario.source,
        title_vi=scenario.title_vi,
        all_hard_gates_passed=not violations,
        gate_violations=violations,
        first_affected_month=first_fail_month,
        worst_ef_shortfall_vnd=worst_ef_shortfall,
        total_ef_shortfall_vnd=total_ef_shortfall,
        min_ef_balance_vnd=min_ef_balance,
        total_goal_shortfall_vnd=total_goal_shortfall,
        goal_outcomes=goal_outcomes,
        monthly_trace=monthly_trace,
    )


def _split_goal_budget(
    total_goal_vnd: int,
    target_ratios: dict[str, int],
    active_goal_ids: list[str],
    step: int,
    solver: PortfolioSolver,
    goal_weights_map: dict[str, dict[ProductId, float]],
    policy: PlannerPolicy,
) -> dict[str, int]:
    """Distribute monthly goal contribution across active goals respecting min_order splits."""
    if total_goal_vnd <= 0 or not active_goal_ids:
        return {}
    weight_sum = sum(max(1, target_ratios.get(gid, 1)) for gid in active_goal_ids)
    out: dict[str, int] = {}
    remaining = total_goal_vnd
    for idx, gid in enumerate(active_goal_ids):
        if idx == len(active_goal_ids) - 1:
            raw = remaining
        else:
            raw = _floor_unit(
                round(total_goal_vnd * max(1, target_ratios.get(gid, 1)) / max(1, weight_sum)),
                step,
            )
            raw = min(raw, remaining)
        if raw > 0:
            split = solver._split(raw, goal_weights_map[gid])
            min_ok = all(
                p_amt >= policy.products[pid].min_order_vnd
                for pid, p_amt in split.items()
                if p_amt > 0
            )
            if sum(split.values()) == raw and min_ok:
                out[gid] = raw
                remaining -= raw
    return out


def _build_p1_candidate_schedule(
    snapshot: PlanningSnapshot,
    p0_schedule: CandidateSchedule,
    *,
    target_ef_build_vnd: int,
    build_window: int,
    budget_cap: int,
    policy: PlannerPolicy,
    solver: PortfolioSolver,
    goal_weights_map: dict[str, dict[ProductId, float]],
    goal_rate_pct: dict[str, float],
) -> tuple[CandidateSchedule, list[SolverGoal], int, int, int]:
    """Construct a 2-phase schedule: Phase 1 fills target EF first then stops; Phase 2 catches up or extends horizon."""
    horizon = snapshot.horizon_months
    p0_goal_amt = {
        g.goal_id: snapshot.baseline_goal_contributions.get(g.goal_id, 0) for g in snapshot.goals
    }
    p0_goal_total = sum(p0_goal_amt.values())
    step = _rounding_step(max(budget_cap, p0_goal_total, 1), policy)

    ef_by_m: dict[int, int] = {m: 0 for m in range(1, horizon + 1)}
    goal_amt_by_m: dict[int, dict[str, int]] = {m: {} for m in range(1, horizon + 1)}

    # Phase 1: allocate to EF first across 1..build_window, remainder to goals (up to p0_goal_total).
    remaining_ef = max(0, target_ef_build_vnd)
    ef_build_months = 0
    actual_ef_built = 0
    for m in range(1, build_window + 1):
        ef_m = min(remaining_ef, budget_cap)
        ef_m = min(ef_m, budget_cap)
        if ef_m > 0:
            ef_by_m[m] = ef_m
            remaining_ef -= ef_m
            actual_ef_built += ef_m
            ef_build_months = m
        active_ids = [g.goal_id for g in snapshot.goals if m <= g.horizon_months and p0_goal_amt[g.goal_id] > 0]
        avail_goal = max(0, min(p0_goal_total, budget_cap - ef_m))
        goal_amt_by_m[m] = _split_goal_budget(
            avail_goal, p0_goal_amt, active_ids, step, solver, goal_weights_map, policy
        )

    # Calculate displaced goal contributions during Phase 1 (1..ef_build_months).
    displaced_by_goal: dict[str, int] = {g.goal_id: 0 for g in snapshot.goals}
    for m in range(1, max(1, ef_build_months) + 1):
        for g in snapshot.goals:
            if m <= g.horizon_months and p0_goal_amt[g.goal_id] > 0:
                shortfall_m = max(0, p0_goal_amt[g.goal_id] - goal_amt_by_m[m].get(g.goal_id, 0))
                displaced_by_goal[g.goal_id] += shortfall_m

    total_displaced = sum(displaced_by_goal.values())
    max_goal_h = max((g.horizon_months for g in snapshot.goals), default=horizon)
    rem_horizon_months = max(0, max_goal_h - ef_build_months)

    # Phase 2: ef_by_m[m] is strictly 0. Catch up within horizon if budget allows; else extend minimally.
    extra_per_month = 0
    horizon_delta_months = 0
    if total_displaced > 0:
        if rem_horizon_months > 0:
            needed_extra = _ceil_unit((total_displaced + rem_horizon_months - 1) // rem_horizon_months, step)
            if p0_goal_total + needed_extra <= budget_cap:
                extra_per_month = needed_extra
                horizon_delta_months = 0
            else:
                extra_per_month = max(0, _floor_unit(budget_cap - p0_goal_total, step))
                caught_up = extra_per_month * rem_horizon_months
                uncovered = max(0, total_displaced - caught_up)
                phase2_monthly = max(p0_goal_total, min(budget_cap, p0_goal_total + extra_per_month))
                horizon_delta_months = (
                    max(1, (uncovered + phase2_monthly - 1) // phase2_monthly)
                    if phase2_monthly > 0 and uncovered > 0
                    else (1 if uncovered > 0 else 0)
                )
        else:
            phase2_monthly = max(p0_goal_total, budget_cap)
            horizon_delta_months = max(1, (total_displaced + phase2_monthly - 1) // max(1, phase2_monthly))

    adjusted_goals = [
        g.model_copy(
            update={
                "horizon_months": min(1200, g.horizon_months + horizon_delta_months)
                if displaced_by_goal.get(g.goal_id, 0) > 0 and horizon_delta_months > 0
                else g.horizon_months
            }
        )
        for g in snapshot.goals
    ]

    phase2_goal_total = min(budget_cap, p0_goal_total + extra_per_month)
    # Weight ratios in Phase 2 give boost weight to goals with displaced amounts.
    phase2_ratios = {
        g.goal_id: p0_goal_amt.get(g.goal_id, 0) + (displaced_by_goal.get(g.goal_id, 0) // max(1, rem_horizon_months or 1))
        for g in adjusted_goals
    }
    for m in range(ef_build_months + 1, horizon + 1):
        ef_by_m[m] = 0
        active_ids = [g.goal_id for g in adjusted_goals if m <= g.horizon_months and p0_goal_amt.get(g.goal_id, 0) > 0]
        goal_amt_by_m[m] = _split_goal_budget(
            phase2_goal_total, phase2_ratios, active_ids, step, solver, goal_weights_map, policy
        )

    monthly_entries: list[MonthlyContributionEntry] = []
    for m in range(1, horizon + 1):
        contribs = goal_amt_by_m[m]
        ef_res = ef_by_m[m]
        rates_by_goal = {gid: goal_rate_pct.get(gid, 0.0) for gid in contribs}
        allocs: list[MonthlyContributionAllocation] = []
        for gid, amt in contribs.items():
            if amt > 0:
                split = solver._split(amt, goal_weights_map[gid])
                for pid, p_amt in sorted(split.items()):
                    if p_amt > 0:
                        allocs.append(
                            MonthlyContributionAllocation(
                                goal_id=gid, product_id=pid, amount_vnd=p_amt
                            )
                        )
        monthly_entries.append(
            MonthlyContributionEntry(
                month_index=m,
                total_contribution_vnd=sum(contribs.values()) + ef_res,
                ef_reserve_vnd=ef_res,
                variable_spending_trim_vnd=0,
                goal_contributions=contribs,
                goal_annual_rates_pct=rates_by_goal,
                allocations=allocs,
            )
        )

    schedule = CandidateSchedule(
        schedule_id="P1_PHASED_SAFE",
        label_vi="Phương án ưu tiên quỹ dự phòng theo giai đoạn",
        is_baseline=False,
        patch=None,
        horizon_months=horizon,
        adjusted_goals=adjusted_goals,
        approved_variable_trim_vnd=0,
        monthly_entries=monthly_entries,
        has_phased_schedule=ef_build_months > 0,
    )
    return schedule, adjusted_goals, ef_build_months, actual_ef_built, horizon_delta_months


def build_safe_phased_plan(
    snapshot: PlanningSnapshot,
    compiled_scenarios: list[tuple[ScenarioSpec, str]],
    policy: PlannerPolicy,
) -> EvolutionRecalculateResult:
    """Pure-Python Step 2 solver: prioritizes EF build just until worst selected scenario >= 0, then switches 100% to goals."""
    horizon = snapshot.horizon_months
    p0_schedule = build_baseline_schedule(snapshot, policy)
    base_zero_scenario = compile_scenario(
        snapshot,
        scenario_id="BASE_VIEW",
        category="BASE",
        source="BASE",
        title_vi="Kịch bản cơ sở",
        events=[],
    )

    p0_evals = [
        (sc, ev_summary, evaluate_stress_schedule_on_scenario(snapshot, p0_schedule, sc, policy))
        for sc, ev_summary in compiled_scenarios
    ]
    worst_sc, _, worst_p0_eval = min(p0_evals, key=lambda item: item[2].min_ef_balance_vnd)

    if worst_p0_eval.min_ef_balance_vnd >= 0:
        base_trace = evaluate_stress_schedule_on_scenario(snapshot, p0_schedule, base_zero_scenario, policy).monthly_trace
        p0_ef_m = p0_schedule.monthly_entries[0].ef_reserve_vnd if p0_schedule.monthly_entries else 0
        p0_goal_m = sum(p0_schedule.monthly_entries[0].goal_contributions.values()) if p0_schedule.monthly_entries else 0
        return EvolutionRecalculateResult(
            status="already_safe",
            snapshot_version=snapshot.snapshot_version,
            summary_vi="Kế hoạch hiện tại đã đủ an toàn trước toàn bộ các tình huống bạn chọn (quỹ dự phòng không bị âm ở tháng nào).",
            ef_needed_vnd=0,
            ef_target_after_build_vnd=snapshot.initial_ef_vnd,
            ef_build_months=0,
            horizon_delta_months=0,
            adjusted_goals=[g.model_copy(deep=True) for g in snapshot.goals],
            phase_summaries=[
                PhasedSchedulePhase(
                    phase_label_vi="Giữ nguyên lộ trình hiện tại",
                    start_month=1,
                    end_month=horizon,
                    ef_monthly_vnd=p0_ef_m,
                    goal_monthly_vnd=p0_goal_m,
                    total_monthly_vnd=p0_ef_m + p0_goal_m,
                    note_vi="Không cần tạm hoãn hay giảm góp mục tiêu vì lớp đệm đã đủ chống chịu.",
                )
            ],
            monthly_schedule=[
                MonthlySchedulePoint(
                    month_index=pt.month_index,
                    ef_contribution_vnd=p0_schedule.monthly_entries[pt.month_index - 1].ef_reserve_vnd,
                    goal_contribution_vnd=pt.planned_contribution_vnd,
                    total_contribution_vnd=pt.planned_contribution_vnd + p0_schedule.monthly_entries[pt.month_index - 1].ef_reserve_vnd,
                    ef_balance_base_vnd=max(0, pt.ef_balance_vnd),
                    goal_balance_base_vnd=pt.goal_total_balance_vnd,
                )
                for pt in base_trace
            ],
            scenario_comparisons=[
                ScenarioComparisonItem(
                    scenario_id=sc.scenario_id,
                    title_vi=sc.title_vi,
                    event_summary_vi=ev_summary,
                    baseline_min_ef_vnd=ev.min_ef_balance_vnd,
                    safe_min_ef_vnd=ev.min_ef_balance_vnd,
                    baseline_passed=ev.all_hard_gates_passed,
                    safe_passed=ev.all_hard_gates_passed,
                    baseline_trace=ev.monthly_trace,
                    safe_trace=ev.monthly_trace,
                )
                for sc, ev_summary, ev in p0_evals
            ],
        )

    # Extract goal product weights & rates for P1 splitting.
    solver = PortfolioSolver(policy)
    goal_alloc_map = {ga.goal_id: ga for ga in snapshot.baseline_simulation.goal_allocations}
    ef_locked = snapshot.initial_ef_vnd < snapshot.ef_soft_target_vnd
    base_risk = (
        min(snapshot.risk_level, policy.emergency_fund.insufficient_risk_cap)
        if ef_locked
        else snapshot.risk_level
    )
    goal_weights_map: dict[str, dict[ProductId, float]] = {}
    goal_rate_pct: dict[str, float] = {}
    for g in snapshot.goals:
        ga = goal_alloc_map.get(g.goal_id)
        if ga and ga.buckets:
            total_b = sum(b.monthly_vnd for b in ga.buckets)
            goal_weights_map[g.goal_id] = {b.product_id: b.monthly_vnd / total_b for b in ga.buckets}
            goal_rate_pct[g.goal_id] = float(solver._rate({b.product_id: b.monthly_vnd for b in ga.buckets}) * 100)
        else:
            w = solver._goal_weights(g, base_risk, ef_locked)
            goal_weights_map[g.goal_id] = w
            goal_rate_pct[g.goal_id] = float(solver._rate(w) * 100)

    p0_monthly_total = (
        p0_schedule.monthly_entries[0].ef_reserve_vnd + sum(p0_schedule.monthly_entries[0].goal_contributions.values())
        if p0_schedule.monthly_entries
        else 0
    )
    budget_cap = max(snapshot.baseline_simulation.budget_vnd, p0_monthly_total)
    if snapshot.monthly_budget_override_vnd is not None:
        budget_cap = max(p0_monthly_total, min(budget_cap, snapshot.monthly_budget_override_vnd))
    step = _rounding_step(max(budget_cap, 1), policy)

    first_fail_m = worst_p0_eval.first_affected_month or 1
    build_window = max(1, first_fail_m - 1) if first_fail_m > 1 else 1
    max_buildable = budget_cap * build_window
    raw_worst_deficit = abs(worst_p0_eval.min_ef_balance_vnd)
    start_ef_guess = _ceil_unit(raw_worst_deficit, step)

    # Scan upward from minimal EF needed to cover the worst deficit until ALL selected scenarios stay >= 0.
    best_tuple = None
    max_units = max(1, max_buildable // step)
    scan_targets: list[int] = []
    # Fine grid starting from start_ef_guess (and below in case removing p0_ef changes things, or up to max_buildable).
    start_unit = max(1, start_ef_guess // step) if budget_cap > 0 else 0
    for u in range(start_unit, max_units + 1):
        val = min(max_buildable, u * step)
        if not scan_targets or scan_targets[-1] != val:
            scan_targets.append(val)
    if max_buildable > 0 and (not scan_targets or scan_targets[-1] != max_buildable):
        scan_targets.append(max_buildable)

    fallback_best_min_ef = None
    for target_ef in scan_targets:
        cand_sched, cand_goals, ef_months, built_vnd, h_delta = _build_p1_candidate_schedule(
            snapshot,
            p0_schedule,
            target_ef_build_vnd=target_ef,
            build_window=build_window,
            budget_cap=budget_cap,
            policy=policy,
            solver=solver,
            goal_weights_map=goal_weights_map,
            goal_rate_pct=goal_rate_pct,
        )
        p1_evals = [
            evaluate_stress_schedule_on_scenario(snapshot, cand_sched, sc, policy)
            for sc, _ in compiled_scenarios
        ]
        min_ef_all = min(ev.min_ef_balance_vnd for ev in p1_evals)
        if min_ef_all >= 0:
            best_tuple = (cand_sched, cand_goals, ef_months, built_vnd, h_delta, p1_evals, False)
            break
        if fallback_best_min_ef is None or min_ef_all > fallback_best_min_ef[0]:
            fallback_best_min_ef = (min_ef_all, cand_sched, cand_goals, ef_months, built_vnd, h_delta, p1_evals)

    if best_tuple is None:
        if fallback_best_min_ef is not None:
            _, cand_sched, cand_goals, ef_months, built_vnd, h_delta, p1_evals = fallback_best_min_ef
            best_tuple = (cand_sched, cand_goals, ef_months, built_vnd, h_delta, p1_evals, True)
        else:
            cand_sched, cand_goals, ef_months, built_vnd, h_delta = _build_p1_candidate_schedule(
                snapshot,
                p0_schedule,
                target_ef_build_vnd=max_buildable,
                build_window=build_window,
                budget_cap=budget_cap,
                policy=policy,
                solver=solver,
                goal_weights_map=goal_weights_map,
                goal_rate_pct=goal_rate_pct,
            )
            p1_evals = [
                evaluate_stress_schedule_on_scenario(snapshot, cand_sched, sc, policy)
                for sc, _ in compiled_scenarios
            ]
            best_tuple = (cand_sched, cand_goals, ef_months, built_vnd, h_delta, p1_evals, min(e.min_ef_balance_vnd for e in p1_evals) < 0)

    cand_sched, cand_goals, ef_months, built_vnd, h_delta, p1_evals, is_partial = best_tuple
    base_trace = evaluate_stress_schedule_on_scenario(snapshot, cand_sched, base_zero_scenario, policy).monthly_trace

    phase_summaries: list[PhasedSchedulePhase] = []
    baseline_feasible = snapshot.baseline_simulation.feasibility.status == "FEASIBLE"
    if ef_months > 0:
        p1_ef_m = cand_sched.monthly_entries[0].ef_reserve_vnd
        p1_goal_m = sum(cand_sched.monthly_entries[0].goal_contributions.values())
        phase1_note = (
            f"Tập trung tối đa khoản dư trong {ef_months} tháng đầu vào quỹ dự phòng (thêm {_fmt_vnd(built_vnd)} đ) "
            "để giảm mức âm tiền mặt sâu nhất khi biến cố xảy ra."
            if is_partial
            else (
                f"Góp quỹ dự phòng trước trong {ef_months} tháng đầu để tích lũy thêm {_fmt_vnd(built_vnd)} đ, "
                "đưa tổng đệm lên mức đủ chống chịu biến cố đã chọn."
            )
        )
        phase_summaries.append(
            PhasedSchedulePhase(
                phase_label_vi="Giai đoạn 1: Ưu tiên dựng quỹ dự phòng",
                start_month=1,
                end_month=ef_months,
                ef_monthly_vnd=p1_ef_m,
                goal_monthly_vnd=p1_goal_m,
                total_monthly_vnd=p1_ef_m + p1_goal_m,
                note_vi=phase1_note,
            )
        )
    if ef_months < horizon:
        next_entry = cand_sched.monthly_entries[ef_months]
        p2_goal_m = sum(next_entry.goal_contributions.values())
        if h_delta > 0:
            phase2_tail = f"dồn toàn lực vào mục tiêu (dự kiến lùi thêm {h_delta} tháng để giữ an toàn tiền mặt)."
        elif not is_partial and baseline_feasible:
            phase2_tail = "chuyển toàn lực vào mục tiêu — giữ nguyên ngày về đích ban đầu nhờ phần dư hằng tháng."
        else:
            phase2_tail = f"chuyển sang góp {_fmt_vnd(p2_goal_m)} đ/tháng cho mục tiêu."
        phase_summaries.append(
            PhasedSchedulePhase(
                phase_label_vi="Giai đoạn 2: Dừng góp quỹ, tập trung mục tiêu",
                start_month=ef_months + 1,
                end_month=horizon,
                ef_monthly_vnd=0,
                goal_monthly_vnd=p2_goal_m,
                total_monthly_vnd=p2_goal_m,
                note_vi=f"Từ tháng {ef_months + 1} trở đi ngừng góp thêm quỹ dự phòng (0 đ) và {phase2_tail}",
            )
        )

    monthly_schedule = [
        MonthlySchedulePoint(
            month_index=pt.month_index,
            ef_contribution_vnd=cand_sched.monthly_entries[pt.month_index - 1].ef_reserve_vnd,
            goal_contribution_vnd=pt.planned_contribution_vnd,
            total_contribution_vnd=pt.planned_contribution_vnd + cand_sched.monthly_entries[pt.month_index - 1].ef_reserve_vnd,
            ef_balance_base_vnd=max(0, pt.ef_balance_vnd),
            goal_balance_base_vnd=pt.goal_total_balance_vnd,
        )
        for pt in base_trace
    ]

    comparisons = [
        ScenarioComparisonItem(
            scenario_id=sc.scenario_id,
            title_vi=sc.title_vi,
            event_summary_vi=ev_summary,
            baseline_min_ef_vnd=p0_ev.min_ef_balance_vnd,
            safe_min_ef_vnd=p1_ev.min_ef_balance_vnd,
            baseline_passed=p0_ev.all_hard_gates_passed,
            safe_passed=p1_ev.all_hard_gates_passed,
            baseline_trace=p0_ev.monthly_trace,
            safe_trace=p1_ev.monthly_trace,
        )
        for (sc, ev_summary, p0_ev), p1_ev in zip(p0_evals, p1_evals, strict=True)
    ]

    ef_after_build = snapshot.initial_ef_vnd + built_vnd
    if is_partial:
        worst_after = min(e.min_ef_balance_vnd for e in p1_evals)
        worst_before_abs = abs(worst_p0_eval.min_ef_balance_vnd)
        after_phrase = (
            f"âm {_fmt_vnd(abs(worst_after))} đ" if worst_after < 0 else f"còn {_fmt_vnd(worst_after)} đ"
        )
        summary_vi = (
            f"Đã tối đa hóa lớp đệm trong {ef_months} tháng đầu (thêm {_fmt_vnd(built_vnd)} đ) để giảm mức âm sâu nhất "
            f"từ âm {_fmt_vnd(worst_before_abs)} đ xuống {after_phrase}."
        )
        partial_note = (
            "Biến cố này xảy ra quá sớm hoặc quá lớn so với khoản dư hằng tháng — bạn nên kết hợp tạm dừng góp mục tiêu trong đúng tháng xảy ra sự cố để giữ an toàn tiền mặt."
        )
    else:
        horizon_txt = (
            "nhưng vẫn hoàn thành mục tiêu đúng hạn ban đầu nhờ phần dư hằng tháng."
            if (h_delta == 0 and baseline_feasible)
            else (
                "và giữ quỹ an toàn không bị âm."
                if h_delta == 0
                else f"và mục tiêu lùi thêm {h_delta} tháng."
            )
        )
        summary_vi = (
            f"Ưu tiên góp quỹ dự phòng thêm {_fmt_vnd(built_vnd)} đ trong {ef_months} tháng đầu "
            f"(sau đó dừng đóng quỹ), giúp mọi kịch bản đã chọn đều không bị âm tiền mặt, {horizon_txt}"
        )
        partial_note = None

    return EvolutionRecalculateResult(
        status="partial_coverage" if is_partial else "adjusted",
        snapshot_version=snapshot.snapshot_version,
        summary_vi=summary_vi,
        ef_needed_vnd=built_vnd,
        ef_target_after_build_vnd=ef_after_build,
        ef_build_months=ef_months,
        horizon_delta_months=h_delta,
        adjusted_goals=cand_goals,
        phase_summaries=phase_summaries,
        monthly_schedule=monthly_schedule,
        scenario_comparisons=comparisons,
        partial_coverage_note_vi=partial_note,
    )
