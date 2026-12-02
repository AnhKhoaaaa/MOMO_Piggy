"""Additional structured-input routes for independent Core testing, outside frozen v1."""

from typing import Annotated, Literal

from pydantic import Field, model_validator

from app.schemas.planner import (
    Identifier,
    PlanPreviewResponse,
    PlannerModel,
    PositiveVnd,
    ReadyPlanResponse,
    RiskLevel,
    SolverGoal,
    StrictBool,
    Vnd,
)


class CorePlanSolveRequest(PlannerModel):
    goals: list[SolverGoal] = Field(min_length=1, max_length=20)
    risk_level: RiskLevel = 2
    skip_emergency_fund: StrictBool = False
    monthly_budget_override_vnd: Vnd | None = None
    preview: StrictBool = False
    expected_active_plan_id: Identifier | None = None


class CombineDraftSource(PlannerModel):
    kind: Literal["draft"]
    goals: list[SolverGoal] = Field(min_length=1, max_length=20)
    planned_monthly_vnd: Vnd
    risk_level: RiskLevel
    skip_emergency_fund: StrictBool = False


class CombineTaskSource(PlannerModel):
    kind: Literal["task"]
    preview_id: Identifier


class CombinePlanRequest(PlannerModel):
    include_active_plan: StrictBool
    expected_active_plan_id: Identifier | None
    sources: list[Annotated[CombineDraftSource | CombineTaskSource, Field(discriminator="kind")]] = Field(min_length=1, max_length=2)
    review_token: Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")] | None = None

    @model_validator(mode="after")
    def validate_sources(self):
        if self.include_active_plan:
            if not self.expected_active_plan_id or len(self.sources) != 1:
                raise ValueError("Chọn một bản thử để thêm vào kế hoạch đang dùng.")
        elif len(self.sources) != 2:
            raise ValueError("Chọn hai bản thử để gộp.")
        return self


class CombineTaskOption(PlannerModel):
    preview_id: Identifier
    title: str


class CombinePlanResponse(PlannerModel):
    goals: list[SolverGoal]
    source_monthly_vnd: list[Vnd]
    requested_monthly_vnd: Vnd
    budget_shortfall_vnd: Vnd
    review_token: str
    plan: PlanPreviewResponse | ReadyPlanResponse


class AllocateEfSurplusRequest(PlannerModel):
    goals: list[SolverGoal] = Field(min_length=1, max_length=20)
    target_goal_id: Identifier
    amount_vnd: PositiveVnd | None = None
    already_allocated_ef_vnd: Vnd = 0
    risk_level: RiskLevel = 3
    skip_emergency_fund: StrictBool = False
    monthly_budget_override_vnd: Vnd | None = None
    preview: StrictBool = True
    expected_active_plan_id: Identifier | None = None


class AllocateEfSurplusResponse(PlannerModel):
    applied_amount_vnd: Vnd
    remaining_ef_surplus_vnd: Vnd
    target_goal_id: Identifier
    updated_goals: list[SolverGoal]
    plan: PlanPreviewResponse | ReadyPlanResponse
