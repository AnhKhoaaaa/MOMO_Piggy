"""Persisted execution drafts and exactly-once first installments."""

from bisect import bisect_left
from datetime import UTC, date, datetime, time, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.base import new_id, utc_now
from app.models import (
    AuditEvent,
    ConsentRecord,
    DemoSession,
    ExecutionDraftRecord,
    FinancialPlan,
    Transaction,
)
from app.schemas.planner import (
    ActivePlanState,
    ProductQAResponse, AnswerSource,
    AdvancePeriodResponse,
    BucketBalance,
    BucketGoalBreakdown,
    BucketGoalShare,
    CashflowAnalyzeResponse,
    DraftTransfer,
    ExecutedTransfer,
    ExecutionDraft,
    ExtraContribution,
    GoalBucketBalance,
    GoalProgressItem,
    InstallmentChange,
    InstallmentBudgetContext,
    InstallmentProposal,
    PlanExecuteRequest,
    PlanExecuteResponse,
    PlannerStateResponse,
    PlannerTrace,
    PeriodMovement,
    ProductId,
    ReadyPlanResponse,
    SimulationResult,
    SolverGoal,
    WithdrawalCapacity,
)
from app.services.cashflow_schedule import withdrawal_capacity
from app.services.period_surplus import distribute_extra
from app.services.cashflow_service import CashflowService, require_reviewed_cashflow
from app.services.errors import DomainValidationError
from app.services.grounding_validator import (
    explain_plan_basis,
    format_vnd,
    ground_explanation,
    solver_explanation,
)
from app.services.ledger_service import (
    InsufficientFundsError,
    LedgerService,
    ServiceNotFoundError,
    lock_session,
)
from app.services.memory_store import PlannerMemoryStore
from app.services.planner_contracts import (
    CashflowNotConfiguredError,
    PlanVersionConflictError,
)
from app.services.policy_loader import load_policy
from app.services.portfolio_solver import EMERGENCY_GOAL_ID, MAX_MONTHS, PortfolioSolver, future_value
from app.services.sandbox_adapter import (
    PLANNING_TZ,
    SandboxAdapter,
    get_planning_config,
    month_start,
    planning_date,
    update_planning_config,
)
from app.services.suitability_service import get_session_suitability_cap
from app.services.stress_installment import apply_stress_installment


FUND_GROUP_IDS = {
    ProductId.QUY_TRAI_PHIEU,
    ProductId.QUY_CAN_BANG,
    ProductId.QUY_CO_PHIEU,
}
FUND_PARTNER_NOTE = (
    "Kịch bản mô phỏng · Thực tế thực hiện qua đối tác Chứng chỉ quỹ được UBCKNN cấp phép"
)


class WithdrawalScheduleConflict(PlanVersionConflictError):
    """The installment would leave too little money for confirmed bills."""


def _post_contribution_spending(config: dict, period: int) -> int:
    spending = config.get("post_contribution_spending") or {}
    return spending.get("total_vnd", 0) if spending.get("period") == period else 0


class ExecutionService:
    def __init__(self, db: Session):
        self.db, self.adapter, self.policy = db, SandboxAdapter(db), load_policy()

    @staticmethod
    def _require_current_simulation(simulation: SimulationResult) -> None:
        if simulation.requires_legacy_recalculation:
            raise PlanVersionConflictError("Kế hoạch dùng lịch góp phiên bản cũ. Hãy tính lại và xem bản mới trước khi thực thi.")

    def validate_explanation(self, candidate: str, simulation: SimulationResult) -> str:
        return ground_explanation(candidate, simulation, self.policy).text

    def _plan(self, session_id: str, plan_id: str) -> FinancialPlan:
        plan = self.db.scalar(
            select(FinancialPlan)
            .where(
                FinancialPlan.demo_session_id == session_id, FinancialPlan.id == plan_id
            )
            .execution_options(populate_existing=True)
        )
        if plan is None:
            raise ServiceNotFoundError("Plan not found in current session")
        if not plan.is_active or plan.status != "DRAFT":
            raise PlanVersionConflictError(
                "Plan changed or its first installment was already executed"
            )
        return plan

    def _validate_simulation(
        self, session_id: str, plan: FinancialPlan, *, now: datetime, wallet_vnd: int,
        simulation: SimulationResult | None = None,
    ) -> SimulationResult:
        if simulation is None:
            simulation = SimulationResult.model_validate(plan.simulation_json)
        self._require_current_simulation(simulation)
        if plan.policy_version != self.policy.version:
            raise PlanVersionConflictError("Policy changed; regenerate the plan")
        suitability_cap = get_session_suitability_cap(self.db, session_id)
        if simulation.effective_risk_level > suitability_cap:
            raise PlanVersionConflictError("Suitability changed; regenerate the plan")
        if simulation.planned_monthly_vnd == 0 and (not simulation.budget_vnd or simulation.skip_emergency_fund):
            raise DomainValidationError("A zero-contribution plan cannot be executed")
        today = planning_date(now)
        period, _, _ = self._period_context(session_id, today)
        if _post_contribution_spending(get_planning_config(self.db, session_id), period):
            raise PlanVersionConflictError("Kỳ này đã góp. Sang kỳ tiếp theo để dùng kế hoạch mới.")
        if plan.simulation_json.get("stress_schedule_month") is not None:
            from app.services.financial_context import financial_context
            facts = financial_context(self.db, session_id)
            goals = {g.goal_id: g for g in map(SolverGoal.model_validate, plan.goals_json)}
            for allocation in simulation.goal_allocations:
                goal = goals.get(allocation.goal_id)
                if goal is None or not allocation.planned_monthly_vnd:
                    continue
                remaining = goal.target_amount_vnd - goal.existing_savings_vnd - facts.posted_principal.get(goal.goal_id, 0)
                deadline = facts.deadlines.get(goal.goal_id)
                if allocation.planned_monthly_vnd > max(0, remaining) or (deadline and facts.effective_date > deadline):
                    raise PlanVersionConflictError(
                        f"Số tiền còn cần góp hoặc hạn của «{goal.title}» đã thay đổi. Hãy tính lại lịch trước khi góp."
                    )
        current = CashflowService(self.db, today=today).analyze(session_id)
        require_reviewed_cashflow(current)
        capacity = self._withdrawal_capacity(session_id, current, today, wallet_vnd)
        amount = simulation.planned_monthly_vnd
        if amount > capacity.remaining_monthly_vnd:
            raise PlanVersionConflictError(
                f"Cashflow allows only {capacity.remaining_monthly_vnd} VND of contributions this month; "
                "recompute the plan before executing"
            )
        if amount > capacity.schedule_limit_vnd and capacity.limiting_date is not None:
            names = ", ".join(bill.name for bill in capacity.bills)
            shortfall = capacity.baseline_shortfall_vnd + amount - capacity.schedule_limit_vnd
            raise WithdrawalScheduleConflict(
                f"Có thể trích tối đa {capacity.available_now_vnd} đ. "
                f"Nếu góp {amount} đ, ngày {capacity.limiting_date:%d/%m/%Y} "
                f"dự kiến thiếu {shortfall} đ khi trả {names}."
            )
        if amount > wallet_vnd:
            raise InsufficientFundsError(
                "Wallet does not cover the full first installment"
            )
        if len({a.product_id for a in simulation.allocations_by_product}) != len(
            simulation.allocations_by_product
        ):
            raise DomainValidationError("Duplicate product allocation")
        funds_locked = (
            current.emergency_fund.current_vnd
            < self.policy.emergency_fund.reserve_floor_for_funds(current.emergency_fund.target_vnd)
        )
        for allocation in simulation.allocations_by_product:
            product = self.policy.products[allocation.product_id]
            if allocation.monthly_vnd < product.min_order_vnd:
                raise DomainValidationError(
                    "Transfer is below the product minimum order"
                )
            if funds_locked and product.group not in (
                "LIQUIDITY",
                "SAVINGS_SHORT",
                "SAVINGS_MED",
            ):
                raise PlanVersionConflictError(
                    "Emergency fund protection changed; regenerate plan"
                )
        return simulation

    def _period_context(self, session_id: str, today: date) -> tuple[int, int, date]:
        config = get_planning_config(self.db, session_id)
        period = int(config.get("simulated_period", 1))
        offset = int(config.get("simulated_month_offset", 0))
        return period, offset, month_start(today, offset)

    def _withdrawal_capacity(
        self, session_id: str, current: CashflowAnalyzeResponse, today: date, wallet_vnd: int,
    ) -> WithdrawalCapacity:
        period, offset, _ = self._period_context(session_id, today)
        if offset > 0:
            contributed_vnd = self.contributed_in_period(session_id, period)
        else:
            start = datetime.combine(month_start(today), time.min, PLANNING_TZ)
            end = datetime.combine(month_start(today, 1), time.min, PLANNING_TZ)
            contributed_vnd = self._executed_vnd_between(session_id, start, end)
        budget = current.period_budget_vnd if current.period_budget_vnd is not None else current.safe_surplus_vnd
        return withdrawal_capacity(
            current.schedule, today=today, wallet_vnd=wallet_vnd,
            remaining_monthly_vnd=max(0, budget - contributed_vnd),
        )

    def _installment_scenario(self, session_id, plan, inputs, now):
        today = planning_date(now)
        _, _, active_period_month = self._period_context(session_id, today)
        before = SimulationResult.model_validate(plan.simulation_json)
        if before.requires_legacy_recalculation:
            return None
        old = plan.goal_contributions_json or self._recover_goal_contributions(plan, before)
        if old is None or plan.policy_version != self.policy.version:
            return None
        service = CashflowService(self.db, today=today)
        current = service.analyze(session_id, persist=False)
        scenario = current
        if inputs["shock_amount_vnd"]:
            scenario = service.analyze(
                session_id, shock_amount_vnd=inputs["shock_amount_vnd"], shock_text=inputs["shock_text"], persist=False,
            )
        unrecorded = max(0, scenario.one_off_expense_vnd - current.one_off_expense_vnd)
        wallet = max(0, self.adapter.wallet_balance(session_id) - unrecorded)
        capacity = self._withdrawal_capacity(session_id, scenario, today, wallet)
        if capacity.available_now_vnd >= before.planned_monthly_vnd:
            return None
        goals = [SolverGoal.model_validate(goal) for goal in plan.goals_json]
        revised, contributions = PortfolioSolver(self.policy).solve_with_details(
            current, goals, min(before.effective_risk_level, get_session_suitability_cap(self.db, session_id)),
            before.skip_emergency_fund or False, capacity.available_now_vnd,
            installment_limits=old, protected_goal_id=inputs["protected_goal_id"],
        )
        titles = {goal.goal_id: goal.title for goal in goals}
        titles[EMERGENCY_GOAL_ID] = "Quỹ khẩn cấp"
        changes: list[InstallmentChange] = []
        for goal_id, title in titles.items():
            if goal_id not in old and goal_id not in contributions:
                continue
            prev = old.get(goal_id, 0)
            prop = contributions.get(goal_id, 0)
            delta = prop - prev
            is_prot = goal_id == inputs["protected_goal_id"]
            if is_prot and prop >= prev:
                note = "Giữ nguyên 100% mức góp kỳ này."
            elif is_prot:
                note = "Đã ưu tiên tối đa nhưng ngân sách kỳ này chưa đủ giữ nguyên mức cũ."
            elif delta < 0:
                note = f"Giảm tạm {format_vnd(abs(delta))} trong kỳ này; kế hoạch nền các tháng sau giữ nguyên."
            else:
                note = "Không thay đổi mức góp kỳ này."
            changes.append(InstallmentChange(
                goal_id=goal_id,
                title=title,
                previous_vnd=prev,
                proposed_vnd=prop,
                is_protected=is_prot,
                delta_vnd=delta,
                impact_note=note,
            ))
        shock_amt = max(int(inputs["shock_amount_vnd"]), int(scenario.one_off_expense_vnd))
        prot_title = titles.get(inputs["protected_goal_id"] or "")
        impact_summary = (
            f"Giữ nguyên mức góp mục tiêu «{prot_title}» và điều chỉnh phần góp kỳ này của mục tiêu còn lại."
            if prot_title
            else "Điều chỉnh tạm mức góp trong kỳ hiện tại; kế hoạch nền các tháng sau giữ nguyên."
        )
        proposal = InstallmentProposal(
            proposal_id=inputs["proposal_id"], plan_id=plan.id, plan_version=plan.version,
            month=active_period_month, protected_goal_id=inputs["protected_goal_id"],
            previous_total_vnd=before.planned_monthly_vnd, proposed_total_vnd=revised.planned_monthly_vnd,
            available_now_vnd=capacity.available_now_vnd,
            shock_amount_vnd=shock_amt,
            impact_summary=impact_summary,
            budget_context=InstallmentBudgetContext(
                regular_surplus_vnd=current.safe_surplus_vnd,
                recorded_period_budget_vnd=current.period_budget_vnd if current.period_budget_vnd is not None else current.safe_surplus_vnd,
                additional_planned_expense_vnd=unrecorded,
                scenario_period_budget_vnd=scenario.period_budget_vnd if scenario.period_budget_vnd is not None else scenario.safe_surplus_vnd,
            ),
            changes=changes,
        )
        from app.services.installment_impact import assess_installment, impact_explanation
        proposal.long_term_impacts = assess_installment(self.db, session_id, plan, before, contributions, self.policy)
        if all(i.status != "RECALCULATION_REQUIRED" for i in proposal.long_term_impacts):
            extra = sum(i.extra_monthly_vnd for i in proposal.long_term_impacts)
            proposal.catch_up_fits_budget = (before.planned_monthly_vnd + extra <= min(current.safe_surplus_vnd, before.budget_vnd)
                and not any(i.shortfall_vnd and i.remaining_installments <= 1 for i in proposal.long_term_impacts))
        proposal.impact_summary += "\n" + impact_explanation(proposal)
        return proposal, revised, contributions

    def explain_installment_impact(self, session_id, plan_id):
        plan = self.db.get(FinancialPlan, plan_id)
        pending = get_planning_config(self.db, session_id).get("installment_proposal")
        draft = None
        if plan.status == "EXECUTED":
            draft = self.db.scalar(select(ExecutionDraftRecord).where(
                ExecutionDraftRecord.plan_id == plan_id, ExecutionDraftRecord.executed))
            pending = draft.payload_json.get("installment_snapshot") if draft else None
        from app.services.financial_context import financial_context
        from app.services.installment_impact import assess_installment, impact_explanation
        facts = financial_context(self.db, session_id)
        simulation = SimulationResult.model_validate(plan.simulation_json)
        amounts = {g.goal_id: g.monthly_vnd for g in simulation.goal_projections}
        if draft and draft.payload_json.get("goal_bucket_contributions"):
            amounts = {gid: sum(buckets.values()) for gid, buckets in draft.payload_json["goal_bucket_contributions"].items()}
        if pending and pending["proposal"]["plan_id"] == plan_id:
            proposal = InstallmentProposal.model_validate(pending["proposal"])
            if proposal.month.replace(day=1) != facts.effective_date.replace(day=1):
                return None
            amounts = {c.goal_id: c.proposed_vnd for c in proposal.changes}
        else:
            history = self.db.scalars(select(ExecutionDraftRecord).where(
                ExecutionDraftRecord.demo_session_id == session_id, ExecutionDraftRecord.executed))
            if not any(d.payload_json.get("installment_snapshot") for d in history):
                return None
            proposal = InstallmentProposal(proposal_id="long-term-assessment", plan_id=plan_id,
                plan_version=plan.version, month=facts.effective_date.replace(day=1),
                previous_total_vnd=simulation.planned_monthly_vnd,
                proposed_total_vnd=simulation.planned_monthly_vnd,
                available_now_vnd=0, changes=[])
        proposal.long_term_impacts = assess_installment(self.db, session_id, plan, simulation,
            amounts, self.policy)
        cash = CashflowService(self.db).analyze(session_id, persist=False)
        proposal.catch_up_fits_budget = (
            simulation.planned_monthly_vnd + sum(i.extra_monthly_vnd for i in proposal.long_term_impacts)
            <= min(cash.safe_surplus_vnd, simulation.budget_vnd)
            and not any(i.shortfall_vnd and i.remaining_installments <= 1 for i in proposal.long_term_impacts))
        return ProductQAResponse(status="PRODUCT_QA", ai_explanation=impact_explanation(proposal),
            sources=[AnswerSource(title="Dự phóng sau điều chỉnh kỳ góp",
                location="backend/app/services/installment_impact.py", checked_on=planning_date())])

    def propose_installment(
        self, session_id: str, *, protected_goal_id: str | None = None,
        shock_amount_vnd: int = 0, shock_text: str = "", persist: bool = True,
    ) -> InstallmentProposal | None:
        from app.services.turn_transaction import active_transaction
        tx = active_transaction(self.db, session_id)
        if persist and (tx is None or tx.writing):
            lock_session(self.db, session_id)
        now = utc_now()
        period, _, active_period_month = self._period_context(session_id, planning_date(now))
        if _post_contribution_spending(get_planning_config(self.db, session_id), period):
            return None
        plan = self.db.scalar(select(FinancialPlan).where(
            FinancialPlan.demo_session_id == session_id, FinancialPlan.is_active,
            FinancialPlan.status == "DRAFT",
        ))
        if plan is None:
            return None
        pending = get_planning_config(self.db, session_id).get("installment_proposal") or {}
        previous = pending.get("proposal", {})
        if previous.get("plan_id") == plan.id and previous.get("month") == active_period_month.isoformat():
            protected_goal_id = protected_goal_id or previous.get("protected_goal_id")
        if protected_goal_id is None:
            high = [goal["goal_id"] for goal in plan.goals_json if goal.get("priority") == "HIGH"]
            if len(high) == 1:
                protected_goal_id = high[0]
            elif len(plan.goals_json) > 1:
                shortest = min(plan.goals_json, key=lambda g: g.get("horizon_months", 1200))
                protected_goal_id = shortest["goal_id"]
        inputs = {
            "proposal_id": new_id(), "protected_goal_id": protected_goal_id,
            "shock_amount_vnd": shock_amount_vnd, "shock_text": shock_text,
        }
        result = self._installment_scenario(session_id, plan, inputs, now)
        if result is None:
            return None
        proposal, _, _ = result
        if not persist:
            import hashlib, json
            digest = hashlib.sha256(json.dumps(proposal.model_dump(mode='json', exclude={'proposal_id'}), sort_keys=True).encode()).hexdigest()
            proposal = proposal.model_copy(update={'proposal_id': 'auto-' + digest[:28]})
        else:
            update_planning_config(self.db, session_id, installment_proposal={
                "inputs": inputs, "proposal": proposal.model_dump(mode="json"),
            })
        return proposal

    def _reviewed_installment(self, session_id, plan, pending, now):
        _, _, active_period_month = self._period_context(session_id, planning_date(now))
        if pending["proposal"]["month"] != active_period_month.isoformat():
            raise PlanVersionConflictError("Đề xuất đã qua kỳ góp. Hãy yêu cầu Piggy tính lại.")
        result = self._installment_scenario(session_id, plan, pending["inputs"], now)
        if result is None or result[0].model_dump(mode="json") != pending["proposal"]:
            raise PlanVersionConflictError("Hạn mức hoặc kế hoạch đã thay đổi. Hãy yêu cầu Piggy tính lại.")
        return result

    def explain_surplus(self, session_id, plan):
        sim = SimulationResult.model_validate(plan.simulation_json)
        if plan.status == "EXECUTED":
            text = "Kỳ này đã góp. Sang kỳ tiếp theo để phân bổ phần dư."
        else:
            extras, allocations, _ = self._period_orders(session_id, plan, sim, utc_now(), "accelerate")
            names = {g["goal_id"]: g["title"] for g in plan.goals_json}
            names[EMERGENCY_GOAL_ID] = "Quỹ khẩn cấp"
            text = f"Phần dư có thể phân bổ thêm kỳ này là {format_vnd(sum(extras.values()))}."
            for gid, value in extras.items():
                text += f" {names[gid]}: thêm {format_vnd(value)}, tổng góp kỳ này {format_vnd(sum(allocations[gid].values()))}."
            if extras:
                from app.services.financial_context import financial_context
                posted = financial_context(self.db, session_id).posted_principal
                external = {g["goal_id"]: g.get("existing_savings_vnd", 0) for g in plan.goals_json}
                milestones = []
                for goal in sim.goal_projections:
                    if goal.goal_id not in extras or goal.initial_vnd is None:
                        continue
                    initial = external[goal.goal_id] + posted.get(goal.goal_id, 0)
                    monthly = sum(allocations[goal.goal_id].values())
                    months = range(MAX_MONTHS + 1)
                    index = bisect_left(months, goal.target_amount_vnd,
                        key=lambda m: future_value(initial, monthly, goal.annual_rate, m))
                    if index < len(months):
                        milestones.append(f"{goal.title} khoảng {index} tháng")
                if milestones:
                    text += " Nếu các kỳ sau tiếp tục góp cùng mức, theo lợi suất giả định: " + ", ".join(milestones) + "."
                text += " Chọn Đẩy nhanh mục tiêu hiện có ở màn Kế hoạch, xem phiếu và xác nhận."
        return ProductQAResponse(status="PRODUCT_QA", ai_explanation=text, sources=[
            AnswerSource(title="Kế hoạch đang dùng và sức góp kỳ này", location="backend/app/services/period_surplus.py", checked_on=planning_date())])

    def _period_orders(self, session_id, plan, simulation, now, mode):
        base = [DraftTransfer(product_id=a.product_id, amount_vnd=a.monthly_vnd)
                for a in simulation.allocations_by_product]
        mapping = self._goal_bucket_map(plan, simulation)
        if mode is None or simulation.stress_schedule_month is not None or (mapping is None and simulation.planned_monthly_vnd):
            return {}, mapping, base
        today = planning_date(now)
        cash = CashflowService(self.db, today=today).analyze(session_id, persist=False)
        capacity = self._withdrawal_capacity(session_id, cash, today, self.adapter.wallet_balance(session_id))
        limit = min(capacity.available_now_vnd, simulation.budget_vnd)
        extra = max(0, limit - simulation.planned_monthly_vnd)
        if not extra:
            return {}, mapping, base
        from app.services.financial_context import financial_context
        posted = financial_context(self.db, session_id).posted_principal if mode == "accelerate" else {}
        return distribute_extra(extra, mode, simulation, plan.goals_json, posted,
                                self.policy.products[ProductId.TUI_THAN_TAI].min_order_vnd)

    def create_draft(self, session_id: str, plan_id: str, *, proposal_id: str | None = None, surplus_mode: str = "reserve") -> ExecutionDraft:
        lock_session(self.db, session_id)
        plan = self._plan(session_id, plan_id)
        now = utc_now()
        pending = None
        simulation = None
        if proposal_id is not None:
            pending = get_planning_config(self.db, session_id).get("installment_proposal")
            if (not pending or pending['proposal']['proposal_id'] != proposal_id) and proposal_id.startswith('auto-'):
                fresh = self.propose_installment(session_id, persist=False)
                if fresh is not None and fresh.proposal_id == proposal_id:
                    pending = {'inputs': {'proposal_id': fresh.proposal_id,
                        'protected_goal_id': fresh.protected_goal_id, 'shock_amount_vnd': 0, 'shock_text': ''},
                        'proposal': fresh.model_dump(mode='json')}
            if not pending or pending["proposal"]["proposal_id"] != proposal_id:
                raise PlanVersionConflictError("Đề xuất đã thay đổi. Hãy mở lại bản đề xuất hiện tại.")
            _, simulation, _ = self._reviewed_installment(session_id, plan, pending, now)
        simulation = self._validate_simulation(
            session_id, plan, now=now, wallet_vnd=self.adapter.wallet_balance(session_id), simulation=simulation,
        )
        mode = surplus_mode if pending is None else None
        extras, goal_bucket_map, orders = self._period_orders(session_id, plan, simulation, now, mode)
        titles = {g["goal_id"]: g["title"] for g in plan.goals_json}
        titles[EMERGENCY_GOAL_ID] = "Quỹ khẩn cấp"
        if not orders:
            raise DomainValidationError("A zero-contribution installment cannot be executed")
        draft = ExecutionDraft(
            surplus_mode=mode, extra_allocations=[
                ExtraContribution(goal_id=gid, title=titles[gid], amount_vnd=value) for gid, value in extras.items()
            ],
            draft_id=new_id(),
            session_id=session_id,
            plan_id=plan.id,
            plan_version=plan.version,
            proposal_id=proposal_id,
            total_vnd=sum(order.amount_vnd for order in orders),
            transfers=orders,
        )
        payload = draft.model_dump(mode="json")
        if pending is not None:
            payload["installment_snapshot"] = pending
        if goal_bucket_map is not None:
            payload["goal_bucket_contributions"] = goal_bucket_map
        self.db.add(
            ExecutionDraftRecord(
                id=draft.draft_id,
                demo_session_id=session_id,
                plan_id=plan_id,
                plan_version=plan.version,
                payload_json=payload,
            )
        )
        self.db.flush()
        return draft

    def _goal_bucket_map(
        self, plan: FinancialPlan, simulation: SimulationResult,
    ) -> dict[str, dict[str, int]] | None:
        if simulation.goal_allocations:
            mapping = {
                item.goal_id: {
                    bucket.product_id.value: bucket.monthly_vnd
                    for bucket in item.buckets
                    if bucket.monthly_vnd > 0
                }
                for item in simulation.goal_allocations
                if item.buckets
            }
            if sum(v for buckets in mapping.values() for v in buckets.values()) == simulation.planned_monthly_vnd:
                return mapping
        return None

    def execute(
        self, session_id: str, plan_id: str, request: PlanExecuteRequest
    ) -> PlanExecuteResponse:
        if request.confirm is not True:
            raise DomainValidationError("Explicit Boolean confirmation is required")
        lock_session(self.db, session_id)
        record = self.db.scalar(
            select(ExecutionDraftRecord)
            .where(
                ExecutionDraftRecord.id == request.draft_id,
                ExecutionDraftRecord.demo_session_id == session_id,
                ExecutionDraftRecord.plan_id == plan_id,
            )
            .execution_options(populate_existing=True)
        )
        if record is None:
            raise ServiceNotFoundError("Draft not found for the plan and session")
        if record.executed:
            return PlanExecuteResponse.model_validate(record.receipt_json)
        plan = self._plan(session_id, plan_id)
        if plan.version != record.plan_version:
            raise PlanVersionConflictError("Draft refers to a stale plan version")
        now = utc_now()
        current_period, _, _ = self._period_context(session_id, planning_date(now))
        wallet = self.adapter.account(session_id)
        payload = dict(record.payload_json)
        pending = payload.pop("installment_snapshot", None)
        goal_bucket_contributions = payload.pop("goal_bucket_contributions", None)
        actual_contributions = None
        proposed_simulation = None
        if pending is not None:
            _, proposed_simulation, actual_contributions = self._reviewed_installment(session_id, plan, pending, now)
        simulation = self._validate_simulation(
            session_id, plan, now=now, wallet_vnd=wallet.available_balance_vnd,
            simulation=proposed_simulation,
        )
        if goal_bucket_contributions is None:
            goal_bucket_contributions = self._goal_bucket_map(plan, simulation)
        draft = ExecutionDraft.model_validate(payload)
        extras, fresh_map, orders = self._period_orders(session_id, plan, simulation, now, draft.surplus_mode)
        if draft.surplus_mode is not None and (extras != {i.goal_id: i.amount_vnd for i in draft.extra_allocations} or fresh_map != goal_bucket_contributions):
            raise PlanVersionConflictError("Tiền dư hoặc phân bổ đã đổi. Hãy mở phiếu góp mới.")
        if extras:
            actual_contributions = {gid: sum(buckets.values()) for gid, buckets in fresh_map.items()}
        expected = [(a.product_id, a.amount_vnd) for a in orders]
        if (
            draft.session_id != session_id
            or draft.plan_id != plan_id
            or draft.draft_id != record.id
            or draft.plan_version != plan.version
            or draft.total_vnd != sum(order.amount_vnd for order in orders)
            or [(t.product_id, t.amount_vnd) for t in draft.transfers] != expected
        ):
            raise PlanVersionConflictError("Draft contents differ from the saved plan")
        transfers = []
        for transfer in draft.transfers:
            bucket = self.adapter.account(session_id, transfer.product_id.value)
            tx = LedgerService.execute_transfer(
                self.db,
                session_id,
                wallet.id,
                bucket.id,
                transfer.amount_vnd,
                idempotency_key=f"plan:{plan_id}:{transfer.product_id.value}",
                memo=f"Piggy installment {plan.version}",
            )
            transfers.append(
                ExecutedTransfer(**transfer.model_dump(), transaction_id=tx.id)
            )
        receipt = PlanExecuteResponse(
            status="EXECUTED",
            draft_id=draft.draft_id,
            debited_wallet_vnd=draft.total_vnd,
            new_wallet_balance_vnd=wallet.available_balance_vnd,
            transactions=transfers,
            trace=PlannerTrace(
                tools_used=["execute_sandbox_installment"], policy_version=plan.policy_version,
                transaction_ids=[transfer.transaction_id for transfer in transfers],
            ),
            updated_buckets=[
                BucketBalance(product_id=p, balance_vnd=value)
                for p, value in sorted(self.adapter.bucket_balances(session_id).items())
            ],
        )
        if actual_contributions is None and not plan.goal_contributions_json:
            recovered = self._recover_goal_contributions(plan, simulation)
            if recovered is not None:
                plan.goal_contributions_json = recovered
        ttt_transfer_vnd = sum(
            t.amount_vnd
            for t in draft.transfers
            if t.product_id == ProductId.TUI_THAN_TAI
        )
        if ttt_transfer_vnd > 0:
            ef_goal_ids = {EMERGENCY_GOAL_ID} | {
                g["goal_id"]
                for g in (plan.goals_json or [])
                if g.get("goal_type") == "EMERGENCY"
            }
            ef_contrib_vnd = sum(
                int(v)
                for k, v in (actual_contributions or plan.goal_contributions_json or {}).items()
                if k in ef_goal_ids
            )
            non_ef_delta = max(0, ttt_transfer_vnd - ef_contrib_vnd)
            if non_ef_delta > 0:
                prev_non_ef = int(
                    get_planning_config(self.db, session_id).get("non_ef_ttt_vnd", 0)
                )
                update_planning_config(
                    self.db, session_id, non_ef_ttt_vnd=prev_non_ef + non_ef_delta
                )
        if ttt_transfer_vnd and goal_bucket_contributions:
            from app.services.expense_attribution import allocate_reserve_deposit
            deposit = goal_bucket_contributions.get(EMERGENCY_GOAL_ID, {}).get(ProductId.TUI_THAN_TAI.value, 0)
            if deposit:
                reserve_tx = next(t.transaction_id for t in transfers if t.product_id == ProductId.TUI_THAN_TAI)
                allocate_reserve_deposit(self.db, session_id, reserve_tx, min(deposit, ttt_transfer_vnd))
        record.receipt_json, record.executed, plan.status = (
            receipt.model_dump(mode="json"),
            True,
            "EXECUTED",
        )
        self.db.add(
            AuditEvent(
                demo_session_id=session_id,
                actor_type="USER",
                actor_id=session_id,
                event_type="PLAN_EXECUTED",
                entity_type="FINANCIAL_PLAN",
                entity_id=plan_id,
                created_at=now,
                metadata_json={
                    "draft_id": draft.draft_id,
                    "plan_version": plan.version,
                    "simulated_period": current_period,
                    "total_vnd": draft.total_vnd,
                    "transaction_ids": [t.transaction_id for t in transfers],
                    **({"goal_contributions": actual_contributions} if actual_contributions is not None else {}),
                    **({"goal_bucket_contributions": goal_bucket_contributions} if goal_bucket_contributions is not None else {}),
                },
            )
        )
        self.db.flush()
        return receipt

    def confirm_execution(
        self, session_id: str, plan_id: str, request: PlanExecuteRequest
    ) -> PlanExecuteResponse:
        return self.execute(session_id, plan_id, request)

    def daily_executed_vnd(self, session_id: str, *, now: datetime | None = None) -> int:
        """Sum committed first installments for the Vietnam calendar day."""
        start = datetime.combine(planning_date(now), time.min, PLANNING_TZ)
        return self._executed_vnd_between(session_id, start, start + timedelta(days=1))

    def contributed_in_period(self, session_id: str, period: int) -> int:
        events = self.db.scalars(
            select(AuditEvent.metadata_json).where(
                AuditEvent.demo_session_id == session_id,
                AuditEvent.event_type == "PLAN_EXECUTED",
            )
        )
        return sum(
            int(event["total_vnd"])
            for event in events
            if int(event.get("simulated_period", 1)) == period
        )

    def advance_period(self, session_id: str) -> AdvancePeriodResponse:
        lock_session(self.db, session_id)
        active = self.db.scalar(
            select(FinancialPlan)
            .where(FinancialPlan.demo_session_id == session_id, FinancialPlan.is_active)
            .execution_options(populate_existing=True)
        )
        if active is None:
            raise ServiceNotFoundError("Chưa có kế hoạch đang chạy để chuyển sang kỳ tiếp theo.")
        now = utc_now()
        today = planning_date(now)
        current_period, month_offset, _ = self._period_context(session_id, today)
        cashflow = CashflowService(self.db, today=today).analyze(session_id)
        require_reviewed_cashflow(cashflow)
        simulation = SimulationResult.model_validate(active.simulation_json)
        self._require_current_simulation(simulation)
        scheduled_skip = simulation.stress_schedule_month is not None and simulation.planned_monthly_vnd == 0
        if (
            active.status != "EXECUTED"
            and not _post_contribution_spending(get_planning_config(self.db, session_id), current_period)
            and cashflow.one_off_expense_vnd <= 0
            and not scheduled_skip
        ):
            raise PlanVersionConflictError("Hãy thực thi kỳ hiện tại trước khi chuyển sang tháng tiếp theo.")
        next_period = current_period + 1
        next_offset = month_offset + 1
        next_month = month_start(today, next_offset)

        # Replay the profile's regular income and bills as sandbox movements.
        # The spending limit stays conservative even when cash rounding leaves a few extra VND.
        wallet = self.adapter.account(session_id)
        clearing = self.adapter.account(session_id, "INTERNAL_SETTLEMENT")
        net = cashflow.income_stable_vnd - cashflow.expense_fixed_vnd - cashflow.expense_var_avg_vnd
        if wallet.available_balance_vnd + net < 0:
            raise PlanVersionConflictError("Ví và thu nhập kỳ mới không đủ trả chi phí định kỳ mô phỏng.")
        movements = []
        for code, label, direction, amount in (
            ("income", "Thu nhập ổn định", "INFLOW", cashflow.income_stable_vnd),
            ("fixed", "Chi cố định", "OUTFLOW", cashflow.expense_fixed_vnd),
            ("variable", "Chi sinh hoạt biến đổi", "OUTFLOW", cashflow.expense_var_avg_vnd),
        ):
            if not amount:
                continue
            source, destination = (clearing, wallet) if direction == "INFLOW" else (wallet, clearing)
            tx = LedgerService.execute_transfer(
                self.db, session_id, source.id, destination.id, amount,
                idempotency_key=f"period:{next_period}:{code}",
                memo=f"{label} mô phỏng kỳ {next_period} ({next_month:%m/%Y})",
            )
            tx.cashflow_source = "PERIOD_SETTLEMENT"
            movements.append(PeriodMovement(direction=direction, label=label, amount_vnd=amount, transaction_id=tx.id))
        credit_vnd = max(0, net)

        update_planning_config(
            self.db,
            session_id,
            simulated_period=next_period,
            simulated_month_offset=next_offset,
            installment_proposal=None,
        )
        goals = [SolverGoal.model_validate(g) for g in active.goals_json]
        contributions = active.goal_contributions_json or None
        schedule = simulation.saved_stress_plan
        scheduled_month = None
        if schedule is not None and schedule.start_period is not None:
            index = next_period - schedule.start_period + 1
            if 1 <= index <= len(schedule.monthly_schedule):
                scheduled_month = index
                simulation, contributions = apply_stress_installment(simulation, schedule, index, self.policy)
            elif simulation.stress_schedule_month is not None:
                simulation, contributions = apply_stress_installment(simulation, schedule, None, self.policy)
        # Preserve regular contributions after a one-off unless a goal or the
        # reserve would now be overfunded by copying the previous installment.
        from app.services.financial_context import financial_context
        from app.services.goal_input_evidence import months_until
        facts = financial_context(self.db, session_id)
        regular = {a.goal_id: a.planned_monthly_vnd for a in simulation.goal_allocations}
        recalc = regular.get(EMERGENCY_GOAL_ID, 0) > max(0, cashflow.emergency_fund.target_vnd - cashflow.emergency_fund.current_vnd)
        for goal in goals:
            remaining = goal.target_amount_vnd - goal.existing_savings_vnd - facts.posted_principal.get(goal.goal_id, 0)
            if regular.get(goal.goal_id, 0) > max(0, remaining):
                recalc = True
        if recalc and scheduled_month is None:
            funded_goals = facts.solver_inputs(goals)
            for goal in funded_goals:
                deadline = facts.deadlines.get(goal.goal_id)
                if deadline:
                    goal.horizon_months = months_until(next_month, deadline) or 1
            revised, contributions = PortfolioSolver(self.policy).solve_with_details(
                cashflow, funded_goals, simulation.effective_risk_level, simulation.skip_emergency_fund,
                simulation.monthly_budget_override_vnd)
            simulation = revised.model_copy(update={"saved_stress_plan": simulation.saved_stress_plan})
        saved = PlannerMemoryStore(self.db).save_plan(
            session_id,
            expected_active_plan_id=active.id,
            goals=goals,
            simulation=simulation,
            change_reason=f"Kỳ góp tháng thứ {next_period}",
            risk_level_input=active.risk_level_input,
            goal_contributions=contributions,
        )
        self.db.add(
            AuditEvent(
                demo_session_id=session_id,
                actor_type="USER",
                actor_id=session_id,
                event_type="PERIOD_ADVANCED",
                entity_type="FINANCIAL_PLAN",
                entity_id=saved.plan_id,
                created_at=now,
                metadata_json={
                    "simulated_period": next_period,
                    "simulated_month": next_month.isoformat(),
                    "credited_vnd": credit_vnd,
                },
            )
        )
        self.db.flush()
        return AdvancePeriodResponse(
            current_period=next_period,
            simulated_month=next_month,
            credited_vnd=credit_vnd, movements=movements,
            new_wallet_balance_vnd=wallet.available_balance_vnd,
            new_plan_id=saved.plan_id,
            new_plan_version=saved.version,
        )

    def apply_shock_v2(
        self, session_id: str, *, proposal_id: str | None = None,
    ) -> ReadyPlanResponse:
        lock_session(self.db, session_id)
        active = self.db.scalar(
            select(FinancialPlan)
            .where(FinancialPlan.demo_session_id == session_id, FinancialPlan.is_active)
            .execution_options(populate_existing=True)
        )
        if active is None or active.status != "DRAFT":
            raise PlanVersionConflictError("Chỉ có thể tạo bản v2 khi kỳ hiện tại chưa thực thi.")
        pending = get_planning_config(self.db, session_id).get("installment_proposal")
        if not pending:
            raise PlanVersionConflictError("Chưa có đề xuất biến cố để cập nhật kế hoạch v2.")
        proposal = InstallmentProposal.model_validate(pending["proposal"])
        if proposal_id is not None and proposal.proposal_id != proposal_id:
            raise PlanVersionConflictError("Đề xuất đã thay đổi; vui lòng thử lại.")
        now = utc_now()
        period, _, _ = self._period_context(session_id, planning_date(now))
        if _post_contribution_spending(get_planning_config(self.db, session_id), period):
            raise PlanVersionConflictError("Kỳ này đã góp. Hãy cập nhật kế hoạch qua trò chuyện với Piggy.")
        self._reviewed_installment(session_id, active, pending, now)

        goals = [SolverGoal.model_validate(g) for g in active.goals_json]
        changes_by_id = {c.goal_id: c for c in proposal.changes}
        updated_goals: list[SolverGoal] = []
        changed_notes: list[str] = []
        for goal in goals:
            change = changes_by_id.get(goal.goal_id)
            if (
                change is not None
                and goal.goal_id != proposal.protected_goal_id
                and change.previous_vnd > change.proposed_vnd
            ):
                shortfall = change.previous_vnd - change.proposed_vnd
                extra_months = max(1, (shortfall + max(1, change.previous_vnd) - 1) // max(1, change.previous_vnd))
                new_horizon = min(1200, goal.horizon_months + extra_months)
                updated_goals.append(goal.model_copy(update={"horizon_months": new_horizon}))
                changed_notes.append(
                    f"«{goal.title}» điều chỉnh từ {goal.horizon_months} lên {new_horizon} tháng"
                )
            else:
                updated_goals.append(goal)

        today = planning_date(utc_now())
        cashflow = CashflowService(self.db, today=today).analyze(session_id)
        require_reviewed_cashflow(cashflow)
        capped_risk = min(active.risk_level_input, get_session_suitability_cap(self.db, session_id))
        before_sim = SimulationResult.model_validate(active.simulation_json)
        simulation, contributions = PortfolioSolver(self.policy).solve_with_details(
            cashflow,
            updated_goals,
            capped_risk,
            before_sim.skip_emergency_fund,
            before_sim.monthly_budget_override_vnd,
        )
        simulation.trace = PlannerTrace(
            tools_used=["analyze_cashflow_and_leaks", "estimate_and_solve_portfolio"],
            policy_version=self.policy.version,
        )
        saved = PlannerMemoryStore(self.db).save_plan(
            session_id,
            expected_active_plan_id=active.id,
            goals=updated_goals,
            simulation=simulation,
            change_reason="Cập nhật bản kế hoạch v2 bù phần hụt sau biến cố kỳ này",
            risk_level_input=active.risk_level_input,
            goal_contributions=contributions,
        )
        update_planning_config(self.db, session_id, installment_proposal=None)
        self.propose_installment(
            session_id, protected_goal_id=proposal.protected_goal_id,
        )
        if changed_notes:
            explanation = (
                f"Đã cập nhật kế hoạch v{saved.version} cho các tháng sau: "
                + "; ".join(changed_notes)
                + f" (mức góp dài hạn {format_vnd(simulation.planned_monthly_vnd)}/tháng)."
            )
        else:
            explanation = (
                f"Đã lưu kế hoạch v{saved.version} với mức góp dài hạn "
                f"{format_vnd(simulation.planned_monthly_vnd)}/tháng."
            )
        self.db.flush()
        return ReadyPlanResponse(
            status="READY",
            plan_id=saved.plan_id,
            ai_explanation=explanation,
            **simulation.model_dump(),
        )

    def _executed_vnd_between(
        self, session_id: str, start: datetime, end: datetime
    ) -> int:
        # PLAN_EXECUTED is written atomically with the ledger and receipt.
        events = self.db.scalars(
            select(AuditEvent.metadata_json).where(
                AuditEvent.demo_session_id == session_id,
                AuditEvent.event_type == "PLAN_EXECUTED",
                AuditEvent.created_at >= start.astimezone(UTC),
                AuditEvent.created_at < end.astimezone(UTC),
            )
        )
        return sum(event["total_vnd"] for event in events)

    def state(self, session_id: str, *, include_withdrawal_capacity: bool = False) -> PlannerStateResponse:
        # Read-only view; money commands take the existing session lock separately.
        if self.db.get(DemoSession, session_id) is None:
            raise ServiceNotFoundError("Sandbox session not found")
        active = self.db.scalar(
            select(FinancialPlan).where(
                FinancialPlan.demo_session_id == session_id, FinancialPlan.is_active
            )
        )
        state = None
        if active:
            simulation = SimulationResult.model_validate(active.simulation_json)
            if simulation.trace is None:
                simulation.trace = PlannerTrace(policy_version=active.policy_version)
            state = ActivePlanState(
                plan_id=active.id,
                version=active.version,
                status=active.status,
                simulation=simulation,
                progress_ratio=self._progress(session_id, active),
                goals=[SolverGoal.model_validate(goal) for goal in active.goals_json],
                requested_risk_level=active.risk_level_input,
            )
        wallet_vnd = self.adapter.wallet_balance(session_id)
        now = utc_now()
        today = planning_date(now)
        current_period, _, active_period_month = self._period_context(session_id, today)
        consent = self.db.scalar(select(ConsentRecord).where(
            ConsentRecord.demo_session_id == session_id, ConsentRecord.purpose == "PLANNING",
        ))
        config = (consent.configuration_json or {}) if consent is not None else {}
        contributed_vnd = self.contributed_in_period(session_id, current_period) if active else 0
        spending = _post_contribution_spending(config, current_period)
        capacity = None
        period_budget = None
        if include_withdrawal_capacity and state is not None:
            try:
                current = CashflowService(self.db, today=today).analyze(session_id, persist=False)
            except CashflowNotConfiguredError:
                pass
            else:
                period_budget = current.period_budget_vnd
                if not spending and state.status == "DRAFT":
                    capacity = self._withdrawal_capacity(session_id, current, today, wallet_vnd)
        session = self.db.get(DemoSession, session_id)
        pending = config.get("installment_proposal") or {}
        proposal = pending.get("proposal")
        if not state or state.status != "DRAFT" or spending or not proposal or (
            proposal["plan_id"] != state.plan_id or proposal["month"] != active_period_month.isoformat()
        ):
            proposal = None
        if (
            include_withdrawal_capacity
            and state is not None
            and state.status == "DRAFT"
            and proposal is None
            and capacity is not None
            and capacity.available_now_vnd < state.simulation.planned_monthly_vnd
        ):
            auto_prop = self.propose_installment(session_id, persist=False)
            if auto_prop is not None:
                proposal = auto_prop.model_dump(mode="json")
        persona = session.seed_scenario if session and session.seed_scenario != "custom" else None
        source = None
        if config.get("manual") is not None:
            source = "MANUAL"
        elif consent is not None and consent.granted:
            source = "CSV" if config.get("import_batch") else "PERSONA" if persona else "WALLET"
        bucket_balances = self.adapter.bucket_balances(session_id)
        executed_periods, goal_progress, bucket_breakdowns = self._two_way_tracking(
            session_id, active, bucket_balances,
        )
        return PlannerStateResponse(
            session_id=session_id,
            wallet_balance_vnd=wallet_vnd,
            buckets=[
                BucketBalance(product_id=p, balance_vnd=value)
                for p, value in sorted(bucket_balances.items())
            ],
            active_plan=state,
            withdrawal_capacity=capacity,
            installment_proposal=proposal,
            cashflow_source=source,
            cashflow_persona_id=persona,
            has_wallet_activity=bool(persona or self.db.scalar(
                select(Transaction.id).where(Transaction.demo_session_id == session_id).limit(1)
            )),
            ai_categorization_granted=bool(consent and consent.granted and config.get("cashflow_ai_consent")),
            current_period=current_period,
            current_period_contributed_vnd=contributed_vnd,
            post_contribution_spending_vnd=spending,
            period_budget_vnd=period_budget,
            executed_periods=executed_periods,
            simulated_month=active_period_month,
            goal_progress=goal_progress,
            bucket_breakdowns=bucket_breakdowns,
        )

    def _two_way_tracking(
        self,
        session_id: str,
        active: FinancialPlan | None,
        bucket_balances: dict[ProductId, int],
    ) -> tuple[int, list[GoalProgressItem], list[BucketGoalBreakdown]]:
        executed_rows = self.db.execute(
            select(FinancialPlan, ExecutionDraftRecord)
            .join(
                ExecutionDraftRecord, ExecutionDraftRecord.plan_id == FinancialPlan.id
            )
            .where(
                FinancialPlan.demo_session_id == session_id,
                ExecutionDraftRecord.executed,
            )
        ).all()
        executed_periods = len(executed_rows)
        if active is None:
            breakdowns = [
                BucketGoalBreakdown(
                    product_id=p,
                    name=self.policy.products[p].name,
                    total_balance_vnd=value,
                    is_fund_group=p in FUND_GROUP_IDS,
                    partner_handoff_note=FUND_PARTNER_NOTE if p in FUND_GROUP_IDS else None,
                    goal_shares=(
                        [BucketGoalShare(goal_id=EMERGENCY_GOAL_ID, title="Quỹ khẩn cấp / Dự phòng ban đầu", balance_vnd=value)]
                        if p == ProductId.TUI_THAN_TAI and value > 0
                        else []
                    ),
                )
                for p, value in sorted(bucket_balances.items())
            ]
            return executed_periods, [], breakdowns

        goals = {goal["goal_id"]: goal for goal in active.goals_json}
        contributed = dict.fromkeys(goals, 0)
        goal_bucket_totals: dict[str, dict[ProductId, int]] = {gid: {} for gid in goals}

        for plan, draft in executed_rows:
            if not goals.keys() & {goal["goal_id"] for goal in plan.goals_json}:
                continue
            sim = SimulationResult.model_validate(plan.simulation_json)
            contributions = (
                plan.goal_contributions_json
                or self._recover_goal_contributions(plan, sim)
                or {}
            )
            if snapshot := draft.payload_json.get("installment_snapshot"):
                contributions = {
                    change["goal_id"]: change["proposed_vnd"]
                    for change in snapshot["proposal"]["changes"]
                }
            if draft.payload_json.get("extra_allocations"):
                contributions = {gid: sum(buckets.values()) for gid, buckets in draft.payload_json["goal_bucket_contributions"].items()}
            for goal_id in goals:
                contributed[goal_id] += contributions.get(goal_id, 0)

            gb_map = draft.payload_json.get("goal_bucket_contributions") or self._goal_bucket_map(plan, sim)
            if gb_map is not None:
                for goal_id in goals:
                    for p_str, amt in (gb_map.get(goal_id) or {}).items():
                        if amt > 0:
                            pid = ProductId(p_str)
                            goal_bucket_totals[goal_id][pid] = goal_bucket_totals[goal_id].get(pid, 0) + int(amt)
            else:
                # Fallback proportional attribution for legacy drafts without stored goal_bucket_contributions
                total_tx = sum(t["amount_vnd"] for t in draft.payload_json.get("transfers", []))
                if total_tx > 0:
                    for goal_id in goals:
                        g_amt = contributions.get(goal_id, 0)
                        if g_amt <= 0:
                            continue
                        assigned = 0
                        transfers = draft.payload_json.get("transfers", [])
                        for idx, t in enumerate(transfers):
                            pid = ProductId(t["product_id"])
                            share = (g_amt - assigned) if idx == len(transfers) - 1 else (g_amt * t["amount_vnd"]) // total_tx
                            assigned += share
                            if share > 0:
                                goal_bucket_totals[goal_id][pid] = goal_bucket_totals[goal_id].get(pid, 0) + share

        active_sim = SimulationResult.model_validate(active.simulation_json)
        planned_by_goal = {ga.goal_id: ga.planned_monthly_vnd for ga in active_sim.goal_allocations}
        completion_by_goal = {gp.goal_id: gp.expected_completion_month for gp in active_sim.goal_projections}
        if not planned_by_goal and active.goal_contributions_json:
            planned_by_goal = dict(active.goal_contributions_json)

        goal_progress: list[GoalProgressItem] = []
        for goal_dict in active.goals_json:
            gid = goal_dict["goal_id"]
            target = goal_dict["target_amount_vnd"]
            existing = goal_dict.get("existing_savings_vnd", 0)
            contrib = contributed.get(gid, 0)
            total_funded = existing + contrib
            goal_progress.append(
                GoalProgressItem(
                    goal_id=gid,
                    title=goal_dict["title"],
                    target_amount_vnd=target,
                    existing_savings_vnd=existing,
                    contributed_vnd=contrib,
                    total_funded_vnd=total_funded,
                    progress_ratio=min(1.0, total_funded / target) if target > 0 else 1.0,
                    horizon_months=goal_dict["horizon_months"],
                    expected_completion_month=completion_by_goal.get(gid),
                    planned_monthly_vnd=planned_by_goal.get(gid, 0),
                    buckets=[
                        GoalBucketBalance(
                            product_id=pid,
                            product_name=self.policy.products[pid].name,
                            balance_vnd=bal,
                        )
                        for pid, bal in sorted(goal_bucket_totals[gid].items())
                    ],
                )
            )

        relevant_products = sorted(
            set(bucket_balances.keys())
            | {a.product_id for a in active_sim.allocations_by_product},
            key=lambda p: p.value,
        )
        bucket_breakdowns: list[BucketGoalBreakdown] = []
        for pid in relevant_products:
            total_bal = bucket_balances.get(pid, 0)
            shares = [
                BucketGoalShare(
                    goal_id=goal_dict["goal_id"],
                    title=goal_dict["title"],
                    balance_vnd=goal_bucket_totals[goal_dict["goal_id"]].get(pid, 0),
                )
                for goal_dict in active.goals_json
                if goal_bucket_totals[goal_dict["goal_id"]].get(pid, 0) > 0
            ]
            attributed = sum(s.balance_vnd for s in shares)
            if total_bal > attributed:
                rem = total_bal - attributed
                if pid == ProductId.TUI_THAN_TAI:
                    shares.append(BucketGoalShare(
                        goal_id=EMERGENCY_GOAL_ID,
                        title="Quỹ khẩn cấp / Dự phòng ban đầu",
                        balance_vnd=rem,
                    ))
                else:
                    shares.append(BucketGoalShare(
                        goal_id="__other__",
                        title="Số dư kỳ trước / khác",
                        balance_vnd=rem,
                    ))
            is_fund = pid in FUND_GROUP_IDS
            bucket_breakdowns.append(
                BucketGoalBreakdown(
                    product_id=pid,
                    name=self.policy.products[pid].name,
                    total_balance_vnd=total_bal,
                    is_fund_group=is_fund,
                    partner_handoff_note=FUND_PARTNER_NOTE if is_fund else None,
                    goal_shares=shares,
                )
            )
        return executed_periods, goal_progress, bucket_breakdowns

    def _recover_goal_contributions(
        self, plan: FinancialPlan, simulation: SimulationResult
    ) -> dict[str, int] | None:
        if simulation.requires_legacy_recalculation or plan.policy_version != self.policy.version:
            return None
        goals = [SolverGoal.model_validate(goal) for goal in plan.goals_json]
        return PortfolioSolver(self.policy).recover_goal_contributions(
            goals, simulation
        )

    def _progress(self, session_id: str, active: FinancialPlan) -> float | None:
        goals = {goal["goal_id"]: goal for goal in active.goals_json}
        contributed = dict.fromkeys(goals, 0)
        for plan, draft in self.db.execute(
            select(FinancialPlan, ExecutionDraftRecord)
            .join(
                ExecutionDraftRecord, ExecutionDraftRecord.plan_id == FinancialPlan.id
            )
            .where(
                FinancialPlan.demo_session_id == session_id,
                ExecutionDraftRecord.executed,
            )
        ):
            if not goals.keys() & {goal["goal_id"] for goal in plan.goals_json}:
                continue
            contributions = (
                plan.goal_contributions_json
                or self._recover_goal_contributions(
                    plan, SimulationResult.model_validate(plan.simulation_json)
                )
            )
            if snapshot := draft.payload_json.get("installment_snapshot"):
                contributions = {
                    change["goal_id"]: change["proposed_vnd"] for change in snapshot["proposal"]["changes"]
                }
            if draft.payload_json.get("extra_allocations"):
                contributions = {gid: sum(buckets.values()) for gid, buckets in draft.payload_json["goal_bucket_contributions"].items()}
            if contributions is None:
                return None
            for goal_id in goals:
                contributed[goal_id] += contributions.get(goal_id, 0)
        funded = sum(
            min(
                goal["target_amount_vnd"],
                goal["existing_savings_vnd"] + contributed[goal_id],
            )
            for goal_id, goal in goals.items()
        )
        return (
            funded / sum(goal["target_amount_vnd"] for goal in goals.values())
            if goals
            else None
        )
