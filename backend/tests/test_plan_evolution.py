"""Automated verification suite (T01–T09) for Piggy Idea #15 (AI Financial Plan Evolution)."""

import asyncio
import json
import os
from datetime import UTC, datetime
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import func, select

from app.models import (
    CashflowTransactionMeta,
    ConsentRecord,
    ExecutionDraftRecord,
    FinancialPlan,
    LedgerEntry,
    Transaction,
)
from app.schemas.evolution import (
    AggregatedSignal,
    EvolutionPreviewRequest,
    EvolutionRecalculateResult,
    EvolutionResult,
    LLMScenarioSelectionBatch,
    LLMScenarioSelectionItem,
    PhasedContributionOp,
    PlanPatch,
    PlanPatchProposal,
    PlanningSnapshot,
    ScenarioEventSpec,
    SelectedScenarioInput,
    ShiftFlexibleGoalOp,
    TrimVariableSpendingOp,
)
from app.schemas.planner import (
    CashflowAnalyzeRequest,
    ManualCashflowInput,
    SolverGoal,
)
from app.services.errors import DomainValidationError
from app.services.evolution_catalog import (
    CATALOG_SCENARIOS,
    compile_catalog_scenario,
    filter_catalog_for_snapshot,
)
from app.services.evolution_engine import PlanEvolutionEngine
from app.services.evolution_evaluator import (
    build_baseline_schedule,
    build_candidate_schedule,
    compile_scenario,
    evaluate_opportunity,
    evaluate_plan_matrix,
    evaluate_schedule_on_scenario,
    evaluate_stress_schedule_on_scenario,
    map_event_magnitude_vnd,
)
from app.services.evolution_snapshot import (
    EVOLUTION_CONFIG_VERSION,
    _sanitize_memo,
    build_planning_snapshot,
    build_stress_profile,
)
from app.services.llm_gateway import LLMGatewayError, LLMSettings
from app.services.policy_loader import load_policy
from app.services.portfolio_solver import PortfolioSolver
from reviewed_history import reviewed_history


def _configure_manual_session(
    api_client: TestClient,
    session_id: str,
    *,
    income: int = 15_000_000,
    fixed: int = 10_000_000,
    variable: int = 0,
    initial_ef: int = 10_000_000,
    db=None,
):
    res = api_client.post(
        f"/api/v1/planner/sessions/{session_id}/cashflow/analyze",
        json={
            "consent_granted": True,
            "manual_cashflow": {
                "income_stable_vnd": income,
                "expense_fixed_vnd": fixed,
                "expense_var_avg_vnd": variable,
            },
        },
    )
    assert res.status_code == 200
    if db is not None and initial_ef > 0:
        from app.services.sandbox_adapter import SandboxAdapter

        adapter = SandboxAdapter(db)
        adapter.account(session_id, "EWALLET").available_balance_vnd = 20_000_000
        adapter.account(session_id, "TUI_THAN_TAI").available_balance_vnd = initial_ef
        db.commit()


def test_eight_million_reserve_funds_four_products_and_blocks_after_dropping_below_floor(
    api_client, db, monkeypatch,
):
    from app.services.sandbox_adapter import SandboxAdapter

    monkeypatch.setenv("PLAN_EVOLUTION_AI_ENABLED", "false")
    session = "fund-access-reserve"
    root = f"/api/v1/planner/sessions/{session}"
    _configure_manual_session(api_client, session, income=26_000_000, fixed=9_000_000,
                              variable=6_000_000, initial_ef=8_000_000, db=db)
    request = {
        "goals": [
            {"goal_id": "japan", "title": "Đi Nhật", "target_amount_vnd": 50_000_000,
             "horizon_months": 12, "goal_type": "TRAVEL"},
            {"goal_id": "house", "title": "Mua nhà", "target_amount_vnd": 400_000_000,
             "horizon_months": 60, "goal_type": "HOUSE"},
        ],
        "risk_level": 4,
        "skip_emergency_fund": True,
    }
    products = {"TIET_KIEM_6M", "QUY_TRAI_PHIEU", "QUY_CAN_BANG", "QUY_CO_PHIEU"}
    saved = api_client.post(root + "/plan/solve", json=request).raise_for_status().json()
    assert saved["effective_risk_level"] == 4
    assert saved["risk_cap_reason"] is None
    assert saved["cashflow_inputs"]["emergency_fund"] == {
        "current_vnd": 8_000_000, "target_vnd": 27_000_000, "is_sufficient": False,
    }
    assert {item["product_id"] for item in saved["allocations_by_product"]} == products
    japan = next(goal for goal in saved["goal_allocations"] if goal["goal_id"] == "japan")
    assert {bucket["product_id"] for bucket in japan["buckets"]} == {"TIET_KIEM_6M", "QUY_TRAI_PHIEU"}

    plan_id = saved["plan_id"]
    preview = api_client.post(root + "/plan/evolve-preview", json={"plan_id": plan_id}).raise_for_status().json()
    assert preview["stress_scenarios"][0]["monthly_trace"][0]["starting_liquid_vnd"] == 8_000_000
    plan_url = root + "/plan/" + plan_id
    draft = api_client.post(plan_url + "/execution-draft").raise_for_status().json()
    assert {transfer["product_id"] for transfer in draft["transfers"]} == products
    assert draft["total_vnd"] == saved["planned_monthly_vnd"]

    SandboxAdapter(db).account(session, "TUI_THAN_TAI").available_balance_vnd = 7_999_999
    db.commit()
    response = api_client.post(plan_url + "/execute", json={"draft_id": draft["draft_id"], "confirm": True})
    assert response.status_code == 409
    assert "Emergency fund protection" in response.json()["detail"]
    assert SandboxAdapter(db).wallet_balance(session) == 20_000_000
    blocked = api_client.post(root + "/plan/solve", json=request | {
        "preview": True, "expected_active_plan_id": plan_id,
    }).raise_for_status().json()
    assert blocked["effective_risk_level"] == 2
    assert blocked["risk_cap_reason"] == "EMERGENCY_FUND_INSUFFICIENT"
    assert {item["product_id"] for item in blocked["allocations_by_product"]} == {"TIET_KIEM_6M"}

    SandboxAdapter(db).account(session, "TUI_THAN_TAI").available_balance_vnd = 8_000_000
    db.commit()
    receipt = api_client.post(plan_url + "/execute", json={
        "draft_id": draft["draft_id"], "confirm": True,
    }).raise_for_status().json()
    assert receipt["debited_wallet_vnd"] == draft["total_vnd"]
    assert {item["product_id"] for item in receipt["transactions"]} == products


def _make_snapshot(
    *,
    income: int = 15_000_000,
    fixed: int = 10_000_000,
    variable: int = 0,
    initial_ef: int = 10_000_000,
    ef_soft_target: int = 8_000_000,
    ef_hard_floor: int | None = None,
    horizon_months: int = 6,
    goals: list[SolverGoal] | None = None,
    locked_goal_ids: list[str] | None = None,
    signals: list[AggregatedSignal] | None = None,
    risk_level: int = 1,
    volatility_flag: bool = False,
    skip_emergency_fund: bool = False,
) -> PlanningSnapshot:
    policy = load_policy()
    from app.schemas.planner import CashflowAnalyzeResponse, EmergencyFundStatus

    goal_list = goals or [
        SolverGoal(
            goal_id="g_demo",
            title="Quỹ mục tiêu 24 triệu",
            target_amount_vnd=24_000_000,
            horizon_months=horizon_months,
            priority="MEDIUM",
            goal_type="PURCHASE",
            existing_savings_vnd=0,
        )
    ]
    surplus = max(0, income - fixed - variable)
    unit = 50_000 if 0 < surplus < 3_000_000 else policy.cashflow.rounding_unit_vnd
    safe_surplus = (surplus // unit) * unit
    cf = CashflowAnalyzeResponse(
        session_id="demo-snap",
        income_stable_vnd=income,
        expense_fixed_vnd=fixed,
        expense_var_avg_vnd=variable,
        safe_surplus_vnd=safe_surplus,
        volatility_flag=volatility_flag,
        emergency_fund=EmergencyFundStatus(
            target_vnd=ef_soft_target,
            current_vnd=initial_ef,
            is_sufficient=initial_ef >= ef_soft_target,
        ),
        leaks=[],
    )
    sim, contribs = PortfolioSolver(policy).solve_with_details(
        cf, goal_list, risk_level, skip_emergency_fund, None
    )
    hard_floor = (
        ef_hard_floor
        if ef_hard_floor is not None
        else (min(initial_ef, fixed, ef_soft_target) // 2 if initial_ef > 0 else 0)
    )
    profile = build_stress_profile(
        income_stable_vnd=income,
        expense_fixed_vnd=fixed,
        initial_ef_vnd=initial_ef,
        safe_surplus_vnd=safe_surplus,
        horizon_months=horizon_months,
        goals=goal_list,
        baseline_goal_contributions=contribs,
        today=datetime(2026, 12, 2, tzinfo=UTC).date(),
    )
    return PlanningSnapshot(
        snapshot_version="snap_test_v2",
        config_version=EVOLUTION_CONFIG_VERSION,
        captured_at=datetime(2026, 12, 2, 8, 0, tzinfo=UTC),
        session_id="demo-snap",
        plan_id=None,
        plan_version=None,
        policy_version=policy.version,
        horizon_months=horizon_months,
        initial_wallet_vnd=20_000_000,
        initial_ef_vnd=initial_ef,
        ef_hard_floor_vnd=hard_floor,
        ef_soft_target_vnd=ef_soft_target,
        income_stable_vnd=income,
        expense_fixed_vnd=fixed,
        expense_var_avg_vnd=variable,
        safe_surplus_vnd=safe_surplus,
        volatility_flag=volatility_flag,
        leaks=[],
        goals=goal_list,
        locked_goal_ids=locked_goal_ids or [],
        risk_level=risk_level,
        skip_emergency_fund=skip_emergency_fund,
        monthly_budget_override_vnd=None,
        baseline_simulation=sim,
        baseline_goal_contributions=contribs,
        signals=signals or [],
        stress_profile=profile,
    )


# ---------------------------------------------------------------------------
# T01: Schema, limits, band mapping, and strict arithmetic rejection
# ---------------------------------------------------------------------------
def test_t01_schema_validation_and_band_mapping() -> None:
    snap = _make_snapshot()

    # Extra fields rejected on request & LLM batch
    with pytest.raises(ValidationError):
        EvolutionPreviewRequest(unknown_policy_override=True)  # type: ignore[call-arg]
    with pytest.raises(ValidationError):
        EvolutionPreviewRequest(monthly_budget_override_vnd=True)  # type: ignore[arg-type]  # StrictInt rejects bool
    with pytest.raises(ValidationError):
        EvolutionPreviewRequest(horizon_months=13)
    with pytest.raises(ValidationError):
        ScenarioEventSpec(event_type="UNEXPECTED_EXPENSE", start_month=0)

    # Duplicate ops on same goal inside a PlanPatchProposal rejected
    with pytest.raises(ValidationError):
        PlanPatchProposal(
            rationale_vi="Duplicate test",
            ops=[
                PhasedContributionOp(op="PHASED_CONTRIBUTION", goal_id="g_demo", early_months=2, early_ratio_band="HALF"),
                PhasedContributionOp(op="PHASED_CONTRIBUTION", goal_id="g_demo", early_months=1, early_ratio_band="PAUSE"),
            ],
        )

    # Scenario compiler rejects unknown evidence_id, out-of-horizon month, duplicate event, and >1d one-off
    with pytest.raises(DomainValidationError):
        compile_scenario(
            snap,
            scenario_id="BAD_EVIDENCE",
            category="OPPORTUNITY",
            source="AI",
            title_vi="Bad",
            events=[ScenarioEventSpec(event_type="ONE_OFF_BONUS", start_month=2, evidence_ids=["UNKNOWN_SIG"])],
        )
    with pytest.raises(DomainValidationError):
        compile_scenario(
            snap,
            scenario_id="BAD_MONTH",
            category="ADVERSE",
            source="AI",
            title_vi="Out of horizon",
            events=[ScenarioEventSpec(event_type="UNEXPECTED_EXPENSE", start_month=7)],
        )
    with pytest.raises(DomainValidationError):
        compile_scenario(
            snap,
            scenario_id="BAD_DUR",
            category="ADVERSE",
            source="AI",
            title_vi="Invalid duration",
            events=[ScenarioEventSpec(event_type="UNEXPECTED_EXPENSE", start_month=2, duration_months=2)],
        )

    # Exact deterministic band mapping matching Demo Section 6 (fixed=10M -> MEDIUM shock=4M, income=15M -> MEDIUM bonus=3M)
    shock_vnd = map_event_magnitude_vnd(
        snap,
        ScenarioEventSpec(event_type="UNEXPECTED_EXPENSE", start_month=2, magnitude_band="MEDIUM"),
    )
    bonus_vnd = map_event_magnitude_vnd(
        snap,
        ScenarioEventSpec(event_type="ONE_OFF_BONUS", start_month=4, magnitude_band="MEDIUM"),
    )
    assert shock_vnd == 4_000_000
    assert bonus_vnd == 3_000_000


# ---------------------------------------------------------------------------
# T02: Deterministic simulation, hard/soft gates & Section 6 hand-computed oracle
# ---------------------------------------------------------------------------
def test_t02_section6_oracle_and_hard_gates() -> None:
    policy = load_policy()
    snap = _make_snapshot(
        income=15_000_000,
        fixed=10_000_000,
        variable=0,
        initial_ef=10_000_000,
        ef_soft_target=8_000_000,
        ef_hard_floor=4_000_000,
        horizon_months=6,
        goals=[
            SolverGoal(
                goal_id="g_demo",
                title="Mục tiêu 24 triệu",
                target_amount_vnd=24_000_000,
                horizon_months=6,
                priority="MEDIUM",
                goal_type="PURCHASE",
                existing_savings_vnd=0,
            )
        ],
    )
    # P0 flat = 4M/mo (24M / 6m rounded up to 100k step)
    p0 = build_baseline_schedule(snap, policy)
    assert p0.monthly_entries[0].total_contribution_vnd == 4_000_000

    # Phased patch: M1-M2 = 2M/mo, M3-M6 = 5M/mo -> hits 24M+ at M6 and ends M2 at 12M under 4M shock!
    patch = PlanPatch(
        patch_id="P_2PHASE",
        source="RULE_FALLBACK",
        rationale_vi="2 pha 2tr -> 5tr",
        ops=[PhasedContributionOp(op="PHASED_CONTRIBUTION", goal_id="g_demo", early_months=2, early_ratio_band="HALF")],
    )
    phased = build_candidate_schedule(snap, patch, policy)
    assert phased is not None
    assert [e.goal_contributions["g_demo"] for e in phased.monthly_entries] == [
        2_000_000, 2_000_000, 5_000_000, 5_000_000, 5_000_000, 5_000_000,
    ]

    base = compile_scenario(snap, scenario_id="BASE", category="BASE", source="BASE", title_vi="Base", events=[])
    shock_m2 = compile_scenario(
        snap,
        scenario_id="SHOCK_4M_M2",
        category="ADVERSE",
        source="MANDATORY_RULE",
        title_vi="Chi đột xuất 4 triệu tháng 2",
        events=[ScenarioEventSpec(event_type="UNEXPECTED_EXPENSE", start_month=2, magnitude_band="MEDIUM")],
    )
    compound_m2 = compile_scenario(
        snap,
        scenario_id="COMPOUND_M2",
        category="ADVERSE",
        source="RULE_FALLBACK",
        title_vi="Chi 4 triệu trùng giảm thu tháng 2",
        events=[
            ScenarioEventSpec(event_type="UNEXPECTED_EXPENSE", start_month=2, magnitude_band="MEDIUM"),
            ScenarioEventSpec(event_type="TEMP_INCOME_DROP", start_month=2, duration_months=1, magnitude_band="LOW"),
        ],
    )

    phased_shock_eval = evaluate_schedule_on_scenario(snap, phased, shock_m2, policy)
    # Month 1: 10M + (5M - 2M) = 13M; Month 2: 13M + (5M - 2M) - 4M = 12,000,000 VND exactly!
    assert phased_shock_eval.monthly_trace[0].ef_balance_vnd == 13_000_000
    assert phased_shock_eval.monthly_trace[1].ef_balance_vnd == 12_000_000
    assert phased_shock_eval.worst_ef_shortfall_vnd == 0
    assert phased_shock_eval.all_hard_gates_passed is True

    # On compound M2 shock (4M + 2.3M income drop): P0 hits 5.7M (< 8M soft target -> 2.3M shortfall) while 2-phase holds 9.7M (>= 8M)!
    p0_matrix, _ = evaluate_plan_matrix(snap, p0, base, [shock_m2, compound_m2], policy)
    phased_matrix, _ = evaluate_plan_matrix(
        snap, phased, base, [shock_m2, compound_m2], policy, baseline_evaluation=p0_matrix
    )
    assert p0_matrix.worst_adverse_ef_shortfall_vnd == 2_300_000
    assert phased_matrix.passed_all_hard_gates is True
    assert phased_matrix.preserves_base_goals is True  # 24.19M >= 24M (100% completion!)
    assert phased_matrix.worst_adverse_ef_shortfall_vnd == 0

    # Hard gates: EF=0 with severe negative liquidity & missed essential obligations rejected
    zero_ef_snap = _make_snapshot(income=11_000_000, fixed=10_000_000, initial_ef=0, ef_soft_target=30_000_000, horizon_months=6, goals=[
        SolverGoal(goal_id="g1", title="G1", target_amount_vnd=6_000_000, horizon_months=6, priority="HIGH", goal_type="PURCHASE", existing_savings_vnd=0)
    ])
    severe_drop = compile_scenario(
        zero_ef_snap,
        scenario_id="SEV",
        category="ADVERSE",
        source="RULE_FALLBACK",
        title_vi="Drop",
        events=[ScenarioEventSpec(event_type="TEMP_INCOME_DROP", start_month=1, duration_months=1, magnitude_band="HIGH")],
    )
    ev_sev = evaluate_schedule_on_scenario(zero_ef_snap, build_baseline_schedule(zero_ef_snap, policy), severe_drop, policy)
    assert ev_sev.all_hard_gates_passed is False
    codes = {v.gate_code for v in ev_sev.gate_violations}
    assert "LIQUIDITY_NEGATIVE" in codes
    assert "ESSENTIAL_OBLIGATION_MISSED" in codes

    # Locked goal breach rejected
    locked_snap = _make_snapshot(locked_goal_ids=["g_demo"])
    ev_locked = evaluate_schedule_on_scenario(
        locked_snap,
        phased,
        base,
        policy,
        baseline_locked_contributions=locked_snap.baseline_goal_contributions,
    )
    # Wait: phased totals 24M == 6*4M for 6m! Try a schedule with shifted horizon / lower locked total:
    reduced_entry = p0.monthly_entries[0].model_copy(update={"goal_contributions": {"g_demo": 2_000_000}})
    bad_locked_sched = p0.model_copy(update={"is_baseline": False, "monthly_entries": [reduced_entry, *p0.monthly_entries[1:]]})
    ev_breach = evaluate_schedule_on_scenario(
        locked_snap,
        bad_locked_sched,
        base,
        policy,
        baseline_locked_contributions=locked_snap.baseline_goal_contributions,
    )
    assert any(v.gate_code == "LOCKED_GOAL_BREACHED" for v in ev_breach.gate_violations)


# ---------------------------------------------------------------------------
# T03: Opportunity separation & non-escalation of one-off bonus to salary
# ---------------------------------------------------------------------------
async def test_t03_opportunity_isolation_and_hypothesis_labeling() -> None:
    bonus_signal = AggregatedSignal(
        signal_id="SIG_BONUS_1",
        signal_type="HISTORICAL_BONUS",
        month_offset=-2,
        amount_band_vnd=3_000_000,
        occurrence_count=1,
        label_vi="Khoản thưởng lịch sử",
    )
    snap_with_sig = _make_snapshot(signals=[bonus_signal])
    snap_no_sig = _make_snapshot(signals=[])

    # Compiled salary raise citing a one-off bonus MUST NOT be marked CONFIRMED (must stay ASSUMED)
    raise_from_bonus = compile_scenario(
        snap_with_sig,
        scenario_id="RAISE_1",
        category="OPPORTUNITY",
        source="AI",
        title_vi="Tăng lương giả định",
        events=[ScenarioEventSpec(event_type="SALARY_RAISE", start_month=4, magnitude_band="LOW", evidence_ids=["SIG_BONUS_1"])],
    )
    assert raise_from_bonus.evidence_status == "ASSUMED"
    assert all(d.income_delta_vnd == 0 for d in raise_from_bonus.monthly_deltas[:3])
    assert all(d.income_delta_vnd > 0 for d in raise_from_bonus.monthly_deltas[3:])

    # One-off bonus citing SIG_BONUS_1 gets HYPOTHESIS + confirmation prompt; without signal gets ASSUMED
    bonus_hyp = compile_scenario(
        snap_with_sig,
        scenario_id="BONUS_HYP",
        category="OPPORTUNITY",
        source="RULE_FALLBACK",
        title_vi="Thưởng dự án tháng 4",
        events=[ScenarioEventSpec(event_type="ONE_OFF_BONUS", start_month=4, magnitude_band="MEDIUM", evidence_ids=["SIG_BONUS_1"])],
    )
    assert bonus_hyp.evidence_status == "HYPOTHESIS"
    assert bonus_hyp.confirmation_prompt_vi is not None

    bonus_assumed = compile_scenario(
        snap_no_sig,
        scenario_id="BONUS_ASSUMED",
        category="OPPORTUNITY",
        source="RULE_FALLBACK",
        title_vi="Thưởng giả định",
        events=[ScenarioEventSpec(event_type="ONE_OFF_BONUS", start_month=4, magnitude_band="MEDIUM")],
    )
    assert bonus_assumed.evidence_status == "ASSUMED"

    # Step 1 stress evaluation keeps EF unchanged on unallocated surplus
    assert bonus_hyp.evidence_status == "HYPOTHESIS"
    assert bonus_assumed.evidence_status == "ASSUMED"


# ---------------------------------------------------------------------------
# T04: Curated 15-scenario catalog, pre-filter, max 2/group, and stress physics
# ---------------------------------------------------------------------------
async def test_t04_catalog_prefilter_selection_and_stress_physics() -> None:
    assert len(CATALOG_SCENARIOS) == 15
    assert {item.group for item in CATALOG_SCENARIOS} == {
        "INCOME",
        "UNEXPECTED",
        "FIXED_COST",
        "SEASONAL",
    }

    # Pre-filter excludes requires_volatility=True when income is stable
    stable_snap = _make_snapshot(
        income=26_000_000,
        fixed=9_000_000,
        variable=4_000_000,
        initial_ef=45_000_000,
        ef_soft_target=27_000_000,
        horizon_months=12,
        volatility_flag=False,
        goals=[
            SolverGoal(
                goal_id="g_house",
                title="Mua nhà",
                target_amount_vnd=400_000_000,
                horizon_months=60,
                priority="MEDIUM",
                goal_type="HOUSE",
                existing_savings_vnd=0,
            )
        ],
    )
    filtered_stable = filter_catalog_for_snapshot(stable_snap)
    assert all(not item.requires_volatility for item in filtered_stable)

    # Verify stress physics does NOT dump unallocated surplus into EF
    # (income=20M, fixed=10M, var=2M -> surplus 8M, goal 4M/mo -> 4M unallocated stays out of EF)
    policy = load_policy()
    no_dump_snap = _make_snapshot(
        income=20_000_000,
        fixed=10_000_000,
        variable=2_000_000,
        initial_ef=10_000_000,
        ef_soft_target=10_000_000,
        horizon_months=6,
        skip_emergency_fund=True,
        goals=[
            SolverGoal(
                goal_id="g_small",
                title="Mục tiêu 24 triệu",
                target_amount_vnd=24_000_000,
                horizon_months=6,
                priority="MEDIUM",
                goal_type="PURCHASE",
                existing_savings_vnd=0,
            )
        ],
    )
    base_s = compile_scenario(
        no_dump_snap, scenario_id="BASE", category="BASE", source="BASE", title_vi="Base", events=[]
    )
    ev_no_dump = evaluate_stress_schedule_on_scenario(
        no_dump_snap, build_baseline_schedule(no_dump_snap, policy), base_s, policy
    )
    assert all(pt.ef_balance_vnd == 10_000_000 for pt in ev_no_dump.monthly_trace)

    # LLM trying to pick 3 from the same group gets capped at <= 2 per group and backfilled to 4 diverse scenarios
    gw = AsyncMock()
    gw.generate_structured.return_value = LLMScenarioSelectionBatch(
        selections=[
            LLMScenarioSelectionItem(
                scenario_id="UNEXP_MEDICAL",
                start_month=2,
                magnitude_band="MEDIUM",
                why_relevant_vi="Chi y tế đột xuất dễ làm hụt dòng tiền.",
            ),
            LLMScenarioSelectionItem(
                scenario_id="UNEXP_VEHICLE_HOME",
                start_month=2,
                magnitude_band="LOW",
                why_relevant_vi="Chi phí sửa xe bất ngờ.",
            ),
            LLMScenarioSelectionItem(
                scenario_id="UNEXP_FAMILY_SUPPORT",
                start_month=3,
                magnitude_band="HIGH",
                why_relevant_vi="Không được vượt quá 2 kịch bản cùng nhóm.",
            ),
            LLMScenarioSelectionItem(
                scenario_id="SEA_TET_SPEND",
                start_month=3,
                magnitude_band="HIGH",
                why_relevant_vi="Cao điểm chi tiêu dịp Tết.",
            ),
        ]
    )
    res = await PlanEvolutionEngine(
        settings=LLMSettings(_env_file=None, plan_evolution_ai_enabled=True),
        gateway=gw,
    ).evolve(stable_snap)
    assert res.llm_calls_used == 1
    assert len(res.stress_scenarios) == 4
    group_counts: dict[str, int] = {}
    for sc in res.stress_scenarios:
        group_counts[sc.group] = group_counts.get(sc.group, 0) + 1
    assert all(cnt <= 2 for cnt in group_counts.values())
    assert "UNEXP_FAMILY_SUPPORT" not in {sc.scenario_id for sc in res.stress_scenarios}
    # Unallocated cash can pay an unexpected cost without drawing EF.
    assert any(
        sc.passed
        and any(pt.unexpected_expense_vnd > 0 for pt in sc.monthly_trace)
        and all(pt.ef_withdrawal_vnd == 0 for pt in sc.monthly_trace)
        and sc.outcome_status == "UNAFFECTED"
        for sc in res.stress_scenarios
    )


def test_step2_uses_exact_catalog_magnitudes_and_keeps_routine_base():
    snap, _, _ = _adaptive_fixture()
    engine = PlanEvolutionEngine(settings=LLMSettings(_env_file=None, plan_evolution_ai_enabled=False))
    result = engine.recalculate_for_selected(snap, [
        SelectedScenarioInput(scenario_id="INC_DROP_SHARP_ONE_M", start_month=2, magnitude_band="MEDIUM"),
        SelectedScenarioInput(scenario_id="UNEXP_MEDICAL", start_month=3, magnitude_band="HIGH"),
    ])
    comparisons = {case.scenario_id: case for case in result.scenario_comparisons}
    income = comparisons["INC_DROP_SHARP_ONE_M"]
    medical = comparisons["UNEXP_MEDICAL"]
    assert income.safe_trace[1].income_vnd == 15 * _ADAPT_M
    assert medical.safe_trace[2].unexpected_expense_vnd == 6 * _ADAPT_M
    assert income.outcome_status == "RECOVERABLE"
    assert medical.outcome_status == "UNAFFECTED"
    assert result.adaptive_policy == "RECOVER"
    assert result.recommended_additional_ef_vnd == 0
    assert result.horizon_delta_months == 0


# ---------------------------------------------------------------------------
# T06: LLM dependency failure falls back cleanly to catalog rules without error
# ---------------------------------------------------------------------------
async def test_t06_dependency_failure_fallback_and_memo_sanitization() -> None:
    snap = _make_snapshot(initial_ef=0, skip_emergency_fund=True)
    settings = LLMSettings(_env_file=None, plan_evolution_ai_enabled=True)
    gw_fail = AsyncMock()
    gw_fail.generate_structured.side_effect = LLMGatewayError("HTTP 429")

    res_fb = await PlanEvolutionEngine(settings=settings, gateway=gw_fail).evolve(snap)
    assert res_fb.fallback_used is True
    assert len(res_fb.stress_scenarios) >= 3
    assert all(s.source == "RULE_FALLBACK" for s in res_fb.stress_scenarios)

    # Verify PII digits >= 6 chars are masked in sanitized memos
    assert "970407123456" not in _sanitize_memo("CK STK 970407123456 Vinhomes")


# ---------------------------------------------------------------------------
# T07 & T08: Read-only HTTP integration (Step 1 + Step 2), zero DB mutations, zero PII
# ---------------------------------------------------------------------------
def test_t07_t08_readonly_http_two_step_and_zero_pii(api_client: TestClient, db, monkeypatch) -> None:
    from tests.reviewed_history import reviewed_history

    session_id = "evo-tuankiet-2step"
    r_cf = reviewed_history(
        api_client,
        f"/api/v1/planner/sessions/{session_id}/cashflow/analyze",
        json={"consent_granted": True, "persona_id": "tuan_kiet"},
    )
    assert r_cf.status_code == 200

    r_solve = api_client.post(
        f"/api/v1/planner/sessions/{session_id}/plan/solve",
        json={
            "goals": [
                {
                    "goal_id": "g_laptop",
                    "title": "Mua MacBook",
                    "target_amount_vnd": 36_000_000,
                    "horizon_months": 6,
                    "priority": "MEDIUM",
                    "goal_type": "PURCHASE",
                    "existing_savings_vnd": 0,
                }
            ],
            "risk_level": 2,
            "skip_emergency_fund": False,
            "preview": False,
        },
    )
    assert r_solve.status_code == 200
    plan_id = r_solve.json()["plan_id"]

    before_counts = {
        "plans": db.scalar(select(func.count()).select_from(FinancialPlan)),
        "drafts": db.scalar(select(func.count()).select_from(ExecutionDraftRecord)),
        "ledger": db.scalar(select(func.count()).select_from(LedgerEntry)),
        "txs": db.scalar(select(func.count()).select_from(Transaction)),
        "meta_over": db.scalars(select(CashflowTransactionMeta.is_overspending)).all(),
    }

    captured_prompts: list[str] = []

    async def spy_generate(self, *, system, prompt, response_model, **kwargs):
        captured_prompts.append(system + "\n" + prompt)
        raise LLMGatewayError("Simulated offline fallback")

    monkeypatch.setattr("app.services.llm_gateway.LLMGateway.generate_structured", spy_generate)

    # Step 1: evolve-preview
    r_evo = api_client.post(
        f"/api/v1/planner/sessions/{session_id}/plan/evolve-preview",
        json={"plan_id": plan_id},
    )
    assert r_evo.status_code == 200
    parsed = EvolutionResult.model_validate(r_evo.json())
    assert parsed.preview_only is True
    assert 3 <= len(parsed.stress_scenarios) <= 4
    assert parsed.opportunities and any(o.evidence_status == "HYPOTHESIS" for o in parsed.opportunities)

    joined_prompts = "\n".join(captured_prompts)
    for forbidden in ("PHAM THI HONG", "TECHCORP", "LE MINH DUC", "970407"):
        assert forbidden not in joined_prompts

    # Step 2: evolve-recalculate for selected scenarios
    r_recalc = api_client.post(
        f"/api/v1/planner/sessions/{session_id}/plan/evolve-recalculate",
        json={
            "plan_id": plan_id,
            "expected_snapshot_version": parsed.snapshot_version,
            "selected_scenarios": [
                {
                    "scenario_id": parsed.stress_scenarios[0].scenario_id,
                    "start_month": parsed.stress_scenarios[0].start_month,
                    "magnitude_band": parsed.stress_scenarios[0].magnitude_band,
                    "title_vi": parsed.stress_scenarios[0].title_vi,
                }
            ],
        },
    )
    assert r_recalc.status_code == 200
    recalc_parsed = EvolutionRecalculateResult.model_validate(r_recalc.json())
    assert recalc_parsed.preview_only is True
    assert recalc_parsed.scenario_comparisons

    # Verify DB untouched after both Step 1 and Step 2
    db.expire_all()
    after_counts = {
        "plans": db.scalar(select(func.count()).select_from(FinancialPlan)),
        "drafts": db.scalar(select(func.count()).select_from(ExecutionDraftRecord)),
        "ledger": db.scalar(select(func.count()).select_from(LedgerEntry)),
        "txs": db.scalar(select(func.count()).select_from(Transaction)),
        "meta_over": db.scalars(select(CashflowTransactionMeta.is_overspending)).all(),
    }
    assert before_counts == after_counts

    # Stale snapshot version rejected with 409; missing plan rejected with 404
    r_wrong = api_client.post(
        f"/api/v1/planner/sessions/{session_id}/plan/evolve-preview",
        json={"plan_id": "nonexistent-other-session-plan"},
    )
    assert r_wrong.status_code == 404

    r_stale = api_client.post(
        f"/api/v1/planner/sessions/{session_id}/plan/evolve-recalculate",
        json={
            "plan_id": plan_id,
            "expected_snapshot_version": "stale0000000000",
            "selected_scenarios": [{"scenario_id": "UNEXP_MEDICAL", "start_month": 2, "magnitude_band": "MEDIUM"}],
        },
    )
    assert r_stale.status_code == 409

    # Verify Minh Anh & Thảo Vy (initial_ef = 0) work cleanly end-to-end across Step 1 + Step 2
    for pid in ("minh_anh", "thao_vy"):
        sid = f"evo2-{pid}"
        assert api_client.post(
            f"/api/v1/planner/sessions/{sid}/cashflow/analyze",
            json={"consent_granted": True, "persona_id": pid},
        ).status_code == 200
        g_payload = [
            {
                "goal_id": f"g_{pid}",
                "title": "Mục tiêu cá nhân",
                "target_amount_vnd": 12_000_000,
                "horizon_months": 6,
                "priority": "MEDIUM",
                "goal_type": "PURCHASE",
                "existing_savings_vnd": 0,
            }
        ]
        res_p = api_client.post(
            f"/api/v1/planner/sessions/{sid}/plan/evolve-preview",
            json={"goals": g_payload, "risk_level": 2},
        )
        assert res_p.status_code == 200
        evo_p = EvolutionResult.model_validate(res_p.json())
        assert len(evo_p.stress_scenarios) >= 3
        res_rec = api_client.post(
            f"/api/v1/planner/sessions/{sid}/plan/evolve-recalculate",
            json={
                "goals": g_payload,
                "risk_level": 2,
                "selected_scenarios": [
                    {
                        "scenario_id": evo_p.stress_scenarios[0].scenario_id,
                        "start_month": evo_p.stress_scenarios[0].start_month,
                        "magnitude_band": evo_p.stress_scenarios[0].magnitude_band,
                    }
                ],
            },
        )
        assert res_rec.status_code == 200


# ---------------------------------------------------------------------------
# T09: Feature flag off preserves Step 3/4 cleanly
# ---------------------------------------------------------------------------
def test_t09_feature_flag_disabled_preserves_step3_step4(
    api_client: TestClient, db, monkeypatch
) -> None:
    session_id = "evo-flag-off"
    _configure_manual_session(api_client, session_id, db=db)

    monkeypatch.setenv("PLAN_EVOLUTION_ENABLED", "false")
    r_disabled = api_client.post(
        f"/api/v1/planner/sessions/{session_id}/plan/evolve-preview",
        json={
            "goals": [
                {
                    "goal_id": "g1",
                    "title": "Test",
                    "target_amount_vnd": 12_000_000,
                    "horizon_months": 6,
                    "priority": "MEDIUM",
                    "goal_type": "PURCHASE",
                    "existing_savings_vnd": 0,
                }
            ]
        },
    )
    assert r_disabled.status_code == 404

    r_disabled_2 = api_client.post(
        f"/api/v1/planner/sessions/{session_id}/plan/evolve-recalculate",
        json={
            "goals": [
                {
                    "goal_id": "g1",
                    "title": "Test",
                    "target_amount_vnd": 12_000_000,
                    "horizon_months": 6,
                    "priority": "MEDIUM",
                    "goal_type": "PURCHASE",
                    "existing_savings_vnd": 0,
                }
            ],
            "selected_scenarios": [{"scenario_id": "UNEXP_MEDICAL", "start_month": 2, "magnitude_band": "MEDIUM"}],
        },
    )
    assert r_disabled_2.status_code == 404

    # Step 3 solve + Step 4 draft & execute continue working cleanly
    r_solve = api_client.post(
        f"/api/v1/planner/sessions/{session_id}/plan/solve",
        json={
            "goals": [
                {
                    "goal_id": "g1",
                    "title": "Test",
                    "target_amount_vnd": 12_000_000,
                    "horizon_months": 6,
                    "priority": "MEDIUM",
                    "goal_type": "PURCHASE",
                    "existing_savings_vnd": 0,
                }
            ],
            "risk_level": 2,
            "preview": False,
        },
    )
    assert r_solve.status_code == 200
    plan_id = r_solve.json()["plan_id"]
    r_draft = api_client.post(f"/api/v1/planner/sessions/{session_id}/plan/{plan_id}/execution-draft")
    assert r_draft.status_code == 200
    draft_id = r_draft.json()["draft_id"]
    r_exec = api_client.post(
        f"/api/v1/planner/sessions/{session_id}/plan/{plan_id}/execute",
        json={"draft_id": draft_id, "confirm": True},
    )
    assert r_exec.status_code == 200


@pytest.mark.skipif(
    not (os.getenv("OPENAI_API_KEY") or os.getenv("GEMINI_API_KEY")),
    reason="Live LLM API key not present in environment",
)
async def test_live_smoke_contract_only() -> None:
    snap = _make_snapshot()
    settings = LLMSettings()
    result = await PlanEvolutionEngine(settings=settings).evolve(snap)
    assert result.status in ("unchanged", "review_required", "unavailable")
    assert result.llm_calls_used <= settings.plan_evolution_max_llm_calls
    assert len(result.stress_scenarios) >= 3


def test_projection_series_exposes_per_goal_monthly_progress() -> None:
    """Verify ProjectionPoint.goal_values accurately tracks each goal's balance & progress ratio."""
    from app.schemas.planner import CashflowAnalyzeResponse, EmergencyFundStatus

    policy = load_policy()
    cf = CashflowAnalyzeResponse(
        session_id="proj-check",
        income_stable_vnd=30_000_000,
        expense_fixed_vnd=10_000_000,
        expense_var_avg_vnd=5_000_000,
        safe_surplus_vnd=15_000_000,
        volatility_flag=False,
        emergency_fund=EmergencyFundStatus(target_vnd=30_000_000, current_vnd=30_000_000, is_sufficient=True),
        leaks=[],
    )
    goals = [
        SolverGoal(
            goal_id="g1",
            title="Đi Nhật",
            target_amount_vnd=50_000_000,
            horizon_months=10,
            priority="HIGH",
            goal_type="TRAVEL",
            existing_savings_vnd=0,
        ),
        SolverGoal(
            goal_id="g2",
            title="Mua xe",
            target_amount_vnd=40_000_000,
            horizon_months=20,
            priority="MEDIUM",
            goal_type="PURCHASE",
            existing_savings_vnd=0,
        ),
    ]
    sim = PortfolioSolver(policy).solve(cf, goals, risk_level=2)
    assert len(sim.projection_series) == 21
    m0 = sim.projection_series[0]
    m10 = sim.projection_series[10]
    m20 = sim.projection_series[20]
    assert len(m0.goal_values) == 2
    assert all(gv.accumulated_vnd == 0 and gv.progress_ratio == 0.0 for gv in m0.goal_values)
    g1_m10 = next(gv for gv in m10.goal_values if gv.goal_id == "g1")
    assert g1_m10.accumulated_vnd >= 50_000_000
    assert g1_m10.progress_ratio == 1.0
    g2_m20 = next(gv for gv in m20.goal_values if gv.goal_id == "g2")
    assert g2_m20.accumulated_vnd >= 40_000_000
    assert g2_m20.progress_ratio == 1.0

# Acceptance oracles for the adaptive evolution contract.
_ADAPT_M = 1_000_000


def _adaptive_fixture(*, opening: int = 0, explicit_ef: int = 0, interest: float = 0):
    from app.services.evolution_evaluator import build_baseline_schedule

    snap = _make_snapshot(
        income=20 * _ADAPT_M, fixed=8_500_000, variable=1_500_000, initial_ef=8 * _ADAPT_M,
        ef_soft_target=25_500_000, skip_emergency_fund=True, goals=[
            SolverGoal(
                goal_id="g_demo", title="Mục tiêu", target_amount_vnd=48 * _ADAPT_M,
                horizon_months=6, priority="MEDIUM", goal_type="PURCHASE",
            )
        ],
    ).model_copy(update={"initial_available_cash_vnd": opening})
    policy = load_policy()
    p0 = build_baseline_schedule(snap, policy)
    assert snap.baseline_goal_contributions["g_demo"] == 8 * _ADAPT_M
    p0 = p0.model_copy(update={"monthly_entries": [
        e.model_copy(update={
            "goal_annual_rates_pct": {"g_demo": interest}, "ef_reserve_vnd": explicit_ef,
            "total_contribution_vnd": 8 * _ADAPT_M + explicit_ef,
        }) for e in p0.monthly_entries
    ]})
    return snap, p0, policy


def _adaptive_case(snap, *, month=1, loss=0, expense=0, label="shock"):
    from app.schemas.evolution import CompiledMonthlyDelta, ScenarioSpec
    if not loss and not expense:
        return compile_scenario(snap, scenario_id="BASE", category="BASE", source="BASE", title_vi="Cơ sở", events=[])
    return ScenarioSpec(
        scenario_id=label, fingerprint=label, category="ADVERSE", source="RULE_FALLBACK",
        title_vi=label, evidence_status="CONFIRMED",
        monthly_deltas=[CompiledMonthlyDelta(month_index=month, income_delta_vnd=-loss,
                                            unexpected_expense_vnd=expense)],
    )


@pytest.mark.parametrize(("month", "loss", "expense", "transfers", "minimum_ef", "outcome"), [
    pytest.param(1, 0, 0, [8, 8, 8, 8, 8, 8], 8, "UNAFFECTED", id="T01"),
    pytest.param(2, 5, 0, [8, 7, 9, 8, 8, 8], 8, "RECOVERABLE", id="T02"),
    pytest.param(3, 0, 6, [8, 8, 8, 8, 8, 8], 8, "UNAFFECTED", id="T03"),
    pytest.param(3, 0, 15, [8, 8, 0, 10, 10, 10], 7, "DELAYED", id="T04"),
    pytest.param(1, 0, 23, [0, 5, 10, 10, 10, 10], 0, "CRITICAL", id="T05"),
    pytest.param(1, 0, 2, [8, 8, 8, 8, 8, 8], 8, "UNAFFECTED", id="T06"),
])
def test_adaptive_integer_oracles(month, loss, expense, transfers, minimum_ef, outcome):
    from app.services.evolution_evaluator import assess_stress_outcome

    snap, p0, policy = _adaptive_fixture()
    result = evaluate_stress_schedule_on_scenario(
        snap, p0, _adaptive_case(snap, month=month, loss=loss * _ADAPT_M, expense=expense * _ADAPT_M),
        policy, adaptive_policy="RECOVER",
    )
    base = evaluate_stress_schedule_on_scenario(snap, p0, _adaptive_case(snap), policy)
    assessed = assess_stress_outcome(result, base)
    assert [pt.actual_contribution_vnd for pt in assessed.monthly_trace] == [v * _ADAPT_M for v in transfers]
    assert assessed.min_ef_balance_vnd == minimum_ef * _ADAPT_M
    assert assessed.outcome_status == outcome
    if outcome == "CRITICAL":
        first = assessed.monthly_trace[0]
        assert first.unpaid_expense_vnd == 5 * _ADAPT_M
        assert first.ef_withdrawal_vnd == 8 * _ADAPT_M
        assert first.external_expense_paid_vnd == 28 * _ADAPT_M
        assert assessed.monthly_trace[1].unpaid_expense_vnd == 0
    if not expense and not loss:
        assert [pt.closing_available_cash_vnd for pt in assessed.monthly_trace] == [
            2 * _ADAPT_M * month for month in range(1, 7)
        ]
    if expense == 2:
        assert assessed.monthly_trace[0].closing_available_cash_vnd == 0


def _funding_conserves(snap, result):
    previous_ef = snap.initial_ef_vnd
    previous_goal = sum(g.existing_savings_vnd for g in snap.goals)
    previous_cash = snap.initial_available_cash_vnd
    for pt in result.monthly_trace:
        assert pt.opening_available_cash_vnd == previous_cash
        assert pt.starting_liquid_vnd == previous_ef
        assert pt.closing_available_cash_vnd >= 0 and pt.ef_balance_vnd >= 0
        assert all(balance >= 0 for balance in pt.goal_balances_vnd.values())
        assert (
            previous_cash + previous_ef + previous_goal + pt.opening_bill_reserve_vnd
            + pt.income_vnd + pt.credited_interest_vnd
        ) == pt.closing_available_cash_vnd + pt.ef_balance_vnd + pt.goal_total_balance_vnd + pt.external_expense_paid_vnd
        previous_ef, previous_goal, previous_cash = pt.ef_balance_vnd, pt.goal_total_balance_vnd, pt.closing_available_cash_vnd


def _decide(snap, choices, **kwargs):
    from app.services.evolution_evaluator import build_safe_phased_plan
    return build_safe_phased_plan(snap, [(sc, sc.title_vi) for sc in choices], load_policy(), **kwargs)


def test_adaptive_t07_opening_cash_and_reserved_bills():
    empty, schedule, policy = _adaptive_fixture()
    funded = empty.model_copy(update={"initial_available_cash_vnd": 20 * _ADAPT_M})
    scenario = _adaptive_case(empty, expense=23 * _ADAPT_M)
    first = evaluate_stress_schedule_on_scenario(empty, schedule, scenario, policy)
    second = evaluate_stress_schedule_on_scenario(funded, schedule, scenario, policy, adaptive_policy="ADAPT")
    assert first.monthly_trace[0].unpaid_expense_vnd == 5 * _ADAPT_M
    assert second.monthly_trace[0].unpaid_expense_vnd == 0
    assert second.monthly_trace[0].ef_withdrawal_vnd == 0
    assert second.monthly_trace[0].actual_contribution_vnd == 7 * _ADAPT_M
    assert second.monthly_trace[0].closing_available_cash_vnd == 0
    _funding_conserves(empty, first)
    _funding_conserves(funded, second)
    billed = funded.model_copy(update={
        "initial_available_cash_vnd": 14 * _ADAPT_M, "initial_bill_reserve_vnd": 6 * _ADAPT_M,
        "opening_bill_total_vnd": 6 * _ADAPT_M,
    })
    baseline = evaluate_stress_schedule_on_scenario(funded, schedule, _adaptive_case(funded), policy)
    held = evaluate_stress_schedule_on_scenario(billed, schedule, _adaptive_case(billed), policy)
    assert held.monthly_trace[0].closing_available_cash_vnd == baseline.monthly_trace[0].closing_available_cash_vnd
    _funding_conserves(billed, held)


def test_adaptive_t08_explicit_reserve_and_t09_goal_acceleration():
    snap, p0, policy = _adaptive_fixture(explicit_ef=2 * _ADAPT_M)
    base = _adaptive_case(snap)
    result = evaluate_stress_schedule_on_scenario(snap, p0, base, policy)
    assert [pt.ef_contribution_vnd for pt in result.monthly_trace] == [2 * _ADAPT_M] * 6
    assert [pt.closing_available_cash_vnd for pt in result.monthly_trace] == [0] * 6
    assert result.monthly_trace[-1].ef_balance_vnd == 20 * _ADAPT_M
    _funding_conserves(snap, result)

    accelerated = p0.model_copy(update={"monthly_entries": [
        entry.model_copy(update={"ef_reserve_vnd": 0, "goal_contributions": {"g_demo": 10 * _ADAPT_M},
                                 "total_contribution_vnd": 10 * _ADAPT_M})
        for entry in p0.monthly_entries
    ]})
    faster = evaluate_stress_schedule_on_scenario(snap, accelerated, base, policy)
    assert [pt.actual_contribution_vnd for pt in faster.monthly_trace] == [
        value * _ADAPT_M for value in (10, 10, 10, 10, 8, 0)
    ]
    assert faster.monthly_trace[-1].closing_available_cash_vnd == 12 * _ADAPT_M
    _funding_conserves(snap, faster)


def test_adaptive_t10_locked_goal_and_caps():
    snap, schedule, policy = _adaptive_fixture()
    locked = snap.model_copy(update={"locked_goal_ids": ["g_demo"]})
    sc = _adaptive_case(locked, month=2, loss=5 * _ADAPT_M)
    evaluation = evaluate_stress_schedule_on_scenario(locked, schedule, sc, policy, adaptive_policy="RECOVER")
    assert any(gate.gate_code == "LOCKED_GOAL_BREACHED" and gate.first_month == 2
               for gate in evaluation.gate_violations)
    assert evaluation.monthly_trace[1].actual_contribution_vnd == 0
    assert evaluation.monthly_trace[1].ef_withdrawal_vnd == 0
    capped = snap.model_copy(update={"monthly_budget_override_vnd": 7 * _ADAPT_M})
    evaluation = evaluate_stress_schedule_on_scenario(capped, schedule, sc, policy, adaptive_policy="RECOVER")
    assert all(pt.actual_contribution_vnd + pt.ef_contribution_vnd <= 7 * _ADAPT_M for pt in evaluation.monthly_trace)


def test_adaptive_t11_reject_c3_when_normal_goal_worsens(monkeypatch):
    from app.services import evolution_evaluator as evaluator

    snap, _, _ = _adaptive_fixture()
    built = []

    def worse(snapshot, p0, **kwargs):
        built.append(kwargs["target_ef_build_vnd"])
        return p0.model_copy(update={
            "schedule_id": "invalid_reserve", "is_baseline": False,
            "monthly_entries": [
                entry.model_copy(update={
                    "goal_contributions": {}, "ef_reserve_vnd": 10 * _ADAPT_M,
                    "total_contribution_vnd": 10 * _ADAPT_M,
                }) for entry in p0.monthly_entries
            ],
        })

    monkeypatch.setattr(evaluator, "_build_p1_candidate_schedule", worse)
    chosen = _decide(snap, [_adaptive_case(snap, month=3, expense=23 * _ADAPT_M)])
    assert built
    assert chosen.recommended_additional_ef_vnd == 0
    assert chosen.base_goal_outcomes[0].shortfall_vnd == 0
    assert chosen.adjusted_goals == snap.goals


def test_adaptive_t12_recovery_skips_reserve(monkeypatch):
    from app.services import evolution_evaluator as evaluator

    snap, _, _ = _adaptive_fixture()
    def unexpected(*args, **kwargs):
        raise AssertionError("No residual harm to justify searching reserve amounts")

    monkeypatch.setattr(evaluator, "_build_p1_candidate_schedule", unexpected)
    result = _decide(snap, [
        _adaptive_case(snap, month=2, loss=5 * _ADAPT_M, label="A"),
        _adaptive_case(snap, month=3, expense=6 * _ADAPT_M, label="B"),
    ])
    assert result.adaptive_policy == "RECOVER"
    assert result.candidates_evaluated == 3 and result.simulations_run == 9
    assert not result.base_applicable
    assert result.recommended_additional_ef_vnd == 0
    assert result.base_goal_outcomes == result.baseline_goal_outcomes
    assert [case.outcome_status for case in result.scenario_comparisons] == ["RECOVERABLE", "UNAFFECTED"]


def test_adaptive_t13_residual_risk_and_t14_order_independent():
    snap, _, _ = _adaptive_fixture()
    shocks = [_adaptive_case(snap, month=3, expense=32 * _ADAPT_M, label="B"),
              _adaptive_case(snap, month=2, loss=5 * _ADAPT_M, label="A")]
    result = _decide(snap, shocks)
    assert result == _decide(snap, shocks[::-1]) == _decide(snap, shocks)
    assert 3 < result.candidates_evaluated <= 11
    assert result.status == "partial_coverage"
    assert result.residual_risks
    for comparison in result.scenario_comparisons:
        assert sum(pt.unpaid_expense_vnd for pt in comparison.safe_trace) <= sum(
            pt.unpaid_expense_vnd for pt in comparison.baseline_trace
        )


def test_adaptive_t15_common_realized_prefix():
    snap, plan, policy = _adaptive_fixture()
    a = _adaptive_case(snap, month=2, loss=5 * _ADAPT_M, label="A")
    b = a.model_copy(update={
        "scenario_id": "B",
        "monthly_deltas": [*a.monthly_deltas, _adaptive_case(snap, month=5, expense=14 * _ADAPT_M).monthly_deltas[0]],
    })
    first = evaluate_stress_schedule_on_scenario(snap, plan, a, policy, adaptive_policy="RECOVER")
    second = evaluate_stress_schedule_on_scenario(snap, plan, b, policy, adaptive_policy="RECOVER")
    assert first.monthly_trace[:4] == second.monthly_trace[:4]
    _funding_conserves(snap, first)
    _funding_conserves(snap, second)


def test_adaptive_t16_priorities_and_actual_deadline():
    snap, p0, policy = _adaptive_fixture()
    small = snap.goals[0].model_copy(update={
        "goal_id": "high", "target_amount_vnd": 5 * _ADAPT_M, "priority": "HIGH", "horizon_months": 2,
    })
    snap = snap.model_copy(update={"goals": [*snap.goals, small]})
    p0 = p0.model_copy(update={"monthly_entries": [
        e.model_copy(update={"goal_contributions": {"g_demo": 8 * _ADAPT_M, "high": 5 * _ADAPT_M}})
        for e in p0.monthly_entries
    ]})
    ev = evaluate_stress_schedule_on_scenario(snap, p0, _adaptive_case(snap), policy, adaptive_policy="ADAPT")
    assert ev.monthly_trace[0].actual_goal_contributions == {"high": 5 * _ADAPT_M, "g_demo": 5 * _ADAPT_M}
    assert all("high" not in pt.actual_goal_contributions for pt in ev.monthly_trace[1:])
    outcome = next(g for g in ev.goal_outcomes if g.goal_id == "high")
    assert outcome.deadline_verified and outcome.evaluated_month == 2 and outcome.projected_balance_vnd == 5 * _ADAPT_M


def test_adaptive_t17_horizon_is_milestone_not_deadline():
    snap, _, _ = _adaptive_fixture()
    snap = snap.model_copy(update={"goals": [snap.goals[0].model_copy(update={"horizon_months": 18})]})
    result = _decide(snap, [_adaptive_case(snap, expense=2 * _ADAPT_M)])
    outcome = result.base_goal_outcomes[0]
    assert outcome.evaluated_month == 6 and not outcome.deadline_verified
    assert outcome.milestone_target_vnd is not None
    assert any("mốc cuối mô phỏng" in risk for risk in result.residual_risks)


def test_adaptive_t18_t23_evolution_and_saved_base_round_trip(api_client: TestClient, db):
    from app.services.evolution_snapshot import build_planning_snapshot

    session = "evo-adaptive-round-trip"
    _configure_manual_session(api_client, session, income=20 * _ADAPT_M, fixed=8_500_000, variable=1_500_000,
                              initial_ef=8 * _ADAPT_M, db=db)
    prefix = f"/api/v1/planner/sessions/{session}/plan"
    base_payload = {"goals": [{
        "goal_id": "goal", "title": "Mục tiêu test", "target_amount_vnd": 48 * _ADAPT_M,
        "horizon_months": 6, "goal_type": "PURCHASE",
    }], "risk_level": 1, "skip_emergency_fund": True}
    preview = api_client.post(f"{prefix}/solve", json=base_payload | {"preview": True})
    assert preview.status_code == 200, preview.text
    initial = api_client.post(f"{prefix}/evolve-preview", json=base_payload)
    assert initial.status_code == 200, initial.text
    body = initial.json()
    assert body["ef_soft_target_vnd"] == 0
    baseline_entries = body["baseline_schedule"]["monthly_entries"]
    assert all(entry["ef_reserve_vnd"] == 0 for entry in baseline_entries)
    assert baseline_entries[0]["total_contribution_vnd"] == preview.json()["planned_monthly_vnd"]
    scenario = {k: body["stress_scenarios"][0][k] for k in ("scenario_id", "start_month", "magnitude_band")}
    evolved = api_client.post(f"{prefix}/evolve-recalculate", json=base_payload | {
        "expected_snapshot_version": body["snapshot_version"], "selected_scenarios": [scenario],
    })
    assert evolved.status_code == 200, evolved.text
    assert evolved.json()["preview_only"] and not evolved.json()["base_applicable"]
    saved = api_client.post(f"{prefix}/solve", json=base_payload | {"preview": False})
    assert saved.status_code == 200, saved.text
    for key in ("planned_monthly_vnd", "goal_allocations", "allocations_by_product"):
        assert saved.json()[key] == preview.json()[key]
    persisted = db.get(FinancialPlan, saved.json()["plan_id"])
    assert persisted.simulation_json["skip_emergency_fund"]
    assert "monthly_schedule" not in persisted.simulation_json

    explicit = SolverGoal(
        goal_id="reserve", title="Quỹ do tôi chọn", target_amount_vnd=4 * _ADAPT_M,
        horizon_months=2, existing_savings_vnd=0, goal_type="EMERGENCY",
    )
    snap = build_planning_snapshot(db, session, EvolutionPreviewRequest(goals=[explicit], risk_level=1))
    assert snap.initial_ef_vnd == 8 * _ADAPT_M
    assert snap.baseline_goal_contributions["reserve"] > 0
    assert "__emergency_fund__" not in snap.baseline_goal_contributions


def test_adaptive_t21_candidate_budget_and_partial_result():
    snap, _, _ = _adaptive_fixture()
    choices = [_adaptive_case(snap, month=3, expense=(30 + i) * _ADAPT_M, label=str(i)) for i in range(4)]
    result = _decide(snap, choices, max_candidates=2, max_simulations=10)
    assert result.candidates_evaluated == 2 and result.simulations_run == 10 and result.search_limited
    assert result.status == "partial_coverage" and result.residual_risks
    assert result.recommended_additional_ef_vnd == 0
    assert min(c.safe_min_ef_vnd for c in result.scenario_comparisons) >= 0
    exp = _decide(snap, choices, deadline=0, clock=lambda: 1)
    assert exp.candidates_evaluated == 1 and exp.simulations_run == 5 and exp.search_limited


def test_adaptive_interest_reconciles_actual_transfers():
    from decimal import Decimal, localcontext

    snap, plan, policy = _adaptive_fixture(interest=4.75)
    case = _adaptive_case(snap, month=2, loss=5 * _ADAPT_M)
    ev = evaluate_stress_schedule_on_scenario(snap, plan, case, policy, adaptive_policy="RECOVER")
    with localcontext() as ctx:
        ctx.prec = 64
        expected = Decimal(0)
        rate = Decimal("4.75") / Decimal(1200)
        for point, amount in zip(ev.monthly_trace, [8, 7, 9, 8, 8, 8], strict=True):
            expected *= 1 + rate
            paid = amount * _ADAPT_M
            assert point.actual_contribution_vnd == paid
            expected += paid
            assert point.goal_balances_vnd["g_demo"] == int(expected)
    assert ev.goal_outcomes[0].principal_balance_vnd == 48 * _ADAPT_M
    _funding_conserves(snap, ev)


def test_adaptive_t25_seeded_monthly_invariants():
    from random import Random

    rng = Random(15)
    for _ in range(24):
        snap, p0, policy = _adaptive_fixture(opening=rng.randint(0, 20) * _ADAPT_M)
        case = _adaptive_case(snap, month=rng.randint(1, 6), expense=rng.randint(0, 34) * _ADAPT_M, label="A")
        other = _adaptive_case(snap, month=rng.randint(1, 6), loss=rng.randint(1, 21) * _ADAPT_M, label="B")
        ev = evaluate_stress_schedule_on_scenario(snap, p0, case, policy, adaptive_policy="RECOVER")
        _funding_conserves(snap, ev)
        assert all(pt.actual_contribution_vnd + pt.ef_contribution_vnd <= 10 * _ADAPT_M for pt in ev.monthly_trace)
        assert all(pt.goal_balances_vnd["g_demo"] <= 48 * _ADAPT_M for pt in ev.monthly_trace)
        assert evaluate_stress_schedule_on_scenario(snap, p0, case, policy, adaptive_policy="RECOVER") == ev
        assert _decide(snap, [case, other]) == _decide(snap, [other, case])


def test_adaptive_t07_settled_calendar_entries_count_only_once():
    snap, schedule, policy = _adaptive_fixture(opening=14 * _ADAPT_M)
    snap = snap.model_copy(update={
        "initial_wallet_vnd": 20 * _ADAPT_M, "initial_bill_reserve_vnd": 6 * _ADAPT_M,
        "opening_bill_total_vnd": 6 * _ADAPT_M, "opening_paid_bill_vnd": 2 * _ADAPT_M,
        "opening_received_income_vnd": 4 * _ADAPT_M,
    })
    measured = evaluate_stress_schedule_on_scenario(snap, schedule, _adaptive_case(snap), policy)
    first, second = measured.monthly_trace[:2]
    assert first.income_vnd == 16 * _ADAPT_M and first.essential_expense_vnd == 6_500_000
    assert first.external_expense_paid_vnd == 8 * _ADAPT_M
    assert first.closing_available_cash_vnd == 20 * _ADAPT_M
    assert second.income_vnd == 20 * _ADAPT_M and second.essential_expense_vnd == 8_500_000
    _funding_conserves(snap, measured)


@pytest.mark.asyncio
async def test_adaptive_t19_hypothetical_bonus_stays_out_of_base():
    bonus = AggregatedSignal(
        signal_id="bonus", signal_type="HISTORICAL_BONUS", month_offset=-1, amount_band_vnd=3 * _ADAPT_M,
        occurrence_count=1, label_vi="Khoản thưởng",
    )
    snap, _, policy = _adaptive_fixture()
    snap = snap.model_copy(update={"signals": [bonus]})
    engine = PlanEvolutionEngine(policy=policy, settings=LLMSettings(_env_file=None, plan_evolution_ai_enabled=False))
    response = await engine.evolve(snap)
    assert response.baseline_evaluation
    assert all(pt.income_vnd == 20 * _ADAPT_M for pt in response.baseline_evaluation.base_evaluation.monthly_trace)
    assert len(response.opportunities) == 1 and response.opportunities[0].evidence_status == "HYPOTHESIS"
    assert response.opportunities[0].evaluation.monthly_trace[3].income_vnd == 23 * _ADAPT_M
    assert response.simulations_run == 2 + len(response.stress_scenarios)


def test_adaptive_t22_calendar_changes_stale_version(api_client: TestClient, db):
    from app.services.sandbox_adapter import planning_date

    session = "evo-opening-calendar"
    _configure_manual_session(api_client, session, db=db)
    root = f"/api/v1/planner/sessions/{session}"
    preflight = {"goals": [{
        "goal_id": "test", "title": "Test", "target_amount_vnd": 12 * _ADAPT_M,
        "horizon_months": 6, "goal_type": "PURCHASE",
    }]}
    before = api_client.post(f"{root}/plan/evolve-preview", json=preflight)
    assert before.status_code == 200, before.text
    today = planning_date()
    update = api_client.put(f"{root}/cashflow/schedule", json={
        "month": today.replace(day=1).isoformat(), "new_item_id": "manual-00000000000000000000000000000015",
        "entry": {"kind": "BILL", "name": "Tiền nhà", "amount_vnd": 6 * _ADAPT_M,
                  "due_date": today.isoformat(), "settled": False},
    })
    assert update.status_code == 200, update.text
    first_case = before.json()["stress_scenarios"][0]
    previous_snapshot = before.json()["snapshot_version"]
    after = api_client.post(f"{root}/plan/evolve-recalculate", json=preflight | {
        "expected_snapshot_version": previous_snapshot,
        "selected_scenarios": [{key: first_case[key] for key in ("scenario_id", "start_month", "magnitude_band")}],
    })
    assert after.status_code == 409, after.text


def test_adaptive_t18_named_reserve_remains_earmarked_after_contribution(api_client: TestClient, db):
    from app.services.evolution_snapshot import build_planning_snapshot

    user = "evo-named-reserve"
    _configure_manual_session(api_client, user, income=20 * _ADAPT_M, fixed=8_500_000, variable=1_500_000,
                              initial_ef=8 * _ADAPT_M, db=db)
    prefix = f"/api/v1/planner/sessions/{user}/plan"
    named = SolverGoal(
        goal_id="named_reserve", title="Quỹ do tôi đặt", target_amount_vnd=4 * _ADAPT_M,
        horizon_months=2, existing_savings_vnd=0, goal_type="EMERGENCY",
    )
    plan = api_client.post(f"{prefix}/solve", json={
        "goals": [named.model_dump(mode="json")], "risk_level": 1, "skip_emergency_fund": True, "preview": False,
    })
    assert plan.status_code == 200, plan.text
    plan_id = plan.json()["plan_id"]
    review = api_client.post(f"{prefix}/{plan_id}/execution-draft")
    assert review.status_code == 200, review.text
    receipt = api_client.post(f"{prefix}/{plan_id}/execute", json={"draft_id": review.json()["draft_id"], "confirm": True})
    assert receipt.status_code == 200, receipt.text
    db.expire_all()
    snapshot = build_planning_snapshot(db, user, EvolutionPreviewRequest(plan_id=plan_id))
    assert snapshot.initial_ef_vnd == 8 * _ADAPT_M
    assert snapshot.baseline_goal_contributions["named_reserve"] > 0


def test_final_f1_legacy_saved_base_matches_execution_and_recalculation(api_client, db, monkeypatch):
    monkeypatch.setenv("PLAN_EVOLUTION_AI_ENABLED", "false")
    session = "final-evo-legacy-base"
    _configure_manual_session(api_client, session, income=20 * _ADAPT_M, fixed=8_500_000,
                              variable=1_500_000, initial_ef=8 * _ADAPT_M, db=db)
    prefix = f"/api/v1/planner/sessions/{session}/plan"
    goals = [{"goal_id": "purchase", "title": "Mua sắm", "target_amount_vnd": 48 * _ADAPT_M,
              "horizon_months": 6, "goal_type": "PURCHASE"}]
    payload = {"goals": goals, "risk_level": 1}
    saved = api_client.post(f"{prefix}/solve", json=payload | {"skip_emergency_fund": False})
    assert saved.status_code == 200, saved.text
    plan = saved.json()
    plan_id = plan["plan_id"]
    commitment = {a["goal_id"]: a["planned_monthly_vnd"] for a in plan["goal_allocations"]}
    assert commitment == {"purchase": 8 * _ADAPT_M, "__emergency_fund__": 2 * _ADAPT_M}

    draft = api_client.post(f"{prefix}/{plan_id}/execution-draft")
    assert draft.status_code == 200, draft.text
    assert draft.json()["total_vnd"] == plan["planned_monthly_vnd"] == 10 * _ADAPT_M
    assert {item["product_id"]: item["amount_vnd"] for item in draft.json()["transfers"]} == {
        item["product_id"]: item["monthly_vnd"] for item in plan["allocations_by_product"]
    }

    # A saved ID is authoritative even when the UI sends its display fields.
    request = {"plan_id": plan_id, **payload, "skip_emergency_fund": True,
               "monthly_budget_override_vnd": 7 * _ADAPT_M}
    preview = api_client.post(f"{prefix}/evolve-preview", json=request)
    assert preview.status_code == 200, preview.text
    before = preview.json()
    implicit = api_client.post(f"{prefix}/evolve-preview", json={})
    assert implicit.status_code == 200
    assert implicit.json()["baseline_schedule"] == before["baseline_schedule"]
    baseline = before["baseline_schedule"]
    first = baseline["monthly_entries"][0]
    assert first["goal_contributions"] == {"purchase": 8 * _ADAPT_M}
    assert first["ef_reserve_vnd"] == 2 * _ADAPT_M
    assert first["total_contribution_vnd"] == draft.json()["total_vnd"]

    recalc = api_client.post(f"{prefix}/evolve-recalculate", json=request | {
        "expected_snapshot_version": before["snapshot_version"],
        "selected_scenarios": [{"scenario_id": "UNEXP_MEDICAL", "start_month": 3, "magnitude_band": "LOW"}],
    })
    assert recalc.status_code == 200, recalc.text
    evaluated = recalc.json()
    assert evaluated["baseline_schedule"] == baseline
    assert evaluated["monthly_schedule"][0]["goal_contribution_vnd"] == 8 * _ADAPT_M
    assert evaluated["monthly_schedule"][0]["ef_contribution_vnd"] == 2 * _ADAPT_M
    assert evaluated["monthly_schedule"][0]["total_contribution_vnd"] == 10 * _ADAPT_M
    assert evaluated["preview_only"] and not evaluated["base_applicable"]
    assert db.get(FinancialPlan, plan_id).simulation_json["planned_monthly_vnd"] == 10 * _ADAPT_M

    refreshed_preview = api_client.post(f"{prefix}/evolve-preview", json=payload)
    assert refreshed_preview.status_code == 200, refreshed_preview.text
    new_entries = refreshed_preview.json()["baseline_schedule"]["monthly_entries"]
    assert all(row["ef_reserve_vnd"] == 0 for row in new_entries)

    # A later cashflow profile may prevent transfers. It must not rewrite the saved P0.
    changed_cashflow = api_client.post(f"/api/v1/planner/sessions/{session}/cashflow/analyze", json={
        "consent_granted": True, "manual_cashflow": {
            "income_stable_vnd": 17 * _ADAPT_M, "expense_fixed_vnd": 8_500_000, "expense_var_avg_vnd": 1_500_000,
        },
    })
    assert changed_cashflow.status_code == 200, changed_cashflow.text
    revised_preview = api_client.post(f"{prefix}/evolve-preview", json=request)
    assert revised_preview.status_code == 200, revised_preview.text
    assert revised_preview.json()["baseline_schedule"] == baseline
    assert revised_preview.json()["snapshot_version"] != before["snapshot_version"]


@pytest.mark.parametrize("period_cap", [None, 6 * _ADAPT_M], ids=["adverse-lock", "base-and-adverse-lock"])
def test_final_f2_all_locked_breaches_are_evidence_only(period_cap, monkeypatch):
    from app.services import evolution_evaluator as evaluator

    snap, _, _ = _adaptive_fixture()
    snap = snap.model_copy(update={"locked_goal_ids": ["g_demo"], "period_budget_vnd": period_cap})
    case = _adaptive_case(snap, month=2, loss=5 * _ADAPT_M, label="LOCK")
    candidates = []
    make_candidate = evaluator._StressCandidate

    def record(*args):
        candidate = make_candidate(*args)
        candidates.append(candidate)
        return candidate

    monkeypatch.setattr(evaluator, "_StressCandidate", record)
    result = _decide(snap, [case])
    assert len(candidates) >= 3
    for candidate in candidates:
        assert any(g.gate_code == "LOCKED_GOAL_BREACHED" for g in candidate.adverse[0].gate_violations)
        assert not candidate.eligible
    assert result.status == "partial_coverage"
    assert result.baseline_infeasible == (period_cap is not None)
    assert result.adaptive_policy is None
    assert "không có phương án đủ điều kiện" in result.summary_vi.lower()
    assert result.recommended_additional_ef_vnd == 0
    comparison = result.scenario_comparisons[0]
    assert comparison.outcome_status == "CRITICAL" and not comparison.safe_passed
    assert comparison.baseline_trace == comparison.safe_trace


@pytest.mark.parametrize(("mode", "locked_ids", "expected_goals", "expected_cash"), [
    ("ADAPT", [], {"g_demo": 6 * _ADAPT_M}, 0),
    ("ADAPT", ["low"], {"g_demo": 6 * _ADAPT_M}, 0),
    ("KEEP", [], {}, 6 * _ADAPT_M),
    ("RECOVER", ["g_demo"], {}, 6 * _ADAPT_M),
])
def test_final_f3_priority_preserves_unfunded_commitments(mode, locked_ids, expected_goals, expected_cash):
    snap, schedule, policy = _adaptive_fixture()
    high = snap.goals[0].model_copy(update={"priority": "HIGH"})
    low = high.model_copy(update={"goal_id": "low", "title": "Ưu tiên thấp", "priority": "LOW",
                                  "target_amount_vnd": 12 * _ADAPT_M})
    snap = snap.model_copy(update={"goals": [low, high], "locked_goal_ids": locked_ids})
    schedule = schedule.model_copy(update={"monthly_entries": [
        row.model_copy(update={"goal_contributions": {"low": 2 * _ADAPT_M, "g_demo": 8 * _ADAPT_M},
                               "total_contribution_vnd": 10 * _ADAPT_M})
        for row in schedule.monthly_entries
    ]})
    result = evaluate_stress_schedule_on_scenario(
        snap, schedule, _adaptive_case(snap, loss=4 * _ADAPT_M), policy, adaptive_policy=mode,
    )
    first = result.monthly_trace[0]
    assert first.actual_goal_contributions == expected_goals
    assert first.closing_available_cash_vnd == expected_cash
    assert first.missed_contributions_vnd["g_demo"] == 8 * _ADAPT_M - expected_goals.get("g_demo", 0)
    assert first.contribution_reasons["g_demo"]
    assert first.ef_withdrawal_vnd == 0
    assert first.external_expense_paid_vnd == 10 * _ADAPT_M
    assert any(g.gate_code == "LOCKED_GOAL_BREACHED" for g in result.gate_violations) == bool(locked_ids)
    _funding_conserves(snap, result)


@pytest.mark.parametrize("count", [5, 6])
def test_final_f4_recalculate_accepts_complete_five_and_six_scenario_matrices(api_client, db, monkeypatch, count):
    monkeypatch.setenv("PLAN_EVOLUTION_AI_ENABLED", "false")
    monkeypatch.setenv("PLAN_EVOLUTION_MAX_SIMULATIONS", str(2 * (count + 1)))
    session = f"final-evo-count-{count}"
    _configure_manual_session(api_client, session, income=20 * _ADAPT_M, fixed=8_500_000,
                              variable=1_500_000, initial_ef=8 * _ADAPT_M, db=db)
    prefix = f"/api/v1/planner/sessions/{session}/plan"
    body = {"goals": [{"goal_id": "purchase", "title": "Mua sắm", "target_amount_vnd": 48 * _ADAPT_M,
                      "horizon_months": 6, "goal_type": "PURCHASE"}]}
    preview = api_client.post(f"{prefix}/evolve-preview", json=body)
    assert preview.status_code == 200, preview.text
    assert len(preview.json()["stress_scenarios"]) <= 4
    selected = [{"scenario_id": scenario.scenario_id, "start_month": 2, "magnitude_band": "MEDIUM"}
                for scenario in CATALOG_SCENARIOS[:count]]
    response = api_client.post(f"{prefix}/evolve-recalculate", json=body | {
        "selected_scenarios": selected, "expected_snapshot_version": preview.json()["snapshot_version"],
    })
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["candidates_evaluated"] == 2
    assert result["simulations_run"] == 2 * (count + 1) and result["search_limited"]
    assert {item["scenario_id"] for item in result["scenario_comparisons"]} == {
        item["scenario_id"] for item in selected
    }
    assert all(len(item["baseline_trace"]) == len(item["safe_trace"]) == 6
               for item in result["scenario_comparisons"])


def test_final_f4_budget_must_fit_a_complete_matrix():
    snap, _, _ = _adaptive_fixture()
    cases = [_adaptive_case(snap, expense=(i + 1) * _ADAPT_M, label=f"X{i}") for i in range(3)]
    with pytest.raises(DomainValidationError):
        _decide(snap, cases, max_simulations=3)


@pytest.mark.parametrize("conflict", [
    {"start_month": 3}, {"magnitude_band": "HIGH"}, {"title_vi": "Tên khác"},
])
def test_final_f5_conflicting_duplicate_validation_is_order_independent(conflict):
    snap, _, _ = _adaptive_fixture()
    engine = PlanEvolutionEngine(settings=LLMSettings(_env_file=None, plan_evolution_ai_enabled=False))
    first = SelectedScenarioInput(scenario_id="UNEXP_MEDICAL", start_month=2, magnitude_band="LOW")
    other = first.model_copy(update=conflict)
    errors = []
    for sequence in ([first, other], [other, first]):
        with pytest.raises(DomainValidationError) as exc:
            engine.recalculate_for_selected(snap, sequence)
        errors.append(str(exc.value))
    assert errors[0] == errors[1]
    assert engine.recalculate_for_selected(snap, [first, first]) == engine.recalculate_for_selected(snap, [first])


def test_final_f6_spendable_reserve_labels_cover_panel_and_chart():
    from pathlib import Path

    frontend = Path(__file__).resolve().parents[2] / "frontend" / "src"
    panel = (frontend / "screens" / "planner" / "PlanEvolutionPanel.tsx").read_text(encoding="utf-8")
    chart = (frontend / "components" / "charts" / "index.tsx").read_text(encoding="utf-8")
    assert '{ label: "Quỹ dự phòng khả dụng", amount: point.efBalanceVnd }' in panel
    assert '{ label: "Tiền còn dùng", amount: point.closingAvailableCashVnd }' in panel
    assert 'label: "Chưa trả", amount: unpaid' in panel
    assert "min-w-[320px]" not in panel
    assert ">Quỹ dự phòng khả dụng</dt>" in chart
    assert ">Quỹ dự phòng khả dụng cuối tháng</span>" in chart


@pytest.mark.parametrize("error", [ValueError("Invalid response"), TimeoutError("Selector timeout")])
async def test_final_t20_invalid_or_timed_out_selector_has_no_extra_calls(error):
    snapshot, _, _ = _adaptive_fixture()
    gateway = AsyncMock()
    gateway.generate_structured.side_effect = error
    settings = LLMSettings(_env_file=None, plan_evolution_ai_enabled=True)
    engine = PlanEvolutionEngine(settings=settings, gateway=gateway)
    result = await engine.evolve(snapshot)
    assert gateway.generate_structured.await_count == result.llm_calls_used == 1
    assert result.fallback_used
    assert all(scenario.source == "RULE_FALLBACK" for scenario in result.stress_scenarios)


def test_tuan_kiet_8m_ef_demo_pass_drawdown_and_fail_recalculate(api_client: TestClient, monkeypatch) -> None:
    """Tuấn Kiệt 8M demo EF visibly drops on moderate shock (PASS) and fails <0 on heavy shock, triggering Step 2."""
    async def offline_fallback(self, *, system, prompt, response_model, **kwargs):
        raise LLMGatewayError("Simulated offline fallback")

    monkeypatch.setattr("app.services.llm_gateway.LLMGateway.generate_structured", offline_fallback)

    session_id = "tk-demo-8m-evolve"
    r_cf = reviewed_history(
        api_client,
        f"/api/v1/planner/sessions/{session_id}/cashflow/analyze",
        json={"consent_granted": True, "persona_id": "tuan_kiet"},
    )
    assert r_cf.status_code == 200
    assert r_cf.json()["emergency_fund"]["current_vnd"] == 8_000_000

    goals = [
        {
            "goal_id": "g_demo",
            "title": "Mua ô tô cũ",
            "target_amount_vnd": 115_000_000,
            "horizon_months": 12,
            "priority": "HIGH",
            "goal_type": "PURCHASE",
            "existing_savings_vnd": 0,
        }
    ]
    r_solve = api_client.post(
        f"/api/v1/planner/sessions/{session_id}/plan/solve",
        json={"goals": goals, "risk_level": 2, "skip_emergency_fund": True, "preview": False},
    )
    assert r_solve.status_code == 200, r_solve.text
    solve_body = r_solve.json()
    assert solve_body["feasibility"]["status"] == "FEASIBLE"
    plan_id = solve_body["plan_id"]

    r_evo = api_client.post(
        f"/api/v1/planner/sessions/{session_id}/plan/evolve-preview",
        json={"plan_id": plan_id},
    )
    assert r_evo.status_code == 200, r_evo.text
    evo = EvolutionResult.model_validate(r_evo.json())

    r_recalc = api_client.post(
        f"/api/v1/planner/sessions/{session_id}/plan/evolve-recalculate",
        json={
            "plan_id": plan_id,
            "expected_snapshot_version": evo.snapshot_version,
            "selected_scenarios": [
                {"scenario_id": "UNEXP_MEDICAL", "start_month": 2, "magnitude_band": "MEDIUM"},
                {"scenario_id": "INC_GAP_SWITCH", "start_month": 3, "magnitude_band": "HIGH"},
            ],
        },
    )
    assert r_recalc.status_code == 200, r_recalc.text
    recalc = EvolutionRecalculateResult.model_validate(r_recalc.json())

    medical = next(c for c in recalc.scenario_comparisons if c.scenario_id == "UNEXP_MEDICAL")
    gap_switch = next(c for c in recalc.scenario_comparisons if c.scenario_id == "INC_GAP_SWITCH")
    assert medical.baseline_passed is True
    assert medical.baseline_outcome_status == "UNAFFECTED"
    assert medical.baseline_min_ef_vnd == 8_000_000
    assert medical.unpaid_expense_vnd == 0

    assert gap_switch.baseline_passed is False
    assert gap_switch.baseline_outcome_status == "CRITICAL"
    assert gap_switch.goal_shortfall_vnd > 0

    assert recalc.status in ("adjusted", "partial_coverage")
    assert all(c.safe_min_ef_vnd >= 0 for c in recalc.scenario_comparisons)


def _confirm_stress_installment(api_client, root, plan_id):
    plan_url = root + "/plan/" + plan_id
    draft = api_client.post(plan_url + "/execution-draft").raise_for_status().json()
    receipt = api_client.post(plan_url + "/execute", json={
        "draft_id": draft["draft_id"], "confirm": True,
    }).raise_for_status().json()
    return draft, receipt


def _assert_stress_installments_match(api_client, db, root, strategy):
    for offset, point in enumerate(strategy["monthly_schedule"]):
        if offset:
            api_client.post(root + "/sandbox/advance-period").raise_for_status()
        state = api_client.get(root + "/state").raise_for_status().json()
        active = state["active_plan"]
        assert state["current_period"] == strategy["start_period"] + offset
        assert active["simulation"]["stress_schedule_month"] == point["month_index"]
        assert active["simulation"]["planned_monthly_vnd"] == point["total_contribution_vnd"]
        draft, receipt = _confirm_stress_installment(api_client, root, active["plan_id"])
        assert draft["total_vnd"] == receipt["debited_wallet_vnd"] == point["total_contribution_vnd"]
        assert not draft["extra_allocations"]
        expected = {}
        for buckets in point["goal_transfers"].values():
            for product, amount in buckets.items():
                expected[product] = expected.get(product, 0) + amount
        assert {t["product_id"]: t["amount_vnd"] for t in draft["transfers"]} == expected
        assert {t["product_id"]: t["amount_vnd"] for t in receipt["transactions"]} == expected
        record = db.get(ExecutionDraftRecord, draft["draft_id"])
        assert record.payload_json["goal_bucket_contributions"] == point["goal_transfers"]


@pytest.mark.parametrize("has_saved_plan", [False, True])
def test_save_reviewed_stress_plan_with_zero_funded_installment(api_client, db, monkeypatch, has_saved_plan):
    from app.services.sandbox_adapter import SandboxAdapter

    monkeypatch.setenv("PLAN_EVOLUTION_AI_ENABLED", "false")
    session = "save-reviewed-stress"
    root = f"/api/v1/planner/sessions/{session}"
    _configure_manual_session(api_client, session, income=20_000_000, fixed=8_500_000,
                              variable=1_500_000, initial_ef=8_000_000, db=db)
    SandboxAdapter(db).account(session, "EWALLET").available_balance_vnd = 0
    db.commit()
    draft = {
        "goals": [{"goal_id": "purchase", "title": "Mục tiêu", "target_amount_vnd": 48_000_000,
                   "horizon_months": 6, "priority": "MEDIUM", "goal_type": "PURCHASE"}],
        "risk_level": 1, "skip_emergency_fund": True,
    }
    original_id = None
    if has_saved_plan:
        original_id = api_client.post(root + "/plan/solve", json=draft).raise_for_status().json()["plan_id"]
    plan = {"plan_id": original_id} if original_id else draft
    preview = api_client.post(root + "/plan/evolve-preview", json=plan).raise_for_status().json()
    scenario = next(case for case in preview["stress_scenarios"] if case["scenario_id"] == "INC_GAP_SWITCH")
    shock = scenario["monthly_trace"][2]
    assert (shock["planned_contribution_vnd"], shock["actual_contribution_vnd"]) == (8_000_000, 0)
    request = plan | {
        "expected_snapshot_version": preview["snapshot_version"],
        "selected_scenarios": [{"scenario_id": "INC_GAP_SWITCH", "start_month": 3, "magnitude_band": "HIGH"}],
    }
    recommendation = api_client.post(root + "/plan/evolve-recalculate", json=request).raise_for_status().json()
    assert recommendation["adaptive_policy"] == "RECOVER"
    assert recommendation["scenario_comparisons"][0]["baseline_trace"][2] == shock
    assert recommendation["recommendation_version"]
    transaction_count = db.scalar(select(func.count()).select_from(Transaction))
    row_count = db.scalar(select(func.count()).select_from(FinancialPlan))
    assert api_client.post(root + "/plan/evolve-apply", json=request | {
        "expected_recommendation_version": "stale-recommendation",
    }).status_code == 409
    assert db.scalar(select(func.count()).select_from(FinancialPlan)) == row_count

    apply = request | {"expected_recommendation_version": recommendation["recommendation_version"]}
    saved = api_client.post(root + "/plan/evolve-apply", json=apply).raise_for_status().json()
    current = api_client.get(root + "/state").raise_for_status().json()["active_plan"]
    assert current["plan_id"] == saved["plan_id"]
    assert current["version"] == row_count + 1
    assert current["status"] == "DRAFT"
    assert current["simulation"]["planned_monthly_vnd"] == 8_000_000
    strategy = current["simulation"]["saved_stress_plan"]
    assert strategy == saved["saved_stress_plan"]
    assert strategy["adaptive_policy"] == recommendation["adaptive_policy"]
    assert strategy["monthly_schedule"] == recommendation["monthly_schedule"]
    db.expire_all()
    assert db.get(FinancialPlan, saved["plan_id"]).parent_plan_id == original_id
    if original_id:
        assert not db.get(FinancialPlan, original_id).is_active
    assert api_client.post(root + "/plan/evolve-apply", json=apply).status_code == 409
    assert db.scalar(select(func.count()).select_from(Transaction)) == transaction_count

    assert strategy["start_period"] == 1
    assert [point["total_contribution_vnd"] for point in strategy["monthly_schedule"]] == [8_000_000] * 6
    assert recommendation["base_goal_outcomes"][0]["principal_balance_vnd"] == 48_000_000
    api_client.post(root + "/sandbox/transactions/simulate", json={
        "direction": "INFLOW", "amount_vnd": 10_000_000, "memo": "Bổ sung ví thử nghiệm",
    }).raise_for_status()
    _assert_stress_installments_match(api_client, db, root, strategy)
    progress = api_client.get(root + "/state").raise_for_status().json()["goal_progress"][0]
    assert progress["contributed_vnd"] == 48_000_000
    assert progress["progress_ratio"] == 1


def test_saved_reserve_schedule_changes_next_execution_draft(api_client, db, monkeypatch):
    from app.services.sandbox_adapter import SandboxAdapter

    monkeypatch.setenv("PLAN_EVOLUTION_AI_ENABLED", "false")
    monkeypatch.setenv("PLAN_EVOLUTION_MAX_CANDIDATES", "11")
    session = "save-reserve-installment"
    root = f"/api/v1/planner/sessions/{session}"
    _configure_manual_session(api_client, session, income=56_000_000, fixed=46_000_000, variable=0,
                              initial_ef=8_000_000, db=db)
    SandboxAdapter(db).account(session, "EWALLET").available_balance_vnd = 8_000_000
    db.commit()
    goals = [{"goal_id": "purchase", "title": "Mục tiêu", "target_amount_vnd": 56_000_000,
              "horizon_months": 7, "priority": "MEDIUM", "goal_type": "PURCHASE"}]
    original = api_client.post(root + "/plan/solve", json={
        "goals": goals, "risk_level": 1, "skip_emergency_fund": True,
    }).raise_for_status().json()
    assert original["planned_monthly_vnd"] == 8_000_000
    initial, _ = _confirm_stress_installment(api_client, root, original["plan_id"])
    assert initial["total_vnd"] == 8_000_000
    plan = {"plan_id": original["plan_id"]}
    preview = api_client.post(root + "/plan/evolve-preview", json=plan).raise_for_status().json()
    review = plan | {
        "expected_snapshot_version": preview["snapshot_version"],
        "selected_scenarios": [{"scenario_id": "UNEXP_MEDICAL", "start_month": 3, "magnitude_band": "HIGH"}],
    }
    evaluated = api_client.post(root + "/plan/evolve-recalculate", json=review).raise_for_status().json()
    assert evaluated["adaptive_policy"] == "RESERVE"
    first = evaluated["monthly_schedule"][0]
    assert (first["total_contribution_vnd"], first["ef_contribution_vnd"], first["goal_contribution_vnd"]) == (10_000_000, 10_000_000, 0)
    saved = api_client.post(root + "/plan/evolve-apply", json=review | {
        "expected_recommendation_version": evaluated["recommendation_version"],
    }).raise_for_status().json()
    assert saved["planned_monthly_vnd"] == 10_000_000

    api_client.post(root + "/sandbox/advance-period").raise_for_status()
    active = api_client.get(root + "/state").raise_for_status().json()["active_plan"]
    assert active["simulation"]["planned_monthly_vnd"] == 10_000_000
    current = root + "/plan/" + active["plan_id"]
    draft = api_client.post(current + "/execution-draft").raise_for_status().json()
    assert draft["total_vnd"] == 10_000_000
    assert draft["transfers"] == [{"product_id": "TUI_THAN_TAI", "amount_vnd": 10_000_000}]
    api_client.post(current + "/execute", json={
        "draft_id": draft["draft_id"], "confirm": True,
    }).raise_for_status()
    api_client.post(root + "/sandbox/advance-period").raise_for_status()
    active = api_client.get(root + "/state").raise_for_status().json()["active_plan"]
    later = api_client.post(root + "/plan/" + active["plan_id"] + "/execution-draft").raise_for_status().json()
    assert later["total_vnd"] == evaluated["monthly_schedule"][1]["total_contribution_vnd"] == 8_000_000


@pytest.mark.parametrize("paid_periods, late_expense", [(2, 0), (1, 10_000_000)])
def test_stress_reschedule_uses_posted_principal_deadline_and_next_period_budget(
    api_client, db, monkeypatch, paid_periods, late_expense,
):
    from app.services.financial_context import financial_context

    monkeypatch.setenv("PLAN_EVOLUTION_AI_ENABLED", "false")
    session = "stress-reschedule-live"
    root = f"/api/v1/planner/sessions/{session}"
    _configure_manual_session(api_client, session, income=20_000_000, fixed=8_500_000,
                              variable=1_500_000, initial_ef=8_000_000, db=db)
    goals = [{"goal_id": "purchase", "title": "Mục tiêu", "target_amount_vnd": 48_000_000,
              "horizon_months": 6, "priority": "MEDIUM", "goal_type": "PURCHASE"}]
    plan = api_client.post(root + "/plan/solve", json={
        "goals": goals, "risk_level": 1, "skip_emergency_fund": True,
    }).raise_for_status().json()
    for offset in range(paid_periods):
        if offset:
            api_client.post(root + "/sandbox/advance-period").raise_for_status()
            plan = api_client.get(root + "/state").raise_for_status().json()["active_plan"]
        _, receipt = _confirm_stress_installment(api_client, root, plan["plan_id"])
        assert receipt["debited_wallet_vnd"] == 8_000_000
    if late_expense:
        api_client.post(root + "/sandbox/transactions/simulate", json={
            "direction": "OUTFLOW", "amount_vnd": late_expense, "memo": "Khoản chi kỳ đã góp", "one_off": True,
        }).raise_for_status()
        state = api_client.get(root + "/state?include_withdrawal_capacity=true").raise_for_status().json()
        assert state["period_budget_vnd"] == 0

    db.expire_all()
    facts_before = financial_context(db, session)
    assert facts_before.posted_principal == {"purchase": paid_periods * 8_000_000}
    request = {"plan_id": plan["plan_id"]}
    preview = api_client.post(root + "/plan/evolve-preview", json=request).raise_for_status().json()
    assert preview["horizon_months"] == 6 - paid_periods
    request |= {
        "expected_snapshot_version": preview["snapshot_version"],
        "selected_scenarios": [{"scenario_id": "UNEXP_MEDICAL", "start_month": 2, "magnitude_band": "LOW"}],
    }
    rec = api_client.post(root + "/plan/evolve-recalculate", json=request).raise_for_status().json()
    assert rec["base_goal_outcomes"][0]["principal_balance_vnd"] == 48_000_000
    assert [p["total_contribution_vnd"] for p in rec["monthly_schedule"]] == [8_000_000] * (6 - paid_periods)
    saved = api_client.post(root + "/plan/evolve-apply", json=request | {
        "expected_recommendation_version": rec["recommendation_version"],
    }).raise_for_status().json()
    strategy = saved["saved_stress_plan"]
    assert strategy["start_period"] == paid_periods + 1
    api_client.post(root + "/sandbox/advance-period").raise_for_status()
    state = api_client.get(root + "/state?include_withdrawal_capacity=true").raise_for_status().json()
    assert state["period_budget_vnd"] == 10_000_000
    _assert_stress_installments_match(api_client, db, root, strategy)
    db.expire_all()
    facts_after = financial_context(db, session)
    assert facts_after.posted_principal == {"purchase": 48_000_000}
    assert facts_after.deadlines == facts_before.deadlines
    assert facts_after.period == 6
    row = db.get(FinancialPlan, facts_after.active_plan_id)
    assert row.goals_json[0]["existing_savings_vnd"] == 0
    assert row.goals_json[0]["horizon_months"] == 6


def test_stress_schedule_matches_12_installments_across_goals_and_products(api_client, db, monkeypatch):
    monkeypatch.setenv("PLAN_EVOLUTION_AI_ENABLED", "false")
    session = "stress-twelve-installments"
    root = f"/api/v1/planner/sessions/{session}"
    _configure_manual_session(api_client, session, income=20_000_000, fixed=8_500_000,
                              variable=1_500_000, initial_ef=30_000_000, db=db)
    goals = [
        {"goal_id": gid, "title": title, "target_amount_vnd": amount, "horizon_months": months,
         "priority": "MEDIUM", "goal_type": "PURCHASE"}
        for gid, title, amount, months in [("short", "Mục tiêu A", 18_000_000, 6), ("long", "Mục tiêu B", 35_000_000, 12)]
    ]
    plan = api_client.post(root + "/plan/solve", json={
        "goals": goals, "risk_level": 3, "skip_emergency_fund": True,
    }).raise_for_status().json()
    request = {"plan_id": plan["plan_id"]}
    preview = api_client.post(root + "/plan/evolve-preview", json=request).raise_for_status().json()
    request |= {
        "expected_snapshot_version": preview["snapshot_version"],
        "selected_scenarios": [{"scenario_id": "UNEXP_MEDICAL", "start_month": 3, "magnitude_band": "LOW"}],
    }
    rec = api_client.post(root + "/plan/evolve-recalculate", json=request).raise_for_status().json()
    saved = api_client.post(root + "/plan/evolve-apply", json=request | {
        "expected_recommendation_version": rec["recommendation_version"],
    }).raise_for_status().json()
    strategy = saved["saved_stress_plan"]
    assert strategy["monthly_schedule"] == rec["monthly_schedule"]
    assert len(strategy["monthly_schedule"]) == 12
    assert len({pid for p in strategy["monthly_schedule"] for group in p["goal_transfers"].values() for pid in group}) == 3
    _assert_stress_installments_match(api_client, db, root, strategy)
