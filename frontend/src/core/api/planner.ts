import { ApiError, request } from "./client";

export const plannerMode = process.env.NEXT_PUBLIC_API_MODE !== "mock";

export const personas = [
  { id: "minh_anh", name: "Minh Anh" },
  { id: "tuan_kiet", name: "Tuấn Kiệt" },
  { id: "thao_vy", name: "Thảo Vy" },
];

export const productNames: Record<string, string> = {
  TUI_THAN_TAI: "Túi Thần Tài (Hợp tác kinh doanh Finsight · Không BHTG)",
  TIET_KIEM_NGAN: "Tiết kiệm trực tuyến 1–3 tháng",
  TIET_KIEM_6M: "Tiết kiệm 6–12 tháng",
  QUY_TRAI_PHIEU: "Nhóm quỹ trái phiếu mở",
  QUY_CAN_BANG: "Nhóm quỹ cân bằng mở",
  QUY_CO_PHIEU: "Nhóm quỹ cổ phiếu mở",
};

interface ManualCashflow {
  incomeStableVnd: number;
  expenseFixedVnd: number;
  expenseVarAvgVnd: number;
}

interface CashflowSource {
  consentGranted: boolean;
  personaId?: string;
  manualCashflow?: ManualCashflow;
}

export interface Cashflow extends ManualCashflow {
  safeSurplusVnd: number;
  sourceKind?: "MANUAL" | "HISTORY";
  oneOffExpenseVnd?: number;
  regularSafeSurplusVnd?: number | null;
  expenseTransactions?: { txId: string; amountVnd: number; date: string; memo: string; category: string; oneOff: boolean }[];
  volatilityFlag: boolean;
  emergencyFund: { currentVnd: number; targetVnd: number; isSufficient: boolean };
  leaks: { category: string; monthlyAvgVnd: number; suggestedCutVnd: number }[];
  uncategorizedReviewItems: { txId: string; amountVnd: number; date: string; memo: string }[];
}

type CashflowSetup = Cashflow | { status: "MANUAL_CASHFLOW_REQUIRED" };

type Tradeoff =
  | { type: "EXTEND_HORIZON"; goalId: string; newHorizonMonths: number; monthlyVnd: number }
  | { type: "REDUCE_TARGET"; goalId: string; newTargetVnd: number; monthlyVnd: number }
  | { type: "CUT_LEAKS"; cutVnd: number; monthlyVnd: number };

export interface Simulation {
  fundingSchedule?: { currentMonth: string; subsequentBudgetVnd: number; subsequentPlannedVnd: number;
    goals: { goalId: string; currentVnd: number; subsequentMonthlyVnd: number; horizonMonths: number;
      targetVnd: number; expectedAtDeadlineVnd: number }[]; assumption: string } | null;
  effectiveRiskLevel: number;
  riskCapReason: string | null;
  totalMonthlyRequiredVnd: number;
  safeSurplusVnd: number;
  budgetVnd: number;
  plannedMonthlyVnd: number;
  feasibility: { status: "FEASIBLE" | "OVER_BUDGET" | "NO_SURPLUS"; gapVnd: number; options: Tradeoff[] };
  allocationsByProduct: { productId: string; name: string; monthlyVnd: number; ratio: number }[];
  projectionSeries: { month: number; principalVnd: number; expectedVnd: number; pessimisticVnd: number }[];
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
  riskLevelExplicit?: boolean;
  skipEmergencyFund: boolean;
  monthlyBudgetOverrideVnd?: number;
}

export interface SolveInput extends PlanOptions {
  goals: Goal[];
  expectedActivePlanId: string | null;
}

type AssessmentAnswer = 1 | 2 | 3 | 4;

export interface SuitabilityInput {
  q1LossReaction: AssessmentAnswer;
  q2ReturnVolatility: AssessmentAnswer;
  q3Experience: AssessmentAnswer;
  horizonMonths: number;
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
  fundingSchedule?: { currentMonth: string; subsequentBudgetVnd: number; subsequentPlannedVnd: number;
    goals: { goalId: string; currentVnd: number; subsequentMonthlyVnd: number; horizonMonths: number;
      targetVnd: number; expectedAtDeadlineVnd: number }[]; assumption: string } | null;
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
  fundingSchedule?: { currentMonth: string; subsequentBudgetVnd: number; subsequentPlannedVnd: number;
    goals: { goalId: string; currentVnd: number; subsequentMonthlyVnd: number; horizonMonths: number;
      targetVnd: number; expectedAtDeadlineVnd: number }[]; assumption: string } | null;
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

export interface PlanReview {
  reviewId: string; planId: string; planVersion: number; protectedGoalIds: string[];
  previousMonthlyVnd: number; currentSafeSurplusVnd: number; protectionSatisfied: boolean;
  explanation: string; canConfirm: boolean; requiresUserConfirm: true;
  options: { optionId: string; title: string; explanation: string; available: boolean;
    conditional: boolean; additionalMonthlyVnd: number; simulation: Simulation | null;
    changes: { goalId: string; title: string; protected: boolean;
      targetBeforeVnd: number; targetAfterVnd: number; horizonBeforeMonths: number; horizonAfterMonths: number;
      monthlyBeforeVnd: number; monthlyAfterVnd: number; subsequentMonthlyVnd?: number | null }[] }[];
}

export interface PlannerState {
  protectedGoalIds?: string[];
  planReview?: PlanReview | null;
  walletBalanceVnd: number;
  buckets: Bucket[];
  activePlan: {
    planId: string;
    version: number;
    status: "DRAFT" | "EXECUTED";
    simulation: Simulation;
    progressRatio: number | null;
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

export type PlanningResult =
  | (Simulation & { status: "READY"; planId: string; aiExplanation: string })
  | (Simulation & { status: "PREVIEW"; aiExplanation: string })
  | Clarification
  | { status: "PRODUCT_QA"; aiExplanation: string; sources: Source[]; planReview?: PlanReview | null }
  | { status: "OUT_OF_SCOPE_REJECTED" | "PRODUCT_QA_UNAVAILABLE"; aiExplanation: string };

export interface ChatState {
  messages: { role: "USER" | "ASSISTANT"; content: string }[];
  clarification: Clarification | null;
}

interface Transfer {
  productId: string;
  amountVnd: number;
}

export interface Draft {
  draftId: string;
  planId: string;
  planVersion: number;
  totalVnd: number;
  transfers: Transfer[];
}

interface Receipt {
  draftId: string;
  debitedWalletVnd: number;
  newWalletBalanceVnd: number;
  transactions: (Transfer & { transactionId: string })[];
  updatedBuckets: Bucket[];
}

export function newIdentifier() {
  return Array.from(crypto.getRandomValues(new Uint8Array(16)), (byte) => byte.toString(16).padStart(2, "0")).join("");
}

const sessionKey = "piggy.planner.session";
// A planner turn can spend up to 90 seconds on extraction and source lookup.
const chatTimeoutMs = 95_000;

export function plannerSession() {
  const saved = localStorage.getItem(sessionKey);
  if (saved) return saved;
  return resetPlannerSession();
}

export function resetPlannerSession() {
  const id = newIdentifier();
  localStorage.setItem(sessionKey, id);
  return id;
}

export function plannerApi(sessionId: string) {
  const base = `/planner/sessions/${encodeURIComponent(sessionId)}`;
  const plan = (id: string) => `/plan/${encodeURIComponent(id)}`;
  return {
    state: async () => {
      try {
        return await request<PlannerState>("GET", base + "/state");
      } catch (error) {
        if (error instanceof ApiError && error.status === 404) return null;
        throw error;
      }
    },
    configure: (body: CashflowSource) =>
      request<CashflowSetup>("POST", base + "/cashflow/analyze", { body }),
    revokeConsent: () => request<CashflowSetup>("DELETE", base + "/cashflow/consent"),
    importCsv: (csv: string) => request<CashflowSetup>("POST", base + "/cashflow/import-csv", {
      csv, query: { consentGranted: true },
    }),
    cashflow: () => request<Cashflow>("POST", base + "/cashflow/refresh"),
    chat: () => request<ChatState>("GET", base + "/chat"),
    generate: (body: { rawText: string; preview: boolean; clarificationId?: string; riskLevel: number; riskLevelExplicit?: boolean; monthlyBudgetOverrideVnd?: number }, applyChanges: boolean) =>
      request<PlanningResult>("POST", base + "/plan/generate", { body, query: { applyChanges }, timeoutMs: chatTimeoutMs }),
    solve: ({ goals, expectedActivePlanId, riskLevel, skipEmergencyFund, monthlyBudgetOverrideVnd }: SolveInput, preview: boolean) =>
      request<PlanningResult>("POST", base + "/plan/solve", { body: { goals, expectedActivePlanId, riskLevel, skipEmergencyFund, monthlyBudgetOverrideVnd, preview } }),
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
    optimize: (goal: Goal, { riskLevel, skipEmergencyFund, monthlyBudgetOverrideVnd }: PlanOptions) =>
      request<Optimization>("POST", base + "/plan/optimize", {
        body: { goal, riskLevel, skipEmergencyFund, monthlyBudgetOverrideVnd, includeGlidePath: true },
      }),
    review: (protectedGoalIds?: string[]) => request<PlanReview | null>("POST", base + "/plan/review", { body: { protectedGoalIds } }),
    confirmReview: (reviewId: string, optionId: string) => request<PlanningResult>("POST", base + "/plan/review/" + reviewId + "/confirm", { body: { optionId, confirm: true } }),
    classifyExpense: (txId: string, oneOff: boolean, protectedGoalIds?: string[]) =>
      request<{ updatedCashflow: Cashflow; newWalletBalanceVnd: number; agentAlert: string; planReview?: PlanReview | null }>("POST", base + "/cashflow/transactions/" + encodeURIComponent(txId) + "/treatment", {
        body: { oneOff, confirm: true, protectedGoalIds },
      }),
    simulate: (direction: "INFLOW" | "OUTFLOW", amountVnd: number, memo: string, protectedGoalIds?: string[], oneOff = false, requestId?: string) =>
      request<{ updatedCashflow: Cashflow; newWalletBalanceVnd: number; agentAlert: string; planReview?: PlanReview | null }>("POST", base + "/sandbox/transactions/simulate", {
        body: { direction, amountVnd, memo, protectedGoalIds, oneOff, requestId },
      }),
    draft: (planId: string) => request<Draft>("POST", base + plan(planId) + "/execution-draft"),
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
  };
}
