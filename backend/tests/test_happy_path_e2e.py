"""End-to-end integration tests for the streamlined Piggy Happy Path (Phase 3)."""

from reviewed_history import reviewed_history
from collections import defaultdict
from unittest.mock import AsyncMock, Mock

from fastapi import Depends

from app.api.routes.planner import get_agent
from app.database.session import get_db
from app.main import app
from app.schemas.planner import GoalExtractionResult
from app.services.agent_orchestrator import AgentOrchestrator
from app.services.cashflow_service import CashflowService
from app.services.execution_service import ExecutionService
from app.services.goal_nlp_service import ContextualGoalExtraction
from app.services.memory_store import PlannerMemoryStore
from app.services.portfolio_solver import PortfolioSolver
from app.services.sandbox_adapter import SandboxAdapter


def test_full_happy_path_multiperiod_oneoff_shock_and_two_way_tracking(api_client, db):
    gateway = Mock()
    nlp = Mock()

    async def extract(request, *, context):
        if "3 triệu" in request.raw_text:
            return ContextualGoalExtraction(intent="ADJUST_PLAN", shock_expense_vnd=3_000_000)
        return GoalExtractionResult(
            intent="CREATE_PLAN",
            goals=[
                {"title": "Đi Nhật", "target_amount_vnd": 50_000_000, "horizon_months": 13, "priority": "HIGH"},
                {"title": "Mua nhà", "target_amount_vnd": 400_000_000, "horizon_months": 60, "priority": "MEDIUM"},
            ],
        )

    nlp.analyze = AsyncMock(side_effect=extract)
    gateway.generate_structured = AsyncMock()

    def override(db_session=Depends(get_db)):
        return AgentOrchestrator(
            cashflow=CashflowService(db_session),
            solver=PortfolioSolver(),
            memory=PlannerMemoryStore(db_session),
            execution=ExecutionService(db_session),
            nlp=nlp,
            gateway=gateway,
        )

    app.dependency_overrides[get_agent] = override
    try:
        # 1. Seed Tuấn Kiệt & resolve unclear transaction
        root = "/api/v1/planner/sessions/happy-path-e2e"
        cf = api_client.post(root + "/cashflow/analyze", json={
            "consent_granted": True, "persona_id": "tuan_kiet",
        }).raise_for_status().json()
        SandboxAdapter(db).account("happy-path-e2e", "TUI_THAN_TAI").available_balance_vnd = 45_000_000
        db.commit()
        assert len(cf["uncategorized_review_items"]) == 2
        for item in cf["uncategorized_review_items"]:
            cf_after = api_client.put(root + "/cashflow/review", json={
                "transaction_id": item["tx_id"], "category": "EXPENSE_OTHER",
            }).raise_for_status().json()
        assert cf_after["uncategorized_review_items"] == []
        baseline_surplus = cf_after["safe_surplus_vnd"]
        assert 10_000_000 <= baseline_surplus <= 11_500_000

        # 2. Check 3-option tradeoffs when over budget (e.g. budget override 8M)
        over = api_client.post(root + "/plan/generate", json={
            "raw_text": "Mình muốn có 50 triệu đi Nhật vào cuối năm sau và tích lũy 400 triệu trong 5 năm để mua nhà.",
            "monthly_budget_override_vnd": 8_000_000,
            "preview": True,
        }).raise_for_status().json()
        assert over["feasibility"]["status"] == "OVER_BUDGET"
        assert len(over["tradeoff_explanations"]) == 3
        assert len({item["option_type"] for item in over["tradeoff_explanations"]}) >= 2
        assert all(item["pros"] and item["cons"] for item in over["tradeoff_explanations"])

        # 3. Confirm full-surplus plan with Goal x Bucket breakdown (default risk 3/5)
        ready = api_client.post(root + "/plan/generate", json={
            "raw_text": "Mình muốn có 50 triệu đi Nhật vào cuối năm sau và tích lũy 400 triệu trong 5 năm để mua nhà.",
            "preview": False,
        }).raise_for_status().json()
        assert ready["status"] == "READY"
        assert ready["effective_risk_level"] == 3
        assert ready["feasibility"]["status"] == "FEASIBLE"
        assert len(ready["goal_allocations"]) == 2
        plan1_id = ready["plan_id"]
        jp_goal = next(g for g in ready["goal_allocations"] if g["title"] == "Đi Nhật")
        house_goal = next(g for g in ready["goal_allocations"] if g["title"] == "Mua nhà")
        jp_monthly = jp_goal["planned_monthly_vnd"]
        house_monthly = house_goal["planned_monthly_vnd"]
        assert jp_monthly + house_monthly == ready["planned_monthly_vnd"]

        # 4. Execute Period 1
        draft1 = api_client.post(f"{root}/plan/{plan1_id}/execution-draft").raise_for_status().json()
        receipt1 = api_client.post(f"{root}/plan/{plan1_id}/execute", json={
            "draft_id": draft1["draft_id"], "confirm": True,
        }).raise_for_status().json()
        assert receipt1["status"] == "EXECUTED"

        state1 = api_client.get(root + "/state?include_withdrawal_capacity=true").raise_for_status().json()
        assert state1["current_period"] == 1
        assert state1["executed_periods"] == 1
        progress1 = {g["title"]: g for g in state1["goal_progress"]}
        assert progress1["Đi Nhật"]["contributed_vnd"] == jp_monthly
        assert progress1["Mua nhà"]["contributed_vnd"] == house_monthly

        # 5. Advance to Period 2
        adv = api_client.post(root + "/sandbox/advance-period").raise_for_status().json()
        assert adv["current_period"] == 2
        assert adv["new_plan_version"] == 2
        plan2_id = adv["new_plan_id"]

        # 6. Simulate 3M ONE_OFF shock ("CK mua ve concert") -> safe_surplus unchanged, period_budget drops 3M
        tx_res = api_client.post(root + "/sandbox/transactions/simulate", json={
            "direction": "OUTFLOW", "amount_vnd": 3_000_000, "memo": "CK mua ve concert",
        }).raise_for_status().json()
        assert tx_res["updated_cashflow"]["safe_surplus_vnd"] == baseline_surplus
        assert tx_res["updated_cashflow"]["one_off_expense_vnd"] == 3_000_000
        assert tx_res["updated_cashflow"]["period_budget_vnd"] == baseline_surplus - 3_000_000

        # Chat asks to protect Japan goal -> proposal protects Japan 100%, adjusts House in Period 2
        chat_shock = api_client.post(root + "/plan/generate", json={
            "raw_text": "Tháng này mình phát sinh thêm 3 triệu tiền chi tiêu. Đừng làm ảnh hưởng mục tiêu đi Nhật nhé.",
            "preview": True,
        }).raise_for_status().json()
        assert chat_shock["status"] == "PREVIEW"
        proposal = chat_shock["installment_proposal"]
        assert proposal is not None
        changes = {c["goal_id"]: c for c in proposal["changes"]}
        assert changes[jp_goal["goal_id"]]["previous_vnd"] == changes[jp_goal["goal_id"]]["proposed_vnd"] == jp_monthly
        assert changes[jp_goal["goal_id"]]["is_protected"] is True
        assert changes[house_goal["goal_id"]]["proposed_vnd"] < house_monthly
        assert changes[house_goal["goal_id"]]["delta_vnd"] < 0
        assert proposal["proposed_total_vnd"] <= proposal["available_now_vnd"] == baseline_surplus - 3_000_000

        # 7. Execute Period 2 with the adjusted proposal
        draft2 = api_client.post(
            f"{root}/plan/{plan2_id}/execution-draft",
            params={"proposal_id": proposal["proposal_id"]},
        ).raise_for_status().json()
        assert draft2["total_vnd"] == proposal["proposed_total_vnd"]
        api_client.post(f"{root}/plan/{plan2_id}/execute", json={
            "draft_id": draft2["draft_id"], "confirm": True,
        }).raise_for_status()

        # 8. Verify 2-way cumulative tracking (Goal Progress & Bucket Breakdowns)
        state2 = api_client.get(root + "/state").raise_for_status().json()
        assert state2["current_period"] == 2
        assert state2["executed_periods"] == 2
        progress2 = {g["title"]: g for g in state2["goal_progress"]}
        assert progress2["Đi Nhật"]["contributed_vnd"] == jp_monthly * 2
        assert progress2["Mua nhà"]["contributed_vnd"] == house_monthly + changes[house_goal["goal_id"]]["proposed_vnd"]

        # Bucket shares must sum to each bucket's ledger balance, and goal buckets must sum to contributed_vnd
        goal_sum_by_bucket = defaultdict(int)
        for gp in state2["goal_progress"]:
            assert sum(b["balance_vnd"] for b in gp["buckets"]) == gp["contributed_vnd"]
            for b in gp["buckets"]:
                goal_sum_by_bucket[b["product_id"]] += b["balance_vnd"]

        for bb in state2["bucket_breakdowns"]:
            assert sum(s["balance_vnd"] for s in bb["goal_shares"]) == bb["total_balance_vnd"]
            if bb["product_id"] in ("QUY_TRAI_PHIEU", "QUY_CAN_BANG", "QUY_CO_PHIEU"):
                assert bb["is_fund_group"] is True
                assert "UBCKNN" in (bb["partner_handoff_note"] or "")
    finally:
        app.dependency_overrides.pop(get_agent, None)


def test_apply_shock_v2_updates_non_protected_goal_only(api_client):
    root = "/api/v1/planner/sessions/shock-v2"
    reviewed_history(api_client, root + "/cashflow/analyze", json={
        "consent_granted": True, "persona_id": "tuan_kiet",
    }).raise_for_status()
    api_client.post(root + "/plan/solve", json={"goals": [
        {"goal_id": "jp", "title": "Đi Nhật", "target_amount_vnd": 50_000_000, "horizon_months": 13, "priority": "HIGH"},
        {"goal_id": "house", "title": "Mua nhà", "target_amount_vnd": 400_000_000, "horizon_months": 60, "priority": "MEDIUM"},
    ], "risk_level": 3}).raise_for_status()

    sim = api_client.post(root + "/sandbox/transactions/simulate", json={
        "direction": "OUTFLOW", "amount_vnd": 3_000_000, "memo": "CK mua ve concert",
    }).raise_for_status().json()
    proposal = sim["installment_proposal"]
    assert proposal is not None

    v2 = api_client.post(root + "/plan/apply-shock-v2", json={
        "proposal_id": proposal["proposal_id"],
    }).raise_for_status().json()
    assert v2["status"] == "READY"
    state = api_client.get(root + "/state").raise_for_status().json()
    assert state["active_plan"]["version"] == 2
    goals = {g["goal_id"]: g for g in state["active_plan"]["goals"]}
    assert goals["jp"]["horizon_months"] == 13
    assert goals["house"]["horizon_months"] > 60


def test_spending_after_contribution_is_reported_and_replan_starts_next_period(api_client):
    root = "/api/v1/planner/sessions/post-contribution"
    reviewed_history(api_client, root + "/cashflow/analyze", json={"consent_granted": True, "persona_id": "tuan_kiet"}).raise_for_status()
    goal = {"goal_id": "trip", "title": "Đi Nhật", "target_amount_vnd": 24_000_000, "horizon_months": 12}
    plan = api_client.post(root + "/plan/solve", json={"goals": [goal], "risk_level": 2}).raise_for_status().json()
    path = f"{root}/plan/{plan['plan_id']}"
    draft = api_client.post(path + "/execution-draft").raise_for_status().json()
    receipt = api_client.post(path + "/execute", json={"draft_id": draft["draft_id"], "confirm": True}).raise_for_status().json()

    expense = 1_000_000
    tx = api_client.post(root + "/sandbox/transactions/simulate", json={
        "direction": "OUTFLOW", "amount_vnd": expense, "memo": "Sửa xe", "one_off": True,
    }).raise_for_status().json()
    assert tx["new_wallet_balance_vnd"] == receipt["new_wallet_balance_vnd"] - expense
    assert tx["installment_proposal"] is None
    state = api_client.get(root + "/state?include_withdrawal_capacity=true").raise_for_status().json()
    assert state["post_contribution_spending_vnd"] == expense
    assert state["period_budget_vnd"] == tx["updated_cashflow"]["period_budget_vnd"]
    assert state["current_period_contributed_vnd"] == draft["total_vnd"]

    revised = api_client.post(root + "/plan/solve", json={
        "goals": [{**goal, "horizon_months": 15}], "risk_level": 2, "expected_active_plan_id": plan["plan_id"],
    }).raise_for_status().json()
    assert api_client.post(f"{root}/plan/{revised['plan_id']}/execution-draft").status_code == 409
    advance = api_client.post(root + "/sandbox/advance-period").raise_for_status().json()
    assert advance["current_period"] == 2
    next_state = api_client.get(root + "/state").raise_for_status().json()
    assert next_state["active_plan"]["goals"][0]["horizon_months"] == 15
    assert next_state["current_period_contributed_vnd"] == next_state["post_contribution_spending_vnd"] == 0
