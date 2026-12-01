"""Saved-money provenance and actual-contribution disclosure regressions."""

from unittest.mock import AsyncMock, Mock

import pytest
from fastapi import Depends

from app.api.routes.planner import get_agent
from app.database.session import get_db
from app.main import app
from app.schemas.planner import AgentMemoryContext, ContextualGoalExtraction, PlanGenerateRequest
from app.services.agent_orchestrator import AgentOrchestrator
from app.services.cashflow_service import CashflowService
from app.services.core_chat_service import CoreChatInput
from app.services.execution_service import ExecutionService
from app.services.memory_store import PlannerMemoryStore
from app.services.portfolio_solver import PortfolioSolver
from app.services.semantic_router import (
    SemanticDecision, SemanticInputReview, choose_semantic_action,
    money_evidence_error, verified_quote,
)


def saved_budget_decision(*, goal_id="car", funding_basis="saved_plan", amount=7_200_000):
    return SemanticDecision(action="build_roadmap", funding_basis=funding_basis,
        arguments=CoreChatInput(tool="build_roadmap", goal_id=goal_id, monthly_budget_vnd=amount))


@pytest.mark.parametrize("goal_id", [None, "car"])
def test_single_goal_saved_planned_money_has_backend_provenance_without_new_quote(goal_id):
    saved = {"planned_monthly_vnd": 7_200_000, "budget_vnd": 10_000_000,
             "goals": [{"goal_id": "car"}]}
    error = money_evidence_error(saved_budget_decision(goal_id=goal_id),
        "Giữ mức góp của bản lưu để mô phỏng các chặng cho xe", {}, saved)
    assert error is None


@pytest.mark.parametrize("variant", ["multi_goal_total", "wrong_goal", "explicit", "available_surplus", "budget_capacity"])
def test_saved_money_exception_does_not_authorize_other_goal_total_or_budget_capacity(variant):
    saved = {"planned_monthly_vnd": 7_200_000, "budget_vnd": 10_000_000,
             "goals": [{"goal_id": "car"}]}
    decision = saved_budget_decision()
    if variant == "multi_goal_total":
        saved["goals"].append({"goal_id": "house"})
    elif variant == "wrong_goal":
        decision = saved_budget_decision(goal_id="house")
    elif variant in ("explicit", "available_surplus"):
        decision = saved_budget_decision(funding_basis=variant)
    else:
        decision = saved_budget_decision(amount=10_000_000)
    assert money_evidence_error(decision, "Giữ mức góp bản lưu", {}, saved) is not None


@pytest.mark.parametrize("wrapper", [('"', '"'), ("“", "”"), ("'", "'")])
def test_verified_quote_accepts_one_balanced_wrapper_around_exact_source(wrapper):
    quote = "chỉ góp 2 triệu mỗi tháng"
    raw = "Tôi chỉ góp 2 triệu mỗi tháng, phần còn lại giữ riêng."
    assert verified_quote(wrapper[0] + quote + wrapper[1], raw) == quote
    assert verified_quote(quote, raw) == quote


@pytest.mark.parametrize("quote,raw", [
    ('"góp 3 triệu mỗi tháng"', "Tôi góp 2 triệu mỗi tháng"),
    ("“chỉ góp 2 triệu mỗi tháng”", "Tôi góp 2 triệu mỗi tháng"),
    ("“góp 2 triệu mỗi tháng\"", "Tôi góp 2 triệu mỗi tháng"),
    ("2 triệu", "Tôi góp 12 triệu mỗi tháng"),
])
def test_verified_quote_rejects_changed_source_or_partial_number_match(quote, raw):
    assert verified_quote(quote, raw) is None


def test_money_evidence_cannot_extract_two_million_from_twelve_million():
    decision = saved_budget_decision(amount=2_000_000, funding_basis="explicit")
    decision = SemanticDecision.model_validate(decision.model_dump() | {
        "evidence": [{"field": "monthly_budget_vnd", "quote": "2 triệu"}],
    })
    assert money_evidence_error(decision, "Tôi góp 12 triệu mỗi tháng", {}) is not None


@pytest.mark.parametrize("amount,quote,raw", [
    (2_000_000, "chuyển 12 triệu", "Tôi muốn chuyển 12 triệu"),
    (2_000_000, "2 triệu", "Tôi muốn chuyển 12 triệu"),
    (5_000_000, "chuyển 6,5 triệu", "Tôi muốn chuyển 6,5 triệu"),
    (5_000_000, "5 triệu", "Tôi muốn chuyển 6,5 triệu"),
])
def test_transaction_money_match_requires_complete_normalized_numeric_token(amount, quote, raw):
    decision = SemanticDecision(action="evaluate_auth", arguments=CoreChatInput(
        tool="evaluate_auth", amount_vnd=amount),
        evidence=[{"field":"amount_vnd", "quote":quote}])
    assert money_evidence_error(decision, raw, {}) is not None


@pytest.mark.asyncio
async def test_production_helper_without_saved_plan_delegates_new_goal_to_planner():
    gateway = Mock(generate_structured=AsyncMock(return_value=SemanticDecision(action="explain_monthly_contribution")))
    result = await choose_semantic_action(gateway,
        PlanGenerateRequest(raw_text="Tôi muốn dành 27 triệu mua máy ảnh sau 20 tháng"),
        AgentMemoryContext(), None, active_plan_state=None, validate_contract=True)
    assert result.action == "delegate_planner"
    assert result.arguments is None
    gateway.generate_structured.assert_awaited_once()


@pytest.fixture
def disclosure_agent():
    gateway = Mock(generate_structured=AsyncMock(side_effect=[
        SemanticDecision(action="delegate_planner"), SemanticInputReview(),
    ]))
    nlp = Mock(analyze=AsyncMock(return_value=ContextualGoalExtraction(intent="ADJUST_PLAN", goals=[{
        "goal_id": "car", "title": "Mua xe", "horizon_months": 24, "changed_fields": ["horizon_months"],
    }])))
    solver = PortfolioSolver()
    solver.solve = Mock(wraps=solver.solve)

    def override(db=Depends(get_db)):
        return AgentOrchestrator(cashflow=CashflowService(db), solver=solver,
            memory=PlannerMemoryStore(db), execution=ExecutionService(db), gateway=gateway,
            nlp=nlp, semantic_routing=True, semantic_contract_checks=True, semantic_narration=False)

    app.dependency_overrides[get_agent] = override
    try:
        yield gateway, nlp, solver
    finally:
        app.dependency_overrides.pop(get_agent, None)


def test_adjustment_discloses_actual_contribution_drop_without_claiming_fixed_actual(
    api_client, disclosure_agent,
):
    gateway, nlp, solver = disclosure_agent
    base = "/api/v1/planner/sessions/saved-actual-disclosure"
    configured = api_client.post(base + "/cashflow/analyze", json={"persona_id": "tuan_kiet", "consent_granted": True})
    assert configured.status_code == 200, configured.text
    saved = api_client.post(base + "/plan/solve", json={"risk_level": 4,
        "monthly_budget_override_vnd": 7_200_000,
        "goals": [
            {"goal_id": "car", "title": "Mua xe", "target_amount_vnd": 45_000_000, "horizon_months": 12},
            {"goal_id": "house", "title": "Mua nhà", "target_amount_vnd": 500_000_000, "horizon_months": 72},
        ]})
    assert saved.status_code == 200, saved.text
    assert saved.json()["budget_vnd"] == saved.json()["planned_monthly_vnd"] == 7_200_000
    before = api_client.get(base + "/state").json()
    response = api_client.post(base + "/plan/generate", json={"preview": True,
        "raw_text": "Lùi hạn mua xe thành 24 tháng, giữ trần ngân sách 7,2 triệu và mức rủi ro như bản lưu. Tôi muốn xem khoản cần góp mới trước."})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "PREVIEW"
    assert body["budget_vnd"] == 7_200_000
    assert body["planned_monthly_vnd"] == 6_750_000
    solver.solve.assert_called_once()
    assert solver.solve.call_args.args[2] == 4
    assert solver.solve.call_args.kwargs["budget_override_vnd"] == 7_200_000
    goals = {goal.goal_id: goal for goal in solver.solve.call_args.args[1]}
    assert goals["car"].horizon_months == 24
    assert goals["house"].horizon_months == 72
    text = body["ai_explanation"]
    assert "thực góp thay đổi từ 7.200.000 VND/tháng" in text
    assert "sang 6.750.000 VND/tháng" in text
    assert "Giữ trần ngân sách không đồng nghĩa giữ nguyên số thực góp" in text
    assert "chưa hỗ trợ khóa khoản thực góp cố định" in text
    assert "đừng xác nhận bản xem thử này" in text
    assert api_client.get(base + "/state").json() == before
    assert gateway.generate_structured.await_count == 2
    nlp.analyze.assert_awaited_once()


def test_explicit_ui_controls_resolve_rejected_budget_and_risk_without_model_restatement(
    api_client, disclosure_agent, db, monkeypatch,
):
    from app.services import core_chat_service
    from app.services.sandbox_adapter import get_planning_config

    gateway, _, _ = disclosure_agent
    sid = "saved-ui-resolves-pending"
    base = "/api/v1/planner/sessions/" + sid
    configured = api_client.post(base + "/cashflow/analyze", json={"persona_id":"tuan_kiet", "consent_granted":True})
    assert configured.status_code == 200, configured.text
    saved = api_client.post(base + "/plan/solve", json={"risk_level":5, "monthly_budget_override_vnd":7_200_000,
        "goals":[{"goal_id":"car", "title":"Mua xe", "target_amount_vnd":45_000_000, "horizon_months":12}]})
    assert saved.status_code == 200, saved.text
    wrong = SemanticDecision(action="build_roadmap", funding_basis="explicit",
        arguments=CoreChatInput(tool="build_roadmap", monthly_budget_vnd=9_000_000, risk_level=5))
    gateway.generate_structured.side_effect = [wrong, wrong,
        SemanticDecision(action="build_roadmap", conversation_mode="continue"), SemanticInputReview()]
    observed = Mock(wraps=core_chat_service.build_roadmap)
    monkeypatch.setattr(core_chat_service, "build_roadmap", observed)
    before = api_client.get(base + "/state").json()
    first = api_client.post(base + "/plan/generate", json={"preview":True,
        "raw_text":"Mô phỏng các chặng cho xe, góp 2 triệu mỗi tháng, mức rủi ro 2."})
    assert first.status_code == 200, first.text
    first = first.json()
    assert first["status"] == "NEEDS_CLARIFICATION"
    observed.assert_not_called()
    pending = get_planning_config(db, sid)["core_chat_pending"]
    assert set(pending["unresolved_fields"]) == {"monthly_budget_vnd", "risk_level"}
    second = api_client.post(base + "/plan/generate", json={"preview":True,
        "raw_text":"Dùng các lựa chọn tôi vừa chọn trên màn hình để tính thử.",
        "clarification_id":first["clarification_id"],
        "monthly_budget_override_vnd":2_000_000, "risk_level":2, "risk_level_explicit":True})
    assert second.status_code == 200, second.text
    assert second.json()["status"] == "PRODUCT_QA"
    observed.assert_called_once()
    core_request = observed.call_args.args[1]
    assert core_request.monthly_budget_vnd == 2_000_000
    assert core_request.risk_level == 2
    assert get_planning_config(db, sid).get("core_chat_pending") is None
    assert api_client.get(base + "/state").json() == before
