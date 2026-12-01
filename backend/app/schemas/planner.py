from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from enum import StrEnum
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, PrivateAttr, SerializeAsAny, StrictBool, StrictInt, field_validator, model_validator


Vnd = Annotated[StrictInt, Field(ge=0)]
NonNegativeVnd = Vnd
PositiveVnd = Annotated[StrictInt, Field(gt=0)]
PositiveInt = Annotated[StrictInt, Field(gt=0)]
PositiveMonths = PositiveInt
MonthIndex = Annotated[StrictInt, Field(ge=0)]
RiskLevel = Annotated[StrictInt, Field(ge=1, le=5)]
Ratio = Annotated[float, Field(strict=True, ge=0, le=1)]
AnnualReturn = Annotated[float, Field(strict=True, ge=-1, le=1)]
Drawdown = Annotated[float, Field(strict=True, ge=-1, le=0)]
Identifier = Annotated[str, Field(min_length=1)]
Direction = Literal["OUTFLOW", "INFLOW"]
EventType = Literal["MARKET_DROP_20", "NEAR_MATURITY_6M"]
PlanStatus = Literal["DRAFT", "EXECUTED"]


class PlannerModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ProductId(StrEnum):
    TUI_THAN_TAI = "TUI_THAN_TAI"
    TIET_KIEM_NGAN = "TIET_KIEM_NGAN"
    TIET_KIEM_6M = "TIET_KIEM_6M"
    QUY_TRAI_PHIEU = "QUY_TRAI_PHIEU"
    QUY_CAN_BANG = "QUY_CAN_BANG"
    QUY_CO_PHIEU = "QUY_CO_PHIEU"


class CashflowCategory(StrEnum):
    INCOME_STABLE = "INCOME_STABLE"
    INCOME_ONEOFF = "INCOME_ONEOFF"
    EXPENSE_FIXED = "EXPENSE_FIXED"
    EXPENSE_DINING = "EXPENSE_DINING"
    EXPENSE_SHOPPING = "EXPENSE_SHOPPING"
    EXPENSE_OTHER = "EXPENSE_OTHER"
    INTERNAL_TRANSFER = "INTERNAL_TRANSFER"
    UNCATEGORIZED = "UNCATEGORIZED"


class ManualCashflowInput(PlannerModel):
    income_stable_vnd: Vnd
    expense_fixed_vnd: Vnd
    expense_var_avg_vnd: Vnd


class SimulateTransactionRequest(PlannerModel):
    direction: Direction
    amount_vnd: PositiveVnd
    memo: str = ""
    account_type: Literal["EWALLET", "SIMULATED_BANK", "SIMULATED_CARD"] = "EWALLET"
    protected_goal_ids: list[Identifier] | None = Field(default=None, max_length=2)
    one_off: StrictBool = False
    request_id: Identifier | None = None

    @model_validator(mode="after")
    def validate_one_off_expense(self) -> Self:
        if self.one_off and self.direction != "OUTFLOW":
            raise ValueError("Only an expense can be marked one-off")
        return self


class ExpenseTreatmentRequest(PlannerModel):
    one_off: StrictBool
    confirm: StrictBool
    protected_goal_ids: list[Identifier] | None = Field(default=None, max_length=2)


class ExpenseHistoryItem(PlannerModel):
    tx_id: Identifier
    date: date
    amount_vnd: PositiveVnd
    memo: str
    category: CashflowCategory
    one_off: bool


class CashflowTransactionOverride(SimulateTransactionRequest):
    date: date


class CashflowAnalyzeRequest(PlannerModel):
    persona_id: str = "minh_anh"
    consent_granted: StrictBool = False
    manual_cashflow: ManualCashflowInput | None = None
    override_transactions: list[CashflowTransactionOverride] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_cashflow_source(self) -> Self:
        if self.override_transactions and (not self.consent_granted or self.manual_cashflow is not None):
            raise ValueError("Transaction overrides require consent and the sandbox cashflow source")
        return self


class CashflowLeak(PlannerModel):
    category: CashflowCategory
    monthly_avg_vnd: Vnd
    ratio: Annotated[float, Field(strict=True, ge=0, allow_inf_nan=False)]
    suggested_cut_vnd: Vnd


class EmergencyFundStatus(PlannerModel):
    target_vnd: Vnd
    current_vnd: Vnd
    is_sufficient: bool


class UncategorizedReviewItem(PlannerModel):
    tx_id: Identifier
    amount_vnd: PositiveVnd
    date: date
    memo: str = ""
    suggested_options: list[CashflowCategory | Literal["ONE_OFF"]] = Field(default_factory=list)


@dataclass(frozen=True)
class CashflowBasis:
    """Internal inputs used to calculate safe surplus."""

    source: str
    variable_expenses_vnd: int
    additional_expenses_vnd: int
    rounding_unit_vnd: int
    history_months: int | None = None


class CashflowAnalyzeResponse(PlannerModel):
    _basis: CashflowBasis | None = PrivateAttr(default=None)
    session_id: Identifier
    income_stable_vnd: Vnd
    expense_fixed_vnd: Vnd
    expense_var_avg_vnd: Vnd
    safe_surplus_vnd: Vnd
    volatility_flag: bool
    emergency_fund: EmergencyFundStatus
    leaks: list[CashflowLeak] = Field(default_factory=list)
    uncategorized_review_items: list[UncategorizedReviewItem] = Field(default_factory=list)
    source_kind: Literal["MANUAL", "HISTORY"] = "MANUAL"
    one_off_expense_vnd: Vnd = 0
    regular_safe_surplus_vnd: Vnd | None = None
    expense_transactions: list[ExpenseHistoryItem] = Field(default_factory=list)


class ManualCashflowRequired(PlannerModel):
    status: Literal["MANUAL_CASHFLOW_REQUIRED"]
    session_id: Identifier


CashflowSetupResponse = CashflowAnalyzeResponse | ManualCashflowRequired


class ExtractedGoal(PlannerModel):
    title: str = Field(min_length=1)
    target_amount_vnd: PositiveVnd | None = None
    horizon_months: PositiveInt | None = None
    priority: Literal["HIGH", "MEDIUM", "LOW"] = "MEDIUM"
    goal_type: Literal["EMERGENCY", "PURCHASE", "TRAVEL", "HOUSE", "RETIREMENT", "GENERAL"] = "GENERAL"
    is_estimated_by_ai: bool = False
    existing_savings_vnd: Vnd = 0


class SolverGoal(ExtractedGoal):
    goal_id: Identifier
    target_amount_vnd: PositiveVnd
    horizon_months: PositiveInt


class RecurringContribution(PlannerModel):
    """User-selected contribution; never substitute the target or household income."""
    amount_vnd: Vnd
    period: Literal["DAY", "WEEK", "MONTH", "YEAR"]
    evidence_quote: str = Field(min_length=1, max_length=1000)
    source_text: str = ""  # Bound by the backend to the originating user turn.


class GoalInputEvidence(PlannerModel):
    goal_index: Annotated[StrictInt, Field(ge=0, lt=20)]
    target_quote: str | None = None
    target_kind: Literal["EXPLICIT", "INHERITED", "UNSPECIFIED"] = "UNSPECIFIED"
    horizon_kind: Literal["DURATION", "END_OF_CURRENT_YEAR", "END_OF_NEXT_YEAR", "EXPLICIT_DATE", "INHERITED", "UNSPECIFIED"]
    horizon_quote: str | None = None
    deadline_date: date | None = None


class GoalExtractionResult(PlannerModel):
    intent: Literal[
        "CREATE_PLAN",
        "ADJUST_PLAN",
        "ASK_PRODUCT_QA",
        "OUT_OF_SCOPE_STOCK_PICK",
        "OUT_OF_SCOPE_RETURN_GUARANTEE",
        "OUT_OF_SCOPE_UNRELATED",
    ]
    goals: list[ExtractedGoal] = Field(default_factory=list)
    goal_input_evidence: list[GoalInputEvidence] = Field(default_factory=list, max_length=20)
    input_reference_date: date | None = None
    risk_hint: RiskLevel | None = Field(default=None,
        description="Chỉ mức rủi ro 1..5 người dùng nói rõ muốn áp dụng; không suy luận từ tính cách, nghề nghiệp hay mục tiêu.")
    existing_savings_vnd: Vnd = 0  # Savings not yet assigned to a goal.
    shock_expense_vnd: Vnd = 0
    protected_goal_ids: list[str] = Field(default_factory=list, max_length=2)
    protection_quote: str | None = None
    recurring_contribution: RecurringContribution | None = None
    recurring_contribution_status: Literal["NOT_STATED", "STATED", "AMBIGUOUS"] = "NOT_STATED"
    missing_clarification: str | None = None
    quick_options: list[str] = Field(default_factory=list)


class ReferencedGoal(ExtractedGoal):
    goal_id: str | None = None
    changed_fields: list[Literal[
        "title", "target_amount_vnd", "horizon_months", "priority", "existing_savings_vnd",
    ]] = Field(default_factory=list)


class ContextualGoalExtraction(GoalExtractionResult):
    goals: list[ReferencedGoal] = Field(default_factory=list)


class ExtendHorizonOption(PlannerModel):
    type: Literal["EXTEND_HORIZON"]
    goal_id: Identifier
    new_horizon_months: PositiveInt
    monthly_vnd: Vnd


class ReduceTargetOption(PlannerModel):
    type: Literal["REDUCE_TARGET"]
    goal_id: Identifier
    new_target_vnd: PositiveVnd
    monthly_vnd: Vnd


class LeakCut(PlannerModel):
    category: CashflowCategory
    amount_vnd: PositiveVnd


class CutLeaksOption(PlannerModel):
    type: Literal["CUT_LEAKS"]
    cut_vnd: PositiveVnd
    monthly_vnd: Vnd
    cuts: list[LeakCut] = Field(min_length=1)


TradeoffOption = Annotated[
    ExtendHorizonOption | ReduceTargetOption | CutLeaksOption,
    Field(discriminator="type"),
]


class FeasibilityResult(PlannerModel):
    status: Literal["FEASIBLE", "OVER_BUDGET", "NO_SURPLUS"]
    gap_vnd: Vnd
    options: list[TradeoffOption] = Field(default_factory=list)


class ProductAllocation(PlannerModel):
    product_id: ProductId
    name: str
    monthly_vnd: PositiveVnd
    ratio: Ratio
    annual_return: AnnualReturn
    max_drawdown_12m: Drawdown
    liquidity_days: MonthIndex


class ProjectionPoint(PlannerModel):
    month: MonthIndex
    principal_vnd: Vnd
    expected_vnd: Vnd
    pessimistic_vnd: Vnd


@dataclass(frozen=True)
class GoalFundingBasis:
    goal: SolverGoal
    required_vnd: int
    planned_vnd: int
    planned_annual_rate: Decimal | None


@dataclass(frozen=True)
class SimulationBasis:
    policy_version: str
    rounding_unit_vnd: int
    goals: tuple[GoalFundingBasis, ...]


class CashflowCalculationContext(PlannerModel):
    income_stable_vnd: Vnd
    expense_fixed_vnd: Vnd
    expense_var_avg_vnd: Vnd
    emergency_target_vnd: Vnd
    emergency_current_vnd: Vnd
    policy_version: str
    calculation_date: date
    source_kind: Literal["MANUAL", "HISTORY"] | None = None
    regular_safe_surplus_vnd: Vnd | None = None
    one_off_expense_vnd: Vnd = 0
    hypothetical_expense_vnd: Vnd = 0
    one_off_transaction_ids: list[Identifier] = Field(default_factory=list)


class PeriodGoalFunding(PlannerModel):
    goal_id: Identifier
    current_vnd: Vnd
    subsequent_monthly_vnd: Vnd
    horizon_months: PositiveInt
    target_vnd: PositiveVnd
    expected_at_deadline_vnd: Vnd


class PeriodFundingSchedule(PlannerModel):
    current_month: date
    subsequent_budget_vnd: Vnd
    subsequent_planned_vnd: Vnd
    goals: list[PeriodGoalFunding]
    assumption: str


class SimulationResult(PlannerModel):
    _basis: SimulationBasis | None = PrivateAttr(default=None)
    effective_risk_level: RiskLevel
    risk_cap_reason: str | None = None
    total_monthly_required_vnd: Vnd
    safe_surplus_vnd: Vnd
    budget_vnd: Vnd
    planned_monthly_vnd: Vnd
    feasibility: FeasibilityResult
    allocations_by_product: list[ProductAllocation] = Field(default_factory=list)
    projection_series: list[ProjectionPoint] = Field(default_factory=list)
    calculation_context: CashflowCalculationContext | None = None
    funded_principal_by_goal: dict[str, Vnd] = Field(default_factory=dict)
    funding_schedule: PeriodFundingSchedule | None = None

    @model_validator(mode="after")
    def validate_monthly_amounts(self) -> Self:
        if self.planned_monthly_vnd > self.budget_vnd or self.budget_vnd > self.safe_surplus_vnd:
            raise ValueError("Planned contributions must fit the budget and safe surplus")
        if sum(item.monthly_vnd for item in self.allocations_by_product) != self.planned_monthly_vnd:
            raise ValueError("Product allocations must sum to the planned contribution")

        if self.funding_schedule:
            schedule = self.funding_schedule
            if schedule.current_month.day != 1 or len({g.goal_id for g in schedule.goals}) != len(schedule.goals):
                raise ValueError("Schedule must identify one month and unique goals")
            if sum(g.current_vnd for g in schedule.goals) != self.planned_monthly_vnd:
                raise ValueError("Current schedule must match executable allocations")
            if sum(g.subsequent_monthly_vnd for g in schedule.goals) != schedule.subsequent_planned_vnd:
                raise ValueError("Future schedule amounts must sum exactly")
            if self.feasibility.status == "FEASIBLE" and (
                schedule.subsequent_planned_vnd > schedule.subsequent_budget_vnd
                or any(g.expected_at_deadline_vnd < g.target_vnd for g in schedule.goals)):
                raise ValueError("Feasible schedules must fit future capacity and meet every deadline")

        gap = max(0, self.total_monthly_required_vnd - self.budget_vnd)
        status = "FEASIBLE"
        if gap > 0:
            status = "OVER_BUDGET" if self.budget_vnd else "NO_SURPLUS"
        if self.feasibility.gap_vnd != gap or self.feasibility.status != status:
            raise ValueError("Feasibility must match the required contribution and budget")
        return self


class GoalFundingChange(PlannerModel):
    goal_id: Identifier
    title: str
    protected: bool
    target_before_vnd: PositiveVnd
    target_after_vnd: PositiveVnd
    horizon_before_months: PositiveInt
    horizon_after_months: PositiveInt
    monthly_before_vnd: Vnd
    monthly_after_vnd: Vnd
    subsequent_monthly_vnd: Vnd | None = None


class AdaptationOption(PlannerModel):
    option_id: Literal["KEEP", "EXTEND_HORIZON", "REDUCE_TARGET", "RESTORE_BUDGET"]
    title: str
    explanation: str
    available: bool
    conditional: bool = False
    additional_monthly_vnd: Vnd = 0
    changes: list[GoalFundingChange] = Field(default_factory=list)
    simulation: SimulationResult | None = None


class PlanReview(PlannerModel):
    review_id: Identifier
    plan_id: Identifier
    plan_version: PositiveInt
    protected_goal_ids: list[Identifier]
    previous_monthly_vnd: Vnd
    current_safe_surplus_vnd: Vnd
    protection_satisfied: bool
    explanation: str
    options: list[AdaptationOption]
    requires_user_confirm: Literal[True] = True
    can_confirm: bool = True


class ReviewRequest(PlannerModel):
    protected_goal_ids: list[Identifier] | None = Field(default=None, max_length=2)


class ConfirmReviewRequest(PlannerModel):
    option_id: str
    confirm: StrictBool


class PlanGenerateRequest(PlannerModel):
    raw_text: str = Field(min_length=1)
    risk_level: RiskLevel = 2
    risk_level_explicit: StrictBool = False
    skip_emergency_fund: StrictBool = False
    monthly_budget_override_vnd: Vnd | None = None
    clarification_id: Identifier | None = None
    preview: StrictBool = False


class ReadyPlanResponse(SimulationResult):
    status: Literal["READY"]
    plan_id: Identifier
    ai_explanation: str = ""


class PlanPreviewResponse(SimulationResult):
    status: Literal["PREVIEW"]
    ai_explanation: str = ""


class AnswerSource(PlannerModel):
    title: str
    location: str
    checked_on: date
    effective_on: date | None = None


class BudgetQuote(PlannerModel):
    amount_vnd: PositiveVnd
    description: str = Field(min_length=1)
    source: AnswerSource


class BudgetRange(PlannerModel):
    low: BudgetQuote
    high: BudgetQuote

    @model_validator(mode="after")
    def validate_range(self) -> Self:
        if self.low.amount_vnd >= self.high.amount_vnd:
            raise ValueError("Expected two distinct prices in increasing order")
        return self


class ClarificationResponse(PlannerModel):
    status: Literal["NEEDS_CLARIFICATION"]
    clarification_id: Identifier
    budget_range: BudgetRange | None = None
    clarification_question: str = Field(min_length=1)
    quick_options: list[str] = Field(default_factory=list)


class UnavailablePlanResponse(PlannerModel):
    status: Literal["OUT_OF_SCOPE_REJECTED", "PRODUCT_QA_UNAVAILABLE"]
    ai_explanation: str = Field(min_length=1)


class ProductQAResponse(PlannerModel):
    status: Literal["PRODUCT_QA"]
    ai_explanation: str = Field(min_length=1)
    sources: list[AnswerSource] = Field(min_length=1)
    plan_review: PlanReview | None = None


PlanGenerateResponse = Annotated[
    ReadyPlanResponse | PlanPreviewResponse | ClarificationResponse | UnavailablePlanResponse | ProductQAResponse,
    Field(discriminator="status"),
]

class PendingClarification(ClarificationResponse):
    _budget_lookup_attempted: bool = PrivateAttr(default=False)
    original_request: PlanGenerateRequest
    extraction: SerializeAsAny[GoalExtractionResult | ContextualGoalExtraction]


class PlanMemoryContext(PlannerModel):
    plan_id: Identifier
    version: PositiveInt
    is_active: bool
    parent_plan_id: Identifier | None = None
    change_reason: str | None = None
    v1_original_summary: str
    active_goals: list[SolverGoal]


class ChatMessage(PlannerModel):
    role: Literal["USER", "ASSISTANT"]
    content: str = Field(min_length=1)


class PlannerChatResponse(PlannerModel):
    messages: list[ChatMessage]
    clarification: ClarificationResponse | None = None


class AgentMemoryContext(PlannerModel):
    active_plan: PlanMemoryContext | None = None
    recent_messages: list[ChatMessage] = Field(default_factory=list, max_length=10)
    conversation_summary: str | None = None
    pending_clarification: PendingClarification | None = None


class SimulateEventRequest(PlannerModel):
    event_type: EventType


class RebalanceMove(PlannerModel):
    from_product_id: ProductId
    to_product_id: ProductId
    amount_vnd: PositiveVnd


class SimulateEventResponse(PlannerModel):
    event_type: EventType
    impact_vnd: StrictInt
    emergency_fund_intact: bool
    recommended_action: Literal["REBALANCE_TO_SAFE", "HOLD_AND_DCA"]
    rebalance_moves: list[RebalanceMove] = Field(default_factory=list)
    explanation: str = Field(min_length=1)


class DraftTransfer(PlannerModel):
    product_id: ProductId
    amount_vnd: PositiveVnd


class ExecutionDraft(PlannerModel):
    draft_id: Identifier
    session_id: Identifier
    plan_id: Identifier
    plan_version: PositiveInt
    transfers: list[DraftTransfer] = Field(min_length=1)
    total_vnd: PositiveVnd
    requires_user_confirm: Literal[True] = True

    @model_validator(mode="after")
    def validate_transfer_total(self) -> Self:
        if sum(transfer.amount_vnd for transfer in self.transfers) != self.total_vnd:
            raise ValueError("Draft transfers must sum to the draft total")
        return self


class PlanExecuteRequest(PlannerModel):
    draft_id: Identifier
    confirm: StrictBool

    @field_validator("confirm")
    @classmethod
    def require_confirmation(cls, confirm: bool) -> bool:
        if not confirm:
            raise ValueError("Execution requires explicit confirmation")
        return confirm


class ExecutedTransfer(DraftTransfer):
    transaction_id: Identifier


class BucketBalance(PlannerModel):
    product_id: ProductId
    balance_vnd: Vnd


class PlanExecuteResponse(PlannerModel):
    status: Literal["EXECUTED"]
    draft_id: Identifier
    debited_wallet_vnd: PositiveVnd
    new_wallet_balance_vnd: Vnd
    transactions: list[ExecutedTransfer] = Field(min_length=1)
    updated_buckets: list[BucketBalance] = Field(min_length=1)


class SimulatedTxResult(PlannerModel):
    transaction_id: Identifier
    new_wallet_balance_vnd: Vnd
    updated_cashflow: CashflowAnalyzeResponse


class SimulatedTxResponse(SimulatedTxResult):
    agent_alert: str
    plan_review: PlanReview | None = None


class ActivePlanState(PlannerModel):
    plan_id: Identifier
    version: PositiveInt
    status: PlanStatus
    simulation: SimulationResult
    progress_ratio: Ratio | None = None
    goals: list[SolverGoal] = Field(default_factory=list)


class PlannerStateResponse(PlannerModel):
    protected_goal_ids: list[Identifier] = Field(default_factory=list)
    plan_review: PlanReview | None = None
    session_id: Identifier
    wallet_balance_vnd: Vnd
    buckets: list[BucketBalance] = Field(default_factory=list)
    active_plan: ActivePlanState | None = None
