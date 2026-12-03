# Piggy — Trợ lý tài chính AI

Piggy giúp người dùng hiểu dòng tiền, lập kế hoạch tích lũy theo mục tiêu và điều chỉnh
khi phát sinh khoản chi ngoài dự kiến. Sản phẩm dành cho cá nhân muốn biết mỗi tháng
có thể dành bao nhiêu tiền và cần làm gì để đạt mục tiêu trong thời hạn mong muốn.

**Dùng thử:** [piggy.13-214-159-125.sslip.io/app](https://piggy.13-214-159-125.sslip.io/app) · Không cần đăng nhập.

**Đội thực hiện:** BÚN BÒ, BÁNH ÉP và MẮM NÊM · **Mã đội:** TD26-YX5VUT · MoMo Tech Contest 2026.

## Chức năng chính

1. **Hiểu thu chi:** đọc hồ sơ mẫu hoặc sao kê CSV, hỗ trợ phân loại giao dịch và tính
   khoản dư có thể dành cho mục tiêu. Các giao dịch chưa rõ cần được người dùng xác nhận.
2. **Lập kế hoạch theo mục tiêu:** tiếp nhận số tiền, thời hạn và mức rủi ro; tính mức góp,
   phân bổ nhiều mục tiêu và quỹ dự phòng; cho xem phương án trước khi lưu.
3. **Kiểm tra kế hoạch:** dự phóng kết quả cơ sở và bất lợi, giải thích giả định và phần
   thiếu so với mục tiêu để người dùng cân nhắc điều chỉnh.
4. **Theo dõi theo kỳ:** xác nhận góp tiền trên ví mô phỏng, ghi nhận tiến độ và chuyển
   sang kỳ tiếp theo. Tiền dư có thể vào quỹ khẩn cấp, đẩy nhanh mục tiêu hoặc dành cho mục tiêu mới.
5. **Xử lý chi đột xuất:** tính lại khả năng góp trong kỳ, đánh giá ảnh hưởng đến thời hạn
   và đề xuất góp bù khi dự phóng cho thấy thiếu hụt.

## Bắt đầu dùng thử

Mở link sản phẩm và chọn hồ sơ mẫu **Tuấn Kiệt**. Xem dòng tiền, xác nhận giao dịch
chưa phân loại rồi mở phần chat hoặc biểu mẫu để đặt mục tiêu. Ví dụ:

> Tôi muốn đi Nhật với 24 triệu trong 12 tháng và mua nhà với 400 triệu trong 60 tháng,
> mức rủi ro 3/5. Hãy lập kế hoạch dựa trên tiền dư mỗi tháng.

Xem phương án, xác nhận lưu và thử góp kỳ đầu. Sau đó chuyển sang kỳ tiếp theo,
nhập một khoản chi đột xuất và hỏi Piggy tác động đến kế hoạch.

Ví, giao dịch và sản phẩm đầu tư trong Piggy là **mô phỏng**. Dự phóng sử dụng các
tham số giả định; kết quả thực tế có thể khác. Khi dùng bản public, hãy sử dụng hồ sơ
mẫu hoặc dữ liệu đã ẩn thông tin cá nhân. Mã phiên được lưu trong trình duyệt để tải lại
kế hoạch và lịch sử; hãy giữ cùng trình duyệt nếu muốn tiếp tục phiên đang dùng.

## Kiến trúc và công nghệ

```text
Trình duyệt
    │ HTTPS
    ▼
Caddy ──► Next.js (giao diện)
    │
    └──► FastAPI (/api/v1) ──► PostgreSQL
             ├── OpenAI: hiểu yêu cầu, điều phối công cụ, giải thích
             ├── Solver: tính mức góp, phân bổ và dự phóng
             ├── Kho tham chiếu: policy YAML, dữ liệu JSON, nguồn tra cứu
             └── Sandbox ledger: bản nháp, xác nhận và ghi sổ
```

AI hỗ trợ hiểu ngôn ngữ tự nhiên và xử lý hội thoại; các phép tính tiền và ghi nhận
số dư do backend thực hiện. LangGraph hỗ trợ điều phối tác vụ và bản xem thử.

| Thành phần | Công nghệ sử dụng |
| --- | --- |
| Giao diện | Next.js 16.4.6, React 19.3.0, TypeScript, Tailwind CSS 4.3.3 |
| Backend | Python 3.12, FastAPI, Pydantic, HTTPX, LangGraph |
| Database | PostgreSQL 16, SQLAlchemy, Alembic; SQLite cho phát triển local |
| AI trên bản public | OpenAI API, model `gpt-5.4-mini` |
| Triển khai | Docker Compose, Caddy 2, AWS EC2 Ubuntu 24.04 |

## Cài đặt và chạy mã nguồn

### Cách 1 — Docker Compose (khuyến nghị)

**Yêu cầu:** Docker Engine/Desktop đang chạy, Docker Compose v2 trở lên, kết nối
Internet và OpenAI API key có quyền dùng model cấu hình. Nếu tải source ZIP, giải nén
trước và mở terminal tại thư mục chứa `docker-compose.yml`.

```bash
cp .env.example .env
```

Mở `.env`, điền key của người chạy vào `OPENAI_API_KEY`; giữ `LLM_PROVIDER=openai`
và `OPENAI_MODEL_NAME=gpt-5.4-mini`. Sau đó chạy:

```bash
docker compose up -d --build --wait
docker compose ps -a
```

- Giao diện: http://localhost:3000/app
- Tài liệu API: http://localhost:8000/docs
- Kiểm tra backend: http://localhost:8000/health

Compose khởi tạo PostgreSQL và chạy `alembic upgrade head` trước khi mở backend.
Service `migrate` có trạng thái `Exited (0)` là hoàn tất thành công; các service còn lại
cần đang chạy. Hồ sơ mẫu có thể chọn trực tiếp từ giao diện.

Nếu không khởi động được, xem log:

```bash
docker compose logs --tail 100 migrate backend frontend
```

Để dừng hoặc mở lại:

```bash
docker compose stop
docker compose up -d --wait
```

Dữ liệu được giữ trong volume PostgreSQL. Lệnh `docker compose down -v` sẽ xóa volume
và dữ liệu của môi trường này. Chi phí gọi model thuộc tài khoản API key người chạy cung cấp.

### Cách 2 — Chạy riêng backend và frontend

Cần **Python 3.12** và **Node.js 22**. Hướng dẫn cấu hình môi trường, khởi tạo database
và chạy từng service: [backend/README.md](backend/README.md) và [frontend/README.md](frontend/README.md).

### Triển khai lên máy chủ

Dùng [hướng dẫn production](infra/README.md) và `docker-compose.production.yml`.
Cấu hình production dùng HTTPS và API cùng tên miền `/api/v1`; chỉ proxy mở cổng
80/443 ra Internet. File `.env.production.example` liệt kê các biến cần điền trên máy chủ.

## Cấu trúc mã nguồn

| Đường dẫn | Nội dung |
| --- | --- |
| `backend/app/` | API, điều phối AI, phân tích dòng tiền, solver và sandbox ledger |
| `backend/alembic/` | Migration database |
| `backend/tests/`, `backend/scripts/` | Test tự động, fixture và công cụ kiểm tra nghiệp vụ/AI |
| `frontend/src/`, `frontend/public/` | Giao diện, API client và tài sản hình ảnh |
| `data/` | Hồ sơ mẫu, taxonomy, policy và dữ liệu tham chiếu |
| `infra/` | Cấu hình HTTPS và hướng dẫn vận hành |
| `docs/legal/` | Danh mục dependency, phiên bản và nội dung giấy phép thu thập |
| `scripts/build_submission.py` | Đóng gói source ZIP từ commit đã lưu, kèm manifest SHA-256 |

## Kiểm thử

Backend (sau khi cài môi trường theo hướng dẫn backend):

```bash
cd backend
pytest -q
```

Mặc định test dùng database SQLite tạm. Đặt `TEST_DATABASE_URL` đến **database test riêng**
để kiểm tra PostgreSQL; không dùng database đang phục vụ sản phẩm.

Frontend:

```bash
cd frontend
npm ci
npm run typecheck
npm run lint
npm run test:sandbox-retry
npm run test:commands
npm run build
```

[GitHub Actions](https://github.com/AnhKhoaaaa/MOMO_Piggy/actions) chạy bộ test backend
trên SQLite/PostgreSQL 16 và kiểm tra frontend khi mở PR vào `develop`.

## Tài sản có sẵn, thư viện và công cụ AI

- **Mã nền của thành viên nhóm:** kế thừa phần ví, tài khoản, sổ cái và audit từ
  [Fintech-Sandbox-API](https://github.com/thanhbinh55/Fintech-Sandbox-API), điều chỉnh cho Piggy.
- **Mã do nhóm phát triển:** luồng tài chính theo mục tiêu, điều phối AI, solver,
  theo dõi/điều chỉnh kế hoạch, giao diện và bộ chuẩn hóa tiếng Việt tài chính của Piggy.
- **Công cụ AI:** Codex và Claude Code hỗ trợ lập trình, rà soát, tài liệu và tài sản hình ảnh;
  OpenAI API cung cấp model xử lý hội thoại khi sản phẩm chạy.
- **Thư viện và tài nguyên bên thứ ba:** FastAPI, SQLAlchemy, Pydantic, Alembic,
  Psycopg, HTTPX, LangGraph, Next.js, React, Tailwind CSS, font Be Vietnam Pro và các
  dependency liên quan. Nguồn dữ liệu tham chiếu được ghi trong từng JSON tại `data/knowledge/`.

**Danh mục đầy đủ, nguồn và giấy phép:** [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
Mã nguồn của nhóm được cấp phép theo [MIT](LICENSE); các thư viện/tài nguyên bên thứ ba
áp dụng giấy phép tương ứng được liệt kê trong khai báo.

## Tạo gói mã nguồn

Từ Git checkout sạch, sau khi commit các thay đổi:

```bash
python3 scripts/build_submission.py --output /tmp/piggy-source.zip
```

ZIP chứa mã nguồn, test, cấu hình mẫu, hướng dẫn và khai báo giấy phép. Gói không kèm
API key, file môi trường thật, database, dependency đã cài hay log chạy thử. Người nhận
cần điền API key riêng khi dựng lại sản phẩm. Mã commit và SHA-256 của từng file nằm
trong `SUBMISSION_MANIFEST.json` bên trong ZIP.
