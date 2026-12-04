"""Strict Pydantic schemas for Piggy Idea #15 (AI Financial Plan Evolution — PREVIEW)."""

from datetime import date, datetime
from typing import Annotated, Literal, Self

from pydantic import Field, StrictBool, StrictInt, model_validator

from app.schemas.planner import (
    AdaptivePolicy,
    CashflowLeak,
    Identifier,
    MonthlySchedulePoint,
    PlannerModel,
    PlannerTrace,
    PositiveInt,
    PositiveMonths,
    PositiveVnd,
    ProductId,
    Ratio,
    RiskLevel,
    SimulationResult,
    SolverGoal,
    Vnd,
)

HorizonMonths = Annotated[StrictInt, Field(ge=1, le=12)]
EventMonth = Annotated[StrictInt, Field(ge=1, le=12)]
DurationMonths = Annotated[StrictInt, Field(ge=1, le=12)]
EarlyPhaseMonths = Annotated[StrictInt, Field(ge=1, le=6)]
ExtraHorizonMonths = Annotated[StrictInt, Field(ge=1, le=24)]

MagnitudeBand = Literal["LOW", "MEDIUM", "HIGH"]
EarlyRatioBand = Literal["PAUSE", "QUARTER", "HALF"]
ScenarioCategory = Literal["BASE", "ADVERSE", "OPPORTUNITY"]
ScenarioGroup = Literal["INCOME", "UNEXPECTED", "FIXED_COST", "SEASONAL"]
OutcomeStatus = Literal["UNAFFECTED", "RECOVERABLE", "DELAYED", "CRITICAL"]
EventType = Literal[
    "UNEXPECTED_EXPENSE",
    "TEMP_INCOME_DROP",
    "ESSENTIAL_EXPENSE_RISE",
    "ONE_OFF_BONUS",
    "SALARY_RAISE",
    "JOB_SWITCH_RAISE",
]
AdverseEventType = Literal[
    "UNEXPECTED_EXPENSE",
    "TEMP_INCOME_DROP",
    "ESSENTIAL_EXPENSE_RISE",
]
OpportunityEventType = Literal[
    "ONE_OFF_BONUS",
    "SALARY_RAISE",
    "JOB_SWITCH_RAISE",
]
EvidenceStatus = Literal["CONFIRMED", "HYPOTHESIS", "ASSUMED"]
ScenarioSource = Literal["BASE", "MANDATORY_RULE", "AI", "RULE_FALLBACK"]
PatchSource = Literal["BASELINE", "AI", "RULE_FALLBACK"]
GateCode = Literal[
    "LIQUIDITY_NEGATIVE",
    "ESSENTIAL_OBLIGATION_MISSED",
    "EF_HARD_FLOOR_BREACH",
    "LOCKED_GOAL_BREACHED",
    "INVALID_ALLOCATION",
]
EvolutionStatus = Literal["recommended", "unchanged", "review_required", "unavailable"]
StopCode = Literal[
    "CONVERGED_PLATEAU",
    "NO_MORE_PATCHES",
    "BUDGET_EXHAUSTED",
    "DEADLINE_REACHED",
    "NO_VALID_CANDIDATES",
    "FEATURE_DISABLED",
    "BASELINE_UNAVAILABLE",
]


class AggregatedSignal(PlannerModel):
    """Privacy-safe aggregated transaction/cashflow signal without raw PII memos."""

    signal_id: Identifier
    signal_type: Literal[
        "HISTORICAL_BONUS",
        "INCOME_VOLATILITY",
        "VARIABLE_LEAK",
        "RECENT_ONEOFF_EXPENSE",
    ]
    month_offset: StrictInt = Field(le=0)
    amount_band_vnd: PositiveVnd
    occurrence_count: PositiveInt = 1
    label_vi: str = Field(min_length=1, max_length=160)


class NotableTransaction(PlannerModel):
    """Sanitized top notable outflow transaction for compact stress-scenario context."""

    month_label: str = Field(min_length=1, max_length=32)
    category_label_vi: str = Field(min_length=1, max_length=64)
    amount_vnd: PositiveVnd
    memo_short: str = Field(min_length=1, max_length=48)


class StressProfileContext(PlannerModel):
    """Compact 4-part context for selecting relevant stress scenarios from the 15-item catalog."""

    fixed_expense_ratio: float = Field(ge=0.0)
    ef_months_covered: float = Field(ge=0.0)
    plan_tightness_ratio: float = Field(ge=0.0)
    horizon_bucket: Literal["SHORT", "MEDIUM", "LONG"]
    upcoming_season_vi: str = Field(min_length=1, max_length=80)
    notable_transactions: list[NotableTransaction] = Field(default_factory=list, max_length=5)


class LLMScenarioSelectionItem(PlannerModel):
    scenario_id: Identifier
    start_month: EventMonth
    magnitude_band: MagnitudeBand = "MEDIUM"
    why_relevant_vi: str = Field(min_length=1, max_length=160)


class LLMScenarioSelectionBatch(PlannerModel):
    selections: list[LLMScenarioSelectionItem] = Field(default_factory=list, max_length=4)


class PlanningSnapshot(PlannerModel):
    """Immutable read-only financial snapshot pinned to version & policy."""

    snapshot_version: Identifier
    config_version: Identifier
    captured_at: datetime
    session_id: Identifier
    plan_id: Identifier | None = None
    plan_version: PositiveInt | None = None
    policy_version: str = Field(min_length=1)
    horizon_months: HorizonMonths
    current_period: PositiveInt = 1
    start_period: PositiveInt = 1
    start_date: date | None = None
    initial_wallet_vnd: Vnd
    initial_available_cash_vnd: Vnd = 0
    initial_bill_reserve_vnd: Vnd = 0
    opening_bill_total_vnd: Vnd = 0
    opening_paid_bill_vnd: Vnd = 0
    opening_received_income_vnd: Vnd = 0
    initial_ef_vnd: Vnd
    ef_hard_floor_vnd: Vnd
    ef_soft_target_vnd: Vnd
    income_stable_vnd: Vnd
    expense_fixed_vnd: Vnd
    expense_var_avg_vnd: Vnd
    safe_surplus_vnd: Vnd
    period_budget_vnd: Vnd | None = None
    volatility_flag: StrictBool = False
    leaks: list[CashflowLeak] = Field(default_factory=list)
    goals: list[SolverGoal] = Field(min_length=1, max_length=20)
    original_goals: list[SolverGoal] = Field(default_factory=list, max_length=20)
    locked_goal_ids: list[Identifier] = Field(default_factory=list)
    risk_level: RiskLevel
    skip_emergency_fund: StrictBool = False
    monthly_budget_override_vnd: Vnd | None = None
    baseline_simulation: SimulationResult
    baseline_goal_contributions: dict[Identifier, Vnd]
    saved_installments: list[MonthlySchedulePoint] = Field(default_factory=list)
    signals: list[AggregatedSignal] = Field(default_factory=list)
    stress_profile: StressProfileContext | None = None


class ScenarioEventSpec(PlannerModel):
    """Structured shock or opportunity event bounded to Band enums."""

    event_type: EventType
    start_month: EventMonth
    duration_months: DurationMonths = 1
    magnitude_band: MagnitudeBand = "MEDIUM"
    evidence_ids: list[Identifier] = Field(default_factory=list, max_length=5)


class LLMScenarioProposal(PlannerModel):
    """Single scenario generated by LLM before deterministic compilation & validation."""

    category: Literal["ADVERSE", "OPPORTUNITY"]
    title_vi: str = Field(min_length=1, max_length=120)
    events: list[ScenarioEventSpec] = Field(min_length=1, max_length=2)


class LLMScenarioBatch(PlannerModel):
    scenarios: list[LLMScenarioProposal] = Field(default_factory=list, max_length=8)


class CompiledMonthlyDelta(PlannerModel):
    month_index: EventMonth
    income_delta_vnd: StrictInt = 0
    essential_expense_delta_vnd: StrictInt = 0
    unexpected_expense_vnd: Vnd = 0


class ScenarioSpec(PlannerModel):
    """Compiled, validated scenario locked into an evolution run."""

    scenario_id: Identifier
    fingerprint: Identifier
    category: ScenarioCategory
    source: ScenarioSource
    title_vi: str = Field(min_length=1, max_length=160)
    evidence_status: EvidenceStatus
    evidence_ids: list[Identifier] = Field(default_factory=list)
    confirmation_prompt_vi: str | None = None
    events: list[ScenarioEventSpec] = Field(default_factory=list, max_length=2)
    monthly_deltas: list[CompiledMonthlyDelta] = Field(default_factory=list)
    confirmed_amount_vnd: Vnd | None = None


class PhasedContributionOp(PlannerModel):
    op: Literal["PHASED_CONTRIBUTION"]
    goal_id: Identifier
    early_months: EarlyPhaseMonths
    early_ratio_band: EarlyRatioBand


class ShiftFlexibleGoalOp(PlannerModel):
    op: Literal["SHIFT_FLEXIBLE_GOAL"]
    goal_id: Identifier
    extra_months: ExtraHorizonMonths


class TrimVariableSpendingOp(PlannerModel):
    op: Literal["TRIM_VARIABLE_SPENDING"]
    trim_band: MagnitudeBand


class BoostEfReserveOp(PlannerModel):
    op: Literal["BOOST_EF_RESERVE"]
    reserve_band: MagnitudeBand


class OptimizeYieldAllocationOp(PlannerModel):
    op: Literal["OPTIMIZE_YIELD_ALLOCATION"]
    goal_id: Identifier


PatchOp = Annotated[
    PhasedContributionOp
    | ShiftFlexibleGoalOp
    | TrimVariableSpendingOp
    | BoostEfReserveOp
    | OptimizeYieldAllocationOp,
    Field(discriminator="op"),
]


class PlanPatchProposal(PlannerModel):
    """Patch candidate proposed by LLM or deterministic fallback."""

    rationale_vi: str = Field(min_length=1, max_length=240)
    ops: list[PatchOp] = Field(min_length=1, max_length=2)

    @model_validator(mode="after")
    def reject_duplicate_ops(self) -> Self:
        seen: set[tuple[str, str | None]] = set()
        for item in self.ops:
            goal_ref = getattr(item, "goal_id", None)
            key = (item.op, goal_ref)
            if key in seen:
                raise ValueError("Duplicate patch operation in the same PlanPatch")
            seen.add(key)
        return self


class LLMPatchBatch(PlannerModel):
    patches: list[PlanPatchProposal] = Field(default_factory=list, max_length=2)


class PlanPatch(PlanPatchProposal):
    patch_id: Identifier
    source: PatchSource


class MonthlyContributionAllocation(PlannerModel):
    goal_id: Identifier
    product_id: ProductId
    amount_vnd: Vnd


class MonthlyContributionEntry(PlannerModel):
    month_index: EventMonth
    total_contribution_vnd: Vnd
    ef_reserve_vnd: Vnd = 0
    variable_spending_trim_vnd: Vnd = 0
    goal_contributions: dict[Identifier, Vnd] = Field(default_factory=dict)
    goal_annual_rates_pct: dict[Identifier, float] = Field(default_factory=dict)
    allocations: list[MonthlyContributionAllocation] = Field(default_factory=list)


class CandidateSchedule(PlannerModel):
    schedule_id: Identifier
    label_vi: str
    is_baseline: StrictBool = False
    patch: PlanPatch | None = None
    horizon_months: HorizonMonths
    adjusted_goals: list[SolverGoal]
    approved_variable_trim_vnd: Vnd = 0
    monthly_entries: list[MonthlyContributionEntry]
    has_phased_schedule: StrictBool = False


class GateViolation(PlannerModel):
    gate_code: GateCode
    first_month: EventMonth
    shortfall_vnd: Vnd
    actual_vnd: StrictInt
    threshold_vnd: StrictInt
    message_vi: str


class MonthlyTracePoint(PlannerModel):
    month_index: EventMonth
    starting_liquid_vnd: StrictInt
    income_vnd: Vnd
    essential_expense_vnd: Vnd
    variable_expense_vnd: Vnd
    unexpected_expense_vnd: Vnd
    planned_contribution_vnd: Vnd
    ef_balance_vnd: StrictInt
    ef_shortfall_vnd: Vnd
    liquid_cash_end_vnd: StrictInt
    goal_total_balance_vnd: Vnd
    opening_available_cash_vnd: Vnd | None = None
    closing_available_cash_vnd: Vnd | None = None
    opening_bill_reserve_vnd: Vnd = 0
    actual_contribution_vnd: Vnd | None = None
    planned_goal_contributions: dict[Identifier, Vnd] = Field(default_factory=dict)
    actual_goal_contributions: dict[Identifier, Vnd] = Field(default_factory=dict)
    goal_transfers: dict[Identifier, dict[ProductId, Vnd]] = Field(default_factory=dict)
    goal_balances_vnd: dict[Identifier, Vnd] = Field(default_factory=dict)
    missed_contributions_vnd: dict[Identifier, Vnd] = Field(default_factory=dict)
    pending_contributions_vnd: dict[Identifier, Vnd] = Field(default_factory=dict)
    recovered_contributions_vnd: dict[Identifier, Vnd] = Field(default_factory=dict)
    contribution_reasons: dict[Identifier, str] = Field(default_factory=dict)
    ef_contribution_vnd: Vnd = 0
    ef_withdrawal_vnd: Vnd = 0
    unpaid_expense_vnd: Vnd = 0
    outstanding_expense_vnd: Vnd = 0
    external_expense_paid_vnd: Vnd = 0
    credited_interest_vnd: Vnd = 0


class GoalOutcome(PlannerModel):
    goal_id: Identifier
    title: str
    original_target_vnd: PositiveVnd
    original_horizon_months: PositiveMonths
    evaluated_month: EventMonth
    projected_balance_vnd: Vnd
    principal_balance_vnd: Vnd | None = None
    principal_shortfall_vnd: Vnd | None = None
    milestone_target_vnd: Vnd | None = None
    deadline_verified: StrictBool | None = None
    completion_ratio: Ratio
    shortfall_vnd: Vnd


class ScenarioEvaluation(PlannerModel):
    scenario_id: Identifier
    category: ScenarioCategory
    source: ScenarioSource
    title_vi: str
    all_hard_gates_passed: StrictBool
    gate_violations: list[GateViolation] = Field(default_factory=list)
    first_affected_month: EventMonth | None = None
    worst_ef_shortfall_vnd: Vnd
    total_ef_shortfall_vnd: Vnd
    min_ef_balance_vnd: StrictInt
    total_goal_shortfall_vnd: Vnd
    goal_outcomes: list[GoalOutcome]
    monthly_trace: list[MonthlyTracePoint]
    outcome_status: OutcomeStatus | None = None
    worst_unpaid_expense_vnd: Vnd = 0
    total_unpaid_expense_vnd: Vnd = 0
    ef_drawdown_vnd: Vnd = 0
    missed_total_vnd: Vnd = 0
    recovered_total_vnd: Vnd = 0
    recovery_months: EventMonth | None = None


class PlanEvaluation(PlannerModel):
    schedule_id: Identifier
    label_vi: str
    is_baseline: StrictBool
    patch: PlanPatch | None = None
    passed_all_hard_gates: StrictBool
    preserves_base_goals: StrictBool
    is_eligible: StrictBool
    worst_adverse_ef_shortfall_vnd: Vnd
    total_adverse_ef_shortfall_vnd: Vnd
    adverse_goal_shortfall_by_priority: list[Vnd]
    total_adverse_goal_shortfall_vnd: Vnd
    schedule_change_l1_vnd: Vnd
    first_affected_month: EventMonth | None = None
    worst_adverse_scenario_id: Identifier | None = None
    base_evaluation: ScenarioEvaluation
    adverse_evaluations: list[ScenarioEvaluation]


class OpportunityResult(PlannerModel):
    scenario_id: Identifier
    title_vi: str
    source: ScenarioSource
    evidence_status: EvidenceStatus
    evidence_ids: list[Identifier] = Field(default_factory=list)
    condition_vi: str
    confirmation_prompt_vi: str | None = None
    extra_safe_contribution_vnd: Vnd
    months_saved: StrictInt = Field(ge=0)
    target_goal_title: str | None = None
    event_amount_vnd: Vnd = 0
    event_start_month: EventMonth = 1
    original_completion_month: PositiveMonths | None = None
    accelerated_completion_month: PositiveMonths | None = None
    actionable_summary_vi: str = ""
    evaluation: ScenarioEvaluation


class PhasedScheduleSummary(PlannerModel):
    phase_one_months: EarlyPhaseMonths
    phase_one_monthly_vnd: Vnd
    phase_two_monthly_vnd: Vnd
    description_vi: str


class PlanComparisonDeltas(PlannerModel):
    worst_ef_shortfall_reduction_vnd: StrictInt
    total_ef_shortfall_reduction_vnd: StrictInt
    adverse_goal_shortfall_reduction_vnd: StrictInt
    first_month_contribution_delta_vnd: StrictInt
    monthly_resolution_note_vi: str


class EvolutionPreviewRequest(PlannerModel):
    plan_id: Identifier | None = None
    expected_snapshot_version: Identifier | None = None
    goals: list[SolverGoal] | None = Field(default=None, min_length=1, max_length=20)
    risk_level: RiskLevel | None = None
    skip_emergency_fund: StrictBool | None = None
    monthly_budget_override_vnd: Vnd | None = None
    horizon_months: HorizonMonths | None = None
    locked_goal_ids: list[Identifier] = Field(default_factory=list, max_length=20)
    ef_soft_target_override_vnd: Vnd | None = None


class StressScenarioResult(PlannerModel):
    """Step 1 stress-test scenario card evaluated against baseline P0."""

    scenario_id: Identifier
    group: ScenarioGroup
    title_vi: str
    source: ScenarioSource
    start_month: EventMonth
    magnitude_band: MagnitudeBand
    why_relevant_vi: str
    event_summary_vi: str
    impact_summary_vi: str
    passed: StrictBool
    min_ef_balance_vnd: StrictInt
    ef_deficit_vnd: Vnd
    first_fail_month: EventMonth | None = None
    outcome_status: OutcomeStatus | None = None
    goal_shortfall_vnd: Vnd = 0
    unpaid_expense_vnd: Vnd = 0
    monthly_trace: list[MonthlyTracePoint] = Field(default_factory=list)


class SelectedScenarioInput(PlannerModel):
    scenario_id: Identifier
    start_month: EventMonth
    magnitude_band: MagnitudeBand = "MEDIUM"
    title_vi: str | None = None


class EvolutionRecalculateRequest(EvolutionPreviewRequest):
    selected_scenarios: list[SelectedScenarioInput] = Field(min_length=1, max_length=6)


class EvolutionApplyRequest(EvolutionRecalculateRequest):
    expected_snapshot_version: Identifier
    expected_recommendation_version: Identifier


class PhasedSchedulePhase(PlannerModel):
    phase_label_vi: str
    start_month: PositiveMonths
    end_month: PositiveMonths
    ef_monthly_vnd: Vnd
    goal_monthly_vnd: Vnd
    total_monthly_vnd: Vnd
    note_vi: str


class ScenarioComparisonItem(PlannerModel):
    scenario_id: Identifier
    title_vi: str
    event_summary_vi: str
    baseline_min_ef_vnd: StrictInt
    safe_min_ef_vnd: StrictInt
    baseline_passed: StrictBool
    safe_passed: StrictBool
    baseline_outcome_status: OutcomeStatus | None = None
    outcome_status: OutcomeStatus | None = None
    goal_shortfall_vnd: Vnd = 0
    unpaid_expense_vnd: Vnd = 0
    recovered_total_vnd: Vnd = 0
    recovery_months: EventMonth | None = None
    baseline_trace: list[MonthlyTracePoint] = Field(default_factory=list)
    safe_trace: list[MonthlyTracePoint] = Field(default_factory=list)


class EvolutionRecalculateResult(PlannerModel):
    """Step 2 response for POST /sessions/{session_id}/plan/evolve-recalculate."""

    status: Literal["adjusted", "already_safe", "partial_coverage"]
    preview_only: Literal[True] = True
    snapshot_version: Identifier
    summary_vi: str
    ef_needed_vnd: Vnd
    ef_target_after_build_vnd: Vnd
    ef_build_months: Vnd
    horizon_delta_months: Vnd
    adjusted_goals: list[SolverGoal]
    phase_summaries: list[PhasedSchedulePhase]
    monthly_schedule: list[MonthlySchedulePoint]
    baseline_schedule: CandidateSchedule | None = None
    scenario_comparisons: list[ScenarioComparisonItem]
    partial_coverage_note_vi: str | None = None
    adaptive_policy: AdaptivePolicy | None = None
    recommended_additional_ef_vnd: Vnd = 0
    base_applicable: StrictBool = False
    baseline_infeasible: StrictBool = False
    base_goal_outcomes: list[GoalOutcome] = Field(default_factory=list)
    baseline_goal_outcomes: list[GoalOutcome] = Field(default_factory=list)
    residual_risks: list[str] = Field(default_factory=list)
    candidates_evaluated: Vnd = 0
    simulations_run: Vnd = 0
    search_limited: StrictBool = False
    recommendation_version: Identifier | None = None


class EvolutionResult(PlannerModel):
    """Top-level response for POST /sessions/{session_id}/plan/evolve-preview (preview-only)."""

    status: EvolutionStatus
    preview_only: Literal[True] = True
    snapshot_version: Identifier
    config_version: Identifier
    policy_version: str
    horizon_months: HorizonMonths
    stop_code: StopCode
    rounds_completed: StrictInt = Field(ge=0)
    llm_calls_used: StrictInt = Field(ge=0)
    candidates_evaluated: StrictInt = Field(ge=0)
    simulations_run: StrictInt = Field(ge=0)
    fallback_used: StrictBool = False
    ai_enabled: StrictBool = False
    reason_code: str
    summary_vi: str
    ef_soft_target_vnd: Vnd = 0
    what_changed_vi: list[str] = Field(default_factory=list)
    benefit_vi: str | None = None
    disclaimers_vi: list[str]
    stress_scenarios: list[StressScenarioResult] = Field(default_factory=list)
    baseline_schedule: CandidateSchedule | None = None
    recommended_schedule: CandidateSchedule | None = None
    recommended_phased_summary: PhasedScheduleSummary | None = None
    baseline_evaluation: PlanEvaluation | None = None
    recommended_evaluation: PlanEvaluation | None = None
    comparison_deltas: PlanComparisonDeltas | None = None
    scenarios_locked: list[ScenarioSpec] = Field(default_factory=list)
    opportunities: list[OpportunityResult] = Field(default_factory=list)
    trace: PlannerTrace
