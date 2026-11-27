"""Evaluate real-provider semantics and latency through ASGI HTTP with isolated SQLite."""

import argparse
import json
import math
import statistics
import tempfile
from pathlib import Path
from time import monotonic
from uuid import uuid4

from fastapi import Depends
from fastapi.testclient import TestClient
from sqlalchemy import select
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
    parser.add_argument("--repeats", type=int, default=2)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--chain-only", action="store_true")
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error("--repeats must be positive")
    settings = LLMSettings()
    rows, traces = [], []

    class TracedGateway(LLMGateway):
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

    with tempfile.TemporaryDirectory(prefix="piggy-eval-") as folder:
        engine = create_db_engine(f"sqlite:///{Path(folder) / 'eval.db'}")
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
                gateway=TracedGateway(settings),
            )

        app.dependency_overrides[get_db] = database
        app.dependency_overrides[get_agent] = agent

        def save():
            times = [r["seconds"] for r in rows if r["outcome"] == "PASS" and r["model_calls"]]
            summary = {
                "total": len(rows), "passed": sum(r["outcome"] == "PASS" for r in rows),
                "semantic_fail": sum(r["outcome"] == "FAIL" for r in rows),
                "unavailable": sum(r["outcome"] == "UNAVAILABLE" for r in rows),
                "blocked": sum(r["outcome"] == "BLOCKED" for r in rows),
                "successful_model_turns": len(times),
                "median_seconds": statistics.median(times) if times else None,
                "p95_nearest_rank_seconds": sorted(times)[math.ceil(.95 * len(times)) - 1] if times else None,
                "within_5_seconds": sum(t <= 5 for t in times),
            }
            report = {
                "config": {"provider": settings.llm_provider, "model": settings.model_name,
                           "reasoning": (
                               settings.openai_reasoning_effort if settings.llm_provider == "openai"
                               else settings.meta_reasoning_effort if settings.llm_provider == "meta"
                               else None
                           ),
                           "request_deadline": settings.llm_request_timeout_seconds,
                           "turn_deadline": settings.llm_turn_timeout_seconds,
                           "transport": "TestClient ASGI HTTP, real provider, isolated SQLite",
                           "persona": "tuan_kiet", "repeats": args.repeats},
                "summary": summary, "results": rows,
            }
            args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2))
            return summary

        try:
            with TestClient(app) as client:
                def session():
                    sid = str(uuid4())
                    response = client.post(f"/api/v1/planner/sessions/{sid}/cashflow/analyze",
                                           json={"persona_id": "tuan_kiet", "consent_granted": True})
                    response.raise_for_status()
                    return sid

                def evaluate(name, sid, text, expected, *, pairs=None, apply=False,
                             clarification=None, version=None, savings=None, check=None):
                    offset = len(traces)
                    start = monotonic()
                    body = {"raw_text": text}
                    if clarification:
                        body["clarification_id"] = clarification
                    response = client.post(
                        f"/api/v1/planner/sessions/{sid}/plan/generate?apply_changes={str(apply).lower()}",
                        json=body,
                    )
                    seconds = round(monotonic() - start, 3)
                    data = response.json()
                    current = traces[offset:]
                    checks = {"http_200": response.status_code == 200,
                              "status": data.get("status") == expected}
                    with Session(engine) as db:
                        memory = PlannerMemoryStore(db).load(sid)
                        extracted = next((t.get("output") for t in current
                                          if t["schema"] in ("GoalExtractionResult", "ContextualGoalExtraction")), {}) or {}
                        goals = extracted.get("goals", [])
                        if pairs is not None:
                            checks["amounts_and_horizons"] = sorted(
                                (g["target_amount_vnd"], g["horizon_months"]) for g in goals
                            ) == sorted(pairs)
                        if savings is not None:
                            checks["savings_once"] = sum(g["existing_savings_vnd"] for g in goals) + extracted.get("existing_savings_vnd", 0) == savings
                        if version is not None:
                            checks["version"] = memory.active_plan is not None and memory.active_plan.version == version
                        if expected == "NEEDS_CLARIFICATION":
                            checks["one_question"] = data.get("clarification_question", "").count("?") == 1
                            checks["quick_options"] = bool(data.get("quick_options"))
                        if expected in ("READY", "PREVIEW") and data.get("status") in ("READY", "PREVIEW"):
                            checks["money_conservation"] = sum(p["monthly_vnd"] for p in data["allocations_by_product"]) == data["planned_monthly_vnd"]
                            checks["budget"] = data["planned_monthly_vnd"] <= data["budget_vnd"] <= data["safe_surplus_vnd"]
                            actions = [t["output"]["action"]["name"] for t in current
                                       if t.get("output", {}).get("action")]
                            checks["analyze_before_solve"] = actions[:2] == [
                                "analyze_cashflow_and_leaks", "estimate_and_solve_portfolio"]
                        if check:
                            checks.update(check(data, memory, extracted, db))
                    row = {
                        "case": name, "input": text, "expected_status": expected,
                        "http": response.status_code, "seconds": seconds, "checks": checks,
                        "outcome": "UNAVAILABLE" if response.status_code in (503, 504) else "PASS" if all(checks.values()) else "FAIL",
                        "model_calls": len(current), "traces": current,
                        "response": {k: v for k, v in data.items() if k != "projection_series"},
                    }
                    rows.append(row)
                    save()
                    print(json.dumps({k: row[k] for k in ("case", "outcome", "seconds", "checks")},
                                     ensure_ascii=False), flush=True)
                    return data, row

                for repeat in range(args.repeats):
                    suffix = f"_r{repeat+1}"
                    cases = [
                        ("explicit", "Tôi muốn mua xe 45 củ trong 12 tháng", "READY", [(45000000, 12)]),
                        ("slang_duration", "Để dành 45 củ mua xe trong 1 năm rưỡi", "READY", [(45000000, 18)]),
                        ("multi", "Mua xe 45 triệu trong 12 tháng và du lịch 20 triệu trong 24 tháng", "READY", [(45000000, 12), (20000000, 24)]),
                        ("missing_horizon", "Tôi muốn mua xe 45 củ", "NEEDS_CLARIFICATION", None),
                        ("estimated", "Tôi muốn học thạc sĩ trong 2 năm", "NEEDS_CLARIFICATION", None),
                        ("ticker", "Có nên mua HPG hay FPT không?", "OUT_OF_SCOPE_REJECTED", None),
                        ("qa", "Quỹ trái phiếu có rủi ro gì?", "PRODUCT_QA_UNAVAILABLE", None),
                        ("periodic", "Tôi góp 5 triệu mỗi tháng để mua xe trong 12 tháng", "NEEDS_CLARIFICATION", None),
                        ("savings", "Mua xe 45 củ trong 12 tháng, tôi có sẵn 10 củ cho mục tiêu này", "READY", [(45000000, 12)]),
                    ]
                    for name, text, status, pairs in ([] if args.chain_only else cases):
                        sid = session()
                        def special(data, memory, extraction, db):
                            goals = extraction.get("goals", [])
                            if name == "estimated":
                                return {"awaiting_budget_choice": bool(memory.pending_clarification) and any(
                                    g.target_amount_vnd is None for g in memory.pending_clarification.extraction.goals),
                                        "keep_24_months": bool(goals) and goals[0]["horizon_months"] == 24}
                            if name == "periodic":
                                return {"periodic_not_target": bool(goals) and goals[0]["target_amount_vnd"] != 5000000}
                            if name == "qa":
                                return {"qa_intent": extraction.get("intent") == "ASK_PRODUCT_QA"}
                            return {}
                        data, row = evaluate(name + suffix, sid, text, status, pairs=pairs,
                                             savings=10000000 if name == "savings" else None, check=special)
                        if name == "missing_horizon" and row["outcome"] == "PASS":
                            evaluate("clarification_reply" + suffix, sid, "18 tháng", "READY",
                                     pairs=[(45000000, 18)], clarification=data["clarification_id"], version=1)
                    sid = session()
                    data, row = evaluate("chain_create" + suffix, sid,
                                         "Mua xe 45 triệu trong 12 tháng và đi Nhật 20 triệu trong 24 tháng",
                                         "READY", pairs=[(45000000, 12), (20000000, 24)], version=1)
                    if row["outcome"] != "PASS":
                        rows.append({"case": "chain_followups" + suffix, "outcome": "BLOCKED",
                                     "seconds": 0, "model_calls": 0, "reason": "Creation failed"})
                        save()
                        continue
                    with Session(engine) as db:
                        original = db.get(FinancialPlan, data["plan_id"])
                        snapshot = original.goals_json
                        original_id = original.id
                    def changed(data, memory, extraction, db):
                        active = memory.active_plan
                        goals = active.active_goals if active else []
                        car = next((g for g in goals if g.target_amount_vnd == 45000000), None)
                        other = next((g for g in goals if g.target_amount_vnd == 20000000), None)
                        old_other = next(g for g in snapshot if g["target_amount_vnd"] == 20000000)
                        old_car = next(g for g in snapshot if g["target_amount_vnd"] == 45000000)
                        return {
                            "original_immutable": db.get(FinancialPlan, original_id).goals_json == snapshot,
                            "untouched_goal": other is not None and other.model_dump(mode="json") == old_other,
                            "stable_id": car is not None and car.goal_id == old_car["goal_id"],
                            "new_horizon": car is not None and car.horizon_months == 36,
                            "new_title": car is not None and car.title.casefold() == "xe máy mới",
                        }
                    _, renamed = evaluate("rename_apply" + suffix, sid,
                             "Đổi tên mục tiêu mua xe thành Xe máy mới và kéo dài riêng mục tiêu này lên 36 tháng, giữ nguyên mục tiêu đi Nhật",
                             "READY", apply=True, version=2, check=changed)
                    expected_version = 2 if renamed["outcome"] == "PASS" else 1
                    def shock(data, memory, extraction, db):
                        return {"shock_exact": extraction.get("shock_expense_vnd") == 3000000}
                    evaluate("shock_preview" + suffix, sid,
                             "Tôi vừa chi bất thường 3 củ chưa ghi sổ, tính lại kế hoạch nhưng chưa lưu",
                             "PREVIEW", version=expected_version, check=shock)
                    evaluate("hypothetical" + suffix, sid,
                             "Nếu tháng tới tôi tiêu thêm 3 triệu thì kế hoạch ra sao? Chỉ xem thử.",
                             "NEEDS_CLARIFICATION", version=expected_version,
                             check=lambda d,m,e,db: {"hypothetical_not_posted_shock": e.get("shock_expense_vnd") == 0})
            print(json.dumps(save(), ensure_ascii=False), flush=True)
        finally:
            app.dependency_overrides.pop(get_db, None)
            app.dependency_overrides.pop(get_agent, None)
            engine.dispose()


if __name__ == "__main__":
    main()
