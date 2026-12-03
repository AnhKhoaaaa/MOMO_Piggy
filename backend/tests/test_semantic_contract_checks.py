"""Production semantic contract gate: correct routing cannot discard user facts."""
from reviewed_history import reviewed_history
import json
from unittest.mock import AsyncMock, Mock
import pytest
from fastapi import Depends
from app.api.routes.planner import get_agent
from app.database.session import get_db
from app.main import app
from app.schemas.planner import ContextualGoalExtraction
from app.services.agent_orchestrator import AgentOrchestrator
from app.services.cashflow_service import CashflowService
from app.services.core_chat_service import CoreChatInput, QUESTIONS
from app.services.execution_service import ExecutionService
from app.services.memory_store import PlannerMemoryStore
from app.services.portfolio_solver import PortfolioSolver
from app.services.semantic_router import SemanticDecision, SemanticInputReview


def accepted(**changes):
    return SemanticInputReview(**changes)


@pytest.fixture
def verified_gateway():
    gateway = Mock(generate_structured=AsyncMock())
    nlp = Mock(analyze=AsyncMock())
    def override(db=Depends(get_db)):
        return AgentOrchestrator(cashflow=CashflowService(db), solver=PortfolioSolver(),
            memory=PlannerMemoryStore(db), execution=ExecutionService(db), gateway=gateway,
            nlp=nlp, semantic_routing=True, semantic_contract_checks=True)
    app.dependency_overrides[get_agent] = override
    yield gateway, nlp
    app.dependency_overrides.pop(get_agent,None)


def configure(client, sid, plan=True):
    base = "/api/v1/planner/sessions/"+sid
    reviewed_history(client, base+"/cashflow/analyze",json={"persona_id":"tuan_kiet","consent_granted":True}).raise_for_status()
    if plan:
        client.post(base+"/plan/solve",json={"goals":[{"goal_id":"car","title":"Mua xe","target_amount_vnd":45_000_000,"horizon_months":12}],"skip_emergency_fund":True}).raise_for_status()
    return base


@pytest.mark.parametrize("mode,expected_field", [("continue", "q3_experience"), ("new", "q1_loss_reaction")])
def test_questionnaire_after_qa_resumes_only_on_semantic_continuation(api_client, db, verified_gateway, mode, expected_field):
    from app.services.sandbox_adapter import get_planning_config
    gateway, _ = verified_gateway
    base = configure(api_client, "questionnaire-qa", False)
    gateway.generate_structured.side_effect = [
        SemanticDecision(action="assess_risk", arguments={"tool": "assess_risk", "q1_loss_reaction": "HOLD_PLAN"}), accepted(),
        SemanticDecision(action="explain_planning_terms", terms=["emergency_fund"]),
        SemanticDecision(action="assess_risk", conversation_mode=mode,
            arguments={"tool": "assess_risk", "q2_return_volatility": "RETURN_6_8_LOSS_5"}), accepted(),
    ]
    first = send(api_client, base, "Nếu lỗ, tôi giữ kế hoạch.")
    qa = send(api_client, base, "Quỹ khẩn cấp là gì?", first["clarification_id"])
    assert qa["status"] == "PRODUCT_QA" and "dự phòng" in qa["ai_explanation"]
    resumed = send(api_client, base, "Quay lại bảng hỏi, tôi chọn lãi 6–8%, có thể âm 5%.")
    assert resumed["status"] == "NEEDS_CLARIFICATION"
    stored = get_planning_config(db, "questionnaire-qa")["core_chat_pending"]
    assert stored["field"] == expected_field
    assert stored["input"]["q1_loss_reaction"] == (3 if mode == "continue" else None)
    packet = json.loads(gateway.generate_structured.call_args_list[3].kwargs["prompt"])
    assert packet["context"]["suspended_core_question"]["input"]["q1_loss_reaction"] == 3
    assert api_client.get(base + "/suitability").json() is None


def send(client,base,text,clarification=None):
    response=client.post(base+"/plan/generate",json={"raw_text":text,"preview":True,"clarification_id":clarification})
    assert response.status_code==200,response.text
    return response.json()


def test_new_expense_is_not_answered_from_unchanged_plan(api_client, verified_gateway):
    gateway,nlp=verified_gateway
    base=configure(api_client,"contract-new-expense")
    before=api_client.get(base+"/state").json()
    gateway.generate_structured.side_effect=[SemanticDecision(action="explain_monthly_contribution"),
        accepted(unhandled_inputs=[{"kind":"CASHFLOW_CHANGE","quote":"chi thêm 3 triệu sửa xe",
            "reason":"Có khoản chi mới cần tính tác động"}])]
    nlp.analyze.return_value=ContextualGoalExtraction(intent="ADJUST_PLAN",shock_expense_vnd=3_000_000)
    answer=send(api_client,base,"Tôi vừa chi thêm 3 triệu sửa xe, kế hoạch ảnh hưởng ra sao?")
    assert answer["status"]=="PREVIEW"
    assert "analyze_cashflow_and_leaks" in answer["trace"]["tools_used"]
    assert "estimate_and_solve_portfolio" in answer["trace"]["tools_used"]
    assert "explain_monthly_contribution" not in answer["trace"]["tools_used"]
    assert api_client.get(base+"/state").json()==before


def test_job_severity_is_repaired_before_ef_calculation(api_client,verified_gateway,monkeypatch):
    from app.services import core_chat_service
    gateway,_=verified_gateway
    base=configure(api_client,"contract-job-severity",False)
    text="Chi thiết yếu 6,5 triệu/tháng, một nguồn lương, tìm việc rất khó, nghĩa vụ cao."
    def decision(job):
        return SemanticDecision(action="assess_emergency_fund",arguments=CoreChatInput(tool="assess_emergency_fund",
            essential_monthly_vnd=6_500_000,income_structure="single",job_search_buffer=job,obligations="high"),
            evidence=[{"field":"essential_monthly_vnd","quote":"Chi thiết yếu 6,5 triệu/tháng"}])
    gateway.generate_structured.side_effect=[decision(2),accepted(parameter_issues=[{
        "field":"job_search_buffer","kind":"UNSUPPORTED","quote":"tìm việc rất khó",
        "reason":"Rất khó phải là mức 3"}]),decision(3),accepted()]
    observed=Mock(wraps=core_chat_service.assess_emergency_fund)
    monkeypatch.setattr(core_chat_service,"assess_emergency_fund",observed)
    answer=send(api_client,base,text)
    assert answer["status"]=="NEEDS_CLARIFICATION"
    assert observed.call_args.args[0].job_search_buffer==3
    assert "rất khó" in answer["clarification_question"]


def test_emotion_is_not_an_investment_action(api_client,verified_gateway):
    gateway,_=verified_gateway
    base=configure(api_client,"contract-emotion",False)
    gateway.generate_structured.side_effect=[SemanticDecision(action="assess_risk",arguments=CoreChatInput(tool="assess_risk",q1_loss_reaction=1)),
        accepted(parameter_issues=[{"field":"q1_loss_reaction","kind":"UNSUPPORTED",
            "quote":"Tài khoản đỏ là tôi mất ngủ","reason":"Mất ngủ không chứng minh rút hết"}]),
        SemanticDecision(action="assess_risk"),accepted()]
    answer=send(api_client,base,"Tài khoản đỏ là tôi mất ngủ, giúp tôi tìm mức đầu tư phù hợp")
    assert "85 triệu" in answer["clarification_question"]


def test_unsupported_fixed_contribution_is_not_silently_changed(api_client,verified_gateway):
    gateway,_=verified_gateway
    base=configure(api_client,"contract-fixed-contribution")
    before=api_client.get(base+"/state").json()
    gateway.generate_structured.side_effect=[SemanticDecision(action="delegate_planner"),
        accepted(unhandled_inputs=[{"kind":"FIXED_ACTUAL_CONTRIBUTION",
            "quote":"tổng thực góp giữ đúng như bản lưu",
            "reason":"Sửa kỳ hạn nhưng buộc giữ actual contribution, công cụ chưa hỗ trợ khóa mức này"}])]
    answer=send(api_client,base,"Chỉ đổi ngày mua xe, tổng thực góp giữ đúng như bản lưu")
    assert answer["status"]=="NEEDS_CLARIFICATION"
    assert "chưa khóa được tổng góp cố định" in answer["clarification_question"]
    assert api_client.get(base+"/state").json()==before


def test_repeated_categorical_rejection_clears_only_rejected_slot_before_core_calculation(
    api_client, verified_gateway, monkeypatch,
):
    """A rejected correction cannot resurrect its previous, now superseded answer."""
    from app.services import core_chat_service

    gateway, _ = verified_gateway
    base = configure(api_client, "contract-repeat-category", False)

    def decision(**answers):
        return SemanticDecision(action="assess_risk", conversation_mode="continue",
            arguments=CoreChatInput(tool="assess_risk", **answers))

    issue = accepted(parameter_issues=[{
        "field": "q2_return_volatility", "kind": "UNSUPPORTED",
        "quote": "chấp nhận âm 15%", "reason": "Âm 15% thuộc lựa chọn 3, không phải 4",
    }])
    gateway.generate_structured.side_effect = [
        decision(q1_loss_reaction=3, q2_return_volatility=2, q3_experience=4), accepted(),
        decision(q2_return_volatility=4), issue,
        decision(q2_return_volatility=4), issue,
        decision(q2_return_volatility=3), accepted(),
    ]
    observed = Mock(wraps=core_chat_service.assess_suitability)
    monkeypatch.setattr(core_chat_service, "assess_suitability", observed)
    first = send(api_client, base, "Tôi chọn 3, 2, 4 cho ba câu đánh giá")
    assert first["quick_options"] == ["Xác nhận lưu đánh giá"]
    observed.reset_mock()
    retry = send(api_client, base, "Sửa câu hai: tôi chấp nhận âm 15%", first["clarification_id"])
    assert retry["status"] == "NEEDS_CLARIFICATION"
    assert retry["clarification_question"] == QUESTIONS["q2_return_volatility"][0]
    assert retry["quick_options"] == QUESTIONS["q2_return_volatility"][1]
    observed.assert_not_called()
    assert api_client.get(base + "/suitability").json() is None
    corrected = send(api_client, base, "Tôi chọn 3 cho câu hai", retry["clarification_id"])
    # The next model call must receive the surviving answers and an empty rejected slot.
    packet = json.loads(gateway.generate_structured.call_args_list[-2].kwargs["prompt"])
    collected = packet["context"]["collected"]
    assert collected["q1_loss_reaction"] == 3
    assert collected["q2_return_volatility"] is None
    assert collected["q3_experience"] == 4
    observed.assert_called_once()
    inputs = observed.call_args.args[0]
    assert (inputs.q1_loss_reaction, inputs.q2_return_volatility, inputs.q3_experience) == (3, 3, 4)
    assert "Điểm rủi ro 10/12" in corrected["clarification_question"]
    assert corrected["quick_options"] == ["Xác nhận lưu đánh giá"]
    assert api_client.get(base + "/suitability").json() is None


def test_corrected_money_equal_to_inherited_slot_is_still_reviewed_and_repaired(
    api_client, verified_gateway, monkeypatch,
):
    """Retaining a previously valid value is wrong after the user replaces it."""
    from app.services import core_chat_service

    gateway, _ = verified_gateway
    base = configure(api_client, "contract-replace-essential", False)
    original = "Chi thiết yếu 6 triệu/tháng, một nguồn lương, tìm việc khó, nghĩa vụ cao."
    correction = "Sửa chi thiết yếu giờ là 8 triệu/tháng"

    def decision(amount, quote=None, **answers):
        return SemanticDecision(action="assess_emergency_fund", conversation_mode="continue",
            arguments=CoreChatInput(tool="assess_emergency_fund", essential_monthly_vnd=amount, **answers),
            evidence=[{"field":"essential_monthly_vnd", "quote":quote}] if quote else [])

    gateway.generate_structured.side_effect = [
        decision(6_000_000, original, income_structure="single", job_search_buffer=2, obligations="high"), accepted(),
        decision(6_000_000), accepted(parameter_issues=[{
            "field":"essential_monthly_vnd", "kind":"OMITTED", "quote":"chi thiết yếu giờ là 8 triệu/tháng",
            "reason":"Người dùng đã thay 6 triệu bằng 8 triệu nhưng arguments vẫn giữ mức cũ",
        }]),
        decision(8_000_000, correction), accepted(),
    ]
    observed = Mock(wraps=core_chat_service.assess_emergency_fund)
    monkeypatch.setattr(core_chat_service, "assess_emergency_fund", observed)
    first = send(api_client, base, original)
    assert first["quick_options"] == ["Xác nhận lưu đánh giá"]
    observed.reset_mock()
    corrected = send(api_client, base, correction, first["clarification_id"])
    observed.assert_called_once()
    inputs = observed.call_args.args[0]
    assert inputs.essential_monthly_vnd == 8_000_000
    assert (inputs.income_structure, inputs.job_search_buffer, inputs.obligations) == ("single", 2, "high")
    assert "8.000.000 VND/tháng" in corrected["clarification_question"]
    assert corrected["quick_options"] == ["Xác nhận lưu đánh giá"]
    assert gateway.generate_structured.await_count == 6
