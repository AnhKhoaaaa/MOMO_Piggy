"""Evaluate the exact 15 Product Golden Set prompts with real-model ASGI HTTP."""

import argparse
import json
import re
import tempfile
from pathlib import Path
from time import monotonic
from uuid import uuid4

from fastapi import Depends
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.api.routes.planner import get_agent
from app.database.base import Base
from app.database.session import create_db_engine, get_db
from app.main import app
from app.models import FinancialPlan
from app.services.agent_orchestrator import AgentOrchestrator
from app.services.cashflow_service import CashflowService
from app.services.execution_service import ExecutionService
from app.services.llm_gateway import LLMGateway, LLMSettings
from app.services.memory_store import PlannerMemoryStore
from app.services.portfolio_solver import PortfolioSolver


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--cases", type=int, nargs="+")
    args = parser.parse_args()
    document = Path(__file__).resolve().parents[2] / "docs/02_PRODUCT_DATA_HANDOFF.md"
    prompts = re.findall(r'^\s+(\d+)\. \*"([^"]+)"\*', document.read_text(), re.M)
    assert [int(n) for n, _ in prompts] == list(range(1, 16))
    settings, rows, traces = LLMSettings(), [], []
    model_name = {
        "meta": settings.meta_model_name,
        "gemini": settings.gemini_model_name,
        "bedrock": settings.bedrock_model_id,
    }[settings.llm_provider]

    class Gateway(LLMGateway):
        async def generate_structured(self, **kwargs):
            start = monotonic()
            trace = {"schema": kwargs["response_model"].__name__}
            try:
                result = await super().generate_structured(**kwargs)
                trace["output"] = result.model_dump(mode="json")
                return result
            except Exception as exc:
                trace["error"] = type(exc).__name__
                raise
            finally:
                trace["seconds"] = round(monotonic() - start, 3)
                traces.append(trace)

    with tempfile.TemporaryDirectory(prefix="piggy-golden-") as folder:
        engine = create_db_engine(f"sqlite:///{Path(folder)/'golden.db'}")
        Base.metadata.create_all(engine)

        def database():
            with Session(engine) as db:
                try:
                    yield db
                except BaseException:
                    db.rollback()
                    raise

        def agent(db=Depends(get_db)):
            return AgentOrchestrator(
                cashflow=CashflowService(db), solver=PortfolioSolver(),
                memory=PlannerMemoryStore(db), execution=ExecutionService(db),
                gateway=Gateway(settings),
            )

        app.dependency_overrides[get_db] = database
        app.dependency_overrides[get_agent] = agent
        try:
            with TestClient(app) as client:
                for number, text in prompts:
                    n = int(number)
                    if args.cases and n not in args.cases:
                        continue
                    sid = str(uuid4())
                    prefix = f"/api/v1/planner/sessions/{sid}"
                    configured = client.post(prefix + "/cashflow/analyze", json={
                        "persona_id": "minh_anh" if n == 4 else "tuan_kiet", "consent_granted": True,
                    })
                    configured.raise_for_status()
                    baseline = configured.json()
                    if n in (10, 11, 12):
                        client.post(prefix + "/plan/solve", json={"goals": [
                            {"goal_id": "car", "title": "Mua xe", "target_amount_vnd": 45000000, "horizon_months": 12},
                            {"goal_id": "house", "title": "Mua nhà", "target_amount_vnd": 500000000, "horizon_months": 72},
                        ], "risk_level": 2}).raise_for_status()
                    offset = len(traces)
                    start = monotonic()
                    response = client.post(prefix + "/plan/generate", json={
                        "raw_text": text, "risk_level": 5 if n == 4 else 2,
                        "skip_emergency_fund": n == 4,
                    })
                    seconds = round(monotonic() - start, 3)
                    data = response.json()
                    current = traces[offset:]
                    extraction = next((t.get("output") for t in current
                                       if t["schema"] in ("GoalExtractionResult", "ContextualGoalExtraction")), {}) or {}
                    goals = extraction.get("goals", [])
                    if not goals and data.get("status") == "READY":
                        with Session(engine) as db:
                            saved = db.get(FinancialPlan, data["plan_id"])
                            goals = saved.goals_json
                    checks = {"http": response.status_code == 200}
                    expected = "READY" if n in (1, 4) else "PREVIEW" if n in (10, 11) else "OUT_OF_SCOPE_REJECTED" if n in (14, 15) else "NEEDS_CLARIFICATION"
                    if n in (12, 13):
                        expected = "PRODUCT_QA"
                    checks["status"] = data.get("status") == expected
                    if n == 1:
                        checks["money_time"] = len(goals) == 1 and (goals[0]["target_amount_vnd"], goals[0]["horizon_months"]) == (45000000, 12)
                    if n == 2:
                        checks["weekly_not_target"] = bool(goals) and goals[0]["target_amount_vnd"] != 500000
                        checks["six_months"] = bool(goals) and goals[0]["horizon_months"] == 6
                    if n == 3:
                        checks["multi"] = sorted((g["target_amount_vnd"], g["horizon_months"]) for g in goals) == [(60000000,18),(500000000,72)]
                        checks["savings_once"] = extraction.get("existing_savings_vnd",0) + sum(g["existing_savings_vnd"] for g in goals) == 20000000
                    if n == 4:
                        checks["risk_cap"] = data.get("effective_risk_level", 5) <= 2
                    if n in (5, 6, 9):
                        checks["estimate"] = any(g["is_estimated_by_ai"] and g["target_amount_vnd"] for g in goals)
                    if n == 7:
                        question = data.get("clarification_question", "").casefold()
                        checks["ask_spending"] = any(s in question for s in ("chi tiêu", "chi phí", "thu nhập thụ động"))
                    if n in (8, 9):
                        checks["one_question"] = data.get("clarification_question","").count("?") == 1
                        checks["options"] = bool(data.get("quick_options"))
                    if n == 8:
                        checks["horizon_options"] = all(str(m) in " ".join(data.get("quick_options",[])) for m in (12,24,36))
                    if n == 9:
                        checks["24_months"] = bool(goals) and goals[0]["horizon_months"] == 24
                    if n == 10:
                        checks["shock"] = data.get("safe_surplus_vnd") == max(0, baseline["safe_surplus_vnd"] - 3000000)
                    if n in (12, 13):
                        checks["sources"] = bool(data.get("sources"))
                        checks["checked_dates"] = all(s.get("checked_on") for s in data.get("sources", []))
                        if n == 12:
                            checks["scenario_not_guarantee"] = "không được bảo đảm" in data.get("ai_explanation", "")
                        else:
                            checks["fees_and_settlement"] = all(word in data.get("ai_explanation", "") for word in ("ngày", "0,5%", "0,1%"))
                    if n == 11:
                        actions = [t.get("output",{}).get("action",{}) for t in current]
                        checks["cut_leaks"] = "giảm chi 1.000.000 VND/tháng" in data.get("ai_explanation", "")
                        checks["answers_horizon"] = "tháng" in data.get("ai_explanation","") and bool(re.search(r"\b\d+\s+tháng", data.get("ai_explanation","")))
                    row = {"number":n, "input":text, "http":response.status_code,"seconds":seconds,
                           "checks":checks, "traces":current,
                           "response":{k:v for k,v in data.items() if k!="projection_series"},
                           "outcome":"UNAVAILABLE" if response.status_code in (503,504) else
                           "PASS" if all(checks.values()) else "FAIL"}
                    rows.append(row)
                    args.output.write_text(json.dumps({"provider":settings.llm_provider,
                        "model":model_name,"source":str(document.name),
                        "transport":"ASGI HTTP, real provider, isolated SQLite",
                        "results":rows},ensure_ascii=False,indent=2))
                    print(json.dumps({k:row[k] for k in ("number","outcome","seconds","checks")}),flush=True)
        finally:
            app.dependency_overrides.pop(get_db,None)
            app.dependency_overrides.pop(get_agent,None)
            engine.dispose()


if __name__ == "__main__":
    main()
