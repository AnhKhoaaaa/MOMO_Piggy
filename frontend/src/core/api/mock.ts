/**
 * Dữ liệu mock — CHỈ để xem giao diện khi chưa nối backend (API mode = "mock").
 * Số liệu bám hồ sơ mẫu Thảo Vy trên canvas thiết kế. Các công thức ở đây chỉ mô phỏng
 * hành vi của engine; khi tích hợp, mọi số tài chính lấy từ FastAPI (xem endpoints.ts).
 */
import type {
  AssistantAnswer,
  CashflowBreakdown,
  CashflowRecalc,
  CashflowSummary,
  CommitResult,
  DebitConfirmResult,
  DebitShortage,
  DebitSlip,
  EmergencyFactors,
  EmergencyFundResult,
  EssentialItem,
  EssentialsEvaluation,
  FraudAssessment,
  GoalChatState,
  GoalDraft,
  GoalValidation,
  IdleSuggestion,
  ManualEstimateInput,
  ManualEstimateResult,
  Plan,
  PlanPreview,
  RiskProfile,
  RiskQuestion,
  SampleProfile,
  ShortfallOption,
  TransferDraft,
  TransferPreview,
  TransferResult,
  WalletSummary,
} from "../types";
import { num } from "../format";

export const TTT_LEGAL =
  "Sản phẩm tích lũy hợp tác kinh doanh với Finsight. Đây không phải tiền gửi ngân hàng, không thuộc Bảo hiểm tiền gửi.";
export const TTT_RISK = "Rủi ro rất thấp (Thanh khoản T+0).";

/** Tháng thứ m của kế hoạch → "MM/YYYY" (tháng 1 = 12/2026). */
export const planMonthToDate = (m: number) => {
  const k = 11 + m - 1;
  return `${String((k % 12) + 1).padStart(2, "0")}/${2026 + Math.floor(k / 12)}`;
};

const roundDownSurplus = (raw: number) => {
  const step = raw >= 3_000_000 ? 100_000 : 50_000;
  return raw > 0 ? Math.floor(raw / step) * step : raw;
};

/* ---------------- Ví ---------------- */
export const wallet = (): WalletSummary => ({
  displayName: "Thủy",
  balance: 2_350_000,
  recent: [
    { label: "Cà phê", amount: -45_000 },
    { label: "Tiền điện", amount: -620_000 },
  ],
  piggyNudge: { message: "Bạn có khoản dư 6.000.000 ₫ mỗi tháng. Lập kế hoạch cho mục tiêu nhé?" },
});

/* ---------------- Nguồn dữ liệu ---------------- */
export const sampleProfiles = (): SampleProfile[] => [
  { id: "minh-anh", initial: "M", name: "Minh Anh", role: "Mới đi làm", incomeLine: "13 · 13 · 13 triệu", baseSurplusLine: "2.000.000 ₫/tháng", emergencyLine: "0 / 16.500.000 ₫", riskLine: "Khóa trần mức 2/5" },
  { id: "tuan-kiet", initial: "T", name: "Tuấn Kiệt", role: "Đi làm ổn định", incomeLine: "26 · 26 · 26 triệu", baseSurplusLine: "10.000.000 ₫/tháng", emergencyLine: "45.000.000 ₫ · đã đủ", riskLine: "Mở toàn bộ mức 1–5" },
  { id: "thao-vy", initial: "V", name: "Thảo Vy", role: "Freelancer", incomeLine: "12 · 28 · 15 triệu", baseSurplusLine: "6.000.000 ₫/tháng", emergencyLine: "0 / 56.000.000 ₫", riskLine: "Khóa trần mức 2/5" },
];

export const manualEstimate = (i: ManualEstimateInput): ManualEstimateResult => {
  const raw = i.monthlyIncome - i.fixedSpend - i.flexibleSpend;
  const base = roundDownSurplus(raw);
  return { baseSurplus: Math.max(0, base), hasSafeSurplus: base > 0, essentialSeed: i.fixedSpend };
};

/* ---------------- Dòng tiền ---------------- */
export const cashflowSummary = (): CashflowSummary => ({
  baseSurplus: 6_000_000,
  periodSurplus: 3_000_000,
  shockNote: "Đã trừ khoản chi đột xuất 3.000.000 ₫ ngày 18/11",
  months: [
    { id: "m9", label: "Tháng 9", income: 12_000_000, spend: 9_500_000, shock: 0 },
    { id: "m10", label: "Tháng 10", income: 28_000_000, spend: 8_500_000, shock: 0 },
    { id: "m11", label: "Tháng 11", income: 15_000_000, spend: 9_000_000, shock: 3_000_000 },
  ],
  rows: [
    { label: "Thu nhập chuẩn", note: "Trung vị của 12 – 28 – 15 triệu", amount: 15_000_000 },
    { label: "Chi cố định", amount: 5_000_000 },
    { label: "Chi linh hoạt", note: "Trung vị 3 tháng", amount: 4_000_000 },
    { label: "Chi đột xuất tháng này", note: "Sửa xe máy · 18/11", amount: 3_000_000 },
    { label: "Khoản dư nền", note: "15 − 5 − 4, làm tròn xuống", amount: 6_000_000, emphasis: true },
    { label: "Khoản dư kỳ này", note: "Khoản dư nền − chi đột xuất", amount: 3_000_000, emphasis: true },
  ],
  needsReviewCount: 0,
  baseFormula: [
    "15.000.000 ₫ thu nhập chuẩn",
    "− 5.000.000 ₫ chi cố định",
    "− 4.000.000 ₫ trung vị chi linh hoạt 3 tháng",
    "= 6.000.000 ₫ (làm tròn xuống bước 100.000 ₫)",
  ],
  periodFormula: ["6.000.000 ₫ khoản dư nền", "− 3.000.000 ₫ chi đột xuất (sửa xe máy, 18/11)", "= 3.000.000 ₫"],
});

let breakdownStore: CashflowBreakdown = {
  months: [
    { id: "m9", label: "Tháng 9", amount: 12_000_000 },
    { id: "m10", label: "Tháng 10", amount: 28_000_000, note: "Có khoản thưởng dự án 13.000.000 ₫" },
    { id: "m11", label: "Tháng 11", amount: 15_000_000 },
  ],
  items: [
    { id: "rent", name: "Tiền nhà", amount: 3_500_000, group: "fixed" },
    { id: "util", name: "Điện nước & mạng", amount: 800_000, group: "fixed" },
    { id: "phone", name: "Trả góp điện thoại", amount: 700_000, group: "fixed" },
    { id: "food", name: "Ăn uống", amount: 1_800_000, group: "flex" },
    { id: "move", name: "Đi lại", amount: 500_000, group: "flex" },
    { id: "fun", name: "Mua sắm & giải trí", amount: 1_700_000, group: "flex" },
    { id: "bike", name: "Sửa xe máy", amount: 3_000_000, group: "shock" },
  ],
};
export const cashflowBreakdown = () => breakdownStore;
export const saveCashflowBreakdown = (b: CashflowBreakdown) => {
  breakdownStore = b;
  return recalcCashflow(b);
};
export const recalcCashflow = (b: CashflowBreakdown): CashflowRecalc => {
  const sorted = [...b.months].sort((x, y) => x.amount - y.amount);
  const median = sorted[Math.floor(sorted.length / 2)];
  const sum = (g: string) => b.items.filter((x) => x.group === g).reduce((a, x) => a + x.amount, 0);
  const sums = { fixed: sum("fixed"), flex: sum("flex"), shock: sum("shock") };
  const base = Math.max(0, roundDownSurplus(median.amount - sums.fixed - sums.flex));
  return { medianIncome: median.amount, medianMonthId: median.id, sums, baseSurplus: base, periodSurplus: Math.max(0, base - sums.shock) };
};

/* ---------------- Mục tiêu ---------------- */
export const GOAL_SUGGESTIONS = ["Laptop", "Du lịch", "Xe máy", "Học phí", "Cọc thuê nhà", "Quỹ dự phòng"];

export const goalChat = (): GoalChatState => ({
  turns: [
    { role: "ai", text: "Bạn đang muốn để dành cho điều gì? Cứ nói tự nhiên nhé." },
    { role: "user", text: "Mình muốn có 300 triệu để đặt cọc căn hộ" },
    { role: "ai", text: "Hay quá! Bạn cần số tiền này sau bao lâu?" },
    { role: "user", text: "Khoảng 4 năm nữa" },
  ],
  quickReplies: ["6 tháng", "12 tháng", "24 tháng", "Khác"],
  draft: { name: "Đặt cọc căn hộ", amount: 300_000_000, termMonths: 48, initialCapital: 0 },
});

export const validateGoal = (g: GoalDraft): GoalValidation => {
  const isFund = g.name.trim() === "Quỹ dự phòng";
  let error: string | null = null;
  if (!g.name.trim()) error = "Vui lòng nhập tên mục tiêu";
  else if (!isFund && !((g.amount ?? 0) > 0)) error = "Số tiền cần có phải lớn hơn 0";
  else if (!Number.isInteger(g.termMonths) || g.termMonths < 1 || g.termMonths > 120)
    error = "Kỳ hạn là số tháng nguyên từ 1 đến 120";
  else if (g.initialCapital < 0) error = "Vốn sẵn có không được âm";
  const alreadyEnough = !error && !isFund && g.initialCapital >= (g.amount ?? 0);
  return { ok: !error && !alreadyEnough, error, alreadyEnough };
};

/* ---------------- Quỹ khẩn cấp ---------------- */
const ess = (id: string, tab: "spend" | "liquid", name: string, amount: number, included: boolean): EssentialItem => ({
  id, tab, name, amount, original: amount, included, originallyIncluded: included,
});
export const essentials = (): EssentialItem[] => [
  ess("house", "spend", "Nhà ở", 3_500_000, true),
  ess("util", "spend", "Điện nước & viễn thông", 800_000, true),
  ess("food", "spend", "Thực phẩm cơ bản", 1_800_000, true),
  ess("health", "spend", "Y tế", 200_000, true),
  ess("ins", "spend", "Bảo hiểm", 200_000, true),
  ess("move", "spend", "Đi lại cơ bản", 500_000, true),
  ess("debt", "spend", "Trả nợ tối thiểu", 0, true),
  ess("eat", "spend", "Ăn ngoài", 1_600_000, false),
  ess("shop", "spend", "Mua sắm", 1_200_000, false),
  ess("fun", "spend", "Giải trí", 600_000, false),
  ess("trip", "spend", "Du lịch", 500_000, false),
  ess("inv", "spend", "Đầu tư", 0, false),
  ess("ttt", "liquid", "Túi Thần Tài", 0, true),
  ess("dep", "liquid", "Tiền gửi rút ngay", 0, true),
  ess("wallet", "liquid", "Số dư ví nhàn rỗi", 8_000_000, true),
  { ...ess("goalcap", "liquid", "Vốn sẵn có · Đặt cọc căn hộ", 0, false), locked: true },
];

export const evaluateEssentials = (items: EssentialItem[]): EssentialsEvaluation => {
  const E = items.filter((x) => x.tab === "spend" && x.included).reduce((a, x) => a + x.amount, 0);
  const liquid = items.filter((x) => x.tab === "liquid" && x.included && !x.locked).reduce((a, x) => a + x.amount, 0);
  return { essentialMonthly: E, provisionalFund: E * 6.5, liquidityRatio: E > 0 ? Math.round((liquid / E) * 10) / 10 : 0, liquidAssets: liquid };
};

export const DEFAULT_FACTORS: EmergencyFactors = { incomeStructure: 1, jobSearch: 1, obligations: 1 };

export const emergencyFund = (f: EmergencyFactors): EmergencyFundResult => {
  const E = 7_000_000, base = 6_000_000, idle = 8_000_000;
  const wInc = [0, 1.5, 3][f.incomeStructure];
  const wJob = [0, 1, 2, 3][f.jobSearch];
  const wObl = [0, 0.5, 3][f.obligations];
  const N = Math.min(12, Math.max(3, 3 + wInc + wJob + wObl));
  const fund = E * (N + 0.5);
  const t1 = Math.ceil(fund / base);
  const tier = N <= 4.5 ? "low" : N <= 7.5 ? "standard" : N <= 10 ? "high" : "very_high";
  const tierLabel = { low: "Thấp", standard: "Tiêu chuẩn", high: "Cao", very_high: "Rất cao" }[tier];
  return {
    essentialMonthly: E, n: N, tier, tierLabel, targetFund: fund, currentFund: 0, monthlyContribution: base,
    monthsToFund: t1, fundedDate: planMonthToDate(t1),
    monthsToFundWithIdle: Math.max(0, Math.ceil((fund - idle) / base)), idleBalance: idle,
    segments: [
      { key: "base" as const, label: "Mức sàn (chuẩn CFP®)", months: 3 },
      { key: "income" as const, label: "Rủi ro nguồn thu", months: wInc },
      { key: "job" as const, label: "Thời gian tìm việc", months: wJob },
      { key: "obligation" as const, label: "Nghĩa vụ cố định", months: wObl },
    ].filter((s) => s.months > 0),
    suggestedIncomeStructure: 2, liquidityRatio: 1.1, riskCapUntilFunded: 2,
  };
};

/* ---------------- Khẩu vị rủi ro ---------------- */
export const riskQuestions = (): RiskQuestion[] => [
  { id: "q1", visual: "drawdown_100_85", text: "Khoản đầu tư 100 triệu của bạn giảm còn 85 triệu sau 3 tháng. Bạn sẽ làm gì?", options: ["Rút hết ngay, tôi không chịu được mất vốn gốc.", "Rất lo lắng, rút một phần sang tiết kiệm cho an tâm.", "Giữ nguyên kế hoạch, chờ thị trường hồi phục.", "Bình tĩnh, cân nhắc nạp thêm để mua giá thấp."] },
  { id: "q2", text: "Trong 1 năm, kịch bản nào khiến bạn ngủ ngon nhất?", options: ["Lãi khoảng 4–6%, gần như không giảm gốc.", "Lãi khoảng 6–8%, có thể tạm âm tới −5%.", "Lãi khoảng 8–11%, có thể tạm âm tới −15%.", "Lãi trên 12%, chấp nhận năm xấu giảm −25% đến −30%."] },
  { id: "q3", text: "Bạn đã từng dùng sản phẩm tài chính nào?", options: ["Chưa đầu tư, chỉ gửi tiết kiệm hoặc ví điện tử.", "Đã tìm hiểu hoặc từng mua quỹ trái phiếu, vàng.", "Từng mua quỹ cân bằng, ETF hoặc đầu tư định kỳ.", "Đã đầu tư cổ phiếu hoặc quỹ cổ phiếu trên 2 năm."] },
];

const LEVELS = [
  { name: "Bảo toàn", desc: "Gần như không dao động", ret: 0.04, worst: 0 },
  { name: "Thận trọng", desc: "Dao động thấp, có thể âm tới −5%", ret: 0.068, worst: -0.045 },
  { name: "Cân bằng", desc: "Dao động vừa, có thể âm −10% đến −15%", ret: 0.098, worst: -0.112 },
  { name: "Tăng trưởng", desc: "Dao động khá, có thể âm −15% đến −20%", ret: 0.115, worst: -0.18 },
  { name: "Tích cực", desc: "Dao động mạnh, có thể âm −25% đến −30%", ret: 0.13, worst: -0.25 },
];

export const scoreRisk = (answers: number[]): RiskProfile => {
  const pts = answers.map((a) => a + 1);
  const score = pts.reduce((a, b) => a + b, 0);
  const level = Math.min(5, Math.max(1, Math.ceil((score - 2) / 2)));
  const L = LEVELS[level - 1];
  return {
    score, scoreBreakdown: pts, level, levelName: L.name, description: L.desc,
    referenceReturn: L.ret, worstDrawdown12m: L.worst, phase2Range: "tháng 11 – 36",
    currentLevel: Math.min(level, 2), unlockText: "mở khóa khi đủ quỹ, dự kiến tháng 11 (10/2027)",
    termCapLevel: 5, termMonthsForCap: 38,
  };
};

let lastRisk: RiskProfile | null = null;
export const scoreAndStoreRisk = (answers: number[]) => (lastRisk = scoreRisk(answers));
export const riskProfile = () => lastRisk ?? scoreRisk([2, 2, 1]);

/* ---------------- Kế hoạch ---------------- */
const px = (x: number, y: number) => ({ month: Math.round(x / 7.125), v: Math.round(((200 - y) / 200) * 300_000_000) });
const principalPts = [[0, 200], [71.25, 197.3], [85.5, 189.3], [128.25, 165.3], [171, 141.3], [213.75, 117.3], [256.5, 93.3], [299.25, 69.3], [342, 45.3]];
const valuePts = [[0, 200], [71.25, 197.3], [85.5, 189.3], [128.25, 164.2], [171, 137.9], [213.75, 110.3], [256.5, 81.3], [299.25, 53.9], [342, 25.7]];

let planVersion = "v1";

export const currentPlan = (): Plan => ({
  id: "plan-dat-coc", version: planVersion, goalName: "Đặt cọc căn hộ", target: 300_000_000, termMonths: 48,
  monthlyContribution: 6_000_000, projectedValue: 261_400_000, attainment: 0.87, shortfall: 38_600_000,
  t1Month: 10, t1Date: "09/2027", landingMonth: 36, landingDate: "11/2029",
  projection: principalPts.map(([x, y], i) => ({ month: px(x, y).month, principal: px(x, y).v, value: px(valuePts[i][0], valuePts[i][1]).v })),
  sampleTooltip: { month: 24, lines: ["Tháng 24 · Giai đoạn 2 · góp 6.000.000 ₫", "Nhóm Quỹ TP / CB / CP mở", "Tổng góp 88 tr · Dự phóng 93,2 tr"] },
  phases: [
    { index: 1, title: "Xây quỹ khẩn cấp", monthFrom: 1, monthTo: 10, summary: "100% khoản dư nền vào Túi Thần Tài đến khi đủ 56 triệu. Mức rủi ro tạm giữ tối đa 2.",
      allocation: [{ assetGroup: "Túi Thần Tài", weight: 1, monthly: 6_000_000, expectedReturn: 0.04, worstCase: "very_low" }] },
    { index: 2, title: "Tăng trưởng", monthFrom: 11, monthTo: 36, summary: "6.000.000 ₫/tháng phân bổ theo Mức 3 · Cân bằng.",
      allocation: [
        { assetGroup: "Nhóm Quỹ Trái phiếu mở", weight: 0.4, monthly: 2_400_000, expectedReturn: 0.075, worstCase: -0.02 },
        { assetGroup: "Nhóm Quỹ Cân bằng mở", weight: 0.4, monthly: 2_400_000, expectedReturn: 0.1, worstCase: -0.12 },
        { assetGroup: "Nhóm Quỹ Cổ phiếu mở", weight: 0.2, monthly: 1_200_000, expectedReturn: 0.14, worstCase: -0.28 },
      ], portfolio: { expectedReturn: 0.098, worstCase: -0.112 } },
    { index: 3, title: "Hạ cánh an toàn", monthFrom: 37, monthTo: 48, summary: "Chuyển về 50% Túi Thần Tài + 50% tiền gửi có kỳ hạn. 6 tháng cuối, tiền mới vào 100% Túi Thần Tài.",
      allocation: [
        { assetGroup: "Túi Thần Tài", weight: 0.5, monthly: 3_000_000, expectedReturn: 0.04, worstCase: "very_low" },
        { assetGroup: "Tiền gửi có kỳ hạn 6–12 tháng", weight: 0.5, monthly: 3_000_000, expectedReturn: 0.066, worstCase: 0 },
      ], notes: ["6 tháng cuối, tiền góp mới vào 100% Túi Thần Tài. Mức góp vào tiền gửi dưới 3.000.000 ₫/tháng sẽ hiện “Đang gom … / 3.000.000 ₫ – tự mở sổ khi đủ”."] },
  ],
});

export const shortfallOptions = (): ShortfallOption[] => [
  { id: "extend", title: "Kéo dài thêm 5 tháng → đạt tháng 04/2031", description: "Kỳ hạn 53 tháng, dự phóng 301 triệu.", tag: "Đạt mục tiêu", tone: "good" },
  { id: "raise", title: "Tăng mức góp Giai đoạn 2 lên 7.000.000 ₫/tháng", description: "Giữ kỳ hạn 48 tháng. Mức này vượt khoản dư nền 6.000.000 ₫.", tag: "Cần giảm chi linh hoạt thêm 1.000.000 ₫/tháng", tone: "warn" },
  { id: "retarget", title: "Điều chỉnh mục tiêu về 261.400.000 ₫", description: "Bằng số dự phóng. Giữ kỳ hạn và mức góp hiện tại.", tag: "Không đổi mức góp", tone: "info" },
];

const UNCHANGED_EXTEND = [
  { label: "Góp mỗi tháng", value: "6.000.000 ₫" },
  { label: "Giai đoạn 1 · quỹ khẩn cấp", value: "tháng 1–10" },
  { label: "Mức rủi ro", value: "Mức 3 · Cân bằng" },
  { label: "Phân bổ giai đoạn 2", value: "40% TP · 40% CB · 20% CP" },
];

export const planPreview = (option: ShortfallOption["id"]): PlanPreview => {
  if (option === "extend")
    return {
      previewId: "pv-extend", basedOnVersion: planVersion, reason: "Thay đổi vì bạn chọn kéo dài thêm 5 tháng",
      changes: [
        { label: "Kỳ hạn", before: "48", after: "53 tháng" },
        { label: "Dự phóng cuối kỳ", before: "261,4", after: "301 triệu" },
        { label: "Mức đạt mục tiêu", before: "87%", after: "100%" },
        { label: "Tổng tiền góp", before: "232", after: "262 triệu" },
        { label: "Giai đoạn 2 · tăng trưởng", before: "tháng 11–36", after: "11–41" },
        { label: "Giai đoạn 3 · hạ cánh", before: "tháng 37–48", after: "42–53" },
      ],
      unchanged: UNCHANGED_EXTEND,
      unchangedNote: "Kỳ hạn giai đoạn 2 thành 43 tháng, vẫn trong nhóm 36–60 tháng nên phân bổ giữ nguyên.",
    };
  if (option === "raise")
    return {
      previewId: "pv-raise", basedOnVersion: planVersion, reason: "Thay đổi vì bạn chọn tăng mức góp giai đoạn 2",
      changes: [
        { label: "Góp giai đoạn 2", before: "6.000.000", after: "7.000.000 ₫" },
        { label: "Dự phóng cuối kỳ", before: "261,4", after: "300,2 triệu" },
        { label: "Mức đạt mục tiêu", before: "87%", after: "100%" },
      ],
      unchanged: [{ label: "Kỳ hạn", value: "48 tháng" }, { label: "Giai đoạn 1 · quỹ khẩn cấp", value: "tháng 1–10" }],
      unchangedNote: "Cần giảm chi linh hoạt thêm 1.000.000 ₫/tháng để giữ mức góp mới.",
    };
  return {
    previewId: "pv-retarget", basedOnVersion: planVersion, reason: "Thay đổi vì bạn chọn điều chỉnh mục tiêu",
    changes: [
      { label: "Mục tiêu", before: "300", after: "261,4 triệu" },
      { label: "Mức đạt mục tiêu", before: "87%", after: "100%" },
    ],
    unchanged: [{ label: "Góp mỗi tháng", value: "6.000.000 ₫" }, { label: "Kỳ hạn", value: "48 tháng" }],
    unchangedNote: "Mức góp và phân bổ giữ nguyên.",
  };
};

export const commitPreview = (): CommitResult => {
  const prev = planVersion;
  planVersion = `v${Number(planVersion.slice(1)) + 1}`;
  return { newVersion: planVersion, message: `Đã lưu kế hoạch ${planVersion}. Bản ${prev} đã chuyển vào Lịch sử kế hoạch.` };
};

/* ---------------- Túi Thần Tài ---------------- */
const FUND_TARGET = 56_000_000;

export const idleSuggestion = (): IdleSuggestion => ({
  idleBalance: 8_000_000, minAmount: 20_000, maxAmount: 8_000_000, fundGap: FUND_TARGET, currentT1Month: 10, walletBalance: 20_000_000,
  message: "Kế hoạch v2 đã lưu. Ví của bạn có 8.000.000 ₫ nằm yên suốt 30 ngày. Chuyển một lần vào Túi Thần Tài thì quỹ khẩn cấp đủ sớm hơn 2 tháng.",
});

const t1After = (amount: number) => Math.ceil((FUND_TARGET - amount) / 6_000_000);

export const transferPreview = (amount: number): TransferPreview => {
  const t1 = t1After(amount);
  return {
    amount, newT1Month: t1, newT1Date: planMonthToDate(t1),
    changes: [
      { label: "Quỹ khẩn cấp", before: "0", after: `${num(amount)} ₫` },
      { label: "Mốc đủ quỹ (T1)", before: "tháng 10", after: `tháng ${t1}` },
      { label: "Giai đoạn 2 bắt đầu", before: "tháng 11", after: `tháng ${t1 + 1}` },
      { label: "Số dư ví", before: "20.000.000", after: `${num(20_000_000 - amount)} ₫` },
    ],
  };
};

export const transferToTtt = (amount: number): TransferResult => {
  const t1 = t1After(amount);
  return { transactionId: "GD-20261129-0031", amount, fundBalance: amount, fundTarget: FUND_TARGET, fundPercent: Math.round((amount / FUND_TARGET) * 100), newT1Month: t1, newT1Date: planMonthToDate(t1) };
};

/* ---------------- Phiếu trích ---------------- */
export const pendingDebit = (): DebitSlip => ({
  id: "PG-7F3A21", planVersion: "v2", period: 1, total: 6_000_000, expiresInMinutes: 15, savedOn: "29/11/2026",
  walletBefore: 12_000_000, walletAfter: 6_000_000,
  lines: [
    { label: "Túi Thần Tài · Quỹ khẩn cấp", note: "Giai đoạn 1 · 100% khoản dư nền", amount: 6_000_000, legal: true },
    { label: "Mục tiêu · Đặt cọc căn hộ", note: "Bắt đầu nhận tiền từ tháng 9", amount: 0 },
  ],
});

export const confirmDebit = (): DebitConfirmResult => ({
  transactionId: "GD-20261129-0042", slipId: "PG-7F3A21", fundBalance: 14_000_000, fundBefore: 8_000_000, fundTarget: FUND_TARGET, walletBalance: 6_000_000, goalBalance: 0,
});

export const debitShortage = (): DebitShortage => ({
  slipTotal: 6_000_000, periodSurplus: 3_000_000, shortage: 3_000_000,
  shockNote: "Đã trừ chi đột xuất 3.000.000 ₫ ngày 18/11", idleBalance: 0,
  idleNote: "Số dư nhàn rỗi chỉ có 0 ₫ (bạn vừa chuyển 8.000.000 ₫ vào quỹ). Piggy chỉ dùng số dư nhàn rỗi, không dùng tổng số dư ví.",
});

export const postponePreview = (): PlanPreview => ({
  previewId: "pv-postpone", basedOnVersion: "v2", reason: "Bạn đang ở Giai đoạn 1 (đã góp 100% khoản dư nền vào quỹ), nên phần thiếu không chia lên các kỳ sau mà lùi mốc đủ quỹ.",
  changes: [
    { label: "Trích kỳ này", before: "6.000.000", after: "3.000.000 ₫" },
    { label: "Mốc đủ quỹ (T1)", before: "tháng 8", after: "tháng 9" },
    { label: "Giai đoạn 2 bắt đầu", before: "tháng 9", after: "tháng 10" },
  ],
  unchanged: [{ label: "Mức góp các kỳ sau", value: "6.000.000 ₫" }, { label: "Ngày đích", value: "tháng 53 · 04/2031" }],
  unchangedNote: "",
});

export const commitPostpone = (): CommitResult => ({
  newVersion: "v3", message: "Phiếu cũ 6.000.000 ₫ đã hết hiệu lực. Phiếu mới cho kỳ này: 3.000.000 ₫ vào Túi Thần Tài.",
});

/* ---------------- Hỏi đáp ---------------- */
export const assistantHistory = (): AssistantAnswer[] => [
  { question: "Vì sao mình chưa được đầu tư ngay?", answer: "Quỹ khẩn cấp mục tiêu của bạn là 56 triệu, hiện có 0 ₫, còn thiếu 56 triệu. Kế hoạch dồn 100% khoản dư nền 6 triệu/tháng vào quỹ đến tháng 10 (09/2027), từ tháng 11 mới bắt đầu đầu tư. Piggy xây đủ quỹ trước để một biến cố nhỏ không buộc bạn bán tài sản lúc thị trường giảm.", basis: "Số liệu từ kế hoạch v1", detailHref: "/app/plan" },
  { question: "Nên mua quỹ cổ phiếu nào?", answer: "Piggy không nêu tên, xếp hạng hay so sánh mã quỹ nào, vì Piggy chỉ lập kế hoạch theo nhóm tài sản. Kế hoạch của bạn có 20% Nhóm Quỹ Cổ phiếu mở ở Giai đoạn 2. Nếu muốn chọn quỹ cụ thể, bạn có thể tự tra cứu tại công ty quản lý quỹ hoặc đại lý phân phối được cấp phép." },
  { question: "Rút tiền từ Túi Thần Tài mất bao lâu?", answer: "Theo điều khoản sản phẩm, tiền rút từ Túi Thần Tài về ví ngay trong ngày (T+0).", source: "Nguồn: Điều khoản Túi Thần Tài · Ngày kiểm tra: 25/11/2026" },
];

export const ask = (question: string): AssistantAnswer => ({
  question,
  answer: "Đây là câu trả lời mẫu ở chế độ mock. Khi nối backend, Piggy trả lời bằng đúng số liệu engine của kế hoạch hiện tại.",
  basis: `Số liệu từ kế hoạch ${planVersion}`,
});

/* ---------------- Chống lừa đảo ---------------- */
export const transferDrafts: Record<"suspicious" | "blacklisted", TransferDraft> = {
  suspicious: { recipientName: "NGUYEN VAN B", bankMasked: "Ngân hàng · ****6789", amount: 20_000_000, note: "nop tien dau tu lai 3%/tuan" },
  blacklisted: { recipientName: "TRAN THI C", bankMasked: "Ngân hàng · ****4521", amount: 500_000, note: "tra tien an trua" },
};

export const assessTransfer = (d: TransferDraft): FraudAssessment => {
  if (d.recipientName === "TRAN THI C")
    return { level: "blacklisted", signals: [], blacklistNote: "Nội dung chuyển khoản trông bình thường, nhưng tài khoản nhận đã được xác minh lừa đảo." };
  return {
    level: "high",
    signals: [
      { title: "Lãi 3%/tuần ≈ 156%/năm", detail: "Gấp 33 lần lãi tiền gửi 1–3 tháng (4,75%) và gấp 24 lần tiền gửi 6–12 tháng (6,6%). Không sản phẩm hợp pháp nào cam kết mức lãi này.",
        rateBars: [{ label: "156%", value: 1.56 }, { label: "6,6%", value: 0.066 }, { label: "4,75%", value: 0.0475 }] },
      { title: "Lần đầu chuyển cho người nhận này", detail: "Bạn chưa từng giao dịch với tài khoản này." },
      { title: "Số tiền lớn bất thường", detail: "Gấp 5 lần giao dịch thường ngày của bạn." },
    ],
  };
};
