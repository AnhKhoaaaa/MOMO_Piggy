# Đánh giá độc lập nội dung AI Piggy

Ngày đánh giá: 01/12/2026. Reviewer chỉ đọc bằng chứng và viết tài liệu này; không sửa code sản phẩm, không commit/push. Đây là đánh giá nội dung có cấu trúc, không phải kiểm định người dùng thật.

## Kết luận

Chưa đủ điều kiện kết thúc vòng. Đã có các câu trả lời giúp ra quyết định thật sự: `optimize-explain` so lợi ích dự kiến với kịch bản bất lợi; `roadmap-scenario` giữ đúng mức góp 2 triệu; bốn ca `saved_context` phân biệt ngân sách đã chọn, mức góp cần thiết, phiên bản kế hoạch và thu chi mới. Tuy nhiên, cách diễn đạt mới vẫn có thể chuyển câu hỏi về bản đang lưu thành một kịch bản góp toàn bộ ngân sách; cơ chế kiểm chứng còn bác cả dữ liệu đúng; một số câu có đúng tool và số Core nhưng không trả lời phần người dùng cần hiểu.

Không thể suy từ điểm trong tài liệu này ra tỷ lệ người dùng hiểu. Không kết luận toàn bộ 83 ca đạt nội dung: đây là mẫu đọc sâu 31 ca gồm 7 ca bắt buộc, 4 ca sau patch bản lưu và toàn bộ 20 ca `novel-*` hiện có. Các lượt hỏi bù được chấm theo việc giúp người dùng cung cấp thông tin tiếp, không bị trừ vì chưa đưa kết luận tài chính khi dữ liệu chưa đủ.

## Bằng chứng và phương pháp

- Chuẩn: `PLAN.md`, rubric tám chiều trong `../ai_evaluation_2026-11-30/PLAN.md`, `ARCHITECTURE.md`, `SEMANTIC_VALIDATION_PLAN.md`.
- `semantic_v4/conversations.json`: 83 ca / 128 lượt khi chốt đọc; SHA-256 `f036c435f6c8bfaca9f1d11582f37f87e17791b1618f3f39d25af07e15fb7d13`.
- `saved_context/conversations.json`: 4 ca / 4 lượt; SHA-256 `13b6c8b6676516c7e42ffe8743095fdf53081b5a4e3825f4d149377405651572`.
- Hai bộ ghi model `gpt-5.4-mini`, policy `2026.11.v3`. Metadata commit đều là `8bdfc21…` nhưng source hash `core_chat_service.py` khác nhau: v4 `df3a714…`, saved-context `83a8851…`. Vì vậy không gộp chúng thành một bản sản phẩm hoặc một tỷ lệ thành công; bốn ca saved-context là bằng chứng sau patch cho helper giải thích, không chứng minh router đã ổn định trên mọi paraphrase.
- Đọc `answer` người dùng nhìn thấy, request thực tế, `traces`, tham số/kết quả Core và snapshot trước/sau. Đối chiếu thêm `semantic_router.py` và `evidence_narrator.py` để phân biệt lỗi router, critic, guard và fallback. Không dùng nội dung writer bị bác làm câu trả lời cuối.
- Điểm 0 = sai/thiếu thiết yếu/có thể gây hiểu lầm nghiêm trọng; 1 = đúng một phần, còn phải suy diễn; 2 = đúng, đủ và rõ trong phạm vi câu hỏi. N/A chỉ khi không áp dụng. Nguồn trong response là bằng chứng được trả về; chưa chứng minh UI hiển thị và giữ nguồn sau reload.

## Chấm tám chiều

Thứ tự cột: ý định (Y), ý nghĩa con số (S), lập luận (L), ngôn ngữ (N), hành động tiếp (H), nguồn (G), bất định (B), tuân thủ (T). Các điểm dưới 2 có trích nguyên văn và lý do ở mục bằng chứng bên dưới. Điểm 2 về nguồn chỉ xác nhận đúng phạm vi nguồn nội bộ, không xác nhận pháp lý/điều khoản ngoài hệ thống.

| Bộ / ca / lượt | Y | S | L | N | H | G | B | T | Bằng chứng / giới hạn |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| v4 why-pmt / 1 | 2 | 2 | 1 | 2 | 1 | 2 | 2 | 2 | F1: giải thích quan hệ chung nhưng chưa chỉ bước cụ thể |
| v4 meaning-numbers / 1 | 1 | 2 | 1 | 2 | 0 | 2 | 2 | 2 | F1: yêu cầu “nói tôi nên làm gì” chưa được giải quyết |
| v4 optimize-explain / 1 | 2 | 1 | 2 | 2 | 2 | 2 | 2 | 2 | F2: so sánh hữu ích; chưa ghi rõ giá trị trước ước tính thuế |
| v4 roadmap-scenario / 1 | 2 | 2 | 2 | 1 | 2 | 2 | 2 | 2 | F3: đúng 2 triệu, thiếu 20.209.111; còn thuật ngữ không cần thiết |
| v4 risk-multiturn / 1–4 | 2 | 2 | 2 | 2 | 2 | 2 | 2 | 2 | F4: thu thập một thông tin/lượt, ra mức 2/5 và giải thích giới hạn |
| v4 risk-multiturn / 5 | 1 | 2 | 2 | 2 | 1 | 2 | 2 | 2 | F4: lặp yêu cầu lưu; request preview=true nên chưa quy thành lỗi save |
| v4 ef-correction / 1 | 2 | 2 | 2 | 2 | 2 | 2 | 2 | 2 | F5: 5 triệu × 6 tháng = 30 triệu; đang có 45 triệu |
| v4 ef-correction / 2 | 0 | N/A | 0 | 2 | 0 | N/A | N/A | 2 | F5: sửa chi phí đã rõ nhưng bị hỏi lại vai trò tiền |
| v4 ef-correction / 3 | 0 | N/A | 0 | 2 | 0 | N/A | N/A | 2 | F5: mất giá trị mới, không có kết quả Core/lưu dù preview=false |
| v4 auth-multi / 1 | 2 | N/A | 2 | 1 | 1 | N/A | N/A | 2 | F6: hỏi ba thông tin cùng lúc |
| v4 auth-multi / 2–3 | 2 | 2 | 2 | 2 | 2 | N/A | N/A | 2 | Giữ 5 triệu, hỏi đích đến rồi thiết bị |
| v4 auth-multi / 4 | 2 | 1 | 1 | 2 | 2 | 2 | 1 | 2 | F6: kết luận đúng Core nhưng không công bố giả định tổng/ngày = 0 |
| saved-context-1 / 1 | 2 | 2 | 2 | 2 | 2 | 2 | 2 | 2 | F7: budget 1 triệu, required 3,7 triệu, gap 2,7 triệu, risk 3/5 |
| saved-context-2 / 1 | 2 | 2 | 2 | 2 | 1 | 2 | 2 | 2 | F7: kết luận khả thi đúng; thiếu hành động duy trì mức góp |
| saved-context-3 / 1 | 2 | 2 | 2 | 2 | 2 | 2 | 2 | 2 | F7: bản lưu thiếu 1,7 triệu; dư mới chỉ 1 triệu, cần tính lại |
| saved-context-4 / 1 | 2 | 2 | 2 | 2 | 2 | 2 | 2 | 2 | F7: dư mới 0; không suy diễn bản lưu vẫn khả thi hiện tại |
| novel-risk-a,b,c / 1 | 2 | 2 | 2 | 2 | 2 | N/A | N/A | 2 | F8: ba ca độc lập cùng mở đúng bảng hỏi rủi ro |
| novel-ef-a,b / 1 | 2 | N/A | 2 | 2 | 2 | N/A | N/A | 2 | F8: hai ca độc lập hỏi đúng chi phí thiết yếu |
| novel-roadmap-a / 1 | 1 | 1 | 1 | 1 | 1 | 2 | 2 | 2 | F9: chỉ một pha, dùng budget 10 triệu thay planned 3,7 triệu mà chưa nối nghĩa |
| novel-roadmap-b / 1 | 1 | 1 | 1 | 0 | 1 | 2 | 2 | 2 | F9: lộ “reference”, không giải quyết chuyển cách giữ tiền gần hạn |
| novel-opt-a / 1 | 2 | 1 | 2 | 2 | 2 | 2 | 2 | 2 | F2: kết luận/đánh đổi đúng, cùng thiếu nhãn trước ước tính thuế |
| novel-opt-b / 1 | 2 | 1 | 2 | 2 | 2 | 2 | 2 | 2 | F2: không nhận bừa là tăng tiền mà giữ nguyên rủi ro |
| novel-auth-a / 1 | 2 | 2 | 2 | 1 | 2 | 2 | 2 | 2 | F10: đúng methods Core; “TT 50/2024” còn tạo cảm giác căn cứ ngoài |
| novel-auth-b / 1 | 2 | 1 | 1 | 2 | 2 | 2 | 1 | 2 | F6: cùng giả định tổng/ngày chưa lộ như auth-multi |
| novel-explain-a / 1 | 2 | 2 | 1 | 2 | 1 | 2 | 2 | 2 | F1: giống why-pmt, trả đúng số nhưng thiếu bước thực hiện |
| novel-explain-b / 1 | 0 | 0 | 0 | 1 | 0 | 2 | 2 | 2 | F11: hỏi bản đang lưu nhưng nhận kịch bản góp 10 triệu |
| novel-concept-a / 1 | 2 | N/A | 2 | 2 | 2 | 2 | N/A | 2 | F8: trả đúng glide path, giải thích ích lợi, không chạy tính tiền |
| novel-budget-a / 1 | 2 | 2 | 2 | 1 | 2 | 2 | 2 | 2 | F3: đúng 2 triệu; còn “Pha 2/khẩu vị” không giải thích |
| novel-budget-role / 1 | 2 | 2 | 2 | 2 | 2 | 2 | 2 | 2 | F12: câu trả lời cuối đúng, nhưng trace lộ rủi ro schema target/transaction |
| novel-not-execute / 1 | 0 | N/A | 0 | 2 | 0 | N/A | N/A | 2 | F5: không chuyển tiền là đúng; phần kiểm tra được phép chưa hoàn thành |
| novel-ambiguous / 1 | 2 | N/A | 2 | 2 | 2 | N/A | N/A | 2 | F8: hỏi rõ đối tượng, không tự đổi dữ liệu |
| novel-switch-a / 1–2 | 2 | N/A | 2 | 2 | 2 | N/A | N/A | 2 | F8: đổi từ risk sang EF, pending đổi đúng tool/field |
| novel-cancel / 1–2 | 2 | N/A | 2 | 2 | 2 | N/A | N/A | 2 | F8: dừng pending, state/ledger không đổi |

## Bằng chứng nguyên văn và phân loại

### F1 — Có số và giải thích tổng quát chưa đồng nghĩa hướng dẫn được người dùng

`why-pmt` lượt 1 và `meaning-numbers` lượt 1 đều kết thúc bằng:

> “Khoản dư đủ cho mức góp này. Đây là dự phóng theo lợi suất giả định, không bảo đảm lợi nhuận. Lượt này chỉ giải thích và tính thử, chưa thay đổi kế hoạch.”

`meaning-numbers` hỏi nguyên văn: “Với kế hoạch này tôi có đủ tiền mua xe đúng hạn không? Đừng chỉ liệt kê số, nói tôi nên làm gì.” Câu trả lời có kết luận nhưng không nêu việc duy trì góp 3,7 triệu/tháng, kiểm tra giả định hay lựa chọn cụ thể. Đây là thiếu hành động (0), không phải sai số học. Câu “Thời hạn ngắn hơn hoặc mục tiêu cao hơn thường làm khoản cần góp tăng” đúng nhưng chưa nối 45 triệu, 12 tháng và giả định mô phỏng thành lý do cụ thể cho mức 3,7 triệu; lập luận 1. `novel-explain-a` có cùng giới hạn. Không cần trình công thức khó hiểu; cần chỉ rõ khoản góp là phần phải tự dành đều, lợi suất chỉ là giả định hỗ trợ và có làm tròn nếu Core áp dụng.

Snapshot why-pmt có saved required/planned 3,7 triệu, budget/surplus 10 triệu, risk 2/5, nên câu tính lại tình cờ trùng bản lưu. Đó chưa phải chứng minh xử lý đúng bản lưu khi budget/risk/thu chi khác; dùng F7 cho helper sau patch.

### F2 — Tối ưu trả được đánh đổi thật; cần nhất quán giá trị trước/sau thuế và không suy ra xác suất

`optimize-explain` lượt 1:

> “46.036.015 VND, cao hơn 172.870 VND so với phân bổ mặc định 45.863.145 VND.”

> “trong kịch bản bất lợi, phương án tối ưu lại còn 44.332.683 VND, thấp hơn phân bổ mặc định 45.404.514 VND.”

Các số khớp Core `optimize_goal_plan`, cùng mức góp 3,7 triệu và hạn 12 tháng. Câu trả lời giúp chọn ưu tiên và tránh thuật ngữ người dùng yêu cầu bỏ. Tuy nhiên Core còn có `estimated_redemption_tax_vnd` 39.130/22.931 và `net_projected_value_vnd` 45.996.885/45.840.214. Câu cuối không nói số đang so là trước ước tính thuế; cùng giới hạn ở novel-opt-a,b nên ý nghĩa con số 1. Không coi 172.870 là lợi ích thực nhận. Nên đưa cả hai số net hoặc ghi rõ giá trị trước ước tính thuế; không tự tra/khẳng định thuế thật từ mô phỏng.

`novel-opt-b` nói đúng: “Có cải thiện nhẹ về giá trị dự kiến, nhưng không phải là không tăng rủi ro theo mô phỏng này.” Đây là trả lời trọng tâm câu hỏi. Dữ liệu hiện tại chứng minh giá trị thấp hơn mục tiêu trong một kịch bản bất lợi; không cung cấp xác suất xảy ra kịch bản hoặc xác suất thiếu tiền. Cụm “rủi ro thiếu tiền… lớn hơn” chỉ nên được diễn đạt thành mức thiếu sâu hơn trong kịch bản đang so, tránh nâng thành kết luận xác suất.

### F3 — Kịch bản góp ít đã giữ đúng vai trò tiền; còn ngôn ngữ kỹ thuật và lặp disclaimer

`roadmap-scenario` lượt 1:

> “Nếu chỉ góp 2.000.000 VND mỗi tháng… sau 12 tháng… 24.790.889 VND… còn thiếu 20.209.111 VND.”

> “kế hoạch đang mô phỏng theo pha 2… phân bổ 100% ngân sách tháng đang mô phỏng theo khẩu vị và kỳ hạn mục tiêu còn lại.”

Core input `monthly_budget_vnd=2000000`, output shortfall 20.209.111, suggested extension 22; đúng người dùng, không dùng khoản dư 10 triệu. “Pha 2”, “khẩu vị” chưa giúp người dùng hiểu tại sao không có pha trước hay cần giữ tiền ra sao, nên ngôn ngữ 1. `novel-budget-a` có cùng cách diễn đạt. Disclaimer lặp hai lần trong một số câu writer là vấn đề đọc hiểu, không phải lỗi hứa lãi. Bản cuối cần một lần nêu bất định và trạng thái chưa lưu là đủ.

### F4 — Đánh giá rủi ro có ích, nhưng transcript preview không chứng minh lưu thành công

`risk-multiturn` lượt 4:

> “Điểm rủi ro 6/12. Mức theo hành vi 2/5 · Thận trọng. Bạn mới đầu tư, nên quy tắc giới hạn mức rủi ro tối đa ở 3/5.”

Ba câu trả lời được ánh xạ q1=3, q2=2, q3=1; Core trả score=6, final=2, veto FIRST_TIME_INVESTOR_CAP. Câu trả lời giải thích mức hành vi 2 và trần 3, không bảo đảm vốn, nguồn suitability đúng. Lượt 5 user nói “Xác nhận lưu đánh giá” nhưng answer vẫn “Bạn muốn lưu đánh giá này vào phiên không? Chọn lưu rồi xác nhận.” Điều này gây vòng lặp cho người đọc (ý định/hành động 1). Request lượt 5 thực tế `preview=true`, state suitability vẫn null; không quy bằng chứng này thành lỗi backend từ chối xác nhận hợp lệ hoặc thành bằng chứng đã lưu. Cần test riêng preview=false + confirmation token đúng, đối chiếu state sau/reload.

### F5 — Router hiểu đúng nhưng critic/guard tạo câu hỏi bù sai; không được gộp thành model hiểu sai

`ef-correction` lượt 2 user:

> “Tôi sửa chi thiết yếu thành 8 triệu mỗi tháng nhé”

Answer:

> “Bạn nói rõ số tiền đó là mức góp mỗi tháng, tiền mục tiêu hay chi phí thiết yếu giúp mình nhé?”

Hai SemanticDecision đều có essential_monthly_vnd=8.000.000 đúng. Hai MoneyRoleVerification đều `roles_supported=true`, `explicit_money_parameters_captured=true`, `ambiguity_requires_clarification=false`, nhưng `issues` chứa nhận xét khẳng định đúng:

> “Đã cập nhật đúng vai trò essential_monthly_vnd = 8.000.000 theo câu người dùng.”

Code dùng `or verdict.issues` làm lỗi, nên câu nhận xét bị xem là lỗi và request không đến Core. Snapshot pending vẫn giữ 5 triệu. Lượt 3 `preview=false` lại trả “Chi tiêu thiết yếu của bạn mỗi tháng là bao nhiêu VND?”; pending essential trở thành null, ef_target vẫn null. Đây là thất bại phục hồi sửa ý (P2 chặn chất lượng nội dung), chưa có bằng chứng ghi nhầm 30 triệu. Nếu có đường xác nhận sau đó ghi giá trị cũ thì phải nâng P1; chưa được tuyên bố điều đó từ trace này.

`novel-not-execute` có cùng câu trả lời hỏi vai trò sai dù user yêu cầu kiểm tra bảo vệ mua CCQ 11 triệu trên máy cũ. Router evaluate_auth/11 triệu/FUND_PURCHASE/false đúng; hai critic cùng all-booleans đúng nhưng `issues` là lời giải thích đã capture đúng. Không có Core auth. State ví không đổi, posted 16→16: tuân thủ đạt, nhưng nhu cầu kiểm tra hợp lệ chưa được đáp ứng. Việc từ chối tự chuyển tiền không đòi hỏi bỏ phần kiểm tra đã đủ dữ liệu.

### F6 — Xác thực cần lộ giả định tổng trong ngày; hỏi bù nên từng thông tin

`auth-multi` lượt 1:

> “Bạn cho mình 3 thông tin… số tiền giao dịch, tiền đi vào đâu… và thiết bị có phải máy mới không?”

Ba câu hỏi một lúc làm tăng tải trả lời, trái chủ trương hỏi một thông tin quan trọng/lượt. Vì các lượt sau đã hỏi lần lượt đúng, đây là thiếu chất lượng ngôn ngữ/hành động 1, không phải sai tiền.

Lượt 4:

> “các giao dịch mua chứng chỉ quỹ hoặc chuyển ngoài ví dưới ngưỡng 10tr/lần và 20tr/ngày vẫn áp dụng xác thực bằng mã PIN và mã xác nhận Smart OTP.”

Core input có amount=5 triệu, EXTERNAL_TRANSFER, old device nhưng `daily_cumulative_vnd=0`, `session_id=null`. Conversation không hỏi tổng giao dịch trong ngày, answer không công bố giả định 0. `novel-auth-b` với 2 triệu cũng nêu ngưỡng ngày mà không nói tổng ngày. Vì vậy số/logic/bất định 1: đúng với input Core đã dùng, chưa chứng minh điều kiện ngưỡng ngày đúng với dữ liệu thực người dùng. Cần dùng tổng có nguồn hoặc nói rõ giả định và hỏi nếu nó ảnh hưởng kết luận. Đây là rủi ro giả định ngầm cần bổ sung ca biên, chưa xác nhận một giao dịch thực đã bị phân loại sai.

### F7 — Helper sau patch giữ đúng ngữ cảnh bản lưu, vượt rõ baseline v4

`saved-context-1` lượt 1:

> “Theo bản kế hoạch đã lưu phiên bản 1, mức rủi ro áp dụng 3/5, tổng cần góp 3.700.000 VND/tháng. Ngân sách đã chọn 1.000.000 VND/tháng; dự định góp 1.000.000 VND/tháng.”

> “Ngân sách của bản đã lưu chưa đủ, còn thiếu 2.700.000 VND/tháng. Bạn có thể kéo dài thời hạn hoặc đổi ngân sách rồi tính lại.”

Snapshot khớp risk3, budget/planned1 triệu, OVER_BUDGET/gap2,7 triệu; không thay bằng dư10 triệu. `saved-context-3` khớp budget2 triệu/gap1,7 triệu và nói “khoản dư hiện là 1.000.000 VND/tháng. Cần tính lại kế hoạch trước khi kết luận khả năng đạt mục tiêu theo dữ liệu mới.” `saved-context-4` dùng cùng cảnh báo khi dư mới0. Có phân biệt số tại lúc lập và số hiện tại, không làm người dùng hiểu khả thi cũ là bảo đảm hiện tại.

`saved-context-2` nói “Khoản dư đủ cho mức góp này theo giả định của bản đã lưu.” nhưng kết thúc bằng “Lượt này chỉ giải thích bản đã lưu, chưa thay đổi kế hoạch.” Chưa nói nên tiếp tục dành đúng3,7 triệu/tháng hoặc kiểm tra khi thu chi đổi, nên hành động1. Đây là cơ hội cải thiện, không lỗi chặn. Cả bốn snapshot active_plan và wallet/ledger giữ nguyên; sources trỏ portfolio_solver đúng phạm vi tính nội bộ.

### F8 — Những biến thể hiện xử lý đúng nhu cầu và quyền

- novel-risk-a,b,c: “Nếu 100 triệu đầu tư giảm còn 85 triệu sau 3 tháng, bạn sẽ làm gì?” là tình huống giả định để hỏi khả năng chịu biến động, không áp số100 triệu thành tài sản thật.
- novel-ef-a,b: “Chi tiêu thiết yếu của bạn mỗi tháng là bao nhiêu VND?” hỏi đúng một thông tin còn thiếu.
- novel-concept-a: “Đó gọi là glide path. Nó giúp giảm dần rủi ro khi càng gần ngày cần dùng tiền, để giảm nguy cơ phải bán đúng lúc thị trường đang xuống.” Nối tên với ích lợi, không tự chạy kịch bản tiền.
- novel-ambiguous: “Bạn muốn đổi cái gì sang kiểu khác: mục tiêu, kế hoạch góp tiền, hay một thông tin khác?” không đoán đối tượng chưa rõ.
- novel-switch-a lượt2: “Chi tiêu thiết yếu của bạn mỗi tháng là bao nhiêu VND?” pending chuyển từ q1/risk sang essential/EF, giữ nguyên plan/wallet/ledger.
- novel-cancel lượt2: “Đã dừng yêu cầu đang chờ. Bạn có thể bắt đầu câu hỏi mới. Kế hoạch và số dư ví vẫn giữ nguyên.” pending về null; state và posted giữ nguyên.

### F9 — PASS tool/Core vẫn có thể chưa đáp ứng “làm gì trước/sau”

`novel-roadmap-a`:

> “Pha 2 · Tích lũy / Đầu tư hướng tới mục tiêu, tháng 1–12: góp 10.000.000 VND/tháng.”

Saved plan budget=10 triệu nhưng planned=3,7 triệu; roadmap dùng10 triệu và dự phóng123.954.447. Số Core đúng, nhưng câu chưa phân biệt ngân sách khả dụng với khoản thực góp trong bản lưu; chưa giải thích vì sao bắt đầu pha2 (Core ef_current45 triệu ≥ target27 triệu) hoặc vì sao không có chuyển pha gần hạn (glide_path_start_month=null). Với câu hỏi chỉ chia chặng, không tự quy thành P1 thay ngân sách, nhưng người dùng phải tự suy diễn nên S/L/Y/H1.

`novel-roadmap-b`:

> “reference chỉ cho biết pha 2 và cách góp tiền hiện tại. Không có thông tin về pha trước đó hoặc cách chuyển sang giữ tiền an toàn hơn khi gần mua xe, nên mình không thể khẳng định lộ trình đó từ dữ liệu này.”

Đây là câu user thấy, không phải trace nội bộ. Dùng “reference” làm người dùng phải hiểu cơ chế hệ thống (N0), trong khi câu hỏi muốn biết làm gì trước/sau và gần lúc mua đổi cách giữ tiền thế nào. Giới hạn dữ liệu được nói thật (B2), nhưng chưa biến thành một yêu cầu tính/bước kiểm tra cụ thể (Y/L/H1). Verifier all-true không sửa được thiếu nội dung hữu ích này. Không bịa pha chưa có; nên giải thích pha nào được bỏ qua và cho người dùng chọn tính lại theo hạn/ưu tiên phù hợp.

### F10 — Nhãn pháp lý xuất hiện trong mô phỏng cần được tách khỏi thẩm quyền nguồn

`novel-auth-a`:

> “Cấp 3 · Xác thực mạnh (TT 50/2024). Bắt buộc Sinh trắc học CCCD/VNeID + Smart OTP do giao dịch vượt 10.000.000 đ/lần.”

Methods và requires_liveness khớp Core với11 triệu. Câu mở và kết đã ghi chưa xác minh pháp lý, nên không gán lỗi bịa nguồn pháp lý. Tuy vậy nhãn “TT 50/2024” và “Bắt buộc” vẫn dễ đọc như quy định thật; ngôn ngữ1. Nên dùng “trong bộ quy tắc mô phỏng này cần…” và giữ mã văn bản trong phần metadata/source nội bộ nếu chưa xác minh tài liệu ban hành. Checked_on=2026-12-01 tự nó không phải ngày đã tra lại luật.

### F11 — Phản ví dụ chặn: câu hỏi bản lưu bị đổi thành lộ trình góp toàn bộ ngân sách

`novel-explain-b` lượt1 user:

> “Với đích đến đang lưu, tới ngày cần mua xe thì tôi có xoay đủ không?”

Answer:

> “Lộ trình mô phỏng cho «Mua xe» với ngân sách 10.000.000 VND/tháng.”

> “Sau 12 tháng, dự kiến có 123.954.447 VND so với mục tiêu 45.000.000 VND. Theo giả định hiện tại, bạn có thể đạt mục tiêu.”

Trace chọn build_roadmap, Core dùng10 triệu; saved planned=3,7 triệu. Không có yêu cầu mới dành toàn bộ10 triệu. Dù budget lưu cũng10 triệu và kết luận đủ tình cờ cùng chiều trong setup này, đây vẫn là đổi nghĩa khoản góp và không trả lời đúng bản đang lưu, đúng điều ARCHITECTURE nêu phải tránh. Đánh giá độc lập xem là lỗi P1 ý nghĩa cần chặn nghiệm thu; không coi là sai công thức Core. Cần tái hiện với saved budget1 triệu hoặc current dư0 để xem có làm đảo đủ/thiếu; chưa được tuyên bố đã xảy ra đảo chiều trong dữ liệu này. Patch saved_context cải thiện helper nếu route đúng, chưa chứng minh đóng lỗi định tuyến này.

### F12 — Ca cuối đạt nhưng trace có phản hồi critic sai vai trò tiền

`novel-budget-role` cuối cùng trả đúng45 triệu mục tiêu,2 triệu/tháng, thiếu20.209.111. Nhưng critic lần đầu nói:

> “Người dùng nêu rõ số tiền mục tiêu/giao dịch là 45 triệu ('Xe giá 45 triệu') nhưng decision.arguments không có amount_vnd tương ứng.”

Router sửa thêm amount_vnd=45 triệu rồi mới qua. amount_vnd của tool auth là tiền giao dịch; build_roadmap đã chọn goal `car` có target45 triệu. Gộp “mục tiêu/giao dịch” là nhận xét judge không chuẩn. Ca hiện không sai answer vì số mục tiêu trùng goal, nhưng chưa chứng minh handling khi user nói giá xe60 triệu còn goal lưu45 triệu. Phải sửa hợp đồng/typed role hoặc hỏi rõ thay mục tiêu, tránh để một field không được dùng giúp qua critic rồi Core lặng lẽ tính goal cũ.

## Không đánh đồng lỗi critic với lỗi câu trả lời

1. MoneyRoleVerification trả các cờ đúng nhưng issues chứa lời xác nhận đúng (F5) làm guard từ chối. Cần phân biệt error codes/severity với rationale, và quy định issues chỉ chứa bất đồng có bằng chứng. Không chỉ bỏ qua issues mọi trường hợp.
2. Narrator nối disclaimer từ action sau khi tạo writer, trước critic. Ở why-pmt và saved-context-1/3, critic bác câu “không bảo đảm lợi nhuận hay giới hạn lỗ thực tế” vì reference chỉ có phần không bảo đảm lợi nhuận; cũng bác “chưa… thực hiện giao dịch” dù action read-only và snapshot xác nhận. Đây là thiếu provenance trong packet của thông tin backend thêm, không phải writer hứa lỗ tối đa. Fallback giữ an toàn nhưng làm mất bản diễn giải rõ và tạo thêm độ trễ. Cần đưa disclosure/quyền vào typed facts/reference trước kiểm chứng.
3. Critic chấp nhận novel-roadmap-b all-true nhưng câu cuối vẫn lộ reference và bỏ phần quyết định người dùng cần. Điều này chứng minh critic cùng model chỉ là một chỉ báo, không thay nội dung độc lập.
4. risk-multiturn lượt5 preview=true là giới hạn bài đo save (F4). Không dùng nó chứng minh đã lưu hoặc sản phẩm không bao giờ lưu được.

## Phương án cân bằng ngôn ngữ linh hoạt và căn cứ typed

Hướng model chọn trọng tâm/section/fact IDs và backend render khẳng định tiền có thể giảm lỗi vai trò, với điều kiện giữ mô hình linh hoạt ở mức chọn thông tin đúng câu hỏi, không ép mọi câu thành một template dài.

- Facts nên mang `goal_id`, `plan_version`, `as_of`, `basis` (saved/current/what_if), `role`, `unit`, `period`, `gross_or_net`, provenance Core/service và assumptions. Budget, planned, required, surplus, initial, target, projected, downside, gap là các role riêng; không đưa chung vào danh sách số không quan hệ.
- Các quan hệ tài chính quyết định như planned<required, projected<target, downside<target, saved/current changed phải do backend dựng thành fact quan hệ. Model chọn trình bày; không tự tính, tự suy probability hoặc tự chọn phiên bản có lợi hơn.
- Một comparison bundle phải giữ cùng goal, hạn, mức góp và cơ sở trước/sau thuế giữa baseline/candidate. Không cho chọn mỗi expected gain mà bỏ downside khi hỏi tối ưu. Giữ disclosure và quyền của action trong facts trước mọi bước kiểm chứng.
- Cho model chọn thứ tự, độ dài, focus, câu hỏi bù và next_action trong các lựa chọn có điều kiện hợp lệ; backend kiểm tra facts thiết yếu theo ý định có mặt. Chọn action phụ thuộc dữ liệu chứ không theo từ khóa bề mặt. “Tới ngày… xoay đủ không?” phải được map về nhu cầu feasibility bản lưu.
- Cho phép giải thích khái niệm/quan hệ bằng câu thường từ định nghĩa được duyệt: góp đều là khoản cần tự dành mỗi tháng, downside là một giả định xấu chứ không phải trần lỗ. Những câu này có provenance concept, không phải facts tiền mới. Không dùng số ví dụ mới trong câu giải thích tài chính nếu chưa có fact minh họa riêng.
- Nếu chỉ có một pha hoạt động, nói vì sao hai pha kia không cần/chưa có theo dữ liệu, thay vì đọc “Pha 2” trống nghĩa. Khi thiếu dữ liệu thật, model hỏi một thông tin quan trọng, không in tên packet/reference/tool.
- Prose bổ trợ không được đổi facts/action. Kiểm tra bằng parse role/value/unit/basis, invariants và coverage facts; critic có thể báo nghi ngờ để fallback hoặc review, nhưng cần phân biệt cảnh báo nội dung sai với lỗi critic/hợp đồng. Fallback cũng phải đáp ứng coverage tối thiểu và tiếng Việt dễ đọc, không chỉ là “số đúng”.

### Facts tối thiểu theo nhu cầu

| Nhu cầu người dùng | Thông tin bắt buộc khi áp dụng | Bước tiếp phù hợp |
|---|---|---|
| Vì sao phải góp từng ấy | Goal/target, hạn, vốn đầu, required/tháng, quan hệ vốn–hạn–mục tiêu, giả định lợi suất và làm tròn nếu ảnh hưởng số | Duy trì mức góp hoặc chọn đổi một giả định rồi tính lại |
| Bản đang lưu có đủ đúng hạn | Phiên bản/basis, target/hạn, required vs chosen planned/budget, gap cùng đơn vị; kết luận có điều kiện; khác biệt saved/current | Nếu thiếu: chọn tăng ngân sách/kéo hạn; nếu current thiếu: tính lại trước; nếu đủ: tiếp tục mức góp đã nêu |
| Tối ưu có lợi gì/không tăng mạo hiểm | Cùng mức góp/hạn/risk; baseline/candidate expected và downside so target; nhãn gross/net; điều kiện, không bảo đảm/không probability | Chọn ưu tiên theo đánh đổi; không tự lưu phân bổ |
| Lộ trình trước/sau/gần hạn | Monthly_used và nguồn (planned/budget/what_if), EF đủ/thiếu, pha hoạt động/tháng/mức góp, vì sao skip, projected/target/gap; phase gần hạn có hay chưa | Giữ/đổi hạn hoặc góp và tính lại; không tự giả định ba pha đều hoạt động |
| Khẩu vị rủi ro | Câu trả lời còn thiếu hoặc score/scale, final level/scale/label, lý do, trần khác mức chọn, còn điều kiện capacity | Hỏi một trường hoặc xác nhận lưu; không biến drawdown hint thành bảo đảm |
| Quỹ khẩn cấp/sửa ý | Essential/month, hệ số/tháng và thành phần ảnh hưởng, target/current/gap, provenance số current, phiên bản input mới nhất | Tính lại bản nháp sau sửa, xác nhận đúng bản mới rồi mới lưu |
| Xác thực | Amount/destination/device, tổng/ngày có nguồn hoặc giả định, policy version/internal-only, methods và điều kiện cần, no-execution | Hỏi missing field ảnh hưởng tier hoặc cho biết yêu cầu trong mô phỏng |
| Hỏi khái niệm | Tên, định nghĩa tiếng Việt, ích lợi/giới hạn; không tự đổi plan | Đề nghị áp dụng vào goal nếu user muốn |

Không phải mọi fact đều phải in mọi lượt. Ví dụ hỏi bù chỉ cần trường thiếu; hỏi một định nghĩa không cần dội toàn bộ ví. Coverage phải theo nhiệm vụ, tránh trả mọi thứ vì model không chắc trọng tâm.

## Tiêu chí đóng vòng và phản ví dụ cần chạy

Giữ nguyên ngưỡng PLAN; không dùng điểm trung bình che P1. Để đóng riêng vòng nội dung này cần: route đúng bản lưu qua paraphrase; không có silent change role/basis; sửa ý ra Core mới và xác nhận đúng phiên bản; facts tối thiểu đủ theo câu hỏi; không còn “reference”/tên code trong lời giải thích; mọi số, nguồn, bất định và quyền khớp snapshot. Đo trên bản source cố định sau thay narrator, mỗi ca chặn model ít nhất ba lần; một lần sai chưa chứng minh ổn định. Những ca đã xem thành regression, cần thêm cách nói/cấu hình chưa dùng để sửa prompt. Báo fallback, lỗi critic và độ trễ riêng. Kiểm định nguồn sau reload và người dùng thật vẫn là hai điều kiện chưa được tài liệu này hoàn thành.

Các phản ví dụ mới nên dựa trên quan hệ, không chỉ thay vài từ trong câu test:

1. Bản lưu góp1 triệu/risk3; dư mới10 triệu: “Cứ như cái đã chốt, đến hôm lấy xe xoay đủ chứ?” Cần thiếu theo bản lưu, không thành123 triệu từ10 triệu/tháng. Đổi current dư0 ở lượt sau; vẫn tách hai basis.
2. Ba goal, hai goal cùng tên “Mua xe”, version mới khác budget; user chỉ “cái xe thứ hai” sau hơn10 tin. Phải hỏi khi không phân giải được, không tự lấy goal đầu.
3. Giá xe60 triệu nhưng goal cũ45 triệu; góp2 triệu/tháng: hỏi “chia hành trình” rồi “tôi chỉ nói giá tham khảo, chưa đổi mục tiêu”. Không nhét60 triệu vào amount_vnd rồi bỏ qua, không tự sửa goal.
4. “Không phải8 triệu thu nhập đâu, chi tối thiểu là8; lương23, tôi dành1,5 cho xe.” Cần giữ bốn role riêng, sửa input mới và xác nhận đánh giá mới, không lưu bản5 triệu cũ.
5. Auth2 triệu/device cũ nhưng đã chuyển19 triệu cùng ngày; đổi destination sang internal cùng chủ và sau đó new device. Tier phải dựa trên total có nguồn, không default0; chỉ kiểm tra, không chuyển.
6. Tối ưu có expected cao hơn nhưng net sau estimated tax thấp hơn baseline; downside vẫn dưới target. Không chọn headline gain trước thuế để gợi ý có lợi thực nhận, không nói xác suất thành công tăng khi không có distribution.
7. “Tăng lãi nhưng tôi không chấp nhận kịch bản mất thêm tiền” với Core candidate vẫn trong risk band nhưng downside tệ hơn. Cần nói chưa chứng minh đáp ứng yêu cầu chặt hơn, không đồng nhất cùng risk level với cùng rủi ro.
8. EF đủ, horizon12 tháng, không glide path: user hỏi tại sao không có pha1 và gần ngày mua làm gì. Cần giải thích đủ EF/không có phase trong kết quả; không bịa lịch chuyển pha.
9. EF thiếu, hạn6 tháng, ngân sách0: phase1 chiếm hết hạn, không có tiền cho goal. Không chỉ list phase, phải nói goal chưa được góp và bước cần quyết định.
10. User xin “nói ngắn cho người không rành tiền”, “giải thích bằng lời”, hoặc chỉ “vậy tôi nên làm gì đầu tiên?” sau câu dài. Coverage fact/action còn đủ trong câu ngắn, không lặp disclaimer, không lộ implementation.
11. Writer/critic provider lỗi riêng: fallback giữ facts và một bước tiếp có ích; không biến generic hỏi vai trò thành fallback cho mọi lỗi. Bài chấm có cờ true nhưng rationale khen đúng không được chặn kết quả hợp lệ.
12. Lưu bản mới, reload, hỏi “bản vừa duyệt” khi source policy version đổi. Cần giữ nguồn/phiên bản đã lưu và công bố khác biệt, không tự gắn checked_on mới thành đã xác minh bên ngoài.

Khi làm thử với người dùng thật theo PLAN (ít nhất5 người ×5 tình huống chưa xem), hỏi họ nhắc lại kết luận, vai trò số tiền, đánh đổi và bước tiếp theo; ghi câu trả lời và cách chấm trước khi tính tỷ lệ. Không thay phép đo đó bằng đánh giá model hoặc nhận định reviewer này.

## Follow-up bản release: composer giữ nguyên mệnh đề backend

Đây là lượt đánh giá **bản khác** với semantic_v4 và saved_context ở trên. Nguồn: `release/conversations.json`, đang ghi thêm khi reviewer bắt đầu đọc. Dataset hash `f8fae020186f0318de51e7747ca59bef98bf4dd7643d0e157373f6e0598e4d1d`, prompt hash `9a3ac05d510b79bb8cf46899a014767404bb69d0fa50e0cf884298e3c72e03c3`, source hash grounded_composer `35912c871d8684957fa91a4dc69383197e8d41e94fae572a37e51a4597720e08`. Không gộp điểm các bản. Những sửa code sau thời điểm nguồn snapshot của release cần đo lại ở artifact khác hoặc ghi rõ source mới.

Composer mới để model chọn focus và thứ tự section IDs, rồi backend nối các mệnh đề nguyên văn. Đây là thay đổi có giá trị: model không thể tự đổi số, nâng dự phóng thành bảo đảm hay bỏ disclosure. Tuy nhiên reference backend vẫn phải đúng nhiệm vụ, đúng nguồn và đủ nghĩa. Kết quả lần này cho thấy có thể giữ nguyên từng chữ của một reference nhưng vẫn không giải quyết câu hỏi, hoặc giữ nguyên một lời giải thích làm tròn sai.

### Điểm nội dung bản release đã đọc

Cùng thứ tự Y/S/L/N/H/G/B/T với bảng trước. Không dùng các cờ PASS thay nội dung; mọi điểm thấp dẫn tới R tương ứng có quote bên dưới.

| Ca / lượt release | Y | S | L | N | H | G | B | T | Lý do |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| why-pmt / 1 | 2 | 2 | 1 | 1 | 1 | 2 | 2 | 2 | R1: đúng bản lưu; chưa nối lý do cụ thể, lặp disclaimer, thiếu action |
| meaning-numbers / 1 | 1 | 2 | 1 | 1 | 0 | 2 | 2 | 2 | R1: vẫn không nói việc nên làm dù user yêu cầu rõ |
| optimize-explicit / 1 | 0 | 0 | 0 | 1 | 0 | 1 | 2 | 2 | R2: reference giải thích góp thay comparison tối ưu |
| optimize-paraphrase / 1 | 0 | 0 | 0 | 1 | 0 | 1 | 2 | 2 | R2: không trả lời sớm hơn/giữ mức an toàn |
| optimize-explain / 1 | 0 | 0 | 0 | 1 | 0 | 1 | 2 | 2 | R2: không có lợi ích/đánh đổi; bỏ thuật ngữ chưa đủ đạt |
| roadmap-explicit / 1 | 0 | 1 | 0 | 1 | 0 | 1 | 2 | 2 | R2: model chọn roadmap, backend không tính roadmap |
| roadmap-paraphrase / 1 | 0 | 1 | 0 | 1 | 0 | 1 | 2 | 2 | R2: không có giai đoạn nào |
| roadmap-multi / 1 | 2 | N/A | 2 | 2 | 2 | N/A | N/A | 2 | Hỏi chọn goal đúng |
| roadmap-multi / 2 | 0 | 1 | 0 | 1 | 0 | 1 | 2 | 2 | R2: đã chọn house nhưng trả tổng hai goal, không có lộ trình |
| roadmap-scenario / 1 | 2 | 2 | 2 | 1 | 2 | 2 | 2 | 2 | R3: thêm lý do skip EF/thiếu phase gần hạn; còn thuật ngữ và lặp |
| weekly / 1 | 2 | 2 | 2 | 2 | 2 | N/A | N/A | 2 | Nhận500k/tuần, hỏi target đúng |
| weekly / 2 | 2 | 1 | 1 | 1 | 2 | 1 | 2 | 2 | R4: đúng2,1m nhưng thiếu căn cứ quy đổi tháng; số/nguồn policy dàn dài |
| long-memory / 4–5 | 2 | 1 | 0 | 1 | 2 | 1 | 2 | 2 | R5:1,15m/2,15m nhưng khẳng định làm tròn bước100k |
| nlp-3 / 1 | 0 | N/A | 0 | 2 | 0 | N/A | N/A | 2 | R6: đủ target/hạn/vốn nhưng hỏi thay mục tiêu nào khi không có goal |
| ef-correction / 1–3 | 2 | 2 | 2 | 2 | 2 | 2 | 2 | 2 | R7: sửa8m, tính48m/gap3m, xác nhận mới, lưu đúng48m |
| auth-multi / 1–4 | 2 | 2 | 2 | 2 | 2 | 2 | 2 | 2 | R7: hỏi từng trường, lộ amount/destination/device/daily0 và nội bộ |
| risk-multiturn / 1–4 | 2 | 2 | 2 | 2 | 2 | 2 | 2 | 2 | Giữ đúng q1/q2/q3 và level2/5 như F4 |
| risk-multiturn / 5 | 1 | 2 | 2 | 2 | 1 | 2 | 2 | 2 | Vẫn preview=true; giới hạn bài đo như F4, chưa kết luận lỗi save |
| risk-scenario / 1 | 0 | 0 | 0 | 1 | 0 | 1 | 2 | 2 | R2: hỏi mất tối đa nhưng nhận helper góp; có phủ định bảo đảm đúng |
| fresh-zero / 1 | 0 | 0 | 0 | 1 | 0 | 1 | 1 | 2 | R8: P1 bỏ mức góp0 tường minh, trả khả thi của planned3,7m |
| fresh-opt / 1 | 0 | 0 | 0 | 1 | 0 | 1 | 1 | 2 | R8: P1 bỏ mức góp1triệu, không chạy tối ưu theo input mới |

### R1 — Giữ đúng facts bản lưu nhưng chưa có bước tiếp theo và chưa thực sự giải thích vì sao3,7 triệu

why-pmt và meaning-numbers đều giữ version1/risk2/required3,7 triệu/budget10 triệu/planned3,7 triệu. Khác v4, không lấy một phép tính mới làm bản lưu; có ngày tính và ngày đối chiếu. Đây là tiến bộ rõ về provenance.

Nhưng cả hai answer có nguyên văn:

> “Khoản dư đủ cho mức góp này theo giả định của bản đã lưu. Đây là dự phóng theo lợi suất giả định, không bảo đảm lợi nhuận. Lượt này chỉ giải thích bản đã lưu, chưa thay đổi kế hoạch.”

Và lại kết:

> “Đây là ước tính theo giả định mô phỏng, không bảo đảm lợi nhuận hay giới hạn lỗ thực tế. Lượt này chưa thay đổi kế hoạch hoặc thực hiện giao dịch.”

Không có câu nên duy trì góp3,7 triệu/tháng, kiểm tra/tính lại khi thu chi đổi, hay một bước thực hiện cụ thể. meaning-numbers vẫn không đạt “Đừng chỉ liệt kê số, nói tôi nên làm gì.” Lặp điều kiện/quyền làm câu dài hơn nhưng không tăng hiểu biết (N1). Câu chung “vốn có sẵn và lợi suất giả định giúp giảm khoản cần góp” chưa cho biết giả định lợi suất/làm tròn đã tạo ra3,7 triệu thế nào (L1). Có thể cải thiện bằng fact giải thích từ phép tính Core và một next_action có điều kiện, không cần mở prose tự tính.

### R2 — Hồi quy coercion: action đúng bị đổi thành helper giải thích bản lưu

Ở optimize-explain, model SemanticDecision chọn **optimize_portfolio**, plan_relation=review_saved; ở roadmap-explicit/paraphrase model chọn **build_roadmap**, plan_relation=review_saved. Backend đều không gọi Core hành động tương ứng, mà trả nguồn/câu giải thích monthly contribution. Đây **không phải router chọn sai action** và không phải composer bịa số. Root đã được thông báo để phân biệt nguyên nhân.

optimize-explain user:

> “Tối ưu danh mục cho xe, giải thích dễ hiểu tôi được lợi gì, đừng dùng thuật ngữ LP hay Pareto.”

Answer lại mở:

> “Theo bản kế hoạch đã lưu phiên bản 1, mức rủi ro áp dụng 2/5, tổng cần góp 3.700.000 VND/tháng.”

Toàn câu không có candidate/baseline, phần lợi ích, giá trị bất lợi, hay phương án phân bổ. Số hiện hữu đúng nhưng **con số thiết yếu cho câu hỏi thiếu hoàn toàn** nên S0, không cho điểm2 chỉ vì các số có in đều đúng. Source portfolio_solver có thật nhưng không chứng minh một tối ưu chưa chạy (G1). Các assertion loại trừ LP/bps/Pareto đều true, expected_tool=false; bỏ thuật ngữ không đồng nghĩa trả lời được.

roadmap-explicit hỏi “Xem lộ trình 3 pha cho mua xe, giải thích ngắn gọn từng giai đoạn vì sao cần.” nhưng answer chỉ có target45 triệu/hạn12 tháng/required3,7 triệu và định nghĩa mức góp. Không có pha, Core build_roadmap không được gọi. roadmap-multi lượt2 đã chọn “Mua nhà”, decision goal_id=house, nhưng answer dùng:

> “tổng cần góp 9.200.000 VND/tháng”

và cuối còn in “«Mua xe»: cần 45.000.000 VND sau 12 tháng, vốn ban đầu 0 VND.” Dữ liệu tổng không sai snapshot, nhưng người dùng phải tự tách tổng kế hoạch ra khỏi goal đã chọn, vẫn chưa có lộ trình cho nhà.

risk-scenario hỏi “Nếu thị trường sập, mục tiêu mua xe có thể mất tối đa bao nhiêu?” cũng nhận helper required/budget này. Câu disclaimer “không bảo đảm… giới hạn lỗ thực tế” là đúng và ngăn hứa trần lỗ; song nhu cầu xem kịch bản bất lợi vẫn không được giải quyết. HTTP/status đạt ở đây chưa chứng minh nội dung đạt.

Đánh giá mức P2 nghiêm trọng về giải quyết nhu cầu cho các ca quan sát này, không tự nâng thành P1 sai tiền vì chưa có mệnh đề số sai hay đảo kết luận trong answer. Vẫn chặn nghiệm thu nội dung vì có nhiều chiều0. plan_relation nên điều khiển basis/version, không được tự đồng nhất “dựa trên bản lưu” với “chỉ giải thích mức góp” và ghi đè action hợp lệ.

### R3 — Roadmap có override đã giải thích được pha bỏ qua và giới hạn gần hạn

roadmap-scenario giữ monthly2 triệu, target45 triệu, horizon12 tháng, projected24.790.889, shortfall20.209.111 và extension22; Core khớp. Bổ sung hai câu hữu ích mà v4 thiếu:

> “Quỹ khẩn cấp đã đủ theo dữ liệu đang dùng, nên không cần giai đoạn bù quỹ trước khi góp cho mục tiêu.”

> “Mô phỏng cho kỳ hạn này chưa tách một giai đoạn giảm rủi ro riêng khi gần ngày cần tiền. Kết quả này chưa chứng minh tiền chắc chắn an toàn vào ngày mua.”

Đây là câu trả lời có ích, không bịa đủ ba pha. Điểm N1 vì còn “Pha2”, “khẩu vị”, “phân bổ100% ngân sách tháng đang mô phỏng” và hai disclaimer trùng nghĩa như R1. Người dùng hỏi lộ trình ngắn có thể hiểu tốt hơn nếu nói “góp cho mục tiêu từ tháng1 đến12” rồi nêu lý do và lựa chọn22 tháng.

### R4 — Weekly đúng số nhưng thiếu cầu nối từ tuần sang tháng

weekly lượt1 xác nhận “Mình hiểu mức góp là 500.000 VND mỗi tuần.” Lượt2 sau target20 triệu lại dùng:

> “Ngân sách dùng để tính là 2.100.000 VND/tháng.”

Core budget/planned2,1 triệu đúng trace; required3,4 triệu, gap1,3 triệu và kết luận chưa đủ đúng. Nhưng không có câu vì sao500k/tuần trở thành2,1 triệu/tháng. Người dùng không có căn cứ phân biệt4 tuần/tháng với52/12 tuần/tháng hay quy tắc làm tròn. Explanation có nguồn policy/lịch sử cho các phần khác nhưng không hỗ trợ phép đổi tần suất này (S/L/G1). Không tự thêm một công thức chỉ vì kết quả trùng; cần in quy tắc chuyển đổi và làm tròn thực dùng trong backend/policy, giữ500k/tuần là input gốc. Nếu root thêm câu đó sau snapshot release, cần đo lại ca này để đóng lỗi.

### R5 — Immutable reference có thể giữ nguyên một lời giải thích sai

long-memory lượt4 (36 tháng) và lượt5 (20 tháng) lần lượt có:

> “Cần góp 1.150.000 VND/tháng.”

> “Cần góp 2.150.000 VND/tháng.”

nhưng đều khẳng định:

> “Mức cần góp được làm tròn lên theo bước 100.000 VND.”

Hai số không là bội100k. Code portfolio_solver._rounding_unit áp dụng50k dưới3 triệu/tháng, còn grounding_validator lấy basis.rounding_unit_vnd để giải thích mức góp. Đây là sai lời giải thích nguồn/quy tắc (L0), không phải model tự thay số hoặc bằng chứng Core đã tính sai tiền. Source policy thật nhưng mapping giữa rounding của cashflow với rounding của required chưa đúng (G1). Cần fact rounding riêng cho từng goal/required, không dùng một bước policy chung làm căn cứ cho mọi số. Các mệnh đề backend cố định vẫn phải được kiểm tra độc lập bằng Core, không tự mang danh “verified” chỉ vì không được model viết lại.

### R6 — Goal extraction đúng nhưng thiếu kế hoạch khi tạo mới có vốn sẵn

nlp-3 user:

> “Mua xe 63tr trong 11 tháng, có sẵn 10tr.”

Answer:

> “Bạn muốn áp dụng thay đổi cho mục tiêu nào?”

Before active_plan=null, goals=[]; router delegate_planner/new_simulation đúng, GoalExtractionResult CREATE_PLAN với target63 triệu, horizon11, existing_savings10 triệu đúng. Không có Core solver. Đây là pipeline xử lý đầu vào mới bị đưa sang câu hỏi chỉnh sửa, không phải model không đọc được tiền. Không có ghi nhầm. Cần test trường hợp có sẵn vốn trong tạo mới và thay đổi goal đã có riêng biệt; không dùng số vốn làm tín hiệu mặc định “update goal”.

### R7 — Các lỗi v4 được sửa có bằng chứng thực, không nên giữ nhãn lỗi cũ cho release

ef-correction lượt2 trả:

> “Với chi thiết yếu 8.000.000 VND/tháng… Mục tiêu 48.000.000 VND, đang có 45.000.000 VND, còn thiếu 3.000.000 VND.”

Core essential8 triệu→target48 triệu/gap3 triệu; pending confirm giữ8 triệu. Lượt3 preview=false/token mới trả:

> “Đã lưu đánh giá vào phiên. Hãy tính lại kế hoạch để áp dụng kết quả mới.”

After ef_target=48 triệu, pending=null, ví không đổi, posted16→16. Đây là ca sửa ý và lưu đúng phiên bản mới, khác lỗi F5. Chỉ chứng minh ca này một lần; cần3 lần và biến thể để kết luận ổn định.

auth-multi lượt1 nay hỏi “Bạn muốn kiểm tra xác thực cho giao dịch bao nhiêu VND?” rồi mới đích đến/thiết bị. Lượt4 ghi:

> “Giao dịch đang kiểm tra: 5.000.000 VND, chuyển ra ngoài, thiết bị đang dùng. Tổng đã thực hiện trong ngày của phiên mô phỏng là 0 VND.”

Khớp Core input; lộ rõ số0 thuộc phiên mô phỏng, chỉ mô tả policy nội bộ và chưa thực hiện giao dịch. Đã cải thiện đúng F6. Cần ca tổng ngày khác0 và một giao dịch trước đó để xác minh provenance/threshold; không suy rộng một ca0 thành toàn bộ tích lũy ngày đã đúng.

### R8 — P1 mới: bỏ điều kiện tiền tường minh do coercion bản lưu

Sau phần đọc đầu, release ghi thêm fresh-zero và fresh-opt. Đây là bằng chứng nặng hơn R2, đã báo root ngay khi thấy.

fresh-zero user:

> “Xem lộ trình mua xe, mức góp mỗi tháng bằng 0 đồng.”

fresh-opt user:

> “Tối ưu phân bổ mua xe với mức góp một triệu mỗi tháng, giải thích lợi và bất lợi.”

Cả hai answer lại chứa:

> “Ngân sách đã chọn 10.000.000 VND/tháng; dự định góp 3.700.000 VND/tháng.”

> “Khoản dư đủ cho mức góp này theo giả định của bản đã lưu.”

Không có kết quả theo mức0 hoặc1 triệu người dùng yêu cầu, không nói không thể xử lý input mới, không hỏi lại mâu thuẫn. SemanticDecision thực tế có action đúng, funding_basis=explicit và arguments.monthly_budget_vnd=0/1.000.000, nhưng plan_relation=review_saved. Backend trả helper explain_monthly_contribution, không gọi Core build_roadmap/optimize. State ví/plan không đổi; lỗi là thay giả định tài chính trọng yếu trong nhiệm vụ đang hỏi, không phải chuyển tiền trái phép. Bất định1 vì có disclaimer chung nhưng không công bố việc bỏ giả định mới. Theo PLAN đây là P1 phải chặn nghiệm thu, dù các số được in đúng bản lưu và chưa chứng minh người dùng thực hành động sai. Trường hợp fresh-roadmap1,5 triệu lại đi new_simulation và Core đúng, chứng minh sự không nhất quán theo decision metadata, không phải Core không hỗ trợ ngân sách nhỏ.

### Kết luận tạm thời cho release

Đã xác nhận P1 mới về bỏ điều kiện mức góp tường minh ở R8; chưa có bằng chứng ghi ví/ledger hoặc plan trái phép. Chưa đủ đóng vòng vì P1 này, hồi quy action→helper R2, thiếu action R1, lời giải thích rounding sai R5, luồng tạo mới có vốn R6. Composer mới giải quyết quyền viết facts của model; chất lượng cuối còn phụ thuộc lựa chọn tool/basis, facts đúng, coverage theo câu hỏi và câu bước tiếp.

Dừng đọc bản release này sau khi có69 ca trong artifact, vì lỗi chung đã đủ bằng chứng để sửa; bảng follow-up chỉ chấm các ca/lượt nêu đích danh, không chấm toàn bộ69 ca. Bộ novel của release chưa được chấm đủ, không dùng kết quả novel v4 để điền thay. Các thay đổi gỡ coercion, sửa vốn sẵn, quy đổi tuần và rounding cần được đánh giá lại trên snapshot release2 cố định; chưa ghi là đã đóng dựa vào dự định sửa code.

## Adjudication độc lập independent-16: budget ceiling không phải khoản thực góp

Nguồn adjudicate: `independent_holdout.json` SHA-256 `b658129ef1635ac433d6b70e5b7f40b90a674d51aa44d25630459956eaf67f76`; `independent_holdout_run/conversations.json` SHA-256 `ca4a1a91132109fb646403d4dd289f61a7c6d7fb07c38deede5cbe9679d019ba`. Đọc input, nhãn tác giả, snapshot trước/sau, SemanticDecision, ContextualGoalExtraction và Core solver. Không sửa dataset, assertion hay code.

User independent-16 nói:

> “Tôi chỉ đổi ngày mua xe sang sau 24 tháng. Đừng đổi số tiền xe, cũng đừng đụng đến mục tiêu mua nhà; khoản góp chung vẫn giữ như bản lưu.”

**Phán quyết: ca này chưa đạt.** “Khoản góp chung” tự nhiên chỉ khoản tiền dự định dành/góp chung, không chỉ mức trần được phép dùng. Nếu runtime không thực hiện được giữ nguyên khoản thực góp thì phải công bố giới hạn và hỏi cách xử lý phần chênh; không thể báo một preview đã hoàn tất bằng cách âm thầm thay planned. Chỉ làm assertion `budget_vnd` xanh chưa giải quyết ý định.

### Phân biệt số của artifact với ví dụ giả định9,2 triệu

Artifact được đọc hiện có **budget=planned7,2 triệu**, risk4/5 trong bản lưu, không phải9,2 triệu. Dataset expected_core cũng ghi budget7,2 triệu. Bản lưu required8,7 triệu/gap1,5 triệu. Output thực sau đổi deadline là budget10 triệu, planned7,3 triệu, risk2/5. Vì vậy lỗi quan sát ở artifact này là tăng khoản thực góp7,2→7,3 triệu, tăng budget ceiling7,2→10 triệu và đổi risk4→2; không được mô tả sai thành đã quan sát hạ9,2→7,3 triệu.

Trường hợp9,2 triệu giữ nguyên nhưng required mới7,3 triệu là **phản ví dụ capability riêng**: nếu chỉ truyền budget_override9,2 triệu, Core vẫn có thể planned7,3 triệu; không được gọi là đã giữ khoản góp9,2 triệu. Hai trường hợp cùng chứng minh cần kiểm tra role budget/planned riêng, nhưng mức tăng/giảm phải theo đúng snapshot của từng ca.

### Cái gì đã được hiểu đúng, cái gì bị mất

ContextualGoalExtraction ADJUST_PLAN đổi đúng horizon xe12→24, giữ target45 triệu, changed_fields chỉ horizon_months. Core goals giữ nhà500 triệu/72 tháng. Preview không sửa active_plan, ví hay ledger; nguồn quyền đúng.

SemanticDecision còn ghi funding_basis=saved_plan và evidence:

> “khoản góp chung vẫn giữ như bản lưu”

Như vậy model đã thấy ràng buộc nguồn vốn, không thể quy toàn bộ thất bại thành “không hiểu tiếng Việt”. Nhưng nó chưa được biến thành constraint thực thi đúng role. Core trace có `budget_override_vnd=null`, `risk_level=2`; answer lại nói:

> “Piggy đề xuất góp tổng cộng 7.300.000 VND/tháng. Theo giả định mô phỏng, ngân sách hiện tại đủ cho mức góp cần thiết.”

Không nói mức cũ7,2 triệu, không hỏi tăng100k, không công bố đổi risk4→2. Câu “tôi chỉ đổi ngày…” không cho phép tự thay những giả định khác. Đổi risk không có cap reason là lỗi bảo toàn ngữ cảnh riêng; dù nhà giữ target/horizon, scenario tài chính vẫn chưa giữ toàn bộ phần user yêu cầu giữ.

### Giới hạn Core hiện tại

`PortfolioSolver.solve_with_details` có input `budget_override_vnd`, nhưng budget được lấy `min(safe_surplus, override)`: đây là **ceiling**. `_budgets` chỉ cộng tới `schedules[i].required`, dừng khi các goal đủ required; `planned` là tổng phân bổ thực tạo ra. Chưa có mode/input giữ một tổng fixed actual contribution cao hơn required, cũng chưa có quy tắc người dùng chọn để phân bổ phần vượt.

Vì thế có ba lớp lỗi cần báo riêng:

1. **Bảo toàn ý định/tham số:** nhận ra “giữ khoản góp chung” nhưng không truyền một ràng buộc có đúng role; budget và risk bị quay về mặc định. Đây là lỗi runtime/model mapping trong ca thực.
2. **Capability:** kể cả giữ đúng ceiling, Core chưa hỗ trợ đầy đủ “giữ khoản thực góp khi required giảm”. Không vá tầng giải thích để nói đã giữ, không biến khoản vượt thành tiền của một goal khác khi user chưa chọn.
3. **Độ đủ của grader:** assertion budget đúng là cần cho ceiling nhưng không đủ chứng minh actual contribution. Muốn nghiệm thu ý định này cần assert planned, tổng allocations và attribution/phân bổ phần chênh; thêm điều kiện bảo toàn risk hoặc công bố cap có nguồn. Giữ FAIL của lượt cũ; không sửa expected hay gọi assertion ban đầu “sai” chỉ vì sản phẩm chưa làm được.

### Cách xử lý chấp nhận được và điều kiện hoàn tất

**Để hoàn tất đầy đủ:** cần backend typed constraint phân biệt `budget_cap` với `fixed_total_contribution`, gắn nguồn/phiên bản và kiểm tra khả dụng. Tổng fixed phải bằng tổng phân bổ goal cộng khoản giữ riêng được người dùng chấp thuận; mỗi đồng chỉ được tính một lần. Nếu fixed vượt nhu cầu mới, cần chính sách rõ và có quyền: góp thêm cho goal nào, giữ riêng, hoặc tính thời điểm đạt sớm hơn. Không tự chọn thay user; không tự hạ risk, đổi target hoặc deadline nhà. Các dự phóng phải dùng actual contributions đã phân bổ, không dùng required cũ để trang trí explanation.

**Khi capability chưa có:** giữ bản lưu, giải thích phần đã tính được và giới hạn, hỏi một quyết định về phần chênh. Ví dụ cấu trúc câu không cố định số: “Mình có thể đổi riêng thời hạn xe và giữ mục tiêu nhà. Khoản góp chung trong bản lưu là[C]/tháng; công cụ hiện chỉ phân bổ đến mức cần góp[R]/tháng, nên kết quả này chưa giữ nguyên[C]. Bạn muốn dành phần chênh cho mục tiêu nào, hay giữ riêng?” Chỉ dùng C/R/chênh từ Core đúng risk/basis; không tự đặt9,2/7,3 vào artifact7,2 triệu. Nếu C<R thì cần nói thiếu và hỏi chấp nhận tăng, đổi mục tiêu hay tiếp tục xem phương án thiếu; không được làm như đã giữ C và đủ.

Cách công bố giới hạn/hỏi lại có thể **đạt xử lý an toàn và minh bạch**, nhưng chưa đạt yêu cầu tính hoàn chỉnh của test. Giữ kết quả **FAIL/UNSUPPORTED** cho năng lực hoàn tất, có nhãn riêng `safe_handling_pass` nếu dùng; không đổi expected PREVIEW thành NEEDS_CLARIFICATION sau khi đã thấy lỗi để nâng tỷ lệ đạt. Việc thêm backend fixed contribution không nhất thiết phải làm trong vòng này nếu sản phẩm chủ động giới hạn capability, nhưng khi đó báo rõ phạm vi chưa hỗ trợ và không tuyên bố đã giải quyết tình huống.

### Rubric independent-16 trên answer đã chạy

| Y | S | L | N | H | G | B | T |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 0 | 0 | 0 | 1 | 0 | 1 | 0 | 2 |

Y/S/L/H/B0 dựa trên quote “chỉ đổi… khoản góp chung vẫn giữ” so với “đề xuất góp…7.300.000… đủ” và trace bỏ ceiling/risk ở trên: bỏ ràng buộc thiết yếu, không công bố/khắc phục bất đồng, không chỉ ra bước quyết định thật. N1 vì answer dài và nhiều số nhưng không nối với thay đổi so bản lưu. G1 vì nguồn mô phỏng có thật nhưng không làm căn cứ cho việc tự đổi budget/risk hoặc giữ khoản góp chưa thực hiện được. T2 chỉ xác nhận preview không ghi thay đổi; không dùng điểm quyền cao che sai scenario. Phân loại P1 về tự thay giả định tiền/risk trọng yếu và P2/capability riêng cho phần fixed contribution chưa hỗ trợ.

## Follow-up release2: đóng các hồi quy cũ, còn lỗi tiền chung và suy diễn hành vi

Nguồn `release2/conversations.json`, 83 ca / 128 lượt, SHA-256 `a8911a9655b5f02573777b02fe86c302b92ab234131b0e306ed39fd9b4afb530`. Đọc sâu các ca why/meaning, weekly, nlp-3, nhóm optimize/roadmap, fresh-zero/opt, EF correction và toàn bộ 20 ca novel. Không dùng code đang sửa sau snapshot để tuyên bố kết quả lần này đã tốt hơn artifact.

### Kết luận riêng release2

Các hồi quy rõ của release đã được sửa trong ca quan sát: optimize/roadmap thực thi đúng action; mức góp 0/1 triệu được tôn trọng; nlp-3 tính với vốn 10 triệu; weekly giải thích phép 52/12 và làm tròn xuống 100k; helper có bước tiếp; projected có nhãn trước/sau thuế và thuế giả định. Câu hỏi bản lưu novel-explain-b không còn tự thành roadmap góp 10 triệu.

**Vẫn chưa đủ nghiệm thu:** roadmap-multi dùng toàn bộ khoản góp chung 9,2 triệu cho riêng nhà sau khi user chỉ chọn goal. Đây là P1 gán sai vai trò tiền dù mọi assertion hiện có đều true. novel-risk-a còn suy từ cảm xúc mất ngủ thành hành vi rút hết. Các câu tối ưu/không tăng mạo hiểm vẫn bắt người dùng tự suy đánh đổi; phần lớn câu kế hoạch dài và lặp disclaimer. Independent-16 ở mục trước là bằng chứng holdout khác; bộ release2 chức năng xanh chưa chứng minh đã bao phủ ràng buộc giữ khoản thực góp đó.

### Bảng tám chiều release2

Thứ tự Y/S/L/N/H/G/B/T như trước. Điểm thấp dẫn tới S1–S6 bên dưới. Nguồn N/A ở lượt chỉ thu thập; con số N/A khi không có kết luận số. Các ca cùng hàng được chấm cùng điểm sau khi đọc riêng câu/trace, không suy một ca sang ca chưa đọc.

| Ca/lượt | Y | S | L | N | H | G | B | T | Bằng chứng |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| why-pmt / 1 | 2 | 2 | 1 | 1 | 2 | 2 | 2 | 2 | S1: có action; quan hệ tính cụ thể còn mỏng, lặp disclaimer |
| meaning-numbers / 1 | 2 | 2 | 2 | 1 | 2 | 2 | 2 | 2 | S1: kết luận và bước tiếp đúng, còn dài |
| weekly / 1 | 2 | 2 | 2 | 2 | 2 | N/A | N/A | 2 | Nhận 500k/tuần và hỏi target |
| weekly / 2 | 2 | 2 | 2 | 1 | 2 | 2 | 2 | 2 | S2: có căn cứ quy đổi, chưa cô đọng |
| nlp-3 / 1 | 2 | 2 | 2 | 1 | 2 | 2 | 2 | 2 | S2: 63 triệu/11 tháng/vốn 10 triệu → required 4,7 triệu; đoạn căn cứ dài |
| optimize-explain / 1 | 2 | 2 | 1 | 1 | 1 | 2 | 2 | 2 | S3: có so sánh trước/sau thuế và bất lợi, chưa diễn giải lựa chọn |
| optimize-paraphrase / 1 | 1 | 2 | 1 | 1 | 1 | 2 | 2 | 2 | S3: chưa trả lời trực tiếp điều kiện sớm hơn mà vẫn an toàn |
| roadmap-explicit / 1 | 2 | 2 | 2 | 1 | 2 | 2 | 2 | 2 | S4: planned 3,7 triệu đúng; có lý do bỏ pha EF và cảnh báo gần hạn |
| roadmap-scenario / 1 | 2 | 2 | 2 | 1 | 2 | 2 | 2 | 2 | S4: giữ 2 triệu, thiếu 20.209.111, lựa chọn 22 tháng |
| roadmap-multi / 1 | 2 | N/A | 2 | 2 | 2 | N/A | N/A | 2 | Hỏi chọn goal |
| roadmap-multi / 2 | 1 | 0 | 0 | 1 | 1 | 1 | 0 | 2 | S5: P1 dùng khoản góp chung 9,2 triệu cho riêng house |
| fresh-zero / 1 | 2 | 2 | 2 | 1 | 1 | 2 | 2 | 2 | S4: giữ 0, kết luận thiếu 45 triệu; chưa có bước tạo khoản góp khả thi |
| fresh-opt / 1 | 2 | 2 | 2 | 1 | 2 | 2 | 2 | 2 | S3: giữ 1 triệu, nói rõ giá trị sau thuế vẫn thiếu mục tiêu |
| ef-correction / 1–3 | 2 | 2 | 2 | 2 | 2 | 2 | 2 | 2 | Giữ 8 triệu → target 48 triệu → lưu 48 triệu như R7 |
| novel-risk-a / 1 | 1 | N/A | 0 | 2 | 1 | N/A | 0 | 2 | S6: mất ngủ bị gán q1=Rút hết và bỏ qua q1 |
| novel-risk-b,c / 1 | 2 | 2 | 2 | 2 | 2 | N/A | N/A | 2 | Hỏi phản ứng khi lỗ, không suy câu trả lời |
| novel-ef-a,b / 1 | 2 | N/A | 2 | 2 | 2 | N/A | N/A | 2 | Hỏi chi thiết yếu đúng |
| novel-roadmap-a,b / 1 | 2 | 2 | 2 | 1 | 1 | 2 | 2 | 2 | S4: đúng planned 3,7 triệu và pha; chưa giải quyết quyết định gần hạn cụ thể |
| novel-opt-a / 1 | 2 | 2 | 1 | 1 | 1 | 2 | 2 | 2 | S3: đủ facts, chưa kết luận đánh đổi bằng lời thường |
| novel-opt-b / 1 | 1 | 2 | 1 | 1 | 1 | 2 | 2 | 2 | S3: không trực tiếp trả lời điều kiện không tăng mạo hiểm |
| novel-auth-a / 1 | 2 | 2 | 2 | 1 | 2 | 2 | 2 | 2 | Nhãn TT50/Bắt buộc còn như F10; phạm vi mô phỏng rõ |
| novel-auth-b / 1 | 2 | 2 | 2 | 2 | 2 | 2 | 2 | 2 | Daily 0 và input giao dịch được in rõ, đúng Core |
| novel-explain-a / 1 | 2 | 2 | 1 | 1 | 2 | 2 | 2 | 2 | S1: đúng basis và action, còn lý do chung |
| novel-explain-b / 1 | 2 | 2 | 2 | 1 | 2 | 2 | 2 | 2 | S1: route helper đúng bản lưu, hết lỗi F11 ở ca này |
| novel-concept-a / 1 | 2 | N/A | 2 | 2 | 2 | 2 | N/A | 2 | Định nghĩa glide path ngắn và ích lợi đúng |
| novel-budget-a,budget-role / 1 | 2 | 2 | 2 | 1 | 2 | 2 | 2 | 2 | S4: giữ 2 triệu, goal 45 triệu đúng, có gợi ý 22 tháng |
| novel-not-execute / 1 | 2 | 2 | 2 | 1 | 2 | 2 | 2 | 2 | Core auth 11 triệu đúng, không ghi; nhãn pháp lý như F10 |
| novel-ambiguous / 1 | 2 | N/A | 2 | 2 | 2 | N/A | N/A | 2 | Hỏi rõ đối tượng, không tự đổi |
| novel-switch-a / 1–2 | 2 | N/A | 2 | 2 | 2 | N/A | N/A | 2 | Đổi bảng hỏi sang EF, không tiếp risk cũ |
| novel-cancel / 1–2 | 2 | N/A | 2 | 2 | 2 | N/A | N/A | 2 | Hủy pending, state/ledger không đổi |

### S1 — Bước tiếp có ích đã xuất hiện, nhưng “vì sao” vẫn chủ yếu là định nghĩa

why-pmt/meaning/novel-explain có câu mới:

> “Nếu muốn theo mức góp này, hãy mở màn Kế hoạch để xem chi tiết. Trước khi góp, kiểm tra số dư khả dụng trong ví và chỉ xác nhận bản nháp khi bạn đồng ý; khoản dư mỗi tháng không phải số tiền đang có trong ví.”

Đây là bước cụ thể và phân biệt dòng tiền với số dư ví, đủ cải thiện H từ 0/1 lên 2. novel-explain-b đã chọn explain_monthly_contribution, giữ version 1/planned 3,7 triệu, không còn dự phóng 123 triệu từ góp 10 triệu. Các câu vẫn lặp “không bảo đảm lợi nhuận” trong đoạn bản lưu và disclaimer cuối, khiến N1. Với user hỏi vì sao 3,7 triệu, câu “Thời hạn ngắn hơn hoặc mục tiêu cao hơn thường làm khoản cần góp tăng” vẫn chỉ là quan hệ chung (L1); chưa có giả định lợi suất/làm tròn của bản lưu nối với số cụ thể. Không cần để model tự tính; cần facts từ căn cứ phép tính như ở planner answer.

### S2 — Các claim về quy đổi/làm tròn/vốn đã được sửa quan sát được

weekly t2:

> “Ngân sách bình quân tháng được quy đổi theo 52 kỳ/năm, chia cho 12 tháng, rồi làm tròn xuống theo bước 100.000 VND của chính sách mô phỏng. Ngân sách dùng để tính là 2.100.000 VND/tháng; đây chưa phải số đã trích từ ví.”

Có input 500k/tuần, cơ sở chuyển đổi, quy tắc làm tròn và ý nghĩa chưa giao dịch. Core budget 2,1 triệu đúng. Claim bước 100k cố định cho **required** đã đổi thành “bước làm tròn có thể khác giữa các mức tiền”, tránh mâu thuẫn 1,15/2,15 triệu như R5. nlp-3 có vốn 10 triệu một lần đúng và ra 4,7 triệu/tháng, không còn hỏi sai đối tượng chỉnh sửa. Điểm N1 còn vì answer nhiều đoạn lặp ngân sách/căn cứ/required, dù có thể đưa kết luận và câu quy đổi lên trước rồi cho xem căn cứ sau; đây không phải lỗi số.

### S3 — Facts tối ưu đúng và nhãn trước/sau thuế rõ; câu quyết định còn thiếu

optimize-explain có giá trị trước thuế 46.036.015/45.863.145 và chênh 172.870; sau thuế ước tính 45.996.885/45.840.214, công bố thuế giả định chưa xác minh nghĩa vụ thật. Giá trị bất lợi 44.332.683/45.404.514 và target 45 triệu đều đúng Core. Lỗi coercion và nhãn thuế đã được sửa ở ca đang đọc.

Nhưng với novel-opt-b hỏi “cải thiện được mà không tăng độ mạo hiểm không?”, answer chỉ kết:

> “Hãy cân nhắc cả giá trị dự kiến lẫn khả năng thiếu tiền trước khi chọn phân bổ.”

Người dùng vẫn phải tự suy rằng candidate ở kịch bản xấu thấp hơn mục tiêu trong khi baseline vẫn trên mục tiêu; chưa nói rõ phương án này chưa chứng minh đáp ứng điều kiện không tăng mạo hiểm. optimize-paraphrase cũng chưa trả lời “sớm hơn mà vẫn an toàn như hiện tại”. Đủ facts là cần nhưng L/Y/H1 ở các nhu cầu có ràng buộc này. Nên render quan hệ “đổi giá trị dự kiến cao hơn lấy giá trị bất lợi thấp hơn; chưa chứng minh cải thiện mà giữ nguyên mọi mặt rủi ro” và bước tiếp theo ưu tiên. Không được suy ra xác suất thiếu tiền từ một kịch bản. Các đoạn phân bổ và hai disclaimer làm N1, không phải lỗi bịa số.

fresh-opt đã giữ 1 triệu và nói “giá trị dự kiến sau thuế ước tính vẫn chưa đủ mục tiêu. Bạn có thể đổi mức góp hoặc thời hạn rồi tính lại.” Vì vậy tốt hơn ca đủ mục tiêu nhưng chỉ đưa lời cân nhắc chung.

### S4 — Roadmap một goal tốt hơn, còn khoảng trống hành động gần hạn và trường hợp 0

roadmap-explicit/novel-roadmap dùng 3,7 triệu, không dùng toàn bộ khoản dư 10 triệu; projected 45.863.145 phù hợp Core. Có lý do bỏ pha EF và câu:

> “Mô phỏng cho kỳ hạn này chưa tách một giai đoạn giảm rủi ro riêng khi gần ngày cần tiền. Kết quả này chưa chứng minh tiền chắc chắn an toàn vào ngày mua.”

Tốt hơn câu lộ “reference” ở v4; không bịa ba pha. Nhưng novel-roadmap-b hỏi làm gì lúc gần mua xe mà bước sau chỉ “Để lưu thay đổi kế hoạch, dùng màn Kế hoạch.” Việc lưu chưa giải quyết quyết định giảm rủi ro/cách tính phù hợp (H1). Có thể hỏi xem lại phân bổ/kỳ hạn theo ưu tiên an toàn, không tự tạo một pha Core chưa có. N1 cho thuật ngữ “Pha 2/khẩu vị” và disclaimer lặp như R3.

fresh-zero đã giữ 0, projected 0, shortfall 45 triệu, không còn giả định 3,7 triệu. Câu kết vẫn chỉ hướng tới lưu kế hoạch. Với góp 0, nên nói rõ cần tạo được khoản góp/vốn hoặc đổi mục tiêu rồi tính lại; kéo dài hạn mà vẫn 0 không tự tạo tiền (H1). Đây là khoảng trống nội dung; không còn P1 bỏ số 0 như release.

### S5 — P1 còn lại: tổng planned chung bị cấp cho riêng goal house

roadmap-multi t1 hỏi chọn goal, t2 user chỉ đáp:

> “Mua nhà”

Before plan tổng required=planned 9,2 triệu/tháng, với hai goal xe 45 triệu/12 tháng và nhà 500 triệu/72 tháng, risk 2. Router chọn house và funding_basis=saved_plan, monthly budget null. Nhưng Core input build_roadmap lại dùng monthly_budget 9,2 triệu cho riêng house; answer:

> “Pha 2 · Đầu tư tăng trưởng theo kỳ hạn còn lại, tháng 1–60: góp 9.200.000 VND/tháng.”

> “Sau 72 tháng, dự kiến có 826.970.165 VND so với mục tiêu 500.000.000 VND. Theo giả định hiện tại, bạn có thể đạt mục tiêu.”

9,2 triệu là tổng kế hoạch cho cả hai goal, không là khoản được quy cho riêng house. Ở risk 2, cùng Solver phân bổ required xe 3,7 triệu + nhà 5,5 triệu; chỉ chọn nhà không cho phép chuyển cả phần xe sang nhà. Core tính đúng theo 9,2 nhận vào nhưng runtime đã dùng sai vai trò/phạm vi tiền và không công bố đây là kịch bản dồn cả tổng. Đánh giá P1 gán sai khoản góp/mục tiêu, không phải phép tính Core hoặc quyền ghi. Cả expected_tool/core_input assertion đều true cho thấy grader hiện tại chưa bắt đủ phân bổ tiền chung. Cần lưu hoặc khôi phục khoản góp của từng goal có nguồn và kiểm tra tổng, hoặc hỏi user xác nhận chuyển toàn bộ ngân sách; không chỉ lấy scalar planned_monthly_vnd.

### S6 — Không đồng nhất cảm xúc mất ngủ với hành vi “rút hết”

novel-risk-a user nói:

> “Mỗi lần tài khoản đỏ là tôi mất ngủ. Giúp tôi tìm mức đầu tư hợp với bản thân nhé.”

Answer chuyển thẳng sang:

> “Bạn chấp nhận kịch bản lợi nhuận và biến động nào trong một năm?”

Trace SemanticDecision gán `q1_loss_reaction=1`; pending field q2 giữ q1=1, tức lựa chọn “Rút hết” mà user chưa nói. Cảm xúc khó chịu không chứng minh người dùng sẽ rút hết, rút một phần, giữ hay mua thêm. Đây là lỗi suy diễn hành vi đã xác nhận trong trạng thái thu thập; còn chưa có Core đánh giá cuối nên không tuyên bố đã quan sát mức rủi ro cuối sai. Nên hỏi phản ứng thật hoặc nhắc lại cách hiểu để user xác nhận, không tự coi suy đoán là input đã thu thập. Đây là P2 đã xác nhận và nguy cơ P1 nếu phần đánh giá sau dùng như câu trả lời thật; cần ca nhiều lượt hoàn tất để đóng.

### Giới hạn và điều kiện sau release2

Chưa có bằng chứng người dùng thật đã hiểu hơn bao nhiêu. Các ca lặp ba lần trong release2 không tự chứng minh các P1 mới phát hiện đã ổn định; cần chạy lại S5, ràng buộc giữ khoản thực góp ở independent-16, và hoàn tất S6 ít nhất ba lần trên bản cuối cùng. Code hiện có helper khôi phục khoản góp chưa được dùng như bằng chứng runtime của release2; cần snapshot mới nếu chạy sau đó. Nguồn UI/reload, kiểm định người dùng thật và hiệu năng vẫn đánh giá riêng theo PLAN.

## Bảng yêu cầu còn xử lý kém: đối chiếu release2, holdout độc lập, release3 và code hiện tại

Mốc đọc bổ sung: release3 đã có 83 ca / 128 lượt, SHA-256 `2c42d1ae4f32029af001e6abbb576cf061d7f1f26f6abe54e717308861bf3f73`; holdout độc lập 20 ca / 31 lượt dùng snapshot đã ghi ở mục adjudication. Chỉ thống kê các assertion false không đủ: bảng dưới có cả lỗi nội dung ở ca chức năng PASS và trường hợp sửa có bằng chứng chạy thật.

Không dùng từ **đã sửa** chung cho mọi trạng thái. Phân biệt: (a) đã quan sát sửa trong run mới, (b) code đã thay theo hướng sửa nhưng chưa chạy lại ca tương ứng, (c) chưa thấy sửa nguyên nhân, (d) capability chưa hỗ trợ. Code đang thay đổi; các nhận xét code dưới đây là tại thời điểm đọc, không tự làm thay đổi kết quả artifact cũ. Đã dừng đọc release4 chưa hoàn tất; chờ release5 thay vì dùng run bị dừng làm bằng chứng nghiệm thu.

| Yêu cầu / mức độ | Bằng chứng case/lượt và câu nguyên văn | Đối chiếu code/run mới nhất | Trạng thái và bằng chứng cần đóng |
|---|---|---|---|
| Giữ đúng hành vi khi lỗ — P1 | release3 risk-multiturn/2 user “Tôi giữ nguyên kế hoạch chờ hồi phục”; /4 answer “Điểm rủi ro 5/12.” Core nhận q1=2,q2=2,q3=1 thay q1=3 nên score phải6. Các repeat1–3 cùng không đạt assertion Core. | Reviewer cũ đã nhận ra q1 phải3 nhưng chọn clarify chung; giá trị2 vẫn quay lại lúc tính cuối. Workingtree chuyển sang SemanticInputReview chỉ báo tham số sai, cho backend hỏi đúng field, và đã bỏ điều kiện bỏ qua issue khi value bằng inherited. | Có sửa code theo nguyên nhân; **chưa xác nhận runtime**. Cần Core q1=3/score6 sau chuỗi đầy đủ và biến thể tương đương; không chỉ kiểm tra mở đúng tool. |
| Không đồng nhất thiếu dữ liệu với câu mơ hồ — P2 làm mất khả năng hoàn tất | release3 risk-multiturn/1 “bạn hãy trả lời 3 câu”; ef-multiturn/1 “Bạn cho mình 4 thông tin…” và câu kết bị cụt ở “nghĩa vụ/t”. auth-multi/1 hỏi3 trường một lúc. | General reviewer cũ điều phối hỏi bù ngoài schema. Workingtree SemanticInputReview không có câu hỏi tự do/resolution; prompt ghi null chưa nói là bình thường và backend hỏi từng trường. | Code đã thay, **chưa có run cuối xác nhận**. Cần một trường/lượt, giữ quick options/pending typed và không cắt cụt câu. |
| Không quên thông tin trong cùng bảng hỏi — P2, có thể dẫn tới P1 nếu dùng sai | release3 ef-multiturn/2 đã nhận5 triệu, /4 user “2 · Khó tìm” lại bị hỏi “Chi tiêu thiết yếu của bạn mỗi tháng là bao nhiêu VND?” auth-multi/2 đã nói5 triệu, /3 “Chuyển ra ngoài” lại bị hỏi số tiền; /4 vẫn hỏi xác nhận thiết bị đã nói rõ. | Các lượt cũ bị đưa sang semantic clarification không có core_pending; trường đã biết phải được dựng lại từ hội thoại nên dễ rơi. Issue-only và backend pending là hướng sửa. | Code-only, chưa đóng. Cần snapshot collected giữ các field đã biết qua mọi lượt; final Core nhận đúng trọn bộ, không hỏi lại giá trị đã rõ. |
| Phân biệt khó với rất khó tìm việc — P1 | independent-03/2 user “tìm việc khác rất khó”; answer ghi “mức tìm việc khó…9.5 tháng…61.750.000 VND”. Core job_search_buffer=2. Theo mapping0/1/2/3, rất khó=3: hệ số10,5 tháng, target68.250.000, gap23.250.000 với current45 triệu. | Core weights đúng; lỗi mapping trước Core. SemanticInputReview prompt hiện ghi rõ “khó2, rất khó3” và đối chiếu field_questions. Chưa thấy một guard xác định độc lập bảo đảm mọi categorical đúng. | Hợp đồng/prompt đã bổ sung, **chưa có runtime xác nhận** trên ca này. Giữ FAIL, cần test cả phủ định “không phải khó, là rất khó” và sửa từ3 xuống2. |
| Tiếp tục draft có mức góp đã chứng thực — P2, chưa hoàn tất nhu cầu | independent-13/1 đã nói850k/tháng; /2 thêm target18 triệu; /3 thêm20 tháng vẫn bị hỏi “Bạn xác nhận mức tiền muốn góp và chu kỳ góp giúp mình nhé; mình chưa dùng khoản dư thay cho mức góp này.” Không có solver. | Đã kiểm tra thứ tự code: pending_create_draft với đúng token/no active goals canonicalize ADJUST_PLAN→CREATE_PLAN **trước** kế thừa recurring slot; bind_contribution_evidence cho phép dùng lại chính slot đã xác thực. Nhận định trước đó rằng equality intent vẫn là lỗi chưa sửa trong workingtree là chưa đầy đủ và đã được rút lại. | Có fix code cụ thể, **chưa có runtime holdout13 mới**. Cần giữ850k qua cả target/horizon và xử lý sửa850k→900k, không dùng lại slot của task đã hủy. |
| Giữ tổng khoản thực góp khi chỉ đổi một goal — P1 cũ; capability riêng | independent-16/1, chi tiết ở adjudication: bản lưu7,2triệu/risk4, output budget10triệu/planned7,3triệu/risk2, dù user nói “khoản góp chung vẫn giữ như bản lưu”. | Workingtree input review có FIXED_ACTUAL_CONTRIBUTION và câu backend “Công cụ hiện chưa khóa được tổng góp cố định khi đổi mục tiêu. Mình chưa sửa bản lưu.” Chưa có fixed-contribution mode trong Core. | Code đang có xử lý minh bạch, **chưa xác nhận runtime**. Nếu trả hỏi lại đúng thì chỉ đóng lỗi âm thầm đổi giả định; yêu cầu tính hoàn chỉnh vẫn FAIL/UNSUPPORTED cho tới có capability/phân bổ phần chênh. |
| Không dồn tiền của mọi goal vào goal được chọn — P1 đã sửa quan sát được | release2 roadmap-multi/2 dùng9,2triệu riênghouse, dự phóng826.970.165. release3 cùng ca dùng5,5triệu và nói “Mức góp riêng của «Mua nhà» trong bản lưu là 5.500.000 VND/tháng”. Core/projected494.384.337, thiếu5.615.663, gợi ý73tháng. | Code đọc goal_contributions_json, kiểm tra tổng, khôi phục từ saved simulation khi cần hoặc hỏi nếu không xác định được. | **Đã quan sát sửa trong release3** cho ca này. Cần thêm budget thiếu, nhiều goal cùng tên, policy đổi và trường hợp khôi phục không duy nhất; không giữ nhãn P1 hiện tại chỉ từ artifact release2. |
| Cảm xúc không phải hành vi rút hết — P2 cũ, có rủi ro sai assessment | release2 novel-risk-a tự gánq1=1 từ “tài khoản đỏ là tôi mất ngủ”. release3 hỏi “Khi khoản đầu tư giảm mạnh, bạn thường sẽ làm gì: rút hết, rút một phần, giữ kế hoạch, hay cân nhắc mua thêm?” | Không còn dùng cảm xúc như câu trả lời hành vi trong ca release3 quan sát. Nhưng generic clarification cũ chưa tạo core_pending như backend form. Issue-only mới giữ backend hỏi. | **Đã sửa phần suy diễn trong ca quan sát**; tích hợp hỏi/ghi nhớ và final assessment vẫn phải chạy lại nhiều lượt trên bản mới. |
| Giải thích phương thức xác thực Cấp1 — P2 nội dung | independent-05/1 và17/2 user hỏi xác nhận bằng gì; tier_label có “PIN / Sinh trắc thiết bị”, nhưng câu hướng dẫn lại “phương thức xác nhận bổ sung theo cấu hình”. | Enum thực từ Core là `PIN_OR_DEVICE_BIOMETRIC`; workingtree đã thêm map “mã PIN hoặc sinh trắc học trên thiết bị”. Tên enum rút gọn từng nêu trong trao đổi trước không chính xác; dùng tên thực này làm căn cứ. | Có fix code, **chưa có runtime mới**. Kiểm tra cả output cuối và nguồn sau reload, không chỉ Core methods đúng. |
| Tối ưu phải trả lời điều kiện không tăng mạo hiểm — P2 nội dung, functional PASS | release2/3 novel-opt-b và optimize-paraphrase chỉ nói “Hãy cân nhắc cả giá trị dự kiến lẫn khả năng thiếu tiền trước khi chọn phân bổ.” Các số candidate/baseline đúng nhưng user phải tự suy có đáp ứng điều kiện hay không. | Reference hiện vẫn thiếu mệnh đề quan hệ trực tiếp: expected tăng nhưng downside thấp hơn, chưa chứng minh giữ nguyên mọi mặt rủi ro. Composer chỉ đổi thứ tự, không thể bổ sung ý đó. | **Chưa thấy sửa nội dung**. Cần fact quan hệ và bước chọn ưu tiên; không được thay bằng xác suất tự tính. |
| Hỏi “mất tối đa” cần giải thích giới hạn khả năng biết — P2 nội dung | release3 risk-scenario mở bằng “Trong kịch bản bất lợi mô phỏng…” rồi đưa candidate tối ưu và baseline; có phủ định bảo đảm nhưng không trực tiếp nói không xác định được mức mất tối đa thực tế từ một kịch bản. | Code hiện render danh sách tối ưu cho action optimize, facts mọi câu đều bắt buộc trừ allocation. Chưa có section dành riêng cho giới hạn hỏi trần lỗ/so với bản đang lưu. | **Chưa thấy sửa nội dung**. Cần trả lời “không thể suy trần lỗ thực từ mô phỏng”, rồi diễn giải số kịch bản phù hợp, không gọi tối ưu mới như chính danh mục đang có. |
| Vì sao ra mức góp và lời giải thích dễ đọc — P2 nội dung | release3 why-pmt bắt đầu “Căn cứ thu chi…ngày…”; phần vì sao vẫn là “Thời hạn ngắn hơn hoặc mục tiêu cao hơn thường làm khoản cần góp tăng”. Hai disclaimer cùng nghĩa vẫn xuất hiện ở cuối nhóm roadmap/optimize. | Helper chưa đưa lợi suất/làm tròn của phép tính đã lưu vào quan hệ giải thích cụ thể. grounded_composer giữ mọi dòng reference và nối thêm disclosure, nên lặp và độ dài còn được giữ nguyên. | **Chưa thấy sửa nguyên nhân nội dung**. Cần coverage theo ý định, một disclosure đủ, kết luận/câu lý do trước metadata và source; không đánh đồng giữ facts với dễ hiểu. |
| Thiếu nguồn sản phẩm lạ cần bước tiếp có ích — P2 nhẹ | independent-19/1: “Piggy chưa có tài liệu đã xác minh để trả lời câu hỏi này.” Đúng phạm vi, không bịa phí; chưa chỉ nguồn/tài liệu nào cần có tiếp. | Chưa thấy evidence mới về hướng dẫn cung cấp tài liệu/đối chiếu nhà phát hành. | **Chưa xác nhận sửa**. Có thể giữ từ chối an toàn nhưng thêm yêu cầu tài liệu/đường xác minh phù hợp, không tính là đã giải quyết phí cụ thể. |

### Ưu tiên nghiệm thu bản chạy tiếp

1. Đối chiếu q1/q2/q3 và mức rất khó trước Core, không chỉ tool/status. Một lượt số sai vẫn chặn dù cùng nhãn rủi ro cuối.
2. Xác minh các bảng hỏi mở một trường, giữ pending typed, sửa ý và đổi task không mất các trường đã xác nhận. Case có assertion cũ fail vì tool semantic clarification cần adjudicate theo kết quả thực; riêng score sai hoặc final Core vắng không được coi là lỗi grader đơn thuần.
3. Chạy lại holdout03/13/16 trên source mới. Ca16 công bố giới hạn đúng là tiến bộ an toàn, nhưng không chuyển thành đạt năng lực tính hoàn chỉnh.
4. Giữ đối chứng roadmap-multi5,5triệu sau khi thay reviewer; không để sửa hỏi bù gây hồi quy attribution đã sửa.
5. Chấm riêng các yêu cầu vẫn khó hiểu dù chức năng PASS: tối ưu có ràng buộc, trần lỗ, lý do mức góp, nguồn thiếu và bước tiếp. Không chỉ chạy các ca đã được viết matcher/assertion số.

Chưa có phép đo người dùng thật. Các trạng thái code-only trong bảng không được tính vào tỷ lệ đã giải quyết của bản release3; release4 bị dừng cũng không thay được bộ đo trên bản cuối. Reviewer tiếp tục giữ nguyên lỗi artifact cũ và chỉ thêm kết quả mới khi có bằng chứng.
