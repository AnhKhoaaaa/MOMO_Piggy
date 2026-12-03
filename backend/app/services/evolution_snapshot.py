"""Read-only PlanningSnapshot extraction for Piggy Idea #15."""

import hashlib
import json
from datetime import date, datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.base import utc_now
from app.models import Account, ConsentRecord, FinancialPlan
from app.schemas.evolution import AggregatedSignal, EvolutionPreviewRequest, PlanningSnapshot
from app.schemas.planner import CashflowAnalyzeResponse, CashflowCategory, SolverGoal
from app.services.cashflow_service import CashflowService
from app.services.errors import DomainValidationError
from app.services.ledger_service import ServiceNotFoundError
from app.services.planner_contracts import CashflowNotConfiguredError, PlanVersionConflictError
from app.services.policy_loader import PlannerPolicy, load_policy
from app.services.portfolio_solver import PortfolioSolver
from app.services.sandbox_adapter import SandboxAdapter, month_start, planning_date
from app.services.suitability_service import get_session_suitability_cap

EVOLUTION_CONFIG_VERSION = "2026.12.e1"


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


def build_planning_snapshot(
    db: Session,
    session_id: str,
    request: EvolutionPreviewRequest,
    *,
    policy: PlannerPolicy | None = None,
    today: date | None = None,
    now: datetime | None = None,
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

    goals: list[SolverGoal] | None = request.goals
    if goals is None and plan_row is not None:
        goals = [SolverGoal.model_validate(item) for item in plan_row.goals_json]
    if not goals:
        raise DomainValidationError("Cần ít nhất một mục tiêu tài chính để kiểm thử kế hoạch.")

    plan_sim = (
        plan_row.simulation_json if plan_row is not None else None
    )
    raw_risk = (
        request.risk_level
        if request.risk_level is not None
        else (plan_row.risk_level_input if plan_row is not None else 3)
    )
    capped_risk = min(raw_risk, get_session_suitability_cap(db, session_id))
    skip_ef = (
        request.skip_emergency_fund
        if request.skip_emergency_fund is not None
        else bool((plan_sim or {}).get("skip_emergency_fund", False))
    )
    budget_override = (
        request.monthly_budget_override_vnd
        if request.monthly_budget_override_vnd is not None
        else (plan_sim or {}).get("monthly_budget_override_vnd")
    )

    solver = PortfolioSolver(active_policy)
    baseline_sim, baseline_contributions = solver.solve_with_details(
        cashflow,
        goals,
        capped_risk,
        skip_ef,
        budget_override,
    )

    horizon_months = (
        request.horizon_months
        if request.horizon_months is not None
        else min(12, max(goal.horizon_months for goal in goals))
    )

    # Read wallet balance strictly without creating missing Account rows.
    wallet_row = db.scalar(
        select(Account).where(
            Account.demo_session_id == session_id,
            Account.account_type == "EWALLET",
        )
    )
    initial_wallet_vnd = wallet_row.available_balance_vnd if wallet_row is not None else 0
    initial_ef_vnd = cashflow.emergency_fund.current_vnd
    ef_soft_target_vnd = (
        request.ef_soft_target_override_vnd
        if request.ef_soft_target_override_vnd is not None
        else cashflow.emergency_fund.target_vnd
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

    fingerprint_payload = {
        "session_id": session_id,
        "plan_id": plan_row.id if plan_row is not None else None,
        "plan_version": plan_row.version if plan_row is not None else None,
        "policy_version": active_policy.version,
        "config_version": EVOLUTION_CONFIG_VERSION,
        "horizon_months": horizon_months,
        "initial_wallet_vnd": initial_wallet_vnd,
        "initial_ef_vnd": initial_ef_vnd,
        "ef_hard_floor_vnd": ef_hard_floor_vnd,
        "ef_soft_target_vnd": ef_soft_target_vnd,
        "income_stable_vnd": cashflow.income_stable_vnd,
        "expense_fixed_vnd": cashflow.expense_fixed_vnd,
        "expense_var_avg_vnd": cashflow.expense_var_avg_vnd,
        "safe_surplus_vnd": cashflow.safe_surplus_vnd,
        "risk_level": capped_risk,
        "skip_ef": skip_ef,
        "budget_override": budget_override,
        "goals": [g.model_dump(mode="json") for g in goals],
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
        initial_wallet_vnd=initial_wallet_vnd,
        initial_ef_vnd=initial_ef_vnd,
        ef_hard_floor_vnd=ef_hard_floor_vnd,
        ef_soft_target_vnd=ef_soft_target_vnd,
        income_stable_vnd=cashflow.income_stable_vnd,
        expense_fixed_vnd=cashflow.expense_fixed_vnd,
        expense_var_avg_vnd=cashflow.expense_var_avg_vnd,
        safe_surplus_vnd=cashflow.safe_surplus_vnd,
        volatility_flag=cashflow.volatility_flag,
        leaks=cashflow.leaks,
        goals=goals,
        locked_goal_ids=locked_goal_ids,
        risk_level=capped_risk,
        skip_emergency_fund=skip_ef,
        monthly_budget_override_vnd=budget_override,
        baseline_simulation=baseline_sim,
        baseline_goal_contributions=baseline_contributions,
        signals=signals,
    )
