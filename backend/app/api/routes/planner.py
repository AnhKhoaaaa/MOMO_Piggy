from fastapi import APIRouter

from app.schemas.planner import (
    CashflowAnalyzeRequest,
    CashflowSetupResponse,
    ExecutionDraft,
    PlanExecuteRequest,
    PlanExecuteResponse,
    PlanGenerateRequest,
    PlanGenerateResponse,
    SimulateEventRequest,
    SimulateTransactionRequest,
    SimulatedTxResponse,
)

router = APIRouter()


@router.post("/sessions/{session_id}/cashflow/analyze", response_model=CashflowSetupResponse)
def analyze_cashflow(session_id: str, payload: CashflowAnalyzeRequest) -> CashflowSetupResponse:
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


@router.post("/sessions/{session_id}/plan/{plan_id}/execution-draft", response_model=ExecutionDraft)
def create_execution_draft(session_id: str, plan_id: str) -> ExecutionDraft:
    """Prepare the first installment for explicit confirmation."""
    raise NotImplementedError("Wire to ExecutionService.create_draft")


@router.post("/sessions/{session_id}/plan/{plan_id}/execute", response_model=PlanExecuteResponse)
def execute_plan(session_id: str, plan_id: str, payload: PlanExecuteRequest) -> PlanExecuteResponse:
    """Module 5: Execute first installment via Sandbox Ledger."""
    raise NotImplementedError("Wire to ExecutionService")


@router.post("/sessions/{session_id}/sandbox/transactions/simulate", response_model=SimulatedTxResponse)
def simulate_sandbox_transaction(
    session_id: str, payload: SimulateTransactionRequest
) -> SimulatedTxResponse:
    """2-Layer Sandbox: Simulate new transaction in real time during demo."""
    raise NotImplementedError("Wire to SandboxAdapter & CashflowService")
