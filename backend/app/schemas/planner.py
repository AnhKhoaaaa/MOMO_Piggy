from typing import Literal
from pydantic import BaseModel, Field


class CashflowAnalyzeRequest(BaseModel):
    persona_id: str = "minh_anh"
    consent_granted: bool = True
    override_transactions: list[dict] = Field(default_factory=list)


class CashflowLeak(BaseModel):
    category: str
    monthly_avg_vnd: int
    ratio: float
    suggested_cut_vnd: int


class EmergencyFundStatus(BaseModel):
    target_vnd: int
    current_vnd: int
    is_sufficient: bool


class CashflowAnalyzeResponse(BaseModel):
    session_id: str
    income_stable_vnd: int
    expense_fixed_vnd: int
    expense_var_avg_vnd: int
    safe_surplus_vnd: int
    volatility_flag: bool
    emergency_fund: EmergencyFundStatus
    leaks: list[CashflowLeak] = Field(default_factory=list)
    uncategorized_review_items: list[dict] = Field(default_factory=list)


class ExtractedGoal(BaseModel):
    title: str
    target_amount_vnd: int | None = None
    horizon_months: int | None = None
    priority: Literal["HIGH", "MEDIUM", "LOW"] = "MEDIUM"
    goal_type: Literal["EMERGENCY", "PURCHASE", "TRAVEL", "HOUSE", "RETIREMENT", "GENERAL"] = "GENERAL"
    is_estimated_by_ai: bool = False


class GoalExtractionResult(BaseModel):
    intent: Literal["CREATE_PLAN", "ADJUST_PLAN", "ASK_PRODUCT_QA", "OUT_OF_SCOPE_STOCK_PICK"]
    goals: list[ExtractedGoal] = Field(default_factory=list)
    risk_hint: int | None = None
    existing_savings_vnd: int = 0
    shock_expense_vnd: int = 0
    missing_clarification: str | None = None
    quick_options: list[str] = Field(default_factory=list)


class PlanGenerateRequest(BaseModel):
    raw_text: str
    risk_level: int = Field(default=2, ge=1, le=5)
    skip_emergency_fund: bool = False
    monthly_budget_override_vnd: int | None = None


class PlanGenerateResponse(BaseModel):
    plan_id: str
    status: Literal["READY", "NEEDS_CLARIFICATION", "OUT_OF_SCOPE_REJECTED"]
    clarification_question: str | None = None
    quick_options: list[str] = Field(default_factory=list)
    effective_risk_level: int = 2
    risk_cap_reason: str | None = None
    total_monthly_required_vnd: int = 0
    safe_surplus_vnd: int = 0
    feasibility: dict = Field(default_factory=dict)
    allocations_by_product: list[dict] = Field(default_factory=list)
    projection_series: list[dict] = Field(default_factory=list)
    ai_explanation: str = ""


class SimulateEventRequest(BaseModel):
    event_type: Literal["MARKET_DROP_20", "NEAR_MATURITY_6M"]


class PlanExecuteRequest(BaseModel):
    confirm: bool = True


class SimulateTransactionRequest(BaseModel):
    direction: Literal["OUTFLOW", "INFLOW"]
    amount_vnd: int = Field(gt=0)
    memo: str = ""
    account_type: str = "EWALLET"
