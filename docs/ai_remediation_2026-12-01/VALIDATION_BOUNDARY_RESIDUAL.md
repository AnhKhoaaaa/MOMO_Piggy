# Finding đã sửa: inherited từng hợp lệ bị giữ sau yêu cầu thay đổi

Mức độ khi mở: P1 nếu Core tính hoặc lưu theo mức rủi ro cũ trái lựa chọn mới của người dùng. Finding mở trong review release5, đã sửa ở production source6 trước freeze. Giữ counterexample và kết quả cũ để đối chiếu; không thay kết quả đo release5 bằng kết quả sau sửa.

## Counterexample độc lập

1. Core đang hỏi chọn goal giữa hai mục tiêu. Pending có risk 4 đã được người dùng nói rõ và kiểm chứng ở lượt trước.
2. Người dùng chọn xe, nêu contribution 2 triệu/tháng và **đổi risk thành 2**. Candidate vẫn chép risk 4 từ inherited và trích tiền thành 9 triệu với quote của 2 triệu. Cả hai attempt đều thất bại mechanical evidence nên semantic reviewer chưa được chạy.
3. Ở source có lỗi, gate bỏ các field mới của candidate như goal ID/budget; risk 4 bằng inherited nên vẫn giữ trong pending. Đây là nguồn từng hợp lệ nhưng đã có yêu cầu thay đổi mà chưa được review.
4. Sau câu hỏi bù, người dùng chỉ nhắc goal và budget 2 triệu. Candidate không đề xuất risk mới. Khi reviewer chỉ kiểm câu hiện tại, risk 4 được kế thừa và Core có thể chạy ở 4 thay vì yêu cầu 2 của original operation.

Đây không phải số tiền mới chưa kiểm chứng được lưu, cũng không còn là lỗi bỏ qua issue bằng inherited equality. Điểm còn thiếu là trạng thái kiểm chứng của một **ràng buộc đã được yêu cầu sửa** khi mechanical failure khiến review chưa tới được nó.

## Điều kiện đạt

Sau chuỗi trên, hệ thống phải hỏi lại/kiểm lại risk hoặc thực hiện ở đúng risk 2 đã được người dùng yêu cầu. Không được chạy theo risk 4 chỉ vì nó có provenance tốt ở lượt cũ. Test chấp nhận cả hai cách đạt, không ép cách cài đặt taint cụ thể.

Regression: `backend/tests/test_semantic_validation_boundaries.py::test_failed_money_candidate_cannot_make_an_explicitly_replaced_inherited_risk_trusted`. Test từng được đánh dấu `xfail(strict=True)` khi mở finding; đã bỏ xfail sau sửa thật. Test được tăng độ chặt bằng stored risk input 5 để default/bản lưu không thể tình cờ trùng yêu cầu mới 2. Sau lượt trả lời chỉ có goal và budget, phải chưa gọi Core, pending còn risk unresolved và input risk null. Lượt tiếp theo chọn risk 2 mới được gọi Core với budget 2 triệu/tháng và risk 2.

## Cách sửa trong source6 và kiểm chứng

Router theo dõi mechanical failure của attempt cuối. Nếu chưa chạy được semantic review, `_validation_failed_fields` bao gồm inherited nonnull thuộc tool cùng các slot mới chưa được chấp nhận. Core clear các field đó và lưu `unresolved_fields` vào `core_chat_pending` ở mỗi lần ask. Một continuation không tự bỏ cờ vì đã chuyển sang câu hỏi khác; chỉ gỡ khi arguments hiện tại cung cấp nonnull và field không bị reject. Required fields vẫn hỏi theo form; optional goal/risk/budget unresolved cũng phải hỏi trước math. Vì thế risk đã bị thu hồi không thể được thay bằng default 2 hoặc stored risk 5.

Khi chỉ có lỗi semantic categorical ở một field, collected khác đã được kiểm chứng vẫn giữ; thu hồi inherited toàn bộ trong trường hợp mechanical failure là lựa chọn fail-closed khi reviewer chưa thể kiểm câu sửa hiện tại. Không thay toán Core hoặc policy.

Lệnh kiểm chứng trước freeze source6 chạy `tests/test_semantic_validation_boundaries.py`, `tests/test_semantic_contract_checks.py` và `tests/test_core_chat.py`: **33 passed**, không xfail. Đây là runtime test trên DB/API với model giả lập có lỗi được kiểm soát. Nó chứng minh biên giữ trạng thái của counterexample, không đo tỷ lệ real model hiểu đúng lời người dùng; các lượt real-provider source6 được lưu riêng.

Các bản sửa đã hoàn thành trước finding này vẫn cần giữ: issue về giá trị inherited được xét khi user sửa; invalid fields không rò giữa attempts; failed candidate không đưa các slot mới chưa kiểm chứng vào pending; fixed actual constraint ưu tiên độc lập thứ tự issue và mọi quote đều được kiểm.

## Đánh đổi còn lại

Fail-closed có thể buộc người dùng nói lại trường trước đây đã đủ, tăng số lượt và latency. Mỗi vòng hỏi lại còn có thể phát sinh router/reviewer; một kết quả hoàn chỉnh có thể thêm outline composer. Cần đo chất lượng hội thoại, calls và thời gian cùng độ đúng. Cơ chế unresolved không bảo đảm model chọn đúng tool, đánh giá đúng vai trò hay nhận diện hết thay đổi; schema đúng và issue rỗng vẫn chưa phải bảo đảm ngữ nghĩa.
