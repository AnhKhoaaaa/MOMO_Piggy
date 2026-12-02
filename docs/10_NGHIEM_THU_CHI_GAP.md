# Nghiệm thu luồng chi gấp của Piggy

Ngày 02/12/2026 · Bản sandbox tại `/app/expense` · Có lối vào từ màn lập kế hoạch và dashboard thực hiện.

## 1. Người dùng có thể lấy tiền ở đâu?

Trong ca chuẩn, người dùng có 4 triệu đồng trong ví, 2 triệu trong quỹ dự phòng, cần trả học phí 2 triệu và phát sinh khoản chi 3 triệu. Nếu giữ nguyên quỹ, Piggy báo thiếu 1 triệu. Nếu cho dùng quỹ lần này, Piggy đề xuất 2 triệu từ ví và 1 triệu từ quỹ. Sau khi ghi khoản chi, ví còn 2 triệu cho học phí và quỹ còn 1 triệu.

| Tình huống khó | Điều đã kiểm chứng | Kết quả |
|---|---|---|
| Đổi ngày nhận lương, giữ nguyên tổng thu | Cùng một khoản chi có thể cần rút 0 hoặc 1 triệu tùy ngày thu và ngày đến hạn của hóa đơn. Khoản thu cùng ngày không tài trợ cho lệnh trả sớm hơn trong ngày. | Đạt |
| Hóa đơn quá hạn hoặc đã trả | Giữ khoản chưa trả. Loại khoản đã tất toán khỏi số tiền phải chừa. | Đạt |
| Lịch chưa xác nhận, hạn ngoài kỳ, ngày đã qua, thu nhập quá hạn | Yêu cầu bổ sung dữ liệu. Nếu lịch gốc đã âm, hiện riêng phần thiếu trước khi thêm khoản chi. | Đạt |

**9/9 ca** trong nhóm `test_funding`. Phần mới là phép tính theo ngày. Số dư, nguồn tiền, lịch và trạng thái tất toán lấy từ dịch vụ dòng tiền hiện có.

## 2. Khoản nào cần giữ?

| Tình huống khó | Điều đã kiểm chứng | Kết quả |
|---|---|---|
| Giữ quỹ, dùng quỹ, đổi ý rồi thu hồi quyền dùng | Cùng dữ liệu cho kết quả thiếu → đủ → thiếu. Quyền dùng quỹ gắn với phiếu hiện tại. | Đạt |
| Quỹ có 2 triệu, người dùng phải giữ lại 1,5 triệu | Chỉ dùng được 500.000 đồng từ quỹ. Nếu cần thêm 1 triệu thì hiện rõ vẫn thiếu 500.000 đồng. | Đạt |
| Có hai hóa đơn riêng và cần giữ thêm tiền sinh hoạt | Giữ đủ cả hai khoản. Mức sàn trong ví làm giảm phần được dùng. | Đạt |

**6/6 ca** trong nhóm `test_protection`. Kiểm thử API bổ sung xác nhận việc xóa một hóa đơn đã đánh dấu khiến phiếu cũ phải tính lại. Việc gắn lời dặn như “giữ tiền học của con” với đúng hóa đơn hiện do người dùng xác nhận trên màn hình.

## 3. Kế hoạch thay đổi thế nào?

Ví dụ quỹ vừa dùng 1 triệu, mục tiêu du lịch còn 3 triệu, ngân sách từ kỳ tới là 500.000 đồng mỗi kỳ. Giả sử ngân sách giữ nguyên, lãi suất bằng 0 và kỳ hiện tại chưa góp thêm.

| Lựa chọn | Hai kỳ tới | Hệ quả đối với mục tiêu du lịch | Kết quả |
|---|---|---|---|
| Giữ mức góp du lịch | Góp 1 triệu cho du lịch, quỹ còn thiếu 1 triệu | Dự kiến đạt sau 6 kỳ | Đạt |
| Cho phép giảm góp du lịch để bù quỹ trước | Bù đủ 1 triệu, du lịch nhận 0 đồng trong hai kỳ này | Dự kiến đạt sau 8 kỳ | Đạt |
| Giữ thêm một mục tiêu học tập | Mức góp học tập giữ nguyên, phần điều chỉnh chỉ đến từ mục tiêu được chọn | Khoản bù cuối dừng ở đúng số thiếu | Đạt |
| Ngân sách giảm hoặc bằng 0 | Hiện chênh lệch so với cam kết. Khi không có nguồn bù, mốc hoàn tất để trống | Tránh hứa một ngày hoàn thành thiếu căn cứ | Đạt |

**6/6 ca** trong nhóm `test_shared`. Hai lựa chọn dùng chung ngân sách. Giao diện hiển thị cả tác động kỳ hiện tại lẫn dự báo từ kỳ tới. Các phương án tương lai là mô phỏng. Xác nhận trên phiếu thực hiện khoản chi trong sandbox. Khoản góp quỹ thực sự chạy qua dịch vụ thực hiện kế hoạch mới được tính vào số đã bù.

## 4. Khi dữ liệu thay đổi hoặc gặp tình huống mới

| Phép thử | Tiêu chí đối chiếu | Kết quả |
|---|---|---|
| 48 tổ hợp lịch và điều kiện nguồn | Thay ngày lương, hạn hóa đơn, số dư ví, sàn ví và quyền dùng quỹ. Bộ đối chứng thử từng cách chia tiền rồi phát lại giao dịch theo ngày. Kiểm tra cả tính khả thi và số tiền quỹ tối thiểu. | 48/48 |
| Câu tiếng Việt và bằng chứng trích xuất | “Ba triệu rưỡi”, cắt cụt “3 triệu rưỡi”, nhầm “2 triệu” trong “12 triệu”, số tự sinh, ngày không hợp lệ, khoản đã trả, nhiều số tiền, định danh cá nhân. Dùng phản hồi mô hình giả lập và giả lập mất kết nối. | 7/7 |
| API và sổ cái trên SQLite có migration thật | Khôi phục theo phiên, sửa phiên bản, dữ liệu cũ, xác nhận đồng thời, hoàn tác khi lỗi giữa hai giao dịch, hai sự cố dùng chung ngân sách, bù thực tế khi gửi lại lệnh, hóa đơn đã xóa và thu hồi quyền đọc sao kê. | 11/11 |
| Trình duyệt Chrome, khung nhìn 390 × 844 | Nhập khoản chi → xem trước → tải lại → xác nhận → xem biên nhận → tải lại. Kiểm tra không tràn ngang và không còn nút trả lại trên phiếu đã ghi. Dùng API và SQLite cục bộ. | Đạt |
| Hồi quy | Toàn bộ backend. Frontend chạy kiểm tra kiểu, lint, 5 ca thử gửi lại yêu cầu và build production bằng webpack. | Xem tổng kết bên dưới |

Bộ đối chứng 48 ca đo khả năng tính đúng khi điều kiện thay đổi. Bộ 7 ca đo khả năng lọc dữ kiện và xử lý lỗi nhà cung cấp. Phiên kiểm tra mô hình trực tiếp gặp `ConnectError`. Chưa có kết quả đánh giá độ hiểu lời kể trên hội thoại kín hoặc thời gian hoàn thành tác vụ của người dùng phỏng vấn. Kế hoạch thử độc lập đã nêu ở mục 6 của [thiết kế](09_THIET_KE_AI_DIEU_CHINH_DONG_TIEN.md).

## Phạm vi triển khai và tái lập

- Tái sử dụng lịch dòng tiền, mục tiêu đang hoạt động, khóa phiên, sổ cái kép và dịch vụ thực hiện kế hoạch. Phần xây mới gồm phiếu chi có phiên bản, bộ tính nguồn theo ngày, mô phỏng bù quỹ trên một ngân sách, ghi nhận bù theo giao dịch và màn hình quyết định.
- Tổng cộng **87 ca mới**, gồm 21 ca nghiệp vụ, 55 ca thích ứng và 11 ca tích hợp. Toàn bộ backend **945 ca đạt**. Frontend đạt kiểm tra kiểu, lint, 5/5 ca gửi lại và build.
- Chạy lại từ thư mục backend với môi trường Python của dự án bằng `python -m pytest -q tests/test_expense_decision.py tests/test_expense_adaptation.py tests/test_expense_cases_http.py`. Để kiểm toàn bộ backend dùng `python -m pytest -q`. Trong frontend chạy `npm run typecheck`, `npm run lint`, `npm run test:sandbox-retry` và `npm run build -- --webpack`.
- Migration `0006_expense_cases` cần áp dụng trước khi dùng tính năng với database hiện có. Đã chạy migration trên SQLite thử nghiệm. PostgreSQL và triển khai production chưa được kiểm chứng trong lần này.
- Phiên bản này cho phép xem thử ngày tương lai trong kỳ có lịch. Chỉ ghi chi vào ngày hiện tại của sandbox, sau khi đối chiếu lại dữ liệu. Nguồn thực thi gồm ví và phần quỹ dự phòng đủ điều kiện. Người dùng có thể sửa điều kiện và tính lại. Việc học sở thích dài hạn, tự điều chỉnh kế hoạch đã lưu và phản hồi nhiều lượt bằng lời kể tự do còn ngoài phạm vi bản đã kiểm thử.
