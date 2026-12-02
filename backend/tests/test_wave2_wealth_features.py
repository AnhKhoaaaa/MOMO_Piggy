"""Tests for Wave 2 highest-ROI features: BR-05/06 EF, BR-07/11 3-Phase Roadmap, BR-15 Auth."""

from reviewed_history import reviewed_history

from app.schemas.planner import CashflowAnalyzeRequest, SolverGoal
from app.services.auth_policy_service import AuthPolicyRequest, evaluate_auth_policy
from app.services.cashflow_service import CashflowService
from app.services.emergency_fund_service import EmergencyFundAssessRequest, assess_emergency_fund
from app.services.roadmap_service import RoadmapRequest, build_roadmap


def test_br05_br06_cfp_emergency_fund_scoring_edge_cases_and_http(api_client) -> None:
    low = assess_emergency_fund(
        EmergencyFundAssessRequest(
            essential_monthly_vnd=5_000_000,
            income_structure="dual",
            job_search_buffer=0,
            obligations="low",
        )
    )
    assert low.target_multiplier == 3.0
    assert low.risk_tier_key == "LOW"
    assert low.target_vnd == 15_000_000
    assert [s.key for s in low.segments] == ["base_floor"]

    # Edge Case 1 (None fallback) -> Standard 6.0m
    default_std = assess_emergency_fund(
        EmergencyFundAssessRequest(essential_monthly_vnd=5_000_000)
    )
    assert default_std.target_multiplier == 6.0
    assert default_std.risk_tier_key == "STANDARD"

    # Edge Case 2 (Multi-select MAX) + Edge Case 3 (12.0 cap + cash drag warning) + BR-06 sweep
    capped = assess_emergency_fund(
        EmergencyFundAssessRequest(
            essential_monthly_vnd=5_000_000,
            current_liquid_vnd=10_000_000,
            wallet_idle_vnd=8_000_000,
            income_structure=["dual", "variable"],
            job_search_buffer=[0, 3],
            obligations=["medium", "high"],
        )
    )
    assert capped.target_multiplier == 12.0
    assert capped.risk_tier_key == "VERY_HIGH"
    assert capped.target_vnd == 60_000_000
    assert capped.gap_vnd == 50_000_000
    assert capped.suggested_wallet_transfer_vnd == 8_000_000
    assert capped.cash_drag_warning is True

    resp = api_client.post(
        "/api/v1/planner/emergency-fund/assess",
        json={"essential_monthly_vnd": 6_000_000, "wallet_idle_vnd": 4_000_000},
    )
    assert resp.status_code == 200
    assert resp.json()["target_multiplier"] == 6.0
    assert resp.json()["suggested_wallet_transfer_vnd"] == 4_000_000


def test_br07_br11_three_phase_waterfall_roadmap_edge_cases(db) -> None:
    cashflow = CashflowService(db).configure(
        "rm-1", CashflowAnalyzeRequest(persona_id="minh_anh", consent_granted=True)
    )
    # 1. Fractional transition month: EF gap 16.5M, budget 2.1M -> month 8 splits 1.8M + 0.3M
    fractional = build_roadmap(
        cashflow,
        RoadmapRequest(
            goal=SolverGoal(goal_id="g1", title="Quỹ học tập", target_amount_vnd=20_000_000, horizon_months=12),
            risk_level=4,
            monthly_budget_vnd=2_100_000,
        ),
    )
    assert fractional.phase1_months == 8
    assert fractional.transition_month_ef_vnd == 1_800_000
    assert fractional.transition_month_goal_vnd == 300_000
    assert {p.phase for p in fractional.phases} == {1, 2}
    for m in range(1, 13):
        monthly_sum = sum(
            p.monthly_contribution_vnd
            for p in fractional.phases
            if p.start_month <= m <= p.end_month
        )
        assert monthly_sum == 2_100_000

    # 2. T1 >= T_goal edge case: horizon 6 < T1 (8)
    too_short = build_roadmap(
        cashflow,
        RoadmapRequest(
            goal=SolverGoal(goal_id="g2", title="Laptop", target_amount_vnd=12_000_000, horizon_months=6),
            monthly_budget_vnd=2_100_000,
        ),
    )
    assert too_short.phase2_months == 0
    assert too_short.is_feasible is False
    assert too_short.suggested_extended_horizon_months == 6 + 8

    # 3. Long horizon 60m with Glide Path (BR-11) starting at month 49
    long_plan = build_roadmap(
        cashflow,
        RoadmapRequest(
            goal=SolverGoal(goal_id="house", title="Mua nhà", target_amount_vnd=120_000_000, horizon_months=60),
            risk_level=4,
            monthly_budget_vnd=2_000_000,
            ef_current_vnd=16_500_000,
        ),
    )
    assert long_plan.phase1_months == 0
    assert long_plan.glide_path_start_month == 49
    assert [p.phase for p in long_plan.phases] == [2, 3]
    assert long_plan.phases[1].annual_rate_pct == 5.3


def test_br07_br11_roadmap_http_endpoint(api_client) -> None:
    reviewed_history(api_client,
        "/api/v1/planner/sessions/rm-http/cashflow/analyze",
        json={"persona_id": "tuan_kiet", "consent_granted": True},
    ).raise_for_status()
    http_res = api_client.post(
        "/api/v1/planner/sessions/rm-http/plan/roadmap",
        json={
            "goal": {"goal_id": "house", "title": "Mua nhà", "target_amount_vnd": 500_000_000, "horizon_months": 60},
            "risk_level": 4,
        },
    )
    assert http_res.status_code == 200
    assert http_res.json()["glide_path_start_month"] == 49


def test_br15_nhnn_auth_policy_tiers_and_http(api_client) -> None:
    t1 = evaluate_auth_policy(
        AuthPolicyRequest(amount_vnd=5_000_000, destination_type="INTERNAL_OWN")
    )
    assert t1.tier == 1 and t1.requires_liveness_iso_30107 is False

    t2 = evaluate_auth_policy(
        AuthPolicyRequest(amount_vnd=10_000_000, destination_type="FUND_PURCHASE")
    )
    assert t2.tier == 2 and t2.methods == ["PIN", "SMART_OTP"]

    t3_single = evaluate_auth_policy(
        AuthPolicyRequest(amount_vnd=10_000_001, destination_type="INTERNAL_OWN")
    )
    t3_daily = evaluate_auth_policy(
        AuthPolicyRequest(amount_vnd=5_000_000, daily_cumulative_vnd=16_000_000, destination_type="INTERNAL_OWN")
    )
    t3_device = evaluate_auth_policy(
        AuthPolicyRequest(amount_vnd=100_000, destination_type="INTERNAL_OWN", is_new_device=True)
    )
    assert t3_single.tier == 3 and t3_single.requires_liveness_iso_30107 is True
    assert t3_daily.tier == 3 and t3_device.tier == 3

    resp = api_client.post(
        "/api/v1/planner/auth-policy/evaluate",
        json={"amount_vnd": 15_000_000, "destination_type": "FUND_PURCHASE"},
    )
    assert resp.status_code == 200
    assert resp.json()["tier"] == 3
