"""Deadline projections for a changed installment, using posted contribution timing."""
from decimal import Decimal, ROUND_CEILING, ROUND_FLOOR, localcontext

from sqlalchemy import select

from app.models import AuditEvent, FinancialPlan
from app.schemas.planner import InstallmentGoalImpact
from app.services.financial_context import financial_context
from app.services.goal_input_evidence import months_until
from app.services.portfolio_solver import future_value, monthly_payment
from app.services.sandbox_adapter import PLANNING_TZ


def assess_installment(db, session_id, plan, simulation, contributions, policy):
    facts = financial_context(db, session_id)
    goals = {g["goal_id"]: g for g in plan.goals_json}
    events = list(db.scalars(select(AuditEvent).where(
        AuditEvent.demo_session_id == session_id, AuditEvent.event_type == "PLAN_EXECUTED")))
    plans = list(db.scalars(select(FinancialPlan).where(
        FinancialPlan.demo_session_id == session_id).order_by(FinancialPlan.version)))
    outcomes = []
    with localcontext() as context:
        context.prec = 64
        for projection in simulation.goal_projections:
            gid = projection.goal_id
            goal = goals[gid]
            deadline = facts.deadlines.get(gid)
            remaining = months_until(facts.effective_date, deadline) if deadline else projection.horizon_months
            months = remaining or 0
            if projection.initial_vnd is None:
                outcomes.append(InstallmentGoalImpact(goal_id=gid, title=goal["title"],
                    status="RECALCULATION_REQUIRED", remaining_installments=months))
                continue
            # External savings accrue from the version where their current value
            # was established. Posted installments remain separate capital.
            origin = plan.created_at
            for previous in reversed(plans):
                stored = next((g for g in previous.goals_json if g["goal_id"] == gid), None)
                if not stored or stored.get("existing_savings_vnd", 0) != goal.get("existing_savings_vnd", 0):
                    break
                origin = previous.created_at
            if origin.tzinfo:
                origin = origin.astimezone(PLANNING_TZ)
            elapsed = max(0, (facts.effective_date.year-origin.year)*12 + facts.effective_date.month-origin.month)
            capital = future_value(goal.get("existing_savings_vnd", 0), 0, projection.annual_rate, elapsed)
            growth = 1 + projection.annual_rate / 12
            for event in events:
                period = int(event.metadata_json.get("simulated_period", 1))
                if period > facts.period or (period == facts.period and months > 0):
                    continue
                amounts = event.metadata_json.get("goal_contributions")
                if amounts is None:
                    previous = next((p for p in plans if p.id == event.entity_id), None)
                    amounts = previous.goal_contributions_json if previous else {}
                capital += Decimal((amounts or {}).get(gid, 0)) * growth ** max(0, facts.period-period-1)
            regular = projection.monthly_vnd
            current = contributions.get(gid, 0) if months else 0
            baseline = future_value(capital, regular, projection.annual_rate, months)
            value = baseline + Decimal(current-regular) * growth ** max(0, months-1) if months else capital
            shortfall = max(0, int((Decimal(goal["target_amount_vnd"])-value).to_integral_value(rounding=ROUND_CEILING)))
            required = monthly_payment(goal["target_amount_vnd"], capital*growth+current,
                projection.annual_rate, months-1, policy.cashflow.rounding_unit_vnd) if months > 1 else None
            outcomes.append(InstallmentGoalImpact(
                goal_id=gid, title=goal["title"], status="SHORTFALL" if shortfall else "ON_TRACK",
                deadline=deadline, remaining_installments=months,
                expected_before_vnd=max(0, int(baseline.to_integral_value(rounding=ROUND_FLOOR))),
                expected_after_vnd=max(0, int(value.to_integral_value(rounding=ROUND_FLOOR))),
                target_vnd=goal["target_amount_vnd"], shortfall_vnd=shortfall,
                regular_monthly_vnd=regular,
                catch_up_monthly_vnd=max(regular, required) if shortfall and required is not None else None,
                extra_monthly_vnd=max(0, required-regular) if shortfall and required is not None else 0,
            ))
    return outcomes


def impact_explanation(proposal):
    from app.services.grounding_validator import format_vnd
    if not proposal.long_term_impacts:
        return "Bản đang lưu thiếu dự phóng từng mục tiêu. Cần tính lại trước khi đánh giá khả năng về đích và mức góp bù."
    lines = []
    for impact in proposal.long_term_impacts:
        if impact.status == "RECALCULATION_REQUIRED":
            lines.append(f"«{impact.title}»: bản cũ thiếu dữ liệu dự phóng, cần tính lại để đánh giá thời hạn.")
            continue
        text = (f"«{impact.title}»: dự kiến đến hạn {format_vnd(impact.expected_after_vnd)}, "
                f"mục tiêu {format_vnd(impact.target_vnd)}")
        loss = max(0, impact.expected_before_vnd-impact.expected_after_vnd)
        if loss:
            text += f", giảm {format_vnd(loss)} so với tiếp tục góp mức cũ"
        if impact.shortfall_vnd:
            text += f", thiếu {format_vnd(impact.shortfall_vnd)}."
            if impact.catch_up_monthly_vnd is not None:
                text += (f" Từ kỳ sau cần góp {format_vnd(impact.catch_up_monthly_vnd)}/tháng "
                         f"(thêm {format_vnd(impact.extra_monthly_vnd)}/tháng) "
                         f"trong {impact.remaining_installments-1} kỳ còn lại.")
            else:
                text += " Đã đến kỳ cuối, cần bổ sung khoản thiếu trước hạn hoặc chọn thời hạn mới."
        else:
            text += ", vẫn dự kiến đủ tiền theo lợi suất giả định, chưa cần góp bù."
        lines.append(text)
    if proposal.catch_up_fits_budget is False and any(i.catch_up_monthly_vnd for i in proposal.long_term_impacts):
        lines.append("Mức góp bù vượt khoản dư dài hạn hoặc trần ngân sách đã chọn. Cần tăng ngân sách, giảm mục tiêu hoặc kéo dài thời hạn.")
    if lines:
        lines.append("Các số trên là mô phỏng theo phân bổ và lợi suất của bản đang lưu. Mức góp bù cần được xem và xác nhận trước khi áp dụng.")
    if lines:
        lines.insert(0, "Dự phóng dùng mức góp kỳ này theo phiếu đang xét và mức góp cơ sở từ kỳ sau, cùng các khoản đã góp trong sổ.")
    return "\n".join(lines)
