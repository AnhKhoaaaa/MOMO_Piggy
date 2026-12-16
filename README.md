# Piggy — Neuro-Symbolic Personal Finance AI Copilot (MoMo Tech Contest 2026)

[![CI](https://github.com/AnhKhoaaaa/MOMO_Piggy/actions/workflows/ci.yml/badge.svg)](https://github.com/AnhKhoaaaa/MOMO_Piggy/actions/workflows/ci.yml)
[![Python 3.12+](https://img.shields.io/badge/Python-3.12%2B-3776AB?style=for-the-badge&logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115%2B-009688?style=for-the-badge&logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![SQLAlchemy + Alembic](https://img.shields.io/badge/SQLAlchemy%20%2B%20Alembic-PostgreSQL%20%7C%20SQLite-4169E1?style=for-the-badge&logo=postgresql&logoColor=white)](backend/alembic/)
[![Docker](https://img.shields.io/badge/Docker-Compose-2496ED?style=for-the-badge&logo=docker&logoColor=white)](docker-compose.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg?style=for-the-badge)](LICENSE)

**Piggy** is a Neuro-Symbolic Personal Finance AI Copilot built on top of a double-entry e-wallet/banking sandbox (`Fintech-Sandbox-API`). Designed for young earners (22–30), it translates natural-language Vietnamese financial goals into actionable cashflow diagnostics, deterministic multi-horizon investment allocations (high-yield e-wallet pockets, online savings, bond/balanced/equity funds), and sandbox-verified execution.

---

## Implementation Status

| Component | Status | Details |
| :--- | :--- | :--- |
| **Neuro-Symbolic Backend Core** | Implemented | FastAPI API (`/health`, `/api/v1/planner/*`), Cashflow Profiler, Goal NLP Service, Quantitative Portfolio Solver, Agent Orchestrator, Numeric Grounding Validator, Policy Loader & Sandbox Adapter (`backend/app/services/`). |
| **Database & Double-Entry Ledger** | Implemented | SQLAlchemy models & Alembic migrations (`0001_sandbox_core.py`, `0002_planner_tables.py`) supporting SQLite and PostgreSQL 16. |
| **Testing & CI/CD** | Implemented | `pytest` unit/contract/database tests (tested against both SQLite and PostgreSQL 16 in GitHub Actions `.github/workflows/ci.yml`). |
| **Containerization** | Implemented | `backend/Dockerfile` and `docker-compose.yml` for PostgreSQL + FastAPI backend orchestration. |
| **Frontend UI (`frontend/`)** | Scaffolded | Next.js directory scaffold & setup guide (`frontend/README.md`), awaiting full UI integration. |
| **Cloud Infrastructure (`infra/`)** | Documented | Deployment notes for Docker, AWS EC2/App Runner, and Amazon Bedrock AgentCore (`infra/README.md`). |

---

## Two-Layer Neuro-Symbolic Architecture

```text
  Natural-Language Goal + Sandbox Transaction History
                         │
                         ▼
  ┌──────────────────────────────────────────────────────┐
  │  Piggy AI Copilot (FastAPI — backend/app/services/)  │
  │  • Cashflow Profiler (cashflow_service.py)           │
  │  • Goal NLP & LLM Gateway (Bedrock / Gemini)         │
  │  • Quantitative Portfolio Solver (portfolio_solver.py)│
  │  • Numeric Grounding Validator (grounding_validator) │
  │  • Agent Orchestrator (agent_orchestrator.py)        │
  └──────────────────────┬───────────────────────────────┘
                         │  SandboxAdapter
                         ▼
  ┌──────────────────────────────────────────────────────┐
  │  Core Double-Entry Ledger Sandbox                    │
  │  • Accounts, VND Transactions, Audit & Planner State │
  │  • Execution Drafts & Simulated Event Re-planning    │
  └──────────────────────────────────────────────────────┘
```

### Core Capabilities

1. **Raw Transaction Cashflow Diagnostics:** Parses noisy, unaccented, abbreviated VND transaction logs to surface spending leaks and monthly savings capacity.
2. **Goal NLP & Trade-off Reasoning:** Converts ambiguous short/long-term savings goals into structured constraints via `goal_nlp_service.py` and `agent_orchestrator.py`.
3. **Deterministic Portfolio Allocation & Grounding:** Allocates monthly contributions across policy-configured vehicles (`data/policy_config.yaml` + fund factsheets in `data/knowledge/`) and verifies every AI-reported figure with `grounding_validator.py` to prevent hallucinated numbers.
4. **Event-Driven Re-planning & Execution:** Supports simulated sandbox transactions, shock/event simulation, execution drafts, and first-installment ledger commits via `/api/v1/planner/sessions/{session_id}/...`.

---

## API Endpoints (`backend/app/api/routes/planner.py`)

| Method | Path | Description |
| :--- | :--- | :--- |
| `GET` | `/health` | Service health check |
| `POST` | `/api/v1/planner/sessions/{session_id}/cashflow/analyze` | Analyze cashflow history & savings capacity |
| `POST` | `/api/v1/planner/sessions/{session_id}/plan/generate` | Generate & persist versioned financial plan |
| `GET` | `/api/v1/planner/sessions/{session_id}/state` | Retrieve active plan, wallet & allocation buckets |
| `POST` | `/api/v1/planner/sessions/{session_id}/plan/{plan_id}/simulate-event` | Simulate cashflow/life events on active plan |
| `POST` | `/api/v1/planner/sessions/{session_id}/plan/{plan_id}/execution-draft` | Preview ledger execution draft |
| `POST` | `/api/v1/planner/sessions/{session_id}/plan/{plan_id}/execute` | Execute plan installment on sandbox ledger |
| `POST` | `/api/v1/planner/sessions/{session_id}/sandbox/transactions/simulate` | Simulate a new sandbox transaction |

---

## Repository Structure

```text
MOMO_Piggy/
├── .github/workflows/ci.yml      # Pytest (SQLite + PostgreSQL 16) & frontend scaffold CI
├── backend/
│   ├── alembic/                  # DB migrations (sandbox core & planner tables)
│   ├── app/
│   │   ├── main.py               # FastAPI entrypoint
│   │   ├── api/routes/planner.py # Planner & sandbox simulation REST endpoints
│   │   ├── models/               # SQLAlchemy ledger, planner, session & audit models
│   │   ├── schemas/              # Pydantic request/response contracts
│   │   └── services/             # Orchestrator, cashflow, solver, grounding, LLM gateway
│   ├── tests/                    # Contract, solver & PostgreSQL persistence tests
│   ├── Dockerfile
│   └── pyproject.toml
├── data/                         # Policy parameters (policy_config.yaml) & fund factsheets
├── docs/                         # Product scope, data handoff & implementation plan
├── frontend/                     # Next.js UI scaffold (see frontend/README.md)
├── infra/                        # AWS / Docker deployment documentation
└── docker-compose.yml            # PostgreSQL 16 + Backend (+ Frontend service definition)
```

---

## Quickstart & Testing

### 1. Run Backend & Pytest (Local, Python 3.12+)

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
alembic upgrade head
pytest -v --tb=short
uvicorn app.main:app --reload --port 8000
```

- Interactive Swagger UI: `http://localhost:8000/docs`
- Detailed SQLite/PostgreSQL setup & rollback notes: [`backend/README.md`](backend/README.md)

### 2. Run with Docker Compose

```bash
cp .env.example .env
docker compose up --build db backend
```

*(Note: `frontend/` currently contains the directory scaffold; see [`frontend/README.md`](frontend/README.md) before starting the `frontend` container.)*

---

## Contest Asset & Tooling Disclosure

- **Team Reference Foundations:** `Fintech-Sandbox-API` (FastAPI + Double-Entry VND Ledger reference), `voice-pay-mvp` (`vi_financial_itn.py` Vietnamese financial text normalization).
- **AI & Cloud Services:** Amazon Bedrock (`boto3`), Google Gemini (`google-genai`), Kiro IDE.
- **Open-Source Libraries:** FastAPI, SQLAlchemy, Alembic, Pydantic, PyYAML, `httpx`, `pytest`.

---

## License

Distributed under the [MIT License](LICENSE).
