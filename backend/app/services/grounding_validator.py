"""Conservative numeric grounding against typed Solver and policy facts."""

import re
from dataclasses import dataclass
from decimal import Decimal

from app.schemas.planner import CashflowAnalyzeResponse, CashflowCategory, CutLeaksOption, SimulationResult
from app.services.policy_loader import PlannerPolicy, load_policy


def format_vnd(value: int) -> str:
    return f"{value:,}".replace(",", ".") + " VND"


def _solver_explanation_clauses(simulation: SimulationResult) -> list[str]:
    safe_surplus = format_vnd(simulation.safe_surplus_vnd)
    clauses = [f"Theo dữ liệu thu chi đang dùng, khoản dư an toàn là {safe_surplus}/tháng."]
    if simulation.budget_vnd != simulation.safe_surplus_vnd:
        clauses.append(f"Ngân sách dùng để tính là {format_vnd(simulation.budget_vnd)}/tháng.")
    if simulation.total_monthly_required_vnd == 0:
        clauses.append("Theo mô phỏng, bạn chưa cần góp thêm để đạt các mục tiêu.")
        return clauses

    scope = "tất cả mục tiêu" if simulation._basis and len(simulation._basis.goals) > 1 else "mục tiêu"
    clauses.append(
        f"Theo mô phỏng, mức cần góp để đạt {scope} là "
        f"{format_vnd(simulation.total_monthly_required_vnd)}/tháng."
    )
    if simulation.planned_monthly_vnd:
        total = " tổng cộng" if scope == "tất cả mục tiêu" else ""
        clauses.append(f"Piggy đề xuất góp{total} {format_vnd(simulation.planned_monthly_vnd)}/tháng.")
    else:
        clauses.append("Theo ngân sách khả dụng, Piggy chưa phân bổ được khoản góp.")
    if simulation.feasibility.gap_vnd:
        clauses.append(
            f"Ngân sách khả dụng còn thiếu {format_vnd(simulation.feasibility.gap_vnd)}/tháng "
            "so với mức cần góp."
        )
    return clauses


def solver_explanation(simulation: SimulationResult) -> str:
    return " ".join(_solver_explanation_clauses(simulation))


def explain_plan_basis(
    simulation: SimulationResult, cashflow: CashflowAnalyzeResponse,
) -> str:
    """Render provenance from the inputs and allocations used by the Core services."""
    sections = []
    if basis := cashflow._basis:
        source = basis.source
        if basis.history_months is not None:
            source += f" trong cửa sổ {basis.history_months} tháng"
        variable_label = "chi biến đổi trung bình tháng" if basis.history_months else "chi biến đổi bạn nhập"
        cashflow_parts = [
            f"thu nhập ổn định {format_vnd(cashflow.income_stable_vnd)}",
            f"chi cố định {format_vnd(cashflow.expense_fixed_vnd)}",
            f"{variable_label} {format_vnd(basis.variable_expenses_vnd)}",
        ]
        section = (
            f"Nguồn thu chi là {source}. Phép tính dùng " + ", ".join(cashflow_parts) + ". "
            f"Sau khi trừ các khoản chi và làm tròn xuống theo bước {format_vnd(basis.rounding_unit_vnd)}, "
            f"khoản dư an toàn là {format_vnd(cashflow.safe_surplus_vnd)}/tháng."
        )
        if basis.additional_expenses_vnd and cashflow.period_budget_vnd is not None:
            section += (
                f" Chi một lần trong kỳ là {format_vnd(basis.additional_expenses_vnd)}. "
                f"Ngân sách góp kỳ này trước khi trừ số đã góp là {format_vnd(cashflow.period_budget_vnd)}."
            )
        if cashflow.manual_period_spending_vnd and cashflow.period_budget_vnd is not None:
            section += (
                f" Chi khác đã ghi trên ví mô phỏng trong kỳ là {format_vnd(cashflow.manual_period_spending_vnd)}. "
                f"Ngân sách góp kỳ này trước khi trừ số đã góp là {format_vnd(cashflow.period_budget_vnd)}."
            )
        if basis.shock_note:
            section += f" {basis.shock_note}"
        if simulation.safe_surplus_vnd != cashflow.safe_surplus_vnd:
            section += (
                f" Trong bản xem thử, khoản dư an toàn được điều chỉnh thành "
                f"{format_vnd(simulation.safe_surplus_vnd)}/tháng."
            )
        if cashflow.volatility_flag and basis.history_months:
            section += (
                " Thu nhập chuẩn lấy trung vị khi có đủ 3 tháng dữ liệu thu nhập, "
                "hoặc lấy tháng thấp nhất khi có ít hơn 3 tháng."
            )
        sections.append(section)

    categories = {
        CashflowCategory.EXPENSE_DINING: "ăn uống ngoài",
        CashflowCategory.EXPENSE_SHOPPING: "mua sắm",
        CashflowCategory.EXPENSE_OTHER: "chi khác",
        CashflowCategory.UNCATEGORIZED: "chi chưa phân loại",
    }
    # Manual input provides only a combined variable expense, with no category history.
    leaks = {leak.category: leak for leak in cashflow.leaks} if cashflow._basis and cashflow._basis.history_months else {}
    cut = next((option for option in simulation.feasibility.options if isinstance(option, CutLeaksOption)), None)
    if simulation.feasibility.status == "NO_SURPLUS" and cashflow.safe_surplus_vnd == 0:
        suggestions = simulation.feasibility.suggested_spending_cuts
        if suggestions:
            amounts = [
                f"{format_vnd(item.amount_vnd)}/tháng ở "
                + (categories.get(item.category, "chi biến đổi") if leaks else "tổng chi biến đổi")
                for item in suggestions
            ]
            sections.append(
                "Hãy rà soát chi biến đổi trước khi lập mức góp. Có thể xem xét giảm "
                + ", ".join(amounts) + " và tính lại khoản dư."
            )
        else:
            sections.append("Hãy rà soát các khoản chi biến đổi có thể giảm rồi tính lại khoản dư.")
    elif cut and all(item.category in leaks and item.category in categories for item in cut.cuts):
        parts = [
            f"nhóm {categories[item.category]} trung bình {format_vnd(leaks[item.category].monthly_avg_vnd)}/tháng"
            for item in cut.cuts
        ]
        amounts = [
            f"{format_vnd(item.amount_vnd)}/tháng từ {categories[item.category]}" for item in cut.cuts
        ]
        sections.append(
            "Trong lịch sử đang xét, " + ", ".join(parts) + ". Nếu bạn có thể dành thêm "
            + " và ".join(amounts) + " cho kế hoạch, mức góp mô phỏng sẽ đạt "
            + format_vnd(cut.monthly_vnd) + "/tháng. Khoản giảm chi này cần bạn xác nhận là khả thi."
        )
    elif leaks and simulation.feasibility.gap_vnd:
        largest = max(leaks.values(), key=lambda leak: leak.suggested_cut_vnd)
        if largest.category in categories:
            sections.append(
                f"Lịch sử ghi nhận nhóm {categories[largest.category]} trung bình "
                f"{format_vnd(largest.monthly_avg_vnd)}/tháng. Bạn có thể rà soát nhóm này. "
                "Mô phỏng hiện chưa có phương án bù đủ phần thiếu chỉ bằng cắt chi."
            )
    if simulation.risk_cap_reason == "EMERGENCY_FUND_INSUFFICIENT":
        sections.append(
            f"Quỹ khẩn cấp đang có {format_vnd(cashflow.emergency_fund.current_vnd)} "
            f"trên mục tiêu {format_vnd(cashflow.emergency_fund.target_vnd)}. "
            f"Theo chính sách dự phòng, mức rủi ro áp dụng là {simulation.effective_risk_level}/5."
        )

    if basis := simulation._basis:
        section = [
            "Để tính mức góp, Core tìm số tiền cần nộp cuối mỗi tháng sao cho vốn đã dành "
            "và các kỳ góp sau khi tính tăng trưởng đủ đạt mục tiêu đúng hạn. "
            f"Mức cần góp được làm tròn lên theo bước {format_vnd(basis.rounding_unit_vnd)}.",
        ]
        for item in basis.goals:
            title = " ".join(item.goal.title.split())
            detail = (
                f"• «{title}» cần đạt {format_vnd(item.goal.target_amount_vnd)} trong "
                f"{item.goal.horizon_months} tháng, đã dành {format_vnd(item.goal.existing_savings_vnd)}. "
                f"Cần góp {format_vnd(item.required_vnd)}/tháng. "
                f"Piggy phân bổ {format_vnd(item.planned_vnd)}/tháng."
            )
            if item.planned_annual_rate is not None:
                rate = format(item.planned_annual_rate * 100, ".2f").rstrip("0").rstrip(".").replace(".", ",")
                detail += f" Lợi suất giả định theo phân bổ này khoảng {rate}%/năm."
            section.append(detail)
        section.append(
            f"Nguồn giả định là policy mô phỏng {basis.policy_version} (data/policy_config.yaml). "
            "Các suất sinh lời giả định có thể khác kết quả thực tế và không được bảo đảm."
        )
        sections.append("\n".join(section))
    return "\n\n".join(sections)


@dataclass(frozen=True)
class GroundingResult:
    text: str
    used_fallback: bool


def ground_explanation(
    candidate: str, simulation: SimulationResult, policy: PlannerPolicy | None = None,
) -> GroundingResult:
    """Accept plan explanations only when all clauses match approved typed facts.

    This deliberately falls back for valid but unsupported phrasing, spelled-out
    quantities, or additional claims. Matching a number elsewhere in the result
    is insufficient, since the same value can describe a different financial fact.
    """
    clauses = _solver_explanation_clauses(simulation)
    fallback = " ".join(clauses)
    if not candidate.strip():
        return GroundingResult(fallback, True)
    policy = policy if policy is not None else load_policy()
    facts = [
        *clauses,
        f"Ngân sách khả dụng {format_vnd(simulation.budget_vnd)}/tháng.",
        f"Thặng dư an toàn {format_vnd(simulation.safe_surplus_vnd)}/tháng.",
    ]
    for allocation in simulation.allocations_by_product:
        product = policy.products[allocation.product_id]
        facts.append(f"Phân bổ {product.name} là {format_vnd(allocation.monthly_vnd)}/tháng.")
        for label, value in [
            ("Lãi suất tham chiếu", product.annual_return),
            ("Mức giảm kịch bản xấu", product.max_drawdown_12m),
        ]:
            percent = format(Decimal(str(value)) * 100, "f")
            if "." in percent:
                percent = percent.rstrip("0").rstrip(".")
            percent = percent.replace(".", ",")
            facts.append(f"{label} {product.name} là {percent}%.")
    pattern = "|".join(re.escape(fact) for fact in sorted(facts, key=len, reverse=True))
    remainder = re.sub(pattern, "", candidate, flags=re.IGNORECASE)
    if remainder.strip():
        return GroundingResult(fallback, True)
    return GroundingResult(candidate, False)
