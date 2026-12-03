"""HTTP integration over real Core services and scripted model decisions."""

from reviewed_history import reviewed_history
import json
from unittest.mock import AsyncMock, Mock

import pytest
from fastapi import Depends
from sqlalchemy import select

from app.api.routes.planner import get_agent
from app.main import app
from app.models import FinancialPlan
from app.schemas.planner import GoalExtractionResult
from app.services.agent_orchestrator import AgentDecision, AgentOrchestrator
from app.services.cashflow_service import CashflowService
from app.services.execution_service import ExecutionService
from app.services.goal_nlp_service import ContextualGoalExtraction
from app.services.llm_gateway import LLMGatewayError
from app.services.memory_store import PlannerMemoryStore
from app.services.portfolio_solver import PortfolioSolver
from app.services.sandbox_adapter import SandboxAdapter


@pytest.fixture
def scripted_agent():
    def build(db):
        gateway, nlp = Mock(), Mock()

        async def extract(request, *, context):
            if context["active_goals"]:
                goal = context["active_goals"][0]
                return ContextualGoalExtraction(intent="ADJUST_PLAN", goals=[{
                    "title": goal["title"], "goal_id": goal["goal_id"],
                    "horizon_months": 24, "changed_fields": ["horizon_months"],
                }])
            return GoalExtractionResult(intent="CREATE_PLAN", goals=[{
                "title": "Mua xe", "target_amount_vnd": 45_000_000, "horizon_months": 12,
            }])

        def choose(*, prompt, **kwargs):
            context = json.loads(prompt)
            names = ["analyze_cashflow_and_leaks", "estimate_and_solve_portfolio", "finish"]
            return AgentDecision(action={"name": names[len(context["observations"])]})

        nlp.analyze = AsyncMock(side_effect=extract)
        gateway.generate_structured = AsyncMock(side_effect=choose)
        return AgentOrchestrator(
            cashflow=CashflowService(db), solver=PortfolioSolver(),
            memory=PlannerMemoryStore(db), execution=ExecutionService(db),
            nlp=nlp, gateway=gateway,
        )

    return build


def test_http_create_preview_apply_draft_execute_reload(api_client, db, scripted_agent):
    from app.database.session import get_db

    def override(db_session=Depends(get_db)):
        return scripted_agent(db_session)

    app.dependency_overrides[get_agent] = override
    base = "/api/v1/planner/sessions/http-flow"
    try:
        assert reviewed_history(api_client, base + "/cashflow/analyze", json={
            "persona_id": "tuan_kiet", "consent_granted": True,
        }).status_code == 200
        SandboxAdapter(db).account("http-flow", "TUI_THAN_TAI").available_balance_vnd = 45_000_000
        db.commit()
        first = api_client.post(base + "/plan/generate", json={"raw_text": "Mua xe 45 củ trong 12 tháng"})
        assert first.status_code == 200, first.text
        trace = first.json()["trace"]
        assert "estimate_and_solve_portfolio" in trace["tools_used"]
        assert trace["policy_version"] and trace["transaction_ids"] == []
        history = api_client.get(base + "/chat").raise_for_status().json()
        assert json.loads(history["messages"][-1]["content"])["trace"] == trace
        original = db.get(FinancialPlan, first.json()["plan_id"])
        goals_v1 = json.loads(json.dumps(original.goals_json))
        for apply, status, version in [(False, "PREVIEW", 1), (True, "READY", 2)]:
            result = api_client.post(base + f"/plan/generate?apply_changes={str(apply).lower()}",
                                     json={"raw_text": "Đổi kỳ hạn thành 24 tháng"})
            assert result.status_code == 200, result.text
            assert result.json()["status"] == status
            assert api_client.get(base + "/state").json()["active_plan"]["version"] == version
        active_id = result.json()["plan_id"]
        draft = api_client.post(base + f"/plan/{active_id}/execution-draft").json()
        before = api_client.get(base + "/state").json()["wallet_balance_vnd"]
        path = base + f"/plan/{active_id}/execute"
        refused = api_client.post(path, json={"draft_id": draft["draft_id"], "confirm": False})
        assert refused.status_code == 422
        receipt = api_client.post(path, json={"draft_id": draft["draft_id"], "confirm": True})
        assert receipt.status_code == 200, receipt.text
        assert receipt.json()["trace"]["transaction_ids"] == [
            tx["transaction_id"] for tx in receipt.json()["transactions"]
        ]
        # HTTP retries return the original receipt and must not debit twice.
        assert api_client.post(path, json={"draft_id": draft["draft_id"], "confirm": True}).json() == receipt.json()
        state = api_client.get(base + "/state").json()
        assert before - state["wallet_balance_vnd"] == draft["total_vnd"]
        assert state["active_plan"]["progress_ratio"] == pytest.approx((draft["total_vnd"] - sum(e["amount_vnd"] for e in draft["extra_allocations"])) / 45_000_000)
        assert state["active_plan"]["goals"][0]["horizon_months"] == 24
        db.expire_all()
        assert db.get(FinancialPlan, original.id).goals_json == goals_v1
        assert not db.get(FinancialPlan, original.id).is_active
    finally:
        app.dependency_overrides.pop(get_agent, None)


def test_web_can_reload_session_suitability(api_client):
    base = "/api/v1/planner"
    profile = base + "/sessions/web-assessment/suitability"
    assert api_client.get(profile).json() is None
    assessed = api_client.post(base + "/suitability/assess", json={
        "session_id": "web-assessment",
        "q1_loss_reaction": 4,
        "q2_return_volatility": 4,
        "q3_experience": 4,
        "horizon_months": 24,
    }).raise_for_status().json()
    assert assessed["willingness_level"] == 5
    assert assessed["final_risk_level"] == 3
    assert api_client.get(profile).raise_for_status().json() == assessed
    assert api_client.get(base + "/sessions/another-session/suitability").json() is None


def test_web_can_refresh_cashflow_and_restore_pending_clarification(api_client, scripted_agent):
    from app.database.session import get_db
    from app.schemas.planner import PendingClarification

    def override(db_session=Depends(get_db)):
        agent = scripted_agent(db_session)
        agent.nlp.analyze = AsyncMock(return_value=PendingClarification(
            status="NEEDS_CLARIFICATION", clarification_id="pending-term",
            clarification_question="Bạn muốn góp trong bao lâu?",
            quick_options=["12 tháng"],
            original_request={"raw_text": "Mua xe 30 triệu"},
            extraction={"intent": "CREATE_PLAN"},
        ))
        return agent

    base = "/api/v1/planner/sessions/web-reload"
    app.dependency_overrides[get_agent] = override
    try:
        initial = api_client.post(base + "/cashflow/analyze", json={"manual_cashflow": {
            "income_stable_vnd": 20_000_000,
            "expense_fixed_vnd": 5_000_000,
            "expense_var_avg_vnd": 3_000_000,
        }}).json()
        assert api_client.post(base + "/cashflow/refresh").json() == initial

        response = api_client.post(base + "/plan/generate", json={"raw_text": "Mua xe 30 triệu", "preview": True})
        response.raise_for_status()
        chat = api_client.get(base + "/chat").json()
        assert chat["clarification"] == response.json()
        assert chat["messages"][0] == {"role": "USER", "content": "Mua xe 30 triệu"}
        assert json.loads(chat["messages"][1]["content"]) == response.json()

        assert api_client.post(base + "/cashflow/analyze", json={"consent_granted": False}).json()["status"] == "MANUAL_CASHFLOW_REQUIRED"
        assert api_client.post(base + "/cashflow/refresh").status_code == 409
    finally:
        app.dependency_overrides.pop(get_agent, None)


@pytest.mark.parametrize("error, status", [
    (TimeoutError(), 504),
    (LLMGatewayError("private provider response"), 503),
])
def test_http_failure_rolls_back_plan_and_chat(api_client, db, scripted_agent, error, status):
    from app.database.session import get_db

    def override(db_session=Depends(get_db)):
        agent = scripted_agent(db_session)
        # Fail after save_plan flushes the version, before the turn can commit.
        agent.memory.save_turn = Mock(side_effect=error)
        return agent

    app.dependency_overrides[get_agent] = override
    base = "/api/v1/planner/sessions/http-failure"
    try:
        reviewed_history(api_client, base + "/cashflow/analyze", json={
            "persona_id": "tuan_kiet", "consent_granted": True,
        }).raise_for_status()
        response = api_client.post(base + "/plan/generate", json={"raw_text": "Mua xe"})
        assert response.status_code == status
        assert "private" not in response.text
        db.expire_all()
        assert db.scalars(select(FinancialPlan).where(
            FinancialPlan.demo_session_id == "http-failure",
        )).all() == []
        assert PlannerMemoryStore(db).load("http-failure").recent_messages == []
    finally:
        app.dependency_overrides.pop(get_agent, None)


def test_http_never_returns_a_fabricated_numeric_explanation(
    api_client, scripted_agent, monkeypatch,
):
    import app.services.agent_orchestrator as module
    from app.database.session import get_db

    def override(db_session=Depends(get_db)):
        return scripted_agent(db_session)

    monkeypatch.setattr(module, "solver_explanation", lambda _: "Bạn chắc chắn nhận 999 tỷ, lãi 75%.")
    app.dependency_overrides[get_agent] = override
    base = "/api/v1/planner/sessions/http-grounding"
    try:
        reviewed_history(api_client, base + "/cashflow/analyze", json={
            "persona_id": "tuan_kiet", "consent_granted": True,
        }).raise_for_status()
        result = api_client.post(base + "/plan/generate", json={"raw_text": "Mua xe 45 củ", "skip_emergency_fund": True})
        assert result.status_code == 200
        body = result.json()
        assert "999" not in body["ai_explanation"]
        assert "75%" not in body["ai_explanation"]
        from app.schemas.planner import SimulationResult
        from app.services.grounding_validator import solver_explanation
        simulation = SimulationResult.model_validate({
            k: v for k, v in body.items() if k not in {"status", "plan_id", "ai_explanation"}
        })
        summary, basis = body["ai_explanation"].split("\n\n", 1)
        assert summary == solver_explanation(simulation)
        assert "hồ sơ mẫu Tuấn Kiệt" in basis
        assert "giả định tham khảo trong kịch bản mô phỏng của Piggy" in basis
        assert "policy_config.yaml" not in basis
    finally:
        app.dependency_overrides.pop(get_agent, None)


def test_manual_cashflow_explanation_names_the_source(api_client):
    base = "/api/v1/planner/sessions/http-manual-basis"
    api_client.post(base + "/cashflow/analyze", json={
        "consent_granted": False,
        "manual_cashflow": {
            "income_stable_vnd": 12_000_000,
            "expense_fixed_vnd": 4_000_000,
            "expense_var_avg_vnd": 2_000_000,
        },
    }).raise_for_status()
    response = api_client.post(base + "/plan/generate", json={
        "raw_text": "Để dành 45 củ mua xe máy trong 1 năm",
    }).raise_for_status().json()
    assert response["status"] == "READY"
    assert response["safe_surplus_vnd"] == 6_000_000
    explanation = response["ai_explanation"]
    assert "Nguồn thu chi là số thu chi bạn nhập" in explanation
    assert "chi biến đổi bạn nhập 2.000.000 VND" in explanation
    assert "hồ sơ mẫu" not in explanation


def test_statement_one_off_only_affects_its_month_and_chat_reconciles(api_client, monkeypatch):
    from datetime import UTC, date, datetime

    today = date(2026, 11, 15)
    monkeypatch.setattr("app.services.cashflow_service.planning_date", lambda: today)
    monkeypatch.setattr(
        "app.services.execution_service.utc_now",
        lambda: datetime.combine(today, datetime.min.time(), UTC),
    )
    base = "/api/v1/planner/sessions/one-off-period"
    statement = ["date,direction,amount_vnd,memo"]
    for month in ("09", "10", "11"):
        statement.extend([
            f"2026-{month}-01,INFLOW,10000000,Luong",
            f"2026-{month}-02,OUTFLOW,5000000,Tien nha",
            f"2026-{month}-03,OUTFLOW,3000000,An uong",
        ])
    statement.append("2026-11-04,OUTFLOW,3000000,Sua xe")
    flow = api_client.post(
        base + "/cashflow/import-csv?consent_granted=true",
        content="\n".join(statement), headers={"Content-Type": "text/csv"},
    ).raise_for_status().json()
    assert flow["safe_surplus_vnd"] == 2_000_000
    assert flow["period_budget_vnd"] == 0
    assert flow["one_off_expense_vnd"] == 3_000_000
    assert flow["expense_var_avg_vnd"] == 3_000_000
    repair = next(item for item in flow["one_off_items"] if item["memo"] == "Sua xe")
    assert repair["one_off"] is True
    for one_off, budget in ((False, 1_000_000), (True, 0)):
        updated = api_client.put(base + "/cashflow/one-off", json={
            "transaction_id": repair["tx_id"], "one_off": one_off,
        }).raise_for_status().json()
        assert updated["period_budget_vnd"] == budget

    plan = api_client.post(base + "/plan/solve", json={"goals": [{
        "goal_id": "car", "title": "Mua xe", "target_amount_vnd": 45_000_000, "horizon_months": 12,
    }]}).raise_for_status().json()
    assert plan["planned_monthly_vnd"] == 2_000_000
    draft = api_client.post(base + f"/plan/{plan['plan_id']}/execution-draft")
    assert draft.status_code == 409
    assert "only 0 VND" in draft.json()["detail"]

    for text, explanation in (
        ("Tôi vừa sửa xe 3 triệu", "chỉ tính một lần"),
        ("Tôi vừa chi 3 triệu", "Hãy cho biết ngày và nội dung"),
    ):
        result = api_client.post(base + "/plan/generate", json={"raw_text": text}).raise_for_status().json()
        assert result["status"] == "PREVIEW"
        assert result["planned_monthly_vnd"] == plan["planned_monthly_vnd"]
        assert result["projection_series"] == plan["projection_series"]
        assert "Chi một lần đã ghi nhận trong tháng là 3.000.000 VND" in result["ai_explanation"]
        assert explanation in result["ai_explanation"]

    today = date(2026, 12, 1)
    refreshed = api_client.post(base + "/cashflow/refresh").raise_for_status().json()
    assert refreshed["safe_surplus_vnd"] == refreshed["period_budget_vnd"] == 2_000_000
    assert refreshed["one_off_expense_vnd"] == 0
    prior_month = api_client.post(base + "/plan/generate", json={
        "raw_text": "Tháng 11 tôi đã sửa xe 3 triệu",
    }).raise_for_status().json()
    assert "Khoản chi thuộc kỳ khác" in prior_month["ai_explanation"]


def test_rule_scenarios_and_citations_use_http_without_extra_inference(api_client, db):
    from app.database.session import get_db

    gateway = Mock()
    gateway.generate_structured = AsyncMock(side_effect=AssertionError("Unnecessary inference"))

    def override(db_session=Depends(get_db)):
        return AgentOrchestrator(
            cashflow=CashflowService(db_session), solver=PortfolioSolver(),
            memory=PlannerMemoryStore(db_session), execution=ExecutionService(db_session),
            gateway=gateway,
        )

    app.dependency_overrides[get_agent] = override
    base = "/api/v1/planner/sessions/rule-scenarios"
    try:
        configured = reviewed_history(api_client, base + "/cashflow/analyze", json={
            "persona_id": "tuan_kiet", "consent_granted": True,
        }).json()
        SandboxAdapter(db).account("rule-scenarios", "TUI_THAN_TAI").available_balance_vnd = 45_000_000
        db.commit()
        original = api_client.post(base + "/plan/solve", json={"goals": [
            {"goal_id": "car", "title": "Mua xe", "target_amount_vnd": 45_000_000, "horizon_months": 12},
            {"goal_id": "house", "title": "Mua nhà", "target_amount_vnd": 500_000_000, "horizon_months": 72},
        ]})
        original.raise_for_status()
        before = db.get(FinancialPlan, original.json()["plan_id"])
        snapshot = json.loads(json.dumps(before.goals_json))
        shock = api_client.post(base + "/plan/generate", json={
            "raw_text": "Tôi lỡ tiêu lố 3 củ, điều chỉnh kế hoạch",
        })
        shock.raise_for_status()
        assert shock.json()["status"] == "PREVIEW"
        assert shock.json()["safe_surplus_vnd"] == configured["safe_surplus_vnd"]
        from app.services.grounding_validator import format_vnd
        expected_period = format_vnd(configured["safe_surplus_vnd"] - 3_000_000)
        assert f"Ngân sách còn lại sau chi dự kiến là {expected_period}" in shock.json()["ai_explanation"]
        cut = api_client.post(base + "/plan/generate?apply_changes=true", json={
            "raw_text": "Nếu mỗi tháng mình cắt bớt 1 triệu tiền mua sắm thì bao lâu mua được xe?",
            "risk_level": 2,
        })
        cut.raise_for_status()
        assert cut.json()["status"] == "PREVIEW"
        assert "giảm chi 1.000.000 VND/tháng" in cut.json()["ai_explanation"]
        explanation = cut.json()["ai_explanation"]
        assert explanation.startswith("Nếu giảm chi")
        assert "dự kiến đạt sau 10 tháng, so với 12 tháng ban đầu" in explanation
        assert "4.700.000 VND/tháng cho riêng mục tiêu này" in explanation
        assert "đề xuất góp tổng cộng 10.000.000 VND/tháng" in explanation
        assert "«Mua xe» cần đạt 45.000.000 VND trong 10 tháng" in explanation
        assert "Piggy phân bổ 4.500.000 VND/tháng" in explanation
        assert "«Mua nhà» cần đạt 500.000.000 VND trong 72 tháng" in explanation
        assert "Piggy phân bổ 5.500.000 VND/tháng" in explanation
        for question in ["TCBF rút tiền mất mấy ngày và phí bán thế nào?",
                         "Nếu chứng khoán sập thì mua nhà mất tối đa bao nhiêu tiền?"]:
            answer = api_client.post(base + "/plan/generate", json={"raw_text": question})
            answer.raise_for_status()
            assert answer.json()["status"] == "PRODUCT_QA"
            assert answer.json()["sources"]
        sale = api_client.post(base + "/plan/generate", json={"raw_text": "Phí bán TCBF là bao nhiêu?"})
        sale.raise_for_status()
        assert sale.json()["status"] == "PRODUCT_QA"
        assert "Phí mua lại" in sale.json()["ai_explanation"]
        assert len(sale.json()["sources"]) == 1

        for question in ["Phí quản lý thường niên của TCBF là bao nhiêu?", "TCBF và DCIP có cùng phí bán không?"]:
            unavailable = api_client.post(base + "/plan/generate", json={"raw_text": question})
            unavailable.raise_for_status()
            assert unavailable.json()["status"] == "PRODUCT_QA_UNAVAILABLE"
            assert "0,5%" not in unavailable.json()["ai_explanation"]

        mixed = api_client.post(base + "/plan/generate", json={
            "raw_text": "TCBF rút tiền mất mấy ngày? Tôi nên mua quỹ TCBF không?",
        })
        mixed.raise_for_status()
        assert mixed.json()["status"] == "OUT_OF_SCOPE_REJECTED"
        db.expire_all()
        assert db.get(FinancialPlan, before.id).goals_json == snapshot
        assert api_client.get(base + "/state").json()["active_plan"]["version"] == 1
        gateway.generate_structured.assert_not_awaited()
    finally:
        app.dependency_overrides.pop(get_agent, None)


@pytest.mark.parametrize(("memo", "label"), [("Shopee", "mua sắm"), ("Grab Food", "ăn uống ngoài")])
def test_chat_attributes_suggested_cut_to_observed_category(api_client, memo, label):
    from app.services.sandbox_adapter import month_start, planning_date

    transactions = []
    for offset in (-2, -1, 0):
        for direction, amount, description in (
            ("INFLOW", 15_000_000, "Luong thang"),
            ("OUTFLOW", 5_000_000, "Tien nha"),
            ("OUTFLOW", 5_000_000, memo),
            ("OUTFLOW", 1_000_000, "Grab Food" if memo == "Shopee" else "Shopee"),
        ):
            transactions.append(dict(date=month_start(planning_date(), offset).isoformat(),
                                     direction=direction, amount_vnd=amount, memo=description))
    base = "/api/v1/planner/sessions/matched-profile"
    api_client.post(base + "/cashflow/analyze", json={
        "consent_granted": True, "override_transactions": transactions,
    }).raise_for_status()
    result = api_client.post(base + "/plan/generate", json={
        "raw_text": "Để dành 65 củ mua xe máy trong 1 năm",
    }).raise_for_status().json()
    assert result["safe_surplus_vnd"] == 4_000_000
    assert f"nhóm {label} trung bình 5.000.000 VND/tháng" in result["ai_explanation"]
    assert label in result["ai_explanation"]
    assert any(option["type"] == "CUT_LEAKS" for option in result["feasibility"]["options"])


def test_allocate_ef_surplus_to_selected_goal_without_llm(api_client, db):
    base = "/api/v1/planner/sessions/ef-surplus-allocate"
    reviewed_history(api_client, base + "/cashflow/analyze", json={
        "persona_id": "tuan_kiet", "consent_granted": True,
    }).raise_for_status()
    SandboxAdapter(db).account("ef-surplus-allocate", "TUI_THAN_TAI").available_balance_vnd = 45_000_000
    db.commit()
    cf = api_client.post(base + "/cashflow/refresh").raise_for_status().json()
    expected_surplus = cf["emergency_fund"]["current_vnd"] - cf["emergency_fund"]["target_vnd"]
    assert expected_surplus > 15_000_000

    goals = [
        {
            "goal_id": "japan",
            "title": "Đi Nhật",
            "target_amount_vnd": 50_000_000,
            "horizon_months": 4,
            "existing_savings_vnd": 0,
            "priority": "HIGH",
            "goal_type": "TRAVEL",
        },
        {
            "goal_id": "house",
            "title": "Mua nhà",
            "target_amount_vnd": 400_000_000,
            "horizon_months": 60,
            "existing_savings_vnd": 0,
            "priority": "MEDIUM",
            "goal_type": "HOUSE",
        },
    ]
    baseline = api_client.post(base + "/plan/solve", json={
        "goals": goals, "risk_level": 4, "preview": True,
    }).raise_for_status().json()

    # 1. Allocate excess EF surplus to Đi Nhật
    res_japan = api_client.post(base + "/plan/allocate-ef-surplus", json={
        "goals": goals,
        "target_goal_id": "japan",
        "risk_level": 4,
        "preview": True,
    }).raise_for_status().json()
    assert res_japan["applied_amount_vnd"] == expected_surplus
    assert res_japan["remaining_ef_surplus_vnd"] == 0
    assert res_japan["target_goal_id"] == "japan"
    updated_japan = {g["goal_id"]: g for g in res_japan["updated_goals"]}
    assert updated_japan["japan"]["existing_savings_vnd"] == expected_surplus
    assert updated_japan["house"]["existing_savings_vnd"] == 0
    assert res_japan["plan"]["status"] == "PREVIEW"
    assert res_japan["plan"]["total_monthly_required_vnd"] < baseline["total_monthly_required_vnd"]
    assert "Đi Nhật" in res_japan["plan"]["ai_explanation"]

    # 2. Allocate to second goal (Mua nhà) instead
    res_house = api_client.post(base + "/plan/allocate-ef-surplus", json={
        "goals": goals,
        "target_goal_id": "house",
        "risk_level": 4,
        "preview": True,
    }).raise_for_status().json()
    updated_house = {g["goal_id"]: g for g in res_house["updated_goals"]}
    assert res_house["applied_amount_vnd"] == expected_surplus
    assert updated_house["japan"]["existing_savings_vnd"] == 0
    assert updated_house["house"]["existing_savings_vnd"] == expected_surplus

    # 3. Capping at goal remaining target leaves unused EF surplus
    small_goal = [{
        "goal_id": "phone",
        "title": "Đổi điện thoại",
        "target_amount_vnd": 10_000_000,
        "horizon_months": 3,
        "existing_savings_vnd": 0,
    }]
    res_capped = api_client.post(base + "/plan/allocate-ef-surplus", json={
        "goals": small_goal,
        "target_goal_id": "phone",
        "risk_level": 3,
        "preview": True,
    }).raise_for_status().json()
    assert res_capped["applied_amount_vnd"] == 10_000_000
    assert res_capped["remaining_ef_surplus_vnd"] == expected_surplus - 10_000_000

    # 4. Partial custom amount via slider (`amount_vnd`)
    res_partial = api_client.post(base + "/plan/allocate-ef-surplus", json={
        "goals": goals,
        "target_goal_id": "japan",
        "amount_vnd": 8_000_000,
        "risk_level": 4,
        "preview": True,
    }).raise_for_status().json()
    updated_partial = {g["goal_id"]: g for g in res_partial["updated_goals"]}
    assert res_partial["applied_amount_vnd"] == 8_000_000
    assert res_partial["remaining_ef_surplus_vnd"] == expected_surplus - 8_000_000
    assert updated_partial["japan"]["existing_savings_vnd"] == 8_000_000

    # 5. Guard against double allocation returns 422
    double_alloc = api_client.post(base + "/plan/allocate-ef-surplus", json={
        "goals": res_japan["updated_goals"],
        "target_goal_id": "house",
        "already_allocated_ef_vnd": expected_surplus,
        "risk_level": 4,
        "preview": True,
    })
    assert double_alloc.status_code == 422
