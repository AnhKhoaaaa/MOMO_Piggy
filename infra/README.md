# Triển khai và vận hành Piggy

Production chạy bằng Docker Compose trên một máy chủ Ubuntu: Caddy nhận HTTPS,
chuyển `/api/*` và `/health` đến FastAPI, các đường dẫn giao diện đến Next.js.
PostgreSQL và backend nằm trong mạng Docker. Người dùng truy cập sản phẩm trực tiếp,
không cần tài khoản website.

## 1. Chuẩn bị máy chủ

- Ubuntu 24.04 x86_64, Docker Engine và Docker Compose plugin. Hướng dẫn cài Docker:
  https://docs.docker.com/engine/install/ubuntu/
- Bản triển khai của nhóm dùng AWS EC2 `t3.medium`, 4 GB RAM, ổ gp3 40 GB tại Singapore.
  Khi chọn hạ tầng khác, cần đủ dung lượng cho image/dependency và build Next.js.
- Public IPv4 và tên miền trỏ về máy chủ; mở cổng TCP 80/443. SSH 22 chỉ cho IP quản trị.
  Giữ cổng 3000, 8000 và 5432 trong mạng nội bộ.
- OpenAI API key có quyền gọi model cấu hình và đủ hạn mức. Chi phí API tách khỏi AWS.

Nếu chưa có tên miền riêng, có thể dùng hostname chứa IP, ví dụ
`piggy.1-2-3-4.sslip.io` cho IP `1.2.3.4`. Caddy cần DNS trỏ đúng và cổng 80/443
truy cập được để cấp chứng chỉ. Giữ IP ổn định trong thời gian phục vụ sản phẩm.

Tài liệu: https://sslip.io/ và https://caddyserver.com/docs/automatic-https

## 2. Chuẩn bị mã nguồn và biến môi trường

Lấy source ZIP của bản phát hành hoặc clone repo bằng tài khoản có quyền:

```bash
git clone --branch develop https://github.com/AnhKhoaaaa/MOMO_Piggy.git
cd MOMO_Piggy
```

Nếu dùng ZIP, giải nén và mở terminal tại thư mục chứa `docker-compose.production.yml`.
Các lệnh bên dưới chạy trên máy chủ, tại thư mục gốc mã nguồn.

```bash
umask 077
cp .env.production.example .env.production
openssl rand -hex 24
nano .env.production
```

| Biến | Giá trị cần điền |
| --- | --- |
| `SITE_ADDRESS` | Hostname thật, không có `https://` hay đường dẫn |
| `POSTGRES_PASSWORD` | Chuỗi hex được tạo ở bước trên, dùng cho database mới |
| `OPENAI_API_KEY` | API key của tài khoản vận hành |
| `LLM_PROVIDER` | `openai` |
| `OPENAI_MODEL_NAME` | `gpt-5.4-mini` hoặc model tương thích được người vận hành kiểm tra |
| `LLM_GEMINI_FALLBACK_ENABLED` | `true` để cho phép chuyển dự phòng |
| `GEMINI_API_KEY` | Key của project Gemini còn hạn mức/số dư |
| `GEMINI_MODEL_NAME` | `gemini-3.5-flash-lite` |

Giữ các cờ AI theo mẫu để chạy cùng luồng sản phẩm. `.env.production` chỉ lưu trên máy chủ;
không đưa file này vào Git hoặc gói nộp. Khi cập nhật bản đang chạy, giữ mật khẩu database
hiện có: thay biến mật khẩu không tự đổi mật khẩu đã lưu trong PostgreSQL volume.

## 3. Build và khởi động

Dùng file production độc lập, luôn giữ cùng project name `piggy-prod`:

```bash
sudo docker compose --env-file .env.production -p piggy-prod -f docker-compose.production.yml config --quiet
sudo docker compose --env-file .env.production -p piggy-prod -f docker-compose.production.yml up -d --build --wait
sudo docker compose --env-file .env.production -p piggy-prod -f docker-compose.production.yml ps -a
```

`db`, `backend`, `frontend` cần healthy; `migrate` hoàn tất `Exited (0)`; `proxy` đang chạy.
Compose chờ database, chạy `alembic upgrade head`, rồi mới mở backend/frontend.
Mở `https://HOSTNAME/app` bằng trình duyệt để sử dụng.

Khi cần kiểm tra lỗi:

```bash
sudo docker compose --env-file .env.production -p piggy-prod -f docker-compose.production.yml logs --tail 100 migrate backend frontend proxy
```

## 4. Kiểm tra sau triển khai

Dùng trình duyệt/mạng khác với máy chủ:

- `/app`, `/health` và `/api/v1/planner/personas` mở được bằng HTTPS hợp lệ, không hỏi tài khoản.
- Chọn hồ sơ mẫu, xác nhận giao dịch chưa rõ, chat và lưu kế hoạch.
- Xem phiếu, xác nhận góp tiền và tải lại để đối chiếu số dư/biên nhận.
- Sang kỳ tiếp theo, thêm khoản chi thử và xem đề xuất điều chỉnh.

[Kịch bản hai kỳ](../docs/11_DEMO_MVP_HAI_KY.md) cung cấp các số tham chiếu.
Nếu model báo lỗi, kiểm tra cấu hình key, quyền dùng model và hạn mức OpenAI.
Nếu phiếu trả 409 do dữ liệu đã đổi, tải đề xuất mới rồi xem/xác nhận lại.

## 5. Cập nhật phiên bản

Backup database trước khi cập nhật. Với Git checkout sạch, lấy commit đã duyệt bằng
`git pull --ff-only origin develop`. Với source ZIP, dùng thư mục giải nén sạch và
chuyển `.env.production` từ bản trước sang; giữ cùng project name `piggy-prod` để
sử dụng đúng PostgreSQL/Caddy volume. Sau đó chạy lại lệnh build/khởi động ở bước 3.

Khi chỉ thay API key, lưu `.env.production` rồi tạo lại backend:

```bash
sudo docker compose --env-file .env.production -p piggy-prod -f docker-compose.production.yml up -d --force-recreate backend
```

Lệnh `restart` không nạp lại biến môi trường của container. Không dùng `down -v` khi
cần giữ dữ liệu. Dừng/rồi khởi động EC2 có thể đổi IP public; cần cập nhật DNS/hostname
nếu IP thay đổi.

## 6. Backup và phục hồi

Tạo backup riêng, không đưa vào repo hoặc bài nộp:

```bash
umask 077
sudo docker compose --env-file .env.production -p piggy-prod -f docker-compose.production.yml exec -T db pg_dump -U piggy piggy_db > "$HOME/piggy-backup-$(date +%Y%m%d-%H%M%S).sql"
```

Để phục hồi, kiểm tra backup và tạo thêm bản sao DB hiện tại. Chọn code tương thích
với schema của backup; diễn tập trên môi trường riêng trước khi thay database đang dùng.
Các lệnh sau **thay thế database**; đặt `BACKUP_SQL` tới đường dẫn file SQL cần phục hồi:

```bash
sudo docker compose --env-file .env.production -p piggy-prod -f docker-compose.production.yml stop proxy frontend backend
sudo docker compose --env-file .env.production -p piggy-prod -f docker-compose.production.yml exec -T db dropdb -U piggy --if-exists piggy_db
sudo docker compose --env-file .env.production -p piggy-prod -f docker-compose.production.yml exec -T db createdb -U piggy piggy_db
sudo docker compose --env-file .env.production -p piggy-prod -f docker-compose.production.yml exec -T db psql -v ON_ERROR_STOP=1 -U piggy -d piggy_db < "$BACKUP_SQL"
sudo docker compose --env-file .env.production -p piggy-prod -f docker-compose.production.yml up -d --wait
```

## 7. Duy trì bản dự thi

Giữ máy chủ và dịch vụ AI hoạt động đến hết **11/12/2026** theo yêu cầu BTC đã gửi.
Theo dõi ngân sách EC2/EBS/public IPv4, hạn tài khoản sandbox và hạn mức OpenAI;
chỉ riêng trạng thái EC2 Running không bảo đảm tài khoản/API sẽ còn hiệu lực đến ngày đó.

## Gemini dự phòng

OpenAI vẫn là provider chính. Các lời gọi structured cho phép fallback sẽ chuyển
sang Gemini khi OpenAI lỗi xác thực, lỗi dịch vụ, hết hạn mức, timeout hoặc trả dữ
liệu không hợp lệ. Gemini chỉ được sử dụng khi cờ fallback bật và có key.
Ngân sách thời gian mỗi lời gọi là 30 giây; OpenAI có tối đa 20 giây khi có dự phòng.
Nếu cả hai provider lỗi, hệ thống báo không xử lý được; không coi bật cờ là bảo đảm
khả dụng. Gemini 402 yêu cầu kiểm tra số dư trả trước của project trong AI Studio.

Sau khi thêm key/cờ vào `.env.production`, tạo lại backend bằng lệnh ở mục 5.
Kiểm thử key lỗi trên container/phiên riêng, không thay key OpenAI thật của website.
Tra cứu web và những lời gọi đặt `allow_fallback=False` không được bao phủ bởi cơ chế
structured fallback này. Hãy kiểm tra riêng các nhánh đó nếu dùng trong demo.
