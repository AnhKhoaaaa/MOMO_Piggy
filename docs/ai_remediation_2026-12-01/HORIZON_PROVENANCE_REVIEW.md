# P1 còn mở: kỳ hạn NLP không có provenance

## Kết luận vòng hiện tại

**Chưa sửa production hoặc schema.** `GoalNLPService` hiện xác minh tiền mục tiêu và contribution nhưng nhận `horizon_months` của mô hình mà không kiểm chứng nguồn. Vì vậy một deadline không được người dùng nói có thể đi thẳng tới solver. Đây là lỗi còn mở, không phải một ca hỏi thừa hoặc lỗi trình bày.

Một guard chỉ kiểm tra có từ “tháng/năm” sẽ không đủ: contribution cũng có “mỗi tháng”, thời lượng chuyến đi có “một tuần”, trong khi deadline lịch có thể không dùng một duration như “12 tháng”. Hệ thống hiện chưa có calendar resolver ở backend; model đang diễn giải deadline lịch từ `reference_date`. Không đủ căn cứ để thêm một bộ regex trong một vòng rồi khẳng định vẫn giữ đúng khả năng xử lý ngày lịch, thời hạn tương đối và cách nói tự nhiên.

## Tái hiện offline, không gọi provider

Đã chạy `GoalNLPService(..., rule_extraction=False)` với gateway scripted, cùng ngày tham chiếu 2026-12-01. Đây là kiểm tra ranh giới tin cậy: mô hình cố ý trả một candidate có sẵn để xem backend nhận hay bác, không phải benchmark chất lượng mô hình.

| Đầu vào | Candidate horizon | Kết quả hiện tại |
| --- | ---: | --- |
| “Tôi muốn gom tiền mua máy ảnh tổng giá 27 triệu, mỗi tháng chỉ góp 1,3 triệu cho nó.” | 21 | `GoalExtractionResult`, horizon 21; được coi là đủ để tính |
| “Tôi muốn mua máy ảnh 27 triệu trước ngày 1/12/2027.” | 12 | `GoalExtractionResult`, horizon 12 |
| “Tôi muốn mua máy ảnh 27 triệu sau một năm rưỡi.” | 18 | `GoalExtractionResult`, horizon 18 |

Ca đầu còn có recurring slot hợp lệ 1,3 triệu/MONTH với quote nguyên văn; target 27 triệu cũng có nguồn. Chỉ riêng horizon là không có nguồn. Tỷ lệ `27/1,3 ≈ 20,77` có thể giải thích vì sao model đoán 21, nhưng không phải bằng chứng người dùng chọn deadline 21 tháng. Solver được phép **tính thời điểm có thể đạt** khi người dùng hỏi câu đó; không được gán kết quả ấy thành **thời hạn do người dùng yêu cầu**.

Các control calendar/word-duration cho thấy một bản sửa phải giữ hai đường hợp lệ này. Chưa chạy hoặc sửa assertion của các holdout để đổi kết quả trên.

## Thiết kế guard có thể triển khai ở vòng riêng

### 1. Typed evidence theo từng goal

Thêm `horizon_evidence` vào extraction, gồm:

- `kind`: `explicit_duration`, `calendar_deadline`, `inherited`, `unspecified`.
- `quote`: đoạn nguyên văn chỉ rõ thời hạn; không dùng quote của contribution hoặc thời lượng đi chơi làm deadline.
- Với deadline lịch: lưu cả biểu thức nguồn và mốc tham chiếu; ngày đã diễn giải chỉ là candidate cho tới khi được resolver/reviewer kiểm chứng.
- Với inherited: dùng tham chiếu goal/slot đã xác thực của backend. Backend tự gắn nguồn, không nhận một `source_text` hoặc ID do model tự bịa làm quyền tin cậy.

Kind và quote vẫn là dữ liệu không đáng tin. Chỉ thêm hai field vào schema/prompt không khắc phục lỗi nếu model vẫn được tự gắn `explicit_duration` cho nguyên câu không có deadline.

### 2. Nguồn được backend cho phép

1. Câu hiện tại, quote phải khớp nguyên văn với numeric boundaries đúng.
2. Pending đúng session và đúng clarification ID, có binding tới goal đang bổ sung. Nếu original request có deadline hợp lệ thì được giữ, dù câu hiện tại chỉ xác nhận ngân sách.
3. Active goal đã lưu: giữ horizon khi người dùng không sửa nó. Không đưa một thay đổi horizon mới vào `changed_fields` chỉ vì model chép lại goal cũ.

Không lấy recent-message hoặc conversation summary tùy ý làm kho deadline. Một duration của goal khác, một lựa chọn quick option chưa được chọn hoặc một preview chưa xác nhận không được chuyển thành provenance của goal hiện tại.

### 3. Kiểm chứng vai trò và phép chuyển đổi riêng biệt

- **Explicit duration:** dùng normalizer hiện có cho năm/tháng bằng số/chữ/rưỡi/nửa năm, sau đó kiểm chứng khoảng thời gian được trích là horizon của đúng goal. Duration 18 tháng không được chứng minh horizon 21. “Mỗi tháng” là chu kỳ contribution, không phải horizon; “đi Nhật một tuần” có thể là độ dài chuyến đi, không phải hạn tiết kiệm.
- **Calendar deadline:** cần một resolver có hợp đồng rõ về timezone Việt Nam, ngày tham chiếu và cách làm tròn phần tháng. Hỗ trợ ít nhất ngày cụ thể, tháng/năm, cuối năm nay/sau và mốc tương đối đã hỗ trợ. Lịch âm/Tết cần nguồn chuyển đổi đáng tin nếu muốn tự giải; chưa phân giải được thì hỏi đúng một thông tin về deadline, không xóa goal hoặc chuyển ra ngoài phạm vi.
- **Relative adjustment:** cần đúng anchor goal và mốc đang lưu/preview mà người dùng chỉ định. “Thêm sáu tháng” không có nghĩa là horizon cuối cùng bằng sáu; không cộng vào goal khác khi antecedent chưa rõ.
- Có thể dùng một review issue-only để bắt quote có thời gian nhưng sai **vai trò** hoặc sai goal binding. Reviewer chỉ chỉ ra `UNSUPPORTED/AMBIGUOUS/OMITTED`; backend quyết định giữ/clear/hỏi. Review cùng model không thay cho phép đối chiếu số/ngày cơ học và không được coi là chứng minh tuyệt đối.

### 4. Khi thiếu hoặc sai nguồn

- Clear riêng horizon không được chứng minh; không dùng default, không lấy target chia contribution rồi coi là user deadline.
- Giữ target/contribution đã xác minh và provenance của chúng.
- Tạo pending hỏi **một deadline**. Chưa gọi solver và chưa lưu plan.
- Khi câu trả lời tiếp có nguồn hợp lệ, hoàn thiện cùng goal và cùng contribution; giữ original request để truy nguồn.
- Với ADJUST_PLAN, chỉ clear/hỏi khi user đang thay horizon hoặc candidate đưa thay đổi không có nguồn. Không làm mất horizon cũ hợp lệ của goal khi người dùng chỉ báo biến cố thu chi.

## Acceptance matrix bắt buộc trước khi tuyên bố sửa xong

| Nhóm | Ca cần kiểm tra |
| --- | --- |
| Không có deadline | Target + monthly/weekly/yearly contribution; model bịa một horizon vừa đủ tiền; target + income nhưng không có horizon; no source phải hỏi deadline và giữ tiền |
| Duration đúng | 20 tháng; một năm rưỡi; nửa năm; hai năm ba tháng; câu trả lời chỉ “16 tháng”; duration khác với số candidate phải bị bác |
| Calendar đúng | Ngày dương lịch cụ thể; tháng/năm; cuối năm nay/sau; qua ngày giao năm trong timezone Việt Nam; ngày không hợp lệ; deadline trong quá khứ |
| Relative đúng | Cộng/trừ so với goal đang lưu; so với preview được nêu; “mục tiêu kia” có hoặc không có antecedent duy nhất |
| Sai vai trò | Một tuần đi du lịch; mỗi tháng góp; lương theo năm; tuổi mong muốn nhưng chưa có tuổi/ngày sinh để quy đổi |
| Nhiều goal | Hai deadline khác nhau; đổi tên goal; không lấy quote của nhà để chứng minh horizon của xe |
| Pending | Original request có deadline, lượt hiện tại chỉ chọn ngân sách; original request không có deadline; session/ID không khớp; quick option chưa chọn; correction mới thắng horizon cũ |
| Quyền | Không gọi solver khi horizon mới chưa được xác minh; không lưu plan/assessment/ledger trong preview |

Unit tests phải dùng candidate cố ý sai để kiểm chứng backend từ chối; test model thật riêng đánh giá khả năng tạo evidence/categorical đúng. Những ca calendar/relative có nghĩa tự nhiên chưa được resolver hỗ trợ phải được báo rõ là limitation, không đánh dấu pass nhờ xóa mọi horizon.

## Những gì vẫn cần làm

Lỗi P1 ở ca target 27 triệu + contribution 1,3 triệu/tháng chưa được chặn. Cần một vòng triển khai provenance + temporal binding/resolver và chạy ma trận trên; vòng hiện tại chỉ có finding/diagnostic/design. Không có thay đổi ở `goal_nlp_service.py` hoặc `schemas/planner.py` trong nhiệm vụ này.
