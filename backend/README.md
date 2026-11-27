# Database & migrations

Chạy các lệnh dưới đây từ `backend/`, sau khi cài `pip install -e ".[dev]"`.

```powershell
# Mặc định: SQLite ./fintech_sandbox.db
alembic upgrade head
alembic current
pytest -v --tb=short
uvicorn app.main:app --reload --port 8000
```

Để dùng PostgreSQL, export `DATABASE_URL` trước khi chạy Alembic và API:

```powershell
$env:DATABASE_URL = "postgresql+psycopg://piggy:piggy_dev_password@localhost:5432/piggy_db"
alembic upgrade head
```

Biến môi trường của process có hiệu lực cho cả API và Alembic. Khi chạy local,
file `.env` không tự được nạp; Docker Compose nạp `.env` theo cấu hình sẵn có.
Engine được khởi tạo khi có request dùng DB, không tự tạo bảng lúc import API.
Mỗi request nhận một SQLAlchemy `Session`; service phải gọi `commit()` để lưu
thay đổi. Lỗi hoặc request kết thúc khi chưa commit sẽ rollback và đóng session.
SQLite bật kiểm tra foreign key trên mỗi connection.

## Hai revision

- `0001_sandbox_core`: `demo_sessions`, `users`, `accounts`, `transactions`,
  `ledger_entries`, `audit_events`, thích nghi từ `Fintech-Sandbox-API`.
- `0002_planner_tables`: sáu bảng planner theo tài liệu kỹ thuật. Mỗi session
  có tối đa một kế hoạch active và không được trùng version. Parent plan và
  metadata giao dịch phải thuộc cùng session. Các cột tiền dùng `BIGINT`;
  ORM từ chối float, bool và string khi ghi VND.

Core giữ tên cột và quan hệ phục vụ `LedgerService.execute_transfer`. Chỉ copy
phần Sandbox cần cho Piggy: không kéo theo Contact, Offer và PaymentIntent.
`transactions.payment_intent_id` được giữ như ID tham chiếu tùy chọn, không có
foreign key đến module PaymentIntent chưa được đưa vào repo. Audit dùng JSON
chuẩn SQLAlchemy cho cả SQLite và PostgreSQL.

Đây là migration cho database Piggy mới, không phải nâng cấp trực tiếp file DB
cũ của `Fintech-Sandbox-API`. Không trỏ migration này vào database Sandbox cũ
hoặc stamp revision khi chưa đối chiếu schema.

## Rollback

```powershell
# Xóa sáu bảng planner; giữ nguyên tài khoản, giao dịch, ledger và audit.
alembic downgrade 0001_sandbox_core

# Nâng lại sáu bảng planner rỗng.
alembic upgrade head
```

Downgrade xóa dữ liệu trong các bảng bị gỡ; cần backup trước nếu muốn phục hồi
dữ liệu planner. `alembic downgrade base` gỡ cả core Sandbox và dữ liệu ví.

Docker image chứa Alembic. Sau khi PostgreSQL sẵn sàng, chạy migration trước
khi khởi động API (từ thư mục gốc repo):

```powershell
docker compose run --rm backend alembic upgrade head
docker compose up backend
```

## Phạm vi issue #1 và kiểm thử

Contract v1 giữ nguyên. Cashflow đã nối DB; các service chưa triển khai vẫn
trả `501`. Agent/NLP do Dev B làm.

## Cashflow (issue #2)

Chạy `alembic upgrade head` để thêm revision `0003_cashflow_sources` rồi seed:

```powershell
python -m scripts.seed_planner_personas
```

`POST /api/v1/planner/sessions/{session_id}/cashflow/analyze` nhận consent,
Persona, ba số nhập tay hoặc `override_transactions` theo Contract v1.
`POST .../cashflow/import-csv?consent_granted=true` nhận body `text/csv`
đúng bốn cột `date,direction,amount_vnd,memo`. Ví không được nạp tiền bởi
việc import sao kê: các dòng `IMPORTED` là quan sát lịch sử; chỉ giao dịch
Sandbox mới thực sự ghi ledger và đổi số dư. Import lại cùng dữ liệu không
nhân đôi; đổi dữ liệu chọn batch mới để phân tích, vẫn giữ lịch sử cũ.

Cửa sổ gồm ba tháng lịch đến ngày hiện tại, điền 0 cho tháng thiếu thu nhập.
Thặng dư dùng thu nhập bảo thủ trừ chi cố định trung bình (làm tròn lên),
chi biến đổi tháng cao nhất và shock giả định, rồi làm tròn xuống 100k.
Ngưỡng leak lấy theo **thu nhập ổn định**, theo tài liệu Contract v1 đã chốt;
các mức cắt không bị tính trùng giữa ngưỡng từng nhóm và tổng chi biến đổi.

`CashflowService(..., categorizer=callback)` cho Dev B nối một lần gọi LLM
batch. Khi chưa nối gateway, provider lỗi hoặc nhãn không an toàn, giao dịch
được giữ `UNCATEGORIZED`; chi chưa rõ vẫn trừ ngân sách. Chỉ nhận confidence
hữu hạn >=0.7, nhãn đúng chiều thu/chi. Luồng nhập tay/thu hồi consent không
đọc lịch sử hay số dư ví. Persona khác cần session riêng.

`tests/test_database.py` chạy migration thật trên SQLite tạm và kiểm tra
persistence, rollback, FK, versioning, tiền nguyên và OpenAPI. CI còn chạy bộ
này trên PostgreSQL 16. Có thể chạy local trên **database test riêng, có thể
xóa hoàn toàn** bằng `TEST_DATABASE_URL`; fixture sẽ downgrade về `base` để
dọn dữ liệu sau mỗi test. Không dùng database ứng dụng cho biến này.


## Portfolio solver (issue #3)

`PortfolioSolver.solve` nhận và trả số nguyên VND. Solver dùng Decimal cho
PMT/FV, góp cuối tháng và làm tròn mức cần góp lên theo policy. Khi một giỏ
dưới mức tối thiểu, solver gộp khoản góp và tính lại lãi suất thực tế. Khi
thiếu quỹ khẩn cấp, trần rủi ro vẫn áp dụng với `skip_ef=True`. Chỉ giỏ thanh
khoản và tiết kiệm nhận lệnh mới. Mục tiêu `EMERGENCY` dùng Túi Thần Tài.

Ngân sách hiệu lực giới hạn bởi SafeSurplus. Khi tự trích quỹ khẩn cấp, solver
chừa ít nhất một đơn vị góp cho các mục tiêu còn thiếu vốn nếu ngân sách đủ.
Dự phóng tính vốn sẵn một lần và dừng góp tại kỳ hạn riêng của từng mục tiêu.
Kịch bản xấu áp dụng mức sụt giảm có trọng số trong 12 tháng, kể cả danh mục
chỉ có vốn sẵn, sau đó giữ nguyên tỷ lệ giảm.

Mỗi phương án kéo dài kỳ hạn hoặc giảm đích thay đổi một mục tiêu và chỉ xuất
hiện nếu cả kế hoạch khả thi sau khi giải lại. Kéo dài kỳ hạn dùng danh mục
của kỳ hạn mới. `CUT_LEAKS` tính cả phần quỹ khẩn cấp tăng theo ngân sách.
Để áp dụng, cộng `cut_vnd` vào thặng dư; nếu đang đặt ngân sách riêng, dùng
`monthly_vnd` làm ngân sách mới. Solver hỗ trợ tối đa 20 mục tiêu với kỳ hạn
từ 1 đến 1.200 tháng.
