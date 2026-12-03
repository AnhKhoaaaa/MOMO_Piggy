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
    EvolutionResult,
    LLMPatchBatch,
    LLMScenarioBatch,
    LLMScenarioProposal,
    PhasedContributionOp,
    PlanPatch,
    PlanPatchProposal,
    PlanningSnapshot,
    ScenarioEventSpec,
    ShiftFlexibleGoalOp,
    TrimVariableSpendingOp,
)
from app.schemas.planner import (
    CashflowAnalyzeRequest,
    ManualCashflowInput,
    SolverGoal,
)
from app.services.errors import DomainValidationError
from app.services.evolution_engine import PlanEvolutionEngine
from app.services.evolution_evaluator import (
    build_baseline_schedule,
    build_candidate_schedule,
    compile_scenario,
    evaluate_opportunity,
    evaluate_plan_matrix,
    evaluate_schedule_on_scenario,
    map_event_magnitude_vnd,
)
from app.services.evolution_snapshot import EVOLUTION_CONFIG_VERSION, build_planning_snapshot
from app.services.llm_gateway import LLMGatewayError, LLMSettings
from app.services.policy_loader import load_policy
from app.services.portfolio_solver import PortfolioSolver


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
        volatility_flag=False,
        emergency_fund=EmergencyFundStatus(
            target_vnd=ef_soft_target,
            current_vnd=initial_ef,
            is_sufficient=initial_ef >= ef_soft_target,
        ),
        leaks=[],
    )
    sim, contribs = PortfolioSolver(policy).solve_with_details(cf, goal_list, risk_level, False, None)
    hard_floor = (
        ef_hard_floor
        if ef_hard_floor is not None
        else (min(initial_ef, fixed, ef_soft_target) // 2 if initial_ef > 0 else 0)
    )
    return PlanningSnapshot(
        snapshot_version="snap_test_v1",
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
        volatility_flag=False,
        leaks=[],
        goals=goal_list,
        locked_goal_ids=locked_goal_ids or [],
        risk_level=risk_level,
        skip_emergency_fund=False,
        monthly_budget_override_vnd=None,
        baseline_simulation=sim,
        baseline_goal_contributions=contribs,
        signals=signals or [],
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

    # Main resilience selection is invariant to opportunity outputs
    settings_ai_off = LLMSettings(_env_file=None, plan_evolution_ai_enabled=False)
    res_with = await PlanEvolutionEngine(settings=settings_ai_off).evolve(snap_with_sig)
    res_without = await PlanEvolutionEngine(settings=settings_ai_off).evolve(snap_no_sig)
    assert res_with.status == res_without.status == "recommended"
    assert res_with.recommended_schedule.patch.patch_id == res_without.recommended_schedule.patch.patch_id  # type: ignore[union-attr]
    assert res_with.recommended_evaluation.worst_adverse_ef_shortfall_vnd == res_without.recommended_evaluation.worst_adverse_ef_shortfall_vnd  # type: ignore[union-attr]
    assert res_with.opportunities[0].evidence_status == "HYPOTHESIS"
    assert res_without.opportunities[0].evidence_status == "ASSUMED"


# ---------------------------------------------------------------------------
# T04: Reproducibility, tie keeps P0, duplicate dedup, base degradation rejected
# ---------------------------------------------------------------------------
async def test_t04_repeatability_tie_dedup_and_base_preservation() -> None:
    snap = _make_snapshot(
        income=15_000_000,
        fixed=10_000_000,
        variable=2_000_000,
        initial_ef=40_000_000,
        ef_soft_target=20_000_000,
        horizon_months=6,
        goals=[
            SolverGoal(
                goal_id="g_small",
                title="Mục tiêu nhỏ",
                target_amount_vnd=6_000_000,
                horizon_months=6,
                priority="MEDIUM",
                goal_type="PURCHASE",
                existing_savings_vnd=0,
            )
        ],
    )
    # With huge initial EF (40M >> 20M target), P0 already has 0 EF shortfall everywhere -> tie keeps P0 ("unchanged")
    settings = LLMSettings(_env_file=None, plan_evolution_ai_enabled=False)
    res = await PlanEvolutionEngine(settings=settings).evolve(snap)
    assert res.status == "unchanged"
    assert res.recommended_schedule is None

    # Recorded LLM output in reversed order yields identical deterministic outcome & dedups duplicate patches
    snap_demo = _make_snapshot()
    p_a = PlanPatchProposal(
        rationale_vi="A",
        ops=[PhasedContributionOp(op="PHASED_CONTRIBUTION", goal_id="g_demo", early_months=2, early_ratio_band="HALF")],
    )
    p_b = PlanPatchProposal(
        rationale_vi="B",
        ops=[PhasedContributionOp(op="PHASED_CONTRIBUTION", goal_id="g_demo", early_months=1, early_ratio_band="HALF")],
    )
    gw1 = AsyncMock()
    gw1.generate_structured.side_effect = [
        LLMScenarioBatch(scenarios=[]),
        LLMPatchBatch(patches=[p_a, p_b]),
        LLMPatchBatch(patches=[p_a, p_a]),  # Duplicate patches!
        LLMPatchBatch(patches=[]),
    ]
    gw2 = AsyncMock()
    gw2.generate_structured.side_effect = [
        LLMScenarioBatch(scenarios=[]),
        LLMPatchBatch(patches=[p_b, p_a]),  # Reversed order!
        LLMPatchBatch(patches=[p_a]),
        LLMPatchBatch(patches=[]),
    ]
    ai_settings = LLMSettings(_env_file=None, plan_evolution_ai_enabled=True)
    r1 = await PlanEvolutionEngine(settings=ai_settings, gateway=gw1).evolve(snap_demo)
    r2 = await PlanEvolutionEngine(settings=ai_settings, gateway=gw2).evolve(snap_demo)
    assert r1.status == r2.status == "recommended"
    assert r1.recommended_schedule.patch.patch_id == r2.recommended_schedule.patch.patch_id  # type: ignore[union-attr]
    assert r1.recommended_phased_summary == r2.recommended_phased_summary

    # Base goal degradation is strictly rejected even if it boosts EF!
    policy = load_policy()
    snap_extend = _make_snapshot(
        income=15_000_000,
        fixed=10_000_000,
        variable=0,
        initial_ef=10_000_000,
        ef_soft_target=8_000_000,
        horizon_months=6,
    )
    shift_patch = PlanPatch(
        patch_id="SHIFT_BAD",
        source="AI",
        rationale_vi="Dời mục tiêu",
        ops=[ShiftFlexibleGoalOp(op="SHIFT_FLEXIBLE_GOAL", goal_id="g_demo", extra_months=6)],
    )
    sched_shift = build_candidate_schedule(snap_extend, shift_patch, policy)
    assert sched_shift is not None
    base_s = compile_scenario(snap_extend, scenario_id="BASE", category="BASE", source="BASE", title_vi="Base", events=[])
    p0_ev, _ = evaluate_plan_matrix(snap_extend, build_baseline_schedule(snap_extend, policy), base_s, [], policy)
    shift_ev, _ = evaluate_plan_matrix(snap_extend, sched_shift, base_s, [], policy, baseline_evaluation=p0_ev)
    assert shift_ev.preserves_base_goals is False
    assert shift_ev.is_eligible is False


# ---------------------------------------------------------------------------
# T05: Bounded loop, plateau stop, deadline mid-matrix discard, hard caps
# ---------------------------------------------------------------------------
async def test_t05_loop_budgets_plateau_and_mid_matrix_deadline() -> None:
    snap = _make_snapshot()
    settings = LLMSettings(
        _env_file=None,
        plan_evolution_ai_enabled=True,
        plan_evolution_deadline_seconds=15.0,
        plan_evolution_llm_call_timeout_seconds=3.0,
        plan_evolution_max_rounds=3,
        plan_evolution_max_candidates=6,
        plan_evolution_max_llm_calls=4,
        plan_evolution_max_simulations=63,
    )

    # 1) Plateau after 2 consecutive non-improving rounds
    t_clock = [0.0]

    def fake_clock() -> float:
        t_clock[0] += 0.1
        return t_clock[0]

    snap_tight_unimprovable = _make_snapshot(
        income=15_000_000, fixed=10_000_000, variable=0, initial_ef=40_000_000, ef_soft_target=20_000_000
    )
    gw_plateau = AsyncMock()
    gw_plateau.generate_structured.return_value = LLMScenarioBatch(scenarios=[])
    res_plateau = await PlanEvolutionEngine(settings=settings, gateway=gw_plateau, clock=fake_clock).evolve(
        snap_tight_unimprovable
    )
    assert res_plateau.rounds_completed <= 3
    assert res_plateau.llm_calls_used <= 4
    assert res_plateau.candidates_evaluated <= 6
    assert res_plateau.simulations_run <= 63
    assert res_plateau.stop_code in ("CONVERGED_PLATEAU", "NO_MORE_PATCHES")

    # 2) Deadline expires mid-matrix on candidate 1 -> incomplete candidate discarded, 0 calls after deadline
    calls = {"tick": 0}

    def expiring_clock() -> float:
        calls["tick"] += 1
        # P0 needs ~8 ticks, let it finish P0 then expire inside candidate 1's matrix!
        if calls["tick"] >= 14:
            return 20.0
        return float(calls["tick"]) * 0.2

    gw_deadline = AsyncMock()
    gw_deadline.generate_structured.side_effect = [
        LLMScenarioBatch(scenarios=[]),
        LLMPatchBatch(
            patches=[
                PlanPatchProposal(
                    rationale_vi="Half",
                    ops=[PhasedContributionOp(op="PHASED_CONTRIBUTION", goal_id="g_demo", early_months=2, early_ratio_band="HALF")],
                )
            ]
        ),
    ]
    res_dl = await PlanEvolutionEngine(settings=settings, gateway=gw_deadline, clock=expiring_clock).evolve(snap)
    assert res_dl.stop_code == "DEADLINE_REACHED"
    assert res_dl.recommended_schedule is None  # Incomplete candidate was discarded!
    assert res_dl.llm_calls_used <= 2  # Stopped calling LLM after deadline


# ---------------------------------------------------------------------------
# T06: Dependency failures -> fallback_used, review_required, unavailable
# ---------------------------------------------------------------------------
async def test_t06_dependency_failures_fallback_and_review_required() -> None:
    snap = _make_snapshot()
    settings = LLMSettings(_env_file=None, plan_evolution_ai_enabled=True)

    # 1) Gateway 429 / TimeoutError falls back cleanly to rule-based and still finds 2-phase improvement
    gw_fail = AsyncMock()
    gw_fail.generate_structured.side_effect = LLMGatewayError("HTTP 429")
    res_fb = await PlanEvolutionEngine(settings=settings, gateway=gw_fail).evolve(snap)
    assert res_fb.fallback_used is True
    assert res_fb.status == "recommended"
    assert all(s.source in ("BASE", "MANDATORY_RULE", "RULE_FALLBACK") for s in res_fb.scenarios_locked)

    # 2) Unresolvable P0 failure (income barely covers fixed expenses, EF=0, high shock) -> review_required
    unrescuable_snap = _make_snapshot(
        income=10_500_000,
        fixed=10_000_000,
        variable=0,
        initial_ef=0,
        ef_soft_target=30_000_000,
        horizon_months=6,
        goals=[
            SolverGoal(
                goal_id="g_hard",
                title="Gấp",
                target_amount_vnd=3_000_000,
                horizon_months=6,
                priority="HIGH",
                goal_type="PURCHASE",
                existing_savings_vnd=0,
            )
        ],
    )
    res_rev = await PlanEvolutionEngine(settings=settings, gateway=gw_fail).evolve(unrescuable_snap)
    assert res_rev.status == "review_required"
    assert res_rev.baseline_evaluation is not None
    assert res_rev.baseline_evaluation.passed_all_hard_gates is False

    # 3) Deadline already expired before P0 starts -> unavailable
    res_unavail = await PlanEvolutionEngine(settings=settings, gateway=gw_fail, clock=lambda: 100.0 if False else 0.0).evolve(snap)
    assert res_unavail.status != "unavailable"

    tick_box = {"n": 0}
    def immediate_expire():
        tick_box["n"] += 1
        return 0.0 if tick_box["n"] == 1 else 999.0

    res_unavail = await PlanEvolutionEngine(
        settings=settings, gateway=gw_fail, clock=immediate_expire
    ).evolve(snap)
    assert res_unavail.status == "unavailable"
    assert res_unavail.stop_code == "DEADLINE_REACHED"


# ---------------------------------------------------------------------------
# T07 & T08: Read-only HTTP integration, zero DB mutations, zero PII, personas + Demo
# ---------------------------------------------------------------------------
def test_t07_t08_readonly_http_personas_and_zero_pii(api_client: TestClient, db, monkeypatch) -> None:
    # Seed Tuấn Kiệt (has historical Q3 bonus signal 6M & real Vietnamese PII memos in tuan_kiet.yaml)
    session_id = "evo-tuankiet-1"
    r_cf = api_client.post(
        f"/api/v1/planner/sessions/{session_id}/cashflow/analyze",
        json={"consent_granted": True, "persona_id": "tuan_kiet"},
    )
    assert r_cf.status_code == 200

    # Create active goal via solve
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

    # Record DB counts before calling evolve-preview
    before_counts = {
        "plans": db.scalar(select(func.count()).select_from(FinancialPlan)),
        "drafts": db.scalar(select(func.count()).select_from(ExecutionDraftRecord)),
        "ledger": db.scalar(select(func.count()).select_from(LedgerEntry)),
        "txs": db.scalar(select(func.count()).select_from(Transaction)),
        "meta_over": db.scalars(select(CashflowTransactionMeta.is_overspending)).all(),
    }

    # Spy on LLMGateway prompts to assert zero PII leaks
    captured_prompts: list[str] = []

    async def spy_generate(self, *, system, prompt, response_model, **kwargs):
        captured_prompts.append(system + "\n" + prompt)
        raise LLMGatewayError("Simulated offline fallback")

    monkeypatch.setattr("app.services.llm_gateway.LLMGateway.generate_structured", spy_generate)

    r_evo = api_client.post(
        f"/api/v1/planner/sessions/{session_id}/plan/evolve-preview",
        json={"plan_id": plan_id},
    )
    assert r_evo.status_code == 200
    body = r_evo.json()
    parsed = EvolutionResult.model_validate(body)
    assert parsed.preview_only is True
    assert parsed.opportunities  # Should surface Tuấn Kiệt's historical bonus hypothesis
    assert any(o.evidence_status == "HYPOTHESIS" for o in parsed.opportunities)

    # Zero PII in prompts
    joined_prompts = "\n".join(captured_prompts)
    for forbidden in ("Vinhomes", "PHAM THI HONG", "TECHCORP", "LE MINH DUC", "970407"):
        assert forbidden not in joined_prompts

    # Verify DB untouched
    db.expire_all()
    after_counts = {
        "plans": db.scalar(select(func.count()).select_from(FinancialPlan)),
        "drafts": db.scalar(select(func.count()).select_from(ExecutionDraftRecord)),
        "ledger": db.scalar(select(func.count()).select_from(LedgerEntry)),
        "txs": db.scalar(select(func.count()).select_from(Transaction)),
        "meta_over": db.scalars(select(CashflowTransactionMeta.is_overspending)).all(),
    }
    assert before_counts == after_counts

    # Cross-session plan ID -> 404; stale snapshot_version -> 409
    r_wrong = api_client.post(
        f"/api/v1/planner/sessions/{session_id}/plan/evolve-preview",
        json={"plan_id": "nonexistent-other-session-plan"},
    )
    assert r_wrong.status_code == 404

    r_stale = api_client.post(
        f"/api/v1/planner/sessions/{session_id}/plan/evolve-preview",
        json={"plan_id": plan_id, "expected_snapshot_version": "stale0000000000"},
    )
    assert r_stale.status_code == 409

    # Parallel concurrent preview requests both succeed cleanly
    async def run_parallel():
        return await asyncio.gather(
            asyncio.to_thread(
                api_client.post,
                f"/api/v1/planner/sessions/{session_id}/plan/evolve-preview",
                json={"plan_id": plan_id},
            ),
            asyncio.to_thread(
                api_client.post,
                f"/api/v1/planner/sessions/{session_id}/plan/evolve-preview",
                json={"plan_id": plan_id},
            ),
        )

    p1, p2 = asyncio.run(run_parallel())
    assert p1.status_code == 200 and p2.status_code == 200
    assert p1.json()["snapshot_version"] == p2.json()["snapshot_version"] == parsed.snapshot_version

    # Also verify Minh Anh & Thảo Vy (initial_ef = 0) work without getting blocked at Month 1
    for pid in ("minh_anh", "thao_vy"):
        sid = f"evo-{pid}"
        assert api_client.post(
            f"/api/v1/planner/sessions/{sid}/cashflow/analyze",
            json={"consent_granted": True, "persona_id": pid},
        ).status_code == 200
        res_p = api_client.post(
            f"/api/v1/planner/sessions/{sid}/plan/evolve-preview",
            json={
                "goals": [
                    {
                        "goal_id": f"g_{pid}",
                        "title": "Mục tiêu cá nhân",
                        "target_amount_vnd": 12_000_000,
                        "horizon_months": 6,
                        "priority": "MEDIUM",
                        "goal_type": "PURCHASE",
                        "existing_savings_vnd": 0,
                    }
                ],
                "risk_level": 2,
            },
        )
        assert res_p.status_code == 200
        evo_p = EvolutionResult.model_validate(res_p.json())
        assert evo_p.status in ("recommended", "unchanged", "review_required")


# ---------------------------------------------------------------------------
# T08: Demo Section 6 manual fixture HTTP integration
# ---------------------------------------------------------------------------
def test_t08_demo_section6_http_flow(api_client: TestClient, db) -> None:
    session_id = "evo-demo-sec6"
    _configure_manual_session(
        api_client,
        session_id,
        income=15_000_000,
        fixed=10_000_000,
        variable=0,
        initial_ef=10_000_000,
        db=db,
    )
    res = api_client.post(
        f"/api/v1/planner/sessions/{session_id}/plan/evolve-preview",
        json={
            "goals": [
                {
                    "goal_id": "g_demo",
                    "title": "Mục tiêu Demo 24 triệu",
                    "target_amount_vnd": 24_000_000,
                    "horizon_months": 6,
                    "priority": "MEDIUM",
                    "goal_type": "PURCHASE",
                    "existing_savings_vnd": 0,
                }
            ],
            "risk_level": 1,
            "ef_soft_target_override_vnd": 8_000_000,
        },
    )
    assert res.status_code == 200
    result = EvolutionResult.model_validate(res.json())
    assert result.status == "recommended"
    assert result.recommended_phased_summary is not None
    assert result.recommended_phased_summary.phase_one_months == 2
    assert result.recommended_phased_summary.phase_one_monthly_vnd == 2_000_000
    assert result.recommended_phased_summary.phase_two_monthly_vnd == 5_000_000

    # Verify M2 shock EF balance == 12M on recommended schedule
    shock_ev = next(
        e for e in result.recommended_evaluation.adverse_evaluations  # type: ignore[union-attr]
        if e.scenario_id == "MANDATORY_UNEXPECTED_EXPENSE"
    )
    assert shock_ev.monthly_trace[1].ef_balance_vnd == 12_000_000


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
    assert result.status in ("recommended", "unchanged", "review_required", "unavailable")
    assert result.rounds_completed <= settings.plan_evolution_max_rounds
    assert result.llm_calls_used <= settings.plan_evolution_max_llm_calls
    assert result.candidates_evaluated <= settings.plan_evolution_max_candidates
    assert result.simulations_run <= settings.plan_evolution_max_simulations
