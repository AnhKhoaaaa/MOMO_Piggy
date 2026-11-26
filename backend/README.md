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


## Execution v? Simple Test UI (issue #4)

Sau khi `alembic upgrade head` l?n revision `0004_execution_state`, kh?i ??ng
API v? m? **http://localhost:8000/test-ui**. B?n b??c g?m c?u h?nh Persona/
nh?p tay/CSV, nh?p m?c ti?u v? th? m?c g?p, t?o draft r?i x?c nh?n, v? gi? l?p
thu/chi m?i. Trang d?ng c?c API th?t, v? projection t? response v? ??c l?i DB
khi reload. ??y l? giao di?n ki?m th? Core; route ng?n ng? t? nhi?n
`/plan/generate` ch? Dev B n?i NLP/Orchestrator, c?n `simulate-event` thu?c #5.

Route b? sung `POST .../plan/solve` nh?n `CorePlanSolveRequest` trong
`app/schemas/core.py`, ho?n to?n gi? nguy?n schema Contract v1. Save c?n
`expected_active_plan_id` ??ng b?n active (ho?c null khi t?o ??u ti?n).
`preview=true` kh?ng l?u plan m?i v? kh?ng ghi ledger. UI d?ng session UUID
ri?ng; chuy?n Persona b?ng c?ch t?o phi?n m?i. D? li?u ch? l? Sandbox.

Execution l?u draft v? receipt trong DB; writer lock theo session c?ng unique
index cho k? ho?ch ?? th?c thi ng?n hai request/two-draft tr? v? l?p. Tr??c khi
execute, ki?m tra l?i session/plan/version/policy, cashflow, tr?n r?i ro, l?nh
t?i thi?u v? ?? s? d? cho to?n b? ??t. M?i transfer, audit, receipt v? tr?ng th?i
plan n?m trong m?t transaction; service kh?ng t? commit. Retry c?ng draft tr?
bi?n nh?n c? k? c? khi plan m?i ?? thay b?n active. GET state d?ng c?ng lock
?? tr? v?, gi?, plan v? ti?n ?? nh?t qu?n.

Ti?n ?? d?ng v?n g?n l?c xu?t hi?n goal l?n ??u c?ng c?c kho?n g?p ?? ghi s?
cho c?ng goal_id qua c?c version; kh?ng l?y qu? kh?n c?p l?m ti?n ?? ho?n th?nh
m?c ti?u kh?c. M?c ti?u gi? c?ng goal_id khi ch?nh k? h?n/target. T?nh t? kho?n
g?p g?c, ch?a t? ghi nh?n NAV/l?i ph?t sinh sau th?c thi. `solve_with_details`
tr? th?m map g?p theo goal ?? l?u `goal_contributions` v?o `save_plan`; Dev B
c? th? d?ng n? ?? hi?n th? ti?n ?? ch?nh x?c. V?i b?n ghi c? thi?u attribution,
progress tr? null thay v? ?o?n. C?c v?n s?n sau v1 c?n ???c ??i so?t ri?ng.

`PlannerMemoryStore` cung c?p optimistic versioning, recent 10 messages v?
pending clarification b?n v?ng qua restart ?? Dev B d?ng context. Gateway,
NLP, tool orchestration v? grounding v?n do Dev B tri?n khai. Core kh?ng t?
g?i LLM khi x?c nh?n ho?c t? ?p d?ng phi?n b?n sau m?t giao d?ch m?i.

V?i nh?p tay, chi Sandbox m?i ???c l?u nh? shock c?a th?ng hi?n t?i v? tr?
??ng m?t l?n, kh?ng ??c ng?m l?ch s? v?. Sang th?ng m?i shock ?y h?t hi?u l?c.
V?i l?ch s? Sandbox, lu?n ??c l?i ledger sau giao d?ch v?i shock gi? ??nh = 0.

Downgrade `0004` gi? nguy?n t?i kho?n, giao d?ch v? audit nh?ng x?a draft,
receipt, snapshot simulation v? attribution; c?n backup tr??c khi downgrade
n?u mu?n kh?i ph?c kh? n?ng retry/state cho plan c?.

Ki?m th? g?m x?c nh?n ??ng th?i b?ng hai DB session, c?ng draft/kh?c draft,
race l?u version, l?i gi?a ??t chuy?n, cashflow thay ??i, consent b? thu h?i,
policy ??i, wallet disabled, ti?n thi?u/??ng ??, d? li?u sai ki?u/overflow,
HTTP E2E, preview kh?ng ??i state, reload v? downgrade sau khi ?? th?c thi.

C?a s? ng?y/th?ng cashflow d?ng UTC+7 Vi?t Nam, ??c l?p timezone server.
Timestamp ledger v?n l?u UTC; truy v?n ??i ??ng bi?n 00:00 Vi?t Nam sang UTC.
