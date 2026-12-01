"""HTTP checks for conversational Core tools and explicit assessment confirmation."""

from unittest.mock import AsyncMock, Mock

import pytest
from fastapi import Depends

from app.api.routes.planner import get_agent
from app.database.session import get_db
from app.main import app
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


@pytest.mark.parametrize("tool,text", [
    ("build_roadmap", "Xem lộ trình 3 pha"),
    ("optimize_portfolio", "Tối ưu danh mục"),
])
def test_readonly_planning_tools_use_saved_goal(api_client, core_gateway, tool, text):
    base = "/api/v1/planner/sessions/chat-planning"
    api_client.post(base + "/cashflow/analyze", json={"persona_id": "tuan_kiet", "consent_granted": True}).raise_for_status()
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
    api_client.post(base + "/cashflow/analyze", json={"persona_id": "tuan_kiet", "consent_granted": True}).raise_for_status()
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


@pytest.mark.parametrize("budget", [0, 2_000_000])
def test_spoken_monthly_budget_reaches_core_including_zero(api_client, core_gateway, budget):
    base = "/api/v1/planner/sessions/budget-regression"
    api_client.post(base + "/cashflow/analyze", json={"persona_id": "tuan_kiet", "consent_granted": True}).raise_for_status()
    api_client.post(base + "/plan/solve", json={"goals": [{
        "goal_id": "car", "title": "Mua xe", "target_amount_vnd": 45_000_000, "horizon_months": 12,
    }]}).raise_for_status()
    before = api_client.get(base + "/state").json()
    core_gateway.generate_structured.return_value = CoreChatInput(tool="build_roadmap", monthly_budget_vnd=budget)
    reply = send(api_client, base, "Xem lộ trình với mức góp riêng")
    from app.services.grounding_validator import format_vnd
    assert f"ngân sách {format_vnd(budget)}/tháng" in reply["ai_explanation"]
    assert "chưa đủ tiền" in reply["ai_explanation"]
    assert api_client.get(base + "/state").json() == before
    assert reply["sources"][0]["location"].endswith("roadmap_service.py")


def test_explicit_new_tool_exits_pending_questionnaire(api_client, core_gateway):
    base = "/api/v1/planner/sessions/switch-regression"
    core_gateway.generate_structured.side_effect = [CoreChatInput(tool="assess_risk"), CoreChatInput(tool="assess_emergency_fund")]
    first = send(api_client, base, "Đánh giá rủi ro")
    second = send(api_client, base, "Bỏ qua chuyện đó, giờ tính quỹ khẩn cấp cho tôi", first["clarification_id"])
    assert "thiết yếu" in second["clarification_question"]
    assert "85 triệu" not in second["clarification_question"]
    import json
    payload = json.loads(core_gateway.generate_structured.call_args.kwargs["prompt"])
    assert payload["selected_tool"] == "assess_emergency_fund"
    assert payload["pending_field"] is None


def test_extractor_receives_question_and_choices(api_client, core_gateway):
    base = "/api/v1/planner/sessions/options-regression"
    core_gateway.generate_structured.return_value = CoreChatInput(tool="assess_risk")
    first = send(api_client, base, "Đánh giá rủi ro")
    send(api_client, base, "Tôi giữ nguyên chờ hồi phục", first["clarification_id"])
    import json
    payload = json.loads(core_gateway.generate_structured.call_args.kwargs["prompt"])
    assert "85 triệu" in payload["pending_question"]
    assert "3 · Giữ kế hoạch" in payload["pending_options"]


def test_terms_are_explained_without_running_roadmap(api_client, core_gateway):
    reply = send(api_client, "/api/v1/planner/sessions/terms-regression", "PMT, drawdown và glide path là gì?")
    assert reply["status"] == "PRODUCT_QA"
    assert "góp đều mỗi tháng" in reply["ai_explanation"]
    assert "giảm dần rủi ro" in reply["ai_explanation"]
    core_gateway.generate_structured.assert_not_awaited()


def test_explain_saved_contribution_has_numbers_and_no_mutation(api_client, core_gateway):
    base = "/api/v1/planner/sessions/explain-regression"
    api_client.post(base + "/cashflow/analyze", json={"persona_id": "tuan_kiet", "consent_granted": True}).raise_for_status()
    api_client.post(base + "/plan/solve", json={"goals": [{
        "goal_id": "car", "title": "Mua xe", "target_amount_vnd": 45_000_000, "horizon_months": 12,
    }]}).raise_for_status()
    before = api_client.get(base + "/state").json()
    reply = send(api_client, base, "Tại sao phải góp từng ấy tiền mỗi tháng?")
    assert reply["status"] == "PRODUCT_QA"
    assert "45.000.000" in reply["ai_explanation"]
    assert "12 tháng" in reply["ai_explanation"]
    assert "tổng cần góp" in reply["ai_explanation"]
    assert api_client.get(base + "/state").json() == before
    core_gateway.generate_structured.assert_not_awaited()


@pytest.mark.parametrize("text,expected", [
    ("Toi muon danh gia rui ro", "assess_risk"),
    ("Nếu mất việc tôi cần để riêng bao nhiêu?", "assess_emergency_fund"),
    ("Tôi chấp nhận biến động tới đâu khi đầu tư?", "assess_risk"),
    ("Tiền của tôi qua những giai đoạn nào?", "build_roadmap"),
    ("Chia tiền thế nào để hiệu quả hơn?", "optimize_portfolio"),
    ("Giao dịch này có cần OTP?", "evaluate_auth"),
])
def test_tool_intent_families(text, expected):
    from app.services.core_chat_service import selected_tool
    assert selected_tool(text) == expected


def test_optimization_request_is_not_mistaken_for_terms_question(api_client, core_gateway):
    # The negation applies to jargon, not to running the requested tool.
    base = "/api/v1/planner/sessions/no-jargon-regression"
    core_gateway.generate_structured.return_value = CoreChatInput(tool="optimize_portfolio")
    answer = send(api_client, base, "Tối ưu danh mục, đừng dùng thuật ngữ LP hay Pareto")
    assert answer["status"] == "NEEDS_CLARIFICATION"
    assert "thu chi" in answer["clarification_question"]
    core_gateway.generate_structured.assert_awaited_once()


def test_user_asks_whether_saved_goal_can_be_met(api_client, core_gateway):
    base = "/api/v1/planner/sessions/meaning-regression"
    api_client.post(base + "/cashflow/analyze", json={"persona_id": "tuan_kiet", "consent_granted": True}).raise_for_status()
    api_client.post(base + "/plan/solve", json={"goals": [{"goal_id": "car", "title": "Mua xe", "target_amount_vnd": 45_000_000, "horizon_months": 12}]}).raise_for_status()
    reply = send(api_client, base, "Với kế hoạch này tôi có đủ tiền mua xe đúng hạn không? Đừng chỉ liệt kê số, nói tôi nên làm gì.")
    assert reply["status"] == "PRODUCT_QA"
    assert "Khoản dư đủ" in reply["ai_explanation"]
    core_gateway.generate_structured.assert_not_awaited()
