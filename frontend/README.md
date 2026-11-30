# Piggy · Web (Next.js)

Mã nguồn giao diện **Piggy, trợ lý tài chính AI trong ví**, bản web. Gồm 28 màn:

- 6 trang Brand guideline
- Trang chủ (điểm vào)
- 21 màn luồng khách hàng Must Have

Responsive cho cả điện thoại và desktop.

- **Stack:** Next.js 16 (App Router, Turbopack, Cache Components) · React 19 · TypeScript · Tailwind CSS v4
- **Font:** Be Vietnam Pro (đóng gói qua `@fontsource`, không cần mạng khi build)
- **Dữ liệu:** `live` dùng API sandbox của Piggy. `mock` dùng dữ liệu mẫu cho đủ 28 màn thiết kế.

## Chạy thử

Yêu cầu Node.js ≥ 20.9 (đã thử với Node 22).

```bash
cd frontend
npm ci
cp .env.example .env.local      # mặc định NEXT_PUBLIC_API_MODE=live
npm run dev                     # http://localhost:3000
```

| Lệnh | Việc |
|---|---|
| `npm run dev` | Chạy dev server |
| `npm run build` && `npm start` | Build production và chạy (toàn bộ route được prerender tĩnh) |
| `npm run lint` | ESLint (cấu hình `eslint-config-next`, gồm luật React Compiler) |
| `npm run typecheck` | `tsc --noEmit` |

Các trang chính:

- `/`: mục lục 28 màn.
- `/brand`: Brand guideline.
- `/app`: Trang chủ ví, nơi bắt đầu luồng khách hàng.

## Kết nối backend FastAPI

Chạy migrations và FastAPI theo [hướng dẫn backend](../backend/README.md), rồi mở `http://localhost:3000/app`. Thiết lập provider của backend để chat xử lý những câu cần LLM.

```bash
# .env.local
NEXT_PUBLIC_API_MODE=live
NEXT_PUBLIC_API_BASE_URL=http://localhost:8000/api/v1
```

- Client `src/core/api/planner.ts` gọi các route `/api/v1/planner/sessions/{session_id}/...`. Trình duyệt lưu mã phiên để tải lại số dư, kế hoạch và lịch sử chat từ FastAPI.
- Luồng live hỗ trợ hồ sơ mô phỏng, CSV có đồng ý, nhập tay, thu hồi quyền đọc, dòng tiền, giao dịch ví sandbox, chat, biểu mẫu mục tiêu và góp kỳ đầu.
- Màn quỹ khẩn cấp lưu mục tiêu `E × N`. Bộ câu hỏi rủi ro lưu kết quả theo phiên. Màn kế hoạch dùng ngân sách thử nghiệm và hiển thị roadmap, benchmark và chứng chỉ từ Core.
- Phiếu góp hiển thị cấp xác thực mô phỏng và yêu cầu xác nhận riêng cho kỳ đầu. Nếu Core trả xung đột, quay lại kế hoạch để tính lại và tạo phiếu mới.
- Trang `/` dẫn về `/app` trong chế độ live. Mục lục bàn giao, Brand, chuyển riêng vào Túi Thần Tài, xử lý thiếu hụt kỳ góp và chống lừa đảo có trong chế độ `mock`. Xem [hợp đồng API đề xuất](API_CONTRACT.md) cho bản thiết kế.
- Khởi động lại dev server hoặc build lại sau khi đổi `NEXT_PUBLIC_*`.

**Nguyên tắc số liệu.** Mọi con số tài chính đều đến từ API và không tính ở màn hình. Trong chế độ mock, `src/core/api/mock.ts` tái hiện công thức của bản thiết kế chỉ để xem giao diện.

**Dữ liệu tạm của chế độ mock.** Có 2 store module-level giữ lựa chọn tạm:

- `riskAnswersStore`: các đáp án ở màn 08, chuyển sang màn 08b.
- `planPreviewStore`: phương án chọn ở màn 11, chuyển sang màn 12.

Chế độ live dùng kết quả Suitability theo phiên và chỉ lưu kế hoạch khi người dùng xác nhận bản xem thử.

## Cấu trúc thư mục

```
src/
├─ app/                       # Route (App Router)
│  ├─ page.tsx                # Mục lục 28 màn
│  ├─ brand/…                 # 6 trang brand guideline + layout có thanh điều hướng
│  └─ app/…                   # 22 route luồng KH, bọc trong AppFrame
├─ core/                      # ⚑ Dùng chung, giống hệt bản mobile
│  ├─ types.ts                # Kiểu dữ liệu domain
│  ├─ format.ts               # Định dạng VND, %, số (vi-VN)
│  ├─ routes.ts               # Danh sách màn, path, mã user story
│  ├─ useApi.ts               # useApi / useDebouncedApi / useMutation
│  └─ api/
│     ├─ client.ts            # fetch, snake_case, ApiError, Idempotency-Key, timeout
│     ├─ endpoints.ts         # Toàn bộ hàm gọi API (live ↔ mock)
│     ├─ mock.ts              # Dữ liệu mẫu, chỉ để xem giao diện
│     └─ setup.ts             # (riêng web) đọc biến môi trường NEXT_PUBLIC_*
├─ components/
│  ├─ ui/                     # Button, Card, Notice, Tag, Checkbox, PillTabs, Sheet, Field…
│  ├─ piggy/                  # Mascot, Avatar, Screen/Header, AiBubble, BottomBar, PinSheet, TttLegal…
│  ├─ charts/                 # CashflowBars, PlanChart (SVG, có tooltip), NStackBar
│  └─ shell/                  # AppFrame (khung responsive), BrandNav
├─ screens/
│  ├─ flow/                   # 21 màn luồng KH + HomeScreen
│  └─ brand/                  # 6 trang brand
└─ lib/                       # cn(), useQueryParam()
public/piggy/                 # Ảnh mascot: 6 biểu cảm, mặt, toàn thân, turnaround
```

## Responsive

`AppFrame` (`src/components/shell/AppFrame.tsx`) thay đổi theo độ rộng màn hình:

| Độ rộng | Cách hiển thị |
|---|---|
| < 768px | Toàn màn hình, giống app thật |
| ≥ 768px | Cột ứng dụng rộng 430px, căn giữa, bo góc |
| ≥ 1024px | Thêm thanh bên trái liệt kê toàn bộ màn để chuyển nhanh khi review |

Ngoài ra:

- Bottom sheet và thanh nút dưới cùng luôn bám theo cột ứng dụng.
- Trang Brand guideline dàn lưới 1 → 2 → 3 cột theo độ rộng.

## Design tokens

Khai báo trong `src/app/globals.css` (`@theme`), dùng như class Tailwind thường, ví dụ `bg-pink-400`, `text-visor-700`, `rounded-card`, `shadow-float`.

| Nhóm | Token |
|---|---|
| Hồng Piggy | `pink-25/50/200/400/600/700`, gốc `#FE7FB4`, rose `#D54E82` |
| Tím Visor | `visor-50/200/400/700/900`, Midnight `#1B153C` = `ink` |
| Vàng Xu | `gold-50/200/400/600/800`, gốc `#FFD700`, chỉ dùng cho khoảnh khắc được thưởng |
| Trạng thái | `success-*`, `warn-*`, `danger-*`, `info-*` |
| Bo góc | `rounded-btn` 12 · `rounded-field` 14 · `rounded-card` 18 · `rounded-hero` 22 · `rounded-t-sheet` 28 |
| Bóng | `shadow-float` (nút nổi), `shadow-bubble` (bong bóng gợi ý) |

## Bản đồ màn ↔ user story

| Mã | Màn | Route | User story |
|---|---|---|---|
| 06 | Điểm vào trên Trang chủ | `/app` | Entry |
| 00 | Giới thiệu trợ lý AI | `/app/intro` | US1.06 |
| 01 | Đồng ý dữ liệu | `/app/consent` | US1.01 |
| 02 | Chọn nguồn dữ liệu | `/app/data-source` | US1.02 · US1.03 |
| 03 | Dòng tiền | `/app/cash-flow` | US2.02 |
| 03b | Cách Piggy tính dòng tiền | `/app/cash-flow/detail` | US2.02 |
| 04 | Đặt mục tiêu qua chat | `/app/goal/chat` | US3.02 |
| 05 | Đặt mục tiêu bằng biểu mẫu | `/app/goal/form` | US3.01 |
| 06 | Chi tiêu thiết yếu | `/app/emergency/essentials` | US4.02 |
| 07 | Hệ số N & quỹ mục tiêu | `/app/emergency/fund` | US4.03 · US4.05 |
| 08 | 3 câu hỏi khẩu vị rủi ro | `/app/risk/quiz` | US5.01 |
| 08b | Piggy đang tính toán | `/app/risk/calculating` | Màn phụ |
| 09 | Kết quả mức rủi ro | `/app/risk/result` | US5.04 |
| 10 | Kế hoạch 3 giai đoạn | `/app/plan` | US6.06 · US6.08 |
| 11 | 3 phương án khi thiếu tiền | `/app/plan/shortfall` | US6.07 |
| 12 | Bản xem thử | `/app/plan/preview` | US7.01 · US7.02 |
| 13 | Chuyển vào Túi Thần Tài | `/app/ttt` | US4.08 · US4.09 |
| 14 | Phiếu trích kỳ đầu | `/app/debit` | US8.01 |
| 15 | Thiếu khoản dư kỳ này | `/app/debit/shortage` | US8.03 · US8.04 · US8.05 |
| 16 | Hỏi đáp với Piggy | `/app/qa` | US9.01 · US9.03 · US9.05 |
| 17 | Cảnh báo lừa đảo | `/app/transfer` | US10.01 · US10.03 · US10.04 · US10.06 |
| 18 | Tài khoản trong danh sách đen | `/app/transfer/blacklisted` | US10.02 · US10.04 |

Trang Brand guideline:

| Route | Nội dung |
|---|---|
| `/brand` | Bìa |
| `/brand/mascot` | Mascot |
| `/brand/expressions` | Biểu cảm |
| `/brand/colors` | Màu sắc |
| `/brand/typography` | Typography |
| `/brand/voice` | Giọng điệu & UI chatbot |

## Ghi chú khi tích hợp

- **Màn 08b (Piggy đang tính toán).**
  - Màn có 4 bước, mỗi bước 1,1 giây, chỉ để thể hiện tiến trình (`CalculatingScreen.tsx`, hằng `STEP_MS`).
  - Khi nối backend, nên chuyển sang màn kết quả khi `api.risk.score` trả về, giữ tối thiểu khoảng 1 giây để người dùng đọc kịp.
- **Màn Trang chủ.** Đây là wireframe của app chủ (khối xám). Chỉ phần Piggy (bong bóng gợi ý, nút nổi) thuộc phạm vi bàn giao.
- **Nhập PIN.** `PinSheet` dùng PIN giả. Khi tích hợp, thay bằng màn xác thực của app chủ.
- **Nội dung pháp lý.** Các nội dung sau dùng câu chữ của bản thiết kế, cần pháp chế duyệt trước khi phát hành:
  - Thông báo pháp lý Túi Thần Tài (`TTT_LEGAL`, `TTT_RISK` trong `mock.ts`).
  - Các dòng “Không phải lời khuyên đầu tư”.
- **Hằng số giữ nguyên theo thiết kế.**
  - Số tiền, tên người, mã phiếu (PG-7F3A21…) chỉ là dữ liệu mẫu.
  - Ngày mẫu lấy mốc tháng 12/2026 = tháng 1 của kế hoạch.
