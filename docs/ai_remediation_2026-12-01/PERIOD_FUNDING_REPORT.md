> Báo cáo lịch sử trước khi bổ sung nguồn giao dịch lịch sử. Xem [báo cáo cập nhật](HISTORY_ONE_OFF_REPORT.md) cho phạm vi và kết quả hiện tại.

# Chi phát sinh một lần và lịch góp hai giai đoạn — 01/12/2026

Đã thay phép tính dùng một mức ngân sách cố định bằng lịch gồm một kỳ góp trong tháng hiện tại và các kỳ góp từ tháng sau. Phạm vi đã nối và kiểm chứng là dòng tiền nhập tay có khoản phát sinh sandbox được ghi nhận riêng theo tháng. Phần diễn giải không còn yêu cầu dời mục tiêu dài hạn chỉ vì giả định khoản chi một lần tiếp tục mãi.

## Cách tính và chốt bảo vệ

- AI nhận diện yêu cầu và mục tiêu cần bảo vệ; Core tính tiền, phân bổ sản phẩm, lợi suất giả định và thời hạn. AI không tự tính hoặc tự phê duyệt lịch góp.
- Khoản phát sinh giảm khả năng góp của đúng tháng được ghi nhận. Thu nhập và chi phí định kỳ đã nhập không bị sửa thành một mức mới.
- Khoản đã góp được tính một lần vào vốn của mục tiêu và trừ khỏi phần có thể góp thêm trong tháng. Lưu phiên bản kế hoạch không làm phát sinh thêm vốn.
- Hạn mức từ tháng sau lấy theo ngân sách đã chọn và dòng tiền định kỳ đã xác minh. Không tự tăng hạn mức sau khi lưu một phương án có mức góp tháng này thấp hơn.
- Mỗi mục tiêu có mức góp tháng này, mức góp từ tháng sau, số kỳ còn lại và giá trị dự kiến tại hạn cuối. Khoản góp của từng mục tiêu dừng khi hết thời hạn tương ứng.
- Phân bổ có xét mức mua tối thiểu, quỹ khẩn cấp, giới hạn rủi ro và tiền nguyên VND. Nếu cách làm tròn khiến hai giai đoạn dùng sản phẩm khác nhau, vốn giai đoạn đầu không tự được tính như đã chuyển sang sản phẩm giai đoạn sau.
- Phương án khả thi phải đủ ngân sách cho các kỳ sau và đạt số tiền của từng mục tiêu tại hạn cuối theo lợi suất giả định. Không đổi số tiền hoặc thời hạn mục tiêu được bảo vệ để làm kết quả trông khả thi.
- Nếu không đủ ngân sách, tìm phương án trên chính lịch hai giai đoạn: dời hoặc giảm mục tiêu không được bảo vệ, hoặc đề nghị tăng phần dành dụm trong khoản dư đã xác minh. Nguồn tiền chưa có chỉ là điều kiện, không được xác nhận lưu.
- Chọn phương án và xác nhận lưu là hai thao tác. Thực thi khoản góp tháng này cần xác nhận riêng; gửi lại cùng phiếu không trừ tiền lần nữa. Không tạo lệnh 0 đồng. Sang tháng mới phải tính lại trước khi dùng lịch cũ để thực thi.

## Kịch bản xuyên suốt

Thu nhập 26 triệu/tháng, chi cố định 9 triệu, chi biến đổi 7 triệu: khoản dư định kỳ 10 triệu. Hai mục tiêu là đi Nhật 50 triệu trong 13 kỳ và mua nhà 400 triệu trong 60 kỳ.

| Thời điểm | Kết quả |
|---|---|
| Lập kế hoạch với ngân sách 8 triệu | Hiện ba phương án; tăng mức dành dụm lên 9,4 triệu trong khoản dư đã xác minh cần người dùng xác nhận |
| Thực hiện kỳ góp 9,4 triệu | Ví mô phỏng giảm từ 20 triệu xuống 10,6 triệu; gửi lại phiếu giữ nguyên kết quả |
| Chat báo chi thêm 3 triệu, giữ mục tiêu đi Nhật | Chỉ tính giả định; chưa ghi chi và chưa thay kế hoạch |
| Ghi khoản chi sandbox 3 triệu | Ví còn 7,6 triệu; khoản dư tháng này còn 7 triệu; khoản dư định kỳ vẫn 10 triệu |
| Tính phần góp còn lại tháng này | Đã góp 9,4 triệu nên đề xuất góp thêm 0 đồng; không thu thêm một kỳ góp nữa |
| Lịch từ tháng sau | Đi Nhật 3,8 triệu/tháng, mua nhà 5,6 triệu/tháng; tổng 9,4 triệu, trong hạn mức đã chọn |
| Mục tiêu và hạn cuối | Giữ đi Nhật 50 triệu/13 kỳ và mua nhà 400 triệu/60 kỳ; không còn dời mua nhà lên 84 kỳ vì khoản chi một lần này |
| Xác nhận lưu phương án | Tạo phiên bản mới, giữ nguyên ví 7,6 triệu; không tự chuyển tiền |

Giá trị dự kiến đạt mục tiêu có phần lợi suất giả định, không phải cam kết thu nhập hoặc số tiền chắc chắn nhận được. Vốn đã góp được ghi nhận theo giá gốc, chưa phản ánh biến động giá thị trường thực tế.

## Kiểm chứng và bằng chứng

**Kết quả cuối:** 812 kiểm thử backend đạt, gồm 51 ca mới về lịch góp; frontend qua lint và build. Lượt cuối với model thật gpt-5.4-mini qua đủ 13 bước và dấu nhận diện mã app khớp bản đang có tại máy.

Kết quả cuối nằm trong [PERIOD_FUNDING_VALIDATION.json](PERIOD_FUNDING_VALIDATION.json), dấu nhận diện mã trong [period_source_manifest.json](period_source_manifest.json), và toàn bộ hội thoại/yêu cầu HTTP của lượt cuối trong [period_release_flow.json](period_release_flow.json).

Bộ kiểm thử mới kiểm tra phép cộng độc lập khi lợi suất bằng 0; tăng trưởng riêng hai phần vốn khi sản phẩm khác nhau; các mốc thời hạn 1/11/12/35/36/60/61/1200 tháng và năm mức rủi ro; thiếu tiền ở hạn cuối tháng này; ngân sách các tháng sau; giao dịch đã thực hiện; nhiều khoản phát sinh; xác nhận riêng; thực thi đúng khoản tháng này; chống trừ tiền lặp; khôi phục ngân sách và giữ hạn cuối khi sang tháng mới; chặn lịch cũ hoặc thu nhập tương lai giảm.

Các artifact `period_full_flow_*`, `period_final_flow.json` và `period_verified_flow.json` giữ lại các lần chạy trong quá trình sửa. Dấu nhận diện mã trong từng file phân biệt chúng với bản cuối; không dùng báo cáo phiên bản trước để tuyên bố toàn bộ mã hiện tại đã được nghiệm thu.

## Giới hạn còn lại

1. Dữ liệu lịch sử giao dịch chưa có phân loại khoản chi một lần đáng tin cậy vẫn được tính thận trọng theo trung bình lịch sử. Chưa tự loại một giao dịch khỏi chi định kỳ chỉ từ lời đoán hoặc từ khóa trong mô tả. Lịch hai giai đoạn đã kiểm chứng ở nguồn nhập tay có khoản phát sinh ghi riêng; chưa tuyên bố xử lý đủ mọi nguồn dữ liệu.
2. Chưa có lịch tự động trích tiền các tháng sau. Lịch góp là kế hoạch và dự phóng; thực thi hiện hỗ trợ khoản góp được xác nhận trên sandbox.
3. Không kiểm tra trực tiếp giao diện bằng trình duyệt được: công cụ trả về “Local browser access is unavailable for this chat”. Frontend được kiểm tra lint/build; luồng được kiểm tra qua API và model thật, không tương đương nghiệm thu trải nghiệm người dùng.
4. Chưa chạy lại toàn bộ bộ đánh giá AI tổng quát hoặc đánh giá với người dùng thật. Các lỗi ngữ nghĩa ngoài luồng này, gồm phân biệt giảm thêm chi tiêu với đặt tổng ngân sách, chưa được chứng minh đã hết.
5. Đây là mã tại máy trên nhánh feat/ui-core-integration; lượt này chưa push hoặc cập nhật bản deploy công khai.
