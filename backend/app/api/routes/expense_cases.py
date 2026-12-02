from typing import Annotated
from fastapi import APIRouter, Depends
from pydantic import Field, StrictBool, StrictInt
from sqlalchemy.orm import Session
from app.database.session import get_db
from app.schemas.planner import PlannerModel
from app.services.expense_language import ExpenseStory, SuggestedExpense, suggest_expense
from app.services.sandbox_adapter import planning_date, get_planning_config, month_start
from app.services.llm_gateway import LLMGateway
from app.services.errors import DomainValidationError
from app.services.expense_case_service import (
    ExpenseContextView,
    ExpenseView,
    confirm_expense,
    expense_view,
    read_case,
    read_expense_context,
    refresh_recovery,
    save_review,
)
from app.services.expense_decision import ExpenseTerms
from app.services.expense_recovery import RecoveryComparison
from app.services.planner_contracts import CashflowNotConfiguredError

router = APIRouter(prefix="/sessions/{session_id}/expense-cases")
Database = Annotated[Session, Depends(get_db)]
Revision = Annotated[StrictInt, Field(gt=0)]


class EditExpense(PlannerModel):
    terms: ExpenseTerms
    expected_revision: Revision


class ConfirmExpense(PlannerModel):
    expected_revision: Revision
    confirm: StrictBool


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
    except CashflowNotConfiguredError:
        pass
    db.rollback()
    return await suggest_expense(payload.text, today, LLMGateway(), bills=bills, goals=goals)


@router.post("", response_model=ExpenseView)
def preview(session_id: str, payload: ExpenseTerms, db: Database):
    result = save_review(db,session_id,payload)
    db.commit()
    return result


@router.get("/{case_id}", response_model=ExpenseView)
def restore(session_id: str, case_id: str, db: Database):
    return expense_view(read_case(db,session_id,case_id))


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
