> Báo cáo lịch sử trước bản sửa lịch góp hai giai đoạn. Xem [báo cáo cập nhật](PERIOD_FUNDING_REPORT.md) cho hành vi và giới hạn hiện tại.

# Luồng demo MVP sau cập nhật – 01/12/2026

Đã nối luồng trong ba ảnh thành một chuỗi có kiểm chứng: dòng tiền → hai mục tiêu → phương án đánh đổi → xác nhận và thực thi sandbox → giao dịch mới → đề xuất bảo vệ mục tiêu ưu tiên → xác nhận phiên bản mới.

**Kết quả:** 761 kiểm thử backend đạt; frontend qua lint và build/TypeScript. Ba lượt với model thật gpt-5.4-mini, gồm một cách diễn đạt khác của biến cố, đều qua 13 bước. Đây là kiểm thử API với dữ liệu tổng hợp và cơ sở dữ liệu cách ly, không phải xác nhận toàn bộ AI đã hoàn thiện hay người dùng thật đã hiểu UI.

## Năm bước theo yêu cầu

| Bước | Đã nối / đã kiểm tra |
|---|---|
| Hiểu dòng tiền | Dùng dữ liệu được cho phép hoặc số nhập tay; hiện khoản chưa phân loại. Số dư quỹ chỉ được dùng khi có quyền. Màn nhập tay có lựa chọn rõ về việc dùng số dư quỹ mô phỏng |
| Hiểu một/hai mục tiêu | Gắn nguồn cho tiền mục tiêu và thời hạn. AI chọn loại mốc thời gian; backend quy đổi. Ở ngày 01/12/2026: 50 triệu đi Nhật cuối năm sau → 13 kỳ góp cuối tháng; 400 triệu mua nhà trong 5 năm → 60 kỳ |
| Tạo phương án khả thi | So sánh kéo dài mục tiêu không được bảo vệ, giảm số tiền mục tiêu đó, hoặc tăng ngân sách. Nếu tiền dư hiện có đủ thì phải xác nhận phân bổ thêm; nếu cần nguồn chưa có thì phương án bị khóa và ghi là có điều kiện |
| Mô phỏng thực thi | Lưu lựa chọn thành phiên bản mới; tạo phiếu góp; xác nhận giao dịch riêng. Gửi lại cùng phiếu không trừ tiền lần thứ hai |
| Theo dõi và điều chỉnh | Ghi giao dịch sandbox tự tạo review mới. Khóa đủ mức cần cho mục tiêu được bảo vệ trước khi phân bổ phần còn lại, không chỉ tăng trọng số. So sánh số cũ/mới và chờ xác nhận, không tự ghi đè kế hoạch |

## Bằng chứng chạy thật

Ba artifact: mvp_full_flow_a.json, mvp_full_flow_b.json, mvp_full_flow_c.json. Cả ba cùng hash mã app đang kiểm định; kết quả/kiểm tra bổ sung nằm trong MVP_FLOW_VALIDATION.json. Mã, tests và frontend được nhận diện trong mvp_source_manifest.json.

Mỗi lượt thực hiện:

1. Tạo hồ sơ mô phỏng Tuấn Kiệt; nhập thu nhập 26 triệu, chi cố định 9 triệu, chi biến đổi 7 triệu, với quyền đọc số dư quỹ đã có.
2. Gửi câu trong ảnh: “Mình muốn có 50 triệu đi Nhật vào cuối năm sau và tích lũy 400 triệu trong 5 năm để mua nhà.” Đặt ngân sách góp thử 8 triệu/tháng.
3. Kiểm tra hai goal đúng tên, tiền và hạn. Lập ba phương án, bảo vệ Nhật. Chọn tăng ngân sách trong khoản dư đã có để giữ cả hai mục tiêu, rồi xác nhận.
4. Tạo phiếu và xác nhận góp sandbox 9,4 triệu; ví từ 20 triệu còn 10,6 triệu. Gửi lại cùng phiếu cho cùng receipt, không ghi lần hai.
5. Gửi biến cố “Tháng này mình phát sinh thêm 3 triệu tiền chi tiêu. Đừng làm ảnh hưởng mục tiêu đi Nhật nhé.” Một lượt dùng cách nói sửa xe/giữ nguyên mục tiêu. Chat chỉ tính giả định, chưa ghi chi hoặc đổi kế hoạch.
6. Ghi khoản chi 3 triệu qua thao tác sandbox. Ví còn 7,6 triệu; trong cấu hình nhập tay này, khoản dư tháng hiện tại còn 7 triệu. Review được tính tự động từ giao dịch.
7. Kiểm tra mọi lựa chọn được phép đều giữ Nhật 50 triệu/13 tháng. Chọn phương án điều chỉnh nhà, xác nhận phiên bản mới. Ví vẫn 7,6 triệu vì lưu kế hoạch không phải chuyển tiền.

Ví dụ nhà 400 triệu/84 tháng trong dữ liệu này là **kịch bản ngân sách 7 triệu/tháng duy trì**, không phải kết luận khoản chi một lần 3 triệu bắt buộc làm lùi nhà 24 tháng. Giới hạn bên dưới được nêu rõ trong UI.

## Các chặn đã kiểm tra

- Chưa xác nhận thì không áp dụng phương án.
- Không xác nhận được phương án đòi nguồn tiền chưa được kiểm chứng.
- Đổi dòng tiền, giới hạn rủi ro, ưu tiên, ngày tính hoặc phiên bản làm review cũ hết hiệu lực.
- Không dùng ID goal của phiên khác để tác động giao dịch.
- Thiếu ngân sách bảo vệ goal thì báo không thể đáp ứng, không tự giảm tiền/dời hạn goal đó.
- Khoản đã góp được tính một lần theo giá gốc, không cộng lại mỗi lần lưu phiên bản.
- Kế hoạch hết hạn cần làm rõ không khiến một giao dịch chi hợp lệ bị mất; review cũ được hủy.
- Thiếu thời hạn không được lấy tiền mục tiêu chia mức góp để bịa 21 tháng; hỏi đúng hạn, giữ tiền mục tiêu đã có nguồn.
- Chu kỳ góp và độ dài chuyến đi không tự trở thành thời hạn tiết kiệm.
- Mốc cuối năm, ngày lịch được hỗ trợ, tháng bằng chữ và kế thừa qua năm mới có kiểm thử. Dạng lịch chưa xác minh được sẽ hỏi lại, không tự nhận đã hiểu mọi ngày lễ/quý/mốc mơ hồ.

## Thử trên UI cục bộ

Mở http://127.0.0.1:3005/app/data-source trên máy này. API kiểm thử riêng ở 127.0.0.1:8021, dùng database tổng hợp riêng; không phải link công khai cho thành viên ngoài mạng.

Để gần đúng bộ demo đã đo:

1. Chọn hồ sơ Tuấn Kiệt và cho phép nguồn mô phỏng.
2. Nếu muốn tái hiện đúng khoản dư giảm 10 → 7 triệu, chuyển sang nhập tay 26/9/7 triệu và chọn dùng số dư quỹ mô phỏng đã có. Nếu giữ lịch sử ba tháng, khoản chi có thể làm số bình quân thay đổi ít hơn; không ép kết quả giống cấu hình nhập tay.
3. Vào chat, nhập ngân sách muốn góp 8 triệu/tháng nếu muốn thấy nhánh thiếu ngân sách. Chọn lưu kế hoạch nháp và gửi câu hai mục tiêu. Kế hoạch nháp chưa phải lệnh chuyển tiền.
4. Mở Kế hoạch, chọn bảo vệ Nhật, bấm so sánh phương án. Chọn và xác nhận lựa chọn phù hợp rồi mở phiếu góp để xác nhận sandbox.
5. Gửi câu phát sinh trong chat để xem thử; sau đó ghi khoản chi một lần trên màn Dòng tiền. Nếu đã ghi giao dịch thì không nhập lại khoản chi. Dùng review từ giao dịch đã ghi để chọn/lưu phương án.

UI đã có bảng tiền/hạn/góp cũ → mới, trạng thái chưa khả thi/có điều kiện, nút chọn và nút xác nhận riêng. **Chưa kiểm chứng bằng thao tác trình duyệt trực tiếp:** browser connector không khả dụng, hai lần mở ứng dụng trả cgWindowNotFound. Build/lint không được dùng thay bằng chứng UI live hoặc panel thành viên.

## Chưa được tuyên bố hoàn thiện

1. **Chi một lần và lịch góp biến thiên:** review hiện dùng mức ngân sách tại thời điểm tính cho các kỳ dự phóng. Chưa có lịch riêng tháng này giảm, tháng sau trở về mức cũ. UI nêu rõ giới hạn, không gọi 84 tháng là hạn bắt buộc. Đây là phần cần làm tiếp để tối ưu đúng biến cố một lần.
2. **Chất lượng AI toàn bộ:** bộ 120 ca/model trong REPORT.md là kết quả source10 trước cập nhật này. Chưa chạy lại toàn bộ bộ đó sau thay đổi mới. Không suy từ ba demo sang tỷ lệ hiểu mọi câu hoặc đóng các lớp lỗi còn lại như nhầm tiền tiết kiệm thêm với tổng ngân sách.
3. **UI và người dùng thật:** chưa có kiểm thử trình duyệt trực tiếp trong lượt này và chưa có panel 5 người/25 ca.
4. **Dữ liệu đầu tư thực:** dự phóng dùng policy mô phỏng, không bảo đảm lợi nhuận; giá trị khoản đã góp ở đây là giá gốc, không phải định giá thị trường.

Giữ các phần ngoài trọng tâm theo ảnh ở trạng thái không mở rộng trong đợt này: RAG bản cáo bạch, ghi nhớ tâm lý dài hạn, glide-path phức tạp và kiểm tra lừa đảo. Không có bước push hoặc deploy công khai trong lượt cập nhật này.
