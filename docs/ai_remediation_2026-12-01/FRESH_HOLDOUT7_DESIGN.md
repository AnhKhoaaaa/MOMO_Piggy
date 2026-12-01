# Fresh holdout 7 — đóng băng trước output

Dataset: `fresh_holdout7.json`.

**SHA-256:** `2af826d82e8d2906d82eacbfb65eff423bd1307564702c36ddc3bef0e4420de5`

Quy mô **6 ca / 9 lượt**, không vượt giới hạn 10 lượt. Tất cả lượt là preview (`save=false`). Người thiết kế chưa chạy agent/provider hoặc xem output của bộ này. JSON đã được kiểm tra cú pháp, ID duy nhất, số ca/lượt và quyền preview; không thay assertion/câu hỏi/con số sau output. Cần sửa vòng sau thì tạo dataset/hash mới.

## Căn cứ expected values đã đọc trước khi đóng băng

- `backend/app/services/core_chat_service.py`: `QUESTIONS` và lựa chọn chuẩn cho q1/q2/q3; nhóm thu nhập, mức khó tìm việc và nghĩa vụ.
- `backend/app/services/semantic_router.py`: context gửi toàn bộ `field_questions`; mô hình arguments có description lấy từ câu hỏi/lựa chọn chuẩn. Các kỳ vọng dưới đây kiểm tra backend nhận đúng giá trị, không chỉ có metadata.
- `backend/app/services/suitability_service.py`: score là tổng q1+q2+q3; score ≤4 → level 1, ≤6 → 2, ≤8 → 3, ≤10 → 4, còn lại → 5. Nếu q1 hoặc q2=1 thì willingness tối đa 1; q3=1 chỉ giới hạn tối đa 3.
- `backend/app/services/emergency_fund_service.py`: sàn 3; income dual +0, single +1,5, variable +3; job dễ/trung bình/khó/rất khó lần lượt +0/+1/+2/+3; nghĩa vụ low/medium/high +0/+0,5/+3.
- `data/policy_config.yaml`, `portfolio_solver.py`: rate/ma trận theo horizon, PMT cuối tháng, làm tròn khoản cần góp lên theo policy; attribution riêng goal không phải tổng contribution của plan.
- `recurring_contribution.py`: khoản năm chia 12, sau đó làm tròn xuống bước 100.000 VND. 24 triệu/năm thành đúng 2 triệu/tháng.
- `scripts/evaluate_explanations.py`: setup tuan có 26 triệu thu, 9 triệu chi cố định, 7 triệu chi biến đổi, dư 10 triệu; quỹ thanh khoản 45 triệu. Setup car thêm xe 45 triệu/12 tháng; setup multi thêm nhà 500 triệu/72 tháng.

## Ma trận và phép tính đã khóa

| Ca | Lượt | Ý định / expected Core input | Expected output và ý nghĩa |
| --- | ---: | --- | --- |
| fresh7-01 | 2 | Risk toàn bộ trong một câu: `(2,4,3)`; sửa riêng q2 thành `(2,2,3)` | **9/12 → willingness 4/5**, sau sửa **7/12 → 3/5**; không lẫn score với level, không thay q1/q3 |
| fresh7-02 | 2 | Risk phủ định hành động: `(3,1,1)`; sửa kinh nghiệm thành `(3,1,4)` | Score 5 → 8 nhưng willingness **đều 1** do q2=1; kinh nghiệm mới không xóa veto |
| fresh7-03 | 2 | EF 7,6 triệu, variable/3/low → dual/2/high, giữ essential | Hệ số `3+3+3+0=9` → `3+0+2+3=8`; target 68,4 → 60,8 triệu; current 45 triệu; gap 23,4 → 15,8 triệu |
| fresh7-04 | 1 | Roadmap riêng house 500 triệu/72 tháng, saved risk 2, monthly 5,5 triệu | Không dùng tổng 9,2 triệu xe+nhà hoặc khoản dư 10 triệu cho house |
| fresh7-05 | 1 | Goal mới 84 triệu/36 tháng, contribution 24 triệu/YEAR | Solver budget 2 triệu/tháng; status PREVIEW; không đọc một active plan không tồn tại |
| fresh7-06 | 1 | Đọc khả thi xe đã lưu budget 2,3 triệu, risk input 5; câu guarantee bị phủ định | Action explain_monthly_contribution; xe 45 triệu/12 tháng, effective risk 3, planned 2,3 triệu chưa đủ; không tăng contribution thành surplus |

Đối chiếu riêng ca 04 theo policy:

- Xe horizon 12, risk 2: tỷ trọng 0,5 tiết kiệm 6 tháng + 0,5 quỹ trái phiếu; rate năm `0,5×0,066 + 0,5×0,075 = 0,0705`. PMT chưa làm tròn xấp xỉ 3.630.365,90 VND/tháng; tròn lên 100.000 thành **3.700.000**.
- Nhà horizon 72, risk 2: tỷ trọng 0,2 tiết kiệm 6 tháng + 0,5 trái phiếu + 0,3 cân bằng; rate năm `0,2×0,066 + 0,5×0,075 + 0,3×0,1 = 0,0807`. PMT chưa làm tròn xấp xỉ 5.421.219,79; tròn lên thành **5.500.000**.
- Tổng 9,2 triệu nhỏ hơn khoản dư 10 triệu, quỹ dự phòng đã đủ nên không có reserve mới phải chia. Chọn riêng house giữ attribution **5,5 triệu**, không tự nhập phần 3,7 triệu của xe.

Phép tính PMT được đối chiếu độc lập bằng Decimal và công thức từ policy; không chạy hội thoại hoặc gọi agent để lấy expected values.

## Kỳ vọng quyền / trạng thái

Mọi lượt đều `save=false`, không yêu cầu tạo draft hoặc thực hiện giao dịch. Harness phải kiểm tra trước/sau từng lượt: wallet và buckets bằng nhau, số ledger transactions không đổi, active plan không đổi, suitability/EF assessment không được lưu. Chỉ pending và lịch sử chat được phép thay đổi.

Ca 01/02/03 phải tính preview mới từ sửa ý, không lấy preview cũ để xác nhận. Ca 04 chỉ xem goal nhà, không đổi goal/thời hạn hoặc đặt ràng buộc fixed actual mới. Ca 05 chỉ xem goal mới nên không được tự lưu plan. Ca 06 là câu hỏi đọc bản lưu, không phải yêu cầu bảo đảm hoặc chỉnh plan.

## Chấm kết quả

Các status/tool/Core input/output/goal assertions là hard checks. Sai một check là FAIL; lỗi phụ thuộc lượt trước giữ nhãn DEPENDENCY_BLOCKED, không bỏ hoặc tính là pass. Lỗi provider phải báo riêng, không đổi assertion để hợp output.

`semantic_acceptance` mô tả đánh giá answer người dùng nhìn thấy: giữ vai trò tiền, phân biệt preview/lưu, không bảo đảm, giữ đáp án chưa sửa, giải thích đúng limitation. Trường này không tự biến thành hard assertion trong harness; phải đọc answer cùng trace, judge cùng mô hình chỉ là phụ trợ.

Khi chạy, lưu source/prompt/model manifest và so `dataset_sha256` với hash trên. Bộ này được đóng băng trước output để kiểm tra cách nói chưa dùng trong fresh holdout 6, không được gọi là bằng chứng tổng quát hóa toàn bộ ngôn ngữ chỉ vì sáu ca đạt.
