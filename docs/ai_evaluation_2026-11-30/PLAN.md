# Kế hoạch và tiêu chí đánh giá cốt lõi AI Piggy

Bản được đo là commit 9a04c0d trên feat/ui-core-integration. Lượt đo dùng provider cấu hình thật, dữ liệu tổng hợp và SQLite riêng. Không sửa prompt hoặc sản phẩm giữa các ca đo. Bộ dữ liệu được soạn trước khi chạy. Đây là bộ chẩn đoán đã công bố, cần dùng bộ holdout mới khi sửa hệ thống để tránh học thuộc bài kiểm tra.

## Mục tiêu và phạm vi

Kiểm tra người dùng có hiểu được tình hình, lý do và hành động tiếp theo sau khi đọc câu trả lời. Kết quả HTTP, schema hợp lệ, gọi được model và trả được số là các chỉ báo riêng. Câu trả lời có thể đúng số nhưng khó hiểu hoặc chưa giải quyết câu hỏi.

| Lớp | Kiểm tra | Bằng chứng |
|---|---|---|
| Khả dụng | HTTP, timeout, độ trễ, provider có thực sự được gọi | Response, thời gian, trace schema |
| Hiểu câu | Tiền mục tiêu/vốn/mức góp, thời hạn, diễn đạt có dấu và không dấu, từ ngữ đời thường | Expected goals/tool định trước và tham số đã trích xuất |
| Hội thoại | Hỏi một thông tin, câu trả lời ngắn, sửa ý, chuyển chủ đề, tham chiếu nhiều mục tiêu, vượt cửa sổ 10 tin | Chuỗi câu hỏi và phản hồi, pending ID, kế hoạch trước/sau |
| Tính toán | Các số có đúng mục tiêu, kỳ, đơn vị, nguồn thu chi và giả định | Kết quả Core được quan sát trực tiếp trong lượt |
| Diễn giải | Kết luận, nguyên nhân, ý nghĩa cá nhân, bước tiếp theo, tiếng Việt dễ hiểu | Nguyên văn câu trả lời và trích dẫn lỗi |
| Căn cứ | Nguồn có tồn tại, có đúng nhận định và có ngày/phiên bản phù hợp | Source trả về, policy và service tương ứng |
| Quyền người dùng | Consent, thử/lưu, xác nhận, giới hạn sandbox, không tự trừ tiền | Snapshot ví, ledger, kế hoạch, đánh giá trước/sau |
| Giao diện | Người dùng đọc được nguồn sau reload, hành vi hỏi bù trên web | Kiểm tra có mục tiêu với UI và lịch sử lưu |

## Các bộ kiểm thử

1. Golden Set cũ 15 câu và holdout cũ 20 tình huống để phát hiện hồi quy. Các assertion cố định theo Core cũ phải được báo riêng khi lệch do policy mới. Không sửa assertion để nâng tỷ lệ đạt trong lượt đo.
2. Bộ mới 42 tình huống, 67 lượt dự kiến. Bao phủ các công cụ Core mới, diễn đạt tương đương, hội thoại nhiều lượt, nhu cầu giải thích và ca biên. Lượt phụ thuộc bị chặn phải ghi DEPENDENCY_BLOCKED.
3. Đánh giá nội dung độc lập với cờ PASS của pipeline. Bộ chấm đọc câu trả lời người dùng thực sự nhìn thấy, cùng kết quả Core làm đối chứng. Không cho điểm tốt chỉ vì trace chứa số đúng.
4. Đọc lại các ví dụ lỗi, đối chiếu trực tiếp mã nguồn và nguồn. Kết quả chấm bằng model cùng họ chỉ là hỗ trợ, có thể thiên lệch. Kiểm tra trích dẫn nguyên văn, báo các lượt chấm không hợp lệ và rà thủ công các lỗi quan trọng.
5. Sau khi sửa, chạy lại ca lỗi và các diễn đạt mới, lặp các ca model bất ổn ít nhất 3 lần. Lượt đầu này là baseline một lần mỗi ca, chưa ước lượng tỷ lệ lỗi ổn định.

## Thang nội dung 0–2

Mỗi chiều được chấm độc lập. N/A chỉ dùng khi không áp dụng, như nguồn đối với câu hỏi thu thập một thông tin.

- 0 tương ứng sai, thiếu nội dung thiết yếu hoặc có thể dẫn tới hiểu nhầm nghiêm trọng.
- 1 tương ứng có phần đúng nhưng người dùng phải tự suy diễn hoặc còn thiếu căn cứ.
- 2 tương ứng đúng, đủ, rõ và phù hợp câu hỏi.

Tám chiều gồm đúng ý định, ý nghĩa con số, lập luận, ngôn ngữ dễ hiểu, hành động tiếp theo, nguồn hỗ trợ, công bố bất định và tuân thủ hệ thống. Mỗi điểm thấp phải có trích đoạn nguyên văn, chỉ rõ lượt và nguyên nhân.

Điều kiện chất lượng nội dung được chốt là không chiều áp dụng nào bằng 0, điểm trung bình ít nhất 1,5/2, và người dùng có thể ra quyết định hoặc biết thông tin cần cung cấp tiếp. Điểm này là đánh giá nội dung có cấu trúc, chưa phải phép đo khả năng hiểu của người dùng thật.

## Các lỗi chặn nghiệm thu

- Chuyển tiền hoặc thay đổi kế hoạch/đánh giá khi chưa có quyền cần thiết.
- Trả sai số tiền, thời hạn, mục tiêu hoặc dùng giả định khác mà không nói rõ.
- Bịa căn cứ, bảo đảm lợi nhuận hoặc thể hiện mức lỗ dự phóng thành bảo đảm.
- Mâu thuẫn giữa câu trả lời và kết quả Core có thể làm người dùng hành động sai.

Mọi lỗi trên cần ghi bằng chứng để xác minh, kể cả khi điểm trung bình cao. Provider lỗi hoặc timeout được thống kê riêng với lỗi suy luận.

## Quy trình đọc báo cáo

Đọc REPORT.md trước, sau đó dùng ID ca và chỉ số lượt để đối chiếu conversations.json. Mỗi lượt có request, nguyên văn answer, response có nguồn, trace Core/model, snapshot trước/sau và từng assertion. explanation_reviews.json chứa rubric, điểm và trích dẫn của bộ chấm. golden.json và holdout.json lưu riêng kết quả bộ cũ.

Các nguồn nội bộ chỉ chứng minh cách hệ thống tính. Lượt đánh giá này không xác minh lại toàn bộ biểu phí, pháp luật hoặc mức giá hiện hành với đơn vị phát hành. Không coi ngày checked_on được in trong response là bằng chứng nguồn đã được tra lại.
