# Tài liệu Piggy

| Tài liệu | Mục đích |
| --- | --- |
| [README](../README.md) | Tổng quan sản phẩm, dùng thử, công nghệ và cách chạy source |
| [Backend](../backend/README.md) | Cấu hình API, database, migration và test |
| [Frontend](../frontend/README.md) | Cấu hình và phát triển giao diện |
| [Production](../infra/README.md) | Deploy, cập nhật, backup và phục hồi |
| [Khai báo tài sản](../THIRD_PARTY_NOTICES.md) | Mã có sẵn, công cụ AI, tài nguyên và giấy phép |
| [Giấy phép dependency](legal/) | Inventory theo image AWS và frontend lockfile |
| [Kịch bản hai kỳ](11_DEMO_MVP_HAI_KY.md) | Các bước và số tham chiếu để tự kiểm tra |

`02_PRODUCT_DATA_HANDOFF.md` là dữ liệu thiết kế ban đầu được công cụ
`backend/scripts/run_golden_set.py` dùng làm đầu vào cho golden set. Các giả định
đang chạy được quản lý ở `data/policy_config.yaml`; nguồn tham chiếu nằm trong
`data/knowledge/`. Báo cáo và log thử nghiệm cũ có thể tra lại qua lịch sử Git.
