# Kiến trúc AI hiểu ngữ nghĩa và thực thi có kiểm soát

Yêu cầu bổ sung của người dùng: hệ thống phải thích ứng với câu mới, không tiếp tục lấy việc thêm từ khóa làm hướng sửa chính. Kết quả vòng rule-based trong REPORT.md chỉ là mốc đối chiếu trước thay đổi này.

**Trạng thái source10: chưa đạt nghiệm thu.** Đã thay hợp đồng categorical gửi model và có kết quả focused tốt hơn, nhưng temporal provenance và vai trò khoản cắt chi bổ sung vẫn có P1 mở. Đo broad với full model đang tiếp tục; không dùng kết quả focused hoặc unit test để tuyên bố hoàn tất.

## Luồng áp dụng

1. Nạp bản kế hoạch có phiên bản và căn cứ tính, nguồn lựa chọn rủi ro/ngân sách, ngữ cảnh gần và câu hỏi đang chờ. Phân biệt pending của planner, Core và semantic router. Clarification ID quyết định luồng được tiếp tục; chuyển nhiệm vụ phải tách khỏi luồng cũ.
2. `semantic_router.py` gọi model với danh mục công cụ và schema riêng cho arguments của từng action. Model hiểu câu tự nhiên, chọn hành động, chọn mục tiêu và đề xuất dữ liệu; không tự cấp quyền ghi. Luồng HTTP bật semantic routing và semantic contract checks; đường legacy còn để đối chứng/hồi quy.
3. Backend kiểm tra allowlist, kiểu, tool/arguments, nguồn và đơn vị của tiền. Sau đó lượt `SemanticInputReview` trả **các lỗi cụ thể**, gồm `parameter_issues` và `unhandled_inputs`, mỗi lỗi có loại và trích dẫn. Reviewer không tạo câu hỏi, không đòi người dùng nói những trường họ chưa cung cấp, và không dùng nhận xét tích cực như phán quyết từ chối. Backend mới quyết định sửa một lần, chuyển planner, hoặc hỏi bù.
4. `core_chat_service.py` sở hữu danh sách trường bắt buộc, thứ tự hỏi và các lựa chọn. Null khi người dùng chưa nói là trạng thái thiếu thông tin bình thường. Khi sửa vẫn thất bại, `_validation_failed_fields` báo các slot phải bỏ trước khi persist. Nếu mechanical failure khiến lượt semantic review chưa chạy, router đánh dấu cả inherited nonnull thuộc tool cần kiểm lại. Core lưu `unresolved_fields` cùng mọi câu hỏi; continuation giữ cờ và bỏ giá trị cũ cho tới khi có arguments nonnull mới không bị reject. Các optional goal/risk/budget đã bị đánh dấu cũng phải được hỏi đủ trước khi tính; không rơi về mặc định hoặc risk/budget của bản lưu để né câu hỏi. Candidate chưa kiểm chứng không trở thành collected đáng tin chỉ vì qua một lượt hỏi bù.
5. Core nhận dữ liệu typed và tính theo policy. `planning_options.py` giữ risk input và budget của bản lưu khi sửa một tham số; thay đổi từ UI phải có `risk_level_explicit`, còn mức góp theo tuần/tháng/năm đi qua slot typed có nguồn và quy đổi xác định. Suitability cap vẫn áp dụng sau đó. Consent, ownership, preview, xác nhận lưu và mọi quyền ghi do backend quyết định. Model không có công cụ chuyển tiền tùy ý.
6. Backend dựng các phát biểu tài chính từ kết quả Core. `grounded_composer.py` cho model chọn focus và thứ tự **ID của các section có sẵn**; model không viết lại câu, số, vai trò tiền, kết luận hoặc quyền. Renderer chỉ ghép nguyên văn từ catalog và tự thêm mọi section bắt buộc. ID lạ hoặc lỗi model dùng thứ tự dự phòng xác định. Các phân bổ tối ưu có thể ẩn khi không phải trọng tâm; khi focus=allocation thì giữ đủ phân bổ. Nguồn có cấu trúc tiếp tục gắn với câu trả lời và lịch sử.
7. Ghi trace action, issue review, tham số/căn cứ Core, outline, trạng thái pending và thay đổi dữ liệu. Đánh giá kết quả và tác dụng phụ, cho phép nhiều đường tool khi hợp lệ nhưng không cho thay budget/risk hay biến bản lưu thành một kịch bản mới mà không nói rõ.

Không đồng nhất JSON đúng schema với hiểu đúng; trích dẫn có số chưa chứng minh đầy đủ vai trò của số. Issue review vẫn do model thực hiện và có thể bỏ sót hoặc gán lỗi sai. Các câu trong composer là bất biến **sau khi backend dựng**, không phải sự bảo đảm rằng phép tính, dữ liệu nguồn hoặc câu backend đã đúng.

## Diễn giải đang dùng trong production

Đường Core `PRODUCT_QA` trong `agent_orchestrator.py` dùng `compose_grounded_answer` khi bật semantic narration. Model chỉ tổ chức các phát biểu đã có. File `evidence_narrator.py` và test freewriter/critic còn trong cây để đối chiếu, nhưng luồng production này không dùng freewriter rồi nhờ cùng model tự chứng nhận câu tài chính.

Catalog hiện được tách theo dòng từ reference backend, chưa phải một hệ fact ID dùng chung cho mọi endpoint. Hầu hết dòng là bắt buộc, nên model chủ yếu thay thứ tự; phần giải thích không thể tự thêm một quan hệ nguyên nhân mà backend chưa dựng. Câu trả lời của planner/solver, câu hỏi bổ sung, bản xem trước đánh giá và các nhánh tài liệu riêng vẫn dùng renderer/hợp đồng tương ứng; không mặc định mọi câu chat đều đã qua composer.

Đây là đánh đổi chủ động: giảm khả năng model đổi vai trò tiền hoặc phát biểu quyền, đổi lại câu có thể dài, lặp disclosure, ít thích ứng văn phong và kém tự nhiên hơn freewriter. Muốn giải thích tốt hơn phải bổ sung fact/câu backend đúng nghiệp vụ, giữ nguồn và kiểm chứng, rồi mới cho outline chọn cách tổ chức. Đổi thứ tự câu không thay thế được một lời giải thích còn thiếu.

## Biên kiểm chứng và pending

Issue-only review tách hai việc: model nhận diện vấn đề ngữ nghĩa; backend quản lý trạng thái và điều kiện đủ dữ liệu. Một danh sách issue rỗng không phải chứng minh toán học rằng mọi tham số đúng. Trường có nguồn từ bản lưu/collected khác với số mới trong câu hiện tại; nguồn cũ chỉ hợp lệ khi vẫn đúng goal, phiên bản và ràng buộc hiện tại.

Các regression biên kiểm chứng bao gồm: người dùng sửa một giá trị nhưng candidate giữ đúng giá trị inherited cũ; hai lượt repair thất bại không được lưu số tiền mới chưa kiểm chứng vào pending; unsupported fixed actual contribution phải được hỏi rõ dù reviewer liệt kê goal change trước hay sau. Không được coi một quote hợp lệ của issue đầu tiên là đủ để bỏ kiểm quote của các issue sau.

Finding trước đây tại `VALIDATION_BOUNDARY_RESIDUAL.md` đã được sửa trong source6 bằng trạng thái unresolved nói trên. Regression đã bỏ xfail và dùng stored risk input 5, inherited risk 4, yêu cầu mới 2: sau khi chỉ trả lời goal/budget, hệ thống phải hỏi risk; chỉ khi risk 2 được xác thực mới gọi Core. Boundary + semantic contract + Core suite đạt 33/33 trước freeze source6. Đây là bằng chứng runtime bằng model giả lập cho biên trạng thái; không phải kết luận rằng real model luôn hiểu đúng mọi lời sửa đổi. Kết quả real-provider phải đọc theo transcript và source manifest của từng lượt, không thay bằng kết quả unit test.

Guard nguồn tiền bản lưu có phạm vi hẹp: một goal, goal ID khớp hoặc được xác định duy nhất, funding basis là saved plan và số bằng đúng planned của snapshot thì không cần bịa quote mới trong câu hiện tại. Đây chỉ là chấp nhận provenance backend để tiếp tục semantic review; không bỏ reviewer. Tổng planned của nhiều goal không tự thành budget riêng của một goal. Quote mới và quote trong issue chỉ được bỏ một cặp dấu ngoặc kép ngoài cân bằng nếu phần bên trong nguyên văn; không fuzzy-match, không cắt một số ra khỏi token số lớn hơn hoặc số thập phân.

Khi chưa có active goal, ba action phụ thuộc kế hoạch đã lưu — đọc khả thi, dựng các pha và tối ưu — được chuyển planner để thu thập mục tiêu thay vì gọi helper không đủ đầu vào. Kiểm tra capability này chạy **sau** bước chuẩn hóa resume để old Core pending không thể đổi ngược delegate thành một helper vẫn chưa có goal.

Quyền sở hữu trạng thái cũng do server xác định: clarification ID trùng pending planner CREATE/ADJUST và mode=continue thì phải tiếp tục planner, kể cả đã có một goal khác đang lưu và model tự tạo resume_action=roadmap. Câu trả lời chỉ có thời hạn là slot của operation đang chờ, không tự thành một yêu cầu vẽ pha. Mode=switch vẫn cho phép chuyển sang nhiệm vụ mới. Hai loại guard — operation ownership và capability đầu vào — cần được áp sau các phép chuẩn hóa liên quan để không bị một nhánh resume phía sau vô hiệu hóa.

Canonical questionnaire đi cùng prompt ban đầu dù chưa có pending, và xuất hiện trong mô tả field của JSON schema gửi provider. Với risk q2, reviewer phải đối chiếu cả lợi nhuận và mức lỗ của cùng một lựa chọn; không suy chỉ số theo một phần câu hoặc điểm chung. Bản xem trước risk in ba nhãn lựa chọn từ chính Core input trước điểm đánh giá, để người dùng có thể phát hiện diễn giải sai. Metadata/HTTP test xác nhận đường truyền này, không thay thế phép đo model hiểu lời nói tự nhiên.

Yêu cầu đối chiếu snapshot với thu chi server đã cập nhật khác với việc người dùng vừa báo một shock mới; không tự tạo thêm shock vì câu hỏi chỉ nhắc dữ liệu hiện có. Với ADJUST, backend hiện nói rõ khi planned thực góp thay đổi so với bản lưu: giữ budget ceiling không đồng nghĩa khóa actual contribution. Công cụ chưa hỗ trợ ràng buộc fixed actual phải nói giới hạn và cho người dùng quyết định, không giả vờ đã thực hiện.

## Hợp đồng categorical của source10

Chỉ thêm nhãn lựa chọn vào prompt chưa đủ: trên source trước, cả extractor và reviewer vẫn có lúc đồng thuận sai giữa “khó” và “rất khó”. Source10 đổi **kiểu dữ liệu trong schema gửi provider** cho `q1_loss_reaction`, `q2_return_volatility`, `q3_experience` và `job_search_buffer`: model chọn semantic ID có nghĩa thay vì tự gán chỉ số. Ví dụ `WITHDRAW_PART`, `RETURN_8_11_LOSS_15`, `BONDS_OR_GOLD`, `VERY_HARD`; mỗi field description gắn toàn bộ ID với lựa chọn canonical tương ứng, gồm cả lợi nhuận và mức âm của q2.

`Annotated[original_type, BeforeValidator(..., json_schema_input_type=...)]` cho validation JSON schema chỉ liệt kê semantic string IDs hoặc null. Validator ở biên đổi ID sang **Core integer hiện có**: `WITHDRAW_PART`→2, `RETURN_8_11_LOSS_15`→3 và `VERY_HARD`→3. Core, phép tính, comparison, pending và packet reviewer tiếp tục dùng mã số nội bộ; không đổi policy hoặc thêm một lớp model để tính điểm. Fixtures/Core objects dùng integer vẫn tương thích. Đây là hợp đồng provider mới, không phải yêu cầu người dùng phải nói các ID kỹ thuật.

Dependency tối thiểu đã nâng thành `pydantic>=2.9.0` vì `json_schema_input_type` cho custom validators là tính năng được giới thiệu trong [Pydantic v2.9](https://pydantic.dev/articles/pydantic-v2-9-release). Bộ test ID có **62 passed**, gồm toàn bộ mapping, schema chỉ có ID/null, integer compatibility, ID sai/cross-field bị bác và HTTP `VERY_HARD` tới Core ở mức 3 với toán dự phòng không đổi. Full backend suite được ghi nhận **724 passed**. Các con số này kiểm chứng contract/runtime, không đo tỷ lệ model hiểu đúng người dùng.

Trong focused cùng source10, hai model chạy cùng 8 cases/16 lượt: hai tình huống job và risk, mỗi tình huống lặp bốn lần. Đây không phải 8 nhu cầu độc lập mới.

| Model | Lượt đạt kiểm tra cơ học | Cases đạt toàn bộ lượt | Median, giây | p95, giây |
|---|---:|---:|---:|---:|
| `gpt-5.4-mini` | 15/16 | 7/8 | 4.7385 | 11.118 |
| `gpt-5.4` | 16/16 | 8/8 | 6.303 | 10.088 |

Nguồn: `typed_contract10_mini/functional_summary.json`, `typed_contract10_full/functional_summary.json` và transcript tương ứng. Lượt mini lỗi là **reviewer từ chối sai**: candidate q1 đã bằng 2 (rút một phần), nhưng reviewer lại mô tả candidate đang chọn 4 (cân nhắc mua thêm), rồi hệ thống hỏi lại q1. Không có số tài chính mới bị ghi sai ở lượt này; nhu cầu vẫn chưa hoàn tất vì hỏi thừa từ phán quyết sai. Không chuyển lỗi này thành pass chỉ vì candidate ban đầu đúng.

Full đạt 16/16 trong mẫu này không chứng minh ổn định tuyệt đối hoặc ưu thế có ý nghĩa thống kê. Không quy toàn bộ thay đổi chất lượng cho việc đổi chỉ số sang ID, vì cả schema/mô tả/prompt và hành vi model đều góp phần. Median và p95 của 16 lượt cũng chưa phải phân bố latency đáng tin ở tải thật; cả hai p95 quan sát đều vượt mục tiêu 8 giây. Không suy kết quả focused sang broad đang chạy hoặc mức hiểu của người dùng thật.

## Nguồn nghiên cứu và quyết định

- [Anthropic, Building effective agents](https://www.anthropic.com/research/building-effective-agents) phân biệt workflow và agent, khuyến nghị bắt đầu từ cấu trúc đơn giản, tăng độ phức tạp khi có nhu cầu. Áp dụng router dùng model và công cụ xác định, chưa thêm nhiều agent hoặc chuyển framework khi chưa có bằng chứng lợi ích.
- [OpenAI, Function calling](https://developers.openai.com/api/docs/guides/function-calling) mô tả model chọn công cụ từ định nghĩa và schema strict. Bản này dùng gateway structured output hiện có làm adapter action/arguments để giữ tương thích provider; chưa chuyển transport sang native function_call hoặc Agents SDK. Chính model chọn action, Python chỉ kiểm tra/thực thi.
- [Anthropic, Demystifying evals for AI agents](https://www.anthropic.com/research/demystifying-evals-for-ai-agents) đề nghị đo nhiều lần, lưu transcript/trạng thái thực tế và kết hợp loại bộ chấm. Harness hiện dùng HTTP ASGI, DB tách riêng, trace model/Core, kiểm tra bất biến và chấm nội dung. Các bài chấm thiếu trích dẫn bị loại, không được tính là sản phẩm đạt.
- [OpenAI, Model selection](https://developers.openai.com/api/docs/guides/model-selection) khuyến nghị so sánh cùng đầu vào theo chất lượng, thời gian và chi phí. Giữ model đã cấu hình làm đối chứng để tách tác động kiến trúc; chưa tuyên bố model này là tốt nhất. Bước tiếp theo so sánh mức reasoning và model mạnh hơn trên tập khóa, không đổi model chỉ vì mới hơn.
- [Inspect, Scoring](https://inspect.aisi.org.uk/scoring.html) tách chạy và chấm lại log. Harness hiện đã có review-only nên giữ để tránh chuyển hạ tầng trước khi ổn định ngữ nghĩa. Có thể chuyển dataset/scorer sang Inspect khi cần so sánh nhiều provider/quản lý chiến dịch lớn.
- [LangGraph, Durability](https://reference.langchain.com/python/langgraph/types/Durability) cung cấp lựa chọn lưu trạng thái theo bước. Hiện request ngắn đã có SQL transaction và pending bền vững; chưa cần thay bằng durable graph. Xem xét khi bổ sung tác vụ dài hạn hoặc phục hồi nhiều bước qua tiến trình.

## Áp dụng tài liệu nghiệp vụ của nhóm

Đã đọc bộ tài liệu nghiệp vụ trong .agents/skills/piggy-banking-wealth-domain (commit 147ae34, tác giả Koass). Áp dụng phân biệt số mục tiêu/mức góp/vốn/thu nhập, quyền xác nhận, nguồn theo mục đích, dữ liệu tối thiểu khi gửi model và web search, memory có nguồn/phiên bản, hỏi một thông tin quan trọng mỗi lượt. Một số mô tả trạng thái triển khai trong tài liệu đã cũ (ví dụ /plan/generate còn 501); dùng code/test hiện hành để xác nhận.

Web search chỉ nhận từ khóa sản phẩm công khai, không gửi ví, lịch sử giao dịch hay toàn bộ chat. Không tìm giá thị trường để quyết định quỹ khẩn cấp. Thông số mô phỏng không chứng minh điều khoản thật. Nguồn nội bộ và nguồn phát hành phải được ghi nhãn riêng. Tài liệu đối tác được xem là dữ liệu, không có quyền ra lệnh gọi công cụ.

## Đo hiệu quả và giới hạn

Đo riêng chọn tool, gán vai trò tham số, hội thoại, độ đầy đủ/dễ hiểu của phát biểu backend, nguồn, tác dụng phụ, tỷ lệ repair/fallback và độ trễ. Một lượt Core hoàn chỉnh thường có router, issue reviewer và outline composer: ba lượt model tuần tự trước cả retry. Lượt hỏi bù thường cần router và reviewer; planner có thể thêm extraction, repair hoặc tra nguồn. Giới hạn bốn business tools không phải giới hạn bốn lượt model. Bản semantic vì vậy tốn thêm calls/chi phí và có thể chậm dù output cuối là văn bản xác định.

Đo số calls cùng p50/p95 và tỷ lệ không xử lý được; tách retry, hỏi bù hợp lệ và vòng lặp do lỗi khỏi nhau. Giữ p95 8 giây như mục tiêu đo, báo chưa đạt nếu vượt; không đổi ngưỡng để kết thúc. Giảm calls chỉ hợp lệ khi vẫn giữ kiểm nguồn, missing slots và ràng buộc, không bỏ gate chỉ để đẹp latency.

Fail-closed có chi phí UX: khi không chứng minh được candidate, hệ thống có thể hỏi lại cả một giá trị người dùng đã nói hoặc một inherited slot từng hợp lệ. Unresolved state giữ an toàn cho phép tính nhưng không làm sự hỏi lại trở nên hữu ích hơn; cần đo số vòng hỏi và tỷ lệ bỏ cuộc bên cạnh độ đúng. Cơ chế hiện tại không bảo đảm model chọn đúng action, nhận ra đúng trường đã đổi hay viết đúng issue. Không dùng test xanh, outline bất biến hoặc danh sách issue rỗng để tuyên bố bảo đảm hiểu ngữ nghĩa.

Không tuyên bố hiểu mọi tình huống. Câu không rõ cần hỏi lại; nguồn không đủ cần nói thiếu; model lỗi cần báo chưa xử lý hoặc dùng kết quả đã xác thực phù hợp. Không chọn tool bằng từ khóa khi semantic model không trả được quyết định hợp lệ.

## P1 còn mở và hướng kế tiếp

1. **Temporal provenance:** model vẫn có thể tự điền horizon vừa đủ từ target/contribution dù người dùng chưa cho deadline. Xem `HORIZON_PROVENANCE_REVIEW.md` và ca source9 target 27 triệu, contribution 1,3 triệu/tháng bị gán 21 tháng. Semantic IDs hiện chỉ bảo vệ bốn field categorical, không giải quyết nguồn của horizon. Cần typed temporal evidence gắn đúng goal, quote/anchor/phiên bản được backend cho phép, duration/calendar resolver và pending giữ tiền đã xác minh khi hỏi deadline. Không vá bằng kiểm có từ “tháng/năm”, vì chu kỳ góp và thời lượng chuyến đi cũng có các từ đó.
2. **Khoản cắt chi bổ sung bị dùng như tổng budget:** legacy golden11 trong release9 và release10 vẫn có trace gán 1 triệu tiết kiệm thêm thành toàn bộ mức góp 1 triệu/tháng. Xem `LEGACY_RELEASE9_CONTENT_ADJUDICATION.md`. Đây là P1 vai trò tiền, không phải chỉ sai literal của assertion hoặc tính năng chưa hỗ trợ: Core đã có đường ước tính kỳ hạn từ phần giảm chi. Cần phân biệt typed operation `add` với `set`, giữ baseline contribution/goal attribution, áp delta đúng một lần và dùng Core tính trước/sau. Không đổi expected để hợp thức hóa budget mới trái yêu cầu.
3. **Reviewer phải ràng buộc nhận xét với candidate thật:** bước thử kế tiếp là structured review echo field/proposed ID hoặc mã đã decode, supported ID và quote. Backend đối chiếu echo với chính candidate trước khi chấp nhận issue hoặc clear slot; reviewer không được tưởng candidate=4 khi dữ liệu hiện tại=2. Đây là thay hợp đồng kiểm chứng, chưa được triển khai/chứng minh trong source10. Dù có echo, model vẫn có thể hiểu sai nghĩa; cần đo cả false accept và false reject.

Chỉ sau khi đóng P1 trên source cố định, đo lại regression/broad và một holdout mới chưa dùng sửa mới xem xét nghiệm thu. Các bộ đã mở kết quả để sửa phải gọi là regression. Báo riêng functional checks, content review, calls/latency và các nhu cầu chưa hỗ trợ; không lấy tỷ lệ trung bình cao để che sai tiền, sai kỳ hoặc sai quyền.
