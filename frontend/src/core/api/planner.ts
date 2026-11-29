import { ApiError, request } from "./client";

export const plannerMode = process.env.NEXT_PUBLIC_API_MODE !== "mock";

export const personas = [
  { id: "minh_anh", name: "Minh Anh" },
  { id: "tuan_kiet", name: "Tuấn Kiệt" },
  { id: "thao_vy", name: "Thảo Vy" },
];

export const productNames: Record<string, string> = {
  TUI_THAN_TAI: "Túi Thần Tài",
  TIET_KIEM_NGAN: "Tiết kiệm ngắn hạn",
  TIET_KIEM_6M: "Tiết kiệm 6–12 tháng",
  QUY_TRAI_PHIEU: "Quỹ trái phiếu",
  QUY_CAN_BANG: "Quỹ cân bằng",
  QUY_CO_PHIEU: "Quỹ cổ phiếu",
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
  volatilityFlag: boolean;
  emergencyFund: { currentVnd: number; targetVnd: number; isSufficient: boolean };
  leaks: { category: string; monthlyAvgVnd: number; suggestedCutVnd: number }[];
  uncategorizedReviewItems: { txId: string; amountVnd: number; date: string; memo: string }[];
}

type Tradeoff =
  | { type: "EXTEND_HORIZON"; goalId: string; newHorizonMonths: number; monthlyVnd: number }
  | { type: "REDUCE_TARGET"; goalId: string; newTargetVnd: number; monthlyVnd: number }
  | { type: "CUT_LEAKS"; cutVnd: number; monthlyVnd: number };

export interface Simulation {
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
}

export interface SolveInput {
  goals: Goal[];
  riskLevel: number;
  expectedActivePlanId: string | null;
}

interface Bucket {
  productId: string;
  balanceVnd: number;
}

export interface PlannerState {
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
  | { status: "PRODUCT_QA"; aiExplanation: string; sources: Source[] }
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
      request<Cashflow | { status: "MANUAL_CASHFLOW_REQUIRED" }>("POST", base + "/cashflow/analyze", { body }),
    cashflow: () => request<Cashflow>("POST", base + "/cashflow/refresh"),
    chat: () => request<ChatState>("GET", base + "/chat"),
    generate: (body: { rawText: string; preview: boolean; clarificationId?: string; riskLevel: number }, applyChanges: boolean) =>
      request<PlanningResult>("POST", base + "/plan/generate", { body, query: { applyChanges }, timeoutMs: chatTimeoutMs }),
    solve: (input: SolveInput, preview: boolean) =>
      request<PlanningResult>("POST", base + "/plan/solve", { body: { ...input, preview } }),
    simulate: (direction: "INFLOW" | "OUTFLOW", amountVnd: number, memo: string) =>
      request<{ updatedCashflow: Cashflow; newWalletBalanceVnd: number }>("POST", base + "/sandbox/transactions/simulate", {
        body: { direction, amountVnd, memo },
      }),
    draft: (planId: string) => request<Draft>("POST", base + plan(planId) + "/execution-draft"),
    execute: (draft: Draft) => request<Receipt>("POST", base + plan(draft.planId) + "/execute", {
      body: { draftId: draft.draftId, confirm: true },
    }),
  };
}
