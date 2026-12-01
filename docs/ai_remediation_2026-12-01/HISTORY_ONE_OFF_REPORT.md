# Chi một lần trên nguồn lịch sử giao dịch — 01/12/2026

Đã nối phân loại khoản chi một lần của nguồn lịch sử vào cùng lịch góp hai giai đoạn dùng cho nguồn nhập tay. Có thể đánh dấu ngay khi ghi giao dịch mới, hoặc chọn và xác nhận một giao dịch đã có trong lịch sử. Phân loại lại chỉ thay cách tính dòng tiền, không ghi thêm giao dịch, không trừ tiền ví và không tự lưu kế hoạch mới.

## Cách tính có thể đối chiếu

1. Giữ nguyên giao dịch và ngày phát sinh. Phân loại chi một lần gắn với mã giao dịch thuộc phiên và nguồn lịch sử đang dùng; không học thành quy tắc áp dụng cho mọi giao dịch giống tên hoặc số tiền.
2. Loại các khoản đã xác nhận là chi một lần khỏi trung bình chi cố định, chi biến đổi, gợi ý cắt chi định kỳ và dấu hiệu chi quá mức. Một tháng chỉ có khoản chi một lần không tự tạo thêm tháng thu nhập bằng 0 hay làm loãng mẫu số tính chi định kỳ.
3. Tính khoản dư định kỳ từ thu nhập ổn định trừ chi cố định và chi biến đổi đã làm sạch. Chỉ trừ toàn bộ chi một lần có ngày thuộc tháng hiện tại khỏi khoản dư tháng này. Khoản chi của tháng trước không bị thu lại trong tháng này.
4. Trừ các khoản đã góp khỏi cả khả năng góp và hạn mức góp còn lại của tháng, kể cả khi việc phân loại khoản chi chưa hoàn tất. Tiền đã góp vẫn được ghi nhận một lần trong vốn của mục tiêu.
5. Tính riêng khoản góp tháng này và các tháng sau, với ngân sách định kỳ đã xác minh và hạn mức được chọn. Core kiểm tra khả năng đạt từng mục tiêu tại hạn cuối theo lợi suất giả định, mức mua tối thiểu và chính sách rủi ro/quỹ khẩn cấp.
6. Với mục tiêu được bảo vệ, không tự giảm số tiền hoặc dời thời hạn. Nếu dữ liệu không cho phép bảo vệ mục tiêu trong ngân sách, báo rõ hạn chế và chờ lựa chọn; không dùng nguồn tiền chưa có để đánh dấu phương án khả thi.
7. Bản lưu có nguồn dữ liệu, danh sách giao dịch đã loại khỏi chi định kỳ, tổng chi một lần tháng hiện tại và tiền chỉ đang tính giả định. Có thể truy ngược giao dịch để đối chiếu, thay vì chỉ thấy một kết quả tổng hợp.

Ví dụ khoản phát sinh 3 triệu trong cửa sổ ba tháng: trước khi được xác nhận là chi một lần, khoản này có thể làm tăng bình quân chi biến đổi 1 triệu/tháng. Sau khi xác nhận, chi định kỳ không tăng 1 triệu mãi; tháng phát sinh chịu đủ 3 triệu và các tháng sau trở về mức thu chi định kỳ.

## Chống tính trùng

| Trường hợp | Hành vi đã kiểm tra |
|---|---|
| Làm mới dòng tiền nhiều lần | Không ghi thêm chi; số tiền một lần không cộng dồn theo số lần xem |
| Gửi lại cùng mã yêu cầu giao dịch | Trả về cùng giao dịch, không trừ ví, không cộng số chi hoặc ghi thêm sự kiện giao dịch |
| Dùng lại mã yêu cầu với nội dung khác | Từ chối trước khi ghi tiền |
| Hai giao dịch thật cùng số tiền và nội dung | Vẫn tính riêng theo hai mã giao dịch; không tự gộp |
| Đánh dấu lại cùng khoản chi | Giữ nguyên kết quả; không tạo thêm sự kiện xác nhận khi phân loại không đổi |
| Bỏ đánh dấu chi một lần | Đưa giao dịch trở lại phép tính bình quân; không hoàn tiền hoặc ghi giao dịch đối ứng |
| Chuyển tháng | Khoản chi cũ vẫn bị loại khỏi chi định kỳ nhưng không tiếp tục trừ vào tháng mới |
| Giao dịch của phiên khác, nguồn cũ, tiền vào hoặc chuyển nội bộ | Không cho phân loại như khoản chi một lần của nguồn hiện tại |
| Chưa xác nhận hoặc đã thu hồi quyền đọc lịch sử | Không áp dụng phân loại |
| Đã góp kỳ đầu, chưa phân loại khoản chi | Không đề xuất thu lại kỳ góp đã thực hiện hoặc vượt hạn mức góp tháng |

Mã gửi lại được giao diện giữ qua lần thử lại của cùng nội dung. Khách gọi API trực tiếp cần gửi cùng `request_id` khi thử lại cùng một thao tác. Không suy đoán trùng lặp chỉ từ số tiền hoặc nội dung giao dịch.

## Kết quả demo đầy đủ

Dùng lịch sử mô phỏng Tuấn Kiệt: thu nhập ổn định 26 triệu, chi cố định 9 triệu, chi biến đổi 7 triệu và khoản dư định kỳ 10 triệu/tháng. AI nhận hai mục tiêu bằng ngôn ngữ tự nhiên; người dùng chọn bảo vệ đi Nhật và xác nhận tăng mức dành dụm từ 8 lên 9,4 triệu/tháng trong khoản dư có thật.

| Bước | Kết quả |
|---|---|
| Góp kỳ đầu 9,4 triệu | Ví từ 20 triệu còn 10,6 triệu; gửi lại phiếu không trừ thêm |
| Chat báo chi phát sinh 3 triệu, giữ mục tiêu đi Nhật | Tính giả định, chưa ghi sổ hoặc đổi kế hoạch |
| Ghi chi một lần hoặc phân loại lại khoản đã ghi | Ví còn 7,6 triệu, chỉ có một khoản chi 3 triệu |
| Dòng tiền sau phân loại | Chi biến đổi định kỳ vẫn 7 triệu; khoản dư tháng này 7 triệu; khoản dư định kỳ 10 triệu |
| Góp thêm tháng này | 0 đồng vì đã góp đủ hạn mức 9,4 triệu; không tạo lệnh 0 đồng |
| Từ tháng sau | Đi Nhật 3,8 triệu/tháng và mua nhà 5,6 triệu/tháng, tổng 9,4 triệu |
| Mục tiêu | Giữ đi Nhật 50 triệu/13 kỳ và mua nhà 400 triệu/60 kỳ theo giả định lợi suất; không dời mua nhà thành 84 kỳ vì khoản chi một lần |
| Xác nhận kế hoạch điều chỉnh | Tạo phiên bản mới; ví vẫn 7,6 triệu; chưa có giao dịch góp tiếp |

Kết quả dự phóng có phần lợi suất giả định, không bảo đảm số tiền nhận được. Các khoản đã góp được ghi nhận theo giá gốc; chưa mô phỏng biến động giá thực tế.

## Kiểm thử và bằng chứng

**Kết quả cuối:** 843 kiểm thử backend đạt, gồm 31 ca mới cho nguồn lịch sử. Frontend qua lint và build. Ba lượt với model thật gpt-5.4-mini đều đạt; dấu nhận diện mã app trong cả ba khớp mã tại máy.

Xem [HISTORY_ONE_OFF_VALIDATION.json](HISTORY_ONE_OFF_VALIDATION.json) để biết kết quả cuối, số kiểm thử, log và dấu nhận diện mã. [history_source_manifest.json](history_source_manifest.json) nhận diện các tệp app, kiểm thử, giao diện và cấu hình trong bản tại máy.

Các bản ghi model thật của bản cuối:

- [Ghi mới khoản chi một lần trên lịch sử](history_direct_release_flow.json): 14 bước, gồm kiểm tra gửi lại giao dịch.
- [Phân loại lại khoản chi đã ghi](history_reclassify_release_flow.json): 15 bước, dùng cách diễn đạt biến cố khác.
- [Kiểm tra hồi quy nguồn nhập tay](history_manual_release_flow.json): 14 bước.

Dữ liệu và cơ sở dữ liệu của các lượt chạy được cách ly, không sử dụng hoặc sửa tài khoản tài chính thật. Các artifact có tên `history_*_flow.json` khác được giữ làm lịch sử trong quá trình sửa; dấu nhận diện mã bên trong phân biệt với ba bản cuối nêu trên.

## Cách dùng trên giao diện

Ở **Dòng tiền**, nguồn lịch sử có danh sách khoản chi trong cửa sổ phân tích. Chọn đúng ngày, số tiền và nội dung, bấm **Đánh dấu chi một lần**, rồi xác nhận. Nếu khoản chi chưa có, ghi giao dịch mô phỏng và chọn **Khoản chi này chỉ phát sinh một lần, không đưa vào chi định kỳ**. Sau khi hệ thống tính lại, kiểm tra mục tiêu được bảo vệ, mức góp tháng này và từ tháng sau, chọn phương án rồi xác nhận lưu riêng.

## Phạm vi còn giới hạn

- Phân loại chi một lần cần xác nhận gắn với đúng giao dịch. Hệ thống chưa tự quyết định loại một khoản khỏi chi định kỳ chỉ từ suy đoán của AI hoặc từ khóa trong mô tả.
- Cửa sổ phân tích vẫn theo cấu hình lịch sử hiện tại; endpoint chỉ nhận giao dịch thuộc nguồn, phiên và cửa sổ đang được phép đọc. Không suy diễn các khoản chi đã ngoài cửa sổ thành chi mới.
- Lịch góp tương lai là kế hoạch và dự phóng; chưa tự động trích tiền định kỳ. Kế hoạch và giao dịch sandbox vẫn cần xác nhận riêng.
- Luồng đã kiểm tra qua API và model thật. Kiểm tra frontend gồm lint/build; chưa xác minh thao tác giao diện trực tiếp bằng trình duyệt trong đợt này.
- Đây chưa phải nghiệm thu mọi yêu cầu AI tổng quát hay kiểm thử khả năng hiểu của người dùng thật. Các lỗi ngữ nghĩa ngoài luồng này vẫn cần đánh giá riêng.
- Mã nằm tại máy trên nhánh feat/ui-core-integration; lượt này chưa push hoặc cập nhật bản deploy công khai.
