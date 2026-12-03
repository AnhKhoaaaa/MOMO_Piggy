"""Conversational entry for urgent expense decisions inside the main Piggy chat."""
from sqlalchemy.orm import Session

from app.schemas.planner import AnswerSource, PendingClarification, PlanGenerateRequest, ProductQAResponse
from app.services.core_chat_service import pending_response
from app.services.expense_case_service import (
    ExpenseView,
    read_case,
    read_expense_context,
    read_expense_view,
    save_review,
)
from app.services.expense_decision import ExpenseTerms
from app.services.expense_language import suggest_expense
from app.services.llm_gateway import LLMGateway
from app.services.ledger_service import ServiceNotFoundError
from app.services.planner_contracts import CashflowNotConfiguredError
from app.services.sandbox_adapter import get_planning_config, planning_date, update_planning_config

ACTIVE_EXPENSE_KEY = "active_expense_case_id"


def active_expense_summary(db: Session, session_id: str) -> dict | None:
    """Return a compact, PII-free summary of the open unconfirmed expense case, if any."""
    case_id = get_planning_config(db, session_id).get(ACTIVE_EXPENSE_KEY)
    if not case_id:
        return None
    try:
        view = read_expense_view(db, session_id, case_id)
    except (ServiceNotFoundError, CashflowNotConfiguredError):
        return None
    if view.receipt is not None or view.terms.deferred:
        return None
    return {
        "case_id": view.case_id,
        "revision": view.revision,
        "amount_vnd": view.terms.amount_vnd,
        "due_date": view.terms.due_date.isoformat(),
        "allow_reserve": view.terms.allow_reserve,
        "status": "STALE" if view.requires_refresh else view.review.funding.status,
        "missing_vnd": None if view.requires_refresh else view.review.funding.missing_vnd,
    }


def recent_confirmed_expense(db: Session, session_id: str) -> dict | None:
    """Return compact summary of the most recently confirmed sandbox expense, if any."""
    summary = get_planning_config(db, session_id).get("last_confirmed_expense")
    return summary if isinstance(summary, dict) else None


def _expense_explanation(
    view: ExpenseView, *, matched_names: list[str], ambiguous_names: list[str], protected_quote: str | None,
) -> str:
    parts = [view.review.grounded_summary] if view.review.grounded_summary else []
    if preview := view.review.plan_preview:
        from app.services.grounding_validator import format_vnd
        parts.insert(0, f"Đã tính lại theo lựa chọn của bạn: đề xuất góp kỳ này {format_vnd(preview.current_monthly_vnd)}. "
            + (f"Theo các giả định của bản xem thử, kỳ tới dự kiến góp {format_vnd(preview.next_monthly_vnd)}/tháng. "
                if preview.next_monthly_vnd is not None else "Cần xem lại thời hạn hoặc lịch bù quỹ trước khi chốt mức góp kỳ tới. ")
            + "Bản tính lại nằm trên thẻ bên dưới; chưa chi tiền hay sửa kế hoạch đã lưu.")
    if matched_names:
        parts.append(f"Đã chừa tiền cho {', '.join(matched_names)}.")
    elif ambiguous_names:
        parts.append("Có nhiều hóa đơn khớp. Piggy chừa tiền cho mọi hóa đơn trong lịch.")
    elif protected_quote:
        parts.append(f"Chưa tìm thấy «{protected_quote}» trong lịch. Mở phiếu để nhập số tiền cần chừa.")
    if view.review.risk_lock_warning:
        parts.append(view.review.risk_lock_warning)
    parts.append("Đây là bản xem thử, chưa chi tiền.")
    return "\n\n".join(part for part in parts if part)


async def handle_urgent_expense_chat(
    db: Session,
    gateway: LLMGateway,
    session_id: str,
    request: PlanGenerateRequest,
) -> tuple[ProductQAResponse | PendingClarification, list[str]]:
    try:
        ctx = read_expense_context(db, session_id)
    except (CashflowNotConfiguredError, ServiceNotFoundError):
        return (
            pending_response(
                request,
                "Bạn hãy cấu hình nguồn thu chi (hoặc cấp quyền đọc sao kê) để Piggy kiểm tra số dư ví và hóa đơn trước khi chi nhé.",
                ["Chọn nguồn thu chi"],
            ),
            ["review_urgent_expense"],
        )

    open_case = None
    open_case_id = get_planning_config(db, session_id).get(ACTIVE_EXPENSE_KEY)
    if open_case_id:
        try:
            candidate = read_case(db, session_id, open_case_id)
            if candidate.receipt is None and not (candidate.terms or {}).get('deferred'):
                open_case = candidate
        except (ServiceNotFoundError, CashflowNotConfiguredError):
            open_case = None

    bills = [(b.id, b.name) for b in ctx.bills]
    goals = [(g.goal_id, g.title) for g in ctx.goals]
    suggestion = await suggest_expense(
        request.raw_text, ctx.today, gateway, bills=bills, goals=goals,
    )
    pending_input = get_planning_config(db, session_id).get('expense_input_pending') or {}
    if (request.clarification_id and request.clarification_id == pending_input.get('clarification_id')
            and suggestion.amount_vnd is None and suggestion.event != 'PAID'):
        suggestion = suggestion.model_copy(update={'amount_vnd': pending_input['amount_vnd']})

    if suggestion.event == "PAID":
        if open_case is not None:
            update_planning_config(db, session_id, **{ACTIVE_EXPENSE_KEY: None})
        return (
            ProductQAResponse(
                status="PRODUCT_QA",
                ai_explanation=(
                    "Piggy nhận thấy khoản chi này bạn đã thanh toán rồi nên không mở phiếu chi mới "
                    "(tránh trừ tiền hai lần). Nếu bạn muốn điều chỉnh mức góp kỳ này sau khoản đã chi, "
                    "hãy cho biết số tiền đã chi và mục tiêu cần ưu tiên hoặc đối chiếu trong mục Thu chi."
                ),
                sources=[
                    AnswerSource(
                        title="Quy tắc đối chiếu khoản chi gấp Piggy",
                        location="backend/app/services/expense_case_service.py",
                        checked_on=planning_date(),
                    )
                ],
            ),
            ["review_urgent_expense"],
        )

    # Decide whether to revise the open case or create a new one.
    editing_open = False
    if open_case is not None:
        open_terms = ExpenseTerms.model_validate(open_case.terms)
        is_new_distinct_story = (
            suggestion.amount_vnd is not None
            and suggestion.due_date is not None
            and (
                suggestion.amount_vnd != open_terms.amount_vnd
                or suggestion.due_date != open_terms.due_date
            )
            and suggestion.allow_reserve is None
        )
        if not is_new_distinct_story:
            editing_open = True
            merged = open_terms.model_copy(update={
                "amount_vnd": suggestion.amount_vnd or open_terms.amount_vnd,
                "due_date": suggestion.due_date or open_terms.due_date,
                "allow_reserve": (
                    suggestion.allow_reserve
                    if suggestion.allow_reserve is not None
                    else open_terms.allow_reserve
                ),
                "protected_bill_ids": (
                    list(dict.fromkeys([*open_terms.protected_bill_ids, *suggestion.matched_bill_ids]))
                    if suggestion.matched_bill_ids
                    else open_terms.protected_bill_ids
                ),
                "flexible_goal_id": (
                    suggestion.matched_flexible_goal_id
                    if suggestion.matched_flexible_goal_id is not None
                    else open_terms.flexible_goal_id
                ),
                "plan_adjustment_requested": suggestion.plan_adjustment_requested or open_terms.plan_adjustment_requested,
            })
            view = save_review(
                db, session_id, merged, case_id=open_case.id, revision=open_case.revision,
            )

    if not editing_open:
        if suggestion.amount_vnd is None:
            return (
                pending_response(
                    request,
                    "Bạn dự kiến cần chi bao nhiêu tiền và vào ngày nào? (Ví dụ: Mai cần 3 triệu sửa laptop, giữ tiền học)",
                    ["Mai cần 3 triệu sửa laptop, giữ tiền học"],
                ),
                ["review_urgent_expense"],
            )
        if suggestion.due_date is None:
            answer = pending_response(request,
                "Bạn cần trả khoản này vào ngày nào? Piggy cần biết hạn trả để giữ đủ tiền cho hóa đơn và sinh hoạt.",
                ["Hôm nay", "Ngày mai"])
            update_planning_config(db, session_id, expense_input_pending={
                'amount_vnd': suggestion.amount_vnd, 'clarification_id': answer.clarification_id})
            return answer, ["review_urgent_expense"]
        default_flexible_goal = (
            suggestion.matched_flexible_goal_id
            if suggestion.matched_flexible_goal_id is not None
            else None
        )
        terms = ExpenseTerms(
            amount_vnd=suggestion.amount_vnd,
            due_date=suggestion.due_date or ctx.today,
            allow_reserve=bool(suggestion.allow_reserve) if suggestion.allow_reserve is not None else False,
            calendar_reviewed=False,
            protected_bill_ids=suggestion.matched_bill_ids,
            flexible_goal_id=default_flexible_goal,
            plan_adjustment_requested=suggestion.plan_adjustment_requested,
        )
        view = save_review(db, session_id, terms)

    update_planning_config(db, session_id, **{ACTIVE_EXPENSE_KEY: view.case_id, 'expense_input_pending': None})
    bill_names = {b.id: b.name for b in ctx.bills}
    matched_names = [bill_names[bid] for bid in suggestion.matched_bill_ids if bid in bill_names]
    ambiguous_names = [bill_names[bid] for bid in suggestion.ambiguous_bill_ids if bid in bill_names]

    return (
        ProductQAResponse(
            status="PRODUCT_QA",
            ai_explanation=_expense_explanation(
                view, matched_names=matched_names, ambiguous_names=ambiguous_names,
                protected_quote=suggestion.protected_quote,
            ),
            sources=[
                AnswerSource(
                    title="Bộ tính nguồn tiền theo ngày và quỹ dự phòng Piggy",
                    location="backend/app/services/expense_decision.py",
                    checked_on=planning_date(),
                )
            ],
            expense_case=view.model_dump(mode="json"),
        ),
        ["review_urgent_expense"],
    )
