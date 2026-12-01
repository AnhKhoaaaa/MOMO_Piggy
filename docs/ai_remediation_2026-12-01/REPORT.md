> Báo cáo source10 trước cập nhật luồng MVP. Mã và kết quả mới xem [MVP_FLOW_REPORT.md](MVP_FLOW_REPORT.md); không dùng số đo source10 làm kết quả mã hiện tại.

# Báo cáo AI sau vòng sửa và kiểm thử – 01/12/2026

**Chưa đủ điều kiện nghiệm thu toàn bộ hệ thống AI.** Đã sửa cơ chế chọn công cụ, kiểm chứng tham số, giữ trạng thái nhiều lượt và trình bày căn cứ; nhưng vẫn còn lỗi nghiêm trọng về ý nghĩa đầu vào. Một câu trả lời có số khớp công thức Core vẫn có thể sai yêu cầu của người dùng.

Mã kiểm định cuối là **source10**, working tree trên `feat/ui-core-integration`, HEAD nền `8bdfc21`. Dùng `release10_source_manifest.json` và `source_sha256` trong transcript để xác định chính xác mã đã đo; HEAD nền không đại diện toàn bộ bản sửa. Không có bước push/deploy trong đợt này. Model mặc định vẫn là `gpt-5.4-mini`; `gpt-5.4` là ứng viên đối chiếu trên cùng mã nguồn, chưa tự chuyển cấu hình sản phẩm.

## Đạt tiêu chí nào?

| Tiêu chí đã đặt | Trạng thái | Bằng chứng / giới hạn |
|---|---|---|
| Hồi quy kỹ thuật backend | Đạt bộ đã chạy | 724/724 tests; 17,17 giây. Đây không phải tỷ lệ AI hiểu đúng |
| Frontend lint, build và TypeScript | Đạt | Mã frontend hiện tại qua lint/build; không thay bằng kiểm thử UI live toàn tuyến |
| Bảo toàn ví, ledger, preview và quyền lưu | Đạt trên các lượt được đo | Đối chiếu trước/sau qua HTTP với dữ liệu tổng hợp; số vi phạm từng cohort lưu trong SCORECARD.json |
| Đúng tool/tham số >=95%, từng nhóm >=90% | Chưa đạt đồng đều | Xem từng cohort dưới đây; không lấy tỷ lệ tổng che nhóm yếu hay bộ acceptance gốc |
| Không có P0/P1 đã xác nhận | **Chưa đạt** | P1 tự suy thời hạn; P1 nhầm khoản tiết kiệm thêm thành tổng ngân sách vẫn mở |
| Nội dung >=90% theo tám chiều | Đạt trên mẫu, chưa nghiệm thu toàn hệ thống | Agent độc lập chấm 65 ca/model, gồm toàn bộ15ca golden: mini59/65 (90,8%), full62/65 (95,4%). P1 nằm ngay trong mẫu vẫn chặn nghiệm thu; không phải đo người dùng thật |
| Nguồn và bất định đúng | Đạt một phần | Nguồn Core nội bộ/giả định được phân biệt; báo giá/biểu phí/quy định hiện hành chưa được xác minh đầy đủ |
| p95 <=8 giây | Chưa đạt ổn định | Các bảng thời gian dưới đây; model lớn chậm hơn. Nhiều harness chạy song song, chưa phải bài đo tải sản phẩm |
| Người dùng thật hiểu >=80% của 25 tình huống | Chưa đo | USER_TEST.md có kịch bản 5 người × 5 ca; không dùng điểm model thay thế |
| Hội thoại 10–20 lượt và tải dùng chung | Chưa chứng minh đủ | Có chuỗi nhiều lượt và kiểm tra khóa/transaction; chưa đủ bài tải UI và hội thoại dài thực tế |

## Số đo trên đúng mã cuối

Các tỷ lệ dưới đây chỉ là assertion chức năng: status, tool, tham số/kết quả Core, nguồn/chuỗi cần có và trạng thái trước/sau. **Không đồng nghĩa đã hoàn thành đúng mọi yêu cầu hoặc người dùng đã hiểu.** Ca từ chối giới hạn trung thực có thể fail assertion hoàn tất; ca giữ đúng budget cap vẫn có thể không giữ đúng khoản thực góp.

| Bộ đo | Model | Ca đạt toàn bộ | Lượt đạt | Median giây | p95 giây | Max giây |
|---|---|---:|---:|---:|---:|---:|
| Bộ hồi quy mở rộng | gpt-5.4-mini | 83/83 | 128/128 | 4.79 | 8.01 | 16.92 |
| Bộ hồi quy mở rộng | gpt-5.4 | 83/83 | 128/128 | 6.06 | 10.25 | 12.52 |
| Bộ độc lập đã dùng sửa lỗi | gpt-5.4-mini | 20/20 | 31/31 | 5.30 | 7.56 | 8.14 |
| Bộ độc lập đã dùng sửa lỗi | gpt-5.4 | 19/20 | 30/31 | 7.60 | 11.28 | 11.59 |
| Cách hỏi mới và ca rủi ro lặp | gpt-5.4-mini | 10/11 | 17/18 | 5.41 | 7.24 | 7.24 |
| Cách hỏi mới và ca rủi ro lặp | gpt-5.4 | 11/11 | 18/18 | 7.40 | 18.44 | 18.44 |
| Bộ mới 6 ca, chạy lại cùng nguồn | gpt-5.4-mini | 5/6 | 8/9 | 5.39 | 8.72 | 8.72 |
| Bộ mới 6 ca, chạy lại cùng nguồn | gpt-5.4 | 6/6 | 9/9 | 8.78 | 15.67 | 15.67 |

Bộ 83 ca có 128 lượt và các ca lặp, không phải 83 yêu cầu độc lập chưa từng thấy. Bộ 20 ca lúc đầu được tác giả độc lập đóng băng, sau khi đã dùng sửa lỗi là regression. Bộ 11 ca gồm 8 ca và ba bản lặp bổ sung của ca rủi ro; 18 lượt. Bộ 6 ca/9 lượt được viết trước lần chạy đầu source8 (6/6, 9/9 đạt); các lần source9/10 là đo lại, không được gọi là holdout kín mới. Không thay câu hỏi hay nới assertion sau khi thấy output.

Đối chiếu focused riêng gồm 8 ca/16 lượt (hai tình huống × bốn lần): mini 15/16 lượt đạt, full 16/16. Lượt mini không tính sai mà hỏi lại vì critic bác đáp án đúng. Đây là mẫu nhỏ, không phải kết luận thống kê rằng đổi model sẽ sửa mọi lỗi.

### Acceptance gốc được giữ nguyên

| Model | Golden Set gốc đạt | Các ca raw FAIL |
|---|---:|---|
| mini | 9/15 | 1, 2, 4, 9, 11, 12 |
| full | 11/15 | 1, 9, 11, 12 |

Không loại những ca này để làm đẹp điểm. Ca #1 có assertion lợi suất cũ 6,9% trong khi policy v3 trả 7,05%; phải cập nhật hợp đồng theo phiên bản được duyệt, chưa sửa assertion trong đợt này. #2 là lỗi hỏi lại mức góp đã rõ; #4 ở mini hỏi mức góp tùy chọn thay vì tính từ dữ liệu phiên. #9 chưa đáp ứng yêu cầu nguồn ngoài hệ thống dù câu trả lời đã ghi rõ khoảng tham khảo nội bộ. #11 là lỗi ý nghĩa thật, cả mini/full đều tái hiện. #12 có một phần assertion chuỗi literal quá chặt, đồng thời còn lỗi trả kịch bản 72 tháng thay cho câu hỏi năm sau. Xem LEGACY_RELEASE9_CONTENT_ADJUDICATION.md và raw source10; không coi mọi FAIL là stale.

Bộ holdout acceptance cũ: mini20/20, full19/20. Full bỏ qua phần tiền tiết kiệm thêm chưa được định lượng, trả roadmap cũ thay vì hỏi số tiền. Kết quả riêng nằm trong `legacy_holdout_release10.json`, `full_model_holdout10.json`. Chúng chồng lặp phạm vi với bộ mới nên không cộng để thổi phồng số yêu cầu đã giải quyết.

## Những lỗi quan trọng đã sửa

- Bảng hỏi được cung cấp đầy đủ lựa chọn ngay từ lượt đầu; AI chọn định danh có nghĩa, backend chuyển sang chỉ số Core. Nhãn ba đáp án được in trước điểm rủi ro để người dùng kiểm tra cách hiểu.
- Hợp đồng reviewer chỉ cho báo vấn đề tham số kèm trích dẫn; vẫn có cảnh báo giả như bảng P2 bên dưới. Backend giữ danh sách trường chưa xác minh qua nhiều lượt, hỏi một trường và không dùng mặc định thay cho trường đã bị bác.
- Tiếp tục hỏi bù thuộc nhiệm vụ đang lưu trên server; công cụ đọc/lộ trình/tối ưu cần có kế hoạch. Guard có hiệu lực sau bước chuẩn hóa/resume, bao gồm pending cũ.
- Số lấy từ bản lưu được phân biệt với tiền mới người dùng nhập; không dùng tổng góp nhiều mục tiêu làm mức góp riêng cho nhà. Thứ tự ưu tiên nguồn risk/budget đã được sửa và có regression, tránh tự thay cấu hình lưu bằng mặc định chat. Việc hiểu đúng mọi yêu cầu thay đổi vẫn thuộc phạm vi cần kiểm chứng.
- Kiểm chứng quote không nhận “2 triệu” từ “12 triệu” hay “5 triệu” từ “6,5 triệu”. Có kiểm thử các đường lỗi và UI controls xác nhận lại tham số.
- Với QA Core, AI tổ chức thứ tự/trọng tâm các phát biểu đã được backend dựng; không tự viết lại số tiền, vai trò, kết luận hoặc quyền giao dịch. Luồng lập/sửa kế hoạch dùng diễn giải backend. Đã bỏ free writer và critic duyệt văn bản sinh tự do; kiểm chứng ngữ nghĩa đầu vào vẫn hoạt động.
- Giải thích phân biệt mức cần góp, trần ngân sách, khoản dự định góp, tiền dư và tiền đang có. Tối ưu nêu cả lợi ích, kịch bản bất lợi, trước/sau thuế ước tính. Khi sửa mục tiêu làm đổi khoản thực góp, công bố số cũ → mới và giới hạn giữ cố định.

Các sửa này có unit/API regression và trace thật; không suy ra mọi paraphrase đã đúng hoặc cả hệ thống đã hoàn thiện.

## Còn lỗi gì, yêu cầu nào chưa xử lý tốt?

| Mức | Ví dụ / vấn đề | Tình trạng và ảnh hưởng |
|---|---|---|
| **P1 – còn mở** | “Mua máy ảnh 27 triệu, góp 1,3 triệu/tháng”, chưa nói deadline | Source9 có lần NLP tự điền 21 tháng rồi tính như một đầu vào hợp lệ. Source10 không thay mã temporal extraction/provenance; một lần bị chặn gián tiếp do flag ước tính và hỏi lại sai trường không phải sửa nguyên nhân. Cần proof cho riêng horizon, phân biệt thời hạn/chu kỳ góp/độ dài chuyến đi; thiếu thì hỏi deadline, giữ target và mức góp |
| **P1 – tái hiện trên source10, cả hai model** | “Nếu mỗi tháng cắt bớt 1 triệu tiền mua sắm thì bao lâu mua được xe?” | Chọn roadmap và truyền **tổng góp 1 triệu/tháng**, trả cần 41 tháng. Đúng ra đây là khoản tiết kiệm **thêm** từ giảm chi, phải dùng mức góp xe đang lưu cộng delta bằng Core và tính lại hạn. Có số đúng công thức nhưng sai ý nghĩa. Đổi model đơn thuần không giải quyết |
| P2 – còn mở | “Giữ mức góp như trước, chỉ bổ sung/sửa kỳ hạn” | Có lượt giữ recurring slot nhưng làm rơi target đã nói, hỏi lại tổng ngân sách. Cần bộ nhớ mục tiêu nháp theo ID/trường và nguồn, không trông chờ model chép lại toàn bộ |
| P2 – còn mở | “24 triệu mỗi năm, không phải mỗi tháng”; “500 cành mỗi tuần” | Có lượt trích đúng số/chu kỳ nhưng quote bị đổi sang VND/cách viết chuẩn, guard bác và hỏi lại điều đã rõ. An toàn hơn tính nhầm, nhưng chưa hoàn thành nhu cầu. Cần sửa/bind quote có nguồn, không nới khớp số tùy ý |
| P2 – còn mở | Người dùng sửa “bán bớt một phần” | Router có lúc đúng nhưng critic đọc nhầm đáp án cũ và yêu cầu hỏi lại. Cần verdict gắn candidate value và supported semantic ID; không tin rationale tự do nói sai giá trị hiện tại |
| Chức năng chưa hỗ trợ | Đổi thời hạn nhưng khóa nguyên khoản **thực góp** hoặc phân bổ từng mục tiêu | Core hiện giữ **trần ngân sách** và tính lại mức cần, chưa khóa actual. Full model có ca nói rõ giới hạn; mini có disclosure số cũ/mới. Không được tính là đã thực hiện yêu cầu |
| P2 / chưa đủ chức năng | Hỏi “năm sau sập như 2022 mất tối đa bao nhiêu?” | Có ca trả optimizer 72 tháng, có disclaimer nhưng sai kỳ nhìn và chưa phân tích đúng giỏ hiện tại. Cần action phân tích kịch bản với horizon/basis rõ; không gọi lỗ kịch bản là trần lỗ tương lai |
| Thiếu bằng chứng ngoài | Học phí, phí/thuế hoặc điều kiện sản phẩm chưa có tài liệu kiểm chứng | Có thể từ chối trả số hoặc nêu khoảng nội bộ có nhãn; chưa phải đáp án có nguồn phát hành hiện hành. Không dùng policy mô phỏng thay luật/biểu phí thật |
| Chất lượng đọc | Câu còn dài, lặp disclaimer, vài thuật ngữ Core | Đã cải thiện ý nghĩa, nhưng chưa có panel người dùng xác nhận hiểu. Bản fallback cũng cần đủ kết luận/lý do/bước tiếp; không chỉ đúng số |

Phân loại: các P1 trên thuộc **hiểu ý nghĩa, chọn tool và provenance đầu vào**, không có bằng chứng cần đổi công thức Core. Phần hỏi lại/làm mất target thuộc **hợp đồng quote và bộ nhớ nháp**. Phần dùng kịch bản sai kỳ hoặc chỉ liệt kê số thuộc **đáp ứng nhu cầu và diễn giải**. Tất cả được đánh giá tách khỏi việc HTTP trả 200.

## Việc tiếp theo và điều kiện đóng

1. Chặn P1 trước: temporal provenance theo từng goal/field; typed cashflow scenario tách mức tuyệt đối và khoản tăng/giảm. Mọi phép cộng delta/tìm hạn do Core làm. Không sửa bằng matcher cho vài câu thất bại.
2. Kiểm định các control lịch/tương đối/chu kỳ góp/chuyến đi, không làm giảm khả năng thích ứng chỉ để chặn một câu bịa 21 tháng. HORIZON_PROVENANCE_REVIEW.md có ma trận và lý do chưa ghép một guard regex vội.
3. Làm bộ nhớ nháp và review verdict theo dữ liệu có cấu trúc; xử lý normalized quote bằng ánh xạ nguồn hoặc repair bị giới hạn, không bỏ kiểm chứng để dễ trả lời.
4. Chạy lại các ca chặn tối thiểu ba lần, bộ đầy đủ và bộ người viết mới; đọc từng P1 và mọi bất đồng grader trước khi công bố đạt. Nguồn luật/phí và panel 25 ca là các phần nghiệm thu riêng.

NEXT_CYCLE.md ghi chi tiết tiêu chí đóng; USER_TEST.md là bài đo với thành viên thật. **Chưa nên công bố hệ thống “hoàn chỉnh 100%” hoặc đã đạt toàn bộ chuẩn.**
