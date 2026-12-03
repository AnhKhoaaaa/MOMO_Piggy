# Triển khai Piggy trên AWS Sandbox

Dùng một EC2 chạy Docker Compose, Caddy nhận HTTPS và yêu cầu tài khoản dùng thử.
Frontend gọi `/api/v1` cùng tên miền; backend và PostgreSQL không mở cổng ra ngoài.
Giữ OpenAI đã kiểm thử. Khoản 20 USD của sandbox chỉ dành cho dịch vụ AWS;
API OpenAI dùng tài khoản/chi phí riêng. Không cần Access Key AWS trên máy local.

Hướng dẫn này chưa có nghĩa sản phẩm đã deploy public. Chỉ chốt sau bước kiểm tra
link từ mạng ngoài. PR phải được merge trước khi triển khai từ `develop`; nếu chưa
merge, lấy nhánh `codex/deploy-postgres-readiness` chứa các tệp production này.

## 1. Tạo EC2 trong Console

- Đăng nhập tài khoản sandbox được cấp. Chọn Singapore `ap-southeast-1` theo email BTC.
- EC2 → Instances → Launch instances. Tên `piggy-contest`.
- Chọn Ubuntu Server 24.04 LTS x86_64 chính thức của Canonical.
- Ưu tiên máy 4 GB RAM như `t3.medium` nếu sandbox cho phép và tổng chi phí còn
  trong 20 USD. Kiểm tra giá hiển thị cho số ngày còn lại đến hết 11/12/2026,
  cộng EBS và public IPv4; nếu vượt ngân sách, chưa bấm Launch.
- Storage: gp3 40 GB; chỉ một máy, không GPU. Bật public IPv4 và dùng public subnet.
- Nếu dùng role sandbox, chỉ chọn role/profile BTC đã tạo và cho phép pass;
  `hackathon-bedrock-ec2` chỉ cần nếu dùng Bedrock. OpenAI không cần role Bedrock.
- Lưu key pair an toàn nếu dùng SSH trực tiếp; không gửi private key vào chat.
  Hoặc dùng EC2 Instance Connect với AMI và quyền phù hợp.
- Security Group: HTTP 80 và HTTPS 443 từ Internet. SSH 22 chỉ từ IP của đội
  khi dùng SSH trực tiếp; browser Instance Connect cần nguồn/prefix list đúng
  của EC2 Instance Connect theo tài liệu AWS. Không mở 3000, 8000 hoặc 5432.
- Nếu bị AccessDenied, gửi BTC tên thao tác bị chặn và region; không tìm cách
  tự mở rộng IAM hoặc tạo Access Key trái chính sách sandbox.

Nguồn: https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/ec2-instance-connect-prerequisites.html

## 2. Vào terminal của EC2 và cài Docker

Chọn instance → Connect → EC2 Instance Connect, user Ubuntu là `ubuntu`.
Nếu Instance Connect không được phép, dùng SSH với key pair đã lưu và cổng 22
chỉ cho IP của đội. Các lệnh dưới đây chạy trên EC2, không chạy trên Mac/CloudShell.

```bash
sudo apt-get update
sudo apt-get install -y ca-certificates curl git openssl
sudo install -m 0755 -d /etc/apt/keyrings
sudo curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
sudo chmod a+r /etc/apt/keyrings/docker.asc
sudo tee /etc/apt/sources.list.d/docker.sources > /dev/null <<EOF
Types: deb
URIs: https://download.docker.com/linux/ubuntu
Suites: $(. /etc/os-release && echo "${UBUNTU_CODENAME:-$VERSION_CODENAME}")
Components: stable
Architectures: $(dpkg --print-architecture)
Signed-By: /etc/apt/keyrings/docker.asc
EOF
sudo apt-get update
sudo apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
sudo systemctl enable --now docker
sudo docker version
sudo docker compose version
```

Nguồn: https://docs.docker.com/engine/install/ubuntu/

## 3. Lấy mã nguồn đúng bản

```bash
git clone --branch codex/deploy-postgres-readiness https://github.com/AnhKhoaaaa/MOMO_Piggy.git
cd MOMO_Piggy
git log -1 --oneline
```

Nếu repo private, dùng quy trình đăng nhập GitHub của đội trên máy chủ hoặc upload
ZIP đã loại `.env`, `.git`, `.aws`, database, cache và node_modules. Không nhét token
GitHub vào URL clone. Sau khi PR được merge có thể clone `develop` thay nhánh trên.

## 4. Chuẩn bị hostname và tài khoản giám khảo

Chưa có tên miền: dùng hostname chứa public IPv4 của EC2, ví dụ IP `1.2.3.4`
thì hostname là `piggy.1-2-3-4.sslip.io`. Dịch vụ DNS công cộng này trỏ về IP
được nhúng trong tên; đây là phụ thuộc bên ngoài, không phải tên miền đội sở hữu.
Nếu có tên miền riêng, tạo A record trỏ về public IPv4 đó và dùng tên miền riêng.

Không stop/start EC2 trong thời gian chấm vì public IPv4 tự cấp có thể thay đổi.
Nếu cần IP cố định, kiểm tra quyền và chi phí Elastic IP trước khi cấp. Khởi động
lại container không đổi IP của EC2. Caddy cần DNS đúng và cổng 80/443 truy cập được
để cấp/chạy chứng chỉ HTTPS. Không nộp link nếu chứng chỉ chưa hợp lệ.

Nguồn DNS: https://sslip.io/ ; HTTPS: https://caddyserver.com/docs/automatic-https

```bash
umask 077
cp .env.production.example .env.production
openssl rand -hex 24
nano .env.production
```

- `SITE_ADDRESS`: hostname thật, không thêm `https://` hoặc đường dẫn.
- `POSTGRES_PASSWORD`: chuỗi hex mới tạo. Chỉ dùng chữ/số hex để tránh ký tự cần URL encode.
- `OPENAI_API_KEY`: dán key mới tại terminal của máy chủ. Không commit file này.
- Giữ model và các cờ AI trong mẫu; không đổi sang Nova/Claude trong lúc deploy.

Key mới trong `.env` trên Mac không tự cập nhật lên EC2. Website và API mở công khai,
không yêu cầu tài khoản dùng thử. Mật khẩu database và API key chỉ lưu trên máy chủ.

## 5. Build và chạy bản public

Luôn dùng cùng tên project `piggy-prod` và cùng file env/Compose khi vận hành:

```bash
sudo docker compose --env-file .env.production -p piggy-prod -f docker-compose.production.yml config --quiet
sudo docker compose --env-file .env.production -p piggy-prod -f docker-compose.production.yml up -d --build --wait
sudo docker compose --env-file .env.production -p piggy-prod -f docker-compose.production.yml ps -a
sudo docker compose --env-file .env.production -p piggy-prod -f docker-compose.production.yml logs --tail 50 migrate proxy
```

Kỳ vọng: `db`, `backend`, `frontend` healthy; `migrate` Exited (0); `proxy` Up.
Mở `https://HOSTNAME/app` và dùng ngay, không cần đăng nhập. API cùng origin cũng
mở công khai; không truy cập trực tiếp cổng backend từ Internet.
Không cần chạy `docker compose.yml` phát triển cùng stack production này.

Nếu đổi API key trên EC2, lưu `.env.production` rồi nạp lại bằng:

```bash
sudo docker compose --env-file .env.production -p piggy-prod -f docker-compose.production.yml up -d --force-recreate backend
```

`restart backend` không nạp lại env của container cũ.

## 6. Chốt kiểm tra từ mạng ngoài

Dùng điện thoại 4G hoặc trình duyệt sạch trên máy khác, không chỉ localhost:

- HTTPS không có cảnh báo; web và API trả 200 khi không gửi thông tin đăng nhập.
- Chọn Tuấn Kiệt, bật AI phân loại khi muốn dùng model; còn giao dịch chưa rõ phải bị chặn.
- Phân loại hết → chat mục tiêu Nhật 24 triệu/12 tháng và nhà 400 triệu/60 tháng.
  Số tham chiếu: 1,95 + 5,3 = 7,25 triệu/tháng với dữ liệu/policy hiện tại.
- Lưu → góp kỳ 1, mặc định dư 3,15 triệu vào quỹ khẩn cấp → sang kỳ 2.
- Ghi sửa xe 5 triệu → xem và xác nhận góp 5,4 triệu; ví cuối 9.652.500đ.
- Hỏi tác động giảm góp và kịch bản bất lợi; kiểm tra nguồn số, kỳ áp dụng và không ghi tiền lần nữa.
- Test thêm hai lựa chọn tiền dư (đẩy nhanh/chọn mục tiêu mới) bằng phiên độc lập,
  tải lại giữ bản xem thử, gửi lại không trừ tiền trùng, desktop và mobile không tràn chữ.
- Tắt laptop của đội vẫn mở được link. Không nộp URL có `localhost`/`127.0.0.1`.

Nếu chat báo quota/auth/model lỗi, kiểm tra key và tài khoản OpenAI; 20 USD AWS
không trả tiền cho OpenAI. Không in `.env.production` vào log hỗ trợ.

## 7. Giữ sản phẩm hoạt động và bàn giao

- Giữ máy chạy đến hết 11/12/2026 theo yêu cầu BTC đã gửi; kiểm tra tài khoản sandbox
  chưa bị thu hồi và còn ngân sách. Theo dõi EC2/EBS/public IPv4 và chi phí model riêng.
- Backup PostgreSQL trước cập nhật; file có thể chứa dữ liệu người dùng nên không commit:

```bash
umask 077
sudo docker compose --env-file .env.production -p piggy-prod -f docker-compose.production.yml exec -T db pg_dump -U piggy piggy_db > "$HOME/piggy-backup-$(date +%Y%m%d-%H%M%S).sql"
```

- Tuyệt đối không `down -v` khi cần giữ dữ liệu. Đổi project name tạo volume khác,
  có thể khiến app trông như mất dữ liệu.
- PDF hướng dẫn tối đa 1 trang A4: URL HTTPS và luồng bắt đầu; không cần tài khoản web.
- Slide PDF tối đa 10 trang; video MP4 tối đa 3 phút, link tới file và quyền xem phù hợp.
- ZIP mã nguồn có README, `.env.example`/`.env.production.example`, khai báo tài sản,
  thư viện/font/icon/công cụ AI và giấy phép; không có key, mật khẩu, private key hoặc DB.

## Kiểm chứng bộ production ở local

Đã build frontend với API cùng origin `/api/v1`, khởi động bộ production trên
project/volume thử riêng. Chứng chỉ localhost được kiểm tra bằng CA nội bộ Caddy
(không tắt xác thực TLS). Lần kiểm chứng ban đầu dùng Basic Auth; cấu hình hiện tại
đã bỏ lớp đăng nhập theo yêu cầu sản phẩm. HTTP qua proxy chạy hai kỳ và retry đạt,
ví cuối 9.652.500đ. Web, health và danh sách hồ sơ trên AWS đã được kiểm tra trả 200
qua HTTPS mà không gửi thông tin đăng nhập sau khi bỏ Basic Auth.
Đây chưa phải kiểm tra chứng chỉ public hoặc quyền EC2 của sandbox. Key OpenAI mới
trong `.env` trên máy dev đã gọi thành công `gpt-5.4-mini` ở lượt kiểm tra riêng;
key không được đưa vào repository hoặc các image frontend.

## Kiểm tra Docker + PostgreSQL trước khi deploy

Cần Docker Engine/Compose đang chạy và đủ dung lượng để tải image, cài dependency,
và build Next.js (nên chừa ít nhất 10 GB). Các mật khẩu/cổng trong Compose hiện là
cấu hình phát triển; việc này chưa thay thế bước cấu hình bảo vệ cho bản public.

Từ root repo:

```bash
cp .env.example .env
# Điền API key nếu kiểm tra chat với model thật.
docker compose -p piggy-deploy-check up -d --build --wait
# migrate phải Exited (0); db và backend phải healthy.
docker compose -p piggy-deploy-check ps -a
docker compose -p piggy-deploy-check logs migrate
docker compose -p piggy-deploy-check run --rm migrate python -m alembic current
curl --fail http://localhost:8000/health
curl --fail http://localhost:3000/app
```

Project `piggy-deploy-check` tạo volume riêng khi chạy lần đầu. Nếu project này đã
có dữ liệu, dùng tên project mới để kiểm tra database trắng; đừng xóa volume cũ.
Nếu cổng 5432/8000/3000 đang dùng, dùng Compose override để chọn cổng trống.
Service `migrate` và `backend` dùng cùng image, cùng database và policy.

`alembic upgrade head` chạy lại phải thành công mà không xóa dữ liệu. Sau khi
lập kế hoạch/góp thử, ghi nhận số dư và ID phiên, chạy lại lệnh trên rồi restart:

```bash
docker compose -p piggy-deploy-check restart db backend frontend
docker compose -p piggy-deploy-check ps -a
```

Kiểm tra lại số dư, biên nhận và bản lưu bằng phiên cũ. `docker compose down`
giữ volume; `docker compose down -v` xóa dữ liệu và chỉ dùng cho project thử
đã xác nhận không cần giữ.

Khi chạy image backend bên ngoài Compose, vẫn phải chạy `python -m alembic
upgrade head` như một bước triển khai trước khi mở traffic.


### Kết quả kiểm chứng 03/12/2026

- Build hai image và chạy Compose đạt. Database trắng từ 0 bảng lên 17 bảng,
  migration `0007_command_receipts`, service migrate kết thúc mã 0.
- 59 test PostgreSQL chạy trong image backend đạt, gồm migration, tiền dư,
  tác động giảm góp, retry và giao dịch. Đây là nhóm test trọng yếu, không phải
  toàn bộ bộ test PostgreSQL.
- API chạy hai kỳ: kỳ 1 góp 7.250.000đ và thêm 3.150.000đ vào quỹ khẩn cấp;
  kỳ 2 chi sửa xe 5.000.000đ rồi góp 5.400.000đ. Ví cuối 9.652.500đ.
  Xác nhận lại kỳ góp không ghi trùng; sổ cái cân bằng.
- Chạy lại migration và restart PostgreSQL/backend/frontend giữ nguyên trạng thái.
- Đã sửa lỗi image đặt backend sai cấp thư mục khiến taxonomy/knowledge
  tìm dưới `/data` thay vì `/app/data`.
- Lần kiểm tra này dùng mô phỏng nghiệp vụ qua HTTP, không gọi model thật và
  chưa triển khai public. Cấu hình tài khoản/cổng mặc định vẫn là cấu hình dev.

## Phục hồi từ backup (chỉ khi thực sự cần rollback)

Backup chứa dữ liệu phiên nên giữ riêng trên server, không đưa vào ZIP bài nộp.
Trước khi phục hồi, dừng các service ghi dữ liệu; kiểm tra backup và tạo thêm một bản sao
DB hiện tại. Đảm bảo code/migration tương thích bản backup. Không chạy lệnh này trên DB
đang phục vụ người dùng chỉ để thử nghiệm; diễn tập ở database/project riêng.

```bash
# Đặt BACKUP_SQL tới bản pg_dump đã kiểm tra; thao tác này thay thế database hiện tại.
sudo docker compose --env-file .env.production -p piggy-prod -f docker-compose.production.yml stop proxy frontend backend
sudo docker compose --env-file .env.production -p piggy-prod -f docker-compose.production.yml exec -T db dropdb -U piggy --if-exists piggy_db
sudo docker compose --env-file .env.production -p piggy-prod -f docker-compose.production.yml exec -T db createdb -U piggy piggy_db
sudo docker compose --env-file .env.production -p piggy-prod -f docker-compose.production.yml exec -T db psql -v ON_ERROR_STOP=1 -U piggy -d piggy_db < "$BACKUP_SQL"
sudo docker compose --env-file .env.production -p piggy-prod -f docker-compose.production.yml up -d --wait
```

Các tài liệu thiết kế cũ có thể mô tả provider hoặc tính năng dự kiến. README gốc,
THIRD_PARTY_NOTICES.md và docs/SUBMISSION_HANDOFF.md là tài liệu bàn giao bản hiện tại.
