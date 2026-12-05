"""Read-only PlanningSnapshot extraction for Piggy Idea #15."""

import hashlib
import json
import re
from datetime import date, datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.base import utc_now
from app.models import Account, ConsentRecord, FinancialPlan
from app.schemas.evolution import (
    AggregatedSignal,
    EvolutionPreviewRequest,
    NotableTransaction,
    PlanningSnapshot,
    StressProfileContext,
)
from app.schemas.planner import CashflowAnalyzeResponse, CashflowCategory, CashflowSchedule, ProductId, SimulationResult, SolverGoal
from app.services.cashflow_service import CashflowService, require_reviewed_cashflow
from app.services.errors import DomainValidationError
from app.services.execution_service import ExecutionService
from app.services.financial_context import financial_context
from app.services.goal_input_evidence import months_until
from app.services.ledger_service import ServiceNotFoundError
from app.services.planner_contracts import CashflowNotConfiguredError, PlanVersionConflictError
from app.services.policy_loader import PlannerPolicy, load_policy
from app.services.portfolio_solver import EMERGENCY_GOAL_ID, PortfolioSolver
from app.services.sandbox_adapter import SandboxAdapter, get_planning_config, month_start, planning_date
from app.services.suitability_service import get_session_suitability_cap

EVOLUTION_CONFIG_VERSION = "2026.12.e4"

_CATEGORY_LABELS_VI: dict[CashflowCategory, str] = {
    CashflowCategory.EXPENSE_FIXED: "Chi cố định",
    CashflowCategory.EXPENSE_DINING: "Ăn uống",
    CashflowCategory.EXPENSE_SHOPPING: "Mua sắm",
    CashflowCategory.EXPENSE_OTHER: "Chi phát sinh khác",
    CashflowCategory.UNCATEGORIZED: "Chưa phân loại",
    CashflowCategory.INCOME_STABLE: "Thu nhập ổn định",
    CashflowCategory.INCOME_ONEOFF: "Thu nhập một lần",
    CashflowCategory.INTERNAL_TRANSFER: "Chuyển khoản nội bộ",
}


def _sanitize_memo(memo: str) -> str:
    cleaned = re.sub(r"\d{6,}", "[***]", (memo or "").strip())
    cleaned = " ".join(cleaned.split())
    if not cleaned:
        return "Giao dịch chi tiêu"
    return cleaned[:40]


def _upcoming_season_vi(today: date) -> str:
    upcoming = [((today.month - 1 + offset) % 12) + 1 for offset in range(1, 4)]
    if any(m in (1, 2) for m in upcoming):
        return "Sắp tới dịp Tết Nguyên đán và cao điểm chi tiêu đầu năm"
    if any(m == 12 for m in upcoming):
        return "Sắp bước vào cao điểm cuối năm, lễ hội và tổng kết"
    if any(m in (4, 5) for m in upcoming):
        return "Sắp tới kỳ nghỉ lễ 30/4–1/5 và mùa du lịch đầu hè"
    if any(m in (8, 9) for m in upcoming):
        return "Sắp bước vào mùa tựu trường và dịp lễ 2/9"
    return "Giai đoạn sinh hoạt bình thường, chưa có mùa cao điểm lớn"


def _extract_notable_transactions(
    db: Session,
    session_id: str,
    policy: PlannerPolicy,
    today: date,
) -> list[NotableTransaction]:
    """Extract top 3–5 largest non-internal outflow items without PII for compact stress context."""
    consent = db.scalar(
        select(ConsentRecord).where(
            ConsentRecord.demo_session_id == session_id,
            ConsentRecord.purpose == "PLANNING",
        )
    )
    if consent is None or not consent.granted or consent.configuration_json.get("manual") is not None:
        return []

    config = consent.configuration_json or {}
    service = CashflowService(db, policy=policy, today=today)
    rows = service._statement_rows(session_id, config)
    if not rows:
        return []
    categories = service._classify(session_id, rows, {}, persist=False, allow_ai=False)
    outflows = [
        row
        for row in rows
        if row.direction == "OUTFLOW"
        and not row.internal
        and row.amount_vnd > 0
        and categories.get(row.tx_id) != CashflowCategory.INTERNAL_TRANSFER
    ]
    if not outflows:
        return []

    # Sort descending by amount, deduplicating identical month+memo+amount triples.
    ranked = sorted(outflows, key=lambda r: (r.amount_vnd, r.date), reverse=True)
    result: list[NotableTransaction] = []
    seen_keys: set[tuple[str, int, str]] = set()
    for row in ranked:
        cat = categories.get(row.tx_id, CashflowCategory.EXPENSE_OTHER)
        memo_short = _sanitize_memo(row.memo)
        month_label = f"T{row.date.month}/{row.date.year}"
        key = (month_label, row.amount_vnd, memo_short)
        if key in seen_keys:
            continue
        seen_keys.add(key)
        result.append(
            NotableTransaction(
                month_label=month_label,
                category_label_vi=_CATEGORY_LABELS_VI.get(cat, "Chi tiêu"),
                amount_vnd=row.amount_vnd,
                memo_short=memo_short,
            )
        )
        if len(result) >= 4:
            break
    return result


def build_stress_profile(
    *,
    income_stable_vnd: int,
    expense_fixed_vnd: int,
    initial_ef_vnd: int,
    safe_surplus_vnd: int,
    horizon_months: int,
    goals: list[SolverGoal],
    baseline_goal_contributions: dict[str, int],
    today: date,
    notable_transactions: list[NotableTransaction] | None = None,
) -> StressProfileContext:
    """Summarize cashflow fragility, horizon, season, and notable items into compact context."""
    fixed_ratio = round(expense_fixed_vnd / income_stable_vnd, 2) if income_stable_vnd > 0 else 1.0
    ef_months = round(initial_ef_vnd / expense_fixed_vnd, 2) if expense_fixed_vnd > 0 else (3.0 if initial_ef_vnd > 0 else 0.0)
    goal_total = sum(
        amt for gid, amt in baseline_goal_contributions.items() if gid != EMERGENCY_GOAL_ID
    )
    tightness = round(goal_total / safe_surplus_vnd, 2) if safe_surplus_vnd > 0 else (1.0 if goal_total > 0 else 0.0)
    max_goal_h = max((g.horizon_months for g in goals), default=horizon_months)
    horizon_bucket: str
    if max_goal_h <= 6:
        horizon_bucket = "SHORT"
    elif max_goal_h <= 18:
        horizon_bucket = "MEDIUM"
    else:
        horizon_bucket = "LONG"

    return StressProfileContext(
        fixed_expense_ratio=max(0.0, fixed_ratio),
        ef_months_covered=max(0.0, ef_months),
        plan_tightness_ratio=max(0.0, tightness),
        horizon_bucket=horizon_bucket,  # type: ignore[arg-type]
        upcoming_season_vi=_upcoming_season_vi(today),
        notable_transactions=list(notable_transactions or [])[:5],
    )


def _round_band_vnd(amount_vnd: int, step: int = 500_000) -> int:
    if amount_vnd <= 0:
        return step
    return max(step, ((amount_vnd + step // 2) // step) * step)


def _month_offset(target_date: date, current_date: date) -> int:
    return (target_date.year - current_date.year) * 12 + (target_date.month - current_date.month)


def _extract_signals(
    db: Session,
    session_id: str,
    cashflow: CashflowAnalyzeResponse,
    policy: PlannerPolicy,
    today: date,
) -> list[AggregatedSignal]:
    """Extract strictly privacy-safe, non-PII aggregated signals for scenario generation."""
    signals: list[AggregatedSignal] = []
    consent = db.scalar(
        select(ConsentRecord).where(
            ConsentRecord.demo_session_id == session_id,
            ConsentRecord.purpose == "PLANNING",
        )
    )
    if consent is not None and consent.granted and consent.configuration_json.get("manual") is None:
        config = consent.configuration_json or {}
        service = CashflowService(db, policy=policy, today=today)
        rows = service._statement_rows(session_id, config)
        categories = service._classify(session_id, rows, {}, persist=False, allow_ai=False)
        bonus_rows = [
            row
            for row in rows
            if row.direction == "INFLOW"
            and not row.internal
            and categories.get(row.tx_id) == CashflowCategory.INCOME_ONEOFF
        ]
        if bonus_rows:
            bonus_amounts = sorted(row.amount_vnd for row in bonus_rows)
            median_bonus = bonus_amounts[len(bonus_amounts) // 2]
            latest_bonus_date = max(row.date for row in bonus_rows)
            signals.append(
                AggregatedSignal(
                    signal_id="SIG_BONUS_1",
                    signal_type="HISTORICAL_BONUS",
                    month_offset=min(0, _month_offset(month_start(latest_bonus_date), month_start(today))),
                    amount_band_vnd=_round_band_vnd(median_bonus),
                    occurrence_count=len(bonus_rows),
                    label_vi="Khoản thưởng hoặc thu nhập bổ sung một lần trong lịch sử",
                )
            )

    if cashflow.volatility_flag:
        drop_band = max(500_000, _round_band_vnd(round(cashflow.income_stable_vnd * 0.2)))
        signals.append(
            AggregatedSignal(
                signal_id="SIG_VOLATILITY_1",
                signal_type="INCOME_VOLATILITY",
                month_offset=0,
                amount_band_vnd=drop_band,
                occurrence_count=1,
                label_vi="Thu nhập lịch sử có dao động theo tháng",
            )
        )

    for idx, leak in enumerate(cashflow.leaks[:2], start=1):
        signals.append(
            AggregatedSignal(
                signal_id=f"SIG_LEAK_{idx}",
                signal_type="VARIABLE_LEAK",
                month_offset=0,
                amount_band_vnd=max(50_000, _round_band_vnd(leak.suggested_cut_vnd, step=100_000)),
                occurrence_count=1,
                label_vi=f"Nhóm chi biến đổi cao ({leak.category.value})",
            )
        )

    one_off_outflows = [item.amount_vnd for item in cashflow.one_off_items if item.one_off]
    if one_off_outflows:
        signals.append(
            AggregatedSignal(
                signal_id="SIG_ONEOFF_EXPENSE_1",
                signal_type="RECENT_ONEOFF_EXPENSE",
                month_offset=0,
                amount_band_vnd=_round_band_vnd(max(one_off_outflows)),
                occurrence_count=len(one_off_outflows),
                label_vi="Chi phí phát sinh đột xuất trong kỳ quan sát",
            )
        )

    return signals


def _opening_cash(
    wallet: int, schedule: CashflowSchedule | None, active_month: date, fixed_expenses: int,
) -> tuple[int, int, int]:
    """Partition the wallet without counting bill funding as discretionary cash.

    Hold known bills in a separate month-one bucket. Outgoing items still under
    review make the remaining opening wallet amount unverified. The monthly
    model credits the bill bucket against expenses rather than charging it twice.
    """
    if schedule is None or schedule.month != active_month:
        return 0, 0, 0
    outgoing = [item for item in schedule.items if item.kind == "BILL" and item.settled is not True]
    bills = sum(item.amount_vnd for item in outgoing if item.settled is False and item.due_date is not None)
    uncertain = any(item.settled is None or item.due_date is None for item in outgoing)
    if not schedule.items:
        # An empty calendar cannot establish that regular obligations were paid.
        bills = fixed_expenses
    reserved = min(wallet, bills)
    return (0 if uncertain else wallet - reserved), reserved, bills


def build_planning_snapshot(
    db: Session,
    session_id: str,
    request: EvolutionPreviewRequest,
    *,
    policy: PlannerPolicy | None = None,
    today: date | None = None,
    now: datetime | None = None,
    require_cashflow_review: bool = False,
) -> PlanningSnapshot:
    """Construct an immutable, strictly read-only PlanningSnapshot for Idea #15."""
    if not session_id or len(session_id) > 36:
        raise DomainValidationError("Session ID must contain 1–36 characters")

    active_policy = policy or load_policy()
    captured_at = now or utc_now()
    effective_today = today or planning_date(captured_at)

    cashflow = CashflowService(db, policy=active_policy, today=effective_today).analyze(
        session_id, read_only=True
    )
    if require_cashflow_review:
        require_reviewed_cashflow(cashflow)

    plan_row: FinancialPlan | None = None
    if request.plan_id is not None:
        plan_row = db.scalar(
            select(FinancialPlan).where(
                FinancialPlan.id == request.plan_id,
                FinancialPlan.demo_session_id == session_id,
            )
        )
        if plan_row is None:
            raise ServiceNotFoundError("Plan not found in current session")
    else:
        plan_row = db.scalar(
            select(FinancialPlan).where(
                FinancialPlan.demo_session_id == session_id,
                FinancialPlan.is_active,
            )
        )

    use_saved_plan = plan_row is not None and (request.plan_id is not None or request.goals is None)
    original_goals = (
        [SolverGoal.model_validate(item) for item in plan_row.goals_json]
        if use_saved_plan else request.goals
    )
    if not original_goals:
        raise DomainValidationError("Cần ít nhất một mục tiêu tài chính để kiểm thử kế hoạch.")

    config = get_planning_config(db, session_id)
    facts = financial_context(db, session_id)
    execution = ExecutionService(db)
    already_contributed = (
        plan_row is not None and plan_row.is_active and plan_row.status == "EXECUTED"
    ) or execution.contributed_in_period(session_id, facts.period) > 0
    start_period = facts.period + int(already_contributed)
    active_month = month_start(effective_today, int(config.get("simulated_month_offset", 0)))
    start_date = month_start(active_month, 1) if already_contributed else max(effective_today, active_month)
    period_budget_vnd = None if already_contributed else cashflow.period_budget_vnd
    goals = facts.solver_inputs(original_goals)
    prior_horizons = {goal["goal_id"]: goal["horizon_months"] for goal in plan_row.goals_json} if plan_row else {}
    for goal in goals:
        deadline = facts.deadlines.get(goal.goal_id)
        if deadline is None or goal.horizon_months != prior_horizons.get(goal.goal_id):
            continue
        months = months_until(start_date, deadline)
        if months is None and goal.existing_savings_vnd < goal.target_amount_vnd:
            raise PlanVersionConflictError(f"Mục tiêu «{goal.title}» đã qua hạn. Hãy cập nhật thời hạn trước khi tính lại.")
        goal.horizon_months = months or 1

    saved_installments = []
    if use_saved_plan:
        baseline_sim = SimulationResult.model_validate(plan_row.simulation_json)
        strategy = baseline_sim.saved_stress_plan
        original_allocations = baseline_sim.goal_allocations
        if strategy and strategy.start_period is not None and baseline_sim.stress_schedule_month is not None:
            start = max(0, start_period - strategy.start_period)
            saved_installments = strategy.monthly_schedule[start:]
            original_allocations = strategy.baseline_goal_allocations
        baseline_contributions = {
            allocation.goal_id: allocation.planned_monthly_vnd
            for allocation in original_allocations
        }
        capped_risk = min(plan_row.risk_level_input, get_session_suitability_cap(db, session_id))
        skip_ef = baseline_sim.skip_emergency_fund
        budget_override = baseline_sim.monthly_budget_override_vnd
    else:
        raw_risk = request.risk_level if request.risk_level is not None else (
            plan_row.risk_level_input if plan_row is not None else 3
        )
        capped_risk = min(raw_risk, get_session_suitability_cap(db, session_id))
        # New workspace previews opt out of synthetic EF while keeping explicit goals.
        skip_ef = True
        budget_override = request.monthly_budget_override_vnd
        if budget_override is None and plan_row is not None:
            budget_override = plan_row.simulation_json.get("monthly_budget_override_vnd")
        baseline_sim, baseline_contributions = PortfolioSolver(active_policy).solve_with_details(
            cashflow, goals, capped_risk, skip_ef, budget_override,
        )

    max_remaining = max(goal.horizon_months for goal in goals)
    horizon_months = min(request.horizon_months or 12, max_remaining)

    # Read wallet balance strictly without creating missing Account rows.
    wallet_row = db.scalar(
        select(Account).where(
            Account.demo_session_id == session_id,
            Account.account_type == "EWALLET",
        )
    )
    initial_wallet_vnd = wallet_row.available_balance_vnd if wallet_row is not None else 0
    available_cash, bill_reserve, bills = _opening_cash(
        initial_wallet_vnd, cashflow.schedule, active_month, cashflow.expense_fixed_vnd,
    )
    confirmed_current = [
        item for item in cashflow.schedule.items
        if item.settled is True and item.due_date is not None and month_start(item.due_date) == active_month
    ] if cashflow.schedule and cashflow.schedule.month == active_month else []
    paid_bills = sum(item.amount_vnd for item in confirmed_current if item.kind == "BILL")
    received = sum(item.amount_vnd for item in confirmed_current if item.kind == "PAYDAY")
    if already_contributed:
        # Only discretionary wallet cash carries forward. Income, paid bills and
        # the reserve for the old month must not be reused to fund the next one.
        bill_reserve = bills = paid_bills = received = 0
    initial_ef_vnd = cashflow.emergency_fund.current_vnd
    if initial_ef_vnd and plan_row is not None:
        attribution_plan = plan_row if plan_row.is_active else db.scalar(
            select(FinancialPlan).where(FinancialPlan.demo_session_id == session_id, FinancialPlan.is_active)
        )
        if attribution_plan is not None:
            # Use the same read-only attribution as ExpenseCase funding. Named goals
            # in the liquid product remain earmarked and cannot pay other expenses.
            _, _, buckets = ExecutionService(db)._two_way_tracking(
                session_id, attribution_plan, SandboxAdapter(db).bucket_balances(session_id),
            )
            for bucket in buckets:
                if bucket.product_id == ProductId.TUI_THAN_TAI:
                    initial_ef_vnd = min(initial_ef_vnd, sum(
                        share.balance_vnd for share in bucket.goal_shares if share.goal_id == EMERGENCY_GOAL_ID
                    ))
                    break
    ef_soft_target_vnd = (
        request.ef_soft_target_override_vnd
        if request.ef_soft_target_override_vnd is not None
        else config.get("ef_assessed_target_vnd") or 0
    )
    ef_hard_floor_vnd = (
        min(initial_ef_vnd, cashflow.expense_fixed_vnd, ef_soft_target_vnd) // 2
        if initial_ef_vnd > 0
        else 0
    )

    goal_ids = {g.goal_id for g in goals}
    if request.locked_goal_ids:
        unknown_locked = set(request.locked_goal_ids) - goal_ids
        if unknown_locked:
            raise DomainValidationError("Locked goal ID does not match active goals")
        locked_goal_ids = sorted(set(request.locked_goal_ids))
    else:
        locked_goal_ids = sorted(g.goal_id for g in goals if g.priority == "HIGH")

    signals = _extract_signals(db, session_id, cashflow, active_policy, effective_today)
    notable_txs = _extract_notable_transactions(db, session_id, active_policy, effective_today)
    stress_profile = build_stress_profile(
        income_stable_vnd=cashflow.income_stable_vnd,
        expense_fixed_vnd=cashflow.expense_fixed_vnd,
        initial_ef_vnd=initial_ef_vnd,
        safe_surplus_vnd=cashflow.safe_surplus_vnd,
        horizon_months=horizon_months,
        goals=goals,
        baseline_goal_contributions=baseline_contributions,
        today=effective_today,
        notable_transactions=notable_txs,
    )

    fingerprint_payload = {
        "session_id": session_id,
        "plan_id": plan_row.id if plan_row is not None else None,
        "plan_version": plan_row.version if plan_row is not None else None,
        "policy_version": active_policy.version,
        "minimum_reserve_for_funds_vnd": active_policy.emergency_fund.minimum_reserve_for_funds_vnd,
        "config_version": EVOLUTION_CONFIG_VERSION,
        "horizon_months": horizon_months,
        "current_period": facts.period,
        "start_period": start_period,
        "start_date": start_date.isoformat(),
        "initial_wallet_vnd": initial_wallet_vnd,
        "initial_available_cash_vnd": available_cash,
        "initial_bill_reserve_vnd": bill_reserve,
        "opening_bill_total_vnd": bills,
        "opening_paid_bill_vnd": paid_bills,
        "opening_received_income_vnd": received,
        "cashflow_schedule": cashflow.schedule.model_dump(mode="json") if cashflow.schedule else None,
        "baseline_goal_contributions": baseline_contributions,
        "saved_installments": [point.model_dump(mode="json") for point in saved_installments],
        "baseline_goal_allocations": [
            allocation.model_dump(mode="json") for allocation in baseline_sim.goal_allocations
        ],
        "baseline_risk_cap_reason": baseline_sim.risk_cap_reason,
        "initial_ef_vnd": initial_ef_vnd,
        "ef_hard_floor_vnd": ef_hard_floor_vnd,
        "ef_soft_target_vnd": ef_soft_target_vnd,
        "income_stable_vnd": cashflow.income_stable_vnd,
        "expense_fixed_vnd": cashflow.expense_fixed_vnd,
        "expense_var_avg_vnd": cashflow.expense_var_avg_vnd,
        "safe_surplus_vnd": cashflow.safe_surplus_vnd,
        "period_budget_vnd": period_budget_vnd,
        "risk_level": capped_risk,
        "skip_ef": skip_ef,
        "budget_override": budget_override,
        "goals": [g.model_dump(mode="json") for g in goals],
        "original_goals": [g.model_dump(mode="json") for g in original_goals],
        "locked_goal_ids": locked_goal_ids,
        "signals": [s.model_dump(mode="json") for s in signals],
    }
    snapshot_version = hashlib.sha256(
        json.dumps(fingerprint_payload, sort_keys=True).encode("utf-8")
    ).hexdigest()[:16]

    if (
        request.expected_snapshot_version is not None
        and request.expected_snapshot_version != snapshot_version
    ):
        raise PlanVersionConflictError(
            "Dữ liệu tài chính hoặc kế hoạch đã thay đổi. Vui lòng chạy lại kiểm thử kế hoạch."
        )

    return PlanningSnapshot(
        snapshot_version=snapshot_version,
        config_version=EVOLUTION_CONFIG_VERSION,
        captured_at=captured_at.astimezone(timezone.utc),
        session_id=session_id,
        plan_id=plan_row.id if plan_row is not None else None,
        plan_version=plan_row.version if plan_row is not None else None,
        policy_version=active_policy.version,
        horizon_months=horizon_months,
        current_period=facts.period,
        start_period=start_period,
        start_date=start_date,
        initial_wallet_vnd=initial_wallet_vnd,
        initial_available_cash_vnd=available_cash,
        initial_bill_reserve_vnd=bill_reserve,
        opening_bill_total_vnd=bills,
        opening_paid_bill_vnd=paid_bills,
        opening_received_income_vnd=received,
        initial_ef_vnd=initial_ef_vnd,
        ef_hard_floor_vnd=ef_hard_floor_vnd,
        ef_soft_target_vnd=ef_soft_target_vnd,
        income_stable_vnd=cashflow.income_stable_vnd,
        expense_fixed_vnd=cashflow.expense_fixed_vnd,
        expense_var_avg_vnd=cashflow.expense_var_avg_vnd,
        safe_surplus_vnd=cashflow.safe_surplus_vnd,
        period_budget_vnd=period_budget_vnd,
        volatility_flag=cashflow.volatility_flag,
        leaks=cashflow.leaks,
        goals=goals,
        original_goals=original_goals,
        locked_goal_ids=locked_goal_ids,
        risk_level=capped_risk,
        skip_emergency_fund=skip_ef,
        monthly_budget_override_vnd=budget_override,
        baseline_simulation=baseline_sim,
        baseline_goal_contributions=baseline_contributions,
        saved_installments=saved_installments,
        signals=signals,
        stress_profile=stress_profile,
    )
