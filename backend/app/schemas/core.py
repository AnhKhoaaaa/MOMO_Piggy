"""Additional structured-input routes for independent Core testing, outside frozen v1."""

from pydantic import Field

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
