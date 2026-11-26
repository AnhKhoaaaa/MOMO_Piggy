# Kế hoạch Triển khai Kỹ thuật Chi tiết — Piggy (Dev Implementation Plan)

**Thời gian thực thi:** 25/11/2026 → 03/12/2026 (8 ngày).
**Triết lý triển khai:** Tái sử dụng tối đa hạ tầng `Fintech-Sandbox-API` + `voice-pay-mvp` sẵn có, triển khai kiến trúc **Modular Monolith 2 lớp + Neuro-Symbolic Agent** (AI điều phối qua Tool Calling, Python tính toán định lượng chính xác 100%).

---

## 1. Tech Stack Chi tiết & Lý do Lựa chọn

| Tầng hệ thống | Công nghệ chốt sử dụng | Phiên bản / Gói chính | Lý do chọn & Tài sản tái sử dụng |
| :--- | :--- | :--- | :--- |
| **Backend API** | **Python + FastAPI + Pydantic v2** | `Python 3.12+`, `fastapi>=0.115`, `uvicorn`, `pydantic>=2.8` | Mở rộng trực tiếp trên `Fintech-Sandbox-API`, sẵn validation JSON strict và Swagger UI `/docs`. |
| **ORM & Migration** | **SQLAlchemy 2.0 + Alembic** | `sqlalchemy>=2.0.30`, `alembic>=1.13` | Kế thừa toàn bộ model `DemoSession`, `Account`, `Transaction`, `LedgerEntry`, `AuditEvent` sẵn có. |
| **Database** | **SQLite** (Dev local) / **PostgreSQL 16** (Deploy AWS) | `fintech_sandbox.db` / `psycopg[binary]` | Dev local chạy ngay không cần cài Docker; lên AWS chạy Postgres qua `docker-compose.yml` đã có sẵn. |
| **AI Agent & LLM (Primary)** | **Amazon Bedrock (`converse` API) + Bedrock AgentCore Runtime** | `boto3`, `Claude Haiku 5.5` | Tận dụng gói $20 AWS + $40/thành viên Kiro & hạ tầng AgentCore Runtime do MoMo cung cấp; mạnh về Tool Calling đa bước tiếng Việt. |
| **AI LLM (Fallback)** | **Google Gemini 3.5 Flash-Lite** | `google-genai` | Kế thừa từ `voice-pay-mvp/app/llm_service.py`; chuyển đổi chỉ qua 1 biến `.env` (`LLM_PROVIDER=bedrock\|gemini`) phòng khi Bedrock chạm quota. |
| **Tiền xử lý Tiếng Việt** | **Vietnamese Financial ITN** | Kế thừa `vi_financial_itn.py` | Chuẩn hóa tiếng lóng (*"củ"*, *"lít"*, *"chục"*, *"rưỡi"*, số đọc bằng chữ) trước khi đẩy vào LLM, giảm lỗi bóc tách. |
| **RAG / Knowledge (Should Have S2)** | **In-memory Hybrid Search** (Keyword + Metadata Filter) | Pure Python + Markdown (`data/knowledge/*.md`) | Chỉ có 6–8 sản phẩm nên không dựng Vector DB rời; truy xuất trực tiếp file Markdown tóm tắt 8 trường từ Factsheet đảm bảo 0% lỗi parse PDF. |
| **Quantitative Engine & Market Data** | **Pure Python + PyYAML + `vnstock`** | `pyyaml`, `math`, `vnstock` (tùy chọn sync NAV) | Tính toán PMT/FV lãi kép, Max Drawdown, Glide-path bằng công thức xác định; lấy NAV quỹ thật trên Fmarket nếu cần đồng bộ. |
| **Frontend Web App** | **Next.js 15 + React 19 + TypeScript** | `tailwindcss`, `shadcn/ui`, `recharts`, `lucide-react` | Dựng dashboard tài chính 2 cột (Chat Agent + Biểu đồ tương tác/Slider) mượt, hỗ trợ tốt biểu đồ tròn & biểu đồ vùng. |
| **DevOps & Hosting (Budget $20)** | **Docker + Docker Compose trên AWS EC2 / App Runner + AgentCore** | 1 `t3.small` hoặc `t3.medium` + Caddy (HTTPS tự động) | Chi phí ~\$8–\$12 cho 10 ngày chạy liên tục; 1 URL công khai HTTPS duy nhất cho Ban Giám khảo chấm bài. |

---

## 2. Kiến trúc 2 Lớp & Cấu trúc Thư mục Dự án

### Sơ đồ Kiến trúc 2 Lớp (Sandbox bên dưới — Piggy Copilot bên trên)
```
┌─────────────────────────────────────────────────────────────────────────┐
│                    FRONTEND (Next.js + Tailwind + Recharts)             │
│  [1. Hồ sơ Thu Chi] [2. Chat Agentic] [3. Lộ trình & Slider] [4. Ví]    │
└───────────────────────────────────┬─────────────────────────────────────┘
                                    │ REST JSON (/api/v1/planner/*)
┌───────────────────────────────────▼─────────────────────────────────────┐
│              LỚP TRÊN: PIGGY AI COPILOT (FastAPI Modules)            │
│  • Agent Orchestrator (Bedrock AgentCore / Gemini 5 Tools)              │
│  • Cashflow Profiler (Thu/Chi, Leak Flag, S4 Giao dịch không nội dung)  │
│  • Quantitative Portfolio Solver (PMT, Đa giỏ, 3 Phương án, Glide-path) │
│  • Numeric Grounding Validator (Kiểm chứng 100% số liệu AI trước trả)   │
└───────────────────────────────────┬─────────────────────────────────────┘
                                    │ Qua SandboxAdapter (Interface chuẩn)
┌───────────────────────────────────▼─────────────────────────────────────┐
│        LỚP DƯỚI: FINTECH-SANDBOX-API (Ví MoMo & Ngân hàng giả lập)      │
│  • DemoSession Isolation • Ví MoMo • Vietcombank • Giỏ đầu tư           │
│  • Double-Entry LedgerService.execute_transfer • AuditEvent             │
└─────────────────────────────────────────────────────────────────────────┘
```
> **Giá trị mở rộng:** Toàn bộ giao tiếp với ví và lịch sử giao dịch đều đi qua `SandboxAdapter`. Khi tích hợp vào hệ thống thật của MoMo hoặc Open Banking, chỉ cần thay lớp Adapter này mà không động vào tầng Solver hay Agent.

### Cấu trúc Thư mục (Mở rộng trên `Fintech-Sandbox-API/`)
```text
Momo/
├── Fintech-Sandbox-API/                 # Backend Monolith (Mở rộng trực tiếp)
│   ├── app/
│   │   ├── api/routes/
│   │   │   ├── ...                      # Các route sandbox có sẵn (accounts, transactions...)
│   │   │   └── planner.py               # [MỚI] 7 endpoints /api/v1/planner/*
│   │   ├── models/
│   │   │   ├── ...                      # Models có sẵn (DemoSession, Account, Transaction, AuditEvent)
│   │   │   └── planner.py               # [MỚI] CashflowMeta, FinancialPlan, UserCategoryRule, ConsentRecord
│   │   ├── schemas/
│   │   │   └── planner.py               # [MỚI] Pydantic Contracts cho Frontend & LLM Structured Output
│   │   ├── services/
│   │   │   ├── ledger_service.py        # [CÓ SẴN] Dùng execute_transfer() để trừ ví, rót giỏ đầu tư
│   │   │   ├── sandbox_adapter.py       # [MỚI] Lớp cầu nối 2 tầng đọc/ghi giao dịch Sandbox
│   │   │   ├── llm_gateway.py           # [MỚI] Dual-provider: Amazon Bedrock converse + Gemini fallback
│   │   │   ├── vi_financial_itn.py      # [TÁI SỬ DỤNG] Copy & mở rộng từ voice-pay-mvp
│   │   │   ├── cashflow_service.py      # [MỚI] Module 1: Phân tích thu chi, bắt rò rỉ, S4 không nội dung
│   │   │   ├── goal_nlp_service.py      # [MỚI] Module 2: Bóc tách đa mục tiêu + hỏi bù 1 biến số
│   │   │   ├── portfolio_solver.py      # [MỚI] Module 3: Bộ giải toán học, 3 phương án, Glide-path
│   │   │   ├── agent_orchestrator.py    # [MỚI] Module 4: Vòng lặp Agent 5 Tools (AgentCore compatible)
│   │   │   ├── execution_service.py     # [MỚI] Module 5: Nháp và thực thi sổ cái
│   │   │   ├── grounding_validator.py   # [MỚI] Numeric Grounding Check
│   │   │   └── policy_loader.py         # [MỚI] Đọc và kiểm tra policy_config.yaml
│   ├── data/
│   │   ├── policy_config.yaml           # [MỚI] Toàn bộ lãi suất, Max Drawdown, ma trận phân bổ, ngưỡng chi tiêu
│   │   ├── knowledge/                   # [MỚI] File Markdown 8 trường của từng quỹ (dùng cho RAG S2)
│   │   └── raw_factsheets/              # [MỚI] PDF gốc Product tải về để đối chiếu khi BGK hỏi nguồn
│   ├── scripts/
│   │   ├── seed_planner_personas.py     # [MỚI] Seed 3–6 tháng giao dịch thật cho 3 Persona
│   │   └── sync_nav_vnstock.py          # [TÙY CHỌN] Cập nhật NAV lịch sử quỹ thật từ vnstock
│   └── tests/
│       └── test_planner_solver.py       # [MỚI] Unit tests cho Cashflow, Solver, Guardrails
└── piggy-web/                        # [MỚI] Frontend Next.js 15 + Tailwind + Recharts
    ├── src/app/                         # Dashboard chính 2 cột (Chat + Wealth Dashboard)
    ├── src/components/                  # CashflowPanel, GoalChat, AllocationPie, ProjectionChart, SandboxSim
    └── src/lib/api.ts                   # Typed API client khớp 7 endpoints của Backend
```

---

## 3. Thiết kế Database & File Tham số `policy_config.yaml`

### A. Các bảng mới bổ sung qua Alembic Migration
Giữ nguyên các bảng sẵn có của `Fintech-Sandbox-API` (`demo_sessions`, `users`, `accounts`, `transactions`, `ledger_entries`, `audit_events`) và bổ sung **6 bảng mới**:

1. `consent_records`: `id`, `demo_session_id`, `purpose` (`PLANNING` | `MARKETING`), `granted` (bool), `updated_at`. (Kiểm soát quyền đọc lịch sử giao dịch theo `US1.01`).
2. `cashflow_transactions_meta`: `id`, `transaction_id` (FK -> `transactions.id`), `demo_session_id`, `category` (`INCOME_STABLE`, `INCOME_ONEOFF`, `EXPENSE_FIXED`, `EXPENSE_DINING`, `EXPENSE_SHOPPING`, `EXPENSE_OTHER`, `INTERNAL_TRANSFER`, `UNCATEGORIZED`), `is_fixed` (bool), `needs_review` (bool), `user_overridden` (bool), `confidence` (float).
3. `user_category_rules`: *(Phục vụ Should Have S4)* `id`, `demo_session_id`, `match_account_number`, `amount_min_vnd`, `amount_max_vnd`, `day_of_month_approx`, `assigned_category`, `created_at` — ghi nhớ quy tắc người dùng đã bấm xác nhận 1 chạm.
4. `financial_plans`: *(Memory Tầng 1 — Must Have)* `id`, `demo_session_id`, `version` (int, bắt đầu từ `1`), `is_active` (bool), `parent_plan_id` (nullable), `change_reason` (text, ghi nhận lý do sửa sang `vN`), `policy_version`, `risk_level_input`, `effective_risk_level`, `safe_surplus_vnd`, `goals_json`, `allocation_json`, `projection_json`, `status` (`DRAFT` | `EXECUTED`), `created_at`.
5. `chat_messages`: *(Memory Tầng 2 — Must Have)* `id`, `demo_session_id`, `role` (`USER` | `ASSISTANT`), `content` (text), `conversation_summary` (text nullable), `created_at` — giữ Sliding Window 8–10 lượt chat gần nhất.
6. `user_memory_facts`: *(Memory Tầng 3 — Should Have S5, dùng khi chạy local hoặc kết hợp **Amazon Bedrock AgentCore Memory**)* `id`, `demo_session_id`, `fact_type` (`PSYCHOLOGY` | `PRIORITY` | `LIFE_EVENT`), `content` (text), `status` (`ACTIVE` | `SUPERSEDED`), `created_at`.

### B. Cấu trúc chuẩn của `data/policy_config.yaml`
```yaml
version: "2026.11.v1"
cashflow:
  window_months: 3
  volatility_threshold: 0.25         # Thu nhập lệch > 25% -> lấy chặn dưới Min
  emergency_fund_months: 3
  fixed_expense_warn_ratio: 0.60
  var_expense_warn_ratio: 0.35
  single_leak_warn_ratio: 0.15

products:
  TUI_THAN_TAI:
    name: "Túi Thần Tài (MoMo)"
    group: "LIQUIDITY"
    annual_return: 0.040
    max_drawdown_12m: 0.00
    min_order_vnd: 10000
    liquidity_days: 0
  TIET_KIEM_NGAN:
    name: "Tiết kiệm Online 1–3 tháng"
    group: "SAVINGS_SHORT"
    annual_return: 0.038
    max_drawdown_12m: 0.00
    min_order_vnd: 500000
    liquidity_days: 1
  TIET_KIEM_6M:
    name: "Tiết kiệm Online 6–12 tháng"
    group: "SAVINGS_MED"
    annual_return: 0.055
    max_drawdown_12m: 0.00
    min_order_vnd: 500000
    liquidity_days: 1
  QUY_TRAI_PHIEU:
    name: "Quỹ Trái phiếu mở (TCBF / DCIP)"
    group: "BOND_FUND"
    annual_return: 0.075
    max_drawdown_12m: -0.02
    min_order_vnd: 100000
    liquidity_days: 3
  QUY_CAN_BANG:
    name: "Quỹ Cân bằng (VIBF)"
    group: "BALANCED_FUND"
    annual_return: 0.100
    max_drawdown_12m: -0.12
    min_order_vnd: 100000
    liquidity_days: 3
  QUY_CO_PHIEU:
    name: "Quỹ Cổ phiếu mở (VESAF / DCDS)"
    group: "EQUITY_FUND"
    annual_return: 0.140
    max_drawdown_12m: -0.28
    min_order_vnd: 100000
    liquidity_days: 3

glide_path:
  rebalance_when_months_left_lte: 12
  target_safe_split:
    TUI_THAN_TAI: 0.50
    TIET_KIEM_6M: 0.50
```

---

## 4. Thiết kế Chi tiết 5 Module Kỹ thuật Lõi (Code-ready)

Tất cả tính toán tài chính bắt buộc dùng **kiểu số nguyên `int` (VND)** ở tầng lưu trữ/giao dịch và làm tròn tiền góp hàng tháng theo bội số **100.000đ** (hoặc **50.000đ** với mục tiêu nhỏ).

### Module 1: Cashflow Profiler (`app/services/cashflow_service.py`)
* **Đầu vào:** Hỗ trợ cùng 1 pipeline DB cho cả Persona cũ lẫn Persona mới qua 3 nguồn: (1) 3 Persona seed sẵn, (2) `manual_cashflow` 3 số nhập tay, (3) `override_transactions` (JSON hoặc parse từ mẫu CSV 4 cột cố định `date,direction,amount_vnd,memo`) trong cửa sổ $N = 3$–$6$ tháng + giao dịch vừa phát sinh mới.
* **Thuật toán tính toán:**
  1. **Pipeline phân loại lai 3 bước:**
     - *Bước 1 (< 50ms):* Lọc chuyển nội bộ cơ bản + bắt từ khóa & chu kỳ lặp cố định.
     - *Bước 2 (1 lần LLM Batch duy nhất):* Gom toàn bộ giao dịch có mô tả mơ hồ/không dấu (`"CK NGUYEN VAN A"`, `"TT don SP29384"`) gửi 1 batch sang Claude Haiku / Gemini Flash-Lite để gắn nhãn ngữ nghĩa kèm `confidence`.
     - *Bước 3 (An toàn dòng tiền):* Giao dịch không nội dung hoặc `confidence < 0.7` xếp vào `UNCATEGORIZED` (tạm tính trừ vào chi tiêu để an toàn ngân sách).
  2. **Kiểm soát biến động thu nhập:**
     $$\text{Volatility} = \frac{\max(I_m) - \min(I_m)}{\text{mean}(I_m)}$$
     Nếu $\text{Volatility} > 0.25$ (Freelancer Persona C): đặt $I_{\text{stable}} = \min(I_m)$. Ngược lại: $I_{\text{stable}} = \text{mean}(I_m)$. Nếu thu nhập trung bình bằng 0, đặt thu nhập ổn định bằng 0 và `volatility_flag=false`. Các tỷ lệ chi/thu khi thu nhập ổn định bằng 0 có giá trị `null`.
  3. **Tính tiền nhàn rỗi an toàn:** $\text{Surplus}_m = I_{\text{stable}} - E_{\text{fixed}} - E_{\text{var}, m}$ và:
     $$\text{SafeSurplus} = \max\left(0,\ \lfloor \min_{m}(\text{Surplus}_m) / 100{,}000 \rfloor \times 100{,}000\right)$$
  4. **Phát hiện rò rỉ chi tiêu (Cashflow Leak Detection):** Nếu $\text{mean}(E_{c, m}) > 0.15 \times I_{\text{stable}}$ hoặc tổng chi biến đổi $> 0.35 \times I_{\text{stable}}$, đánh dấu `is_overspending = True` và tính `suggested_cut_vnd`.
  5. **Xử lý giao dịch không nội dung / không rõ người nhận (Should Have S4):**
     - *Self-Transfer Deduplication:* Khớp cặp giao dịch trừ ở TK ngân hàng và cộng đúng số tiền ở Ví MoMo trong $\pm 30$ phút $\rightarrow$ `INTERNAL_TRANSFER` (loại khỏi chi tiêu).
     - *Recurring Cycle Detection:* Khoản không nội dung lặp lại cùng ngày ($\pm 3$ ngày) và cùng số tiền ($\pm 5\%$) qua $\ge 2$ tháng $\rightarrow$ gợi ý `EXPENSE_FIXED`.
     - *Safe Uncategorized & 1-Tap Confirm:* Khoản $> 500{,}000$đ chưa rõ vẫn tính trừ vào chi tiêu để an toàn ngân sách, gắn `needs_review=True`, lấy tối đa 2–3 khoản lớn nhất hiện thẻ hỏi 1 chạm; khi user chọn xong thì lưu vào `user_category_rules`.

### Module 2: Multi-Goal NLP Extractor (`app/services/goal_nlp_service.py`)
1. Tiền xử lý câu nhập tự nhiên bằng `normalize_vi_financial_text(raw_text)` (từ `vi_financial_itn.py`).
2. Gọi LLM Gateway với `Structured Output` trả về:
   ```python
   class ExtractedGoal(BaseModel):
       title: str
       target_amount_vnd: int | None
       horizon_months: int | None
       priority: Literal["HIGH", "MEDIUM", "LOW"]
       goal_type: Literal["EMERGENCY", "PURCHASE", "TRAVEL", "HOUSE", "RETIREMENT", "GENERAL"]
       is_estimated_by_ai: bool = False  # True nếu AI ước lượng mức tham khảo
       existing_savings_vnd: int = 0  # Chỉ điền khi vốn thuộc mục tiêu này

   class GoalExtractionResult(BaseModel):
       intent: Literal["CREATE_PLAN", "ADJUST_PLAN", "ASK_PRODUCT_QA", "OUT_OF_SCOPE_STOCK_PICK", "OUT_OF_SCOPE_RETURN_GUARANTEE"]
       goals: list[ExtractedGoal]
       risk_hint: int | None
       existing_savings_vnd: int = 0
       shock_expense_vnd: int = 0        # VD: "tháng này lỡ tiêu lố 3 củ"
       missing_clarification: str | None
       quick_options: list[str] = []     # VD: ["6 tháng", "12 tháng", "24 tháng"]
   ```
3. **Kiểm tra tại Backend & Nguyên tắc không tự đoán số:**
   - Trả về `OUT_OF_SCOPE_REJECTED` khi `intent` là `OUT_OF_SCOPE_STOCK_PICK` hoặc `OUT_OF_SCOPE_RETURN_GUARANTEE` (chặn cả các ca Prompt Injection bằng lớp phân loại intent + keyword guard trước khi chạm Solver).
   - Nếu mục tiêu phổ thông thiếu số tiền (VD: *"đi Nhật 1 tuần"*), AI chỉ đề xuất mức tham khảo (`"Thường khoảng 35–40 triệu, bạn muốn chốt mức nào?"`) qua `NEEDS_CLARIFICATION` + `quick_options` và lưu `PendingClarification`, **chờ người dùng xác nhận ở lượt sau mới gọi Solver** (tuyệt đối không tự coi số AI đoán là kế hoạch thật). Thiếu kỳ hạn cũng hỏi bù đúng 1 câu tương tự.

#### Smoke test Goal NLP

`GoalNLPService.analyze()` chuẩn hóa văn bản, gọi Bedrock hoặc Gemini theo
`GoalExtractionResult` và trả dữ liệu mục tiêu, câu hỏi bổ sung hoặc câu từ chối.
Issue #7 sẽ nối service này vào `/plan/generate` cùng Solver và Memory.
Gateway nhận cấu hình từ biến môi trường, `.env` ở gốc repo hoặc `backend/.env`.
Giữ thông tin đăng nhập trong AWS CLI profile, IAM role hoặc môi trường local.

- Bedrock local dùng `AWS_PROFILE`, `AWS_REGION` và `BEDROCK_MODEL_ID`. Với IAM user, chạy
  `aws login --remote --profile piggy-team --region us-east-1`. Nhập mã xác nhận trong terminal.
  Boto3 cần CRT để dùng phiên đăng nhập này. IAM cần quyền đăng nhập CLI và
  `bedrock:InvokeModel` cho model và inference profile đã chọn.
- Gemini dùng `GEMINI_API_KEY` và `GEMINI_MODEL_NAME`. Đặt `LLM_PROVIDER=gemini`
  để chạy riêng Gemini.

Chạy từ `backend/` sau khi cài dependency. Smoke script chỉ gọi provider được
chọn để thấy trực tiếp lỗi cấu hình hoặc quyền.

```bash
LLM_PROVIDER=bedrock python scripts/smoke_goal_nlp.py
LLM_PROVIDER=gemini python scripts/smoke_goal_nlp.py
pytest -v --tb=short
```

Bedrock dùng `Converse` với `outputConfig.textFormat`, Gemini dùng Interactions API với JSON Schema.
Model thử nghiệm tại `us-east-1` là `us.anthropic.claude-haiku-5-5`. Nếu lượt Bedrock
đầu tiên phải biên dịch schema, thử một lượt warm-up rồi chạy lại với timeout mặc định.

```bash
LLM_PROVIDER=bedrock LLM_BEDROCK_TIMEOUT_SECONDS=100 LLM_REQUEST_TIMEOUT_SECONDS=105 \
  uv run --no-project --python 3.12 --with-editable '.[dev]' --with 'boto3[crt]' python scripts/smoke_goal_nlp.py
```

#### Audit #6 và điểm cần tinh chỉnh (26/11/2026)

| Lỗi đã tái hiện | Cách xử lý hiện tại |
| :--- | :--- |
| Gemini Interactions trả 503 nhưng exception thoát khỏi gateway. | Bắt exception riêng của Interactions SDK và chuyển thành `LLMGatewayError`. HTTP mock qua SDK kiểm tra các mã 400, 401, 429 và 503. |
| Câu hỏi học thạc sĩ trong 2 năm chỉ hỏi số tiền, thiếu mức tham khảo theo Golden Set #9. | Prompt yêu cầu đề xuất ngân sách giả định cho mục tiêu phổ thông, gắn `is_estimated_by_ai=True` và hỏi xác nhận. Python giữ kỳ hạn, trả lựa chọn số tiền và lựa chọn nhập khác. |
| Câu so sánh cổ phiếu với quỹ mở bị chặn như yêu cầu chọn mã riêng lẻ. | Thu hẹp keyword guard vào mã cụ thể hoặc yêu cầu chọn mã. Câu hỏi nhóm sản phẩm tiếp tục qua bộ phân loại intent. |
| What-if cắt chi tiêu bị nhận thành `CREATE_PLAN` và hỏi lại dữ liệu mục tiêu. | Bổ sung ví dụ vào prompt và xử lý mẫu câu điều chỉnh chi tiêu rõ ràng thành `ADJUST_PLAN`. Agent #7 sẽ đọc kế hoạch active để giải quyết dữ liệu mục tiêu còn thiếu. |

Sau sửa, 80 test offline pass trên Python 3.12. Gemini thật với
`gemini-3.5-flash-lite` đã trả đúng ca 45 triệu/12 tháng, xác nhận ngân sách
học thạc sĩ/24 tháng, phân loại What-if thành `ADJUST_PLAN` và so sánh nhóm
sản phẩm thành `ASK_PRODUCT_QA`. Một lượt Gemini trả 503 đã được chuyển thành
lỗi gateway. Kết quả này là smoke test, chưa phải đánh giá toàn bộ Golden Set
hoặc độ chính xác trên nhiều lần chạy.

Các giới hạn cần ghi khi review và nghiệm thu

- Bedrock chưa gọi thật do chưa có AWS profile đăng nhập. Quyền model, tương
  thích schema, độ trễ và chất lượng Claude cần được xác nhận trên tài khoản đội.
- Model cấu hình hiện tại khác model cũ trong issue #6. Trong smoke test,
  `gemini-2.5-flash` trả 404 cho project đang dùng. Người dùng đã cho phép
  chọn model thay thế phù hợp. Haiku 5.5 là cấu hình dự kiến cho Bedrock,
  Gemini 3.5 Flash-Lite đã được gọi thật. Khi bàn giao cần đồng bộ issue với cấu hình.
- ITN tham khảo quy tắc từ `Fintech-Sandbox-API/voice_copilot` tại commit
  `0c281da`. Chưa xác minh được nguồn `voice-pay-mvp` ghi trong issue.
- Ngân sách do AI đề xuất là giả định để người dùng xác nhận. Số tiền có thể
  khác giữa các lượt chạy. Chỉ dùng dữ liệu Product đã kiểm chứng nếu muốn đưa
  học phí hoặc chi phí thị trường vào lời giải thích có nguồn.
- Tiếp tục tinh chỉnh prompt bằng các câu ngoài Golden Set, kiểm tra phân loại
  intent, gán tiền cho đúng mục tiêu, số tiền góp định kỳ và thông tin qua nhiều
  lượt chat. Keyword guard chỉ bao quát các mẫu rõ ràng, vẫn cần kiểm thử bộ
  phân loại model cho cách diễn đạt khác và prompt injection.
- So sánh các model tài khoản đội gọi được trên cùng bộ câu và cùng rubric.
  Đo tỷ lệ đúng intent, tiền và kỳ hạn, chất lượng câu hỏi bổ sung, tỷ lệ từ chối
  sai, schema lỗi, độ trễ và chi phí. Chọn model theo kết quả đo trước khi
  nghiệm thu. Model trả JSON hợp lệ vẫn có thể hiểu sai ý hoặc gán sai số.
- Mốc fallback sau 4 giây trong ngân sách tổng 5 giây chỉ còn khoảng 1 giây
  cho Gemini. Cần đo trên hạ tầng thật khi ghép #7, tránh coi test timeout mock
  là bằng chứng mọi lượt chat đều hoàn thành dưới 5 giây.

### Module 3: Quantitative Portfolio Solver & Glide-Path (`app/services/portfolio_solver.py`)
1. **Kiểm tra Quỹ khẩn cấp & Khóa trần rủi ro:**
   - $\text{EF}_{\text{target}} = 3 \times E_{\text{fixed}}$.
   - Nếu quỹ chưa đủ, áp dụng `emergency_fund.insufficient_risk_cap` ngay cả khi người dùng bỏ qua lập quỹ (`skip_ef=True`). Khi người dùng chọn lập quỹ (`skip_ef=False`), thêm mục tiêu ưu tiên Quỹ khẩn cấp vào `TUI_THAN_TAI` và lấy tỷ lệ dành cho quỹ khi có nhiều mục tiêu từ `emergency_fund.multi_goal_reserve_ratio`.
   - Khi người dùng chưa chỉ định mục đích cho vốn sẵn, bù phần thiếu Quỹ khẩn cấp trước rồi phân bổ phần dư cho mục tiêu có kỳ hạn ngắn nhất trước. Hạch toán mỗi khoản một lần và nêu cách phân bổ trong lời giải thích.
2. **Tính lãi suất kỳ vọng & Tiền góp hàng tháng (PMT):**
   - Từ `(horizon_months, effective_risk)` trong `policy_config.yaml`, lấy vector tỷ trọng $(w_1, \dots, w_6)$.
   - Nếu số tiền chia cho một sản phẩm nhỏ hơn `min_order_vnd` (VD: < 500k cho Tiết kiệm hoặc < 100k cho CCQ) $\rightarrow$ gộp phần nhỏ đó vào sản phẩm an toàn liền kề đạt ngưỡng để đảm bảo lệnh thực thi được trên thực tế!
   - Lãi suất tháng danh mục: $r_k = \frac{\sum w_j \cdot R_j}{12}$.
   - Số tiền góp mỗi tháng (có xét vốn sẵn $P_0 \ge 0$):
     $$\text{PMT}_k = \frac{\max(0,\ \text{Target}_k - P_0(1+r_k)^{T_k}) \cdot r_k}{(1 + r_k)^{T_k} - 1}$$
     Làm tròn lên bội số `100,000` VND.
3. **Kiểm tra Khả thi & Giải bài toán ngược (3 phương án đánh đổi):**
   - Nếu `SafeSurplus == 0`, trả `NO_SURPLUS` và không phân bổ rủi ro.
   - Nếu $\sum_k \text{PMT}_k \le \text{SafeSurplus}$ $\rightarrow$ `FEASIBLE`.
   - Nếu $\sum_k \text{PMT}_k > \text{SafeSurplus}$ $\rightarrow$ `OVER_BUDGET`, Solver tự tính 3 phương án có số thật:
     - **Option A (`EXTEND_HORIZON`):** Tìm $T'_k$ tối thiểu để $\text{PMT}(T'_k) \le \text{AvailableBudget}_k$.
     - **Option B (`REDUCE_TARGET`):** Tính $\text{Target}'_k$ tối đa đạt được với đúng ngân sách hiện có.
     - **Option C (`CUT_LEAKS`):** Chỉ rõ số tiền cắt theo từng category. Chỉ thêm phương án khi tổng mức cắt cho phép đủ bù chênh lệch từ ngân sách đang dùng.
4. **Chuỗi phóng chiếu & Stress Test / Glide-Path:**
   - Sinh `projection_series` theo từng tháng $t = 0 \dots T_{\max}$ gồm `principal_vnd`, `expected_vnd`, `pessimistic_vnd` (dựa trên `weighted_drawdown = sum(w_j * max_drawdown_12m_j)`).
   - `simulate_event(plan, "NEAR_MATURITY_6M")`: Tính chính xác số tiền cần chuyển từ `QUY_CO_PHIEU` / `QUY_CAN_BANG` sang `TUI_THAN_TAI` / `TIET_KIEM_6M` khi còn $\le 12$ tháng.
   - `simulate_event(plan, "MARKET_DROP_20")`: Giả lập sụt -20% ở phần cổ phiếu, chứng minh bằng số liệu rằng Quỹ khẩn cấp và Trái phiếu giữ nguyên đệm an toàn, không bán tháo.

### Module 4: Agentic Orchestration Loop & 3-Tier Memory (`app/services/agent_orchestrator.py`)

#### Triển khai #7 trên nhánh AI

`AgentOrchestrator` nhận các service qua `planner_contracts.py` để chạy bằng
mock trong lúc Core được review. `generate(session_id, request)` gọi Goal NLP,
đưa trạng thái kế hoạch, lịch sử chat và câu hỏi đang chờ vào context, rồi dùng
`AgentDecision` cho model chọn một tool mỗi vòng. Python kiểm tra thứ tự và
tham số trước khi gọi service. Tối đa bốn tool mỗi lượt, timeout mặc định 5 giây
cho toàn bộ lượt. Kết quả `AgentTurnResult` gồm response theo contract,
`tools_used` và draft nếu đã được cho phép tạo.

- Lượt đầu đủ dữ liệu tạo kế hoạch. Sửa kế hoạch đang có mặc định trả
  `PREVIEW`. Caller chỉ truyền `apply_changes=True` sau xác nhận của UI để
  lưu bản mới bằng `expected_active_plan_id`. LLM không cấp quyền này.
- `allow_draft=True` là quyền tạo draft từ caller. Agent chỉ cho phép draft khi
  kế hoạch đã lưu, khả thi và mức góp dương, đồng thời kiểm tra session và version
  của draft. Tool thực thi trừ tiền nằm ngoài danh sách tool của Agent.
- Khi xếp lại ưu tiên, Agent yêu cầu đủ mỗi goal ID đúng một lần. Với từ hai
  mục tiêu, thứ tự được ánh xạ thành mức Solver sử dụng: đầu `HIGH`, cuối
  `LOW`, các mục giữa `MEDIUM`. Một mục tiêu giữ mức hiện có. Cắt chi tiêu chỉ
  được mô phỏng trong giới hạn rò rỉ đã phát hiện và luôn trả preview. Khi chi
  tiêu thực tế thay đổi, phân tích lại cashflow trước khi áp dụng.
- `clarification_id` phải khớp câu hỏi đang chờ của session. Giữ request gốc,
  dữ liệu đã trích xuất, mức rủi ro và ngân sách qua lượt trả lời. Mức tiền AI
  đề xuất chỉ hết trạng thái ước lượng khi người dùng xác nhận.
- Context trạng thái kế hoạch giới hạn dưới 500 byte UTF-8, dùng làm bản tóm
  tắt nhỏ. Dữ liệu gốc trong `v1_original_summary` được cung cấp đầy đủ ở
  `original_plan` cho cả NLP và bộ chọn tool. Toàn bộ mục tiêu typed được đọc
  riêng từ Memory để giữ số tiền và ID. Chat nạp tối đa 10 tin nhắn, phần rời
  cửa sổ được tổng hợp thành sự kiện tối đa 150 từ. Sự kiện từ response có cấu
  trúc giữ trạng thái, plan ID, mức góp và rủi ro; không cắt giữa JSON hoặc nối
  số liệu từ các quyết định khác nhau.
- Với kế hoạch đang active, NLP dùng schema nội bộ `ContextualGoalExtraction`
  có `goal_id` và `changed_fields`. Backend giữ toàn bộ danh sách mục tiêu,
  chỉ áp dụng trường đã chỉ định của mục tiêu được tham chiếu. Đổi tên vẫn giữ
  ID, trường tiền sẵn và ưu tiên được giữ khi người dùng chưa yêu cầu sửa.
  Nếu thiếu ID, chỉ dùng tên khi có đúng một mục tiêu khớp. ID lạ, tên đổi hoặc
  tên trùng cần hỏi lại trước khi gọi Solver. Thêm/xóa mục tiêu trong kế hoạch
  active cần contract riêng, hiện không áp dụng ngầm qua danh sách NLP trả về.
- `search_product_prospectus` hiện trả `PRODUCT_QA_UNAVAILABLE`; nội dung RAG
  thực hiện ở #9. Phần trả lời số liệu hiện dùng template từ Solver, bộ Grounding
  đầy đủ và đánh giá Golden Set thuộc #8.

Caller chịu trách nhiệm transaction DB cho cả lượt. Chỉ commit khi Agent hoàn
tất; rollback khi timeout, lỗi service hoặc xung đột phiên bản. Các dịch vụ Core
ở PR #18 hỗ trợ giao diện này. Khi chưa merge Core, test SQLite tương ứng được
skip trên nhánh AI và có thể chạy bằng checkout tạm ghép với nhánh Core.
`/plan/generate` hiện còn chờ wiring Core–Agent, chưa thể nghiệm thu qua HTTP.

Smoke test Agent bằng Gemini thật đã gặp timeout ở ngân sách mặc định 5 giây,
và một lần kiểm tra chẩn đoán gặp 503. Vì vậy chưa xác nhận được độ trễ hoặc
toàn bộ vòng tool chọn bởi model thật. Cần giảm số lượt inference hoặc tối ưu
model/prompt khi ghép #8; timeout có kiểm soát vẫn cần được ánh xạ thành thông
báo thử lại ở API. Bedrock vẫn cần smoke test sau khi đăng nhập AWS.

**Kết quả kiểm tra trước khi push #7**

- Nhánh AI đạt 111 test, skip một module do thiếu Core MemoryStore. Khi ghép
  Core `826f4b4`, toàn bộ 247 test backend đạt. Ca hồi quy dùng quyết định
  model giả lập và Solver thật. Với hai mục tiêu cùng số tiền và kỳ hạn, ngân
  sách 1.000.000 VND/tháng, ban đầu mỗi mục tiêu nhận 500.000 VND. Sau khi
  ưu tiên đi Nhật, Solver cấp 750.000 VND cho đi Nhật và 250.000 VND cho mua xe.
- **Pipeline** cần đo thời gian NLP và từng lần chọn tool để xác định bước
  gây timeout, sau đó chạy trọn lượt với deadline 5 giây. Test lại qua HTTP
  sau khi nối route và gọi tool tra cứu với tài liệu thật khi #9 sẵn sàng.
- **Memory** đã kiểm tra giới hạn 499 byte của gói tóm tắt. Nếu ngân sách
  500 token tính cả mục tiêu và kế hoạch gốc gửi riêng, cần đo tổng trên
  payload thực tế với tokenizer của model và kế hoạch nhiều mục tiêu.
- **Model** cần chạy bộ câu có đáp án trên Gemini và Bedrock, chấm intent,
  mục tiêu, trường sửa và chuỗi tool. Ghi riêng tỷ lệ hoàn thành trong 5 giây.

Kiểm chứng sau sửa lỗi đa mục tiêu

- Test offline kiểm tra sửa một mục tiêu vẫn giữ mục tiêu còn lại, đổi tên giữ ID,
  ID lạ và tên trùng bị hỏi lại, dữ liệu gốc tới được model, và summary giữ các
  quyết định có cấu trúc.
- Khi ghép với Core ở commit `826f4b4`, test SQLite thực sự lưu `v1`, chỉnh một
  trong hai mục tiêu thành `v2`, đóng rồi mở DB để kiểm tra ID, mục tiêu còn lại
  và dữ liệu gốc. Test thứ hai giả lập model lỗi sau khi draft đã được tạo và
  rollback cả lượt, xác nhận không lưu kế hoạch/draft dở dang và ví giữ đúng số dư.
- Gemini thật đã trả đúng ID `travel`, tên mới và kỳ hạn 36 tháng, cùng
  `changed_fields=["title", "horizon_months"]` trong một smoke test NLP.
  Lượt thử cả Agent và Core vẫn gặp timeout ở một request model, kể cả khi nới
  ngân sách tổng lên 20 giây để chẩn đoán. Chưa có tỷ lệ chính xác của vòng
  điều phối bằng model thật.
- Test bằng output model giả lập xác nhận hành vi Python/Solver/DB khi nhận
  từng quyết định, bao gồm lỗi provider. Đánh giá model cần chạy cùng một bộ câu
  có đáp án về intent, goal ID, trường thay đổi, thứ tự tool và tham số. Khi API
  lỗi, ghi là lỗi khả dụng, không tính lượt đó thành dự đoán đúng hoặc sai.
  Báo riêng tỷ lệ khả dụng và tỷ lệ đúng trên các lượt thực sự có response.

Agent dùng bốn tool trong Must Have. Tool truy vấn bản cáo bạch thuộc S2. Gateway gọi Bedrock hoặc Gemini.
1. `analyze_cashflow_and_leaks(session_id, shock_amount_vnd=0)`
2. `estimate_and_solve_portfolio(session_id, goals, risk_level, skip_ef=False)`
3. `negotiate_goal_tradeoffs(session_id, goals, priority_order, cut_leaks_vnd)`
4. `prepare_execution_draft(session_id, plan_id)` *(tạo bản nháp, tuyệt đối không tự trừ tiền khi chưa có nút xác nhận của user)*
5. `search_product_prospectus(product_ids, query)` *(RAG trên `data/knowledge/*.md`)*

* **Kiến trúc Memory 3 tầng (Chống quên kế hoạch & chống vỡ context):**
  * **Tầng 1 — Structured State Memory (Must Have):** Đọc `financial_plans` (`v1` gốc và bản `is_active=True` hiện hành) + `audit_events` lý do chỉnh sửa, bơm đúng 1 cục JSON trạng thái (< 500 tokens) vào system context trước mỗi lượt chat.
  * **Tầng 2 — Short-term Chat Memory (Must Have):** Chỉ nạp **8–10 tin nhắn gần nhất** từ `chat_messages` (hoặc AgentCore Session Memory); các lượt cũ hơn gom thành `conversation_summary` (~150 từ).
  * **Tầng 3 — Long-term Preference & Episodic Memory (Should Have S5):** Chỉ lưu các sự thật đã chưng cất (tâm lý sợ lỗ, ưu tiên mua nhà trước du lịch, sự kiện tăng lương) vào `user_memory_facts` hoặc bật trực tiếp **Amazon Bedrock AgentCore Memory**. Khi có thông tin mới mâu thuẫn, đánh dấu fact cũ là `SUPERSEDED`.
* **Cơ chế Chống treo, Phục hồi lỗi & Trace minh bạch (`Resilience & Traceability` — Must Have):**
  * **Retry & Fallback 4s:** Nếu LLM trả JSON sai schema, tự động retry 1 lần; nếu Bedrock lỗi hoặc phản hồi quá **4 giây**, tự động chuyển sang Gemini 3.5 Flash-Lite.
  * **Giới hạn vòng lặp:** Tối đa **4 bước Tool Calling** cho mỗi lượt chat để đảm bảo tổng độ trễ luôn $< 5$ giây.
  * **Trace gọn cho UI:** Trả kèm metadata có sẵn (`tools_used`, `policy_version`, `safe_surplus_formula`, `transaction_ids`) để UI hiển thị dưới 1 nút thu gọn nhỏ *"Xem cách Piggy tính"* (không xây trang Admin riêng).
* **Cơ chế Kiểm tra Độ lệch Tiến độ (`Progress Drift Check` — Should Have S5):**
  1. Tính `progress_gap_vnd = actual_sandbox_balance - expected_plan_balance(t)` (số dư thật các giỏ Sandbox trừ số dư dự kiến tại tháng $t$ của kế hoạch gốc).
  2. Agent kết hợp `progress_gap_vnd` + ưu tiên trong Preference Memory $\rightarrow$ gọi `negotiate_goal_tradeoffs` tính phương án bù hợp lý (ví dụ tăng góp hoặc cắt nhóm rò rỉ), trình user duyệt rồi mới lưu thành `version + 1` (vẫn giữ bản gốc `v1` để đối chiếu).

### Module 5: Sandbox Execution & Numeric Grounding
* **Execution (`execution_service.py`, Dev A):** Mở transaction DB, đảm bảo các tài khoản giỏ đầu tư tồn tại trong `DemoSession`, tạo draft gắn với session và phiên bản kế hoạch (`create_draft`). Khi user gửi đúng `draft_id` và xác nhận `confirm: true`, khóa thực thi lặp, gọi `LedgerService.execute_transfer` chuyển tiền từ `Ví MoMo Sandbox` sang từng giỏ, cập nhật `financial_plans.status = "EXECUTED"` và ghi `AuditEvent`. Nếu một lệnh lỗi, rollback cả đợt; retry cùng `draft_id` trả lại biên nhận đã ghi sổ.
* **Numeric Grounding Check (`grounding_validator.py`, Dev B):** Dùng AI chọn ý và dùng template backend điền số tiền, tỷ lệ, thời hạn từ đúng trường của `SimulationResult` hoặc tham số policy đã dùng (kèm regex kiểm tra bảo vệ trước khi trả). Khoản ước lượng từ NLP có nhãn riêng trong lời giải thích.

---

## 5. Planner Contract v1

[Schema Pydantic](../backend/app/schemas/planner.py) định nghĩa payload.
[Service protocols](../backend/app/services/planner_contracts.py) định nghĩa chữ ký Dev A triển khai và Dev B gọi.
[Fixture JSON dùng chung](../backend/tests/fixtures/planner_contract_v1.json) có ví dụ cho kế hoạch, cashflow, hỏi bổ sung, vốn sẵn theo mục tiêu, ngân sách bằng 0, retry thực thi và đọc trạng thái sau reload.

| Phương thức và đường dẫn sau `/api/v1/planner/sessions/{session_id}` | Payload |
| :--- | :--- |
| `POST /cashflow/analyze` | `CashflowAnalyzeRequest` → `CashflowAnalyzeResponse` hoặc `MANUAL_CASHFLOW_REQUIRED`. |
| `POST /plan/generate` | `PlanGenerateRequest` → `READY`, `PREVIEW`, `NEEDS_CLARIFICATION`, `OUT_OF_SCOPE_REJECTED` hoặc `PRODUCT_QA_UNAVAILABLE`. |
| `GET /state` | `PlannerStateResponse` (đọc `wallet_balance_vnd`, `buckets` và `active_plan` sau khi tải lại trang). |
| `POST /plan/{plan_id}/execution-draft` | Tạo `ExecutionDraft` từ phiên bản đang active. |
| `POST /plan/{plan_id}/execute` | `PlanExecuteRequest` → `PlanExecuteResponse`. |
| `POST /sandbox/transactions/simulate` | `SimulateTransactionRequest` → `SimulatedTxResponse`. |
| `POST /plan/{plan_id}/simulate-event` | `SimulateEventRequest` → `SimulateEventResponse` (`event_type`, `impact_vnd`, `emergency_fund_intact`, `recommended_action`, `rebalance_moves`, `explanation`). |

### Cashflow và Solver

- Tiền dùng `int` VND, mức góp và số dư trong contract là số không âm. Tỷ lệ dùng hệ 1. `max_drawdown_12m` dùng số âm hoặc 0. `EXPENSE_OTHER` bao quát chi biến đổi ngoài ăn uống và mua sắm. `ONE_OFF` là lựa chọn xử lý giao dịch, nằm ngoài enum category.
- `CashflowService.configure` lưu consent theo session. Thiếu consent và ba số nhập tay thì trả `MANUAL_CASHFLOW_REQUIRED`. Khi đã cung cấp `manual_cashflow`, dùng các số nhập tay. `CashflowService.analyze` dùng nguồn đã cấu hình và kiểm tra consent trước khi truy cập dữ liệu ví. Service báo `CashflowNotConfiguredError` khi chưa có nguồn sử dụng được. `shock_amount_vnd` là giả định chi một lần trong tháng hiện tại cho khoản chưa ghi vào ledger. Sau khi giả lập giao dịch, đọc lại ledger để cập nhật cashflow. Dev B bổ sung `agent_alert` từ kết quả Dev A trả về.
- Dev B chuyển `ExtractedGoal` thành `SolverGoal` sau khi đủ số tiền và kỳ hạn. `GoalExtractionResult.existing_savings_vnd` giữ vốn chưa gán. Khi vốn dùng cho nhiều mục tiêu, hỏi cách phân bổ rồi chuyển đúng số vốn vào `SolverGoal.existing_savings_vnd` của từng mục tiêu. Mỗi `goal_id` là duy nhất trong kế hoạch và giữ nguyên khi chỉnh cùng mục tiêu. `risk_level` của request, mặc định 2, là mức dùng để solve. `risk_hint` là gợi ý để xác nhận với người dùng.
- `budget_vnd` là ngân sách hiệu lực, lấy mức nhỏ hơn giữa `safe_surplus_vnd` và override nếu có. `total_monthly_required_vnd` là mức cần để đạt mục tiêu. `planned_monthly_vnd` là mức thực tế được dùng cho phân bổ, phóng chiếu và draft. `gap_vnd` bằng phần dương của mức cần góp trừ ngân sách hiệu lực. Khi còn thiếu và ngân sách bằng 0, trả `NO_SURPLUS` với khoản góp bằng 0 và danh sách phân bổ rỗng. Nếu đã đủ vốn thì `FEASIBLE` với gap bằng 0. Một phương án thay đổi kỳ hạn hoặc số tiền mục tiêu tham chiếu `goal_id` cụ thể. Chỉ trả `CUT_LEAKS` khi mức cắt khả thi đủ bù gap.
- Chỉ `READY` mang `plan_id`. Với `preview=true`, trả `PREVIEW` khi đã đủ dữ liệu, dùng kết quả để thử mức góp và giữ nguyên kế hoạch đang chạy. Hai yêu cầu chọn mã cổ phiếu và cam kết lợi nhuận trả `OUT_OF_SCOPE_REJECTED`. Khi chưa có RAG, `ASK_PRODUCT_QA` trả `PRODUCT_QA_UNAVAILABLE`.

### Memory, Trạng thái và Thực thi Sandbox

- Dev A triển khai `PlannerMemoryStore` theo session. `save_plan` kiểm tra `expected_active_plan_id` và cập nhật bản active trong cùng transaction, giữ nguyên bản gốc và lịch sử phiên bản. Truyền `None` khi tạo bản đầu tiên. Khi bản active đã đổi, báo `PlanVersionConflictError` để agent đọc lại. Dev B xây context từ bản gốc, bản active và tối đa 10 tin nhắn. Ngân sách context 500 tokens cho trạng thái kế hoạch do Dev B kiểm soát lúc dựng prompt.
- Khi thiếu dữ liệu, Dev B lưu `PendingClarification` cùng lượt chat qua `save_turn`. Request tiếp theo mang `clarification_id` của cùng session. Agent dùng kết quả trích xuất và request gốc để hiểu câu trả lời ngắn. Khi đã giải quyết, lưu lượt mới với `pending_clarification=None`. Các yêu cầu chỉnh kế hoạch chỉ ghi phiên bản mới sau khi người dùng chọn áp dụng. Drift và Memory tầng 3 thuộc S5.
- `create_draft` lấy khoản góp từ phiên bản đang active và thuộc session. Hai bước lập draft và xác nhận dùng cùng `draft_id`. Execute yêu cầu Boolean `confirm: true` và kiểm tra quyền sở hữu, phiên bản, số dư và số tiền trước khi ghi ledger. Khóa lần góp đầu theo kế hoạch trong transaction cùng các khoản chuyển và biên nhận. Retry cùng draft trả lại biên nhận đã lưu. Hai draft cho cùng kế hoạch vẫn chỉ được trừ tiền một lần. Route trả `409` khi phiên bản đã đổi hoặc một draft khác đã thực thi kỳ đầu.
- Dùng `shock_amount_vnd` cho khoản chi người dùng nêu trong chat và chưa được ghi sổ. Sau khi API `/sandbox/transactions/simulate` đã ghi giao dịch, đọc lại ledger để cập nhật cashflow (`shock_amount_vnd=0`), rồi dùng `updated_cashflow` để Agent bổ sung `agent_alert` và đề xuất điều chỉnh.
- `GET /state` trả `PlannerStateResponse` (`session_id`, `wallet_balance_vnd`, `buckets`, `active_plan` từ bản `is_active=True` hoặc `null`) phục vụ tải lại trang (reload). Payload mẫu ở mục `state_after_reload` trong fixture chung.

---

## 6. Lịch Trình & Phân Công Chi Tiết Từng Ngày (25/11 → 03/12/2026)

> **Nguyên tắc phân công:** **Dev A** chịu trách nhiệm thuần **Core Backend, Database, Sandbox & Quantitative Solver**; **Dev B** chịu trách nhiệm thuần **AI Agent, NLP, Memory, RAG & AWS/Bedrock**. Giai đoạn đầu (25–29/11) dùng **Simple Test UI** (Swagger `/docs` + 1 trang HTML/Next.js tối giản) để test luồng thật, sau khi team Product đề xuất xong Wireframe/UI/UX (chậm nhất 28/11) thì 2 Dev mới hoàn thiện giao diện chính thức vào 30/11–01/12.

| Ngày | Mục tiêu chung | Dev A (Core Backend, DB, Sandbox, Solver) | Dev B (AI Agent, NLP, Memory, RAG, AWS) | Product / Business |
| :--- | :--- | :--- | :--- | :--- |
| **25/11 (Hôm nay)** | Chốt Contract & Dựng nền | Mở rộng `Fintech-Sandbox-API`; migration 6 bảng mới (`financial_plans` có `version`/`is_active`, `chat_messages`, `user_memory_facts`...); `policy_config.yaml`, `policy_loader.py` & 7 planner stub endpoints. | Dựng `llm_gateway.py` (Bedrock `converse` primary + Gemini fallback) + kế thừa `vi_financial_itn.py`; thiết lập cấu hình AWS Bedrock / AgentCore. | Chốt 3 Persona mẫu + tải Factsheet PDF thật, điền phiếu 8 trường vào `data/knowledge/`. |
| **26/11** | Xong Engine Thu chi & Goal NLP | Code `sandbox_adapter.py` + **Module 1 (`cashflow_service.py`)** + script seed 3–6 tháng giao dịch thật cho 3 Persona (kèm giao dịch không dấu & 2 ca S4). | Code **Module 2 (`goal_nlp_service.py`)** với `Structured Output` (tiếng lóng, đa mục tiêu, hỏi bù 1 biến số, từ chối mã cổ phiếu Điều 72) + viết `tests/test_goal_nlp.py`. | Rà soát dữ liệu giao dịch seed + hoàn thiện số liệu chuẩn 50/30/20 có nguồn trích dẫn. |
| **27/11** | Xong Bộ giải Toán học & Agent Loop | Code **Module 3 (`portfolio_solver.py`)**: Quỹ khẩn cấp, khóa trần rủi ro, `min_order_vnd`, PMT/FV, 3 phương án vượt sức + `tests/test_planner_solver.py`. | Code **Module 4 (`agent_orchestrator.py` + Memory Tầng 1–2 `v1..vN`, `chat_messages`)** dùng interface mock của Solver để chạy song song. | Chốt mẫu câu từ chối Điều 72 Luật CK + test 15 câu lệnh mẫu (Golden Set) + bắt đầu phác thảo UI/UX. |
| **28/11** | Ghép Backend–AI & Simple Test UI | Code **Module 5 (`execution_service.py` gọi `LedgerService.execute_transfer`)** + endpoint `/sandbox/transactions/simulate` + dựng **Simple Test UI** (trang tối giản test đủ 4 bước + reload DB). | Ghép Agent Orchestrator vào Solver thật của Dev A + hoàn thiện `Numeric Grounding Check` + test các ca Must Have trong Golden Set & `tests/test_agent_and_execution.py`. | Đối chiếu số Solver với Excel tính tay + **Chốt và bàn giao đề xuất Wireframe / UI/UX** cho 2 Dev. |
| **29/11** | **CỘT MỐC ĐÓNG BĂNG MUST HAVE** | Chốt toàn bộ luồng DB + Solver + Execution chạy thông suốt trên Simple Test UI; reload giữ nguyên số dư Ví Sandbox. | Chốt toàn bộ luồng NLP + Agent + Memory Tầng 1–2 + Anti-Hallucination chạy ổn định; pass 100% `pytest`. | **Nghiệm thu vòng 1** trên Simple Test UI theo đủ 7 tiêu chí Acceptance Criteria (`01_PRODUCT_SCOPE_AND_SUCCESS.md`). |
| **30/11** | Deploy AWS + Should Have (S1, S2, S4, S5) | Code **S1** (`MARKET_DROP_20`, `NEAR_MATURITY_6M` Glide-path) + **S4** (4 tầng giao dịch không nội dung, `user_category_rules`) + dựng khung UI chính thức theo thiết kế của Product. | Code **S2** (`search_product_prospectus` RAG) + **S5** (bật Bedrock AgentCore Memory Tầng 3 + `Drift Check`) + Deploy Docker lên **AWS EC2 / App Runner + AgentCore Runtime**. | Test thử các ca khó trên URL AWS + rà soát giao diện mới so với Wireframe đã đề xuất. |
| **01/12** | Hoàn thiện UI chính thức & Tối ưu Latency | Hoàn thiện Dashboard biểu đồ (Recharts), What-if Slider, Ví Sandbox & thẻ S4 theo UI/UX của Product. | Tối ưu prompt/caching (latency < 5s), kiểm soát AWS billing (< $15) + hỗ trợ hoàn thiện luồng Chat Agentic & đối chiếu `v1` vs `vN` trên UI. | Hoàn thiện Slide (tối đa 10 trang PDF) kèm trích dẫn số liệu nghiên cứu thật. |
| **02/12** | Đóng băng Code & Quay Video | Freeze code (chỉ sửa bug crash); hoàn thiện `README.md` (khai báo tài sản có sẵn theo Điều 28). | Freeze hạ tầng AWS + kiểm tra log/bảo mật (loại bỏ key bí mật khỏi repo). | Quay & dựng Video Demo (≤ 3 phút) trên Live URL + soạn PDF hướng dẫn sử dụng (1 trang A4). |
| **03/12** | **NỘP BÀI** (Hạn 23:59:59) | Đóng gói `.zip` mã nguồn sạch (loại `.venv`, `node_modules`, `.env`). | Giám sát server AWS + DB backup sẵn sàng. | Trưởng nhóm nộp đủ 4 thành phần lên `techday.momo.vn` trước **20:00**. |

---

## 7. Quy trình 2 Dev Làm việc Song song & Quy định Viết Test Bắt buộc

### A. Cơ chế để Dev A & Dev B làm song song không chờ nhau
1. **Interface-First qua Pydantic Schemas (`app/schemas/planner.py`) & 7 Stubs ngay Ngày 1:**
   - **Dev A** cung cấp Pydantic models, 7 stub routes ở Mục 5, `policy_loader.py`, `planner_contracts.py` và fixture JSON. `SandboxAdapter` sẽ nối dữ liệu từ DB theo cùng schema.
   - **Dev B** phát triển song song toàn bộ phần AI (`llm_gateway.py`, `goal_nlp_service.py`, `agent_orchestrator.py`) bằng cách gọi vào interface của `CashflowService` / `PortfolioSolver` (hoặc mock kết quả trả về theo đúng Pydantic schema) mà không phải chờ Dev A code xong toán học hay DB.
   - **UI/UX làm sau theo mô hình 2 pha:** Từ 25–29/11 chỉ dùng **Simple Test UI** (Swagger `/docs` hoặc 1 trang test đơn giản không cầu kỳ style) để kiểm chứng logic và độ chính xác. Từ 30/11–01/12, sau khi Product giao thiết kế UI/UX, cả 2 Dev cùng dùng Kiro để ghép nhanh giao diện Next.js chính thức lên bộ API đã chạy ổn định.
2. **Quy ước Git Branch, Issues & Pull Request:**
   - Nhánh Dev A (Core Backend/DB/Solver): `feat/core-<mo-ta>` (VD: `feat/core-cashflow-profiler`, `feat/core-portfolio-solver`).
   - Nhánh Dev B (AI/Bedrock/AWS): `feat/ai-<mo-ta>` (VD: `feat/ai-goal-nlp`, `feat/ai-agent-orchestrator`).
   - Nhánh hoàn thiện UI (từ 30/11): `feat/ui-<mo-ta>`.
   - **Quy tắc Merge vào `main`:** Bắt buộc tạo Pull Request, tham chiếu `Closes #<issue_id>`, và **GitHub Actions CI (`pytest -v`) phải PASS 100%** mới được merge. Không push code trực tiếp làm gãy nhánh `main`.

### B. Quy định Viết Test Bắt buộc theo từng Module (CI Gate)
Mỗi Pull Request của cả Dev A và Dev B **bắt buộc phải kèm unit/integration test mới tương ứng** trong `backend/tests/` (chạy offline không cần internet hay API key thật nhờ mock LLM Gateway):

| Người phụ trách | Module / File Code | File Test Bắt buộc | Các ca kiểm thử tối thiểu phải có |
| :--- | :--- | :--- | :--- |
| **Dev A** | `data/policy_config.yaml` + `app/main.py` | `tests/test_planner_solver.py` | `/health` trả `200 OK`; đủ 6 sản phẩm với `min_order_vnd > 0`; kỳ hạn `< 3 năm` tuyệt đối `0%` cổ phiếu. |
| **Dev A** | `cashflow_service.py` (Module 1 + S4) | `tests/test_cashflow_service.py` | Freelancer (`Volatility > 25%`) dùng chặn dưới `min(I_m)`; phát hiện rò rỉ chi tiêu `> 15%`/`> 35%`; lọc chuyển nội bộ không tính trùng (S4); giao dịch không nội dung `> 500k` gắn `needs_review=True`. |
| **Dev A** | `portfolio_solver.py` (Module 3 + S1) | `tests/test_planner_solver.py` | Chưa đủ Quỹ khẩn cấp bị khóa trần `effective_risk_level <= 2`; không giỏ nào nhỏ hơn `min_order_vnd`; `OVER_BUDGET` sinh phương án kéo dài hoặc giảm mục tiêu và thêm `CUT_LEAKS` khi đủ mức cắt; `Surplus <= 0` không gợi ý đầu tư rủi ro; `NEAR_MATURITY_6M` sinh lệnh chuyển về nguồn an toàn. |
| **Dev B** | `goal_nlp_service.py` (Module 2) | `tests/test_goal_nlp.py` | Chuẩn hóa tiếng lóng (`45 củ`, `5 lốp`, `1 năm rưỡi`); thiếu biến số trả `NEEDS_CLARIFICATION` + `quick_options`; hỏi mã cổ phiếu (`HPG`, `FPT`) trả `OUT_OF_SCOPE_REJECTED` (mock LLM). |
| **Dev A + Dev B** | `agent_orchestrator.py` (Dev B) & `execution_service.py` (Dev A) | `tests/test_agent_and_execution.py` | Mock Bedrock/Gemini gọi đúng Tool sequence; Memory Tầng 1 tạo `v1` $\rightarrow$ `v2` giữ nguyên `v1`; `Numeric Grounding Check` chặn con số AI bịa đặt; `execute_plan` trừ đúng số dư Ví Sandbox và giữ trạng thái sau reload. |

*Lệnh chạy kiểm thử local trước khi tạo PR:*
```powershell
cd backend
pytest -v --tb=short
```

---

## 8. Checklist Kiểm thử cuối & Kiểm soát Rủi ro Kỹ thuật

1. **Test bắt buộc bằng `pytest` & E2E Eval Suite trước 29/11:**
   - **Unit & Integration (`pytest` qua SQLite thật):**
     - Mục tiêu `< 3 năm` với `risk_level=5`: tỷ trọng `QUY_CO_PHIEU` bắt buộc = `0%`.
     - Chưa có Quỹ khẩn cấp: `effective_risk_level` bị khóa ở `<= 2`.
     - Ràng buộc `min_order_vnd`: không có giỏ nào nhận số tiền nhỏ hơn mức mua tối thiểu của quỹ.
     - Freelancer (`Volatility > 25%`): sử dụng thu nhập tháng thấp nhất.
     - `Numeric Grounding Check` + Resilience (retry sai JSON 1 lần, fallback Bedrock $\rightarrow$ Gemini, cap 4 tool steps).
   - **E2E Eval Suite (`scripts/run_eval_suite.py`):** Chạy tự động toàn bộ **15 câu Golden Set** + **1 Persona lạ hoàn toàn** (nạp qua giao dịch thô không nằm trong 3 mẫu seed) để chứng minh chạy thật end-to-end trước cột mốc đóng băng.
2. **An toàn Bảo mật & Chi phí AWS ($20):**
   - Tuyệt đối không commit AWS Access Key / Gemini API Key vào file `.zip` nộp bài (chỉ để `.env.example`).
   - Giới hạn max tokens đầu ra (`max_tokens=1200`) và dùng Haiku cho Goal NLP. Chọn model cho Agent Orchestrator theo kết quả Golden Set.
3. **Tuân thủ Thể lệ ([the-le-cuoc-thi.pdf](../the-le-cuoc-thi.pdf)):**
   - **Điều 12 & 28:** Ghi rõ mục *"Tài sản có sẵn & Công cụ sử dụng"* trong `README.md` (`Fintech-Sandbox-API`, `voice-pay-mvp`, `vnstock`, Next.js, Recharts, Amazon Bedrock / Gemini).
   - **Điều 10:** Giữ nguyên trạng thái Live URL và mã nguồn sau 23:59:59 ngày 03/12/2026 để Ban Giám khảo chấm điểm.
