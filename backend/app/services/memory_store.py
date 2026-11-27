"""Transactional persistence consumed by Dev B's PlannerMemoryStore protocol."""

import json
from datetime import timedelta

from pydantic import TypeAdapter
from sqlalchemy import func, select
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
from app.services.ledger_service import lock_session, require_vnd
from app.services.planner_contracts import PlanVersionConflictError
from app.services.policy_loader import load_policy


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
    ) -> PlanMemoryContext:
        if not goals or len({g.goal_id for g in goals}) != len(goals):
            raise ValueError("Plan goals must be nonempty and uniquely identified")
        input_risk = TypeAdapter(RiskLevel).validate_python(
            simulation.effective_risk_level
            if risk_level_input is None
            else risk_level_input
        )
        if goal_contributions is None and simulation._basis is not None:
            goal_contributions = {
                item.goal.goal_id: item.planned_vnd for item in simulation._basis.goals
            }
        if goal_contributions is not None:
            if set(goal_contributions) - (
                {g.goal_id for g in goals} | {"__emergency_fund__"}
            ):
                raise ValueError("Unknown goal contribution identity")
            for amount in goal_contributions.values():
                require_vnd(amount)
            if sum(goal_contributions.values()) != simulation.planned_monthly_vnd:
                raise ValueError(
                    "Goal contributions must equal the planned installment"
                )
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
        lock_session(self.db, session_id)
        consent = self.db.scalar(
            select(ConsentRecord).where(
                ConsentRecord.demo_session_id == session_id,
                ConsentRecord.purpose == "PLANNING",
            )
        )
        if consent is None:
            raise ValueError("Configure cashflow before saving a turn")
        config = dict(consent.configuration_json)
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
