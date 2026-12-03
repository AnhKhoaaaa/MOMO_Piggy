"""Tests for Phase 2: Goal x Bucket breakdown, 3-option tradeoffs, and numeric grounding."""

from collections import defaultdict
from datetime import date

from app.schemas.planner import CashflowAnalyzeRequest, SolverGoal
from app.services.cashflow_service import CashflowService
from app.services.grounding_validator import (
    allowed_simulation_numbers,
    deterministic_tradeoff_explanations,
    verify_numeric_tokens,
)
from app.services.portfolio_solver import PortfolioSolver


def test_goal_allocations_match_product_and_total_invariants(db):
    cf = CashflowService(db, today=date(2026, 11, 26)).configure(
        "matrix-check", CashflowAnalyzeRequest(persona_id="tuan_kiet", consent_granted=True)
    )
    goals = [
        SolverGoal(goal_id="jp", title="Đi Nhật", target_amount_vnd=50_000_000, horizon_months=13),
        SolverGoal(goal_id="house", title="Mua nhà", target_amount_vnd=400_000_000, horizon_months=60),
    ]
    sim, contributions = PortfolioSolver().solve_with_details(cf, goals, 3, skip_ef=True)

    assert len(sim.goal_allocations) == 2
    assert sum(item.planned_monthly_vnd for item in sim.goal_allocations) == sim.planned_monthly_vnd

    by_product = defaultdict(int)
    for item in sim.goal_allocations:
        assert item.planned_monthly_vnd == contributions[item.goal_id]
        assert sum(bucket.monthly_vnd for bucket in item.buckets) == item.planned_monthly_vnd
        for bucket in item.buckets:
            by_product[bucket.product_id] += bucket.monthly_vnd

    expected_products = {p.product_id: p.monthly_vnd for p in sim.allocations_by_product}
    assert dict(by_product) == expected_products


def test_over_budget_multigoal_produces_three_diverse_tradeoffs_with_pros_cons(db):
    cf = CashflowService(db, today=date(2026, 11, 26)).configure(
        "tradeoff-check", CashflowAnalyzeRequest(persona_id="thao_vy", consent_granted=True)
    )
    goals = [
        SolverGoal(goal_id="jp", title="Đi Nhật", target_amount_vnd=50_000_000, horizon_months=13),
        SolverGoal(goal_id="house", title="Mua nhà", target_amount_vnd=400_000_000, horizon_months=60),
    ]
    sim = PortfolioSolver().solve(cf, goals, 3, skip_ef=True)
    assert sim.feasibility.status == "OVER_BUDGET"
    assert len(sim.feasibility.options) >= 3

    explanations = deterministic_tradeoff_explanations(sim, goals)
    assert len(explanations) == 3
    assert len({item.option_type for item in explanations}) >= 2
    for item in explanations:
        assert 0 <= item.option_index < len(sim.feasibility.options)
        assert item.option_type == sim.feasibility.options[item.option_index].type
        assert len(item.pros) >= 1 and len(item.cons) >= 1


def test_verify_numeric_tokens_accepts_solver_facts_and_rejects_hallucinations(db):
    cf = CashflowService(db, today=date(2026, 11, 26)).configure(
        "verify-num", CashflowAnalyzeRequest(persona_id="thao_vy", consent_granted=True)
    )
    goals = [
        SolverGoal(goal_id="jp", title="Đi Nhật", target_amount_vnd=50_000_000, horizon_months=13),
        SolverGoal(goal_id="house", title="Mua nhà", target_amount_vnd=400_000_000, horizon_months=60),
    ]
    sim = PortfolioSolver().solve(cf, goals, 3, skip_ef=True)
    allowed = allowed_simulation_numbers(sim, goals)

    assert verify_numeric_tokens("Mục tiêu Đi Nhật 50 triệu trong 13 tháng và Mua nhà 400.000.000 VND.", allowed)
    assert not verify_numeric_tokens("Mục tiêu cần góp thêm 999 triệu mỗi tháng.", allowed)
    assert not verify_numeric_tokens("Nếu góp 13 triệu mỗi tháng sẽ đạt sớm.", allowed)
    assert not verify_numeric_tokens("Lãi suất cam kết 18% mỗi năm.", allowed)
