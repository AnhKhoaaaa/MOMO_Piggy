"""Recurring contribution remains a constraint across goal clarification."""
from unittest.mock import AsyncMock

import pytest

from app.schemas.planner import GoalExtractionResult, PendingClarification, PlanGenerateRequest, RecurringContribution
from app.services.goal_nlp_service import ContextualGoalExtraction, GoalNLPService
from app.services.recurring_contribution import bind_contribution_evidence, monthly_contribution_vnd


@pytest.mark.parametrize("amount,period,expected", [
    (500_000, "WEEK", 2_100_000), (2_000_000, "MONTH", 2_000_000),
    (24_000_000, "YEAR", 2_000_000), (100_000, "DAY", 3_000_000),
    (0, "MONTH", 0), (10_000, "WEEK", 0),
])
def test_average_period_conversion_preserves_budget_ceiling(amount, period, expected):
    slot = RecurringContribution(amount_vnd=amount, period=period, evidence_quote="test")
    assert monthly_contribution_vnd(slot) == expected


@pytest.mark.asyncio
async def test_weekly_contribution_survives_target_and_horizon_clarifications():
    raw = "Mỗi tuần mình để dành 500k để đi du lịch."
    slot = RecurringContribution(amount_vnd=500_000, period="WEEK", evidence_quote="Mỗi tuần mình để dành 500k")
    gateway = AsyncMock()
    gateway.generate_structured.side_effect = [
        GoalExtractionResult(intent="CREATE_PLAN", recurring_contribution=slot,
                             goals=[{"title": "Du lịch"}]),
        GoalExtractionResult(intent="ADJUST_PLAN", goals=[{"title": "Du lịch", "target_amount_vnd": 20_000_000}]),
    ]
    service = GoalNLPService(gateway)
    first = await service.analyze(PlanGenerateRequest(raw_text=raw))
    assert isinstance(first, PendingClarification)
    assert first.extraction.recurring_contribution.source_text == raw
    second = await service.analyze(PlanGenerateRequest(raw_text="20 triệu", clarification_id=first.clarification_id),
                                   context={"pending_clarification": first.model_dump(mode="json")})
    assert isinstance(second, PendingClarification)
    assert second.extraction.intent == "CREATE_PLAN"
    assert second.extraction.recurring_contribution == first.extraction.recurring_contribution
    third = await service.analyze(PlanGenerateRequest(raw_text="6 tháng", clarification_id=second.clarification_id),
                                  context={"pending_clarification": second.model_dump(mode="json")})
    assert isinstance(third, GoalExtractionResult)
    assert third.goals[0].target_amount_vnd == 20_000_000
    assert third.goals[0].horizon_months == 6
    assert monthly_contribution_vnd(third.recurring_contribution) == 2_100_000
    assert gateway.generate_structured.await_count == 2


@pytest.mark.asyncio
async def test_create_draft_stage_keeps_recurring_source_when_model_calls_slot_answers_adjustments():
    """Regression from opened independent holdout 13; no expectation is relaxed."""
    raw = "Tôi muốn dành tiền mua máy ảnh, mỗi tháng góp 850 nghìn."
    contribution = RecurringContribution(amount_vnd=850_000, period="MONTH", evidence_quote="mỗi tháng góp 850 nghìn")
    copied = contribution.model_copy(update={"source_text": raw})
    gateway = AsyncMock()
    gateway.generate_structured.side_effect = [
        GoalExtractionResult(intent="CREATE_PLAN", recurring_contribution=contribution,
            recurring_contribution_status="STATED", goals=[{"title":"Mua máy ảnh"}]),
        GoalExtractionResult(intent="ADJUST_PLAN", recurring_contribution=copied,
            recurring_contribution_status="STATED", goals=[{"title":"Mua máy ảnh","target_amount_vnd":18_000_000}]),
        GoalExtractionResult(intent="ADJUST_PLAN", recurring_contribution_status="STATED",
            goals=[{"title":"Mua máy ảnh","target_amount_vnd":18_000_000,"horizon_months":20}]),
    ]
    service = GoalNLPService(gateway, rule_extraction=False)
    first = await service.analyze(PlanGenerateRequest(raw_text=raw))
    second = await service.analyze(
        PlanGenerateRequest(raw_text="Tổng giá chiếc máy là 18 triệu.", clarification_id=first.clarification_id),
        context={"pending_clarification":first.model_dump(mode="json"),"active_goals":[]})
    assert isinstance(second, PendingClarification)
    assert second.extraction.intent == "CREATE_PLAN"
    assert second.extraction.recurring_contribution.source_text == raw
    assert second.extraction.recurring_contribution.evidence_quote == contribution.evidence_quote
    assert "sau bao nhiêu tháng" in second.clarification_question
    result = await service.analyze(
        PlanGenerateRequest(raw_text="Tôi cần đủ tiền sau 20 tháng.", clarification_id=second.clarification_id),
        context={"pending_clarification":second.model_dump(mode="json"),"active_goals":[]})
    assert isinstance(result, GoalExtractionResult)
    assert result.intent == "CREATE_PLAN"
    assert result.goals[0].target_amount_vnd == 18_000_000 and result.goals[0].horizon_months == 20
    assert result.recurring_contribution.source_text == raw
    assert monthly_contribution_vnd(result.recurring_contribution) == 800_000
    assert gateway.generate_structured.await_count == 3


@pytest.mark.asyncio
@pytest.mark.parametrize("request_id,active_goals", [
    ("other-question", []),
    ("draft-question", [{"goal_id":"saved","title":"Mua xe","target_amount_vnd":45_000_000}]),
])
async def test_creation_stage_binding_requires_matching_pending_and_no_saved_goal(request_id,active_goals):
    gateway = AsyncMock()
    gateway.generate_structured.return_value = GoalExtractionResult(intent="ADJUST_PLAN", goals=[])
    pending = PendingClarification(status="NEEDS_CLARIFICATION", clarification_id="draft-question",
        clarification_question="Bạn cần tiền khi nào?",original_request=PlanGenerateRequest(raw_text="Tạo mục tiêu mới"),
        extraction=GoalExtractionResult(intent="CREATE_PLAN", goals=[]))
    result = await GoalNLPService(gateway, rule_extraction=False).analyze(
        PlanGenerateRequest(raw_text="18 tháng",clarification_id=request_id),
        context={"pending_clarification":pending.model_dump(mode="json"),"active_goals":active_goals})
    assert isinstance(result, GoalExtractionResult)
    assert result.intent == "ADJUST_PLAN"


@pytest.mark.asyncio
async def test_invalid_amount_or_period_cannot_silently_use_surplus():
    raw = "Muốn góp 500k mỗi tuần để du lịch 20 triệu sau 6 tháng."
    gateway = AsyncMock()
    gateway.generate_structured.return_value = GoalExtractionResult(intent="CREATE_PLAN",
        recurring_contribution=RecurringContribution(amount_vnd=20_000_000, period="MONTH", evidence_quote=raw),
        goals=[{"title": "Du lịch", "target_amount_vnd": 20_000_000, "horizon_months": 6}])
    response = await GoalNLPService(gateway, rule_extraction=False).analyze(PlanGenerateRequest(raw_text=raw))
    assert isinstance(response, PendingClarification)
    assert response.extraction.recurring_contribution is None
    assert "chưa dùng khoản dư" in response.clarification_question


def test_inherited_provenance_is_not_rewritten_by_later_target_answer():
    raw = "góp 500k mỗi tuần"
    original = bind_contribution_evidence(RecurringContribution(amount_vnd=500_000, period="WEEK", evidence_quote=raw), raw)
    copied = original.model_copy(update={"source_text": "model invented source", "evidence_quote": "20 triệu"})
    assert bind_contribution_evidence(copied, "20 triệu", original) == original
    with pytest.raises(ValueError):
        bind_contribution_evidence(original.model_copy(update={"amount_vnd": 1_000_000}), "20 triệu", original)


@pytest.mark.asyncio
async def test_missing_contribution_slot_is_repaired_once_then_blocks_default_budget():
    gateway = AsyncMock()
    gateway.generate_structured.return_value = GoalExtractionResult(intent="CREATE_PLAN",
        recurring_contribution_status="STATED",
        goals=[{"title":"Du lịch","target_amount_vnd":20_000_000,"horizon_months":6}])
    result = await GoalNLPService(gateway, rule_extraction=False).analyze(
        PlanGenerateRequest(raw_text="Du lịch 20 triệu sau 6 tháng, góp 500k mỗi tuần"))
    assert isinstance(result, PendingClarification)
    assert result.extraction.recurring_contribution_status == "STATED"
    assert result.extraction.recurring_contribution is None
    assert gateway.generate_structured.await_count == 2
    # A later target answer cannot erase the unresolved user contribution.
    reply = await GoalNLPService(gateway, rule_extraction=False).analyze(
        PlanGenerateRequest(raw_text="20 triệu", clarification_id=result.clarification_id),
        context={"pending_clarification":result.model_dump(mode="json")})
    assert isinstance(reply, PendingClarification)


@pytest.mark.asyncio
async def test_missing_slot_repair_keeps_goal_and_binds_original_quote():
    raw = "Du lịch 20 triệu sau 6 tháng, góp 500k mỗi tuần"
    initial = GoalExtractionResult(intent="CREATE_PLAN", recurring_contribution_status="STATED",
        goals=[{"title":"Du lịch","target_amount_vnd":20_000_000,"horizon_months":6}])
    repaired = initial.model_copy(update={"recurring_contribution": RecurringContribution(
        amount_vnd=500_000,period="WEEK",evidence_quote="góp 500k mỗi tuần")})
    gateway = AsyncMock()
    gateway.generate_structured.side_effect = [initial,repaired]
    result = await GoalNLPService(gateway, rule_extraction=False).analyze(PlanGenerateRequest(raw_text=raw))
    assert isinstance(result, GoalExtractionResult)
    assert result.recurring_contribution.source_text == raw
    assert result.goals == initial.goals
    assert monthly_contribution_vnd(result.recurring_contribution) == 2_100_000


@pytest.mark.asyncio
@pytest.mark.parametrize("text", [
    "Thu nhập 20 triệu mỗi tháng, muốn du lịch 30 triệu sau 12 tháng",
    "Chi phí 5 triệu mỗi tháng, muốn du lịch 30 triệu sau 12 tháng",
])
async def test_income_and_expense_recurrence_do_not_infer_contribution(text):
    gateway = AsyncMock()
    gateway.generate_structured.return_value = GoalExtractionResult(intent="CREATE_PLAN",
        recurring_contribution_status="NOT_STATED",
        goals=[{"title":"Du lịch","target_amount_vnd":30_000_000,"horizon_months":12}])
    result = await GoalNLPService(gateway, rule_extraction=False).analyze(PlanGenerateRequest(raw_text=text))
    assert isinstance(result, GoalExtractionResult)
    assert result.recurring_contribution is None
    gateway.generate_structured.assert_awaited_once()


@pytest.mark.asyncio
async def test_contextual_adjustment_pending_preserves_contribution_without_flattening_goal_ids():
    raw = "góp 2 triệu mỗi tháng"
    slot = bind_contribution_evidence(RecurringContribution(amount_vnd=2_000_000, period="MONTH", evidence_quote=raw), raw)
    extraction = ContextualGoalExtraction(intent="ADJUST_PLAN", recurring_contribution=slot,
        recurring_contribution_status="STATED", goals=[{"title":"Mua xe","goal_id":"car"}])
    pending = PendingClarification(status="NEEDS_CLARIFICATION", clarification_id="adjust-slot",
        clarification_question="Bạn muốn mục tiêu nào?", original_request=PlanGenerateRequest(raw_text=raw), extraction=extraction)
    pending = PendingClarification.model_validate_json(pending.model_dump_json())
    assert isinstance(pending.extraction, ContextualGoalExtraction)
    assert pending.extraction.goals[0].goal_id == "car"
    gateway = AsyncMock()
    gateway.generate_structured.return_value = ContextualGoalExtraction(intent="ADJUST_PLAN",
        goals=[{"title":"Mua xe","goal_id":"car","horizon_months":24,"changed_fields":["horizon_months"]}])
    result = await GoalNLPService(gateway, rule_extraction=False).analyze(
        PlanGenerateRequest(raw_text="Mua xe", clarification_id="adjust-slot"), context={
            "active_goals":[{"title":"Mua xe","goal_id":"car","target_amount_vnd":45_000_000}],
            "pending_clarification":pending.model_dump(mode="json")})
    assert isinstance(result, ContextualGoalExtraction)
    assert result.goals[0].goal_id == "car"
    assert result.recurring_contribution == slot


def test_contextual_goal_patch_roundtrip_preserves_fields_and_stable_identity():
    extraction = ContextualGoalExtraction(intent="ADJUST_PLAN", goals=[{
        "title":"Mua xe","goal_id":"car","horizon_months":24,"changed_fields":["horizon_months"]}])
    pending = PendingClarification(status="NEEDS_CLARIFICATION", clarification_id="patch",
        clarification_question="Bạn muốn dùng thời hạn này?", original_request=PlanGenerateRequest(raw_text="thay kỳ hạn"),
        extraction=extraction)
    restored = PendingClarification.model_validate_json(pending.model_dump_json())
    assert isinstance(restored.extraction, ContextualGoalExtraction)
    assert restored.extraction.goals[0].goal_id == "car"
    assert restored.extraction.goals[0].changed_fields == ["horizon_months"]


@pytest.mark.parametrize('text', ['10,4 triệu là ngân sách mỗi tháng', '10,4 triệu mỗi tháng'])
def test_explicit_budget_amount_and_period_do_not_require_reconfirmation(text):
    value=RecurringContribution(amount_vnd=10_400_000,period='MONTH',evidence_quote=text)
    assert bind_contribution_evidence(value,text).amount_vnd==10_400_000


@pytest.mark.asyncio
async def test_withdrawing_fixed_contribution_clears_pending_slot():
    from app.schemas.planner import ExtractedGoal
    raw='Mua xe 24 triệu trong 12 tháng. Không ấn định mức góp, hãy tính mức cần thiết.'
    gateway=AsyncMock()
    gateway.generate_structured.return_value=GoalExtractionResult(intent='CREATE_PLAN',
        goals=[ExtractedGoal(title='Mua xe',target_amount_vnd=24_000_000,horizon_months=12)],
        recurring_contribution_status='AMBIGUOUS')
    result=await GoalNLPService(gateway,rule_extraction=False).analyze(PlanGenerateRequest(raw_text=raw))
    assert isinstance(result,GoalExtractionResult)
    assert result.recurring_contribution_status=='NOT_STATED'
    assert result.recurring_contribution is None
