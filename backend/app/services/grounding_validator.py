"""Conservative numeric grounding against typed Solver and policy facts."""

import re
from dataclasses import dataclass
from decimal import Decimal

from app.schemas.planner import (
    CashflowAnalyzeResponse,
    CashflowCategory,
    CutLeaksOption,
    InstallmentProposal,
    SimulationResult,
    SolverGoal,
    TradeoffExplanationItem,
    TradeoffOption,
)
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
    clauses.append("Các mức góp trên thuộc kế hoạch dài hạn, chưa phải mức góp riêng của tháng này.")
    return clauses


def solver_explanation(simulation: SimulationResult) -> str:
    return " ".join(_solver_explanation_clauses(simulation))


def installment_budget_explanation(proposal: InstallmentProposal) -> str:
    """Separate persisted budget from an unpaid scenario, without inferring from chat."""
    from app.services.installment_impact import impact_explanation
    impact = impact_explanation(proposal)
    context = proposal.budget_context
    if context is None:
        return f"Số có thể góp theo đề xuất kỳ này là {format_vnd(proposal.available_now_vnd)}."
    parts = [
        f"Ngân sách góp tháng này theo giao dịch đã ghi nhận là {format_vnd(context.recorded_period_budget_vnd)}."
    ]
    if context.additional_planned_expense_vnd:
        parts.extend([
            f"Khoản chi dự kiến thêm {format_vnd(context.additional_planned_expense_vnd)} chưa được ghi nhận hoặc trừ khỏi ví.",
            f"Ngân sách còn lại sau chi dự kiến là {format_vnd(context.scenario_period_budget_vnd)}.",
        ])
    parts.append(
        f"Sau khi xét số đã góp, số dư ví và lịch thu chi, có thể góp kỳ này {format_vnd(proposal.available_now_vnd)}."
    )
    return " ".join(parts) + ("\n\n" + impact if impact else "")


def explain_plan_basis(
    simulation: SimulationResult, cashflow: CashflowAnalyzeResponse, *, cashflow_only: bool = False,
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
        recorded_one_off = max(0, basis.additional_expenses_vnd - basis.hypothetical_expenses_vnd)
        if recorded_one_off:
            section += (
                f" Chi một lần đã ghi nhận trong tháng là {format_vnd(recorded_one_off)}."
            )
        if basis.hypothetical_expenses_vnd:
            section += f" Chi dự kiến thêm, chưa ghi nhận, là {format_vnd(basis.hypothetical_expenses_vnd)}."
        if cashflow.manual_period_spending_vnd and cashflow.period_budget_vnd is not None:
            section += (
                f" Chi khác đã ghi trên ví mô phỏng trong kỳ là {format_vnd(cashflow.manual_period_spending_vnd)}. "
            )
        if cashflow.period_budget_vnd is not None:
            label = "Ngân sách còn lại sau chi dự kiến" if basis.hypothetical_expenses_vnd else "Ngân sách góp tháng này theo giao dịch đã ghi nhận"
            section += f" {label} là {format_vnd(cashflow.period_budget_vnd)}, trước khi trừ số đã góp."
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
    if cashflow_only:
        return "\n\n".join(sections)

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
            "Để tính mức góp, Piggy tính số tiền cần nộp cuối mỗi tháng sao cho vốn đã dành "
            "và các kỳ góp sau khi tính tăng trưởng đủ đạt mục tiêu đúng hạn. "
            f"Mức cần góp được làm tròn lên theo bước {format_vnd(basis.rounding_unit_vnd)}.",
        ]
        for item in basis.goals:
            title = " ".join(item.goal.title.split())
            detail = (
                f"• «{title}» cần đạt {format_vnd(item.goal.target_amount_vnd)} trong "
                f"{item.goal.horizon_months} tháng, đã dành {format_vnd(item.goal.existing_savings_vnd)}. "
                f"Cần góp {format_vnd(item.required_vnd)}/tháng. "
                f"Trong kế hoạch dài hạn, Piggy phân bổ {format_vnd(item.planned_vnd)}/tháng."
            )
            if item.planned_annual_rate is not None:
                rate = format(item.planned_annual_rate * 100, ".2f").rstrip("0").rstrip(".").replace(".", ",")
                detail += f" Lợi suất giả định theo phân bổ này khoảng {rate}%/năm."
            section.append(detail)
        if any(
            item.goal.horizon_months < 12 and item.goal.goal_type != "EMERGENCY"
            for item in basis.goals
        ):
            section.append(
                "Với mục tiêu dưới 12 tháng, hệ thống ưu tiên kênh tiết kiệm an toàn thay vì quỹ đầu tư "
                "nhằm giảm biến động ngắn hạn và lưu ý điều kiện rút. Đây là lựa chọn trong mô phỏng, "
                "không bảo đảm bảo toàn vốn hoặc đạt mục tiêu đúng hạn trong thực tế."
            )
        section.append(
            "Các mức lợi suất trên là giả định tham khảo trong kịch bản mô phỏng của Piggy, "
            "có thể khác kết quả thực tế và không được bảo đảm."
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


def _select_diverse_tradeoffs(
    options: list[TradeoffOption], goals: list[SolverGoal], limit: int = 3,
) -> list[tuple[int, TradeoffOption]]:
    horizons = {g.goal_id: g.horizon_months for g in goals}
    targets = {g.goal_id: g.target_amount_vnd for g in goals}
    indexed = list(enumerate(options))
    picked: list[tuple[int, TradeoffOption]] = []
    used_indices: set[int] = set()

    def pick(match_type: str, key_fn=None) -> None:
        if len(picked) >= limit:
            return
        candidates = [(i, o) for i, o in indexed if i not in used_indices and o.type == match_type]
        if not candidates:
            return
        if key_fn is not None:
            candidates.sort(key=key_fn)
        idx, opt = candidates[0]
        picked.append((idx, opt))
        used_indices.add(idx)

    pick("CUT_LEAKS")
    pick("EXTEND_HORIZON", key_fn=lambda item: (-horizons.get(item[1].goal_id, 0), item[0]))
    pick("ADJUST_GOALS")
    pick("PRIORITIZE_GOAL", key_fn=lambda item: (horizons.get(item[1].goal_id, 9999), item[0]))
    pick("REDUCE_TARGET", key_fn=lambda item: (-targets.get(item[1].goal_id, 0), item[0]))

    for idx, opt in indexed:
        if len(picked) >= limit:
            break
        if idx not in used_indices:
            picked.append((idx, opt))
            used_indices.add(idx)
    return picked


def deterministic_tradeoff_explanations(
    simulation: SimulationResult, goals: list[SolverGoal],
) -> list[TradeoffExplanationItem]:
    """Build deterministic 3-option pros/cons explanations strictly from Solver outputs."""
    options = simulation.feasibility.options
    if simulation.feasibility.status != "OVER_BUDGET" or not options:
        return []
    titles = {g.goal_id: g.title for g in goals}
    horizons = {g.goal_id: g.horizon_months for g in goals}
    selected = _select_diverse_tradeoffs(options, goals, limit=3)
    items: list[TradeoffExplanationItem] = []

    for opt_idx, opt in selected:
        if opt.type == "CUT_LEAKS":
            items.append(TradeoffExplanationItem(
                option_index=opt_idx,
                option_type=opt.type,
                title="Tối ưu chi tiêu linh hoạt",
                summary=(
                    f"Giảm chi {format_vnd(opt.cut_vnd)}/tháng từ các khoản rò rỉ để nâng "
                    f"ngân sách góp lên {format_vnd(opt.monthly_vnd)}/tháng."
                ),
                pros=[
                    "Giữ nguyên 100% số tiền đích và thời hạn của các mục tiêu.",
                    f"Bù đủ phần thiếu {format_vnd(simulation.feasibility.gap_vnd)}/tháng mà không giảm quy mô kế hoạch.",
                ],
                cons=[
                    "Cần kỷ luật cắt giảm chi tiêu biến đổi đều đặn mỗi tháng.",
                    "Khoản chi sinh hoạt thoải mái sẽ thu hẹp hơn trước.",
                ],
            ))
        elif opt.type == "EXTEND_HORIZON":
            g_title = titles.get(opt.goal_id, "mục tiêu")
            old_m = horizons.get(opt.goal_id)
            old_part = f" từ {old_m} tháng" if old_m else ""
            items.append(TradeoffExplanationItem(
                option_index=opt_idx,
                option_type=opt.type,
                title=f"Giãn kỳ hạn {g_title}",
                summary=(
                    f"Kéo dài mục tiêu {g_title}{old_part} lên {opt.new_horizon_months} tháng "
                    f"(góp {format_vnd(opt.monthly_vnd)}/tháng)."
                ),
                pros=[
                    "Giữ nguyên số tiền mục tiêu và không tạo áp lực cắt chi mạnh.",
                    "Các mục tiêu còn lại vẫn giữ đúng thời hạn dự kiến.",
                ],
                cons=[
                    f"Thời điểm hoàn thành mục tiêu {g_title} lùi muộn hơn ban đầu.",
                    "Tổng thời gian đóng góp kéo dài hơn.",
                ],
            ))
        elif opt.type == "PRIORITIZE_GOAL":
            g_title = titles.get(opt.goal_id, "mục tiêu")
            items.append(TradeoffExplanationItem(
                option_index=opt_idx,
                option_type=opt.type,
                title=f"Ưu tiên mục tiêu {g_title}",
                summary=(
                    f"Dồn mức góp {format_vnd(opt.monthly_vnd)}/tháng cho {g_title}; "
                    "mục tiêu còn lại nhận phần ngân sách dư còn lại."
                ),
                pros=[
                    f"Tăng phần ngân sách dành cho mục tiêu ưu tiên {g_title}; chưa phải bảo đảm mục tiêu đúng hạn.",
                    "Không cần điều chỉnh giảm số tiền đích hay ép cắt chi ngay.",
                ],
                cons=[
                    "Mục tiêu xếp sau sẽ góp ít hơn và về đích chậm hơn dự kiến.",
                    "Tổng ngân sách hiện tại vẫn chưa đủ hoàn thành song song cả hai đúng hạn.",
                ],
            ))
        elif opt.type == "ADJUST_GOALS":
            parts = []
            for change in opt.adjustments:
                c_title = titles.get(change.goal_id, "mục tiêu")
                if change.type == "EXTEND_HORIZON":
                    parts.append(f"giãn {c_title} lên {change.new_horizon_months} tháng")
                else:
                    parts.append(f"điều chỉnh {c_title} còn {format_vnd(change.new_target_vnd)}")
            items.append(TradeoffExplanationItem(
                option_index=opt_idx,
                option_type=opt.type,
                title="Cân bằng lại các mục tiêu",
                summary=(
                    f"Điều chỉnh đồng thời ({', '.join(parts)}) để tổng góp "
                    f"{format_vnd(opt.monthly_vnd)}/tháng vừa khít ngân sách."
                ),
                pros=[
                    "Giữ được tất cả mục tiêu cùng chạy song song trong khả năng tài chính.",
                    "Kế hoạch khả thi ngay với khoản dư hiện có.",
                ],
                cons=[
                    "Thời hạn hoặc quy mô của các mục tiêu phải nới nhẹ so với dự kiến đầu.",
                    "Cần cập nhật lại nếu thu nhập hoặc tiền nhàn rỗi thay đổi.",
                ],
            ))
        elif opt.type == "REDUCE_TARGET":
            g_title = titles.get(opt.goal_id, "mục tiêu")
            items.append(TradeoffExplanationItem(
                option_index=opt_idx,
                option_type=opt.type,
                title=f"Giảm ngân sách {g_title}",
                summary=(
                    f"Điều chỉnh ngân sách mục tiêu {g_title} còn {format_vnd(opt.new_target_vnd)} "
                    f"(góp {format_vnd(opt.monthly_vnd)}/tháng) để giữ đúng thời hạn."
                ),
                pros=[
                    "Giữ đúng mốc thời gian hoàn thành như kế hoạch ban đầu.",
                    "Cân đối được ngay trong ngân sách tháng hiện tại.",
                ],
                cons=[
                    f"Quy mô mục tiêu {g_title} thấp hơn con số kỳ vọng ban đầu.",
                    "Cần bổ sung vốn ngoài kế hoạch nếu muốn giữ mức cũ.",
                ],
            ))
    return items


def format_tradeoff_summary(items: list[TradeoffExplanationItem]) -> str:
    if not items:
        return ""
    lines = ["Các phương án để bạn cân nhắc:"]
    for idx, item in enumerate(items, start=1):
        lines.append(
            f"{idx}. {item.title}: {item.summary} "
            f"Ưu điểm: {' '.join(item.pros)} Nhược điểm: {' '.join(item.cons)}"
        )
    return "\n".join(lines)


def allowed_simulation_numbers(
    simulation: SimulationResult, goals: list[SolverGoal],
) -> set[int]:
    allowed = {
        0, 1, 2, 3, 5, 100,
        simulation.effective_risk_level,
        simulation.total_monthly_required_vnd,
        simulation.safe_surplus_vnd,
        simulation.budget_vnd,
        simulation.planned_monthly_vnd,
        simulation.feasibility.gap_vnd,
    }
    if simulation.monthly_budget_override_vnd is not None:
        allowed.add(simulation.monthly_budget_override_vnd)
    for goal in goals:
        allowed.update((goal.target_amount_vnd, goal.horizon_months, goal.existing_savings_vnd))
    for item in simulation.allocations_by_product:
        allowed.add(item.monthly_vnd)
    for item in simulation.goal_allocations:
        allowed.update((item.required_monthly_vnd, item.planned_monthly_vnd))
        if item.expected_completion_month is not None:
            allowed.add(item.expected_completion_month)
        for bucket in item.buckets:
            allowed.add(bucket.monthly_vnd)
    for item in simulation.goal_projections:
        allowed.update((item.target_amount_vnd, item.horizon_months))
        if item.expected_completion_month is not None:
            allowed.add(item.expected_completion_month)
    for opt in simulation.feasibility.options:
        allowed.add(opt.monthly_vnd)
        if opt.type == "CUT_LEAKS":
            allowed.add(opt.cut_vnd)
            for cut in opt.cuts:
                allowed.add(cut.amount_vnd)
        elif opt.type == "EXTEND_HORIZON":
            allowed.add(opt.new_horizon_months)
        elif opt.type == "REDUCE_TARGET":
            allowed.add(opt.new_target_vnd)
        elif opt.type == "ADJUST_GOALS":
            for change in opt.adjustments:
                allowed.add(change.monthly_vnd)
                if change.type == "EXTEND_HORIZON":
                    allowed.add(change.new_horizon_months)
                else:
                    allowed.add(change.new_target_vnd)
    if simulation.cashflow_inputs is not None:
        cf = simulation.cashflow_inputs
        allowed.update((
            cf.income_stable_vnd, cf.expense_fixed_vnd, cf.expense_var_avg_vnd,
            cf.safe_surplus_vnd, cf.emergency_fund.current_vnd, cf.emergency_fund.target_vnd,
        ))
        for leak in cf.leaks:
            allowed.update((leak.monthly_avg_vnd, leak.suggested_cut_vnd))
    return allowed


_NUMBER_TOKEN = re.compile(
    r"(?<!\w)(\d{1,3}(?:\.\d{3})+|\d+)(?:,(\d+))?\s*(%|triệu|tr|tỷ|nghìn|ngàn|k)?\b",
    re.IGNORECASE,
)


def verify_numeric_tokens(
    text: str, allowed_numbers: set[int], allowed_percents: set[str] | None = None,
) -> bool:
    """Reject natural-language narratives containing numbers absent from Solver outputs."""
    if not text or not text.strip():
        return False
    percents = allowed_percents or set()
    for match in _NUMBER_TOKEN.finditer(text):
        whole_raw, frac_raw, unit_raw = match.group(1), match.group(2), (match.group(3) or "").casefold()
        whole_clean = whole_raw.replace(".", "")
        if not whole_clean.isdigit():
            return False
        if unit_raw == "%":
            token = f"{whole_clean},{frac_raw}%" if frac_raw else f"{whole_clean}%"
            if token not in percents and int(whole_clean) not in allowed_numbers:
                return False
            continue
        if frac_raw is not None:
            val_dec = Decimal(f"{whole_clean}.{frac_raw}")
            multiplier = {"triệu": 1_000_000, "tr": 1_000_000, "tỷ": 1_000_000_000, "nghìn": 1_000, "ngàn": 1_000, "k": 1_000}.get(unit_raw)
            if multiplier is None:
                return False
            scaled = int(val_dec * multiplier)
            if scaled not in allowed_numbers:
                return False
            continue
        value = int(whole_clean)
        multiplier = {"triệu": 1_000_000, "tr": 1_000_000, "tỷ": 1_000_000_000, "nghìn": 1_000, "ngàn": 1_000, "k": 1_000}.get(unit_raw, 1)
        if value * multiplier not in allowed_numbers:
            return False
    return True
