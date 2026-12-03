import { ApiError, request } from "./client";
import { commandRequest } from "./command-retry";

export interface ExpenseTerms {
  planAdjustmentRequested?: boolean;
  deferred?: boolean;
  amountVnd: number;
  dueDate: string;
  walletFloorVnd: number;
  reserveFloorVnd: number;
  allowReserve: boolean;
  protectedBillIds: string[];
  keepCurrentContributions: boolean;
  futureBudgetCapVnd: number | null;
  flexibleGoalId: string | null;
  periods: number;
}

interface GoalOutcome {
  goalId: string;
  title: string;
  nextVnd: number;
  contributedVnd: number;
  completionPeriod: number | null;
}

export interface BudgetScenario {
  goals: GoalOutcome[];
  nextRefillVnd: number;
  refillVnd: number;
  outstandingVnd: number;
  refillCompletionPeriod: number | null;
}

export interface DueBill {
  id: string;
  name: string;
  amountVnd: number;
  dueDate: string;
}

export interface FundingScheduleEvent {
  id: string;
  name: string;
  kind: "BILL" | "PAYDAY";
  amountVnd: number;
  dueDate: string | null;
  recordedOn: string | null;
  status: "POSTED" | "EXPECTED" | "OVERDUE" | "UNVERIFIED";
}

export interface ExpenseAlternative {
  allowReserve: boolean;
  status: "FEASIBLE" | "SHORTFALL" | "NEEDS_INPUT";
  fromWalletVnd: number;
  fromReserveVnd: number;
  missingVnd: number;
  walletAfterPaymentVnd: number | null;
  reserveAfterVnd: number;
  triggersRiskLock: boolean;
  planGapVnd?: number;
  goalDelayPeriods?: number | null;
  refillPeriods?: number | null;
}

export interface ExpenseContextView {
  usedTransactionHistory: boolean;
  today: string;
  walletVnd: number;
  availableTodayVnd: number | null;
  reserveVnd: number;
  efTargetVnd: number;
  bills: DueBill[];
  goals: { goalId: string; title: string; remainingVnd: number; monthlyVnd: number }[];
  hasActivePlan: boolean;
  scheduleReady: boolean;
  scheduleWarnings: string[];
  scheduleEvents?: FundingScheduleEvent[];
}

export interface ExpenseView {
  caseId: string;
  actuallyRefilledVnd: number;
  revision: number;
  requiresRefresh?: boolean;
  terms: ExpenseTerms;
  review: {
    planId?: string | null;
    planVersion?: number | null;
    longTermMonthlyVnd?: number;
    planPreview?: ExpensePlanPreview | null;
    today: string;
    scheduleNeedsConfirmation?: boolean;
    walletVnd: number;
    reserveVnd: number;
    efTargetVnd?: number;
    goals: { goalId: string; title: string }[];
    currentGoals: { goalId: string; title: string; plannedVnd: number; afterVnd: number | null }[];
    currentCommittedVnd: number;
    currentCapacityAfterVnd: number;
    currentCommitmentGapVnd: number;
    triggersRiskLock?: boolean;
    riskLockWarning?: string | null;
    alternatives?: {
      keepReserve: ExpenseAlternative;
      useReserve: ExpenseAlternative;
    } | null;
    groundedSummary?: string;
    funding: {
      status: "FEASIBLE" | "SHORTFALL" | "NEEDS_INPUT";
      questions: string[];
      bills: DueBill[];
      walletCapacityVnd: number;
      fromWalletVnd: number;
      fromReserveVnd: number;
      reserveAfterVnd: number;
      availableAfterPaymentVnd: number | null;
      walletAfterPaymentVnd: number | null;
      missingVnd: number;
      baselineShortfallVnd: number;
      scheduleEvents?: FundingScheduleEvent[];
      dependsOnExpectedIncome?: boolean;
      limitingDate?: string | null;
    };
    earlierRefillVnd: number;
    recovery: {
      budgetVnd: number;
      periods: number;
      commitmentGapVnd: number;
      keep: BudgetScenario | null;
      refillFirst: BudgetScenario | null;
      note: string;
    } | null;
  };
  receipt: { expenseTxId: string; paidVnd: number; reserveUsedVnd: number; walletAfterVnd: number; availableAfterVnd?: number | null; reserveAfterVnd: number } | null;
}

export interface ExpensePlanPreview {
  planId: string;
  planVersion: number;
  previousMonthlyVnd: number;
  currentMonthlyVnd: number;
  currentBudgetVnd: number;
  alreadyContributedVnd: number;
  protectedGoalId: string | null;
  changes: { goalId: string; title: string; previousVnd: number; proposedVnd: number; isProtected: boolean }[];
  nextMonthlyVnd: number | null;
  nextChanges: { goalId: string; title: string; previousVnd: number; proposedVnd: number }[];
  nextStatus: string;
  effectiveRiskLevel: number;
  assumptions: string;
}

export function hasDifferentExpenseSources(alternatives: ExpenseView["review"]["alternatives"]) {
  if (!alternatives) return false;
  return alternatives.keepReserve.fromWalletVnd !== alternatives.useReserve.fromWalletVnd
    || alternatives.keepReserve.fromReserveVnd !== alternatives.useReserve.fromReserveVnd;
}

export interface Suggestion {
  amountVnd: number | null;
  dueDate: string | null;
  protectedQuote: string | null;
  event: "PROPOSED" | "PAID" | "UNCLEAR";
  usedModel: boolean;
  allowReserve?: boolean | null;
  matchedBillIds?: string[];
  ambiguousBillIds?: string[];
  matchedFlexibleGoalId?: string | null;
}

export function expenseApi(sessionId: string) {
  const base = `/planner/sessions/${encodeURIComponent(sessionId)}/expense-cases`;
  const url = (id: string) => base + "/" + encodeURIComponent(id);
  const read = (id: string) => request<ExpenseView>("GET", url(id));
  return {
    context: () => request<ExpenseContextView>("GET", base + "/context"),
    recovery: (id: string) => request<NonNullable<ExpenseView["review"]["recovery"]>>("GET", url(id) + "/recovery"),
    read,
    suggest: (text: string) => request<Suggestion>("POST", base + "/interpret", { body: { text } }),
    preview: (terms: ExpenseTerms, old: ExpenseView | null) =>
      old ? request<ExpenseView>("PUT", url(old.caseId), { body: { terms, expectedRevision: old.revision } })
        : commandRequest<ExpenseView>(sessionId, base, { body: terms }),
    confirm: async (view: ExpenseView) => {
      if (view.requiresRefresh) return view;
      try {
        return await request<ExpenseView>("POST", url(view.caseId) + "/confirm",
          { body: { confirm: true, expectedRevision: view.revision } });
      } catch (error) {
        if (!(error instanceof ApiError) || error.status !== 409) throw error;
        const current = await read(view.caseId);
        if (current.requiresRefresh || current.receipt || current.revision !== view.revision) return current;
        throw error;
      }
    },
    planPreview: (view: ExpenseView) => request<ExpenseView>("POST", url(view.caseId) + "/plan-preview",
      { body: { expectedRevision: view.revision } }),
  };
}
