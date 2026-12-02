# Nghiệm thu luồng Piggy qua hai kỳ

Chạy ngày 03/12/2026 trên nhánh `feat/authoritative-turn-context`, với hồ sơ Tuấn Kiệt, ví sandbox 20.000.000 ₫ và quỹ dự phòng ban đầu 45.000.000 ₫. Kịch bản dùng Chrome cho thao tác phân loại, lập phiếu, xác nhận và sang kỳ. Các lượt chat gửi qua API đang chạy với model thật. Số dư dưới đây lấy từ trạng thái backend sau khi xác nhận.

## Kỳ 1 · Phân loại và lập kế hoạch

1. Mở Dòng tiền. Hai giao dịch đang chờ là 4.000.000 ₫ và 1.200.000 ₫. Mở trực tiếp màn Kế hoạch vẫn quay về yêu cầu phân loại. API lập kế hoạch trả HTTP 409.
2. Chọn “Chi khác” cho từng giao dịch. Còn một giao dịch thì vẫn bị chặn. Sau giao dịch thứ hai, mức góp an toàn là 10.400.000 ₫. Thu nhập 26.000.000 ₫ trừ chi cố định 9.115.000 ₫ và chi biến đổi trung bình 6.432.500 ₫ cho ra 10.452.500 ₫ trước khi làm tròn.
3. Yêu cầu “Mình muốn dành 24 triệu để đi Nhật trong 12 tháng và 400 triệu để mua nhà trong 60 tháng. Ưu tiên đi Nhật.” Xem và lưu kế hoạch. Mức góp cơ sở là 1.950.000 ₫ và 5.300.000 ₫. Còn 3.150.000 ₫ có thể phân bổ.

Ba lần chạy độc lập cùng xuất phát từ ví 20.000.000 ₫. Các cột là số tiền đã góp sau khi xác nhận.

| Cách dùng khoản dư | Đi Nhật | Mua nhà | Học phí | Góp thêm vào quỹ khẩn cấp | Ví cuối kỳ |
|---|---:|---:|---:|---:|---:|
| Giữ mặc định | 1.950.000 | 5.300.000 | — | 3.150.000 | 9.600.000 |
| Đẩy nhanh hai mục tiêu | 3.525.000 | 6.875.000 | — | 0 | 9.600.000 |
| Thêm học phí 12 triệu trong 12 tháng, giữ mặc định cho phần còn lại | 1.950.000 | 5.300.000 | 1.000.000 | 2.150.000 | 9.600.000 |

Lập hoặc lưu kế hoạch chưa trích tiền. Ở nhánh đẩy nhanh, mỗi mục tiêu nhận thêm đúng 1.575.000 ₫. Ba cách hỏi qua chat về việc chia đều cho kết quả khớp nhau, với cùng số tiền. Nếu tiếp tục góp mức tăng tốc mỗi tháng với lợi suất giả định, kết quả dự kiến là 7 tháng cho chuyến đi và 49 tháng cho mục tiêu mua nhà. Ở nhánh mặc định, số dư quỹ dự phòng lên 48.150.000 ₫.

## Kỳ 2 · Đối chiếu sổ và xử lý khoản chi phát sinh

Tiếp tục từ nhánh mặc định. Nhấn **Sang kỳ 2**. Hệ thống ghi ba giao dịch mô phỏng riêng cho thu nhập, chi cố định và chi biến đổi.

| Thao tác | Biến động ví | Số dư ví |
|---|---:|---:|
| Bắt đầu | — | 9.600.000 |
| Thu nhập | +26.000.000 | 35.600.000 |
| Chi cố định | −9.115.000 | 26.485.000 |
| Chi sinh hoạt | −6.432.500 | 20.052.500 |
| Ghi khoản sửa xe một lần | −5.000.000 | 15.052.500 |
| Xác nhận phiếu góp đã điều chỉnh | −5.400.000 | 9.652.500 |

Hỏi “Sau khoản sửa xe vừa rồi, trong kỳ này mình còn góp được bao nhiêu? Ưu tiên giữ khoản đi Nhật.” Piggy dùng giao dịch vừa ghi, giữ 1.950.000 ₫ cho chuyến đi và hạ mức góp mua nhà từ 5.300.000 ₫ xuống 3.450.000 ₫ riêng kỳ này. Sau hai kỳ, tổng đã góp cho Nhật là 3.900.000 ₫, cho nhà là 8.750.000 ₫.

## Kiểm tra dự phóng và chạy lại

Trong phiên riêng, lập mục tiêu mua nhà 400 triệu trong 5 năm và hỏi số tiền nếu thị trường bất lợi ở cuối năm thứ 5. Piggy đọc đúng tháng 60 của bản xem thử. Kịch bản cơ sở đạt 403.972.885 ₫. Kịch bản bất lợi đạt 358.727.922 ₫, còn thiếu 41.272.078 ₫.

Từ thư mục `backend`, chạy `python -m pytest -q tests/test_demo_period_surplus.py`. Bộ test kiểm tra việc chặn qua API, thêm mục tiêu, tăng tốc, phân bổ mặc định, lựa chọn bỏ trích quỹ, chia số lẻ hoặc gần đủ mục tiêu, xác nhận lặp và góp tiếp sau biến cố.
