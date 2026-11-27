# Sổ cái và thực thi kỳ góp

## Ranh giới trạng thái

- **Bản xem trước và kế hoạch đã lưu** ghi giả định và phân bổ dự kiến. **Bản nháp giao dịch** cố định nguồn, đích, số tiền, kế hoạch và phiên bản chờ người dùng duyệt. **Biên nhận giao dịch** phản ánh bút toán đã commit. Khi liệt kê tiến độ, tách số dư theo mục tiêu, khoản dự kiến và khoản đã góp. Hũ dùng chung cần attribution theo mục tiêu từ kế hoạch đã thực thi hoặc sổ phụ có thể đối soát.
- Sau khi xác nhận, server đọc bản nháp đã lưu theo session, plan và draft ID. So với phiên bản và payload gốc, kiểm tra tính hiệu lực của policy, dòng tiền hiện tại, mức bảo vệ quỹ khẩn cấp, lệnh tối thiểu và số dư khả dụng đủ cho toàn bộ giao dịch. Nếu có thay đổi ảnh hưởng số tiền hoặc đích, trả xung đột và cho xem lại trước khi xác nhận mới.
- Piggy chỉ thực thi **kỳ đầu** trong sandbox. CTA, biên nhận và trạng thái phải phản ánh phạm vi đó. Giá trị định kỳ trong kế hoạch không phải ủy quyền tự động trích các kỳ sau.

## Tính nguyên tử, bất biến và đối soát

1. Trong một DB, giữ khóa theo session và khóa nguồn số dư hoặc dùng cơ chế cập nhật nguyên tử tương đương. Kiểm tra lại điều kiện sau khi khóa. Trừ ví, cộng từng hũ, ghi cặp DEBIT/CREDIT cân bằng theo giao dịch và tiền tệ, attribution, audit, biên nhận và trạng thái draft/plan trong cùng transaction. Một phần thất bại thì rollback cả nhóm. Đọc receipt sau commit để báo đã ghi sổ.
2. Giữ các bút toán đã ghi dưới dạng bất biến. Khi cần đảo giao dịch, thêm bút toán bù với liên kết tới giao dịch gốc, lý do và tác nhân, đồng thời đối soát số dư và tiến độ. Dấu DEBIT/CREDIT tuân theo chart of accounts, còn cách UI diễn đạt “ví giảm, hũ tăng” lấy từ ảnh hưởng thực tế lên từng tài khoản.
3. Ràng buộc khóa chống trùng theo phạm vi nghiệp vụ và payload đã duyệt. Lặp lại cùng operation sau timeout phải trả biên nhận cũ khi đã commit. Cùng khóa nhưng nguồn, đích hoặc số tiền khác phải báo xung đột. Nếu hai draft khác nhau gửi đồng thời cho cùng kỳ, chỉ được ghi sổ kỳ đó một lần. Khóa hiện tại `plan:{plan_id}:{product_id}` dựa vào giả định chỉ có một kỳ/plan và mỗi sản phẩm xuất hiện một lần. Nếu thiết kế nhiều kỳ trong task khác, định danh từng kỳ và từng dòng hợp lệ rồi kiểm tra tương thích dữ liệu cũ.
4. Tính tiến độ “đã góp” từ giao dịch đã ghi sổ có attribution. Kiểm tra số dư hũ bằng tổng bút toán hoặc snapshot đã đối soát. “Có thể dùng” là số dư khả dụng tại thời điểm đọc, còn số dư sau trong biên nhận là snapshot lúc thực hiện. Nếu có nhiều câu lệnh hoặc service tạo biến động, tất cả đường ghi cần dùng đồng bộ cơ chế bảo vệ số dư.
5. Nếu thiết kế tích hợp bên ngoài về sau, sự cố mạng có thể xảy ra sau khi đối tác nhận lệnh. Mô hình hóa trạng thái chưa rõ hoặc đang chờ, mã tham chiếu, đối soát và thao tác bù theo hợp đồng đối tác. DB transaction cục bộ chỉ bao phủ phần ghi trong DB đó. [TigerBeetle, Transfer và tính bất biến](https://docs.tigerbeetle.com/reference/transfer/), [Two-Phase Transfers](https://docs.tigerbeetle.com/coding/two-phase-transfers/).

## Bám hợp đồng và kiểm thử

[ExecutionService](../../../../backend/app/services/execution_service.py) hiện yêu cầu `confirm: true` kiểu Boolean nghiêm ngặt, dùng bản nháp theo session, kiểm tra phiên bản/policy và trả lại receipt cho **cùng bản nháp đã thực thi**. Draft khác của kế hoạch đã thực thi có thể bị từ chối. [LedgerService](../../../../backend/app/services/ledger_service.py) là điểm ghi cặp bút toán. Giữ trách nhiệm commit/rollback ở ranh giới request hoặc unit of work hiện tại. Kiểm tra cả đường đi qua [router](../../../../backend/app/api/routes/planner.py), nhất là khi thay đổi draft, execute hoặc state.

- Hai lần xác nhận một draft, trong đó response đầu bị mất sau commit. Kỳ đầu chỉ ghi một lần, lần thử lại nhận đúng transaction IDs và receipt cũ.
- Hai draft cho cùng một kỳ được xác nhận đồng thời. Chỉ một nhóm chuyển thành công. Số dư nguồn giảm đúng bằng tổng tiền chuyển của nhóm đó.
- Giả lập lỗi ghi hũ thứ hai sau khi đã ghi hũ đầu trong transaction. Đối chiếu bút toán, số dư, biên nhận và tiến độ với snapshot trước request.
- Plan đổi sau khi người dùng xem draft, hoặc ví đã bị giao dịch khác làm giảm số dư. Request phải chặn trước khi có bút toán và UI có thể phục hồi với trạng thái được tải lại.
