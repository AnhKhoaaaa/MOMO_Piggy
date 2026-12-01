# Bằng chứng cuối – source10, 01/12/2026

Báo cáo chính: [REPORT.md](REPORT.md). Kết quả trước semantic được giữ trong RULE_BASED_REPORT.md và RULE_BASED_EVIDENCE.md, không đại diện bản cuối. Các folder có tên `final`, `round7` là lịch sử, không phải kết luận nghiệm thu hiện tại.

## Xác định bản mã và phạm vi đo

- release10_source_manifest.json: SHA-256 mã ứng dụng, scripts, tests, frontend và dependency manifest.
- Mỗi conversations.json có source_sha256, prompt_sha256, dataset_sha256, provider/model, policy, ngày, transport. Tám cohort cuối khớp toàn bộ mã app với manifest.
- Đường đo: ASGI HTTP thật trong tiến trình + provider thật + SQLite tổng hợp cách ly. Không phải traffic trình duyệt production hay panel người dùng.
- SCORECARD.json ghi assertion, số vi phạm before/after, model và giới hạn; LATEST_FAILURES.json trỏ từng ca/lượt không đạt assertion. Không dùng các file này thay đánh giá ý nghĩa.

## Đọc transcript cuối

| Model | Bộ | Folder |
|---|---|---|
| mini | 83 ca/128 lượt | release10/ |
| mini | 20 ca/31 lượt | independent_recheck10/ |
| mini | 11 ca/18 lượt | categorical_recheck10/ |
| mini | 6 ca/9 lượt | fresh_holdout7_recheck10/ |
| full | 83 ca/128 lượt | full_model_candidate10/ |
| full | 20 ca/31 lượt | full_model_independent10/ |
| full | 11 ca/18 lượt | full_model_categorical10/ |
| full | 6 ca/9 lượt | full_model_fresh10/ |

Mỗi folder có conversations.json và functional_summary.json. Trong từng turn: input/request, answer/response người dùng thấy, tools/traces, input/output Core được quan sát, trạng thái before/after và assertion. Schema traces là object sau validation; semantic ID được chuyển sang Core int trước khi ghi. Không lấy trace sau adapter để khẳng định raw model đã trả chữ/số nào nếu không có raw response.

## Bằng chứng quan trọng cần xem trước

1. **P1 tiền tăng thêm:** legacy_golden_release10.json và full_model_golden10.json, number=11. Câu cắt bớt 1 triệu tiền mua sắm bị chọn build_roadmap/monthly_budget_vnd=1000000 và trả cần41tháng. Cả hai model lỗi, không phải chỉ testliteral stale.
2. **P1 thời hạn không có nguồn:** categorical_recheck9/conversations.json, fresh6-08-planner-keeps-budget-through-horizon, turn1. GoalExtractionResult horizon21 và solver thực sự chạy, dù user chưa chọn deadline. Goal NLP app hash source9/source10 giống nhau. HORIZON_PROVENANCE_REVIEW.md có repro scripted và control calendar/word duration; chưa có remediation nên giữ mở.
3. **P2 mất target:** categorical_recheck10, fresh6-08, turn2. Kỳ hạn20đúng và recurring1,3triệu giữ, nhưng target27triệu bị mất và bị hỏi lại.
4. **P2 normalizedquote:** fresh_holdout7_recheck10, fresh7-05, turn1. NLP đúng24triệu/năm nhưng quote bị đổi sang24000000VND, backend không nhận nguồn nguyên văn và hỏi lại. Golden mini#2 là cùng lớp lỗi với500cành/tuần.
5. **Critic sai:** typed_contract10_mini, typed-risk-4, turn2. Candidate q1=2 đã đúng nhưng reviewer nói đang4; backend hỏi lại, chưa tính sai. Full focused16/16 không chứng minh loại hẳn class này.
6. **Giới hạn chức năng:** independent16 trong hai cohort source10. Mini tính lại budget7,2triệu, planned6,75triệu và nêu rõ thay đổi; full trả NEEDS_CLARIFICATION về việc chưa khóa được actual. Không coi trường hợp nào là đã thực hiện yêu cầu giữ actual.
7. **Đã sửa đúng quan sát:** independent03/job3→68,25triệu; risk-reversal4/2/3→9 rồi2/2/3→7; roadmap-multi goalhouse dùng5,5triệu, không9,2triệu; EFcorrection8triệu→48triệu và xác nhận đúng quyền.

## Đánh giá độc lập

RELEASE10_CONTENT_REVIEW.md chấm tám chiều, trích nguyên văn và phân biệt functional/content/completion/nguồn. Báo cáo model phụ trợ trước đây có REVIEW_INVALID; không coi chúng là điểm người dùng hay thay review độc lập. Các báo cáo RELEASE5/6/7/9 là lịch sử, giữ nguyên lỗi và quyết định không nghiệm thu.

## Bộ gốc và lời hứa về nguồn

legacy_golden_release10.json (mini9/15), full_model_golden10.json (full11/15); legacy_holdout_release10.json (mini20/20), full_model_holdout10.json (full19/20). Không sửa expectation để xanh. LEGACY_RELEASE9_CONTENT_ADJUDICATION.md phân biệt assertion policy/literal cũ, lỗi ý nghĩa thật và yêu cầu nguồn ngoài chưa đạt. Cần đọc output source10 trước khi kết luận lỗi9 còn/tái hiện; source10#11 có bằng chứng trực tiếp cả hai model.

## Kiểm chứng con người

USER_TEST.md: chưa thực hiện. Không có dữ liệu5người/25ca, không có tỷ lệ người dùng hiểu. Chưa có bài đo tải UI production hay kiểm định toàn bộ nguồn phí/pháp lý hiện hành trong vòng này.
