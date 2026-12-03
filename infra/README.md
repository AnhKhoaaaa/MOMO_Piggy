# Hướng dẫn Deploy AWS ($20 Budget) & AgentCore Runtime

1. **Compute (Web + API):** Chạy `docker compose up -d --build` trên 1 EC2 `t3.small` hoặc `t3.medium` (region `ap-southeast-1`) kèm Caddy reverse proxy tự cấp chứng chỉ HTTPS.
2. **AI Runtime:** Kết nối `LLM_PROVIDER=bedrock` với IAM Role cấp quyền `bedrock:InvokeModel` cho `anthropic.claude-3-5-sonnet-*` và `anthropic.claude-3-5-haiku-*`, đóng gói Agent Orchestrator tương thích Amazon Bedrock AgentCore Runtime.
3. **Kiểm soát chi phí:** Đặt AWS Billing Alarm ở mức `$10` và `$15` ngay khi khởi tạo server.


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
