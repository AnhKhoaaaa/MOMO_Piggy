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

Contract v1 giữ nguyên: bảy route planner có DB dependency và vẫn trả `501`
cho các service chưa triển khai. Không trả số liệu tài chính giả. Cashflow,
solver và execution sẽ nối vào DB trong issue #2–#4; Agent/NLP do Dev B làm.

`tests/test_database.py` chạy migration thật trên SQLite tạm và kiểm tra
persistence, rollback, FK, versioning, tiền nguyên và OpenAPI. CI còn chạy bộ
này trên PostgreSQL 16. Có thể chạy local trên **database test riêng, có thể
xóa hoàn toàn** bằng `TEST_DATABASE_URL`; fixture sẽ downgrade về `base` để
dọn dữ liệu sau mỗi test. Không dùng database ứng dụng cho biến này.
