import json
from collections.abc import Callable
from hashlib import sha256
from typing import Annotated, Literal

from fastapi import Header, APIRouter, Body, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.models import DemoSession, FinancialPlan
from app.schemas.core import (
    AllocateEfSurplusRequest,
    AllocateEfSurplusResponse,
    CombineDraftSource,
    CombinePlanRequest,
    CombinePlanResponse,
    CombineTaskOption,
    CorePlanSolveRequest,
)
from app.schemas.evolution import (
    EvolutionApplyRequest,
    EvolutionPreviewRequest,
    EvolutionRecalculateRequest,
    EvolutionRecalculateResult,
    EvolutionResult,
)
from app.schemas.planner import (
    AdvancePeriodResponse,
    ApplyShockV2Request,
    CashflowAnalyzeRequest,
    CashflowAnalyzeResponse,
    CashflowCategoryPage,
    CashflowCategoryReviewUpdate,
    CashflowReportCategory,
    CashflowScheduleUpdate,
    CashflowSetupResponse,
    ChatMessage,
    Direction,
    ExecutionDraft,
    OneOffExpenseUpdate,
    PersonaReference,
    PlanExecuteRequest,
    PlanExecuteResponse,
    PlanGenerateRequest,
    PlanGenerateResponse,
    PlannerChatResponse,
    PlannerStateResponse,
    PlannerTrace,
    PlanPreviewResponse,
    ReadyPlanResponse,
    SavedStressPlan,
    SimulatedTxResponse,
    SimulateEventRequest,
    SimulateEventResponse,
    SimulateTransactionRequest,
    SimulationResult,
    SolverGoal,
)
from app.services.agent_orchestrator import AgentOrchestrator, AgentToolError, latest_chat_review
from app.services.auth_policy_service import (
    AuthPolicyRequest,
    AuthPolicyResponse,
    evaluate_auth_policy,
)
from app.services.cashflow_categorizer import categorize_transactions
from app.services.cashflow_service import require_reviewed_cashflow, CashflowService
from app.services.emergency_fund_service import (
    EmergencyFundAssessRequest,
    EmergencyFundAssessResponse,
    assess_emergency_fund,
    save_session_ef_assessment,
)
from app.services.errors import DomainValidationError
from app.services.evolution_engine import PlanEvolutionEngine
from app.services.evolution_snapshot import build_planning_snapshot
from app.services.execution_service import ExecutionService
from app.services.grounding_validator import (
    deterministic_tradeoff_explanations,
    explain_plan_basis,
    format_tradeoff_summary,
    format_vnd,
    solver_explanation,
)
from app.services.ledger_service import lock_session, require_vnd
from app.services.llm_gateway import LLMGatewayError, LLMSettings
from app.services.memory_store import PlannerMemoryStore
from app.services.persona_seed import PERSONAS
from app.services.planner_contracts import CashflowNotConfiguredError, PlanVersionConflictError
from app.services.policy_loader import load_policy
from app.services.portfolio_solver import PortfolioSolver
from app.services.preview_task_graph import PreviewTaskTurn, ReviewedChatPlan
from app.services.roadmap_service import (
    RoadmapRequest,
    RoadmapResponse,
    build_roadmap,
)
from app.services.sandbox_adapter import get_planning_config, parse_cashflow_csv
from app.services.sandbox_service import SandboxService
from app.services.stress_installment import apply_stress_installment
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


@router.get("/personas", response_model=list[PersonaReference])
def list_personas() -> list[PersonaReference]:
    return [
        PersonaReference(
            persona_id=persona_id, name=name, monthly_income_vnd=income,
            fixed_expense_vnd=fixed, initial_emergency_fund_vnd=emergency,
        )
        for persona_id, (name, income, fixed, _, emergency) in PERSONAS.items()
    ]


@router.post(
    "/sessions/{session_id}/cashflow/analyze", response_model=CashflowSetupResponse
)
def analyze_cashflow(
    session_id: str, payload: CashflowAnalyzeRequest, db: DatabaseSession
) -> CashflowSetupResponse:
    """Configure consent/manual/history and compute cashflow from persisted input."""
    result = CashflowService(db, categorizer=categorize_transactions).configure(session_id, payload)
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


@router.delete("/sessions/{session_id}/cashflow/ai-consent", status_code=204)
def revoke_cashflow_ai_consent(session_id: str, db: DatabaseSession) -> None:
    CashflowService(db).revoke_ai_categorization(session_id)
    db.commit()


@router.post("/sessions/{session_id}/cashflow/refresh", response_model=CashflowAnalyzeResponse)
def refresh_cashflow(session_id: str, db: DatabaseSession) -> CashflowAnalyzeResponse:
    """Recalculate from the persisted source without reseeding or changing consent."""
    lock_session(db, session_id)
    result = CashflowService(db, categorizer=categorize_transactions).analyze(session_id)
    db.commit()
    return result


@router.put("/sessions/{session_id}/cashflow/schedule", response_model=CashflowAnalyzeResponse)
def update_cashflow_schedule(
    session_id: str, payload: CashflowScheduleUpdate, db: DatabaseSession,
) -> CashflowAnalyzeResponse:
    result = CashflowService(db).update_schedule(session_id, payload)
    db.commit()
    return result


@router.get(
    "/sessions/{session_id}/cashflow/categories/{direction}/{category}",
    response_model=CashflowCategoryPage,
)
def get_cashflow_category_transactions(
    session_id: str, direction: Direction, category: CashflowReportCategory, db: DatabaseSession,
    offset: Annotated[int, Query(ge=0)] = 0, limit: Annotated[int, Query(ge=1, le=100)] = 25,
) -> CashflowCategoryPage:
    return CashflowService(db).category_transactions(
        session_id, direction, category, offset=offset, limit=limit,
    )


@router.post(
    "/sessions/{session_id}/cashflow/import-csv", response_model=CashflowSetupResponse
)
def import_cashflow_csv(
    session_id: str,
    db: DatabaseSession,
    content: Annotated[str, Body(media_type="text/csv")],
    consent_granted: bool = False,
    ai_categorization_granted: bool = False,
) -> CashflowSetupResponse:
    if not consent_granted:
        raise HTTPException(status_code=403, detail="Explicit read consent is required")
    try:
        rows = parse_cashflow_csv(content)
        return analyze_cashflow(
            session_id,
            CashflowAnalyzeRequest(
                consent_granted=True, override_transactions=rows,
                ai_categorization_granted=ai_categorization_granted,
            ),
            db,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.put("/sessions/{session_id}/cashflow/one-off", response_model=CashflowAnalyzeResponse)
def update_cashflow_one_off(
    session_id: str, payload: OneOffExpenseUpdate, db: DatabaseSession,
) -> CashflowAnalyzeResponse:
    result = CashflowService(db).update_one_off(session_id, payload)
    db.commit()
    return result


@router.put("/sessions/{session_id}/cashflow/review", response_model=CashflowAnalyzeResponse)
def resolve_cashflow_review_item(
    session_id: str, payload: CashflowCategoryReviewUpdate, db: DatabaseSession,
) -> CashflowAnalyzeResponse:
    result = CashflowService(db).resolve_review_item(session_id, payload)
    db.commit()
    return result


def get_agent(db: DatabaseSession) -> AgentOrchestrator:
    from app.services.agent_factory import build_agent
    return build_agent(db)



@router.post(
    "/sessions/{session_id}/plan/generate", response_model=PlanGenerateResponse,
)
async def generate_plan(
    session_id: str,
    payload: PlanGenerateRequest,
    db: DatabaseSession,
    agent: Annotated[AgentOrchestrator, Depends(get_agent)],
    command_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
    apply_changes: Annotated[bool, Query(
        description="Set true only after the user confirms saving changes to an existing plan.",
    )] = False,
) -> PlanGenerateResponse:
    """Generate a natural-language plan, or preview changes until explicitly confirmed."""
    from app.services.command_receipts import Command, CURRENT_COMMAND, ReplayedCommand
    from pydantic import TypeAdapter
    command = Command.create(session_id, 'chat_turn', command_key,
        {'request': payload.model_dump(mode='json'), 'apply_changes': apply_changes})
    if command and (previous := command.replay(db)):
        return TypeAdapter(PlanGenerateResponse).validate_python(previous)
    try:
        current = CashflowService(db).analyze(session_id, persist=False)
    except CashflowNotConfiguredError:
        pass
    else:
        require_reviewed_cashflow(current)
    command_token = CURRENT_COMMAND.set(command)
    try:
        result = await agent.generate(session_id, payload, apply_changes=apply_changes)
        if command:
            from app.services.ledger_service import lock_session
            lock_session(db, session_id)
            if previous := command.replay(db):
                db.rollback()
                return TypeAdapter(PlanGenerateResponse).validate_python(previous)
            command.save(db, result.response.model_dump(mode='json'))
        db.commit()
        return result.response
    except ReplayedCommand as replay:
        db.rollback()
        return TypeAdapter(PlanGenerateResponse).validate_python(replay.response)
    except TimeoutError:
        db.rollback()
        raise HTTPException(
            status_code=504, detail="AI processing timed out. Please try again.",
        ) from None
    except LLMGatewayError:
        db.rollback()
        raise HTTPException(
            status_code=503,
            detail="Trợ lý AI đang tạm bận hoặc kết nối nhà cung cấp bị gián đoạn. Vui lòng thử lại sau vài giây.",
        ) from None
    except AgentToolError:
        db.rollback()
        raise HTTPException(
            status_code=422, detail="The AI proposed an invalid action. Please rephrase the request.",
        ) from None
    except BaseException:
        db.rollback()
        raise
    finally:
        CURRENT_COMMAND.reset(command_token)


@router.get("/sessions/{session_id}/state", response_model=PlannerStateResponse)
def get_planner_state(
    session_id: str, db: DatabaseSession, include_withdrawal_capacity: bool = False,
) -> PlannerStateResponse:
    """Read the active plan, wallet and buckets for this session after a page reload."""
    return ExecutionService(db).state(
        session_id, include_withdrawal_capacity=include_withdrawal_capacity,
    )


@router.get("/sessions/{session_id}/chat", response_model=PlannerChatResponse)
def get_planner_chat(session_id: str, db: DatabaseSession,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    before: str | None = None,
) -> PlannerChatResponse:
    memory = PlannerMemoryStore(db).load(session_id)
    messages = []
    page, next_cursor = PlannerMemoryStore(db).chat_page(session_id, limit=limit, before=before)
    for message in page:
        if message.role == "ASSISTANT":
            try:
                content = json.loads(message.content)
            except ValueError:
                content = None
            if isinstance(content, dict) and "reviewed_plan" in content:
                content.pop("reviewed_plan")
                message = message.model_copy(update={"content": json.dumps(content, ensure_ascii=False)})
        messages.append(message)
    preview = None
    review = latest_chat_review(memory, latest_only=True)
    active_id = memory.active_plan.plan_id if memory.active_plan else None
    if review is None:
        task = PreviewTaskTurn(db, session_id, active_id).task
        if task and task.status == "OPEN" and not task.pending and not task.semantic_pending:
            review = task.review
    if review and review.active_plan_id == active_id:
        preview = PlanPreviewResponse(**review.simulation.model_dump(), status="PREVIEW",
            ai_explanation=review.explanation, preview_id=review.preview_id,
            reviewed_goals=review.goals, reviewed_active_plan_id=active_id,
            reviewed_risk_level=review.requested_risk_level, commitment_impact=review.commitment_impact)
    return PlannerChatResponse(
        preview=preview, messages=messages, clarification=memory.pending_clarification, next_cursor=next_cursor,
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
    session_id: str, plan_id: str, db: DatabaseSession, proposal_id: str | None = None,
    surplus_mode: Literal["reserve", "accelerate"] = "reserve",
) -> ExecutionDraft:
    """Prepare the first installment for explicit confirmation."""
    result = ExecutionService(db).create_draft(session_id, plan_id, proposal_id=proposal_id, surplus_mode=surplus_mode)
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
    "/sessions/{session_id}/sandbox/advance-period",
    response_model=AdvancePeriodResponse,
)
def advance_sandbox_period(
    session_id: str, db: DatabaseSession
) -> AdvancePeriodResponse:
    """Advance the Sandbox simulation to the next monthly period."""
    result = ExecutionService(db).advance_period(session_id)
    db.commit()
    return result


@router.post(
    "/sessions/{session_id}/plan/apply-shock-v2",
    response_model=ReadyPlanResponse,
)
def apply_shock_v2(
    session_id: str,
    db: DatabaseSession,
    payload: ApplyShockV2Request | None = None,
) -> ReadyPlanResponse:
    """Create a lightweight v2 catch-up plan after a period shock while protecting priority goals."""
    result = ExecutionService(db).apply_shock_v2(
        session_id, proposal_id=payload.proposal_id if payload else None,
    )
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
    service = SandboxService(db, categorizer=categorize_transactions)
    receipt = service.receipt(session_id, payload)
    if receipt and receipt.response_json is not None:
        return SimulatedTxResponse.model_validate(receipt.response_json)
    result = service.simulate_transaction(session_id, payload)
    proposal = ExecutionService(db).propose_installment(session_id) if payload.direction == "OUTFLOW" else None
    response = SimulatedTxResponse(
        **result.model_dump(),
        installment_proposal=proposal,
        trace=PlannerTrace(
            tools_used=["simulate_sandbox_transaction", "analyze_cashflow_and_leaks"],
            policy_version=load_policy().version, transaction_ids=[result.transaction_id],
        ),
        agent_alert=(
            f"Ngân sách góp kỳ này là {result.updated_cashflow.period_budget_vnd:,} VND. "
            f"Khoản dư dự kiến dài hạn là {result.updated_cashflow.safe_surplus_vnd:,} VND/tháng."
        ),
    )
    receipt = service.receipt(session_id, payload)
    if receipt:
        receipt.response_json = response.model_dump(mode="json")
    db.commit()
    return response


def _finalize_structured_plan(
    *,
    session_id: str,
    db: Session,
    cashflow: CashflowAnalyzeResponse,
    goals: list,
    risk_level: int,
    skip_emergency_fund: bool,
    monthly_budget_override_vnd: int | None,
    preview: bool,
    expected_active_plan_id: str | None,
    change_reason: str,
    explanation_prefix: str | None = None,
    verify_review: Callable[[SimulationResult], None] | None = None,
) -> PlanPreviewResponse | ReadyPlanResponse:
    """Solve portfolio allocation in pure Python and optionally persist active plan."""
    require_reviewed_cashflow(cashflow)
    capped_risk = min(risk_level, get_session_suitability_cap(db, session_id))
    from app.services.financial_context import financial_context
    solver_goals = financial_context(db, session_id).solver_inputs(goals)
    simulation, contributions = PortfolioSolver().solve_with_details(
        cashflow,
        solver_goals,
        capped_risk,
        skip_emergency_fund,
        monthly_budget_override_vnd,
    )
    if simulation.feasibility.status == "OVER_BUDGET" and simulation.feasibility.options:
        simulation.tradeoff_explanations = deterministic_tradeoff_explanations(simulation, goals)
    tradeoff_summary = format_tradeoff_summary(simulation.tradeoff_explanations)
    explanation = "\n\n".join(
        part
        for part in (
            explanation_prefix,
            solver_explanation(simulation),
            tradeoff_summary,
            explain_plan_basis(simulation, cashflow),
        )
        if part
    )
    if preview:
        return PlanPreviewResponse(status="PREVIEW", ai_explanation=explanation, **simulation.model_dump())
    if verify_review:
        verify_review(simulation)
    store = PlannerMemoryStore(db)
    had_chat = bool(store.load(session_id).recent_messages)
    memory = store.save_plan(
        session_id,
        expected_active_plan_id=expected_active_plan_id,
        goals=goals,
        simulation=simulation,
        risk_level_input=risk_level,
        goal_contributions=contributions,
        change_reason=change_reason,
    )
    if had_chat:
        goal_lines = "; ".join(f"{g.title} ({g.horizon_months} tháng)" for g in goals)
        store.save_turn(
            session_id,
            user_message=ChatMessage(role="USER", content="Chốt kế hoạch đang xem"),
            assistant_message=ChatMessage(
                role="ASSISTANT",
                content=(
                    f"Đã chốt kế hoạch v{memory.version}: {goal_lines}. "
                    f"Tổng mức góp dự kiến là {simulation.planned_monthly_vnd:,} VND/tháng."
                ),
            ),
            pending_clarification=None,
        )
    db.commit()
    return ReadyPlanResponse(
        status="READY", plan_id=memory.plan_id, ai_explanation=explanation, **simulation.model_dump()
    )


@router.post("/sessions/{session_id}/plan/solve", response_model=PlanGenerateResponse)
def solve_structured_plan(
    session_id: str, payload: CorePlanSolveRequest, db: DatabaseSession
) -> PlanGenerateResponse:
    """Independent Core entry point; the natural-language route remains Dev B's scope."""
    cashflow = CashflowService(db).analyze(session_id)
    return _finalize_structured_plan(
        session_id=session_id,
        db=db,
        cashflow=cashflow,
        goals=payload.goals,
        risk_level=payload.risk_level,
        skip_emergency_fund=payload.skip_emergency_fund,
        monthly_budget_override_vnd=payload.monthly_budget_override_vnd,
        preview=payload.preview,
        expected_active_plan_id=payload.expected_active_plan_id,
        change_reason="Structured Core test input",
    )


def _combinable_reviews(db: Session, session_id: str) -> dict[str, tuple[str, ReviewedChatPlan]]:
    reviews = {
        task.review.preview_id: (f"Bản {task.ordinal}", task.review)
        for task in PreviewTaskTurn(db, session_id, None).registry.tasks.values()
        if task.status in ("OPEN", "PAUSED") and task.review and not task.pending and not task.semantic_pending
    }
    latest = latest_chat_review(PlannerMemoryStore(db).load(session_id), latest_only=True)
    if latest and latest.standalone:
        reviews[latest.preview_id] = ("Bản thử từ chat", latest)
    return reviews


@router.get("/sessions/{session_id}/plan/combine-sources", response_model=list[CombineTaskOption])
def list_combine_sources(session_id: str, db: DatabaseSession) -> list[CombineTaskOption]:
    return [
        CombineTaskOption(
            preview_id=preview_id,
            title=f"{label} · " + ", ".join(goal.title for goal in review.goals),
        )
        for preview_id, (label, review) in _combinable_reviews(db, session_id).items()
    ]


@router.post("/sessions/{session_id}/plan/combine", response_model=CombinePlanResponse)
def combine_plan(session_id: str, payload: CombinePlanRequest, db: DatabaseSession) -> CombinePlanResponse:
    if payload.review_token:
        lock_session(db, session_id)
    active = db.scalar(select(FinancialPlan).where(
        FinancialPlan.demo_session_id == session_id, FinancialPlan.is_active,
    ))
    active_id = active.id if active else None
    if active_id != payload.expected_active_plan_id:
        raise PlanVersionConflictError("Kế hoạch đang dùng đã đổi. Hãy xem lại trước khi gộp.")

    goals: list[SolverGoal] = []
    amounts: list[int] = []
    risks: list[int] = []
    skip_emergency_fund = True
    if payload.include_active_plan:
        goals.extend(SolverGoal.model_validate(goal) for goal in active.goals_json)
        amounts.append(require_vnd(active.simulation_json.get("planned_monthly_vnd")))
        skip_emergency_fund = active.simulation_json.get("skip_emergency_fund", False)

    available = _combinable_reviews(db, session_id)
    for source in payload.sources:
        if isinstance(source, CombineDraftSource):
            goals.extend(source.goals)
            amounts.append(source.planned_monthly_vnd)
            risks.append(source.risk_level)
            skip_emergency_fund &= source.skip_emergency_fund
        else:
            entry = available.get(source.preview_id)
            if not entry:
                raise PlanVersionConflictError("Bản thử đã đổi hoặc không còn khả dụng. Hãy chọn lại.")
            _, review = entry
            goals.extend(review.goals)
            amounts.append(review.simulation.planned_monthly_vnd)
            risks.append(review.requested_risk_level)
            skip_emergency_fund &= review.simulation.skip_emergency_fund

    if len({goal.goal_id for goal in goals}) != len(goals):
        raise DomainValidationError("Các nguồn có mục tiêu trùng nhau. Hãy chọn các bản có mục tiêu riêng.")
    if len(goals) > 20:
        raise DomainValidationError("Kế hoạch chung hỗ trợ tối đa 20 mục tiêu.")

    requested = require_vnd(sum(amounts))
    cashflow = CashflowService(db).analyze(session_id)
    risk_level = active.risk_level_input if payload.include_active_plan else min(risks)

    def review_token(simulation: SimulationResult) -> str:
        snapshot = {
            "session_id": session_id,
            "request": payload.model_dump(mode="json", exclude={"review_token"}),
            "goals": [goal.model_dump(mode="json") for goal in goals],
            "amounts": amounts,
            "risk_level": risk_level,
            "policy_version": load_policy().version,
            "simulation": simulation.model_dump(mode="json", include=set(SimulationResult.model_fields)),
        }
        return sha256(json.dumps(snapshot, sort_keys=True).encode("utf-8")).hexdigest()

    def verify_review(simulation: SimulationResult) -> None:
        if payload.review_token != review_token(simulation):
            raise PlanVersionConflictError("Ngân sách hoặc kết quả gộp đã thay đổi. Hãy xem lại trước khi lưu.")

    plan = _finalize_structured_plan(
        session_id=session_id,
        db=db,
        cashflow=cashflow,
        goals=goals,
        risk_level=risk_level,
        skip_emergency_fund=skip_emergency_fund,
        monthly_budget_override_vnd=requested,
        preview=payload.review_token is None,
        expected_active_plan_id=active_id,
        change_reason="Gộp mục tiêu trên cùng ngân sách",
        verify_review=verify_review,
    )
    return CombinePlanResponse(
        goals=goals, source_monthly_vnd=amounts, requested_monthly_vnd=requested,
        budget_shortfall_vnd=max(0, requested - plan.budget_vnd), review_token=review_token(plan), plan=plan,
    )


@router.post("/sessions/{session_id}/plan/allocate-ef-surplus", response_model=AllocateEfSurplusResponse)
def allocate_ef_surplus(
    session_id: str, payload: AllocateEfSurplusRequest, db: DatabaseSession
) -> AllocateEfSurplusResponse:
    """Apply excess Emergency Fund capital directly to a chosen goal without calling LLM."""
    cashflow = CashflowService(db).analyze(session_id)
    require_reviewed_cashflow(cashflow)
    total_ef_surplus = max(0, cashflow.emergency_fund.current_vnd - cashflow.emergency_fund.target_vnd)
    available_ef_surplus = max(0, total_ef_surplus - payload.already_allocated_ef_vnd)
    target_goal = next((g for g in payload.goals if g.goal_id == payload.target_goal_id), None)
    if target_goal is None or target_goal.goal_type == "EMERGENCY":
        raise DomainValidationError("Không tìm thấy mục tiêu hợp lệ để trích phần dư Quỹ khẩn cấp.")
    goal_remaining = max(0, target_goal.target_amount_vnd - target_goal.existing_savings_vnd)
    requested = payload.amount_vnd if payload.amount_vnd is not None else available_ef_surplus
    applied_vnd = min(requested, available_ef_surplus, goal_remaining)
    if applied_vnd <= 0:
        raise DomainValidationError("Không còn phần dư Quỹ khẩn cấp khả dụng hoặc mục tiêu đã đủ vốn.")

    updated_goals = [
        g.model_copy(update={"existing_savings_vnd": g.existing_savings_vnd + applied_vnd})
        if g.goal_id == target_goal.goal_id
        else g
        for g in payload.goals
    ]
    plan_response = _finalize_structured_plan(
        session_id=session_id,
        db=db,
        cashflow=cashflow,
        goals=updated_goals,
        risk_level=payload.risk_level,
        skip_emergency_fund=payload.skip_emergency_fund,
        monthly_budget_override_vnd=payload.monthly_budget_override_vnd,
        preview=payload.preview,
        expected_active_plan_id=payload.expected_active_plan_id,
        change_reason=f"Trích phần dư Quỹ khẩn cấp vào {target_goal.title}",
        explanation_prefix=(
            f"Đã trích {format_vnd(applied_vnd)} từ phần dư Quỹ khẩn cấp làm vốn ban đầu "
            f"cho mục tiêu «{target_goal.title}»."
        ),
    )
    return AllocateEfSurplusResponse(
        applied_amount_vnd=applied_vnd,
        remaining_ef_surplus_vnd=available_ef_surplus - applied_vnd,
        target_goal_id=target_goal.goal_id,
        updated_goals=updated_goals,
        plan=plan_response,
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
    require_reviewed_cashflow(cashflow)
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
    require_reviewed_cashflow(cashflow)
    suitability_cap = get_session_suitability_cap(db, session_id)
    return optimize_goal_plan(cashflow, payload, suitability_cap=suitability_cap)


@router.post("/sessions/{session_id}/plan/evolve-preview", response_model=EvolutionResult)
async def evolve_plan_preview(
    session_id: str,
    db: DatabaseSession,
    payload: EvolutionPreviewRequest = Body(default_factory=EvolutionPreviewRequest),
) -> EvolutionResult:
    """Idea #15: Read-only stress testing & iterative plan evolution preview."""
    settings = LLMSettings()
    if not settings.plan_evolution_enabled:
        raise HTTPException(status_code=404, detail="Plan evolution preview is disabled")
    if db.get(DemoSession, session_id) is None:
        raise HTTPException(status_code=404, detail="Sandbox session not found")
    try:
        policy = load_policy()
        snapshot = build_planning_snapshot(db, session_id, payload, policy=policy)
    finally:
        db.rollback()
    engine = PlanEvolutionEngine(policy=policy, settings=settings)
    return await engine.evolve(snapshot)


@router.post("/sessions/{session_id}/plan/evolve-recalculate", response_model=EvolutionRecalculateResult)
def evolve_plan_recalculate(
    session_id: str,
    payload: EvolutionRecalculateRequest,
    db: DatabaseSession,
) -> EvolutionRecalculateResult:
    """Idea #15 Step 2: Build pure-Python non-linear phased plan P1 protecting selected scenarios."""
    settings = LLMSettings()
    if not settings.plan_evolution_enabled:
        raise HTTPException(status_code=404, detail="Plan evolution preview is disabled")
    if db.get(DemoSession, session_id) is None:
        raise HTTPException(status_code=404, detail="Sandbox session not found")
    try:
        policy = load_policy()
        snapshot = build_planning_snapshot(db, session_id, payload, policy=policy)
    finally:
        db.rollback()
    engine = PlanEvolutionEngine(policy=policy, settings=settings)
    return engine.recalculate_for_selected(snapshot, payload.selected_scenarios)


@router.post("/sessions/{session_id}/plan/evolve-apply", response_model=ReadyPlanResponse)
def save_evolved_plan(session_id: str, payload: EvolutionApplyRequest, db: DatabaseSession) -> ReadyPlanResponse:
    settings = LLMSettings()
    if not settings.plan_evolution_enabled:
        raise HTTPException(status_code=404, detail="Plan evolution preview is disabled")
    lock_session(db, session_id)
    active = db.scalar(
        select(FinancialPlan)
        .where(FinancialPlan.demo_session_id == session_id, FinancialPlan.is_active)
        .execution_options(populate_existing=True)
    )
    if payload.plan_id and (active is None or payload.plan_id != active.id):
        raise PlanVersionConflictError("Kế hoạch đang dùng đã thay đổi. Hãy thử lại các tình huống trước khi lưu.")

    policy = load_policy()
    snapshot = build_planning_snapshot(db, session_id, payload, policy=policy, require_cashflow_review=True)
    result = PlanEvolutionEngine(policy=policy, settings=settings).recalculate_for_selected(
        snapshot, payload.selected_scenarios,
    )
    if result.adaptive_policy is None or result.recommendation_version != payload.expected_recommendation_version:
        raise PlanVersionConflictError("Phương án đã thay đổi hoặc chưa đủ điều kiện lưu. Hãy tính lại kế hoạch.")

    current_period = int(get_planning_config(db, session_id).get("simulated_period", 1))
    already_contributed = (active is not None and active.status == "EXECUTED") or (
        ExecutionService(db).contributed_in_period(session_id, current_period) > 0
    )
    previous_strategy = snapshot.baseline_simulation.saved_stress_plan
    strategy = SavedStressPlan(
        adaptive_policy=result.adaptive_policy,
        summary_vi=result.summary_vi,
        scenario_summaries_vi=[f"{case.title_vi} · {case.event_summary_vi}" for case in result.scenario_comparisons],
        monthly_schedule=result.monthly_schedule,
        residual_risks=result.residual_risks,
        start_period=current_period + int(already_contributed),
        baseline_goal_allocations=(
            previous_strategy.baseline_goal_allocations
            if previous_strategy and previous_strategy.start_period is not None
            else snapshot.baseline_simulation.goal_allocations
        ),
    )
    simulation, contributions = apply_stress_installment(snapshot.baseline_simulation, strategy, 1, policy)
    from_active_plan = active is not None and (payload.plan_id is not None or payload.goals is None)
    risk_level = (
        active.risk_level_input if from_active_plan
        else payload.risk_level or (active.risk_level_input if active else 3)
    )
    saved = PlannerMemoryStore(db).save_plan(
        session_id, expected_active_plan_id=active.id if active else None,
        goals=snapshot.goals, simulation=simulation, risk_level_input=risk_level,
        goal_contributions=contributions,
        change_reason="Lưu phương án ứng phó sau kiểm thử",
        preserve_goal_deadlines=from_active_plan,
    )
    if already_contributed:
        db.get(FinancialPlan, saved.plan_id).status = "EXECUTED"
    db.commit()
    return ReadyPlanResponse(status="READY", plan_id=saved.plan_id, ai_explanation=strategy.summary_vi, **simulation.model_dump())
