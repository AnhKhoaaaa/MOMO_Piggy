# Các sửa đổi và nguyên nhân

- Ngân sách tháng có trường typed riêng và được truyền vào cả roadmap/optimizer. Dùng kiểm tra None, giữ nguyên ngân sách 0. Số tiền giao dịch không dùng thay ngân sách tháng.
- Prompt extraction có ánh xạ mức tìm việc 0–3, cấu trúc thu nhập, nghĩa vụ, đích giao dịch, thiết bị; cung cấp câu hỏi và toàn bộ lựa chọn đang chờ để nhận câu trả lời tự nhiên.
- Yêu cầu rõ ràng sang công cụ khác ưu tiên hơn bảng hỏi cũ. Luật nhận diện có chuẩn hóa dấu và mở rộng theo nhóm ý định; vẫn là hệ thống kết hợp luật và model, chưa là bộ chọn tool hoàn toàn bằng AI.
- Hỏi khái niệm được phân biệt với yêu cầu chạy công cụ. Phủ định “đừng dùng thuật ngữ” không bị chuyển sang giải nghĩa thuật ngữ.
- Giải thích mức góp/khả năng đạt mục tiêu dùng dữ liệu thu chi và mục tiêu đang lưu để tính lại, nói rõ đây là kết quả hiện tại; không giả vờ nhớ chính xác một kịch bản chưa lưu.
- Lộ trình nêu đủ/chưa đủ, số thiếu và thời hạn gợi ý từ Core. Phân bổ tối ưu nêu chênh lệch tiền và kịch bản bất lợi cạnh mục tiêu; bỏ chứng chỉ LP/bps khỏi câu trả lời phổ thông.
- Đánh giá rủi ro chuyển mã giới hạn thành tiếng Việt. Quỹ khẩn cấp nhắc lại các giả định. Xác thực dịch mã phương thức, giới hạn phát biểu ở quy tắc mô phỏng chưa xác minh pháp lý hiện hành.
- Kế hoạch thường nêu kết luận và bước tiếp theo, bao gồm trường hợp không có tiền dư. Toàn bộ câu thêm được tạo từ kết quả typed và qua cùng bộ kiểm tra grounding.
- Nguồn Core chỉ đến đúng service thay vì dùng một YAML cho mọi công thức. Căn cứ nằm trong cả bản xem trước đánh giá. Lịch sử chat hiển thị lại nguồn đã lưu sau reload.
- Bộ đánh giá ghi đầu vào Core, hash mã nguồn, thêm đối chiếu Core và kiểm tra nội dung vào assertion; thống kê kỹ thuật riêng với chất lượng diễn giải. Lỗi bộ chấm được loại và phải đối chiếu nội dung.

Một kiểm thử thu chi cũ lỗi khi sang tháng 12 do cấu hình dùng ngày cố định tháng 11 nhưng giao dịch dùng đồng hồ thật. Sửa kiểm thử để hai thao tác dùng cùng đồng hồ, giữ các giá trị mong đợi. Không sửa logic thu chi để che lỗi kiểm thử.
