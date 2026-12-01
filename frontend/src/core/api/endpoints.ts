/**
 * Lớp gọi API — điểm DUY NHẤT UI lấy dữ liệu. Mỗi hàm map 1–1 với một endpoint FastAPI.
 * Đường dẫn là hợp đồng đề xuất (xem README → "Hợp đồng API"); đổi tại đây nếu backend khác.
 * Ở mode "mock", hàm trả dữ liệu từ mock.ts để xem giao diện.
 */
import type {
  AssistantAnswer,
  CashflowBreakdown,
  CashflowRecalc,
  CashflowSummary,
  CommitResult,
  ConsentState,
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
import { getApiConfig, mocked, newIdempotencyKey, request } from "./client";
import * as m from "./mock";

const live = () => getApiConfig().mode === "live";
const get = <T>(path: string, query?: Record<string, string | number | boolean | undefined>) => request<T>("GET", path, { query });
const post = <T>(path: string, body?: unknown, idempotencyKey?: string) => request<T>("POST", path, { body, idempotencyKey });
const put = <T>(path: string, body?: unknown) => request<T>("PUT", path, { body });
const del = <T>(path: string) => request<T>("DELETE", path);

export const api = {
  wallet: {
    /** GET /wallet/summary — số dư ví, giao dịch gần đây, gợi ý của Piggy trên Trang chủ */
    summary: () => (live() ? get<WalletSummary>("/wallet/summary") : mocked(m.wallet)),
  },

  consent: {
    /** PUT /consents — lưu 2 mục đồng ý (US1.01) */
    save: (c: ConsentState) => (live() ? put<ConsentState>("/consents", c) : mocked(() => c)),
  },

  dataSource: {
    /** GET /profiles/samples — hồ sơ mẫu (US1.02) */
    samples: () => (live() ? get<SampleProfile[]>("/profiles/samples") : mocked(m.sampleProfiles)),
    /** POST /profiles/select — chọn nguồn dữ liệu cho phiên lập kế hoạch */
    select: (mode: "wallet" | "sample" | "manual", profileId?: string) =>
      live() ? post<{ ok: true }>("/profiles/select", { mode, profileId }) : mocked(() => ({ ok: true as const })),
    /** POST /cashflow/manual-estimate — khoản dư từ 3 con số tự khai (US1.03) */
    manualEstimate: (i: ManualEstimateInput) =>
      live() ? post<ManualEstimateResult>("/cashflow/manual-estimate", i) : mocked(() => m.manualEstimate(i)),
  },

  cashflow: {
    /** GET /cashflow/summary — 2 KPI, biểu đồ 3 tháng, bảng 6 thông số (US2.02) */
    summary: () => (live() ? get<CashflowSummary>("/cashflow/summary") : mocked(m.cashflowSummary)),
    /** GET /cashflow/breakdown — từng khoản thu/chi để rà soát */
    breakdown: () => (live() ? get<CashflowBreakdown>("/cashflow/breakdown") : mocked(m.cashflowBreakdown)),
    /** POST /cashflow/breakdown/recalculate — tính lại khi người dùng sửa (không lưu) */
    recalc: (b: CashflowBreakdown) =>
      live() ? post<CashflowRecalc>("/cashflow/breakdown/recalculate", b) : mocked(() => m.recalcCashflow(b)),
    /** PUT /cashflow/breakdown — lưu chỉnh sửa */
    save: (b: CashflowBreakdown) => (live() ? put<CashflowRecalc>("/cashflow/breakdown", b) : mocked(() => m.saveCashflowBreakdown(b))),
  },

  goals: {
    /** GET /goals/chat — hội thoại đặt mục tiêu (US3.02) */
    chat: () => (live() ? get<GoalChatState>("/goals/chat") : mocked(m.goalChat)),
    /** POST /goals/chat/messages — gửi tin nhắn, AI hỏi bù tối đa 1 câu */
    sendMessage: (text: string) =>
      live() ? post<GoalChatState>("/goals/chat/messages", { text }) : mocked(m.goalChat),
    /** GET /goals/suggestions — gợi ý nhanh tên mục tiêu */
    suggestions: () => (live() ? get<string[]>("/goals/suggestions") : mocked(() => m.GOAL_SUGGESTIONS)),
    /** POST /goals/validate — kiểm tra biểu mẫu (US3.01) */
    validate: (g: GoalDraft) => (live() ? post<GoalValidation>("/goals/validate", g) : mocked(() => m.validateGoal(g))),
    /** POST /goals — tạo mục tiêu */
    create: (g: GoalDraft) => (live() ? post<{ id: string }>("/goals", g) : mocked(() => ({ id: "goal-1" }))),
  },

  emergency: {
    /** GET /emergency-fund/essentials — các khoản chi & tài sản thanh khoản (US4.02) */
    essentials: () => (live() ? get<EssentialItem[]>("/emergency-fund/essentials") : mocked(m.essentials)),
    /** POST /emergency-fund/essentials/evaluate — E, quỹ tạm tính, tỷ số thanh khoản */
    evaluate: (items: EssentialItem[]) =>
      live() ? post<EssentialsEvaluation>("/emergency-fund/essentials/evaluate", { items }) : mocked(() => m.evaluateEssentials(items)),
    /** PUT /emergency-fund/essentials — xác nhận số liệu */
    confirm: (items: EssentialItem[]) =>
      live() ? put<EssentialsEvaluation>("/emergency-fund/essentials", { items }) : mocked(() => m.evaluateEssentials(items)),
    /** POST /emergency-fund/calculate — hệ số N và quỹ mục tiêu (US4.03 · US4.05) */
    calculate: (f: EmergencyFactors) =>
      live() ? post<EmergencyFundResult>("/emergency-fund/calculate", f) : mocked(() => m.emergencyFund(f)),
    defaultFactors: (): EmergencyFactors => ({ ...m.DEFAULT_FACTORS }),
  },

  risk: {
    /** GET /risk/questions (US5.01) */
    questions: () => (live() ? get<RiskQuestion[]>("/risk/questions") : mocked(m.riskQuestions)),
    /** POST /risk/score — chấm điểm & mức rủi ro (US5.04) */
    score: (answers: number[]) => (live() ? post<RiskProfile>("/risk/score", { answers }) : mocked(() => m.scoreAndStoreRisk(answers))),
    /** GET /risk/profile — kết quả đã chấm gần nhất */
    profile: () => (live() ? get<RiskProfile>("/risk/profile") : mocked(m.riskProfile)),
  },

  plans: {
    /** GET /plans/current — kế hoạch 3 giai đoạn (US6.06 · US6.08) */
    current: () => (live() ? get<Plan>("/plans/current") : mocked(m.currentPlan)),
    /** GET /plans/current/shortfall-options (US6.07) */
    shortfallOptions: () =>
      live() ? get<ShortfallOption[]>("/plans/current/shortfall-options") : mocked(m.shortfallOptions),
    /** POST /plans/current/previews — tạo Bản xem thử (US7.01) */
    preview: (optionId: ShortfallOption["id"]) =>
      live() ? post<PlanPreview>("/plans/current/previews", { optionId }) : mocked(() => m.planPreview(optionId)),
    /** POST /plans/previews/{id}/commit — Xác nhận lưu thay đổi → phiên bản mới (US7.02) */
    commit: (previewId: string) =>
      live() ? post<CommitResult>(`/plans/previews/${previewId}/commit`, undefined, newIdempotencyKey()) : mocked(m.commitPreview),
    /** DELETE /plans/previews/{id} — Bỏ bản xem thử */
    discard: (previewId: string) =>
      live() ? del<{ ok: true }>(`/plans/previews/${previewId}`) : mocked(() => ({ ok: true as const })),
  },

  ttt: {
    /** GET /ttt/idle-suggestion — gợi ý chuyển số dư nhàn rỗi (US4.08) */
    suggestion: () => (live() ? get<IdleSuggestion>("/ttt/idle-suggestion") : mocked(m.idleSuggestion)),
    /** POST /ttt/transfers/preview */
    preview: (amount: number) =>
      live() ? post<TransferPreview>("/ttt/transfers/preview", { amount }) : mocked(() => m.transferPreview(amount)),
    /** POST /ttt/transfers — cần PIN, có Idempotency-Key (US4.09, BR-15) */
    transfer: (amount: number, pin: string, idempotencyKey = newIdempotencyKey()) =>
      live() ? post<TransferResult>("/ttt/transfers", { amount, pin }, idempotencyKey) : mocked(() => m.transferToTtt(amount)),
  },

  debits: {
    /** GET /debits/pending — phiếu trích chờ xác nhận (US8.01) */
    pending: () => (live() ? get<DebitSlip>("/debits/pending") : mocked(m.pendingDebit)),
    /** POST /debits/{id}/confirm — PIN + Idempotency-Key */
    confirm: (slipId: string, pin: string, idempotencyKey = newIdempotencyKey()) =>
      live() ? post<DebitConfirmResult>(`/debits/${slipId}/confirm`, { pin }, idempotencyKey) : mocked(m.confirmDebit),
    /** POST /debits/{id}/cancel */
    cancel: (slipId: string) => (live() ? post<{ ok: true }>(`/debits/${slipId}/cancel`) : mocked(() => ({ ok: true as const }))),
    /** GET /debits/{id}/shortage — khoản dư kỳ này không đủ (US8.03) */
    shortage: (slipId: string) =>
      live() ? get<DebitShortage>(`/debits/${slipId}/shortage`) : mocked(m.debitShortage),
    /** POST /debits/{id}/postpone/preview — Hoãn kỳ này (US8.04 · K7) */
    postponePreview: (slipId: string) =>
      live() ? post<PlanPreview>(`/debits/${slipId}/postpone/preview`) : mocked(m.postponePreview),
    /** POST /debits/{id}/postpone/commit (US8.05) */
    postponeCommit: (slipId: string) =>
      live() ? post<CommitResult>(`/debits/${slipId}/postpone/commit`, undefined, newIdempotencyKey()) : mocked(m.commitPostpone),
  },

  assistant: {
    /** GET /assistant/messages — lịch sử hỏi đáp (US9.x) */
    history: () => (live() ? get<AssistantAnswer[]>("/assistant/messages") : mocked(m.assistantHistory)),
    /** POST /assistant/messages */
    ask: (question: string) => (live() ? post<AssistantAnswer>("/assistant/messages", { question }) : mocked(() => m.ask(question))),
  },

  transfers: {
    /** GET /transfers/drafts/{id} — giao dịch chuyển tiền đang soạn (do app chủ cung cấp) */
    draft: (id: "suspicious" | "blacklisted") =>
      live() ? get<TransferDraft>(`/transfers/drafts/${id}`) : mocked(() => m.transferDrafts[id]),
    /** POST /fraud/assess — chấm rủi ro lừa đảo trước khi chuyển (US10.01 · US10.02) */
    assess: (d: TransferDraft) => (live() ? post<FraudAssessment>("/fraud/assess", d) : mocked(() => m.assessTransfer(d))),
    /** POST /fraud/reports — báo cáo tài khoản (US10.04), danh tính người báo cáo được ẩn */
    report: (d: TransferDraft, reason?: string) =>
      live() ? post<{ ok: true }>("/fraud/reports", { ...d, reason }) : mocked(() => ({ ok: true as const })),
    /** POST /fraud/overrides — ghi nhận người dùng vẫn chuyển sau xác nhận lần 2 (US10.06) */
    override: (d: TransferDraft) =>
      live() ? post<{ ok: true }>("/fraud/overrides", d) : mocked(() => ({ ok: true as const })),
  },
};

export type Api = typeof api;
