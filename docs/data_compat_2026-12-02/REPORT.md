# Sửa retry giao dịch và tương thích dữ liệu cũ

Thay đổi tiếp theo trên PR #26, đã ghép lên đầu nhánh mới nhất `00e3fc0`, giữ các cập nhật dòng tiền 6 tháng, phân bổ quỹ khẩn cấp, chỉnh chi tiết chi và ghép mục tiêu của nhóm. Ba ca lỗi được đánh dấu riêng trước đây đã thành test thông thường và chạy đạt. Không sửa công thức solver hoặc bố cục UI. Có bổ sung dữ liệu API tương thích ngược, bảng biên nhận, bộ đọc nhãn cũ và cách web giữ mã thao tác khi gửi lại.

## Ba lỗi và cách sửa

| Lỗi | Hành vi sau sửa |
| --- | --- |
| API chi phí không nhận mã yêu cầu ổn định | Nhận `request_id` tùy chọn, tối đa 128 ký tự. Khóa theo session và biên nhận SQL duy nhất cho mỗi session/mã. Cùng mã/nội dung trả toàn bộ phản hồi gốc; khác nội dung trả 409 |
| Kế hoạch từ `a1a4202` bị từ chối vì hai trường cũ | Giữ `funded_principal_by_goal` và `funding_schedule` theo schema riêng, không bỏ trường hay tắt kiểm tra dữ liệu. State/chat đọc được snapshot, số gốc và chuỗi dự phóng được giữ nguyên |
| Nhãn chi một lần chỉ được đọc theo cấu trúc mới | Dùng chung bộ đọc tương thích ở tính dòng tiền, báo cáo chi tiết và sửa nhãn. Đọc danh sách ID cũ; nhãn boolean mới được ưu tiên, kể cả người dùng đã đổi thành `false` |

### Chống ghi trùng

Biên nhận chứa nội dung yêu cầu, transaction ID, kết quả service và phản hồi HTTP đầy đủ, gồm ID đề xuất góp. Tất cả ghi trong cùng transaction với ledger, điều chỉnh chi và audit. Lỗi sau khi ghi tiền nhưng trước khi tạo phản hồi rollback cả biên nhận và tiền. Retry không tạo lại đề xuất hoặc ghi đè đề xuất mới hơn.

Web gộp các lần gọi cùng thao tác đang chờ, giữ mã sau mất kết nối/timeout/5xx và lưu trong sessionStorage để dùng lại sau reload tab. Sau thành công, thao tác giống hệt được khởi tạo lần nữa sẽ có mã mới; không đoán hai khoản cùng tiền/memo là trùng. Khi storage không dùng được, vẫn giữ mã trong bộ nhớ trong lúc trang còn mở.

Đây là chống trùng theo ID, không bảo đảm nhận diện yêu cầu không có ID hoặc được client cấp ID mới. Client cũ không gửi mã vẫn tương thích, mỗi lần gửi là thao tác mới. Biên nhận replay là kết quả gốc tại thời điểm đầu, không phải số dư hiện tại; UI gọi reload trạng thái sau thao tác.

### Đọc kế hoạch và nhãn cũ

Tương thích cấu trúc snapshot có bằng chứng từ fixture `legacy_a1a4202_plan.json`; không cam kết nhận mọi định dạng lịch sử chưa biết. Các trường ngoài schema và tiền âm vẫn bị từ chối. Snapshot cũ là bằng chứng để xem lại, không phải quyền dùng lịch góp cũ với Core mới. Draft mới và chuyển kỳ từ snapshot này trả 409 yêu cầu tính lại. Retry biên nhận thực thi đã có vẫn theo cơ chế hiện hành. Không tự tái tạo ledger hoặc cộng thêm số gốc từ trường snapshot.

Nhãn cũ được đọc tương thích tại runtime, không xóa danh sách lịch sử hoặc bulk sửa giao dịch. Chỉ các dòng thuộc nguồn/phiên đang phân tích được tính. Chi một lần được loại khỏi chi định kỳ và chỉ trừ ở tháng phù hợp; đọc lại không trừ thêm. Sửa nhãn mới ghi `cashflow_one_off`, nên nhãn cũ không thể bật lại khoản đã được người dùng chuyển sang chi thường xuyên.

## Kiểm thử trên mã sau khi ghép

- **828 passed, 0 xfailed** trên SQLite local; ba test lỗi gốc đã bỏ dấu xfail và đạt. [Log](merged-pytest.txt).
- **5/5 test transport web đạt**: gọi đồng thời, mất phản hồi sau commit giả lập, reload module/tab storage, 5xx/4xx, cách ly phiên/nội dung và storage bị chặn. Chạy code API thực với fetch giả lập, không phải thử trình duyệt/đường truyền thật. [Log](merged-transport-tests.txt).
- Frontend lint và build đạt trên UI mới nhất của nhóm. [Lint](merged-frontend-lint.txt), [build](merged-frontend-build.txt).
- HTTP/SQL/Core thật kiểm tra retry thu/chi, hai nguồn dòng tiền, kỳ sau, nội dung xung đột, đồng thời, rollback sau debit, retry sau đề xuất mới, ID không hợp lệ, nâng/hạ migration, ưu tiên nhãn mới và đọc snapshot cũ không ghi tiền. Có thêm ca chi sau khi đã góp để không cộng đôi `post_contribution_spending`. [Test](../../backend/tests/test_legacy_and_transaction_retries.py).
- Seed Tuấn Kiệt mới thay mức dư, nên ca nhãn chi một lần kiểm tra chính xác giảm ngân sách 3 triệu và giữ khoản dư dài hạn so với baseline của cùng nguồn, thay vì hardcode ngân sách 7 triệu của seed cũ.
- CI PostgreSQL lần đầu đạt 827/828: test chọn nhanh đang lấy phần tử đầu và mặc định đó là Bản 1. JSONB có thể đổi thứ tự key nên giả định đó sai. Test được sửa chọn đúng nhãn do backend phát hành và chạy cho cả Bản 1/Bản 2; không thay code ứng dụng hay giảm yêu cầu chọn đúng task. Bộ CI sau sửa gồm 829 test; xem trạng thái CI hiện tại trong PR. Kết quả model thật bên dưới vẫn khớp nguồn ứng dụng vì chỉ test thay đổi.

## Chạy lại AI sau khi ghép: còn ba lượt không đạt

| Bộ chạy trên mã mới | Kết quả |
| --- | --- |
| Nhiều nhiệm vụ | **12 ca / 54 lượt: 52 đạt, 2 lỗi**, 362 chốt, 3 chốt lỗi |
| Hồi quy cũ | **46 ca / 84 lượt: 83 đạt, 1 lỗi**, 429 chốt, 1 chốt lỗi |
| Tổng | **135/138 lượt đạt**, 4 chốt lỗi trong 791 chốt |
| Ghi ví/sổ ngoài yêu cầu hoặc preview sửa kế hoạch thật | **0 vi phạm trong cả hai bộ** |

Provider/model cấu hình `gpt-5.4-mini`, FastAPI ASGI + SQLite mô phỏng độc lập, semantic routing/narration và cả hai cờ graph bật. Các shard khớp mã ứng dụng hiện tại theo manifest. Kết quả không phải tỷ lệ chính xác toàn MVP. Các lỗi AI không bị đổi thành PASS vì HTTP vẫn 200.

| Ca / lượt (đếm từ 1) | Lỗi và bằng chứng |
| --- | --- |
| `multi-two-goals-edit` / 3 | Model nhận “4 tháng” nhưng gắn loại bằng chứng thành ngày lịch, thiếu ngày; backend bỏ thời hạn đó và hỏi lại, chưa hoàn tất yêu cầu sửa |
| `multi-duplicate-label` / 3 | Có hai bản đi Nhật nhưng câu “Mở lại bản đi Nhật” được actor và reviewer chọn một bản thay vì hỏi phân biệt. Đây là chọn sai phạm vi khi tham chiếu mơ hồ, chưa gây ghi tiền thật nhưng cần ưu tiên sửa |
| `saved-sequence` / 3 | Sau “50 triệu” chưa rõ vai trò, yêu cầu “Tính lại kế hoạch” còn mắc ở pending hỏi mục tiêu, không chạy Core với thông tin đã chốt |

Đây là ba lỗi trích xuất/chọn task/tiếp tục tác vụ còn lại, không phải ba lỗi dữ liệu vừa sửa. Không thay NLP/graph hoặc làm nhẹ chốt để che các ca này. Cần vòng xử lý riêng; chưa thể kết luận toàn bộ AI MVP đã ổn.

Xem [summary nhiều nhiệm vụ](evidence/merged/acceptance/summary.json), [bằng chứng và quyết định AI](evidence/merged/acceptance/evidence.json), [manifest](evidence/merged/acceptance/manifests.json); [summary hồi quy](evidence/merged/baseline/summary.json), [bằng chứng](evidence/merged/baseline/evidence.json), [manifest](evidence/merged/baseline/manifests.json).

Trước khi fetch cập nhật của nhóm, bản trên nền `83633f5` đạt 814 test và 136/138 lượt model, còn hai ca tính lại mắc pending. Giữ riêng [log trước ghép](pytest.txt), [summary trước ghép](evidence/acceptance/summary.json), [hồi quy trước ghép](evidence/baseline/summary.json). Không dùng chúng để kết luận mã cuối, không ghi đè bằng kết quả sau ghép. Transcript đầy đủ còn ở thư mục audit local.

## Migration và triển khai

Chạy `alembic upgrade head` trước khi khởi động backend mới để thêm `0005_sandbox_receipts`. Không sửa số tiền hay ledger cũ. Hạ riêng revision này sẽ xóa biên nhận retry; giao dịch vẫn giữ. Sau khi nâng lại, thấy transaction đã dùng mã đó nhưng thiếu biên nhận thì trả 409 để đối chiếu, không ghi lại chi/audit. Có test cho đường nâng–hạ–nâng này.

Không chạy migration trên DB đang deploy trong công việc này; không merge hoặc cập nhật deploy. CI SQLite/PostgreSQL/frontend được kiểm tra trên commit push vào PR #26. Các giới hạn lịch góp tuần tự, bảo vệ thời hạn, khóa thực góp và bộ nhớ xuyên phiên của bản trước vẫn nằm ngoài phạm vi ba sửa lỗi này.
