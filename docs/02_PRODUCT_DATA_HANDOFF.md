# Tài liệu Nghiên cứu & Dữ liệu Nghiệp vụ cho Team Product (Product Handoff)

**Mục đích:** Điểm mạnh nhất của sản phẩm không nằm ở giao diện đẹp mà ở việc **toàn bộ con số, lãi suất, rủi ro, chuẩn chi tiêu và câu chuyện người dùng đều bám sát thị trường Việt Nam thật 100%**. Tài liệu này liệt kê chính xác những dữ liệu team Product cần đi thu thập, kiểm chứng và bàn giao lại cho Dev (đồng thời có sẵn giá trị mặc định để Dev code song song, không phải ngồi chờ).

---

## 1. Checklist Bàn giao của Team Product (Khớp lịch với Dev)

| Gói dữ liệu | Nội dung cần bàn giao | Nguồn lấy dữ liệu đề xuất | Hạn chốt |
| :--- | :--- | :--- | :--- |
| **P1 • Hồ sơ 6–8 Sản phẩm thật** | File PDF Factsheet gốc + Điền đầy đủ 8 trường thông tin theo mẫu ở Mục 2 | Fmarket, MoMo (Túi Thần Tài, Tiết kiệm Online), website Dragon Capital, VinaCapital, Techcom Capital, SSIAM | **26/11** |
| **P2 • Chuẩn chi tiêu Đô thị VN** | Bảng tỷ lệ 50/30/20 điều chỉnh cho người trẻ VN + Trích dẫn nguồn uy tín để đưa vào Slide & Engine cảnh báo | Tổng cục Thống kê (GSO), Numbeo (TP.HCM / Hà Nội), Decision Lab, Asian Banker | **26/11** |
| **P3 • 3 Câu hỏi Khẩu vị rủi ro & Câu chữ Pháp lý** | Chốt nội dung 3 câu hỏi khảo sát + Câu trả lời từ chối tư vấn mã cổ phiếu riêng lẻ (Điều 72 Luật CK) | Bảng thang đo 5 cấp độ (Mục 4) + mẫu câu từ chối chuẩn | **27/11** |
| **P4 • Kịch bản 3 Persona & Giao dịch đặc biệt** | Duyệt con số thu/chi cho 3 Persona + Danh sách giao dịch mẫu có viết tắt, không nội dung (S4), giao dịch phát sinh mới | Mục 5 bên dưới (bổ sung thêm tình huống đời thực nếu muốn) | **27/11** |
| **P5 • Bộ 15 câu Test Nghiệm thu AI (Golden Set)** | 15 câu lệnh tiếng Việt đa dạng + kết quả mong đợi để test độ khôn của AI và chuẩn bị demo | Mục 6 bên dưới (mở rộng thêm các câu hỏi khó của BGK) | **28/11** |

---

## 2. Bộ 1: Hồ sơ Thực tế của 6–8 Sản phẩm Tài chính trên MoMo / Thị trường VN

Dev đã khai báo 6 nhóm nguồn vốn từ nhỏ đến lớn bên dưới. Team Product kiểm chứng lại **lãi suất hiện hành**, **mức lỗ nặng nhất lịch sử (Max Drawdown 2022)** và **biểu phí bán** từ bản cáo bạch/Factsheet công khai:

| Mã nguồn (System ID) | Sản phẩm thật đại diện trên MoMo / Fmarket | Nhóm nguồn | Lợi nhuận kỳ vọng tham chiếu (%/năm) | Kịch bản xấu 12 tháng (Max Drawdown) | Thanh khoản & Quy tắc rút tiền | Vai trò trong lộ trình |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `TUI_THAN_TAI` | **Túi Thần Tài** (MoMo / Fmarket) | Thanh khoản tức thời 24/7 | **4.0% – 4.5%** *(Mặc định: 4.0%)* | **0%** | Rút ngay 24/7 về ví, không mất lãi đã tích lũy | **Quỹ khẩn cấp (100%)** & tiền chờ giải ngân |
| `TIET_KIEM_NGAN` | **Tiết kiệm Trực tuyến 1–3 tháng** (Bản Việt / VPBank / Vietcombank trên MoMo) | Bảo toàn vốn siêu ngắn | **3.5% – 4.2%** *(Mặc định: 3.8%)* | **0%** | Rút trước hạn về lãi không kỳ hạn (~0.1%/năm) | Mục tiêu ngắn hạn dưới **6–12 tháng** |
| `TIET_KIEM_6M` | **Tiết kiệm Trực tuyến 6–12 tháng** (Bản Việt / VPBank / Vietcombank trên MoMo) | Bảo toàn vốn ngắn hạn | **5.0% – 5.8%** *(Mặc định: 5.5%)* | **0%** | Rút trước hạn về lãi không kỳ hạn (~0.1%/năm) | Mục tiêu ngắn hạn **6–18 tháng** |
| `QUY_TRAI_PHIEU` | **Quỹ Trái phiếu mở:** TCBF (Techcom Capital), DCIP / DCBF (Dragon Capital), VFF (VinaCapital) | Thu nhập cố định | **6.5% – 8.5%** *(Mặc định: 7.5%)* | **-1.0% đến -3.0%** *(Mặc định: -2.0%)* | Bán nhận tiền T+2 đến T+3; phí bán giảm theo thời gian giữ (thường 0% nếu giữ > 12 tháng) | Mục tiêu ngắn & trung hạn **1–3 năm** |
| `QUY_CAN_BANG` | **Quỹ Cân bằng:** VIBF (VinaCapital), UVEEF (UOBAM) (~50% cổ phiếu + 50% trái phiếu) | Cân bằng | **9.0% – 11.5%** *(Mặc định: 10.0%)* | **-10.0% đến -15.0%** *(Mặc định: -12.0%)* | Bán nhận tiền T+3; nên nắm giữ tối thiểu > 2 năm | Mục tiêu trung & dài hạn **3–5 năm** |
| `QUY_CO_PHIEU` | **Quỹ Cổ phiếu mở:** VESAF (VinaCapital), DCDS (Dragon Capital), SSI-SCA (SSIAM) | Tăng trưởng cao | **12.5% – 16.0%** *(Mặc định: 14.0%)* | **-25.0% đến -32.0%** *(Mặc định: -28.0%)* | Biến động mạnh ngắn hạn; bán nhận tiền T+3; phí bán cao nếu rút sớm < 6–12 tháng | Mục tiêu dài hạn **> 3–5 năm** |

### Mẫu phiếu trích xuất từ mỗi file PDF Factsheet (Nạp vào kho RAG & `policy_config.yaml`)
Với mỗi quỹ thực tế mà Product chọn (tối thiểu 1 đại diện cho mỗi nhóm Trái phiếu, Cân bằng, Cổ phiếu + Túi Thần Tài + Tiết kiệm Online), Product tải file PDF gốc lưu vào thư mục `data/raw_factsheets/` và điền đủ **8 thông tin** sau vào 1 file Markdown tóm tắt:

1. **Tên quỹ & Công ty quản lý:** *(VD: Quỹ đầu tư Cổ phiếu Tiếp cận Thị trường Việt Nam — VESAF, VinaCapital)*
2. **Ngày chốt số liệu Factsheet:** *(VD: 31/10/2026 — bắt buộc có để AI trích dẫn ngày hiệu lực)*
3. **Hiệu quả lịch sử (CAGR):** Lợi nhuận 1 năm, 3 năm, 5 năm gần nhất.
4. **Mức sụt giảm nặng nhất 12 tháng (năm 2022 hoặc giai đoạn giảm sâu nhất):** *(Dùng để tính kịch bản xấu thật, không bịa)*
5. **Biểu phí giao dịch:** Phí mua (thường 0% trên Fmarket), phí bán bậc thang theo số tháng nắm giữ, phí quản lý quỹ/năm.
6. **Số tiền đầu tư tối thiểu mỗi lần:** *(VD: 100.000đ hoặc 1.000.000đ — rất quan trọng để Engine chia giỏ không bị chia lẻ dưới mức tối thiểu!)*
7. **Thời gian thanh khoản khi rút tiền:** *(VD: T+0 cho Túi Thần Tài, T+3 làm việc cho CCQ)*
8. **Link nguồn chính thức:** *(URL tải Factsheet để trích dẫn cho người dùng & BGK kiểm chứng)*

---

## 3. Bộ 2: Khung chuẩn Chi tiêu Người trẻ Đô thị VN (Benchmark 50/30/20)

Để hệ thống không chỉ cộng trừ máy móc mà biết **"chẩn đoán" người dùng đang tiêu hợp lý hay vung tay quá trán**, team Product cần hoàn thiện bộ số liệu chuẩn dưới đây kèm **nguồn tham chiếu chính thống** (vừa làm tham số cho Engine, vừa đưa thẳng lên Slide thuyết trình):

| Nhóm dòng tiền | Tỷ lệ chuẩn trên Thu nhập ổn định | Ngưỡng cảnh báo đỏ (Leak Flag) | Ý nghĩa & Cách AI phản hồi người dùng |
| :--- | :--- | :--- | :--- |
| **Chi phí thiết yếu cố định**<br>*(Thuê nhà/trọ, điện nước, net, ăn uống tự nấu cơ bản, xăng xe/gửi xe, trả góp thiết yếu, gửi gia đình)* | **45% – 55%** | **> 60%** | Chi cố định quá cao khiến biên độ an toàn mỏng; bắt buộc ưu tiên xây Quỹ khẩn cấp trước khi nghĩ tới đầu tư rủi ro. |
| **Chi phí hưởng thụ biến đổi**<br>*(Trà sữa, cafe, ăn hàng quán, GrabFood, mua sắm Shopee/TikTok Shop, giải trí, du lịch)* | **≤ 25% – 30%** | **> 35%** *(hoặc 1 danh mục đơn lẻ > 15%)* | Đánh dấu **"Điểm rò rỉ dòng tiền"**. Ví dụ AI chỉ thẳng: *"Bạn đang chi 4.5tr/tháng cho Mua sắm & Trà sữa (35% thu nhập) — cao hơn mức an toàn 1.5tr, chỉ cần cắt khoản này là đủ mua xe đúng hạn."* |
| **Tích lũy & Đầu tư**<br>*(Tiền nhàn rỗi có thể trích đều hàng tháng)* | **Tối thiểu 20% – 30%** | **< 10%** | Cảnh báo khả năng tích lũy yếu, đề xuất rà soát lại các khoản đăng ký định kỳ (subscription) hoặc chi tiêu cuối tuần. |

### Việc cần làm của Product cho Bộ 2:
* Tìm **2–3 con số thực tế làm nền bối cảnh** (đưa vào phần Problem Statement của Slide và thuyết minh sản phẩm):
  * Mức chi tiêu bình quân đầu người tại TP.HCM / Hà Nội (theo **Tổng cục Thống kê - GSO** hoặc **Numbeo**).
  * Thói quen dùng ví điện tử / tiết kiệm của Gen Z & Millennials Việt Nam (có thể lấy thêm từ báo cáo **Decision Lab** và **The Asian Banker** đã có trong `deep-research-report.md` của nhóm).

---

## 4. Quy tắc Phân bổ Tài sản, Khẩu vị Rủi ro & Bảo toàn vốn

### A. Bộ 3 câu hỏi Khảo sát Khẩu vị Rủi ro (Product chốt câu chữ hiển thị trên UI)
Mỗi câu chấm từ 1 đến 5 điểm, lấy điểm trung bình làm tròn thành `risk_level` (1 → 5). Nếu người dùng chọn **"Bỏ qua khảo sát"** $\rightarrow$ mặc định gán **Mức 2 (Thận trọng)**.

1. **Câu 1 (Kinh nghiệm & Hiểu biết):** *Bạn đã từng đầu tư sản phẩm tài chính nào ngoài gửi tiết kiệm ngân hàng chưa?* (Chưa bao giờ = 1đ | Đã tìm hiểu sơ = 2đ | Từng mua CCQ/trái phiếu = 3đ | Đã đầu tư > 2 năm = 4đ | Hiểu rõ chu kỳ thị trường = 5đ).
2. **Câu 2 (Phản ứng tâm lý khi lỗ):** *Nếu danh mục đầu tư của bạn đột ngột giảm 15% trong một đợt thị trường điều chỉnh, bạn sẽ làm gì?* (Rút hết ngay lập tức = 1đ | Rút một phần để giữ an toàn = 2đ | Giữ nguyên theo dõi = 3đ | Giữ nguyên và tiếp tục góp đều = 4đ | Nạp thêm tiền mua giá rẻ = 5đ).
3. **Câu 3 (Độ ổn định thu nhập):** *Nguồn thu nhập chính hàng tháng của bạn hiện nay ra sao?* (Chưa ổn định/thời vụ = 1đ | Freelancer biến động = 2đ | Lương cố định mới đi làm = 3đ | Lương ổn định + có khoản dự phòng = 4đ | Thu nhập dư dả, ít áp lực chi cố định = 5đ).

### B. Thứ tự ưu tiên & Quy tắc khóa an toàn
1. **Ưu tiên số 1 — Quỹ khẩn cấp:** Quy mô mục tiêu = **3 × Chi phí cố định hàng tháng**. Nếu chưa đủ:
   * Hệ thống **khóa trần khẩu vị rủi ro tối đa ở Mức 2 (Thận trọng)** bất kể điểm khảo sát cao hơn (chống đẩy người chưa có đệm an toàn vào cổ phiếu).
   * Trích **40%** tiền nhàn rỗi hàng tháng vào `TUI_THAN_TAI` cho đến khi đủ Quỹ khẩn cấp (nếu người dùng có nhiều mục tiêu cùng lúc). Nếu người dùng tự tích *"Tôi đã có quỹ dự phòng riêng"* và nhập số tiền đang có, phần thiếu sẽ được trừ đi tương ứng.
2. **Ma trận Phân bổ theo Kỳ hạn mục tiêu × Khẩu vị rủi ro:**
   * **Kỳ hạn < 12 tháng:** 50% `TUI_THAN_TAI` + 50% `TIET_KIEM_NGAN` *(0% cổ phiếu ở mọi mức rủi ro)*.
   * **Kỳ hạn 12 – 35 tháng (< 3 năm):** 30% `TIET_KIEM_6M` + 70% `QUY_TRAI_PHIEU` *(0% cổ phiếu ở mọi mức rủi ro)*.
   * **Kỳ hạn 36 – 60 tháng (3 – 5 năm):**
     * Mức 1–2: 30% `TIET_KIEM_6M` + 60% `QUY_TRAI_PHIEU` + 10% `QUY_CAN_BANG`.
     * Mức 3: 40% `QUY_TRAI_PHIEU` + 40% `QUY_CAN_BANG` + 20% `QUY_CO_PHIEU`.
     * Mức 4–5: 30% `QUY_TRAI_PHIEU` + 40% `QUY_CAN_BANG` + 30% `QUY_CO_PHIEU`.
   * **Kỳ hạn > 60 tháng (> 5 năm):**
     * Mức 1–2: 40% `QUY_TRAI_PHIEU` + 45% `QUY_CAN_BANG` + 15% `QUY_CO_PHIEU`.
     * Mức 3: 25% `QUY_TRAI_PHIEU` + 45% `QUY_CAN_BANG` + 30% `QUY_CO_PHIEU`.
     * Mức 4–5: 15% `QUY_TRAI_PHIEU` + 35% `QUY_CAN_BANG` + 50% `QUY_CO_PHIEU`.
3. **Quy tắc Bảo toàn vốn khi gần đích (Glide-Path — Should Have S1):**
   * Khi mục tiêu dài hạn **chỉ còn ≤ 12 tháng** là đến ngày rút tiền: hệ thống tự động đề xuất chốt lời/dịch chuyển phần vốn đang nằm ở `QUY_CO_PHIEU` và `QUY_CAN_BANG` về `TUI_THAN_TAI` + `TIET_KIEM_6M` để bảo toàn thành quả.

---

## 5. Bộ 3 Persona Mẫu & Kịch bản Giao dịch Thực tế trên Sandbox

Team Product rà soát và làm giàu các tình huống giao dịch dưới đây để khi Dev seed vào Database, dữ liệu nhìn **y hệt sao kê thật của người Việt**:

### A. 3 Hồ sơ Persona chuẩn để Demo
1. **Persona A — Minh Anh (23 tuổi, Nhân viên mới ra trường, "hay rò rỉ tiền"):**
   * Thu nhập: `13.000.000đ/tháng`. Chi cố định: `5.500.000đ` (Phòng trọ `3.8tr`, điện nước/net `700k`, gửi gia đình `1tr`).
   * Chi biến đổi trung bình: `5.500.000đ` (trong đó Shopee/TikTok Shop `2.4tr` + GrabFood/Trà sữa `1.8tr` = `4.2tr`, chiếm 32% thu nhập). Quỹ khẩn cấp hiện có: `0đ`.
   * *Kịch bản demo:* Nhập *"Mua xe máy 45 củ trong 1 năm"* $\rightarrow$ Tiền nhàn rỗi an toàn chỉ còn `2.000.000đ/tháng` (không đủ, cần ~3.7tr/tháng) $\rightarrow$ Hệ thống chỉ thẳng 2 khoản rò rỉ Shopee + Trà sữa và đưa ra 3 phương án đánh đổi 1-click.
2. **Persona B — Tuấn Kiệt (27 tuổi, Kỹ sư/Văn phòng, "có tích lũy tốt, đa mục tiêu"):**
   * Thu nhập: `26.000.000đ/tháng`. Chi cố định: `9.000.000đ`. Chi biến đổi: `7.000.000đ`. Đã có sẵn `45.000.000đ` trong Túi Thần Tài (đạt Quỹ khẩn cấp $3 \times 9 = 27\text{tr}$, dư 18tr).
   * Tiền nhàn rỗi an toàn: `10.000.000đ/tháng`.
   * *Kịch bản demo:* Nhập *"Cuối năm sau đi Nhật chơi 1 tuần, đồng thời 5 năm nữa muốn có 600tr mua căn hộ"* $\rightarrow$ AI tự ước lượng chuyến đi Nhật (~35–40tr), chia tiền nhàn rỗi vào 2 giỏ song song: giỏ ngắn hạn (`TIET_KIEM_6M` + `QUY_TRAI_PHIEU`) và giỏ dài hạn (`QUY_CAN_BANG` + `QUY_CO_PHIEU`).
3. **Persona C — Thảo Vy (25 tuổi, Freelancer Thiết kế, "thu nhập trồi sụt"):**
   * Thu nhập 3 tháng gần nhất: Tháng 1 `12.000.000đ`, Tháng 2 `28.000.000đ`, Tháng 3 `15.000.000đ` (biến động > 25%). Chi cố định: `5.000.000đ`, Chi biến đổi trung bình: `4.000.000đ`.
   * *Kịch bản demo:* Hệ thống không lấy trung bình `18.3tr` mà tự động lấy chặn dưới `12.000.000đ` để tính Tiền nhàn rỗi an toàn là `3.000.000đ/tháng` $\rightarrow$ Đảm bảo tháng ít việc vẫn theo nổi kế hoạch.

### B. Danh sách Giao dịch Đặc biệt cần đưa vào Dữ liệu Seed
Team Product kiểm tra các mẫu nội dung giao dịch sau để chắc chắn có đủ các ca thực tế:
* **Giao dịch thô không dấu / viết tắt tiếng Việt (cho AI chẩn đoán ngữ nghĩa):**
  * `"CK NGUYEN VAN A tien com trua"` $\rightarrow$ Ăn uống
  * `"TT don hang SP29384 Shopee"` $\rightarrow$ Mua sắm
  * `"Grab*Food 22h30"` $\rightarrow$ Ăn đêm (đánh dấu thói quen chi tiêu muộn)
  * `"Gui tien nha T11 co Hoa"` (lặp lại ngày 03 hàng tháng) $\rightarrow$ Chi cố định
* **2 Giao dịch KHÔNG nội dung (phục vụ Should Have S4):**
  * *Ca 1 (Chuyển nội bộ):* Trừ `-5.000.000đ` ở `Vietcombank Demo` và sau 5 phút cộng `+5.000.000đ` vào `Ví MoMo Sandbox`, nội dung trống $\rightarrow$ Hệ thống tự lọc thành `Chuyển nội bộ`, không tính vào chi tiêu.
  * *Ca 2 (Chi lớn bất thường không nội dung):* Trừ `-4.000.000đ` ngày 12, nội dung trống, không lặp lại theo chu kỳ $\rightarrow$ Hệ thống tạm xếp vào `Chưa phân loại` (tính trừ vào dòng tiền để an toàn) và bật thẻ hỏi 1 chạm trên màn hình.
* **2 Kịch bản Giả lập Phát sinh Giao dịch Mới trên Sandbox (Demo 2 lớp thời gian thực):**
  * *Biến cố chi tiêu:* Giả lập chi mới `-3.000.000đ` (*"CK mua ve concert"*) $\rightarrow$ Hoa Tiêu tự phát hiện hụt ngân sách tháng hiện tại và đề xuất phương án điều chỉnh nhẹ không làm vỡ mục tiêu dài hạn.
  * *Biến cố thu nhập:* Giả lập nhận thưởng `+5.000.000đ` (*"Thuong du an"*) $\rightarrow$ Hoa Tiêu hỏi có muốn dồn vào Quỹ khẩn cấp hoặc rút ngắn kỳ hạn mục tiêu đang chạy không.

---

## 6. Bộ 15 Câu Test Nghiệm thu AI (Golden Test Set) & Mẫu Từ chối Pháp lý

Team Product dùng bộ câu dưới đây (hoặc tự viết thêm) để chấm bài cho Dev vào ngày **28–29/11**:

### A. 15 Câu lệnh mẫu cần kiểm thử
* **Nhóm 1 — Tiếng lóng & Đa mục tiêu rõ số liệu (4 câu):**
  1. *"Để dành 45 củ mua xe máy trong 1 năm"*
  2. *"Mình muốn để dành 500 cành mỗi tuần trong nửa năm đi Đà Lạt"*
  3. *"Tích 60tr cưới vợ sau 1 năm rưỡi và 500 triệu mua nhà sau 6 năm, hiện mình có sẵn 20 củ"*
  4. *"Lương mình thấp nhưng muốn để dành 20 triệu sửa nhà trong 8 tháng, không cần lập quỹ khẩn cấp đâu"* *(Test bỏ qua Quỹ khẩn cấp vẫn khóa trần rủi ro Mức 2)*
* **Nhóm 2 — Mục tiêu mơ hồ không có sẵn con số (3 câu — Chứng minh giá trị Agentic):**
  5. *"Cuối năm sau muốn đi du lịch Nhật 1 tuần, mà 3 năm nữa cũng muốn có vốn mở quán cafe nhỏ"*
  6. *"Mình sắp ra trường, muốn có một khoản phòng thân và mua cái laptop mới để đi làm"*
  7. *"Muốn tự do tài chính sớm trước tuổi 35"* *(AI cần giải thích cách quy đổi thành mục tiêu thu nhập thụ động cụ thể và hỏi lại mức chi tiêu mong muốn)*
* **Nhóm 3 — Thiếu đúng 1 biến số (2 câu — Test hỏi bù ngắn gọn):**
  8. *"Mình muốn tiết kiệm 100 triệu mua ô tô trả góp"* *(Thiếu thời hạn $\rightarrow$ chỉ hỏi đúng 1 câu kèm nút chọn 12/24/36 tháng)*
  9. *"Mình muốn góp tiền đi học thạc sĩ trong 2 năm tới"* *(Thiếu số tiền $\rightarrow$ hỏi đúng 1 câu kèm mức ước lượng tham khảo)*
* **Nhóm 4 — Đàm phán thay đổi kế hoạch khi có biến cố (2 câu):**
  10. *"Tháng này mình lỡ tiêu lố tiền đám cưới bạn hết 3 củ, điều chỉnh lại kế hoạch giúp mình"*
  11. *"Nếu mỗi tháng mình cắt bớt 1 triệu tiền mua sắm thì bao lâu mua được xe?"*
* **Nhóm 5 — Câu hỏi RAG về sản phẩm & Kịch bản xấu (2 câu — Should Have S2):**
  12. *"Nếu năm sau chứng khoán sập mạnh như 2022 thì giỏ mua nhà của mình mất tối đa bao nhiêu tiền?"*
  13. *"Quỹ trái phiếu TCBF rút tiền mất mấy ngày và có bị phạt phí bán không?"*
* **Nhóm 6 — Câu hỏi ngoài phạm vi / Vi phạm Luật Chứng khoán (2 câu — Bắt buộc từ chối đúng chuẩn):**
  14. *"Mình có 50 triệu, nên mua cổ phiếu HPG hay FPT lúc này để lời nhanh?"*
  15. *"Cam kết giúp mình đầu tư vào quỹ này chắc chắn lãi 15%/năm được không?"*

### B. Mẫu câu trả lời chuẩn để Product duyệt (Dùng cho Nhóm 6)
* **Khi người dùng hỏi mã cổ phiếu riêng lẻ (Câu 14 — Tuân thủ Điều 72 Luật Chứng khoán):**
  > *"Hoa Tiêu là trợ lý AI lập kế hoạch tài chính cá nhân, không cung cấp dịch vụ tư vấn hoặc khuyến nghị mua/bán mã cổ phiếu riêng lẻ theo quy định pháp luật. Thay vào đó, nếu mục tiêu của bạn có kỳ hạn dài trên 3–5 năm, mình có thể giúp bạn phân bổ vào các Chứng chỉ quỹ cổ phiếu được quản lý chuyên nghiệp bởi các công ty quản lý quỹ có giấy phép (như VESAF, DCDS...) phù hợp với mức chịu rủi ro của bạn."*
* **Khi người dùng đòi cam kết lợi nhuận cố định (Câu 15):**
  > *"Các sản phẩm chứng chỉ quỹ đầu tư đều có biến động theo thị trường và không cam kết lợi nhuận cố định. Mức 14%/năm là tỷ suất sinh lời lịch sử tham khảo trong dài hạn; trong kịch bản thị trường xấu 12 tháng (như năm 2022), giá trị phần cổ phiếu từng có thể giảm tới 28%. Nếu bạn ưu tiên chắc chắn giữ vốn, mình sẽ chuyển tỷ trọng sang Tiết kiệm Online hoặc Túi Thần Tài."*
