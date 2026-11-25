from datetime import date
from typing import Annotated, Literal, Self

from pydantic import BaseModel, Field, StrictBool, field_validator, model_validator


ProductId = Literal[
    "TUI_THAN_TAI",
    "TIET_KIEM_NGAN",
    "TIET_KIEM_6M",
    "QUY_TRAI_PHIEU",
    "QUY_CAN_BANG",
    "QUY_CO_PHIEU",
]
CashflowCategory = Literal[
    "INCOME_STABLE",
    "INCOME_ONEOFF",
    "EXPENSE_FIXED",
    "EXPENSE_DINING",
    "EXPENSE_SHOPPING",
    "EXPENSE_ONEOFF",
    "INTERNAL_TRANSFER",
    "UNCATEGORIZED",
]
NonNegativeVnd = Annotated[int, Field(ge=0)]
PositiveVnd = Annotated[int, Field(gt=0)]
PositiveMonths = Annotated[int, Field(gt=0)]
RiskLevel = Annotated[int, Field(ge=1, le=5)]
Ratio = Annotated[float, Field(ge=0, le=1)]
AnnualReturn = Annotated[float, Field(ge=-1, le=1)]
Drawdown = Annotated[float, Field(ge=-1, le=0)]
RefusalReason = Literal["STOCK_PICK", "GUARANTEED_RETURN"]
PlanStatus = Literal["DRAFT", "EXECUTED"]


class ManualCashflow(BaseModel):
    income_stable_vnd: NonNegativeVnd
    expense_fixed_vnd: NonNegativeVnd
    expense_var_avg_vnd: NonNegativeVnd


class TransactionCategoryOverride(BaseModel):
    tx_id: str
    category: CashflowCategory


class CashflowAnalyzeRequest(BaseModel):
    persona_id: str = "minh_anh"
    consent_granted: StrictBool
    manual_cashflow: ManualCashflow | None = None
    override_transactions: list[TransactionCategoryOverride] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_cashflow_source(self) -> Self:
        if self.consent_granted and self.manual_cashflow is not None:
            raise ValueError("manual_cashflow is only used when consent_granted is false")
        if not self.consent_granted and self.manual_cashflow is None:
            raise ValueError("manual_cashflow is required when consent_granted is false")
        if not self.consent_granted and self.override_transactions:
            raise ValueError("override_transactions requires Sandbox consent")
        return self


class CashflowLeak(BaseModel):
    category: CashflowCategory
    monthly_avg_vnd: NonNegativeVnd
    ratio: Annotated[float, Field(ge=0, allow_inf_nan=False)] | None
    suggested_cut_vnd: NonNegativeVnd


class EmergencyFundStatus(BaseModel):
    target_vnd: NonNegativeVnd
    current_vnd: NonNegativeVnd
    is_sufficient: bool


class UncategorizedReviewItem(BaseModel):
    tx_id: str
    amount_vnd: PositiveVnd
    date: date
    memo: str
    suggested_options: list[CashflowCategory]


class CashflowAnalyzeResponse(ManualCashflow):
    session_id: str
    source: Literal["SANDBOX", "MANUAL"]
    safe_surplus_vnd: NonNegativeVnd
    volatility_flag: bool
    emergency_fund: EmergencyFundStatus
    leaks: list[CashflowLeak] = Field(default_factory=list)
    uncategorized_review_items: list[UncategorizedReviewItem] = Field(default_factory=list)


class ExtractedGoal(BaseModel):
    title: str
    target_amount_vnd: PositiveVnd | None = None
    horizon_months: PositiveMonths | None = None
    priority: Literal["HIGH", "MEDIUM", "LOW"] = "MEDIUM"
    goal_type: Literal["EMERGENCY", "PURCHASE", "TRAVEL", "HOUSE", "RETIREMENT", "GENERAL"] = "GENERAL"
    is_estimated_by_ai: bool = False


class GoalExtractionResult(BaseModel):
    intent: Literal[
        "CREATE_PLAN",
        "ADJUST_PLAN",
        "ASK_PRODUCT_QA",
        "OUT_OF_SCOPE_STOCK_PICK",
        "OUT_OF_SCOPE_GUARANTEED_RETURN",
    ]
    goals: list[ExtractedGoal] = Field(default_factory=list)
    risk_hint: RiskLevel | None = None
    existing_savings_vnd: NonNegativeVnd = 0
    shock_expense_vnd: NonNegativeVnd = Field(
        default=0,
        description="Expense described in chat that has not been recorded in the Sandbox ledger.",
    )
    missing_clarification: str | None = None
    quick_options: list[str] = Field(default_factory=list)


class SolverGoal(ExtractedGoal):
    goal_id: str
    target_amount_vnd: PositiveVnd
    horizon_months: PositiveMonths
    initial_saved_vnd: NonNegativeVnd = 0


class PlanGenerateRequest(BaseModel):
    raw_text: str
    risk_level: RiskLevel = 2
    skip_emergency_fund: bool = False
    monthly_budget_override_vnd: NonNegativeVnd | None = None


class ExtendHorizonOption(BaseModel):
    type: Literal["EXTEND_HORIZON"]
    label: str
    goal_id: str
    new_horizon_months: PositiveMonths
    monthly_vnd: NonNegativeVnd


class ReduceTargetOption(BaseModel):
    type: Literal["REDUCE_TARGET"]
    label: str
    goal_id: str
    new_target_vnd: NonNegativeVnd
    monthly_vnd: NonNegativeVnd


class LeakCut(BaseModel):
    category: CashflowCategory
    amount_vnd: PositiveVnd


class CutLeaksOption(BaseModel):
    type: Literal["CUT_LEAKS"]
    label: str
    available: bool
    cut_vnd: NonNegativeVnd
    monthly_vnd: NonNegativeVnd
    cuts: list[LeakCut] = Field(default_factory=list)


TradeoffOption = Annotated[
    ExtendHorizonOption | ReduceTargetOption | CutLeaksOption, Field(discriminator="type")
]


class FeasibilityResult(BaseModel):
    status: Literal["FEASIBLE", "OVER_BUDGET", "NO_SURPLUS"]
    gap_vnd: NonNegativeVnd
    options: list[TradeoffOption] = Field(default_factory=list)


class ProductAllocation(BaseModel):
    product_id: ProductId
    name: str
    monthly_vnd: PositiveVnd
    ratio: Ratio
    annual_return: AnnualReturn
    max_drawdown_12m: Drawdown
    liquidity_days: int = Field(ge=0)


class ProjectionPoint(BaseModel):
    month: int = Field(ge=0)
    principal_vnd: NonNegativeVnd
    expected_vnd: NonNegativeVnd
    pessimistic_vnd: NonNegativeVnd


class GoalProjection(BaseModel):
    goal_id: str
    expected_completion_month: int | None = Field(ge=0)


class SimulationResult(BaseModel):
    policy_version: str
    effective_risk_level: RiskLevel
    risk_cap_reason: str | None = None
    total_monthly_required_vnd: NonNegativeVnd
    safe_surplus_vnd: NonNegativeVnd
    feasibility: FeasibilityResult
    allocations_by_product: list[ProductAllocation]
    projection_series: list[ProjectionPoint]
    goal_results: list[GoalProjection] = Field(default_factory=list)


class DraftTransfer(BaseModel):
    product_id: ProductId
    amount_vnd: PositiveVnd


class ExecutionDraft(BaseModel):
    draft_id: str
    plan_id: str
    plan_version: int = Field(gt=0)
    transfers: list[DraftTransfer] = Field(min_length=1)
    total_vnd: PositiveVnd
    requires_user_confirm: Literal[True] = True

    @model_validator(mode="after")
    def validate_total(self) -> Self:
        if self.total_vnd != sum(transfer.amount_vnd for transfer in self.transfers):
            raise ValueError("total_vnd must equal the sum of transfers")
        return self


class PlanReadyResponse(SimulationResult):
    status: Literal["READY"]
    plan_id: str
    execution_draft: ExecutionDraft | None = None
    ai_explanation: str = ""


class PlanClarificationResponse(BaseModel):
    status: Literal["NEEDS_CLARIFICATION"]
    clarification_question: str = Field(min_length=1)
    quick_options: list[str] = Field(default_factory=list)


class PlanRefusedResponse(BaseModel):
    status: Literal["OUT_OF_SCOPE_REJECTED"]
    refusal_reason: RefusalReason
    ai_explanation: str


class ProductCitation(BaseModel):
    product_id: ProductId
    title: str
    source_url: str
    effective_date: date


class ProductAnswerResponse(BaseModel):
    status: Literal["PRODUCT_ANSWER"]
    ai_explanation: str
    citations: list[ProductCitation]


PlanGenerateResponse = Annotated[
    PlanReadyResponse | PlanClarificationResponse | PlanRefusedResponse | ProductAnswerResponse,
    Field(discriminator="status"),
]


class PlanMemoryContext(BaseModel):
    plan_id: str
    version: int = Field(gt=0)
    is_active: bool
    parent_plan_id: str | None
    change_reason: str | None
    v1_original_summary: str
    active_goals: list[SolverGoal]


class MemoryMessage(BaseModel):
    role: Literal["USER", "ASSISTANT"]
    content: str


class ChatMemoryContext(BaseModel):
    messages: list[MemoryMessage] = Field(default_factory=list, max_length=10)
    conversation_summary: str | None = None


class DriftSnapshot(BaseModel):
    baseline_plan_id: str
    elapsed_month: int = Field(ge=0)
    actual_sandbox_balance_vnd: NonNegativeVnd
    expected_balance_vnd: NonNegativeVnd
    progress_gap_vnd: int


class UserMemoryFact(BaseModel):
    fact_id: str
    fact_type: Literal["PSYCHOLOGY", "PRIORITY", "LIFE_EVENT"]
    content: str
    status: Literal["ACTIVE", "SUPERSEDED"]


EventType = Literal["MARKET_DROP_20", "NEAR_MATURITY_6M"]


class SimulateEventRequest(BaseModel):
    event_type: EventType


class RebalanceMove(BaseModel):
    from_product_id: ProductId
    to_product_id: ProductId
    amount_vnd: PositiveVnd


class SimulateEventResponse(BaseModel):
    event_type: EventType
    impact_vnd: int
    emergency_fund_intact: bool
    recommended_action: Literal["REBALANCE_TO_SAFE", "HOLD_AND_DCA"]
    rebalance_moves: list[RebalanceMove] = Field(default_factory=list)
    explanation: str


class PlanExecuteRequest(BaseModel):
    draft_id: str = Field(min_length=1)
    confirm: Literal[True]

    @field_validator("confirm", mode="before")
    @classmethod
    def require_explicit_confirmation(cls, value: object) -> object:
        if value is not True:
            raise ValueError("confirm must be the JSON boolean true")
        return value


class ProductBucketBalance(BaseModel):
    product_id: ProductId
    balance_vnd: NonNegativeVnd


class ExecutedTransfer(DraftTransfer):
    transaction_id: str


class PlanExecuteResponse(BaseModel):
    status: Literal["EXECUTED"]
    debited_wallet_vnd: PositiveVnd
    new_wallet_balance_vnd: NonNegativeVnd
    transactions: list[ExecutedTransfer]
    updated_buckets: list[ProductBucketBalance]


class SimulateTransactionRequest(BaseModel):
    direction: Literal["OUTFLOW", "INFLOW"]
    amount_vnd: PositiveVnd
    memo: str = ""
    account_type: Literal["EWALLET", "SIMULATED_BANK", "SIMULATED_CARD"] = "EWALLET"


class AgentAlert(BaseModel):
    message: str
    suggested_tradeoffs: list[TradeoffOption] = Field(default_factory=list)


class SimulatedTxResult(BaseModel):
    transaction_id: str
    new_wallet_balance_vnd: NonNegativeVnd
    updated_cashflow: CashflowAnalyzeResponse
    agent_alert: AgentAlert | None = None


class ActivePlanState(BaseModel):
    plan_id: str
    version: int = Field(gt=0)
    status: PlanStatus
    simulation: SimulationResult
    progress_ratio: Ratio | None = None


class PlannerStateResponse(BaseModel):
    session_id: str
    wallet_balance_vnd: NonNegativeVnd
    buckets: list[ProductBucketBalance]
    active_plan: ActivePlanState | None
