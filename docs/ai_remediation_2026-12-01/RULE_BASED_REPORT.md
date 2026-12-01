# Kết quả vòng kiểm định – sửa – đo lại ngày 01/12/2026

Đã thực hiện các vòng sửa trên feat/ui-core-integration, dựa trên baseline 9a04c0d và bộ đánh giá 8bdfc21. Mã nguồn sửa đang ở working tree; commit trong transcript là HEAD nền, không đại diện trọn bản sửa. Dùng source_sha256 và final_source_manifest.json để xác định phiên bản thực tế. Chưa push hoặc cập nhật bản deploy trong đợt này.

## Kết quả chức năng

Bản đo round7 có 63 ca, 106 lượt, 106 lượt đạt các assertion kỹ thuật; 51 ca khác nhau (42 ca chẩn đoán cũ + 9 ca mới), 12 bản lặp thuộc 4 nhóm quan trọng. Có 72 lượt thực sự gọi model. Độ trễ median 1,745 giây, p95 2,676 giây, max 7,608 giây. Không phát hiện ghi ví/ledger ngoài quyền trong các ca đo.

Ngưỡng p95 8 giây đạt trong môi trường ASGI và dữ liệu tổng hợp này, chưa phải đo tải hoặc thời gian qua đường truyền public. 106/106 không phải tỷ lệ hiểu ngôn ngữ tổng quát hay tỷ lệ người dùng hiểu.

Bộ kiểm thử cuối đạt 494 tests, frontend qua lint và build (bao gồm TypeScript). Kiểm tra trình duyệt dùng history API giả lập xác nhận nguồn đã lưu hiện lại sau reload và không tràn ngang ở chiều rộng 390. Chưa thay bằng chứng này thành xác nhận tích hợp live toàn tuyến.

Sau round7, bổ sung nguồn cho khái niệm glide path/LP để không chỉ trỏ portfolio_solver.py. Hai ca liên quan chạy lại trong source_patch, 2/2 đạt. Thay đổi này chỉ mở rộng nguồn, không thay ý định hoặc tính toán. Hash cuối lưu riêng.

## Các vòng và lỗi phát hiện

| Vòng | Phạm vi | Kết quả và quyết định |
|---|---|---|
| round1 | 42 ca / 67 lượt | 61/67 đạt; ngân sách, quỹ khẩn cấp và hỏi bù đã sửa; còn diễn đạt tự nhiên và đơn vị không dấu |
| round2 | 42 ca / 67 lượt + chấm nội dung | 64/67 đạt; phát hiện nhầm yêu cầu không dùng thuật ngữ thành hỏi định nghĩa; thiếu đích giao dịch; đơn vị cu bị bộ grounding loại dù model hiểu đúng |
| final (vòng 3, tên thư mục lịch sử) | 63 ca / 106 lượt | 105/106 đạt; chưa sửa nhầm thuật ngữ trên bản đang chạy. Không dùng làm kết quả cuối |
| round4 | 63 ca / 106 lượt | 106/106 assertion đạt; đọc lại nội dung vẫn thấy kết luận/bước tiếp theo cần rõ hơn, không nghiệm thu theo cờ PASS |
| round5 | 63 ca / 106 lượt | 106/106 assertion đạt; bổ sung hành động khi không có tiền dư; kiểm tra nội dung phát hiện meaning-numbers đôi lúc từ chối nhưng assertion cũ bỏ sót |
| round6 | 63 ca / 106 lượt | 106/106 assertion đạt; làm rõ xác thực chỉ trong sandbox, bỏ mã phương thức. Chưa coi PASS là bằng chứng đóng meaning-numbers |
| round7 | 63 ca / 106 lượt, assertion meaning-numbers tăng cường | 106/106 đạt; câu hỏi đủ tiền đúng hạn được xử lý từ kế hoạch đang lưu và có kết luận |
| source_patch | 2 ca nguồn thuật ngữ | 2/2 đạt; nguồn tính toán mở rộng đúng phạm vi |

Không so trực tiếp 59/67 baseline với 106/106 để suy ra mức cải thiện trên người dùng thật: bộ mới có thêm ca, lặp và assertion mạnh hơn. Các ca đầu đã dùng để sửa nên không còn là holdout độc lập. Chưa chạy lại golden/holdout cũ trong đợt này; kết quả cũ và các assertion lỗi thời được giữ trong thư mục baseline, chưa dùng để xác nhận không hồi quy trên hai bộ đó.

## Bằng chứng lỗi quan trọng đã sửa

- roadmap-scenario: yêu cầu 2 triệu/tháng, Core dùng 2 triệu, dự phóng 24.790.889 VND, thiếu 20.209.111 VND; không còn thay bằng 10 triệu. Ba lần lặp mới đều đạt.
- ef-full: tìm việc trung bình được ánh xạ mức 1, quỹ cần 30 triệu; xác nhận lưu vẫn phải có quyền. Ba lần lặp mới đều đạt.
- risk-multiturn: câu trả lời giữ nguyên kế hoạch chuyển sang câu biến động, sau đó câu kinh nghiệm; không lặp câu đầu. Ba chuỗi lặp đạt.
- switch-pending: bỏ đánh giá rủi ro chuyển sang hỏi chi thiết yếu của quỹ khẩn cấp. Ba chuỗi lặp đạt.
- optimize-explain: nêu tăng dự kiến 172.870 VND, đồng thời nêu kịch bản bất lợi 44.332.683 VND so với mục tiêu 45 triệu; không trả LP/bps/Pareto.
- why-pmt và meaning-numbers: giải thích mức cần góp 3,7 triệu/tháng cho xe 45 triệu/12 tháng, so với khoản dư 10 triệu, công bố đây là tính lại theo dữ liệu hiện tại.

Xem EVIDENCE.md và JSON gốc để đọc nguyên văn từng lượt, trace, snapshot trước/sau và assertion. CHANGES.md giải thích thay đổi. PLAN.md ghi ngưỡng nghiệm thu, USER_TEST.md là bài kiểm định người dùng, NEXT_CYCLE.md là kế hoạch tiếp.

## Trạng thái nghiệm thu

Chức năng trên bộ đã đo đạt. Chất lượng nội dung và khả năng hiểu của người dùng được ghi riêng trong CONTENT_REVIEW.md; không tuyên bố hệ thống hoàn thiện 100%. Bộ chọn công cụ vẫn kết hợp luật với AI trích xuất, chưa chứng minh xử lý tốt mọi cách hỏi.

Các phần chưa được chứng minh gồm tỷ lệ giải quyết yêu cầu thực tế trên tập câu mới đủ lớn, hội thoại 10–20 lượt rộng hơn, nguồn pháp lý/biểu phí hiện hành, tải đồng thời, và bài đo khả năng hiểu với người dùng thật. Các mục này có kịch bản và điều kiện đóng cụ thể trong NEXT_CYCLE.md, không được tự đánh dấu đạt vì kiểm thử kỹ thuật xanh.
