# Khai báo tài sản có sẵn, thư viện và công cụ AI

**Sản phẩm:** Piggy · **Đội:** BÚN BÒ, BÁNH ÉP và MẮM NÊM · **Mã đội:** TD26-YX5VUT.
Danh mục dưới đây ghi nguồn và giấy phép của các thành phần sử dụng trong bài dự thi.
Danh mục phiên bản và giấy phép được ghi nhận ngày **03/12/2026** từ môi trường triển khai
và file khóa dependency của frontend.

## 1. Mã nguồn có sẵn của thành viên nhóm

| Thành phần | Nguồn | Phạm vi sử dụng trong Piggy |
| --- | --- | --- |
| Fintech-Sandbox-API | https://github.com/thanhbinh55/Fintech-Sandbox-API | Kế thừa và điều chỉnh mô hình ví/tài khoản, sổ cái kép, audit và migration core. |
| Quy ước chuẩn hóa tiếng Việt tài chính | `voice_copilot/app/vi_financial_itn.py` trong repo trên, commit `0c281da` | Tham chiếu quy ước từ lóng tiền tệ; bộ chuẩn hóa `backend/app/services/vi_financial_itn.py` của Piggy được nhóm tự viết lại. |

Các thành phần trên thuộc thành viên nhóm và được nhóm cho phép sử dụng, điều chỉnh
trong Piggy. Phần kế thừa được khai báo là tài sản có sẵn. Mã mới của Piggy gồm luồng
lập kế hoạch theo mục tiêu, điều phối AI, solver, theo dõi/điều chỉnh và giao diện.

Hai bộ ITN do nhóm tự viết. Phần tham khảo Zalo AI Challenge trong repo nền là
ý tưởng và quy ước chuẩn hóa văn bản tiếng Việt; không sử dụng mã nguồn bên ngoài.

## 2. Hình ảnh, font và dữ liệu

| Tài sản | Nguồn / cách sử dụng | Giấy phép hoặc quyền sử dụng |
| --- | --- | --- |
| Mascot, biểu cảm và tài sản UI tại `frontend/public/piggy/` | Nhóm tạo và chỉnh sửa với sự hỗ trợ của Codex, Claude Code | Tài sản do nhóm chuẩn bị; sử dụng theo điều khoản công cụ AI và đầu vào của nhóm. |
| Be Vietnam Pro | `@fontsource/be-vietnam-pro` 5.3.0 | SIL Open Font License 1.1; license/copyright lưu trong danh mục giấy phép frontend. |
| Hồ sơ mẫu và giao dịch thử | `data/personas/`, fixture và dữ liệu sandbox do nhóm xây dựng | Dữ liệu mô phỏng phục vụ sản phẩm và kiểm thử. |
| Chính sách tính và taxonomy | `data/policy_config.yaml`, `data/cashflow_taxonomy.yaml` do nhóm cấu hình | Giả định mô phỏng của sản phẩm. |
| Thông tin tham chiếu sản phẩm | Các JSON tại `data/knowledge/`, ghi URL nguồn TCBS, VinaCapital, MoMo và ngày đối chiếu | Bản tóm tắt phục vụ giải thích; tài liệu nguồn thuộc đơn vị phát hành. |
| Khái niệm tài chính | `backend/app/services/planning_knowledge.py`, dẫn nguồn Investor.gov tại từng khái niệm | Nhóm biên soạn phần giải thích, giữ dẫn nguồn tham khảo. |

## 3. Công cụ AI và dịch vụ

| Công cụ / dịch vụ | Vai trò |
| --- | --- |
| Codex | Hỗ trợ lập trình, kiểm tra, rà soát, tài liệu và tài sản hình ảnh |
| Claude Code | Hỗ trợ phát triển mã nguồn và tài sản của sản phẩm |
| OpenAI API — `gpt-5.4-mini` | Model đang dùng cho hội thoại và xử lý yêu cầu trên bản public |
| Gemini API — `gemini-3.5-flash-lite` | Provider dự phòng cho lời gọi structured khi OpenAI lỗi và có key/cờ cấu hình |
| AWS EC2/EBS | Máy chủ ứng dụng và lưu trữ |
| Docker Compose, Caddy, PostgreSQL | Đóng gói, HTTPS và database |

Mã gateway có hỗ trợ cấu hình provider tùy chọn qua `boto3` và `google-genai`.
OpenAI là provider chính; `google-genai` hỗ trợ Gemini dự phòng. Các dependency
provider đều được khai báo trong danh mục dependency.

## 4. Thư viện mã nguồn mở

Các phiên bản chính của frontend:

| Thư viện | Phiên bản | Giấy phép |
| --- | --- | --- |
| Next.js | 16.4.6 | MIT |
| React / React DOM | 19.3.0 | MIT |
| Tailwind CSS | 4.3.3 | MIT |
| TypeScript, ESLint và dependency công cụ | Theo `frontend/package-lock.json` | Xem danh mục đầy đủ bên dưới |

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

## 5. Danh mục đầy đủ và thông báo bản quyền

| File | Nội dung |
| --- | --- |
| [python-runtime-packages.json](docs/legal/python-runtime-packages.json) | 69 package Python trong image backend AWS: tên, phiên bản, metadata và nội dung license/notice |
| [frontend-packages.json](docs/legal/frontend-packages.json) | 434 package trong frontend lockfile, gồm dependency dev/optional: phiên bản, nguồn và giấy phép |
| [frontend-installed-licenses.json](docs/legal/frontend-installed-licenses.json) | 369 package frontend cài trong image AWS và các file license/notice thu được |

PostgreSQL 16 dùng PostgreSQL License; Caddy 2 dùng Apache-2.0. Python, Node.js và các
gói hệ điều hành đi kèm Docker image giữ thông báo giấy phép của nhà phát hành.
Thư viện kiểm thử và build được khai báo tại `backend/pyproject.toml` và `frontend/package.json`.

Giấy phép [MIT của Piggy](LICENSE) áp dụng phần mã nguồn do nhóm cấp phép. Các thành
phần bên thứ ba giữ giấy phép và thông báo tương ứng. Psycopg/Psycopg Binary dùng
**LGPL-3.0-only**. Các thư viện này được cài từ nguồn phân phối qua pip; nhóm không
chỉnh sửa mã thư viện.

Các phiên bản Python trong danh mục phản ánh môi trường AWS tại ngày ghi nhận.
Khi dựng lại, Docker cài các dependency theo `backend/pyproject.toml`; frontend dùng
`frontend/package-lock.json`.
