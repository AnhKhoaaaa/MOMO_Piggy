"""A deadline edit retains saved preferences unless the user changes them."""
import pytest
from pydantic import ValidationError

from app.models import FinancialPlan
from app.schemas.planner import GoalExtractionResult, PlanGenerateRequest, RecurringContribution
from app.services.planning_options import StoredPlanningOptionsUnavailable, resolve_planning_options


def saved_plan(budget=7_200_000):
    return FinancialPlan(risk_level_input=4, effective_risk_level=3,
        simulation_json={"budget_vnd":budget,"planned_monthly_vnd":5_000_000})


def adjustment(**values):
    return GoalExtractionResult(intent="ADJUST_PLAN",**values)


def test_deadline_only_adjustment_preserves_requested_risk_and_budget_not_effective_or_planned():
    request = PlanGenerateRequest(raw_text="Chỉ kéo dài thời hạn xe thêm 12 tháng",risk_level=2)
    options = resolve_planning_options(request,adjustment(),saved_plan())
    assert options.risk_level == 4
    assert options.monthly_budget_override_vnd == 7_200_000
    assert options.risk_source == options.budget_source == "stored_plan"


@pytest.mark.parametrize("ui_explicit,hint,expected,source", [
    (False,None,4,"stored_plan"), (False,3,3,"user_text"),
    (True,None,2,"request"), (True,5,2,"request"),
])
def test_risk_precedence_uses_provenance_not_a_default_request_value(ui_explicit,hint,expected,source):
    request = PlanGenerateRequest(raw_text="Xem phương án",risk_level=2,risk_level_explicit=ui_explicit)
    options = resolve_planning_options(request,adjustment(risk_hint=hint),saved_plan())
    assert options.risk_level == expected and options.risk_source == source


def test_option_resolution_does_not_apply_cap_or_grant_permission():
    request = PlanGenerateRequest(raw_text="Tôi chọn mức năm",risk_level=5,risk_level_explicit=True,preview=True)
    options = resolve_planning_options(request,adjustment(),saved_plan())
    assert options.risk_level == 5  # Core/caller must still apply the suitability cap.
    assert request.preview is True


@pytest.mark.parametrize("explicit_budget",[0,1_700_000])
def test_typed_budget_override_wins_and_zero_is_not_missing(explicit_budget):
    request = PlanGenerateRequest(raw_text="Thử mức góp mới",monthly_budget_override_vnd=explicit_budget)
    slot = RecurringContribution(amount_vnd=500_000,period="WEEK",evidence_quote="góp 500k mỗi tuần")
    options = resolve_planning_options(request,adjustment(recurring_contribution=slot),saved_plan())
    assert options.monthly_budget_override_vnd == explicit_budget and options.budget_source == "request"


def test_new_validated_recurring_constraint_replaces_saved_budget_exactly():
    slot = RecurringContribution(amount_vnd=500_000,period="WEEK",evidence_quote="góp 500k mỗi tuần",source_text="góp 500k mỗi tuần")
    options = resolve_planning_options(PlanGenerateRequest(raw_text=slot.source_text),
        adjustment(recurring_contribution=slot,recurring_contribution_status="STATED"),saved_plan())
    assert options.monthly_budget_override_vnd == 2_100_000
    assert options.budget_source == "recurring_contribution" and options.risk_level == 4


def test_saved_zero_budget_is_preserved_without_full_surplus_default():
    options = resolve_planning_options(PlanGenerateRequest(raw_text="Dời ngày mua"),adjustment(),saved_plan(0))
    assert options.monthly_budget_override_vnd == 0


@pytest.mark.parametrize("status",["STATED","AMBIGUOUS"])
def test_unresolved_new_contribution_cannot_fall_back_to_saved_budget(status):
    with pytest.raises(StoredPlanningOptionsUnavailable):
        resolve_planning_options(PlanGenerateRequest(raw_text="Tôi muốn đổi mức góp"),
            adjustment(recurring_contribution_status=status),saved_plan())


@pytest.mark.parametrize("budget",[None,True,-1,"7200000"])
def test_missing_or_invalid_saved_budget_cannot_be_replaced_by_surplus(budget):
    with pytest.raises(StoredPlanningOptionsUnavailable):
        resolve_planning_options(PlanGenerateRequest(raw_text="Dời ngày mua"),adjustment(),saved_plan(budget))


def test_adjustment_without_saved_preferences_must_ask_instead_of_guess():
    with pytest.raises(StoredPlanningOptionsUnavailable):
        resolve_planning_options(PlanGenerateRequest(raw_text="Chỉnh bản đang lưu"),adjustment(),None)


def test_create_uses_default_when_no_explicit_risk_or_contribution_was_stated():
    options = resolve_planning_options(PlanGenerateRequest(raw_text="Lập mục tiêu mới"),
        GoalExtractionResult(intent="CREATE_PLAN"),None)
    assert options.risk_level == 2 and options.monthly_budget_override_vnd is None
    assert options.risk_source == options.budget_source == "default"


@pytest.mark.parametrize("value",[1,"true",None])
def test_explicit_risk_provenance_requires_a_real_boolean(value):
    with pytest.raises(ValidationError):
        PlanGenerateRequest(raw_text="Xem kế hoạch",risk_level_explicit=value)
