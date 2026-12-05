"""BR-07 & BR-11 3-Phase Waterfall Roadmap & Glide Path simulator."""

from decimal import ROUND_FLOOR, Decimal, localcontext
from typing import Literal

from pydantic import Field, StrictBool

from app.schemas.planner import (
    CashflowAnalyzeResponse,
    PlannerModel,
    ProductId,
    RiskLevel,
    SolverGoal,
    Vnd,
)
from app.services.policy_loader import PlannerPolicy, load_policy
from app.services.portfolio_solver import PortfolioSolver, future_value
from app.services.suitability_service import capacity_cap_for_horizon

FUND_GROUPS = {"BOND_FUND", "BALANCED_FUND", "EQUITY_FUND"}


class RoadmapRequest(PlannerModel):
    goal: SolverGoal
    risk_level: RiskLevel = 3
    monthly_budget_vnd: Vnd | None = None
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
    effective_risk_level: RiskLevel = 1
    is_what_if_simulation: bool = False
    what_if_overrides: list[str] = Field(default_factory=list)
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
    *,
    suitability_cap: int | None = None,
) -> RoadmapResponse:
    """Build a 3-phase waterfall roadmap (EF fill -> transition split -> growth -> glide path)."""
    policy = policy or load_policy()
    solver = PortfolioSolver(policy)

    what_if_overrides: list[str] = []
    if (
        payload.monthly_budget_vnd is not None
        and payload.monthly_budget_vnd != cashflow.safe_surplus_vnd
    ):
        what_if_overrides.append("monthly_budget_vnd")
    if (
        payload.ef_current_vnd is not None
        and payload.ef_current_vnd != cashflow.emergency_fund.current_vnd
    ):
        what_if_overrides.append("ef_current_vnd")
    if (
        payload.ef_target_vnd is not None
        and payload.ef_target_vnd != cashflow.emergency_fund.target_vnd
    ):
        what_if_overrides.append("ef_target_vnd")
    is_what_if = bool(what_if_overrides)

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
    funds_locked = ef_current < policy.emergency_fund.reserve_floor_for_funds(ef_target)
    budget = (
        payload.monthly_budget_vnd
        if payload.monthly_budget_vnd is not None
        else cashflow.safe_surplus_vnd
    )

    edge_notes: list[str] = []
    if is_what_if:
        edge_notes.append(
            "Kịch bản giả định (What-if): đang dùng tham số nhập tay ("
            + ", ".join(what_if_overrides)
            + ") khác với số dư/dòng tiền thực tế của phiên."
        )

    horizon = payload.goal.horizon_months
    base_risk = (
        min(payload.risk_level, suitability_cap)
        if suitability_cap is not None
        else payload.risk_level
    )
    base_risk = min(base_risk, capacity_cap_for_horizon(horizon))

    if budget == 0:
        return RoadmapResponse(
            ef_target_vnd=ef_target,
            ef_current_vnd=ef_current,
            ef_gap_vnd=ef_gap,
            monthly_budget_vnd=0,
            effective_risk_level=1 if payload.goal.goal_type == "EMERGENCY" else base_risk,
            is_what_if_simulation=is_what_if,
            what_if_overrides=what_if_overrides,
            phase1_months=0,
            transition_month_ef_vnd=0,
            transition_month_goal_vnd=0,
            phase2_months=horizon,
            phases=[],
            projected_goal_value_vnd=payload.goal.existing_savings_vnd,
            shortfall_vnd=max(
                0, payload.goal.target_amount_vnd - payload.goal.existing_savings_vnd
            ),
            is_feasible=payload.goal.existing_savings_vnd >= payload.goal.target_amount_vnd,
            edge_case_notes=[
                *edge_notes,
                "Khoản dư an toàn kỳ này là 0 VND; chưa thể phân bổ lộ trình góp tháng.",
            ],
        )

    ttt_rate = Decimal(str(policy.products[ProductId.TUI_THAN_TAI].annual_return))
    if payload.goal.goal_type == "EMERGENCY":
        goal_balance = Decimal(payload.goal.existing_savings_vnd)
        for _ in range(horizon):
            goal_balance = _step_month(goal_balance, budget, ttt_rate)
        projected = max(0, int(goal_balance.to_integral_value(rounding=ROUND_FLOOR)))
        shortfall = max(0, payload.goal.target_amount_vnd - projected)
        is_feasible = shortfall == 0
        suggested_ext = None
        if not is_feasible:
            extra_bal, ext = goal_balance, 0
            while extra_bal < Decimal(payload.goal.target_amount_vnd) and ext < 240:
                ext += 1
                extra_bal = _step_month(extra_bal, budget, ttt_rate)
            if extra_bal >= Decimal(payload.goal.target_amount_vnd):
                suggested_ext = horizon + ext
        edge_notes.append(
            "Mục tiêu loại EMERGENCY luôn giữ 100% tại Túi Thần Tài (thanh khoản T+0, không đưa vào quỹ cổ phiếu/trái phiếu)."
        )
        return RoadmapResponse(
            ef_target_vnd=ef_target,
            ef_current_vnd=ef_current,
            ef_gap_vnd=ef_gap,
            monthly_budget_vnd=budget,
            effective_risk_level=1,
            is_what_if_simulation=is_what_if,
            what_if_overrides=what_if_overrides,
            phase1_months=horizon,
            transition_month_ef_vnd=0,
            transition_month_goal_vnd=0,
            phase2_months=0,
            glide_path_start_month=None,
            phases=[
                RoadmapPhase(
                    phase=1,
                    name="Pha 1 · Tích lũy Quỹ khẩn cấp (100% thanh khoản T+0)",
                    start_month=1,
                    end_month=horizon,
                    monthly_contribution_vnd=budget,
                    annual_rate_pct=float(round(ttt_rate * 100, 2)),
                    allocations={ProductId.TUI_THAN_TAI.value: 1.0},
                    note="Mục tiêu dự phòng khẩn cấp giữ hoàn toàn tại Túi Thần Tài.",
                )
            ],
            projected_goal_value_vnd=projected,
            shortfall_vnd=shortfall,
            is_feasible=is_feasible,
            suggested_extended_horizon_months=suggested_ext,
            edge_case_notes=edge_notes,
        )

    phases: list[RoadmapPhase] = []

    skip_first = payload.skip_emergency_fund and ef_gap > 0
    phase1_start = 2 if skip_first else 1
    phase1_months = 0
    phase1_end = 0
    transition_ef = 0
    transition_goal = 0
    ttt_name = policy.products[ProductId.TUI_THAN_TAI].name
    first_rate = Decimal(0)
    first_risk = min(base_risk, policy.emergency_fund.insufficient_risk_cap) if funds_locked else base_risk
    if skip_first:
        first_weights = solver._weights(horizon, first_risk, funds_locked)
        first_rate = solver._rate(first_weights)
        phases.append(
            RoadmapPhase(
                phase=2,
                name="Tháng 1 · Góp mục tiêu",
                start_month=1,
                end_month=1,
                monthly_contribution_vnd=budget,
                annual_rate_pct=float(round(first_rate * 100, 2)),
                allocations={p.value: w for p, w in first_weights.items()},
                note="Tạm chưa góp Quỹ khẩn cấp kỳ đầu. Tiếp tục xây quỹ từ tháng 2.",
            )
        )

    if ef_gap == 0:
        edge_notes.append("Quỹ khẩn cấp đã đạt mục tiêu từ đầu: đi thẳng vào Pha 2 ngay tháng 1.")
    else:
        phase1_months = (ef_gap + budget - 1) // budget
        phase1_end = phase1_start + phase1_months - 1
        transition_ef = ef_gap - (phase1_months - 1) * budget
        if phase1_end <= horizon:
            transition_goal = budget - transition_ef
        if transition_goal > 0:
            edge_notes.append(
                f"Tháng chuyển pha {phase1_end}: tách {transition_ef:,} đ lấp đủ Quỹ khẩn cấp "
                f"+ {transition_goal:,} đ bắt đầu góp vào mục tiêu."
            )
        full_end = phase1_end if transition_ef == budget else phase1_end - 1
        if full_end >= phase1_start:
            phases.append(
                RoadmapPhase(
                    phase=1,
                    name="Pha 1 · Xây lá chắn Quỹ khẩn cấp",
                    start_month=phase1_start,
                    end_month=full_end,
                    monthly_contribution_vnd=budget,
                    annual_rate_pct=float(round(ttt_rate * 100, 2)),
                    allocations={ProductId.TUI_THAN_TAI.value: 1.0},
                    note=f"Dồn 100% tiền dư lấp phần thiếu {ef_gap:,} đ tại {ttt_name}.",
                )
            )
        if transition_ef < budget:
            phases.append(
                RoadmapPhase(
                    phase=1,
                    name="Pha 1 · Hoàn tất Quỹ khẩn cấp",
                    start_month=phase1_end,
                    end_month=phase1_end,
                    monthly_contribution_vnd=transition_ef,
                    annual_rate_pct=float(round(ttt_rate * 100, 2)),
                    allocations={ProductId.TUI_THAN_TAI.value: 1.0},
                    note=f"Phần còn lại ({transition_ef:,} đ) để lấp đủ Quỹ khẩn cấp tại {ttt_name}.",
                )
            )

    if phase1_end >= horizon and transition_goal == 0:
        projected = payload.goal.existing_savings_vnd
        if skip_first:
            balance = (
                future_value(projected, 0, first_rate, horizon)
                + future_value(budget, 0, first_rate, horizon - 1)
            )
            projected = int(balance.to_integral_value(rounding=ROUND_FLOOR))
        shortfall = max(0, payload.goal.target_amount_vnd - projected)
        edge_notes.append(
            f"Đến hết kỳ hạn {horizon} tháng, chưa đến kỳ phân bổ lại sau khi xây Quỹ khẩn cấp."
        )
        return RoadmapResponse(
            ef_target_vnd=ef_target,
            ef_current_vnd=ef_current,
            ef_gap_vnd=ef_gap,
            monthly_budget_vnd=budget,
            effective_risk_level=first_risk,
            is_what_if_simulation=is_what_if,
            what_if_overrides=what_if_overrides,
            phase1_months=phase1_months,
            transition_month_ef_vnd=transition_ef,
            transition_month_goal_vnd=0,
            phase2_months=int(skip_first),
            phases=phases,
            projected_goal_value_vnd=projected,
            shortfall_vnd=shortfall,
            is_feasible=shortfall == 0,
            suggested_extended_horizon_months=horizon + phase1_months if shortfall else None,
            edge_case_notes=edge_notes,
        )

    # Phase 2 & optional Phase 3 Glide Path.
    phase2_start = phase1_end if transition_goal > 0 else phase1_end + 1
    phase2_duration = horizon - phase2_start + 1
    effective_risk = base_risk
    effective_risk = min(effective_risk, capacity_cap_for_horizon(max(1, phase2_duration)))
    p2_weights = solver._weights(max(1, phase2_duration), effective_risk, False)
    p2_rate = solver._rate(p2_weights)
    has_risk_assets = any(
        policy.products[p].group in FUND_GROUPS for p in p2_weights
    )

    glide_threshold = policy.glide_path.rebalance_when_months_left_lte
    use_glide_path = phase2_duration > glide_threshold and has_risk_assets
    glide_start_month = (horizon - glide_threshold + 1) if use_glide_path else None

    safe_split = policy.glide_path.target_safe_split
    p3_rate = solver._rate(safe_split)

    def _emit_phase2_segments(p2_end: int, final_note: str) -> None:
        if transition_goal > 0:
            phases.append(
                RoadmapPhase(
                    phase=2,
                    name="Pha 2 · Bắt đầu mục tiêu (phần dư tháng chuyển pha)",
                    start_month=phase2_start,
                    end_month=phase2_start,
                    monthly_contribution_vnd=transition_goal,
                    annual_rate_pct=float(round(p2_rate * 100, 2)),
                    allocations={p.value: round(w, 6) for p, w in p2_weights.items()},
                    note=f"Phần dư {transition_goal:,} đ còn lại của tháng {phase2_start} chuyển sang mục tiêu.",
                )
            )
            full_start = phase2_start + 1
        else:
            full_start = phase2_start
        if full_start <= p2_end:
            phases.append(
                RoadmapPhase(
                    phase=2,
                    name=(
                        "Pha 2 · Đầu tư tăng trưởng theo kỳ hạn còn lại"
                        if use_glide_path
                        else "Pha 2 · Tích lũy / Đầu tư hướng tới mục tiêu"
                    ),
                    start_month=full_start,
                    end_month=p2_end,
                    monthly_contribution_vnd=budget,
                    annual_rate_pct=float(round(p2_rate * 100, 2)),
                    allocations={p.value: round(w, 6) for p, w in p2_weights.items()},
                    note=final_note,
                )
            )

    if use_glide_path and glide_start_month is not None:
        _emit_phase2_segments(
            glide_start_month - 1,
            "Sau khi đủ Quỹ khẩn cấp, mở khóa phân bổ tối ưu khớp kỳ hạn còn lại.",
        )
        phases.append(
            RoadmapPhase(
                phase=3,
                name="Pha 3 · Hạ cánh an toàn (12 tháng cuối)",
                start_month=glide_start_month,
                end_month=horizon,
                monthly_contribution_vnd=budget,
                annual_rate_pct=float(round(p3_rate * 100, 2)),
                allocations={p.value: round(w, 6) for p, w in safe_split.items()},
                note=(
                    "Chuyển danh mục sang nhóm bảo toàn vốn (50% Túi Thần Tài / 50% Tiết kiệm kỳ hạn khớp đích); "
                    "6 tháng cuối chỉ chuyển dòng góp mới 100% vào Túi Thần Tài."
                ),
            )
        )
        edge_notes.append(
            f"Kích hoạt Hạ cánh an toàn (BR-11) tại tháng {glide_start_month} (còn 12 tháng cuối)."
        )
    else:
        _emit_phase2_segments(
            horizon,
            "Phân bổ 100% tiền dư hàng tháng theo khẩu vị và kỳ hạn mục tiêu còn lại.",
        )

    # Month-by-month simulation with Decimal precision.
    # BR-11: final 6 months only shift NEW inflows to 100% TTT while safe portfolio keeps p3_rate.
    goal_balance = Decimal(payload.goal.existing_savings_vnd)
    safe_bal = Decimal(0)
    ttt_new_bal = Decimal(0)
    glide_active = False
    for month in range(1, horizon + 1):
        if skip_first and month == 1:
            goal_balance = _step_month(goal_balance, budget, first_rate)
            continue
        if month < phase1_end:
            contrib = 0
            rate = first_rate if skip_first else p2_rate
        elif month == phase1_end:
            contrib = transition_goal
            rate = p2_rate if transition_goal > 0 else (first_rate if skip_first else p2_rate)
        else:
            contrib = budget
            rate = p2_rate

        if use_glide_path and glide_start_month is not None and month >= glide_start_month:
            if not glide_active:
                safe_bal = goal_balance
                ttt_new_bal = Decimal(0)
                glide_active = True
            months_left = horizon - month + 1
            if months_left <= 6:
                safe_bal = _step_month(safe_bal, 0, p3_rate)
                ttt_new_bal = _step_month(ttt_new_bal, contrib, ttt_rate)
            else:
                safe_bal = _step_month(safe_bal, contrib, p3_rate)
            goal_balance = safe_bal + ttt_new_bal
        else:
            goal_balance = _step_month(goal_balance, contrib, rate)

    projected = max(0, int(goal_balance.to_integral_value(rounding=ROUND_FLOOR)))
    shortfall = max(0, payload.goal.target_amount_vnd - projected)
    is_feasible = shortfall == 0
    suggested_ext = None
    if not is_feasible:
        edge_notes.append(
            f"Cuối kỳ dự kiến hụt {shortfall:,} đ do dành {phase1_months} tháng đầu xây Quỹ khẩn cấp; "
            "giữ nguyên Pha 1 và cân nhắc kéo dài kỳ hạn hoặc tăng mức góp Pha 2."
        )
        # Estimate how many extra months at final active rate close the gap.
        extra_safe = safe_bal if use_glide_path else goal_balance
        extra_ttt = ttt_new_bal if use_glide_path else Decimal(0)
        ext = 0
        while extra_safe + extra_ttt < Decimal(payload.goal.target_amount_vnd) and ext < 240:
            ext += 1
            if use_glide_path:
                extra_safe = _step_month(extra_safe, 0, p3_rate)
                extra_ttt = _step_month(extra_ttt, budget, ttt_rate)
            else:
                extra_safe = _step_month(extra_safe, budget, p2_rate)
        if extra_safe + extra_ttt >= Decimal(payload.goal.target_amount_vnd):
            suggested_ext = horizon + ext

    return RoadmapResponse(
        ef_target_vnd=ef_target,
        ef_current_vnd=ef_current,
        ef_gap_vnd=ef_gap,
        monthly_budget_vnd=budget,
        effective_risk_level=effective_risk,
        is_what_if_simulation=is_what_if,
        what_if_overrides=what_if_overrides,
        phase1_months=phase1_months,
        transition_month_ef_vnd=transition_ef,
        transition_month_goal_vnd=transition_goal,
        phase2_months=phase2_duration + int(skip_first),
        glide_path_start_month=glide_start_month,
        phases=phases,
        projected_goal_value_vnd=projected,
        shortfall_vnd=shortfall,
        is_feasible=is_feasible,
        suggested_extended_horizon_months=suggested_ext,
        edge_case_notes=edge_notes,
    )
