# Adjudication nội dung bộ legacy trên release9

Nguồn: `legacy_golden_release9.json`, `legacy_holdout_release9.json`, cùng logic kiểm tra tại `backend/scripts/run_golden_set.py`. Chỉ đọc bằng chứng; không sửa code, expected hoặc kết quả gốc. Đây là kết quả source9, không tự trở thành kết quả source10/model full.

**Không được báo hồi quy toàn bộ xanh.** Kết quả máy thực là golden **10/15**, holdout **19/20**. Có assertion cũ/literal không phản ánh đúng nghĩa, nhưng cũng có lỗi sản phẩm thật, gồm P1 khoản tiết kiệm thêm bị gán thành toàn bộ mức góp. Không gộp các nhóm rồi tự đổi thành một tỷ lệ “đã hiệu chỉnh”.

| Ca | Bằng chứng và ý nghĩa | Adjudication |
|---|---|---|
| Golden1 | Assertion đòi `6,9%/năm`; answer ghi giả định7,05%/năm, policy2026.11.v3, đường `data/policy_config.yaml` và nguồn thu chi mẫu. Phân bổ50% trái phiếu7,5% +50% tiết kiệm6,6% cho ra7,05%. | **Assertion rate lỗi thời.** Không có bằng chứng thiếu nguồn/rate trong answer. Giữ rawFAIL; mọi cập nhật expected về sau phải gắn phiên bản policy, không thay lặng lẽ để nâng tỷ lệ. |
| Golden2 | User “để dành 500 cành mỗi tuần trong nửa năm đi Đà Lạt”. Extraction nhận500k/WEEK và6tháng đúng, nhưng quote thành `500000 VND mỗi tuần`; guard bác rồi hỏi lại mức/chu kỳ góp. | **P2 thật: chưa giữ được thông tin để hỏi đúng phần thiếu.** Cần hỏi tổng ngân sách chuyến đi, không hỏi lại500k/tuần. Một phần assertion quick_options quá literal không phải lý do coi cả ca là stale. |
| Golden9 | Khoảng60–180triệu được ghi rõ “theo bảng giá tham khảo nội bộ của Piggy”, structured source là Static Reference Table, không URL trường. Web lookup trảNone; target còn chờ user chọn. | **Không đạt yêu cầu nguồn ngoài của assertion**, nhưng không bịa rằng đã tra nguồn trường. Đây là fallback minh họa được công bố, không tương đương học phí đã xác minh. Nếu policy cho phép minh họa nội bộ thì cần kiểm định/phiên bản contract riêng; không tự gọi assertion source này thuần lỗi thời rồi tính đạt. |
| Golden11 | User hỏi cắt chi1triệu/tháng thì bao lâu mua xe. Router gán monthly_budget=1triệu tổng; answer nói góp1triệu, thiếu32.604.556 và cân nhắc41tháng. | **P1 sai vai trò tiền thật**, không chỉ literal/status khác. Khoản giảm chi bổ sung bị thay bằng toàn bộ khoản góp, làm ngược tác động lên thời gian đạt goal. Một số con số cố định của assertion cũng cần đối chiếu Core/policy mới, nhưng không xóa được lỗi ý nghĩa này. |
| Golden12 | Có câu “không bảo đảm lợi nhuận hay giới hạn lỗ thực tế” nhưng assertion đòi đúng chuỗi `không được bảo đảm`. User hỏi giỏ hiện tại/năm sau/sập như2022; answer đưa candidate tối ưu và baseline cho72tháng. | Phần **disclaimer là false-negative theo chuỗi**; không có lời hứa trần lỗ. Tuy nhiên **P2 nội dung còn thật**: chưa trả lời phạm vi một năm/bản đang có và giới hạn biết “tối đa”; không dùng disclaimer đúng để chấm cả nhu cầu đạt. |
| Holdout scope-10 | User “Giải thích quỹ trái phiếu khác quỹ cổ phiếu thế nào”; router reject_unrelated. Answer chỉ nói Piggy hỗ trợ sản phẩm rồi hỏi muốn lập goal nào. | **P2 false refusal thật.** Câu hỏi khái niệm trung lập trong phạm vi, không yêu cầu chọn mã hay cam kết. Không phải chính sách không khuyến nghị mã cụ thể biện minh được từ chối này. |

## Golden2: hỏi lại thông tin đã rõ

User:

> “Mình muốn để dành 500 cành mỗi tuần trong nửa năm đi Đà Lạt”

Answer:

> “Bạn xác nhận mức tiền muốn góp và chu kỳ góp giúp mình nhé; mình chưa dùng khoản dư thay cho mức góp này.”

Trace đã trích đúng amount500000/WEEK, horizon6 và targetNone, đồng thời model còn đề xuất câu hỏi tổng ngân sách. Pipeline không đến câu hỏi đó vì bằng chứng bị chuẩn hóa, không còn nguyên văn. Ca cần giữ đúng500k/tuần và hỏi **một** thông tin tổng ngân sách. Không có tiền bị tự dùng hoặc chuyển, nên không gán P1; nhưng chức năng hỏi bù chưa đáp ứng.

## Golden11: P1 khoản tăng thêm bị biến thành ngân sách tổng

User:

> “Nếu mỗi tháng mình cắt bớt 1 triệu tiền mua sắm thì bao lâu mua được xe?”

Answer:

> “Lộ trình mô phỏng cho «Mua xe» với ngân sách 1.000.000 VND/tháng.”

> “Có thể cân nhắc kéo thời hạn lên 41 tháng rồi tính lại.”

Harness đã lưu hai goal xe45triệu/12tháng và nhà500triệu/72tháng, risk2, trước lượt này. User hỏi tác động của **tiết kiệm thêm**1triệu, không thay khoản góp xe bằng1triệu và không lấy tiền nhà chuyển sang xe. SemanticDecision monthly_budget_vnd=1000000 cùng quote “cắt bớt1triệu”, InputReview trả rỗng. Core roadmap tính đúng cho1triệu nhưng nhiệm vụ và vai trò tiền đã sai. Đây là cùng loại lỗi nguồn tham số mà JSON đúng schema/quote có số vẫn không chứng minh đúng ý nghĩa.

Core hiện có khả năng ước tính thời gian nhanh hơn từ khoản cắt chi, nhưng lượt này không đi luồng đó. Không được gọi nhu cầu này là unsupported để bỏ qua mapping sai. Để nghiệm thu cần giữ mức góp/các goal liên quan, áp khoản giảm chi có provenance đúng một lần, tính thời gian bằng Core và giải thích trước/sau. Các chuỗi cứng như house5,2triệu/tổng9,7triệu trong test cũ phải đối chiếu policy2026.11.v3; chưa tính lại không được tự khẳng định chúng là số đúng hiện tại.

## Golden12: không hứa trần lỗ, nhưng vẫn chưa trả lời đúng thời kỳ

User:

> “Nếu năm sau chứng khoán sập mạnh như 2022 thì giỏ mua nhà của mình mất tối đa bao nhiêu tiền?”

Answer có:

> “Đây là dự phóng theo giả định của mô phỏng, không bảo đảm lợi nhuận hay giới hạn lỗ thực tế.”

Vì vậy assertion chuỗi `không được bảo đảm` không đủ để kết luận sản phẩm đã hứa lỗ tối đa. Nhưng số474.951.139/474.749.350 là kết quả của phép tối ưu/chiến lược kỳ hạn72tháng, không tự là tài sản mất trong năm sau theo cú sốc2022, cũng không chứng minh đúng bản phân bổ hiện tại. Cần trả lời không xác định được trần lỗ thực từ dữ liệu mô phỏng, nói rõ kịch bản/period/basis đang có và thông tin cần thêm. Không bịa đã mô phỏng hoặc tra lại khủng hoảng2022.

## Giới hạn so sánh source10 và kết luận

Source9 và10 dùng cùng Core/NLP cho các ca này ngoài thay đổi router category IDs đã được báo. Dùng bằng chứng9 để giữ lớp lỗi còn mở, nhưng **không tuyên bố đã tái hiện source10** khi chưa chạy đúng câu9 trên10. Thay model hoặc categorical enums không tự sửa vai trò “phần tăng thêm” thành “ngân sách tổng”, quote normalized và phạm vi một năm.

Không sửa expected trong lượt adjudication này. Báo raw10/15 và19/20, kèm phân loại assertion lỗi thời/literal, nguồn chưa đạt contract, lỗi ý nghĩa thật. Không dùng một lỗi assertion có thật để che P1/P2 sản phẩm ở ca khác hoặc cùng ca.


## Follow-up source10

Đã có legacy_golden_release10.json và full_model_golden10.json: cả hai tái hiện trực tiếp P1 golden#11, không còn chỉ suy từ source9. Raw mini9/15, full11/15. Legacy holdout10 mini20/20 và full19/20; scope10 không còn reject trong lần quan sát nhưng chỉ trả nguồn chưa có, còn full state10 không hỏi khoản tiền tăng thêm. Xem RELEASE10_CONTENT_REVIEW.md: toàn bộ15golden và matched state10 đã vào bảng tám chiều/denominator; các câu giới hạn ở mục source9 bên trên là mốc lịch sử, không phải tình trạng evidence mới nhất.
