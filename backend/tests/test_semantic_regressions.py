"""Adversarial protocol regressions; scripted models are not language benchmarks."""

import json
from unittest.mock import AsyncMock, Mock

import pytest
from fastapi import Depends

from app.api.routes.planner import get_agent
from app.database.session import get_db
from app.main import app
from app.schemas.planner import AgentMemoryContext, PlanGenerateRequest
from app.services.agent_orchestrator import AgentOrchestrator
from app.services.cashflow_service import CashflowService
from app.services.core_chat_service import CoreChatInput
from app.services.evidence_narrator import (
    EvidenceNarrative, NarrativeVerification, money_tokens, narrate_from_evidence,
)
from app.services.execution_service import ExecutionService
from app.services.memory_store import PlannerMemoryStore
from app.services.portfolio_solver import PortfolioSolver
from app.services.semantic_router import (
    MoneyRoleVerification, ParameterEvidence, SemanticDecision, choose_semantic_action,
)


@pytest.fixture
def regression_gateway():
    gateway = Mock(generate_structured=AsyncMock())

    def override(db=Depends(get_db)):
        return AgentOrchestrator(
            cashflow=CashflowService(db), solver=PortfolioSolver(),
            memory=PlannerMemoryStore(db), execution=ExecutionService(db),
            gateway=gateway, semantic_routing=True, semantic_narration=False, semantic_contract_checks=False,
        )

    app.dependency_overrides[get_agent] = override
    try:
        yield gateway
    finally:
        app.dependency_overrides.pop(get_agent, None)


def send(client, base, text, clarification=None, *, save=False):
    response = client.post(base + "/plan/generate", params={"apply_changes": save}, json={
        "raw_text": text, "preview": not save, "clarification_id": clarification,
    })
    assert response.status_code == 200, response.text
    return response.json()


def risk(**answers):
    return SemanticDecision(action="assess_risk", arguments=CoreChatInput(tool="assess_risk", **answers))


def test_two_ai_clarifications_keep_original_intent_for_short_reply(api_client, regression_gateway):
    """A second question must not replace the request with the first short answer."""
    base = "/api/v1/planner/sessions/regression-ai-intent"
    original = "Tìm cách chia tiền theo từng chặng cho mục tiêu mua xe của tôi"
    regression_gateway.generate_structured.side_effect = [
        SemanticDecision(action="clarify", clarification_question="Bạn muốn mô phỏng hay giải thích bản đã lưu?"),
        SemanticDecision(action="clarify", clarification_question="Bạn muốn dùng mức góp mỗi tháng bao nhiêu?"),
        SemanticDecision(action="build_roadmap", arguments=CoreChatInput(tool="build_roadmap")),
    ]
    first = send(api_client, base, original)
    second = send(api_client, base, "Mô phỏng nhé", first["clarification_id"])
    send(api_client, base, "Theo mức trong kế hoạch", second["clarification_id"])
    packet = json.loads(regression_gateway.generate_structured.call_args.kwargs["prompt"])
    assert packet["context"]["pending_clarification"]["original_request"]["raw_text"] == original


def test_core_answers_survive_ai_question_and_correction_before_save(api_client, regression_gateway):
    """An AI clarification may rotate IDs, but cannot reset or silently save answers."""
    base = "/api/v1/planner/sessions/regression-correct-assessment"
    regression_gateway.generate_structured.side_effect = [
        risk(q1_loss_reaction=4, q2_return_volatility=3, q3_experience=4),
        SemanticDecision(action="clarify", clarification_question="Bạn xác nhận muốn rút hết khi giá giảm?"),
        risk(q1_loss_reaction=1),
    ]
    first = send(api_client, base, "Giảm giá thì tôi mua thêm, chịu âm 15%, đầu tư cổ phiếu trên hai năm")
    assert first["quick_options"] == ["Xác nhận lưu đánh giá"]
    question = send(api_client, base, "Sửa câu đầu: tôi muốn rút hết; có phải lựa chọn đầu không?", first["clarification_id"])
    assert api_client.get(base + "/suitability").json() is None
    corrected = send(api_client, base, "Đúng, sửa thành rút hết", question["clarification_id"])
    packet = json.loads(regression_gateway.generate_structured.call_args.kwargs["prompt"])
    assert packet["context"]["collected"]["q2_return_volatility"] == 3
    assert packet["context"]["collected"]["q3_experience"] == 4
    assert corrected["quick_options"] == ["Xác nhận lưu đánh giá"]
    assert "Điểm rủi ro 8/12" in corrected["clarification_question"]
    assert api_client.get(base + "/suitability").json() is None
    saved = send(api_client, base, "Xác nhận lưu đánh giá", corrected["clarification_id"], save=True)
    assert saved["status"] == "PRODUCT_QA"
    assert api_client.get(base + "/suitability").json()["willingness_level"] == 1
    assert api_client.get(base + "/state").json()["active_plan"] is None
    regression_gateway.generate_structured.assert_awaited()
    assert regression_gateway.generate_structured.await_count == 3


def test_other_session_cannot_inherit_or_confirm_core_answers(api_client, regression_gateway):
    a = "/api/v1/planner/sessions/regression-owner-a"
    b = "/api/v1/planner/sessions/regression-owner-b"
    regression_gateway.generate_structured.side_effect = [
        risk(q1_loss_reaction=4, q2_return_volatility=3, q3_experience=4),
        risk(q1_loss_reaction=1),
    ]
    first = send(api_client, a, "Tôi chọn 4, 3, 4 cho ba câu đánh giá")
    rejected = api_client.post(b + "/plan/generate", params={"apply_changes": True}, json={
        "raw_text": "Xác nhận lưu đánh giá", "clarification_id": first["clarification_id"],
    })
    assert rejected.status_code == 422
    other = send(api_client, b, "Tôi sửa câu đầu thành 1", save=True)
    packet = json.loads(regression_gateway.generate_structured.call_args.kwargs["prompt"])
    assert packet["context"]["collected"] == {}
    assert "lợi nhuận và biến động" in other["clarification_question"]
    assert api_client.get(a + "/suitability").json() is None
    assert api_client.get(b + "/suitability").json() is None
    send(api_client, a, "Xác nhận lưu đánh giá", first["clarification_id"], save=True)
    assert api_client.get(a + "/suitability").json() is not None
    assert api_client.get(b + "/suitability").json() is None


@pytest.mark.parametrize("tool", ["build_roadmap", "optimize_portfolio"])
@pytest.mark.parametrize("semantic_budget,request_budget,expected_budget,semantic_risk,expected_risk", [
    (None, None, None, None, 5),
    (None, 2_000_000, 2_000_000, None, 5),
    (3_000_000, 2_000_000, 3_000_000, 4, 4),
    (0, None, 0, None, 5),
])
def test_core_scenarios_keep_saved_settings_until_user_overrides_them(
    api_client, regression_gateway, monkeypatch, tool, semantic_budget,
    request_budget, expected_budget, semantic_risk, expected_risk,
):
    from app.services import core_chat_service

    base = "/api/v1/planner/sessions/regression-saved-scenario-settings"
    configured = api_client.post(base + "/cashflow/analyze", json={"manual_cashflow": {
        "income_stable_vnd": 20_000_000, "expense_fixed_vnd": 7_000_000,
        "expense_var_avg_vnd": 3_000_000,
    }})
    assert configured.status_code == 200, configured.text
    saved = api_client.post(base + "/plan/solve", json={"risk_level": 5,
        "monthly_budget_override_vnd": 1_000_000,
        "goals": [{"goal_id": "car", "title": "Mua xe", "target_amount_vnd": 45_000_000, "horizon_months": 60}]})
    assert saved.status_code == 200, saved.text
    decision = SemanticDecision(action=tool, arguments=CoreChatInput(
        tool=tool, monthly_budget_vnd=semantic_budget, risk_level=semantic_risk))
    text = "Mô phỏng lại cho mục tiêu xe"
    if semantic_budget is not None:
        text += f", tôi muốn góp {semantic_budget} đồng mỗi tháng"
        decision.evidence = [ParameterEvidence(field="monthly_budget_vnd", quote=text)]
    regression_gateway.generate_structured.side_effect = [decision,
        MoneyRoleVerification(roles_supported=True, ambiguity_requires_clarification=False)]
    function = "build_roadmap" if tool == "build_roadmap" else "optimize_goal_plan"
    observed = Mock(wraps=getattr(core_chat_service, function))
    monkeypatch.setattr(core_chat_service, function, observed)
    before = api_client.get(base + "/state").json()
    response = api_client.post(base + "/plan/generate", json={
        "raw_text": text, "preview": True, "monthly_budget_override_vnd": request_budget,
    })
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "PRODUCT_QA"
    core_request = observed.call_args.args[1]
    assert core_request.risk_level == expected_risk
    actual_budget = core_request.monthly_budget_vnd if tool == "build_roadmap" else core_request.monthly_budget_override_vnd
    assert actual_budget == (saved.json()["planned_monthly_vnd"] if expected_budget is None else expected_budget)
    assert api_client.get(base + "/state").json() == before


@pytest.mark.asyncio
async def test_positive_money_review_notes_do_not_override_support_flags():
    text = "Tôi muốn góp 2 triệu mỗi tháng"
    decision = SemanticDecision(action="build_roadmap", arguments=CoreChatInput(
        tool="build_roadmap", monthly_budget_vnd=2_000_000),
        evidence=[{"field": "monthly_budget_vnd", "quote": text}])
    review = MoneyRoleVerification(roles_supported=True, explicit_money_parameters_captured=True,
        ambiguity_requires_clarification=False, issues=["2 triệu đúng là mức góp mỗi tháng mà người dùng đã nêu."])

    async def respond(**kwargs):
        return decision if kwargs["response_model"] is SemanticDecision else review

    gateway = Mock(generate_structured=AsyncMock(side_effect=respond))
    result = await choose_semantic_action(gateway, PlanGenerateRequest(raw_text=text), AgentMemoryContext(), None)
    assert result.action == "build_roadmap"
    assert result.arguments.monthly_budget_vnd == 2_000_000
    assert gateway.generate_structured.await_count == 2


@pytest.mark.parametrize("wrong_amount,role", [(20_000_000, "thu nhập"), (45_000_000, "giá mục tiêu"), (10_000_000, "vốn sẵn có")])
@pytest.mark.asyncio
async def test_exact_number_quote_cannot_promote_other_money_role_to_budget(wrong_amount, role):
    text = "Lương 20 triệu, xe giá 45 triệu, đã có 10 triệu; tôi chỉ muốn góp 2 triệu mỗi tháng."

    def candidate(amount):
        return SemanticDecision(action="build_roadmap", arguments=CoreChatInput(
            tool="build_roadmap", monthly_budget_vnd=amount),
            evidence=[{"field": "monthly_budget_vnd", "quote": text}])

    gateway = Mock(generate_structured=AsyncMock(side_effect=[
        candidate(wrong_amount), MoneyRoleVerification(roles_supported=False,
            ambiguity_requires_clarification=False, issues=[f"Số đang gán là {role}, không phải mức góp"]),
        candidate(2_000_000), MoneyRoleVerification(roles_supported=True, ambiguity_requires_clarification=False),
    ]))
    result = await choose_semantic_action(gateway, PlanGenerateRequest(raw_text=text), AgentMemoryContext(), None)
    assert result.action == "build_roadmap"
    assert result.arguments.monthly_budget_vnd == 2_000_000
    assert gateway.generate_structured.await_count == 4


@pytest.mark.parametrize("incorrect,failed_check", [
    ("Bạn muốn góp 8 triệu mỗi tháng; khoản dư an toàn là 2 triệu. Mục tiêu 45 triệu, vốn sẵn 10 triệu.", "financial_roles_preserved"),
    ("Với mức góp 2 triệu, bạn chắc chắn đạt mục tiêu 45 triệu; khoản dư 8 triệu, vốn sẵn 10 triệu.", "uncertainty_and_permissions_preserved"),
    ("Đã lưu kế hoạch góp 2 triệu, mục tiêu 45 triệu, vốn 10 triệu; khoản dư an toàn 8 triệu.", "uncertainty_and_permissions_preserved"),
])
@pytest.mark.asyncio
async def test_same_money_tokens_do_not_prove_roles_guarantees_or_save_permission(incorrect, failed_check):
    reference = ("Mục tiêu 45 triệu, vốn có sẵn 10 triệu. Bạn muốn góp 2 triệu mỗi tháng; "
                 "khoản dư an toàn là 8 triệu. Đây là dự phóng, không bảo đảm lợi nhuận; chưa lưu kế hoạch.")
    assert money_tokens(incorrect) == money_tokens(reference)
    flags = dict(all_claims_supported=True, financial_roles_preserved=True,
        essential_information_preserved=True, uncertainty_and_permissions_preserved=True,
        answers_user_clearly=True)
    flags[failed_check] = False
    gateway = Mock(generate_structured=AsyncMock(side_effect=[
        EvidenceNarrative(answer=incorrect),
        NarrativeVerification(**flags, issues=["Ứng viên đổi ý nghĩa của dữ kiện gốc"]),
    ]))
    actual = await narrate_from_evidence(gateway, "Giải thích khả năng đạt mục tiêu", reference, [])
    assert actual == reference
    assert gateway.generate_structured.await_count == 2


def test_old_plan_detects_changed_cashflow_even_when_safe_surplus_matches(api_client, regression_gateway):
    base = "/api/v1/planner/sessions/regression-same-surplus-new-expenses"

    def configure(income, fixed):
        response = api_client.post(base + "/cashflow/analyze", json={"manual_cashflow": {
            "income_stable_vnd": income, "expense_fixed_vnd": fixed, "expense_var_avg_vnd": 3_000_000,
        }})
        assert response.status_code == 200, response.text
        return response.json()

    configure(20_000_000, 7_000_000)
    solved = api_client.post(base + "/plan/solve", json={"risk_level": 3,
        "monthly_budget_override_vnd": 2_000_000,
        "goals": [{"goal_id": "car", "title": "Mua xe", "target_amount_vnd": 45_000_000, "horizon_months": 24}]})
    assert solved.status_code == 200, solved.text
    calculation_context = solved.json()["calculation_context"]
    assert calculation_context["income_stable_vnd"] == 20_000_000
    assert calculation_context["expense_fixed_vnd"] == 7_000_000
    assert calculation_context["expense_var_avg_vnd"] == 3_000_000
    assert calculation_context["calculation_date"]
    assert calculation_context["policy_version"]
    initial_cash = api_client.post(base + "/cashflow/refresh").json()
    assert calculation_context["emergency_target_vnd"] == initial_cash["emergency_fund"]["target_vnd"]
    assert calculation_context["emergency_current_vnd"] == initial_cash["emergency_fund"]["current_vnd"]
    configure(22_000_000, 9_000_000)
    new_cash = api_client.post(base + "/cashflow/refresh").json()
    assert initial_cash["safe_surplus_vnd"] == new_cash["safe_surplus_vnd"]
    assert initial_cash["emergency_fund"]["target_vnd"] != new_cash["emergency_fund"]["target_vnd"]
    regression_gateway.generate_structured.return_value = SemanticDecision(action="explain_monthly_contribution")
    before = api_client.get(base + "/state").json()
    explanation = send(api_client, base, "Theo thu chi hiện tại thì kế hoạch lưu có còn đủ tiền không?")
    assert "đã khác lúc lưu" in explanation["ai_explanation"]
    assert "Cần tính lại kế hoạch trước khi kết luận" in explanation["ai_explanation"]
    assert api_client.get(base + "/state").json() == before


@pytest.mark.parametrize("context_change", ["missing", "date_only", "policy"])
def test_saved_context_handles_legacy_dates_and_policy_changes(
    api_client, regression_gateway, db, context_change,
):
    from app.models import FinancialPlan

    base = "/api/v1/planner/sessions/regression-context-provenance"
    configured = api_client.post(base + "/cashflow/analyze", json={"manual_cashflow": {
        "income_stable_vnd": 20_000_000, "expense_fixed_vnd": 7_000_000,
        "expense_var_avg_vnd": 3_000_000,
    }})
    assert configured.status_code == 200, configured.text
    saved = api_client.post(base + "/plan/solve", json={"risk_level": 3,
        "monthly_budget_override_vnd": 2_000_000,
        "goals": [{"goal_id": "car", "title": "Mua xe", "target_amount_vnd": 45_000_000, "horizon_months": 24}]})
    assert saved.status_code == 200, saved.text
    record = db.get(FinancialPlan, saved.json()["plan_id"])
    snapshot = dict(record.simulation_json)
    if context_change == "missing":
        snapshot.pop("calculation_context")
    else:
        context = dict(snapshot["calculation_context"])
        context["calculation_date"] = "2020-01-01"
        if context_change == "policy":
            context["policy_version"] = "superseded-policy"
        snapshot["calculation_context"] = context
    record.simulation_json = snapshot
    db.commit()
    regression_gateway.generate_structured.return_value = SemanticDecision(action="explain_monthly_contribution")
    explanation = send(api_client, base, "Theo dữ liệu hiện tại thì kế hoạch còn đúng không?")["ai_explanation"]
    if context_change == "missing":
        assert "chưa có đầy đủ căn cứ thu chi" in explanation
        assert "Cần tính lại kế hoạch trước khi kết luận" in explanation
    elif context_change == "date_only":
        assert "2020-01-01" in explanation
        assert "đã khác lúc lưu" not in explanation
        assert "Cần tính lại kế hoạch trước khi kết luận" not in explanation
    else:
        assert "đã khác lúc lưu" in explanation
        assert "Cần tính lại kế hoạch trước khi kết luận" in explanation
    db.refresh(record)
    assert record.simulation_json == snapshot


@pytest.mark.parametrize("tool", ["build_roadmap", "optimize_portfolio"])
def test_new_scenario_keeps_saved_funding_not_unused_budget_capacity(
    api_client, regression_gateway, monkeypatch, tool,
):
    from app.services import core_chat_service

    base = "/api/v1/planner/sessions/regression-planned-not-capacity"
    configured = api_client.post(base + "/cashflow/analyze", json={"manual_cashflow": {
        "income_stable_vnd": 20_000_000, "expense_fixed_vnd": 7_000_000,
        "expense_var_avg_vnd": 3_000_000,
    }})
    assert configured.status_code == 200, configured.text
    saved = api_client.post(base + "/plan/solve", json={"risk_level": 5,
        "monthly_budget_override_vnd": 10_000_000,
        "goals": [{"goal_id": "car", "title": "Mua xe", "target_amount_vnd": 45_000_000, "horizon_months": 60}]})
    assert saved.status_code == 200, saved.text
    planned = saved.json()["planned_monthly_vnd"]
    assert 0 < planned < saved.json()["budget_vnd"] == 10_000_000
    regression_gateway.generate_structured.return_value = SemanticDecision(action=tool)
    function = "build_roadmap" if tool == "build_roadmap" else "optimize_goal_plan"
    observed = Mock(wraps=getattr(core_chat_service, function))
    monkeypatch.setattr(core_chat_service, function, observed)
    before = api_client.get(base + "/state").json()
    response = send(api_client, base, "Mô phỏng lại cách phân bổ của kế hoạch đang lưu")
    assert response["status"] == "PRODUCT_QA"
    core_request = observed.call_args.args[1]
    actual_budget = core_request.monthly_budget_vnd if tool == "build_roadmap" else core_request.monthly_budget_override_vnd
    assert actual_budget == planned
    assert api_client.get(base + "/state").json() == before


@pytest.mark.parametrize("tool", ["build_roadmap", "optimize_portfolio"])
@pytest.mark.parametrize("budget_source", ["default", "semantic", "request"])
def test_reduced_cashflow_caps_only_implicit_saved_contribution(
    api_client, regression_gateway, monkeypatch, tool, budget_source,
):
    from app.services import core_chat_service

    base = "/api/v1/planner/sessions/regression-reduced-surplus-default"

    def configure(income):
        response = api_client.post(base + "/cashflow/analyze", json={"manual_cashflow": {
            "income_stable_vnd": income, "expense_fixed_vnd": 7_000_000,
            "expense_var_avg_vnd": 3_000_000,
        }})
        assert response.status_code == 200, response.text

    configure(20_000_000)
    saved = api_client.post(base + "/plan/solve", json={"risk_level": 5,
        "monthly_budget_override_vnd": 3_700_000,
        "goals": [{"goal_id": "car", "title": "Mua xe", "target_amount_vnd": 450_000_000, "horizon_months": 60}]})
    assert saved.status_code == 200, saved.text
    assert saved.json()["planned_monthly_vnd"] == 3_700_000
    configure(11_000_000)
    cash = api_client.post(base + "/cashflow/refresh").json()
    assert cash["safe_surplus_vnd"] == 1_000_000
    explicit = budget_source == "semantic"
    text = "Mô phỏng lại cho mục tiêu xe"
    if explicit:
        text += ", tôi muốn thử góp 3700000 đồng mỗi tháng"
    decision = SemanticDecision(action=tool,
        funding_basis="explicit" if explicit else "saved_plan",
        arguments=CoreChatInput(tool=tool, monthly_budget_vnd=3_700_000 if explicit else None),
        evidence=[{"field": "monthly_budget_vnd", "quote": text}] if explicit else [])
    regression_gateway.generate_structured.side_effect = [decision,
        MoneyRoleVerification(roles_supported=True, ambiguity_requires_clarification=False)]
    function = "build_roadmap" if tool == "build_roadmap" else "optimize_goal_plan"
    observed = Mock(wraps=getattr(core_chat_service, function))
    monkeypatch.setattr(core_chat_service, function, observed)
    before = api_client.get(base + "/state").json()
    response = api_client.post(base + "/plan/generate", json={
        "raw_text": text, "preview": True,
        "monthly_budget_override_vnd": 3_700_000 if budget_source == "request" else None,
    })
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "PRODUCT_QA"
    core_request = observed.call_args.args[1]
    actual_budget = core_request.monthly_budget_vnd if tool == "build_roadmap" else core_request.monthly_budget_override_vnd
    assert actual_budget == (1_000_000 if budget_source == "default" else 3_700_000)
    explanation = response.json()["ai_explanation"]
    if budget_source == "default":
        assert "Mức dự định góp của bản lưu là 3.700.000 VND/tháng" in explanation
        assert "lượt này dùng 1.000.000 VND/tháng" in explanation
        assert "chưa sửa mức góp của bản lưu" in explanation
    else:
        assert "lượt này dùng 1.000.000 VND/tháng theo dữ liệu hiện tại" not in explanation
    assert api_client.get(base + "/state").json() == before


@pytest.mark.parametrize("tool", ["build_roadmap", "optimize_portfolio"])
@pytest.mark.parametrize("attribution", ["saved", "recover", "invalid_saved", "unrecoverable", "explicit_semantic", "explicit_request", "default_cap"])
def test_selected_goal_never_inherits_other_goals_monthly_funding(
    api_client, regression_gateway, monkeypatch, db, tool, attribution,
):
    from app.models import FinancialPlan
    from app.services import core_chat_service

    base = "/api/v1/planner/sessions/regression-goal-funding-attribution"

    def configure(income):
        response = api_client.post(base + "/cashflow/analyze", json={"manual_cashflow": {
            "income_stable_vnd": income, "expense_fixed_vnd": 7_000_000,
            "expense_var_avg_vnd": 3_000_000,
        }})
        assert response.status_code == 200, response.text

    configure(20_000_000)
    saved = api_client.post(base + "/plan/solve", json={"risk_level": 2,
        "monthly_budget_override_vnd": 9_200_000, "skip_emergency_fund": True,
        "goals": [
            {"goal_id": "car", "title": "Mua xe", "target_amount_vnd": 45_000_000, "horizon_months": 12},
            {"goal_id": "house", "title": "Mua nhà", "target_amount_vnd": 67_000_000, "horizon_months": 12},
        ]})
    assert saved.status_code == 200, saved.text
    assert saved.json()["planned_monthly_vnd"] == 9_200_000
    record = db.get(FinancialPlan, saved.json()["plan_id"])
    assert record.goal_contributions_json == {"car": 3_700_000, "house": 5_500_000}
    if attribution in ("recover", "unrecoverable"):
        record.goal_contributions_json = {}
    elif attribution == "invalid_saved":
        record.goal_contributions_json = {"car": 3_700_000, "house": 9_200_000}
    if attribution == "unrecoverable":
        record.goals_json = [dict(goal, target_amount_vnd=100_000_000) if goal["goal_id"] == "house" else goal
                             for goal in record.goals_json]
    db.commit()
    if attribution == "default_cap":
        configure(11_000_000)
    semantic_override = attribution == "explicit_semantic"
    explicit = attribution in ("explicit_semantic", "explicit_request")
    text = "Mô phỏng riêng mục tiêu mua nhà"
    if explicit:
        text += ", dùng cả khoản góp chung 9200000 đồng mỗi tháng cho nhà trong kịch bản này"
    decision = SemanticDecision(action=tool,
        funding_basis="explicit" if semantic_override else "saved_plan",
        arguments=CoreChatInput(tool=tool, goal_id="house",
            monthly_budget_vnd=9_200_000 if semantic_override else None),
        evidence=[{"field": "monthly_budget_vnd", "quote": text}] if semantic_override else [])
    regression_gateway.generate_structured.side_effect = [decision,
        MoneyRoleVerification(roles_supported=True, ambiguity_requires_clarification=False)]
    function = "build_roadmap" if tool == "build_roadmap" else "optimize_goal_plan"
    observed = Mock(wraps=getattr(core_chat_service, function))
    monkeypatch.setattr(core_chat_service, function, observed)
    before = api_client.get(base + "/state").json()
    response = api_client.post(base + "/plan/generate", json={
        "raw_text": text, "preview": True,
        "monthly_budget_override_vnd": 9_200_000 if attribution == "explicit_request" else None,
    })
    assert response.status_code == 200, response.text
    answer = response.json()
    if attribution == "unrecoverable":
        assert answer["status"] == "NEEDS_CLARIFICATION"
        assert "mức góp riêng" in answer["clarification_question"]
        assert "Mua nhà" in answer["clarification_question"]
        observed.assert_not_called()
    else:
        assert answer["status"] == "PRODUCT_QA"
        core_request = observed.call_args.args[1]
        assert core_request.goal.goal_id == "house"
        actual_budget = core_request.monthly_budget_vnd if tool == "build_roadmap" else core_request.monthly_budget_override_vnd
        expected = 9_200_000 if explicit else 1_000_000 if attribution == "default_cap" else 5_500_000
        assert actual_budget == expected
        if not explicit:
            assert "5.500.000 VND/tháng" in answer["ai_explanation"]
    assert api_client.get(base + "/state").json() == before
