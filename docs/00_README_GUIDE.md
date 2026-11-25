# Hướng dẫn sử dụng bộ tài liệu Hoa Tiêu

**Hạn chót nộp bài MoMo Tech Contest:** 23:59:59, ngày **03/12/2026** (còn 8 ngày làm việc tính từ 25/11/2026).
**Mục tiêu chung:** Giao ra một sản phẩm chạy thật trên AWS/Web, tính toán được trên dữ liệu thật của từng người dùng chứ không phải màn hình mockup trả kết quả viết sẵn.

## Bản đồ tài liệu trong thư mục `docs/`

| File | Dành cho ai | Nội dung & Cách dùng hàng ngày |
| :--- | :--- | :--- |
| [01_PRODUCT_SCOPE_AND_SUCCESS.md](01_PRODUCT_SCOPE_AND_SUCCESS.md) | **Cả team (Product + Dev)** | Đọc đầu tiên để thống nhất 1 hướng: luồng 4 bước cốt lõi, bảng phân loại **Must / Should / Could / Won't Have**, và tiêu chí kiểm tra hoàn thành (Acceptance Criteria). |
| [02_PRODUCT_DATA_HANDOFF.md](02_PRODUCT_DATA_HANDOFF.md) | **Team Product / Business** | Danh sách số liệu thị trường thật cần rà soát và xác nhận (thay cho bộ P0 nặng nề cũ). Đã điền sẵn bộ số liệu mặc định chuẩn VN để Dev chạy code ngay, Product chỉ việc sửa số nếu thấy chưa hợp lý. |
| [03_DEV_IMPLEMENTATION_PLAN.md](03_DEV_IMPLEMENTATION_PLAN.md) | **Team Dev (Backend + Frontend + AI)** | Thiết kế kỹ thuật chi tiết: tận dụng code cũ (`Fintech-Sandbox-API`, `voice-pay-mvp`), tích hợp AWS Bedrock / AgentCore / Kiro, công thức toán học, JSON API Contract và lịch chia việc từng ngày đến 03/12. |

## 3 Quy tắc kỷ luật để không sa lầy

1. **Chưa xong Must Have thì cấm đụng vào Should/Could Have.** Mục tiêu đến hết ngày **29/11** là luồng chính (Phân tích thu chi → Đặt mục tiêu tự nhiên → Tính lộ trình chia giỏ lớn nhỏ → Bấm lưu/thực thi thử) phải chạy thông suốt từ đầu đến cuối.
2. **Không tranh luận trên lý thuyết — chỉnh trực tiếp trên file tham số.** Mọi con số nghiệp vụ (lãi suất, ngưỡng chi tiêu, trần rủi ro) đều nằm trong file cấu hình `policy_config.yaml`. Product muốn đổi số nào thì sửa file đó, Dev không sửa logic code tay.
3. **Mọi câu trả lời liên quan đến tiền đều do code Python tính.** AI (Bedrock / Gemini) chỉ làm 2 việc: hiểu câu tiếng Việt tự nhiên để bóc tách tham số, và diễn giải kết quả đã tính xong.
