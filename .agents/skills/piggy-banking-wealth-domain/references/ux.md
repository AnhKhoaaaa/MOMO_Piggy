# Trải nghiệm tài chính bằng tiếng Việt

Đặt thông tin giúp người dùng ra quyết định ở nơi hành động. Mỗi màn hình phải trả lời được người dùng đang xem số nào, hành động tiếp theo ảnh hưởng đến tiền nào và họ sửa ở đâu nếu đầu vào sai.

| Trạng thái | Hiển thị và hành động |
|---|---|
| Xin đọc giao dịch | Nói dữ liệu lấy từ đâu, kỳ thu thập và dùng để làm gì. Hiện hai đường rõ ràng “Cho phép phân tích giao dịch” và “Tự nhập thu chi”. Khi xem dữ liệu mẫu, gắn “Dữ liệu mô phỏng” ngay ở nguồn và số dư. |
| Ước tính còn thiếu | Hiện thời gian quan sát, nguồn, lần cập nhật và khoản chưa xác định ảnh hưởng lớn. Cho sửa giao dịch hoặc nhập lại thu chi. Dùng “Chưa đủ dữ liệu để ước tính” nếu thiếu dữ liệu và “Khoản dư kỳ này là 0 đ” nếu đã tính được 0. |
| Mục tiêu | Xác nhận số tiền, thời điểm cần dùng, vốn đã dành riêng và ưu tiên. Hỏi một biến có ảnh hưởng lớn mỗi lượt. Với mức tham khảo, nêu căn cứ và cho nhập giá trị khác. |
| Lộ trình | Đặt “Cần góp để đạt mục tiêu” cạnh “Dự định góp theo khả năng”, thêm “Đã góp” nếu có bút toán. Khi nhiều mục tiêu, cho biết khoản nào đang được ưu tiên và mục tiêu nào đang thiếu. |
| Thử thay đổi | Gắn nhãn “Bản xem trước”. Hiện delta so với kế hoạch đang lưu. Khi người dùng chỉnh nhanh, bỏ response cũ nếu khác input hiện tại. Nút “Lưu kế hoạch” và “Thử góp kỳ đầu” là các hành động khác nhau. |
| Vượt khả năng | Hiện thiếu bao nhiêu, đơn vị theo kỳ, và gợi ý Core đã kiểm chứng. Mỗi lựa chọn nêu điều phải đổi, ảnh hưởng đến ngày đạt hoặc số tiền và ảnh hưởng đến mục tiêu khác nếu có. Cho giữ kế hoạch hiện tại hoặc chỉnh tay. |
| Xem lại và xác nhận | Hiện “Ví mô phỏng”, số trích, nguồn, từng giỏ, thời điểm “chỉ kỳ đầu”, số dư dự kiến sau giao dịch nếu dữ liệu cho phép. Cho quay lại sửa. CTA nêu tác động, ví dụ “Xác nhận trích 500.000 đ từ ví mô phỏng”. |
| Đang gửi hoặc mất kết nối | Khi chưa có kết quả đáng tin, dùng “Đang kiểm tra kết quả”. Tải trạng thái hoặc thử lại cùng bản nháp. Nếu kế hoạch đã đổi trước khi thực thi, hiện lý do và mở lại bước xem chi tiết. |
| Đã ghi sổ | Hiện nguồn/đích, tiền đã chuyển, số dư sau, thời gian, mã tham chiếu và trạng thái. Gọi là “Đã góp kỳ đầu trên ví mô phỏng”. Chỉ điều chỉnh tiến độ từ số đã ghi sổ hoặc số liệu thực tế được xác thực. |

## Biểu đồ và câu chữ

- Tách giá trị đã có khỏi các mốc tương lai, đánh dấu hôm nay và hạn mục tiêu. Tại một mốc, cung cấp cùng phạm vi số và đơn vị cho “Vốn ban đầu”, “Tổng tiền gốc đã/dự kiến góp”, “Giá trị ước tính”, “Tăng/giảm so với gốc” và “Kịch bản bất lợi” theo dữ liệu hiện có. Nếu bao gồm vốn ban đầu trong tổng gốc, ghi rõ. Dùng các dự phóng của cùng phiên bản và ngày tính.
- Đặt giả định thay đổi kết quả cạnh biểu đồ hoặc trong phần “Xem cách Piggy tính” có thể mở từ đó. Nêu kỳ góp, cơ sở lợi suất, phạm vi phí/thuế, điều kiện rút và nguồn. Ví dụ “Sau 36 tháng, tổng gốc dự kiến 72 triệu đồng. Giá trị ước tính 81,4 triệu đồng theo giả định mô phỏng.” Dùng “tăng/giảm” cho phần có thể âm và giữ nguyên dấu. Mô tả rủi ro tại chỗ người dùng so sánh sản phẩm, kể cả trên di động.
- Dùng số liệu dạng văn bản hoặc bảng có thể đọc bằng bàn phím và trình đọc màn hình. Đừng để màu, tooltip hover hoặc chuyển động là tín hiệu duy nhất cho kịch bản, lỗi hay trạng thái. Dùng nhãn và ký hiệu/kiểu nét riêng. Giữ thông báo xử lý và kết quả đến được công nghệ hỗ trợ. Dùng định dạng tiền Việt nhất quán và trình bày tiền đầy đủ trên màn xác nhận.
- Dùng “Thu nhập ổn định ước tính”, “Chi phí cố định”, “Chi tiêu sinh hoạt trung bình”, “Khoản dư an toàn mỗi tháng”, “Còn có thể góp kỳ này”, “Số dư khả dụng của ví”, “Mức độ chấp nhận rủi ro”. Dùng “Bản nháp góp tiền” cho thao tác mô phỏng. Giữ từ “tiền gửi” cho sản phẩm tiền gửi đã xác minh. Dùng “Thời gian dự kiến tiền về” cho thanh khoản và giải thích ngày làm việc nếu áp dụng.
- Sau biến cố, cho thấy khoản nào đổi và ứng xử kế tiếp. Ví dụ “Khoản sửa xe làm giảm số tiền có thể góp tháng này. Bạn có thể tạm hoãn kỳ này hoặc xem mức góp mới.” Khi hiện kế hoạch gốc và bản điều chỉnh, giữ cùng mục tiêu, mốc và phạm vi để chênh lệch có ý nghĩa.

Thử trên luồng phục vụ người dùng. Từ chối đọc dữ liệu vẫn lập được kế hoạch khi nhập tay. Một người chỉ đọc thẻ tóm tắt phân biệt được số đã góp và số dự phóng. Sau timeout, tải lại vẫn xác định được kỳ góp đã ghi sổ hay đang kiểm tra. Bàn phím có thể xem, sửa và xác nhận số tiền. Các quy tắc trình bày tham chiếu chuẩn quốc tế. [W3C WCAG 2.2, SC 3.3.4](https://www.w3.org/WAI/WCAG22/Understanding/error-prevention-legal-financial-data.html), [FCA, Risk Warnings for Mainstream Investments](https://www.fca.org.uk/firms/risk-warnings-mainstream-investments).
