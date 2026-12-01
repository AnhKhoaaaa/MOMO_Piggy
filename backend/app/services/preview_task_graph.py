"""Bounded LangGraph lifecycle for preview tasks; no financial side effects.

The validated task snapshot lives in the existing session SQL transaction. This
is request-boundary persistence, not native per-node LangGraph crash recovery.
Keeping it in the caller's transaction makes chat/task/plan rollback atomic.
"""
from contextvars import ContextVar
from datetime import date
from typing import Literal, TypedDict
from uuid import uuid4

from langgraph.graph import END, START, StateGraph
from pydantic import Field
from sqlalchemy.orm import Session

from app.schemas.planner import (
    PendingClarification, PlanMemoryContext, PlannerModel, SimulationResult, SolverGoal, Vnd,
)
from app.services.sandbox_adapter import get_planning_config, planning_date, update_planning_config
from app.services.ledger_service import lock_session
from app.services.planner_contracts import PlanVersionConflictError

KEY = "preview_task_graph_v1"


class ReviewedChatPlan(PlannerModel):
    preview_id: str
    active_plan_id: str | None
    goals: list[SolverGoal]
    simulation: SimulationResult
    explanation: str
    requested_risk_level: int
    options_version: Literal[1, 2] = 1
    requested_budget_vnd: Vnd | None = None


class PreviewTask(PlannerModel):
    schema_version: Literal[1] = 1
    task_id: str = Field(default_factory=lambda: uuid4().hex)
    revision: int = 0
    base_plan_id: str | None = None
    reference_date: date = Field(default_factory=planning_date)
    goals: list[SolverGoal] = Field(default_factory=list)
    risk_level: int | None = None
    budget_vnd: int | None = None
    options_version: Literal[1, 2] = 1
    requested_budget_vnd: Vnd | None = None
    pending: PendingClarification | None = None
    review: ReviewedChatPlan | None = None

    def packet(self) -> dict:
        """Only task facts, never projections or authority to save/execute."""
        return self.model_dump(mode="json", exclude={"review"}) | {"is_preview": True}

    def goal_reference(self) -> PlanMemoryContext | None:
        if not self.goals:
            return None
        # An extraction-only reference. It must never replace the real active
        # plan in memory, save_plan, execution, or authorization checks.
        return PlanMemoryContext(plan_id=self.task_id, version=max(1, self.revision),
            is_active=False, v1_original_summary="Bản xem thử chưa lưu", active_goals=self.goals)


class Transition(TypedDict, total=False):
    event: Literal["resume", "replace", "ignore", "cancel", "observe", "recalculate"]
    task: PreviewTask | None
    base_plan_id: str | None
    selected: bool
    pending: PendingClarification | None
    review: ReviewedChatPlan | None
    ready: bool


def _resume(state: Transition) -> dict:
    task = state.get("task")
    # A preview cannot silently move onto a different saved plan version.
    if task and task.base_plan_id == state.get("base_plan_id"):
        return {"selected": True}
    return {"task": None, "selected": False}


def _replace(state: Transition) -> dict:
    return {"task": PreviewTask(base_plan_id=state.get("base_plan_id")), "selected": True}


def _recalculate(state: Transition) -> dict:
    task = state.get("task")
    if not task or not task.goals or task.pending:
        return {"selected": False}
    return _resume(state)


def _observe(state: Transition) -> dict:
    task = state.get("task")
    if state.get("ready"):
        return {"task": None}
    review, pending = state.get("review"), state.get("pending")
    planner_pending = pending and pending.extraction.intent in ("CREATE_PLAN", "ADJUST_PLAN")
    if not review and not (state.get("selected") and planner_pending):
        return {}  # Interleaved Q&A and Core questionnaires cannot overwrite facts.
    task = (task if state.get("selected") else None) or PreviewTask(base_plan_id=state.get("base_plan_id"))
    values = {"revision": task.revision + 1, "pending": pending, "review": review}
    if review:
        values |= {"goals": review.goals, "risk_level": review.requested_risk_level,
                   "budget_vnd": review.simulation.budget_vnd, "reference_date": planning_date(),
                   "options_version": review.options_version, "requested_budget_vnd": review.requested_budget_vnd}
    return {"task": task.model_copy(update=values)}


def _build_graph():
    graph = StateGraph(Transition)
    graph.add_node("resume", _resume)
    graph.add_node("replace", _replace)
    graph.add_node("ignore", lambda state: {"selected": False})
    graph.add_node("cancel", lambda state: {"task": None, "selected": False})
    graph.add_node("observe", _observe)
    graph.add_node("recalculate", _recalculate)
    graph.add_conditional_edges(START, lambda state: state["event"],
        {name: name for name in ("resume", "replace", "ignore", "cancel", "observe", "recalculate")})
    for node in ("resume", "replace", "ignore", "cancel", "observe", "recalculate"):
        graph.add_edge(node, END)
    return graph.compile()


GRAPH = _build_graph()


class PreviewTaskTurn:
    """One request-local coordinator; no cross-session or process-local memory."""
    def __init__(self, db: Session, session_id: str, base_plan_id: str | None):
        self.db, self.session_id, self.base_plan_id = db, session_id, base_plan_id
        raw = get_planning_config(db, session_id).get(KEY)
        self.expected = raw
        self.task = PreviewTask.model_validate(raw) if raw else None
        self.selected = False

    def transition(self, event: str, **values) -> PreviewTask | None:
        result = GRAPH.invoke({"event": event, "task": self.task, "selected": self.selected,
                               "base_plan_id": self.base_plan_id, **values})
        self.task, self.selected = result.get("task"), result.get("selected", False)
        return self.task if self.selected else None

    def invalidate_review(self) -> None:
        if self.selected and self.task and self.task.review:
            self.task = self.task.model_copy(update={"review": None, "revision": self.task.revision + 1})

    def persist(self) -> None:
        raw = self.task.model_dump(mode="json") if self.task else None
        if raw == self.expected:
            return
        # Do not hold SQLite's global writer lock across model calls. Serialize
        # the final write and reject a competing task revision, never overwrite it.
        lock_session(self.db, self.session_id)
        if get_planning_config(self.db, self.session_id).get(KEY) != self.expected:
            raise PlanVersionConflictError("Bản xem thử vừa được cập nhật ở lượt khác. Hãy tải lại trước khi tiếp tục.")
        update_planning_config(self.db, self.session_id, **{KEY: raw})


CURRENT_TURN: ContextVar[PreviewTaskTurn | None] = ContextVar("preview_task_turn", default=None)
