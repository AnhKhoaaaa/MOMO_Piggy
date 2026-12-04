from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from enum import StrEnum
from typing import Annotated, Literal, Self

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    PrivateAttr,
    SerializeAsAny,
    StrictBool,
    StrictInt,
    StringConstraints,
    field_validator,
    model_serializer,
    model_validator,
)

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


class PersonaReference(PlannerModel):
    persona_id: Identifier
    name: str
    monthly_income_vnd: list[Vnd]
    fixed_expense_vnd: Vnd
    initial_emergency_fund_vnd: Vnd


class CashflowTransactionInput(PlannerModel):
    direction: Direction
    amount_vnd: PositiveVnd
    memo: str = ""
    account_type: Literal["EWALLET", "SIMULATED_BANK", "SIMULATED_CARD"] = "EWALLET"


class SimulateTransactionRequest(CashflowTransactionInput):
    one_off: StrictBool | None = None
    request_id: Annotated[str, Field(strict=True, min_length=1, max_length=128)] | None = None

    @field_validator("request_id")
    @classmethod
    def nonblank_request_id(cls, value):
        if value is not None and not value.strip():
            raise ValueError("request_id must not be blank")
        return value


class CashflowTransactionOverride(CashflowTransactionInput):
    date: date
    counterparty_ref: str | None = None


class CashflowAnalyzeRequest(PlannerModel):
    persona_id: str = "minh_anh"
    consent_granted: StrictBool = False
    ai_categorization_granted: StrictBool = False
    manual_cashflow: ManualCashflowInput | None = None
    override_transactions: list[CashflowTransactionOverride] = Field(default_factory=list, max_length=2000)

    @model_validator(mode="after")
    def validate_cashflow_source(self) -> Self:
        if self.ai_categorization_granted and (not self.consent_granted or self.manual_cashflow is not None):
            raise ValueError("AI categorization requires a statement source and read consent")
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


class OneOffExpenseUpdate(PlannerModel):
    transaction_id: Identifier
    one_off: StrictBool


class CashflowCategoryReviewUpdate(PlannerModel):
    transaction_id: Identifier
    category: CashflowCategory | Literal["ONE_OFF"] | None = None
    amount_vnd: PositiveVnd | None = None

    @model_validator(mode="after")
    def require_change(self) -> Self:
        if self.category is None and self.amount_vnd is None:
            raise ValueError("Provide a category or an amount")
        return self


class OneOffExpenseItem(PlannerModel):
    tx_id: Identifier
    amount_vnd: PositiveVnd
    date: date
    memo: str
    one_off: StrictBool


CashflowReportCategory = CashflowCategory | Literal["ONE_OFF"]


class CashflowCategoryTotal(PlannerModel):
    direction: Direction
    category: CashflowReportCategory
    current_month_vnd: Vnd
    monthly_average_vnd: Vnd
    transaction_count: PositiveInt


class CashflowMonthTotals(PlannerModel):
    month: date
    inflow_vnd: Vnd
    recurring_outflow_vnd: Vnd
    one_off_outflow_vnd: Vnd


class CashflowMonthCategory(PlannerModel):
    month: date
    direction: Direction
    category: CashflowReportCategory
    amount_vnd: Vnd


class CashflowCategoryBreakdown(PlannerModel):
    month: date
    observed_month_count: MonthIndex
    groups: list[CashflowCategoryTotal] = Field(default_factory=list)
    monthly_totals: list[CashflowMonthTotals] = Field(default_factory=list)
    monthly_categories: list[CashflowMonthCategory] = Field(default_factory=list)


class CashflowCategoryTransaction(PlannerModel):
    tx_id: Identifier
    date: date
    amount_vnd: PositiveVnd
    memo: str


class CashflowCategoryPage(PlannerModel):
    transactions: list[CashflowCategoryTransaction]
    total_count: MonthIndex


ScheduleKind = Literal["PAYDAY", "BILL"]


class CashflowScheduleEntry(PlannerModel):
    kind: ScheduleKind
    name: Annotated[str, StringConstraints(min_length=1, max_length=100, strip_whitespace=True)]
    amount_vnd: PositiveVnd
    due_date: date
    settled: StrictBool | None = None  # Older clients may still supply a recorded status.


class CashflowScheduleUpdate(PlannerModel):
    month: date
    item_id: Identifier | None = None
    new_item_id: Annotated[str, Field(pattern=r"^manual-[0-9a-f]{32}$")] | None = None
    entry: CashflowScheduleEntry | None  # Null dismisses a suggestion or removes an entry.

    @model_validator(mode="after")
    def one_item(self) -> Self:
        if (self.item_id is None) == (self.new_item_id is None):
            raise ValueError("Supply either item_id or new_item_id")
        if self.new_item_id and self.entry is None:
            raise ValueError("A new item requires an entry")
        return self


class CashflowScheduleItem(PlannerModel):
    id: Identifier
    kind: ScheduleKind
    name: str
    amount_vnd: PositiveVnd
    due_date: date | None = None
    settled: StrictBool | None = None
    settled_on: date | None = None
    last_observed_date: date | None = None
    memo: str = ""
    uncertain: bool = False


class CashflowSchedule(PlannerModel):
    month: date
    items: list[CashflowScheduleItem] = Field(default_factory=list)


@dataclass(frozen=True)
class CashflowBasis:
    """Internal inputs used to calculate safe surplus."""

    source: str
    variable_expenses_vnd: int
    additional_expenses_vnd: int
    rounding_unit_vnd: int
    history_months: int | None = None
    shock_note: str = ""
    hypothetical_expenses_vnd: int = 0


class CashflowAnalyzeResponse(PlannerModel):
    _basis: CashflowBasis | None = PrivateAttr(default=None)
    session_id: Identifier
    income_stable_vnd: Vnd
    expense_fixed_vnd: Vnd
    expense_var_avg_vnd: Vnd
    safe_surplus_vnd: Vnd
    period_budget_vnd: Vnd | None = None
    one_off_expense_vnd: Vnd = 0
    manual_period_spending_vnd: Vnd = 0
    one_off_items: list[OneOffExpenseItem] = Field(default_factory=list)
    category_breakdown: CashflowCategoryBreakdown | None = None
    volatility_flag: bool
    emergency_fund: EmergencyFundStatus
    leaks: list[CashflowLeak] = Field(default_factory=list)
    uncategorized_review_items: list[UncategorizedReviewItem] = Field(default_factory=list)
    schedule: CashflowSchedule | None = None


class PlanCashflowInputs(ManualCashflowInput):
    safe_surplus_vnd: Vnd
    emergency_fund: EmergencyFundStatus
    leaks: list[CashflowLeak]

    @classmethod
    def from_cashflow(cls, cashflow: CashflowAnalyzeResponse) -> Self:
        return cls(
            income_stable_vnd=cashflow.income_stable_vnd,
            expense_fixed_vnd=cashflow.expense_fixed_vnd,
            expense_var_avg_vnd=cashflow.expense_var_avg_vnd,
            safe_surplus_vnd=cashflow.safe_surplus_vnd,
            emergency_fund=cashflow.emergency_fund,
            leaks=cashflow.leaks,
        )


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
    goal_id: str | None = Field(default=None, description="ID từ context của goal đang chỉnh; không tạo ID mới. Backend ưu tiên ID hơn thứ tự danh sách.")
    target_quote: str | None = None
    target_kind: Literal["EXPLICIT", "INHERITED", "UNSPECIFIED"] = "UNSPECIFIED"
    horizon_kind: Literal["DURATION", "END_OF_CURRENT_YEAR", "END_OF_NEXT_YEAR", "EXPLICIT_DATE", "INHERITED", "UNSPECIFIED"]
    horizon_quote: str | None = None
    deadline_date: date | None = None


class CapitalRoleEvidence(PlannerModel):
    goal_id: str
    scope: Literal['EXTERNAL_SAVINGS', 'TOTAL_CURRENT_CAPITAL']
    quote: str = Field(min_length=1, max_length=500)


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
    risk_hint: RiskLevel | None = Field(
        default=None,
        description="Chỉ mức rủi ro 1..5 người dùng nói rõ muốn áp dụng; không suy luận từ tính cách, nghề nghiệp hay mục tiêu.",
    )
    existing_savings_vnd: Vnd = 0  # Savings not yet assigned to a goal.
    capital_roles: list[CapitalRoleEvidence] = Field(default_factory=list, max_length=20)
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


GoalAdjustment = Annotated[ExtendHorizonOption | ReduceTargetOption, Field(discriminator="type")]


class AdjustGoalsOption(PlannerModel):
    type: Literal["ADJUST_GOALS"]
    adjustments: list[GoalAdjustment] = Field(min_length=2)
    monthly_vnd: Vnd


class PrioritizeGoalOption(PlannerModel):
    type: Literal["PRIORITIZE_GOAL"]
    goal_id: Identifier
    monthly_vnd: PositiveVnd


TradeoffOption = Annotated[
    ExtendHorizonOption | ReduceTargetOption | CutLeaksOption | AdjustGoalsOption | PrioritizeGoalOption,
    Field(discriminator="type"),
]


class FeasibilityResult(PlannerModel):
    status: Literal["FEASIBLE", "OVER_BUDGET", "NO_SURPLUS"]
    gap_vnd: Vnd
    options: list[TradeoffOption] = Field(default_factory=list)
    suggested_spending_cuts: list[LeakCut] = Field(default_factory=list)


class ProductAllocation(PlannerModel):
    product_id: ProductId
    name: str
    monthly_vnd: PositiveVnd
    ratio: Ratio
    annual_return: AnnualReturn
    max_drawdown_12m: Drawdown
    liquidity_days: MonthIndex


class GoalProjectionSlice(PlannerModel):
    goal_id: Identifier
    title: str
    accumulated_vnd: Vnd
    target_amount_vnd: PositiveVnd
    progress_ratio: Ratio


class ProjectionPoint(PlannerModel):
    month: MonthIndex
    principal_vnd: Vnd
    expected_vnd: Vnd
    pessimistic_vnd: Vnd
    goal_values: list[GoalProjectionSlice] = Field(default_factory=list)

    @model_serializer(mode="wrap")
    def _serialize(self, handler):
        data = handler(self)
        if not self.goal_values:
            data.pop("goal_values", None)
        return data


class GoalProjection(PlannerModel):
    # Compact inputs for goal-specific queries on this exact reviewed portfolio.
    initial_vnd: Vnd | None = None
    monthly_vnd: Vnd = 0
    annual_rate: Decimal = Decimal(0)
    drawdown: Decimal = Decimal(0)
    goal_id: Identifier
    title: str
    target_amount_vnd: PositiveVnd
    horizon_months: PositiveMonths
    expected_completion_month: MonthIndex | None


class GoalBucketAllocation(PlannerModel):
    product_id: ProductId
    product_name: str
    monthly_vnd: Vnd


class GoalAllocationBreakdown(PlannerModel):
    goal_id: Identifier
    title: str
    required_monthly_vnd: Vnd
    planned_monthly_vnd: Vnd
    expected_completion_month: MonthIndex | None = None
    buckets: list[GoalBucketAllocation] = Field(default_factory=list)


class TradeoffExplanationItem(PlannerModel):
    option_index: MonthIndex
    option_type: str
    title: str
    summary: str
    pros: list[str] = Field(default_factory=list)
    cons: list[str] = Field(default_factory=list)


class PlannerTrace(PlannerModel):
    turn_id: str | None = None
    tools_used: list[str] = Field(default_factory=list)
    policy_version: str | None = None
    transaction_ids: list[Identifier] = Field(default_factory=list)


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


class LegacyGoalFundingSchedule(PlannerModel):
    goal_id: Identifier
    current_vnd: Vnd
    subsequent_monthly_vnd: Vnd
    horizon_months: PositiveMonths
    target_vnd: PositiveVnd
    expected_at_deadline_vnd: Vnd


class LegacyFundingSchedule(PlannerModel):
    current_month: date
    subsequent_budget_vnd: Vnd
    subsequent_planned_vnd: Vnd
    goals: list[LegacyGoalFundingSchedule]
    assumption: str


AdaptivePolicy = Literal["KEEP", "ADAPT", "RECOVER", "RESERVE"]


class MonthlySchedulePoint(PlannerModel):
    month_index: PositiveMonths
    ef_contribution_vnd: Vnd
    goal_contribution_vnd: Vnd
    total_contribution_vnd: Vnd
    ef_balance_base_vnd: Vnd
    goal_balance_base_vnd: Vnd
    goal_transfers: dict[Identifier, dict[ProductId, Vnd]] = Field(default_factory=dict)


class SavedStressPlan(PlannerModel):
    adaptive_policy: AdaptivePolicy
    summary_vi: str
    scenario_summaries_vi: list[str]
    monthly_schedule: list[MonthlySchedulePoint]
    residual_risks: list[str]
    start_period: PositiveInt | None = None
    baseline_goal_allocations: list[GoalAllocationBreakdown] = Field(default_factory=list)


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
    goal_projections: list[GoalProjection] = Field(default_factory=list)
    goal_allocations: list[GoalAllocationBreakdown] = Field(default_factory=list)
    tradeoff_explanations: list[TradeoffExplanationItem] = Field(default_factory=list)
    trace: PlannerTrace | None = None
    cashflow_inputs: PlanCashflowInputs | None = None
    calculation_context: CashflowCalculationContext | None = None
    skip_emergency_fund: StrictBool = False
    monthly_budget_override_vnd: Vnd | None = None
    saved_stress_plan: SavedStressPlan | None = None
    stress_schedule_month: PositiveMonths | None = None
    # Preserve old snapshots as evidence, never convert these sums to new ledger
    # entries or mistake the old schedule for a newly reviewed execution plan.
    funded_principal_by_goal: dict[Identifier, Vnd] | None = None
    funding_schedule: LegacyFundingSchedule | None = None

    @property
    def requires_legacy_recalculation(self) -> bool:
        return self.funding_schedule is not None or self.funded_principal_by_goal is not None

    @model_validator(mode="after")
    def validate_monthly_amounts(self) -> Self:
        if self.planned_monthly_vnd > self.budget_vnd or self.budget_vnd > self.safe_surplus_vnd:
            raise ValueError("Planned contributions must fit the budget and safe surplus")
        if sum(item.monthly_vnd for item in self.allocations_by_product) != self.planned_monthly_vnd:
            raise ValueError("Product allocations must sum to the planned contribution")

        gap = max(0, self.total_monthly_required_vnd - self.budget_vnd)
        status = "FEASIBLE"
        if gap > 0:
            status = "OVER_BUDGET" if self.budget_vnd else "NO_SURPLUS"
        if self.feasibility.gap_vnd != gap or self.feasibility.status != status:
            raise ValueError("Feasibility must match the required contribution and budget")
        return self


class PlanGenerateRequest(PlannerModel):
    raw_text: str = Field(min_length=1, max_length=8000)
    risk_level: RiskLevel = 3
    risk_level_explicit: StrictBool = False
    skip_emergency_fund: StrictBool = False
    monthly_budget_override_vnd: Vnd | None = None
    clarification_id: Identifier | None = None
    preview: StrictBool = False
    reviewed_preview_id: Identifier | None = None


class ReadyPlanResponse(SimulationResult):
    status: Literal["READY"]
    plan_id: Identifier
    ai_explanation: str = ""


class InstallmentChange(PlannerModel):
    goal_id: Identifier
    title: str
    previous_vnd: Vnd
    proposed_vnd: Vnd
    is_protected: bool = False
    delta_vnd: StrictInt = 0
    impact_note: str = ""


class InstallmentBudgetContext(PlannerModel):
    regular_surplus_vnd: Vnd
    recorded_period_budget_vnd: Vnd
    additional_planned_expense_vnd: Vnd
    scenario_period_budget_vnd: Vnd


class InstallmentGoalImpact(PlannerModel):
    goal_id: Identifier
    title: str
    status: Literal["ON_TRACK", "SHORTFALL", "RECALCULATION_REQUIRED"]
    deadline: date | None = None
    remaining_installments: Vnd
    expected_before_vnd: Vnd | None = None
    expected_after_vnd: Vnd | None = None
    target_vnd: Vnd | None = None
    shortfall_vnd: Vnd = 0
    regular_monthly_vnd: Vnd = 0
    catch_up_monthly_vnd: Vnd | None = None
    extra_monthly_vnd: Vnd = 0


class InstallmentProposal(PlannerModel):
    long_term_impacts: list[InstallmentGoalImpact] = Field(default_factory=list)
    catch_up_fits_budget: bool | None = None
    proposal_id: Identifier
    plan_id: Identifier
    plan_version: PositiveInt
    month: date
    protected_goal_id: Identifier | None = None
    previous_total_vnd: Vnd
    proposed_total_vnd: Vnd
    available_now_vnd: Vnd
    shock_amount_vnd: Vnd = 0
    impact_summary: str = ""
    budget_context: InstallmentBudgetContext | None = None
    changes: list[InstallmentChange]


class CommitmentGoalChange(PlannerModel):
    goal_id: Identifier
    title: str
    previous_monthly_vnd: Vnd
    proposed_monthly_vnd: Vnd
    is_new: StrictBool


class CommitmentImpact(PlannerModel):
    base_plan_id: Identifier
    previous_total_vnd: Vnd
    proposed_total_vnd: Vnd
    shared_budget_vnd: Vnd
    remaining_this_period_vnd: Vnd
    changes: list[CommitmentGoalChange]


class PlanPreviewResponse(SimulationResult):
    status: Literal["PREVIEW"]
    ai_explanation: str = ""
    installment_proposal: InstallmentProposal | None = None
    preview_id: Identifier | None = None
    commitment_impact: CommitmentImpact | None = None
    reviewed_goals: list[SolverGoal] | None = None
    reviewed_active_plan_id: Identifier | None = None
    reviewed_risk_level: RiskLevel | None = None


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
    trace: PlannerTrace | None = None


class UnavailablePlanResponse(PlannerModel):
    status: Literal["OUT_OF_SCOPE_REJECTED", "PRODUCT_QA_UNAVAILABLE"]
    ai_explanation: str = Field(min_length=1)
    trace: PlannerTrace | None = None


class ProductQAResponse(PlannerModel):
    status: Literal["PRODUCT_QA"]
    ai_explanation: str = Field(min_length=1)
    sources: list[AnswerSource] = Field(min_length=1)
    trace: PlannerTrace | None = None
    expense_case: dict | None = None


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
    preview: PlanPreviewResponse | None = None
    next_cursor: str | None = None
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


class ExtraContribution(PlannerModel):
    goal_id: Identifier
    title: str
    amount_vnd: PositiveVnd


class ExecutionDraft(PlannerModel):
    draft_id: Identifier
    session_id: Identifier
    plan_id: Identifier
    plan_version: PositiveInt
    transfers: list[DraftTransfer] = Field(min_length=1)
    total_vnd: PositiveVnd
    proposal_id: Identifier | None = None
    surplus_mode: Literal["reserve", "accelerate"] | None = None
    extra_allocations: list[ExtraContribution] = Field(default_factory=list)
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
    trace: PlannerTrace | None = None


class SimulatedTxResult(PlannerModel):
    transaction_id: Identifier
    new_wallet_balance_vnd: Vnd
    updated_cashflow: CashflowAnalyzeResponse


class SimulatedTxResponse(SimulatedTxResult):
    agent_alert: str
    trace: PlannerTrace | None = None
    installment_proposal: InstallmentProposal | None = None


class ActivePlanState(PlannerModel):
    plan_id: Identifier
    version: PositiveInt
    status: PlanStatus
    simulation: SimulationResult
    progress_ratio: Ratio | None = None
    goals: list[SolverGoal] = Field(default_factory=list)
    requested_risk_level: RiskLevel | None = None


class WithdrawalBill(PlannerModel):
    name: str
    due_date: date
    amount_vnd: PositiveVnd


class WithdrawalCapacity(PlannerModel):
    available_now_vnd: Vnd
    remaining_monthly_vnd: Vnd
    schedule_limit_vnd: Vnd
    confirmed_item_count: int
    limiting_date: date | None = None
    bills: list[WithdrawalBill] = Field(default_factory=list)
    baseline_shortfall_vnd: Vnd = 0


class GoalBucketBalance(PlannerModel):
    product_id: ProductId
    product_name: str
    balance_vnd: Vnd


class GoalProgressItem(PlannerModel):
    goal_id: Identifier
    title: str
    target_amount_vnd: PositiveVnd
    existing_savings_vnd: Vnd
    contributed_vnd: Vnd
    total_funded_vnd: Vnd
    progress_ratio: Ratio
    horizon_months: PositiveMonths
    expected_completion_month: MonthIndex | None = None
    planned_monthly_vnd: Vnd = 0
    buckets: list[GoalBucketBalance] = Field(default_factory=list)


class BucketGoalShare(PlannerModel):
    goal_id: Identifier
    title: str
    balance_vnd: Vnd


class BucketGoalBreakdown(PlannerModel):
    product_id: ProductId
    name: str
    total_balance_vnd: Vnd
    is_fund_group: bool = False
    partner_handoff_note: str | None = None
    goal_shares: list[BucketGoalShare] = Field(default_factory=list)


class PeriodMovement(PlannerModel):
    direction: Direction
    label: str
    amount_vnd: PositiveVnd
    transaction_id: Identifier


class AdvancePeriodResponse(PlannerModel):
    movements: list[PeriodMovement] = Field(default_factory=list)
    current_period: PositiveInt
    simulated_month: date
    credited_vnd: Vnd
    new_wallet_balance_vnd: Vnd
    new_plan_id: Identifier
    new_plan_version: PositiveInt


class ApplyShockV2Request(PlannerModel):
    proposal_id: Identifier | None = None


class PlannerStateResponse(PlannerModel):
    session_id: Identifier
    wallet_balance_vnd: Vnd
    buckets: list[BucketBalance] = Field(default_factory=list)
    active_plan: ActivePlanState | None = None
    withdrawal_capacity: WithdrawalCapacity | None = None
    installment_proposal: InstallmentProposal | None = None
    cashflow_source: Literal["MANUAL", "CSV", "PERSONA", "WALLET"] | None = None
    cashflow_persona_id: str | None = None
    has_wallet_activity: bool = False
    ai_categorization_granted: bool = False
    current_period: PositiveInt = 1
    current_period_contributed_vnd: Vnd = 0
    post_contribution_spending_vnd: Vnd = 0
    period_budget_vnd: Vnd | None = None
    executed_periods: MonthIndex = 0
    simulated_month: date | None = None
    goal_progress: list[GoalProgressItem] = Field(default_factory=list)
    bucket_breakdowns: list[BucketGoalBreakdown] = Field(default_factory=list)
