"""Real HTTP/SQL/Core, scripted meaning. Live language quality is evaluated separately."""
from reviewed_history import reviewed_history
import json
from unittest.mock import AsyncMock, Mock

import pytest
from fastapi import Depends
from sqlalchemy.orm import Session

from app.api.routes.planner import get_agent
from app.database.session import get_db
from app.main import app
from app.schemas.planner import ContextualGoalExtraction, GoalExtractionResult, PendingClarification
from app.services.agent_orchestrator import AgentOrchestrator
from app.services.cashflow_service import CashflowService
from app.services.execution_service import ExecutionService
from app.services.memory_store import PlannerMemoryStore
from app.services.portfolio_solver import PortfolioSolver
from app.services.preview_task_graph import KEY, PreviewTask, PreviewTaskTurn
from app.services.sandbox_adapter import get_planning_config
from app.services.semantic_router import SemanticDecision, PreviewRecalculationReview


@pytest.fixture
def trial_agent():
    observations = []
    controls = {"enabled": True, "fail": False, "contract_checks": False, "nlp_contexts": [], "recalc_has_new_inputs": False, "recalc_actor_stuck": False}

    def override(db=Depends(get_db)):
        gateway, nlp = Mock(), Mock()

        async def semantic(*, prompt, response_model, **kwargs):
            packet = json.loads(prompt)
            text = packet["user_message"]
            if response_model is PreviewRecalculationReview:
                return PreviewRecalculationReview(explicit_current_recalculation=text.startswith("Tính lại"),
                    has_new_goal_or_money_inputs=controls["recalc_has_new_inputs"], request_quote=text)
            assert response_model is SemanticDecision
            observations.append(packet)
            if text.startswith("PMT"):
                return SemanticDecision(action="explain_planning_terms", terms=["pmt"])
            if text == "Hủy nhiệm vụ":
                return SemanticDecision(action="cancel", conversation_mode="continue", preview_task_relation="resume")
            if text == "50 triệu":
                return SemanticDecision(action="clarify", conversation_mode="continue",
                    clarification_question="Bạn muốn chỉnh số tiền cho mục tiêu nào?",
                    clarification_options=["Số tiền mục tiêu", "Mức góp mỗi tháng"])
            if text.startswith("Tính lại"):
                if controls["recalc_actor_stuck"]:
                    return SemanticDecision(action="clarify", clarification_question="Bạn muốn áp dụng 50 triệu cho đâu?")
                return SemanticDecision(action="delegate_planner", preview_task_relation="resume", preview_operation="recalculate")
            return SemanticDecision(action="delegate_planner", preview_task_relation=(
                "replace" if text.startswith("Bỏ xe") else "resume" if packet["context"].get("preview_task") else "unrelated"))

        async def extract(request, *, context):
            controls["nlp_contexts"].append(context)
            text = request.raw_text
            if text.startswith("Bỏ xe"):
                result = GoalExtractionResult(intent="CREATE_PLAN", goals=[{
                    "title": "Mua laptop", "horizon_months": 6,
                }], missing_clarification="Bạn chọn bao nhiêu tiền mua laptop?")
            elif context["active_goals"]:
                goal = context["active_goals"][0]
                return ContextualGoalExtraction(intent="ADJUST_PLAN", goals=[{
                    "title": goal["title"], "goal_id": goal["goal_id"],
                    "horizon_months": 18, "changed_fields": ["horizon_months"],
                }])
            elif text.startswith("Mình muốn mua xe"):
                result = GoalExtractionResult(intent="CREATE_PLAN", goals=[{
                    "title": "Mua xe", "target_amount_vnd": 45_000_000,
                    "horizon_months": 12 if "12 tháng" in text else None,
                }], missing_clarification=None if "12 tháng" in text else "Bạn muốn mua xe sau bao lâu?")
            elif context.get("pending_clarification"):
                old = context["pending_clarification"]["extraction"]["goals"][0]
                result = GoalExtractionResult(intent="CREATE_PLAN", goals=[{
                    **old, "horizon_months": 12,
                }])
            else:
                result = GoalExtractionResult(intent="CREATE_PLAN", goals=[{
                    "title": "Mua xe", "horizon_months": 12,
                }], missing_clarification="Bạn chọn bao nhiêu tiền mua xe?")
            if result.missing_clarification:
                return PendingClarification(status="NEEDS_CLARIFICATION", clarification_id="question-" + str(len(observations)),
                    clarification_question=result.missing_clarification, original_request=request, extraction=result)
            return result

        gateway.generate_structured = AsyncMock(side_effect=semantic)
        nlp.analyze = AsyncMock(side_effect=extract)
        memory = PlannerMemoryStore(db)
        if controls["fail"]:
            memory.save_turn = Mock(side_effect=RuntimeError("transaction test"))
        return AgentOrchestrator(cashflow=CashflowService(db), solver=PortfolioSolver(),
            memory=memory, execution=ExecutionService(db), nlp=nlp, gateway=gateway,
            semantic_routing=True, semantic_contract_checks=controls["contract_checks"], preview_task_graph=controls["enabled"])

    app.dependency_overrides[get_agent] = override
    yield observations, controls
    app.dependency_overrides.pop(get_agent, None)


def setup(client, sid="task-test"):
    base = "/api/v1/planner/sessions/" + sid
    reviewed_history(client, base + "/cashflow/analyze", json={"persona_id": "tuan_kiet", "consent_granted": True}).raise_for_status()
    return base


def test_graph_default_and_explicit_rollback_setting(db, monkeypatch):
    from app.services.llm_gateway import LLMSettings
    monkeypatch.delenv("LLM_PREVIEW_TASK_GRAPH_ENABLED", raising=False)
    assert LLMSettings(_env_file=None).llm_preview_task_graph_enabled is True
    monkeypatch.setenv("LLM_PREVIEW_TASK_GRAPH_ENABLED", "false")
    assert get_agent(db).preview_task_graph is False


def send(client, base, text, **updates):
    return client.post(base + "/plan/generate", params={"apply_changes": "true"},
        json={"raw_text": text, "preview": True, **updates})


@pytest.mark.parametrize("enabled,expected", [(False, "NEEDS_CLARIFICATION"), (True, "PREVIEW")])
def test_pending_survives_message_window_and_agent_reconstruction(api_client, db_engine, trial_agent, enabled, expected):
    observations, controls = trial_agent
    controls["enabled"] = enabled
    base = setup(api_client)
    first = send(api_client, base, "Mình muốn mua xe 45 triệu").json()
    assert first["status"] == "NEEDS_CLARIFICATION"
    for i in range(12):
        assert send(api_client, base, f"PMT là gì? {i}").json()["status"] == "PRODUCT_QA"
    assert api_client.get(base + "/chat").json()["clarification"] is None
    answer = send(api_client, base, "Quay lại mua xe, trong 12 tháng nhé").json()
    assert answer["status"] == expected
    state = api_client.get(base + "/state").json()
    assert state["active_plan"] is None
    if enabled:
        with Session(db_engine) as db:
            task = PreviewTask.model_validate(get_planning_config(db, "task-test")[KEY])
            assert [(g.target_amount_vnd, g.horizon_months) for g in task.goals] == [(45_000_000, 12)]
        assert len(observations[-1]["context"]["messages"]) == 10
        assert observations[-1]["context"]["preview_task"]["pending"]["extraction"]["goals"][0]["target_amount_vnd"] == 45_000_000


def test_edit_preview_preserves_identity_options_and_requires_fresh_review(api_client, db_engine, trial_agent):
    base = setup(api_client)
    first = send(api_client, base, "Mình muốn mua xe 45 triệu trong 12 tháng", risk_level=2,
                 risk_level_explicit=True, monthly_budget_override_vnd=5_000_000).json()
    assert first["status"] == "PREVIEW"
    with Session(db_engine) as db:
        before = PreviewTask.model_validate(get_planning_config(db, "task-test")[KEY])
    restored = api_client.get(base + "/chat").raise_for_status().json()["preview"]
    assert restored["preview_id"] == first["preview_id"]
    assert restored["reviewed_goals"] == first["reviewed_goals"]
    for i in range(8):
        send(api_client, base, f"PMT là gì? {i}").raise_for_status()
    assert api_client.get(base + "/chat").json()["preview"]["preview_id"] == first["preview_id"]
    changed = send(api_client, base, "Đổi hạn thành 18 tháng").json()
    assert changed["status"] == "PREVIEW", changed
    assert changed["preview_id"] != first["preview_id"]
    with Session(db_engine) as db:
        after = PreviewTask.model_validate(get_planning_config(db, "task-test")[KEY])
        assert after.goals[0].goal_id == before.goals[0].goal_id
        assert after.goals[0].target_amount_vnd == 45_000_000
        assert after.goals[0].horizon_months == 18
        assert after.risk_level == 2 and after.budget_vnd == 5_000_000
    stale = send(api_client, base, "Lưu kế hoạch", preview=False, reviewed_preview_id=first["preview_id"])
    assert stale.status_code == 409
    assert api_client.get(base + "/state").json()["active_plan"] is None
    saved = send(api_client, base, "Lưu kế hoạch", preview=False, reviewed_preview_id=changed["preview_id"])
    assert saved.status_code == 200, saved.text
    assert saved.json()["status"] == "READY", saved.text
    with Session(db_engine) as db:
        assert get_planning_config(db, "task-test")[KEY] is None


def test_cancel_and_new_task_cannot_inherit_old_amount(api_client, db_engine, trial_agent):
    base = setup(api_client)
    send(api_client, base, "Mình muốn mua xe 45 triệu").raise_for_status()
    answer = send(api_client, base, "Bỏ xe, lập mục tiêu mua laptop").json()
    assert "laptop" in answer["clarification_question"]
    with Session(db_engine) as db:
        task = PreviewTask.model_validate(get_planning_config(db, "task-test")[KEY])
        assert task.pending.extraction.goals[0].target_amount_vnd is None
        assert not task.goals and task.review is None
    send(api_client, base, "Hủy nhiệm vụ").raise_for_status()
    with Session(db_engine) as db:
        assert get_planning_config(db, "task-test")[KEY] is None
    answer = send(api_client, base, "Quay lại mua xe, trong 12 tháng nhé").json()
    assert answer["status"] == "NEEDS_CLARIFICATION"


def test_session_isolation_and_rollback(api_client, db_engine, trial_agent):
    observations, controls = trial_agent
    base = setup(api_client)
    send(api_client, base, "Mình muốn mua xe 45 triệu").raise_for_status()
    other = setup(api_client, "other-task")
    answer = send(api_client, other, "Quay lại mua xe, trong 12 tháng nhé").json()
    assert answer["status"] == "NEEDS_CLARIFICATION"
    assert not observations[-1]["context"].get("preview_task")
    with Session(db_engine) as db:
        before = get_planning_config(db, "task-test")[KEY]
    controls["fail"] = True
    with pytest.raises(RuntimeError, match="transaction test"):
        send(api_client, base, "Quay lại mua xe, trong 12 tháng nhé")
    with Session(db_engine) as db:
        assert get_planning_config(db, "task-test")[KEY] == before


def test_changed_saved_plan_cannot_resume_stale_draft(db):
    from app.services.sandbox_adapter import SandboxAdapter
    SandboxAdapter(db).ensure_session("stale-task")
    turn = PreviewTaskTurn(db, "stale-task", "old-plan")
    turn.transition("replace")
    turn.persist()
    db.commit()
    reloaded = PreviewTaskTurn(db, "stale-task", "new-plan")
    assert reloaded.transition("resume") is None
    assert reloaded.task is not None  # Stale facts are retained, never silently discarded.
    assert reloaded.transition("select", target_id=reloaded.task.task_id) is not None
    assert reloaded.task.base_plan_id == "new-plan"


def test_competing_task_revision_is_rejected(db_engine):
    from app.services.sandbox_adapter import SandboxAdapter
    from app.services.planner_contracts import PlanVersionConflictError
    with Session(db_engine) as db:
        SandboxAdapter(db).ensure_session("competing-task")
        db.commit()
    with Session(db_engine) as first_db, Session(db_engine) as second_db:
        first = PreviewTaskTurn(first_db, "competing-task", None)
        second = PreviewTaskTurn(second_db, "competing-task", None)
        first.transition("replace")
        second.transition("replace")
        first.persist()
        first_db.commit()
        with pytest.raises(PlanVersionConflictError):
            second.persist()
        second_db.rollback()
        assert get_planning_config(second_db, "competing-task")[KEY]["task_id"] == first.task.task_id


def test_cancel_is_not_overridden_by_pending_contract(api_client, db_engine, trial_agent):
    _, controls = trial_agent
    controls["contract_checks"] = True
    base = setup(api_client)
    pending = send(api_client, base, "Mình muốn mua xe 45 triệu").json()
    answer = send(api_client, base, "Hủy nhiệm vụ", clarification_id=pending["clarification_id"]).json()
    assert answer["status"] == "PRODUCT_QA"
    with Session(db_engine) as db:
        assert get_planning_config(db, "task-test")[KEY] is None


def test_edit_after_semantic_clarification_has_no_stale_clarification_id(api_client, trial_agent):
    base = setup(api_client)
    send(api_client, base, "Mình muốn mua xe 45 triệu trong 12 tháng").raise_for_status()
    pending = send(api_client, base, "50 triệu").json()
    assert pending["status"] == "NEEDS_CLARIFICATION"
    answer = send(api_client, base, "Đổi hạn thành 18 tháng", clarification_id=pending["clarification_id"])
    assert answer.status_code == 200, answer.text
    assert answer.json()["status"] == "PREVIEW"


def test_new_task_with_saved_plan_does_not_inherit_old_target(api_client, db_engine, trial_agent):
    _, controls = trial_agent
    base = setup(api_client)
    preview = send(api_client, base, "Mình muốn mua xe 45 triệu trong 12 tháng").json()
    response = send(api_client, base, "Lưu kế hoạch", preview=False, reviewed_preview_id=preview["preview_id"])
    assert response.status_code == 200, response.text
    saved = response.json()
    assert saved["status"] == "READY"
    pending = send(api_client, base, "Bỏ xe, lập mục tiêu mua laptop").json()
    assert pending["status"] == "NEEDS_CLARIFICATION"
    with Session(db_engine) as db:
        task = PreviewTask.model_validate(get_planning_config(db, "task-test")[KEY])
        assert task.pending.extraction.goals[0].target_amount_vnd is None
    assert api_client.get(base + "/state").json()["active_plan"]["plan_id"] == saved["plan_id"]


def test_starting_saved_plan_edit_retains_saved_goal_context(api_client, trial_agent):
    _, controls = trial_agent
    base = setup(api_client)
    preview = send(api_client, base, "Mình muốn mua xe 45 triệu trong 12 tháng").json()
    saved = send(api_client, base, "Lưu kế hoạch", preview=False, reviewed_preview_id=preview["preview_id"]).json()
    assert saved["status"] == "READY"
    answer = send(api_client, base, "Đổi hạn thành 18 tháng").json()
    assert answer["status"] == "PREVIEW", answer
    assert controls["nlp_contexts"][-1]["active_goals"][0]["target_amount_vnd"] == 45_000_000
    assert api_client.get(base + "/state").json()["active_plan"]["plan_id"] == saved["plan_id"]


@pytest.mark.parametrize("stuck", [False, True])
def test_recalculate_uses_confirmed_values_not_ambiguous_amount(api_client, db_engine, trial_agent, stuck):
    _, controls = trial_agent
    base = setup(api_client)
    initial = send(api_client, base, "Mình muốn mua xe 45 triệu trong 12 tháng").json()
    pending = send(api_client, base, "50 triệu").json()
    assert pending["quick_options"] == ["Số tiền mục tiêu", "Mức góp mỗi tháng"]
    calls = len(controls["nlp_contexts"])
    controls["recalc_actor_stuck"] = stuck
    response = send(api_client, base, "Tính lại kế hoạch", clarification_id=pending["clarification_id"]).json()
    assert response["status"] == "PREVIEW"
    assert "chưa được áp dụng" in response["ai_explanation"]
    assert response["preview_id"] != initial["preview_id"]
    assert len(controls["nlp_contexts"]) == calls
    with Session(db_engine) as db:
        task = PreviewTask.model_validate(get_planning_config(db, "task-test")[KEY])
        assert (task.goals[0].target_amount_vnd, task.goals[0].horizon_months) == (45_000_000, 12)
    assert api_client.get(base + "/state").json()["active_plan"] is None


def test_recalculate_with_new_input_cannot_skip_extraction(api_client, trial_agent):
    _, controls = trial_agent
    base = setup(api_client)
    send(api_client, base, "Mình muốn mua xe 45 triệu trong 12 tháng").raise_for_status()
    controls["recalc_has_new_inputs"] = True
    calls = len(controls["nlp_contexts"])
    response = send(api_client, base, "Tính lại và đổi hạn thành 18 tháng").json()
    assert response["status"] == "PREVIEW"
    assert len(controls["nlp_contexts"]) == calls + 1


@pytest.mark.parametrize("requested", [None, 15_000_000])
def test_preview_keeps_requested_budget_distinct_from_cashflow_cap(api_client, db_engine, trial_agent, requested):
    base = "/api/v1/planner/sessions/task-test"
    # Pin the cap for this test independently of the demo persona's statement.
    api_client.post(base + "/cashflow/analyze", json={"consent_granted": True, "manual_cashflow": {
        "income_stable_vnd": 26_000_000, "expense_fixed_vnd": 9_000_000, "expense_var_avg_vnd": 7_000_000,
    }}).raise_for_status()
    updates = {"monthly_budget_override_vnd": requested} if requested is not None else {}
    send(api_client, base, "Mình muốn mua xe 45 triệu trong 12 tháng", **updates).raise_for_status()
    with Session(db_engine) as db:
        task = PreviewTask.model_validate(get_planning_config(db, "task-test")[KEY])
        assert task.budget_vnd == 10_000_000
        assert task.options_version == 2 and task.requested_budget_vnd == requested
    api_client.post(base + "/cashflow/analyze", json={"consent_granted": True, "manual_cashflow": {
        "income_stable_vnd": 30_000_000, "expense_fixed_vnd": 9_000_000, "expense_var_avg_vnd": 7_000_000,
    }}).raise_for_status()
    response = send(api_client, base, "Đổi hạn thành 18 tháng").json()
    assert response["status"] == "PREVIEW"
    assert response["budget_vnd"] == 14_000_000
    with Session(db_engine) as db:
        task = PreviewTask.model_validate(get_planning_config(db, "task-test")[KEY])
        assert task.requested_budget_vnd == requested
