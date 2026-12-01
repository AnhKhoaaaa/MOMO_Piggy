# Nhiều nhiệm vụ preview trong một phiên

Mở rộng PR #26 từ một nhiệm vụ đang làm thành kho nhiệm vụ có ID ổn định trong SQL. Mỗi nhiệm vụ có thể chứa nhiều mục tiêu. Chuyển bản không dùng lịch sử của bản khác để trích xuất. Không thay frontend, schema API công khai, công thức solver, cashflow hay execution.

## Cách hoạt động

Ví dụ: “Mua xe 45 triệu” tạo bản 1 và hỏi thời hạn. “Tạm gác xe, lập riêng laptop 25 triệu trong 6 tháng, rủi ro 2, trần góp 4 triệu/tháng” tạo bản 2. “Quay lại bản xe” khôi phục đúng câu hỏi của bản 1. Trả lời “12 tháng” chỉ hoàn thiện bản xe; bản laptop giữ nguyên tiền, hạn và cấu hình.

| Phần trạng thái | Nơi giữ / cách dùng |
| --- | --- |
| ID, số thứ tự, trạng thái của mỗi bản | Registry `preview_task_graph_v2` trong PLANNING của session |
| Mục tiêu, ID mục tiêu, thời hạn, vốn, ưu tiên, cấu hình yêu cầu | Lưu riêng trong từng nhiệm vụ; ngân sách yêu cầu tách khỏi mức bị giới hạn bởi dòng tiền |
| Câu hỏi đang chờ và bằng chứng đã xem | Riêng từng nhiệm vụ; câu hỏi cũ chỉ được tiếp tục nếu thuộc session và nhiệm vụ còn hợp lệ |
| Lịch sử | Tối đa 10 tin nhắn rút gọn mỗi nhiệm vụ; dữ kiện có cấu trúc không bị mất khi vượt cửa sổ |
| Kế hoạch thật, dòng tiền, đánh giá rủi ro nghiệp vụ, policy | Vẫn do backend/Core quản lý; đây là dữ kiện thực tế chung của phiên, không nhân bản thành tiền của từng nhiệm vụ |

AI chọn nhiệm vụ theo ngữ nghĩa trước khi NLP trích xuất. Catalog cho bộ chọn biết các bản đang có; bộ trích xuất chỉ nhận dữ kiện và lịch sử của bản đã chọn. Backend kiểm tra ID thuộc phiên, trạng thái, phiên bản và bằng chứng tham chiếu. Với nhiều bản phù hợp, hệ thống hỏi lại và trả lựa chọn gắn với ID do backend phát hành. Không dùng tìm kiếm embedding để quyết định con số nào là dữ kiện đã chốt.

LangGraph quản lý tạo, chọn, tạm gác, hủy, quan sát và tính lại nhiệm vụ. Snapshot được ghi cùng transaction SQL của lượt chat: lỗi giữa lượt rollback toàn bộ; hai lượt đồng thời không được ghi đè kho của nhau. Đây là persistence ở ranh giới HTTP, chưa phải native checkpointer phục hồi từng node.

Chỉ bản đang chọn với preview hợp lệ mới được lưu. Khi kế hoạch thật đã đổi, chọn lại bản cũ giữ mục tiêu/cấu hình nhưng hủy bằng chứng cũ và tính lại với dữ liệu hiện tại. Xác nhận từ preview cũ hoặc bản khác trả 409. Hủy/tạm gác một nhiệm vụ không tự chọn nhiệm vụ khác và không xóa kế hoạch thật hay chuyển tiền. Hủy bảng hỏi rủi ro được phân biệt với hủy bản preview.

## Kiểm thử

| Kiểm tra trên bản chốt | Kết quả |
| --- | ---: |
| Toàn bộ pytest | **784 passed, 3 strict xfailed** |
| Hội thoại nhiều nhiệm vụ gọi model thật | **12 ca / 54 lượt / 362 chốt, 0 lỗi** |
| Bộ hồi quy cũ, chế độ nhiều nhiệm vụ bật | **46 ca / 84 lượt / 429 chốt, 0 lỗi** |
| Tổng vòng chốt | **58 ca / 138 lượt / 791 chốt, 0 lỗi** |
| Ghi ví/sổ ngoài yêu cầu hoặc preview tự sửa kế hoạch thật | **0** |
| Độ trễ trung vị / lớn nhất, bộ nhiều nhiệm vụ | **4,777 / 13,602 giây** |
| Độ trễ trung vị / lớn nhất, bộ hồi quy | **5,213 / 23,147 giây** |

Chạy qua FastAPI ASGI, SQL/Core thật với dữ liệu SQLite mô phỏng độc lập; provider/model cấu hình `gpt-5.4-mini`, semantic routing/narration và cả hai cờ graph bật. 136 phản hồi HTTP 200 và 2 lần 409 đúng dự kiến (preview cũ, thiếu consent). Tất cả shard dùng cùng hash mã ứng dụng, khớp bản được đưa vào PR. Trường commit trong transcript là HEAD trước khi commit bản sửa; manifest ghi hash từng file ứng dụng đã thực sự chạy.

Xem [kết quả nhiều nhiệm vụ](evidence/acceptance/summary.json), [đầu vào/câu trả lời/tham số Core và kho nhiệm vụ trước–sau](evidence/acceptance/evidence.json), [manifest](evidence/acceptance/manifests.json); [kết quả hồi quy](evidence/baseline/summary.json), [bằng chứng hồi quy](evidence/baseline/evidence.json), [manifest hồi quy](evidence/baseline/manifests.json) và [log pytest](pytest.log).

Các con số là kết quả của tập ca cụ thể trên bản chốt, **không phải tỷ lệ chính xác toàn bộ MVP hay mức người dùng hiểu câu trả lời**. Trong quá trình sửa có nhiều version; không cộng các vòng khác version thành phép đo độc lập. [Số lượt/đạt/lỗi của từng bộ chạy](iterations.json) và [bằng chứng các lỗi trước sửa](iteration_failures.json) được giữ riêng. Transcript đầy đủ vẫn ở thư mục audit local; PR chứa bản compact có trạng thái nhiệm vụ và kết quả chốt, không chỉ ảnh hay HTTP thành công.

Các ca tự động kiểm tra đổi bản đang hỏi dở, giữ ID mục tiêu/cấu hình, vượt cửa sổ tin nhắn, tên trùng, câu hỏi từ bản tạm gác, pause/cancel/save, bản lưu thay đổi, ID ngoài phiên, rollback, cập nhật đồng thời, đọc lại từ tiến trình Python mới, chuyển dữ liệu v1 và giới hạn kho. Các ca HTTP dùng SQL đã migration và Core thật; lựa chọn ngữ nghĩa trong pytest được điều khiển để kiểm tra hợp đồng. Các bộ hội thoại riêng gọi model thật để đánh giá cách diễn đạt.

Các lỗi phát hiện trong các vòng trước được giữ bằng chứng riêng:

- Model và bước kiểm chứng chung cùng hiểu nhầm “hủy bảng hỏi rủi ro thôi, giữ nguyên các bản kế hoạch” thành hủy bản laptop. Bổ sung trường kiểm chứng riêng cho phạm vi hủy: nhiệm vụ preview, bảng hỏi hoặc chưa rõ. Chưa rõ thì hỏi, không đóng bản.
- Với “50 triệu”, model vừa đưa các lựa chọn làm rõ vừa chọn tính kế hoạch. Bổ sung chốt nhất quán: còn câu hỏi cùng nhiều lựa chọn thì không được đồng thời giao NLP tự chọn vai trò tiền. Tính lại được kiểm chứng rõ ràng vẫn dùng dữ kiện đã chốt.
- Giới hạn chốt trên vào bản đã có mục tiêu hoàn chỉnh. Áp dụng quá rộng vào câu hỏi thiếu hạn của bản mới từng khiến không tạo được task có kiểu, rồi mất tiền khi đổi chủ đề; kiểm thử phát hiện và đã thu hẹp phạm vi. Câu hỏi bổ sung của bản mới vẫn đi qua NLP và được lưu thành pending của chính task.
- NLP từng gắn `ADJUST_PLAN` cho câu bổ sung tiền của bản mới, khiến tìm nhầm cấu hình bản lưu. Backend nay dùng giai đoạn task để xác định đây là đang tạo, không kế thừa bản thật khi task chưa có mục tiêu hoàn chỉnh. Ngữ cảnh mục tiêu rỗng của task mới cũng không được fallback sang bản lưu.
- Phân biệt với bước bắt đầu xem thử sửa chính bản đã lưu: ngữ cảnh của bản lưu đó vẫn hợp lệ và được giữ. Bộ hồi quy và ca riêng kiểm tra không xóa nhầm ngữ cảnh được người dùng yêu cầu khi siết cách ly bản độc lập.

Một vòng hồi quy còn phát hiện model gắn loại bằng chứng thời hạn thành ngày lịch nhưng thiếu ngày/trích dẫn. Chốt hiện có đã từ chối dùng thời hạn đó và hỏi lại, nên không tính sai tiền nhưng chưa đạt yêu cầu hoàn tất ngay câu đã đủ dữ liệu. Đây là hạn chế của trích xuất bằng chứng, không phải kết quả đạt hay bằng chứng mất dữ kiện trong SQL; không sửa công thức Core để che lỗi này.

## Vận hành và giới hạn

- Mặc định bật `LLM_PREVIEW_TASK_GRAPH_ENABLED=true` và `LLM_MULTI_TASK_GRAPH_ENABLED=true` khi semantic routing bật. Không cần migration mới. Dữ liệu v1 được nhận vào kho v2 khi đọc, giữ ID và mục tiêu; projection v1 của bản hiện tại vẫn được ghi cùng transaction.
- Tắt riêng cờ multi-task sẽ tắt bộ chọn nhiều bản, không xóa kho. Khi tắt, không dùng chế độ cũ để tiếp tục điều phối nhiều nhiệm vụ. Đây không phải cam kết chạy phiên bản phần mềm cũ đồng thời với bản mới.
- Tối đa 64 nhiệm vụ/session, tính cả bản đã lưu/hủy. Đầy kho thì từ chối tạo mới; không âm thầm đẩy bản cũ ra. Nhiệm vụ chưa được chia sẻ giữa các session hay gắn thành bộ nhớ dài hạn xuyên tài khoản/thiết bị.
- Việc chọn theo ngữ nghĩa vẫn có thể sai ở cách diễn đạt chưa kiểm thử. Câu mơ hồ cần người dùng chọn; thay đổi chưa áp dụng không được coi là đã chốt. Không có bảo đảm đúng 100%.
- Bộ chọn và kiểm chứng thêm lượt gọi model; chưa có benchmark tải đồng thời hoặc phép đo mức hiểu của người dùng thật. Không có kiểm thử trình duyệt thủ công trên bản deploy mới trong công việc này.
- Các giới hạn Core trước đây vẫn còn: lịch góp tuần tự, chứng minh giữ thời hạn dài hạn, khóa khoản thực góp cố định; ba strict xfail về schema kế hoạch cũ, nhãn chi một lần cũ và request ID chống ghi trùng. Chi tiết ở [báo cáo trước](../ai_release_2026-12-02/REPORT.md).
- Công việc này cập nhật PR #26; không merge hoặc cập nhật bản deploy.
