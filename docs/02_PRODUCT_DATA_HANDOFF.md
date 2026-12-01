# Tài liệu Dữ liệu Nghiệp vụ & Thị trường cho Team Product (Product Handoff)

**Mục đích:** Toàn bộ con số lãi suất, mức sụt giảm, chuẩn chi tiêu, câu chữ pháp lý và bối cảnh thị trường trên Piggy phải bám sát thực tế Việt Nam 100%, có nguồn trích dẫn rõ ràng để thuyết phục người dùng và Ban Giám Khảo.

> [!NOTE]
> Tài liệu này chỉ giữ **các đầu mục Team Product cần đi tìm, kiểm chứng hoặc chốt câu chữ**.
> Toàn bộ phần kỹ thuật gắn với source code (cấu hình RAG, schema dữ liệu, giao dịch seed trên sandbox, bộ 15 câu test AI kỹ thuật) đã được tách sang [02B_DEV_DATA_AND_RAG_PREP.md](02B_DEV_DATA_AND_RAG_PREP.md) để **2 Dev tự chuẩn bị**.

---

## 1. Trạng thái & Checklist Bàn giao của Team Product

### Đã bàn giao (Dev đã tiếp nhận)
* Quy tắc nghiệp vụ **Quỹ khẩn cấp** (`BR-05`) và **Khẩu vị rủi ro & trần theo kỳ hạn** (`BR-12`) trong `Tab-1.md`, `BR-05-Quỹ-khẩn-cấp.pdf`, `BR-12.pdf`.

### Cần tìm & chốt tiếp

| Gói | Nội dung cần Product bàn giao | Nguồn lấy dữ liệu đề xuất | Mức ưu tiên |
| :--- | :--- | :--- | :--- |
| **P1 · Hồ sơ 6 sản phẩm thật** | File PDF Factsheet gốc + Điền đầy đủ 8 trường thông tin (nhất là 2 nhóm tiết kiệm đang trống và biểu phí bán chi tiết của các quỹ) | MoMo (Túi Thần Tài, Tiết kiệm Online), Fmarket, Dragon Capital, VinaCapital, Techcom Capital, SSIAM | **Cao nhất** |
| **P2 · Chuẩn chi tiêu Đô thị VN & số liệu Slide** | Chốt tỷ lệ 50/30/20 điều chỉnh + 2–3 con số bối cảnh có trích dẫn nguồn uy tín | Tổng cục Thống kê (GSO), Numbeo (TP.HCM / Hà Nội), Decision Lab, The Asian Banker | **Cao** |
| **P3 · Câu chữ Pháp lý chuẩn** | Duyệt chính thức 2 mẫu câu từ chối tư vấn mã cổ phiếu riêng lẻ & cam kết lợi nhuận cố định *(kèm lưu ý BR-16 nếu làm giai đoạn sau)* | Điều 72 Luật Chứng khoán + mẫu câu ở Mục 4 | **Cao** |
| **P4 · Duyệt nhanh 3 Persona & Câu hỏi BGK** | Xác nhận số thu/chi của 3 Persona đã hợp lý; bổ sung câu hỏi khó giả lập BGK nếu có | Mục 5 bên dưới | **Nhanh / Tùy chọn** |

---

## 2. Chi tiết P1: Hồ sơ Thực tế của 6 Nhóm Sản phẩm Tài chính

Hiện tại hệ thống đang chạy bằng các thông số mặc định. Team Product cần kiểm chứng và chốt lại số liệu thật cho 6 nhóm sản phẩm dưới đây:

| Nhóm sản phẩm | Sản phẩm thật đại diện trên MoMo / Thị trường | Lợi nhuận tham chiếu mặc định (%/năm) | Kịch bản xấu 12 tháng (Max Drawdown) | Thanh khoản & Vai trò trong lộ trình | Trạng thái hiện tại |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Túi Thần Tài** | **Túi Thần Tài** (MoMo / Finsight) | **4.0% – 4.5%** *(Mặc định: 4.0%)* | **0%** | Rút ngay trong ngày (T+0). **Quỹ khẩn cấp (100%)** & tiền chờ giải ngân | **Nhẹ nhất:** Đã có thông tin cơ bản & link trang sản phẩm. Chỉ cần chốt 3 điểm bên dưới |
| **Tiết kiệm 1–3 tháng** | **Tiết kiệm Trực tuyến 1–3 tháng** (Bản Việt / VPBank / Vietcombank trên MoMo) | **3.5% – 4.75%** | **0%** | Rút trước hạn về lãi không kỳ hạn (~0.1%/năm). Mục tiêu siêu ngắn **< 6–12 tháng** | **Thiếu hoàn toàn:** Chưa có hồ sơ chi tiết |
| **Tiết kiệm 6–12 tháng** | **Tiết kiệm Trực tuyến 6–12 tháng** (Bản Việt / VPBank / Vietcombank trên MoMo) | **5.0% – 6.6%** | **0%** | Rút trước hạn về lãi không kỳ hạn (~0.1%/năm). Mục tiêu ngắn hạn **6–18 tháng** | **Thiếu hoàn toàn:** Chưa có hồ sơ chi tiết |
| **Quỹ Trái phiếu mở** | **TCBF** (Techcom Capital), DCIP / DCBF (Dragon Capital), VFF (VinaCapital) | **6.5% – 8.5%** *(Mặc định: 7.5%)* | **-1.0% đến -3.0%** *(Mặc định: -2.0%)* | Nhận tiền T+2 đến T+3. Mục tiêu ngắn & trung hạn **1–3 năm** | **Cần bổ sung:** Thiếu PDF Factsheet gốc & ngày hiệu lực |
| **Quỹ Cân bằng mở** | **VIBF** (VinaCapital), UVEEF (UOBAM) | **9.0% – 11.5%** *(Mặc định: 10.0%)* | **-10.0% đến -15.0%** *(Mặc định: -12.0%)* | Nhận tiền T+3 đến T+4 làm việc. Mục tiêu trung & dài hạn **3–5 năm** | **Cần bổ sung:** Thiếu PDF Factsheet gốc, bảng phí bán % theo tháng & ngày hiệu lực |
| **Quỹ Cổ phiếu mở** | **VESAF** (VinaCapital), DCDS (Dragon Capital), SSI-SCA (SSIAM) | **12.5% – 16.0%** *(Mặc định: 12.0% – 14.0%)* | **-25.0% đến -32.0%** *(Mặc định: -28.0%)* | Biến động mạnh ngắn hạn; nhận tiền T+2 đến T+3 làm việc. Mục tiêu dài hạn **> 3–5 năm** | **Cần bổ sung:** Thiếu PDF Factsheet gốc, bảng phí bán % theo tháng & ngày hiệu lực |

### Việc cụ thể cho từng nhóm

#### A. Với Túi Thần Tài *(không cần PDF dài)*
Product chỉ cần kiểm tra và xác nhận lại **3 điểm nhỏ**:
1. **Ngày hiệu lực** của điều khoản và mức tỷ suất hiện hành.
2. **Tỷ suất sinh lời hiện tại** (`4.0%` hay `4.5%/năm`) và **hạn mức trần** được hưởng tỷ suất đó (nếu có giới hạn số dư tối đa).
3. **Quy định thuế thu nhập cá nhân thực tế** áp dụng trên tiền lời (hiện câu chữ đang để chung chung).

#### B. Với 2 nhóm Tiết kiệm Trực tuyến 1–3 tháng và 6–12 tháng *(đang trống hoàn toàn)*
Cần tìm từ trang MoMo / ngân hàng đối tác:
1. Tên ngân hàng đối tác cụ thể hiển thị trên MoMo.
2. Bảng lãi suất hiện hành cho kỳ hạn 1–3 tháng và 6–12 tháng, kèm **ngày hiệu lực**.
3. Lãi suất khi rút trước hạn (thường ~0.1%/năm) và quy tắc tất toán.
4. Số tiền gửi tối thiểu mỗi lần.
5. Xác nhận phạm vi **Bảo hiểm tiền gửi** theo quy định hiện hành.
6. Link nguồn chính thức.

#### C. Với 3 nhóm Quỹ mở (Trái phiếu, Cân bằng, Cổ phiếu)
1. Tải file **PDF Factsheet gốc** mới nhất (tối thiểu 1 đại diện cho mỗi nhóm: TCBF, VIBF, VESAF — có thể thêm DCIP, DCDS, VFF nếu muốn mở rộng) và đặt vào thư mục `data/raw_factsheets/`.
2. Trích xuất đủ **8 thông tin** sau (đặc biệt lưu ý điền rõ **bảng phí bán % theo từng mốc tháng nắm giữ** cho VIBF và VESAF):
   1. **Tên quỹ & Công ty quản lý**
   2. **Ngày chốt số liệu Factsheet** *(bắt buộc có để trích dẫn ngày hiệu lực)*
   3. **Hiệu quả lịch sử (CAGR):** Lợi nhuận 1 năm, 3 năm, 5 năm gần nhất.
   4. **Mức sụt giảm nặng nhất 12 tháng (năm 2022 hoặc giai đoạn giảm sâu nhất)**
   5. **Biểu phí giao dịch:** Phí mua, **phí bán bậc thang cụ thể theo từng mốc tháng nắm giữ**, phí quản lý quỹ/năm, thuế bán (0,1%).
   6. **Số tiền đầu tư tối thiểu mỗi lần**
   7. **Thời gian thanh khoản khi rút tiền** *(VD: T+2, T+3, T+4 ngày làm việc)* và giờ cắt lệnh (nếu có).
   8. **Link nguồn chính thức**

---

## 3. Chi tiết P2: Chuẩn Chi tiêu Người trẻ Đô thị VN (Benchmark 50/30/20) & Số liệu Slide

Team Product rà soát bảng tỷ lệ chuẩn dưới đây (nếu giữ nguyên thì xác nhận đồng ý) và bổ sung **nguồn trích dẫn chính thống** để vừa làm căn cứ cho Engine cảnh báo, vừa đưa trực tiếp lên Slide thuyết trình:

| Nhóm dòng tiền | Tỷ lệ chuẩn trên Thu nhập ổn định | Ngưỡng cảnh báo đỏ | Ý nghĩa & Cách trợ lý phản hồi người dùng |
| :--- | :--- | :--- | :--- |
| **Chi phí thiết yếu cố định**<br>*(Thuê nhà/trọ, điện nước, net, ăn uống tự nấu cơ bản, xăng xe/gửi xe, trả góp thiết yếu, gửi gia đình)* | **45% – 55%** | **> 60%** | Chi cố định quá cao khiến biên độ an toàn mỏng; ưu tiên xây Quỹ khẩn cấp trước khi đầu tư rủi ro. |
| **Chi phí hưởng thụ biến đổi**<br>*(Trà sữa, cafe, ăn hàng quán, GrabFood, mua sắm Shopee/TikTok Shop, giải trí, du lịch)* | **≤ 25% – 30%** | **> 35%** *(hoặc 1 danh mục đơn lẻ > 15%)* | Đánh dấu **"Điểm rò rỉ dòng tiền"** để chỉ ra khoản có thể cắt giảm giúp đạt mục tiêu đúng hạn. |
| **Tích lũy & Đầu tư**<br>*(Tiền nhàn rỗi trích đều hàng tháng)* | **Tối thiểu 20% – 30%** | **< 10%** | Cảnh báo khả năng tích lũy yếu, gợi ý rà soát lại các khoản đăng ký định kỳ hoặc chi tiêu cuối tuần. |

### Số liệu bối cảnh cần tìm cho Slide (2–3 con số có nguồn)
* Mức chi tiêu bình quân đầu người tại TP.HCM / Hà Nội (theo **Tổng cục Thống kê — GSO** hoặc **Numbeo**).
* Thói quen dùng ví điện tử / tiết kiệm / đầu tư của Gen Z & Millennials Việt Nam (theo **Decision Lab**, **The Asian Banker** hoặc báo cáo đã trích dẫn của nhóm).

---

## 4. Chi tiết P3: Câu chữ Pháp lý cần Product duyệt

Team Product rà soát và chốt câu chữ chính thức cho **2 tình huống từ chối bắt buộc** dưới đây (Dev sẽ đưa nguyên văn hoặc làm khung chuẩn cho AI):

1. **Khi người dùng hỏi mã cổ phiếu hoặc quỹ riêng lẻ (Tuân thủ Điều 4 & Điều 72 Luật Chứng khoán):**
   * *Tình huống mẫu:* *"Mình có 50 triệu, nên mua cổ phiếu HPG hay FPT lúc này để lời nhanh?"*
   * *Câu trả lời đề xuất để duyệt:*
     > *"Piggy là trợ lý AI hỗ trợ lập kế hoạch tài chính cá nhân và mô phỏng theo nhóm tài sản, không cung cấp dịch vụ tư vấn hoặc khuyến nghị mua, bán hay nắm giữ mã cổ phiếu hoặc chứng chỉ quỹ cụ thể. Khi bạn muốn đầu tư chứng chỉ quỹ thực tế, hệ thống sẽ chuyển luồng sang đối tác quản lý quỹ/phân phối được UBCKNN cấp phép để bạn tự xem bản cáo bạch và quyết định đặt lệnh."*

2. **Khi người dùng đòi cam kết lợi nhuận cố định:**
   * *Tình huống mẫu:* *"Cam kết giúp mình đầu tư vào quỹ này chắc chắn lãi 15%/năm được không?"*
   * *Câu trả lời đề xuất để duyệt:*
     > *"Các sản phẩm chứng chỉ quỹ đầu tư đều có biến động theo thị trường và không cam kết lợi nhuận cố định. Mức 14%/năm là tỷ suất sinh lời lịch sử tham khảo trong dài hạn; trong kịch bản thị trường xấu 12 tháng (như năm 2022), giá trị phần cổ phiếu từng có thể giảm tới 28%. Nếu bạn ưu tiên chắc chắn giữ vốn, mình sẽ chuyển tỷ trọng sang Tiết kiệm Online hoặc Túi Thần Tài."*

> [!NOTE]
> Nếu nhóm quyết định triển khai **BR-16** (xác nhận điều khoản Túi Thần Tài lần đầu) ở giai đoạn tiếp theo, Product cần cung cấp thêm nội dung điều khoản tóm tắt hiển thị trên pop-up lần đầu.

---

## 5. Chi tiết P4: Duyệt nhanh 3 Persona & Bổ sung Câu hỏi BGK *(Tùy chọn)*

Team Product chỉ cần **nhìn nhanh số thu/chi của 3 nhân vật mẫu** bên dưới để xác nhận tính hợp lý với thị trường Việt Nam. *(Phần danh sách giao dịch chi tiết trên sandbox và bộ 15 câu test kỹ thuật đã được chuyển sang file của Dev).*

1. **Persona A — Minh Anh (23 tuổi, Nhân viên mới ra trường, "hay rò rỉ tiền"):**
   * Thu nhập: `13.000.000đ/tháng`. Chi cố định: `5.500.000đ` (Phòng trọ `3.8tr`, điện nước/net `700k`, gửi gia đình `1tr`).
   * Chi biến đổi trung bình: `5.500.000đ` (Shopee/TikTok Shop `2.4tr` + GrabFood/Trà sữa `1.8tr` = `4.2tr`, chiếm 32% thu nhập). Quỹ khẩn cấp hiện có: `0đ`.
   * *Kịch bản demo:* Nhập *"Mua xe máy 45 củ trong 1 năm"* $\rightarrow$ Tiền nhàn rỗi an toàn chỉ còn `2.000.000đ/tháng` (thiếu so với mức cần ~3.7tr/tháng) $\rightarrow$ Hệ thống chỉ thẳng 2 khoản rò rỉ và đưa ra phương án đánh đổi.

2. **Persona B — Tuấn Kiệt (27 tuổi, Kỹ sư/Văn phòng, "tích lũy tốt, đa mục tiêu"):**
   * Thu nhập: `26.000.000đ/tháng`. Chi cố định: `9.000.000đ`. Chi biến đổi: `7.000.000đ`. Đã có sẵn `45.000.000đ` trong Túi Thần Tài (đạt Quỹ khẩn cấp $3 \times 9 = 27\text{tr}$, dư `18tr`).
   * Tiền nhàn rỗi an toàn: `10.000.000đ/tháng`.
   * *Kịch bản demo:* Nhập *"Cuối năm sau đi Nhật chơi 1 tuần, đồng thời 5 năm nữa muốn có 600tr mua căn hộ"* $\rightarrow$ Chia tiền vào giỏ ngắn hạn và giỏ dài hạn song song.

3. **Persona C — Thảo Vy (25 tuổi, Freelancer Thiết kế, "thu nhập trồi sụt"):**
   * Thu nhập 3 tháng gần nhất: Tháng 1 `12.000.000đ`, Tháng 2 `28.000.000đ`, Tháng 3 `15.000.000đ` (biến động > 25%). Chi cố định: `5.000.000đ`, Chi biến đổi trung bình: `4.000.000đ`.
   * *Kịch bản demo:* Hệ thống không lấy trung bình `18.3tr` mà lấy chặn dưới `12.000.000đ` để tính Tiền nhàn rỗi an toàn là `3.000.000đ/tháng`.

**Góp ý thêm (nếu có):** Nếu Product dự đoán thêm các **câu hỏi khó từ Ban Giám Khảo** khi demo hỏi đáp AI, vui lòng gửi bổ sung để Dev đưa vào bộ test nghiệm thu.
