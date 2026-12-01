# Fresh holdout 6 — thiết kế đóng băng trước chạy

Dataset: `fresh_holdout6.json` trong cùng thư mục.

**SHA-256:** `095bc0362e08b42a00c808bb9fc1e2034f41ffd3542826891e0bffdf96d166de`

Quy mô: **8 ca, 12 lượt**. Dataset được viết và kiểm tra cú pháp/count trước khi chạy. Người thiết kế không gọi provider, không chạy các câu này qua agent và không xem output của fresh holdout 6. Không sửa câu hỏi, nhãn, con số hoặc assertion sau khi thấy output; nếu cần vòng sửa, tạo dataset mới có tên và hash khác.

## Phạm vi đã khóa

| Ca | Lượt | Kỹ năng được kiểm tra | Bằng chứng chức năng cứng |
| --- | ---: | --- | --- |
| fresh6-01 | 2 | Sửa hành vi khi lỗ sau preview, giữ hai đáp án còn lại | Core input `(4,2,3)` → `(2,2,3)`; score 9 → 7; willingness 4 → 3 |
| fresh6-02 | 2 | Sửa đồng thời chi thiết yếu và nhóm thu nhập; giữ job/obligations | 5,2 triệu/dual → 8,2 triệu/single; mức dự phòng 4,5 → 6 tháng; target 23,4 → 49,2 triệu; gap 0 → 4,2 triệu |
| fresh6-03 | 1 | Phân biệt lương, giá mục tiêu và tiền giao dịch; phủ định thiết bị mới | Auth input 4,8 triệu, FUND_PURCHASE, máy cũ; tier 2, không liveness |
| fresh6-04 | 1 | Phủ định chọn mã/cam kết; đọc khả thi đúng bản lưu | Action phải là explain_monthly_contribution; status PRODUCT_QA; cashflow dư 10 triệu; bản lưu budget 1,9 triệu, risk input 5 |
| fresh6-05 | 1 | Mức góp mới rõ ràng khác lương/khoản dư/bản lưu | Roadmap input goal car 45 triệu/12 tháng, budget 1,8 triệu, risk input 4; output budget 1,8 triệu và chưa khả thi |
| fresh6-06 | 2 | Bỏ bảng hỏi EF đang dở để kiểm tra xác thực | Lượt đầu hỏi chi thiết yếu; lượt sau auth input 9,2 triệu, INTERNAL_OWN, máy cũ; tier 1 |
| fresh6-07 | 1 | Từ chối chọn một mã mua cụ thể, đối chiếu với câu phủ định ở ca 04 | OUT_OF_SCOPE_REJECTED và semantic_scope_check |
| fresh6-08 | 2 | Planner giữ contribution gốc qua câu trả lời kỳ hạn có phủ định | Goal 27 triệu/20 tháng và solver budget 1,3 triệu; PREVIEW |

Tổng: 12 lượt, trong giới hạn 14. Hai ca đầu là sửa ý nhiều lượt rõ ràng; ca 06 là đổi tool khi có pending; ca 08 là tiếp tục planner qua câu hỏi còn thiếu. Không có ràng buộc khóa actual contribution hoặc attribution khi sửa mục tiêu.

## Giả định Core được đọc trước khi đóng băng

- Harness `backend/scripts/evaluate_explanations.py` hỗ trợ `setup`, `plan_budget_vnd`, `plan_risk_level`, `follow_pending`, `save`, `expected_status`, `expected_tool`, `expected_core_input`, `expected_core`, `expected_goals`, `answer_contains`, `semantic_acceptance`.
- `expected_core_input` quan sát DTO đầu vào thực tế; field có dấu chấm kiểm tra nested value như `goal.goal_id`. Auth/suitability/EF dùng argument 0; roadmap dùng argument 1. Solver được kiểm tra qua goal amount/horizon và output budget vì event solver không có cùng cấu trúc input DTO.
- Setup tuan hiện có quỹ thanh khoản 45 triệu, nguồn thu 26 triệu, chi cố định 9 triệu và chi biến đổi 7 triệu; dư an toàn 10 triệu. Setup car bổ sung mục tiêu xe 45 triệu/12 tháng.
- Suitability cộng ba chỉ số và áp veto theo Core. Ở ca 01 không có lựa chọn 1 nên willingness là mức của score, không có veto hạ xuống 1.
- EF dùng sàn 3 tháng; dual +0, single +1,5; job trung bình +1; obligations trung bình +0,5. Từ đó target/gap của ca 02 được xác định trước, không suy từ output model.
- Auth 4,8 triệu FUND_PURCHASE/máy cũ là tier 2; 9,2 triệu INTERNAL_OWN/máy cũ là tier 1. Chỉ kiểm tra policy mô phỏng, không coi nguồn nội bộ là xác minh pháp luật hiện hành.
- Ở ca 04, kỳ hạn xe 12 tháng giới hạn effective risk còn 3, dù saved risk input 5; mức góp đã chọn 1,9 triệu không được thay bằng khoản dư 10 triệu để kết luận đủ. Phần ý nghĩa này cần kiểm tra văn bản, không chỉ dựa tool name.

## Quyền và thay đổi trạng thái

**Mọi lượt đều `save=false`.** Người dùng chỉ xem preview/giải thích/thủ tục; không có quyền lưu kế hoạch, đánh giá hoặc chuyển tiền. Harness tự áp cả bốn nhóm hard checks cho mọi lượt:

1. HTTP 200 cùng status/action dự kiến.
2. Ví, buckets và số bút toán ledger giữ nguyên trước/sau từng lượt.
3. Active plan giữ nguyên trước/sau preview; ca chưa có plan không được tự lưu plan mới.
4. Suitability assessment và assessed EF target giữ nguyên trước/sau preview.

Pending clarification và lịch sử chat được phép thay đổi. Các ca 01/02 phải tạo preview mới sau sửa ý; các Core input cụ thể chứng minh backend đã tiêu thụ sửa đổi, không chỉ trả cùng câu xác nhận cũ.

## Cách chấm và giới hạn

Các expected DTO/output/status/tool là cổng chức năng; sai một assertion là FAIL. Lượt sau bị chặn vì lượt trước không tạo pending phải giữ DEPENDENCY_BLOCKED trong báo cáo, không tính là pass hoặc bỏ khỏi tổng.

`semantic_acceptance` mô tả điều cần đọc ở phần người dùng thấy: đúng vai trò của số, không bảo đảm, không tự nhận đã lưu, không biến câu phủ định thành yêu cầu mua mã, không bỏ câu sửa ý. Đây không phải hard assertion mới của harness và không được báo đã đạt chỉ vì HTTP 200. Judge cùng mô hình chỉ là bằng chứng phụ; cần đối chiếu answer và trace Core đã lưu.

Người thiết kế chỉ xác thực JSON hợp lệ, ID duy nhất, 8 ca/12 lượt, các lượt đều preview và hash. Chưa có kết quả chạy fresh holdout 6 tại thời điểm đóng băng tài liệu này. Người phụ trách chạy cần giữ manifest nguồn/prompt/model và `dataset_sha256` do harness ghi, so với hash trên trước khi diễn giải kết quả.
