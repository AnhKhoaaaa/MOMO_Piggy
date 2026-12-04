"""Bounded neuro-symbolic Generator-Evaluator-Optimizer engine for Piggy Idea #15."""

import json
import logging
from collections.abc import Callable
from hashlib import sha256
from time import monotonic

from app.schemas.evolution import (
    BoostEfReserveOp,
    CandidateSchedule,
    EvolutionRecalculateResult,
    EvolutionResult,
    LLMPatchBatch,
    LLMScenarioBatch,
    LLMScenarioSelectionBatch,
    OptimizeYieldAllocationOp,
    OpportunityResult,
    PhasedContributionOp,
    PlanEvaluation,
    PlanPatch,
    PlanPatchProposal,
    PlanningSnapshot,
    ScenarioEvaluation,
    ScenarioEventSpec,
    ScenarioSpec,
    SelectedScenarioInput,
    ShiftFlexibleGoalOp,
    StopCode,
    StressScenarioResult,
    TrimVariableSpendingOp,
)
from app.schemas.planner import PlannerTrace
from app.services.errors import DomainValidationError
from app.services.evolution_catalog import (
    CATALOG_BY_ID,
    CatalogScenarioDef,
    compile_catalog_scenario,
    filter_catalog_for_snapshot,
    format_event_summary_vi,
)
from app.services.evolution_evaluator import (
    _patch_canonical_key,
    assess_stress_outcome,
    build_baseline_schedule,
    build_candidate_schedule,
    build_comparison_deltas,
    build_phased_summary,
    build_safe_phased_plan,
    compile_scenario,
    describe_patch_changes_vi,
    evaluate_opportunity,
    evaluate_schedule_on_scenario,
    evaluate_stress_schedule_on_scenario,
    ranking_key,
    strictly_better_than_baseline,
)
from app.services.llm_gateway import LLMGateway, LLMGatewayError, LLMSettings
from app.services.policy_loader import PlannerPolicy, load_policy

logger = logging.getLogger(__name__)

MAX_EXTRA_ADVERSE = 4
MAX_OPPORTUNITIES = 2


def _mandatory_scenarios(snapshot: PlanningSnapshot) -> tuple[ScenarioSpec, list[ScenarioSpec]]:
    h = snapshot.horizon_months
    base = compile_scenario(
        snapshot,
        scenario_id="BASE",
        category="BASE",
        source="BASE",
        title_vi="Kịch bản cơ sở (Base case)",
        events=[],
    )
    shock_m = min(2, h)
    drop_start = min(3, h)
    drop_dur = 2 if drop_start + 1 <= h else 1
    mandatory_adverse = [
        compile_scenario(
            snapshot,
            scenario_id="MANDATORY_UNEXPECTED_EXPENSE",
            category="ADVERSE",
            source="MANDATORY_RULE",
            title_vi=f"Chi đột xuất ngoài dự kiến vào tháng {shock_m}",
            events=[
                ScenarioEventSpec(
                    event_type="UNEXPECTED_EXPENSE",
                    start_month=shock_m,
                    duration_months=1,
                    magnitude_band="MEDIUM",
                )
            ],
        ),
        compile_scenario(
            snapshot,
            scenario_id="MANDATORY_INCOME_DROP",
            category="ADVERSE",
            source="MANDATORY_RULE",
            title_vi=f"Giảm thu nhập tạm thời từ tháng {drop_start}",
            events=[
                ScenarioEventSpec(
                    event_type="TEMP_INCOME_DROP",
                    start_month=drop_start,
                    duration_months=drop_dur,
                    magnitude_band="MEDIUM",
                )
            ],
        ),
    ]
    return base, mandatory_adverse


def _rule_based_extra_scenarios(snapshot: PlanningSnapshot) -> list[tuple[str, str, list[ScenarioEventSpec]]]:
    """Deterministic fallback proposals covering up to 4 adverse + 2 opportunity scenarios."""
    h = snapshot.horizon_months
    signal_ids = {s.signal_id: s for s in snapshot.signals}
    vol_ids = [s.signal_id for s in snapshot.signals if s.signal_type == "INCOME_VOLATILITY"][:1]
    bonus_ids = [s.signal_id for s in snapshot.signals if s.signal_type == "HISTORICAL_BONUS"][:1]

    m2 = min(2, h)
    m4 = min(4, h)
    candidates: list[tuple[str, str, list[ScenarioEventSpec]]] = [
        (
            "ADVERSE",
            f"Chi đột xuất trùng kỳ thu nhập giảm ở tháng {m2}",
            [
                ScenarioEventSpec(event_type="UNEXPECTED_EXPENSE", start_month=m2, duration_months=1, magnitude_band="MEDIUM"),
                ScenarioEventSpec(event_type="TEMP_INCOME_DROP", start_month=m2, duration_months=1, magnitude_band="LOW", evidence_ids=vol_ids),
            ],
        ),
        (
            "ADVERSE",
            "Chi phí thiết yếu tăng từ tháng 1",
            [
                ScenarioEventSpec(event_type="ESSENTIAL_EXPENSE_RISE", start_month=1, duration_months=min(h, 6), magnitude_band="MEDIUM"),
            ],
        ),
        (
            "ADVERSE",
            f"Chi đột xuất mức cao ở tháng {m4}",
            [
                ScenarioEventSpec(event_type="UNEXPECTED_EXPENSE", start_month=m4, duration_months=1, magnitude_band="HIGH"),
            ],
        ),
        (
            "ADVERSE",
            f"Biến động thu nhập mạnh từ tháng {m2}",
            [
                ScenarioEventSpec(
                    event_type="TEMP_INCOME_DROP",
                    start_month=m2,
                    duration_months=2 if m2 + 1 <= h else 1,
                    magnitude_band="HIGH",
                    evidence_ids=vol_ids,
                ),
            ],
        ),
        (
            "OPPORTUNITY",
            f"Thưởng bổ sung vào tháng {m4}",
            [
                ScenarioEventSpec(
                    event_type="ONE_OFF_BONUS",
                    start_month=m4,
                    duration_months=1,
                    magnitude_band="MEDIUM",
                    evidence_ids=bonus_ids,
                ),
            ],
        ),
        (
            "OPPORTUNITY",
            f"Tăng lương định kỳ từ tháng {m4}",
            [
                ScenarioEventSpec(
                    event_type="SALARY_RAISE",
                    start_month=m4,
                    duration_months=1,
                    magnitude_band="LOW",
                ),
            ],
        ),
    ]
    return candidates


def _rule_based_patch_candidates(snapshot: PlanningSnapshot) -> list[PlanPatchProposal]:
    """Deterministic patch search queue honoring locks, horizon, leaks, and EF rules."""
    h = snapshot.horizon_months
    locked = set(snapshot.locked_goal_ids)
    has_var_room = snapshot.expense_var_avg_vnd >= 100_000
    proposals: list[PlanPatchProposal] = []

    sorted_goals = sorted(
        snapshot.goals,
        key=lambda g: (-snapshot.baseline_goal_contributions.get(g.goal_id, 0), g.goal_id),
    )

    # 1) Best phased schedule candidates (early_m=2 HALF first) + Trim candidates interleaved so Round 1 tests diverse levers.
    if sorted_goals:
        primary_g = sorted_goals[0]
        if snapshot.baseline_goal_contributions.get(primary_g.goal_id, 0) > 0 and min(h, primary_g.horizon_months) >= 3:
            proposals.append(
                PlanPatchProposal(
                    rationale_vi=(
                        f"Giãn mức góp mục tiêu «{primary_g.title}» trong 2 tháng đầu để giữ đệm dự phòng và bù đủ ở các tháng sau"
                    ),
                    ops=[PhasedContributionOp(op="PHASED_CONTRIBUTION", goal_id=primary_g.goal_id, early_months=2, early_ratio_band="HALF")],
                )
            )
    if has_var_room:
        proposals.append(
            PlanPatchProposal(
                rationale_vi="Tiết giảm chi tiêu biến đổi (HIGH) để bổ sung dự phòng thanh khoản hàng tháng",
                ops=[TrimVariableSpendingOp(op="TRIM_VARIABLE_SPENDING", trim_band="HIGH")],
            )
        )

    for g in sorted_goals:
        if snapshot.baseline_goal_contributions.get(g.goal_id, 0) <= 0:
            continue
        goal_end = min(h, g.horizon_months)
        if goal_end < 3:
            continue
        for early_m in [2, 1, 3]:
            if early_m >= goal_end:
                continue
            for ratio_band in ("HALF", "PAUSE", "QUARTER"):
                proposals.append(
                    PlanPatchProposal(
                        rationale_vi=(
                            f"Giãn mức góp mục tiêu «{g.title}» trong {early_m} tháng đầu để giữ đệm dự phòng và bù đủ ở các tháng sau"
                        ),
                        ops=[PhasedContributionOp(op="PHASED_CONTRIBUTION", goal_id=g.goal_id, early_months=early_m, early_ratio_band=ratio_band)],
                    )
                )
                if has_var_room:
                    proposals.append(
                        PlanPatchProposal(
                            rationale_vi=(
                                f"Giãn góp «{g.title}» {early_m} tháng đầu kết hợp tiết giảm chi biến đổi"
                            ),
                            ops=[
                                PhasedContributionOp(op="PHASED_CONTRIBUTION", goal_id=g.goal_id, early_months=early_m, early_ratio_band=ratio_band),
                                TrimVariableSpendingOp(op="TRIM_VARIABLE_SPENDING", trim_band="MEDIUM"),
                            ],
                        )
                    )

    # 2) Remaining variable spending trims to lift EF buffer when leaks/variable room exist.
    if has_var_room:
        for band in ("MEDIUM", "LOW"):
            proposals.append(
                PlanPatchProposal(
                    rationale_vi=f"Tiết giảm chi tiêu biến đổi ({band}) để bổ sung dự phòng thanh khoản hàng tháng",
                    ops=[TrimVariableSpendingOp(op="TRIM_VARIABLE_SPENDING", trim_band=band)],
                )
            )

    # 3) Yield optimization for eligible >= 12m goals with sufficient EF.
    if snapshot.initial_ef_vnd >= snapshot.ef_soft_target_vnd:
        for g in sorted_goals:
            if g.horizon_months >= 12:
                proposals.append(
                    PlanPatchProposal(
                        rationale_vi=f"Tối ưu phân bổ sinh lời cho mục tiêu dài hạn «{g.title}»",
                        ops=[OptimizeYieldAllocationOp(op="OPTIMIZE_YIELD_ALLOCATION", goal_id=g.goal_id)],
                    )
                )

    # 4) Temporary EF boost on flexible goals (multi-goal or >H horizon).
    flex_goals = [g for g in sorted_goals if g.goal_id not in locked]
    if flex_goals:
        for band in ("MEDIUM", "LOW"):
            proposals.append(
                PlanPatchProposal(
                    rationale_vi=f"Ưu tiên giữ đệm quỹ dự phòng đầu kỳ ({band}) trên nhóm mục tiêu linh hoạt",
                    ops=[BoostEfReserveOp(op="BOOST_EF_RESERVE", reserve_band=band)],
                )
            )
        for g in flex_goals:
            if g.horizon_months > h:
                proposals.append(
                    PlanPatchProposal(
                        rationale_vi=f"Nới kỳ hạn mục tiêu linh hoạt «{g.title}» thêm 3 tháng",
                        ops=[ShiftFlexibleGoalOp(op="SHIFT_FLEXIBLE_GOAL", goal_id=g.goal_id, extra_months=3)],
                    )
                )

    return proposals


def _fmt_vnd(amount: int) -> str:
    return f"{amount:,}".replace(",", ".")


def _sanitize_second_person_vi(text: str) -> str:
    cleaned = text.strip()
    cleaned = cleaned.replace("Người dùng", "Bạn").replace("người dùng", "bạn")
    cleaned = cleaned.replace("Khách hàng", "Bạn").replace("khách hàng", "bạn")
    return cleaned


def _build_catalog_selection_prompt(
    snapshot: PlanningSnapshot,
    filtered_catalog: list[CatalogScenarioDef],
) -> tuple[str, str]:
    """Build compact prompt for selecting 3–4 diverse scenarios from the pre-filtered 15-item catalog."""
    system = (
        "Bạn là chuyên gia tài chính cá nhân cho ứng dụng góp quỹ Piggy tại Việt Nam. "
        "Nhiệm vụ: từ danh sách kịch bản đã lọc sẵn, hãy chọn 3 đến 4 kịch bản thực tế và sát với hoàn cảnh người dùng nhất. "
        "Quy tắc bắt buộc:\n"
        "- Chỉ chọn scenario_id có trong danh sách cung cấp.\n"
        "- Tối đa 2 kịch bản thuộc cùng một group (INCOME, UNEXPECTED, FIXED_COST, SEASONAL) để tránh trùng lặp.\n"
        "- Chọn start_month phù hợp (>= min_start_month nếu horizon cho phép) và magnitude_band (LOW/MEDIUM/HIGH).\n"
        "- Viết why_relevant_vi đúng 1 câu ngắn tiếng Việt tự nhiên giải thích vì sao tình huống này đáng kiểm tra với bạn (KHÔNG bịa số VND mới).\n"
        "- Luôn xưng hô trực tiếp là 'bạn' hoặc 'Bạn', TUYỆT ĐỐI không dùng 'người dùng' hay 'khách hàng'."
    )
    profile = snapshot.stress_profile
    profile_dict = (
        profile.model_dump(mode="json")
        if profile is not None
        else {
            "fixed_expense_ratio": round(snapshot.expense_fixed_vnd / snapshot.income_stable_vnd, 2)
            if snapshot.income_stable_vnd > 0
            else 1.0,
            "ef_months_covered": round(snapshot.initial_ef_vnd / snapshot.expense_fixed_vnd, 2)
            if snapshot.expense_fixed_vnd > 0
            else 0.0,
            "horizon_months": snapshot.horizon_months,
        }
    )
    catalog_summary = [
        {
            "scenario_id": item.scenario_id,
            "group": item.group,
            "title_vi": item.title_vi,
            "default_magnitude": item.default_magnitude_band,
            "min_start_month": min(snapshot.horizon_months, item.min_start_month),
            "tags": item.tags,
        }
        for item in filtered_catalog
    ]
    payload = {
        "horizon_months": snapshot.horizon_months,
        "volatility_flag": snapshot.volatility_flag,
        "stress_profile": profile_dict,
        "catalog": catalog_summary,
    }
    return system, f"Hồ sơ tóm tắt và kho kịch bản hợp lệ:\n{payload}"
    """Build strictly privacy-sanitized scenario generation prompt (zero raw memos or PII)."""
    system = (
        "Bạn là chuyên gia kiểm thử sức chống chịu tài chính cá nhân tại Việt Nam. "
        "Chỉ xuất JSON đúng schema gồm tối đa 4 kịch bản ADVERSE và 2 kịch bản OPPORTUNITY. "
        "Không bịa số tiền cụ thể; chỉ chọn event_type, start_month (1..horizon), duration_months, "
        "magnitude_band (LOW/MEDIUM/HIGH), và evidence_ids có trong danh sách tín hiệu."
    )
    payload = {
        "horizon_months": snapshot.horizon_months,
        "income_stable_vnd": snapshot.income_stable_vnd,
        "expense_fixed_vnd": snapshot.expense_fixed_vnd,
        "expense_var_avg_vnd": snapshot.expense_var_avg_vnd,
        "safe_surplus_vnd": snapshot.safe_surplus_vnd,
        "initial_ef_vnd": snapshot.initial_ef_vnd,
        "ef_soft_target_vnd": snapshot.ef_soft_target_vnd,
        "goals": [
            {"goal_id": g.goal_id, "horizon_months": g.horizon_months, "priority": g.priority, "goal_type": g.goal_type}
            for g in snapshot.goals
        ],
        "signals": [s.model_dump(mode="json") for s in snapshot.signals],
    }
    return system, f"Tóm tắt hồ sơ tổng hợp (không có dữ liệu định danh):\n{payload}"


def _build_optimizer_prompt(
    snapshot: PlanningSnapshot,
    current_best: PlanEvaluation,
    round_idx: int,
    tried_keys: set[str],
) -> tuple[str, str]:
    """Build feedback prompt for Optimizer LLM call from deterministic trace only."""
    system = (
        "Bạn là bộ đề xuất cải tiến lịch góp tài chính (PlanPatch) cho Piggy. "
        "Nhiệm vụ: đề xuất tối đa 2 PlanPatch hợp lệ từ các op được phép để giảm thiếu hụt dự phòng "
        "và sửa các gate cứng bị lỗi mà KHÔNG làm giảm tỷ lệ hoàn thành mục tiêu ở base case và KHÔNG đụng mục tiêu khóa."
    )
    failing_gates = [
        {
            "scenario_id": ev.scenario_id,
            "gates": [
                {"code": g.gate_code, "first_month": g.first_month, "shortfall_vnd": g.shortfall_vnd}
                for g in ev.gate_violations
            ],
            "worst_ef_shortfall_vnd": ev.worst_ef_shortfall_vnd,
            "first_affected_month": ev.first_affected_month,
        }
        for ev in current_best.adverse_evaluations
        if not ev.all_hard_gates_passed or ev.worst_ef_shortfall_vnd > 0
    ]
    payload = {
        "round": round_idx,
        "horizon_months": snapshot.horizon_months,
        "safe_surplus_vnd": snapshot.safe_surplus_vnd,
        "expense_var_avg_vnd": snapshot.expense_var_avg_vnd,
        "initial_ef_vnd": snapshot.initial_ef_vnd,
        "ef_soft_target_vnd": snapshot.ef_soft_target_vnd,
        "goals": [
            {
                "goal_id": g.goal_id,
                "horizon_months": g.horizon_months,
                "priority": g.priority,
                "locked": g.goal_id in snapshot.locked_goal_ids,
                "baseline_monthly_vnd": snapshot.baseline_goal_contributions.get(g.goal_id, 0),
            }
            for g in snapshot.goals
        ],
        "current_best_status": {
            "worst_adverse_ef_shortfall_vnd": current_best.worst_adverse_ef_shortfall_vnd,
            "total_adverse_ef_shortfall_vnd": current_best.total_adverse_ef_shortfall_vnd,
            "failing_adverse_traces": failing_gates[:4],
        },
        "already_tried_count": len(tried_keys),
    }
    return system, f"Phản hồi từ evaluator Python:\n{payload}"


class PlanEvolutionEngine:
    """Orchestrates Scenario Generation -> Matrix Evaluation -> Bounded Iterative Patch Optimization."""

    def __init__(
        self,
        *,
        policy: PlannerPolicy | None = None,
        settings: LLMSettings | None = None,
        gateway: LLMGateway | None = None,
        clock: Callable[[], float] = monotonic,
    ) -> None:
        self.policy = policy or load_policy()
        self.settings = settings or LLMSettings()
        self.gateway = gateway or LLMGateway(self.settings)
        self.clock = clock

    async def _select_stress_scenarios(
        self,
        snapshot: PlanningSnapshot,
        *,
        deadline_ts: float,
        llm_calls_used: int,
    ) -> tuple[list[tuple[CatalogScenarioDef, ScenarioSpec, str]], int, bool]:
        """Select 3–4 diverse scenarios (max 2 per group) from the pre-filtered 15-item catalog."""
        filtered = filter_catalog_for_snapshot(snapshot)
        filtered_map = {item.scenario_id: item for item in filtered}
        chosen: list[tuple[CatalogScenarioDef, ScenarioSpec, str]] = []
        used_ids: set[str] = set()
        group_counts: dict[str, int] = {}
        fallback_used = False
        ai_enabled = self.settings.plan_evolution_ai_enabled

        if (
            ai_enabled
            and llm_calls_used < self.settings.plan_evolution_max_llm_calls
            and self.clock() < deadline_ts
        ):
            llm_calls_used += 1
            remaining = max(0.01, deadline_ts - self.clock())
            call_timeout = min(self.settings.plan_evolution_llm_call_timeout_seconds, remaining)
            sys_prompt, user_prompt = _build_catalog_selection_prompt(snapshot, filtered)
            try:
                batch = await self.gateway.generate_structured(
                    system=sys_prompt,
                    prompt=user_prompt,
                    response_model=LLMScenarioSelectionBatch,
                    allow_fallback=False,
                    timeout_seconds=call_timeout,
                    max_retries=0,
                )
                for sel in batch.selections:
                    if len(chosen) >= 4:
                        break
                    cat_item = filtered_map.get(sel.scenario_id)
                    if cat_item is None or cat_item.scenario_id in used_ids:
                        fallback_used = True
                        continue
                    if group_counts.get(cat_item.group, 0) >= 2:
                        fallback_used = True
                        continue
                    compiled = compile_catalog_scenario(
                        snapshot,
                        cat_item,
                        start_month=sel.start_month,
                        magnitude_band=sel.magnitude_band,
                        source="AI",
                    )
                    used_ids.add(cat_item.scenario_id)
                    group_counts[cat_item.group] = group_counts.get(cat_item.group, 0) + 1
                    chosen.append((cat_item, compiled, _sanitize_second_person_vi(sel.why_relevant_vi)))
            except (LLMGatewayError, TimeoutError, Exception) as exc:
                logger.info("Catalog scenario selector LLM fallback reason=%s", type(exc).__name__)
                fallback_used = True

        target_count = 4 if len(filtered) >= 4 else len(filtered)
        if len(chosen) < target_count:
            if ai_enabled and not fallback_used and self.settings.plan_evolution_max_llm_calls > 0:
                fallback_used = True
            profile = snapshot.stress_profile
            group_order = ["UNEXPECTED", "INCOME", "FIXED_COST", "SEASONAL"]
            if profile and profile.fixed_expense_ratio >= 0.55:
                group_order = ["FIXED_COST", "UNEXPECTED", "INCOME", "SEASONAL"]
            if snapshot.volatility_flag:
                group_order = ["INCOME", "UNEXPECTED", "FIXED_COST", "SEASONAL"]

            ordered_pool: list[CatalogScenarioDef] = []
            for grp in group_order:
                ordered_pool.extend([c for c in filtered if c.group == grp])
            for c in filtered:
                if c not in ordered_pool:
                    ordered_pool.append(c)

            for max_per_group in (1, 2):
                for cat_item in ordered_pool:
                    if len(chosen) >= target_count:
                        break
                    if cat_item.scenario_id in used_ids:
                        continue
                    if group_counts.get(cat_item.group, 0) >= max_per_group:
                        continue
                    compiled = compile_catalog_scenario(
                        snapshot,
                        cat_item,
                        source="RULE_FALLBACK",
                    )
                    used_ids.add(cat_item.scenario_id)
                    group_counts[cat_item.group] = group_counts.get(cat_item.group, 0) + 1
                    chosen.append((cat_item, compiled, cat_item.default_reason_vi))

        return chosen, llm_calls_used, fallback_used

    async def evolve(self, snapshot: PlanningSnapshot) -> EvolutionResult:
        """Step 1: Select 3–4 diverse scenarios, simulate P0 strictly (<0 = FAIL), and return actionable cards."""
        started_ts = self.clock()
        deadline_ts = started_ts + self.settings.plan_evolution_deadline_seconds
        llm_calls_used = 0

        base_scenario = compile_scenario(
            snapshot,
            scenario_id="BASE",
            category="BASE",
            source="BASE",
            title_vi="Kịch bản cơ sở",
            events=[],
        )
        selected_triples, llm_calls_used, fallback_used = await self._select_stress_scenarios(
            snapshot,
            deadline_ts=deadline_ts,
            llm_calls_used=llm_calls_used,
        )

        p0_schedule = build_baseline_schedule(snapshot, self.policy)
        base_eval = evaluate_stress_schedule_on_scenario(snapshot, p0_schedule, base_scenario, self.policy)
        simulations_run = 1

        stress_results: list[StressScenarioResult] = []
        adverse_evals: list[ScenarioEvaluation] = []
        adverse_specs: list[ScenarioSpec] = []

        for cat_item, sc_spec, why_vi in selected_triples:
            ev = assess_stress_outcome(
                evaluate_stress_schedule_on_scenario(snapshot, p0_schedule, sc_spec, self.policy), base_eval,
            )
            simulations_run += 1
            adverse_evals.append(ev)
            adverse_specs.append(sc_spec)
            passed = ev.all_hard_gates_passed
            deficit = ev.worst_unpaid_expense_vnd
            start_m = sc_spec.events[0].start_month if sc_spec.events else 1
            band = sc_spec.events[0].magnitude_band if sc_spec.events else cat_item.default_magnitude_band
            event_summary = format_event_summary_vi(snapshot, sc_spec)
            if deficit:
                impact_summary = f"Có tháng chưa thanh toán được {_fmt_vnd(deficit)} đ."
            elif not passed:
                impact_summary = "Có khoản góp bắt buộc không giữ được."
            elif ev.total_goal_shortfall_vnd:
                impact_summary = f"Thiếu {_fmt_vnd(ev.total_goal_shortfall_vnd)} đ ở mốc đánh giá mục tiêu."
            elif ev.outcome_status == "RECOVERABLE":
                impact_summary = f"Tiến độ phục hồi sau {ev.recovery_months} tháng."
            else:
                impact_summary = "Các khoản chi được thanh toán và tiến độ mục tiêu giữ được."
            stress_results.append(
                StressScenarioResult(
                    scenario_id=sc_spec.scenario_id,
                    group=cat_item.group,
                    title_vi=sc_spec.title_vi,
                    source=sc_spec.source,
                    start_month=start_m,
                    magnitude_band=band,
                    why_relevant_vi=why_vi,
                    event_summary_vi=event_summary,
                    impact_summary_vi=impact_summary,
                    passed=passed,
                    min_ef_balance_vnd=ev.min_ef_balance_vnd,
                    ef_deficit_vnd=deficit,
                    first_fail_month=ev.first_affected_month,
                    monthly_trace=ev.monthly_trace,
                    outcome_status=ev.outcome_status,
                    goal_shortfall_vnd=ev.total_goal_shortfall_vnd,
                    unpaid_expense_vnd=ev.total_unpaid_expense_vnd,
                )
            )

        stress_results.sort(key=lambda r: (1 if r.passed else 0, r.min_ef_balance_vnd))

        fail_count = sum(1 for r in stress_results if not r.passed)
        worst_ev = max(adverse_evals, key=lambda e: (e.worst_unpaid_expense_vnd, len(e.gate_violations)), default=None)
        priority = {"HIGH": 0, "MEDIUM": 1, "LOW": 2}
        ordered_goals = sorted(snapshot.goals, key=lambda g: (priority[g.priority], g.goal_id))
        gap_maps = [{g.goal_id: g.shortfall_vnd for g in ev.goal_outcomes} for ev in adverse_evals]
        goal_gaps = [sum(gap[g.goal_id] for gap in gap_maps) for g in ordered_goals]
        baseline_feasible = (
            base_eval.all_hard_gates_passed and not base_eval.total_goal_shortfall_vnd
            and snapshot.baseline_simulation.feasibility.status == "FEASIBLE"
        )
        p0_eval = PlanEvaluation(
            schedule_id=p0_schedule.schedule_id,
            label_vi=p0_schedule.label_vi,
            is_baseline=True,
            patch=None,
            passed_all_hard_gates=base_eval.all_hard_gates_passed and fail_count == 0,
            preserves_base_goals=baseline_feasible,
            is_eligible=baseline_feasible and fail_count == 0,
            worst_adverse_ef_shortfall_vnd=worst_ev.worst_unpaid_expense_vnd if worst_ev else 0,
            total_adverse_ef_shortfall_vnd=sum(ev.total_unpaid_expense_vnd for ev in adverse_evals),
            adverse_goal_shortfall_by_priority=goal_gaps,
            total_adverse_goal_shortfall_vnd=sum(goal_gaps),
            schedule_change_l1_vnd=0,
            first_affected_month=min((ev.first_affected_month for ev in adverse_evals if ev.first_affected_month),
                                     default=None),
            worst_adverse_scenario_id=worst_ev.scenario_id if worst_ev and not worst_ev.all_hard_gates_passed else None,
            base_evaluation=base_eval,
            adverse_evaluations=adverse_evals,
        )

        opportunities_eval: list[OpportunityResult] = []
        bonus_ids = [s.signal_id for s in snapshot.signals if s.signal_type == "HISTORICAL_BONUS"][:1]
        if bonus_ids:
            m_opp = min(4, snapshot.horizon_months)
            opp_spec = compile_scenario(
                snapshot,
                scenario_id="OPP_BONUS_1",
                category="OPPORTUNITY",
                source="RULE_FALLBACK",
                title_vi="Thưởng hoặc thu nhập bổ sung một lần",
                events=[
                    ScenarioEventSpec(
                        event_type="ONE_OFF_BONUS",
                        start_month=m_opp,
                        duration_months=1,
                        magnitude_band="MEDIUM",
                        evidence_ids=bonus_ids,
                    )
                ],
            )
            opportunities_eval.append(evaluate_opportunity(snapshot, p0_schedule, opp_spec, self.policy, baseline=base_eval))
            simulations_run += 1

        disruption_count = sum(r.outcome_status != "UNAFFECTED" for r in stress_results)
        if not baseline_feasible:
            status = "review_required"
            reason_code = "BASELINE_INFEASIBLE"
            summary_vi = "Kế hoạch gốc còn thiếu ở mốc mục tiêu hoặc không đủ cho các khoản bắt buộc."
        elif disruption_count == 0:
            status = "unchanged"
            reason_code = "BASELINE_PASSED_ALL_SELECTED_STRESS"
            summary_vi = f"Giữ được tiến độ trong {len(stress_results)} tình huống đã thử."
        else:
            status = "review_required"
            reason_code = "STRESS_DEFICIT_DETECTED" if fail_count else "STRESS_GOAL_IMPACT"
            summary_vi = f"{disruption_count}/{len(stress_results)} tình huống ảnh hưởng đến thanh toán hoặc tiến độ."

        disclaimers = self._disclaimers(snapshot.horizon_months)
        if snapshot.initial_wallet_vnd > snapshot.initial_available_cash_vnd + snapshot.initial_bill_reserve_vnd:
            disclaimers.insert(0, "Một phần số dư ví đầu kỳ chưa được xác minh để dùng trong mô phỏng.")
        if snapshot.period_budget_vnd is not None and snapshot.period_budget_vnd < snapshot.safe_surplus_vnd:
            disclaimers.insert(
                0,
                f"Kỳ hiện tại đang có khoản chi phát sinh làm ngân sách kỳ còn {_fmt_vnd(snapshot.period_budget_vnd)} đ; "
                "mô phỏng dùng giới hạn kỳ này trong tháng đầu rồi dùng khoản dư dài hạn.",
            )

        return EvolutionResult(
            status=status,
            snapshot_version=snapshot.snapshot_version,
            config_version=snapshot.config_version,
            policy_version=snapshot.policy_version,
            horizon_months=snapshot.horizon_months,
            stop_code="CONVERGED_PLATEAU",
            rounds_completed=1,
            llm_calls_used=llm_calls_used,
            candidates_evaluated=1,
            simulations_run=simulations_run,
            fallback_used=fallback_used,
            ai_enabled=self.settings.plan_evolution_ai_enabled,
            reason_code=reason_code,
            summary_vi=summary_vi,
            ef_soft_target_vnd=snapshot.ef_soft_target_vnd,
            what_changed_vi=[],
            benefit_vi=None,
            disclaimers_vi=disclaimers,
            stress_scenarios=stress_results,
            baseline_schedule=p0_schedule,
            recommended_schedule=None,
            recommended_phased_summary=None,
            baseline_evaluation=p0_eval,
            recommended_evaluation=None,
            comparison_deltas=None,
            scenarios_locked=[base_scenario, *adverse_specs],
            opportunities=opportunities_eval,
            trace=PlannerTrace(
                tools_used=["evolution_snapshot", "evolution_catalog", "evolution_evaluator"],
                policy_version=snapshot.policy_version,
            ),
        )

    def recalculate_for_selected(
        self,
        snapshot: PlanningSnapshot,
        selected_inputs: list[SelectedScenarioInput],
    ) -> EvolutionRecalculateResult:
        """Step 2 compares deterministic policies for the user's selected scenarios."""
        compiled_pairs: list[tuple[ScenarioSpec, str]] = []
        by_id: dict[str, tuple[int, str, str]] = {}
        for sel in selected_inputs:
            cat_item = CATALOG_BY_ID.get(sel.scenario_id)
            if cat_item is None:
                raise DomainValidationError(f"Unknown stress scenario id: {sel.scenario_id}")
            title = sel.title_vi or cat_item.title_vi
            parameters = (sel.start_month, sel.magnitude_band, title)
            if sel.scenario_id in by_id:
                if by_id[sel.scenario_id] != parameters:
                    raise DomainValidationError("Một tình huống được chọn nhiều lần với thông tin khác nhau.")
                continue
            by_id[sel.scenario_id] = parameters
            spec = compile_catalog_scenario(
                snapshot,
                cat_item,
                start_month=sel.start_month,
                magnitude_band=sel.magnitude_band,
                source="RULE_FALLBACK",
                title_vi=title,
            )
            compiled_pairs.append((spec, format_event_summary_vi(snapshot, spec)))

        if not compiled_pairs:
            raise DomainValidationError("Cần chọn ít nhất 1 kịch bản để tính lại lộ trình an toàn.")

        result = build_safe_phased_plan(
            snapshot, compiled_pairs, self.policy,
            max_candidates=self.settings.plan_evolution_max_candidates,
            max_simulations=self.settings.plan_evolution_max_simulations,
            deadline=self.clock() + self.settings.plan_evolution_deadline_seconds,
            clock=self.clock,
        )
        if result.adaptive_policy is not None:
            evidence = result.model_dump(mode="json", include={
                "snapshot_version", "adaptive_policy", "status", "adjusted_goals",
                "monthly_schedule", "scenario_comparisons", "residual_risks",
            })
            result.recommendation_version = sha256(json.dumps(evidence, sort_keys=True).encode()).hexdigest()[:24]
        return result

    @staticmethod
    def _benefit_vi(
        status: str,
        p0_eval: PlanEvaluation,
        rec_eval: PlanEvaluation | None,
        deltas,
    ) -> str | None:
        if status != "recommended" or rec_eval is None:
            return None
        p0_min_ef = min((e.min_ef_balance_vnd for e in p0_eval.adverse_evaluations), default=0)
        rec_min_ef = min((e.min_ef_balance_vnd for e in rec_eval.adverse_evaluations), default=0)
        if not p0_eval.passed_all_hard_gates and rec_eval.passed_all_hard_gates:
            return (
                f"Tránh được tình huống hụt tiền khi gặp biến cố: quỹ dự phòng thấp nhất tăng từ "
                f"{p0_min_ef:,} đ lên {rec_min_ef:,} đ mà vẫn giữ đúng tiến độ mục tiêu."
            ).replace(",", ".")
        return (
            f"Giảm mức hụt quỹ dự phòng từ {p0_eval.worst_adverse_ef_shortfall_vnd:,} đ xuống "
            f"{rec_eval.worst_adverse_ef_shortfall_vnd:,} đ "
            f"(dự phòng thấp nhất từ {p0_min_ef:,} đ lên {rec_min_ef:,} đ) mà không làm chậm mục tiêu."
        ).replace(",", ".")

    @staticmethod
    def _summary_vi(
        status: str,
        p0_eval: PlanEvaluation,
        rec_eval: PlanEvaluation | None,
        phased_summary,
        deltas,
        what_changed_vi: list[str],
    ) -> str:
        p0_min_ef = min((e.min_ef_balance_vnd for e in p0_eval.adverse_evaluations), default=0)
        if status == "recommended" and rec_eval is not None:
            rec_min_ef = min((e.min_ef_balance_vnd for e in rec_eval.adverse_evaluations), default=0)
            lead = (
                f"Nên điều chỉnh nhẹ để quỹ dự phòng an toàn hơn: khi gặp biến cố xấu nhất, "
                f"số dư dự phòng giữ được ở mức {rec_min_ef:,} đ thay vì {p0_min_ef:,} đ, "
                f"trong khi tiến độ mục tiêu gốc vẫn giữ nguyên."
            ).replace(",", ".")
            if phased_summary is not None:
                return f"{lead} {phased_summary.description_vi}"
            if what_changed_vi:
                return f"{lead} {what_changed_vi[0]}"
            return lead
        if status == "unchanged":
            return (
                f"Kế hoạch hiện tại đã đủ an toàn: trong mọi kịch bản rủi ro đã thử, "
                f"quỹ dự phòng vẫn giữ được ít nhất {p0_min_ef:,} đ và không bị hụt chi tiêu thiết yếu."
            ).replace(",", ".")
        first_fail = next(
            (v for e in p0_eval.adverse_evaluations for v in e.gate_violations),
            None,
        )
        detail = first_fail.message_vi if first_fail else "Quỹ dự phòng có thể bị hụt sâu nếu biến cố xảy ra."
        return f"Kế hoạch hiện tại dễ bị thiếu tiền nếu gặp rủi ro ({detail}). Bạn nên giảm bớt mức góp mục tiêu hoặc bổ sung quỹ dự phòng trước."

    @staticmethod
    def _disclaimers(horizon_months: int) -> list[str]:
        return [
            "Kết quả chỉ là bản xem trước (PREVIEW), chưa thay đổi kế hoạch đang lưu hay số dư sổ cái.",
            f"Mô phỏng dùng độ phân giải theo từng tháng (1–{horizon_months} tháng) theo quy ước của bộ giải Piggy.",
            "Tỷ lệ vượt kiểm thử chỉ phản ánh tập kịch bản bất lợi và giả định đã khóa cho phiên bản này, không đảm bảo mọi rủi ro ngoài thực tế.",
        ]
