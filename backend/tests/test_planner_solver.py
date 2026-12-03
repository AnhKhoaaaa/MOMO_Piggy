"""Core automated tests for Piggy FastAPI health and policy configuration."""

from decimal import Decimal
from fractions import Fraction
from math import ceil

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.main import app
from app.schemas.planner import CashflowAnalyzeResponse, ProductId, SolverGoal
from app.services.policy_loader import PlannerPolicy, load_policy
from app.services.portfolio_solver import PortfolioSolver, future_value, monthly_payment


def test_health_endpoint() -> None:
    """Verify FastAPI service starts and responds on /health."""
    client = TestClient(app)
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "service": "piggy-backend"}


def test_policy_config_integrity() -> None:
    """Verify policy_config.yaml contains required products, minimums, and matrix."""
    policy = load_policy()
    assert set(policy.products) == set(ProductId)
    assert all(product.min_order_vnd > 0 for product in policy.products.values())
    assert policy.allocation_matrix.lt_12m.default.get(ProductId.QUY_CO_PHIEU, 0) == 0
    for band in (
        policy.allocation_matrix.m12_to_35m.risk_1,
        policy.allocation_matrix.m12_to_35m.risk_2,
        policy.allocation_matrix.m12_to_35m.risk_3,
        policy.allocation_matrix.m12_to_35m.risk_4_5,
    ):
        assert band.get(ProductId.QUY_CO_PHIEU, 0) == 0


@pytest.mark.parametrize(
    ("weights", "message"),
    [
        ({"TUI_THAN_TAI": 0.5}, "Allocation weights must sum to 1"),
        ({"QUY_CO_PHIEU": 1.0}, "Goals under 36 months"),
        ({"UNKNOWN_PRODUCT": 1.0}, "UNKNOWN_PRODUCT"),
    ],
)
def test_policy_rejects_invalid_allocation(weights: dict, message: str) -> None:
    config = load_policy().model_dump()
    config["allocation_matrix"]["lt_12m"]["default"] = weights
    with pytest.raises(ValidationError, match=message):
        PlannerPolicy.model_validate(config)


def cashflow(budget=10_000_000, fixed=1_000_000, emergency=3_000_000, leaks=None):
    return CashflowAnalyzeResponse(
        session_id="a",
        income_stable_vnd=20_000_000,
        expense_fixed_vnd=fixed,
        expense_var_avg_vnd=3_000_000,
        safe_surplus_vnd=budget,
        volatility_flag=False,
        emergency_fund={
            "target_vnd": fixed * 3,
            "current_vnd": emergency,
            "is_sufficient": emergency >= fixed * 3,
        },
        leaks=leaks or [],
    )


def goal(target=63_000_000, months=11, initial=0, goal_id="g", **kwargs):
    return SolverGoal(
        goal_id=goal_id,
        title="Test",
        target_amount_vnd=target,
        horizon_months=months,
        existing_savings_vnd=initial,
        **kwargs,
    )


@pytest.mark.parametrize("months", [1, 11, 12, 35, 36, 60, 61, 1200])
@pytest.mark.parametrize("risk", [1, 2, 3, 4, 5])
def test_horizon_and_risk_boundaries_conserve_cash_and_product_minimums(months, risk):
    solver = PortfolioSolver()
    result = solver.solve(cashflow(), [goal(months=months)], risk)
    assert (
        sum(a.monthly_vnd for a in result.allocations_by_product)
        == result.planned_monthly_vnd
        <= result.budget_vnd
    )
    assert sum(a.ratio for a in result.allocations_by_product) == pytest.approx(1)
    assert all(
        a.monthly_vnd >= solver.policy.products[a.product_id].min_order_vnd
        for a in result.allocations_by_product
    )
    if months < 36:
        assert all(
            a.product_id != ProductId.QUY_CO_PHIEU
            for a in result.allocations_by_product
        )
    assert len(result.projection_series) == months + 1
    assert result.projection_series[0].principal_vnd == 0
    assert all(p.pessimistic_vnd <= p.expected_vnd for p in result.projection_series)
    if result.feasibility.status == "FEASIBLE":
        assert result.projection_series[-1].expected_vnd >= 63_000_000


@pytest.mark.parametrize("skip", [True, False])
def test_emergency_fund_risk_lock_cannot_be_skipped(skip):
    solver = PortfolioSolver()
    result = solver.solve(
        cashflow(emergency=2_999_999), [goal(months=120)], 5, skip_ef=skip
    )
    assert result.effective_risk_level == 2
    assert result.risk_cap_reason == "EMERGENCY_FUND_INSUFFICIENT"
    assert all(
        solver.policy.products[a.product_id].group
        in ("LIQUIDITY", "SAVINGS_SHORT", "SAVINGS_MED")
        for a in result.allocations_by_product
    )
    unlocked = solver.solve(cashflow(emergency=3_000_000), [goal(months=120)], 5)
    assert unlocked.effective_risk_level == 5 and unlocked.risk_cap_reason is None


@pytest.mark.parametrize("initial", [0, 20_000_000, 63_000_000, 80_000_000])
def test_zero_rate_payment_and_projection_match_fraction_oracle(initial):
    policy = load_policy().model_copy(deep=True)
    for p in policy.products.values():
        p.annual_return = 0.0
    result = PortfolioSolver(policy).solve(cashflow(), [goal(initial=initial)], 3)
    expected = ceil(Fraction(max(0, 63_000_000 - initial), 11 * 100_000)) * 100_000
    assert result.total_monthly_required_vnd == expected
    assert result.projection_series[0].expected_vnd == initial
    assert (
        result.projection_series[-1].principal_vnd
        == result.projection_series[-1].expected_vnd
        == initial + expected * 11
    )


@pytest.mark.parametrize(
    "annual", [Decimal(0), Decimal("0.04"), Decimal("0.14"), Decimal("-0.02")]
)
def test_pmt_fv_compounding_and_round_up(annual):
    amount = monthly_payment(63_123_457, 9_876_543, annual, 37)
    assert amount % 100_000 == 0
    assert future_value(9_876_543, amount, annual, 37) >= 63_123_457
    assert future_value(9_876_543, max(0, amount - 100_000), annual, 37) < 63_123_457
    assert future_value(123, 456, annual, 0) == 123


@pytest.mark.parametrize("target", [100_000, 500_000, 900_000, 21_000_000])
def test_first_end_of_month_payment_matches_projection_and_completion(target):
    result = PortfolioSolver().solve(
        cashflow(budget=22_000_000), [goal(target=target, months=1)], 1, skip_ef=True,
    )
    first = result.projection_series[1]
    assert result.planned_monthly_vnd == target
    assert first.expected_vnd == first.goal_values[0].accumulated_vnd == target
    assert result.goal_projections[0].expected_completion_month == 1


def test_recurring_decimal_rate_keeps_exact_dong_without_rounding_up_a_real_fraction():
    assert future_value(300_000, 0, Decimal("0.04"), 1) == 301_000
    assert future_value(0, 300_000, Decimal("0.04"), 2) == 601_000
    just_under = Decimal("0.03999999999999999999999999999999999999999999999999999999999999")
    assert int(future_value(300_000, 0, just_under, 1)) == 300_999
    assert monthly_payment(301_000, 300_000, Decimal("0.04"), 1, 1) == 0
    assert monthly_payment(301_000, 300_000, just_under, 1, 1) == 1


def test_projection_total_matches_visible_goal_amounts_after_rounding():
    goals = [goal(target=400_000, months=2),
             goal(target=400_000, months=2).model_copy(update={"goal_id": "second"})]
    result = PortfolioSolver().solve(cashflow(budget=3_000_000), goals, 1, skip_ef=True)
    point = result.projection_series[2]
    assert [item.accumulated_vnd for item in point.goal_values] == [400_666, 400_666]
    assert point.expected_vnd == point.pessimistic_vnd == 801_332


def test_minimum_order_merge_recalculates_actual_return_and_subminimum_budget():
    solver = PortfolioSolver()
    result = solver.solve(cashflow(), [goal(target=200_001, months=11)], 5)
    assert [a.product_id for a in result.allocations_by_product] == [
        ProductId.TUI_THAN_TAI
    ]
    assert result.projection_series[-1].expected_vnd >= 200_001
    tiny = solver.solve(cashflow(budget=19_999), [goal()], 5)
    assert tiny.planned_monthly_vnd == 0 and tiny.allocations_by_product == []
    assert tiny.feasibility.status == "OVER_BUDGET"
    exact = solver.solve(cashflow(budget=20_000), [goal()], 5)
    assert exact.planned_monthly_vnd == 20_000


@pytest.mark.parametrize("override", [None, 0, 1_000_000, 100_000_000])
def test_effective_budget_zero_surplus_and_override_clamp(override):
    result = PortfolioSolver().solve(
        cashflow(budget=2_000_000), [goal()], 3, budget_override_vnd=override
    )
    assert result.budget_vnd == (
        2_000_000 if override is None else min(override, 2_000_000)
    )
    assert result.feasibility.gap_vnd == max(
        0, result.total_monthly_required_vnd - result.budget_vnd
    )
    if override == 0:
        assert (
            result.feasibility.status == "NO_SURPLUS"
            and result.allocations_by_product == []
        )
    zero = PortfolioSolver().solve(cashflow(budget=0), [goal(initial=100_000_000)], 5)
    assert zero.feasibility.status == "FEASIBLE"
    assert zero.planned_monthly_vnd == 0


def test_tradeoff_numbers_are_achievable_and_cut_option_requires_enough_real_leaks():
    solver = PortfolioSolver()
    leak = {
        "category": "EXPENSE_SHOPPING",
        "monthly_avg_vnd": 10_000_000,
        "ratio": 0.5,
        "suggested_cut_vnd": 5_000_000,
    }
    result = solver.solve(cashflow(budget=2_000_000, leaks=[leak]), [goal()], 3)
    options = {o.type: o for o in result.feasibility.options}
    assert set(options) == {"EXTEND_HORIZON", "REDUCE_TARGET", "CUT_LEAKS"}
    extended = options["EXTEND_HORIZON"]
    at_limit = solver.solve(
        cashflow(budget=2_000_000), [goal(months=extended.new_horizon_months)], 3
    )
    assert at_limit.feasibility.status == "FEASIBLE"
    assert at_limit.projection_series[-1].expected_vnd >= 63_000_000
    before_limit = solver.solve(
        cashflow(budget=2_000_000), [goal(months=extended.new_horizon_months - 1)], 3
    )
    assert before_limit.feasibility.status == "OVER_BUDGET"
    assert_options_resolve(
        solver, cashflow(budget=2_000_000, leaks=[leak]), [goal()], 3
    )
    cut = options["CUT_LEAKS"]
    assert (
        sum(c.amount_vnd for c in cut.cuts) == cut.cut_vnd == result.feasibility.gap_vnd
    )
    assert cut.monthly_vnd == result.total_monthly_required_vnd
    insufficient = solver.solve(
        cashflow(budget=2_000_000, leaks=[{**leak, "suggested_cut_vnd": 1}]),
        [goal()],
        3,
    )
    assert all(o.type != "CUT_LEAKS" for o in insufficient.feasibility.options)
    duplicated = solver.solve(
        cashflow(
            budget=2_000_000, leaks=[{**leak, "suggested_cut_vnd": 2_000_000}] * 3
        ),
        [goal()],
        3,
    )
    assert all(o.type != "CUT_LEAKS" for o in duplicated.feasibility.options)


def assert_options_resolve(
    solver, profile, goals, risk, *, skip_ef=False, override=None
):
    result = solver.solve(profile, goals, risk, skip_ef, override)
    for option in result.feasibility.options:
        adjusted, adjusted_profile, adjusted_override = goals, profile, override
        if option.type == "CUT_LEAKS":
            adjusted_profile = profile.model_copy(
                update={"safe_surplus_vnd": profile.safe_surplus_vnd + option.cut_vnd}
            )
            if override is not None:
                adjusted_override = option.monthly_vnd
        elif option.type == "PRIORITIZE_GOAL":
            adjusted = [
                item.model_copy(update={"priority": "HIGH" if item.goal_id == option.goal_id else "LOW"})
                if item.goal_type != "EMERGENCY" else item for item in goals
            ]
        else:
            changes = option.adjustments if option.type == "ADJUST_GOALS" else [option]
            by_id = {change.goal_id: change for change in changes}
            adjusted = []
            for item in goals:
                if (change := by_id.get(item.goal_id)) is not None:
                    if change.type == "EXTEND_HORIZON":
                        assert change.new_horizon_months > item.horizon_months
                        item = item.model_copy(
                            update={"horizon_months": change.new_horizon_months}
                        )
                    else:
                        assert 0 < change.new_target_vnd < item.target_amount_vnd
                        item = item.model_copy(
                            update={"target_amount_vnd": change.new_target_vnd}
                        )
                adjusted.append(item)
            assert adjusted != goals
        solved, details = solver.solve_with_details(
            adjusted_profile, adjusted, risk, skip_ef, adjusted_override
        )
        if option.type == "PRIORITIZE_GOAL":
            assert solved.feasibility.status == "OVER_BUDGET"
            assert details[option.goal_id] == option.monthly_vnd
            assert solved.planned_monthly_vnd <= solved.budget_vnd
            continue
        assert solved.feasibility.status == "FEASIBLE", option
        if option.type == "CUT_LEAKS":
            assert solved.budget_vnd == option.monthly_vnd
        elif option.type == "ADJUST_GOALS":
            assert solved.planned_monthly_vnd == option.monthly_vnd
            assert all(item.expected_completion_month <= item.horizon_months for item in solved.goal_projections)
        else:
            assert details[option.goal_id] == option.monthly_vnd
    return result.feasibility.options


def test_cut_leaks_accounts_for_increased_emergency_reserve_and_override():
    leak = {
        "category": "EXPENSE_OTHER",
        "monthly_avg_vnd": 3_000_000,
        "ratio": 0.2,
        "suggested_cut_vnd": 1_000_000,
    }
    solver, goals = PortfolioSolver(), [goal(target=3_000_000, months=1)]
    profile = cashflow(budget=2_000_000, emergency=0, leaks=[leak])
    for override in (None, 2_000_000):
        options = assert_options_resolve(solver, profile, goals, 5, override=override)
        cut = next(o for o in options if o.type == "CUT_LEAKS")
        assert cut.cut_vnd == 1_000_000
        assert sum(c.amount_vnd for c in cut.cuts) == cut.cut_vnd
    too_small = cashflow(
        budget=2_000_000, emergency=0, leaks=[{**leak, "suggested_cut_vnd": 999_999}]
    )
    assert all(
        o.type != "CUT_LEAKS"
        for o in assert_options_resolve(solver, too_small, goals, 5)
    )


def test_extend_crossing_month_60_uses_new_safety_weights():
    solver = PortfolioSolver()
    target = int(future_value(0, 1_000_000, Decimal("0.066"), 60)) + 1
    profile = cashflow(budget=1_000_000, emergency=0)
    options = assert_options_resolve(
        solver, profile, [goal(target=target, months=60)], 5, skip_ef=True
    )
    extended = next(o for o in options if o.type == "EXTEND_HORIZON")
    assert extended.new_horizon_months == 61
    assert (
        future_value(0, 1_000_000, Decimal("0.066"), extended.new_horizon_months)
        >= target
    )


def test_flexible_emergency_reserve_does_not_block_affordable_goal():
    solver = PortfolioSolver()
    profile = cashflow(budget=2_000_000, fixed=5_500_000, emergency=0)
    sim, details = solver.solve_with_details(
        profile, [goal(target=18_000_000, months=12)], 2
    )
    assert sim.feasibility.status == "FEASIBLE"
    assert sim.planned_monthly_vnd == 2_000_000
    assert details["g"] == 1_500_000
    assert details["__emergency_fund__"] == 500_000


@pytest.mark.parametrize("budget", [100_000, 100_001, 199_999, 200_000])
def test_tight_budget_keeps_user_installment_and_no_internal_emergency_options(budget):
    solver, goals = PortfolioSolver(), [goal(months=5)]
    profile = cashflow(budget=budget, emergency=0)
    _, details = solver.solve_with_details(profile, goals, 5)
    assert details["g"] >= 100_000
    options = assert_options_resolve(solver, profile, goals, 5)
    assert {o.type for o in options} == {"EXTEND_HORIZON", "REDUCE_TARGET"}
    assert {o.goal_id for o in options} == {"g"}


def test_tradeoff_changes_one_goal_without_breaking_other_goals_and_rounding():
    solver = PortfolioSolver()
    goals = [
        goal(target=1_800_001, months=1, goal_id="a"),
        goal(target=1_500_001, months=1, goal_id="b"),
    ]
    options = assert_options_resolve(solver, cashflow(budget=2_500_001), goals, 3)
    assert {o.goal_id for o in options if o.type == "REDUCE_TARGET"} == {"a", "b"}
    assert all(o.monthly_vnd % 50_000 == 0 for o in options)
    impossible = assert_options_resolve(solver, cashflow(budget=100_000), goals, 3)
    assert impossible
    assert {o.type for o in impossible} <= {"PRIORITIZE_GOAL", "ADJUST_GOALS"}


def test_multigoal_shortfall_offers_priority_and_verified_joint_adjustment():
    solver = PortfolioSolver()
    profile = cashflow(budget=1_000_000)
    goals = [
        goal(target=24_000_000, months=12, goal_id="laptop"),
        goal(target=24_000_000, months=12, goal_id="tuition"),
    ]
    options = assert_options_resolve(solver, profile, goals, 2, skip_ef=True)
    assert {o.goal_id for o in options if o.type == "PRIORITIZE_GOAL"} == {"laptop", "tuition"}
    joint = next(o for o in options if o.type == "ADJUST_GOALS")
    assert {change.goal_id for change in joint.adjustments} == {"laptop", "tuition"}
    assert all(change.type == "EXTEND_HORIZON" for change in joint.adjustments)


def test_no_out_of_range_extension_or_unfundable_subunit_target():
    solver = PortfolioSolver()
    assert (
        assert_options_resolve(
            solver, cashflow(budget=99_999), [goal(target=1, months=1200)], 5
        )
        == []
    )


def test_pessimistic_projection_uses_initial_portfolio_with_zero_contributions():
    solver = PortfolioSolver()
    result = solver.solve(cashflow(budget=0), [goal(months=61, initial=80_000_000)], 5)
    assert result.feasibility.status == "FEASIBLE"
    assert result.planned_monthly_vnd == 0
    assert (
        result.projection_series[0].expected_vnd
        == result.projection_series[0].pessimistic_vnd
    )
    drawdown = (
        Decimal("0.15") * Decimal("-0.02")
        + Decimal("0.35") * Decimal("-0.12")
        + Decimal("0.50") * Decimal("-0.28")
    )
    expected = future_value(80_000_000, 0, Decimal("0.10625"), 12)
    assert result.projection_series[12].expected_vnd == int(expected)
    assert result.projection_series[12].pessimistic_vnd == int(
        expected * (1 + drawdown)
    )


def test_multiple_goals_stop_contributions_at_each_horizon_and_keep_savings_once():
    solver = PortfolioSolver()
    goals = [
        goal(target=20_000_000, months=12, initial=5_000_000, goal_id="trip"),
        goal(target=100_000_000, months=60, initial=9_000_000, goal_id="house"),
    ]
    result = solver.solve(cashflow(), goals, 5)
    assert result.projection_series[0].principal_vnd == 14_000_000
    increments = [
        b.principal_vnd - a.principal_vnd
        for a, b in zip(result.projection_series, result.projection_series[1:])
    ]
    assert increments[0] == result.planned_monthly_vnd
    assert increments[12] < increments[11]
    assert result.projection_series[-1].expected_vnd >= 120_000_000
    tight = solver.solve(cashflow(budget=123_457), goals, 5)
    assert tight.planned_monthly_vnd <= 123_457
    assert all(
        o.goal_id in {"trip", "house"}
        for o in tight.feasibility.options
        if hasattr(o, "goal_id")
    )


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("risk_level", 0),
        ("risk_level", 6),
        ("risk_level", True),
        ("budget_override_vnd", -1),
        ("budget_override_vnd", 1.0),
        ("budget_override_vnd", True),
        ("skip_ef", 1),
    ],
)
def test_service_input_guards(field, value):
    values = {"risk_level": 3, field: value}
    with pytest.raises(ValueError):
        PortfolioSolver().solve(cashflow(), [goal()], **values)


def test_empty_duplicate_goals_and_bounded_horizon():
    for goals in [[], [goal(), goal()], [goal(months=1201)]]:
        with pytest.raises(ValueError):
            PortfolioSolver().solve(cashflow(), goals, 3)


def test_negative_returns_and_large_integer_values_are_finite_and_conservative():
    policy = load_policy().model_copy(deep=True)
    for p in policy.products.values():
        p.annual_return = -0.02
    result = PortfolioSolver(policy).solve(
        cashflow(budget=10**16),
        [goal(target=10**17 + 1, months=37, initial=10**16 + 3)],
        5,
    )
    assert result.projection_series[-1].expected_vnd >= 10**17 + 1
    assert all(type(p.expected_vnd) is int for p in result.projection_series)
    assert (
        result.projection_series[-1].expected_vnd
        < result.projection_series[-1].principal_vnd
    )


def test_explicit_emergency_goal_is_always_liquid_and_not_duplicated():
    solver = PortfolioSolver()
    result = solver.solve(
        cashflow(emergency=0),
        [goal(target=3_000_000, months=60, goal_type="EMERGENCY")],
        5,
    )
    assert len(result.allocations_by_product) == 1
    assert result.allocations_by_product[0].product_id == ProductId.TUI_THAN_TAI
    assert result.projection_series[0].principal_vnd == 0


def test_goal_budget_distribution_respects_priority_caps_and_integer_remainders():
    solver = PortfolioSolver()
    from app.services.portfolio_solver import GoalSchedule

    states = [
        GoalSchedule(goal(goal_id="high", priority="HIGH"), {}, 100_000, 0),
        GoalSchedule(goal(goal_id="low", priority="LOW"), {}, 100_000, 0),
    ]
    assert solver._budgets(states, 100_001) == [100_000, 1]
    assert solver._budgets(states, 199_999) == [100_000, 99_999]
    assert solver._budgets(states, 300_000) == [100_000, 100_000]


def test_tiny_rounding_and_random_new_goal_values_are_not_fixture_outputs():
    solver = PortfolioSolver()
    for amount in [1, 99_999, 500_003, 7_654_321, 63_123_457]:
        for months in [1, 11, 37]:
            result = solver.solve(
                cashflow(budget=100_000_000), [goal(target=amount, months=months)], 3
            )
            assert result.feasibility.status == "FEASIBLE"
            assert result.projection_series[-1].expected_vnd >= amount
            step = 50_000 if 0 < result.total_monthly_required_vnd < 3_000_000 else 100_000
            assert result.total_monthly_required_vnd % step == 0
