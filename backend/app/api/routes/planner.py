from fastapi import APIRouter

from app.schemas.planner import (
    CashflowAnalyzeRequest,
    CashflowAnalyzeResponse,
    PlanExecuteRequest,
    PlanGenerateRequest,
    PlanGenerateResponse,
    SimulateEventRequest,
    SimulateTransactionRequest,
)

router = APIRouter()


@router.post("/sessions/{session_id}/cashflow/analyze", response_model=CashflowAnalyzeResponse)
def analyze_cashflow(session_id: str, payload: CashflowAnalyzeRequest) -> CashflowAnalyzeResponse:
    """Module 1 stub endpoint — see docs/03_DEV_IMPLEMENTATION_PLAN.md."""
    raise NotImplementedError("Wire to CashflowService")


@router.post("/sessions/{session_id}/plan/generate", response_model=PlanGenerateResponse)
def generate_plan(session_id: str, payload: PlanGenerateRequest) -> PlanGenerateResponse:
    """Module 2 + 3 + 4 stub endpoint — see docs/03_DEV_IMPLEMENTATION_PLAN.md."""
    raise NotImplementedError("Wire to AgentOrchestrator & PortfolioSolver")


@router.post("/sessions/{session_id}/plan/{plan_id}/simulate-event")
def simulate_event(session_id: str, plan_id: str, payload: SimulateEventRequest) -> dict:
    """Should Have S1: Glide-path & Market Stress Test."""
    raise NotImplementedError("Wire to PortfolioSolver.simulate_event")


@router.post("/sessions/{session_id}/plan/{plan_id}/execute")
def execute_plan(session_id: str, plan_id: str, payload: PlanExecuteRequest) -> dict:
    """Module 5: Execute first installment via Sandbox Ledger."""
    raise NotImplementedError("Wire to ExecutionService")


@router.post("/sessions/{session_id}/sandbox/transactions/simulate")
def simulate_sandbox_transaction(session_id: str, payload: SimulateTransactionRequest) -> dict:
    """2-Layer Sandbox: Simulate new transaction in real time during demo."""
    raise NotImplementedError("Wire to SandboxAdapter & CashflowService")
