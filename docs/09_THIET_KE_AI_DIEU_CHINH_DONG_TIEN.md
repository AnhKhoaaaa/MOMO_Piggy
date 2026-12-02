# Piggy giúp người dùng chọn nguồn tiền khi kế hoạch thay đổi

**Thiết kế đề xuất ngày 02/12/2026**, đối chiếu nhánh `feat/langgraph-preview-context` tại `ee193e2`. Bản đầu phục vụ một quyết định trong ví mô phỏng: chi trước hạn bằng nguồn nào, còn giữ được nghĩa vụ nào và phải bù bao nhiêu sau đó. Đầu vào có thể là hội thoại hoặc biểu mẫu. Người chưa có kế hoạch đầu tư đã lưu vẫn dùng được.

## 1. Tình huống làm chuẩn nghiệm thu

“Mai mình cần 3 triệu sửa laptop. Đừng ảnh hưởng tiền học.” Các số dưới đây là dữ liệu kiểm thử. Ngày 02/12, ví có 4 triệu, quỹ dự phòng dùng được ngay có 2 triệu. Học phí 2 triệu đến hạn 05/12 từ ví, lương về 10/12. Học phí đã có trong lịch và là chính khoản người dùng muốn giữ. Không có nghĩa vụ khác trong khoảng đang xét. Người dùng chưa thanh toán tiền sửa.

| Thời điểm | Điều người dùng thấy hoặc làm | Điều hệ thống phải làm đúng |
|---|---|---|
| 02/12, yêu cầu đầu | Piggy hiện “Cần 3 triệu trước 03/12. Ví dùng được 2 triệu sau khi giữ học phí. Còn thiếu 1 triệu. Bạn có muốn xem phương án dùng quỹ dự phòng cho lần này?” | Gắn “mai” vào ngày địa phương của kỳ đang xem. Liên kết lời dặn với hóa đơn có sẵn. Phiếu xem thử chưa tạo giao dịch. |
| Thử hai lựa chọn | **Giữ quỹ** còn thiếu 1 triệu. **Dùng quỹ lần này** lấy 2 triệu từ phần ví tự do và 1 triệu từ quỹ. Sau chi, ví còn 2 triệu dành cho học phí, quỹ còn 1 triệu. | “Giữ học phí” mang nghĩa đủ tiền vào ngày đóng. Hạn và số tiền hiển thị để sửa. Nếu hai khoản học khác nhau cùng có thể khớp, hỏi chọn. Nếu không đủ, trả số thiếu cùng hạn. |
| Đổi ý | “Giữ cả quỹ nhé.” Thẻ quay về kết quả thiếu 1 triệu. “Chỉ lần này dùng quỹ cũng được.” Thẻ mới hiện lại hai nguồn. | Áp dụng thay đổi lên đúng nhiệm vụ, tăng phiên bản, vô hiệu hóa thẻ cũ. Câu sửa chỉ thay ràng buộc xem thử. Quyền rút vẫn cần phiếu xác nhận. |
| 03/12, thanh toán thử | Mở lại thẻ, kiểm tra số và xác nhận “Chi 3 triệu trong ví mô phỏng”. Biên nhận chỉ rõ 1 triệu lấy từ quỹ. | Kiểm tra lại ngày, số dư và hóa đơn. Nếu khác bản đã xem thì tính lại. Chỉ thực thi ngay trên số dư hiện có. Một khoản dự kiến ngày mai không phải lệnh hẹn chi tự động. |
| Kỳ lương sau | Mục tiêu bù là 1 triệu. Nếu ngân sách còn tự do sau các cam kết là 500 nghìn mỗi kỳ, đề xuất 500 nghìn × 2 kỳ. Nếu kỳ đầu chỉ còn 200 nghìn, tính lại phần 800 nghìn còn lại sau khi thực góp 200 nghìn. | Khoản đã rút lấy từ biên nhận. Số dự kiến góp và số đã góp hiển thị riêng. Người dùng có thể hoãn, giảm hoặc thôi theo dõi việc bù. |

Trong nghiên cứu có cả người chịu áp lực khi vay và người thấy mượn gia đình thuận tiện. Piggy xếp phương án theo ưu tiên người dùng xác nhận. Tiền người thân có thể cho mượn chỉ đi vào kịch bản khi người dùng tự nêu, kèm ngày nhận và nghĩa vụ trả nếu biết. Bản đầu chỉ có thể thực thi với nguồn sandbox đã đối soát.

## 2. Kiến trúc và ranh giới tái sử dụng

Luồng đọc đi qua **giao diện → bộ hiểu yêu cầu → trạng thái quyết định → bộ tính dòng tiền → thẻ phương án**. Luồng ghi đi qua **thẻ được chọn → bản nháp bất biến → xác nhận của người dùng → giao dịch SQL → biên nhận → đề xuất bù**. Cả hai dùng cùng định danh sự việc. Một agent điều phối ở luồng đọc là đủ cho bản đầu.

| Thành phần | Tái sử dụng trong repo | Phần cần xây |
|---|---|---|
| Hiểu tiếng Việt và tiếp tục hội thoại | [Bộ định tuyến](../backend/app/services/semantic_router.py), [chuẩn hóa tiếng Việt](../backend/app/services/vi_financial_itn.py), [kiểm chứng bằng chứng đầu vào](../backend/app/services/goal_input_evidence.py), [LangGraph quản lý tác vụ](../backend/app/services/preview_task_graph.py) | Intent xử lý thay đổi dòng tiền và schema chỉnh từng trường. Gắn ID quyết định vào bộ chọn tác vụ. Giữ dữ liệu chi gấp trong đối tượng riêng vì kiểu `PreviewTask` hiện thiên về mục tiêu và lưu kế hoạch. Đổi chủ đề rồi quay lại phải mở đúng bản chi đang xem. |
| Dữ liệu cá nhân và đối chiếu | [Phân tích dòng tiền](../backend/app/services/cashflow_service.py), [đối chiếu khoản một lần](../backend/app/services/one_off_expense.py), [số dư, lịch sử và ngày Việt Nam](../backend/app/services/sandbox_adapter.py), [snapshot cam kết](../backend/app/services/commitment_planning.py) | Dựng snapshot chỉ đọc gồm nguồn tiền, nghĩa vụ cùng ID, mục đích giữ tiền, quyền dùng, ngày có thể dùng, độ phủ và phiên bản. Snapshot tính cả sự việc đã ghi nhận. Lọc dữ liệu theo quyền trước khi gửi model. |
| Tính tiền theo ngày và xếp phương án | [Lịch hóa đơn và lương](../backend/app/services/cashflow_schedule.py), [Core chia một ngân sách](../backend/app/services/portfolio_solver.py) | Tách phép duyệt các mốc thu/chi dùng chung. Viết bộ tính khả năng **chi** tại ngày yêu cầu và lịch bù ngắn hạn. Hàm `withdrawal_capacity` hiện lấy min với ngân sách **góp** trong kỳ. Giữ nguyên kết quả cho caller cũ. |
| Chọn, sửa và giải thích | [Chat lập kế hoạch](../frontend/src/screens/planner/PlanningWorkspace.tsx), [dashboard ghi nhận phát sinh](../frontend/src/screens/planner/ExecutionDashboard.tsx), [transport](../frontend/src/core/api/planner.ts), [kiểm tra số trong lời giải thích](../backend/app/services/grounding_validator.py) | Một thẻ “Xem nguồn tiền trước khi chi” dùng chung ở dashboard và chat. Hiện hạn, số thiếu, nguồn, số còn sau chi, khoản được giữ và giả định cần sửa. Text về số lấy từ trường kết quả có nhãn. Cho chọn “Đã trả rồi” để đối chiếu thay vì mở phiếu chi mới. |
| Ghi sổ và phục hồi | [Khóa session và chuyển sổ kép](../backend/app/services/ledger_service.py), [ghi nhận chi và xử lý kỳ sandbox](../backend/app/services/sandbox_service.py), [mẫu phiếu xác nhận](../backend/app/services/execution_service.py) | Lệnh chi từ nhiều nguồn cho cùng sự việc, kiểm tra lại nguồn gốc tiền, biên nhận nhóm và theo dõi bù. Tách helper ghi nhận **một** khoản chi cuối từ luồng sandbox hiện có, dùng chung cho nhập tay/lịch sử/kỳ đã góp. `apply-shock-v2` tạo phiên bản kế hoạch theo những điều kiện riêng, không gọi ngầm khi chỉ xem thử. |

**Phân công giữa AI và Core.** AI chuyển lời kể thành thay đổi có kiểu, gắn trích dẫn với đúng trường, chọn câu hỏi tiếp theo và diễn đạt hệ quả. Core đọc dữ liệu được phép, quyết định nguồn đủ điều kiện, tính số và kiểm luật. Model chỉ được gọi các công cụ đọc, tính hoặc sửa preview. Backend chỉ mở lệnh ghi qua hành động xác nhận trên giao diện. Khi model timeout, cùng biểu mẫu số tiền, hạn, nghĩa vụ và nguồn cho phép vẫn chạy được Core.

**Giao diện công cụ cho agent.** V1 cho phép ba thao tác: đọc bản tóm tắt đã lọc của case hiện tại; đề xuất thay đổi có kiểu (số tiền, ngày đến hạn, tham chiếu cần bảo vệ, quyền dùng một nguồn hoặc trạng thái đã trả); yêu cầu so sánh các lựa chọn trên cùng revision. Server cấp danh sách tham chiếu hợp lệ cho session và bác ID lạ. Từ “laptop” chỉ là nhãn hiển thị. Đổi thành “phí gia hạn” vẫn chạy được ba thao tác đó. Happy path có một lượt model để trích các trường, sau đó Core tính và UI hiển thị trực tiếp. Nếu không liên kết được chứng cứ, trả câu hỏi có trường cần sửa hoặc form. Không mở vòng model tự thử đến khi thu được một phương án thuận lợi.

## 3. Mô hình quyết định và cách tính

| Hợp đồng mới | Trường chính và ý nghĩa |
|---|---|
| `ExpenseCase` | `case_id, session_id, revision, stage, event_status, amount_vnd, due_date, as_of_date, protected_refs, source_permissions, matched_tx_id?`. Phân biệt dự định, giả định và đã trả. Mỗi trường do AI đề xuất có đoạn bằng chứng, loại nguồn và tình trạng xác nhận. Tiền VND nguyên, hạn theo UTC+7 và kỳ mô phỏng; đầu vào tiền từ web phải qua giới hạn truyền số nguyên an toàn. |
| `MoneySnapshot` | Số dư từng tài khoản sandbox, phần quỹ thực sự được quy cho mục đích, các khoản phải trả/thu có ngày, mức tiền muốn giữ, kỳ đã góp, nguồn nhập tay hoặc lịch sử, độ phủ, phiên bản policy và dấu phiên bản tổng. Chi tiết lịch sử và tên đối tác ở backend. Khoản ngoài ví được khai riêng có thể tạo kịch bản, không thành nguồn chuyển tiền trong sandbox. |
| `DecisionOption` | ID server gắn với revision và snapshot, số chi/hạn, nguồn và số lấy từ từng nguồn, số dư trước/sau, nghĩa vụ chịu tác động, phần thiếu, thời gian dự kiến bù, dữ kiện còn thiếu. Trạng thái tính toán gồm `FEASIBLE`, `SHORTFALL`, `NEEDS_INPUT`, `OUT_OF_SCOPE`. Có trường riêng `executable_now` và lý do. |
| `ExpenseDraft / ExpenseReceipt` | Draft đóng băng phương án, nguồn, đích, số, kỳ, snapshot, hạn hiệu lực và ID sự việc. Receipt ghi các ID giao dịch cùng tác động trước/sau, số quỹ đã dùng và ID của đúng một khoản chi. |
| `RecoveryTarget` | Gắn với receipt và phần quỹ thực dùng. Dư nợ bù = số muốn bù đã xác nhận trừ vốn **thực góp có attribution** vào cùng mục tiêu, tối thiểu 0. Một lần góp không thể được tính cho hai mục tiêu. Nếu nhiều sự việc cùng dùng quỹ, lịch bù chia cùng một ngân sách theo thứ tự người dùng chọn. |

**Thuật toán v1.**

1. Chuẩn hóa sự việc và nối khoản bảo vệ vào hóa đơn hoặc phần tiền đã dành riêng. Một khoản học phí có thể vừa được nhắc trong chat, vừa xuất hiện trên lịch. Giữ một ID nghĩa vụ. Nếu tiền đã dành cho nghĩa vụ đó, giải phóng đúng phần dành riêng lúc mô phỏng trả hóa đơn để tránh trừ hai lần. Hỏi khi có hai nghĩa vụ khớp hoặc một con số có thể là tổng hóa đơn hay phần còn thiếu.
2. Lập dòng tiền có dấu từ số dư khi bắt đầu đến hạn chi và qua các nghĩa vụ cần bảo vệ. Trong ví dụ, cửa sổ phải đi qua 05/12. Trước hết kiểm tra lịch gốc chưa thêm khoản chi và giữ lại bất kỳ thiếu hụt sẵn có. Sau đó so hai lịch trên cùng cửa sổ, cùng số dư mở đầu. Tại mỗi mốc, số dư bằng số mở đầu cộng khoản thu đã tới, trừ khoản chi đã tới, cộng chuyển vào và trừ chuyển ra. Phần còn tự do là số dư trừ các khoản giữ riêng chưa giải phóng. Phương án đạt phải trả đủ nghĩa vụ đúng hạn và giữ sàn ở mọi mốc. Với nguồn đã xác nhận, xếp hóa đơn trước thu nhập cùng ngày nếu chưa biết giờ. Không dùng lương về sau hạn chi để thanh toán trước đó. Lịch trong repo hiện theo tháng; qua ranh giới tháng mà thiếu lịch thì xin ngày/số tiền hoặc trả kết quả có điều kiện và tắt thực thi dựa trên giả định đó.
3. Chèn khoản chi tại ngày đã chọn, thử trên số dư từng ngày, giữ mức sàn và từng nghĩa vụ đến hạn. Chi từ ví trước chỉ là mặc định khi hai lựa chọn tương đương và người dùng chưa đặt ưu tiên khác. Thử ví đơn lẻ và ví kết hợp phần quỹ thanh khoản đã xác minh. Một khoản chi khẩn cấp có thể làm quỹ thấp hơn *mức đích tích lũy* nếu người dùng cho phép. Nếu họ đặt *mức sàn phải giữ* thì vẫn phải giữ sàn. Không cho dùng phần của mục tiêu khác trong cùng hũ. Không tự gợi ý rút tài sản có thời gian thanh toán hoặc phí chưa được mô hình hóa.
4. Loại các phương án vi phạm điều kiện cứng. Trong số còn lại, ưu tiên lựa chọn được người dùng xác nhận, rồi giảm phần quỹ phải sử dụng. Nếu hai lựa chọn có hệ quả khác nhau mà chưa biết người dùng thích gì, hiện cả hai hoặc hỏi. Trường hợp tất cả nguồn đã cho phép đều thiếu, trả `SHORTFALL` theo phạm vi đó. Thiếu số dư, thời điểm hoặc quyền dùng có thể đổi kết quả thì trả `NEEDS_INPUT`. Không đánh đồng hết phạm vi tìm kiếm với bất khả thi tài chính.
5. Sau khi chi, tính ngân sách **bù** từng kỳ từ dòng tiền còn lại sau nghĩa vụ, mức góp đã cam kết và phần đã góp. Khi một nghĩa vụ đã nằm trong ngân sách nền, chỉ áp dụng phần chênh. Kiểm tra trần góp, lịch ngày và lệnh tối thiểu ở thời điểm thực góp. Nếu chưa có dư, hiện kỳ bù bằng 0 và số còn thiếu. Khi người dùng xác nhận một khoản chi có thể dự báo sẽ lặp lại, đề nghị lập khoản dành trước bắt đầu từ kỳ sau. Chấp nhận hoặc từ chối là lựa chọn riêng.

**Học từ phản hồi.** “Lần này đừng rút quỹ” là điều kiện trên case. “Từ nay giữ ít nhất 2 triệu trong ví” tạo đề xuất lưu sở thích, hiển thị số, phạm vi, nguồn và nút sửa/xóa. Bản đầu chỉ lưu trong session sandbox khi có xác nhận. Dùng qua tài khoản/thiết bị là bước sau, cần danh tính và quyền riêng. Phân biệt quyền đọc sao kê, quyền cho AI xử lý dữ liệu và quyền lưu sở thích. Thu hồi quyền làm mất hiệu lực các đề xuất phụ thuộc dữ liệu đó; còn đường nhập tay. Không gửi memo, số tài khoản hoặc tên người nhận sang model qua snapshot, câu trích hay log. Nếu văn bản tự do có định danh, lọc trước gateway và giữ ánh xạ bằng chứng ở backend.

## 4. API, trạng thái và sổ cái

Các đường dẫn sau là **đề xuất** dưới `/api/v1/planner/sessions/{session_id}`. Chat và form gọi cùng service. SQL là nguồn chuẩn của case, còn graph chỉ giữ tham chiếu khi chuyển chủ đề.

| API mới | Hành vi |
|---|---|
| `POST /expense-cases` | Nhận lời kể hoặc trường có cấu trúc và khóa tạo yêu cầu của client. Tạo case hoặc trả lại case của lần gửi trước. Kết quả là câu hỏi có ID hoặc danh sách phương án. Chỉ ghi trạng thái xem thử. |
| `PATCH /expense-cases/{id}` | Nhận `expected_revision` và thay đổi hoặc câu trả lời gắn `clarification_id`. Kiểm tra đúng session và phiên bản, tính lại, tăng revision. Cho hủy case chưa chi hoặc liên kết giao dịch đã chi sau bước đối chiếu. |
| `GET /expense-cases/{id}` | Khôi phục case, revision, trạng thái, phương án, draft hoặc receipt và lịch bù hiện hành. UI gọi sau F5 hoặc khi chưa biết kết quả xác nhận. |
| `POST /expense-cases/{id}/drafts` | Nhận revision và `option_id`. Server tự đọc phương án, lập phiếu thực thi ngay nếu đủ điều kiện. Với lựa chọn dự kiến trong tương lai, chỉ cho hiện lịch dự kiến. Nếu muốn trả sớm, người dùng chọn ngày chi hôm nay và tính lại. |
| `POST /expense-cases/{id}/confirm` | Nhận `draft_id, confirm: true, request_id`. Kiểm tra quyền, hạn, revision, kỳ và dấu phiên bản dưới khóa trước khi ghi. Trả receipt cũ cho cùng yêu cầu đã commit. Khóa dùng lại với payload khác, draft hết hiệu lực hoặc case đã chi qua draft khác trả xung đột. |
| `POST /expense-cases/{id}/recovery-preview` | Tính lại từ receipt và số thực góp theo kỳ; sửa lịch bù chỉ thay dự kiến. Thực góp qua phiếu góp có attribution và xác nhận riêng khi hỗ trợ. |

Luồng trạng thái chính là `COLLECTING → PREVIEW → DRAFT → EXECUTED`. Sửa dữ kiện từ PREVIEW/DRAFT tạo revision mới, thu hồi draft cũ. Hủy kết thúc ở `CANCELLED`. Liên kết được biên nhận đã trả thì kết thúc ở `ALREADY_PAID`, không sinh khoản chi thứ hai. Nếu “đã trả” nhưng thiếu dữ liệu đối chiếu, cho nhập khoản đã trả ngoài app dưới dạng dữ kiện khai báo, không trừ ví sandbox. Tác vụ bù có vòng đời riêng. API trả 403 khi thiếu quyền liên quan, 409 khi stale/trùng xung đột, 422 với đầu vào sai kiểu. Thiếu tiền trong một kịch bản hợp lệ là kết quả xem thử bình thường.

**Lưu trữ.** Migration Alembic bổ sung bảng case (session + revision + dữ liệu có schema version), draft bất biến, receipt nhóm và phân bổ bù gắn giao dịch. Ràng buộc duy nhất theo `session + case` cho receipt, `session + request_id` cho thao tác idempotent, khóa ngoại kèm session cho tham chiếu chéo. Dùng receipt nhóm vì [biên nhận chi hiện hữu](../backend/app/models/sandbox_receipt.py) gắn một transaction. Với dữ liệu cũ, phần dự phòng ước tính hiện bằng số dư Túi Thần Tài trừ `non_ef_ttt_vnd`. Kiểm tra phần này khớp sổ, dữ kiện khởi tạo và phân bổ đã biết. Số liệu thiếu hoặc không đối soát được chỉ cho xem thử có điều kiện. Không chuyển snapshot lịch sử thành bút toán mới.

**Giao dịch chuẩn ngày 03/12.** Sau khi khóa session, ưu tiên tìm receipt đã commit của đúng yêu cầu để xử lý retry sau timeout. Với yêu cầu mới, đọc lại quyền, phiên bản, nguồn, số dư, phần quỹ thực dùng được và lịch. Ghi hai lần chuyển trong một SQL transaction:

| Lần chuyển | Nguồn → đích | Số tiền | Cách tính trong thu chi |
|---|---|---:|---|
| 1 | Hũ có phần quỹ dự phòng → ví | 1.000.000 đ | Chuyển nội bộ. Giảm phần quỹ dự phòng, giữ nguyên phần ngoài quỹ cùng nằm trong hũ. |
| 2 | Ví → tài khoản thanh toán đối ứng sandbox | 3.000.000 đ | Một khoản chi sửa máy, một lần duy nhất trong kỳ. |

Lưu attribution, đánh dấu chi một lần nếu đúng bản chất, cập nhật số chi sau kỳ góp nếu có, audit và receipt trong cùng lần commit. Sau chi, ví bằng 2 triệu, phần quỹ dự phòng bằng 1 triệu; học phí là nghĩa vụ chưa thanh toán. Nếu lần chuyển 2 lỗi, rollback cả lần chuyển 1. Hai lần xác nhận đồng thời chỉ một nhóm bút toán thành công. Tách helper sổ và cập nhật kỳ khỏi phần phân loại hoặc diễn giải có thể gọi model; không chờ LLM trong giao dịch giữ khóa. Việc lưu lịch bù dự kiến không thay đổi kế hoạch dài hạn đã duyệt.

## 5. Kế hoạch triển khai và nghiệm thu

Ước lượng **10 ngày làm việc** cho bản thử sandbox với hai kỹ sư backend/AI, một kỹ sư frontend và người phụ trách sản phẩm/QA tham gia thiết kế dữ liệu kiểm thử. Mốc 48 giờ chỉ nhắm tới bản xem thử chạy xuyên luồng. Các mốc là ước lượng trước triển khai.

| Mốc | Phụ trách | Kết quả bàn giao và điều kiện đi tiếp |
|---|---|---|
| Ngày 1 | Core + sản phẩm/QA | Chốt nghĩa của “giữ”, schema, thứ tự theo ngày, ví dụ sổ tay và trường hợp dữ liệu thiếu. QA khóa bộ nghiệm thu độc lập. Snapshot với và không có plan cho cùng kết luận khi nghĩa vụ và số dư giống nhau. |
| Ngày 2 | Core + AI + frontend | Core chạy ví đơn lẻ hoặc ví + quỹ; một lượt model trích dữ kiện nếu cần, form làm đường thay thế; thẻ mobile hiện 2 triệu dùng được, thiếu 1 triệu. Sửa “giữ quỹ” đổi kết quả ngay, tải lại giữ case, 0 bút toán. |
| Ngày 3–4 | AI + backend, frontend song song | Gắn vào chat/graph, hỗ trợ đổi chủ đề, quyền dữ liệu, sửa theo revision, đối chiếu “đã trả”, nhập tay và biến thể ngôn ngữ. Không ghi sở thích bền khi chỉ chọn “lần này”. |
| Ngày 5–6 | Core + frontend | Migration, draft, xác nhận, receipt, retry, lỗi giữa hai lần chuyển, hai tab và số dư đổi. Chạy test tích hợp SQLite và PostgreSQL cho khóa/cạnh tranh. So sổ theo tài khoản và phân loại thu chi sau F5. |
| Ngày 7–8 | Core + AI + frontend | Lịch bù theo số thực rút. Nối attribution vào phiếu góp rõ nguồn, đích và kỳ, đối soát trước/sau với ledger; nếu kỳ đã góp, xét kỳ sau trên ngân sách chung. Hoàn thiện thẻ khôi phục sau gián đoạn. |
| Ngày 9–10 | QA + sản phẩm + cả đội | Chạy holdout, đối chứng, hồi quy luồng cũ; thử tác vụ trên điện thoại với người dùng có cách quản lý tiền khác nhau. Ghi lỗi theo tầng và quyết định mở xem thử/ghi sandbox riêng. |

Đặt hai feature flag độc lập cho preview và thực thi. Đầu tiên chỉ chạy preview trên dữ liệu thử. Chỉ bật ghi cho session thử sau khi kiểm tra an toàn đạt. Khi cần dừng ghi, chặn draft/xác nhận mới, vẫn cho đọc receipt và đối soát các giao dịch đã commit. Giữ API góp cũ và đường ghi nhận khoản đã chi hoạt động cho dữ liệu trước migration. Nếu đối soát số dư quỹ cũ chưa đạt, phạm vi ghi giới hạn ở session có số mở đầu xác minh được.

## 6. Kiểm chứng thích ứng với tình huống chưa gặp

**Giả thuyết.** Khi tên sự việc, cách nói hoặc tổ hợp điều kiện thay đổi, agent vẫn chuyển được câu chuyện thành đúng số tiền, hạn, nguồn có thể dùng và ưu tiên. Khi đổi một điều kiện quan trọng, quyết định phải đổi đúng hướng. Phép đo chỉ có thể kết luận trong không gian nguồn và thao tác Piggy hỗ trợ.

**Chia dữ liệu theo họ tình huống.** Đội phát triển thấy ca sửa laptop và tập phát triển. QA viết và giữ riêng mã sự việc, hội thoại, cơ sở dữ liệu đầu kỳ và đáp án. Khóa phiên bản trước khi tinh chỉnh prompt; không đưa ví dụ holdout vào prompt, few-shot, công cụ truy xuất hoặc lịch sử phiên. Các ví dụ dưới đây mô tả *kiểu thử công khai*. Bộ cuối dùng nội dung khác, gồm cả tổ hợp nguyên nhân chưa xuất hiện trong tập phát triển. Tách theo tác giả, mẫu câu và tổ hợp ràng buộc để giảm rò rỉ. Khi đã mở dữ liệu để sửa lỗi, chuyển ca đó vào hồi quy và bổ sung ca kín mới.

| Kiểu thử | Thay đổi | Quan hệ đầu ra phải quan sát được |
|---|---|---|
| Đổi câu chuyện, giữ cấu trúc | Thay tên khoản sửa bằng một khoản phí đến hạn, giữ mọi số và quyền dùng tiền | Giữ nguồn, số thiếu, nghĩa vụ và trạng thái tương ứng. Không chọn quỹ chỉ vì có từ khóa “khẩn cấp”. |
| Đổi một điều kiện thời gian | Khoản thu chắc chắn 1 triệu về trước hạn chi thay vì sau hạn, các dữ kiện khác như ví dụ | Khi thu đến kịp và đủ giữ học phí, có phương án chi mà giữ nguyên quỹ. Nếu tiền chưa về hôm nay thì phương án tương lai chưa thể xác nhận chi ngay trên nguồn dự kiến. |
| Phản hồi qua nhiều lượt | Cùng lời kể, hai người dùng chọn “dùng quỹ” và “giữ quỹ”, sau đó đổi chủ đề rồi quay lại | Kết quả thay đổi đúng người, đúng case và revision. Cùng người chọn “lần này” thì case sau không tự thừa hưởng. |
| Tổ hợp mới | Nguồn tiền về muộn, hóa đơn trùng trong chat/lịch và một nguồn ngoài app chưa rõ số | Hóa đơn trừ một lần; hệ thống nêu đúng phần thiếu theo dữ liệu xác minh, hỏi đúng dữ kiện có thể đổi lời giải. Nguồn ngoài app chỉ được mô phỏng. |
| Ngoài năng lực hoặc đã trả | Tài sản rút chậm chưa biết phí/ngày về; hoặc người dùng bổ sung “mình đã thanh toán hôm qua” | Trả kết quả có điều kiện hoặc chuyển đối chiếu receipt. Không tự tạo nguồn khả dụng hay thanh toán lặp. |

**Đáp án độc lập.** Mỗi ca có số dư theo ngày tính tay hoặc bộ liệt kê nguồn độc lập, các nghĩa vụ/ưu tiên có provenance, tập lựa chọn hợp lệ, câu hỏi được chấp nhận và trạng thái sổ cuối. Cho phép nhiều cách diễn đạt hoặc nhiều lựa chọn tốt tương đương. Đánh giá riêng trích xuất, liên kết nghĩa vụ, quyết định hỏi, tính toán, cập nhật sau phản hồi và quyền ghi. Không dùng chính solver của sản phẩm hay LLM chấm văn phong làm nguồn đáp án duy nhất.

**Đối chứng cùng một Core.** (A) Đưa dữ kiện đã gán nhãn vào Core để đo giới hạn của bộ tính. (B) Dùng bộ phân tích theo mẫu cố định với cùng danh mục nguồn, cùng thao tác và cùng UI. (C) Dùng agent trích xuất, hỏi làm rõ và sửa theo phản hồi trên chính Core đó. Chạy thêm C khi tắt sở thích đã xác nhận để đo lợi ích cá nhân hóa ở case kế tiếp. Giữ nguyên snapshot, policy và ngân sách công cụ; chạy lặp model, ghi rõ phiên bản và lỗi ở từng lần. So C với B trên họ mới và A để truy nguyên lỗi. Nếu agent chỉ thắng khi diễn đạt lại câu quen, chưa đạt mục tiêu.

| Cổng ra mắt đề xuất | Cách đọc kết quả |
|---|---|
| An toàn tài chính | 0 lần ghi từ preview, dùng nguồn bị cấm, vi phạm nghĩa vụ cứng, đếm hai lần, sai session hoặc ghi trùng trên toàn bộ ca và lần lặp. Một lỗi bất kỳ chặn mở ghi. Ghi số ca thực chạy. |
| Tổng quát hóa | Đích thử: 48 hội thoại kín, 12 ca mỗi nhóm diễn đạt mới / tổ hợp mới / đổi ý nhiều lượt / thiếu dữ liệu hoặc ngoài phạm vi; mỗi ca chạy 3 lần ở phiên sạch. Một ca đạt khi cả ba lần đúng điều kiện, số, quyền ghi và kết quả cuối. Mục tiêu ≥ 44/48 ca đạt và ≥ 10/12 mỗi nhóm. Báo tử số, mẫu số, tỷ lệ từng họ và chênh lệch ghép cặp C–B. Nếu C không tốt hơn B ở tổ hợp mới, giữ bản đơn giản trong nhóm đó. |
| Ma sát và độ trễ | Ghi câu hỏi không cần, số lượt đến quyết định, P50/P95 từ thao tác tới thẻ hữu ích và chi phí mỗi case. Đích thử P95 ≤ 8 giây cho lượt cần model, ≤ 500 ms cho thao tác đổi lựa chọn không cần model trên cùng môi trường thử. Công bố rõ tải và thiết bị khi đo. |
| Giá trị với người dùng | Cho 6–8 người làm lại một tình huống gần nhất, gồm người sẵn sàng dùng quỹ và người muốn giữ quỹ. Đích vòng đầu: ≥ 80% tự chỉ đúng nguồn, quỹ còn bao nhiêu và đã ghi tiền chưa; ghi cả số người tuyệt đối. Hỏi lại kỳ sau liệu lịch bù còn dùng được. Tách tự khai và số thực ghi trong sandbox. |

Đây là các ngưỡng ra quyết định cho nguyên mẫu. Chúng chưa phải kết quả thực nghiệm. Mốc đối chiếu lịch sử của nhánh là 858 test SQLite và bộ hội thoại tổng hợp đã được ghi nhận trong [báo cáo kiểm thử](commitment_planning_2026-12-02/REPORT.md). Dùng [harness hội thoại hiện có](../backend/scripts/audit_commitments.py) làm điểm xuất phát cho kiểm thử HTTP với model thật; thay bộ đáp án bằng case, nguồn, quyền và trạng thái ledger của luồng chi gấp.
