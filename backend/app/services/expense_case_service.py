"""Reviewed expense decisions. Transaction boundaries belong to the HTTP route."""
from dataclasses import dataclass
from datetime import date, datetime

from typing import Literal

from sqlalchemy import select
from sqlalchemy.orm import Session
from app.database.base import utc_now
from app.models import ConsentRecord, ExpenseCase
from app.services.expense_attribution import outstanding, pending_cases
from app.schemas.planner import CashflowAnalyzeResponse, PlannerStateResponse, PlannerModel, ProductId, SimulateTransactionRequest, Vnd
from app.services.cashflow_service import CashflowService, _period_budget
from app.services.policy_loader import load_policy
from app.services.expense_decision import DueBill, ExpenseTerms, ExpenseFunding, expense_funding
from app.services.expense_plan_preview import ExpensePlanPreview, build_expense_plan_preview
from app.services.expense_recovery import Commitment, RecoveryComparison, compare_budgets
from app.services.execution_service import ExecutionService, FUND_GROUP_IDS
from app.services.grounding_validator import format_vnd
from app.services.ledger_service import LedgerService, ServiceNotFoundError, lock_session
from app.services.planner_contracts import CashflowNotConfiguredError, PlanVersionConflictError
from app.services.portfolio_solver import EMERGENCY_GOAL_ID
from app.services.sandbox_adapter import SandboxAdapter, get_planning_config, month_start, planning_date, update_planning_config
from app.services.sandbox_service import SandboxService


class PeriodImpact(PlannerModel):
    goal_id: str
    title: str
    planned_vnd: Vnd
    after_vnd: Vnd | None


class ExpenseAlternative(PlannerModel):
    allow_reserve: bool
    status: Literal["FEASIBLE", "SHORTFALL", "NEEDS_INPUT"]
    from_wallet_vnd: Vnd
    from_reserve_vnd: Vnd
    missing_vnd: Vnd
    wallet_after_payment_vnd: Vnd | None
    reserve_after_vnd: Vnd
    triggers_risk_lock: bool = False
    plan_gap_vnd: Vnd = 0
    goal_delay_periods: int | None = None
    refill_periods: int | None = None


class ExpenseAlternatives(PlannerModel):
    keep_reserve: ExpenseAlternative
    use_reserve: ExpenseAlternative


class ExpenseContextView(PlannerModel):
    used_transaction_history: bool = True
    today: date
    wallet_vnd: Vnd
    reserve_vnd: Vnd
    ef_target_vnd: Vnd
    bills: list[DueBill]
    goals: list[Commitment]
    has_active_plan: bool
    schedule_ready: bool
    schedule_warnings: list[str]


class ExpenseReview(PlannerModel):
    plan_preview: ExpensePlanPreview | None = None
    long_term_monthly_vnd: Vnd = 0
    schedule_needs_confirmation: bool = False
    used_transaction_history: bool = True
    today: date
    wallet_vnd: Vnd
    reserve_vnd: Vnd
    ef_target_vnd: Vnd = 0
    plan_id: str | None
    plan_version: int | None
    funding: ExpenseFunding
    triggers_risk_lock: bool = False
    risk_lock_warning: str | None = None
    alternatives: ExpenseAlternatives | None = None
    grounded_summary: str = ""
    current_goals: list[PeriodImpact]
    current_committed_vnd: Vnd
    current_capacity_after_vnd: Vnd
    current_commitment_gap_vnd: Vnd
    goals: list[Commitment]
    earlier_refill_vnd: Vnd
    recovery: RecoveryComparison | None


class ExpenseReceipt(PlannerModel):
    recorded_at: datetime
    expense_tx_id: str
    reserve_tx_id: str | None
    paid_vnd: Vnd
    reserve_used_vnd: Vnd
    wallet_after_vnd: Vnd
    reserve_after_vnd: Vnd


class ExpenseView(PlannerModel):
    case_id: str
    revision: int
    terms: ExpenseTerms
    review: ExpenseReview
    receipt: ExpenseReceipt | None
    actually_refilled_vnd: Vnd


def expense_view(case: ExpenseCase) -> ExpenseView:
    return ExpenseView(case_id=case.id, revision=case.revision, terms=case.terms,
                       review=case.review, receipt=case.receipt, actually_refilled_vnd=sum(x["amount_vnd"] for x in case.refills))


def read_case(db: Session, sid: str, case_id: str) -> ExpenseCase:
    case = db.scalar(select(ExpenseCase).where(ExpenseCase.demo_session_id == sid,
                                               ExpenseCase.id == case_id).execution_options(populate_existing=True))
    if case is None:
        raise ServiceNotFoundError("Không tìm thấy bản xem thử trong phiên này.")
    consent = db.scalar(select(ConsentRecord).where(
        ConsentRecord.demo_session_id == sid, ConsentRecord.purpose == "PLANNING"))
    if consent is None or (not consent.granted and (
            case.review.get("used_transaction_history", True) or
            (consent.configuration_json or {}).get("manual") is None)):
        raise CashflowNotConfiguredError("Cần quyền đọc dòng tiền tương ứng để mở lại phiếu chi.")
    return case


@dataclass
class PlanBasis:
    goals: list[Commitment]
    budget: int
    regular_reserve: Commitment | None
    committed: int
    needs_update: bool


def plan_basis(state: PlannerStateResponse, cash: CashflowAnalyzeResponse, terms: ExpenseTerms) -> PlanBasis:
    plan = state.active_plan
    goals = [Commitment(goal_id=g.goal_id, title=g.title, monthly_vnd=g.planned_monthly_vnd,
                        remaining_vnd=max(0, g.target_amount_vnd-g.total_funded_vnd)) for g in state.goal_progress]
    budget = cash.safe_surplus_vnd
    regular = None
    committed = 0
    if terms.future_budget_cap_vnd is not None:
        budget = min(budget, terms.future_budget_cap_vnd)
    legacy = False
    if plan:
        sim = plan.simulation
        if sim.monthly_budget_override_vnd is not None:
            budget = min(budget, sim.monthly_budget_override_vnd)
        committed = sim.planned_monthly_vnd if plan.status == "DRAFT" and not state.current_period_contributed_vnd else 0
        for allocation in sim.goal_allocations:
            if allocation.goal_id == EMERGENCY_GOAL_ID:
                regular = Commitment(goal_id=allocation.goal_id, title=allocation.title,
                                     monthly_vnd=allocation.planned_monthly_vnd,
                                     remaining_vnd=max(0,cash.emergency_fund.target_vnd-cash.emergency_fund.current_vnd))
        if sim.requires_legacy_recalculation or sum(g.monthly_vnd for g in goals) + (regular.monthly_vnd if regular else 0) != sim.planned_monthly_vnd:
            legacy = True
    return PlanBasis(goals, budget, regular, committed, legacy)


def recovery_for(db: Session, sid: str, terms: ExpenseTerms, basis: PlanBasis, new_draw: int):
    earlier = sum(outstanding(row) for row in pending_cases(db, sid))
    regular = basis.regular_reserve
    if regular:
        regular = regular.model_copy(update={"remaining_vnd": max(0, regular.remaining_vnd - earlier)})
    comparison = compare_budgets(terms, earlier + new_draw, basis.budget, basis.goals, regular)
    return earlier, comparison


def refresh_recovery(db: Session, sid: str, case_id: str) -> RecoveryComparison:
    state = ExecutionService(db).state(sid)
    case = read_case(db, sid, case_id)
    if not case.receipt:
        raise PlanVersionConflictError("Hãy đối chiếu khoản thực chi trước khi tính lịch bù.")
    cash = CashflowService(db).analyze(sid, persist=False)
    terms = ExpenseTerms.model_validate(case.terms)
    basis = plan_basis(state, cash, terms)
    if basis.needs_update:
        raise PlanVersionConflictError("Hãy tính lại kế hoạch cũ trước khi tính lịch bù.")
    if terms.flexible_goal_id not in {g.goal_id for g in basis.goals}:
        terms.flexible_goal_id = None
    return recovery_for(db, sid, terms, basis, 0)[1]


def _effective_today_and_reserve(
    state: PlannerStateResponse, cash: CashflowAnalyzeResponse, today: date,
) -> tuple[date, int]:
    # Advanced sandbox periods begin on the first day of that simulated month.
    if state.simulated_month and state.simulated_month != today.replace(day=1):
        today = state.simulated_month
    reserve = cash.emergency_fund.current_vnd
    # Named goals can also occupy the liquid bucket. Never redeem their principal.
    for bucket in state.bucket_breakdowns:
        if bucket.product_id == ProductId.TUI_THAN_TAI:
            anonymous = sum(
                share.balance_vnd for share in bucket.goal_shares if share.goal_id == EMERGENCY_GOAL_ID
            )
            reserve = min(reserve, anonymous)
    return today, reserve


def _risk_lock_status(
    plan, draw_vnd: int, reserve_after_vnd: int, ef_target_vnd: int,
) -> tuple[bool, str | None]:
    if draw_vnd <= 0 or ef_target_vnd <= 0 or reserve_after_vnd >= ef_target_vnd:
        return False, None
    cap = load_policy().emergency_fund.insufficient_risk_cap
    has_risky_funds = bool(
        plan
        and (
            plan.simulation.effective_risk_level > cap
            or any(a.product_id in FUND_GROUP_IDS for a in plan.simulation.allocations_by_product)
        )
    )
    if has_risky_funds:
        return True, (
            f"Rút {format_vnd(draw_vnd)} sẽ đưa quỹ dự phòng xuống {format_vnd(reserve_after_vnd)} "
            f"(thấp hơn mục tiêu {format_vnd(ef_target_vnd)}). Kế hoạch đang có nhóm quỹ đầu tư nên kỳ góp tới "
            f"sẽ bị tạm khóa ở mức rủi ro ≤ {cap} và cần tính lại kế hoạch cho đến khi bù đủ quỹ."
        )
    return False, (
        f"Sau khi dùng {format_vnd(draw_vnd)}, quỹ dự phòng còn {format_vnd(reserve_after_vnd)} "
        f"trên mục tiêu {format_vnd(ef_target_vnd)}. Piggy sẽ áp trần an toàn (mức rủi ro ≤ {cap}) "
        "cho các kế hoạch mới cho đến khi bù đủ quỹ."
    )


def _grounded_expense_summary(
    terms: ExpenseTerms,
    funding: ExpenseFunding,
    alternatives: ExpenseAlternatives | None,
    recovery: RecoveryComparison | None,
    triggers_risk_lock: bool,
) -> str:
    due_label = terms.due_date.strftime("%d/%m/%Y")
    kept_bills_vnd = sum(bill.amount_vnd for bill in funding.bills)
    parts: list[str] = []
    if funding.status == "FEASIBLE":
        if funding.from_reserve_vnd > 0:
            source_text = (
                f"lấy {format_vnd(funding.from_wallet_vnd)} từ ví tự do và "
                f"{format_vnd(funding.from_reserve_vnd)} từ quỹ dự phòng"
            )
        else:
            source_text = f"lấy toàn bộ {format_vnd(funding.from_wallet_vnd)} từ ví tự do (không cần dùng quỹ dự phòng)"
        bill_text = (
            f", vẫn giữ đủ {format_vnd(kept_bills_vnd)} cho {len(funding.bills)} hóa đơn đến hạn"
            if kept_bills_vnd > 0
            else ""
        )
        after_wallet = (
            f"ví còn {format_vnd(funding.wallet_after_payment_vnd)}"
            if funding.wallet_after_payment_vnd is not None
            else ""
        )
        parts.append(
            f"Khoản chi {format_vnd(terms.amount_vnd)} ngày {due_label} khả thi: {source_text}{bill_text}."
        )
        if after_wallet:
            parts.append(f"Sau chi, {after_wallet} và quỹ dự phòng còn {format_vnd(funding.reserve_after_vnd)}.")
    elif funding.status == "SHORTFALL":
        parts.append(
            f"Khoản chi {format_vnd(terms.amount_vnd)} ngày {due_label} còn thiếu {format_vnd(funding.missing_vnd)} "
            f"theo điều kiện hiện tại (ví tự do dùng được {format_vnd(funding.from_wallet_vnd)}, "
            f"quỹ dự phòng {format_vnd(funding.from_reserve_vnd)})."
        )
        if alternatives and not terms.allow_reserve and alternatives.use_reserve.missing_vnd == 0:
            parts.append(
                f"Nếu cho dùng quỹ dự phòng lần này, có thể lấy {format_vnd(alternatives.use_reserve.from_wallet_vnd)} từ ví "
                f"và {format_vnd(alternatives.use_reserve.from_reserve_vnd)} từ quỹ (quỹ còn {format_vnd(alternatives.use_reserve.reserve_after_vnd)})."
            )
    else:
        bill_text = (
            f" sau khi chừa {format_vnd(kept_bills_vnd)} cho {len(funding.bills)} hóa đơn đến hạn"
            if kept_bills_vnd > 0
            else ""
        )
        if alternatives:
            keep, use = alternatives.keep_reserve, alternatives.use_reserve
            plan_impact_text = (
                f" (mức góp mục tiêu kỳ này hụt {format_vnd(keep.plan_gap_vnd)}; chọn tính lại kế hoạch để xem tác động)"
                if keep.plan_gap_vnd > 0 else ""
            )
            if keep.missing_vnd == 0:
                parts.append(
                    f"Ước tính cho khoản chi {format_vnd(terms.amount_vnd)} ngày {due_label}: "
                    f"nếu giữ nguyên quỹ khẩn cấp, ví dùng được {format_vnd(funding.wallet_capacity_vnd)}{bill_text}, đủ trả{plan_impact_text}."
                )
            elif use.missing_vnd == 0:
                parts.append(
                    f"Ước tính cho khoản chi {format_vnd(terms.amount_vnd)} ngày {due_label}: "
                    f"nếu giữ nguyên quỹ khẩn cấp, ví chỉ dùng được {format_vnd(funding.wallet_capacity_vnd)}{bill_text} "
                    f"(thiếu {format_vnd(keep.missing_vnd)}{plan_impact_text}). "
                    f"Nếu chọn dùng quỹ khẩn cấp, lấy {format_vnd(use.from_wallet_vnd)} từ ví và trừ {format_vnd(use.from_reserve_vnd)} từ quỹ "
                    f"(quỹ còn {format_vnd(use.reserve_after_vnd)})."
                )
            else:
                parts.append(
                    f"Ước tính cho khoản chi {format_vnd(terms.amount_vnd)} ngày {due_label}: "
                    f"ví dùng được {format_vnd(funding.wallet_capacity_vnd)}{bill_text}{plan_impact_text}; "
                    f"kể cả trừ thêm {format_vnd(use.from_reserve_vnd)} từ quỹ khẩn cấp vẫn còn thiếu {format_vnd(use.missing_vnd)}."
                )
        else:
            parts.append(
                f"Cần xác nhận lại lịch hoặc dữ kiện trước khi chốt khoản chi {format_vnd(terms.amount_vnd)} ngày {due_label}."
            )
    if recovery and funding.from_reserve_vnd > 0:
        if recovery.refill_first and recovery.refill_first.refill_completion_period:
            parts.append(
                f"Nếu tạm giảm góp mục tiêu linh hoạt, quỹ có thể bù đủ sau {recovery.refill_first.refill_completion_period} kỳ "
                f"(ngân sách chung {format_vnd(recovery.budget_vnd)}/kỳ, tính theo tiền gốc 0% lãi)."
            )
        elif recovery.keep and recovery.keep.refill_completion_period:
            parts.append(
                f"Giữ nguyên các mục tiêu hiện tại, quỹ dự kiến bù đủ sau {recovery.keep.refill_completion_period} kỳ."
            )
    if triggers_risk_lock:
        parts.append("Lưu ý: rút quỹ xuống dưới mục tiêu sẽ kích hoạt khóa an toàn rủi ro cho kỳ góp đầu tư tiếp theo.")
    return " ".join(parts)


def read_expense_context(db: Session, sid: str) -> ExpenseContextView:
    today = planning_date()
    state = ExecutionService(db).state(sid)
    cash = CashflowService(db, today=today).analyze(sid, persist=False)
    today, reserve = _effective_today_and_reserve(state, cash, today)
    schedule = cash.schedule
    bills: list[DueBill] = []
    warnings: list[str] = []
    if schedule is None or schedule.month != month_start(today):
        warnings.append("Lịch thu chi tháng hiện tại chưa đầy đủ.")
    else:
        for item in schedule.items:
            if item.settled is True:
                continue
            if item.due_date is None or item.settled is None:
                warnings.append(f"Chưa xác nhận ngày hoặc trạng thái của «{item.name}».")
                continue
            if item.kind == "BILL":
                bills.append(DueBill(id=item.id, name=item.name, amount_vnd=item.amount_vnd, due_date=item.due_date))
            elif item.due_date < today:
                warnings.append(f"Khoản thu «{item.name}» đã quá ngày dự kiến.")
    basis = plan_basis(state, cash, ExpenseTerms(amount_vnd=1, due_date=today))
    return ExpenseContextView(
        used_transaction_history=get_planning_config(db, sid).get("manual") is None,
        today=today,
        wallet_vnd=state.wallet_balance_vnd,
        reserve_vnd=reserve,
        ef_target_vnd=cash.emergency_fund.target_vnd,
        bills=bills,
        goals=basis.goals,
        has_active_plan=state.active_plan is not None,
        schedule_ready=not warnings,
        schedule_warnings=warnings,
    )


def review_expense(db: Session, sid: str, terms: ExpenseTerms) -> ExpenseReview:
    today = planning_date()
    state = ExecutionService(db).state(sid)
    cash = CashflowService(db, today=today).analyze(sid, persist=False)
    today, reserve = _effective_today_and_reserve(state, cash, today)
    plan = state.active_plan
    ef_target = cash.emergency_fund.target_vnd
    basis = plan_basis(state, cash, terms)
    goals, committed = basis.goals, basis.committed
    floor = terms.wallet_floor_vnd + (committed if terms.keep_current_contributions else 0)
    effective = terms.model_copy(update={"wallet_floor_vnd": floor})
    funding = expense_funding(effective, today, state.wallet_balance_vnd, reserve, cash.schedule)
    keep_alt_funding = expense_funding(
        effective.model_copy(update={"allow_reserve": False}),
        today, state.wallet_balance_vnd, reserve, cash.schedule,
    )
    use_alt_funding = expense_funding(
        effective.model_copy(update={"allow_reserve": True}),
        today, state.wallet_balance_vnd, reserve, cash.schedule,
    )
    if basis.needs_update:
        funding.questions.append("Cần tính lại kế hoạch cũ để đối chiếu mức góp của từng mục tiêu.")
        funding.status = "NEEDS_INPUT"
    # The existing period budget records the entire external expense once. Using
    # reserve principal does not create income or expand the contribution cap.
    raw_surplus = max(0, cash.income_stable_vnd - cash.expense_fixed_vnd - cash.expense_var_avg_vnd)
    after_period_budget = _period_budget(
        raw_surplus, cash.one_off_expense_vnd + cash.manual_period_spending_vnd + terms.amount_vnd,
        load_policy().cashflow.rounding_unit_vnd,
    )
    capacity = min(max(0, after_period_budget-state.current_period_contributed_vnd),
                   max(0, funding.wallet_capacity_vnd-funding.from_wallet_vnd + (committed if terms.keep_current_contributions else 0)),
                   min(cash.safe_surplus_vnd, plan.simulation.budget_vnd) if plan else cash.safe_surplus_vnd)
    if terms.keep_current_contributions and committed > capacity:
        funding.questions.append("Ngân sách góp kỳ này sau chi không đủ giữ mức góp đã chọn. Hãy sửa khoản chi hoặc điều kiện bảo vệ.")
        funding.status = "NEEDS_INPUT"
    current_goals = []
    if plan and committed:
        short = max(0, committed-capacity)
        donor_room = next((g.monthly_vnd for g in goals if g.goal_id == terms.flexible_goal_id), 0)
        for g in plan.simulation.goal_allocations:
            after = None
            if short <= donor_room:
                after = g.planned_monthly_vnd - (short if g.goal_id == terms.flexible_goal_id else 0)
            current_goals.append(PeriodImpact(goal_id=g.goal_id, title=g.title, planned_vnd=g.planned_monthly_vnd, after_vnd=after))
    earlier, recovery = 0, None
    if funding.status == "FEASIBLE":
        earlier, recovery = recovery_for(db, sid, terms, basis, funding.from_reserve_vnd)
    triggers_risk_lock, risk_lock_warning = _risk_lock_status(
        plan, funding.from_reserve_vnd, funding.reserve_after_vnd, ef_target,
    )
    use_triggers_lock, _ = _risk_lock_status(
        plan, use_alt_funding.from_reserve_vnd, use_alt_funding.reserve_after_vnd, ef_target,
    )
    cap_budget = min(cash.safe_surplus_vnd, plan.simulation.budget_vnd) if plan else cash.safe_surplus_vnd
    keep_capacity = min(
        max(0, after_period_budget - state.current_period_contributed_vnd),
        max(0, keep_alt_funding.wallet_capacity_vnd - keep_alt_funding.from_wallet_vnd + (committed if terms.keep_current_contributions else 0)),
        cap_budget,
    )
    keep_plan_gap = max(0, committed - keep_capacity) if (plan and committed > 0) else 0
    keep_delay = (
        ((keep_plan_gap + committed - 1) // committed)
        if (plan and committed > 0 and keep_plan_gap > 0)
        else (0 if (plan and committed > 0) else None)
    )
    use_recovery = recovery
    if use_recovery is None and use_alt_funding.status == "FEASIBLE" and use_alt_funding.from_reserve_vnd > 0:
        _, use_recovery = recovery_for(
            db, sid, terms.model_copy(update={"allow_reserve": True}), basis, use_alt_funding.from_reserve_vnd,
        )
    use_refill_periods = (
        (use_recovery.refill_first.refill_completion_period if use_recovery.refill_first else None)
        or (use_recovery.keep.refill_completion_period if use_recovery.keep else None)
        if use_recovery and use_alt_funding.from_reserve_vnd > 0
        else None
    )
    alternatives = ExpenseAlternatives(
        keep_reserve=ExpenseAlternative(
            allow_reserve=False,
            status=keep_alt_funding.status,
            from_wallet_vnd=keep_alt_funding.from_wallet_vnd,
            from_reserve_vnd=keep_alt_funding.from_reserve_vnd,
            missing_vnd=keep_alt_funding.missing_vnd,
            wallet_after_payment_vnd=keep_alt_funding.wallet_after_payment_vnd,
            reserve_after_vnd=keep_alt_funding.reserve_after_vnd,
            triggers_risk_lock=False,
            plan_gap_vnd=keep_plan_gap,
            goal_delay_periods=keep_delay,
        ),
        use_reserve=ExpenseAlternative(
            allow_reserve=True,
            status=use_alt_funding.status,
            from_wallet_vnd=use_alt_funding.from_wallet_vnd,
            from_reserve_vnd=use_alt_funding.from_reserve_vnd,
            missing_vnd=use_alt_funding.missing_vnd,
            wallet_after_payment_vnd=use_alt_funding.wallet_after_payment_vnd,
            reserve_after_vnd=use_alt_funding.reserve_after_vnd,
            triggers_risk_lock=use_triggers_lock,
            refill_periods=use_refill_periods,
        ),
    )
    summary = _grounded_expense_summary(terms, funding, alternatives, recovery, triggers_risk_lock)
    schedule = cash.schedule
    needs_schedule = (schedule is None or schedule.month != month_start(today) or any(
        item.settled is not True and (item.due_date is None or item.settled is None
            or (item.kind == "PAYDAY" and item.due_date < today))
        for item in (schedule.items if schedule else [])))
    plan_preview = None
    if terms.deferred:
        funding.status = "NEEDS_INPUT"
        funding.questions = ["Khoản chi đã được hoãn; chưa trừ tiền hoặc thay đổi kế hoạch."]
        summary = funding.questions[0]
    elif terms.plan_adjustment_requested and funding.status == 'FEASIBLE':
        plan_preview = build_expense_plan_preview(db, sid, state, cash, terms, funding, capacity)
    return ExpenseReview(
        plan_preview=plan_preview,
        long_term_monthly_vnd=plan.simulation.planned_monthly_vnd if plan else 0,
        schedule_needs_confirmation=needs_schedule,
        used_transaction_history=get_planning_config(db, sid).get("manual") is None,
        today=today,
        wallet_vnd=state.wallet_balance_vnd,
        reserve_vnd=reserve,
        ef_target_vnd=ef_target,
        plan_id=plan.plan_id if plan else None,
        plan_version=plan.version if plan else None,
        funding=funding,
        triggers_risk_lock=triggers_risk_lock,
        risk_lock_warning=risk_lock_warning,
        alternatives=alternatives,
        grounded_summary=summary,
        current_goals=current_goals,
        current_committed_vnd=committed,
        current_capacity_after_vnd=capacity,
        current_commitment_gap_vnd=max(0, committed-capacity),
        goals=goals,
        earlier_refill_vnd=earlier,
        recovery=recovery,
    )


def save_review(db: Session, sid: str, terms: ExpenseTerms, case_id: str | None = None,
                revision: int | None = None) -> ExpenseView:
    from app.services.turn_transaction import begin_turn_write
    begin_turn_write(db, sid)
    lock_session(db,sid)
    case = read_case(db,sid,case_id) if case_id else ExpenseCase(demo_session_id=sid, revision=0)
    if case.receipt or (case_id and revision != case.revision):
        raise PlanVersionConflictError("Bản xem thử đã thay đổi. Mở lại trước khi sửa.")
    review = review_expense(db,sid,terms)
    case.revision += 1
    case.terms, case.review = terms.model_dump(mode="json"), review.model_dump(mode="json")
    if terms.deferred and get_planning_config(db, sid).get('active_expense_case_id') == case.id:
        update_planning_config(db, sid, active_expense_case_id=None)
    db.add(case)
    db.flush()
    return expense_view(case)


def confirm_expense(db: Session, sid: str, case_id: str, revision: int) -> ExpenseView:
    from app.services.turn_transaction import begin_turn_write
    begin_turn_write(db, sid)
    lock_session(db,sid)
    case = read_case(db,sid,case_id)
    if revision != case.revision:
        raise PlanVersionConflictError("Phiếu chi đã đổi. Hãy xem lại phương án.")
    if case.receipt:
        return expense_view(case)
    terms = ExpenseTerms.model_validate(case.terms)
    if terms.deferred:
        raise PlanVersionConflictError("Khoản chi đã hoãn. Hãy lập lại bản xem thử trước khi xác nhận.")
    fresh = review_expense(db, sid, terms)
    if (fresh.today != terms.due_date or fresh.funding.status != "FEASIBLE"
            or fresh.model_dump(mode="json") != ExpenseReview.model_validate(case.review).model_dump(mode="json")):
        raise PlanVersionConflictError("Nguồn tiền, ngày chi hoặc kế hoạch chưa phù hợp. Hãy tính lại trước khi xác nhận.")
    adapter = SandboxAdapter(db)
    draw = fresh.funding.from_reserve_vnd
    reserve_tx = None
    if draw:
        reserve_tx = LedgerService.execute_transfer(
            db,sid,adapter.account(sid,ProductId.TUI_THAN_TAI).id,adapter.account(sid).id,draw,
            idempotency_key=f"expense:{case.id}:reserve",memo="Dùng quỹ dự phòng cho khoản chi đã duyệt")
    # Both legs, period spending metadata, and this receipt share one transaction.
    paid = SandboxService(db).simulate_transaction(sid, SimulateTransactionRequest(
        direction="OUTFLOW", amount_vnd=terms.amount_vnd, one_off=True, memo="Khoản chi gấp đã duyệt",
        request_id=f"expense:{case.id}:payment"))
    receipt_data = ExpenseReceipt(
        recorded_at=utc_now(), expense_tx_id=paid.transaction_id, reserve_tx_id=reserve_tx.id if reserve_tx else None,
        paid_vnd=terms.amount_vnd, reserve_used_vnd=draw, wallet_after_vnd=paid.new_wallet_balance_vnd,
        reserve_after_vnd=fresh.reserve_vnd-draw,
    ).model_dump(mode="json")
    case.receipt = receipt_data
    cfg_updates: dict = {
        "last_confirmed_expense": {
            "case_id": case.id,
            "paid_vnd": terms.amount_vnd,
            "reserve_used_vnd": draw,
            "wallet_after_vnd": paid.new_wallet_balance_vnd,
            "reserve_after_vnd": fresh.reserve_vnd - draw,
            "due_date": terms.due_date.isoformat(),
        }
    }
    if get_planning_config(db, sid).get("active_expense_case_id") == case.id:
        cfg_updates["active_expense_case_id"] = None
    update_planning_config(db, sid, **cfg_updates)
    if terms.plan_adjustment_requested and fresh.plan_preview:
        ExecutionService(db).propose_installment(sid, protected_goal_id=fresh.plan_preview.protected_goal_id)
    db.flush()
    return expense_view(case)
