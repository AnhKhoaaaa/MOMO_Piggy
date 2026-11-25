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
pytest -v
uvicorn app.main:app --reload --port 8000
```

### 2. Chạy Frontend
Xem hướng dẫn khởi tạo chi tiết trong [`frontend/README.md`](frontend/README.md).

### 3. Chạy toàn bộ bằng Docker Compose
```bash
cp .env.example .env
docker compose up --build
```

---

## Quy trình làm việc Song song (2 Dev + Product)

1. **Contract-First:** Chốt JSON Contract tại [`docs/03_DEV_IMPLEMENTATION_PLAN.md`](docs/03_DEV_IMPLEMENTATION_PLAN.md). Dev A giữ API chạy trả stub JSON ngay ngày đầu để Dev B ghép giao diện song song bằng switch `NEXT_PUBLIC_USE_MOCK=false|true`.
2. **Quy ước Git Branch & PR:**
   - Dev A (Backend / AI / AWS): tạo nhánh `feat/be-<ten-tinh-nang>`.
   - Dev B (Frontend / Charts / UX): tạo nhánh `feat/fe-<ten-tinh-nang>`.
   - Theo dõi tiến độ qua **GitHub Issues** (`dev-a`, `dev-b`, `product`). Mọi Pull Request vào `main` bắt buộc phải **xanh CI (`pytest -v`)** và có test đi kèm cho logic mới.

---

## Khai báo Tài sản có sẵn & Công cụ sử dụng (Điều 12 & 28 Thể lệ)

- **Nền tảng tham chiếu nội bộ đội:** `Fintech-Sandbox-API` (khung FastAPI + Double-Entry Ledger VND), `voice-pay-mvp` (`vi_financial_itn.py` chuẩn hóa tiếng Việt tài chính, Gipformer STT).
- **Dịch vụ AI & Hạ tầng:** Amazon Bedrock (Claude 3.5 Sonnet/Haiku), Amazon Bedrock AgentCore Runtime & Memory, Kiro IDE, Google Gemini API (fallback).
- **Thư viện mã nguồn mở & Dữ liệu:** FastAPI, SQLAlchemy, Pydantic, PyYAML, Next.js, TailwindCSS, Recharts, `vnstock` (dữ liệu tham chiếu NAV quỹ mở Việt Nam), `pytest`.
