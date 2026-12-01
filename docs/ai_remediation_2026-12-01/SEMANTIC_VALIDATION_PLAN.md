# Kiểm định kiến trúc ngữ nghĩa

Các phép đo rule-based trước đây không còn đại diện cho bản semantic mới. Đánh giá lần lượt theo lỗi gốc và nhóm ý định, không mở rộng danh sách từ khóa để đóng ca mới.

Bộ semantic_full có 83 ca / 128 lượt: 42 ca chẩn đoán, 9 biến thể bổ sung, 12 bản lặp và 20 tình huống cách diễn đạt mới (22 lượt). Các tình huống mới được viết trước lượt chạy đầu, sau đó những ca thất bại trở thành regression và không được gọi là holdout kín nữa.

- semantic_smoke đo AI chọn tool trước khi bật diễn giải sinh tự do.
- semantic_novel đo 20 ca mới, phát hiện câu hỏi về kế hoạch đang lưu bị chuyển thành roadmap với toàn bộ khoản dư.
- semantic_full là lượt bị dừng sau khi tái hiện thiếu pending của planner; chỉ dùng chẩn đoán.
- semantic_v2 cung cấp đầy đủ pending và làm rõ hợp đồng nhiệm vụ; mô tả tác vụ giúp model phân biệt ý định, không thêm matcher câu chữ.
- semantic_v3 đo bản đã bổ sung kiểm chứng vai trò tiền trước Core và công bố bắt buộc sau diễn giải. Giữ nguyên số học và quyền trong Core.

Tách kết quả: chọn công cụ, số tiền/ý nghĩa/thời hạn, trạng thái trước/sau, câu trả lời thật, số lượt model, fallback diễn giải và độ trễ. Ca tính toán so trực tiếp Core; chấm ngữ nghĩa cần đọc cả câu hỏi và câu trả lời, không đánh đồng tool đúng với đáp án có ích.

Đối chiếu gpt-5.4-mini và gpt-5.4 trên cùng 10 ca / 12 lượt, tắt diễn giải để cô lập phần định tuyến. Mỗi model một lần, không phải kết luận thống kê hay so sánh tổng thể. Không tự chuyển model sản phẩm nếu chưa có bằng chứng tốt hơn trên cả độ đúng, thời gian và chi phí.

Vẫn dùng tám tiêu chí 0–2 trong PLAN.md; bộ chấm cùng model là phụ trợ. Khả năng hiểu của người dùng thật và độ mới của tài liệu pháp lý/sản phẩm là phép kiểm định riêng. Nếu p95 vượt 8 giây, ghi chưa đạt mục tiêu hiệu năng thay vì hạ chuẩn. Model lỗi không được làm hệ thống tự chọn tool hoặc tự điền số tiền.
