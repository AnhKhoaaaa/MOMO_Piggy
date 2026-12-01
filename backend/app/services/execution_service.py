"""Persisted execution drafts and exactly-once first installments."""

from datetime import UTC, datetime, time, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.base import new_id
from app.models import AuditEvent, ExecutionDraftRecord, FinancialPlan
from app.schemas.planner import (
    ActivePlanState,
    BucketBalance,
    DraftTransfer,
    ExecutedTransfer,
    ExecutionDraft,
    PlanExecuteRequest,
    PlanExecuteResponse,
    PlannerStateResponse,
    ProductId,
    SimulationResult,
    SolverGoal,
)
from app.services.grounding_validator import ground_explanation
from app.services.cashflow_service import CashflowService
from app.services.errors import DomainValidationError
from app.services.ledger_service import (
    InsufficientFundsError,
    LedgerService,
    ServiceNotFoundError,
    lock_session,
)
from app.services.planner_contracts import PlanVersionConflictError
from app.services.policy_loader import load_policy
from app.services.portfolio_solver import EMERGENCY_GOAL_ID, PortfolioSolver
from app.services.sandbox_adapter import (
    PLANNING_TZ,
    SandboxAdapter,
    get_planning_config,
    planning_date,
    update_planning_config,
)
from app.services.suitability_service import get_session_suitability_cap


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
        self, session_id: str, plan: FinancialPlan
    ) -> SimulationResult:
        simulation = SimulationResult.model_validate(plan.simulation_json)
        if plan.policy_version != self.policy.version:
            raise PlanVersionConflictError("Policy changed; regenerate the plan")
        suitability_cap = get_session_suitability_cap(self.db, session_id)
        if suitability_cap is not None and simulation.effective_risk_level > suitability_cap:
            raise PlanVersionConflictError("Suitability changed; regenerate the plan")
        if simulation.planned_monthly_vnd == 0:
            raise DomainValidationError("A zero-contribution plan cannot be executed")
        if simulation.funding_schedule:
            if simulation.funding_schedule.current_month != planning_date().replace(day=1):
                raise PlanVersionConflictError("Installment month changed; review the schedule again")
            current = CashflowService(self.db).analyze(session_id)
            if simulation.planned_monthly_vnd + self.monthly_executed_vnd(session_id) > current.safe_surplus_vnd:
                raise PlanVersionConflictError("This month's contribution capacity changed; review again")
            regular = current.regular_safe_surplus_vnd if current.regular_safe_surplus_vnd is not None else max(0, current.income_stable_vnd - current.expense_fixed_vnd - current.expense_var_avg_vnd)
            if simulation.funding_schedule.subsequent_budget_vnd > regular:
                raise PlanVersionConflictError("Future cashflow changed; review again")
        current = CashflowService(self.db).analyze(session_id)
        if simulation.planned_monthly_vnd > current.safe_surplus_vnd:
            raise PlanVersionConflictError(
                "Cashflow changed; recompute the plan before executing"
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

    def create_draft(self, session_id: str, plan_id: str) -> ExecutionDraft:
        lock_session(self.db, session_id)
        plan = self._plan(session_id, plan_id)
        simulation = self._validate_simulation(session_id, plan)
        draft = ExecutionDraft(
            draft_id=new_id(),
            session_id=session_id,
            plan_id=plan.id,
            plan_version=plan.version,
            total_vnd=simulation.planned_monthly_vnd,
            transfers=[
                DraftTransfer(product_id=a.product_id, amount_vnd=a.monthly_vnd)
                for a in simulation.allocations_by_product
            ],
        )
        self.db.add(
            ExecutionDraftRecord(
                id=draft.draft_id,
                demo_session_id=session_id,
                plan_id=plan_id,
                plan_version=plan.version,
                payload_json=draft.model_dump(mode="json"),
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
        simulation = self._validate_simulation(session_id, plan)
        draft = ExecutionDraft.model_validate(record.payload_json)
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
        wallet = self.adapter.account(session_id)
        if wallet.available_balance_vnd < draft.total_vnd:
            raise InsufficientFundsError(
                "Wallet does not cover the full first installment"
            )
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
            updated_buckets=[
                BucketBalance(product_id=p, balance_vnd=value)
                for p, value in sorted(self.adapter.bucket_balances(session_id).items())
            ],
        )
        if not plan.goal_contributions_json:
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
                for k, v in (plan.goal_contributions_json or {}).items()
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
                metadata_json={
                    "draft_id": draft.draft_id,
                    "plan_version": plan.version,
                    "total_vnd": draft.total_vnd,
                    "transaction_ids": [t.transaction_id for t in transfers],
                },
            )
        )
        self.db.flush()
        return receipt

    def confirm_execution(
        self, session_id: str, plan_id: str, request: PlanExecuteRequest
    ) -> PlanExecuteResponse:
        return self.execute(session_id, plan_id, request)

    def monthly_executed_vnd(self, session_id: str) -> int:
        today = planning_date()
        start = datetime.combine(today.replace(day=1), time.min, PLANNING_TZ).astimezone(UTC)
        next_month = (today.replace(day=28) + timedelta(days=4)).replace(day=1)
        end = datetime.combine(next_month, time.min, PLANNING_TZ).astimezone(UTC)
        events = self.db.scalars(select(AuditEvent.metadata_json).where(
            AuditEvent.demo_session_id == session_id, AuditEvent.event_type == "PLAN_EXECUTED",
            AuditEvent.created_at >= start, AuditEvent.created_at < end))
        return sum(event["total_vnd"] for event in events)

    def daily_executed_vnd(self, session_id: str, *, now: datetime | None = None) -> int:
        """Sum committed first installments for the Vietnam calendar day."""
        start = datetime.combine(planning_date(now), time.min, PLANNING_TZ).astimezone(UTC)
        end = start + timedelta(days=1)
        events = self.db.scalars(
            select(AuditEvent.metadata_json).where(
                AuditEvent.demo_session_id == session_id,
                AuditEvent.event_type == "PLAN_EXECUTED",
                AuditEvent.created_at >= start,
                AuditEvent.created_at < end,
            )
        )
        return sum(event["total_vnd"] for event in events)

    def state(self, session_id: str) -> PlannerStateResponse:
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
            state = ActivePlanState(
                plan_id=active.id,
                version=active.version,
                status=active.status,
                simulation=simulation,
                progress_ratio=self._progress(session_id, active),
                goals=[SolverGoal.model_validate(goal) for goal in active.goals_json],
            )
        config = get_planning_config(self.db, session_id)
        pending_review = config.get("plan_review_pending", {}).get("review") if config.get("plan_review_pending") else None
        return PlannerStateResponse(
            protected_goal_ids=config.get("protected_goal_ids", []),
            plan_review=pending_review if pending_review and active and pending_review["plan_id"] == active.id else None,
            session_id=session_id,
            wallet_balance_vnd=self.adapter.wallet_balance(session_id),
            buckets=[
                BucketBalance(product_id=p, balance_vnd=value)
                for p, value in sorted(self.adapter.bucket_balances(session_id).items())
            ],
            active_plan=state,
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

    def contributed_principal(self, session_id: str, active: FinancialPlan) -> dict[str, int] | None:
        goals = {goal["goal_id"]: goal for goal in active.goals_json}
        contributed = dict.fromkeys(goals, 0)
        for plan in self.db.scalars(
            select(FinancialPlan)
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
            if contributions is None:
                return None
            for goal_id in goals:
                contributed[goal_id] += contributions.get(goal_id, 0)
        return contributed

    def _progress(self, session_id: str, active: FinancialPlan) -> float | None:
        goals = {goal["goal_id"]: goal for goal in active.goals_json}
        contributed = self.contributed_principal(session_id, active)
        if contributed is None:
            return None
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
