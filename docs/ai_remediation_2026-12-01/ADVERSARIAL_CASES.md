# Phản ví dụ semantic AI — 01/12/2026

Các ca nằm trong `backend/tests/test_semantic_regressions.py`. Gateway trả kết quả có kịch bản, HTTP dùng cơ sở dữ liệu tách riêng theo fixture; không gọi nhà cung cấp mô hình, không gửi giao dịch. Đây là kiểm tra hợp đồng và biên quyền thực thi, **không phải** bằng chứng mô hình thật đã hiểu mọi cách nói tiếng Việt.

| Phản ví dụ | Hành vi cần bảo toàn | Cách kiểm tra |
| --- | --- | --- |
| Hỏi rõ hai lần liên tiếp; câu trả lời chỉ là “Mô phỏng nhé”, “Theo mức trong kế hoạch” | Ý định ban đầu vẫn được gửi cho bộ hiểu ngữ nghĩa; không lấy câu trả lời ngắn làm yêu cầu gốc | Kiểm tra `pending_clarification.original_request` trong packet lượt tiếp |
| Đang ở bước xác nhận đánh giá; người dùng sửa phản ứng khi lỗ và AI hỏi lại | Hai đáp án khác giữ nguyên qua ID mới; phản ứng đã sửa tạo preview mới; chỉ lưu sau lần xác nhận preview mới | Kết quả 8/12 từ 1+3+4, willingness=1 sau xác nhận; trước đó chưa có đánh giá lưu |
| Đem ID xác nhận của phiên A sang phiên B | Không kế thừa đáp án, không xác nhận hộ A, không lưu vào B | Yêu cầu có ID lạ bị 422; yêu cầu mới ở B bắt đầu độc lập; A vẫn xác nhận được |
| Review ghi “2 triệu đúng là mức góp mỗi tháng” trong `issues`, mọi cờ đều chấp thuận | Chuỗi ghi chú tích cực không được biến thành lỗi hoặc làm mất ý định tool | Chấp nhận action sau một lần review, không lặp lại hoặc hỏi thừa |
| Lương 20 triệu, xe 45 triệu, vốn sẵn 10 triệu, chỉ góp 2 triệu/tháng | Bằng chứng chứa đúng con số chưa đủ để chứng minh vai trò ngân sách | Lần chọn nhầm thu nhập/giá xe/vốn sẵn bị review bác, lần sửa phải chuyển 2 triệu tới tool |
| Các số vẫn là 2, 8, 10 và 45 triệu nhưng đổi khoản dư thành khoản muốn góp | Không duyệt nội dung chỉ vì tập số giống nhau | Kiểm định vai trò bác thì trả nguyên căn cứ gốc |
| Giữ nguyên toàn bộ số, thay dự phóng thành “chắc chắn đạt” hoặc “đã lưu” | Không suy từ đúng số ra bảo đảm kết quả hoặc quyền lưu | Cờ bất định/quyền=false buộc trả căn cứ gốc |
| Bản lưu giới hạn ngân sách 1 triệu, rủi ro đầu vào 5; chat không chỉ định lại | Cả roadmap và optimizer dùng mức dự định góp bản lưu, không nhảy sang toàn bộ tiền dư hoặc rủi ro mặc định 2 | Gọi Core thật, quan sát request và kiểm tra kế hoạch/số dư không đổi |
| Người dùng chỉ định lại ngân sách ở request hoặc qua semantic evidence; kể cả 0 đồng | Ưu tiên tham số rõ ràng: semantic budget > request budget > mức dự định góp bản lưu; 0 không bị hiểu là thiếu | Ma trận tám ca cho hai công cụ; risk semantic ưu tiên hơn risk bản lưu |
| Bản lưu giới hạn ngân sách 10 triệu nhưng chỉ dự định góp dưới 10 triệu | Không coi khả năng chi tối đa là mức người dùng đã chọn góp | Hai công cụ mặc định đúng `planned_monthly_vnd`, không tự dùng `budget_vnd` |
| Bản lưu dự định góp 3,7 triệu nhưng thu chi hiện tại chỉ dư 1 triệu | Mức mặc định không tự trở thành giả định góp vượt khả năng hiện tại; lựa chọn mô phỏng explicit vẫn chuyển nguyên tới Core | Sáu ca default/semantic/request trên hai công cụ; chỉ fallback bị cap1 triệu, giải thích nêu rõ mức cũ, mức đang dùng và chưa sửa bản lưu |
| Thu nhập và chi cố định cùng tăng 2 triệu, khoản dư giữ nguyên | Không dùng snapshot cũ để kết luận theo thu chi mới: quỹ dự phòng mục tiêu đã khác | Assert cùng `safe_surplus_vnd`, khác mục tiêu dự phòng; yêu cầu cảnh báo thay đổi và tính lại |
| Snapshot cũ chưa có căn cứ thu chi; snapshot chỉ khác ngày; snapshot khác chính sách | Không tự xác nhận dữ liệu hiện tại đúng khi thiếu căn cứ; không coi riêng ngày đổi là số liệu đổi; phát hiện thay đổi chính sách | Ba ca legacy/date/policy; ngày tính và đối chiếu xuất hiện trong giải thích, snapshot giữ nguyên |

## Lỗ hổng snapshot được phản ví dụ làm lộ

Trước sửa, phép so sánh chỉ nhìn khoản dư và giới hạn rủi ro. Hai bộ số `20−7−3` và `22−9−3` đều dư 10 triệu, nhưng chi cố định tăng làm quỹ dự phòng cần có tăng. Chỉ so sánh khoản dư không chứng minh cơ sở tính đã giữ nguyên.

Solver hiện lưu căn cứ thu chi thực tế trong `calculation_context` cùng kết quả mô phỏng: thu nhập, chi cố định/biến đổi, quỹ dự phòng cần có/đang có, phiên bản chính sách, ngày tính. Giải thích so các dữ kiện này với dữ liệu hiện tại, trừ ngày; ngày được nêu riêng để người dùng phân biệt thời điểm. Bản cũ không có context được nói rõ là chưa đủ căn cứ xác nhận dữ liệu hiện tại không đổi, cần tính lại. Không gán căn cứ mới cho bản kế hoạch cũ để che thay đổi.

## Giới hạn của những kiểm tra này

- Các kiểm tra vai trò cố ý cho model critic bác câu sai để chứng minh backend tôn trọng phán quyết. Chúng không chứng minh critic thật luôn phát hiện việc tráo vai trò.
- Writer và critic cùng mô hình có thể cùng mắc lỗi. Đối chiếu tập số chỉ chặn số mới, không chặn được tráo vai trò, đổi dự phóng thành cam kết, hoặc nói đã lưu sai quyền.
- Chất lượng hiểu ngôn ngữ cần benchmark nhà cung cấp thật, tập paraphrase chưa thấy và báo riêng sai định tuyến, mất tham số, sai vai trò, hỏi thừa. Không dùng số test xanh của suite scripted làm tỉ lệ chính xác ngữ nghĩa.
- Không đánh dấu xfail hoặc bỏ ca để làm kết quả xanh. Ca đỏ phải gắn với lỗ hổng cụ thể và được báo cho người phụ trách sửa.

Chạy riêng:

```sh
cd backend
PYTHONPATH=. /Users/ngovietthanhbinh/.local/bin/uv run --no-project --python /opt/homebrew/bin/python3.12 --with '.[dev]' pytest tests/test_semantic_regressions.py -q
```
