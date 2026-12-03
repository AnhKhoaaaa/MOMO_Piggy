"""Regression tests for all P1 and P2 review findings before merging to develop."""

from reviewed_history import reviewed_history
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime
from threading import Barrier
from unittest.mock import AsyncMock

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AuditEvent, ConsentRecord, FinancialPlan
from app.schemas.planner import (
    CashflowAnalyzeRequest,
    CashflowAnalyzeResponse,
    EmergencyFundStatus,
    GoalExtractionResult,
    PendingClarification,
    PlanGenerateRequest,
    ProductId,
    SolverGoal,
)
from app.services.agent_orchestrator import AgentOrchestrator
from app.services.budget_reference import static_fallback_range
from app.services.cashflow_service import CashflowService
from app.services.execution_service import ExecutionService
from app.services.goal_nlp_service import GoalNLPService
from app.services.llm_gateway import LLMSettings
from app.services.memory_store import PlannerMemoryStore
from app.services.planner_contracts import PlanVersionConflictError
from app.services.sandbox_adapter import SandboxAdapter
from app.services.portfolio_solver import PortfolioSolver
from app.services.roadmap_service import RoadmapRequest, build_roadmap
from app.services.sandbox_adapter import (
    SandboxAdapter,
    get_planning_config,
    parse_cashflow_csv,
    update_planning_config,
)
from app.services.suitability_service import save_session_suitability_cap
from app.services.yield_optimizer import OptimizePlanRequest, optimize_goal_plan


def _cf(
    *,
    surplus: int = 10_000_000,
    fixed: int = 5_500_000,
    ef_current: int = 0,
    ef_target: int | None = None,
) -> CashflowAnalyzeResponse:
    target = ef_target if ef_target is not None else fixed * 3
    return CashflowAnalyzeResponse(
        session_id="rev-test",
        income_stable_vnd=surplus + fixed + 4_000_000,
        expense_fixed_vnd=fixed,
        expense_var_avg_vnd=4_000_000,
        safe_surplus_vnd=surplus,
        volatility_flag=False,
        emergency_fund=EmergencyFundStatus(
            target_vnd=target,
            current_vnd=ef_current,
            is_sufficient=ef_current >= target,
        ),
        leaks=[],
    )


def test_br09_non_ef_goal_in_tui_than_tai_never_counts_as_emergency_fund(api_client) -> None:
    sid = "br09-laptop-e2e"
    cf0 = reviewed_history(api_client,
        f"/api/v1/planner/sessions/{sid}/cashflow/analyze",
        json={"persona_id": "minh_anh", "consent_granted": True},
    )
    cf0.raise_for_status()
    assert cf0.json()["emergency_fund"]["current_vnd"] == 0

    solve = api_client.post(
        f"/api/v1/planner/sessions/{sid}/plan/solve",
        json={
            "goals": [
                {
                    "goal_id": "laptop",
                    "title": "Laptop",
                    "target_amount_vnd": 300_000,
                    "horizon_months": 1,
                }
            ],
            "risk_level": 2,
            "skip_emergency_fund": True,
            "preview": False,
        },
    )
    solve.raise_for_status()
    plan_id = solve.json()["plan_id"]
    assert solve.json()["allocations_by_product"][0]["product_id"] == "TUI_THAN_TAI"
    assert solve.json()["allocations_by_product"][0]["monthly_vnd"] == 300_000

    draft = api_client.post(
        f"/api/v1/planner/sessions/{sid}/plan/{plan_id}/execution-draft",
        json={},
    )
    draft.raise_for_status()
    exe = api_client.post(
        f"/api/v1/planner/sessions/{sid}/plan/{plan_id}/execute",
        json={"draft_id": draft.json()["draft_id"], "confirm": True},
    )
    exe.raise_for_status()

    cf1 = reviewed_history(api_client,
        f"/api/v1/planner/sessions/{sid}/cashflow/analyze",
        json={"persona_id": "minh_anh", "consent_granted": True},
    )
    cf1.raise_for_status()
    assert cf1.json()["emergency_fund"]["current_vnd"] == 0
    assert cf1.json()["emergency_fund"]["is_sufficient"] is False


async def test_br12_suitability_enforced_across_solve_roadmap_optimize_and_chat(
    api_client, db
) -> None:
    sid = "br12-backend-lock"
    suit = api_client.post(
        "/api/v1/planner/suitability/assess",
        json={
            "q1_loss_reaction": 1,
            "q2_return_volatility": 4,
            "q3_experience": 4,
            "horizon_months": 60,
            "session_id": sid,
        },
    )
    suit.raise_for_status()
    assert suit.json()["final_risk_level"] == 1

    cf = reviewed_history(api_client,
        f"/api/v1/planner/sessions/{sid}/cashflow/analyze",
        json={"persona_id": "tuan_kiet", "consent_granted": True},
    )
    cf.raise_for_status()
    SandboxAdapter(db).account(sid, "TUI_THAN_TAI").available_balance_vnd = 45_000_000
    db.commit()
    cf = api_client.post(f"/api/v1/planner/sessions/{sid}/cashflow/refresh")
    cf.raise_for_status()
    assert cf.json()["emergency_fund"]["is_sufficient"] is True

    goal_payload = {
        "goal_id": "house",
        "title": "Mua nhà",
        "target_amount_vnd": 300_000_000,
        "horizon_months": 60,
    }
    solve = api_client.post(
        f"/api/v1/planner/sessions/{sid}/plan/solve",
        json={"goals": [goal_payload], "risk_level": 5, "preview": True},
    )
    solve.raise_for_status()
    assert solve.json()["effective_risk_level"] == 1
    assert all(
        a["product_id"] in ("TUI_THAN_TAI", "TIET_KIEM_NGAN", "TIET_KIEM_6M")
        for a in solve.json()["allocations_by_product"]
    )

    rm = api_client.post(
        f"/api/v1/planner/sessions/{sid}/plan/roadmap",
        json={"goal": goal_payload, "risk_level": 5},
    )
    rm.raise_for_status()
    assert rm.json()["effective_risk_level"] == 1

    opt = api_client.post(
        f"/api/v1/planner/sessions/{sid}/plan/optimize",
        json={"goal": goal_payload, "risk_level": 5},
    )
    opt.raise_for_status()
    assert opt.json()["effective_risk_level"] == 1
    assert all(
        a["product_id"] in ("TUI_THAN_TAI", "TIET_KIEM_NGAN", "TIET_KIEM_6M")
        for a in opt.json()["optimized_allocations"]
    )

    # Chat orchestrator also enforces the session suitability cap
    chat_sid = "br12-chat-lock"
    CashflowService(db).configure(
        chat_sid, CashflowAnalyzeRequest(persona_id="tuan_kiet", consent_granted=True)
    )
    save_session_suitability_cap(db, chat_sid, 1)
    db.commit()  # Commit source configuration before model I/O.
    orch = AgentOrchestrator(
        cashflow=CashflowService(db),
        solver=PortfolioSolver(),
        memory=PlannerMemoryStore(db),
        execution=ExecutionService(db),
        gateway=None,
        rule_routing=True,
    )
    turn = await orch.generate(
        chat_sid, PlanGenerateRequest(raw_text="Mua nhà 300 triệu trong 60 tháng", risk_level=5)
    )
    assert turn.response.effective_risk_level == 1

    # Roadmap Phase 2 Capacity_Cap on remaining horizon (< 36m => <= 3)
    rm_cap = build_roadmap(
        _cf(surplus=1_000_000, fixed=5_500_000, ef_current=0, ef_target=16_500_000),
        RoadmapRequest(
            goal=SolverGoal(
                goal_id="g-cap", title="Goal", target_amount_vnd=80_000_000, horizon_months=48
            ),
            risk_level=5,
        ),
    )
    # 17m in Phase 1 -> 31m left in Phase 2 -> Capacity_Cap = 3
    assert rm_cap.effective_risk_level <= 3
    db.commit()

    # Capacity applies per goal even when willingness is high and the fund is full.
    suit = api_client.post(
        "/api/v1/planner/suitability/assess",
        json={"session_id": sid, "q1_loss_reaction": 4, "q2_return_volatility": 4, "q3_experience": 4},
    )
    suit.raise_for_status()
    medium_goal = dict(goal_payload, horizon_months=24)
    solve = api_client.post(
        f"/api/v1/planner/sessions/{sid}/plan/solve",
        json={"goals": [medium_goal], "risk_level": 5, "preview": True},
    )
    solve.raise_for_status()
    assert solve.json()["effective_risk_level"] == 3
    assert "QUY_CAN_BANG" not in [a["product_id"] for a in solve.json()["allocations_by_product"]]


def test_suitability_downgrade_blocks_draft_and_first_transfer(api_client, db) -> None:
    sid = "suitability-downgrade"
    root = f"/api/v1/planner/sessions/{sid}"
    reviewed_history(api_client,
        root + "/cashflow/analyze", json={"persona_id": "tuan_kiet", "consent_granted": True}
    ).raise_for_status()
    SandboxAdapter(db).account(sid, "TUI_THAN_TAI").available_balance_vnd = 45_000_000
    db.commit()
    api_client.post(
        "/api/v1/planner/suitability/assess",
        json={"session_id": sid, "q1_loss_reaction": 4, "q2_return_volatility": 4, "q3_experience": 4},
    ).raise_for_status()
    plan = api_client.post(
        root + "/plan/solve",
        json={
            "goals": [{"goal_id": "home", "title": "Home", "target_amount_vnd": 300_000_000, "horizon_months": 60}],
            "risk_level": 5,
        },
    ).raise_for_status().json()
    plan_path = root + "/plan/" + plan["plan_id"]
    draft = api_client.post(plan_path + "/execution-draft", json={}).raise_for_status().json()
    assert any(t["product_id"] == "QUY_CO_PHIEU" for t in draft["transfers"])
    before = api_client.get(root + "/state").raise_for_status().json()
    api_client.post(
        "/api/v1/planner/suitability/assess",
        json={"session_id": sid, "q1_loss_reaction": 1, "q2_return_volatility": 4, "q3_experience": 4},
    ).raise_for_status()
    assert api_client.post(plan_path + "/execution-draft", json={}).status_code == 409
    blocked = api_client.post(
        plan_path + "/execute", json={"draft_id": draft["draft_id"], "confirm": True}
    )
    assert blocked.status_code == 409
    assert "Suitability" in blocked.json()["detail"]
    assert api_client.get(root + "/state").raise_for_status().json() == before


def test_unassessed_session_caps_risk_for_all_live_plan_routes(api_client) -> None:
    root = "/api/v1/planner/sessions/unassessed-risk"
    api_client.post(
        root + "/cashflow/analyze",
        json={"manual_cashflow": {
            "income_stable_vnd": 20_000_000,
            "expense_fixed_vnd": 0,
            "expense_var_avg_vnd": 4_000_000,
        }},
    ).raise_for_status()
    assert api_client.get(root + "/suitability").raise_for_status().json() is None
    goal = {"goal_id": "house", "title": "Mua nhà", "target_amount_vnd": 300_000_000, "horizon_months": 60}
    for route, payload in (
        ("solve", {"goals": [goal], "preview": True}),
        ("generate", {"raw_text": "Mua nhà 300 triệu trong 60 tháng", "preview": True}),
        ("roadmap", {"goal": goal}),
        ("optimize", {"goal": goal}),
    ):
        result = api_client.post(
            root + "/plan/" + route, json={"risk_level": 5, **payload},
        ).raise_for_status().json()
        assert result["effective_risk_level"] == 5, route
    # Assessed suitability cap is still strictly enforced across all routes.
    api_client.post(
        "/api/v1/planner/suitability/assess",
        json={"session_id": "unassessed-risk", "q1_loss_reaction": 2, "q2_return_volatility": 2, "q3_experience": 1},
    ).raise_for_status()
    capped = api_client.post(
        root + "/plan/solve", json={"risk_level": 5, "goals": [goal], "preview": True},
    ).raise_for_status().json()
    assert capped["effective_risk_level"] == 2


def test_saved_plan_keeps_cashflow_snapshot_until_recalculated_version_is_saved(api_client) -> None:
    root = "/api/v1/planner/sessions/cashflow-version"

    def change_cashflow(income, fixed, variable):
        api_client.post(root + "/cashflow/analyze", json={"manual_cashflow": {
            "income_stable_vnd": income, "expense_fixed_vnd": fixed, "expense_var_avg_vnd": variable,
        }}).raise_for_status()

    change_cashflow(20_000_000, 0, 4_000_000)
    request = {
        "goals": [{"goal_id": "house", "title": "Mua nhà", "target_amount_vnd": 500_000_000, "horizon_months": 60}],
        "risk_level": 2, "skip_emergency_fund": True, "monthly_budget_override_vnd": 10_000_000,
    }
    saved = api_client.post(root + "/plan/solve", json=request).raise_for_status().json()
    change_cashflow(12_000_000, 5_000_000, 6_000_000)
    request["expected_active_plan_id"] = saved["plan_id"]
    preview = api_client.post(root + "/plan/solve", json={**request, "preview": True}).raise_for_status().json()
    assert preview["feasibility"]["status"] == "OVER_BUDGET"
    assert preview["cashflow_inputs"]["safe_surplus_vnd"] == 1_000_000
    assert preview["skip_emergency_fund"] is True
    assert preview["monthly_budget_override_vnd"] == 10_000_000
    state = api_client.get(root + "/state").raise_for_status().json()["active_plan"]
    assert state["version"] == 1
    assert state["simulation"]["cashflow_inputs"] == saved["cashflow_inputs"]
    assert state["simulation"]["cashflow_inputs"]["safe_surplus_vnd"] == 16_000_000
    new_plan = api_client.post(root + "/plan/solve", json=request).raise_for_status().json()
    state = api_client.get(root + "/state").raise_for_status().json()["active_plan"]
    assert state["version"] == 2
    assert state["plan_id"] == new_plan["plan_id"]
    assert state["simulation"]["cashflow_inputs"] == preview["cashflow_inputs"]
    assert state["requested_risk_level"] == 2
    assert api_client.post(root + "/plan/solve", json=request).status_code == 409


def test_what_if_projection_and_zero_surplus_guidance(api_client) -> None:
    root = "/api/v1/planner/sessions/p2-what-if"
    cash = {"income_stable_vnd": 9_000_000, "expense_fixed_vnd": 5_000_000, "expense_var_avg_vnd": 4_000_000}
    api_client.post(root + "/cashflow/analyze", json={"manual_cashflow": cash}).raise_for_status()
    request = {
        "goals": [{"goal_id": "bike", "title": "Mua xe", "target_amount_vnd": 24_000_000, "horizon_months": 12}],
        "risk_level": 2, "preview": True, "skip_emergency_fund": True,
    }
    empty = api_client.post(root + "/plan/solve", json=request).raise_for_status().json()
    assert empty["allocations_by_product"] == []
    assert empty["feasibility"]["suggested_spending_cuts"]
    assert "tổng chi biến đổi" in empty["ai_explanation"]
    assert empty["goal_projections"][0]["expected_completion_month"] is None
    cash["income_stable_vnd"] = 15_000_000
    api_client.post(root + "/cashflow/analyze", json={"manual_cashflow": cash}).raise_for_status()
    previews = [
        api_client.post(root + "/plan/solve", json={**request, "monthly_budget_override_vnd": budget})
        .raise_for_status().json()
        for budget in (1_000_000, 3_000_000)
    ]
    low, high = previews
    assert low["goal_projections"][0]["expected_completion_month"] > 12
    assert high["goal_projections"][0]["expected_completion_month"] == 12
    assert low["projection_series"][-1]["expected_vnd"] < high["projection_series"][-1]["expected_vnd"]
    assert api_client.get(root + "/state").raise_for_status().json()["active_plan"] is None


def test_br05_br06_br07_unified_ef_target_and_skip_flag(api_client) -> None:
    sid = "ef-unified"
    ef = api_client.post(
        "/api/v1/planner/emergency-fund/assess",
        json={"essential_monthly_vnd": 8_000_000, "session_id": sid},
    )
    ef.raise_for_status()
    assert ef.json()["target_vnd"] == 48_000_000

    cf = reviewed_history(api_client,
        f"/api/v1/planner/sessions/{sid}/cashflow/analyze",
        json={"persona_id": "minh_anh", "consent_granted": True},
    )
    cf.raise_for_status()
    assert cf.json()["emergency_fund"]["target_vnd"] == 48_000_000

    goal_payload = {
        "goal_id": "g1",
        "title": "Laptop",
        "target_amount_vnd": 7_000_000,
        "horizon_months": 6,
    }
    opt_with_ef = api_client.post(
        f"/api/v1/planner/sessions/{sid}/plan/optimize",
        json={"goal": goal_payload, "risk_level": 3, "skip_emergency_fund": False},
    )
    opt_skip_ef = api_client.post(
        f"/api/v1/planner/sessions/{sid}/plan/optimize",
        json={"goal": goal_payload, "risk_level": 3, "skip_emergency_fund": True},
    )
    opt_with_ef.raise_for_status()
    opt_skip_ef.raise_for_status()
    assert opt_with_ef.json()["emergency_reserve_vnd"] == 800_000
    assert opt_skip_ef.json()["emergency_reserve_vnd"] == 0


def test_roadmap_what_if_flag_and_emergency_goal_type_everywhere() -> None:
    cf = _cf(surplus=2_000_000, fixed=5_500_000, ef_current=0)
    what_if = build_roadmap(
        cf,
        RoadmapRequest(
            goal=SolverGoal(goal_id="g", title="G", target_amount_vnd=20_000_000, horizon_months=6),
            monthly_budget_vnd=5_000_000,
            ef_current_vnd=16_500_000,
        ),
    )
    assert what_if.is_what_if_simulation is True
    assert set(what_if.what_if_overrides) == {"monthly_budget_vnd", "ef_current_vnd"}

    ef_goal = SolverGoal(
        goal_id="ef-goal",
        title="Quỹ dự phòng",
        target_amount_vnd=50_000_000,
        horizon_months=60,
        goal_type="EMERGENCY",
    )
    full_cf = _cf(surplus=10_000_000, fixed=5_500_000, ef_current=20_000_000)
    rm_ef = build_roadmap(full_cf, RoadmapRequest(goal=ef_goal, risk_level=5))
    assert rm_ef.effective_risk_level == 1
    assert all(list(p.allocations.keys()) == ["TUI_THAN_TAI"] for p in rm_ef.phases)

    opt_ef = optimize_goal_plan(full_cf, OptimizePlanRequest(goal=ef_goal, risk_level=5))
    assert opt_ef.effective_risk_level == 1
    assert [a.product_id for a in opt_ef.optimized_allocations] == [ProductId.TUI_THAN_TAI]


def test_optimizer_post_split_certificate_and_submin_allocations() -> None:
    # Minh Anh 40M / 24m / risk 3: optimizer picks the highest executable 5%-grid portfolio instead of a sub-min degraded split.
    res = optimize_goal_plan(
        _cf(surplus=2_000_000, fixed=5_500_000, ef_current=16_500_000),
        OptimizePlanRequest(
            goal=SolverGoal(
                goal_id="g24", title="G", target_amount_vnd=40_000_000, horizon_months=24
            ),
            risk_level=3,
            include_glide_path=False,
        ),
    )
    opt_s = next(s for s in res.strategies if s.strategy == "optimized")
    alloc_map = {a.product_id: a.monthly_vnd for a in res.optimized_allocations}
    assert sum(alloc_map.values()) == res.monthly_planned_vnd
    assert abs(res.certificate.selected_annual_return_pct - opt_s.annual_return_pct) < 0.05
    assert res.certificate.selected_annual_return_pct >= 7.68
    assert res.certificate.constraints_passed is True
    assert res.certificate.is_pareto_efficient is True
    assert res.certificate.dominating_candidates == 0

    # Small budget 100k / 6m -> 100% moves to TUI_THAN_TAI (100_000 VND, NOT TIET_KIEM_NGAN 0 VND)
    small = optimize_goal_plan(
        _cf(surplus=100_000, fixed=5_500_000, ef_current=16_500_000),
        OptimizePlanRequest(
            goal=SolverGoal(goal_id="sm", title="G", target_amount_vnd=5_000_000, horizon_months=6),
            risk_level=1,
        ),
    )
    assert small.certificate.constraints_passed is False
    assert small.certificate.is_pareto_efficient is False
    assert small.certificate.evaluated_candidates == 0
    assert [(a.product_id, a.monthly_vnd) for a in small.optimized_allocations] == [
        (ProductId.TUI_THAN_TAI, 100_000)
    ]

    # Ultra-micro budget 10k (< 20k min_order_vnd) -> fails constraints, 0% utilization
    micro = optimize_goal_plan(
        _cf(surplus=10_000, fixed=5_500_000, ef_current=16_500_000),
        OptimizePlanRequest(
            goal=SolverGoal(goal_id="mi", title="G", target_amount_vnd=5_000_000, horizon_months=6),
            risk_level=1,
        ),
    )
    assert micro.certificate.constraints_passed is False
    assert micro.metrics.capital_utilization_ratio == 0.0

    # Already funded (opt_req == 0) passes constraints; 0 budget when opt_req > 0 fails
    funded = optimize_goal_plan(
        _cf(surplus=2_000_000, fixed=5_500_000, ef_current=16_500_000),
        OptimizePlanRequest(
            goal=SolverGoal(
                goal_id="done", title="Done", target_amount_vnd=5_000_000, existing_savings_vnd=5_000_000, horizon_months=6
            ),
            risk_level=2,
        ),
    )
    assert funded.monthly_required_vnd == 0
    assert funded.certificate.constraints_passed is True
    assert funded.certificate.is_pareto_efficient is True

    no_budget = optimize_goal_plan(
        _cf(surplus=0, fixed=5_500_000, ef_current=16_500_000),
        OptimizePlanRequest(
            goal=SolverGoal(goal_id="nb", title="NB", target_amount_vnd=5_000_000, horizon_months=6),
            risk_level=2,
        ),
    )
    assert no_budget.monthly_required_vnd > 0
    assert no_budget.certificate.constraints_passed is False


def test_br11_glide_path_feasibility_tax_pessimistic_and_18m_consistency() -> None:
    cf = _cf(surplus=10_000_000, fixed=5_500_000, ef_current=16_500_000)
    goal36 = SolverGoal(
        goal_id="g36", title="Mua nhà", target_amount_vnd=120_000_000, horizon_months=36
    )
    opt = optimize_goal_plan(
        cf, OptimizePlanRequest(goal=goal36, risk_level=4, include_glide_path=True)
    )
    opt_s = next(s for s in opt.strategies if s.strategy == "optimized")
    assert opt_s.projected_value_vnd >= 120_000_000
    assert opt_s.pessimistic_value_vnd < opt_s.projected_value_vnd
    assert opt_s.estimated_redemption_tax_vnd > 0

    # 18 months triggers Glide Path in BOTH roadmap and optimizer
    goal18 = SolverGoal(goal_id="g18", title="G18", target_amount_vnd=60_000_000, horizon_months=18)
    rm18 = build_roadmap(cf, RoadmapRequest(goal=goal18, risk_level=3))
    opt18 = optimize_goal_plan(
        cf, OptimizePlanRequest(goal=goal18, risk_level=3, include_glide_path=True)
    )
    opt18_noglide = optimize_goal_plan(
        cf, OptimizePlanRequest(goal=goal18, risk_level=3, include_glide_path=False)
    )
    assert rm18.glide_path_start_month == 7
    assert any(p.phase == 3 for p in rm18.phases)
    opt18_s = next(s for s in opt18.strategies if s.strategy == "optimized")
    opt18_ng_s = next(s for s in opt18_noglide.strategies if s.strategy == "optimized")
    assert opt18_s.projected_value_vnd != opt18_ng_s.projected_value_vnd


def test_glide_path_rechecks_zero_payment_and_measures_months_saved_after_tax() -> None:
    cf = _cf(ef_current=16_500_000)
    capital = SolverGoal(
        goal_id="g", title="House", target_amount_vnd=135_000_000,
        horizon_months=36, existing_savings_vnd=100_000_000,
    )
    opt = optimize_goal_plan(cf, OptimizePlanRequest(goal=capital, risk_level=4))
    assert opt.monthly_required_vnd > 0
    assert opt.strategies[-1].net_projected_value_vnd >= capital.target_amount_vnd

    goal = capital.model_copy(update={"target_amount_vnd": 121_300_000, "existing_savings_vnd": 0})
    opt = optimize_goal_plan(
        cf, OptimizePlanRequest(goal=goal, risk_level=4, monthly_budget_override_vnd=3_000_000)
    )
    assert opt.strategies[-1].net_projected_value_vnd < goal.target_amount_vnd
    assert opt.strategies[-1].projected_value_vnd >= goal.target_amount_vnd
    assert opt.metrics.months_saved_vs_cash == 0


def test_roadmap_splits_final_reserve_even_past_goal_and_resumes_after_skip() -> None:
    cf = _cf(surplus=2_100_000)
    goal = SolverGoal(goal_id="g", title="Laptop", target_amount_vnd=12_000_000, horizon_months=6)
    roadmap = build_roadmap(cf, RoadmapRequest(goal=goal))
    assert [(p.start_month, p.end_month, p.monthly_contribution_vnd) for p in roadmap.phases] == [
        (1, 7, 2_100_000), (8, 8, 1_800_000),
    ]
    assert roadmap.transition_month_goal_vnd == 0
    assert roadmap.projected_goal_value_vnd == 0

    roadmap = build_roadmap(cf, RoadmapRequest(goal=goal, skip_emergency_fund=True))
    assert [(p.phase, p.start_month, p.end_month, p.monthly_contribution_vnd) for p in roadmap.phases] == [
        (2, 1, 1, 2_100_000), (1, 2, 8, 2_100_000), (1, 9, 9, 1_800_000),
    ]
    assert 2_100_000 < roadmap.projected_goal_value_vnd < 2_200_000


def test_roadmap_and_optimizer_honor_explicit_zero_budget(api_client) -> None:
    root = "/api/v1/planner/sessions/budget-zero"
    reviewed_history(api_client,
        root + "/cashflow/analyze", json={"persona_id": "minh_anh", "consent_granted": True}
    ).raise_for_status()
    goal = {"goal_id": "g", "title": "Laptop", "target_amount_vnd": 12_000_000, "horizon_months": 6}
    roadmap = api_client.post(
        root + "/plan/roadmap", json={"goal": goal, "monthly_budget_vnd": 0}
    ).raise_for_status().json()
    assert roadmap["monthly_budget_vnd"] == 0
    assert roadmap["phases"] == []
    optimize = api_client.post(
        root + "/plan/optimize", json={"goal": goal, "monthly_budget_override_vnd": 0}
    ).raise_for_status().json()
    assert optimize["monthly_planned_vnd"] == 0
    assert optimize["optimized_allocations"] == []
    assert optimize["certificate"]["is_pareto_efficient"] is False


def test_policy_version_bump_blocks_old_draft_execution(db) -> None:
    cf = CashflowService(db).configure(
        "old-ver", CashflowAnalyzeRequest(persona_id="minh_anh", consent_granted=True)
    )
    sim = PortfolioSolver().solve(
        cf, [SolverGoal(goal_id="g", title="G", target_amount_vnd=10_000_000, horizon_months=6)], 2
    )
    plan = FinancialPlan(
        demo_session_id="old-ver",
        version=1,
        is_active=True,
        policy_version="2026.11.v1",
        risk_level_input=2,
        effective_risk_level=2,
        safe_surplus_vnd=2_000_000,
        goals_json=[{"goal_id": "g", "title": "G", "target_amount_vnd": 10_000_000, "horizon_months": 6, "existing_savings_vnd": 0, "priority": "MEDIUM", "goal_type": "GENERAL"}],
        allocation_json=[],
        projection_json=[],
        simulation_json=sim.model_dump(mode="json"),
        goal_contributions_json={"g": 1_700_000},
        status="DRAFT",
    )
    db.add(plan)
    db.flush()
    import pytest

    with pytest.raises(PlanVersionConflictError):
        ExecutionService(db).create_draft("old-ver", plan.id)


def test_br01_short_history_one_month_csv(db) -> None:
    csv_text = "\n".join(
        [
            "date,direction,amount_vnd,memo",
            "2026-11-05,INFLOW,12000000,Luong thang 11",
            "2026-11-06,OUTFLOW,5000000,Tien nha",
            "2026-11-10,OUTFLOW,2000000,An uong",
        ]
    )
    rows = parse_cashflow_csv(csv_text)
    cf = CashflowService(db, today=date(2026, 11, 26)).configure(
        "csv-1m", CashflowAnalyzeRequest(consent_granted=True, override_transactions=rows)
    )
    assert cf.income_stable_vnd == 12_000_000
    assert cf.expense_fixed_vnd == 5_000_000
    assert cf.expense_var_avg_vnd == 2_000_000
    assert cf.safe_surplus_vnd == 5_000_000


def test_br01_expense_before_current_payday_keeps_observed_income(db) -> None:
    rows = parse_cashflow_csv(
        "date,direction,amount_vnd,memo\n"
        "2026-10-25,INFLOW,12000000,Salary\n"
        "2026-11-01,OUTFLOW,5000000,Tien nha"
    )
    payload = CashflowAnalyzeRequest(consent_granted=True, override_transactions=rows)
    early = CashflowService(db, today=date(2026, 11, 3)).configure("early-payday", payload)
    assert early.income_stable_vnd == 12_000_000
    completed = CashflowService(db, today=date(2026, 12, 1)).analyze("early-payday")
    assert completed.income_stable_vnd == 0


def test_auth_daily_total_uses_vietnam_day_and_persisted_session_data(api_client, db) -> None:
    adapter = SandboxAdapter(db)
    sid = "auth-daily"
    adapter.ensure_session(sid)
    adapter.ensure_session("auth-other")
    adapter.ensure_session("auth-current")
    for session_id, timestamp, amount in [
        (sid, datetime(2026, 11, 29, 16, 59, tzinfo=UTC), 8_000_000),
        (sid, datetime(2026, 11, 29, 17, tzinfo=UTC), 3_000_000),
        (sid, datetime(2026, 11, 30, 17, tzinfo=UTC), 5_000_000),
        ("auth-other", datetime(2026, 11, 29, 17, tzinfo=UTC), 7_000_000),
        ("auth-current", datetime.now(UTC), 19_000_000),
    ]:
        db.add(AuditEvent(
            demo_session_id=session_id, actor_type="USER", actor_id=session_id,
            event_type="PLAN_EXECUTED", entity_type="FINANCIAL_PLAN", entity_id="plan",
            metadata_json={"total_vnd": amount}, created_at=timestamp,
        ))
    db.commit()
    assert ExecutionService(db).daily_executed_vnd(
        sid, now=datetime(2026, 11, 30, 10, tzinfo=UTC)
    ) == 3_000_000
    assert ExecutionService(db).daily_executed_vnd(
        sid, now=datetime(2026, 11, 30, 17, tzinfo=UTC)
    ) == 5_000_000
    assert ExecutionService(db).daily_executed_vnd(
        "auth-other", now=datetime(2026, 11, 30, 10, tzinfo=UTC)
    ) == 7_000_000
    params = {"amount_vnd": 2_000_000, "daily_cumulative_vnd": 0, "destination_type": "INTERNAL_OWN"}
    for _ in range(2):
        auth = api_client.post(
            "/api/v1/planner/auth-policy/evaluate", json=dict(params, session_id="auth-current")
        ).raise_for_status().json()
        assert auth["tier"] == 3


def test_revoke_read_consent_preserves_saved_manual_cashflow(api_client, db) -> None:
    sid = "revoke-manual"
    root = f"/api/v1/planner/sessions/{sid}"
    manual = {"income_stable_vnd": 15_000_000, "expense_fixed_vnd": 5_000_000, "expense_var_avg_vnd": 4_000_000}
    api_client.post(
        root + "/cashflow/analyze", json={"consent_granted": True, "manual_cashflow": manual}
    ).raise_for_status()
    cashflow = api_client.delete(root + "/cashflow/consent").raise_for_status().json()
    assert cashflow["income_stable_vnd"] == 15_000_000
    assert get_planning_config(db, sid)["manual"] == manual
    assert db.scalar(select(ConsentRecord.granted).where(ConsentRecord.demo_session_id == sid)) is False


def test_concurrent_planning_settings_keep_both_updates(db_engine) -> None:
    sid = "planning-config-race"
    with Session(db_engine) as setup:
        SandboxAdapter(setup).ensure_session(sid)
        setup.commit()
    ready = Barrier(2)

    def save(**fields):
        with Session(db_engine) as writer:
            ready.wait(timeout=5)
            update_planning_config(writer, sid, **fields)
            writer.commit()

    with ThreadPoolExecutor(max_workers=2) as pool:
        assess_risk = pool.submit(save, suitability_risk_cap=1)
        assess_ef = pool.submit(save, ef_assessed_target_vnd=48_000_000)
        assess_risk.result(timeout=10)
        assess_ef.result(timeout=10)
    with Session(db_engine) as reader:
        assert get_planning_config(reader, sid) == {
            "suitability_risk_cap": 1, "ef_assessed_target_vnd": 48_000_000,
        }


def test_benchmark_metrics_infeasible_plan_reports_zero_months_saved() -> None:
    res = optimize_goal_plan(
        _cf(surplus=50_000, fixed=5_500_000, ef_current=16_500_000),
        OptimizePlanRequest(
            goal=SolverGoal(goal_id="g", title="G", target_amount_vnd=10_000_000, horizon_months=36),
            risk_level=4,
            include_glide_path=False,
        ),
    )
    assert res.metrics.months_saved_vs_cash == 0


async def test_br19_car_static_range_and_openai_empty_search_fallback() -> None:
    car = static_fallback_range("Mua xe ô tô", date(2026, 11, 30))
    assert car is not None
    assert car[0].low.amount_vnd == 450_000_000
    assert car[0].high.amount_vnd == 900_000_000

    gateway = AsyncMock()
    gateway.settings = LLMSettings(llm_provider="openai", openai_api_key="sk-test")
    gateway.generate_structured.return_value = GoalExtractionResult(
        intent="CREATE_PLAN",
        goals=[{"title": "Mua laptop", "target_amount_vnd": None, "horizon_months": 12}],
    )
    gateway.search_budget_range.return_value = None
    res = await GoalNLPService(gateway, rule_extraction=False).analyze(
        PlanGenerateRequest(raw_text="Mình muốn mua laptop trong 1 năm")
    )
    assert isinstance(res, PendingClarification)
    assert res.budget_range is not None
    assert res.budget_range.low.amount_vnd == 15_000_000
    assert "bảng giá tham khảo nội bộ của Piggy" in res.clarification_question
