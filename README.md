# Piggy — Trợ lý tài chính AI

Bài dự thi MoMo Tech Contest 2026, đội **BÚN BÒ, BÁNH ÉP và MẮM NÊM**, mã **TD26-YX5VUT**.

**Dùng trực tuyến:** https://piggy.13-214-159-125.sslip.io/app — không cần đăng nhập.
Piggy có nhận diện riêng; đây là sản phẩm của đội, không phải ứng dụng chính thức của MoMo.

## Phạm vi sản phẩm đang chạy

Piggy dành cho cá nhân muốn quản lý dòng tiền và lập kế hoạch tài chính theo mục tiêu.
Luồng chính: chọn hồ sơ mẫu hoặc nhập sao kê → AI hỗ trợ phân loại, người dùng xác nhận
khoản chưa rõ → đặt mục tiêu/thời hạn → xem kế hoạch và kịch bản bất lợi → xác nhận
kỳ góp mô phỏng → sang kỳ tiếp theo, xử lý chi đột xuất và đánh giá lại khả năng về đích.
Tiền dư có thể dành cho mục tiêu mới, đẩy nhanh các mục tiêu hiện có hoặc mặc định
vào quỹ khẩn cấp. Những khoản chưa rõ phải được xác nhận trước khi lập kế hoạch.

Đây là **sandbox**: số dư, giao dịch, danh mục và lợi suất là mô phỏng; không kết nối
để chuyển tiền hay mua sản phẩm đầu tư thật. Nhập CSV không tự nạp tiền vào ví.
Dự phóng không bảo đảm lợi nhuận. Chỉ dùng dữ liệu mẫu khi dùng thử; không nhập sao kê
hoặc thông tin cá nhân thật lên bản public. Phiên được nhận diện bằng mã lưu ở trình duyệt,
không phải tài khoản có cơ chế xác thực/phân quyền người dùng.

## Kiến trúc thực tế

Trình duyệt → Caddy (HTTPS) → Next.js / FastAPI → PostgreSQL.
FastAPI điều phối model OpenAI và các công cụ nghiệp vụ: phân tích dòng tiền,
solver phân bổ/dự phóng, tra cứu nguồn tham chiếu khi cần, tạo bản xem thử và sổ cái sandbox.
LangGraph hỗ trợ luồng tác vụ/bản xem thử. AI hiểu yêu cầu, chọn công cụ và giải thích;
core tính tiền, kiểm tra điều kiện và ghi sổ. YAML/JSON và tài liệu nội bộ là kho tri thức
tham chiếu; không mô tả bản này như một hệ RAG vector hoàn chỉnh.

Bản AWS dùng **OpenAI `gpt-5.4-mini`**, tắt Gemini fallback; không dùng Bedrock hay
AgentCore làm runtime/memory. Mã gateway có hỗ trợ provider khác để cấu hình riêng.

| Thành phần | Công nghệ |
| --- | --- |
| Web | Next.js 16.4.6, React 19.3.0, TypeScript, Tailwind CSS 4.3.3 |
| API và AI | Python 3.12, FastAPI, Pydantic, HTTPX, LangGraph |
| Lưu trữ | SQLAlchemy, Alembic, PostgreSQL 16; SQLite cho local/test |
| Vận hành | Docker Compose, Caddy 2, Ubuntu 24.04 trên AWS EC2 |

## Chạy bằng Docker trên máy cá nhân

Cần Git, Docker Engine/Desktop và Docker Compose v2 trở lên; Internet để tải dependency
và gọi model. Chạy từ thư mục gốc sau khi giải nén source ZIP:

```bash
cp .env.example .env
# Điền OPENAI_API_KEY của người chạy vào .env để dùng AI thật.
docker compose up -d --build --wait
docker compose ps -a
```

Mở http://localhost:3000/app. API: http://localhost:8000/docs.
Compose tạo PostgreSQL mới, chờ DB healthy và chạy `alembic upgrade head` trước API.
`migrate` kết thúc với mã 0 là thành công. Không cần seed thủ công để chọn hồ sơ mẫu.
Không có API key vẫn có thể kiểm tra core; những câu cần model có thể không xử lý được.

## Chạy local không dùng Docker (macOS/Linux)

Cần Python 3.12 và Node.js 22; chạy backend và frontend ở hai terminal riêng:

```bash
cd backend
python3.12 -m venv .venv
source .venv/bin/activate
pip install -e '.[dev]'
# Export OPENAI_API_KEY trong shell; không dán key vào mã nguồn.
export LLM_PROVIDER=openai
export OPENAI_MODEL_NAME=gpt-5.4-mini
export LLM_GEMINI_FALLBACK_ENABLED=false
alembic upgrade head
uvicorn app.main:app --reload --port 8000
```

```bash
cd frontend
npm ci
cp .env.example .env.local
npm run dev
```

Frontend dùng `NEXT_PUBLIC_API_MODE=live` và `NEXT_PUBLIC_API_BASE_URL=http://localhost:8000/api/v1`.
DB local mặc định là SQLite trong backend; xem [backend/README.md](backend/README.md).
Biến DB của process áp dụng cho cả Alembic và API; file `.env` gốc không tự nạp cho Alembic.
Không dùng cấu hình Docker phát triển để mở Internet.

## Triển khai và bàn giao

Làm theo [infra/README.md](infra/README.md) với **docker-compose.production.yml** độc lập.
Bản production giữ HTTPS, không có Basic Auth, chỉ mở cổng 80/443 qua Caddy;
DB/API không có cổng public trực tiếp. Dùng cùng project `piggy-prod`, giữ volume,
backup trước cập nhật và không dùng `down -v`. Cần bảo đảm credit/hạn AWS sandbox
và hạn mức API đủ duy trì đến hết **11/12/2026**; chưa có cam kết tự động từ tài khoản sandbox.

- [Khai báo tài sản, thư viện và công cụ AI](THIRD_PARTY_NOTICES.md).
- [Checklist bàn giao và bằng chứng kiểm tra](docs/SUBMISSION_HANDOFF.md).
- [Inventory giấy phép](docs/legal/): phiên bản, nguồn, giấy phép và các thông báo phân phối.
- `data/`: hồ sơ mẫu, taxonomy, policy và nguồn tham chiếu, không phải sao kê khách hàng.
- `backend/`, `frontend/`: toàn bộ mã nguồn chạy sản phẩm.
- Các tài liệu thiết kế cũ trong `docs/01…04` mô tả cả ý tưởng/phạm vi dự kiến;
  README này và code/config production xác định bản bàn giao thực tế.

## Kiểm thử và tạo gói nộp

```bash
cd backend
pytest -q
# Muốn kiểm tra PostgreSQL: đặt TEST_DATABASE_URL tới database test riêng trước pytest.
```

```bash
cd frontend
npm ci
npm run typecheck
npm run lint
npm run test:sandbox-retry
npm run test:commands
npm run build
```

CI chạy backend trên SQLite/PostgreSQL 16 và kiểm tra frontend. Không dùng database production để chạy test.
Để tạo ZIP từ **commit đã lưu**, ở thư mục gốc:

```bash
python3 scripts/build_submission.py --output /tmp/piggy-source.zip
```

Gói không chứa lịch sử Git, dependency cài sẵn, file môi trường thật, DB hay private key.
Cần API key riêng khi dựng lại; tuyệt đối không gửi key vận hành trong bài nộp.
License MIT ở [LICENSE](LICENSE) áp dụng phần mã nguồn của đội; tài sản/phần mềm bên thứ ba
vẫn theo giấy phép riêng trong khai báo. Phần vận hành và các thành phần bài nộp còn do nhóm thực hiện được ghi trong tài liệu bàn giao.
