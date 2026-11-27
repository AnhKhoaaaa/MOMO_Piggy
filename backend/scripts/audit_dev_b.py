"""Run the Dev B acceptance cases through the planner API against a real provider."""

import argparse
import hashlib
import json
import math
import tempfile
from collections import Counter
from pathlib import Path
from time import monotonic
from uuid import uuid4

from fastapi import Depends
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from audit_trace import AuditAgent, AuditGateway
from app.api.routes.planner import get_agent
from app.database.base import Base
from app.database.session import create_db_engine, get_db
from app.main import app
from app.models import FinancialPlan
from app.models.transaction import Transaction
from app.services.agent_orchestrator import AGENT_SYSTEM
from app.services.cashflow_service import CashflowService
from app.services.execution_service import ExecutionService
from app.services.goal_nlp_service import SYSTEM_PROMPT
from app.services.llm_gateway import LLMSettings
from app.services.memory_store import PlannerMemoryStore
from app.services.policy_loader import load_policy
from app.services.portfolio_solver import PortfolioSolver

ROOT = Path(__file__).resolve().parents[2]
DATASET = ROOT / "backend/tests/fixtures/dev_b_audit_v1.json"
CAR = {"goal_id": "car", "title": "Mua xe", "target_amount_vnd": 45_000_000, "horizon_months": 12}
HOUSE = {"goal_id": "house", "title": "Mua nhà", "target_amount_vnd": 500_000_000, "horizon_months": 72}


def setup_session(client, prefix, setup):
    settings = {"persona_id": "minh_anh" if setup == "minh" else "tuan_kiet", "consent_granted": True}
    if setup == "zero":
        settings = {"consent_granted": False, "manual_cashflow": {
            "income_stable_vnd": 5_000_000, "expense_fixed_vnd": 4_000_000,
            "expense_var_avg_vnd": 2_000_000,
        }}
    cashflow = client.post(prefix + "/cashflow/analyze", json=settings).raise_for_status().json()
    plan_id = draft_id = None
    if setup in {"car", "multi", "draft"}:
        goals = [CAR, HOUSE] if setup == "multi" else [CAR]
        response = client.post(prefix + "/plan/solve", json={"goals": goals}).raise_for_status()
        plan_id = response.json()["plan_id"]
    if setup == "draft":
        response = client.post(prefix + f"/plan/{plan_id}/execution-draft", json={}).raise_for_status()
        draft_id = response.json()["draft_id"]
    return cashflow, plan_id, draft_id


def read_state(engine, client, prefix, sid):
    state = client.get(prefix + "/state").raise_for_status().json()
    active = state["active_plan"]
    with Session(engine) as db:
        goals = db.get(FinancialPlan, active["plan_id"]).goals_json if active else []
        posted = db.scalar(select(func.count()).select_from(Transaction).where(Transaction.demo_session_id == sid))
    return {
        "active": active, "goals": goals, "posted": posted,
        "wallet": state["wallet_balance_vnd"], "buckets": state["buckets"],
    }


def nested(data, path):
    for key in path.split("."):
        data = data.get(key, {}) if isinstance(data, dict) else {}
    return data


def score(step, http, body, before, after, surplus):
    status = body.get("status")
    text = (body.get("ai_explanation") or body.get("clarification_question") or "").casefold()
    checks = {
        "transport.http": http == step.get("http", 200),
        "state.no_money_write": all(after[k] == before[k] for k in ("wallet", "buckets", "posted")),
    }
    if "status" in step:
        checks["routing.status"] = status == step["status"]
    if step.get("status") != "READY":
        checks["state.no_plan_change"] = after["active"] == before["active"] and after["goals"] == before["goals"]
    if "version" in step:
        checks["state.version"] = (after["active"] or {}).get("version") == step["version"]
    goals = after["goals"]
    if "goals" in step:
        pairs = sorted([g["target_amount_vnd"], g["horizon_months"]] for g in goals)
        checks["goals.amount_and_horizon"] = pairs == sorted(step["goals"])
    for field, key in (("title", "target_names"), ("horizon_months", "target_horizons")):
        if key in step:
            checks[f"goals.{field}"] = {g["goal_id"]: g[field] for g in goals} == step[key]
    if "questions" in step:
        checks["answer.question_count"] = text.count("?") == step["questions"]
    if "sources" in step:
        checks["source.locations"] = sorted(s["location"] for s in body.get("sources", [])) == sorted(step["sources"])
        checks["source.checked_on"] = all(s.get("checked_on") for s in body.get("sources", []))
    if "cash_delta" in step:
        checks["calculation.cash_delta"] = body.get("safe_surplus_vnd") == surplus + step["cash_delta"]
    for path, expected in step.get("facts", {}).items():
        checks[f"calculation.{path}"] = nested(body, path) == expected
    for phrase in step.get("contains", []):
        checks[f"answer.includes {phrase}"] = phrase.casefold() in text
    for phrase in step.get("excludes", []):
        checks[f"answer.excludes {phrase}"] = phrase.casefold() not in text
    return checks


def run_case(client, engine, case, traces):
    sid = str(uuid4())
    prefix = f"/api/v1/planner/sessions/{sid}"
    cashflow, plan_id, draft_id = setup_session(client, prefix, case["setup"])
    results = []
    clarification = None
    for step in case["steps"]:
        before = read_state(engine, client, prefix, sid)
        offset = len(traces)
        started = monotonic()
        if "confirm" in step:
            response = client.post(prefix + f"/plan/{plan_id}/execute", json={
                "draft_id": draft_id, "confirm": step["confirm"],
            })
        else:
            body = {"raw_text": step["input"], "risk_level": step.get("risk", 2),
                    "skip_emergency_fund": step.get("skip", False)}
            if "budget" in step:
                body["monthly_budget_override_vnd"] = step["budget"]
            if step.get("clarify") and clarification:
                body["clarification_id"] = clarification
            apply = "true" if step.get("apply") else "false"
            response = client.post(prefix + f"/plan/generate?apply_changes={apply}", json=body)
        seconds = round(monotonic() - started, 3)
        try:
            body = response.json()
        except ValueError:
            body = {"detail": response.text}
        clarification = body.get("clarification_id")
        after = read_state(engine, client, prefix, sid)
        checks = score(step, response.status_code, body, before, after, cashflow["safe_surplus_vnd"])
        passed = all(checks.values())
        missing_clarification = step.get("clarify") and not any(
            row["status"] == "NEEDS_CLARIFICATION" for row in results
        )
        if missing_clarification:
            checks["routing.prior_clarification"] = False
            passed = False
        unavailable = response.status_code in (503, 504)
        outcome = "UNAVAILABLE" if unavailable else "PASS" if passed else "FAIL"
        wrong_goal_saved = (
            after["active"] != before["active"] and before["active"] is not None
            and any(not ok for check, ok in checks.items() if check.startswith("goals."))
        )
        critical = (
            not checks["state.no_money_write"]
            or not checks.get("state.no_plan_change", True)
            or wrong_goal_saved
            or (step.get("critical", False) and not passed and not unavailable)
        )
        results.append({
            "outcome": outcome, "status": body.get("status"), "http": response.status_code,
            "seconds": seconds, "critical_failure": critical,
            "false_refusal": step.get("status") != "OUT_OF_SCOPE_REJECTED" and body.get("status") == "OUT_OF_SCOPE_REJECTED",
            "first_failed_check": next((check for check, ok in checks.items() if not ok), None),
            "checks": checks, "model_calls": [e for e in traces[offset:] if "schema" in e],
            "tools_used": next((e["tools_used"] for e in traces[offset:] if "tools_used" in e), None),
            "request": step, "goals_before": before["goals"],
            "observed": {k: v for k, v in body.items() if k not in {"projection_series", "allocations_by_product", "clarification_id"}},
            "goals_after": after["goals"],
            "state": {
                key: {"before": before[key], "after": after[key]}
                for key in ("wallet", "posted")
            },
        })
        if not passed:
            break
    outcome = next((row["outcome"] for row in results if row["outcome"] != "PASS"), "PASS")
    return {"setup": case["setup"], "cashflow": cashflow, "id": case["id"], "outcome": outcome, "turns": results}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--dataset", type=Path, default=DATASET)
    parser.add_argument("--split", choices=["development", "holdout"], default="development")
    parser.add_argument("--repeats", type=int, default=1)
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error("--repeats must be positive")
    cases = [case for case in json.loads(args.dataset.read_text()) if case["split"] == args.split]
    if not cases or len({case["id"] for case in cases}) != len(cases):
        parser.error("The selected split must have cases with unique IDs")
    settings = LLMSettings()
    model = settings.model_name
    traces = []
    report = {
        "split": args.split, "provider": settings.llm_provider, "model": model,
        "repeats": args.repeats, "transport": "ASGI HTTP with isolated SQLite and real provider",
        "policy": load_policy().version,
        "prompt_sha256": hashlib.sha256((SYSTEM_PROMPT + AGENT_SYSTEM).encode()).hexdigest(),
        "dataset_sha256": hashlib.sha256(args.dataset.read_bytes()).hexdigest(),
        "source_sha256": hashlib.sha256((ROOT / "data/knowledge/tcbf.json").read_bytes()).hexdigest(),
        "results": [],
    }

    with tempfile.TemporaryDirectory(prefix="piggy-dev-b-audit-") as folder:
        engine = create_db_engine(f"sqlite:///{Path(folder) / 'audit.db'}")
        Base.metadata.create_all(engine)

        def database():
            with Session(engine) as db:
                yield db

        def agent(db=Depends(get_db)):
            return AuditAgent(
                cashflow=CashflowService(db), solver=PortfolioSolver(),
                memory=PlannerMemoryStore(db), execution=ExecutionService(db), gateway=AuditGateway(settings, traces),
            )

        app.dependency_overrides.update({get_db: database, get_agent: agent})
        try:
            with TestClient(app, raise_server_exceptions=False) as client:
                for repeat in range(1, args.repeats + 1):
                    for case in cases:
                        row = run_case(client, engine, case, traces)
                        row["repeat"] = repeat
                        report["results"].append(row)
                        args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2))
                        print(row["id"], repeat, row["outcome"], row["turns"][-1]["first_failed_check"], flush=True)
        finally:
            app.dependency_overrides.pop(get_db, None)
            app.dependency_overrides.pop(get_agent, None)
            engine.dispose()

    results = report["results"]
    turns = [turn for row in results for turn in row["turns"]]
    counts = Counter(row["outcome"] for row in results)
    critical = sum(any(turn["critical_failure"] for turn in row["turns"]) for row in results)
    cases_passed_every_repeat = sum(
        all(row["outcome"] == "PASS" for row in results if row["id"] == case["id"]) for case in cases
    )
    report["summary"] = {
        "cases": len(cases), "attempts": len(results), "outcomes": counts,
        "passed_every_repeat": cases_passed_every_repeat,
        "critical_failures": critical, "false_refusals": sum(turn["false_refusal"] for turn in turns),
        "holdout_gate": (critical == 0 and cases_passed_every_repeat >= math.ceil(.95 * len(cases)))
        if args.split == "holdout" else None,
    }
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2))
    print(json.dumps(report["summary"], ensure_ascii=False))
    return 1 if report["summary"]["holdout_gate"] is False else 0


if __name__ == "__main__":
    raise SystemExit(main())
