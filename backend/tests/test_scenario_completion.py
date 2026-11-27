import pytest

from app.schemas.planner import CashflowAnalyzeRequest, SolverGoal
from app.services.cashflow_service import CashflowService
from app.services.portfolio_solver import PortfolioSolver
from app.services.product_qa_service import prospectus_answer, risk_answer


def test_accelerated_horizon_is_funded_and_minimal(db):
    flow = CashflowService(db).configure("horizon", CashflowAnalyzeRequest(
        persona_id="tuan_kiet", consent_granted=True,
    ))
    solver = PortfolioSolver()
    goal = SolverGoal(goal_id="car", title="Mua xe", target_amount_vnd=45_000_000, horizon_months=12)
    estimate = solver.estimate_accelerated_horizon(flow, [goal], "car", 1_000_000, 2)
    assert 1 <= estimate.months < 12
    _, base = solver.solve_with_details(flow, [goal], 2)
    available = base["car"] + 1_000_000
    required = solver._required(
        goal.model_copy(update={"horizon_months": estimate.months}),
        solver._weights(estimate.months, 2, False),
    )
    assert required <= available
    if estimate.months > 1:
        previous = goal.model_copy(update={"horizon_months": estimate.months - 1})
        assert solver._required(previous, solver._weights(previous.horizon_months, 2, False)) > available


def test_cut_respects_user_budget_cap(db):
    flow = CashflowService(db).configure("budget", CashflowAnalyzeRequest(
        persona_id="tuan_kiet", consent_granted=True,
    ))
    goal = SolverGoal(goal_id="car", title="Mua xe", target_amount_vnd=45_000_000, horizon_months=12)
    with pytest.raises(ValueError):
        PortfolioSolver().estimate_accelerated_horizon(
            flow, [goal], "car", 1_000_000, 2, budget_override_vnd=100_000,
        )


def test_cited_product_answer_and_unknown_source_refusal():
    answer = prospectus_answer("TCBF rút mấy ngày?")
    assert answer.status == "PRODUCT_QA"
    assert len(answer.sources) == 1
    assert "Phí mua lại" not in answer.ai_explanation
    assert all(s.location.startswith("https://") for s in answer.sources)
    assert all(s.effective_on is None for s in answer.sources)
    assert prospectus_answer("Quỹ không có tài liệu") is None


def test_risk_answer_uses_typed_projection_and_keeps_goals(db):
    flow = CashflowService(db).configure("risk", CashflowAnalyzeRequest(
        persona_id="tuan_kiet", consent_granted=True,
    ))
    solver = PortfolioSolver()
    goal = SolverGoal(goal_id="house", title="Mua nhà", target_amount_vnd=500_000_000, horizon_months=72)
    before = goal.model_dump()
    answer = risk_answer(flow, [goal], goal, solver, 2)
    assert "không được bảo đảm" in answer.ai_explanation
    assert answer.sources[0].location == "data/policy_config.yaml"
    assert goal.model_dump() == before


def test_scenario_reference_does_not_select_a_different_goal():
    from app.services.agent_orchestrator import referenced_goals
    car = SolverGoal(goal_id="car", title="Mua xe", target_amount_vnd=45_000_000, horizon_months=12)
    house = SolverGoal(goal_id="house", title="Mua nhà", target_amount_vnd=500_000_000, horizon_months=72)
    assert referenced_goals([car, house], "giỏ mua xe mất tối đa bao nhiêu") == [car]
    assert referenced_goals([car], "giỏ mua nhà mất tối đa bao nhiêu") == []
