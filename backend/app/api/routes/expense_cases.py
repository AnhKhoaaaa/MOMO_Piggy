from typing import Annotated
from fastapi import APIRouter, Depends, Header
from pydantic import Field, StrictBool, StrictInt
from sqlalchemy.orm import Session
from app.database.session import get_db
from app.schemas.planner import PlannerModel
from app.services.expense_language import ExpenseStory, SuggestedExpense, suggest_expense
from app.services.sandbox_adapter import planning_date, get_planning_config, month_start
from app.services.llm_gateway import LLMGateway
from app.services.errors import DomainValidationError
from app.services.ledger_service import ServiceNotFoundError
from app.services.expense_case_service import (
    ExpenseContextView,
    ExpenseView,
    confirm_expense,
    read_case,
    read_expense_context,
    read_expense_view,
    refresh_recovery,
    save_review,
)
from app.services.expense_decision import ExpenseTerms
from app.services.expense_recovery import RecoveryComparison
from app.services.planner_contracts import CashflowNotConfiguredError
from app.services.planner_contracts import PlanVersionConflictError
from app.models import ChatMessage
from app.services.grounding_validator import format_vnd
from app.schemas.planner import ProductQAResponse, AnswerSource

router = APIRouter(prefix="/sessions/{session_id}/expense-cases")
Database = Annotated[Session, Depends(get_db)]
Revision = Annotated[StrictInt, Field(gt=0)]


class EditExpense(PlannerModel):
    terms: ExpenseTerms
    expected_revision: Revision


class ConfirmExpense(PlannerModel):
    expected_revision: Revision
    confirm: StrictBool


class PreviewExpensePlan(PlannerModel):
    expected_revision: Revision


@router.post("/{case_id}/plan-preview", response_model=ExpenseView)
def plan_preview(session_id: str, case_id: str, payload: PreviewExpensePlan, db: Database):
    case = read_case(db, session_id, case_id)
    if case.receipt or case.terms.get('deferred'):
        raise PlanVersionConflictError("Khoản chi đã ghi nhận hoặc đã hoãn. Hãy mở lại dữ liệu mới nhất.")
    terms = ExpenseTerms.model_validate(case.terms).model_copy(update={'plan_adjustment_requested': True})
    view = save_review(db, session_id, terms, case_id, payload.expected_revision)
    proposal = view.review.plan_preview
    if proposal is None:
        raise PlanVersionConflictError("Cần có kế hoạch và xác nhận đủ lịch thu chi, nguồn trả trước khi tính lại.")
    current = (f"Kỳ này đã góp {format_vnd(proposal.already_contributed_vnd)}; giữ nguyên khoản đã góp."
        if proposal.already_contributed_vnd else
        f"Đề xuất góp kỳ này: {format_vnd(proposal.previous_monthly_vnd)} → {format_vnd(proposal.current_monthly_vnd)}.")
    following = (f"Nếu thực hiện đúng phương án, từ kỳ tới dự kiến góp {format_vnd(proposal.next_monthly_vnd)}/tháng."
        if proposal.next_monthly_vnd is not None else "Có mục tiêu sắp hết hạn; cần chọn lại thời hạn trước khi tính mức góp kỳ tới.")
    text = (f"Đã tính lại theo nguồn tiền bạn đang chọn cho khoản chi {format_vnd(terms.amount_vnd)}. "
        + current + '\n\n' + following + ' ' + proposal.assumptions)
    result = ProductQAResponse(status='PRODUCT_QA', ai_explanation=text,
        sources=[AnswerSource(title='Bộ tính Core theo dòng tiền, quỹ và kế hoạch đang lưu',
            location='backend/app/services/expense_plan_preview.py', checked_on=view.review.today)],
        expense_case=view.model_dump(mode='json'))
    db.add(ChatMessage(demo_session_id=session_id, role='ASSISTANT', content=result.model_dump_json()))
    db.commit()
    return view


@router.get("/context", response_model=ExpenseContextView)
def context(session_id: str, db: Database):
    return read_expense_context(db, session_id)


@router.post("/interpret", response_model=SuggestedExpense)
async def interpret(session_id: str, payload: ExpenseStory, db: Database):
    today = planning_date()
    offset = int(get_planning_config(db, session_id).get("simulated_month_offset", 0))
    if offset:
        today = month_start(today, offset)
    bills: list[tuple[str, str]] = []
    goals: list[tuple[str, str]] = []
    try:
        ctx = read_expense_context(db, session_id)
        today = ctx.today
        bills = [(b.id, b.name) for b in ctx.bills]
        goals = [(g.goal_id, g.title) for g in ctx.goals]
    except (CashflowNotConfiguredError, ServiceNotFoundError):
        pass
    db.rollback()
    return await suggest_expense(payload.text, today, LLMGateway(), bills=bills, goals=goals)


@router.post("", response_model=ExpenseView)
def preview(session_id: str, payload: ExpenseTerms, db: Database,
            command_key: Annotated[str | None, Header(alias='Idempotency-Key')] = None):
    from app.services.command_receipts import Command
    from app.services.ledger_service import lock_session
    command = Command.create(session_id, 'create_expense', command_key, payload.model_dump(mode='json'))
    if command:
        lock_session(db, session_id)
        if previous := command.replay(db):
            return ExpenseView.model_validate(previous)
    result = save_review(db,session_id,payload)
    if command:
        command.save(db, result.model_dump(mode="json"))
    db.commit()
    return result


@router.get("/{case_id}", response_model=ExpenseView)
def restore(session_id: str, case_id: str, db: Database):
    return read_expense_view(db, session_id, case_id)


@router.put("/{case_id}", response_model=ExpenseView)
def revise(session_id: str, case_id: str, payload: EditExpense, db: Database):
    result = save_review(db,session_id,payload.terms,case_id,payload.expected_revision)
    db.commit()
    return result


@router.post("/{case_id}/confirm", response_model=ExpenseView)
def execute(session_id: str, case_id: str, payload: ConfirmExpense, db: Database):
    if not payload.confirm:
        raise DomainValidationError("Cần xác nhận rõ ràng trên phiếu chi mô phỏng.")
    result = confirm_expense(db,session_id,case_id,payload.expected_revision)
    db.commit()
    return result


@router.get("/{case_id}/recovery", response_model=RecoveryComparison)
def updated_recovery(session_id: str, case_id: str, db: Database):
    return refresh_recovery(db, session_id, case_id)
