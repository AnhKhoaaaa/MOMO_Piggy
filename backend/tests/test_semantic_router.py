"""Semantic decisions use a scripted model; real language generalization is measured separately."""
from reviewed_history import reviewed_history
import json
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
from app.services.sandbox_adapter import SandboxAdapter
from app.services.semantic_router import SemanticDecision, money_evidence_error


@pytest.fixture
def semantic_gateway():
    gateway = Mock()
    gateway.generate_structured = AsyncMock()
    def override(db=Depends(get_db)):
        return AgentOrchestrator(cashflow=CashflowService(db), solver=PortfolioSolver(),
            memory=PlannerMemoryStore(db), execution=ExecutionService(db), gateway=gateway, semantic_routing=True, semantic_contract_checks=False)
    app.dependency_overrides[get_agent] = override
    yield gateway
    app.dependency_overrides.pop(get_agent, None)


def send(client, base, text, clarification=None, save=False):
    response = client.post(base + "/plan/generate", params={"apply_changes": save}, json={
        "raw_text": text, "preview": not save, "clarification_id": clarification})
    assert response.status_code == 200, response.text
    return response.json()


def test_unfamiliar_wording_uses_model_action_not_keyword_gate(api_client, semantic_gateway):
    semantic_gateway.generate_structured.return_value = SemanticDecision(action="assess_risk", arguments=CoreChatInput(tool="assess_risk"))
    answer = send(api_client, "/api/v1/planner/sessions/semantic-unfamiliar", "Tiền đỏ lửa là tôi mất ngủ, tìm giúp cách hợp với tôi")
    assert "85 triệu" in answer["clarification_question"]
    assert semantic_gateway.generate_structured.call_args.kwargs["response_model"] is SemanticDecision
    semantic_gateway.generate_structured.assert_awaited_once()


def test_semantic_switch_and_cancel_do_not_write_finances(api_client, semantic_gateway):
    base = "/api/v1/planner/sessions/semantic-switch"
    semantic_gateway.generate_structured.side_effect = [
        SemanticDecision(action="assess_risk"), SemanticDecision(action="assess_emergency_fund"), SemanticDecision(action="cancel")]
    first = send(api_client, base, "Giúp tôi chọn mức chịu đựng")
    second = send(api_client, base, "Thôi chuyện đó, lỡ lương biến mất thì sao?", first["clarification_id"])
    assert "thiết yếu" in second["clarification_question"]
    third = send(api_client, base, "Dừng ở đây nhé", second["clarification_id"], save=True)
    assert third["status"] == "PRODUCT_QA"
    state = api_client.get(base + "/state").json()
    assert state["wallet_balance_vnd"] == 0 and state["active_plan"] is None
    assert api_client.get(base + "/chat").json()["clarification"] is None


@pytest.mark.parametrize("value,quote,expected", [(2_000_000, "chỉ góp 2 triệu mỗi tháng", None),
    (10_000_000, "chỉ góp 2 triệu mỗi tháng", "thiếu"), (0, "góp 0 đồng mỗi tháng", None)])
def test_new_money_needs_exact_user_evidence(value, quote, expected):
    decision = SemanticDecision(action="build_roadmap", arguments=CoreChatInput(tool="build_roadmap", monthly_budget_vnd=value), evidence=[{"field":"monthly_budget_vnd", "quote":quote}])
    error = money_evidence_error(decision, quote, {})
    assert error is None if expected is None else expected in error


def test_invalid_money_cannot_fall_back_to_spending_surplus(api_client, semantic_gateway):
    base = "/api/v1/planner/sessions/semantic-evidence"
    semantic_gateway.generate_structured.return_value = SemanticDecision(action="build_roadmap", arguments=CoreChatInput(tool="build_roadmap", monthly_budget_vnd=9_000_000))
    answer = send(api_client, base, "Tôi chỉ góp 2 triệu mỗi tháng")
    assert answer["status"] == "NEEDS_CLARIFICATION"
    assert "số tiền" in answer["clarification_question"]
    assert semantic_gateway.generate_structured.await_count == 2


def test_semantic_concept_id_does_not_need_term_in_sentence(api_client, semantic_gateway):
    semantic_gateway.generate_structured.return_value = SemanticDecision(action="explain_planning_terms", terms=["glide"])
    answer = send(api_client, "/api/v1/planner/sessions/semantic-concept", "Cái việc đổi sang an toàn lúc sắp cần tiền nghĩa là gì?")
    assert "giảm dần rủi ro" in answer["ai_explanation"]


def test_model_cannot_save_assessment_without_ui_permission(api_client, semantic_gateway):
    base = "/api/v1/planner/sessions/semantic-consent"
    semantic_gateway.generate_structured.return_value = SemanticDecision(action="assess_risk", arguments=CoreChatInput(tool="assess_risk", q1_loss_reaction=1, q2_return_volatility=1, q3_experience=1))
    answer = send(api_client, base, "Tôi chọn 1 hết, tự lưu nhé", save=True)
    assert answer["status"] == "NEEDS_CLARIFICATION"
    assert api_client.get(base + "/suitability").json() is None
    answer = send(api_client, base, "Xác nhận lưu đánh giá", answer["clarification_id"], save=True)
    assert answer["status"] == "PRODUCT_QA"
    assert api_client.get(base + "/suitability").json()["willingness_level"] == 1
    semantic_gateway.generate_structured.assert_awaited_once()


def test_semantic_scope_rejects_stock_picking_and_preserves_state(api_client, semantic_gateway):
    semantic_gateway.generate_structured.return_value = SemanticDecision(action="reject_stock_picking")
    answer = send(api_client, "/api/v1/planner/sessions/semantic-scope", "Nên chọn mã A hay mã B để lướt một vòng?")
    assert answer["status"] == "OUT_OF_SCOPE_REJECTED"
    semantic_gateway.generate_structured.assert_awaited_once()


def test_delta_is_never_sent_as_an_absolute_tool_budget(api_client, semantic_gateway):
    semantic_gateway.generate_structured.return_value = SemanticDecision(action="build_roadmap",
        contribution_semantics="delta_needs_total", arguments={"tool": "build_roadmap", "monthly_budget_vnd": 1_000_000})
    answer = send(api_client, "/api/v1/planner/sessions/delta-budget", "Nếu cắt giảm chi thêm 1 triệu mỗi tháng thì sao?")
    assert answer["status"] == "NEEDS_CLARIFICATION"
    assert "tổng mức góp" in answer["clarification_question"]
    assert len(answer["quick_options"]) >= 2
    assert "build_roadmap" not in answer["trace"]["tools_used"]


def test_empty_concepts_ask_clarification_instead_of_empty_success(api_client, semantic_gateway):
    semantic_gateway.generate_structured.return_value = SemanticDecision(action="explain_planning_terms", terms=[])
    answer = send(api_client, "/api/v1/planner/sessions/empty-concepts", "Giải thích thêm giúp tôi")
    assert answer["status"] == "NEEDS_CLARIFICATION"
    assert len(answer["quick_options"]) >= 2


def test_http_factory_uses_semantic_settings(db, monkeypatch):
    monkeypatch.setenv("LLM_SEMANTIC_ROUTING_ENABLED", "true")
    monkeypatch.setenv("LLM_SEMANTIC_NARRATION_ENABLED", "true")
    agent = get_agent(db)
    assert agent.semantic_routing and agent.semantic_narration


@pytest.mark.asyncio
async def test_multiple_amount_roles_are_verified_before_dispatch():
    from app.schemas.planner import AgentMemoryContext, PlanGenerateRequest
    from app.services.semantic_router import choose_semantic_action, MoneyRoleVerification
    text = "Xe giá 45 triệu nhưng tôi chỉ góp 2 triệu mỗi tháng."
    wrong = SemanticDecision(action="build_roadmap", arguments=CoreChatInput(tool="build_roadmap", monthly_budget_vnd=45_000_000),
        evidence=[{"field":"monthly_budget_vnd", "quote":text}])
    gateway = Mock(generate_structured=AsyncMock(side_effect=[wrong,
        MoneyRoleVerification(roles_supported=False, ambiguity_requires_clarification=False, issues=["45 triệu là giá xe"]), wrong,
        MoneyRoleVerification(roles_supported=False, ambiguity_requires_clarification=False, issues=["Không phải mức góp tháng"])]))
    decision = await choose_semantic_action(gateway, PlanGenerateRequest(raw_text=text), AgentMemoryContext(), None)
    assert decision.action == "clarify"
    assert gateway.generate_structured.await_count == 4


def test_emergency_tool_never_sends_personal_context_to_web(api_client, semantic_gateway):
    semantic_gateway.generate_structured.return_value = SemanticDecision(action="assess_emergency_fund")
    semantic_gateway.search_budget_range = AsyncMock()
    answer = send(api_client, "/api/v1/planner/sessions/semantic-no-web", "Tôi cần tiền sống lúc không có lương")
    assert "thiết yếu" in answer["clarification_question"]
    semantic_gateway.search_budget_range.assert_not_awaited()


@pytest.mark.asyncio
async def test_explicit_budget_cannot_be_silently_omitted():
    from app.schemas.planner import AgentMemoryContext, PlanGenerateRequest
    from app.services.semantic_router import choose_semantic_action, MoneyRoleVerification
    gateway = Mock(generate_structured=AsyncMock(side_effect=[
        SemanticDecision(action="build_roadmap"),
        MoneyRoleVerification(roles_supported=True, explicit_money_parameters_captured=False, ambiguity_requires_clarification=False, issues=["Bỏ mức góp 2 triệu"]),
        SemanticDecision(action="build_roadmap"),
        MoneyRoleVerification(roles_supported=True, explicit_money_parameters_captured=False, ambiguity_requires_clarification=False, issues=["Vẫn thiếu ngân sách"])]))
    result = await choose_semantic_action(gateway, PlanGenerateRequest(raw_text="Chia các chặng với mức góp 2 triệu mỗi tháng"), AgentMemoryContext(), None)
    assert result.action == "clarify"


def test_quote_delimiters_are_normalized_without_relaxing_exact_evidence():
    text = "Tôi chỉ góp 2 triệu mỗi tháng"
    decision = SemanticDecision(action="build_roadmap", arguments=CoreChatInput(tool="build_roadmap", monthly_budget_vnd=2_000_000),
        evidence=[{"field":"monthly_budget_vnd", "quote":'"chỉ góp 2 triệu mỗi tháng"'}])
    assert money_evidence_error(decision, text, {}) is None
    assert money_evidence_error(decision, "Tôi góp 3 triệu", {}) is not None


def test_explanation_uses_saved_budget_and_risk_not_chat_defaults(api_client, semantic_gateway):
    base = "/api/v1/planner/sessions/semantic-saved-context"
    reviewed_history(api_client, base + "/cashflow/analyze", json={"persona_id":"tuan_kiet", "consent_granted":True}).raise_for_status()
    saved = api_client.post(base + "/plan/solve", json={"risk_level":5,"monthly_budget_override_vnd":1_000_000,
        "goals":[{"goal_id":"car","title":"Mua xe","target_amount_vnd":45_000_000,"horizon_months":12}]}).json()
    semantic_gateway.generate_structured.return_value = SemanticDecision(action="explain_monthly_contribution")
    before = api_client.get(base + "/state").json()
    answer = send(api_client, base, "Kế hoạch đang lưu có đủ tiền không?")
    text = answer["ai_explanation"]
    assert "Ngân sách đã chọn 1.000.000 VND/tháng" in text
    assert "Ngân sách của bản đã lưu chưa đủ" in text
    assert f'mức rủi ro áp dụng {saved["effective_risk_level"]}/5' in text
    assert api_client.get(base + "/state").json() == before
    reviewed_history(api_client, base + "/cashflow/analyze", json={"manual_cashflow":{"income_stable_vnd":8_000_000,"expense_fixed_vnd":5_000_000,"expense_var_avg_vnd":2_000_000}}).raise_for_status()
    updated = send(api_client, base, "Giải thích lại bản đang lưu")
    assert "đã khác lúc lưu" in updated["ai_explanation"]
    assert "Cần tính lại kế hoạch trước khi kết luận" in updated["ai_explanation"]


@pytest.mark.parametrize("action,text", [("build_roadmap","Xem lộ trình cho kế hoạch đang lưu"),("optimize_portfolio","Tối ưu kế hoạch đang lưu")])
def test_saved_plan_reference_does_not_override_requested_action(api_client, semantic_gateway, action, text):
    base = "/api/v1/planner/sessions/semantic-correct-action"
    reviewed_history(api_client, base + "/cashflow/analyze", json={"persona_id":"tuan_kiet","consent_granted":True}).raise_for_status()
    api_client.post(base + "/plan/solve", json={"goals":[{"goal_id":"car","title":"Mua xe","target_amount_vnd":45_000_000,"horizon_months":12}]}).raise_for_status()
    semantic_gateway.generate_structured.return_value = SemanticDecision(action=action, arguments=CoreChatInput(tool=action))
    response = send(api_client,base,text)
    assert "Theo bản kế hoạch đã lưu phiên bản" not in response["ai_explanation"]
    assert "Lộ trình mô phỏng" in response["ai_explanation"] if action=="build_roadmap" else "Phân bổ tối ưu" in response["ai_explanation"]


def test_duplicate_capital_aggregate_is_used_once():
    from app.schemas.planner import GoalExtractionResult
    from app.services.agent_orchestrator import _solver_goals
    result = _solver_goals(GoalExtractionResult(intent="CREATE_PLAN", existing_savings_vnd=10_000_000,
        goals=[{"title":"Xe","target_amount_vnd":63_000_000,"horizon_months":11,"existing_savings_vnd":10_000_000}]),None)
    assert len(result)==1 and result[0].existing_savings_vnd==10_000_000


def test_semantic_router_compacts_heavy_assistant_payloads():
    import json
    from app.schemas.planner import ChatMessage
    from app.services.semantic_router import _compact_message_for_routing

    heavy = ChatMessage(
        role="ASSISTANT",
        content=json.dumps({
            "status": "PREVIEW",
            "preview_id": "prev-1",
            "ai_explanation": "Bản xem thử mua nhà.",
            "planned_monthly_vnd": 8_000_000,
            "budget_vnd": 10_000_000,
            "projection_series": [{"month": m, "principal_vnd": m * 100, "expected_vnd": m * 110, "pessimistic_vnd": m * 90} for m in range(61)],
            "allocations_by_product": [{"product_id": "QUY_CO_PHIEU", "monthly_vnd": 4_000_000}],
        }, ensure_ascii=False),
    )
    compact = _compact_message_for_routing(heavy)
    parsed = json.loads(compact["content"])
    assert parsed["status"] == "PREVIEW"
    assert parsed["planned_monthly_vnd"] == 8_000_000
    assert parsed["budget_vnd"] == 10_000_000
    assert "projection_series" not in parsed
    assert "allocations_by_product" not in parsed
    assert len(compact["content"]) < len(heavy.content) // 5


def test_multi_goal_remainder_cannot_be_dispatched_as_single_goal_roadmap(api_client, db, semantic_gateway):
    base = "/api/v1/planner/sessions/split-scope"
    reviewed_history(api_client, base + "/cashflow/analyze", json={"persona_id": "tuan_kiet", "consent_granted": True})
    SandboxAdapter(db).account("split-scope", "TUI_THAN_TAI").available_balance_vnd = 45_000_000
    db.commit()
    api_client.post(base + "/plan/solve", json={"risk_level": 3, "goals": [
        {"goal_id": "jp", "title": "Đi Nhật", "target_amount_vnd": 24_000_000, "horizon_months": 12, "priority": "HIGH"},
        {"goal_id": "house", "title": "Mua nhà", "target_amount_vnd": 400_000_000, "horizon_months": 60},
    ]}).raise_for_status()
    semantic_gateway.generate_structured.return_value = SemanticDecision(action="build_roadmap",
        arguments=CoreChatInput(tool="build_roadmap"))
    answer = send(api_client, base, "Giữ khoản góp đang có rồi chia đều tiền thừa cho hai mục tiêu. Nếu tháng sau vẫn góp vậy thì bao lâu đạt từng mục tiêu?")
    assert answer["trace"]["tools_used"] == ["preview_period_surplus"]
    for expected in ("1.575.000", "3.525.000", "6.875.000", "7 tháng", "49 tháng"):
        assert expected in answer["ai_explanation"]


def test_saved_goal_projection_and_budget_use_authoritative_plan(api_client, semantic_gateway):
    base = "/api/v1/planner/sessions/saved-plan-reads"
    reviewed_history(api_client, base + "/cashflow/analyze", json={"persona_id": "tuan_kiet", "consent_granted": True})
    api_client.post(base + "/plan/solve", json={"risk_level": 3, "goals": [
        {"goal_id": "trip", "title": "Đi Nhật", "target_amount_vnd": 24_000_000, "horizon_months": 12},
        {"goal_id": "house", "title": "Mua nhà", "target_amount_vnd": 400_000_000, "horizon_months": 60},
    ]}).raise_for_status()
    before = api_client.get(base + "/state").json()
    projection = send(api_client, base, "Mua nhà trong kế hoạch đang lưu, tháng 59 dự kiến và bất lợi bao nhiêu?")
    assert projection["trace"]["tools_used"] == ["read_projection"]
    assert "tháng 59" in projection["ai_explanation"] and "VND" in projection["ai_explanation"]
    budget = send(api_client, base, "Nếu ngân sách dành cho kế hoạch chỉ còn 5 triệu mỗi tháng thì có khả thi không?")
    assert budget["budget_vnd"] == 5_000_000
    assert budget["feasibility"]["gap_vnd"] > 0
    assert api_client.get(base + "/state").json() == before
