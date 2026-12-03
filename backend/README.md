# Backend Piggy

FastAPI cung cấp API phân tích thu chi, lập kế hoạch, hội thoại AI và thực thi giao dịch
sandbox. Database production dùng PostgreSQL 16; phát triển local có thể dùng SQLite.

## Chạy local (macOS/Linux)

Cần Python 3.12. Tại thư mục `backend/`:

```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install -e '.[dev]'
```

Thiết lập biến môi trường trong terminal. Thay giá trị `YOUR_OPENAI_API_KEY` bằng key
của người chạy; giữ key riêng, không commit vào repo:

```bash
export OPENAI_API_KEY='YOUR_OPENAI_API_KEY'
export LLM_PROVIDER=openai
export OPENAI_MODEL_NAME=gpt-5.4-mini
export LLM_GEMINI_FALLBACK_ENABLED=false
export LLM_PREVIEW_TASK_GRAPH_ENABLED=true
export LLM_MULTI_TASK_GRAPH_ENABLED=true
export LLM_COMMITMENT_PLANNING_ENABLED=true
```

Khởi tạo database và mở API:

```bash
alembic upgrade head
alembic current
uvicorn app.main:app --reload --port 8000
```

Mở http://localhost:8000/docs để xem API. Hồ sơ mẫu được chọn qua API/giao diện;
không cần chạy seed thủ công cho luồng dùng thử.

Trên Windows PowerShell, dùng `.\.venv\Scripts\Activate.ps1` để kích hoạt môi trường
và cú pháp `$env:OPENAI_API_KEY = 'YOUR_OPENAI_API_KEY'` để đặt biến môi trường.

## Database và migration

Mặc định SQLite lưu tại `backend/fintech_sandbox.db`. Muốn dùng PostgreSQL, tạo database
và export URL trước khi chạy **cả Alembic lẫn API**:

```bash
export DATABASE_URL='postgresql+psycopg://USER:PASSWORD@HOST:5432/DATABASE'
alembic upgrade head
uvicorn app.main:app --reload --port 8000
```

Thay USER/PASSWORD/HOST/DATABASE bằng thông tin môi trường của bạn. Các ký tự đặc biệt
trong mật khẩu cần được mã hóa URL. Database được quản lý bằng Alembic, không tự tạo
bảng khi import ứng dụng. Migration hiện tại kết thúc ở `0007_command_receipts`.
Biến `DATABASE_URL` của process phải giống nhau giữa API và migration; `.env` gốc
không tự nạp cho Alembic. Docker Compose đã cấu hình việc này và service migration.

Các bảng chính lưu phiên dùng thử, tài khoản, giao dịch, ledger, dòng tiền, kế hoạch,
lịch sử chat và biên nhận chống trùng. Nhập CSV phân tích lịch sử; chỉ thao tác sandbox
được xác nhận mới thực thi chuyển tiền trong sổ cái mô phỏng.

## Kiểm thử

```bash
pytest -q
```

Bộ test mặc định tạo SQLite tạm. Với PostgreSQL:

```bash
export TEST_DATABASE_URL='postgresql+psycopg://USER:PASSWORD@HOST:5432/piggy_test'
pytest -q
```

**Chỉ dùng database test riêng:** fixture tạo và gỡ schema trong quá trình chạy.
Test tự động dùng mock/offline cho model; các script trong `scripts/` hỗ trợ kiểm tra
AI thật khi có API key. Không dùng kết quả offline làm bằng chứng đã gọi model thật.

## Vận hành

[Hướng dẫn production](../infra/README.md) mô tả Docker, HTTPS, backup và phục hồi.
Backup trước khi cập nhật hoặc downgrade migration. Downgrade có thể xóa bảng và dữ liệu.
