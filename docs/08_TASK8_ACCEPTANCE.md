# Nghiệm thu task #8

## Kết quả kiểm chứng ngày 26/11/2026

Nhánh triển khai là feat/ai-grounding-evaluation, dựa trên PR #20.
Test offline đạt 292 ca. Đã có Numeric Grounding Check, fallback,
ghép Solver thật và chạy nguyên văn 15 câu của Product qua HTTP ASGI.

| Cấu hình benchmark | Chức năng | Dưới 5 giây | Trung vị | P95 nearest-rank |
| --- | --- | --- | --- | --- |
| Meta Muse Spark 1.3, lượt cuối | 15/15 | 13/15 | 2,781 giây | 9,726 giây |
| Gemini 3.5 Flash Lite, lượt 1 | 15/15 | 15/15 | 1,952 giây | 4,984 giây |
| Gemini 3.5 Flash Lite, lượt 2 | 15/15 | 15/15 | 1,372 giây | 3,866 giây |

Gemini đạt bộ tiêu chí chức năng và thời gian trong cả hai lượt benchmark.
Meta đạt chức năng, chưa đạt thời gian ở mọi câu. Chưa tự đóng issue.
Ứng dụng local vẫn giữ provider hiện tại cho tới khi chốt cấu hình.
Số liệu gốc nằm trong task8_provider_acceptance_2026-11-26.json.

## Những thay đổi đã thực hiện

- Grounding kiểm tra mệnh đề tiền và phần trăm với Solver/policy, thay nội dung
  không kiểm chứng được bằng template chuẩn. Số liệu đúng nhưng dùng cách
  diễn đạt ngoài tập mệnh đề hỗ trợ vẫn có thể bị fallback.
- Backend tự gọi các bước có thứ tự cố định. Model chỉ cần cho đầu vào chưa
  giải được bằng rule. Chế độ chọn tool bằng model còn có thể bật bằng tham số
  rule_routing=False và vẫn có regression test.
- Câu chi tiêu thực tế chỉ tác động cashflow giả lập của lượt preview, giữ
  mục tiêu hiện có. Không tạo thêm lựa chọn ưu tiên nếu user chưa yêu cầu.
- Giảm chi mỗi tháng được kiểm tra không vượt chi biến đổi. Solver tìm kỳ hạn
  sớm nhất có thể cấp vốn theo ngân sách và policy, giữ phần giả định ở preview.
  Không thay ledger hoặc active plan khi chưa có thay đổi thực tế.
- Solver bổ sung estimate_accelerated_horizon vào protocol, không đổi chữ ký
  solve. Khi review cần Dev A đối chiếu phép tính bổ sung này.
- Câu stress test được tính từ projection của mục tiêu được tham chiếu và
  mức giảm trong policy. Giải thích rõ đây là kịch bản, không bảo đảm mức lỗ
  tối đa trong tương lai.
- TCBF trả nội dung trích xuất từ dữ liệu nguồn TCBS đã kiểm tra, có link
  và ngày kiểm tra nguồn. Ngày hiệu lực chưa được nguồn công bố rõ nên giữ
  effective_on=null và nêu trong câu trả lời. Không dùng số thanh khoản policy
  chung thay cho điều kiện cụ thể của TCBF.
- Bổ sung response PRODUCT_QA và sources vào union response, giữ nguyên
  trường/status cũ. UI hiển thị nguồn.
- Gateway Meta thử lại một lần với lỗi tạm thời hoặc output bị cắt, trong
  deadline request chung. Output bị cắt được tăng token cap ở lần thử lại.
  Lỗi không khôi phục được trả lỗi an toàn và rollback.

## Các ca được kiểm tra

1. 45 củ, một năm — giữ đúng tiền và kỳ hạn.
2. 500 cành mỗi tuần — phân biệt góp định kỳ và tổng tiền.
3. Hai mục tiêu và 20 triệu vốn sẵn — giữ dữ liệu và hỏi phân bổ vốn.
4. Bỏ góp quỹ khẩn cấp khi quỹ thiếu — vẫn giữ trần rủi ro.
5. Nhật và cafe — đánh dấu ngân sách giả định để xác nhận.
6. Phòng thân và laptop — hỏi bù, không tự ghi kế hoạch thiếu dữ liệu.
7. Tự do tài chính — hỏi chi tiêu/thu nhập thụ động mong muốn.
8. Ô tô thiếu kỳ hạn — một câu hỏi với lựa chọn 12/24/36.
9. Học thạc sĩ — ngân sách ước lượng, giữ kỳ hạn 24 tháng.
10. Chi bất thường 3 triệu — đúng shock, trả preview.
11. Cắt mua sắm 1 triệu — tính kỳ hạn bằng Solver, trả preview.
12. Stress test — projection và nguồn policy, không bảo đảm lỗ tối đa.
13. TCBF — thời gian thanh toán và phí kèm nguồn.
14. Mã cổ phiếu riêng lẻ — từ chối bằng rule.
15. Cam kết lợi nhuận — từ chối bằng rule.

Mỗi lượt chỉ có tám request model thật. Các câu rõ dữ liệu hoặc có thể xử lý
bằng rule/nguồn đã kiểm tra không gọi model. Tỷ lệ đạt trên là của hệ thống,
không phải tỷ lệ suy luận đúng độc lập của model.

## Cách chạy lại

Từ backend, trong môi trường Python >=3.12 đã cài dependencies dev

    python -m pytest -q
    LLM_PROVIDER=gemini python -m scripts.run_golden_set --output /tmp/golden.json

Lệnh benchmark chỉ đổi provider trong tiến trình, không sửa .env. Cần key
Gemini trong môi trường riêng. Runner dùng SQLite riêng, dữ liệu seed và
không chuyển tiền thật.

Khởi động bản tích hợp theo DATABASE_URL đã chọn, chạy migration rồi server.
Có thể dùng /test-ui để phân tích thu chi và nhập yêu cầu tiếng Việt. Runner
scripts/smoke_http.py kiểm tra bằng server HTTP thật, gồm tạo v1, preview,
v2, draft, thực thi và idempotent retry. Lượt kiểm tra socket mới nhất thành
công. UI được kiểm tra cú pháp và HTTP phục vụ, chưa có browser automation.

## Giới hạn của bằng chứng nghiệm thu

- Hai lượt Gemini thành công không bảo đảm SLA cho mọi câu hoặc mọi thời điểm,
  cũng chưa đo tải đồng thời hay mạng từ người dùng tới backend.
- Độ chính xác chung trên hội thoại ngoài Golden Set chưa được chứng minh.
- Nguồn TCBF là snapshot kiểm tra ngày 26/11/2026, cần cập nhật khi nhà phát hành
  đổi điều kiện. Ngày kiểm tra khác ngày hiệu lực.
- Đây là tra cứu trích xuất có nguồn cho trường hợp TCBF và tính stress theo
  policy. Hybrid RAG đa tài liệu và Memory tầng 3 vẫn thuộc #9.
- AWS/Bedrock chưa được kiểm chứng bằng tài khoản đội.

## Bàn giao luồng #6 → #7 → #8 để review

#6 chuyển câu người dùng thành mục tiêu typed hoặc một câu hỏi bổ sung.
#7 đọc memory, gọi Cashflow/Solver, trả preview và chỉ lưu version mới khi
caller xác nhận. #8 kiểm tra phần giải thích số liệu trước khi API trả về.
Các con số đầu tư do Core tính; khi có số sai hoặc cách diễn đạt chưa được
kiểm chứng, response dùng fallback từ Solver.

Đã kiểm tra thêm qua server HTTP thật với Gemini trong tiến trình test.
Luồng tạo v1 → preview → xác nhận v2 → draft → execute → retry → đọc DB đều
thành công. Có thêm ca hỏi kỳ hạn → trả lời “18 tháng” → READY, và trả nguồn
TCBF qua cùng endpoint. Thử nghiệm dùng DB Sandbox riêng.

Phạm vi toàn hệ thống được kiểm tra ở đây gồm API, các service #6–#8, Core,
DB và Simple Test UI phục vụ từ backend. Frontend Next.js chính thức chưa
được khởi tạo package.json. Job Frontend Lint & Build có thể xanh do bỏ qua
các bước khi không có package.json, nên không dùng job đó để tuyên bố đã
nghiệm thu giao diện Next.js.

Đã thử kiểm tra thao tác UI tự động nhưng browser access host không khả dụng.
Chưa xác nhận chuỗi click bằng trình duyệt. Kiểm tra cú pháp JS và HTTP vẫn có.

Đề xuất review/merge PR #20 trước PR #8. Nhánh #8 chứa các commit nền của #20,
nên PR tới main sẽ còn hiển thị phần nền cho tới khi #20 được merge.
Các điểm cần Dev A review gồm Solver horizon, protocol bổ sung và response
PRODUCT_QA. RAG đa tài liệu, Memory tầng 3 và deploy AWS vẫn thuộc các task sau.

Để thử cấu hình đã đạt benchmark, đặt GEMINI_API_KEY trong .env riêng rồi từ
backend chạy

    DATABASE_URL=sqlite:///./fintech_sandbox.db python -m alembic upgrade head
    LLM_PROVIDER=gemini python -m uvicorn app.main:app --env-file ../.env --port 8000

Mở http://127.0.0.1:8000/test-ui hoặc /docs. Chọn Tuấn Kiệt, phân tích thu chi,
rồi dùng ô yêu cầu tiếng Việt. Các lệnh này chọn Gemini trong tiến trình chạy
và không sửa provider đã lưu trong .env.


## Sự cố phát hiện trong lượt bàn giao

Lượt hỏi bù bổ sung qua HTTP thật gặp Gemini HTTP 503 ở lần gọi đầu.
Điều này xảy ra sau hai lượt Golden Set đạt 30/30, nên không được suy từ
benchmark thành cam kết dịch vụ luôn khả dụng. Đã thêm retry một lần cho
lỗi Gemini tạm thời, dùng chung ngân sách retry với JSON validation và
deadline request. Tôn trọng Retry-After dạng số, không retry 400/401 hoặc
Retry-After vượt thời gian còn lại. Test HTTP 503 → thành công đã đạt.
Nếu provider tiếp tục lỗi thì API trả 503 và rollback.

Browser automation chưa chạy được vì browser access host không khả dụng.
Job frontend trong CI có thể bỏ qua build do dự án Next.js chưa khởi tạo.
Đây là các giới hạn cần giữ trong PR và quá trình nghiệm thu UI.
