"""Additional structured-input routes for independent Core testing, outside frozen v1."""

from pydantic import Field

from app.schemas.planner import (
    Identifier,
    PlannerModel,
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
