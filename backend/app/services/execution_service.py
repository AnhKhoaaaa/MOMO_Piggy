"""Persisted execution drafts and exactly-once first installments."""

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
    BucketBalance,
    CashflowAnalyzeResponse,
    DraftTransfer,
    ExecutedTransfer,
    ExecutionDraft,
    InstallmentChange,
    InstallmentProposal,
    PlanExecuteRequest,
    PlanExecuteResponse,
    PlannerStateResponse,
    PlannerTrace,
    ProductId,
    SimulationResult,
    SolverGoal,
    WithdrawalCapacity,
)
from app.services.cashflow_schedule import withdrawal_capacity
from app.services.cashflow_service import CashflowService
from app.services.errors import DomainValidationError
from app.services.grounding_validator import ground_explanation
from app.services.ledger_service import (
    InsufficientFundsError,
    LedgerService,
    ServiceNotFoundError,
    lock_session,
)
from app.services.planner_contracts import (
    CashflowNotConfiguredError,
    PlanVersionConflictError,
)
from app.services.policy_loader import load_policy
from app.services.portfolio_solver import EMERGENCY_GOAL_ID, PortfolioSolver
from app.services.sandbox_adapter import (
    PLANNING_TZ,
    SandboxAdapter,
    get_planning_config,
    month_start,
    planning_date,
    update_planning_config,
)
from app.services.suitability_service import get_session_suitability_cap


class WithdrawalScheduleConflict(PlanVersionConflictError):
    """The installment would leave too little money for confirmed bills."""


class ExecutionService:
    def __init__(self, db: Session):
        self.db, self.adapter, self.policy = db, SandboxAdapter(db), load_policy()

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
        if plan.policy_version != self.policy.version:
            raise PlanVersionConflictError("Policy changed; regenerate the plan")
        suitability_cap = get_session_suitability_cap(self.db, session_id)
        if simulation.effective_risk_level > suitability_cap:
            raise PlanVersionConflictError("Suitability changed; regenerate the plan")
        if simulation.planned_monthly_vnd == 0:
            raise DomainValidationError("A zero-contribution plan cannot be executed")
        today = planning_date(now)
        current = CashflowService(self.db, today=today).analyze(session_id)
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
        ef_short = (
            current.emergency_fund.current_vnd
            < current.emergency_fund.target_vnd
        )
        for allocation in simulation.allocations_by_product:
            product = self.policy.products[allocation.product_id]
            if allocation.monthly_vnd < product.min_order_vnd:
                raise DomainValidationError(
                    "Transfer is below the product minimum order"
                )
            if ef_short and product.group not in (
                "LIQUIDITY",
                "SAVINGS_SHORT",
                "SAVINGS_MED",
            ):
                raise PlanVersionConflictError(
                    "Emergency fund protection changed; regenerate plan"
                )
        return simulation

    def _withdrawal_capacity(
        self, session_id: str, current: CashflowAnalyzeResponse, today: date, wallet_vnd: int,
    ) -> WithdrawalCapacity:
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
        before = SimulationResult.model_validate(plan.simulation_json)
        old = plan.goal_contributions_json or self._recover_goal_contributions(plan, before)
        if old is None or plan.policy_version != self.policy.version:
            return None
        service = CashflowService(self.db, today=today)
        current = service.analyze(session_id)
        scenario = current
        if inputs["shock_amount_vnd"]:
            scenario = service.analyze(
                session_id, shock_amount_vnd=inputs["shock_amount_vnd"], shock_text=inputs["shock_text"],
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
        proposal = InstallmentProposal(
            proposal_id=inputs["proposal_id"], plan_id=plan.id, plan_version=plan.version,
            month=month_start(today), protected_goal_id=inputs["protected_goal_id"],
            previous_total_vnd=before.planned_monthly_vnd, proposed_total_vnd=revised.planned_monthly_vnd,
            available_now_vnd=capacity.available_now_vnd,
            changes=[
                InstallmentChange(goal_id=goal_id, title=title, previous_vnd=old.get(goal_id, 0),
                                  proposed_vnd=contributions.get(goal_id, 0))
                for goal_id, title in titles.items() if goal_id in old or goal_id in contributions
            ],
        )
        return proposal, revised, contributions

    def propose_installment(
        self, session_id: str, *, protected_goal_id: str | None = None,
        shock_amount_vnd: int = 0, shock_text: str = "",
    ) -> InstallmentProposal | None:
        lock_session(self.db, session_id)
        now = utc_now()
        plan = self.db.scalar(select(FinancialPlan).where(
            FinancialPlan.demo_session_id == session_id, FinancialPlan.is_active,
            FinancialPlan.status == "DRAFT",
        ))
        if plan is None:
            return None
        pending = get_planning_config(self.db, session_id).get("installment_proposal") or {}
        previous = pending.get("proposal", {})
        if previous.get("plan_id") == plan.id and previous.get("month") == month_start(planning_date(now)).isoformat():
            protected_goal_id = protected_goal_id or previous.get("protected_goal_id")
        if protected_goal_id is None:
            high = [goal["goal_id"] for goal in plan.goals_json if goal.get("priority") == "HIGH"]
            protected_goal_id = high[0] if len(high) == 1 else None
        inputs = {
            "proposal_id": new_id(), "protected_goal_id": protected_goal_id,
            "shock_amount_vnd": shock_amount_vnd, "shock_text": shock_text,
        }
        result = self._installment_scenario(session_id, plan, inputs, now)
        if result is None:
            return None
        proposal, _, _ = result
        update_planning_config(self.db, session_id, installment_proposal={
            "inputs": inputs, "proposal": proposal.model_dump(mode="json"),
        })
        return proposal

    def _reviewed_installment(self, session_id, plan, pending, now):
        if pending["proposal"]["month"] != month_start(planning_date(now)).isoformat():
            raise PlanVersionConflictError("Đề xuất đã qua kỳ góp. Hãy yêu cầu Piggy tính lại.")
        result = self._installment_scenario(session_id, plan, pending["inputs"], now)
        if result is None or result[0].model_dump(mode="json") != pending["proposal"]:
            raise PlanVersionConflictError("Hạn mức hoặc kế hoạch đã thay đổi. Hãy yêu cầu Piggy tính lại.")
        return result

    def create_draft(self, session_id: str, plan_id: str, *, proposal_id: str | None = None) -> ExecutionDraft:
        lock_session(self.db, session_id)
        plan = self._plan(session_id, plan_id)
        now = utc_now()
        pending = None
        simulation = None
        if proposal_id is not None:
            pending = get_planning_config(self.db, session_id).get("installment_proposal")
            if not pending or pending["proposal"]["proposal_id"] != proposal_id:
                raise PlanVersionConflictError("Đề xuất đã thay đổi. Hãy mở lại bản đề xuất hiện tại.")
            _, simulation, _ = self._reviewed_installment(session_id, plan, pending, now)
        simulation = self._validate_simulation(
            session_id, plan, now=now, wallet_vnd=self.adapter.wallet_balance(session_id), simulation=simulation,
        )
        draft = ExecutionDraft(
            draft_id=new_id(),
            session_id=session_id,
            plan_id=plan.id,
            plan_version=plan.version,
            proposal_id=proposal_id,
            total_vnd=simulation.planned_monthly_vnd,
            transfers=[
                DraftTransfer(product_id=a.product_id, amount_vnd=a.monthly_vnd)
                for a in simulation.allocations_by_product
            ],
        )
        payload = draft.model_dump(mode="json")
        if pending is not None:
            payload["installment_snapshot"] = pending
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
        wallet = self.adapter.account(session_id)
        payload = dict(record.payload_json)
        pending = payload.pop("installment_snapshot", None)
        actual_contributions = None
        proposed_simulation = None
        if pending is not None:
            _, proposed_simulation, actual_contributions = self._reviewed_installment(session_id, plan, pending, now)
        simulation = self._validate_simulation(
            session_id, plan, now=now, wallet_vnd=wallet.available_balance_vnd,
            simulation=proposed_simulation,
        )
        draft = ExecutionDraft.model_validate(payload)
        expected = [
            (a.product_id, a.monthly_vnd) for a in simulation.allocations_by_product
        ]
        if (
            draft.session_id != session_id
            or draft.plan_id != plan_id
            or draft.draft_id != record.id
            or draft.plan_version != plan.version
            or draft.total_vnd != simulation.planned_monthly_vnd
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
                    "total_vnd": draft.total_vnd,
                    "transaction_ids": [t.transaction_id for t in transfers],
                    **({"goal_contributions": actual_contributions} if actual_contributions is not None else {}),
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
        # Share the writer lock so wallet, buckets, plan and progress form one view.
        lock_session(self.db, session_id)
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
        capacity = None
        if include_withdrawal_capacity and state is not None and state.status == "DRAFT":
            today = planning_date(utc_now())
            try:
                current = CashflowService(self.db, today=today).analyze(session_id)
            except CashflowNotConfiguredError:
                pass
            else:
                capacity = self._withdrawal_capacity(session_id, current, today, wallet_vnd)
        consent = self.db.scalar(select(ConsentRecord).where(
            ConsentRecord.demo_session_id == session_id, ConsentRecord.purpose == "PLANNING",
        ))
        config = (consent.configuration_json or {}) if consent is not None else {}
        session = self.db.get(DemoSession, session_id)
        pending = config.get("installment_proposal") or {}
        proposal = pending.get("proposal")
        if not state or state.status != "DRAFT" or not proposal or (
            proposal["plan_id"] != state.plan_id or proposal["month"] != month_start(planning_date()).isoformat()
        ):
            proposal = None
        persona = session.seed_scenario if session and session.seed_scenario != "custom" else None
        source = None
        if config.get("manual") is not None:
            source = "MANUAL"
        elif consent is not None and consent.granted:
            source = "CSV" if config.get("import_batch") else "PERSONA" if persona else "WALLET"
        return PlannerStateResponse(
            session_id=session_id,
            wallet_balance_vnd=wallet_vnd,
            buckets=[
                BucketBalance(product_id=p, balance_vnd=value)
                for p, value in sorted(self.adapter.bucket_balances(session_id).items())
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
        )

    def _recover_goal_contributions(
        self, plan: FinancialPlan, simulation: SimulationResult
    ) -> dict[str, int] | None:
        if plan.policy_version != self.policy.version:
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
