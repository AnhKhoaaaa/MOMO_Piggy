"""Resolve planning preferences by provenance before Core applies suitability caps."""
from dataclasses import dataclass
from typing import Literal

from pydantic import TypeAdapter, ValidationError

from app.models import FinancialPlan
from app.schemas.planner import GoalExtractionResult, PlanGenerateRequest, RiskLevel, Vnd
from app.services.errors import DomainValidationError
from app.services.policy_loader import PlannerPolicy
from app.services.recurring_contribution import monthly_contribution_vnd


class StoredPlanningOptionsUnavailable(DomainValidationError):
    """An adjustment cannot silently replace missing saved preferences with defaults."""


@dataclass(frozen=True)
class ResolvedPlanningOptions:
    risk_level: int
    monthly_budget_override_vnd: int | None
    risk_source: Literal["request", "user_text", "stored_plan", "preview_task", "default"]
    budget_source: Literal["request", "recurring_contribution", "stored_plan", "preview_task", "default"]


def resolve_planning_options(
    request: PlanGenerateRequest,
    extraction: GoalExtractionResult,
    stored_plan: FinancialPlan | None,
    *,
    policy: PlannerPolicy | None = None,
    preview_options: tuple[int, int | None] | None = None,
) -> ResolvedPlanningOptions:
    """Resolve explicit scenario changes over saved ADJUST inputs, never effective risk.

    ``risk_level_explicit`` is input provenance only. It grants no permission to
    save, execute, or bypass a suitability cap. ``risk_hint`` is contractually an
    explicit user choice from goal extraction, not an inferred risk assessment.
    Callers own session scoping, cap application, and preview/save authorization.
    """
    adjusting = extraction.intent == "ADJUST_PLAN"
    if request.risk_level_explicit:
        risk, risk_source = request.risk_level, "request"
    elif extraction.risk_hint is not None:
        risk, risk_source = extraction.risk_hint, "user_text"
    elif adjusting:
        try:
            risk = TypeAdapter(RiskLevel).validate_python(preview_options[0] if preview_options else stored_plan.risk_level_input if stored_plan else None)
        except ValidationError:
            raise StoredPlanningOptionsUnavailable("Chưa có mức rủi ro yêu cầu của bản lưu; cần chọn rõ trước khi tính lại.") from None
        risk_source = "preview_task" if preview_options else "stored_plan"
    else:
        risk, risk_source = request.risk_level, "default"

    if request.monthly_budget_override_vnd is not None:
        budget, budget_source = request.monthly_budget_override_vnd, "request"
    elif (extraction.recurring_contribution_status == "AMBIGUOUS"
          or (extraction.recurring_contribution_status == "STATED" and extraction.recurring_contribution is None)):
        raise StoredPlanningOptionsUnavailable("Mức góp mới còn thiếu hoặc chưa chốt; cần làm rõ trước khi dùng ngân sách để tính lại.")
    elif extraction.recurring_contribution is not None:
        budget = monthly_contribution_vnd(extraction.recurring_contribution, policy)
        budget_source = "recurring_contribution"
    elif adjusting:
        saved = stored_plan.simulation_json if stored_plan else None
        try:
            budget = (TypeAdapter(Vnd | None).validate_python(preview_options[1]) if preview_options
                      else TypeAdapter(Vnd).validate_python(saved.get("budget_vnd") if isinstance(saved, dict) else None))
        except ValidationError:
            raise StoredPlanningOptionsUnavailable("Chưa có ngân sách của bản lưu; cần xác nhận mức góp trước khi tính lại.") from None
        budget_source = "preview_task" if preview_options else "stored_plan"
    else:
        budget, budget_source = None, "default"
    return ResolvedPlanningOptions(risk, budget, risk_source, budget_source)
