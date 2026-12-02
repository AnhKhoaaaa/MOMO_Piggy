"""Bounded neuro-symbolic Generator-Evaluator-Optimizer engine for Piggy Idea #15."""

import logging
from collections.abc import Callable
from time import monotonic

from app.schemas.evolution import (
    BoostEfReserveOp,
    CandidateSchedule,
    EvolutionResult,
    LLMPatchBatch,
    LLMScenarioBatch,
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
    ShiftFlexibleGoalOp,
    StopCode,
    TrimVariableSpendingOp,
)
from app.schemas.planner import PlannerTrace
from app.services.errors import DomainValidationError
from app.services.evolution_evaluator import (
    _patch_canonical_key,
    build_baseline_schedule,
    build_candidate_schedule,
    build_comparison_deltas,
    build_phased_summary,
    compile_scenario,
    evaluate_opportunity,
    evaluate_schedule_on_scenario,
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


def _build_scenario_prompt(snapshot: PlanningSnapshot) -> tuple[str, str]:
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

    async def _generate_scenarios(
        self,
        snapshot: PlanningSnapshot,
        *,
        deadline_ts: float,
        llm_calls_used: int,
    ) -> tuple[ScenarioSpec, list[ScenarioSpec], list[ScenarioSpec], int, bool]:
        base, mandatory_adverse = _mandatory_scenarios(snapshot)
        adverse: list[ScenarioSpec] = list(mandatory_adverse)
        opportunities: list[ScenarioSpec] = []
        seen_fps = {base.fingerprint, *(s.fingerprint for s in adverse)}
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
            sys_prompt, user_prompt = _build_scenario_prompt(snapshot)
            try:
                batch = await self.gateway.generate_structured(
                    system=sys_prompt,
                    prompt=user_prompt,
                    response_model=LLMScenarioBatch,
                    allow_fallback=False,
                    timeout_seconds=call_timeout,
                    max_retries=0,
                )
                extra_adv = 0
                for idx, item in enumerate(batch.scenarios, start=1):
                    if item.category == "ADVERSE" and extra_adv >= MAX_EXTRA_ADVERSE:
                        continue
                    if item.category == "OPPORTUNITY" and len(opportunities) >= MAX_OPPORTUNITIES:
                        continue
                    try:
                        compiled = compile_scenario(
                            snapshot,
                            scenario_id=f"AI_{item.category}_{idx}",
                            category=item.category,
                            source="AI",
                            title_vi=item.title_vi,
                            events=item.events,
                        )
                    except DomainValidationError:
                        fallback_used = True
                        continue
                    if compiled.fingerprint in seen_fps:
                        continue
                    seen_fps.add(compiled.fingerprint)
                    if compiled.category == "ADVERSE":
                        adverse.append(compiled)
                        extra_adv += 1
                    else:
                        opportunities.append(compiled)
            except (LLMGatewayError, TimeoutError, Exception) as exc:
                logger.info("Scenario generator LLM fallback reason=%s", type(exc).__name__)
                fallback_used = True

        # Fill remaining adverse (up to 4 extra) and opportunity (up to 2) deterministically.
        extra_adv_count = len(adverse) - len(mandatory_adverse)
        if extra_adv_count < MAX_EXTRA_ADVERSE or len(opportunities) < MAX_OPPORTUNITIES:
            if ai_enabled and not fallback_used and self.settings.plan_evolution_max_llm_calls > 0:
                fallback_used = True
            for idx, (cat, title_vi, events) in enumerate(_rule_based_extra_scenarios(snapshot), start=1):
                if cat == "ADVERSE" and extra_adv_count >= MAX_EXTRA_ADVERSE:
                    continue
                if cat == "OPPORTUNITY" and len(opportunities) >= MAX_OPPORTUNITIES:
                    continue
                try:
                    compiled = compile_scenario(
                        snapshot,
                        scenario_id=f"RULE_{cat}_{idx}",
                        category=cat,  # type: ignore[arg-type]
                        source="RULE_FALLBACK",
                        title_vi=title_vi,
                        events=events,
                    )
                except DomainValidationError:
                    continue
                if compiled.fingerprint in seen_fps:
                    continue
                seen_fps.add(compiled.fingerprint)
                if cat == "ADVERSE":
                    adverse.append(compiled)
                    extra_adv_count += 1
                else:
                    opportunities.append(compiled)

        return base, adverse, opportunities, llm_calls_used, fallback_used

    def _evaluate_matrix_guarded(
        self,
        snapshot: PlanningSnapshot,
        schedule: CandidateSchedule,
        base_scenario: ScenarioSpec,
        adverse_scenarios: list[ScenarioSpec],
        *,
        baseline_evaluation: PlanEvaluation | None,
        deadline_ts: float,
        simulations_run: int,
        max_simulations: int,
    ) -> tuple[PlanEvaluation | None, int, bool]:
        """Evaluate complete Base + Adverse matrix only if deadline and budget allow."""
        matrix_size = 1 + len(adverse_scenarios)
        if simulations_run + matrix_size > max_simulations:
            return None, simulations_run, False

        locked_ref = snapshot.baseline_goal_contributions if not schedule.is_baseline else None
        if self.clock() >= deadline_ts:
            return None, simulations_run, True

        base_eval = evaluate_schedule_on_scenario(
            snapshot,
            schedule,
            base_scenario,
            self.policy,
            baseline_locked_contributions=locked_ref,
        )
        simulations_run += 1

        adverse_evals: list[ScenarioEvaluation] = []
        for adv in adverse_scenarios:
            if self.clock() >= deadline_ts:
                # Discard incomplete candidate mid-matrix per Section 3.4.
                return None, simulations_run, True
            adverse_evals.append(
                evaluate_schedule_on_scenario(
                    snapshot,
                    schedule,
                    adv,
                    self.policy,
                    baseline_locked_contributions=locked_ref,
                )
            )
            simulations_run += 1

        # Aggregate directly without double-counting simulations.
        preserves_base = True
        if baseline_evaluation is not None:
            base_p0_map = {o.goal_id: o for o in baseline_evaluation.base_evaluation.goal_outcomes}
            for outcome in base_eval.goal_outcomes:
                p0_out = base_p0_map.get(outcome.goal_id)
                if p0_out is not None and outcome.completion_ratio + 1e-9 < p0_out.completion_ratio:
                    preserves_base = False
                    break

        passed_all = base_eval.all_hard_gates_passed and all(e.all_hard_gates_passed for e in adverse_evals)
        is_eligible = passed_all and preserves_base

        if adverse_evals:
            worst_eval = max(
                adverse_evals,
                key=lambda e: (e.worst_ef_shortfall_vnd, e.total_ef_shortfall_vnd, e.total_goal_shortfall_vnd),
            )
            worst_ef = worst_eval.worst_ef_shortfall_vnd
            total_ef = sum(e.total_ef_shortfall_vnd for e in adverse_evals)
            worst_scenario_id = worst_eval.scenario_id
            first_affected = min(
                (e.first_affected_month for e in adverse_evals if e.first_affected_month is not None),
                default=None,
            )
            priority_rank = {"HIGH": 0, "MEDIUM": 1, "LOW": 2}
            ordered_goal_ids = [
                g.goal_id
                for g in sorted(snapshot.goals, key=lambda item: (priority_rank[item.priority], item.goal_id))
            ]
            shortfall_by_goal = [
                sum(next((o.shortfall_vnd for o in e.goal_outcomes if o.goal_id == gid), 0) for e in adverse_evals)
                for gid in ordered_goal_ids
            ]
            total_adv_goal = sum(shortfall_by_goal)
        else:
            worst_ef = total_ef = total_adv_goal = 0
            worst_scenario_id = first_affected = None
            shortfall_by_goal = [0] * len(snapshot.goals)

        p0_total_by_m = {
            m: sum(
                snapshot.baseline_goal_contributions.get(g.goal_id, 0)
                for g in snapshot.goals
                if m <= g.horizon_months
            )
            for m in range(1, snapshot.horizon_months + 1)
        }
        l1_change = sum(
            abs(sum(entry.goal_contributions.values()) - p0_total_by_m[entry.month_index])
            + entry.variable_spending_trim_vnd
            for entry in schedule.monthly_entries
        )

        return (
            PlanEvaluation(
                schedule_id=schedule.schedule_id,
                label_vi=schedule.label_vi,
                is_baseline=schedule.is_baseline,
                patch=schedule.patch,
                passed_all_hard_gates=passed_all,
                preserves_base_goals=preserves_base,
                is_eligible=is_eligible,
                worst_adverse_ef_shortfall_vnd=worst_ef,
                total_adverse_ef_shortfall_vnd=total_ef,
                adverse_goal_shortfall_by_priority=shortfall_by_goal,
                total_adverse_goal_shortfall_vnd=total_adv_goal,
                schedule_change_l1_vnd=l1_change,
                first_affected_month=first_affected,
                worst_adverse_scenario_id=worst_scenario_id,
                base_evaluation=base_eval,
                adverse_evaluations=adverse_evals,
            ),
            simulations_run,
            False,
        )

    async def evolve(self, snapshot: PlanningSnapshot) -> EvolutionResult:
        started_ts = self.clock()
        deadline_ts = started_ts + self.settings.plan_evolution_deadline_seconds
        max_rounds = self.settings.plan_evolution_max_rounds
        max_candidates = self.settings.plan_evolution_max_candidates
        max_llm_calls = self.settings.plan_evolution_max_llm_calls
        max_simulations = self.settings.plan_evolution_max_simulations

        llm_calls_used = 0
        simulations_run = 0
        candidates_evaluated = 0
        rounds_completed = 0

        base_scenario, adverse_scenarios, opportunities, llm_calls_used, fallback_used = (
            await self._generate_scenarios(snapshot, deadline_ts=deadline_ts, llm_calls_used=llm_calls_used)
        )
        scenarios_locked = [base_scenario, *adverse_scenarios, *opportunities]

        p0_schedule = build_baseline_schedule(snapshot, self.policy)
        p0_eval, simulations_run, hit_deadline = self._evaluate_matrix_guarded(
            snapshot,
            p0_schedule,
            base_scenario,
            adverse_scenarios,
            baseline_evaluation=None,
            deadline_ts=deadline_ts,
            simulations_run=simulations_run,
            max_simulations=max_simulations,
        )
        if p0_eval is None:
            return EvolutionResult(
                status="unavailable",
                snapshot_version=snapshot.snapshot_version,
                config_version=snapshot.config_version,
                policy_version=snapshot.policy_version,
                horizon_months=snapshot.horizon_months,
                stop_code="DEADLINE_REACHED" if hit_deadline else "BASELINE_UNAVAILABLE",
                rounds_completed=0,
                llm_calls_used=llm_calls_used,
                candidates_evaluated=0,
                simulations_run=simulations_run,
                fallback_used=fallback_used,
                ai_enabled=self.settings.plan_evolution_ai_enabled,
                reason_code="BASELINE_EVALUATION_INCOMPLETE",
                summary_vi="Không thể hoàn tất mô phỏng kế hoạch gốc P0 trong ngân sách thời gian hiện tại.",
                disclaimers_vi=self._disclaimers(snapshot.horizon_months),
                scenarios_locked=scenarios_locked,
                trace=PlannerTrace(
                    tools_used=["evolution_snapshot", "evolution_evaluator"],
                    policy_version=snapshot.policy_version,
                ),
            )

        best_eval = p0_eval
        best_schedule = p0_schedule
        seen_patch_keys: set[str] = set()
        rule_queue = _rule_based_patch_candidates(snapshot)
        rule_cursor = 0
        non_improving_rounds = 0
        stop_code: StopCode = "NO_MORE_PATCHES"

        def _next_rule_patches(need: int) -> list[PlanPatch]:
            nonlocal rule_cursor
            picked: list[PlanPatch] = []
            while rule_cursor < len(rule_queue) and len(picked) < need:
                prop = rule_queue[rule_cursor]
                rule_cursor += 1
                temp = PlanPatch(patch_id="TMP", source="RULE_FALLBACK", **prop.model_dump())
                key = _patch_canonical_key(temp)
                if key in seen_patch_keys:
                    continue
                seen_patch_keys.add(key)
                patch = PlanPatch(patch_id=f"R_{key}", source="RULE_FALLBACK", **prop.model_dump())
                if build_candidate_schedule(snapshot, patch, self.policy) is None:
                    continue
                picked.append(patch)
            return picked

        for round_idx in range(1, max_rounds + 1):
            if non_improving_rounds >= 2:
                stop_code = "CONVERGED_PLATEAU"
                break
            if candidates_evaluated >= max_candidates or simulations_run + (1 + len(adverse_scenarios)) > max_simulations:
                stop_code = "BUDGET_EXHAUSTED"
                break
            if self.clock() >= deadline_ts:
                stop_code = "DEADLINE_REACHED"
                break

            round_patches: list[PlanPatch] = []
            if (
                self.settings.plan_evolution_ai_enabled
                and llm_calls_used < max_llm_calls
                and self.clock() < deadline_ts
            ):
                llm_calls_used += 1
                remaining = max(0.01, deadline_ts - self.clock())
                call_timeout = min(self.settings.plan_evolution_llm_call_timeout_seconds, remaining)
                sys_p, usr_p = _build_optimizer_prompt(snapshot, best_eval, round_idx, seen_patch_keys)
                try:
                    batch = await self.gateway.generate_structured(
                        system=sys_p,
                        prompt=usr_p,
                        response_model=LLMPatchBatch,
                        allow_fallback=False,
                        timeout_seconds=call_timeout,
                        max_retries=0,
                    )
                    for prop in batch.patches:
                        if len(round_patches) >= 2:
                            break
                        temp = PlanPatch(patch_id="TMP", source="AI", **prop.model_dump())
                        key = _patch_canonical_key(temp)
                        if key in seen_patch_keys:
                            continue
                        seen_patch_keys.add(key)
                        round_patches.append(PlanPatch(patch_id=f"AI_{key}", source="AI", **prop.model_dump()))
                except (LLMGatewayError, TimeoutError, Exception) as exc:
                    logger.info("Optimizer LLM fallback round=%d reason=%s", round_idx, type(exc).__name__)
                    fallback_used = True

            if len(round_patches) < 2:
                if self.settings.plan_evolution_ai_enabled and llm_calls_used > 0 and not round_patches:
                    fallback_used = True
                round_patches.extend(_next_rule_patches(2 - len(round_patches)))

            if not round_patches:
                stop_code = "NO_MORE_PATCHES"
                break

            round_improved = False
            aborted_mid_round = False
            for patch in round_patches:
                if candidates_evaluated >= max_candidates or simulations_run + (1 + len(adverse_scenarios)) > max_simulations:
                    stop_code = "BUDGET_EXHAUSTED"
                    aborted_mid_round = True
                    break
                if self.clock() >= deadline_ts:
                    stop_code = "DEADLINE_REACHED"
                    aborted_mid_round = True
                    break

                schedule = build_candidate_schedule(snapshot, patch, self.policy)
                if schedule is None:
                    continue
                candidates_evaluated += 1
                cand_eval, simulations_run, hit_dl = self._evaluate_matrix_guarded(
                    snapshot,
                    schedule,
                    base_scenario,
                    adverse_scenarios,
                    baseline_evaluation=p0_eval,
                    deadline_ts=deadline_ts,
                    simulations_run=simulations_run,
                    max_simulations=max_simulations,
                )
                if hit_dl:
                    stop_code = "DEADLINE_REACHED"
                    aborted_mid_round = True
                    break
                if cand_eval is None:
                    stop_code = "BUDGET_EXHAUSTED"
                    aborted_mid_round = True
                    break

                if strictly_better_than_baseline(cand_eval, p0_eval):
                    if best_eval.is_baseline or ranking_key(cand_eval) < ranking_key(best_eval):
                        best_eval = cand_eval
                        best_schedule = schedule
                        round_improved = True

            if aborted_mid_round:
                break

            rounds_completed += 1
            if round_improved:
                non_improving_rounds = 0
            else:
                non_improving_rounds += 1
            if non_improving_rounds >= 2:
                stop_code = "CONVERGED_PLATEAU"
                break
        else:
            stop_code = "BUDGET_EXHAUSTED" if rounds_completed >= max_rounds else stop_code

        is_recommended = not best_eval.is_baseline and strictly_better_than_baseline(best_eval, p0_eval)
        if is_recommended:
            status = "recommended"
            reason_code = "STRICTER_RESILIENCE_FOUND"
        elif p0_eval.is_eligible:
            status = "unchanged"
            reason_code = "BASELINE_ALREADY_OPTIMAL"
        else:
            status = "review_required"
            reason_code = (
                p0_eval.adverse_evaluations[0].gate_violations[0].gate_code
                if p0_eval.adverse_evaluations and p0_eval.adverse_evaluations[0].gate_violations
                else "BASELINE_GATE_FAILED_NO_RESCUE"
            )

        rec_schedule = best_schedule if is_recommended else None
        rec_eval = best_eval if is_recommended else None
        target_schedule = rec_schedule or p0_schedule
        opp_results: list[OpportunityResult] = [
            evaluate_opportunity(snapshot, target_schedule, opp, self.policy)
            for opp in opportunities
        ]

        deltas = build_comparison_deltas(
            p0_eval, rec_eval, p0_schedule, rec_schedule, snapshot.horizon_months
        )
        phased_summary = build_phased_summary(rec_schedule)
        summary_vi = self._summary_vi(status, p0_eval, rec_eval, phased_summary, deltas)

        return EvolutionResult(
            status=status,
            snapshot_version=snapshot.snapshot_version,
            config_version=snapshot.config_version,
            policy_version=snapshot.policy_version,
            horizon_months=snapshot.horizon_months,
            stop_code=stop_code,
            rounds_completed=rounds_completed,
            llm_calls_used=llm_calls_used,
            candidates_evaluated=candidates_evaluated,
            simulations_run=simulations_run,
            fallback_used=fallback_used,
            ai_enabled=self.settings.plan_evolution_ai_enabled,
            reason_code=reason_code,
            summary_vi=summary_vi,
            disclaimers_vi=self._disclaimers(snapshot.horizon_months),
            baseline_schedule=p0_schedule,
            recommended_schedule=rec_schedule,
            recommended_phased_summary=phased_summary,
            baseline_evaluation=p0_eval,
            recommended_evaluation=rec_eval,
            comparison_deltas=deltas,
            scenarios_locked=scenarios_locked,
            opportunities=opp_results,
            trace=PlannerTrace(
                tools_used=["evolution_snapshot", "evolution_evaluator", "evolution_engine"],
                policy_version=snapshot.policy_version,
            ),
        )

    @staticmethod
    def _summary_vi(
        status: str,
        p0_eval: PlanEvaluation,
        rec_eval: PlanEvaluation | None,
        phased_summary,
        deltas,
    ) -> str:
        if status == "recommended" and rec_eval is not None:
            parts = [
                f"Đề xuất điều chỉnh giúp giảm thiếu hụt dự phòng tệ nhất {deltas.worst_ef_shortfall_reduction_vnd:,} đ "
                f"(từ {p0_eval.worst_adverse_ef_shortfall_vnd:,} đ xuống {rec_eval.worst_adverse_ef_shortfall_vnd:,} đ) "
                "mà vẫn giữ nguyên tiến độ các mục tiêu ở kịch bản cơ sở."
            ]
            if phased_summary is not None:
                parts.append(phased_summary.description_vi)
            elif rec_eval.patch is not None:
                parts.append(rec_eval.patch.rationale_vi)
            return " ".join(parts).replace(",", ".")
        if status == "unchanged":
            return (
                f"Kế hoạch gốc P0 đã vượt qua tất cả gate an toàn trên ma trận kiểm thử "
                f"(thiếu hụt dự phòng tệ nhất {p0_eval.worst_adverse_ef_shortfall_vnd:,} đ); nên giữ nguyên kế hoạch hiện tại."
            ).replace(",", ".")
        first_fail = next(
            (v for e in p0_eval.adverse_evaluations for v in e.gate_violations),
            None,
        )
        detail = first_fail.message_vi if first_fail else "Kế hoạch vượt ngưỡng an toàn trong kịch bản stress."
        return f"Chưa tìm được phương án sửa đạt toàn bộ gate cứng. Cần rà soát lại dữ liệu hoặc mục tiêu: {detail}"

    @staticmethod
    def _disclaimers(horizon_months: int) -> list[str]:
        return [
            "Kết quả chỉ là bản xem trước (PREVIEW), chưa thay đổi kế hoạch đang lưu hay số dư sổ cái.",
            f"Mô phỏng dùng độ phân giải theo từng tháng (1–{horizon_months} tháng) theo quy ước của bộ giải Piggy.",
            "Tỷ lệ vượt kiểm thử chỉ phản ánh tập kịch bản bất lợi và giả định đã khóa cho phiên bản này, không đảm bảo mọi rủi ro ngoài thực tế.",
        ]
