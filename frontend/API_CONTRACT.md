# Piggy · Hợp đồng API đề xuất cho backend FastAPI

Chế độ live dùng các đường dẫn và kiểu trong [planner.ts](src/core/api/planner.ts), tiếp nối hợp đồng FastAPI tại `/api/v1/planner`. Bảng dưới mô tả bản thiết kế dùng cho chế độ mock.

Cả bản **web** (`web/src/core/api`) và **mobile** (`mobile/src/core/api`) gọi backend qua cùng một lớp API. Bảng dưới là **đề xuất** dựng từ nội dung và luồng của 22 màn; nếu backend đã có `/openapi.json`, chỉ cần sửa đường dẫn trong `src/core/api/endpoints.ts` và kiểu dữ liệu trong `src/core/types.ts`, các màn hình không phải đổi.

## Quy ước chung

| Mục | Quy ước |
|---|---|
| Base URL | `…/api/v1` (đặt qua biến môi trường, xem README từng bản) |
| Tên trường | Backend dùng `snake_case` (Pydantic). Client **tự đổi** `camelCase ⇄ snake_case` cả chiều gửi và nhận. |
| Xác thực | `Authorization: Bearer <token>`. Web đọc token ở `localStorage["piggy.token"]`, mobile ở `expo-secure-store` key `piggy.token`. Đổi trong `src/core/api/setup.ts`. |
| Lỗi | Trả `{"detail": "..."}` hoặc `{"detail": [{"msg": ...}]}` như FastAPI mặc định → client ném `ApiError(status, message, detail)`. |
| Chống trùng lệnh | Các lệnh di chuyển tiền gửi header `Idempotency-Key`. Key được tạo **một lần** khi người dùng bấm xác nhận và giữ nguyên nếu bấm lại/thử lại. Backend nên lưu key ≥ 24h và trả lại kết quả cũ khi gặp key trùng. |
| Tiền | Số nguyên VND (`int`), không gửi chuỗi đã định dạng. |
| Ngày | ISO `YYYY-MM-DD`; tháng kế hoạch là số thứ tự `1..n` (tháng 1 = 12/2026 trong dữ liệu mẫu). |
| Timeout | 15 giây (đổi qua `configureApi({ timeoutMs })`). |

> **Quy tắc số liệu:** mọi con số tài chính và kết quả tính toán (khoản dư, quỹ khẩn cấp, hệ số N, mức rủi ro, kế hoạch 3 giai đoạn, phương án thiếu tiền, phiếu trích…) **lấy từ backend**. Client chỉ định dạng để hiển thị. File `src/core/api/mock.ts` tái hiện công thức của bản thiết kế **chỉ để xem giao diện**; không dùng làm nguồn tính toán khi tích hợp.

## Danh sách endpoint

Kiểu dữ liệu nằm ở `src/core/types.ts` (giống hệt nhau ở web và mobile).

### Ví & đồng ý dữ liệu (A1)
| Hàm client | Method | Path | Body | Trả về | Màn |
|---|---|---|---|---|---|
| `api.wallet.summary()` | GET | `/wallet/summary` | – | `WalletSummary` | Trang chủ |
| `api.consent.save(c)` | PUT | `/consents` | `ConsentState` | `ConsentState` | 01 |
| `api.dataSource.samples()` | GET | `/profiles/samples` | – | `SampleProfile[]` | 02 |
| `api.dataSource.select(mode, profileId?)` | POST | `/profiles/select` | `{mode, profile_id}` | `{ok}` | 02 |
| `api.dataSource.manualEstimate(i)` | POST | `/cashflow/manual-estimate` | `ManualEstimateInput` | `ManualEstimateResult` | 02 |

### Dòng tiền (A2)
| Hàm client | Method | Path | Body | Trả về | Màn |
|---|---|---|---|---|---|
| `api.cashflow.summary()` | GET | `/cashflow/summary` | – | `CashflowSummary` | 03 |
| `api.cashflow.breakdown()` | GET | `/cashflow/breakdown` | – | `CashflowBreakdown` | 03b |
| `api.cashflow.recalc(b)` | POST | `/cashflow/breakdown/recalculate` | `CashflowBreakdown` | `CashflowRecalc` | 03b (gọi lại mỗi lần sửa, debounce 150 ms, **không lưu**) |
| `api.cashflow.save(b)` | PUT | `/cashflow/breakdown` | `CashflowBreakdown` | `CashflowRecalc` | 03b “Lưu và quay lại” |

### Mục tiêu (A3)
| Hàm client | Method | Path | Body | Trả về | Màn |
|---|---|---|---|---|---|
| `api.goals.chat()` | GET | `/goals/chat` | – | `GoalChatState` | 04 |
| `api.goals.sendMessage(text)` | POST | `/goals/chat/messages` | `{text}` | `GoalChatState` | 04 |
| `api.goals.suggestions()` | GET | `/goals/suggestions` | – | `string[]` | 05 |
| `api.goals.validate(g)` | POST | `/goals/validate` | `GoalDraft` | `GoalValidation` | 05 (debounce) |
| `api.goals.create(g)` | POST | `/goals` | `GoalDraft` | `{id}` | 05 |

### Quỹ khẩn cấp (A4)
| Hàm client | Method | Path | Body | Trả về | Màn |
|---|---|---|---|---|---|
| `api.emergency.essentials()` | GET | `/emergency-fund/essentials` | – | `EssentialItem[]` | 06 |
| `api.emergency.evaluate(items)` | POST | `/emergency-fund/essentials/evaluate` | `{items}` | `EssentialsEvaluation` | 06 (debounce, không lưu) |
| `api.emergency.confirm(items)` | PUT | `/emergency-fund/essentials` | `{items}` | `EssentialsEvaluation` | 06 “Xác nhận số liệu” |
| `api.emergency.calculate(f)` | POST | `/emergency-fund/calculate` | `EmergencyFactors` | `EmergencyFundResult` | 07 |

### Khẩu vị rủi ro (A5)
| Hàm client | Method | Path | Body | Trả về | Màn |
|---|---|---|---|---|---|
| `api.risk.questions()` | GET | `/risk/questions` | – | `RiskQuestion[]` | 08 |
| `api.risk.score(answers)` | POST | `/risk/score` | `{answers: number[]}` | `RiskProfile` | 08b |
| `api.risk.profile()` | GET | `/risk/profile` | – | `RiskProfile` | 09 |

### Kế hoạch & Bản xem thử (A6–A7)
| Hàm client | Method | Path | Body | Trả về | Màn |
|---|---|---|---|---|---|
| `api.plans.current()` | GET | `/plans/current` | – | `Plan` | 10 |
| `api.plans.shortfallOptions()` | GET | `/plans/current/shortfall-options` | – | `ShortfallOption[]` | 11 |
| `api.plans.preview(optionId)` | POST | `/plans/current/previews` | `{option_id}` | `PlanPreview` | 11 → 12 |
| `api.plans.commit(previewId)` | POST | `/plans/previews/{id}/commit` | – + `Idempotency-Key` | `CommitResult` | 12 |
| `api.plans.discard(previewId)` | DELETE | `/plans/previews/{id}` | – | `{ok}` | 12 |

### Túi Thần Tài & trích tiền (A4.08, A8)
| Hàm client | Method | Path | Body | Trả về | Màn |
|---|---|---|---|---|---|
| `api.ttt.suggestion()` | GET | `/ttt/idle-suggestion` | – | `IdleSuggestion` | 13 |
| `api.ttt.preview(amount)` | POST | `/ttt/transfers/preview` | `{amount}` | `TransferPreview` | 13 |
| `api.ttt.transfer(amount, pin, key)` | POST | `/ttt/transfers` | `{amount, pin}` + `Idempotency-Key` | `TransferResult` | 13 |
| `api.debits.pending()` | GET | `/debits/pending` | – | `DebitSlip` | 14 |
| `api.debits.confirm(id, pin, key)` | POST | `/debits/{id}/confirm` | `{pin}` + `Idempotency-Key` | `DebitConfirmResult` | 14 |
| `api.debits.cancel(id)` | POST | `/debits/{id}/cancel` | – | `{ok}` | 14 |
| `api.debits.shortage(id)` | GET | `/debits/{id}/shortage` | – | `DebitShortage` | 15 |
| `api.debits.postponePreview(id)` | POST | `/debits/{id}/postpone/preview` | – | `PlanPreview` | 15 |
| `api.debits.postponeCommit(id)` | POST | `/debits/{id}/postpone/commit` | – + `Idempotency-Key` | `CommitResult` | 15 |

### Hỏi đáp & chống lừa đảo (A9–A10)
| Hàm client | Method | Path | Body | Trả về | Màn |
|---|---|---|---|---|---|
| `api.assistant.history()` | GET | `/assistant/messages` | – | `AssistantAnswer[]` | 16 |
| `api.assistant.ask(question)` | POST | `/assistant/messages` | `{question}` | `AssistantAnswer` | 16 |
| `api.transfers.draft(id)` | GET | `/transfers/drafts/{id}` | – | `TransferDraft` | 17, 18 |
| `api.transfers.assess(d)` | POST | `/fraud/assess` | `TransferDraft` | `FraudAssessment` | 17, 18 |
| `api.transfers.report(d, reason?)` | POST | `/fraud/reports` | `TransferDraft & {reason}` | `{ok}` | 17, 18 |
| `api.transfers.override(d)` | POST | `/fraud/overrides` | `TransferDraft` | `{ok}` | 17 “Vẫn chuyển” (xác nhận lần 2) |

> PIN trong bản giao diện là giá trị giả `123456` để xem luồng. Khi tích hợp, thay `PinSheet` bằng màn nhập PIN/sinh trắc học của app chủ; không lưu PIN ở client.
