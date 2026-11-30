"""Deterministic benchmark runner proving Pareto efficiency and risk-adjusted yield uplift."""

from statistics import mean
from time import perf_counter

from app.schemas.planner import (
    CashflowAnalyzeResponse,
    EmergencyFundStatus,
    SolverGoal,
)
from app.services.yield_optimizer import OptimizePlanRequest, optimize_goal_plan


def _synthetic_cashflow(name: str, surplus: int, fixed: int, ef_current: int) -> CashflowAnalyzeResponse:
    return CashflowAnalyzeResponse(
        session_id=name,
        income_stable_vnd=max(surplus + fixed + 4_000_000, 10_000_000),
        expense_fixed_vnd=fixed,
        expense_var_avg_vnd=4_000_000,
        safe_surplus_vnd=surplus,
        volatility_flag=name == "thao_vy",
        emergency_fund=EmergencyFundStatus(
            target_vnd=fixed * 3,
            current_vnd=ef_current,
            is_sufficient=ef_current >= fixed * 3,
        ),
        leaks=[],
    )


def main() -> None:
    scenarios = [
        ("minh_anh", 2_000_000, 5_500_000, 0, 12_000_000, 6, 3),
        ("minh_anh", 2_000_000, 5_500_000, 0, 20_000_000, 11, 4),
        ("minh_anh", 2_000_000, 5_500_000, 16_500_000, 40_000_000, 24, 2),
        ("minh_anh", 2_000_000, 5_500_000, 16_500_000, 40_000_000, 24, 3),
        ("minh_anh", 2_000_000, 5_500_000, 16_500_000, 80_000_000, 36, 4),
        ("minh_anh", 2_000_000, 5_500_000, 16_500_000, 150_000_000, 60, 5),
        ("thao_vy", 6_000_000, 5_000_000, 0, 30_000_000, 6, 3),
        ("thao_vy", 6_000_000, 5_000_000, 15_000_000, 100_000_000, 18, 2),
        ("thao_vy", 6_000_000, 5_000_000, 15_000_000, 100_000_000, 18, 4),
        ("thao_vy", 6_000_000, 5_000_000, 15_000_000, 250_000_000, 48, 3),
        ("thao_vy", 6_000_000, 5_000_000, 15_000_000, 400_000_000, 60, 4),
        ("thao_vy", 6_000_000, 5_000_000, 15_000_000, 500_000_000, 72, 5),
        ("tuan_kiet", 10_000_000, 9_000_000, 45_000_000, 50_000_000, 6, 3),
        ("tuan_kiet", 10_000_000, 9_000_000, 45_000_000, 180_000_000, 24, 2),
        ("tuan_kiet", 10_000_000, 9_000_000, 45_000_000, 200_000_000, 24, 4),
        ("tuan_kiet", 10_000_000, 9_000_000, 45_000_000, 400_000_000, 36, 3),
        ("tuan_kiet", 10_000_000, 9_000_000, 45_000_000, 600_000_000, 60, 4),
        ("tuan_kiet", 10_000_000, 9_000_000, 45_000_000, 800_000_000, 72, 5),
    ]

    latencies_ms: list[float] = []
    gaps_bps: list[float] = []
    uplifts_static: list[int] = []
    uplifts_cash: list[int] = []
    utils: list[float] = []
    pareto_ok = 0
    constraints_ok = 0

    print("| Persona | Months | Risk | EF Locked | Opt Ret% | Static Ret% | LP Bound% | Gap(bps) | Uplift vs Static | Uplift vs Cash | Util% | Pareto | Time(ms) |")
    print("|---|---:|---:|---|---:|---:|---:|---:|---:|---:|---:|---|---:|")

    for persona, surplus, fixed, ef_cur, target, months, risk in scenarios:
        cf = _synthetic_cashflow(persona, surplus, fixed, ef_cur)
        req = OptimizePlanRequest(
            goal=SolverGoal(goal_id="g", title="Goal", target_amount_vnd=target, horizon_months=months),
            risk_level=risk,
            include_glide_path=(months > 12),
        )
        t0 = perf_counter()
        res = optimize_goal_plan(cf, req)
        dt = (perf_counter() - t0) * 1000
        latencies_ms.append(dt)
        static_s = next(s for s in res.strategies if s.strategy == "static_policy")
        opt_s = next(s for s in res.strategies if s.strategy == "optimized")
        cert = res.certificate
        if cert.is_pareto_efficient:
            pareto_ok += 1
        if cert.constraints_passed:
            constraints_ok += 1
        gaps_bps.append(cert.optimality_gap_bps)
        uplifts_static.append(res.metrics.wealth_uplift_vs_static_vnd)
        uplifts_cash.append(res.metrics.wealth_uplift_vs_cash_vnd)
        utils.append(res.metrics.capital_utilization_ratio * 100)
        locked = "YES" if res.risk_cap_reason else "NO"
        print(
            f"| {persona} | {months} | {risk} | {locked} | {opt_s.annual_return_pct:.2f}% | "
            f"{static_s.annual_return_pct:.2f}% | {cert.lp_max_annual_return_pct:.2f}% | "
            f"{cert.optimality_gap_bps:.2f} | +{res.metrics.wealth_uplift_vs_static_vnd:,} | "
            f"+{res.metrics.wealth_uplift_vs_cash_vnd:,} | {res.metrics.capital_utilization_ratio*100:.1f}% | "
            f"{'PASS' if cert.is_pareto_efficient else 'FAIL'} | {dt:.2f} |"
        )

    latencies_ms.sort()
    p95 = latencies_ms[int(0.95 * (len(latencies_ms) - 1))]
    print("\n=== BENCHMARK SUMMARY ===")
    print(f"Scenarios: {len(scenarios)}")
    print(f"Constraint compliance: {constraints_ok}/{len(scenarios)} ({100*constraints_ok/len(scenarios):.1f}%)")
    print(f"Pareto efficiency:     {pareto_ok}/{len(scenarios)} ({100*pareto_ok/len(scenarios):.1f}%)")
    print(f"LP optimality gap:     avg={mean(gaps_bps):.2f} bps, max={max(gaps_bps):.2f} bps")
    print(f"Capital utilization:   avg={mean(utils):.2f}%")
    print(f"Avg wealth uplift:     +{mean(uplifts_static):,.0f} VND vs static | +{mean(uplifts_cash):,.0f} VND vs cash")
    print(f"Latency:               avg={mean(latencies_ms):.2f} ms, p95={p95:.2f} ms")


if __name__ == "__main__":
    main()
