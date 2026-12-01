# Tài liệu Hệ thống Core Backend (Issues #1 → #4) — Giải thích, Debug & Benchmark

> **Mục đích tài liệu:** Giúp mọi thành viên (kể cả **non-tech**) hiểu rõ phần lõi của **Piggy** từ Issue #1 đến Issue #4 đã làm được gì, mỗi thành phần đóng vai trò gì, và cách kiểm thử (Debug) + đối chiếu kết quả chuẩn (Benchmark) trên dữ liệu thật.
>
> **Cập nhật theo hiện trạng code:** Core Backend (Issues #1–#4: PR #15, #16, #17, #18).

---

## 1. Tổng quan cho người non-tech: Hệ thống hiện tại đang có gì?

Hãy hình dung **Piggy** giống như một **trợ lý tài chính có 2 bộ phận**:

1. **Bộ phận Lõi tính toán & Sổ sách (Core Backend — ĐÃ XONG ở Issues #1 → #4):**
   Giống như **Kế toán trưởng + Chuyên gia toán tài chính + Ngân hàng giả lập (Sandbox)**. Bộ phận này đọc lịch sử giao dịch thật trên Sandbox, tính xem mỗi tháng bạn thực sự dư bao nhiêu tiền an toàn, chia tiền vào từng hũ/quỹ theo công thức chuẩn, và thực hiện trích tiền có biên nhận, không bao giờ sai lệch hay tự bịa số.
2. **Bộ phận Giao tiếp tiếng Việt & Giao diện chính thức (AI Agent + Next.js UI — CHƯA NỐI, thuộc phần Dev B & Frontend):**
   Giống như **Nhân viên tư vấn trò chuyện bằng tiếng Việt tự nhiên** (hiểu câu kiểu *"mua xe 45 củ trong 11 tháng"*, hỏi lại nếu thiếu thông tin) và **Giao diện app chính thức**.

**Vì sao có trang `/test-ui` ngay lúc này?**
Trong lúc chờ ghép AI trò chuyện và app chính thức, Core Backend đã có sẵn một **phòng thí nghiệm kiểm thử** tại `http://localhost:8000/test-ui` (và tài liệu API tự động tại `http://localhost:8000/docs`). Ở đó, bạn nhập trực tiếp con số mục tiêu/thu chi để **kiểm chứng độc lập 100% logic tài chính** mà không cần phụ thuộc vào AI đoán chữ.

### Luồng hoạt động hoàn chỉnh của hệ thống Core hiện nay

```mermaid
flowchart LR
    A["1. Nhập thu chi<br/>(Persona / Tự nhập / CSV)"] --> B["2. Phân tích dòng tiền<br/>(Tính tiền nhàn rỗi & Quỹ khẩn cấp)"]
    B --> C["3. Giải toán danh mục<br/>(Chia 6 sản phẩm & gợi ý Tradeoff)"]
    C --> D["4. Lưu kế hoạch & Tạo nháp<br/>(Xem chi tiết số tiền từng hũ)"]
    D --> E["5. Xác nhận trích tiền Sandbox<br/>(Trừ ví MoMo -> Cộng hũ, có biên nhận)"]
    E --> F["6. Giả lập biến cố & Reload<br/>(F5 giữ nguyên số dư, tiến độ)"]
```

---

## 2. Chi tiết từng Issue (#1 → #4): Đã làm gì & Giải thích từng thành phần

### Issue #1 (PR #15) — Nền móng Dữ liệu & Sổ cái Ngân hàng giả lập

- **Nhiệm vụ:** Xây dựng toàn bộ cấu trúc Cơ sở dữ liệu (Database) và bộ quy tắc hạch toán tiền giả lập để mọi phép tính về sau có nơi lưu trữ bền vững và không bao giờ bị sai số.
- **Những gì đã làm:**
  - **4 bước nâng cấp Database (`alembic` migrations):** `0001_sandbox_core` → `0002_planner_tables` → `0003_cashflow_sources` → `0004_execution_state`.
  - **6 bảng Ngân hàng Sandbox:** `demo_sessions` (phiên demo riêng biệt), `users` (người dùng), `accounts` (ví MoMo, ngân hàng giả lập, các hũ sản phẩm), `transactions` (giao dịch), `ledger_entries` (dòng ghi sổ cái Nợ/Có), `audit_events` (nhật ký kiểm tra lịch sử).
  - **6 bảng Lưu trữ Kế hoạch & Trí nhớ:** `consent_records` (quyền truy cập & trạng thái phiên), `chat_messages` (lịch sử hội thoại), `financial_plans` (các phiên bản kế hoạch v1, v2...), `user_category_rules` (luật phân loại theo người dùng), `user_memory_facts` (ghi nhớ sở thích/sự kiện), `cashflow_transactions_meta` (nhãn phân loại từng giao dịch), cùng bảng `execution_drafts` (lệnh nháp & biên nhận ở Issue #4).
- **Giải thích các thành phần bảo vệ an toàn (cho người non-tech):**
  - **Sổ cái kép (Double-Entry Ledger):** Nguyên tắc *"tiền không tự sinh ra và không tự mất đi"*. Mỗi khi trích 1.000.000 VND từ Ví MoMo vào Túi Thần Tài, hệ thống bắt buộc ghi đồng thời 1 dòng trừ (`DEBIT`) ở Ví và 1 dòng cộng (`CREDIT`) đúng 1.000.000 VND ở Túi Thần Tài. Nếu thiếu một vế, hệ thống hủy giao dịch ngay.
  - **Chặn làm tròn kiểu số lẻ (`VndAmount` trên `BIGINT`):** Tiền Việt Nam luôn được lưu là **số nguyên tuyệt đối** (`StrictInt`). Nếu ai truyền số thập phân (`100000.5`), chữ (`"100000"`) hay giá trị đúng/sai (`True`), hệ thống từ chối ngay từ cửa — tránh hoàn toàn lỗi mất vài đồng lẻ thường gặp ở app tài chính.
  - **Khóa phiên (`lock_session`) & Chống bấm đúp (`idempotency_key`):** Giống như việc khi bạn đang đếm tiền tại quầy thì không cho quầy khác rút cùng xấp tiền đó cùng lúc; và nếu mạng lag khiến bạn bấm nút "Xác nhận" 2 lần liên tiếp, hệ thống nhận ra mã khóa trùng và **chỉ trừ tiền đúng 1 lần**.

---

### Issue #2 (PR #16) — Động cơ Phân tích Dòng tiền (Cashflow Engine)

- **Nhiệm vụ:** Đọc lịch sử giao dịch (hoặc dữ liệu nhập tay/CSV) của **bất kỳ người dùng nào** — không học vẹt kịch bản — để trả lời 4 câu hỏi: *Thu nhập thực sự bao nhiêu? Chi cố định bao nhiêu? Chi biến đổi bị "rò rỉ" ở đâu? Và mỗi tháng dư tối đa bao nhiêu tiền an toàn để đầu tư?*
- **Những gì đã làm & các thành phần chính:**
  - **Hỗ trợ 3 nguồn dữ liệu đầu vào (`POST /api/v1/planner/sessions/{session_id}/cashflow/analyze` và `/cashflow/import-csv`):**
    1. **3 Persona mẫu (`minh_anh`, `tuan_kiet`, `thao_vy`):** Tự động gieo lịch sử 3 tháng gần nhất vào Sandbox theo giờ Việt Nam (`UTC+7`) để test nhanh.
    2. **Tự nhập tay (`manual_cashflow`):** Người dùng tự khai báo thu nhập ổn định, chi cố định, chi biến đổi trung bình.
    3. **Nhập sao kê CSV 4 cột (`date,direction,amount_vnd,memo`):** Có thể dán sao kê ngân hàng/ví bất kỳ để hệ thống tự đọc và tính toán. Lưu ý: nhập CSV chỉ để *phân tích lịch sử*, **không** tự bơm tiền ảo vào Ví MoMo.
  - **Cơ chế xin quyền minh bạch (`consent_granted`):** Nếu người dùng chưa cấp quyền đọc lịch sử (`consent_granted = false`), hệ thống không tự ý đọc Sandbox mà trả về trạng thái `MANUAL_CASHFLOW_REQUIRED` (hoặc lỗi `403` nếu gọi endpoint CSV). Khi tắt quyền rồi bật lại, hệ thống vẫn **giữ nguyên** lô sao kê đã nhập và trí nhớ hội thoại trước đó.
  - **Quy tắc bảo thủ cho Freelancer (`volatility_threshold = 25%`):** Nếu thu nhập các tháng lên xuống thất thường quá 25% (như Thảo Vy: 12tr – 28tr – 15tr), Piggy gắn cờ `volatility_flag = true` và **lấy tháng thu nhập thấp nhất** (12tr) để tính tiền nhàn rỗi thay vì lấy trung bình cộng (18.3tr). Điều này đảm bảo tháng nào ít việc nhất bạn vẫn không bị hụt tiền sinh hoạt.
  - **Lọc chuyển khoản nội bộ (`INTERNAL_TRANSFER`):** Tiền bạn tự chuyển từ ngân hàng sang ví MoMo (hoặc có cờ chuyển nội bộ) sẽ bị loại ra, **không bị tính nhầm là chi tiêu hay thu nhập mới**.
  - **Phát hiện rò rỉ chi tiêu (`leaks`):**
    - Khi phân tích lịch sử giao dịch: cảnh báo nếu một nhóm chi biến đổi vượt quá **15%** thu nhập bảo thủ (`single_leak_warn_ratio = 0.15`) hoặc tổng chi biến đổi vượt **35%** (`var_expense_warn_ratio = 0.35`).
    - Khi dùng **tự nhập tay**: vì chỉ có 1 con số tổng chi biến đổi nên chỉ áp đúng ngưỡng **35%**, không phạt nhầm theo ngưỡng 15%.
  - **Gắn cờ khoản chi lạ (`uncategorized_review_items`):** Chỉ các khoản **chi ra (`OUTFLOW`) trên 500.000 VND** chưa rõ mục đích mới bị gắn cờ nhắc người dùng kiểm tra; khoản thu không rõ không bị gắn nhầm vào đây.
  - **Cổng chờ AI phân loại hàng loạt (`BatchCategorizer`):** Khi Dev B nối LLM vào, những giao dịch chưa rõ danh mục (có ghi chú `memo`) sẽ được gửi hàng loạt cho AI đoán nhãn. Nếu người dùng đã tự tay sửa nhãn (`user_overridden = true`), hệ thống **tuyệt đối không để AI ghi đè lại**.

---

### Issue #3 (PR #17) — Bộ giải toán Danh mục & Phương án Đánh đổi (Portfolio Solver)

- **Nhiệm vụ:** Nhận vào *Tiền nhàn rỗi an toàn* + *Danh sách mục tiêu* + *Mức độ chịu rủi ro (1–5)* → tính bằng công thức tài chính chính xác (`Decimal` lãi kép hàng tháng, không bịa số bằng AI) xem nên chia tiền vào sản phẩm nào, và nếu thiếu tiền thì gợi ý giải pháp thực tế.
- **6 sản phẩm tài chính đang được cấu hình trong `data/policy_config.yaml` (`2026.11.v1`):**

| Mã sản phẩm | Tên hiển thị | Nhóm | Lãi suất kỳ vọng/năm | Mức sụt giảm xấu nhất 12T | Lệnh tối thiểu | Rút tiền |
|---|---|---|---|---|---|---|
| `TUI_THAN_TAI` | Túi Thần Tài (MoMo) | Thanh khoản | **4,0%** | 0% | 10.000 đ | Ngay lập tức (T+0) |
| `TIET_KIEM_NGAN` | Tiết kiệm Online 1–3 tháng | Ngắn hạn | **3,8%** | 0% | 500.000 đ | T+1 ngày |
| `TIET_KIEM_6M` | Tiết kiệm Online 6–12 tháng | Trung hạn | **5,5%** | 0% | 500.000 đ | T+1 ngày |
| `QUY_TRAI_PHIEU` | Quỹ Trái phiếu mở (TCBF / DCIP) | Trái phiếu | **7,5%** | -2% | 100.000 đ | T+3 ngày |
| `QUY_CAN_BANG` | Quỹ Cân bằng (VIBF) | Cân bằng | **10,0%** | -12% | 100.000 đ | T+3 ngày |
| `QUY_CO_PHIEU` | Quỹ Cổ phiếu mở (VESAF / DCDS) | Cổ phiếu | **14,0%** | -28% | 100.000 đ | T+3 ngày |

- **Các quy tắc thông minh & an toàn đã triển khai:**
  - **Luật bảo vệ Quỹ khẩn cấp (3 tháng chi cố định):**
    - Nếu Quỹ khẩn cấp (số dư trong `TUI_THAN_TAI`) chưa đủ 3 tháng chi cố định, dù bạn chọn rủi ro mức 5 (mạo hiểm), hệ thống vẫn **tự động khóa trần rủi ro tối đa mức 2 (`EMERGENCY_FUND_INSUFFICIENT`)** để bảo vệ bạn không mất tiền oan.
    - Hệ thống tự động trích **tối đa 40% ngân sách** để bồi đắp Túi Thần Tài (trừ khi bạn chủ động tích *"Bỏ qua góp quỹ khẩn cấp"*), nhưng với ngân sách eo hẹp luôn **chừa lại ít nhất 1 bước 100.000 VND cho mục tiêu của bạn** nếu mục tiêu cần góp.
  - **Đơn vị làm tròn 100.000 VND & Đa mục tiêu:** Tiền góp được tính làm tròn bội số 100.000 đ, chia theo thứ tự ưu tiên mục tiêu (`HIGH` → `MEDIUM` → `LOW`) và kỳ hạn ngắn trước. Khi hết kỳ hạn 1 mục tiêu, lộ trình ngừng góp thêm vào mục tiêu đó chứ không cộng dư vô hạn.
  - **3 Phương án đánh đổi khi không đủ tiền (`OVER_BUDGET`) — Đảm bảo áp dụng lại là ĐẠT (`FEASIBLE`):**
    1. `EXTEND_HORIZON` (Kéo dài thời gian): Tính chính xác số tháng mới. Đặc biệt khi kéo dài qua các ngưỡng thay đổi rổ sản phẩm (như qua mốc 12, 36, 60 tháng làm lãi suất danh mục thay đổi), bộ giải tính lại theo từng khung chứ không ước lượng sai.
    2. `REDUCE_TARGET` (Giảm số tiền mục tiêu): Tìm mức mục tiêu mới khả thi (luôn nằm trong khoảng `1 ≤ new_target_vnd < target_amount_vnd`).
    3. `CUT_LEAKS` (Cắt chi tiêu rò rỉ): Chỉ đề xuất khi tổng khoản có thể cắt thật từ `leaks` đủ bù **cả phần thiếu của mục tiêu lẫn phần quỹ khẩn cấp tự động tăng theo** khi ngân sách tăng lên.
    - *Quan trọng:* Bộ giải **không bao giờ rò rỉ** mục tiêu nội bộ `__emergency_fund__` ra gợi ý đánh đổi của người dùng.
  - **Biểu đồ 3 kịch bản (`projection_series`):** Vẽ 3 đường từ tháng 0 đến hết kỳ hạn: **Tiền gốc (`principal_vnd`)**, **Kỳ vọng (`expected_vnd`)**, và **Kịch bản xấu 12 tháng (`pessimistic_vnd`)**. Kể cả khi bạn **góp 0 đồng/tháng** (chỉ có vốn đã dành sẵn từ trước), đường kịch bản xấu vẫn tính đúng mức sụt giảm theo rổ sản phẩm của vốn sẵn đó.
  - **Tuân thủ Điều 72 Luật Chứng khoán:** Hệ thống chỉ phân bổ vào quỹ mở/tiết kiệm trong bảng cấu hình, tuyệt đối không tư vấn mã cổ phiếu riêng lẻ và không cam kết lợi nhuận chắc chắn.

---

### Issue #4 (PR #18) — Thực thi Sandbox, Bộ nhớ bền vững & Trang kiểm thử `/test-ui`

- **Nhiệm vụ:** Biến kế hoạch trên giấy thành giao dịch tiền giả lập thật trên Sandbox qua cơ chế xác nhận 2 bước, giữ nguyên trạng thái khi tải lại trang (F5), và cho phép giả lập biến cố thu/chi trực tiếp.
- **Những gì đã làm & các thành phần chính:**
  - **Quy trình xác nhận 2 bước (Human-in-the-loop):**
    1. `POST .../execution-draft`: Tạo một **bản nháp lệnh chuyển tiền** (`draft_id`), liệt kê rõ Ví MoMo trừ tổng bao nhiêu và chuyển vào từng hũ bao nhiêu.
    2. `POST .../execute` (với `confirm: true`): Thực hiện chuyển tiền thật trên Sổ cái Sandbox và xuất **Biên nhận (`receipt`)**.
  - **Kiểm tra an toàn trước & trong khi trừ tiền (Atomic Execution):**
    - Trước khi trừ tiền, hệ thống kiểm tra lại toàn bộ: phiên bản kế hoạch có còn hiệu lực không, `policy_config` có đổi không, dòng tiền hiện tại còn đủ `safe_surplus_vnd` không, Quỹ khẩn cấp có đang thiếu mà danh mục lại lỡ chứa quỹ rủi ro cao không, lệnh có đạt `min_order_vnd` không, Ví MoMo còn đủ số dư không.
    - Toàn bộ bước *trừ Ví → cộng nhiều Hũ → ghi Audit → đổi trạng thái kế hoạch thành `EXECUTED`* nằm trong **1 giao dịch Database duy nhất**. Nếu hũ thứ 2 gặp lỗi (ví dụ hũ bị khóa), toàn bộ hũ thứ 1 và tiền Ví được hoàn nguyên (`rollback`), **không bao giờ có chuyện mất tiền giữa đường**.
    - Nếu người dùng gửi lại đúng `draft_id` đã thực thi trước đó, hệ thống trả về lại đúng biên nhận cũ chứ không trừ thêm tiền.
  - **Bộ nhớ bền vững & Tính tiến độ (`PlannerMemoryStore` + `GET .../state`):**
    - Lưu lịch sử chat (tối đa 10 tin gần nhất), `pending_clarification` (câu hỏi AI đang làm dở), `conversation_summary` (tóm tắt hội thoại) an toàn qua F5 — kể cả khi người dùng **chat trước khi cấp quyền đọc dòng tiền** hoặc 2 luồng chạy song song.
    - Khi có nhiều phiên bản kế hoạch (v1, v2...), hệ thống dùng `expected_active_plan_id` để chống ghi đè nhầm.
    - **Tính `progress_ratio` (Tiến độ mục tiêu):** Lấy *Vốn đã dành riêng của phiên bản hiện tại* + *Tổng các khoản đã thực thi cho cùng `goal_id` ở các lần trước* (không tính nhầm tiền quỹ khẩn cấp tự động vào tiến độ mục tiêu mua xe/laptop). Nếu gặp kế hoạch cũ được lưu theo Contract v1 mà thiếu bản đồ phân bổ theo từng mục tiêu, hệ thống tự khôi phục lại một cách chặt chẽ (chỉ dùng khi khớp 100% với phân bổ sản phẩm đã lưu).
  - **Giả lập giao dịch mới thời gian thực (`POST .../sandbox/transactions/simulate`):**
    - Cho phép bấm ghi nhận ngay 1 khoản chi đột xuất (ví dụ: *"Mua vé concert 3.000.000"*) hoặc 1 khoản thưởng.
    - Hệ thống tính lại dòng tiền ngay lập tức và trả về cảnh báo tiếng Việt rõ ràng kèm `safe_surplus_vnd` mới. (Nếu đang dùng chế độ **tự nhập tay**, khoản chi Sandbox mới được cộng như một khoản phát sinh tháng hiện tại một cách nhất quán, không làm hỏng số nền bạn đã nhập).
  - **Trang kiểm thử Core (`http://localhost:8000/test-ui`):**
    - Chia 4 khu vực trực quan: *(1) Hồ sơ thu chi (Persona / Tự nhập / CSV)* → *(2) Mục tiêu & Thử mức góp bằng thanh trượt (Preview / Lưu)* → *(3) Biểu đồ 3 đường, Số dư Ví & Xác nhận kỳ đầu* → *(4) Giả lập giao dịch mới*.
    - Khi bấm **F5 tải lại trang**: tự đồng bộ lại trạng thái từ DB; **tự động vô hiệu hóa nút "Xác nhận trích tiền Sandbox"** nếu draft đã thực thi, đã chuyển phiên, hoặc đã bị kế hoạch mới hơn thay thế.

---

## 3. Hệ thống hiện tại ĐÃ làm được gì vs. CHƯA làm được gì?

| Thành phần / Endpoint | Trạng thái | Ghi chú chi tiết |
|---|---|---|
| `GET /health` | **ĐÃ CHẠY** | Kiểm tra server sống (`{"status": "ok"}`). |
| `GET /test-ui` | **ĐÃ CHẠY** | Giao diện kiểm thử độc lập phần Core bằng tiếng Việt. |
| `POST /api/v1/planner/sessions/{id}/cashflow/analyze` | **ĐÃ CHẠY** | Cấu hình Persona / Tự nhập / Lịch sử & trả phân tích dòng tiền. |
| `POST /api/v1/planner/sessions/{id}/cashflow/import-csv` | **ĐÃ CHẠY** | Nhập sao kê CSV 4 cột (`date,direction,amount_vnd,memo`). |
| `POST /api/v1/planner/sessions/{id}/plan/solve` | **ĐÃ CHẠY** | Nhận danh sách mục tiêu chuẩn hóa, trả `PREVIEW` hoặc lưu `READY` (v1, v2...). |
| `GET /api/v1/planner/sessions/{id}/state` | **ĐÃ CHẠY** | Đọc số dư Ví MoMo, từng Hũ sản phẩm, kế hoạch active & `progress_ratio`. |
| `POST /api/v1/planner/sessions/{id}/plan/{plan_id}/execution-draft` | **ĐÃ CHẠY** | Tạo lệnh nháp kỳ đầu để người dùng xem trước. |
| `POST /api/v1/planner/sessions/{id}/plan/{plan_id}/execute` | **ĐÃ CHẠY** | Xác nhận trừ tiền Ví MoMo vào các Hũ trên Sandbox & xuất biên nhận. |
| `POST /api/v1/planner/sessions/{id}/sandbox/transactions/simulate` | **ĐÃ CHẠY** | Giả lập thu/chi đột xuất & tính lại `safe_surplus_vnd` ngay lập tức. |
| `POST /api/v1/planner/sessions/{id}/plan/generate` | **CHƯA NỐI (501)** | Cổng cho **Dev B** gắn AI đọc ngôn ngữ tự nhiên (NLP), hỏi làm rõ & RAG sản phẩm. |
| `POST /api/v1/planner/sessions/{id}/plan/{plan_id}/simulate-event` | **CHƯA NỐI (501)** | Nhánh *Should Have (S1)*: Tái cân bằng Glide-path & Stress-test thị trường. |

> **Lưu ý kiến trúc:** Nhờ `Core Backend` đã chốt chặt toàn bộ Sổ cái, Solver và API, khi ghép AI (Dev B) và Next.js UI sau này sẽ **không phải sửa lại logic tính tiền**. Phần ghép cặp chuyển khoản nội bộ ±30 phút (`Should Have S4`) cũng chưa thêm (hiện nhận diện qua cờ `internal` + từ khóa memo), có thể bổ sung sau mốc freeze Must-Have nếu còn thời gian.

---

## 4. Cẩm nang Debug & Benchmark thực chiến

### 4.1. Cách chạy nhanh để kiểm tra bằng trình duyệt

Mở terminal tại thư mục `piggy/backend`:

```powershell
# 1. Đưa database lên phiên bản mới nhất (0004_execution_state)
alembic upgrade head

# 2. Khởi động Backend API
uvicorn app.main:app --reload
```

Sau khi chạy xong, mở trình duyệt:
- **Trang kiểm thử trực quan:** `http://localhost:8000/test-ui`
- **Tài liệu gọi từng API (Swagger):** `http://localhost:8000/docs`

---

### 4.2. Bảng số chuẩn đối chứng (Benchmark) cho 3 Persona mặc định

Cả 3 Persona đều được khởi tạo với **Ví MoMo = `20.000.000 đ`**, **Ngân hàng giả lập = `5.000.000 đ`**, và 1 giao dịch chuyển nội bộ 5.000.000 đ (bị loại khỏi chi tiêu). Khi chạy `POST .../cashflow/analyze` (`consent_granted = true`), kết quả **bắt buộc phải khớp từng đồng** dưới đây:

| Chỉ số | `minh_anh` (Ổn định, thiếu quỹ) | `tuan_kiet` (Thu cao, đủ quỹ) | `thao_vy` (Freelancer biến động) |
|---|---|---|---|
| Thu nhập 3 tháng gần nhất | 13tr / 13tr / 13tr | 26tr / 26tr / 26tr | **12tr / 28tr / 15tr** |
| **Thu nhập bảo thủ (`income_stable_vnd`)** | **13.000.000 đ** | **26.000.000 đ** | **12.000.000 đ** *(lấy tháng thấp nhất)* |
| Cờ thu nhập biến động (`volatility_flag`) | `false` | `false` | **`true`** |
| **Chi cố định (`expense_fixed_vnd`)** | **5.500.000 đ** | **9.000.000 đ** | **5.000.000 đ** |
| Chi biến đổi từng tháng | 2,4tr + 1,8tr + 1,3tr | 1tr + 2tr + 4tr *(tháng mới nhất có 4tr không memo)* | 1tr + 1tr + 2tr |
| **Chi biến đổi TB (`expense_var_avg_vnd`)** | **5.500.000 đ** | **7.000.000 đ** | **4.000.000 đ** |
| **Tiền nhàn rỗi an toàn (`safe_surplus_vnd`)** | **2.000.000 đ** | **10.000.000 đ** | **3.000.000 đ** |
| **Quỹ khẩn cấp (`current / target`)** | **0 / 16.500.000 đ** | **45.000.000 / 27.000.000 đ** *(Đủ)* | **0 / 15.000.000 đ** |
| Trần rủi ro khi chọn `risk_level = 5` | **Bị khóa ở mức `2`** | **Giữ nguyên mức `5`** | **Bị khóa ở mức `2`** |
| Điểm đặc biệt để test Debug | Có cảnh báo rò rỉ chi biến đổi (>35%) | `leaks = []`, có **1 khoản cần review `4.000.000 đ`** | Phải bật cờ `Thu nhập biến động` |

---

### 4.3. 10 Kịch bản Debug & Benchmark bắt buộc kiểm tra

| STT | Tên ca test | Cách thao tác (trên `/test-ui` hoặc Swagger) | Kết quả ĐÚNG kỳ vọng | Dấu hiệu LỖI cần báo sửa |
|---|---|---|---|---|
| **1** | **Zero-Hardcode (Người dùng hoàn toàn mới)** | Tạo phiên mới → tích *"Tự nhập thu chi"* (vd: thu `17.500.000`, cố định `6.000.000`, biến đổi `3.500.000`) + tạo 1 mục tiêu lạ (vd: `88.000.000` trong `14` tháng). | `safe_surplus_vnd = 8.000.000`, `leaks = []`, chia tiền làm tròn `100.000 đ`, không trả dữ liệu của Minh Anh/Tuấn Kiệt. | Trả số cố định giống persona mẫu hoặc lỗi khi nhập tên/số mới. |
| **2** | **Từ chối quyền đọc dữ liệu (`consent = false`)** | Tạo phiên mới → **bỏ tích** *"Đồng ý đọc lịch sử Sandbox"* → bấm *"Phân tích thu chi"*. | Hiện thông báo chưa cấp quyền (`MANUAL_CASHFLOW_REQUIRED`), không tự động nạp persona hay đọc ví. Bật *"Tự nhập thu chi"* thì vẫn chạy tiếp được. | Không tích đồng ý mà vẫn phân tích được ví, hoặc không hiện hướng dẫn tự nhập. |
| **3** | **Freelancer biến động (`thao_vy`)** | Tạo phiên mới → chọn `thao_vy` → Phân tích → nhập mục tiêu `63.000.000` trong `11` tháng, chọn rủi ro mức `5`. | `income_stable_vnd = 12.000.000`, `safe_surplus_vnd = 3.000.000`, `effective_risk_level = 2` (do quỹ khẩn cấp `0 / 15.000.000`). | Dùng thu nhập trung bình (`18.333.333`) hoặc cho phép rủi ro mức 5. |
| **4** | **Quá ngân sách & Khả năng áp dụng Tradeoff (`minh_anh`)** | Chọn `minh_anh` (`safe_surplus = 2.000.000`) → mục tiêu `63.000.000` trong `11` tháng → bấm *"Xem thử"*. | Trạng thái `OVER_BUDGET`. Các phương án trả về (`EXTEND_HORIZON`, `REDUCE_TARGET`) khi nhập lại con số gợi ý đó vào ô mục tiêu/kỳ hạn và bấm *"Xem thử"* phải ra **`FEASIBLE`**. | Gợi ý số tháng/số tiền mới nhưng nhập lại vẫn bị `OVER_BUDGET`, hoặc lộ `__emergency_fund__`. |
| **5** | **Ngưỡng rò rỉ 35% khi tự nhập tay** | Tích *"Tự nhập thu chi"*: Thu `10.000.000`, Cố định `1.000.000`, Biến đổi `3.500.000` → Phân tích. Sau đó thử `3.500.001`. | Với `3.500.000` (đúng 35%): `leaks = []`. Với `3.500.001`: báo rò rỉ cắt đúng `1 đ`. | Nhập `2.000.000`–`3.500.000` đã bị báo rò rỉ (dính nhầm ngưỡng 15%). |
| **6** | **Nhập CSV & Bắt lỗi đầu vào sai** | Dán CSV thiếu cột hoặc ngày tháng tương lai / sai định dạng (`not-a-date`) → *"Phân tích CSV"*. | Báo lỗi **422** rõ ràng, không tạo giao dịch rác. CSV chuẩn 4 cột phân tích bình thường, ví MoMo vẫn giữ nguyên (không tự cộng tiền). | Báo lỗi `500`, hoặc cộng tiền CSV vào số dư Ví MoMo. |
| **7** | **Giả lập biến cố (`simulate`) & Tính lại kế hoạch** | Sau khi có `minh_anh` (`safe_surplus = 2.000.000`), ở mục 4 nhập chi `3.000.000` *"CK mua ve concert"* → *"Thêm giao dịch thử"*. | Tiếng Việt hiển thị chuẩn dấu (không lỗi `?`). Chi tiêu sinh hoạt TB tăng từ `5.500.000 đ` lên `6.500.000 đ`, nên `safe_surplus_vnd` giảm từ `2.000.000 đ` xuống **`1.000.000 đ`**, Ví MoMo giảm `3.000.000 đ` và bảng phương án tự tính lại. | Chữ tiếng Việt bị biến thành dấu `?`, `safe_surplus_vnd` sập về `0 đ`, hoặc bảng kế hoạch bên trên vẫn giữ số cũ. |
| **8** | **Khóa an toàn khi cố thực thi kế hoạch lỗi thời** | Tạo kế hoạch v1 (`2.000.000/tháng`) → chưa xác nhận vội → ghi chi thêm ở mục 4 làm `safe_surplus` tụt xuống dưới `2.000.000` → quay lại bấm *"Chuẩn bị lệnh góp"* / *"Xác nhận"*. | Hệ thống **chặn (HTTP 409)**, báo dòng tiền đã thay đổi yêu cầu tính lại kế hoạch. Số dư Ví **không bị trừ**. | Vẫn trừ tiền Ví theo kế hoạch v1 cũ dù tiền nhàn rỗi không còn đủ. |
| **9** | **F5 Reload & Chống bấm lặp (`idempotency`)** | Bấm *"Chuẩn bị lệnh góp"* → *"Xác nhận trích tiền Sandbox"* → **bấm F5 tải lại trang**. Thử thêm trường hợp chuẩn bị lệnh (chưa xác nhận) rồi F5. | Sau khi đã thực thi + F5: số dư Ví giảm, Hũ tăng, trạng thái là `EXECUTED`, có `Tiến độ mục tiêu (%)`, nút *"Xác nhận"* **bị khóa (`disabled`)**. Nếu chưa thực thi + F5: nút *"Xác nhận"* sáng lại đúng draft đó. | F5 xong bị mất hết số dư/kế hoạch, hoặc draft đã thực thi rồi mà nút *"Xác nhận"* vẫn bấm được. |
| **10** | **Tiến độ đa mục tiêu không tính nhầm Quỹ khẩn cấp** | Với `minh_anh` (thiếu EF), tạo 2 mục tiêu, lưu và thực thi kỳ 1 (lúc này hệ thống trích 40% vào Túi Thần Tài cho EF, 60% cho mục tiêu) → xem `progress_ratio` ở `GET /state`. | `progress_ratio` **chỉ cộng phần tiền đã góp cho mục tiêu user** (+ vốn sẵn), tuyệt đối không lấy phần tiền vào Quỹ khẩn cấp tính thành tiến độ mua laptop/xe. | Cộng cả số dư Túi Thần Tài (EF) vào % hoàn thành mục tiêu, làm % nhảy vọt sai. |

---

### 4.4. Bảng tra cứu nhanh Mã lỗi HTTP khi Debug

Khi thấy thông báo lỗi trên `/test-ui` hoặc trong tab Network/Swagger:

| Mã lỗi | Ý nghĩa bằng ngôn ngữ thường | Nguyên nhân phổ biến & Cách xử lý |
|---|---|---|
| **400** | Ví không đủ tiền | Số dư Ví MoMo hiện tại nhỏ hơn tổng lệnh cần góp → Nạp thêm tiền qua mục 4 (`INFLOW`) hoặc giảm mức góp. |
| **403** | Chưa được cấp quyền đọc dữ liệu | Gọi `/cashflow/import-csv` khi `consent_granted = false` → Tích *"Đồng ý đọc lịch sử Sandbox"*. |
| **404** | Không tìm thấy phiên / kế hoạch / bản nháp | Gọi `GET /state` trên một `session_id` hoàn toàn chưa từng phân tích thu chi hoặc sai `plan_id`. |
| **409** | Xung đột trạng thái hoặc phiên bản | Gọi `/plan/solve` trước khi phân tích thu chi; hoặc kế hoạch vừa bị thay đổi bởi tab khác / giao dịch mới → Tải lại trạng thái và lưu lại phiên bản mới. |
| **422** | Dữ liệu đầu vào không hợp lệ | Nhập tiền là số âm/số lẻ, kỳ hạn `0` hoặc `> 1200`, CSV sai 4 cột, ngày tương lai, hoặc sai `persona_id` → Kiểm tra lại ô vừa nhập. |
| **500** | Lỗi hệ thống nội bộ thực sự | Lỗi lập trình ngoài dự kiến (không phải lỗi nhập liệu) → Mở terminal server lấy traceback gửi Dev A. |
| **501** | Tính năng chưa nối xong | Gọi nhầm vào `/plan/generate` (chờ Dev B) hoặc `/simulate-event` (Should Have S1). Dùng `/plan/solve` hoặc `/test-ui` để test Core. |

---

### 4.5. Baseline kiểm thử tự động hiện tại (trước merge vào `develop`)

Để benchmark xem code có bị hỏng sau mỗi lần sửa hoặc ghép nhánh mới của Dev B, luôn chạy các lệnh kiểm tra gốc trong `piggy/backend`:

1. **Toàn bộ bộ test Python (SQLite local & PostgreSQL 16 trên CI):**
   `python -m pytest -q --tb=short` → **468+ passed** (toàn bộ Core, AI orchestrator và bộ regression `test_review_bugfixes.py`).
2. **Kiểm tra JavaScript trang `/test-ui` (khôi phục nút, `0 đ` và thu hồi consent):**
   `node --test tests/ui_restore.test.mjs` → **5/5 subtests passed**.
3. **Kiểm tra chuẩn code & bảo toàn Contract v1:**
   `ruff check ... --select F,B` trên toàn bộ mã vừa sửa/thêm đạt **All checks passed**; `data/policy_config.yaml` nâng lên `2026.11.v3`, và `app/schemas/planner.py` + `app/services/planner_contracts.py` giữ **0 thay đổi** so với `develop`.

### 4.6. Logic để giai đoạn sau

Mức rủi ro dưới đây phản ánh phạm vi ảnh hưởng khi triển khai, gồm thay đổi số tiền, số dư, hợp đồng API và khả năng phục hồi sau lỗi.

| Nhóm logic | Hạng mục | Rủi ro khi triển khai | Điều kiện nghiệm thu |
| --- | --- | --- | --- |
| Dòng tiền và ngân sách | **BR-02 · Khoản dư dài hạn và khoản dư kỳ này** | **Cao.** Công thức mới đổi mức góp, đề xuất điều chỉnh, biểu đồ và điều kiện xác nhận. Một khoản chi đột xuất có thể bị trừ hai lần nếu đã xuất hiện trong sao kê. | Xác định độ phủ tháng, trung vị chi linh hoạt và cách gắn khoản chi một lần với kỳ của nó. Kiểm tra một biến cố chỉ làm giảm ngân sách kỳ chịu tác động, kể cả khi nhập lại qua chat hoặc CSV. |
| Dòng tiền và ngân sách | **BR-06 · Số dư nhàn rỗi 30 ngày** | **Cao.** Gợi ý chuyển có thể dùng nhầm tiền dành cho hóa đơn hoặc mục tiêu. Dữ liệu lịch sử trước ngày mở phiên có thể chưa đủ để suy ra số dư thấp nhất. | Dựng lại số dư khả dụng từ sổ cái và mốc đầu kỳ theo ngày Việt Nam. Trừ tiền đã giữ chỗ theo mục tiêu, quy định hành vi khi thiếu lịch sử và đối soát trước khi gợi ý chuyển. UI demo hiện dùng số dư ví tại thời điểm đọc. |
| Hoạch định và phân bổ | **BR-07 · Waterfall 100% cho cả Core và optimizer** | **Rất cao.** Thứ tự dùng tiền đổi đồng thời ở lập kế hoạch, nhiều mục tiêu, phương án đánh đổi và phiếu góp. Một phương án đang khả thi có thể hụt đích khi dành các tháng đầu xây quỹ. | Chốt một lịch góp dùng chung cho roadmap, xem trước, lưu và tạo phiếu. Kiểm thử quỹ đã đủ, bỏ qua tháng đầu, giao pha lẻ, kỳ hạn ngắn và kế hoạch đã lưu. Core và optimizer hiện giữ quy tắc trích quỹ linh hoạt. |
| Sổ cái và thực thi | **BR-09 · Ví chờ gom 3 triệu theo mục tiêu** | **Rất cao.** Thêm trạng thái tiền giữ chỗ, mở sổ và ghi nhận tiến độ. Retry hoặc ghi sổ dở dang có thể tạo hai lệnh hoặc giải phóng nhầm tiền đã dành riêng. | Chốt cách định danh khoản chờ, giới hạn mở sổ, xử lý phần chưa đủ trước ngày đích và quy tắc hủy. Kiểm thử mỗi đồng chỉ được tính một lần giữa ví khả dụng, quỹ dự phòng, ví chờ và sổ tiết kiệm. |
| Điều khoản và xác nhận | **BR-16 · Xác nhận điều khoản Túi Thần Tài lần đầu** | **Cao.** Một lỗi tại bước xác nhận có thể cho thực thi khi thiếu bằng chứng đã đọc hoặc chặn nhầm người đã đồng ý. | Lưu bằng chứng theo phiên bản điều khoản, kiểm tra ở bước xác nhận và giữ việc trả lại biên nhận cũ khi retry một phiếu đã thực thi. |
| Xác thực và tích hợp | **BR-15 · Sinh trắc học và OTP thật** | **Rất cao.** Mở rộng từ sandbox sang luồng đối tác có định danh, hết hạn, thay đổi thiết bị và trạng thái thực thi chưa rõ. | Ràng buộc thử thách với số tiền, đích và mã phiếu. Kiểm thử hết hạn, retry, khóa sau số lần sai và đối soát giao dịch khi phản hồi đối tác bị mất. Tổng ngày hiện phục vụ quyết định xác thực mô phỏng trong sandbox. |
