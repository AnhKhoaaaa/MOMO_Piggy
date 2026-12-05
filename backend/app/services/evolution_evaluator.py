"""Deterministic scenario compilation, schedule adaptation, and matrix evaluation for Idea #15."""

import hashlib
import json
from collections.abc import Callable
from dataclasses import dataclass
from decimal import ROUND_FLOOR, Decimal, localcontext
from time import perf_counter
from typing import Literal

from app.schemas.evolution import (
    AdaptivePolicy,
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
    prior = sim.saved_stress_plan
    goal_allocations = prior.baseline_goal_allocations if snapshot.saved_installments and prior else sim.goal_allocations
    goal_alloc_map = {ga.goal_id: ga for ga in goal_allocations}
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
        if m <= len(snapshot.saved_installments):
            saved = snapshot.saved_installments[m - 1]
            contrib_by_goal = {
                gid: sum(buckets.values()) for gid, buckets in saved.goal_transfers.items()
                if gid != EMERGENCY_GOAL_ID
            }
            allocs = [
                MonthlyContributionAllocation(goal_id=gid, product_id=product, amount_vnd=amount)
                for gid, buckets in saved.goal_transfers.items() if gid != EMERGENCY_GOAL_ID
                for product, amount in buckets.items() if amount
            ]
            ef_res = saved.ef_contribution_vnd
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

    # Yield optimization still observes the reserve floor for funds and goal horizon.
    ef_locked = snapshot.initial_ef_vnd < policy.emergency_fund.reserve_floor_for_funds(snapshot.ef_soft_target_vnd)
    yield_overrides: dict[str, tuple[int, dict[ProductId, int], float]] = {}
    for gid in yield_opt_goal_ids:
        goal = next((g for g in adjusted_goals if g.goal_id == gid), None)
        if goal is None or goal.horizon_months < 12 or ef_locked:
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
    *,
    baseline: ScenarioEvaluation,
) -> OpportunityResult:
    """Evaluate an opportunity scenario strictly separately after base/adverse selection."""
    eval_res = evaluate_stress_schedule_on_scenario(snapshot, schedule, opp_scenario, policy)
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
    affected = [pt for pt in eval_res.monthly_trace if pt.month_index >= start_m
                and (is_recurring_raise or pt.month_index == start_m)]
    spendable = min((pt.closing_available_cash_vnd or 0 for pt in affected), default=0)
    if any(pt.outstanding_expense_vnd for pt in affected):
        spendable = 0
    safe_step = _rounding_step(event_amount_vnd or total_extra_inflow, policy)
    suggested_extra = _floor_unit(min(spendable, round(event_amount_vnd * 0.70)), safe_step)
    primary_goal = snapshot.goals[0]
    best_months_saved = 0
    best_orig_m = best_acc_m = None
    extra_safe = 0

    for goal in snapshot.goals:
        horizon = min(goal.horizon_months, snapshot.horizon_months)
        if start_m > horizon:
            continue
        orig_reached = next((
            pt.month_index for pt in baseline.monthly_trace[:horizon]
            if pt.goal_balances_vnd[goal.goal_id] >= goal.target_amount_vnd
        ), None)
        rate = schedule.monthly_entries[0].goal_annual_rates_pct.get(goal.goal_id, 0)
        with localcontext() as ctx:
            ctx.prec = 64
            monthly_rate = Decimal(str(rate)) / Decimal(1200)
            balance = Decimal(goal.existing_savings_vnd)
            acc_reached = None
            first_extra = 0
            for pt in eval_res.monthly_trace[:horizon]:
                balance *= ONE + monthly_rate
                planned = pt.actual_goal_contributions.get(goal.goal_id, 0)
                room = max(0, goal.target_amount_vnd - int(balance))
                actual = min(planned, room)
                extra = min(suggested_extra, room - actual) if (
                    pt.month_index == start_m or (is_recurring_raise and pt.month_index > start_m)
                ) else 0
                if pt.month_index == start_m:
                    first_extra = extra
                balance += actual + extra
                if int(balance) >= goal.target_amount_vnd:
                    acc_reached = pt.month_index
                    break
        saved = max(0, orig_reached - acc_reached) if orig_reached is not None and acc_reached is not None else 0
        if (saved, first_extra) > (best_months_saved, extra_safe):
            primary_goal = goal
            best_months_saved = saved
            best_orig_m, best_acc_m = orig_reached, acc_reached
            extra_safe = first_extra

    months_saved = best_months_saved
    if extra_safe == 0:
        actionable_summary_vi = "Chưa có khoản dư từ cơ hội này để góp thêm trong mô phỏng."
    elif is_recurring_raise:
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


def _goal_milestone(snapshot: PlanningSnapshot, goal: SolverGoal) -> int:
    if goal.horizon_months <= snapshot.horizon_months:
        return goal.target_amount_vnd
    point = next((p for p in snapshot.baseline_simulation.projection_series
                  if p.month == snapshot.horizon_months), None)
    if point:
        goal_value = next((g.accumulated_vnd for g in point.goal_values if g.goal_id == goal.goal_id), None)
        if goal_value is not None:
            return min(goal.target_amount_vnd, goal_value)
    return min(
        goal.target_amount_vnd,
        goal.existing_savings_vnd + snapshot.baseline_goal_contributions.get(goal.goal_id, 0) * snapshot.horizon_months,
    )


def _fund_goal_transfers(
    desired: dict[str, int],
    cash: int,
    remaining_budget: int,
    ordered_ids: list[str],
    weights: dict[str, dict[ProductId, float]],
    solver: PortfolioSolver,
    *,
    full_transfer_ids: set[str],
    transfers: dict[str, dict[ProductId, int]],
) -> tuple[dict[str, int], int, int, str | None]:
    funded: dict[str, int] = {}
    for gid in ordered_ids:
        requested = desired.get(gid, 0)
        if not requested:
            continue
        cap = min(requested, cash, remaining_budget)
        if gid in full_transfer_ids and cap < requested:
            return funded, cash, remaining_budget, gid
        split = solver._split(cap, weights[gid])
        amount = sum(split.values())
        if gid in full_transfer_ids and amount < requested:
            return funded, cash, remaining_budget, gid
        if amount:
            funded[gid] = amount
            buckets = transfers.setdefault(gid, {})
            for product, value in split.items():
                buckets[product] = buckets.get(product, 0) + value
            cash -= amount
            remaining_budget -= amount
    return funded, cash, remaining_budget, None


def evaluate_stress_schedule_on_scenario(
    snapshot: PlanningSnapshot,
    schedule: CandidateSchedule,
    scenario: ScenarioSpec,
    policy: PlannerPolicy,
    *,
    adaptive_policy: AdaptivePolicy = "KEEP",
) -> ScenarioEvaluation:
    """Simulate independently using only the common schedule and the realized month."""
    horizon = snapshot.horizon_months
    delta_map = {d.month_index: d for d in scenario.monthly_deltas}
    entries = {entry.month_index: entry for entry in schedule.monthly_entries}
    goals = {goal.goal_id: goal for goal in snapshot.goals}
    priority = {"HIGH": 0, "MEDIUM": 1, "LOW": 2}
    locked = set(snapshot.locked_goal_ids)
    ranked = sorted(goals, key=lambda gid: (priority[goals[gid].priority], gid not in locked, gid))
    full_transfers = set(goals) if adaptive_policy == "KEEP" else locked
    flexible_ids = [gid for gid in ranked if gid not in locked]
    solver = PortfolioSolver(policy)
    weights: dict[str, dict[ProductId, float]] = {gid: {} for gid in goals}
    rates: dict[str, Decimal] = {}
    for entry in schedule.monthly_entries:
        for gid, rate in entry.goal_annual_rates_pct.items():
            rates.setdefault(gid, Decimal(str(rate)) / Decimal(1200))
        for allocation in entry.allocations:
            if allocation.goal_id in weights:
                group = weights[allocation.goal_id]
                group[allocation.product_id] = group.get(allocation.product_id, 0) + allocation.amount_vnd
    for gid, goal in goals.items():
        if not weights[gid]:
            weights[gid] = solver._goal_weights(
                goal, snapshot.baseline_simulation.effective_risk_level,
                snapshot.baseline_simulation.risk_cap_reason == "EMERGENCY_FUND_INSUFFICIENT",
            )

    budget_cap = min(snapshot.safe_surplus_vnd, snapshot.baseline_simulation.budget_vnd)
    if snapshot.monthly_budget_override_vnd is not None:
        budget_cap = min(budget_cap, snapshot.monthly_budget_override_vnd)
    cash = snapshot.initial_available_cash_vnd
    ef = snapshot.initial_ef_vnd
    outstanding = 0
    balances = {gid: Decimal(goal.existing_savings_vnd) for gid, goal in goals.items()}
    principal = {gid: goal.existing_savings_vnd for gid, goal in goals.items()}
    pending = {gid: 0 for gid in goals}
    trace: list[MonthlyTracePoint] = []
    violations: list[GateViolation] = []

    with localcontext() as ctx:
        ctx.prec = 64
        for month in range(1, horizon + 1):
            entry = entries[month]
            opening_cash, opening_ef = cash, ef
            delta = delta_map.get(month)
            income = max(0, snapshot.income_stable_vnd + (delta.income_delta_vnd if delta else 0))
            fixed = max(0, snapshot.expense_fixed_vnd + (delta.essential_expense_delta_vnd if delta else 0))
            variable = max(0, snapshot.expense_var_avg_vnd - entry.variable_spending_trim_vnd)
            shock = delta.unexpected_expense_vnd if delta else 0
            reserved = snapshot.initial_bill_reserve_vnd if month == 1 else 0
            if month == 1:
                # Settled calendar entries are already reflected in the opening wallet.
                income = max(0, income - snapshot.opening_received_income_vnd)
                fixed = max(snapshot.opening_bill_total_vnd + (delta.essential_expense_delta_vnd if delta else 0),
                            fixed - snapshot.opening_paid_bill_vnd)
            expenses = fixed + variable + shock
            prior_unpaid = outstanding
            # The opening reserve is committed to current bills, not discretionary cash.
            due = max(0, expenses - reserved) + prior_unpaid
            cash += income
            paid_from_cash = min(cash, due)
            cash -= paid_from_cash
            # This is hypothetical access to the liquid EF, never authorization to execute.
            withdrawal = min(ef, due - paid_from_cash)
            ef -= withdrawal
            outstanding = due - paid_from_cash - withdrawal
            unpaid_now = min(expenses - reserved, outstanding)
            paid = reserved + paid_from_cash + withdrawal
            if unpaid_now:
                violations.append(GateViolation(
                    gate_code="ESSENTIAL_OBLIGATION_MISSED", first_month=month,
                    shortfall_vnd=unpaid_now, actual_vnd=expenses - unpaid_now, threshold_vnd=expenses,
                    message_vi=f"Tháng {month}: còn thiếu {_fmt_vnd(unpaid_now)} đ để thanh toán.",
                ))

            interest = 0
            room: dict[str, int] = {}
            for gid, goal in goals.items():
                balance = int(balances[gid])
                if month <= goal.horizon_months:
                    balances[gid] *= ONE + rates.get(gid, ZERO)
                accrued = int(balances[gid])
                interest += accrued - balance
                # Projected interest is evidence for the forecast. Only funded
                # principal reduces the amount available to schedule and execute.
                room[gid] = max(0, goal.target_amount_vnd - principal[gid]) if month <= goal.horizon_months else 0

            planned = {gid: value for gid, value in entry.goal_contributions.items()
                       if gid in goals and value > 0 and month <= goals[gid].horizon_months}
            wanted = {gid: min(amount, room[gid]) for gid, amount in planned.items()}
            month_cap = budget_cap
            if month == 1 and snapshot.period_budget_vnd is not None:
                month_cap = min(month_cap, snapshot.period_budget_vnd)
            # Reserve keeps its place after active locks. Fund higher-priority goals first
            # even when a lower-priority goal is locked.
            reserve_index = max(
                (i + 1 for i, gid in enumerate(ranked) if gid in locked and wanted.get(gid, 0)),
                default=0,
            )
            transfers: dict[str, dict[ProductId, int]] = {}
            actual, cash, budget, blocked = _fund_goal_transfers(
                wanted, cash, month_cap, ranked[:reserve_index], weights, solver, full_transfer_ids=full_transfers,
                transfers=transfers,
            )
            ef_contribution = 0
            if blocked is None:
                ef_contribution = min(entry.ef_reserve_vnd, cash, budget)
                if ef_contribution < policy.products[ProductId.TUI_THAN_TAI].min_order_vnd:
                    ef_contribution = 0
                cash -= ef_contribution
                budget -= ef_contribution
                ef += ef_contribution
                if ef_contribution:
                    transfers[EMERGENCY_GOAL_ID] = {ProductId.TUI_THAN_TAI: ef_contribution}
                optional, cash, budget, blocked = _fund_goal_transfers(
                    wanted, cash, budget, ranked[reserve_index:], weights, solver, full_transfer_ids=full_transfers,
                    transfers=transfers,
                )
                actual.update(optional)

            recovered: dict[str, int] = {}
            if blocked is None and adaptive_policy in ("RECOVER", "RESERVE"):
                catch_up = {gid: min(pending[gid], max(0, room[gid] - actual.get(gid, 0))) for gid in flexible_ids}
                recovered, cash, budget, _ = _fund_goal_transfers(
                    catch_up, cash, budget, flexible_ids, weights, solver, full_transfer_ids=set(),
                    transfers=transfers,
                )
            missed: dict[str, int] = {}
            reasons: dict[str, str] = {}
            for gid in goals:
                current = actual.get(gid, 0)
                short = max(0, wanted.get(gid, 0) - current)
                if short:
                    missed[gid] = short
                    if gid in locked:
                        reasons[gid] = "LOCKED_COMMITMENT"
                    elif gid == blocked:
                        reasons[gid] = "UNFUNDED_ALL_OR_NOTHING"
                    else:
                        reasons[gid] = "INSUFFICIENT_CONTRIBUTION_CAPACITY"
                    if gid in locked:
                        violations.append(GateViolation(
                            gate_code="LOCKED_GOAL_BREACHED", first_month=month,
                            shortfall_vnd=short, actual_vnd=current, threshold_vnd=wanted[gid],
                            message_vi=f"Tháng {month}: thiếu khoản góp đã khóa cho «{goals[gid].title}».",
                        ))
                amount = current + recovered.get(gid, 0)
                if amount:
                    actual[gid] = amount
                balances[gid] += Decimal(amount)
                principal[gid] += amount
                pending[gid] = min(
                    max(0, goals[gid].target_amount_vnd - principal[gid]),
                    pending[gid] - recovered.get(gid, 0) + short,
                )
            if ef_contribution < entry.ef_reserve_vnd:
                reasons[EMERGENCY_GOAL_ID] = "INSUFFICIENT_RESERVE_CAPACITY"

            goal_balances = {gid: int(balance) for gid, balance in balances.items()}
            trace.append(MonthlyTracePoint(
                month_index=month, starting_liquid_vnd=opening_ef, liquid_cash_end_vnd=ef,
                income_vnd=income, essential_expense_vnd=fixed, variable_expense_vnd=variable,
                unexpected_expense_vnd=shock, planned_contribution_vnd=sum(planned.values()),
                ef_balance_vnd=ef, ef_shortfall_vnd=outstanding, goal_total_balance_vnd=sum(goal_balances.values()),
                opening_available_cash_vnd=opening_cash, closing_available_cash_vnd=cash,
                opening_bill_reserve_vnd=reserved, actual_contribution_vnd=sum(actual.values()),
                planned_goal_contributions=planned, actual_goal_contributions=actual, goal_balances_vnd=goal_balances,
                goal_transfers=transfers,
                missed_contributions_vnd=missed, pending_contributions_vnd={gid: v for gid, v in pending.items() if v},
                recovered_contributions_vnd=recovered, contribution_reasons=reasons,
                ef_contribution_vnd=ef_contribution, ef_withdrawal_vnd=withdrawal,
                unpaid_expense_vnd=unpaid_now, outstanding_expense_vnd=outstanding,
                external_expense_paid_vnd=paid, credited_interest_vnd=interest,
            ))

    outcomes = []
    original_goals = {goal.goal_id: goal for goal in snapshot.original_goals}
    for goal in snapshot.goals:
        month = min(horizon, goal.horizon_months)
        balance = trace[month - 1].goal_balances_vnd[goal.goal_id]
        target = _goal_milestone(snapshot, goal)
        outcomes.append(GoalOutcome(
            goal_id=goal.goal_id, title=goal.title, original_target_vnd=goal.target_amount_vnd,
            original_horizon_months=original_goals.get(goal.goal_id, goal).horizon_months, evaluated_month=month,
            projected_balance_vnd=balance, completion_ratio=min(1.0, balance / goal.target_amount_vnd),
            shortfall_vnd=max(0, target - balance), milestone_target_vnd=target,
            deadline_verified=goal.horizon_months <= horizon,
            principal_balance_vnd=principal[goal.goal_id],
            principal_shortfall_vnd=(
                max(0, goal.target_amount_vnd - principal[goal.goal_id]) if goal.horizon_months <= horizon else None
            ),
        ))
    min_ef = snapshot.initial_ef_vnd
    peak_ef = min_ef
    drawdown = 0
    for point in trace:
        min_ef = min(min_ef, point.ef_balance_vnd)
        peak_ef = max(peak_ef, point.ef_balance_vnd)
        drawdown = max(drawdown, peak_ef - point.ef_balance_vnd)
    worst_unpaid = max(pt.unpaid_expense_vnd for pt in trace)
    total_unpaid = sum(pt.unpaid_expense_vnd for pt in trace)
    shortfall = sum(outcome.shortfall_vnd for outcome in outcomes)
    return ScenarioEvaluation(
        scenario_id=scenario.scenario_id, category=scenario.category, source=scenario.source, title_vi=scenario.title_vi,
        all_hard_gates_passed=not violations, gate_violations=violations,
        first_affected_month=violations[0].first_month if violations else None,
        worst_ef_shortfall_vnd=worst_unpaid, total_ef_shortfall_vnd=total_unpaid,
        min_ef_balance_vnd=min_ef, total_goal_shortfall_vnd=shortfall, goal_outcomes=outcomes, monthly_trace=trace,
        outcome_status="CRITICAL" if violations else "DELAYED" if shortfall else "UNAFFECTED",
        worst_unpaid_expense_vnd=worst_unpaid, total_unpaid_expense_vnd=total_unpaid,
        ef_drawdown_vnd=drawdown,
        missed_total_vnd=sum(sum(pt.missed_contributions_vnd.values()) for pt in trace),
        recovered_total_vnd=sum(sum(pt.recovered_contributions_vnd.values()) for pt in trace),
    )


def assess_stress_outcome(result: ScenarioEvaluation, base: ScenarioEvaluation) -> ScenarioEvaluation:
    if not result.all_hard_gates_passed:
        return result
    base_outcomes = {goal.goal_id: goal for goal in base.goal_outcomes}
    delay = any(
        goal.shortfall_vnd > 0
        or min(goal.original_target_vnd, goal.projected_balance_vnd)
        < min(goal.original_target_vnd, base_outcomes[goal.goal_id].projected_balance_vnd)
        and not goal.deadline_verified
        for goal in result.goal_outcomes
    )
    if delay:
        return result.model_copy(update={"outcome_status": "DELAYED"})

    intervals = []
    for goal in result.goal_outcomes:
        missed_month = None
        for case_pt, base_pt in zip(result.monthly_trace, base.monthly_trace, strict=True):
            if case_pt.month_index > goal.evaluated_month:
                break
            actual = min(goal.milestone_target_vnd or goal.original_target_vnd,
                         case_pt.goal_balances_vnd[goal.goal_id])
            planned = min(goal.milestone_target_vnd or goal.original_target_vnd,
                          base_pt.goal_balances_vnd[goal.goal_id])
            if actual < planned:
                missed_month = missed_month or case_pt.month_index
            elif missed_month is not None:
                intervals.append(case_pt.month_index - missed_month)
                missed_month = None
    if intervals:
        return result.model_copy(update={"outcome_status": "RECOVERABLE", "recovery_months": max(intervals)})
    return result


@dataclass(frozen=True)
class _StressCandidate:
    schedule: CandidateSchedule
    adaptive_policy: AdaptivePolicy
    additional_reserve_vnd: int
    base: ScenarioEvaluation
    adverse: list[ScenarioEvaluation]
    eligible: bool
    rank: tuple


def _candidate_rank(
    snapshot: PlanningSnapshot,
    base: ScenarioEvaluation,
    adverse: list[ScenarioEvaluation],
    schedule: CandidateSchedule,
    p0: CandidateSchedule,
    adaptive_policy: AdaptivePolicy,
    additional_reserve_vnd: int,
) -> tuple:
    priority = {"HIGH": 0, "MEDIUM": 1, "LOW": 2}
    goal_ids = [g.goal_id for g in sorted(snapshot.goals, key=lambda g: (priority[g.priority], g.goal_id))]
    goal_gaps = [{g.goal_id: g.shortfall_vnd for g in result.goal_outcomes} for result in adverse]
    per_goal = tuple((max(m[gid] for m in goal_gaps), sum(m[gid] for m in goal_gaps)) for gid in goal_ids)
    severity = [max((v.shortfall_vnd for v in ev.gate_violations), default=0) for ev in adverse]
    counts = [len(ev.gate_violations) for ev in adverse]
    total_severity = sum(v.shortfall_vnd for ev in adverse for v in ev.gate_violations)
    recovery = [
        ev.recovery_months if ev.recovery_months is not None else
        0 if ev.outcome_status == "UNAFFECTED" else snapshot.horizon_months + 1
        for ev in adverse
    ]
    deviation = sum(
        abs(before.ef_reserve_vnd - after.ef_reserve_vnd)
        + sum(abs(before.goal_contributions.get(gid, 0) - after.goal_contributions.get(gid, 0)) for gid in goal_ids)
        for before, after in zip(p0.monthly_entries, schedule.monthly_entries, strict=True)
    ) + sum(
        abs(old.horizon_months - new.horizon_months)
        for old, new in zip(p0.adjusted_goals, schedule.adjusted_goals, strict=True)
    )
    return (
        max(ev.worst_unpaid_expense_vnd for ev in adverse),
        sum(ev.total_unpaid_expense_vnd for ev in adverse),
        max(severity), max(counts), total_severity, sum(counts), per_goal,
        max(recovery), sum(recovery),
        additional_reserve_vnd, deviation,
        ("KEEP", "ADAPT", "RECOVER", "RESERVE").index(adaptive_policy),
        schedule.schedule_id,
    )


def _build_p1_candidate_schedule(
    snapshot: PlanningSnapshot, p0: CandidateSchedule, *, target_ef_build_vnd: int,
    build_window: int, policy: PlannerPolicy,
) -> CandidateSchedule | None:
    """Build one common reserve schedule, preserving all deadlines and locked transfers."""
    locked = set(snapshot.locked_goal_ids)
    priority = {"HIGH": 0, "MEDIUM": 1, "LOW": 2}
    flexible = sorted(
        (goal for goal in snapshot.goals if goal.goal_id not in locked),
        key=lambda goal: (priority[goal.priority], goal.goal_id), reverse=True,
    )
    budget = min(snapshot.safe_surplus_vnd, snapshot.baseline_simulation.budget_vnd)
    if snapshot.monthly_budget_override_vnd is not None:
        budget = min(budget, snapshot.monthly_budget_override_vnd)
    reserve_left = target_ef_build_vnd
    displaced: dict[str, int] = {goal.goal_id: 0 for goal in flexible}
    out = []
    for entry in p0.monthly_entries:
        goal_amounts = dict(entry.goal_contributions)
        reserve = entry.ef_reserve_vnd
        if entry.month_index <= build_window:
            committed = reserve + sum(goal_amounts.get(gid, 0) for gid in locked)
            extra = min(reserve_left, max(0, budget - committed))
            if extra >= policy.products[ProductId.TUI_THAN_TAI].min_order_vnd:
                reserve += extra
                reserve_left -= extra
                reduction = max(0, sum(goal_amounts.values()) + reserve - budget)
                for goal in flexible:
                    take = min(reduction, goal_amounts.get(goal.goal_id, 0))
                    if take:
                        goal_amounts[goal.goal_id] -= take
                        displaced[goal.goal_id] += take
                        reduction -= take
        else:
            room = max(0, budget - reserve - sum(goal_amounts.values()))
            for goal in reversed(flexible):
                if entry.month_index > goal.horizon_months or not room:
                    continue
                add = min(room, displaced[goal.goal_id])
                if add:
                    goal_amounts[goal.goal_id] = goal_amounts.get(goal.goal_id, 0) + add
                    displaced[goal.goal_id] -= add
                    room -= add
        out.append(entry.model_copy(update={
            "goal_contributions": goal_amounts, "ef_reserve_vnd": reserve,
            "total_contribution_vnd": reserve + sum(goal_amounts.values()),
        }))
    if reserve_left == target_ef_build_vnd:
        return None
    built = target_ef_build_vnd - reserve_left
    return p0.model_copy(update={
        "schedule_id": f"C3_RESERVE_{built:016d}", "is_baseline": False,
        "label_vi": "Thử góp thêm quỹ dự phòng", "monthly_entries": out, "has_phased_schedule": True,
    })


def build_safe_phased_plan(
    snapshot: PlanningSnapshot,
    compiled_scenarios: list[tuple[ScenarioSpec, str]],
    policy: PlannerPolicy,
    *,
    max_candidates: int = 11,
    max_simulations: int = 55,
    deadline: float | None = None,
    clock: Callable[[], float] = perf_counter,
) -> EvolutionRecalculateResult:
    """Select one verified policy over BASE and a stable, independent scenario set."""
    scenarios = sorted(compiled_scenarios, key=lambda pair: (pair[0].fingerprint, pair[0].scenario_id))
    if not 1 <= len(scenarios) <= 6:
        raise DomainValidationError("Hãy chọn từ 1 đến 6 tình huống.")
    sims_per_candidate = 1 + len(scenarios)
    limit = min(11, max_candidates, min(55, max_simulations) // sims_per_candidate)
    if limit < 1:
        raise DomainValidationError("Giới hạn mô phỏng không đủ để kiểm tra kế hoạch nền và tất cả tình huống.")
    p0 = build_baseline_schedule(snapshot, policy)
    normal = compile_scenario(snapshot, scenario_id="BASE_VIEW", category="BASE", source="BASE",
                              title_vi="Kịch bản cơ sở", events=[])
    checked: list[_StressCandidate] = []
    limited = False

    def baseline_feasible(base: ScenarioEvaluation) -> bool:
        return (
            base.all_hard_gates_passed and base.total_goal_shortfall_vnd == 0
            and snapshot.baseline_simulation.feasibility.status == "FEASIBLE"
        )

    def evaluate(schedule: CandidateSchedule, mode: AdaptivePolicy, reserve: int = 0) -> _StressCandidate:
        base = evaluate_stress_schedule_on_scenario(snapshot, schedule, normal, policy, adaptive_policy=mode)
        adverse = [
            assess_stress_outcome(
                evaluate_stress_schedule_on_scenario(snapshot, schedule, sc, policy, adaptive_policy=mode), base,
            )
            for sc, _ in scenarios
        ]
        reference = checked[0].base if checked else base
        baseline_goals = {g.goal_id: g for g in reference.goal_outcomes}
        baseline_valid = baseline_feasible(reference)
        goal_ok = all(
            g.shortfall_vnd <= baseline_goals[g.goal_id].shortfall_vnd
            and (g.principal_shortfall_vnd or 0) <= (baseline_goals[g.goal_id].principal_shortfall_vnd or 0)
            for g in base.goal_outcomes
        )
        maintains_reserve = all(
            pt.ef_contribution_vnd >= min(p0_entry.ef_reserve_vnd, old_pt.ef_contribution_vnd)
            for p0_entry, old_pt, pt in zip(p0.monthly_entries, reference.monthly_trace, base.monthly_trace, strict=True)
        )
        funds_extra_reserve = reserve == 0 or all(
            pt.ef_contribution_vnd == entry.ef_reserve_vnd
            for pt, entry in zip(base.monthly_trace, schedule.monthly_entries, strict=True)
        )
        preserves_locks = all(
            violation.gate_code != "LOCKED_GOAL_BREACHED"
            for outcome in adverse for violation in outcome.gate_violations
        )
        eligible = (
            base.all_hard_gates_passed and goal_ok and maintains_reserve and funds_extra_reserve
            and preserves_locks and (baseline_valid or (
                mode != "KEEP" and base.total_goal_shortfall_vnd == 0
                and all(g.deadline_verified for g in base.goal_outcomes)
            ))
        )
        candidate = _StressCandidate(
            schedule, mode, reserve, base, adverse, eligible,
            _candidate_rank(snapshot, base, adverse, schedule, p0, mode, reserve),
        )
        checked.append(candidate)
        return candidate

    def can_evaluate() -> bool:
        nonlocal limited
        if len(checked) >= limit or (deadline is not None and clock() >= deadline):
            limited = True
            return False
        return True

    def best_verified() -> "_StressCandidate | None":
        return min((c for c in checked if c.eligible), key=lambda c: c.rank, default=None)

    keep = evaluate(p0, "KEEP")
    for mode in ("ADAPT", "RECOVER"):
        if can_evaluate():
            evaluate(p0, mode)

    preferred = best_verified()
    residual = [
        ev for ev in preferred.adverse if ev.outcome_status in ("CRITICAL", "DELAYED")
    ] if preferred else []
    if residual:
        # A reserve candidate is scheduled once for all scenarios, before the earliest
        # residual impact. There is no advance transfer on a scenario-specific path.
        impacts = [
            next((pt.month_index for pt in ev.monthly_trace if pt.missed_contributions_vnd or pt.unpaid_expense_vnd),
                 ev.first_affected_month or snapshot.horizon_months)
            for ev in residual
        ]
        window = min(impacts) - 1
        budget = min(snapshot.safe_surplus_vnd, snapshot.baseline_simulation.budget_vnd)
        step = _rounding_step(budget, policy)
        max_reserve = _floor_unit(budget * window, step)
        if max_reserve > 0:
            units = max_reserve // step
            gap = max(max(ev.worst_unpaid_expense_vnd, ev.total_goal_shortfall_vnd) for ev in residual)
            guess = min(max_reserve, max(step, _ceil_unit(gap, step)))
            amounts = sorted({step, guess, *(step * max(1, (units * i + 5) // 6) for i in range(1, 7))})
            tried: set[tuple] = set()
            for amount in amounts:
                schedule = _build_p1_candidate_schedule(
                    snapshot, p0, target_ef_build_vnd=amount, build_window=window, policy=policy,
                )
                if schedule is None:
                    continue
                signature = tuple((e.ef_reserve_vnd, tuple(sorted(e.goal_contributions.items())))
                                  for e in schedule.monthly_entries)
                if signature in tried:
                    continue
                if not can_evaluate():
                    break
                tried.add(signature)
                extra = sum(e.ef_reserve_vnd - b.ef_reserve_vnd
                            for e, b in zip(schedule.monthly_entries, p0.monthly_entries, strict=True))
                evaluate(schedule, "RESERVE", extra)

    recommendation = best_verified()
    # Additional EF must improve actual safety/progress ahead of reserve and schedule costs.
    if recommendation and preferred and recommendation.additional_reserve_vnd and recommendation.rank[:9] >= preferred.rank[:9]:
        recommendation = preferred
    # Keep the original plan's traces as evidence when no candidate qualifies.
    winner = recommendation or keep
    residual = [ev for ev in winner.adverse if ev.outcome_status in ("CRITICAL", "DELAYED")]
    partial = bool(residual or recommendation is None)
    status = "partial_coverage" if partial else "already_safe" if winner is keep else "adjusted"
    base_infeasible = not baseline_feasible(keep.base)
    risks = []
    if base_infeasible:
        risks.append("Kế hoạch gốc chưa đủ để đạt các cam kết trong điều kiện bình thường.")
    for ev in residual:
        if ev.worst_unpaid_expense_vnd:
            detail = f"chưa thanh toán tối đa {_fmt_vnd(ev.worst_unpaid_expense_vnd)} đ trong một tháng"
        elif ev.outcome_status == "CRITICAL":
            detail = "không giữ được khoản góp đã khóa"
        else:
            detail = f"thiếu {_fmt_vnd(ev.total_goal_shortfall_vnd)} đ tại mốc đánh giá mục tiêu"
        if ev.worst_unpaid_expense_vnd and any(v.gate_code == "LOCKED_GOAL_BREACHED" for v in ev.gate_violations):
            detail += " và thiếu khoản góp đã khóa"
        risks.append(f"{ev.title_vi}: {detail}.")
    for ev in winner.adverse:
        if ev.min_ef_balance_vnd == 0 and ev.all_hard_gates_passed and ev.ef_drawdown_vnd > 0:
            risks.append(f"{ev.title_vi}: quỹ có thể về 0 đ dù vẫn thanh toán đủ.")
    if snapshot.initial_wallet_vnd > snapshot.initial_available_cash_vnd + snapshot.initial_bill_reserve_vnd:
        risks.append("Một phần số dư ví đầu kỳ chưa được xác minh để dùng trong mô phỏng.")
    if any(not goal.deadline_verified for goal in winner.base.goal_outcomes):
        risks.append("Mục tiêu dài hạn chỉ được kiểm tra đến mốc cuối mô phỏng.")
    for goal in winner.base.goal_outcomes:
        if goal.principal_shortfall_vnd:
            risks.append(f"«{goal.title}»: đến hạn còn thiếu {_fmt_vnd(goal.principal_shortfall_vnd)} đ nếu lãi chưa được ghi nhận.")
    if limited:
        risks.append("Đã dừng ở giới hạn tính toán.")
    if recommendation is None:
        summary = "Không có phương án đủ điều kiện trong các phương án đã kiểm tra."
    elif winner.additional_reserve_vnd:
        summary = f"Phép thử ưu tiên quỹ thêm {_fmt_vnd(winner.additional_reserve_vnd)} đ. Lịch chỉ để mô phỏng."
    elif winner.adaptive_policy == "RECOVER":
        summary = "Giữ kế hoạch nền. Thử giảm góp khi thiếu tiền và góp bù khi dòng tiền cho phép."
    elif winner.adaptive_policy == "ADAPT":
        summary = "Giữ kế hoạch nền. Thử giảm mức góp trong tháng thiếu tiền."
    else:
        summary = "Giữ kế hoạch nền."
    if partial:
        summary += " Còn tác động cần xem."
    build_months = max(
        (e.month_index for e, b in zip(winner.schedule.monthly_entries, p0.monthly_entries, strict=True)
         if e.ef_reserve_vnd > b.ef_reserve_vnd), default=0,
    )
    base_trace = winner.base.monthly_trace
    monthly_schedule = [
        MonthlySchedulePoint(
            month_index=pt.month_index, ef_contribution_vnd=pt.ef_contribution_vnd,
            goal_contribution_vnd=pt.actual_contribution_vnd or 0,
            total_contribution_vnd=pt.ef_contribution_vnd + (pt.actual_contribution_vnd or 0),
            ef_balance_base_vnd=pt.ef_balance_vnd, goal_balance_base_vnd=pt.goal_total_balance_vnd,
            goal_transfers=pt.goal_transfers,
        )
        for pt in base_trace
    ]
    phases: list[PhasedSchedulePhase] = []
    for pt in monthly_schedule:
        if phases and (phases[-1].ef_monthly_vnd, phases[-1].goal_monthly_vnd) == (
            pt.ef_contribution_vnd, pt.goal_contribution_vnd,
        ):
            phases[-1].end_month = pt.month_index
        else:
            phases.append(PhasedSchedulePhase(
                phase_label_vi="Góp trong điều kiện bình thường", start_month=pt.month_index, end_month=pt.month_index,
                ef_monthly_vnd=pt.ef_contribution_vnd, goal_monthly_vnd=pt.goal_contribution_vnd,
                total_monthly_vnd=pt.total_contribution_vnd, note_vi="Lịch mô phỏng theo dòng tiền cơ sở.",
            ))
    return EvolutionRecalculateResult(
        status=status, snapshot_version=snapshot.snapshot_version, summary_vi=summary,
        ef_needed_vnd=winner.additional_reserve_vnd,
        ef_target_after_build_vnd=base_trace[build_months - 1].ef_balance_vnd if build_months else snapshot.initial_ef_vnd,
        ef_build_months=build_months, horizon_delta_months=0, adjusted_goals=winner.schedule.adjusted_goals,
        phase_summaries=phases, monthly_schedule=monthly_schedule, baseline_schedule=p0,
        scenario_comparisons=[
            ScenarioComparisonItem(
                scenario_id=sc.scenario_id, title_vi=sc.title_vi, event_summary_vi=event_summary,
                baseline_min_ef_vnd=original.min_ef_balance_vnd, safe_min_ef_vnd=new.min_ef_balance_vnd,
                baseline_passed=original.all_hard_gates_passed, safe_passed=new.all_hard_gates_passed,
                baseline_trace=original.monthly_trace, safe_trace=new.monthly_trace,
                baseline_outcome_status=original.outcome_status, outcome_status=new.outcome_status,
                goal_shortfall_vnd=new.total_goal_shortfall_vnd, unpaid_expense_vnd=new.total_unpaid_expense_vnd,
                recovered_total_vnd=new.recovered_total_vnd, recovery_months=new.recovery_months,
            )
            for (sc, event_summary), original, new in zip(scenarios, keep.adverse, winner.adverse, strict=True)
        ],
        partial_coverage_note_vi=" ".join(risks) if partial and risks else None,
        adaptive_policy=recommendation.adaptive_policy if recommendation else None,
        recommended_additional_ef_vnd=winner.additional_reserve_vnd,
        base_applicable=False, baseline_infeasible=base_infeasible,
        base_goal_outcomes=winner.base.goal_outcomes, baseline_goal_outcomes=keep.base.goal_outcomes,
        residual_risks=risks, candidates_evaluated=len(checked),
        simulations_run=len(checked) * sims_per_candidate, search_limited=limited,
    )
