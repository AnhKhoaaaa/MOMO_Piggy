from typing import Annotated

from fastapi import APIRouter, Body, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.schemas.core import CorePlanSolveRequest
from app.schemas.planner import (
    CashflowAnalyzeRequest,
    CashflowSetupResponse,
    ExecutionDraft,
    PlanExecuteRequest,
    PlanExecuteResponse,
    PlanGenerateRequest,
    PlanGenerateResponse,
    PlannerStateResponse,
    PlanPreviewResponse,
    ReadyPlanResponse,
    SimulatedTxResponse,
    SimulateEventRequest,
    SimulateEventResponse,
    SimulateTransactionRequest,
)
from app.services.cashflow_service import CashflowService
from app.services.execution_service import ExecutionService
from app.services.memory_store import PlannerMemoryStore
from app.services.portfolio_solver import PortfolioSolver
from app.services.sandbox_adapter import parse_cashflow_csv
from app.services.sandbox_service import SandboxService

router = APIRouter()
DatabaseSession = Annotated[Session, Depends(get_db)]


@router.post(
    "/sessions/{session_id}/cashflow/analyze", response_model=CashflowSetupResponse
)
def analyze_cashflow(
    session_id: str, payload: CashflowAnalyzeRequest, db: DatabaseSession
) -> CashflowSetupResponse:
    """Configure consent/manual/history and compute cashflow from persisted input."""
    result = CashflowService(db).configure(session_id, payload)
    db.commit()
    return result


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
    rows = parse_cashflow_csv(content)
    return analyze_cashflow(
        session_id,
        CashflowAnalyzeRequest(consent_granted=True, override_transactions=rows),
        db,
    )


@router.post(
    "/sessions/{session_id}/plan/generate", response_model=PlanGenerateResponse
)
def generate_plan(
    session_id: str, payload: PlanGenerateRequest, db: DatabaseSession
) -> PlanGenerateResponse:
    """Module 2 + 3 + 4 stub endpoint — see docs/03_DEV_IMPLEMENTATION_PLAN.md."""
    raise HTTPException(
        status_code=501,
        detail="AgentOrchestrator and GoalNLPService are not wired yet",
    )


@router.get("/sessions/{session_id}/state", response_model=PlannerStateResponse)
def get_planner_state(session_id: str, db: DatabaseSession) -> PlannerStateResponse:
    """Read the active plan, wallet and buckets for this session after a page reload."""
    return ExecutionService(db).state(session_id)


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
    result = ExecutionService(db).create_draft(session_id, plan_id)
    db.commit()
    return result


@router.post(
    "/sessions/{session_id}/plan/{plan_id}/execute", response_model=PlanExecuteResponse
)
def execute_plan(
    session_id: str, plan_id: str, payload: PlanExecuteRequest, db: DatabaseSession
) -> PlanExecuteResponse:
    """Module 5: Execute first installment via Sandbox Ledger."""
    result = ExecutionService(db).execute(session_id, plan_id, payload)
    db.commit()
    return result


@router.post(
    "/sessions/{session_id}/sandbox/transactions/simulate",
    response_model=SimulatedTxResponse,
)
def simulate_sandbox_transaction(
    session_id: str, payload: SimulateTransactionRequest, db: DatabaseSession
) -> SimulatedTxResponse:
    """2-Layer Sandbox: Simulate new transaction in real time during demo."""
    result = SandboxService(db).simulate_transaction(session_id, payload)
    db.commit()
    return SimulatedTxResponse(
        **result.model_dump(),
        agent_alert=(
            f"Tiền nhàn rỗi an toàn hiện là {result.updated_cashflow.safe_surplus_vnd:,} VND/tháng. "
            "Tính lại kế hoạch để xem phương án phù hợp."
        ),
    )


@router.post("/sessions/{session_id}/plan/solve", response_model=PlanGenerateResponse)
def solve_structured_plan(
    session_id: str, payload: CorePlanSolveRequest, db: DatabaseSession
) -> PlanGenerateResponse:
    """Independent Core entry point; the natural-language route remains Dev B's scope."""
    cashflow = CashflowService(db).analyze(session_id)
    simulation, contributions = PortfolioSolver().solve_with_details(
        cashflow,
        payload.goals,
        payload.risk_level,
        payload.skip_emergency_fund,
        payload.monthly_budget_override_vnd,
    )
    if payload.preview:
        return PlanPreviewResponse(status="PREVIEW", **simulation.model_dump())
    memory = PlannerMemoryStore(db).save_plan(
        session_id,
        expected_active_plan_id=payload.expected_active_plan_id,
        goals=payload.goals,
        simulation=simulation,
        risk_level_input=payload.risk_level,
        goal_contributions=contributions,
        change_reason="Structured Core test input",
    )
    db.commit()
    return ReadyPlanResponse(
        status="READY", plan_id=memory.plan_id, **simulation.model_dump()
    )
