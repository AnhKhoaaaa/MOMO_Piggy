from typing import Annotated

from fastapi import APIRouter, Body, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.schemas.planner import (
    CashflowAnalyzeRequest,
    CashflowSetupResponse,
    ExecutionDraft,
    PlanExecuteRequest,
    PlanExecuteResponse,
    PlanGenerateRequest,
    PlanGenerateResponse,
    PlannerStateResponse,
    SimulatedTxResponse,
    SimulateEventRequest,
    SimulateEventResponse,
    SimulateTransactionRequest,
)
from app.services.cashflow_service import CashflowService
from app.services.sandbox_adapter import parse_cashflow_csv

router = APIRouter()
DatabaseSession = Annotated[Session, Depends(get_db)]


@router.post(
    "/sessions/{session_id}/cashflow/analyze", response_model=CashflowSetupResponse
)
def analyze_cashflow(
    session_id: str, payload: CashflowAnalyzeRequest, db: DatabaseSession
) -> CashflowSetupResponse:
    """Configure consent/manual/history and compute cashflow from persisted input."""
    try:
        result = CashflowService(db).configure(session_id, payload)
        db.commit()
        return result
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post(
    "/sessions/{session_id}/cashflow/import-csv", response_model=CashflowSetupResponse
)
def import_cashflow_csv(
    session_id: str,
    db: DatabaseSession,
    content: Annotated[str, Body(media_type="text/csv")],
    consent_granted: bool = False,
) -> CashflowSetupResponse:
    if not consent_granted:
        raise HTTPException(status_code=403, detail="Explicit read consent is required")
    try:
        rows = parse_cashflow_csv(content)
        return analyze_cashflow(
            session_id,
            CashflowAnalyzeRequest(consent_granted=True, override_transactions=rows),
            db,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post(
    "/sessions/{session_id}/plan/generate", response_model=PlanGenerateResponse
)
def generate_plan(
    session_id: str, payload: PlanGenerateRequest, db: DatabaseSession
) -> PlanGenerateResponse:
    """Module 2 + 3 + 4 stub endpoint — see docs/03_DEV_IMPLEMENTATION_PLAN.md."""
    raise HTTPException(
        status_code=501,
        detail="AgentOrchestrator and PortfolioSolver are not wired yet",
    )


@router.get("/sessions/{session_id}/state", response_model=PlannerStateResponse)
def get_planner_state(session_id: str, db: DatabaseSession) -> PlannerStateResponse:
    """Read the active plan, wallet and buckets for this session after a page reload."""
    raise HTTPException(
        status_code=501, detail="Planner state storage is not wired yet"
    )


@router.post(
    "/sessions/{session_id}/plan/{plan_id}/simulate-event",
    response_model=SimulateEventResponse,
)
def simulate_event(
    session_id: str, plan_id: str, payload: SimulateEventRequest, db: DatabaseSession
) -> SimulateEventResponse:
    """Should Have S1: Glide-path & Market Stress Test."""
    raise HTTPException(
        status_code=501, detail="PortfolioSolver.simulate_event is not wired yet"
    )


@router.post(
    "/sessions/{session_id}/plan/{plan_id}/execution-draft",
    response_model=ExecutionDraft,
)
def create_execution_draft(
    session_id: str, plan_id: str, db: DatabaseSession
) -> ExecutionDraft:
    """Prepare the first installment for explicit confirmation."""
    raise HTTPException(
        status_code=501, detail="ExecutionService.create_draft is not wired yet"
    )


@router.post(
    "/sessions/{session_id}/plan/{plan_id}/execute", response_model=PlanExecuteResponse
)
def execute_plan(
    session_id: str, plan_id: str, payload: PlanExecuteRequest, db: DatabaseSession
) -> PlanExecuteResponse:
    """Module 5: Execute first installment via Sandbox Ledger."""
    raise HTTPException(status_code=501, detail="ExecutionService is not wired yet")


@router.post(
    "/sessions/{session_id}/sandbox/transactions/simulate",
    response_model=SimulatedTxResponse,
)
def simulate_sandbox_transaction(
    session_id: str, payload: SimulateTransactionRequest, db: DatabaseSession
) -> SimulatedTxResponse:
    """2-Layer Sandbox: Simulate new transaction in real time during demo."""
    raise HTTPException(
        status_code=501, detail="SandboxAdapter and CashflowService are not wired yet"
    )
