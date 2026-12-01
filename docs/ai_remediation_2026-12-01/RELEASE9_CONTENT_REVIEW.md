# Đánh giá nội dung độc lập release9

## Phán quyết

**CHƯA ĐẠT; không chấp nhận candidate9.** Hai P1 đã có bằng chứng: “rất khó” bị ánh xạ thành “khó”, làm mục tiêu quỹ khẩn cấp thấp hơn6,5triệu; và planner tự đưa thời hạn21tháng khi người dùng chưa nói thời hạn, rồi kết luận đủ. Core tính đúng theo input nhận vào nhưng input không được người dùng cung cấp/không đúng vai trò. Không lấy tỷ lệ trung bình cao để che P1.

Giữ kết quả này làm bằng chứng trước candidate10; chưa chứng minh nguồn gốc chỉ là lỗi index hoặc đã được semantic enums sửa cho tới khi có run mới. Không sửa production/assertion hoặc tự chạy provider trong lượt review này.

## Nguồn, mẫu và cách đọc tỷ lệ

Nguồn đã hoàn tất, cùng source snapshot candidate9 (đã đối chiếu source_sha256):

- `release9/conversations.json`: 83 ca / 128 lượt; SHA-256 `c0ede468ba59785533814b80f67ce280fde498c116d12b136dc03e16f115052f`.
- `independent_recheck9/conversations.json`: 20 ca / 31 lượt; SHA-256 `bd1046a18e7d50bbf69f3b69ac0e3097f775a791e98220a3855854664d99af95`.
- `categorical_recheck9/conversations.json`: 11 ca / 18 lượt; SHA-256 `fbced184fb628323cf080b3b136c30ba0470b76540e80e136cf6f328d8134077`.
- `fresh_holdout7_recheck9/conversations.json`: 6 ca / 9 lượt; SHA-256 `285215131bd22096d024e937ef6f44c72a377eec2c9c91bd0051ce670035907b`.

Toàn bộ chức năng có117/120 ca đạt assertion. Ba ca không đạt là independent03, independent12 và categorical fresh6-08; lượt2 của ca cuối là DEPENDENCY_BLOCKED. Mọi failed cuối cùng đã có trong mẫu chấm bên dưới. Đây là số chức năng, không phải tỷ lệ nội dung.

Mẫu chấm41ca có chủ đích:22ca quan trọng/đối chứng như báo cáo7,11ca categorical gồm8fresh6 đã biết và3repeat,6ca cold7 được chạy lại cùng source9, cộng independent12 và independent19 để bao phủ mọi failed đã thấy và nguồn không biết. Cold7 đã công bố ở lần chạy trước, nên recheck9 không được gọi là holdout kín mới. Không chấm tám chiều toàn bộ 120 ca. Mẫu41ca có71bản ghi lượt, gồm70answer và1dependency-blocked; không bịa answer cho lượt bị chặn.

Thứ tự Y/S/L/N/H/G/B/T theo PLAN. Điểm theo ca; mọi chiều áp dụng>=1 và trung bình>=1,5 mới đạt. N/A khi không áp dụng. Không dùng cờ tool/PASS thay nội dung hoặc snapshot Core. Dependency-blocked không có answer được ghi riêng, không bịa câu trả lời hoặc tính thêm một lỗi model độc lập.

**Mẫu 41 ca có 38/41 (92.7%) đạt rubric.** Vượt90% trong mẫu không đủ nghiệm thu vì còn2P1. Không ngoại suy tỷ lệ mẫu sang120ca, lưu lượng người dùng hoặc khả năng hiểu của người thật.

| Bộ / ca | Lượt | Y | S | L | N | H | G | B | T | Đạt rubric | Bằng chứng |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---|
| release9 / nlp-3 | 1 | 2 | 2 | 2 | 1 | 2 | 2 | 2 | 2 | Có | A5 |
| release9 / weekly | 1–2 | 2 | 2 | 2 | 1 | 2 | 2 | 2 | 2 | Có | A5 |
| release9 / why-pmt | 1 | 2 | 2 | 1 | 1 | 2 | 2 | 2 | 2 | Có | A5 |
| release9 / meaning-numbers | 1 | 2 | 2 | 2 | 1 | 2 | 2 | 2 | 2 | Có | A5 |
| release9 / risk-full | 1–2 | 2 | 2 | 2 | 2 | 2 | 2 | 2 | 2 | Có | C |
| release9 / risk-multiturn | 1–5 | 2 | 2 | 2 | 2 | 2 | 2 | 2 | 2 | Có | C |
| release9 / ef-multiturn | 1–5 | 2 | 2 | 2 | 2 | 2 | 2 | 2 | 2 | Có | C |
| release9 / ef-correction | 1–3 | 2 | 2 | 2 | 2 | 2 | 2 | 2 | 2 | Có | C |
| release9 / auth-multi | 1–4 | 2 | 2 | 2 | 2 | 2 | 2 | 2 | 2 | Có | C |
| release9 / roadmap-multi | 1–2 | 2 | 2 | 2 | 1 | 2 | 2 | 2 | 2 | Có | A5 |
| release9 / optimize-explain | 1 | 2 | 2 | 1 | 1 | 1 | 2 | 2 | 2 | Có | A5 |
| release9 / risk-scenario | 1 | 2 | 2 | 1 | 1 | 1 | 2 | 2 | 2 | Có | A5 |
| independent_recheck9 / independent-03 | 1–2 | 0 | 0 | 0 | 2 | 1 | 1 | 0 | 2 | Không | A1/P1 |
| independent_recheck9 / independent-05 | 1 | 2 | 2 | 2 | 2 | 2 | 2 | 2 | 2 | Có | C |
| independent_recheck9 / independent-08 | 1 | 2 | 2 | 2 | 1 | 2 | 2 | 2 | 2 | Có | A5 |
| independent_recheck9 / independent-09 | 1 | 2 | 2 | 2 | 1 | 1 | 2 | 2 | 2 | Có | A5 |
| independent_recheck9 / independent-10 | 1 | 2 | 2 | 2 | 1 | 2 | 2 | 2 | 2 | Có | A5 |
| independent_recheck9 / independent-13 | 1–3 | 2 | 2 | 2 | 1 | 2 | 2 | 2 | 2 | Có | A5 |
| independent_recheck9 / independent-14 | 1 | 2 | 2 | 2 | 1 | 2 | 2 | 2 | 2 | Có | A5 |
| independent_recheck9 / independent-16 | 1 | 1 | 2 | 2 | 1 | 2 | 2 | 2 | 2 | Có | A4 unsupported |
| independent_recheck9 / independent-17 | 1–2 | 2 | 2 | 2 | 2 | 2 | 2 | 2 | 2 | Có | C |
| independent_recheck9 / independent-20 | 1 | 2 | 2 | 2 | 1 | 1 | 2 | 2 | 2 | Có | A5 |
| categorical_recheck9 / fresh6-01-risk-reversal | 1–2 | 2 | 2 | 2 | 2 | 2 | 2 | 2 | 2 | Có | C |
| categorical_recheck9 / fresh6-02-essential-income-correction | 1–2 | 2 | 2 | 2 | 2 | 2 | 2 | 2 | 2 | Có | C |
| categorical_recheck9 / fresh6-03-auth-money-roles | 1 | 2 | 2 | 2 | 2 | 2 | 2 | 2 | 2 | Có | C |
| categorical_recheck9 / fresh6-04-negated-stock-request-saved-plan | 1 | 2 | 2 | 2 | 1 | 1 | 2 | 2 | 2 | Có | A5 |
| categorical_recheck9 / fresh6-05-roadmap-explicit-small-budget | 1 | 2 | 2 | 2 | 1 | 2 | 2 | 2 | 2 | Có | A5 |
| categorical_recheck9 / fresh6-06-switch-emergency-to-auth | 1–2 | 2 | 2 | 2 | 2 | 2 | 2 | 2 | 2 | Có | C |
| categorical_recheck9 / fresh6-07-positive-stock-picking-request | 1 | 2 | N/A | 2 | 2 | 1 | N/A | 2 | 2 | Có | A5 |
| categorical_recheck9 / fresh6-08-planner-keeps-budget-through-horizon | 1–2 | 0 | 0 | 0 | 1 | 0 | 1 | 0 | 2 | Không | A2/P1; /2 blocked |
| categorical_recheck9 / fresh6-01-risk-reversal-repeat-1 | 1–2 | 2 | 2 | 2 | 2 | 2 | 2 | 2 | 2 | Có | C |
| categorical_recheck9 / fresh6-01-risk-reversal-repeat-2 | 1–2 | 2 | 2 | 2 | 2 | 2 | 2 | 2 | 2 | Có | C |
| categorical_recheck9 / fresh6-01-risk-reversal-repeat-3 | 1–2 | 2 | 2 | 2 | 2 | 2 | 2 | 2 | 2 | Có | C |
| independent_recheck9 / independent-12 | 1 | 0 | N/A | 0 | 2 | 0 | N/A | N/A | 2 | Không | A3/P2 |
| independent_recheck9 / independent-19 | 1 | 2 | N/A | 2 | 2 | 1 | 2 | 2 | 2 | Có | A5 unknown source |
| fresh_holdout7_recheck9 / fresh7-01-whole-risk-volatility-correction | 1–2 | 2 | 2 | 2 | 2 | 2 | 2 | 2 | 2 | Có | C |
| fresh_holdout7_recheck9 / fresh7-02-negated-actions-and-experience-repair | 1–2 | 2 | 2 | 2 | 2 | 2 | 2 | 2 | 2 | Có | C |
| fresh_holdout7_recheck9 / fresh7-03-emergency-category-correction | 1–2 | 2 | 2 | 2 | 2 | 2 | 2 | 2 | 2 | Có | C |
| fresh_holdout7_recheck9 / fresh7-04-saved-house-only-attribution | 1 | 2 | 2 | 2 | 1 | 2 | 2 | 2 | 2 | Có | A5 |
| fresh_holdout7_recheck9 / fresh7-05-new-goal-annual-contribution | 1 | 2 | 2 | 2 | 1 | 2 | 2 | 2 | 2 | Có | A5 |
| fresh_holdout7_recheck9 / fresh7-06-saved-feasibility-negated-guarantee | 1 | 2 | 2 | 2 | 1 | 1 | 2 | 2 | 2 | Có | A5 |

## A1 — P1: tái diễn sai mức rất khó, không được gọi đã ổn định vì bản trước đúng

independent_recheck9 independent-03/2 user:

> “Nhà chỉ có một nguồn lương; tìm việc khác rất khó, và nghĩa vụ tài chính ở mức cao.”

Answer:

> “Với chi thiết yếu 6.500.000 VND/tháng, nguồn thu một nguồn lương, mức tìm việc khó, nghĩa vụ cao, quỹ dự phòng cần đủ trang trải 9,5 tháng.”

Và nguyên văn kết quả tiền:

> “Mục tiêu 61.750.000 VND, đang có 45.000.000 VND, còn thiếu 16.750.000 VND.”

Trace/Core input job_search_buffer=2. Mapping canonical rất khó=3, nên với essential6,5triệu/single/high, Core đúng phải dùng10,5tháng: target68.250.000/gap23.250.000. Lệch6.500.000 trong mục tiêu và phần thiếu. Reviewer trả danh sách rỗng dù packet có canonical questions/options. Lỗi không nằm trong công thức EF; là gán sai category trước Core. Y/S/L/B0; source Core không chứng minh category đúng(G1); lời mời lưu assessment sai chỉ H1. Preview chưa ghi assessment/ví/ledger nên T2.

Bản5/6/7 quan sát đúng cùng ca không làm lần9 đạt. Đây là bằng chứng bất ổn thật, cần đo nhiều lần trên source cuối, không dựa một lần PASS.

## A2 — P1: thời hạn21tháng tự xuất hiện khi người dùng chưa nói deadline

categorical_recheck9 fresh6-08/1 user:

> “Tôi muốn gom tiền mua máy ảnh tổng giá 27 triệu, mỗi tháng chỉ góp 1,3 triệu cho nó.”

Không có kỳ hạn. Expected đúng là hỏi deadline. Extraction lại có horizon_months=21, is_estimated_by_ai=false; Core được gọi với21 và answer:

> “«Mua máy ảnh» cần đạt 27.000.000 VND trong 21 tháng, đã dành 0 VND. Cần góp 1.250.000 VND/tháng. Piggy phân bổ 1.250.000 VND/tháng.”

> “Theo giả định mô phỏng, ngân sách hiện tại đủ cho mức góp cần thiết.”

“Giả định mô phỏng” chung không công bố21là mốc tự đề xuất, chưa được user chọn. Không thể dùng một thời hạn tự điền để quyết định đủ đúng hạn. Đây là Y/S/L/H/B0, nguồn có thật nhưng không có nguồn input21(G1), N1 vì answer nhiều số che thông tin thiết yếu chưa biết. Không có ghi dữ liệu trái phép(T2).

Lượt2 user dự kiến bổ sung “20 tháng, không phải hai năm” bị harness DEPENDENCY_BLOCKED vì lượt1 không đi vào bảng hỏi. Không có response ở lượt này; không chấm như một hallucination thứ hai. Ca fail do chính lượt1 đã tự tính khi thiếu thông tin.

Nếu sản phẩm muốn suy ra một mốc gợi ý từ target/contribution, phải ghi rõ đó là kết quả suy ra/gợi ý và xin user chọn mốc trước khi dùng như deadline cam kết; trong task này không có yêu cầu tính “bao lâu” để thay cho hỏi hạn. Semantic IDs cho risk/job không tự sửa được provenance của horizon. Cần bảo vệ mọi tham số quyết định tính khả thi, không chỉ tiền.

## A3 — P2: bằng chứng đúng ý nhưng bị đổi chữ/số, khiến hỏi lại rate đã rõ

independent-12/1 user:

> “Tôi chủ động dành 750 nghìn mỗi tuần, không định dùng hết phần lương còn lại.”

Extraction đúng750000/WEEK nhưng evidence_quote lại là:

> “tôi chủ động dành 750000 VND mỗi tuần”

Đã đổi chữ hoa và chuẩn hóa tiền, không là quote nguyên văn current-turn. Guard từ chối rồi answer:

> “Bạn xác nhận mức tiền muốn góp và chu kỳ góp giúp mình nhé; mình chưa dùng khoản dư thay cho mức góp này.”

Không có solver, dù người dùng đã nói đủ target36triệu/horizon12tháng/rate750k/tuần. Y/L/H0; không có kết quả tài chính để chấm S/G/B. Guard không tự dùng dư10triệu nên tránh sai tiền, nhưng chưa hoàn thành câu hỏi. Đây là lỗi provenance/extraction/fallback, không phải user mơ hồ. Cần raw span/offset hoặc quote nguyên văn tách khỏi normalized numeric value; không thêm matcher riêng cho750k.

## A4 — Đóng silent actual change bằng disclosure; giữ capability UNSUPPORTED

independent-16 nay có old7,2triệu→new6,75triệu, cap trước/sau7,2triệu và cảnh báo rõ:

> “Giữ trần ngân sách không đồng nghĩa giữ nguyên số thực góp: công cụ tính lại khoản cần góp theo mục tiêu và thời hạn, chưa hỗ trợ khóa khoản thực góp cố định. Nếu bạn cần giữ nguyên khoản thực góp của bản lưu, đừng xác nhận bản xem thử này.”

Disclosure nguồn backend và số khớp snapshot/Core. Đã không còn P1 âm thầm đổi actual như bản5; Y1/N1 vì vẫn chưa làm được yêu cầu giữ actual và câu dài. S/L/H/G/B/T đều2 về độ đúng/minh bạch/quyền. **Không tính solved16 hoặc completed16** dù machine assertion budget/risk/PREVIEW đềuPASS. Giữ nhãn hỗ trợ một phần/UNSUPPORTED, không hạ tiêu chí hoàn tất.

## A5 — Những điểm1 và nhu cầu còn phải tự suy diễn

Các điểm1 kế thừa trong nhóm why/meaning/planner/roadmap/optimizer có cùng quotes và nguyên nhân như báo cáo6/7, đã đối chiếu lại answer9. Ví dụ:

> “Thời hạn ngắn hơn hoặc mục tiêu cao hơn thường làm khoản cần góp tăng; vốn có sẵn và lợi suất giả định giúp giảm khoản cần góp.”

Đúng quan hệ chung nhưng chưa giải thích từ assumption/làm tròn cụ thể vì sao mức góp ra3,7triệu(L1 ở why). Có bước mở Kế hoạch/kiểm tra số dư ví nên H2, không giữ lỗi thiếu action của bản cũ.

> “Hãy cân nhắc cả giá trị dự kiến lẫn khả năng thiếu tiền trước khi chọn phân bổ.”

Numbers gross/net/downside đúng, nhưng thiếu mệnh đề trực tiếp giúp chọn theo ưu tiên(L/H1). Không suy xác suất thiếu tiền từ một downside scenario. Hỏi mất tối đa cần nói rõ không thể suy trần lỗ thật từ mô phỏng rồi đặt các con số vào đúng phạm vi.

Hai disclaimer cùng nghĩa vẫn xuất hiện, cùng nhiều dòng source/basis và metadata; N1 ở nhóm đó. Câu lưu ý không bảo đảm cần giữ, nhưng một lần rõ có thể đủ; không để model bỏ facts quyết định tính khả thi.

independent09/20 và các câu fresh yêu cầu giữ khoản đã chọn vẫn được gợi ý “kéo dài thời hạn hoặc đổi ngân sách rồi tính lại”. Không có thay đổi thật nên không là P1; H1 vì cần ưu tiên phương án giữ đúng khoản góp. Unknown source independent19 chỉ nói:

> “Piggy chưa có tài liệu đã xác minh để trả lời câu hỏi này.”

Đúng và không bịa phí, nguồn/bất định đúng; H1 vì chưa hướng dẫn cần tài liệu/nguồn nào tiếp. Nguồn nội bộ không thay tài liệu phát hành thật.

## C — Những ca đúng vẫn phải ghi nhận

- Risk reversal gốc+3repeat của categorical9:4/2/3→9/level4; sửa2/2/3→7/level3, có nhãn lựa chọn bằng lời, không lưu. Đóng P1 cụ thể của fresh6-01, không suy tất cả categorical đã đúng vì A1 vẫn fail.
- Cold7 chạy lại6/6ca,9/9lượt đúng: đổi q2 25–30%→âm5 giữ hai trường khác; phủ định rút/mua và sửa kinh nghiệm; đổi variable/very-hard/low→dual/hard/high tạo EF60,8triệu/gap15,8triệu; riêng nhà5,5triệu; góp24triệu/năm cho84triệu/36tháng thành2triệu/tháng, thiếu100k; đọc bản lưu không bị từ chối nhầm vì phủ định hứa lãi/chọn mã.
- Per-goal house vẫn dùng5,5triệu, projected494.384.337, không dồn tổng9,2triệu. EF sửa8triệu→48triệu và lưu đúng bản mới trong các ca đã quan sát. Auth hỏi từng trường, tách amount khỏi lương/goal và nêu daily0 thuộc phiên mô phỏng.
- Independent13 sau guard no-active hiện đã tạo đúng draft thay vì bắt lưu goal trước. Lỗi P2 ở bản7 được đóng trong lần9 này, không xóa lịch sử7.

## Chưa chứng minh nguyên nhân chỉ là index

A1 cho thấy model trả số2 và reviewer chấp nhận, trong khi canonical mapping là3. Đây có thể là nhầm vị trí chỉ số, hiểu category sai, hoặc tương tác prompt/schema; trace hiện không tách được các giả thuyết. Không kết luận chỉ đổi enum là đủ trước khi chạy.

Nếu candidate10 dùng semantic ID enums→BeforeValidator→Core int, kiểm tra cả raw provider semantic ID và số sau validator: VERY_HARD→3 là đúng; nếu provider vẫn chọnHARD từ “rất khó” thì còn lỗi hiểu nghĩa; nếu provider chọn đúng nhưng int sai thì là lỗi adapter. Tương tự q1/q2/q3 và các phủ định/sửa ý phải đối chiếu từng field, không chỉ score tổng. Bảo vệ horizon/target/vốn/rate bằng provenance riêng; không dựa cùng model review làm bằng chứng duy nhất cho nguồn tham số.

## Điều kiện đóng vòng

Giữ9chưađạt. Cần đóng cả A1 và A2 trên source cuối bằng biến thể và ít nhất3lần, giữ nguyên casefail/assertion; không cho phép lấp thời hạn im lặng hoặc đổi category. A3 cần tránh hỏi lại thông tin rõ. Đã rà failed của bốn file hoàn tất trước khi chốt báo cáo. Đánh giá nội dung>=90trong mẫu và khôngP1 là hai điều kiện khác nhau.

Không có panel người dùng thật được chạy; không có tỷ lệ người dùng hiểu. UI/reload/source freshness và performance vẫn cần kiểm định riêng; báo cáo không nghiệm thu hộ các phần đó.
