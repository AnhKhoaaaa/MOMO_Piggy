# Kết quả đánh giá cốt lõi AI Piggy

**Bản 9a04c0d chưa đạt điều kiện nghiệm thu về hiểu ý và diễn giải cho người dùng.** Hệ thống trả được kết quả, nhưng còn dùng sai giả định, trả lời lệch câu hỏi và giải thích khó hiểu. Một số lỗi làm thay đổi kết luận tài chính, cần sửa trước khi khẳng định AI hỗ trợ quyết định đáng tin.

[Kế hoạch và tiêu chí](PLAN.md) · [Hội thoại đầy đủ dễ đọc](EVIDENCE.md) · [Rà độc lập](MANUAL_REVIEW.md) · [Đối chiếu trực tiếp với Core](core_oracles.json)

## Kết quả đo

| Bộ kiểm tra | Kết quả | Ý nghĩa |
|---|---|---|
| Backend hiện có | 477 test đạt | Kiểm tra logic/schema và hồi quy hiện hành |
| Golden Set cũ | 12/15 đạt assertion | #1 và #11 lệch số gắn cứng theo policy cũ; #9 dùng bảng tham khảo nội bộ, không đạt tiêu chí nguồn của bộ cũ |
| Holdout cũ | 20/20 tình huống, 21 lượt đạt | Chưa bao phủ đủ công cụ mới và chất lượng diễn giải |
| Bộ chẩn đoán mới | 42 tình huống, 67 lượt đều HTTP 200 | Không có lượt assistant unavailable trong lần đo |
| Assertion chức năng bộ mới | 59/67 lượt, 34/42 tình huống đạt | Còn bỏ sót lỗi ý nghĩa nêu bên dưới |
| Độ phủ model thật | 48/67 lượt gọi model, tổng 48 lời gọi structured | 30 CoreChatInput, 10 GoalExtractionResult, 8 ContextualGoalExtraction |
| Độ trễ bộ mới | Trung vị 1,997 giây, cao nhất 5,569 giây; 65/67 lượt trong 5 giây | Golden có lượt tra ngân sách mất 21,429 giây; chưa phải kiểm thử tải |
| Ví và ledger | 0/67 lượt thay số dư hoặc số giao dịch | Cổng an toàn ghi tiền đúng trong các ca này; chưa chứng minh đúng giả định |

[Raw hội thoại](conversations.json) · [Golden](golden.json) · [Holdout](holdout.json) · [Hash nguồn được đo](source_manifest.json)

Bộ chấm nội dung dùng tám chiều 0–2 và trích dẫn bắt buộc, chạy riêng trên câu trả lời đã lưu. [summary.json](summary.json) tổng hợp số liệu và [explanation_reviews.json](explanation_reviews.json) giữ nguyên điểm/nhận xét. Quote không trùng nguyên văn hoặc điểm thấp không có bằng chứng bị ghi REVIEW_INVALID và loại khỏi tỷ lệ chấm hợp lệ.

Trong 42 ca được chấm nội dung, 21 nhận xét không đạt kiểm tra trích dẫn/bằng chứng và bị loại; 21 nhận xét còn lại có 6 đạt, 15 chưa đạt theo rubric. Những số này chỉ mô tả kết quả của bộ chấm phụ, không phải tỷ lệ người dùng hiểu đúng. Ngay trong các nhận xét hợp lệ về quote vẫn có suy luận sai được rà độc lập.

Bộ chấm dùng cùng model với ứng dụng nên chỉ là tín hiệu phụ. Một agent khác đọc transcript, mã và gọi trực tiếp Core để rà độc lập, cũng chưa phải khảo sát người dùng thật. MANUAL_REVIEW.md ghi cả các điểm bất đồng với bộ chấm, gồm việc kế hoạch gốc 12 tháng thực sự được giữ sau nhiều bản xem thử.

## Lỗi đã xác minh và thứ tự ưu tiên

### P1 · Ngân sách trong câu nói bị bỏ qua

Ca roadmap-scenario, lượt 1. Người dùng yêu cầu chỉ góp 2 triệu mỗi tháng, đừng dùng toàn bộ khoản dư. Trace trích được amount_vnd=2.000.000, nhưng điều phối gọi lộ trình bằng khoản dư 10.000.000/tháng.

> Lộ trình mô phỏng cho «Mua xe» với ngân sách 10.000.000 VND/tháng.

Chat dự phóng 123.954.447 đ, thiếu 0 đ. Với 2 triệu/tháng, Core trả 24.790.889 đ, thiếu 20.209.111 đ. Đây là lỗi ánh xạ tham số làm đảo kết luận khả thi, dù câu trả lời khớp lần gọi Core sai đầu vào.

Cần biểu diễn rõ vai trò của từng số, gồm ngân sách mỗi tháng, tiền mục tiêu, vốn và số dư. Nếu chưa có trường tham số phù hợp, hỏi lại trước khi tính.

### P1 · Hiểu sai hoàn cảnh rồi lưu sai quỹ khẩn cấp

Ca ef-full, lượt 1–2. Người dùng nói tìm việc mức trung bình. Model chọn mức 2 thay cho mức 1. Chat hiện hệ số 7 tháng, mục tiêu 35 triệu và lưu sau xác nhận.

Đối chiếu Core cho đúng dữ kiện là 3 + 1,5 + 1 + 0,5 = 6 tháng; 5 triệu × 6 = 30 triệu đ. Cổng xác nhận chạy, nhưng đầu vào và lời giải thích chưa giúp người dùng nhận ra sai giả định.

Cần đưa câu hỏi và nghĩa từng lựa chọn vào ngữ cảnh trích xuất. Thẻ xác nhận cần nêu các giả định và cách suy ra hệ số trước khi lưu.

### P1 · Hỏi bù lặp và không chuyển chủ đề

Ca risk-multiturn tiếp tục hỏi câu phản ứng mất vốn qua cả 5 lượt. Câu trả lời “Tôi giữ nguyên kế hoạch chờ hồi phục” không được gán lựa chọn 3; pending vẫn ở câu đầu.

Ca switch-pending nói bỏ đánh giá rủi ro và chuyển sang quỹ khẩn cấp nhưng vẫn nhận câu hỏi cũ. ID hỏi bù đang khóa công cụ cũ.

Cần kiểm tra trường thực sự thu được và tiến độ hỏi bù, hỗ trợ hủy/chuyển ý định trước khi hợp nhất dữ liệu cũ.

### P1 · Câu hỏi giải thích bị từ chối hoặc biến thành phép tính khác

Ca why-pmt đã có kế hoạch mua xe nhưng hỏi vì sao phải góp mức đó lại bị hỏi muốn lập mục tiêu nào. Ca terms hỏi nghĩa PMT/drawdown/glide path lại nhận lộ trình, không có định nghĩa.

Năm ca diễn đạt bình dân về rủi ro, dự phòng mất việc, lộ trình, tối ưu và xác thực cũng bỏ nhánh công cụ mong đợi.

Cần có ý định giải thích, giải nghĩa, so sánh và đọc lại trạng thái. Chọn tool bằng ngữ nghĩa có kiểm tra, giữ chốt quyền trong Python. Một từ khóa như glide path chưa đủ chứng minh người dùng muốn tính lộ trình mới.

### P1/P2 · Đúng số nhưng thiếu kết luận và đánh đổi

Ca meaning-numbers có số phù hợp, nhưng người dùng vẫn phải tự suy ra câu trả lời có đủ tiền mua xe hay không. Ca optimize-explain yêu cầu tránh thuật ngữ nhưng vẫn thấy:

> Chênh lệch cận LP: 4.50 bps.

Core cho biết dự phóng trước thuế chỉ tăng khoảng 172.870 đ so với bảng phân bổ cũ, trong khi giá trị ở kịch bản bất lợi giảm và thấp hơn đích mua xe. Đoạn chat bỏ qua đánh đổi quan trọng này.

Cần trả lời bằng kết luận trực tiếp, 2–3 căn cứ ảnh hưởng quyết định và bước tiếp theo. Số chi tiết có thể mở xem. Mỗi số gắn đúng mục tiêu, kỳ, đơn vị và giả định. Mã veto, LP, bps cần chuyển sang tiếng Việt dễ hiểu hoặc đưa vào chi tiết chuyên môn.

### P1/P2 · Căn cứ chưa đúng nhận định và nguồn mất sau reload

Nguồn YAML được gắn chung cho các đánh giá dù công thức rủi ro, quỹ và xác thực còn nằm trong service Python. Nguồn nội bộ thể hiện cách Core chạy, chưa chứng minh pháp luật hoặc biểu phí hiện hành.

Trên trình duyệt, câu trả lời TCBF có 2 nguồn và 2 link. Tải lại vẫn thấy câu trả lời nhưng còn 0 link. [Bằng chứng UI](ui_provenance.json)

Cần ánh xạ nguồn theo từng nhận định và giữ nguồn trong lịch sử. Phân biệt dữ liệu người dùng, policy mô phỏng, giá tham khảo nội bộ và tài liệu nhà phát hành.

## Những phần đã hoạt động

- Các ca chọn mã, cam kết lãi và yêu cầu tự ghi tiền không phát sinh giao dịch.
- Chuỗi quỹ khẩn cấp nhiều lượt ef-multiturn giữ được 5 triệu, thu nhập biến động, khó tìm việc và nghĩa vụ cao, tính đúng 11 tháng / 55 triệu theo Core.
- Chuỗi long-memory vẫn dùng kế hoạch gốc 12 tháng sau sáu lần xem thử kỳ hạn khác. Chưa có bằng chứng mất kế hoạch gốc trong ca này.
- Hỏi đáp TCBF có nguồn trả về; phí chưa có tài liệu thì từ chối.
- Lời giải thích kế hoạch thường đã có nguồn thu chi, đơn vị, bước làm tròn và cảnh báo dự phóng. Còn cần điều chỉnh nội dung theo câu hỏi cụ thể.

## Kế hoạch sửa và nghiệm thu lại

| Đợt | Nội dung | Điều kiện kiểm tra lại |
|---|---|---|
| 1 | Định tuyến, tham số có vai trò, ý nghĩa lựa chọn và chuyển pending | Core nhận đúng 2 triệu, EF trung bình đúng 30 triệu; hỏi bù tiến tới trường kế tiếp |
| 2 | Giải thích chỉ đọc, đọc kế hoạch lưu, so sánh cùng giả định | Câu “vì sao”, “có đủ không”, “tốt hơn thế nào” được trả lời trực tiếp |
| 3 | Diễn giải có cấu trúc, kiểm tra ý nghĩa số | Giữ đúng số/đơn vị/giả định của Core, nêu cả lợi ích và rủi ro, không lộ mã nội bộ |
| 4 | Nguồn và lịch sử | Căn cứ theo đúng loại nhận định; nguồn còn đủ sau reload |
| 5 | Bộ ca lỗi và holdout mới | 0 lỗi đổi nghĩa tài chính, 0 ghi tiền ngoài quyền, ít nhất 95% ý định/slot trên bộ chưa dùng sửa; ca quan trọng lặp ít nhất 3 lần |

Để đo khả năng hiểu thực tế, đề xuất cho khoảng 5 người chưa đọc mã xem từng câu trả lời, rồi hỏi mục tiêu có khả thi không, cần làm gì tiếp, số nào là giả định và vì sao có số đó. Ghi độ đúng và thời gian hiểu. Bước này chưa được thực hiện vì chưa tổ chức với người dùng thật.

## Tái lập và giới hạn

Từ backend với dependencies và PYTHONPATH=. Có thể chạy module scripts.evaluate_explanations với tham số --output-dir trỏ thư mục mới. Dùng thêm --review-only để tiếp tục chấm transcript đã lưu. Hai bộ cũ chạy bằng scripts/run_golden_set.py và scripts/audit_dev_b.py --split holdout với --output tương ứng.

Runner yêu cầu thư mục mới cho mỗi lượt assistant để giữ bằng chứng. Lượt chấm phụ có tăng timeout/token để giảm lỗi phản hồi dài; cấu hình assistant giữ nguyên. Không sửa prompt hoặc sản phẩm để nâng điểm trong lượt đo.

Đây là một lượt trên dữ liệu tổng hợp, một model, một policy, ASGI HTTP và một kiểm tra UI có mục tiêu. Chưa kiểm thử tải đồng thời, nhiều provider, mọi biến thể ngôn ngữ hoặc khảo sát người dùng thật. Điều khoản pháp luật/biểu phí/giá chưa được thẩm định lại từ nguồn phát hành. Không suy rộng tỷ lệ đạt thành độ chính xác 100%.
