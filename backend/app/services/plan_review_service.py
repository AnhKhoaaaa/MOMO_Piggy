"""Core-backed, versioned proposals. A new transaction never silently saves a plan."""
import hashlib
import json
from datetime import UTC
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import FinancialPlan
from app.schemas.planner import (
    AdaptationOption, GoalFundingChange, PlanReview, ReadyPlanResponse,
    SimulationResult, SolverGoal,
)
from app.services.cashflow_service import CashflowService
from app.services.errors import DomainValidationError
from app.services.execution_service import ExecutionService
from app.services.grounding_validator import format_vnd
from app.services.ledger_service import lock_session
from app.services.memory_store import PlannerMemoryStore
from app.services.planner_contracts import PlanVersionConflictError
from app.services.portfolio_solver import PortfolioSolver, HORIZON_BANDS
from app.services.sandbox_adapter import get_planning_config, update_planning_config, planning_date, PLANNING_TZ
from app.services.suitability_service import get_session_suitability_cap


class PlanReviewService:
    def __init__(self, db: Session):
        self.db = db
        self.cashflow = CashflowService(db)
        self.solver = PortfolioSolver()

    def _active(self, sid):
        return self.db.scalar(select(FinancialPlan).where(
            FinancialPlan.demo_session_id == sid, FinancialPlan.is_active,
        ).execution_options(populate_existing=True))

    def _fingerprint(self, sid, cash, plan, protected_goal_ids=None):
        protected = get_planning_config(self.db, sid).get("protected_goal_ids", []) if protected_goal_ids is None else protected_goal_ids
        data = {"cashflow": cash.model_dump(mode="json"), "policy": self.solver.policy.model_dump(mode="json"),
                "calculation_date": planning_date().isoformat(), "protected_goal_ids": sorted(protected),
                "cap": get_session_suitability_cap(self.db, sid), "plan_id": plan.id,
                "funded": ExecutionService(self.db).contributed_principal(sid, plan)}
        return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()

    def review(self, sid, protected_goal_ids=None, *, shock_amount_vnd=0, persist=True):
        lock_session(self.db, sid)
        plan = self._active(sid)
        if plan is None:
            return None
        config = get_planning_config(self.db, sid)
        protected = set(config.get("protected_goal_ids", []) if protected_goal_ids is None else protected_goal_ids)
        original = [SolverGoal.model_validate(goal) for goal in plan.goals_json]
        if protected - {g.goal_id for g in original}:
            raise DomainValidationError("Protected goals must belong to this session's active plan")
        before = SimulationResult.model_validate(plan.simulation_json)
        funded = ExecutionService(self.db).contributed_principal(sid, plan)
        if funded is None:
            raise DomainValidationError("Cannot attribute previously executed contributions; review the ledger first")
        cash = self.cashflow.analyze(sid, shock_amount_vnd=shock_amount_vnd)
        cap = get_session_suitability_cap(self.db, sid)
        risk = min(plan.risk_level_input, cap or 5)
        # Deadlines are relative to the plan's month, not reset by every review.
        created = plan.created_at if plan.created_at.tzinfo else plan.created_at.replace(tzinfo=UTC)
        created_date = created.astimezone(PLANNING_TZ).date()
        elapsed = max(0, (planning_date().year - created_date.year) * 12 + planning_date().month - created_date.month)
        if any(g.horizon_months <= elapsed for g in original):
            raise DomainValidationError("A saved goal has reached its deadline; confirm the remaining amount and a new deadline before replanning")
        goals = [g.model_copy(update={"horizon_months": g.horizon_months - elapsed}) for g in original]
        # Cashflow owns source-specific averaging and transaction identity.
        # Chat shocks remain additional hypothetical expenses, never ledger writes.
        one_off = cash.one_off_expense_vnd + shock_amount_vnd
        regular_surplus = (cash.regular_safe_surplus_vnd if cash.regular_safe_surplus_vnd is not None
            else max(0, cash.income_stable_vnd - cash.expense_fixed_vnd - cash.expense_var_avg_vnd))
        selected_budget = before.funding_schedule.subsequent_budget_vnd if before.funding_schedule else before.budget_vnd
        future_budget = min(selected_budget, regular_surplus)
        paid_this_month = ExecutionService(self.db).monthly_executed_vnd(sid)
        period_aware = bool(one_off or paid_this_month)
        budget = max(0, min(selected_budget, cash.safe_surplus_vnd) - paid_this_month)
        candidates = {}

        def solve(updated, source_cash=cash, monthly=budget, subsequent=future_budget):
            calculation_goals = [g.model_copy(update={"existing_savings_vnd": g.existing_savings_vnd + funded.get(g.goal_id, 0)}) for g in updated]
            if period_aware:
                result, amounts = self.solver.solve_period_schedule(source_cash, calculation_goals, risk,
                    current_budget_vnd=monthly, subsequent_budget_vnd=subsequent,
                    protected_goal_ids=protected)
            else:
                result, amounts = self.solver.solve_with_details(source_cash, calculation_goals, risk,
                    budget_override_vnd=monthly, protected_goal_ids=protected)
            result = result.model_copy(update={"funded_principal_by_goal": funded})
            return result, amounts

        previous_amounts = ({row.goal_id: row.subsequent_monthly_vnd for row in before.funding_schedule.goals}
            if before.funding_schedule else plan.goal_contributions_json or self.solver.recover_goal_contributions(original, before))
        if previous_amounts is None:
            raise DomainValidationError("Cannot recover saved goal funding")

        def option(key, title, explanation, updated, result, amounts, *, conditional=False, extra=0):
            changes = [GoalFundingChange(goal_id=g.goal_id, title=g.title, protected=g.goal_id in protected,
                target_before_vnd=old.target_amount_vnd, target_after_vnd=g.target_amount_vnd,
                horizon_before_months=max(1, old.horizon_months-elapsed), horizon_after_months=g.horizon_months,
                monthly_before_vnd=previous_amounts.get(g.goal_id, 0), monthly_after_vnd=amounts.get(g.goal_id, 0),
                subsequent_monthly_vnd=next((row.subsequent_monthly_vnd for row in result.funding_schedule.goals if row.goal_id == g.goal_id), None) if result.funding_schedule else None)
                for old, g in zip(original, updated, strict=True)]
            if result.feasibility.status == "FEASIBLE" and not conditional:
                candidates[key] = {"goals": [g.model_dump(mode="json") for g in updated],
                    "simulation": result.model_dump(mode="json"), "contributions": amounts}
            return AdaptationOption(option_id=key, title=title, explanation=explanation,
                available=result.feasibility.status == "FEASIBLE" and not conditional,
                conditional=conditional, additional_monthly_vnd=extra, changes=changes, simulation=result)

        def period_alternative(kind):
            # Search the same Core schedule used for approval, across risk bands.
            for goal in goals:
                if goal.goal_id in protected:
                    continue
                def attempt(value):
                    field = "horizon_months" if kind == "EXTEND_HORIZON" else "target_amount_vnd"
                    changed = [g.model_copy(update={field: value}) if g.goal_id == goal.goal_id else g for g in goals]
                    result, amounts = solve(changed)
                    return changed, result, amounts
                bands = [(max(lo, goal.horizon_months + 1), hi) for lo, hi in HORIZON_BANDS] if kind == "EXTEND_HORIZON" else [(1, goal.target_amount_vnd - 1)]
                for lo, hi in bands:
                    if lo > hi:
                        continue
                    endpoint = hi if kind == "EXTEND_HORIZON" else lo
                    if attempt(endpoint)[1].feasibility.status != "FEASIBLE":
                        continue
                    while lo < hi:
                        mid = (lo + hi) // 2 if kind == "EXTEND_HORIZON" else (lo + hi + 1) // 2
                        ok = attempt(mid)[1].feasibility.status == "FEASIBLE"
                        if kind == "EXTEND_HORIZON":
                            if ok: hi = mid
                            else: lo = mid + 1
                        else:
                            if ok: lo = mid
                            else: hi = mid - 1
                    return attempt(lo)
            return None

        protection_satisfied = True
        try:
            baseline, baseline_amounts = solve(goals)
            if baseline.funding_schedule:
                protected_rows = [row for row in baseline.funding_schedule.goals if row.goal_id in protected]
                protection_satisfied = (sum(row.subsequent_monthly_vnd for row in protected_rows) <= future_budget
                    and all(row.expected_at_deadline_vnd >= row.target_vnd for row in protected_rows))
        except DomainValidationError:
            protection_satisfied = False
            baseline = None
        options = []
        if baseline and baseline.feasibility.status == "FEASIBLE":
            options.append(option("KEEP", "Giữ mục tiêu và thời hạn", "Lịch góp đã kiểm tra vẫn đạt số tiền và thời hạn của từng mục tiêu theo lợi suất giả định; chưa cần đổi mục tiêu.", goals, baseline, baseline_amounts))
        else:
            for kind, title in (("EXTEND_HORIZON", "Kéo dài mục tiêu không được bảo vệ"), ("REDUCE_TARGET", "Giảm số tiền mục tiêu không được bảo vệ")):
                proposal = next((o for o in baseline.feasibility.options if o.type == kind and o.goal_id not in protected), None) if baseline else None
                period_candidate = period_alternative(kind) if period_aware and baseline and protection_satisfied else None
                if period_candidate:
                    updated, result, amounts = period_candidate
                    options.append(option(kind, title, "Đã tính riêng tháng này và các tháng sau. Chỉ đổi mục tiêu không được bảo vệ; số tiền và thời hạn mục tiêu ưu tiên giữ nguyên.", updated, result, amounts))
                elif proposal and not period_aware:
                    updates = {"horizon_months": proposal.new_horizon_months} if kind == "EXTEND_HORIZON" else {"target_amount_vnd": proposal.new_target_vnd}
                    updated = [g.model_copy(update=updates) if g.goal_id == proposal.goal_id else g for g in goals]
                    result, amounts = solve(updated)
                    reason = ("Giữ số tiền mục tiêu nhưng cần thêm thời gian." if kind == "EXTEND_HORIZON" else "Giữ thời hạn nhưng chấp nhận số tiền mục tiêu thấp hơn.") + " Mục tiêu được bảo vệ giữ nguyên số tiền và thời hạn."
                    options.append(option(kind, title, reason, updated, result, amounts))
                else:
                    options.append(AdaptationOption(option_id=kind, title=title, available=False,
                        explanation="Không tìm được phương án khả thi trong ngân sách và giới hạn hiện tại mà vẫn bảo vệ mục tiêu đã chọn."))
            # This is a conditional requirement, never fictitious available income.
            required = baseline.total_monthly_required_vnd if baseline else self.solver.solve(cash, [g.model_copy(update={"existing_savings_vnd":g.existing_savings_vnd+funded.get(g.goal_id,0)}) for g in goals], risk).total_monthly_required_vnd
            if period_aware and baseline:
                required = baseline.funding_schedule.subsequent_planned_vnd
            extra = max(0, required - (future_budget if period_aware else budget))
            verified_limit = regular_surplus if period_aware else cash.safe_surplus_vnd
            deadlines_met = (not period_aware or (baseline is not None and all(
                row.expected_at_deadline_vnd >= row.target_vnd for row in baseline.funding_schedule.goals)))
            if required <= verified_limit and deadlines_met:
                result, amounts = solve(goals, monthly=budget if period_aware else required,
                    subsequent=required if period_aware else future_budget)
                options.append(option("RESTORE_BUDGET", "Dành thêm từ khoản dư hiện có",
                    f"Tăng ngân sách {'các tháng sau' if period_aware else 'mỗi tháng'} thêm {format_vnd(extra)} trong khoản dư đã xác minh. Giữ mục tiêu, nhưng còn ít tiền tự do hơn; cần bạn xác nhận.",
                    goals, result, amounts, extra=extra))
            else:
                options.append(AdaptationOption(option_id="RESTORE_BUDGET", title="Bổ sung khả năng dành tiền để giữ cả hai mục tiêu", available=False,
                    conditional=True, additional_monthly_vnd=extra,
                    explanation=f"Cần thêm ít nhất {format_vnd(extra)}/tháng so với ngân sách đang dùng. Chỉ thực hiện sau khi bạn xác nhận và cập nhật được nguồn tiền hoặc khoản chi giảm; hiện chưa coi số này là tiền sẵn có."))
        budget_label = (f"trong kịch bản chi thêm {format_vnd(shock_amount_vnd)}, khoản dư giả định còn {format_vnd(cash.safe_surplus_vnd)} "
            if shock_amount_vnd else f"khoản dư hiện tại là {format_vnd(cash.safe_surplus_vnd)} ") + ("trong tháng này. " if period_aware else "mỗi tháng. ")
        old_label = (f"góp thêm {format_vnd(before.planned_monthly_vnd)} tháng này và {format_vnd(before.funding_schedule.subsequent_planned_vnd)}/tháng từ tháng sau"
            if before.funding_schedule else f"góp {format_vnd(before.planned_monthly_vnd)}/tháng")
        explanation = (f"Bản lưu phiên bản {plan.version} dự định {old_label}; " + budget_label
            + ("Bạn chưa chọn mục tiêu cần giữ cố định; hãy kiểm tra các thay đổi trước khi xác nhận. " if not protected else "Lịch góp giữ nguyên số tiền và thời hạn mục tiêu được bảo vệ theo giả định tính toán. " if protection_satisfied else "Ngân sách không đủ để giữ trọn mục tiêu được bảo vệ; không thể cam kết không ảnh hưởng. ")
            + (((f"Khoản chi một lần {format_vnd(one_off)} chỉ giảm khả năng góp tháng này. " if one_off else "Đã tách khoản còn được góp trong tháng này sau các khoản đã thực hiện. ") + f"Ngân sách các tháng sau tối đa {format_vnd(future_budget)}/tháng, dựa trên thu chi định kỳ đã xác minh và hạn mức bạn chọn. Đã góp tháng này {format_vnd(paid_this_month)}; chỉ đề xuất góp thêm trong phần còn lại, không tính lại khoản đã góp. Mỗi phương án ghi riêng mức góp tháng này và các tháng sau; không tự tăng thu nhập hay giảm chi định kỳ. " ) if period_aware else "Đây là các phương án theo thu chi hiện tại, giả định mức ngân sách này duy trì tới lần tính lại. Chỉ tách giao dịch lịch sử thành chi một lần sau khi bạn xác nhận đúng giao dịch. ")
            + "Các khoản đã thực hiện được tính một lần theo giá gốc, chưa tính biến động giá. Chưa đổi bản lưu hoặc chuyển tiền; chọn phương án rồi xác nhận riêng. Lợi suất chỉ là giả định, không bảo đảm kết quả.")
        if shock_amount_vnd:
            explanation += " Lượt chat này chỉ tính giả định, không ghi sổ. Nếu chưa ghi khoản chi, hãy ghi giao dịch mô phỏng trước khi lưu. Nếu đã ghi rồi, không nhập lại; mở Dòng tiền để dùng phương án tính từ giao dịch đó."
        review = PlanReview(review_id=uuid4().hex, plan_id=plan.id, plan_version=plan.version,
            protected_goal_ids=sorted(protected), previous_monthly_vnd=before.planned_monthly_vnd,
            current_safe_surplus_vnd=cash.safe_surplus_vnd, protection_satisfied=protection_satisfied,
            explanation=explanation, options=options, can_confirm=not bool(shock_amount_vnd))
        if persist and not shock_amount_vnd:
            update_planning_config(self.db, sid, protected_goal_ids=sorted(protected), plan_review_pending={
                "review": review.model_dump(mode="json"), "fingerprint": self._fingerprint(sid, cash, plan, protected), "candidates": candidates})
        return review

    def confirm(self, sid, review_id, option_id, confirm):
        if confirm is not True:
            raise DomainValidationError("Explicit confirmation is required")
        lock_session(self.db, sid)
        pending = get_planning_config(self.db, sid).get("plan_review_pending")
        if not pending or pending["review"]["review_id"] != review_id:
            raise PlanVersionConflictError("Review expired; calculate a new review")
        plan = self._active(sid)
        if plan is None or plan.id != pending["review"]["plan_id"] or plan.version != pending["review"]["plan_version"]:
            raise PlanVersionConflictError("The active plan changed")
        cash = self.cashflow.analyze(sid)
        if self._fingerprint(sid, cash, plan) != pending["fingerprint"]:
            raise PlanVersionConflictError("Cashflow, funding or risk changed; review again before saving")
        candidate = pending["candidates"].get(option_id)
        if candidate is None:
            raise DomainValidationError("This option is unavailable or needs additional verified income")
        simulation = SimulationResult.model_validate(candidate["simulation"])
        saved = PlannerMemoryStore(self.db).save_plan(sid, expected_active_plan_id=plan.id,
            goals=[SolverGoal.model_validate(g) for g in candidate["goals"]], simulation=simulation,
            risk_level_input=plan.risk_level_input, goal_contributions=candidate["contributions"],
            change_reason="User confirmed review " + review_id + ":" + option_id)
        update_planning_config(self.db, sid, plan_review_pending=None)
        return ReadyPlanResponse(**simulation.model_dump(), status="READY", plan_id=saved.plan_id,
            ai_explanation="Đã lưu phương án bạn chọn thành phiên bản mới. Chưa tạo lệnh hoặc chuyển tiền; mở Kế hoạch để kiểm tra và xác nhận bản nháp giao dịch riêng.")
