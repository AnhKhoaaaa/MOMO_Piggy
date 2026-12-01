"""Interfaces implemented by Core Backend and consumed by the planner agent."""

from typing import Protocol, TYPE_CHECKING

from app.schemas.planner import (
    AgentMemoryContext,
    CashflowAnalyzeRequest,
    CashflowAnalyzeResponse,
    CashflowSetupResponse,
    ChatMessage,
    ExecutionDraft,
    PendingClarification,
    PlanExecuteRequest,
    PlanExecuteResponse,
    PlanMemoryContext,
    SimulateTransactionRequest,
    SimulatedTxResult,
    SimulationResult,
    SolverGoal,
)


if TYPE_CHECKING:
    from app.services.portfolio_solver import AcceleratedHorizon
    from app.services.policy_loader import PlannerPolicy


class CashflowNotConfiguredError(Exception):
    """The session needs consent or manual cashflow before analysis."""


class PlanVersionConflictError(Exception):
    """The active plan changed before a save or a draft execution."""


class CashflowService(Protocol):
    def configure(
        self, session_id: str, request: CashflowAnalyzeRequest
    ) -> CashflowSetupResponse: ...

    def analyze(self, session_id: str, shock_amount_vnd: int = 0) -> CashflowAnalyzeResponse:
        """Raise CashflowNotConfiguredError if the session has no usable source."""
        ...


class PortfolioSolver(Protocol):
    policy: "PlannerPolicy"

    def solve_with_details(
        self, cashflow: CashflowAnalyzeResponse, goals: list[SolverGoal],
        risk_level: int, skip_ef: bool = False, budget_override_vnd: int | None = None,
    ) -> tuple[SimulationResult, dict[str, int]]: ...

    def solve(
        self,
        cashflow: CashflowAnalyzeResponse,
        goals: list[SolverGoal],
        risk_level: int,
        skip_ef: bool = False,
        budget_override_vnd: int | None = None, *, protected_goal_ids: set[str] | None = None,
    ) -> SimulationResult: ...

    def estimate_accelerated_horizon(
        self, cashflow: CashflowAnalyzeResponse, goals: list[SolverGoal],
        goal_id: str, extra_monthly_vnd: int, risk_level: int,
        skip_ef: bool = False, budget_override_vnd: int | None = None,
    ) -> "AcceleratedHorizon": ...



class PlannerMemoryStore(Protocol):
    def load(self, session_id: str) -> AgentMemoryContext: ...

    def save_plan(
        self,
        session_id: str,
        *,
        expected_active_plan_id: str | None,
        goals: list[SolverGoal],
        simulation: SimulationResult,
        change_reason: str | None = None,
        risk_level_input: int | None = None,
    ) -> PlanMemoryContext:
        """Raise PlanVersionConflictError if the active plan differs from the expected plan."""
        ...

    def save_turn(
        self,
        session_id: str,
        *,
        user_message: ChatMessage,
        assistant_message: ChatMessage,
        pending_clarification: PendingClarification | None,
        conversation_summary: str | None = None,
    ) -> None: ...


class ExecutionService(Protocol):
    def create_draft(self, session_id: str, plan_id: str) -> ExecutionDraft: ...

    def execute(
        self, session_id: str, plan_id: str, request: PlanExecuteRequest
    ) -> PlanExecuteResponse:
        """Replay the saved receipt on retry, or reject a stale version before debiting."""
        ...


class SandboxService(Protocol):
    def simulate_transaction(
        self, session_id: str, request: SimulateTransactionRequest
    ) -> SimulatedTxResult: ...
