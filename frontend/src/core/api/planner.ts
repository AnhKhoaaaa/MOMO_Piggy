import { commandRequest } from "./command-retry";
import { ApiError, request } from "./client";
import { simulateWithReceipt } from "./sandbox-retry";

export const plannerMode = true;
export const defaultUnassessedRiskCap = 5;

export const FUND_PRODUCT_IDS = new Set([
  "QUY_TRAI_PHIEU",
  "QUY_CAN_BANG",
  "QUY_CO_PHIEU",
]);

export function isFundProduct(productId: string) {
  return FUND_PRODUCT_IDS.has(productId);
}

export const FUND_PARTNER_BADGE = "Mô phỏng · Đối tác UBCKNN cấp phép";

export const personas = [
  { id: "minh_anh", name: "Minh Anh" },
  { id: "tuan_kiet", name: "Tuấn Kiệt" },
  { id: "thao_vy", name: "Thảo Vy" },
];

export const productNames: Record<string, string> = {
  TUI_THAN_TAI: "Túi Thần Tài (Hợp tác kinh doanh Finsight · Không BHTG)",
  TIET_KIEM_NGAN: "Tiết kiệm trực tuyến 1–3 tháng",
  TIET_KIEM_6M: "Tiết kiệm 6–12 tháng",
  QUY_TRAI_PHIEU: "Nhóm quỹ trái phiếu mở (Mô phỏng)",
  QUY_CAN_BANG: "Nhóm quỹ cân bằng mở (Mô phỏng)",
  QUY_CO_PHIEU: "Nhóm quỹ cổ phiếu mở (Mô phỏng)",
};

interface ManualCashflow {
  incomeStableVnd: number;
  expenseFixedVnd: number;
  expenseVarAvgVnd: number;
}

interface CashflowSource {
  consentGranted: boolean;
  aiCategorizationGranted?: boolean;
  personaId?: string;
  manualCashflow?: ManualCashflow;
}

export interface Cashflow extends ManualCashflow {
  safeSurplusVnd: number;
  periodBudgetVnd: number | null;
  oneOffExpenseVnd: number;
  manualPeriodSpendingVnd?: number;
  oneOffItems: { txId: string; amountVnd: number; date: string; memo: string; oneOff: boolean }[];
  categoryBreakdown: {
    month: string; observedMonthCount: number; groups: CashflowCategoryGroup[];
    monthlyTotals?: { month: string; inflowVnd: number; recurringOutflowVnd: number; oneOffOutflowVnd: number }[];
    monthlyCategories?: { month: string; direction: "INFLOW" | "OUTFLOW"; category: string; amountVnd: number }[];
  } | null;
  volatilityFlag: boolean;
  emergencyFund: { currentVnd: number; targetVnd: number; isSufficient: boolean };
  leaks: { category: string; monthlyAvgVnd: number; suggestedCutVnd: number }[];
  uncategorizedReviewItems: { txId: string; amountVnd: number; date: string; memo: string }[];
  schedule: { month: string; items: CashflowScheduleItem[] } | null;
}

export interface CashflowCategoryGroup {
  direction: "INFLOW" | "OUTFLOW";
  category: string;
  currentMonthVnd: number;
  monthlyAverageVnd: number;
  transactionCount: number;
}

export interface CashflowCategoryTransaction {
  txId: string;
  date: string;
  amountVnd: number;
  memo: string;
}

type ScheduleKind = "PAYDAY" | "BILL";

export interface CashflowScheduleEntry {
  kind: ScheduleKind;
  name: string;
  amountVnd: number;
  dueDate: string;
}

export interface CashflowScheduleItem extends Omit<CashflowScheduleEntry, "dueDate"> {
  id: string;
  dueDate: string | null;
  settled: boolean | null;
  settledOn?: string | null;
  lastObservedDate: string | null;
  memo: string;
  uncertain: boolean;
}

type CashflowSetup = Cashflow | { status: "MANUAL_CASHFLOW_REQUIRED" };

type GoalAdjustment =
  | { type: "EXTEND_HORIZON"; goalId: string; newHorizonMonths: number; monthlyVnd: number }
  | { type: "REDUCE_TARGET"; goalId: string; newTargetVnd: number; monthlyVnd: number };

export type Tradeoff =
  | GoalAdjustment
  | { type: "PRIORITIZE_GOAL"; goalId: string; monthlyVnd: number }
  | { type: "ADJUST_GOALS"; adjustments: GoalAdjustment[]; monthlyVnd: number }
  | { type: "CUT_LEAKS"; cutVnd: number; monthlyVnd: number };

export interface GoalBucketAllocation {
  productId: string;
  productName: string;
  monthlyVnd: number;
}

export interface GoalAllocationBreakdown {
  goalId: string;
  title: string;
  requiredMonthlyVnd: number;
  plannedMonthlyVnd: number;
  expectedCompletionMonth: number | null;
  buckets: GoalBucketAllocation[];
}

export interface TradeoffExplanationItem {
  optionIndex: number;
  optionType: string;
  title: string;
  summary: string;
  pros: string[];
  cons: string[];
}

export interface Simulation {
  effectiveRiskLevel: number;
  riskCapReason: string | null;
  totalMonthlyRequiredVnd: number;
  safeSurplusVnd: number;
  budgetVnd: number;
  plannedMonthlyVnd: number;
  feasibility: {
    status: "FEASIBLE" | "OVER_BUDGET" | "NO_SURPLUS";
    gapVnd: number;
    options: Tradeoff[];
    suggestedSpendingCuts?: { category: string; amountVnd: number }[];
  };
  allocationsByProduct: {
    productId: string;
    name: string;
    monthlyVnd: number;
    ratio: number;
    annualReturn?: number;
    maxDrawdown12m?: number;
    liquidityDays?: number;
  }[];
  projectionSeries: {
    month: number;
    principalVnd: number;
    expectedVnd: number;
    pessimisticVnd: number;
    goalValues?: {
      goalId: string;
      title: string;
      accumulatedVnd: number;
      targetAmountVnd: number;
      progressRatio: number;
    }[];
  }[];
  goalProjections?: { goalId: string; title: string; targetAmountVnd: number; horizonMonths: number; expectedCompletionMonth: number | null }[];
  goalAllocations?: GoalAllocationBreakdown[];
  tradeoffExplanations?: TradeoffExplanationItem[];
  trace?: PlannerTrace | null;
  cashflowInputs?: Pick<Cashflow, "incomeStableVnd" | "expenseFixedVnd" | "expenseVarAvgVnd" | "safeSurplusVnd" | "emergencyFund" | "leaks"> | null;
  skipEmergencyFund?: boolean;
  monthlyBudgetOverrideVnd?: number | null;
  savedStressPlan?: SavedStressPlan | null;
  stressScheduleMonth?: number | null;
}

export interface PlannerTrace {
  toolsUsed: string[];
  policyVersion?: string | null;
  transactionIds: string[];
}

export interface Goal {
  goalId: string;
  title: string;
  targetAmountVnd: number;
  horizonMonths: number;
  existingSavingsVnd: number;
  priority?: "HIGH" | "MEDIUM" | "LOW";
  goalType?: "EMERGENCY" | "PURCHASE" | "TRAVEL" | "HOUSE" | "RETIREMENT" | "GENERAL";
}

export interface PlanOptions {
  riskLevel: number;
  skipEmergencyFund: boolean;
  monthlyBudgetOverrideVnd?: number;
}

export interface SolveInput extends PlanOptions {
  goals: Goal[];
  expectedActivePlanId: string | null;
}

export type CombineSource =
  | { kind: "draft"; goals: Goal[]; plannedMonthlyVnd: number; riskLevel: number; skipEmergencyFund: boolean }
  | { kind: "task"; previewId: string };

export interface CombinePlanInput {
  includeActivePlan: boolean;
  expectedActivePlanId: string | null;
  sources: CombineSource[];
  reviewToken?: string;
}

export interface CombinedPlan {
  goals: Goal[];
  sourceMonthlyVnd: number[];
  requestedMonthlyVnd: number;
  budgetShortfallVnd: number;
  reviewToken: string;
  plan: Extract<PlanningResult, { status: "PREVIEW" | "READY" }>;
}

export interface AllocateEfSurplusInput extends PlanOptions {
  goals: Goal[];
  targetGoalId: string;
  amountVnd?: number;
  alreadyAllocatedEfVnd?: number;
  preview?: boolean;
  expectedActivePlanId: string | null;
}

export interface AllocateEfSurplusResult {
  appliedAmountVnd: number;
  remainingEfSurplusVnd: number;
  targetGoalId: string;
  updatedGoals: Goal[];
  plan: PlanningResult;
}

type AssessmentAnswer = 1 | 2 | 3 | 4;

export interface SuitabilityInput {
  q1LossReaction: AssessmentAnswer;
  q2ReturnVolatility: AssessmentAnswer;
  q3Experience: AssessmentAnswer;
  horizonMonths?: number;
}

export interface Suitability {
  score: number;
  willingnessLevel: number;
  capacityCap: number | null;
  finalRiskLevel: number;
  label: string;
  drawdownBandHint: string;
  vetoReasons: string[];
  allowedManualLevels: number[];
  assessedOn: string;
  reviewCycleMonths: number;
}

export interface EmergencyFundInput {
  essentialMonthlyVnd: number;
  currentLiquidVnd: number;
  incomeStructure: "dual" | "single" | "variable";
  jobSearchBuffer: 0 | 1 | 2 | 3;
  obligations: "low" | "medium" | "high";
}

export interface EmergencyFundAssessment {
  targetMultiplier: number;
  riskTierKey: string;
  riskTierLabel: string;
  kpiMessage: string;
  targetVnd: number;
  currentLiquidVnd: number;
  gapVnd: number;
  cashDragMessage: string | null;
  segments: {
    key: "base_floor" | "income_structure" | "job_search_buffer" | "obligations";
    label: string;
    months: number;
  }[];
}

export interface Roadmap {
  efTargetVnd: number;
  efCurrentVnd: number;
  efGapVnd: number;
  monthlyBudgetVnd: number;
  effectiveRiskLevel: number;
  isWhatIfSimulation: boolean;
  phase1Months: number;
  transitionMonthEfVnd: number;
  transitionMonthGoalVnd: number;
  glidePathStartMonth: number | null;
  projectedGoalValueVnd: number;
  shortfallVnd: number;
  isFeasible: boolean;
  suggestedExtendedHorizonMonths: number | null;
  edgeCaseNotes: string[];
  phases: {
    phase: 1 | 2 | 3;
    name: string;
    startMonth: number;
    endMonth: number;
    monthlyContributionVnd: number;
    annualRatePct: number;
    allocations: Record<string, number>;
    note: string;
  }[];
}

export interface Optimization {
  monthlyRequiredVnd: number;
  monthlyPlannedVnd: number;
  monthlyBudgetVnd: number;
  emergencyReserveVnd: number;
  effectiveRiskLevel: number;
  optimizedAllocations: { productId: string; name: string; weight: number; monthlyVnd: number }[];
  strategies: {
    strategy: string;
    label: string;
    annualReturnPct: number;
    maxDrawdown12mPct: number;
    monthlyPlannedVnd: number;
    projectedValueVnd: number;
    pessimisticValueVnd: number;
    estimatedRedemptionTaxVnd: number;
    netProjectedValueVnd: number;
  }[];
  metrics: {
    wealthUpliftVsCashVnd: number;
    wealthUpliftVsSavingsVnd: number;
    wealthUpliftVsStaticVnd: number;
    calmarRatio: number | null;
    capitalUtilizationRatio: number;
    monthsSavedVsCash: number;
    monthlyContributionSavedVsCashVnd: number;
    pessimisticCoverageRatio: number;
  };
  certificate: {
    constraintsPassed: boolean;
    isParetoEfficient: boolean;
    evaluatedCandidates: number;
    dominatingCandidates: number;
    lpMaxAnnualReturnPct: number;
    selectedAnnualReturnPct: number;
    selectedDrawdownPct: number;
    maxDrawdownAllowedPct: number;
    optimalityGapBps: number;
    summary: string;
  };
}

interface AuthPolicy {
  tier: 1 | 2 | 3;
  tierLabel: string;
  methods: string[];
  reason: string;
}

interface Bucket {
  productId: string;
  balanceVnd: number;
}

export interface WithdrawalCapacity {
  availableNowVnd: number;
  remainingMonthlyVnd: number;
  scheduleLimitVnd: number;
  confirmedItemCount: number;
  limitingDate: string | null;
  baselineShortfallVnd: number;
  bills: { name: string; dueDate: string; amountVnd: number }[];
}

export interface GoalBucketBalance {
  productId: string;
  productName: string;
  balanceVnd: number;
}

export interface GoalProgressItem {
  goalId: string;
  title: string;
  targetAmountVnd: number;
  existingSavingsVnd: number;
  contributedVnd: number;
  totalFundedVnd: number;
  progressRatio: number;
  horizonMonths: number;
  expectedCompletionMonth: number | null;
  plannedMonthlyVnd: number;
  buckets: GoalBucketBalance[];
}

export interface BucketGoalShare {
  goalId: string;
  title: string;
  balanceVnd: number;
}

export interface BucketGoalBreakdown {
  productId: string;
  name: string;
  totalBalanceVnd: number;
  isFundGroup: boolean;
  partnerHandoffNote: string | null;
  goalShares: BucketGoalShare[];
}

export interface AdvancePeriodResponse {
  movements?: { direction: "INFLOW" | "OUTFLOW"; label: string; amountVnd: number; transactionId: string }[];
  currentPeriod: number;
  simulatedMonth: string;
  creditedVnd: number;
  newWalletBalanceVnd: number;
  newPlanId: string;
  newPlanVersion: number;
}

export interface PlannerState {
  walletBalanceVnd: number;
  withdrawalCapacity: WithdrawalCapacity | null;
  installmentProposal?: InstallmentProposal | null;
  buckets: Bucket[];
  cashflowSource: "MANUAL" | "CSV" | "PERSONA" | "WALLET" | null;
  cashflowPersonaId: string | null;
  hasWalletActivity: boolean;
  aiCategorizationGranted: boolean;
  currentPeriod?: number;
  currentPeriodContributedVnd?: number;
  postContributionSpendingVnd?: number;
  periodBudgetVnd?: number | null;
  executedPeriods?: number;
  simulatedMonth?: string | null;
  goalProgress?: GoalProgressItem[];
  bucketBreakdowns?: BucketGoalBreakdown[];
  activePlan: {
    planId: string;
    version: number;
    status: "DRAFT" | "EXECUTED";
    simulation: Simulation;
    progressRatio: number | null;
    requestedRiskLevel?: number | null;
    goals: Goal[];
  } | null;
}

interface Source {
  title: string;
  location: string;
  checkedOn: string;
}

interface Quote {
  amountVnd: number;
  description: string;
  source: Source;
}

export interface Clarification {
  status: "NEEDS_CLARIFICATION";
  clarificationId: string;
  clarificationQuestion: string;
  quickOptions: string[];
  budgetRange: { low: Quote; high: Quote } | null;
}

export interface InstallmentChange {
  goalId: string;
  title: string;
  previousVnd: number;
  proposedVnd: number;
  isProtected?: boolean;
  deltaVnd?: number;
  impactNote?: string;
}

export interface InstallmentBudgetContext {
  regularSurplusVnd: number;
  recordedPeriodBudgetVnd: number;
  additionalPlannedExpenseVnd: number;
  scenarioPeriodBudgetVnd: number;
}

export interface InstallmentProposal {
  proposalId: string;
  planId: string;
  planVersion: number;
  month: string;
  protectedGoalId: string | null;
  previousTotalVnd: number;
  proposedTotalVnd: number;
  availableNowVnd: number;
  shockAmountVnd?: number;
  impactSummary?: string;
  budgetContext?: InstallmentBudgetContext | null;
  changes: InstallmentChange[];
}

export type PlanningResult =
  | (Simulation & { status: "READY"; planId: string; aiExplanation: string })
  | (Simulation & {
    status: "PREVIEW"; aiExplanation: string; installmentProposal?: InstallmentProposal | null; previewId?: string | null;
    reviewedGoals?: Goal[] | null; reviewedActivePlanId?: string | null; reviewedRiskLevel?: number | null;
  })
  | Clarification
  | { status: "PRODUCT_QA"; aiExplanation: string; sources: Source[]; expenseCase?: Record<string, unknown> | null }
  | { status: "OUT_OF_SCOPE_REJECTED" | "PRODUCT_QA_UNAVAILABLE"; aiExplanation: string };

export interface EvolutionPreviewInput {
  planId?: string | null;
  expectedSnapshotVersion?: string | null;
  goals?: Goal[];
  riskLevel?: number;
  skipEmergencyFund?: boolean;
  monthlyBudgetOverrideVnd?: number | null;
  horizonMonths?: number;
  lockedGoalIds?: string[];
  efSoftTargetOverrideVnd?: number;
}

export interface EvolutionGateViolation {
  gateCode: string;
  firstMonth: number;
  shortfallVnd: number;
  actualVnd: number;
  thresholdVnd: number;
  messageVi: string;
}

export type EvolutionOutcome = "UNAFFECTED" | "RECOVERABLE" | "DELAYED" | "CRITICAL";

export interface EvolutionMonthlyTracePoint {
  openingAvailableCashVnd?: number | null;
  closingAvailableCashVnd?: number | null;
  actualContributionVnd?: number | null;
  unpaidExpenseVnd?: number;
  efWithdrawalVnd?: number;
  outstandingExpenseVnd?: number;
  contributionReasons?: Record<string, string>;
  monthIndex: number;
  startingLiquidVnd: number;
  incomeVnd: number;
  essentialExpenseVnd: number;
  variableExpenseVnd: number;
  unexpectedExpenseVnd: number;
  plannedContributionVnd: number;
  efBalanceVnd: number;
  efShortfallVnd: number;
  liquidCashEndVnd: number;
  goalTotalBalanceVnd: number;
}

export interface EvolutionGoalOutcome {
  principalBalanceVnd?: number | null;
  principalShortfallVnd?: number | null;
  goalId: string;
  title: string;
  originalHorizonMonths: number;
  evaluatedMonth: number;
  projectedBalanceVnd: number;
  shortfallVnd: number;
  deadlineVerified?: boolean | null;
}

export interface EvolutionScenarioEvaluation {
  scenarioId: string;
  category: "BASE" | "ADVERSE" | "OPPORTUNITY";
  source: "BASE" | "MANDATORY_RULE" | "AI" | "RULE_FALLBACK";
  titleVi: string;
  allHardGatesPassed: boolean;
  gateViolations: EvolutionGateViolation[];
  firstAffectedMonth: number | null;
  worstEfShortfallVnd: number;
  totalEfShortfallVnd: number;
  minEfBalanceVnd: number;
  totalGoalShortfallVnd: number;
  monthlyTrace: EvolutionMonthlyTracePoint[];
}

export interface EvolutionPlanEvaluation {
  scheduleId: string;
  labelVi: string;
  isBaseline: boolean;
  passedAllHardGates: boolean;
  preservesBaseGoals: boolean;
  isEligible: boolean;
  worstAdverseEfShortfallVnd: number;
  totalAdverseEfShortfallVnd: number;
  totalAdverseGoalShortfallVnd: number;
  scheduleChangeL1Vnd: number;
  firstAffectedMonth: number | null;
  worstAdverseScenarioId: string | null;
  baseEvaluation: EvolutionScenarioEvaluation;
  adverseEvaluations: EvolutionScenarioEvaluation[];
}

export interface EvolutionOpportunityResult {
  scenarioId: string;
  titleVi: string;
  source: "BASE" | "MANDATORY_RULE" | "AI" | "RULE_FALLBACK";
  evidenceStatus: "CONFIRMED" | "HYPOTHESIS" | "ASSUMED";
  evidenceIds: string[];
  conditionVi: string;
  confirmationPromptVi: string | null;
  extraSafeContributionVnd: number;
  monthsSaved: number;
  targetGoalTitle?: string | null;
  eventAmountVnd?: number;
  eventStartMonth?: number;
  originalCompletionMonth?: number | null;
  acceleratedCompletionMonth?: number | null;
  actionableSummaryVi?: string;
  evaluation: EvolutionScenarioEvaluation;
}

export interface EvolutionPhasedSummary {
  phaseOneMonths: number;
  phaseOneMonthlyVnd: number;
  phaseTwoMonthlyVnd: number;
  descriptionVi: string;
}

export interface StressScenarioResult {
  outcomeStatus?: EvolutionOutcome | null;
  unpaidExpenseVnd?: number;
  goalShortfallVnd?: number;
  scenarioId: string;
  group: "INCOME" | "UNEXPECTED" | "FIXED_COST" | "SEASONAL";
  titleVi: string;
  source: "BASE" | "MANDATORY_RULE" | "AI" | "RULE_FALLBACK";
  startMonth: number;
  magnitudeBand: "LOW" | "MEDIUM" | "HIGH";
  whyRelevantVi: string;
  eventSummaryVi: string;
  impactSummaryVi: string;
  passed: boolean;
  minEfBalanceVnd: number;
  efDeficitVnd: number;
  firstFailMonth: number | null;
  monthlyTrace: EvolutionMonthlyTracePoint[];
}

export interface SelectedScenarioInput {
  scenarioId: string;
  startMonth: number;
  magnitudeBand: "LOW" | "MEDIUM" | "HIGH";
  titleVi?: string | null;
}

export interface EvolutionRecalculateInput extends EvolutionPreviewInput {
  selectedScenarios: SelectedScenarioInput[];
}

export interface EvolutionApplyInput extends EvolutionRecalculateInput {
  expectedSnapshotVersion: string;
  expectedRecommendationVersion: string;
}

export interface PhasedSchedulePhase {
  phaseLabelVi: string;
  startMonth: number;
  endMonth: number;
  efMonthlyVnd: number;
  goalMonthlyVnd: number;
  totalMonthlyVnd: number;
  noteVi: string;
}

export interface MonthlySchedulePoint {
  monthIndex: number;
  efContributionVnd: number;
  goalContributionVnd: number;
  totalContributionVnd: number;
  efBalanceBaseVnd: number;
  goalBalanceBaseVnd: number;
}

export interface SavedStressPlan {
  adaptivePolicy: "KEEP" | "ADAPT" | "RECOVER" | "RESERVE";
  summaryVi: string;
  scenarioSummariesVi: string[];
  monthlySchedule: MonthlySchedulePoint[];
  residualRisks: string[];
  startPeriod?: number | null;
}

export interface ScenarioComparisonItem {
  baselineOutcomeStatus?: EvolutionOutcome | null;
  outcomeStatus?: EvolutionOutcome | null;
  unpaidExpenseVnd?: number;
  goalShortfallVnd?: number;
  recoveredTotalVnd?: number;
  recoveryMonths?: number | null;
  scenarioId: string;
  titleVi: string;
  eventSummaryVi: string;
  baselineMinEfVnd: number;
  safeMinEfVnd: number;
  baselinePassed: boolean;
  safePassed: boolean;
  baselineTrace: EvolutionMonthlyTracePoint[];
  safeTrace: EvolutionMonthlyTracePoint[];
}

export interface EvolutionRecalculateResult {
  recommendationVersion?: string | null;
  adaptivePolicy?: "KEEP" | "ADAPT" | "RECOVER" | "RESERVE" | null;
  recommendedAdditionalEfVnd?: number;
  baseApplicable?: boolean;
  baselineInfeasible?: boolean;
  residualRisks?: string[];
  baseGoalOutcomes?: EvolutionGoalOutcome[];
  status: "adjusted" | "already_safe" | "partial_coverage";
  previewOnly: true;
  snapshotVersion: string;
  summaryVi: string;
  efNeededVnd: number;
  efTargetAfterBuildVnd: number;
  efBuildMonths: number;
  horizonDeltaMonths: number;
  adjustedGoals: Goal[];
  phaseSummaries: PhasedSchedulePhase[];
  monthlySchedule: MonthlySchedulePoint[];
  scenarioComparisons: ScenarioComparisonItem[];
  partialCoverageNoteVi?: string | null;
  candidatesEvaluated?: number;
  simulationsRun?: number;
}

export interface EvolutionResult {
  status: "recommended" | "unchanged" | "review_required" | "unavailable";
  previewOnly: true;
  snapshotVersion: string;
  configVersion: string;
  policyVersion: string;
  horizonMonths: number;
  stopCode: string;
  roundsCompleted: number;
  llmCallsUsed: number;
  candidatesEvaluated: number;
  simulationsRun: number;
  fallbackUsed: boolean;
  aiEnabled: boolean;
  reasonCode: string;
  summaryVi: string;
  efSoftTargetVnd?: number;
  whatChangedVi?: string[];
  benefitVi?: string | null;
  disclaimersVi: string[];
  stressScenarios?: StressScenarioResult[];
  recommendedPhasedSummary: EvolutionPhasedSummary | null;
  baselineEvaluation: EvolutionPlanEvaluation | null;
  recommendedEvaluation: EvolutionPlanEvaluation | null;
  comparisonDeltas: {
    worstEfShortfallReductionVnd: number;
    totalEfShortfallReductionVnd: number;
    adverseGoalShortfallReductionVnd: number;
    firstMonthContributionDeltaVnd: number;
    monthlyResolutionNoteVi: string;
  } | null;
  opportunities: EvolutionOpportunityResult[];
  trace: PlannerTrace;
}

export interface ChatState {
  preview?: Extract<PlanningResult, { status: "PREVIEW" }> | null;
  messages: { role: "USER" | "ASSISTANT"; content: string }[];
  clarification: Clarification | null;
}

interface Transfer {
  productId: string;
  amountVnd: number;
}

export interface Draft {
  surplusMode?: "reserve" | "accelerate" | null;
  extraAllocations?: { goalId: string; title: string; amountVnd: number }[];
  draftId: string;
  planId: string;
  planVersion: number;
  totalVnd: number;
  proposalId?: string | null;
  transfers: Transfer[];
}

interface Receipt {
  draftId: string;
  debitedWalletVnd: number;
  newWalletBalanceVnd: number;
  transactions: (Transfer & { transactionId: string })[];
  updatedBuckets: Bucket[];
  trace?: PlannerTrace | null;
}

export function newIdentifier() {
  return Array.from(crypto.getRandomValues(new Uint8Array(16)), (byte) => byte.toString(16).padStart(2, "0")).join("");
}

const sessionKey = "piggy.planner.session";
// A planner turn can spend up to 90 seconds on extraction and source lookup.
const chatTimeoutMs = 125_000;

export function plannerSession() {
  const saved = localStorage.getItem(sessionKey);
  if (saved) return saved;
  return resetPlannerSession();
}

const newSessionFlagKey = (id: string) => `piggy.sessionNew:${id}`;

export function resetPlannerSession(configuredId?: string) {
  const id = configuredId ?? newIdentifier();
  localStorage.setItem(sessionKey, id);
  if (typeof window !== "undefined") {
    if (configuredId) sessionStorage.removeItem(newSessionFlagKey(id));
    else sessionStorage.setItem(newSessionFlagKey(id), "1");
  }
  return id;
}

export function plannerApi(sessionId: string) {
  const base = `/planner/sessions/${encodeURIComponent(sessionId)}`;
  const plan = (id: string) => `/plan/${encodeURIComponent(id)}`;
  const markSessionActive = () => {
    if (typeof window !== "undefined") {
      sessionStorage.removeItem(newSessionFlagKey(sessionId));
    }
  };
  return {
    state: async (includeWithdrawalCapacity = false) => {
      if (typeof window !== "undefined" && sessionStorage.getItem(newSessionFlagKey(sessionId)) === "1") {
        return null;
      }
      try {
        const res = await request<PlannerState>("GET", base + "/state", {
          query: { includeWithdrawalCapacity: includeWithdrawalCapacity || undefined },
        });
        markSessionActive();
        return res;
      } catch (error) {
        if (error instanceof ApiError && error.status === 404) return null;
        throw error;
      }
    },
    configure: async (body: CashflowSource) => {
      const res = await request<CashflowSetup>("POST", base + "/cashflow/analyze", { body });
      markSessionActive();
      return res;
    },
    personas: () => request<{
      personaId: string; name: string; monthlyIncomeVnd: number[];
      fixedExpenseVnd: number; initialEmergencyFundVnd: number;
    }[]>("GET", "/planner/personas"),
    revokeConsent: () => request<CashflowSetup>("DELETE", base + "/cashflow/consent"),
    revokeAiConsent: () => request<void>("DELETE", base + "/cashflow/ai-consent"),
    importCsv: async (csv: string, aiCategorizationGranted: boolean) => {
      const res = await request<CashflowSetup>("POST", base + "/cashflow/import-csv", {
        csv, query: { consentGranted: true, aiCategorizationGranted },
      });
      markSessionActive();
      return res;
    },
    cashflow: () => request<Cashflow>("POST", base + "/cashflow/refresh"),
    categoryTransactions: ({ direction, category }: CashflowCategoryGroup, offset: number) =>
      request<{
        transactions: CashflowCategoryTransaction[];
        totalCount: number;
      }>("GET", base + `/cashflow/categories/${direction}/${encodeURIComponent(category)}`, {
        query: { offset },
      }),
    updateOneOff: (transactionId: string, oneOff: boolean) =>
      request<Cashflow>("PUT", base + "/cashflow/one-off", { body: { transactionId, oneOff } }),
    reviewCashflow: (transactionId: string, category?: string, amountVnd?: number) =>
      request<Cashflow>("PUT", base + "/cashflow/review", { body: { transactionId, category, amountVnd } }),
    updateSchedule: (body: {
      month: string;
      itemId?: string;
      newItemId?: string;
      entry: CashflowScheduleEntry | null;
    }) => request<Cashflow>("PUT", base + "/cashflow/schedule", { body }),
    chat: () => request<ChatState>("GET", base + "/chat"),
    generate: (body: { rawText: string; preview: boolean; clarificationId?: string; riskLevel: number; riskLevelExplicit?: boolean; skipEmergencyFund?: boolean; reviewedPreviewId?: string }, applyChanges: boolean) =>
      commandRequest<PlanningResult>(sessionId, base + "/plan/generate", { body, query: { applyChanges }, timeoutMs: chatTimeoutMs }),
    solve: (input: SolveInput, preview: boolean) =>
      request<PlanningResult>("POST", base + "/plan/solve", { body: { ...input, preview } }),
    combineSources: () => request<{ previewId: string; title: string }[]>("GET", base + "/plan/combine-sources"),
    combine: (input: CombinePlanInput) =>
      request<CombinedPlan>("POST", base + "/plan/combine", { body: input }),
    allocateEfSurplus: (input: AllocateEfSurplusInput) =>
      request<AllocateEfSurplusResult>("POST", base + "/plan/allocate-ef-surplus", { body: input }),
    suitability: () => request<Suitability | null>("GET", base + "/suitability"),
    assessSuitability: (input: SuitabilityInput) => request<Suitability>("POST", "/planner/suitability/assess", {
      body: { ...input, sessionId },
    }),
    assessEmergencyFund: (input: EmergencyFundInput) =>
      request<EmergencyFundAssessment>("POST", "/planner/emergency-fund/assess", { body: { ...input, sessionId } }),
    roadmap: (goal: Goal, { riskLevel, skipEmergencyFund, monthlyBudgetOverrideVnd }: PlanOptions) =>
      request<Roadmap>("POST", base + "/plan/roadmap", {
        body: { goal, riskLevel, skipEmergencyFund, monthlyBudgetVnd: monthlyBudgetOverrideVnd },
      }),
    optimize: (goal: Goal, options: PlanOptions) =>
      request<Optimization>("POST", base + "/plan/optimize", {
        body: { goal, ...options, includeGlidePath: true },
      }),
    evolvePreview: (input: EvolutionPreviewInput) =>
      request<EvolutionResult>("POST", base + "/plan/evolve-preview", {
        body: input,
        timeoutMs: 25_000,
      }),
    evolveRecalculate: (input: EvolutionRecalculateInput) =>
      request<EvolutionRecalculateResult>("POST", base + "/plan/evolve-recalculate", {
        body: input,
        timeoutMs: 15_000,
      }),
    applyStressPlan: (input: EvolutionApplyInput) =>
      request<Extract<PlanningResult, { status: "READY" }>>("POST", base + "/plan/evolve-apply", {
        body: input,
        timeoutMs: 25_000,
      }),
    simulate: (direction: "INFLOW" | "OUTFLOW", amountVnd: number, memo: string, oneOff?: boolean) =>
      simulateWithReceipt<{ updatedCashflow: Cashflow; newWalletBalanceVnd: number; trace?: PlannerTrace | null; installmentProposal?: InstallmentProposal | null }>(sessionId, base + "/sandbox/transactions/simulate",
        { direction, amountVnd, memo, oneOff: direction === "OUTFLOW" ? oneOff : undefined }),
    draft: (planId: string, proposalId?: string, surplusMode: "reserve" | "accelerate" = "reserve") =>
      request<Draft>("POST", base + plan(planId) + "/execution-draft", { query: { proposalId, surplusMode } }),
    authPolicy: (draft: Draft) => request<AuthPolicy>("POST", "/planner/auth-policy/evaluate", {
      body: {
        sessionId, amountVnd: draft.totalVnd,
        destinationType: draft.transfers.some(({ productId }) => productId.startsWith("QUY_"))
          ? "FUND_PURCHASE" : "INTERNAL_OWN",
      },
    }),
    execute: (draft: Draft) => request<Receipt>("POST", base + plan(draft.planId) + "/execute", {
      body: { draftId: draft.draftId, confirm: true },
    }),
    advancePeriod: () => request<AdvancePeriodResponse>("POST", base + "/sandbox/advance-period"),
    applyShockV2: (proposalId?: string) =>
      request<PlanningResult>("POST", base + "/plan/apply-shock-v2", {
        body: { proposalId: proposalId ?? null },
      }),
  };
}
