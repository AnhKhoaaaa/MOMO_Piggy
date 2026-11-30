/**
 * Danh sách màn của luồng KH Must — dùng chung cho điều hướng web (Next.js) và mobile (Expo Router).
 * path là đường dẫn route; story là mã user story v.4 tương ứng.
 */
export interface ScreenMeta {
  id: string;
  code: string;
  title: string;
  path: string;
  story: string;
  group: "A1–A3" | "A4–A5" | "A6–A8" | "A9–A10" | "Entry";
}

export const SCREENS: ScreenMeta[] = [
  { id: "home", code: "06", title: "Điểm vào trên Trang chủ", path: "/app", story: "Entry", group: "Entry" },
  { id: "intro", code: "00", title: "Giới thiệu trợ lý AI", path: "/app/intro", story: "US1.06", group: "A1–A3" },
  { id: "consent", code: "01", title: "Đồng ý dữ liệu", path: "/app/consent", story: "US1.01", group: "A1–A3" },
  { id: "data-source", code: "02", title: "Chọn nguồn dữ liệu", path: "/app/data-source", story: "US1.02 · US1.03", group: "A1–A3" },
  { id: "cash-flow", code: "03", title: "Dòng tiền", path: "/app/cash-flow", story: "US2.02", group: "A1–A3" },
  { id: "cash-flow-detail", code: "03b", title: "Cách Piggy tính dòng tiền", path: "/app/cash-flow/detail", story: "US2.02", group: "A1–A3" },
  { id: "goal-chat", code: "04", title: "Đặt mục tiêu qua chat", path: "/app/goal/chat", story: "US3.02", group: "A1–A3" },
  { id: "goal-form", code: "05", title: "Đặt mục tiêu bằng biểu mẫu", path: "/app/goal/form", story: "US3.01", group: "A1–A3" },
  { id: "essentials", code: "06", title: "Chi tiêu thiết yếu", path: "/app/emergency/essentials", story: "US4.02", group: "A4–A5" },
  { id: "emergency-n", code: "07", title: "Hệ số N & quỹ mục tiêu", path: "/app/emergency/fund", story: "US4.03 · US4.05", group: "A4–A5" },
  { id: "risk-quiz", code: "08", title: "3 câu hỏi khẩu vị rủi ro", path: "/app/risk/quiz", story: "US5.01", group: "A4–A5" },
  { id: "calc", code: "08b", title: "Piggy đang tính toán", path: "/app/risk/calculating", story: "Màn phụ", group: "A4–A5" },
  { id: "risk-result", code: "09", title: "Kết quả mức rủi ro", path: "/app/risk/result", story: "US5.04", group: "A4–A5" },
  { id: "plan", code: "10", title: "Kế hoạch 3 giai đoạn", path: "/app/plan", story: "US6.06 · US6.08", group: "A6–A8" },
  { id: "shortfall", code: "11", title: "3 phương án khi thiếu tiền", path: "/app/plan/shortfall", story: "US6.07", group: "A6–A8" },
  { id: "preview", code: "12", title: "Bản xem thử", path: "/app/plan/preview", story: "US7.01 · US7.02", group: "A6–A8" },
  { id: "ttt", code: "13", title: "Chuyển vào Túi Thần Tài", path: "/app/ttt", story: "US4.08 · US4.09", group: "A6–A8" },
  { id: "debit", code: "14", title: "Phiếu trích kỳ đầu", path: "/app/debit", story: "US8.01", group: "A6–A8" },
  { id: "debit-warn", code: "15", title: "Thiếu khoản dư kỳ này", path: "/app/debit/shortage", story: "US8.03 · US8.04 · US8.05", group: "A6–A8" },
  { id: "qa", code: "16", title: "Hỏi đáp với Piggy", path: "/app/qa", story: "US9.01 · US9.03 · US9.05", group: "A9–A10" },
  { id: "fraud", code: "17", title: "Cảnh báo lừa đảo", path: "/app/transfer", story: "US10.01 · US10.03 · US10.04 · US10.06", group: "A9–A10" },
  { id: "fraud-blacklist", code: "18", title: "Tài khoản trong danh sách đen", path: "/app/transfer/blacklisted", story: "US10.02 · US10.04", group: "A9–A10" },
];

export const BRAND_PAGES = [
  { id: "cover", code: "00", title: "Cover", path: "/brand" },
  { id: "mascot", code: "01", title: "Mascot", path: "/brand/mascot" },
  { id: "expressions", code: "02", title: "Biểu cảm", path: "/brand/expressions" },
  { id: "colors", code: "03", title: "Màu sắc", path: "/brand/colors" },
  { id: "typography", code: "04", title: "Typography", path: "/brand/typography" },
  { id: "voice", code: "05", title: "Giọng điệu & UI chatbot", path: "/brand/voice" },
] as const;
