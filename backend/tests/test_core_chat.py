"""HTTP checks for conversational Core tools and explicit assessment confirmation."""

from reviewed_history import reviewed_history
from unittest.mock import AsyncMock, Mock

import pytest
from fastapi import Depends

from app.api.routes.planner import get_agent
from app.database.session import get_db
from app.main import app
from app.schemas.planner import GoalExtractionResult
from app.services.agent_orchestrator import AgentOrchestrator
from app.services.cashflow_service import CashflowService
from app.services.core_chat_service import CoreChatInput
from app.services.execution_service import ExecutionService
from app.services.memory_store import PlannerMemoryStore
from app.services.portfolio_solver import PortfolioSolver


@pytest.fixture
def core_gateway():
    gateway = Mock()
    gateway.generate_structured = AsyncMock()

    def override(db=Depends(get_db)):
        return AgentOrchestrator(cashflow=CashflowService(db), solver=PortfolioSolver(),
            memory=PlannerMemoryStore(db), execution=ExecutionService(db), gateway=gateway)

    app.dependency_overrides[get_agent] = override
    yield gateway
    app.dependency_overrides.pop(get_agent, None)


def send(client, base, text, clarification=None, save=False):
    result = client.post(base + "/plan/generate?apply_changes=" + str(save).lower(), json={
        "raw_text": text, "preview": not save, "clarification_id": clarification,
    })
    assert result.status_code == 200, result.text
    return result.json()


def test_risk_questions_restore_and_require_explicit_save(api_client, core_gateway):
    base = "/api/v1/planner/sessions/chat-risk"
    core_gateway.generate_structured.side_effect = [
        CoreChatInput(tool="assess_risk"),
        CoreChatInput(tool="assess_risk", q1_loss_reaction=1),
        CoreChatInput(tool="assess_risk", q2_return_volatility=4),
        CoreChatInput(tool="assess_risk", q3_experience=4),
    ]
    reply = send(api_client, base, "Đánh giá khẩu vị rủi ro")
    assert "85 triệu" in reply["clarification_question"]
    assert api_client.get(base + "/chat").json()["clarification"] == reply
    for text in ("1 · Rút hết", "4 · Chấp nhận biến động", "4 · Cổ phiếu"):
        reply = send(api_client, base, text, reply["clarification_id"])
    assert "Mức theo hành vi 1/5" in reply["clarification_question"]
    assert api_client.get(base + "/suitability").json() is None
    reply = send(api_client, base, "Xác nhận lưu đánh giá", reply["clarification_id"])
    assert reply["status"] == "NEEDS_CLARIFICATION"
    assert api_client.get(base + "/suitability").json() is None
    saved = send(api_client, base, "Xác nhận lưu đánh giá", reply["clarification_id"], save=True)
    assert saved["status"] == "PRODUCT_QA"
    assert api_client.get(base + "/suitability").json()["willingness_level"] == 1
    assert core_gateway.generate_structured.await_count == 4


@pytest.mark.parametrize("confirmed", [False, True])
def test_goal_after_risk_preview_is_a_new_turn(api_client, core_gateway, confirmed):
    base = "/api/v1/planner/sessions/risk-to-goals"
    reviewed_history(api_client, base + "/cashflow/analyze", json={
        "persona_id": "thao_vy", "consent_granted": True,
    }).raise_for_status()
    core_gateway.generate_structured.side_effect = [
        CoreChatInput(tool="assess_risk", q1_loss_reaction=2, q2_return_volatility=2, q3_experience=1),
        GoalExtractionResult(intent="CREATE_PLAN", goals=[
            {"title": "Đi Nhật", "target_amount_vnd": 50_000_000, "horizon_months": 12},
            {"title": "Mua nhà", "target_amount_vnd": 400_000_000, "horizon_months": 60},
        ]),
    ]
    pending = send(api_client, base, "Đánh giá khẩu vị rủi ro")
    if confirmed:
        saved = send(api_client, base, "Xác nhận lưu đánh giá", pending["clarification_id"], save=True)
        assert saved["status"] == "PRODUCT_QA"
        assert api_client.get(base + "/chat").json()["clarification"] is None
    answer = send(api_client, base,
        "Mình muốn có 50 triệu đi Nhật vào cuối năm sau và tích lũy 400 triệu trong 5 năm để mua nhà.",
        None if confirmed else pending["clarification_id"])
    assert answer["status"] == "PREVIEW"
    assert [goal["target_amount_vnd"] for goal in answer["goal_projections"] if goal["title"] != "Quỹ khẩn cấp"] == [50_000_000, 400_000_000]
    assert "assess_risk" not in answer["trace"]["tools_used"]
    assert (api_client.get(base + "/suitability").json() is not None) == confirmed


def test_emergency_assessment_matches_core_and_is_session_scoped(api_client, core_gateway):
    base = "/api/v1/planner/sessions/chat-ef"
    api_client.post(base + "/cashflow/analyze", json={"manual_cashflow": {
        "income_stable_vnd": 20_000_000, "expense_fixed_vnd": 5_000_000, "expense_var_avg_vnd": 2_000_000,
    }}).raise_for_status()
    core_gateway.generate_structured.return_value = CoreChatInput(tool="assess_emergency_fund",
        essential_monthly_vnd=5_000_000, income_structure="single", job_search_buffer=1, obligations="medium")
    reply = send(api_client, base, "Tính quỹ khẩn cấp")
    assert api_client.post(base + "/cashflow/refresh").json()["emergency_fund"]["target_vnd"] == 15_000_000
    saved = send(api_client, base, "Xác nhận lưu đánh giá", reply["clarification_id"], save=True)
    assert saved["status"] == "PRODUCT_QA"
    assert api_client.post(base + "/cashflow/refresh").json()["emergency_fund"]["target_vnd"] == 30_000_000
    assert api_client.get("/api/v1/planner/sessions/other/suitability").json() is None


@pytest.mark.parametrize("house_saved", [False, True])
def test_add_car_and_save_reviewed_house_and_car(api_client, core_gateway, house_saved):
    base = "/api/v1/planner/sessions/house-and-car"
    reviewed_history(api_client, base + "/cashflow/analyze", json={
        "persona_id": "tuan_kiet", "consent_granted": True,
    }).raise_for_status()
    house = send(api_client, base, "Mua nhà 400 triệu trong 60 tháng", save=house_saved)
    assert house["status"] == ("READY" if house_saved else "PREVIEW")
    core_gateway.generate_structured.return_value = GoalExtractionResult(
        intent="CREATE_PLAN", goals=[{"title": "Mua xe", "target_amount_vnd": 50_000_000, "horizon_months": 36}],
    )
    added = send(api_client, base, "thêm một mục tiêu mua xe 50tr vào tháng 3 năm sau")
    assert added["status"] == "PREVIEW" and added["preview_id"]
    assert [goal["target_amount_vnd"] for goal in added["goal_projections"]] == [400_000_000, 50_000_000]
    stale = api_client.post(base + "/plan/generate?apply_changes=true", json={
        "raw_text": "Lưu kế hoạch này", "reviewed_preview_id": "old-preview",
    })
    assert stale.status_code == 409
    saved = send(api_client, base, "Hãy lưu 2 kế hoạch này", save=True)
    assert saved["status"] == "READY"
    actual = api_client.get(base + "/state").json()["active_plan"]
    assert [(goal["goal_id"], goal["target_amount_vnd"]) for goal in actual["goals"]] == [
        (goal["goal_id"], goal["target_amount_vnd"]) for goal in added["goal_projections"]
    ]
    assert actual["simulation"]["projection_series"] == added["projection_series"]
    core_gateway.generate_structured.assert_not_awaited()


@pytest.mark.parametrize("tool,text", [
    ("build_roadmap", "Xem lộ trình 3 pha"),
    ("optimize_portfolio", "Kiểm chứng LP tối ưu"),
])
def test_readonly_planning_tools_use_saved_goal(api_client, core_gateway, tool, text):
    base = "/api/v1/planner/sessions/chat-planning"
    reviewed_history(api_client, base + "/cashflow/analyze", json={"persona_id": "tuan_kiet", "consent_granted": True}).raise_for_status()
    api_client.post(base + "/plan/solve", json={"goals": [{
        "goal_id": "car", "title": "Mua xe", "target_amount_vnd": 60_000_000, "horizon_months": 36,
    }]}).raise_for_status()
    before = api_client.get(base + "/state").json()
    core_gateway.generate_structured.return_value = CoreChatInput(tool=tool)
    reply = send(api_client, base, text, save=True)
    assert reply["status"] == "PRODUCT_QA"
    assert "Mua xe" in reply["ai_explanation"]
    assert api_client.get(base + "/state").json() == before


def test_auth_assessment_reads_daily_ledger_without_execution(api_client, core_gateway):
    base = "/api/v1/planner/sessions/chat-auth"
    core_gateway.generate_structured.return_value = CoreChatInput(tool="evaluate_auth",
        amount_vnd=11_000_000, destination_type="FUND_PURCHASE", is_new_device=False)
    reply = send(api_client, base, "Kiểm tra yêu cầu xác thực cho 11 triệu")
    assert reply["status"] == "PRODUCT_QA"
    assert "Cấp 3" in reply["ai_explanation"]
    assert api_client.get(base + "/state").json()["wallet_balance_vnd"] == 0


def test_multiple_goals_require_a_unique_choice(api_client, core_gateway):
    base = "/api/v1/planner/sessions/chat-multi"
    reviewed_history(api_client, base + "/cashflow/analyze", json={"persona_id": "tuan_kiet", "consent_granted": True}).raise_for_status()
    api_client.post(base + "/plan/solve", json={"goals": [
        {"goal_id": "car", "title": "Mua xe", "target_amount_vnd": 20_000_000, "horizon_months": 24},
        {"goal_id": "study", "title": "Đi học", "target_amount_vnd": 30_000_000, "horizon_months": 36},
    ]}).raise_for_status()
    core_gateway.generate_structured.side_effect = [
        CoreChatInput(tool="build_roadmap", goal_id="unknown"),
        CoreChatInput(tool="build_roadmap", goal_id="study"),
    ]
    reply = send(api_client, base, "Xem lộ trình 3 pha")
    assert reply["quick_options"] == ["Mua xe", "Đi học"]
    answer = send(api_client, base, "Đi học", reply["clarification_id"])
    assert answer["status"] == "PRODUCT_QA"
    assert "«Đi học»" in answer["ai_explanation"]
    assert api_client.post("/api/v1/planner/sessions/other/plan/generate", json={
        "raw_text": "Đi học", "clarification_id": reply["clarification_id"],
    }).status_code == 422


def test_missing_cashflow_asks_for_source(api_client, core_gateway):
    core_gateway.generate_structured.return_value = CoreChatInput(tool="assess_emergency_fund",
        essential_monthly_vnd=5_000_000, income_structure="single", job_search_buffer=1, obligations="medium")
    reply = send(api_client, "/api/v1/planner/sessions/no-cash", "Tính quỹ khẩn cấp")
    assert reply["status"] == "NEEDS_CLARIFICATION"
    assert "thu chi" in reply["clarification_question"]
