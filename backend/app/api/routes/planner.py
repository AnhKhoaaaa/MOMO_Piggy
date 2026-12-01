from typing import Annotated

from fastapi import APIRouter, Body, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.schemas.core import CorePlanSolveRequest
from app.schemas.planner import (
    ConfirmReviewRequest, ReviewRequest, PlanReview, ExpenseTreatmentRequest,
    CashflowAnalyzeRequest,
    CashflowAnalyzeResponse,
    CashflowSetupResponse,
    ExecutionDraft,
    PlanExecuteRequest,
    PlanExecuteResponse,
    PlanGenerateRequest,
    PlanGenerateResponse,
    PlannerChatResponse,
    PlannerStateResponse,
    PlanPreviewResponse,
    ReadyPlanResponse,
    SimulatedTxResponse,
    SimulateEventRequest,
    SimulateEventResponse,
    SimulateTransactionRequest,
)
from app.services.agent_orchestrator import AgentOrchestrator, AgentToolError
from app.services.auth_policy_service import (
    AuthPolicyRequest,
    AuthPolicyResponse,
    evaluate_auth_policy,
)
from app.services.cashflow_service import CashflowService
from app.services.plan_review_service import PlanReviewService
from app.services.emergency_fund_service import (
    EmergencyFundAssessRequest,
    EmergencyFundAssessResponse,
    assess_emergency_fund,
    save_session_ef_assessment,
)
from app.services.execution_service import ExecutionService
from app.services.grounding_validator import explain_plan_basis, solver_explanation
from app.services.ledger_service import lock_session
from app.services.llm_gateway import LLMGatewayError, LLMSettings
from app.services.memory_store import PlannerMemoryStore
from app.services.portfolio_solver import PortfolioSolver
from app.services.roadmap_service import (
    RoadmapRequest,
    RoadmapResponse,
    build_roadmap,
)
from app.services.sandbox_adapter import parse_cashflow_csv
from app.services.sandbox_service import SandboxService
from app.services.suitability_service import (
    SuitabilityRequest,
    SuitabilityResponse,
    assess_suitability,
    get_session_suitability_assessment,
    get_session_suitability_cap,
    save_session_suitability_cap,
)
from app.services.yield_optimizer import (
    OptimizePlanRequest,
    OptimizePlanResponse,
    optimize_goal_plan,
)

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


@router.delete(
    "/sessions/{session_id}/cashflow/consent", response_model=CashflowSetupResponse
)
def revoke_cashflow_consent(session_id: str, db: DatabaseSession) -> CashflowSetupResponse:
    """Revoke transaction reads while preserving the saved manual inputs."""
    result = CashflowService(db).revoke_read_consent(session_id)
    db.commit()
    return result


@router.post("/sessions/{session_id}/cashflow/refresh", response_model=CashflowAnalyzeResponse)
def refresh_cashflow(session_id: str, db: DatabaseSession) -> CashflowAnalyzeResponse:
    """Recalculate from the persisted source without reseeding or changing consent."""
    lock_session(db, session_id)
    result = CashflowService(db).analyze(session_id)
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
    try:
        rows = parse_cashflow_csv(content)
        return analyze_cashflow(
            session_id,
            CashflowAnalyzeRequest(consent_granted=True, override_transactions=rows),
            db,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


def get_agent(db: DatabaseSession) -> AgentOrchestrator:
    return AgentOrchestrator(
        cashflow=CashflowService(db), solver=PortfolioSolver(),
        memory=PlannerMemoryStore(db), execution=ExecutionService(db), semantic_routing=LLMSettings().llm_semantic_routing_enabled,
        semantic_narration=LLMSettings().llm_semantic_narration_enabled,
    )


@router.post(
    "/sessions/{session_id}/plan/generate", response_model=PlanGenerateResponse,
)
async def generate_plan(
    session_id: str,
    payload: PlanGenerateRequest,
    db: DatabaseSession,
    agent: Annotated[AgentOrchestrator, Depends(get_agent)],
    apply_changes: Annotated[bool, Query(
        description="Set true only after the user confirms saving changes to an existing plan.",
    )] = False,
) -> PlanGenerateResponse:
    """Generate a natural-language plan, or preview changes until explicitly confirmed."""
    try:
        result = await agent.generate(session_id, payload, apply_changes=apply_changes)
        db.commit()
        return result.response
    except TimeoutError:
        db.rollback()
        raise HTTPException(
            status_code=504, detail="AI processing timed out. Please try again.",
        ) from None
    except LLMGatewayError:
        db.rollback()
        raise HTTPException(
            status_code=503, detail="AI provider is unavailable. Please try again.",
        ) from None
    except AgentToolError:
        db.rollback()
        raise HTTPException(
            status_code=422, detail="The AI proposed an invalid action. Please rephrase the request.",
        ) from None
    except BaseException:
        db.rollback()
        raise


@router.get("/sessions/{session_id}/state", response_model=PlannerStateResponse)
def get_planner_state(session_id: str, db: DatabaseSession) -> PlannerStateResponse:
    """Read the active plan, wallet and buckets for this session after a page reload."""
    return ExecutionService(db).state(session_id)


@router.get("/sessions/{session_id}/chat", response_model=PlannerChatResponse)
def get_planner_chat(session_id: str, db: DatabaseSession) -> PlannerChatResponse:
    memory = PlannerMemoryStore(db).load(session_id)
    return PlannerChatResponse(
        messages=memory.recent_messages, clarification=memory.pending_clarification,
    )


@router.post("/sessions/{session_id}/plan/review", response_model=PlanReview | None)
def review_current_plan(session_id: str, payload: ReviewRequest, db: DatabaseSession):
    result = PlanReviewService(db).review(session_id, payload.protected_goal_ids)
    db.commit()
    return result


@router.post("/sessions/{session_id}/plan/review/{review_id}/confirm", response_model=ReadyPlanResponse)
def confirm_plan_review(session_id: str, review_id: str, payload: ConfirmReviewRequest, db: DatabaseSession):
    result = PlanReviewService(db).confirm(session_id, review_id, payload.option_id, payload.confirm)
    db.commit()
    return result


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
    review_service = PlanReviewService(db)
    active = review_service._active(session_id)
    if payload.protected_goal_ids and (not active or set(payload.protected_goal_ids) - {g["goal_id"] for g in active.goals_json}):
        from app.services.errors import DomainValidationError
        raise DomainValidationError("Protected goals must belong to this session's active plan")
    result = SandboxService(db).simulate_transaction(session_id, payload)
    from app.services.errors import DomainValidationError
    review_error = None
    try:
        review = review_service.review(session_id, payload.protected_goal_ids)
    except DomainValidationError:
        # A valid ledger operation is not undone just because an old plan needs
        # clarification (expired deadline, missing funding attribution, etc.).
        review = None
        from app.services.sandbox_adapter import update_planning_config
        update_planning_config(db, session_id, plan_review_pending=None)
        review_error = "Đã ghi giao dịch; bản kế hoạch cần kiểm tra lại số dư mục tiêu và thời hạn trước khi đề xuất phương án mới."
    db.commit()
    return SimulatedTxResponse(
        **result.model_dump(),
        plan_review=review,
        agent_alert=review_error or (f"Tiền nhàn rỗi an toàn hiện là {result.updated_cashflow.safe_surplus_vnd:,} VND/tháng. " + ("Đã tính lại phương án; chờ bạn chọn và xác nhận, chưa đổi kế hoạch." if review else "Hãy lập hoặc kiểm tra lại kế hoạch để xem phương án phù hợp.")),
    )


@router.post("/sessions/{session_id}/cashflow/transactions/{tx_id}/treatment", response_model=SimulatedTxResponse)
def classify_historical_expense(session_id: str, tx_id: str, payload: ExpenseTreatmentRequest, db: DatabaseSession):
    """Change interpretation of one existing expense; never record or debit it again."""
    from app.services.errors import DomainValidationError
    from app.services.sandbox_adapter import SandboxAdapter, update_planning_config
    service = PlanReviewService(db)
    active = service._active(session_id)
    if payload.protected_goal_ids and (not active or set(payload.protected_goal_ids) - {g["goal_id"] for g in active.goals_json}):
        raise DomainValidationError("Protected goals must belong to this session's active plan")
    cash = CashflowService(db).set_expense_treatment(session_id, tx_id, one_off=payload.one_off, confirm=payload.confirm)
    error = None
    try:
        review = service.review(session_id, payload.protected_goal_ids)
    except DomainValidationError:
        review = None
        update_planning_config(db, session_id, plan_review_pending=None)
        error = "Đã phân loại giao dịch; cần kiểm tra lại số dư mục tiêu và thời hạn trước khi tính phương án mới."
    result = SimulatedTxResponse(transaction_id=tx_id, updated_cashflow=cash,
        new_wallet_balance_vnd=SandboxAdapter(db).wallet_balance(session_id), plan_review=review,
        agent_alert=error or "Đã cập nhật cách tính của giao dịch hiện có; không ghi thêm giao dịch hoặc trừ thêm tiền. Kế hoạch chỉ đổi khi bạn xác nhận phương án.")
    db.commit()
    return result


@router.post("/sessions/{session_id}/plan/solve", response_model=PlanGenerateResponse)
def solve_structured_plan(
    session_id: str, payload: CorePlanSolveRequest, db: DatabaseSession
) -> PlanGenerateResponse:
    """Independent Core entry point; the natural-language route remains Dev B's scope."""
    cashflow = CashflowService(db).analyze(session_id)
    suitability_cap = get_session_suitability_cap(db, session_id)
    capped_risk = (
        min(payload.risk_level, suitability_cap)
        if suitability_cap is not None
        else payload.risk_level
    )
    simulation, contributions = PortfolioSolver().solve_with_details(
        cashflow,
        payload.goals,
        capped_risk,
        payload.skip_emergency_fund,
        payload.monthly_budget_override_vnd,
    )
    explanation = "\n\n".join((solver_explanation(simulation), explain_plan_basis(simulation, cashflow)))
    if payload.preview:
        return PlanPreviewResponse(status="PREVIEW", ai_explanation=explanation, **simulation.model_dump())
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
        status="READY", plan_id=memory.plan_id, ai_explanation=explanation, **simulation.model_dump()
    )


@router.post("/suitability/assess", response_model=SuitabilityResponse)
def assess_user_suitability(
    payload: SuitabilityRequest, db: DatabaseSession
) -> SuitabilityResponse:
    """Evaluate BR-12 3-question Suitability + hard vetoes + horizon capacity cap."""
    result = assess_suitability(payload)
    if payload.session_id:
        save_session_suitability_cap(
            db, payload.session_id, result.willingness_level, assessment=result,
        )
        db.commit()
    return result


@router.get("/sessions/{session_id}/suitability", response_model=SuitabilityResponse | None)
def get_suitability(session_id: str, db: DatabaseSession) -> SuitabilityResponse | None:
    return get_session_suitability_assessment(db, session_id)


@router.post("/emergency-fund/assess", response_model=EmergencyFundAssessResponse)
def assess_ef_multiplier(
    payload: EmergencyFundAssessRequest, db: DatabaseSession
) -> EmergencyFundAssessResponse:
    """Evaluate BR-05 & BR-06 CFP emergency fund multiplier and idle-wallet sweep."""
    result = assess_emergency_fund(payload)
    if payload.session_id:
        save_session_ef_assessment(db, payload.session_id, result)
        db.commit()
    return result


@router.post("/sessions/{session_id}/plan/roadmap", response_model=RoadmapResponse)
def generate_three_phase_roadmap(
    session_id: str, payload: RoadmapRequest, db: DatabaseSession
) -> RoadmapResponse:
    """Build BR-07 & BR-11 3-phase waterfall roadmap (EF fill -> growth -> glide path)."""
    cashflow = CashflowService(db).analyze(session_id)
    suitability_cap = get_session_suitability_cap(db, session_id)
    return build_roadmap(cashflow, payload, suitability_cap=suitability_cap)


@router.post("/auth-policy/evaluate", response_model=AuthPolicyResponse)
def evaluate_transaction_auth(
    payload: AuthPolicyRequest, db: DatabaseSession
) -> AuthPolicyResponse:
    """Evaluate BR-15 NHNN TT 50/2024 & TT 77/2025 authentication tier."""
    if payload.session_id is not None:
        total = ExecutionService(db).daily_executed_vnd(payload.session_id)
        payload = payload.model_copy(update={"daily_cumulative_vnd": total})
    return evaluate_auth_policy(payload)


@router.post("/sessions/{session_id}/plan/optimize", response_model=OptimizePlanResponse)
def optimize_session_plan(
    session_id: str, payload: OptimizePlanRequest, db: DatabaseSession
) -> OptimizePlanResponse:
    """Run verifiable LP yield optimizer & 6-metric benchmark against static policy."""
    cashflow = CashflowService(db).analyze(session_id)
    suitability_cap = get_session_suitability_cap(db, session_id)
    return optimize_goal_plan(cashflow, payload, suitability_cap=suitability_cap)
