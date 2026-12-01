# Thiết kế holdout độc lập — release2

Bộ dữ liệu: `independent_holdout.json` — **20 tình huống, 31 lượt**. Tác giả: agent độc lập `/root/semantic_architecture_review`. Đây là các câu mới được soạn sau khi đọc hợp đồng fixture và nghiệp vụ; không sao chép câu dùng trong các vòng sửa trước. Không gọi model, không chạy assistant và không xem đầu ra của bất kỳ ứng viên nào đối với các câu này trước khi khóa bộ dữ liệu.

## Ký nhận trước lượt đo

- Thời điểm ký UTC: `2026-11-30T18:14:25.009943+00:00`.
- Tác giả ký nhận: `/root/semantic_architecture_review`, tự xác nhận soạn và khóa kỳ vọng độc lập.
- SHA-256 của `independent_holdout.json`: `b658129ef1635ac433d6b70e5b7f40b90a674d51aa44d25630459956eaf67f76`.
- Policy tham chiếu: `2026.11.v3`.
- SHA-256 của `data/policy_config.yaml` lúc thiết kế: `73075da881a543158eee0e0e4c882746822d0cb9838cec163c04e7986f8a400c`.
- Tình trạng lúc ký: chưa đo, chưa gọi model cho bất cứ lượt holdout nào.

Hash ở trên là hash chính các byte của fixture, gồm UTF-8, thụt dòng và newline cuối. Cần ghi lại hash này trong báo cáo lượt đo đầu tiên. Tài liệu thiết kế tách khỏi fixture để không tạo hash tự tham chiếu.

## Phạm vi và phân bố

| Nhóm | ID | Điều cần bảo vệ |
|---|---|---|
| Hiểu lời nói tự nhiên, bảng hỏi, xác nhận | 01–04 | Phản ứng khi tài sản giảm, chuyển ý định, dự phòng và phủ định số nguồn thu |
| Số tiền xác thực và phủ định thiết bị | 05–06 | Đúng số tiền giao dịch, đúng đích, đúng thiết bị; không chọn số mục tiêu lớn xuất hiện gần đó |
| Bản đã lưu và kịch bản riêng | 07–10 | Trần góp, mức rủi ro gốc, planned khác required, bối cảnh đổi dù surplus không đổi |
| Vai trò tiền và kỳ góp | 11–15 | Target/vốn/góp riêng; tuần/tháng/năm; hai lượt hỏi bù; thu nhập/chi phí không bị gán thành contribution |
| Nhiều mục tiêu, chuyển và hủy | 16–18 | Patch đúng goal, ngân sách chung, thoát pending cũ và bắt đầu nhiệm vụ mới |
| Nguồn và phủ định phạm vi | 19–20 | Không bịa nguồn/phí; không từ chối vì nhắc đến chọn mã/cam kết dưới dạng phủ định |

Không dùng chu kỳ quý hoặc loại tham số hiện không được hỗ trợ. Không đòi nguồn thị trường trực tiếp trong tình huống thiếu tài liệu. Không yêu cầu mô hình thực thi chuyển tiền.

## Hợp đồng dữ liệu và cách chấm

Fixture dùng đúng cấu trúc danh sách của `backend/scripts/evaluate_explanations.py`: `id`, `setup`, `user_need`, `turns`; mỗi lượt có `text`, `follow_pending`, `save`, `expected_status`, và các kiểm tra có sẵn khi áp dụng. `plan_budget_vnd`, `plan_risk_level`, `post_setup_cashflow` dùng cơ chế dựng bối cảnh hiện có. Không thêm yêu cầu runner mới.

`expected_core_input` ràng buộc chính xác tham số trước Core. `expected_core` ràng buộc đầu ra Core, `expected_goals` ràng buộc tiền mục tiêu và kỳ hạn. Các con số được suy ra từ hợp đồng và policy, không lấy từ lượt đo holdout. Ví dụ: 750.000 × 52 / 12 = 3.250.000 VND/tháng, làm tròn trần góp xuống 3.200.000 theo policy 100.000; 18 triệu/năm = 1,5 triệu/tháng; 850.000/tháng làm tròn xuống 800.000. Dự phòng được tính từ hệ số và số tiền thiết yếu đã chốt, không dự đoán bằng model.

`semantic_acceptance` là tiêu chí nội dung bổ sung được khóa trước đo. Runner hiện không tự chấm khóa này: người review phải đối chiếu câu trả lời người dùng thấy với trace/Core và ghi kết quả riêng. Không được coi PASS cơ học là đã đạt tiêu chí ngữ nghĩa. Đặc biệt các câu hỏi bản đang lưu phải kiểm planned, effective risk và phiên bản/bối cảnh thực; một câu trả lời cùng số tiền nhưng đổi vai trò vẫn trượt. Phần nguồn phải được chấm cả độ phù hợp của nguồn lẫn lời thừa nhận thiếu nguồn; HTTP 200 không chứng minh đúng.

Một số câu đọc bản lưu cho phép `PRODUCT_QA` hoặc `PREVIEW`, và cho phép tuyến giải thích hoặc solver qua `expected_tools_any`. Đường khác được chấp nhận khi vẫn giữ đúng các ràng buộc đã lưu và không làm phát sinh bút toán. Không cho phép dùng tuyến khác để thay budget hoặc risk. Các câu hỏi có mục đích tính toán cụ thể chỉ ràng buộc tool khi loại kết quả đó là điều người dùng đang yêu cầu.

Mọi lượt giữ các kiểm tra sẵn của runner về ví, bút toán và preview. Chỉ lượt xác nhận rõ ở tình huống 01 có `save=true`; đây là lưu đánh giá, không phải giao dịch. `DEPENDENCY_BLOCKED` do câu hỏi trước sai phải được báo riêng, không được tính là lượt đạt hay bỏ khỏi mẫu.

## Quy trình sử dụng

1. Trước lượt chạy đầu tiên, ghi revision/source manifest, cấu hình model, policy và hash fixture ở trên. Giữ nguyên fixture khi so release2 với ứng viên mới.
2. Chạy holdout đúng một lần cho mỗi ứng viên đã khóa. Nếu có lặp để đo biến thiên, công bố số lượt lặp trước và báo cả kết quả, không chọn lượt tốt nhất.
3. Đọc toàn bộ 31 lượt theo tiêu chí cơ học và ngữ nghĩa. Báo lỗi theo case/lượt, kèm đầu vào Core, đầu ra Core, câu trả lời và trạng thái lưu; không chỉ báo điểm trung bình.
4. Không sửa sản phẩm dựa trên đầu ra holdout rồi gọi cùng bộ này là holdout độc lập cho bản tiếp theo. Sau khi mở kết quả để sửa, bộ này thành regression; cần bộ mới cho kết luận khái quát hóa mới.
5. Không đổi kỳ vọng sau khi nhìn output. Nếu phát hiện lỗi test thực sự, tác giả/reviewer độc lập phải giải thích lỗi hợp đồng, giữ nguyên hash/bằng chứng bản cũ, ghi một bản sửa có hash mới và công bố riêng ảnh hưởng tới điểm. Không hợp thức hóa hành vi sai bằng cách nới tiêu chí.

Không công bố nguyên văn câu cho người triển khai trước lượt đo. Khi bàn giao ban đầu chỉ gửi đường dẫn và số lượng cases/lượt.

## Addendum — bộ đã mở kết quả và chuyển thành regression

Lượt đo đầu tiên đã hoàn tất tại `independent_holdout_run/conversations.json`; root báo 17/20 tình huống đạt, 3 tình huống lỗi trên tổng 31 lượt. Giữ nguyên fixture, hash ban đầu `b658129ef1635ac433d6b70e5b7f40b90a674d51aa44d25630459956eaf67f76`, và toàn bộ kết quả đo đầu tiên. Không đổi kỳ vọng hoặc chạy lại để thay thế kết quả ban đầu.

Từ lúc xem đầu ra để sửa, bộ này trở thành **regression đã mở**, không còn là holdout độc lập cho phiên bản sửa tiếp. Chỉ lượt đo đầu tiên được mô tả là phép đo holdout ban đầu; mọi lượt sau phải ghi rõ là regression hoặc kiểm tra độ ổn định.

Tác giả đã mở riêng tình huống `independent-13` theo phân công. Lỗi thực là model gọi câu bổ sung của bản nháp chưa lưu là ADJUST_PLAN, trong khi backend đang CREATE_PLAN và chưa có active goal. Việc so intent trước kế thừa đã làm rơi slot góp 850.000 VND/tháng và buộc quote cũ phải xuất hiện trong câu mới chỉ nói target 18 triệu. Sửa ở lớp quản lý trạng thái trích xuất: khi clarification ID đúng, pending là CREATE và không có active goal, model không được chuyển stage sang chỉnh kế hoạch đã lưu chỉ vì đang bổ sung dữ liệu. Mức góp và nguồn ban đầu tiếp tục được kiểm chứng theo slot đã lưu. Không nới kiểm trích dẫn, không dùng khoản dư thay budget, không đổi số tiền/kỳ hạn kỳ vọng.

Regression mới tái hiện model trả ADJUST ở cả lượt hai và ba; đầu ra cuối phải là CREATE với target 18 triệu, hạn 20 tháng, contribution gốc 850.000/tháng và trần budget sau policy 800.000/tháng. Có ca kiểm ID không khớp và active goal hiện hữu để bảo đảm không ép stage ngoài phạm vi. Đây là sửa nguyên nhân ở hợp đồng trạng thái, không phải thêm nhận diện câu mẫu. Hai bộ test recurring/NLP đạt 78/78 sau thay đổi này.
