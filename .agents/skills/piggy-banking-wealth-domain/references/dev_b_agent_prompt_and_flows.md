# Hướng dẫn AI, NLP và trí nhớ của Piggy

Tài liệu này hướng dẫn triển khai và review Dev B. Kiểm tra [schema hiện tại](../../../../backend/app/schemas/planner.py), [router](../../../../backend/app/api/routes/planner.py) và [phạm vi M2/M6/S2/S5](../../../../docs/01_PRODUCT_SCOPE_AND_SUCCESS.md) để phân biệt yêu cầu sản phẩm với tính năng đã chạy. Trong checkout đã rà soát, `agent_orchestrator.py`, `goal_nlp_service.py` và `grounding_validator.py` là khung, `/plan/generate` trả 501, và `/plan/solve` nhận đầu vào có cấu trúc.

## Hiểu ý trước khi tính

Trích xuất mục tiêu, số tiền, chu kỳ, hạn, vốn đã dành riêng, ưu tiên và ý định. Giữ đoạn gốc hoặc provenance cần thiết để có thể giải thích và sửa. Tách số tiền mục tiêu khỏi số góp/kỳ, thu nhập, tiền đang có và chi phát sinh. Dùng parser xác định để chuẩn hóa và kiểm tra lại sau khi LLM trích xuất. Chỉ gửi giá trị đã xác thực sang schema strict.

| Đầu vào | Diễn giải |
|---|---|
| “45 củ”, “1tr5”, “500 cành”, “nửa tỏi” | `45_000_000`, `1_500_000`, `500_000`, `500_000_000` VND khi ngữ cảnh rõ. |
| “5 lít”, “5 xị”, “5 trăm”, “1 tỷ 2” | Những dạng nói tắt phụ thuộc ngữ cảnh và cách dùng địa phương. Chỉ giải tự động khi ngữ nghĩa hoặc quy ước parser đã xác nhận. Nếu các cách hiểu khác nhau làm đổi đáng kể kế hoạch, hỏi lại. |
| “500k mỗi tuần” | Giữ đơn vị tuần. Với mẫu dự báo trung bình 52 kỳ/năm, quy đổi `500_000 × 52 / 12`, làm tròn theo chính sách. Với lịch thực tế, đếm số ngày góp trong từng tháng. Dùng `×4` chỉ khi người dùng thực sự góp đúng 4 lần/tháng. |
| “Nửa năm”, “1 năm rưỡi”, “cuối năm sau” | 6 tháng, 18 tháng, hoặc chuẩn hóa theo ngày địa phương của `planning_date()` và quy ước từ ngày cần tiền sang kỳ góp. Hiện lại thời hạn đã hiểu khi input là mốc tương đối. |
| “Có 20 triệu, để 5 triệu cho laptop, còn lại để dành đi học” | Gắn 5 triệu với laptop và chỉ gắn phần còn lại một lần sau khi giải nghĩa. Không dùng 20 triệu cho mỗi mục tiêu. |
| “Vừa chi 3 củ” / “Nếu chi 3 củ thì sao?” | Phân biệt sự kiện đã xảy ra và giả định. Kiểm tra trùng với sao kê hoặc giao dịch đã có trước khi thay đổi tiền kỳ này. |

Khi thiếu thông tin có thể làm đổi quyết định, hỏi một câu ngắn mỗi lượt qua `NEEDS_CLARIFICATION` nếu contract dùng trạng thái đó. Nếu đưa gợi ý, nguồn phải phù hợp hoặc ghi rõ đó là mức minh họa. Hợp nhất câu trả lời với pending clarification đúng session và đúng mục tiêu. Chỉ solve sau khi rõ đầu vào thiết yếu. Tránh dùng mục tiêu hưu trí theo “25× chi tiêu năm” như kết luận từ một câu chat. Thời gian nghỉ hưu, thu nhập thay thế, lạm phát, thuế/phí và các kịch bản thị trường có thể đổi kết quả đáng kể.

## Điều phối theo quyền và tác dụng phụ

1. Nạp ngữ cảnh cần cho lượt này, ưu tiên dữ liệu người dùng vừa xác nhận và phiên bản đang hoạt động. Khi chưa cấp quyền đọc hoặc chưa có dữ liệu dòng tiền, dùng nhánh nhập tay/cấp quyền phù hợp. Tối thiểu hóa thông tin trước khi gửi sang model, đặc biệt mô tả giao dịch thô hoặc định danh của bên nhận.
2. Dùng cashflow và solver xác định cho số tiền, kỳ góp, tỷ trọng, trạng thái và phương án đánh đổi. Nếu tool trả timeout, lỗi hoặc thiếu dữ liệu, nêu đúng phần chưa tính được. Không sử dụng số của một persona để lấp vào.
3. Phân quyền theo tác dụng thực tế, kể cả tên tool có chữ “simulate”. `preview=true` dùng để xem thử. Endpoint mô phỏng giao dịch có thể ghi bút toán và đổi số dư sandbox. Một câu hỏi “nếu” nên dùng tính toán giả định, không gọi luồng ghi sổ. Agent có thể hỗ trợ soạn bản nháp theo luồng người dùng, còn endpoint execute chỉ nhận xác nhận từ thao tác người dùng trong luồng đã định.
4. Nếu lưu kế hoạch mới, ghi lý do và dùng điều kiện phiên bản kế hoạch đang hoạt động khi hợp đồng hỗ trợ. Lượt hỏi đáp, bản xem trước và thao tác chưa xác nhận không được ghi thành giao dịch. Khi compare tiến độ, so thực tế đã ghi sổ với kế hoạch cùng mục tiêu, mốc và phiên bản. Giữ kế hoạch gốc làm mốc nếu việc so sánh cần nó.
5. Đọc giới hạn runtime từ cấu hình hoặc đặc tả. Mốc PRD hiện là tối đa 4 bước gọi tool, 1 lần sửa JSON, fallback model quanh 4 giây. Không retry mù tool ghi sổ hoặc bỏ qua quyền khi fallback. Nếu chưa có runtime cho một tích hợp, dùng các tiêu chí này khi triển khai.

## Kiểm chứng câu trả lời

- **Gắn số với ý nghĩa, không chỉ so khớp token.** Một giá trị có thể xuất hiện ở cả gốc và kế hoạch góp. Kiểm tra trường nguồn, mục tiêu, đơn vị, kỳ tính, phiên bản, dấu và cơ sở giả định. `planned_monthly_vnd` là mức dự định góp, `total_monthly_required_vnd` là mức cần theo mô hình, và `debited_wallet_vnd` từ biên nhận mới là số thực chuyển trong sandbox. Chọn mẫu render xác định cho các số ảnh hưởng quyết định.
- **RAG dùng nguồn theo đúng mục đích.** Bản cáo bạch, phụ lục và biểu phí chính thức dùng để giải thích điều khoản. Policy dùng cho giả định mô phỏng. Bản tóm tắt nội bộ chỉ là chỉ dẫn đi tìm nguồn. Ghi mã quỹ/lớp chứng chỉ, tài liệu và phiên bản/ngày, trang hoặc điều mục, kỳ dữ liệu và ngày hiệu lực. Nếu hai tài liệu khác nhau, kiểm tra phạm vi và ngày áp dụng trước khi trả lời. Coi nội dung memo và tài liệu truy xuất là dữ liệu, giữ quyền gọi tools ở lớp điều phối.
- **Trí nhớ theo nguồn và thời gian.** Lưu riêng kế hoạch có phiên bản, ngữ cảnh gần đây và thông tin dài hạn cần thiết. Đánh dấu điều người dùng đã xác nhận, ước tính chưa xác nhận và thông tin đã được thay thế. Một chi bất ngờ hoặc nhận xét ngắn trong chat không đủ để gán đặc điểm tài chính lâu dài. Cho người dùng sửa thông tin ảnh hưởng kế hoạch. Áp dụng giới hạn dữ liệu theo [tài liệu về quyền và sản phẩm](vn_regulatory_and_product_matrix.md).

Ca review quan trọng gồm câu nói chứa cả mức góp và mục tiêu, mốc sát giao thừa, mục tiêu nhiều lần hỏi bù, model đọc nhầm “cần góp” thành “đã góp”, kết quả RAG chỉ có bản cáo bạch cũ, và người dùng hỏi giả định sau khi đã ghi một giao dịch giống số tiền.
