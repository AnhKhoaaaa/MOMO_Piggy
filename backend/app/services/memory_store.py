"""Transactional persistence consumed by Dev B's PlannerMemoryStore protocol."""

import json
from datetime import date, timedelta

from pydantic import TypeAdapter, ValidationError
from sqlalchemy import func, select, or_, and_
from sqlalchemy.orm import Session

from app.database.base import utc_now
from app.models import ChatMessage as MessageRecord
from app.models import ConsentRecord, FinancialPlan
from app.schemas.planner import (
    AgentMemoryContext,
    ChatMessage,
    PendingClarification,
    PlanMemoryContext,
    RiskLevel,
    SimulationResult,
    SolverGoal,
)
from app.services.errors import DomainValidationError
from app.services.ledger_service import lock_session, require_vnd
from app.services.planner_contracts import PlanVersionConflictError
from app.services.policy_loader import load_policy
from app.services.portfolio_solver import EMERGENCY_GOAL_ID
from app.services.sandbox_adapter import SandboxAdapter


class PlannerMemoryStore:
    def __init__(self, db: Session):
        self.db = db

    def save_plan(
        self,
        session_id: str,
        *,
        expected_active_plan_id: str | None,
        goals: list[SolverGoal],
        simulation: SimulationResult,
        change_reason: str | None = None,
        risk_level_input: int | None = None,
        goal_contributions: dict[str, int] | None = None,
        preserve_goal_deadlines: bool = False,
        installment_origin: date | None = None,
    ) -> PlanMemoryContext:
        goal_ids = {g.goal_id for g in goals}
        if not goals or len(goal_ids) != len(goals) or EMERGENCY_GOAL_ID in goal_ids:
            raise DomainValidationError(
                "Plan goals must be nonempty and uniquely identified by user goal IDs"
            )
        try:
            input_risk = TypeAdapter(RiskLevel).validate_python(
                simulation.effective_risk_level
                if risk_level_input is None
                else risk_level_input
            )
        except ValidationError as exc:
            raise DomainValidationError(
                "Risk level must be an integer between 1 and 5"
            ) from exc
        if goal_contributions is not None:
            if set(goal_contributions) - (goal_ids | {EMERGENCY_GOAL_ID}):
                raise DomainValidationError("Unknown goal contribution identity")
            for amount in goal_contributions.values():
                require_vnd(amount)
            if sum(goal_contributions.values()) != simulation.planned_monthly_vnd:
                raise DomainValidationError(
                    "Goal contributions must equal the planned installment"
                )
        from app.services.turn_transaction import begin_turn_write
        begin_turn_write(self.db, session_id)
        lock_session(self.db, session_id)
        active = self.db.scalar(
            select(FinancialPlan)
            .where(FinancialPlan.demo_session_id == session_id, FinancialPlan.is_active)
            .execution_options(populate_existing=True)
        )
        if (active.id if active else None) != expected_active_plan_id:
            raise PlanVersionConflictError("Active plan changed; reload before saving")
        version = (
            self.db.scalar(
                select(func.max(FinancialPlan.version)).where(
                    FinancialPlan.demo_session_id == session_id
                )
            )
            or 0
        ) + 1
        parent = active.id if active else None
        from app.services.financial_context import financial_context
        from app.services.goal_input_evidence import installment_deadline, months_until
        facts = financial_context(self.db, session_id)
        deadlines = dict(facts.deadlines)
        old_goals = {g['goal_id']: g for g in active.goals_json} if active else {}
        for goal in goals:
            inherited = deadlines.get(goal.goal_id)
            old = old_goals.get(goal.goal_id)
            unchanged_goal = (preserve_goal_deadlines or (change_reason or '').startswith('Kỳ góp tháng thứ')) and old and old['horizon_months'] == goal.horizon_months
            if not inherited or (not unchanged_goal and
                    goal.horizon_months != months_until(facts.effective_date, inherited)):
                deadlines[goal.goal_id] = installment_deadline(installment_origin or facts.effective_date, goal.horizon_months)
        from app.services.sandbox_adapter import update_planning_config
        update_planning_config(self.db, session_id, goal_deadlines_v1={k: v.isoformat() for k, v in deadlines.items()})
        if active:
            active.is_active = False
            self.db.flush()
        record = FinancialPlan(
            demo_session_id=session_id,
            version=version,
            parent_plan_id=parent,
            change_reason=change_reason,
            policy_version=load_policy().version,
            risk_level_input=input_risk,
            effective_risk_level=simulation.effective_risk_level,
            safe_surplus_vnd=simulation.safe_surplus_vnd,
            goals_json=[g.model_dump(mode="json") for g in goals],
            allocation_json=[
                a.model_dump(mode="json") for a in simulation.allocations_by_product
            ],
            projection_json=[
                p.model_dump(mode="json") for p in simulation.projection_series
            ],
            simulation_json=simulation.model_dump(mode="json"),
            goal_contributions_json=goal_contributions or {},
        )
        self.db.add(record)
        self.db.flush()
        return self._context(record)

    def _context(self, record: FinancialPlan) -> PlanMemoryContext:
        original = self.db.scalar(
            select(FinancialPlan)
            .where(FinancialPlan.demo_session_id == record.demo_session_id)
            .order_by(FinancialPlan.version)
            .limit(1)
        )
        return PlanMemoryContext(
            plan_id=record.id,
            version=record.version,
            is_active=record.is_active,
            parent_plan_id=record.parent_plan_id,
            change_reason=record.change_reason,
            v1_original_summary=json.dumps(
                {"version": original.version, "goals": original.goals_json},
                ensure_ascii=False,
            ),
            active_goals=[SolverGoal.model_validate(g) for g in record.goals_json],
        )

    def chat_page(self, session_id: str, *, limit: int = 50, before: str | None = None):
        query = select(MessageRecord).where(MessageRecord.demo_session_id == session_id)
        if before:
            cursor = self.db.scalar(select(MessageRecord).where(MessageRecord.demo_session_id == session_id, MessageRecord.id == before))
            if cursor is None:
                from app.services.ledger_service import ServiceNotFoundError
                raise ServiceNotFoundError('Không tìm thấy trang lịch sử trong phiên này.')
            query = query.where(or_(MessageRecord.created_at < cursor.created_at,
                and_(MessageRecord.created_at == cursor.created_at, MessageRecord.id < cursor.id)))
        rows = list(self.db.scalars(query.order_by(MessageRecord.created_at.desc(), MessageRecord.id.desc()).limit(limit + 1)))
        has_more = len(rows) > limit
        rows = rows[:limit]
        messages = [ChatMessage(role=r.role, content=r.content) for r in reversed(rows)]
        return messages, rows[-1].id if has_more else None

    def load(self, session_id: str) -> AgentMemoryContext:
        active = self.db.scalar(
            select(FinancialPlan).where(
                FinancialPlan.demo_session_id == session_id, FinancialPlan.is_active
            )
        )
        rows = self.db.scalars(
            select(MessageRecord)
            .where(MessageRecord.demo_session_id == session_id)
            .order_by(MessageRecord.created_at.desc(), MessageRecord.id.desc())
            .limit(10)
        ).all()
        consent = self.db.scalar(
            select(ConsentRecord).where(
                ConsentRecord.demo_session_id == session_id,
                ConsentRecord.purpose == "PLANNING",
            )
        )
        config = consent.configuration_json if consent else {}
        pending = config.get("pending_clarification")
        return AgentMemoryContext(
            active_plan=self._context(active) if active else None,
            recent_messages=[
                ChatMessage(role=m.role, content=m.content) for m in reversed(rows)
            ],
            conversation_summary=config.get("conversation_summary"),
            pending_clarification=PendingClarification.model_validate(pending)
            if pending
            else None,
        )

    def save_turn(
        self,
        session_id: str,
        *,
        user_message: ChatMessage,
        assistant_message: ChatMessage,
        pending_clarification: PendingClarification | None,
        conversation_summary: str | None = None,
    ) -> None:
        SandboxAdapter(self.db).ensure_session(session_id)
        from app.services.turn_transaction import begin_turn_write
        begin_turn_write(self.db, session_id)
        lock_session(self.db, session_id)
        consent = self.db.scalar(
            select(ConsentRecord)
            .where(
                ConsentRecord.demo_session_id == session_id,
                ConsentRecord.purpose == "PLANNING",
            )
            .execution_options(populate_existing=True)
        )
        if consent is None:
            consent = ConsentRecord(
                demo_session_id=session_id, purpose="PLANNING", granted=False
            )
            self.db.add(consent)
        config = dict(consent.configuration_json or {})
        config["pending_clarification"] = (
            pending_clarification.model_dump(mode="json")
            if pending_clarification
            else None
        )
        if conversation_summary is not None:
            config["conversation_summary"] = conversation_summary
        consent.configuration_json = config
        now = utc_now()
        for offset, message in enumerate((user_message, assistant_message)):
            self.db.add(
                MessageRecord(
                    demo_session_id=session_id,
                    role=message.role,
                    content=message.content,
                    conversation_summary=conversation_summary if offset else None,
                    created_at=now + timedelta(microseconds=offset),
                )
            )
        self.db.flush()
