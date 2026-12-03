# Khai báo tài sản có sẵn, thư viện và công cụ AI

Tài liệu cho bài dự thi Piggy (TD26-YX5VUT), theo yêu cầu khai báo Điều 12 và 28 mà BTC gửi cho đội.
Thông tin triển khai và inventory ghi nhận ngày 03/12/2026; không coi mọi dependency là mã do đội tự viết.

## Tài sản có sẵn của thành viên nhóm

| Tài sản | Phần dùng trong Piggy | Nguồn và quyền |
| --- | --- | --- |
| Fintech-Sandbox-API | Nền mô hình ví/tài khoản, ledger, audit và migration core; đã điều chỉnh cho Piggy | https://github.com/thanhbinh55/Fintech-Sandbox-API — người đại diện xác nhận là mã của thành viên nhóm. Khai báo là tài sản có sẵn, không nhận là toàn bộ phát triển mới cho cuộc thi. |
| Chuẩn hóa tiếng Việt tài chính (ITN) | `backend/app/services/vi_financial_itn.py`: tái triển khai quy tắc diễn đạt tiền/thời gian, kiểm chứng trích dẫn | Header chỉ rõ tham chiếu `Fintech-Sandbox-API/voice_copilot/app/vi_financial_itn.py`, commit `0c281da`. Không đóng gói Gipformer/STT hay toàn bộ voice-pay-mvp. |

Người đại diện xác nhận cả hai file ITN do nhóm tự viết; Piggy được viết lại hoàn toàn,
chỉ dẫn chiếu quy ước từ lóng tiền tệ đã thống nhất ở repo nền. Ghi chú “adapted ... from
Zalo AI Challenge Vietnamese ITN” trong repo nền chỉ nói về tham khảo ý tưởng/quy ước
chuẩn hóa, không sao chép mã từ repo/thư viện ngoài; vì vậy không có mã ITN bên thứ ba
cần gán giấy phép. Đối chiếu hai file không thấy đoạn dài trùng nguyên văn. Đây là xác
nhận nguồn gốc của tác giả/nhóm, không phải kết luận chỉ suy từ phép so sánh văn bản.

Repo nền có badge MIT nhưng không có file LICENSE tại checkout kiểm tra; quyền tái sử
dụng phần do thành viên viết được nhóm xác nhận. Mã Piggy do nhóm bàn giao theo LICENSE
ở gốc, vẫn giữ khai báo tài sản có sẵn để phân biệt phần kế thừa và phần phát triển mới.

## Hình ảnh, icon, font và dữ liệu

| Tài sản | Khai báo |
| --- | --- |
| `frontend/public/piggy/*.png`, `frontend/public/piggy/figma/*` | Người đại diện xác nhận mascot/ảnh Piggy được tạo với Codex và Claude Code, do đội lựa chọn/chỉnh sửa. SVG UI nằm cùng bộ asset. Không gán nhãn thư viện icon bên thứ ba khi chưa có nguồn khác; quyền sử dụng đầu ra theo điều khoản công cụ và đầu vào do đội cung cấp. Tên thư mục `figma` chỉ là đường dẫn asset, không xác nhận công cụ sinh ảnh/model nền. |
| Be Vietnam Pro | Đóng gói bằng `@fontsource/be-vietnam-pro` 5.3.0; SIL Open Font License 1.1. Bản văn giấy phép/copyright đi kèm được lưu trong inventory frontend. |
| `data/personas/`, fixtures/test và giao dịch sandbox | Hồ sơ/giao dịch mô phỏng phục vụ thử nghiệm; không khai báo là sao kê khách hàng thật. |
| `data/policy_config.yaml`, `data/cashflow_taxonomy.yaml` | Quy tắc và giả định sản phẩm do đội cấu hình; không coi lợi suất/mức giảm là lợi suất thị trường được bảo đảm. |
| `data/knowledge/*.json` | Tóm tắt tham chiếu, giữ URL nguồn TCBS, VinaCapital và MoMo, ngày đối chiếu/giới hạn trong từng file. Không phân phối PDF factsheet gốc; nguồn vẫn thuộc bên phát hành, không nằm trong MIT của đội. |
| Khái niệm tài chính | `backend/app/services/planning_knowledge.py` ghi nguồn Investor.gov tại từng khái niệm; là bản giải thích/tóm tắt, không tuyên bố tài liệu gốc thuộc sở hữu đội. |

Piggy dùng nhận diện riêng, không phải sản phẩm chính thức của MoMo. Tên MoMo trong README dùng
để xác định cuộc thi hoặc nguồn tham chiếu, không xác nhận tài trợ/ủy quyền cho sản phẩm.

## Công cụ AI và dịch vụ

- **Codex, Claude Code:** hỗ trợ lập trình, rà soát, tài liệu và tạo/chỉnh asset theo xác nhận của người đại diện. Không xác định model tạo ảnh cụ thể chỉ từ tên coding agent.
- **OpenAI API:** AI runtime trên AWS dùng `gpt-5.4-mini`; HTTPX gọi API. Không có API key trong gói nộp.
- **AWS EC2/EBS và Docker/Caddy/PostgreSQL:** hạ tầng bản public. OpenAI có hạn mức/chi phí riêng.
- **Không dùng Kiro** theo xác nhận của người đại diện. Không khai Bedrock/AgentCore là thành phần đang vận hành; `boto3`/`google-genai` chỉ là dependency của các provider tùy chọn trong code.
- Không khai `vnstock`, Recharts, shadcn/ui hay STT/Gipformer là dependency thực tế: không nằm trong manifest của bản nộp.

## Giấy phép thư viện

`LICENSE` ở gốc chỉ áp dụng mã do đội cấp phép. Giữ nguyên các license/notice của dependency khi phân phối.
Psycopg/Psycopg Binary dùng LGPL-3.0-only; không gộp chúng vào MIT của Piggy. Gói source
không đóng gói wheel/binary của dependency; Docker cài từ upstream và giữ metadata giấy phép.
Không chỉnh sửa mã dependency trong bản này. Khi phân phối image/binary riêng phải giữ notice
và đáp ứng nghĩa vụ của từng giấy phép, bao gồm phần thư viện nhị phân phụ thuộc.

- Python runtime: **69 package** lấy từ metadata và license files của image backend đang chạy AWS; `docs/legal/python-runtime-packages.json` chứa thông báo gốc.
- Frontend: **434 package** trong lockfile, bao gồm dev/optional/platform; `docs/legal/frontend-packages.json` ghi version/license/resolved.
- **369 package** frontend thực sự cài trong image AWS có inventory `docs/legal/frontend-installed-licenses.json`, gồm license/notice gốc thu được. Các package optional cho nền tảng khác có thể không cài trên AWS.
- PostgreSQL 16 (PostgreSQL License), Caddy 2 (Apache-2.0), Python/Node và gói hệ điều hành nằm trong image upstream; image giữ tài liệu license của nhà phát hành. Không phân phối các image trong ZIP.

### Dependency Python trực tiếp trên runtime AWS

| Thư viện | Phiên bản cài | Giấy phép theo metadata upstream |
| --- | --- | --- |
| alembic | 1.20.1 | MIT |
| boto3 | 1.44.18 | Apache-2.0 |
| fastapi | 0.165.0 | MIT |
| google-genai | 3.7.0 | Apache-2.0 |
| httpx | 0.29.0 | BSD-3-Clause |
| langgraph | 1.2.25 | MIT |
| psycopg | 3.3.9 | LGPL-3.0-only |
| psycopg-binary | 3.3.9 | LGPL-3.0-only |
| pydantic | 2.14.4 | MIT |
| pydantic-settings | 2.16.3 | MIT |
| PyYAML | 6.0.4 | MIT |
| SQLAlchemy | 2.1.9 | MIT |
| uvicorn | 0.55.0 | BSD-3-Clause |

Phiên bản Python trong manifest có khoảng phiên bản; inventory ghi lại bản đã cài trên AWS,
không tự coi `backend/uv.lock` là lock được Docker sử dụng (Docker hiện chạy pip theo pyproject).
Giấy phép build/test như pytest nằm trong upstream khi cài `.[dev]`; không nằm trong image runtime.
