"""BR-07 & BR-11 3-Phase Waterfall Roadmap & Glide Path simulator."""

from decimal import ROUND_FLOOR, Decimal, localcontext
from typing import Literal

from pydantic import Field, StrictBool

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
from app.services.portfolio_solver import PortfolioSolver

FUND_GROUPS = {"BOND_FUND", "BALANCED_FUND", "EQUITY_FUND"}


class RoadmapRequest(PlannerModel):
    goal: SolverGoal
    risk_level: RiskLevel = 3
    monthly_budget_vnd: PositiveVnd | None = None
    ef_target_vnd: Vnd | None = None
    ef_current_vnd: Vnd | None = None
    skip_emergency_fund: StrictBool = False


class RoadmapPhase(PlannerModel):
    phase: Literal[1, 2, 3]
    name: str
    start_month: int = Field(ge=1)
    end_month: int = Field(ge=1)
    monthly_contribution_vnd: Vnd
    annual_rate_pct: float
    allocations: dict[str, float]
    note: str


class RoadmapResponse(PlannerModel):
    ef_target_vnd: Vnd
    ef_current_vnd: Vnd
    ef_gap_vnd: Vnd
    monthly_budget_vnd: Vnd
    phase1_months: int = Field(ge=0)
    transition_month_ef_vnd: Vnd
    transition_month_goal_vnd: Vnd
    phase2_months: int = Field(ge=0)
    glide_path_start_month: int | None = None
    phases: list[RoadmapPhase]
    projected_goal_value_vnd: Vnd
    shortfall_vnd: Vnd
    is_feasible: bool
    suggested_extended_horizon_months: int | None = None
    edge_case_notes: list[str] = Field(default_factory=list)


def _step_month(balance: Decimal, contribution_vnd: int, annual_rate: Decimal) -> Decimal:
    with localcontext() as ctx:
        ctx.prec = 64
        r = annual_rate / Decimal(12)
        return balance * (Decimal(1) + r) + Decimal(contribution_vnd)


def build_roadmap(
    cashflow: CashflowAnalyzeResponse,
    payload: RoadmapRequest,
    policy: PlannerPolicy | None = None,
) -> RoadmapResponse:
    """Build a 3-phase waterfall roadmap (EF fill -> transition split -> growth -> glide path)."""
    policy = policy or load_policy()
    solver = PortfolioSolver(policy)

    ef_target = (
        payload.ef_target_vnd
        if payload.ef_target_vnd is not None
        else cashflow.emergency_fund.target_vnd
    )
    ef_current = (
        payload.ef_current_vnd
        if payload.ef_current_vnd is not None
        else cashflow.emergency_fund.current_vnd
    )
    ef_gap = max(0, ef_target - ef_current)
    budget = (
        payload.monthly_budget_vnd
        if payload.monthly_budget_vnd is not None
        else cashflow.safe_surplus_vnd
    )

    edge_notes: list[str] = []
    if budget == 0:
        return RoadmapResponse(
            ef_target_vnd=ef_target,
            ef_current_vnd=ef_current,
            ef_gap_vnd=ef_gap,
            monthly_budget_vnd=0,
            phase1_months=0,
            transition_month_ef_vnd=0,
            transition_month_goal_vnd=0,
            phase2_months=payload.goal.horizon_months,
            phases=[],
            projected_goal_value_vnd=payload.goal.existing_savings_vnd,
            shortfall_vnd=max(
                0, payload.goal.target_amount_vnd - payload.goal.existing_savings_vnd
            ),
            is_feasible=payload.goal.existing_savings_vnd >= payload.goal.target_amount_vnd,
            edge_case_notes=["Khoản dư an toàn kỳ này là 0 VND; chưa thể phân bổ lộ trình góp tháng."],
        )

    horizon = payload.goal.horizon_months
    phases: list[RoadmapPhase] = []

    # Phase 1: Fill Emergency Fund 100% before risk investment (unless already full or skipped).
    phase1_months = 0
    transition_ef = 0
    transition_goal = 0
    ef_rate = Decimal(str(policy.products[ProductId.TUI_THAN_TAI].annual_return))

    if ef_gap == 0:
        edge_notes.append("Quỹ khẩn cấp đã đạt mục tiêu từ đầu: đi thẳng vào Pha 2 ngay tháng 1.")
    elif payload.skip_emergency_fund:
        edge_notes.append(
            "Tạm chưa trích Quỹ khẩn cấp kỳ đầu (giữ trần rủi ro an toàn 2/5 cho đến khi đủ quỹ)."
        )
    else:
        ef_balance = ef_current
        months_needed = 0
        while ef_balance < ef_target and months_needed < horizon:
            months_needed += 1
            remaining_need = ef_target - ef_balance
            if remaining_need >= budget:
                ef_balance += budget
                if ef_balance >= ef_target:
                    transition_ef = budget
                    transition_goal = 0
            else:
                # Edge Case: Fractional transition month splits remaining EF + excess into goal.
                transition_ef = remaining_need
                transition_goal = budget - remaining_need
                ef_balance = ef_target
                edge_notes.append(
                    f"Tháng chuyển pha {months_needed}: tách {transition_ef:,} đ lấp đủ Quỹ khẩn cấp "
                    f"+ {transition_goal:,} đ bắt đầu góp vào mục tiêu."
                )
        # Continue counting full T1 if goal horizon wasn't enough to complete EF.
        extra_ef_months = 0
        rem_gap_after_horizon = max(0, ef_target - ef_balance)
        if rem_gap_after_horizon > 0:
            extra_ef_months = (rem_gap_after_horizon + budget - 1) // budget
        phase1_months = months_needed + extra_ef_months
        phases.append(
            RoadmapPhase(
                phase=1,
                name="Pha 1 · Xây lá chắn Quỹ khẩn cấp",
                start_month=1,
                end_month=phase1_months,
                monthly_contribution_vnd=budget,
                annual_rate_pct=float(ef_rate * 100),
                allocations={ProductId.TUI_THAN_TAI.value: 1.0},
                note=f"Dồn 100% tiền dư lấp phần thiếu {ef_gap:,} đ tại {policy.products[ProductId.TUI_THAN_TAI].name}.",
            )
        )

    # Edge Case: Phase 1 >= goal horizon.
    safety_locked = payload.skip_emergency_fund and ef_gap > 0
    if not payload.skip_emergency_fund and phase1_months >= horizon and ef_gap > 0:
        if transition_goal > 0:
            pass  # completed right on final horizon month with partial goal amount
        else:
            edge_notes.append(
                f"Thời gian xây Quỹ khẩn cấp ({phase1_months} tháng) dài hơn/bằng kỳ hạn mục tiêu ({horizon} tháng); "
                f"gợi ý lùi ngày đích thêm {phase1_months} tháng (thành {horizon + phase1_months} tháng)."
            )
            return RoadmapResponse(
                ef_target_vnd=ef_target,
                ef_current_vnd=ef_current,
                ef_gap_vnd=ef_gap,
                monthly_budget_vnd=budget,
                phase1_months=phase1_months,
                transition_month_ef_vnd=transition_ef,
                transition_month_goal_vnd=transition_goal,
                phase2_months=0,
                glide_path_start_month=None,
                phases=phases,
                projected_goal_value_vnd=payload.goal.existing_savings_vnd,
                shortfall_vnd=max(
                    0, payload.goal.target_amount_vnd - payload.goal.existing_savings_vnd
                ),
                is_feasible=payload.goal.existing_savings_vnd >= payload.goal.target_amount_vnd,
                suggested_extended_horizon_months=horizon + phase1_months,
                edge_case_notes=edge_notes,
            )

    # Phase 2 & optional Phase 3 Glide Path.
    effective_risk = (
        min(payload.risk_level, policy.emergency_fund.insufficient_risk_cap)
        if safety_locked
        else payload.risk_level
    )
    phase2_start = phase1_months if transition_goal > 0 else phase1_months + 1
    phase2_duration = horizon - phase2_start + 1
    p2_weights = solver._weights(max(1, phase2_duration), effective_risk, safety_locked)
    p2_rate = solver._rate(p2_weights)
    has_risk_assets = any(
        policy.products[p].group in FUND_GROUPS for p in p2_weights
    )

    glide_threshold = policy.glide_path.rebalance_when_months_left_lte
    use_glide_path = phase2_duration > glide_threshold and has_risk_assets
    glide_start_month = (horizon - glide_threshold + 1) if use_glide_path else None

    safe_split = policy.glide_path.target_safe_split
    p3_rate = solver._rate(safe_split)
    ttt_rate = Decimal(str(policy.products[ProductId.TUI_THAN_TAI].annual_return))

    if use_glide_path and glide_start_month is not None:
        if glide_start_month - 1 >= phase2_start:
            phases.append(
                RoadmapPhase(
                    phase=2,
                    name="Pha 2 · Đầu tư tăng trưởng theo kỳ hạn còn lại",
                    start_month=phase2_start,
                    end_month=glide_start_month - 1,
                    monthly_contribution_vnd=budget,
                    annual_rate_pct=float(round(p2_rate * 100, 2)),
                    allocations={p.value: w for p, w in p2_weights.items()},
                    note="Sau khi đủ Quỹ khẩn cấp, mở khóa phân bổ tối ưu khớp kỳ hạn còn lại.",
                )
            )
        phases.append(
            RoadmapPhase(
                phase=3,
                name="Pha 3 · Hạ cánh an toàn (12 tháng cuối)",
                start_month=glide_start_month,
                end_month=horizon,
                monthly_contribution_vnd=budget,
                annual_rate_pct=float(round(p3_rate * 100, 2)),
                allocations={p.value: w for p, w in safe_split.items()},
                note=(
                    "Chuyển danh mục sang nhóm bảo toàn vốn (50% Túi Thần Tài / 50% Tiết kiệm kỳ hạn khớp đích); "
                    "6 tháng cuối nạp mới 100% vào Túi Thần Tài."
                ),
            )
        )
        edge_notes.append(
            f"Kích hoạt Hạ cánh an toàn (BR-11) tại tháng {glide_start_month} (còn 12 tháng cuối)."
        )
    else:
        phases.append(
            RoadmapPhase(
                phase=2,
                name="Pha 2 · Tích lũy / Đầu tư hướng tới mục tiêu",
                start_month=phase2_start,
                end_month=horizon,
                monthly_contribution_vnd=budget,
                annual_rate_pct=float(round(p2_rate * 100, 2)),
                allocations={p.value: w for p, w in p2_weights.items()},
                note="Phân bổ 100% tiền dư hàng tháng theo khẩu vị và kỳ hạn mục tiêu còn lại.",
            )
        )

    # Month-by-month simulation with Decimal precision.
    goal_balance = Decimal(payload.goal.existing_savings_vnd)
    for month in range(1, horizon + 1):
        if not payload.skip_emergency_fund and ef_gap > 0 and month < phase1_months:
            contrib = 0
            rate = p2_rate
        elif not payload.skip_emergency_fund and ef_gap > 0 and month == phase1_months:
            contrib = transition_goal
            rate = p2_rate
        else:
            contrib = budget
            rate = p2_rate

        if use_glide_path and glide_start_month is not None and month >= glide_start_month:
            months_left = horizon - month + 1
            active_rate = ttt_rate if months_left <= 6 else p3_rate
            goal_balance = _step_month(goal_balance, contrib, active_rate)
        elif contrib > 0 or month >= phase2_start:
            goal_balance = _step_month(goal_balance, contrib, rate)
        else:
            goal_balance = _step_month(goal_balance, 0, p2_rate)

    projected = max(0, int(goal_balance.to_integral_value(rounding=ROUND_FLOOR)))
    shortfall = max(0, payload.goal.target_amount_vnd - projected)
    is_feasible = shortfall == 0
    suggested_ext = None
    if not is_feasible:
        edge_notes.append(
            f"Cuối kỳ dự kiến hụt {shortfall:,} đ do dành {phase1_months} tháng đầu xây Quỹ khẩn cấp; "
            "giữ nguyên Pha 1 và cân nhắc kéo dài kỳ hạn hoặc tăng mức góp Pha 2."
        )
        # Estimate how many extra months at Phase 2/3 safe rate close the gap.
        extra_bal = goal_balance
        ext = 0
        final_rate = p3_rate if use_glide_path else p2_rate
        while extra_bal < Decimal(payload.goal.target_amount_vnd) and ext < 240:
            ext += 1
            extra_bal = _step_month(extra_bal, budget, final_rate)
        if extra_bal >= Decimal(payload.goal.target_amount_vnd):
            suggested_ext = horizon + ext

    return RoadmapResponse(
        ef_target_vnd=ef_target,
        ef_current_vnd=ef_current,
        ef_gap_vnd=ef_gap,
        monthly_budget_vnd=budget,
        phase1_months=phase1_months,
        transition_month_ef_vnd=transition_ef,
        transition_month_goal_vnd=transition_goal,
        phase2_months=phase2_duration,
        glide_path_start_month=glide_start_month,
        phases=phases,
        projected_goal_value_vnd=projected,
        shortfall_vnd=shortfall,
        is_feasible=is_feasible,
        suggested_extended_horizon_months=suggested_ext,
        edge_case_notes=edge_notes,
    )
