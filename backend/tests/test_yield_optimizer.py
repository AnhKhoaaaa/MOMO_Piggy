"""Tests proving Pareto efficiency, LP optimality bounds, and 6-metric benchmarks."""

from decimal import Decimal

import pytest
from reviewed_history import reviewed_history

from app.schemas.planner import (
    CashflowAnalyzeRequest,
    CashflowAnalyzeResponse,
    EmergencyFundStatus,
    ProductId,
    SolverGoal,
)
from app.services.cashflow_service import CashflowService
from app.services.policy_loader import load_policy
from app.services.portfolio_solver import PortfolioSolver
from app.services.sandbox_adapter import SandboxAdapter
from app.services.yield_optimizer import OptimizePlanRequest, optimize_goal_plan


def _cf(budget: int = 10_000_000, fixed: int = 5_000_000, ef_current: int = 15_000_000) -> CashflowAnalyzeResponse:
    return CashflowAnalyzeResponse(
        session_id="opt",
        income_stable_vnd=25_000_000,
        expense_fixed_vnd=fixed,
        expense_var_avg_vnd=4_000_000,
        safe_surplus_vnd=budget,
        volatility_flag=False,
        emergency_fund=EmergencyFundStatus(
            target_vnd=fixed * 3,
            current_vnd=ef_current,
            is_sufficient=ef_current >= fixed * 3,
        ),
        leaks=[],
    )


@pytest.mark.parametrize("months", [3, 6, 11, 12, 24, 36, 60, 72])
@pytest.mark.parametrize("risk", [1, 2, 3, 4, 5])
@pytest.mark.parametrize("ef_current", [0, 15_000_000])
def test_optimizer_exhaustive_pareto_efficiency_lp_gap_and_dominance(
    months: int, risk: int, ef_current: int
) -> None:
    res = optimize_goal_plan(
        _cf(ef_current=ef_current),
        OptimizePlanRequest(
            goal=SolverGoal(
                goal_id="g",
                title="Goal",
                target_amount_vnd=200_000_000,
                horizon_months=months,
            ),
            risk_level=risk,
            include_glide_path=False,
        ),
    )
    cert = res.certificate
    assert cert.constraints_passed is True
    assert cert.is_pareto_efficient is True
    assert cert.dominating_candidates == 0
    assert cert.selected_annual_return_pct <= cert.lp_max_annual_return_pct + 1e-6
    assert cert.optimality_gap_bps <= 25.0

    static_s = next(s for s in res.strategies if s.strategy == "static_policy")
    opt_s = next(s for s in res.strategies if s.strategy == "optimized")
    assert cert.selected_annual_return_pct >= static_s.annual_return_pct - 0.05
    assert opt_s.projected_value_vnd >= static_s.projected_value_vnd
    assert res.metrics.wealth_uplift_vs_cash_vnd >= 0
    assert res.metrics.wealth_uplift_vs_static_vnd >= 0

    alloc_map = {item.product_id: item.weight for item in res.optimized_allocations}
    if months < 36 or res.effective_risk_level <= 2 or ef_current == 0:
        assert alloc_map.get(ProductId.QUY_CO_PHIEU, 0.0) == 0.0
    if months < 12 or res.effective_risk_level == 1 or ef_current == 0:
        for fund in (ProductId.QUY_TRAI_PHIEU, ProductId.QUY_CAN_BANG, ProductId.QUY_CO_PHIEU):
            assert alloc_map.get(fund, 0.0) == 0.0


def test_subminimum_split_merges_into_highest_yield_safe_product() -> None:
    policy = load_policy().model_copy(deep=True)
    # Force QUY_CAN_BANG min_order to 500k while amount 1.5M with 40% TP (600k), 40% TIET_KIEM_6M (600k), 20% CB (300k < 500k)
    policy.products[ProductId.QUY_CAN_BANG].min_order_vnd = 500_000
    solver = PortfolioSolver(policy)
    split = solver._split(
        1_500_000,
        {
            ProductId.QUY_TRAI_PHIEU: 0.4,
            ProductId.TIET_KIEM_6M: 0.4,
            ProductId.QUY_CAN_BANG: 0.2,
        },
    )
    # 300k pool should merge into QUY_TRAI_PHIEU (7.5% > 6.6% TIET_KIEM_6M), NOT TUI_THAN_TAI (4.0%)
    assert split[ProductId.QUY_TRAI_PHIEU] == 900_000
    assert split[ProductId.TIET_KIEM_6M] == 600_000
    assert ProductId.TUI_THAN_TAI not in split


def test_optimizer_http_endpoint_returns_6_metrics_and_net_projection(api_client, db) -> None:
    reviewed_history(api_client,
        "/api/v1/planner/sessions/opt-http/cashflow/analyze",
        json={"persona_id": "tuan_kiet", "consent_granted": True},
    ).raise_for_status()
    SandboxAdapter(db).account("opt-http", "TUI_THAN_TAI").available_balance_vnd = 45_000_000
    db.commit()
    resp = api_client.post(
        "/api/v1/planner/sessions/opt-http/plan/optimize",
        json={
            "goal": {"goal_id": "house", "title": "Mua nhà", "target_amount_vnd": 500_000_000, "horizon_months": 60},
            "risk_level": 4,
            "include_glide_path": False,
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["certificate"]["is_pareto_efficient"] is True
    assert body["certificate"]["optimality_gap_bps"] <= 25.0
    assert body["metrics"]["wealth_uplift_vs_cash_vnd"] > 0
    assert body["metrics"]["wealth_uplift_vs_static_vnd"] >= 0
    assert body["metrics"]["calmar_ratio"] > 0
    opt_s = next(s for s in body["strategies"] if s["strategy"] == "optimized")
    assert opt_s["estimated_redemption_tax_vnd"] > 0
    assert opt_s["net_projected_value_vnd"] < opt_s["projected_value_vnd"]
