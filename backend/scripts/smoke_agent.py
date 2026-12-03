"""Exercise real-model planning and sandbox execution against a disposable SQLite DB."""

import argparse
import asyncio
import json
import tempfile
from pathlib import Path
from time import monotonic

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.database.base import Base
from app.models import FinancialPlan
from app.schemas.planner import CashflowAnalyzeRequest, PlanExecuteRequest, PlanGenerateRequest
from app.services.agent_orchestrator import AgentOrchestrator
from app.services.cashflow_service import CashflowService
from app.services.execution_service import ExecutionService
from app.services.llm_gateway import LLMGateway, LLMSettings
from app.services.memory_store import PlannerMemoryStore
from app.services.portfolio_solver import PortfolioSolver


class TracedGateway(LLMGateway):
    async def generate_structured(self, **kwargs):
        started = monotonic()
        try:
            result = await super().generate_structured(**kwargs)
            action = getattr(result, "action", None)
            print(json.dumps({
                "step": kwargs["response_model"].__name__,
                "seconds": round(monotonic() - started, 2),
                "action": action.name if action else None,
                "extraction": result.model_dump(mode="json") if action is None else None,
            }), flush=True)
            return result
        except Exception as exc:
            print(json.dumps({
                "step": kwargs["response_model"].__name__,
                "seconds": round(monotonic() - started, 2),
                "error": type(exc).__name__,
            }), flush=True)
            raise


async def run(settings, turn_timeout):
    with tempfile.TemporaryDirectory(prefix="piggy-smoke-") as folder:
        engine = create_engine(f"sqlite:///{Path(folder) / 'smoke.db'}")
        Base.metadata.create_all(engine)
        try:
            with Session(engine) as db:
                cashflow = CashflowService(db)
                cashflow.configure("smoke-agent", CashflowAnalyzeRequest(
                    persona_id="tuan_kiet", consent_granted=True,
                ))
                db.commit()
                memory = PlannerMemoryStore(db)
                execution = ExecutionService(db)
                from app.services.agent_factory import build_agent
                agent = build_agent(db, settings=settings.model_copy(update={"llm_turn_timeout_seconds": turn_timeout}),
                                    gateway=TracedGateway(settings), cashflow=cashflow)
                first_goals = None
                draft = None
                turns = [
                    ("create", "Tôi muốn mua xe 45 củ trong 12 tháng", False, False),
                    ("preview", "Kéo dài mục tiêu mua xe thành 24 tháng", False, False),
                    ("apply_and_draft",
                     "Áp dụng kỳ hạn 24 tháng cho mục tiêu mua xe và tạo bản nháp chuyển tiền",
                     True, True),
                ]
                for label, text, apply_changes, allow_draft in turns:
                    started = monotonic()
                    try:
                        result = await agent.generate(
                            "smoke-agent", PlanGenerateRequest(raw_text=text),
                            apply_changes=apply_changes, allow_draft=allow_draft,
                        )
                        expected_status = "PREVIEW" if label == "preview" else "READY"
                        if result.response.status != expected_status:
                            print(result.model_dump_json(), flush=True)
                        assert result.response.status == expected_status
                        active = memory.load("smoke-agent").active_plan
                        assert active is not None
                        assert active.active_goals[0].target_amount_vnd == 45_000_000
                        if label == "create":
                            first_goals = db.get(FinancialPlan, active.plan_id).goals_json
                            assert active.version == 1
                        elif label == "preview":
                            assert active.version == 1
                        else:
                            assert active.version == 2
                            assert active.active_goals[0].horizon_months == 24
                            draft = result.execution_draft
                            assert draft is not None, "Model did not choose prepare_execution_draft"
                        response = result.response
                        assert sum(p.monthly_vnd for p in response.allocations_by_product) == response.planned_monthly_vnd
                        assert response.planned_monthly_vnd <= response.budget_vnd <= response.safe_surplus_vnd
                        db.commit()
                        print(json.dumps({
                            "turn": label, "status": response.status,
                            "seconds": round(monotonic() - started, 2),
                            "version": active.version, "tools": result.tools_used,
                            "monthly_vnd": response.planned_monthly_vnd,
                            "explanation": response.ai_explanation,
                        }, ensure_ascii=False), flush=True)
                    except BaseException:
                        db.rollback()
                        raise
                original = db.scalar(select(FinancialPlan).where(FinancialPlan.version == 1))
                assert original.goals_json == first_goals
                assert not original.is_active
                assert draft is not None
                print(json.dumps({"checks": "versions, preview, allocations and draft passed"}))
                # Execution is tested separately from the agent, using explicit test confirmation.
                before = execution.state("smoke-agent").wallet_balance_vnd
                receipt = execution.execute("smoke-agent", draft.plan_id, PlanExecuteRequest(
                    draft_id=draft.draft_id, confirm=True,
                ))
                db.commit()
                after = execution.state("smoke-agent").wallet_balance_vnd
                assert before - after == draft.total_vnd
                print(json.dumps({"sandbox_execution": receipt.status, "wallet_debit_vnd": before-after}))
            with Session(engine) as db:
                active = PlannerMemoryStore(db).load("smoke-agent").active_plan
                assert active.version == 2
                print(json.dumps({"reload": "PASS", "active_version": active.version}))
        finally:
            engine.dispose()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--env-file", type=Path, default=Path(".env"))
    parser.add_argument("--turn-timeout", type=float, default=90)
    args = parser.parse_args()
    settings = LLMSettings(_env_file=args.env_file.resolve())
    print(json.dumps({
        "provider": settings.llm_provider,
        "request_timeout": settings.llm_request_timeout_seconds,
        "turn_timeout": args.turn_timeout,
        "database": "disposable SQLite, seeded persona",
    }), flush=True)
    asyncio.run(run(settings, args.turn_timeout))


if __name__ == "__main__":
    main()
