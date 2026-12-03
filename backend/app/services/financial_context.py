"""Typed, read-only projections of persisted financial facts for a planning turn.

Conversation text is not the ledger. Posted capital is never saved as external
savings; deadlines remain absolute when sandbox periods advance.
"""
from datetime import UTC, date
from pydantic import Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import FinancialPlan, ExecutionDraftRecord, ExpenseCase, AuditEvent, Transaction
from app.schemas.planner import PlannerModel, SolverGoal, Vnd
from app.services.goal_input_evidence import installment_deadline, months_until
from app.services.sandbox_adapter import PLANNING_TZ, get_planning_config, planning_date, month_start


class RecordedExpense(PlannerModel):
    case_id: str
    receipt_id: str
    confirmed_at: str
    paid_vnd: Vnd
    due_date: date
    plan_id: str | None = None
    status: str = 'RECORDED'


class FinancialContext(PlannerModel):
    schema_version: int = 1
    effective_date: date
    period: int
    active_plan_id: str | None = None
    regular_surplus_vnd: Vnd | None = None
    period_budget_vnd: Vnd | None = None
    period_spending_vnd: Vnd = 0
    posted_principal: dict[str, int] = Field(default_factory=dict)
    deadlines: dict[str, date] = Field(default_factory=dict)
    recorded_expenses: list[RecordedExpense] = Field(default_factory=list)

    def solver_inputs(self, goals: list[SolverGoal]) -> list[SolverGoal]:
        return [g.model_copy(update={'existing_savings_vnd':
            g.existing_savings_vnd + self.posted_principal.get(g.goal_id, 0)}) for g in goals]

    def packet(self) -> dict:
        return self.model_dump(mode='json')


def financial_context(db: Session, sid: str) -> FinancialContext:
    from app.services.execution_service import ExecutionService
    config = get_planning_config(db, sid)
    offset = int(config.get('simulated_month_offset', 0))
    today = planning_date()
    effective = month_start(today, offset) if offset else today
    plans = list(db.scalars(select(FinancialPlan).where(FinancialPlan.demo_session_id == sid)
        .order_by(FinancialPlan.version)))
    active = next((p for p in plans if p.is_active), None)
    stored = config.get('goal_deadlines_v1') or {}
    deadlines = {}
    previous = {}
    # Read old versions without rewriting them. Period events provide the clock
    # for versions created in a simulated month rather than wall-clock today.
    period_dates = {event.entity_id: date.fromisoformat(event.metadata_json['simulated_month'])
        for event in db.scalars(select(AuditEvent).where(AuditEvent.demo_session_id == sid,
            AuditEvent.event_type == 'PERIOD_ADVANCED'))}
    effective_origin = None
    for plan in plans:
        created = plan.created_at if plan.created_at.tzinfo else plan.created_at.replace(tzinfo=UTC)
        effective_origin = period_dates.get(plan.id, effective_origin or created.astimezone(PLANNING_TZ).date())
        if not (plan.change_reason or '').startswith('Kỳ góp tháng thứ'):
            effective_origin = max(effective_origin, created.astimezone(PLANNING_TZ).date())
        for goal in plan.goals_json:
            gid = goal['goal_id']
            if gid not in previous or previous[gid] != goal['horizon_months']:
                deadlines[gid] = installment_deadline(effective_origin, goal['horizon_months'])
            previous[gid] = goal['horizon_months']
    for gid, value in stored.items():
        deadlines[gid] = date.fromisoformat(value)
    posted = {}
    service = ExecutionService(db)
    executed = db.execute(select(FinancialPlan, ExecutionDraftRecord).join(ExecutionDraftRecord,
        ExecutionDraftRecord.plan_id == FinancialPlan.id).where(FinancialPlan.demo_session_id == sid,
        ExecutionDraftRecord.executed)).all()
    from app.schemas.planner import SimulationResult
    for plan, draft in executed:
        simulation = SimulationResult.model_validate(plan.simulation_json)
        amounts = plan.goal_contributions_json or service._recover_goal_contributions(plan, simulation) or {}
        if snapshot := draft.payload_json.get('installment_snapshot'):
            amounts = {c['goal_id']: c['proposed_vnd'] for c in snapshot['proposal']['changes']}
        if draft.payload_json.get("extra_allocations"):
            amounts = {gid: sum(buckets.values()) for gid, buckets in draft.payload_json["goal_bucket_contributions"].items()}
        for gid, amount in amounts.items():
            posted[gid] = posted.get(gid, 0) + amount
    expenses = []
    for case in db.scalars(select(ExpenseCase).where(ExpenseCase.demo_session_id == sid)):
        if not case.receipt:
            continue
        receipt = case.receipt
        expenses.append(RecordedExpense(case_id=case.id, receipt_id=receipt['expense_tx_id'],
            confirmed_at=receipt['recorded_at'], paid_vnd=receipt['paid_vnd'],
            due_date=case.terms['due_date'], plan_id=case.review.get('plan_id')))
    expenses.sort(key=lambda x: (x.confirmed_at, x.case_id))
    from app.services.cashflow_service import CashflowService
    from app.services.planner_contracts import CashflowNotConfiguredError
    try:
        cash = CashflowService(db).analyze(sid, persist=False)
    except CashflowNotConfiguredError:
        cash = None
    if cash:
        # Both the expense screen and sandbox transactions feed the budget. A
        # confirmed expense also appears in cashflow; match its transaction id.
        seen = {entry.receipt_id for entry in expenses}
        items = {i.tx_id: i for i in cash.one_off_items if i.one_off and i.tx_id not in seen
                 and i.date.replace(day=1) == effective.replace(day=1)}
        if items:
            for transaction in db.scalars(select(Transaction).where(Transaction.demo_session_id == sid,
                    Transaction.id.in_(items), Transaction.cashflow_source.in_(["SANDBOX", f"SANDBOX_PERIOD_{config.get('simulated_period', 1)}"]))):
                item = items[transaction.id]
                expenses.append(RecordedExpense(case_id=item.tx_id, receipt_id=item.tx_id,
                    confirmed_at=transaction.created_at.isoformat(), paid_vnd=item.amount_vnd, due_date=item.date))
        expenses.sort(key=lambda x: (x.confirmed_at, x.case_id))
    return FinancialContext(regular_surplus_vnd=cash.safe_surplus_vnd if cash else None,
        period_budget_vnd=cash.period_budget_vnd if cash else None,
        period_spending_vnd=(cash.one_off_expense_vnd + cash.manual_period_spending_vnd) if cash else 0,
        effective_date=effective, period=int(config.get('simulated_period', 1)),
        active_plan_id=active.id if active else None, posted_principal=posted,
        deadlines=deadlines, recorded_expenses=expenses)


def remaining_goals(context: FinancialContext, goals: list[SolverGoal]) -> list[SolverGoal]:
    """Resolve inherited deadlines, never silently extend an expired goal."""
    result = []
    for goal in goals:
        deadline = context.deadlines.get(goal.goal_id)
        months = months_until(context.effective_date, deadline) if deadline else goal.horizon_months
        if months is None:
            from app.services.planner_contracts import PlanVersionConflictError
            raise PlanVersionConflictError('Mục tiêu đã qua thời hạn. Hãy xác nhận thời hạn mới trước khi tính lại.')
        result.append(goal.model_copy(update={'horizon_months': months}))
    return result


class CapitalRoleUnclear(ValueError):
    pass


def bind_external_capital(context: FinancialContext, extraction, raw_text: str):
    """Bind capital-role evidence before adding posted principal exactly once."""
    import re
    from app.services.semantic_router import verified_quote
    from app.services.vi_financial_itn import normalize_vi_financial_text
    result = extraction.model_copy(deep=True)
    roles = {item.goal_id: item for item in result.capital_roles}
    bound_aggregate = False
    for goal in result.goals:
        gid = getattr(goal, 'goal_id', None)
        posted = context.posted_principal.get(gid, 0)
        changes = getattr(goal, 'changed_fields', [])
        if not posted or ('existing_savings_vnd' not in changes and not result.existing_savings_vnd):
            continue
        value = goal.existing_savings_vnd if 'existing_savings_vnd' in changes else result.existing_savings_vnd
        role = roles.get(gid)
        quote = verified_quote(role.quote, raw_text) if role else None
        amounts = {int(x) for x in re.findall(r'(?<!\d)(\d+) VND\b', normalize_vi_financial_text(quote or ''))}
        if role is None or quote is None or value not in amounts:
            raise CapitalRoleUnclear('Bạn đang nói tổng tiền hiện có gồm phần đã góp, hay tiền tiết kiệm riêng ngoài hệ thống?')
        if role.scope == 'TOTAL_CURRENT_CAPITAL':
            if value < posted:
                raise CapitalRoleUnclear('Tổng bạn nêu thấp hơn vốn đã góp được ghi nhận. Hãy đối chiếu khoản rút hoặc điều chỉnh trước khi tính tiếp.')
            value -= posted
        goal.existing_savings_vnd = value
        if hasattr(goal, 'changed_fields') and 'existing_savings_vnd' not in goal.changed_fields:
            goal.changed_fields.append('existing_savings_vnd')
        bound_aggregate = True
    if bound_aggregate:
        result.existing_savings_vnd = 0
    return result
