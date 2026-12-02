# Tính chung mục tiêu mới với kế hoạch đang dùng — 02/12/2026

## Thiết kế đã triển khai

Trong mô hình dữ liệu hiện tại, mỗi session có **một kế hoạch đang dùng chứa nhiều mục tiêu**. Những preview độc lập là phương án so sánh, chưa phải các khoản cam kết. Khi người dùng bổ sung mục tiêu thứ hai, backend tạo đề xuất kế hoạch chung chứa mục tiêu cũ và mục tiêu mới; không tạo hai ngân sách thu nhập độc lập.

```mermaid
flowchart LR
  A[SQL: kế hoạch đang dùng] --> B[AI xác định thêm hay thử riêng]
  B --> C[LangGraph: nhiệm vụ đề xuất]
  C --> D[Core tính tất cả mục tiêu trên một ngân sách]
  D --> E[So sánh mức góp trước và sau]
  E --> F[Người dùng xem và xác nhận]
  F --> G[Kiểm tra dữ liệu còn mới rồi lưu nguyên tử]
```

- **AI hiểu ngữ nghĩa:** phân biệt mục tiêu mới cùng theo đuổi, bản thử riêng, sửa tiếp đề xuất, hỏi kiến thức và hủy đề xuất. Không bắt buộc câu phải có chữ “thêm”. Quan hệ thêm/thử riêng được kiểm tra lần thứ hai với trích dẫn từ câu người dùng.
- **SQL là căn cứ tài chính:** lấy đúng kế hoạch đang dùng, ID mục tiêu, dòng tiền, số dư và tiền đã góp trong session. Không lấy bản preview gần nhất làm cam kết thật; không lấy tóm tắt hội thoại hay embedding làm sổ tiền.
- **LangGraph giữ phạm vi:** nhiệm vụ có `plan_scope`, kế hoạch gốc và trạng thái thu thập/chờ xác nhận/đã xác nhận/đã hủy. Nhiệm vụ thử độc lập vẫn đi qua bộ chọn nhiệm vụ hiện có, kể cả sau khi một bản khác đã được lưu.
- **Core tính một lần:** hợp danh sách theo ID, giữ các mục tiêu cũ, gọi solver trên một ngân sách chung. Giữ mức rủi ro và thời hạn cũ trừ thay đổi có căn cứ. Ngân sách không vượt khoản dư an toàn; trần chung do người dùng nêu vẫn được áp dụng. Mức góp cũ của một mục tiêu không được cộng vào thu nhập mới.
- **Giải thích trước khi lưu:** nêu tổng góp cũ → mới, mức góp từng mục tiêu và ngân sách còn lại của kỳ hiện tại. Nếu không đủ, vẫn hiển thị thiếu hụt và các phương án Core đề xuất, không nói rằng tất cả mục tiêu chắc chắn đúng hạn.
- **Xác nhận có phiên bản:** yêu cầu mới luôn trả preview, kể cả câu “tự lưu luôn” hoặc transport bật `apply_changes`. Lưu qua ID của bản đã xem và quyền ghi hiện có. Đổi preview, kế hoạch thật, dòng tiền, số dư, rủi ro, chính sách hoặc kỳ góp làm xác nhận cũ hết hiệu lực. Lỗi giữa lượt rollback kế hoạch và trạng thái nhiệm vụ.

## Framework

Tiếp tục dùng **LangGraph + Pydantic + SQLAlchemy/SQL hiện có**, không thêm dependency. LangGraph điều khiển vòng đời nhiệm vụ; Pydantic kiểm tra dữ liệu có kiểu; backend và SQL kiểm soát quyền ghi, dữ liệu mới và transaction. LangGraph không tự suy ra các kế hoạch phải dùng chung tiền: đây là chính sách nghiệp vụ vừa được bổ sung.

Phần lưu vẫn là **SQL ở ranh giới request**, xác nhận qua API hiện có. Chưa đổi sang native `interrupt()`/checkpointer để phục hồi từng node. Tài liệu LangGraph phân biệt [checkpointer theo thread và store cho bộ nhớ](https://docs.langchain.com/oss/python/langgraph/persistence), và mô tả [cơ chế interrupt khi cần phê duyệt](https://docs.langchain.com/oss/python/langgraph/interrupts). Với luồng web hiện có, giữ xác nhận ở backend giúp giữ nguyên Core và UI. Chưa cần vector database hoặc một framework agent khác cho phép tính tiền này.

## Lỗi phát hiện và sửa trong vòng này

| Lỗi | Nguyên nhân | Cách sửa |
|---|---|---|
| Thêm mục tiêu mới có thể quên cam kết cũ hoặc cấp lại cả ngân sách cho từng bản | Kho preview và kế hoạch đang dùng chưa có quan hệ nghiệp vụ rõ | Gắn đề xuất với kế hoạch thật; hợp ID mục tiêu và tính một ngân sách chung |
| AI nhầm giá laptop thành mức góp riêng/tháng | Phân loại phạm vi thiếu bằng chứng về tiền định kỳ | Bổ sung ngữ nghĩa/schema, kiểm tra độc lập phạm vi góp và quote |
| Một câu có “cuối năm sau” rồi chốt “24 tháng” bị lấy mốc đầu | Bộ đọc nhanh chọn một mốc và ghi đè kết quả ngữ nghĩa | Chuyển câu nhiều mốc sang NLP; bằng chứng đã xác thực quyết định mốc được chốt |
| “12 tháng” bị gắn loại ngày lịch rồi hỏi lại | Nhãn thời gian từ model sai dù quote đúng | Chỉ phục hồi khi toàn bộ quote là một khoảng thời gian số + đơn vị xác thực; không nhận ngày lịch hoặc chu kỳ góp |
| Chỉnh hạn không có tác dụng khi model đảo thứ tự mục tiêu | Bằng chứng gắn theo index, hoặc nhầm `INHERITED` dù trường đang đổi | Gắn bằng chứng theo ID; thay đổi tường minh không được âm thầm lấy lại giá trị cũ |
| Mở lại preview độc lập sau khi lưu bản khác bị hỏi nhầm đề xuất bổ sung | Bộ phân loại mới gọi mọi `continue` là nhiệm vụ tính chung | Đối chiếu phạm vi thật từ SQL và chuyển preview độc lập về bộ chọn nhiệm vụ cũ |

## Kiểm thử và bằng chứng

| Bộ kiểm tra trên mã cuối | Kết quả |
|---|---|
| Backend pytest, SQLite | **858/858 đạt**, 0 xfailed; [log](evidence/pytest-sqlite.log) |
| Model thật: tính chung cam kết | **12 tình huống / 18 lượt đạt**, 158 chốt kiểm tra; [tóm tắt](evidence/verified_new/summary.json), [hội thoại/Core/trạng thái](evidence/verified_new/evidence.json) |
| Model thật: hồi quy MVP/preview/ngôn ngữ | **46 tình huống / 84 lượt đạt**, 429 chốt; [tóm tắt](evidence/verified_baseline/summary.json), [bằng chứng](evidence/verified_baseline/evidence.json) |
| Model thật: nhiều nhiệm vụ | **12 tình huống / 54 lượt đạt**, 362 chốt; [tóm tắt](evidence/verified_multi/summary.json), [bằng chứng](evidence/verified_multi/evidence.json) |

Tổng model thật trên mã cuối: **70 tình huống / 156 lượt, 949 chốt đạt**, không phát hiện preview tự ghi kế hoạch hoặc ghi ví/sổ ngoài yêu cầu. Model `gpt-5.4-mini`, cả ba cờ graph/task/commitment bật. Manifest của ba bộ khớp mã ứng dụng và toàn bộ YAML dữ liệu hiện tại. Thời gian trung vị bộ mới khoảng **5,14 giây/lượt**, tối đa **10,64 giây**; đây là số đo test, không phải cam kết độ trễ.

Các vòng đầu không đạt được giữ riêng: [vòng 1 — 12/16](evidence/round1/summary.json), [vòng 2 — 15/16](evidence/round2/summary.json), [vòng 3 — 15/16](evidence/round3/summary.json). Chúng khác mã cuối và không được cộng vào tỷ lệ đạt cuối. Vòng hồi quy trung gian còn phát hiện mở lại preview độc lập bị nhầm phạm vi; đã thêm test hồi quy và chạy lại toàn bộ trên mã cuối.

Đọc phản hồi cuối cho thấy phần so sánh nêu rõ tổng/từng mục tiêu trước–sau, giới hạn ngân sách và thao tác xác nhận. Ví dụ dữ liệu tổng hợp: xe cần 3,7 triệu/tháng, thêm laptop cần 4,2 triệu → tổng 7,9 triệu trong khoản dư 10,3 triệu; sửa laptop sang 12 tháng → tổng còn 5,75 triệu, kế hoạch thật chưa đổi. Phép đối chiếu tự động kiểm tra số trong `commitment_impact` khớp output solver. Đây chưa phải đánh giá mức hiểu của người dùng thật.

Các test mới kiểm tra giữ ID/ưu tiên/rủi ro, dùng chung trần tiền, nhiều mục tiêu cũ, hỏi bù sau Q&A, sửa/hủy đề xuất, preview riêng, xác nhận đúng bản, từ chối xác nhận cũ, thay dữ liệu giữa tính và lưu, rollback và giới hạn kỳ đã góp. Test cũ dùng gateway mô phỏng giữ flag mới tắt; test tích hợp mới bật flag. Các bộ model thật bật toàn bộ graph/task/commitment flags, gọi HTTP ASGI và Core thật trên SQL tổng hợp tách biệt dữ liệu deploy.

Mã liên quan:

- `backend/app/services/commitment_planning.py`: phân tích phạm vi, snapshot tài chính và so sánh trước–sau.
- `backend/app/services/preview_task_graph.py`: phạm vi và vòng đời đề xuất.
- `backend/app/services/agent_orchestrator.py`: nối phân tích ngữ nghĩa → Core → xác nhận.
- `backend/app/services/goal_input_evidence.py`: gắn tham số với đúng mục tiêu và câu gốc.
- `backend/tests/test_commitment_planning.py`, `backend/tests/fixtures/commitment_planning_v1.json`: kiểm thử mới.

## Giới hạn cần hiểu đúng

1. **Chưa khóa cứng số thực góp của mục tiêu cũ.** Khi thêm mục tiêu và thiếu ngân sách, Core có thể đề xuất giảm mức góp cũ hoặc kéo dài thời điểm hoàn thành. Nếu người dùng buộc giữ nguyên từng đồng thực góp, hệ thống hỏi rõ thay vì tuyên bố đã hỗ trợ ràng buộc đó. Giữ mục tiêu/ưu tiên không đồng nghĩa bảo đảm ngày hoàn thành.
2. **Chưa có lịch góp riêng cho phần còn lại của kỳ đã góp và các kỳ sau.** Nếu kỳ này đã góp và đề xuất vượt phần ngân sách còn lại, backend chặn lưu để tránh thay trạng thái kỳ cũ rồi dùng lại tiền đã góp. Cần chuyển kỳ và tính lại. Đây không phải bằng chứng đã hoàn thiện bộ lập lịch nhiều kỳ hay tự cập nhật mọi vốn thực góp vào bài toán Core; phần đó cần hợp đồng Core và kiểm thử riêng.
3. Phạm vi là **session hiện tại**, không phải nhận diện người dùng xuyên thiết bị hoặc gộp tiền giữa các tài khoản/phiên không liên quan.
4. Kết quả model thật là mẫu kiểm định, không phải tỷ lệ chính xác toàn bộ MVP hoặc chứng nhận người dùng thật hiểu mọi câu trả lời. Một số tên mục tiêu còn mang cụm lời nói gốc; phản hồi nhiều mục tiêu vẫn khá dài.
5. Không đổi bố cục UI, công thức Core, thêm migration hay cập nhật deploy trong vòng này. Flag bổ sung: `LLM_COMMITMENT_PLANNING_ENABLED=true` (mặc định bật; cần semantic routing và preview task graph).

Mã mới đọc registry cũ bằng các trường tùy chọn có giá trị mặc định. Registry mới có thêm trường JSON nghiêm ngặt, vì vậy khi cần quay về mã cũ trên cùng DB phải dùng bản sao lưu/cách chuyển đổi metadata tương ứng; không mặc định coi downgrade là tương thích hai chiều.
