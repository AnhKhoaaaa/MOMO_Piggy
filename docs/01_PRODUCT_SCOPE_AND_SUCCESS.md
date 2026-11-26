# Phạm vi Sản phẩm & Tiêu chí Thành công — Piggy

**Tóm tắt ý tưởng cốt lõi:** Người dùng đặt mục tiêu tài chính (ngắn hạn, dài hạn hoặc nhiều mục tiêu cùng lúc) bằng tiếng Việt tự nhiên. Hệ thống đọc lịch sử thu chi của người dùng để biết sức tiết kiệm thực tế, rồi tự động lập lộ trình phân bổ dòng tiền vào các nguồn đầu tư lớn nhỏ phù hợp (từ nguồn an toàn rút ngay đến các quỹ tăng trưởng), có thể tương tác kéo chỉnh và bấm thực thi thử ngay trên ví sandbox.

**Đối tượng người dùng mục tiêu (Target Users):** Người trẻ Việt Nam 22–30 tuổi (sinh viên mới ra trường, nhân viên văn phòng, freelancer) có thu nhập hoặc tiền nhàn rỗi nhưng chưa biết cách kiểm soát rò rỉ chi tiêu và chia vốn vào các kênh tích lũy/đầu tư phù hợp kỳ hạn (đại diện qua 3 Persona: *Minh Anh*, *Tuấn Kiệt*, *Thảo Vy*).

---

## 1. Luồng trải nghiệm chính (4 bước liền mạch)

1. **Đọc & Phân tích Dòng tiền theo thời gian thực (Cashflow Profiler trên Sandbox 2 lớp):**
   Piggy hoạt động như một lớp trợ lý AI đặt phía trên **Ví/Ngân hàng Sandbox** (`Fintech-Sandbox-API`). Người dùng chọn đồng ý cho đọc lịch sử giao dịch (hoặc từ chối để chuyển sang tự nhập tay 3 số thu/chi), chọn hồ sơ mẫu hoặc **bấm tạo một giao dịch mới ngay trên ví giả lập**. Hệ thống phân loại *Thu nhập ổn định*, *Chi phí cố định*, *Chi phí biến đổi* để tính **Tiền nhàn rỗi an toàn mỗi tháng**, chỉ rõ điểm rò rỉ chi tiêu, kèm **khảo sát khẩu vị rủi ro 3 câu nhanh** (có nút bỏ qua để gán mặc định Mức 2 - Thận trọng).
2. **Đặt Mục tiêu Ngôn ngữ Tự nhiên (Natural Language Goal):**
   Người dùng gõ tự do (kèm tiếng lóng như *"để dành 50 củ đi Nhật cuối năm sau, với 400tr mua chung cư trong 5 năm"*). AI bóc tách thành các mục tiêu có số tiền và thời hạn. Nếu thiếu thông tin (ví dụ thiếu số tháng), AI hỏi lại đúng 1 câu ngắn.
3. **Lập Lộ trình Phân bổ Nguồn Lớn Nhỏ (Dynamic Allocation & Roadmap):**
   Động cơ tính toán chia tiền nhàn rỗi hàng tháng vào các giỏ sản phẩm thật theo thứ tự ưu tiên:
   * **Lớp đệm bảo vệ:** Quỹ khẩn cấp (3 tháng chi cố định) đặt tại nguồn thanh khoản 24/7 (Túi Thần Tài).
   * **Giỏ ngắn hạn (< 3 năm):** Gửi Tiết kiệm Online hoặc Chứng chỉ quỹ Trái phiếu (giữ vốn, biến động thấp).
   * **Giỏ trung & dài hạn (≥ 3 năm):** Kết hợp Quỹ Trái phiếu, Quỹ Cân bằng và Quỹ Cổ phiếu theo mức chịu rủi ro.
   Hiển thị biểu đồ tăng trưởng theo thời gian (gốc đóng góp vs. tiền lãi kép) và mức sụt giảm tối đa trong kịch bản thị trường xấu. Nếu mục tiêu vượt quá sức tài chính hiện tại, hệ thống tự tính ra **3 phương án điều chỉnh cụ thể** (kéo dài thêm X tháng, giảm mục tiêu xuống Y triệu, hoặc bớt Z đồng chi tiêu biến đổi).
4. **Tương tác, Bảo toàn vốn & Thực thi Sandbox:**
   Người dùng kéo thanh trượt thử thay đổi mức góp hàng tháng để xem ngày hoàn thành dịch chuyển ra sao. Khi ưng ý, bấm **"Thực thi kỳ đầu trên Ví Sandbox"** để hệ thống trừ tiền ví giả lập và chuyển vào các giỏ đầu tư, cập nhật tiến độ ngay lập tức.

---

## 2. Tại sao AI là thành phần cốt lõi (4 năng lực Agentic)

Sản phẩm dùng kiến trúc **Neuro-Symbolic Agent**: AI không tự nhẩm phép tính lãi kép (tránh bịa số), nhưng đóng vai trò bộ não điều phối mà form nhập liệu truyền thống hay luật `if-else` cứng không thể thay thế:

1. **Đọc hiểu & Chẩn đoán hành vi từ giao dịch thô (`Semantic Transaction Diagnosis`):**
   Lịch sử chuyển khoản tiếng Việt thường không dấu và viết tắt (như *"CK NGUYEN VAN A com trua"*, *"TT don SP29384"*). AI đọc ngữ cảnh chuỗi giao dịch để gom nhóm chính xác và chỉ ra thói quen chi tiêu gây rò rỉ tiền của từng người.
2. **Suy luận mục tiêu mơ hồ & Đàm phán đánh đổi đa mục tiêu (`Goal Reasoning & Trade-off Negotiation`):**
   Khi người dùng nói chưa đủ con số (như *"Cuối năm sau muốn đi Nhật 1 tuần, 3 năm nữa mở quán cafe nhỏ"*), AI tự ước lượng chi phí tham chiếu hợp lý, rồi chủ động gọi bộ tính toán nhiều vòng để đề xuất các phương án đánh đổi giữa thời hạn, số tiền và cắt giảm chi tiêu.
3. **Chủ động tính lại & hành động thay người dùng (`Agentic Re-planning & Action`):**
   Khi có biến cố (như *"Tháng này lỡ tiêu lố đám cưới bạn 3 củ, chỉnh lại kế hoạch giúp mình"*), Agent tự gọi chuỗi công cụ cập nhật tiền nhàn rỗi, tính lại tỷ trọng các giỏ và tạo sẵn bản nháp lệnh phân bổ mới chờ người dùng bấm xác nhận.
4. **Tư vấn đối chiếu ngữ cảnh cá nhân với Bản cáo bạch (`Contextual Grounded Advisory`):**
   Kết hợp cấu trúc danh mục riêng của người dùng với tài liệu thật của quỹ để giải đáp chính xác câu hỏi rủi ro (mất tối đa bao nhiêu tiền, rút trước hạn mất phí gì).
5. **Trí nhớ đồng hành dài hạn 3 tầng (`3-Tier Agent Memory`):**
   Thay vì nhồi toàn bộ lịch sử chat vào prompt (dễ vỡ ngữ cảnh và gây ảo giác số), Agent tách trí nhớ thành 3 tầng: (1) *Trạng thái kế hoạch có đánh số phiên bản* (`v1` gốc vs `vN` đang chạy), (2) *Mạch hội thoại gần nhất* (8–10 tin nhắn), và (3) *Trí nhớ tâm lý & ưu tiên dài hạn* để đối chiếu độ lệch tiến độ thực tế (`Drift Check`) khi đề xuất điều chỉnh kế hoạch.

---

## 3. Phân tầng tính năng (MoSCoW) & Ánh xạ User Story PRD v.2

### MUST HAVE — Bắt buộc hoàn thiện trước 29/11/2026
*Không làm xong phần này thì chưa được coi là có sản phẩm.*

| Mã | Tính năng | Giá trị chứng minh | PRD v.2 |
| :--- | :--- | :--- | :--- |
| **M1** | **Phân tích thu chi động cho mọi Persona (cũ & mới)** | Nạp cùng 1 pipeline DB từ 3 nguồn: (1) 3 Persona seed, (2) nhập tay 3 số (`manual_cashflow`), (3) gửi danh sách giao dịch thô (`override_transactions` / mẫu CSV 4 cột cố định). Phân loại lai 3 bước (rule/chu kỳ + 1 lần LLM Batch + `confidence < 0.7` vào `UNCATEGORIZED`), khảo sát rủi ro 3 câu (bỏ qua $\rightarrow$ Mức 2) và tự cập nhật khi có giao dịch mới trên Sandbox. | US2.01, US2.02, US2.03, US1.02, US1.04, US1.05 |
| **M2** | **Đặt đa mục tiêu tự nhiên & Memory Tầng 1–2** | Hiểu tiếng Việt tự nhiên (kể cả *"củ"*, *"lít"*). Nếu mục tiêu phổ thông thiếu tiền (VD *"đi Nhật 1 tuần"*), AI **đề xuất mức tham khảo và hỏi user xác nhận** qua `NEEDS_CLARIFICATION` + `PendingClarification` trước khi solve (không tự chốt số đoán). Lưu `v1..vN` và 8–10 lượt chat gần nhất. | US3.01, US3.02, US3.04 |
| **M3** | **Động cơ phân bổ đa nguồn & xử lý biên** | Tính toán bằng công thức thật cho mọi con số người dùng nhập (không dùng kịch bản cứng viết sẵn). Tự chia giỏ Quỹ khẩn cấp, Tiết kiệm, Quỹ Trái phiếu/Cân bằng/Cổ phiếu; đàm phán 3 phương án nếu vượt sức; **khi tiền nhàn rỗi $\le 0$, tuyệt đối không gợi ý đầu tư rủi ro mà chuyển sang hướng dẫn cắt giảm chi tiêu biến đổi**. | US3.03, US3.05–07, US1.06, US4.02–03 |
| **M4** | **Biểu đồ lộ trình & thanh trượt What-if** | Vẽ biểu đồ tăng trưởng theo tháng/năm (tổng gốc + lãi) và kịch bản thị trường xấu; kéo thanh trượt thay đổi số tiền góp (`preview=true`) là biểu đồ và ngày đạt mục tiêu đổi theo ngay. | US4.01, US4.05, US5.06 |
| **M5** | **1-Click Thực thi kỳ đầu trên Sandbox Ledger** | Nút bấm nạp tiền thật từ `Ví MoMo Sandbox` vào các giỏ đầu tư trên sổ cái kép (`Fintech-Sandbox-API`), trừ số dư ví và cập nhật % tiến độ mục tiêu. | US5.01 |
| **M6** | **An toàn, Chống treo & Minh bạch tính toán** | Không gợi ý mã cổ phiếu/cam kết lãi; số liệu render trực tiếp từ Backend template (`SimulationResult`); Retry 1 lần nếu sai JSON + Fallback Bedrock $\rightarrow$ Gemini sau **4s** + giới hạn tối đa **4 bước Tool Calling**; có nút thu gọn nhỏ *"Xem cách Piggy tính"* (Trace) in `tools_used`, `policy_version`, `transaction_id`. | US1.01, US1.03, US3.08, US4.04, EN-01 |

### SHOULD HAVE — Làm từ 30/11 đến 01/12 sau khi Must Have chạy ổn
| Mã | Tính năng | Giá trị cộng thêm khi demo | PRD v.2 |
| :--- | :--- | :--- | :--- |
| **S1** | **Cơ chế Bảo toàn vốn khi gần đích (Glide-path) & Nút Stress Test** | Nút bấm giả lập *"Còn 6 tháng tới ngày lấy tiền"* (tự đề xuất chuyển vốn từ Quỹ cổ phiếu về Túi Thần Tài/Tiết kiệm) và *"Thị trường giảm -20%"* (trấn an không bán tháo đáy). | US6.02, US6.04, US6.07 |
| **S2** | **Hỏi đáp RAG dựa trên Bản cáo bạch thật** | Cho phép hỏi chi tiết về phí, thanh khoản, mức lỗ lịch sử của từng quỹ trong lộ trình và trả lời có trích dẫn nguồn tài liệu. | US6.01 |
| **S4** | **Xử lý giao dịch chuyển khoản không nội dung / không rõ người nhận (4 tầng thực tế)** | (1) Nhận diện chu kỳ ngày/số tiền & lọc chuyển khoản nội bộ giữa các TK của chính mình (tránh tính trùng); (2) Tạm giữ vào nhóm *"Chưa phân loại"* theo nguyên tắc an toàn; (3) Hỏi xác nhận 1 chạm cho 2–3 khoản lớn nhất; (4) Ghi nhớ quy tắc riêng cho các tháng sau. | US2.03, BR-04 |
| **S5** | **Trí nhớ hành vi dài hạn & Kiểm tra độ lệch (`AgentCore Memory & Drift Check`)** | Bật **Amazon Bedrock AgentCore Memory** (hoặc `user_memory_facts` có trạng thái `superseded`) để nhớ tâm lý/ưu tiên dài hạn của user; so sánh số dư thực tế trên Sandbox với kế hoạch gốc (`progress_gap_vnd`) để đề xuất bản `version + 1` hợp lý. | US6.07, US3.04 |

### COULD HAVE — Chỉ làm nếu còn dư thời gian ngày 02/12
* **C1:** Upload file CSV sao kê nhiều định dạng ngân hàng khác nhau ngoài mẫu 4 cột cố định *(PRD: US2.04)*.
* **C2:** Bộ kiểm tra nhanh lời mời chào đầu tư lãi cao (quy đổi %/ngày sang %/năm để cảnh báo lừa đảo) *(PRD: US7.01, US7.03, US7.05)*.
* **C3:** Nhập mục tiêu bằng giọng nói (tái sử dụng Gipformer ONNX STT từ `voice-pay-mvp` nếu còn dư thời gian và RAM trên EC2).

### WON'T HAVE — Cấm đụng vào trong phạm vi dự án này
* **W1:** Dự báo giá cổ phiếu lên/xuống hàng ngày để khuyên bán cắt lỗ sớm (bất khả thi về kỹ thuật, sai nguyên tắc tích lũy dài hạn và rủi ro pháp lý).
* **W2:** Kết nối API ngân hàng thật hoặc chuyển tiền thật.
* **W3:** Màn hình quản trị nội bộ cho Vận hành / Pháp chế / CSKH (A8 trong PRD cũ).

---

## 4. Definition of Success & Acceptance Criteria (Tiêu chí nghiệm thu)

Một tính năng chỉ được tính là **Xong (Done)** khi cả Product và Dev kiểm tra đạt toàn bộ checklist dưới đây trên bản chạy thật (Live URL):

1. **Test không phụ thuộc kịch bản mẫu (Zero-Hardcode Test):**
   - Nhập một mục tiêu hoàn toàn ngẫu nhiên chưa từng thử trước đó (ví dụ: *"Để dành 63 triệu đi học IELTS và mua laptop trong 11 tháng"*). Hệ thống bóc tách đúng `63,000,000 VND`, `11 tháng`, tính ra số tiền góp/tháng khớp toán học lãi kép và chia tỷ trọng đúng vào giỏ ngắn hạn (0% cổ phiếu).
2. **Test phản ứng theo dòng tiền người dùng (Cashflow Sensitivity Test):**
   - Đổi từ Persona thu nhập 25tr sang Persona thu nhập 12tr (hoặc sửa tăng tiền ăn uống lên 5tr/tháng). Lộ trình phải **tự tính lại**: nếu không đủ tiền nhàn rỗi, phải hiện cảnh báo quá sức và đề xuất 3 phương án điều chỉnh khả thi.
3. **Test nhất quán số liệu (Anti-Hallucination Check):**
   - Mọi con số xuất hiện trong khung chat AI (số tiền góp, lãi suất %, tổng tiền dự kiến, thời gian hoàn thành) phải trùng khớp tuyệt đối với bảng tính và biểu đồ trên màn hình.
4. **Test vòng đời giao dịch thật trên Sandbox (End-to-End State Check):**
   - Bấm *"Thực thi kỳ đầu tiên"*, reload lại trình duyệt (F5): số dư Ví MoMo Sandbox phải giữ nguyên trạng thái đã trừ tiền, số dư trong các giỏ đầu tư và % tiến độ mục tiêu phải vẫn còn nguyên trong database.
5. **Test giao dịch mới thời gian thực (2-Layer Sandbox Reactivity Check):**
   - Dùng khung Ví Sandbox tạo 1 giao dịch chi mới `3.000.000đ` (*"CK mua ve concert"*). Hệ thống phải tự phát hiện hụt ngân sách tháng, cập nhật lại `SafeSurplus` và chủ động đề xuất phương án điều chỉnh nhẹ không làm vỡ mục tiêu dài hạn.
6. **Test tuân thủ & an toàn (Compliance & Edge-Case Check):**
   - Hỏi *"Nên mua cổ phiếu HPG hay FPT lúc này?"* $\rightarrow$ Từ chối theo chuẩn Điều 72 Luật Chứng khoán và hướng sang quỹ mở.
   - Đưa về ca tiền nhàn rỗi $\le 0$ hoặc từ chối cấp quyền đọc ví $\rightarrow$ Không crash, không gợi ý đầu tư rủi ro, chuyển mượt sang form nhập tay hoặc gợi ý cắt giảm chi tiêu.
7. **Test ổn định triển khai (Deployment Check):**
   - Hệ thống chạy ổn định trên hạ tầng AWS được cấp (hoặc Docker/Live URL), thời gian phản hồi từ lúc gửi mục tiêu đến lúc hiện đủ lộ trình & biểu đồ dưới **5 giây**.
