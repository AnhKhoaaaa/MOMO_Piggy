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
from pydantic import Field, model_validator
from sqlalchemy.orm import Session

from app.schemas.planner import (
    ChatMessage, CommitmentImpact, PendingClarification, PlanGenerateRequest, PlanMemoryContext, PlannerModel, SimulationResult, SolverGoal, Vnd,
)
from app.services.sandbox_adapter import get_planning_config, planning_date, update_planning_config
from app.services.ledger_service import lock_session
from app.services.planner_contracts import PlanVersionConflictError

KEY = "preview_task_graph_v1"
STORE_KEY = "preview_task_graph_v2"
MAX_TASKS = 64
LEGACY_FIELDS = {"schema_version", "task_id", "revision", "base_plan_id", "reference_date", "goals",
    "risk_level", "budget_vnd", "options_version", "requested_budget_vnd", "pending", "review"}


class ReviewedChatPlan(PlannerModel):
    preview_id: str
    active_plan_id: str | None
    goals: list[SolverGoal]
    simulation: SimulationResult
    explanation: str
    requested_risk_level: int
    options_version: Literal[1, 2] = 1
    requested_budget_vnd: Vnd | None = None
    standalone: bool = False
    commitment_fingerprint: str | None = None
    commitment_impact: CommitmentImpact | None = None


class PreviewTask(PlannerModel):
    schema_version: Literal[1] = 1
    task_id: str = Field(default_factory=lambda: uuid4().hex)
    ordinal: int = 0
    status: Literal["OPEN", "PAUSED", "SAVED", "CANCELLED"] = "OPEN"
    label: str = ""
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
    original_goals: list[SolverGoal] = Field(default_factory=list)
    messages: list[ChatMessage] = Field(default_factory=list, max_length=10)
    semantic_pending: dict | None = None
    saved_plan_id: str | None = None
    plan_scope: Literal["independent", "add_to_active"] = "independent"
    commitment_base_plan_id: str | None = None
    commitment_stage: Literal["NONE", "COLLECTING", "REVIEW_PENDING", "CONFIRMED", "CANCELLED"] = "NONE"

    def packet(self) -> dict:
        """Only task facts, never projections or authority to save/execute."""
        return self.model_dump(mode="json", exclude={"review", "messages"}) | {"is_preview": True}

    def catalog_entry(self) -> dict:
        goals = self.goals or (self.pending.extraction.goals if self.pending else [])
        risk = self.risk_level
        budget = self.requested_budget_vnd
        if self.pending:
            risk = risk if risk is not None else self.pending.extraction.risk_hint or (
                self.pending.original_request.risk_level if self.pending.original_request.risk_level_explicit else None)
            budget = budget if budget is not None else self.pending.original_request.monthly_budget_override_vnd
        return {"task_id": self.task_id, "number": self.ordinal, "status": self.status,
            "label": self.label, "goals": [g.model_dump(mode="json") for g in goals],
            "requested_risk_level": risk, "requested_budget_vnd": budget,
            "pending_question": self.pending.clarification_question if self.pending else
                (self.semantic_pending or {}).get("question"), "saved_plan_id": self.saved_plan_id}

    def goal_reference(self) -> PlanMemoryContext | None:
        if not self.goals:
            return None
        # An extraction-only reference. It must never replace the real active
        # plan in memory, save_plan, execution, or authorization checks.
        return PlanMemoryContext(plan_id=self.task_id, version=max(1, self.revision),
            is_active=False, v1_original_summary="Bản xem thử chưa lưu", active_goals=self.goals)


class TaskSelectionQuestion(PlannerModel):
    clarification_id: str
    candidates: list[str] = Field(default_factory=list)
    choices: dict[str, str] = Field(default_factory=dict)


class CommitmentScopeQuestion(PlannerModel):
    clarification_id: str
    active_plan_id: str
    original_request: PlanGenerateRequest
    choices: dict[str, Literal["add", "separate"]]


class PreviewTaskRegistry(PlannerModel):
    schema_version: Literal[2] = 2
    revision: int = 0
    active_task_id: str | None = None
    tasks: dict[str, PreviewTask] = Field(default_factory=dict)
    selection_question: TaskSelectionQuestion | None = None
    commitment_question: CommitmentScopeQuestion | None = None

    @model_validator(mode="after")
    def valid_identity(self):
        if any(key != task.task_id for key, task in self.tasks.items()):
            raise ValueError("Task key must match its identity")
        if self.active_task_id and (self.active_task_id not in self.tasks or self.tasks[self.active_task_id].status != "OPEN"):
            raise ValueError("Active task must be an open task in this session")
        return self


class Transition(TypedDict, total=False):
    event: Literal["resume", "replace", "ignore", "cancel", "observe", "recalculate", "select", "pause", "bind_commitments"]
    registry: PreviewTaskRegistry
    base_plan_id: str | None
    target_id: str | None
    selected: bool
    pending: PendingClarification | None
    review: ReviewedChatPlan | None
    ready: bool
    saved_plan_id: str | None
    user_text: str
    assistant_text: str
    semantic_pending: dict | None
    reference_date: date


def _resume(state: Transition) -> dict:
    bank = state["registry"]
    task = bank.tasks.get(bank.active_task_id)
    # A preview cannot silently move onto a different saved plan version.
    if task and task.base_plan_id == state.get("base_plan_id"):
        return {"selected": True}
    return {"selected": False}  # Retain stale facts; an explicit selection can rebase them.


def _replace(state: Transition) -> dict:
    bank = state["registry"].model_copy(deep=True)
    if len(bank.tasks) >= MAX_TASKS:
        raise PlanVersionConflictError("Phiên đã giữ đủ số nhiệm vụ. Hãy chọn một bản đang có để tiếp tục.")
    if previous := bank.tasks.get(bank.active_task_id):
        previous.status = "PAUSED"
    task = PreviewTask(base_plan_id=state.get("base_plan_id"), ordinal=len(bank.tasks) + 1,
        label=state.get("user_text", "")[:160], reference_date=state.get("reference_date") or planning_date())
    bank.tasks[task.task_id] = task
    bank.active_task_id = task.task_id
    bank.selection_question = None
    return {"registry": bank, "selected": True}


def _select(state: Transition) -> dict:
    bank = state["registry"].model_copy(deep=True)
    task = bank.tasks.get(state.get("target_id"))
    if task is None or task.status == "CANCELLED":
        raise PlanVersionConflictError("Không tìm thấy nhiệm vụ có thể tiếp tục trong phiên này.")
    if previous := bank.tasks.get(bank.active_task_id):
        if previous.task_id != task.task_id:
            previous.status = "PAUSED"
    if task.base_plan_id != state.get("base_plan_id") or task.status == "SAVED":
        task.base_plan_id = state.get("base_plan_id")
        task.review = None  # Saving a different plan never silently approves this task.
        task.revision += 1
    task.status = "OPEN"
    bank.active_task_id = task.task_id
    bank.selection_question = None
    return {"registry": bank, "selected": True}


def _close(state: Transition, status: str) -> dict:
    bank = state["registry"].model_copy(deep=True)
    target_id = state.get("target_id") or bank.active_task_id
    if task := bank.tasks.get(target_id):
        task.status = status
        if status == "CANCELLED":
            task.review = None
            task.pending = None
            task.semantic_pending = None
            if task.plan_scope == "add_to_active":
                task.commitment_stage = "CANCELLED"
        task.revision += 1
    if bank.active_task_id == target_id:
        bank.active_task_id = None
    bank.selection_question = None
    return {"registry": bank, "selected": False}


def _recalculate(state: Transition) -> dict:
    bank = state["registry"]
    task = bank.tasks.get(bank.active_task_id)
    if not task or not task.goals or task.pending:
        return {"selected": False}
    return _resume(state)


def _bind_commitments(state: Transition) -> dict:
    bank = state["registry"].model_copy(deep=True)
    task = bank.tasks[bank.active_task_id]
    task.plan_scope = "add_to_active"
    task.commitment_base_plan_id = state["base_plan_id"]
    task.commitment_stage = "COLLECTING"
    task.review = None
    return {"registry": bank, "selected": True}


def _observe(state: Transition) -> dict:
    bank = state["registry"]
    review, pending = state.get("review"), state.get("pending")
    if not state.get("selected") and (bank.tasks or not review or review.standalone):
        return {}
    bank = bank.model_copy(deep=True)
    task = bank.tasks.get(bank.active_task_id)
    planner_pending = pending and pending.extraction.intent in ("CREATE_PLAN", "ADJUST_PLAN")
    if task is None:
        if not review:
            return {}
        created = _replace({**state, "registry": bank})
        bank = created["registry"]
        task = bank.tasks[bank.active_task_id]
    values = {"revision": task.revision + 1}
    if planner_pending:
        values |= {"pending": pending, "review": None, "semantic_pending": None}
        if task.plan_scope == "add_to_active":
            values["commitment_stage"] = "COLLECTING"
    if state.get("semantic_pending") is not None:
        values["semantic_pending"] = state["semantic_pending"]
        values["review"] = None
    if review:
        values |= {"review": review, "goals": review.goals, "risk_level": review.requested_risk_level,
                   "budget_vnd": review.simulation.budget_vnd, "reference_date": state.get("reference_date") or planning_date(),
                   "options_version": review.options_version, "requested_budget_vnd": review.requested_budget_vnd,
                   "original_goals": task.original_goals or review.goals, "pending": None, "semantic_pending": None}
        if task.plan_scope == "add_to_active":
            values["commitment_stage"] = "REVIEW_PENDING"
    if state.get("user_text"):
        messages = [*task.messages, ChatMessage(role="USER", content=state["user_text"]),
            ChatMessage(role="ASSISTANT", content=state.get("assistant_text") or "Đã cập nhật nhiệm vụ.")]
        values["messages"] = messages[-10:]
    if state.get("ready"):
        values |= {"status": "SAVED", "saved_plan_id": state.get("saved_plan_id"),
                   "review": None, "pending": None, "semantic_pending": None}
        bank.active_task_id = None
        if task.plan_scope == "add_to_active":
            values["commitment_stage"] = "CONFIRMED"
    bank.tasks[task.task_id] = task.model_copy(update=values)
    return {"registry": bank}


def _build_graph():
    graph = StateGraph(Transition)
    graph.add_node("resume", _resume)
    graph.add_node("replace", _replace)
    graph.add_node("ignore", lambda state: {"selected": False})
    graph.add_node("cancel", lambda state: _close(state, "CANCELLED"))
    graph.add_node("pause", lambda state: _close(state, "PAUSED"))
    graph.add_node("select", _select)
    graph.add_node("observe", _observe)
    graph.add_node("recalculate", _recalculate)
    graph.add_node("bind_commitments", _bind_commitments)
    graph.add_conditional_edges(START, lambda state: state["event"],
        {name: name for name in ("resume", "replace", "ignore", "cancel", "observe", "recalculate", "select", "pause", "bind_commitments")})
    for node in ("resume", "replace", "ignore", "cancel", "observe", "recalculate", "select", "pause", "bind_commitments"):
        graph.add_edge(node, END)
    return graph.compile()


GRAPH = _build_graph()


class PreviewTaskTurn:
    """One request-local coordinator; no cross-session or process-local memory."""
    def __init__(self, db: Session, session_id: str, base_plan_id: str | None, *, reference_date: date | None = None):
        self.db, self.session_id, self.base_plan_id = db, session_id, base_plan_id
        self.reference_date = reference_date or planning_date()
        raw = get_planning_config(db, session_id).get(KEY)
        stored = get_planning_config(db, session_id).get(STORE_KEY)
        self.expected, self.expected_store = raw, stored
        self.registry = PreviewTaskRegistry.model_validate(stored) if stored else PreviewTaskRegistry()
        if not stored and raw:
            task = PreviewTask.model_validate(raw).model_copy(update={"ordinal": 1})
            self.registry.tasks[task.task_id] = task
            self.registry.active_task_id = task.task_id
        self.selected = False
        self.routing: str | None = None

    @property
    def task(self) -> PreviewTask | None:
        return self.registry.tasks.get(self.registry.active_task_id)

    def catalog(self) -> list[dict]:
        return [task.catalog_entry() for task in self.registry.tasks.values() if task.status != "CANCELLED"]

    def question_task(self, clarification_id: str | None) -> PreviewTask | None:
        if not clarification_id:
            return None
        return next((t for t in self.registry.tasks.values() if t.status != "CANCELLED" and
            ((t.pending and t.pending.clarification_id == clarification_id) or
             (t.semantic_pending or {}).get("clarification_id") == clarification_id)), None)

    def transition(self, event: str, **values) -> PreviewTask | None:
        result = GRAPH.invoke({"event": event, "registry": self.registry, "selected": self.selected,
                               "base_plan_id": self.base_plan_id, "reference_date": self.reference_date, **values})
        self.registry, self.selected = result["registry"], result.get("selected", False)
        return self.task if self.selected else None

    def invalidate_review(self) -> None:
        if self.selected and self.task and self.task.review:
            values = {"review": None, "revision": self.task.revision + 1}
            if self.task.plan_scope == "add_to_active":
                values["commitment_stage"] = "COLLECTING"
            self.registry.tasks[self.task.task_id] = self.task.model_copy(update=values)

    def persist(self) -> None:
        if self.expected_store is None and not self.registry.tasks and self.registry.selection_question is None and self.registry.commitment_question is None:
            return
        raw = self.task.model_dump(mode="json", include=LEGACY_FIELDS) if self.task else None
        stored = self.registry.model_dump(mode="json")
        if raw == self.expected and stored == self.expected_store:
            return
        # Do not hold SQLite's global writer lock across model calls. Serialize
        # the final write and reject a competing task revision, never overwrite it.
        lock_session(self.db, self.session_id)
        config = get_planning_config(self.db, self.session_id)
        if config.get(KEY) != self.expected or config.get(STORE_KEY) != self.expected_store:
            raise PlanVersionConflictError("Bản xem thử vừa được cập nhật ở lượt khác. Hãy tải lại trước khi tiếp tục.")
        self.registry.revision += 1
        update_planning_config(self.db, self.session_id, **{KEY: raw, STORE_KEY: self.registry.model_dump(mode="json")})


CURRENT_TURN: ContextVar[PreviewTaskTurn | None] = ContextVar("preview_task_turn", default=None)
