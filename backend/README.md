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

## Các revision

- `0001_sandbox_core`: `demo_sessions`, `users`, `accounts`, `transactions`,
  `ledger_entries`, `audit_events`, thích nghi từ `Fintech-Sandbox-API`.
- `0002_planner_tables`: sáu bảng planner theo tài liệu kỹ thuật. Mỗi session
  có tối đa một kế hoạch active và không được trùng version. Parent plan và
  metadata giao dịch phải thuộc cùng session. Các cột tiền dùng `BIGINT`;
  ORM từ chối float, bool và string khi ghi VND.
- `0003_cashflow_sources`: lưu nguồn sao kê, phân loại và nguồn tiền.
- `0004_execution_state`: snapshot kế hoạch và biên nhận thực thi.
- `0005_sandbox_receipts`: biên nhận bền vững cho lần gửi lại giao dịch Sandbox.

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
# Xóa bảng planner/biên nhận; giữ nguyên tài khoản, giao dịch, ledger và audit.
alembic downgrade 0001_sandbox_core

# Nâng lại các bảng planner rỗng.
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


## Execution và giao diện kiểm thử (issue #4)

Chạy `alembic upgrade head` (hiện gồm `0007_command_receipts`), khởi động API
và mở **http://localhost:8000/test-ui**. Cấu hình Persona, nhập tay hoặc CSV, rồi
nhập mục tiêu và thử mức góp. Sau khi lưu kế hoạch, tạo draft và xác nhận kỳ
góp đầu. Có thể giả lập giao dịch thu hoặc chi để tính lại kế hoạch. Khi tải
lại trang, API đọc ví, giỏ và kế hoạch từ DB. Giao diện chỉ cho xác nhận lại
draft đang chờ của kế hoạch active. Route `/plan/generate` chờ Dev B nối NLP và
Orchestrator. `simulate-event` thuộc issue #5.

`POST .../plan/solve` nhận `CorePlanSolveRequest` trong `app/schemas/core.py`.
Khi lưu, truyền `expected_active_plan_id` của kế hoạch active, hoặc `null` khi
tạo lần đầu. `preview=true` chỉ tính bản xem thử. Tạo phiên Sandbox mới để
chuyển Persona.

Execution kiểm tra phiên, phiên bản, policy, cashflow, điều kiện quỹ khẩn cấp,
mức lệnh tối thiểu và số dư cho cả đợt trước khi ghi sổ. Giao dịch, audit,
biên nhận và trạng thái kế hoạch nằm trong cùng transaction. Khóa theo phiên
và unique index ngăn xác nhận đồng thời trích tiền hai lần. Gửi lại cùng draft
trả biên nhận đã lưu, kể cả khi đã có kế hoạch active mới. `GET /state` dùng
cùng khóa để đọc số dư, kế hoạch và tiến độ nhất quán.

Tiến độ tính vốn sẵn khai trong phiên bản hiện hành cộng khoản góp gốc đã ghi
sổ cho cùng `goal_id` qua các phiên bản. Vốn sẵn là khoản dành riêng ngoài các
khoản góp Sandbox. Quỹ khẩn cấp tự trích được theo dõi riêng. Khi `save_plan`
được gọi qua Contract v1, Execution khôi phục khoản góp từng mục tiêu từ bản
mô phỏng đã lưu và đối soát với tổng theo sản phẩm. `solve_with_details` vẫn
có thể cung cấp số tiền trực tiếp qua `goal_contributions`. Tiến độ trả `null`
nếu dữ liệu cũ thiếu số góp và bản mô phỏng không thể đối soát.

`PlannerMemoryStore` lưu phiên bản kế hoạch, 10 tin nhắn gần nhất, tóm tắt và
câu hỏi cần làm rõ. Có thể lưu lượt chat đầu tiên trước khi cấu hình cashflow.
Phiên mới mặc định chưa có quyền đọc sao kê. Cấu hình lại cashflow giữ thông
tin hội thoại đã lưu.

Với nhập tay, khoản chi Sandbox mới được trừ một lần trong tháng hiện tại.
Với sao kê Sandbox, khoản chi đã nằm trong ledger và được tính lại từ lịch sử.
Cashflow dùng ngày Việt Nam UTC+7. Timestamp ledger lưu UTC.

Downgrade `0004` giữ tài khoản, giao dịch và audit. Bước này xóa draft, biên
nhận, bản mô phỏng đã lưu và số góp theo mục tiêu. Sao lưu nếu cần giữ khả
năng retry và phục hồi tiến độ cho kế hoạch cũ.

## Gửi lại giao dịch và dữ liệu kế hoạch cũ

`POST .../sandbox/transactions/simulate` nhận thêm `request_id` tùy chọn, chuỗi
không rỗng tối đa 128 ký tự. Một thao tác dùng cùng mã khi retry; thao tác mới dùng
mã mới. Cùng session/mã/nội dung trả lại biên nhận gốc, không ghi thêm giao dịch,
nhãn chi, audit hoặc đề xuất góp. Cùng mã nhưng khác nội dung trả 409. Web đã gửi
mã và giữ lại khi timeout/lỗi mạng/5xx, kể cả tải lại tab nếu sessionStorage còn.
Request cũ không có mã vẫn tương thích và được xem là thao tác mới mỗi lần.

Biên nhận lưu cùng transaction với ledger và phản hồi. Chạy migration trước khi
khởi động mã mới. Downgrade riêng `0005` giữ giao dịch nhưng xóa biên nhận; sau khi
nâng lại, mã giao dịch đã tồn tại mà thiếu biên nhận sẽ bị chặn 409 để đối chiếu.
Biên nhận retry là kết quả tại lần đầu; đọc `/state` để lấy trạng thái hiện tại.

Snapshot từ `a1a4202` có `funded_principal_by_goal` và `funding_schedule` được giữ
nguyên, đọc theo kiểu dữ liệu có kiểm tra; không tự cộng chúng vào sổ tiền. Cần
tính lại theo Core hiện tại trước khi tạo draft/chuyển kỳ từ lịch cũ. Nhãn
`one_off_transaction_ids` cũ vẫn được đọc; lựa chọn boolean trong `cashflow_one_off`
mới được ưu tiên, kể cả `false`. Các lần sửa nhãn ghi theo cấu trúc mới.

Xem [báo cáo kiểm thử và ba ca AI còn lỗi](../docs/data_compat_2026-12-02/REPORT.md).

## AI và trạng thái preview

Khi semantic routing bật, LangGraph quản lý nhiệm vụ tạo/chỉnh preview theo phiên.
`LLM_PREVIEW_TASK_GRAPH_ENABLED` mặc định `true`; đặt `false` để dùng lại luồng cũ.
`LLM_MULTI_TASK_GRAPH_ENABLED=true` bật kho nhiều nhiệm vụ: mỗi bản giữ riêng mục
tiêu, cấu hình yêu cầu, câu hỏi đang chờ và lịch sử rút gọn. Có thể nói “tạm gác bản
xe, lập riêng bản laptop”, rồi “quay lại bản xe”. AI chọn nhiệm vụ trước khi trích
xuất; tham chiếu mơ hồ phải hỏi chọn bản. Một bản có thể chứa nhiều mục tiêu.

Kho lưu tối đa 64 nhiệm vụ trong mỗi session, gồm bản đã lưu/hủy; không tự xóa bản
cũ khi đầy. Không phải bộ nhớ dùng chung giữa các session. Đặt riêng cờ multi-task
`false` để tắt lựa chọn nhiều bản; dữ liệu kho vẫn giữ trong SQL.

Task lưu trong cấu hình PLANNING cùng giao dịch SQL của lượt chat, độc lập với 10
tin nhắn gần nhất của từng nhiệm vụ. Không cần migration mới. Đây là lưu ở ranh giới lượt HTTP,
không phải native checkpointer khôi phục từng node của LangGraph.

AI chọn hành động và trích xuất dữ liệu theo schema Pydantic. Backend kiểm chứng
bằng chứng, ID/phiên bản và quyền; Core tiếp tục sở hữu phép tính và ghi giao dịch.
Hỏi kiến thức dùng danh mục nội dung có nguồn trong `planning_knowledge.py`;
nguồn giáo dục chung không thay tài liệu sản phẩm hay quy định pháp lý địa phương.
LangGraph không cấp quyền tự lưu hoặc chuyển tiền.

Kiểm thử bằng `pytest -q`. Chạy bộ hội thoại model thật trên DB mô phỏng độc lập:

```bash
PYTHONPATH=. python scripts/audit_ai_release.py FRESH_OUTPUT/shard_0 0/3
PYTHONPATH=. python scripts/audit_ai_release.py FRESH_OUTPUT/shard_1 1/3
PYTHONPATH=. python scripts/audit_ai_release.py FRESH_OUTPUT/shard_2 2/3
PYTHONPATH=. python scripts/summarize_ai_release.py FRESH_OUTPUT FRESH_EVIDENCE
```

Các lệnh gọi provider đang cấu hình và có chi phí tương ứng. Chỉ dùng thư mục mới
để giữ nguyên kết quả cũ. Đánh giá tiền/hạn thực sự truyền vào Core, câu trả lời và
nguồn, cùng việc kế hoạch/ví/sổ có đổi ngoài yêu cầu hay không. Xem
[kết quả và phần còn cần Core](../docs/ai_release_2026-12-02/REPORT.md).

Kiểm thử nhiều nhiệm vụ dùng `scripts/audit_multi_task.py FRESH_OUTPUT/shard_0 0/3`
(lặp với shard 1/3 và 2/3). Thêm `--baseline` để chạy lại 46 ca cũ với chế độ nhiều
nhiệm vụ bật. Xuất bằng chứng bằng `summarize_ai_release.py` như trên. Xem
[thiết kế, phạm vi và kết quả nhiều nhiệm vụ](../docs/multi_task_2026-12-02/REPORT.md).


## Authoritative planning context (develop remediation, 2026-12-03)

Core solver, ledger arithmetic, financial policy and the LangGraph state machine
remain in place. The application adapters now use:

- `financial_context.py`: read-only SQL facts for posted capital, external savings,
  absolute goal deadlines, effective sandbox period, recorded receipts and current
  period budget. Solver inputs add posted capital once; saved external savings
  are not overwritten. A total-current-capital update requires role evidence.
- `turn_transaction.py`: committed read basis, deferred planning metadata, model
  I/O without a writer lock, then a short writer phase with freshness validation.
  Callers must commit source setup before starting an AI turn. A conflicting
  financial/task change returns409; the caller must reload/recalculate.
- Structured scenario and receipt-reference contracts. A saved-plan recalculation
  after recorded spending must expose current-period capacity, even when the
  model omits its optional receipt reference. A recurring hypothetical cut does
  not update cashflow or transfer money.
- `GET /state` does not acquire the session writer lock. Read-only analysis skips
  classification-cache writes; explicit cashflow setup/review retains caching.
- `GET /sessions/{id}/chat?limit=50&before=...` uses a scoped cursor independently
  of the model's10-message window; `next_cursor` is null at the oldest page.
  The current UI reloads the latest50 messages; it does not yet expose load-more.
- Optional `Idempotency-Key` on chat generation and expense creation. Same key and
  payload replays the original response; changed payload returns409. Responses
  and business changes commit atomically. The web client retains unresolved IDs
  after network errors/timeouts, and releases them on success or a definite4xx.
- Per-turn structured logs include schema/stage, safe decision labels, elapsed
  time and available OpenAI response usage. They do not log prompt contents.

Run `alembic upgrade head` before starting this code (`0007_command_receipts`).
This adds a command-receipt table; it does not modify financial ledger tables.
Do not drop command receipts while retries remain unresolved. The configuration
of authentication/ownership and expiry enforcement is unchanged by this feature.

Regression entry point:

```bash
PYTHONPATH=. python -m pytest -q tests/test_authoritative_turn_context.py
```

The release also requires the full backend suite, frontend typecheck/lint/build,
`npm run test:sandbox-retry`, `npm run test:commands`, and live-provider verification
of the recurring-cut and post-recorded-expense conversations. SQLite results do
not establish PostgreSQL concurrency behavior; validate that separately in CI.
