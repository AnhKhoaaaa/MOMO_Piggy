# Kho tri thức tham chiếu

Bản MVP dùng JSON tại thư mục này và `policy_config.yaml`, cùng kiến thức khái niệm
trong `backend/app/services/planning_knowledge.py`. Đây là dữ liệu tham chiếu có cấu trúc,
không phải vector database hay hệ RAG hoàn chỉnh.

Các JSON lưu URL nguồn, ngày đối chiếu và giới hạn của thông tin về TCBF, VIBF, VESAF,
Túi Thần Tài. Không bao gồm PDF factsheet gốc. Không mặc nhiên xem các mức phí/lợi suất
là báo giá hiện hành; lợi suất và mức giảm dùng cho demo lấy từ policy mô phỏng.
Nguồn tham chiếu giữ quyền của đơn vị phát hành; xem `THIRD_PARTY_NOTICES.md` ở gốc repo.
