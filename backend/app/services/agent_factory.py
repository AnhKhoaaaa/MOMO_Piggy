"""One production configuration for HTTP, smoke checks and live evaluations."""
from app.services.agent_orchestrator import AgentOrchestrator
from app.services.cashflow_service import CashflowService
from app.services.execution_service import ExecutionService
from app.services.llm_gateway import LLMGateway, LLMSettings
from app.services.memory_store import PlannerMemoryStore
from app.services.portfolio_solver import PortfolioSolver


def build_agent(db, *, settings=None, gateway=None, cashflow=None, solver=None,
                agent_class=AgentOrchestrator):
    settings = settings if settings is not None else LLMSettings()
    return agent_class(
        cashflow=cashflow if cashflow is not None else CashflowService(db),
        solver=solver if solver is not None else PortfolioSolver(),
        memory=PlannerMemoryStore(db), execution=ExecutionService(db),
        gateway=gateway if gateway is not None else LLMGateway(settings),
        turn_timeout_seconds=settings.llm_turn_timeout_seconds,
        semantic_routing=settings.llm_semantic_routing_enabled,
        semantic_narration=settings.llm_semantic_narration_enabled,
        preview_task_graph=settings.llm_preview_task_graph_enabled,
        multi_task_graph=settings.llm_multi_task_graph_enabled,
        commitment_planning=settings.llm_commitment_planning_enabled,
    )
