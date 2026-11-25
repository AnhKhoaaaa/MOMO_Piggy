# Hoa Tiêu — Trợ lý Tài chính AI Cá nhân (MoMo Tech Contest 2026)

Trợ lý tài chính AI giúp người trẻ Việt Nam (22–30 tuổi) đặt mục tiêu ngắn/dài hạn bằng tiếng Việt tự nhiên, tự động phân tích dòng tiền thu chi trên lớp Ví/Ngân hàng Sandbox, lập lộ trình phân bổ vào các nguồn đầu tư lớn nhỏ phù hợp và thực thi kỳ đầu tiên ngay trên sổ cái giả lập.

## Cấu trúc Thư mục

- [`docs/`](docs/00_README_GUIDE.md) — Tài liệu định hướng sản phẩm, dữ liệu Product Handoff và kế hoạch kỹ thuật chi tiết.
- [`data/`](data/policy_config.yaml) — Bảng tham số nghiệp vụ (`policy_config.yaml`), tóm tắt Bản cáo bạch cho RAG (`knowledge/`) và Factsheet gốc (`raw_factsheets/`).
- [`backend/`](backend/pyproject.toml) — FastAPI Backend (5 Module lõi: Cashflow Profiler, Multi-Goal NLP Extractor, Quantitative Solver, Agent Orchestrator, Sandbox Execution).
- [`frontend/`](frontend/README.md) — Next.js 15 + TailwindCSS + Recharts Wealth Dashboard & Chat UI.
- [`infra/`](infra/README.md) — Cấu hình triển khai AWS (EC2/App Runner + Amazon Bedrock AgentCore Runtime).

## Khởi chạy nhanh (Local Development)

### Backend
```bash
cd backend
python -m venv .venv
.venv\Scripts\activate
pip install -e ".[dev]"
uvicorn app.main:app --reload --port 8000
```

### Frontend
Xem hướng dẫn khởi tạo trong [`frontend/README.md`](frontend/README.md).

## Khai báo Tài sản có sẵn & Công cụ sử dụng (Theo Điều 12 & 28 Thể lệ)

> Cập nhật đầy đủ danh sách này trước khi nộp bài chính thức:
- **Nền tảng tham chiếu nội bộ đội:** `Fintech-Sandbox-API` (khung FastAPI + Double-Entry Ledger VND), `voice-pay-mvp` (`vi_financial_itn.py` chuẩn hóa tiếng Việt tài chính, Gipformer STT).
- **Dịch vụ AI & Hạ tầng:** Amazon Bedrock (Claude 3.5 Sonnet/Haiku), Amazon Bedrock AgentCore Runtime, Kiro IDE, Google Gemini API (fallback).
- **Thư viện mã nguồn mở & Dữ liệu:** FastAPI, SQLAlchemy, Pydantic, Next.js, TailwindCSS, Recharts, `vnstock` (dữ liệu tham chiếu NAV quỹ mở Việt Nam).
