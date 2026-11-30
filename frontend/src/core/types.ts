/**
 * Kiểu dữ liệu dùng chung giữa UI và backend FastAPI.
 * Mọi số tiền là số nguyên VND. Mọi tỷ lệ là số thập phân (0.098 = 9,8%) trừ khi ghi rõ.
 * File này giống hệt ở bản web và bản mobile (src/core) — sửa ở một bản thì chép sang bản kia.
 */

export type Vnd = number;

/* ---------- Ví & trang chủ ---------- */
export interface WalletSummary {
  displayName: string;
  balance: Vnd;
  recent: { label: string; amount: Vnd }[];
  piggyNudge: { message: string } | null;
}

/* ---------- Đồng ý dữ liệu (US1.01) ---------- */
export interface ConsentState {
  readTransactions: boolean; // mục (1)
  shareAggregatesWithAi: boolean; // mục (2)
}

/* ---------- Nguồn dữ liệu (US1.02 · US1.03) ---------- */
export type DataSourceMode = "wallet" | "sample" | "manual";

export interface SampleProfile {
  id: string;
  initial: string;
  name: string;
  role: string;
  incomeLine: string;
  baseSurplusLine: string;
  emergencyLine: string;
  riskLine: string;
}

export interface ManualEstimateInput {
  monthlyIncome: Vnd;
  fixedSpend: Vnd;
  flexibleSpend: Vnd;
}

export interface ManualEstimateResult {
  baseSurplus: Vnd; // đã làm tròn xuống; có thể ≤ 0
  hasSafeSurplus: boolean;
  essentialSeed: Vnd; // E khởi tạo = chi cố định
}

/* ---------- Dòng tiền (US2.02) ---------- */
export interface MonthFlow {
  id: string;
  label: string; // "Tháng 9"
  income: Vnd;
  spend: Vnd;
  shock: Vnd;
}

export interface CashflowRow {
  label: string;
  note?: string;
  amount: Vnd;
  emphasis?: boolean;
}

export interface CashflowSummary {
  baseSurplus: Vnd;
  periodSurplus: Vnd;
  shockNote: string | null;
  months: MonthFlow[];
  rows: CashflowRow[];
  needsReviewCount: number;
  baseFormula: string[];
  periodFormula: string[];
}

export type SpendGroup = "fixed" | "flex" | "shock";

export interface SpendItem {
  id: string;
  name: string;
  amount: Vnd;
  group: SpendGroup;
}

export interface IncomeMonth {
  id: string;
  label: string;
  amount: Vnd;
  note?: string;
}

export interface CashflowBreakdown {
  months: IncomeMonth[];
  items: SpendItem[];
}

export interface CashflowRecalc {
  medianIncome: Vnd;
  medianMonthId: string;
  sums: Record<SpendGroup, Vnd>;
  baseSurplus: Vnd;
  periodSurplus: Vnd;
}

/* ---------- Mục tiêu (US3.01 · US3.02) ---------- */
export interface GoalDraft {
  name: string;
  amount: Vnd | null; // null cho "Quỹ dự phòng"
  termMonths: number;
  initialCapital: Vnd;
}

export interface GoalValidation {
  ok: boolean;
  error: string | null;
  alreadyEnough: boolean;
}

export interface ChatTurn {
  role: "ai" | "user";
  text: string;
}

export interface GoalChatState {
  turns: ChatTurn[];
  quickReplies: string[];
  draft: GoalDraft | null;
}

/* ---------- Quỹ khẩn cấp (US4.02 · US4.03 · US4.05) ---------- */
export interface EssentialItem {
  id: string;
  tab: "spend" | "liquid";
  name: string;
  amount: Vnd;
  original: Vnd;
  included: boolean; // thiết yếu / nằm trong vùng tính
  originallyIncluded: boolean;
  locked?: boolean;
  addedByUser?: boolean;
}

export interface EssentialsEvaluation {
  essentialMonthly: Vnd; // E
  provisionalFund: Vnd; // E × (6 + 0,5)
  liquidityRatio: number; // tháng
  liquidAssets: Vnd;
}

export type IncomeStructure = 0 | 1 | 2; // 2 nguồn | 1 nguồn lương | biến động
export type JobSearch = 0 | 1 | 2 | 3; // dễ | trung bình | khó | rất khó
export type Obligations = 0 | 1 | 2; // ít | vừa | nhiều

export interface EmergencyFactors {
  incomeStructure: IncomeStructure;
  jobSearch: JobSearch;
  obligations: Obligations;
}

export interface FundSegment {
  key: "base" | "income" | "job" | "obligation";
  label: string;
  months: number;
}

export interface EmergencyFundResult {
  essentialMonthly: Vnd;
  n: number;
  tier: "low" | "standard" | "high" | "very_high";
  tierLabel: string;
  targetFund: Vnd;
  currentFund: Vnd;
  monthlyContribution: Vnd;
  monthsToFund: number;
  fundedDate: string; // "07/2027"
  monthsToFundWithIdle: number;
  idleBalance: Vnd;
  segments: FundSegment[];
  suggestedIncomeStructure: IncomeStructure | null;
  liquidityRatio: number;
  riskCapUntilFunded: number;
}

/* ---------- Khẩu vị rủi ro (US5.01 · US5.04) ---------- */
export interface RiskQuestion {
  id: string;
  text: string;
  options: string[];
  visual?: "drawdown_100_85";
}

export interface RiskProfile {
  score: number;
  scoreBreakdown: number[];
  level: number; // 1..5
  levelName: string;
  description: string;
  referenceReturn: number; // 0.098
  worstDrawdown12m: number; // -0.112
  phase2Range: string; // "tháng 11 – 36"
  currentLevel: number;
  unlockText: string;
  termCapLevel: number;
  termMonthsForCap: number;
}

/* ---------- Kế hoạch (US6.06 · US6.07 · US6.08) ---------- */
export interface AllocationRow {
  assetGroup: string;
  weight: number;
  monthly: Vnd;
  expectedReturn: number;
  worstCase: number | "very_low";
}

export interface PlanPhase {
  index: 1 | 2 | 3;
  title: string;
  monthFrom: number;
  monthTo: number;
  summary: string;
  allocation: AllocationRow[];
  portfolio?: { expectedReturn: number; worstCase: number };
  notes?: string[];
}

export interface ProjectionPoint {
  month: number;
  principal: Vnd;
  value: Vnd;
}

export interface Plan {
  id: string;
  version: string; // "v1"
  goalName: string;
  target: Vnd;
  termMonths: number;
  monthlyContribution: Vnd;
  projectedValue: Vnd;
  attainment: number; // 0.87
  shortfall: Vnd;
  t1Month: number;
  t1Date: string;
  landingMonth: number;
  landingDate: string;
  phases: PlanPhase[];
  projection: ProjectionPoint[];
  sampleTooltip: { month: number; lines: string[] };
}

export interface ShortfallOption {
  id: "extend" | "raise" | "retarget";
  title: string;
  description: string;
  tag: string;
  tone: "good" | "warn" | "info";
}

export interface DiffRow {
  label: string;
  before: string;
  after: string;
}

export interface PlanPreview {
  previewId: string;
  reason: string;
  changes: DiffRow[];
  unchanged: { label: string; value: string }[];
  unchangedNote: string;
  basedOnVersion: string;
}

export interface CommitResult {
  newVersion: string;
  message: string;
}

/* ---------- Túi Thần Tài (US4.08 · US4.09) ---------- */
export interface IdleSuggestion {
  idleBalance: Vnd;
  minAmount: Vnd;
  maxAmount: Vnd;
  fundGap: Vnd;
  currentT1Month: number;
  walletBalance: Vnd;
  message: string;
}

export interface TransferPreview {
  amount: Vnd;
  changes: DiffRow[];
  newT1Month: number;
  newT1Date: string;
}

export interface TransferResult {
  transactionId: string;
  amount: Vnd;
  fundBalance: Vnd;
  fundTarget: Vnd;
  fundPercent: number;
  newT1Month: number;
  newT1Date: string;
}

/* ---------- Phiếu trích (US8.01 · US8.03-05) ---------- */
export interface DebitLine {
  label: string;
  note?: string;
  amount: Vnd;
  legal?: boolean;
}

export interface DebitSlip {
  id: string; // "PG-7F3A21"
  planVersion: string;
  period: number;
  total: Vnd;
  expiresInMinutes: number;
  savedOn: string;
  walletBefore: Vnd;
  walletAfter: Vnd;
  lines: DebitLine[];
}

export interface DebitConfirmResult {
  transactionId: string;
  slipId: string;
  fundBalance: Vnd;
  fundBefore: Vnd;
  fundTarget: Vnd;
  walletBalance: Vnd;
  goalBalance: Vnd;
}

export interface DebitShortage {
  slipTotal: Vnd;
  periodSurplus: Vnd;
  shortage: Vnd;
  shockNote: string;
  idleBalance: Vnd;
  idleNote: string;
}

/* ---------- Hỏi đáp (US9.x) ---------- */
export interface AssistantAnswer {
  question: string;
  answer: string;
  basis?: string; // "Số liệu từ kế hoạch v1"
  detailHref?: string;
  source?: string; // nguồn + ngày kiểm tra
}

/* ---------- Chống lừa đảo (US10.x) ---------- */
export interface TransferDraft {
  recipientName: string;
  bankMasked: string;
  amount: Vnd;
  note: string;
}

export interface FraudSignal {
  title: string;
  detail: string;
  rateBars?: { label: string; value: number }[];
}

export interface FraudAssessment {
  level: "none" | "high" | "blacklisted";
  signals: FraudSignal[];
  blacklistNote?: string;
}
