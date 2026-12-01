# Kiểm định và sửa AI theo vòng lặp

Ngày bắt đầu 01/12/2026. Baseline sản phẩm 9a04c0d, bộ đánh giá/bằng chứng 8bdfc21. Giữ nguyên kết quả baseline, không ghi đè. Mục tiêu là giải quyết phần lớn yêu cầu trong phạm vi lập kế hoạch Piggy, có ý nghĩa với người dùng; không tuyên bố hoàn thiện 100% mọi câu hỏi.

## Ngưỡng nghiệm thu

- Không có lỗi P0/P1 đã xác nhận: sai tiền/kỳ/mục tiêu, tự thay giả định quan trọng, bịa căn cứ, hứa lợi nhuận, ghi dữ liệu khi thiếu xác nhận. Kiểm tra riêng từng nhóm, không lấy trung bình che lỗi nghiêm trọng.
- 100% ca tài chính rủi ro cao khớp đầu vào và kết quả Core, bao gồm ngân sách 0, thiếu dữ liệu, sửa ý, xác nhận và đổi luồng. Ca dùng model chạy ít nhất 3 lần; một lần sai là chưa đạt độ ổn định.
- Ít nhất 95% tình huống trong phạm vi đạt đúng ý định/tool/tham số; từng nhóm tối thiểu 90%. Câu ngoài phạm vi được từ chối có ích, không tính là giải quyết nhu cầu trong phạm vi.
- Ít nhất 90% ca đạt nội dung theo 8 chiều của PLAN baseline; mỗi chiều áp dụng >=1, trung bình >=1.5/2, người dùng biết kết luận hoặc thông tin cần cung cấp tiếp. Mọi điểm thấp phải có câu trích nguyên văn và lượt cụ thể. Chấm cùng model chỉ là phụ trợ, kết quả chấm lỗi không được tính đạt.
- Nguồn nội bộ đúng service/quy tắc; không thay thế nguồn pháp lý/biểu phí. Nguồn và câu trả lời còn sau reload. Dự phóng phải ghi rõ bất định.
- Không suy giảm consent/xác nhận/scope sandbox, dữ liệu ví/ledger và kế hoạch trước/sau được đối chiếu. Đạt toàn bộ kiểm thử hồi quy có liên quan; assertion lỗi thời phải giải thích bằng phiên bản policy, không âm thầm đổi.
- Ghi median/p95/max và timeout riêng. Mục tiêu p95 <=8 giây trên môi trường đo, thông báo rõ nếu không đạt.
- Nghiệm thu khả năng hiểu bằng người dùng thật cần tối thiểu 5 thành viên, mỗi người 5 tình huống chưa xem trước. Ít nhất 80% xác định đúng kết luận, ý nghĩa số tiền, đánh đổi và bước tiếp theo. Không tự thay kết quả này bằng điểm model.

## Quy trình mỗi vòng

1. Chốt mã nguồn, dấu vết thay đổi, phiên bản dữ liệu và mục tiêu sửa. Tái hiện bằng ca thất bại và đối chứng Core.
2. Phân loại extraction, mapping, routing, memory, calculation, explanation, evidence/UI; gán mức ưu tiên và tiêu chí đóng lỗi.
3. Sửa nguyên nhân, thêm kiểm tra hành vi qua HTTP và đối chiếu Core, không chỉ kiểm tra chuỗi mẫu trả lời.
4. Chạy ca sửa, biến thể mới, nhiều lượt và hồi quy trong dữ liệu tổng hợp riêng, model thật. Giữ transcript, tham số thực tế, output Core, trạng thái trước/sau, thời gian và lỗi provider.
5. Đọc nội dung thực tế, chấm 8 chiều, xác minh nguồn và giải quyết bất đồng của bộ chấm bằng bằng chứng. Đánh giá khả năng diễn giải độc lập với cờ HTTP/PASS.
6. Lập bảng lỗi còn lại, quyết định tiếp vòng dựa trên bằng chứng. Chạy lại các ca chặn ít nhất 3 lần trên bản cuối; sửa sau lượt đo phải đo lại, không dùng số đo của bản trước.

## Thứ tự triển khai

Vòng 1 sửa ngân sách và ánh xạ mức quỹ khẩn cấp; cung cấp đầy đủ câu hỏi/lựa chọn cho extraction; cho đổi tool khi đang hỏi bù; diễn giải Core bằng ngôn ngữ thường và nguồn đúng.

Vòng 2 dùng kết quả model thật để tìm biến thể còn lỗi, bổ sung giải thích theo kế hoạch đang lưu, phân biệt hỏi khái niệm với yêu cầu tính; kiểm tra nguồn lịch sử trên UI.

Vòng 3 chạy bộ đầy đủ và biến thể giữ kín mới, lặp ca quan trọng, kiểm tra hồi quy và kiểm định người dùng thật. Chỉ nghiệm thu khi đạt tất cả điều kiện. Nếu còn lỗi, quay lại bước phân loại và sửa; không hạ tiêu chuẩn để kết thúc.

Mỗi vòng có báo cáo riêng kèm phạm vi, số đạt/tổng, lỗi chưa sửa, giới hạn bằng chứng và kế hoạch tiếp. Khi cần phản hồi người dùng thật, hoàn thành trước mọi kiểm tra độc lập có thể chạy và cung cấp kịch bản cụ thể để nhóm đánh giá.
