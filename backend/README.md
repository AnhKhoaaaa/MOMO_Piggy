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

`PortfolioSolver.solve` tu?n theo protocol ?? ch?t; ti?n d?ng int VND ? bi?n,
Decimal cho PMT/FV, g?p cu?i th?ng, l?m tr?n m?c c?n g?p l?n 100k. Khi m?t gi?
kh?ng ??t l?nh t?i thi?u, g?p v?o ngu?n an to?n v? t?nh l?i l?i su?t th?c t?.
Khi thi?u EF, tr?n r?i ro v?n ?p d?ng c? khi `skip_ef=True`; ch? thanh kho?n v?
Ti?t ki?m nh?n l?nh m?i. M?c ti?u `EMERGENCY` lu?n n?m ? T?i Th?n T?i.

Ng?n s?ch hi?u l?c kh?ng v??t SafeSurplus. Projection t?nh v?n s?n ??ng m?t
l?n v? d?ng g?p ? k? h?n ri?ng c?a t?ng m?c ti?u. K?ch b?n x?u l? c? gi?m theo
weighted drawdown 12 th?ng, kh?ng nh?n m?c gi?m ?y l?p l?i h?ng th?ng.
M?i ph??ng ?n Extend/Reduce tham chi?u m?t goal v? ng?n s?ch th?c t? ?? chia
cho goal ??; khi nhi?u goal thi?u v?n, c?n ?p d?ng c?c ?i?u ch?nh t??ng ?ng.
Ph??ng ?n gi? vector s?n ph?m hi?n h?nh ?? ??nh l??ng ?i?u ch?nh k? h?n.
`CUT_LEAKS` ch? xu?t hi?n khi m?c c?t h?p l? ?? b? gap (??ng Contract v1).
Kh?ng b?a l?a ch?n n?u ng?n s?ch qu? nh? ho?c kh?ng c? leak ?? l?n.
Gi?i h?n x? l?: t?i ?a 20 m?c ti?u, k? h?n 1?1200 th?ng.
