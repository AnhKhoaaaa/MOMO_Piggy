# Hoàn thiện lớp AI và điều phối preview

Bản này xử lý các lỗi ở chuẩn hóa đầu vào, giữ nhiệm vụ, chọn hành động, hỏi làm rõ và giải thích có nguồn. Nhánh dựa trên develop `d7027c8`, bao gồm cập nhật của Khoa trước khi kiểm thử. Không sửa công thức solver, cashflow, execution, schema tài chính hoặc frontend.

## Kết quả bản chốt

| Kiểm tra | Kết quả |
| --- | ---: |
| Toàn bộ pytest | **763 passed, 3 strict xfailed** |
| Hội thoại model thật trên mã ứng dụng hiện tại | **46 ca, 84 lượt** |
| Lượt qua các chốt đã đặt | **84/84** |
| Chốt tiền/hạn, nội dung/nguồn, trạng thái và quyền | **429 chốt, 0 lỗi** |
| HTTP 200 / chặn thiếu consent đúng dự kiến | **83 / 1** |
| Ghi ví hoặc sổ ngoài yêu cầu | **0** |
| Preview tự sửa kế hoạch đang lưu | **0** |
| Độ trễ trung vị / lớn nhất trong vòng chốt | **4,276 / 23,759 giây** |

Vòng chốt dùng provider/model cấu hình `gpt-5.4-mini`, semantic routing/narration và graph đều bật, FastAPI ASGI cùng SQLite mô phỏng độc lập. Hash ứng dụng giữa các shard và mã hiện tại khớp nhau. Đây là số đo theo những chốt cụ thể, **không phải tỷ lệ AI trả lời đúng toàn bộ MVP hoặc mức người dùng hiểu**. Các ca tuần tự/bảo vệ mục tiêu chỉ kiểm tra context và việc không ghi tài chính sai; năng lực Core còn thiếu được tách ở dưới.

Xem [summary](evidence/ready/summary.json), [đầu vào, câu trả lời, nguồn, tham số Core và trạng thái tài chính trước/sau](evidence/ready/evidence.json), [manifest mã nguồn](evidence/ready/manifests.json) và [log pytest](pytest.log). Bằng chứng compact được đưa vào PR; transcript đầy đủ của các vòng vẫn giữ trong thư mục audit tại máy.

Đã thực hiện **6 vòng thay đổi/kiểm thử**, không coi chúng là 6 phép đo độc lập trên một version cố định. Trong các vòng trước đã phát hiện cả lỗi hỏi bù thừa, lặp tác vụ và chốt đánh giá còn thiếu nên vẫn PASS dù chưa hoàn thành yêu cầu. Các chốt vòng cuối bổ sung kiểm tra thật tiền/hạn của lần tính lại, câu trả lời kiến thức và nguồn. [Tóm tắt các vòng](iterations.json) và [bằng chứng lỗi trước sửa](iteration_failures.json) được giữ riêng, không ghi đè bằng kết quả đạt.

## Các hành vi đã sửa

| Vấn đề | Hành vi mới |
| --- | --- |
| Mất số tiền sau khi hỏi xen kẽ hoặc vượt 10 tin | LangGraph quản lý nhiệm vụ preview trong SQL; khôi phục mục tiêu và câu hỏi đang chờ theo phiên |
| Chỉnh preview lại đi tìm cấu hình của bản lưu | Dùng đúng mục tiêu, mức rủi ro và cấu hình của preview, giữ kế hoạch đang lưu riêng |
| Ngân sách yêu cầu bị thay bằng mức đã bị giới hạn bởi dòng tiền | Lưu riêng trần người dùng yêu cầu và ngân sách thực tế dùng trong preview; tính lại theo dòng tiền mới |
| “50 triệu” chưa rõ vai trò rồi “tính lại” mắc ở câu hỏi cũ | Kiểm chứng ngữ nghĩa yêu cầu tính lại; dùng dữ liệu đã chốt, nói rõ số chưa xác định vai trò chưa được áp dụng |
| Tính lại kèm thay đổi mới bị bỏ qua | Vẫn qua trích xuất và kiểm chứng; không dùng đường tính lại nhanh để bỏ mất giá hoặc thời hạn mới |
| Bảng hỏi rủi ro mất câu đã trả lời sau câu hỏi kiến thức | Khôi phục dữ liệu đã chốt chỉ khi AI xác định tiếp tục đúng bảng hỏi; bắt đầu lại không kế thừa |
| Hủy bị đổi thành tiếp tục; ID hỏi bù cũ gây lỗi 500 | Giữ hành động hủy và đồng bộ ID/pending khi đổi nhiệm vụ hoặc quay lại preview |
| “3 củ 5” thành 3 triệu | Chuẩn hóa đầy đủ thành 3,5 triệu; không cắt một phần các đuôi tiền chưa phân tích được |
| Một phần số tiền phức hợp bị dùng như toàn bộ mục tiêu | Không đưa biểu đạt còn phần tiền chưa phân tích vào nhánh trích xuất nhanh; có thể hỏi xác nhận thay vì dùng riêng phần nhỏ nhất |
| Cắt giảm chi 1 triệu thành tổng ngân sách góp 1 triệu | Hợp đồng ngữ nghĩa phân biệt tổng và phần thay đổi; hỏi rõ tổng mức góp thay vì truyền delta vào tham số tổng |
| Hỏi kiến thức cơ bản bị từ chối hoặc chỉ nhận lời mời hỏi tiếp | AI chọn khái niệm trong danh mục có nguồn; không trả thành công nếu chưa có nội dung giải nghĩa |
| Hỏi lợi suất từ đâu bị xem là đòi bảo đảm | Giải thích nguồn giả định mô phỏng và giới hạn; vẫn từ chối yêu cầu cam kết lợi nhuận thực sự |
| Câu hỏi bổ sung không cần thiết khi tiền và hạn đã đủ | Kiểm chứng nhu cầu hỏi bù trước khi bắt người dùng trả lời thêm; không tự bỏ mơ hồ thật |
| Diễn giải gây hiểu nhầm ưu tiên là bảo đảm đúng hạn | Nói rõ đây là ưu tiên ngân sách trong mô phỏng, không bảo đảm thời hạn hoặc bảo toàn vốn ngoài thực tế |

## Cách kiểm soát tính đúng

AI chọn ý nghĩa và hành động theo schema Pydantic. Các lựa chọn như tiếp tục preview, thay nhiệm vụ, tính lại, tổng mức góp hay phần thay đổi được biểu diễn tường minh. Những trường hợp tính lại và hỏi bù có kiểm chứng ngữ nghĩa giới hạn; phần này không được tự cấp quyền lưu hoặc giao dịch.

Backend tiếp tục kiểm tra nguồn của con số, ID phiên/mục tiêu/preview, phiên bản và quyền xác nhận. Core sở hữu phép tính cùng lệnh ghi tài chính. Preview cũ sau một lần chỉnh không được dùng để xác nhận. Lỗi giữa lượt rollback cả chat và task; cập nhật đồng thời bị kiểm tra trước khi ghi.

LangGraph dùng trạng thái có kiểu dữ liệu và lưu trong cùng giao dịch SQL ở cuối mỗi lượt HTTP. Đây chưa phải native checkpointer khôi phục từng node đang chạy. Hỏi xen kẽ giữ nhiệm vụ; dữ kiện tiền không phụ thuộc vào phần tóm tắt hội thoại. Cửa sổ vẫn là **10 tin nhắn**.

## Nội dung trả lời và nguồn

Danh mục giải thích gồm PMT, drawdown, glide path, Pareto, LP, quỹ khẩn cấp, lãi kép, thanh khoản, đa dạng hóa, rủi ro, lạm phát, tiền nhàn rỗi, tiết kiệm với đầu tư và lợi suất mô phỏng. AI chọn khái niệm theo ý nghĩa, gồm câu không dấu và cách nói đời thường; không yêu cầu trùng một danh sách từ khóa.

Nội dung được gắn nguồn trực tiếp theo từng khái niệm. Ví dụ [CFPB về quỹ khẩn cấp](https://www.consumerfinance.gov/an-essential-guide-to-building-an-emergency-fund/) và [lãi kép](https://www.consumerfinance.gov/ask-cfpb/how-does-compound-interest-work-en-1683/), [Investor.gov về thanh khoản](https://www.investor.gov/introduction-investing/investing-basics/glossary/liquidity-or-marketability), [đa dạng hóa](https://www.investor.gov/introduction-investing/investing-basics/glossary/diversification) và [rủi ro](https://www.investor.gov/introduction-investing/investing-basics/what-risk). Đây là nguồn giáo dục tài chính chung, không xác nhận điều khoản sản phẩm hoặc luật tại Việt Nam. Nguồn lợi suất dùng để tính Piggy là policy mô phỏng, không gắn nhầm nguồn giáo dục với mức lãi thực tế.

## Lựa chọn framework

Giữ LangGraph cho vòng đời nhiệm vụ và Pydantic cho hợp đồng có kiểu, kiểm chứng và giới hạn gọi lại. Thiết kế shared state của [LangGraph Graph API](https://docs.langchain.com/oss/python/langgraph/thinking-in-graph-api) phù hợp với nhiệm vụ đang mở. Đã đối chiếu [structured output và validation của PydanticAI](https://pydantic.dev/docs/ai/core-concepts/output/); hiện chưa cần thêm một bộ agent khác trùng chức năng với gateway/Pydantic đang có.

Không bổ sung embedding để giữ số tiền hoặc trạng thái kế hoạch. Các dữ kiện này cần được đọc đúng từ SQL theo ID và phiên bản. Sự cải thiện được đo là của graph kết hợp mô hình trạng thái có cấu trúc và kiểm chứng, không quy toàn bộ cho tên thư viện.

## Phần còn cần Core hoặc dữ liệu nghiệp vụ

- **Lịch góp tuần tự:** “đi Nhật trước rồi mới tập trung mua nhà” cần lịch có giai đoạn/phụ thuộc. Phân bổ ưu tiên mới trên develop chưa tự chứng minh đã đáp ứng lịch tuần tự.
- **Bảo vệ thời hạn dài hạn:** giữ mức góp kỳ này khác với chứng minh mục tiêu vẫn đạt đúng hạn sau biến cố. Không tính các chốt context là bằng chứng bảo vệ thời hạn.
- **Thực góp cố định và phép thay đổi dòng tiền:** đã chặn hiểu delta thành tổng; chưa tự bổ sung năng lực Core để khóa thực góp hoặc tính mọi kịch bản tăng/giảm chi.
- **Ba strict xfail còn lại:** đọc schema kế hoạch cũ, bảo toàn nhãn khoản chi một lần cũ và request ID chống ghi chi phí trùng. Cần adapter/migration và chốt idempotency nghiệp vụ, không sửa bằng prompt.

## Bật và tắt

`LLM_PREVIEW_TASK_GRAPH_ENABLED=true` là mặc định của mã mới khi semantic routing bật. Đặt `false` để quay về luồng cũ. Không cần migration mới và không có thay đổi hợp đồng UI/API công khai. Bản deploy đang chạy không được cập nhật trong công việc này.

Lệnh chạy lại bộ hội thoại và xuất bằng chứng nằm trong [backend README](../../backend/README.md). Tập ca có chủ đích phát hiện lỗi và một model không đại diện cho mọi người dùng, provider hoặc cách diễn đạt. Các kiểm tra văn bản/nguồn không thay thử nghiệm mức hiểu của người dùng thật.
