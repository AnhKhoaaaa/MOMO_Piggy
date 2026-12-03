# Piggy — Trợ lý Tài chính AI Cá nhân (MoMo Tech Contest 2026)

[![CI](https://github.com/AnhKhoaaaa/MOMO_Piggy/actions/workflows/ci.yml/badge.svg)](https://github.com/AnhKhoaaaa/MOMO_Piggy/actions/workflows/ci.yml)
[![Python 3.12](https://img.shields.io/badge/Python-3.12+-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115+-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![Next.js 15](https://img.shields.io/badge/Next.js-15-000000?logo=next.js&logoColor=white)](https://nextjs.org/)
[![Amazon Bedrock](https://img.shields.io/badge/AWS-Bedrock%20%7C%20AgentCore-FF9900?logo=amazonaws&logoColor=white)](https://aws.amazon.com/bedrock/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

**Piggy** là Trợ lý Tài chính AI (Neuro-Symbolic Agent) đặt phía trên lớp Ví/Ngân hàng Sandbox (`Fintech-Sandbox-API`). Người dùng trẻ (22–30 tuổi) đặt mục tiêu ngắn/dài hạn bằng tiếng Việt tự nhiên; hệ thống tự động đọc lịch sử thu chi thời gian thực, chẩn đoán các khoản rò rỉ dòng tiền, lập lộ trình phân bổ vào các nguồn đầu tư lớn nhỏ phù hợp (Túi Thần Tài, Tiết kiệm Online, Quỹ Trái phiếu, Quỹ Cân bằng, Quỹ Cổ phiếu) và cho phép thực thi kỳ đầu tiên ngay trên sổ cái giả lập.

---

## Kiến trúc 2 Lớp & 5 Năng lực Cốt lõi

- **Kiến trúc 2 lớp:** Frontend (`Next.js`) $\rightarrow$ Lớp trên **Piggy AI Copilot** (`FastAPI` + Agent Orchestrator 5 Tools + Quantitative Solver + Numeric Grounding) $\rightarrow$ `SandboxAdapter` $\rightarrow$ Lớp dưới **Core Sandbox** (`Fintech-Sandbox-API` Double-Entry Ledger).
- **5 năng lực Agentic & Độ tin cậy:**
  1. Đọc hiểu & chẩn đoán thói quen chi tiêu từ giao dịch thô không dấu/viết tắt.
  2. Suy luận mục tiêu mơ hồ & đàm phán đánh đổi đa mục tiêu qua Multi-step Tool Calling.
  3. Chủ động tính lại kế hoạch khi phát sinh giao dịch mới trên Sandbox.
  4. Tư vấn đối chiếu ngữ cảnh cá nhân với Bản cáo bạch thật (RAG) & khóa chống bịa số (`Numeric Grounding Check`).
  5. Trí nhớ đồng hành 3 tầng (`financial_plans` theo version `v1..vN`, `chat_messages` Sliding Window, và `user_memory_facts` / Bedrock AgentCore Memory) kèm kiểm tra độ lệch tiến độ (`Drift Check`).

---

## Cấu trúc Thư mục

| Đường dẫn | Vai trò |
| :--- | :--- |
| [`docs/`](docs/00_README_GUIDE.md) | Tài liệu phạm vi sản phẩm (`01`), dữ liệu Product Handoff (`02`) và kế hoạch Dev (`03`). |
| [`data/`](data/policy_config.yaml) | Bảng tham số `policy_config.yaml`, tài liệu Markdown tóm tắt quỹ (`knowledge/`) và PDF gốc (`raw_factsheets/`). |
| [`backend/`](backend/pyproject.toml) | Backend FastAPI (5 Modules: Cashflow Profiler, Goal NLP, Quantitative Solver, Agent Orchestrator, Sandbox Execution) + `pytest`. |
| [`frontend/`](frontend/README.md) | Frontend Next.js 15 + TailwindCSS + shadcn/ui + Recharts. |
| [`infra/`](infra/README.md) | Hướng dẫn triển khai Docker + AWS EC2/App Runner + Amazon Bedrock AgentCore Runtime. |
| [`.github/workflows/ci.yml`](.github/workflows/ci.yml) | Pipeline CI/CD tự động chạy `pytest` và kiểm tra build Frontend trên mọi Pull Request. |

---

## Khởi chạy & Kiểm thử nhanh

### 1. Chạy Backend & Pytest (Local)
```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
alembic upgrade head
pytest -v --tb=short
uvicorn app.main:app --reload --port 8000
```

Chi tiết cấu hình SQLite/PostgreSQL và rollback: [`backend/README.md`](backend/README.md).

### 2. Chạy Frontend
Xem hướng dẫn khởi tạo chi tiết trong [`frontend/README.md`](frontend/README.md).

### 3. Chạy toàn bộ bằng Docker Compose
```bash
cp .env.example .env
docker compose up -d --build --wait
docker compose ps -a
docker compose logs migrate
```

Compose chờ PostgreSQL sẵn sàng, chạy `alembic upgrade head` bằng service `migrate`,
rồi mới mở API và frontend. Migration thất bại sẽ chặn API khởi động.
Dữ liệu nằm trong volume `pgdata`; không dùng `down -v` khi cần giữ dữ liệu.
Hướng dẫn kiểm tra database trắng và restart: [`infra/README.md`](infra/README.md).

---

## Quy trình làm việc Song song (2 Dev Backend/AI + Product đề xuất UI sau)

1. **Tách đôi Core Backend vs AI/AWS & Test bằng Simple UI trước:**
   - **Dev A (Core Backend, DB, Solver):** `feat/core-<ten-tinh-nang>` — giữ 6 bảng DB, `policy_config.yaml`, `cashflow_service.py`, `portfolio_solver.py`, `execution_service.py` và Simple Test UI (25–29/11).
   - **Dev B (AI, NLP, Memory, RAG, AWS):** `feat/ai-<ten-tinh-nang>` — `llm_gateway.py` (Bedrock + Gemini), `goal_nlp_service.py`, `agent_orchestrator.py` (5 Tools + 3-Tier Memory), `Numeric Grounding Check` và Deploy AWS/AgentCore.
   - **UI chính thức (`feat/ui-*`):** Chỉ hoàn thiện sau khi Product đề xuất Wireframe/UI/UX (chậm nhất 28/11) và các tính năng Must Have đã chạy ổn định trên Simple Test UI.
2. **Quy tắc Pull Request:**
   - Mọi đầu việc theo dõi qua **GitHub Issues** (`dev-a`, `dev-b`, `product`). Mọi PR vào `main` bắt buộc phải **xanh CI (`pytest -v`)** và có unit test đi kèm cho module mới.

---

## Khai báo Tài sản có sẵn & Công cụ sử dụng (Điều 12 & 28 Thể lệ)

- **Nền tảng tham chiếu nội bộ đội:** `Fintech-Sandbox-API` (khung FastAPI + Double-Entry Ledger VND), `voice-pay-mvp` (`vi_financial_itn.py` chuẩn hóa tiếng Việt tài chính, Gipformer STT).
- **Dịch vụ AI & Hạ tầng:** Amazon Bedrock (Claude 3.5 Sonnet/Haiku), Amazon Bedrock AgentCore Runtime & Memory, Kiro IDE, Google Gemini API (fallback).
- **Thư viện mã nguồn mở & Dữ liệu:** FastAPI, SQLAlchemy, Pydantic, PyYAML, Next.js, TailwindCSS, Recharts, `vnstock` (dữ liệu tham chiếu NAV quỹ mở Việt Nam), `pytest`.
