# Bàn giao kỹ thuật Piggy — TD26-YX5VUT

Ngày rà soát: **03/12/2026**. Phạm vi là code/config đang chạy trên AWS và phần bài nộp
đội cung cấp trong email BTC; không tự xác nhận các điều khoản thể lệ chưa được cung cấp.

## Đối chiếu yêu cầu BTC

| Yêu cầu | Tình trạng / nơi kiểm tra |
| --- | --- |
| Sản phẩm dùng trực tuyến, không phụ thuộc máy local | AWS EC2, HTTPS tại https://piggy.13-214-159-125.sslip.io/app; không cần đăng nhập. Tắt laptop không tắt server. |
| AI là thành phần cốt lõi | AI hỗ trợ phân loại, hiểu yêu cầu, điều phối công cụ và giải thích. Solver/ledger chịu trách nhiệm số và ghi sổ. OpenAI thật đã gọi thành công trên AWS, không fallback trong probe. |
| Toàn bộ source ZIP + README cách chạy/công nghệ/khai báo | README gốc, THIRD_PARTY_NOTICES.md, inventory docs/legal và scripts/build_submission.py. ZIP tạo từ commit đã chốt, có manifest SHA-256, không chứa secrets hay dependency binary. |
| Tài sản có sẵn và giấy phép | Đã liệt kê mã nền của thành viên, Codex/Claude Code, asset Piggy, Be Vietnam Pro, dependency và nguồn dữ liệu. Điểm cần xác minh ITN thượng nguồn ghi bên dưới. |
| PDF hướng dẫn ≤1 trang A4 | Thành viên phụ trách tài liệu xuất PDF, ghi URL và “không cần đăng nhập”, dùng hồ sơ mẫu; link Markdown trong repo không thay thế PDF. |
| Slide PDF ≤10 trang | Thành viên phụ trách slide; mô tả đúng OpenAI/solver/kho tham chiếu, tránh ghi runtime Bedrock/AgentCore hoặc RAG hoàn chỉnh. |
| MP4 ≤3 phút | Thành viên phụ trách quay sản phẩm đang chạy thật; link trực tiếp file trên Drive, “bất kỳ ai có link — người xem”. |
| Sản phẩm hoạt động đến hết 11/12/2026 | Cần người trực vận hành, xác minh hạn sandbox/credit và hạn mức OpenAI. Chưa có bằng chứng BTC đã cam kết hạn tài khoản. Không Stop/Start EC2 vì IP có thể đổi. |
| Nhận diện sản phẩm | Piggy có thương hiệu riêng. Không có chữ MoMo trong các màn live được tìm qua source TSX; tài liệu cũ có nhắc MoMo như bối cảnh. Đội cần duyệt slide/video theo hướng dẫn BTC. |
| Nộp bài đúng tài khoản/mã đội, đủ tất cả thành phần | Trưởng nhóm thực hiện. Hạn theo email BTC: 23:59:59 03/12/2026; bài gần nhất thay thế toàn bộ bài cũ. Không gửi repo URL thay cho source ZIP. |

## Bằng chứng kỹ thuật đã chạy

- Code nghiệp vụ AWS bắt nguồn `develop` 336970d; thêm các commit deploy 1b38292,
  453abe3 và bỏ Basic Auth 0c8ffe9. Các thay đổi bàn giao tiếp theo chủ yếu là tài liệu,
  inventory và script đóng gói; `.env.example` sửa API base local về `/api/v1`.
- PostgreSQL mới khởi tạo thành công; Alembic head `0007_command_receipts`; service migrate
  `Exited (0)`; backend/frontend/db healthy.
- HTTPS từ máy ngoài: `/app`, `/health`, `/api/v1/planner/personas` trả 200 không credentials.
- Kiểm thử API trực tiếp trên AWS (phiên riêng) hoàn tất hai kỳ: chặn giao dịch chưa phân loại;
  kỳ 1 và retry không trừ trùng; kỳ 2 chi sửa xe 5 triệu → góp 5,4 triệu → ví 9.652.500đ.
- Chat API AWS trả tác động dài hạn Mua nhà 401.064.061đ sau giảm góp kỳ này; không yêu cầu
  góp bù khi kịch bản cơ sở còn đủ. Kịch bản của bản lưu cơ sở được giải thích riêng:
  403.972.885đ dự kiến, 358.727.922đ bất lợi, thiếu 41.272.078đ với mục tiêu 400 triệu.
- Probe gateway trong container AWS: OpenAI `gpt-5.4-mini`, status ok, fallback false.
  Không coi probe độc lập này là trace chứng minh từng bước chat đều gọi model thành công.
- CI PostgreSQL ban đầu phát hiện một assertion chỉ dùng được với SQLite trong test đồng thời.
  Đã sửa test quan sát SQL ghi trước NLP thay vì giả định transaction đọc của PostgreSQL
  giống SQLite; vẫn kiểm tra tác động đồng thời bị từ chối 409. Test này đạt trên cả hai DB;
  không thay code runtime. Kết quả CI toàn bộ cuối xem trên PR.
- Các kiểm thử trước deploy: backend 1035 test SQLite, 59 test trọng yếu PostgreSQL,
  frontend lint/typecheck/build và retry tests đạt. Kết quả CI đầy đủ của PR xem trên GitHub;
  không thay kết quả PR bằng những con số lịch sử này.

Kiểm thử AWS vừa nêu qua HTTP API nội bộ container, không phải tự động thao tác UI hoặc
kiểm tra nghiệp vụ đi xuyên proxy HTTPS. HTTPS đã kiểm riêng ở mức truy cập. Thành viên quay
video cần tự chạy lại UI trên link public; chưa đánh dấu UI end-to-end đã được kiểm chứng lần này.

## Giới hạn đã biết, không sửa thêm trong đợt bàn giao này

- Chat có thể tạo lại đề xuất góp: phiếu cũ bị chặn 409, phải lấy đề xuất mới trước xác nhận.
  Backend đã hoàn tất khi dùng đề xuất mới; chưa xác minh phục hồi UI có trơn tru.
- Có lượt giải thích còn đề nghị đối chiếu khoản chi đã ghi; không ghi tiền trùng trong ca đã kiểm.
- Public không có tài khoản người dùng hay quota riêng từng người. Chỉ demo bằng dữ liệu mô phỏng.
- API key, database, SSH key và mật khẩu AWS không nằm trong source ZIP/PDF/video.
- Nhóm xác nhận mã Fintech-Sandbox-API thuộc thành viên. Header ITN nguồn nhắc Zalo AI Challenge
  nhưng chưa có URL/license đi kèm; cần tác giả xác nhận chỉ tham khảo ý tưởng/quy tắc hay có sao chép
  mã thượng nguồn. Nếu có sao chép, bổ sung nguồn, giấy phép và notice tương ứng trước khi khẳng định
  đã đáp ứng đầy đủ quyền sở hữu. Không giả định badge MIT của repo nguồn bao phủ mọi phần.

## Checklist chuyển cho các thành viên

- Dev: merge PR, giữ commit và SHA-256 ZIP; backup DB; cung cấp URL và cấu hình vận hành qua kênh riêng.
- Người quay: dùng link AWS, hồ sơ mẫu, hai kỳ và chi đột xuất; không quay terminal chứa secret.
- Người làm PDF/slide: nêu sandbox, giả định lợi suất, nguồn số; không cần tài khoản dùng thử;
  dùng kiến trúc thực tế và khai báo AI/tài sản trong repo.
- Trưởng nhóm: mở thử sản phẩm và video bằng trình duyệt/mạng khác, rà giới hạn trang/phút,
  tải ZIP + các PDF lên form đúng mã TD26-YX5VUT và đủ thành phần mỗi lần nộp.
