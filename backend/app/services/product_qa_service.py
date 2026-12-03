"""Extractive answers from checked product sources and typed policy scenarios."""

import json
import re
from datetime import date
from pathlib import Path

from app.schemas.planner import AnswerSource, ProductQAResponse, UnavailablePlanResponse
from app.services.grounding_validator import format_vnd

_REDEMPTION = re.compile(r"\b(?:rút(?!\s+(?:ngắn|kinh nghiệm))|thanh khoản|thanh toán|tiền về|nhận tiền)\b")
_SALE_FEES = re.compile(r"\bphí (?:bán|mua lại|rút)\b")
_NATURE = re.compile(r"\b(?:bản chất|hợp tác|bảo hiểm|tiền gửi|tối thiểu)\b")
_TAX = re.compile(r"\bthuế\b")
_FEE = re.compile(r"\bphí\b")

_VERIFIED_PRODUCTS: tuple[tuple[str, re.Pattern[str], str, str], ...] = (
    ("TCBF", re.compile(r"\btcbf\b"), "tcbf.json", "TCBS"),
    ("Túi Thần Tài", re.compile(r"\b(?:túi thần tài|tui than tai)\b"), "tui_than_tai.json", "MoMo"),
    ("VIBF", re.compile(r"\bvibf\b"), "vibf.json", "VinaCapital"),
    ("VESAF", re.compile(r"\bvesaf\b"), "vesaf.json", "VinaCapital"),
)
_UNVERIFIED_FUNDS = re.compile(r"\b(?:dcip|dcbf|vff|dcds|tcff|tcef)\b")


def prospectus_answer(query: str) -> ProductQAResponse | UnavailablePlanResponse | None:
    query = query.casefold()
    matched = [
        item for item in _VERIFIED_PRODUCTS if item[1].search(query)
    ]
    if not matched:
        return None
    label, _, filename, issuer = matched[0]
    is_ttt = label == "Túi Thần Tài"
    redemption = bool(_REDEMPTION.search(query))
    sale_fees = bool(_SALE_FEES.search(query))
    tax = bool(_TAX.search(query))
    nature = bool(_NATURE.search(query)) if is_ttt else False
    unspecified_fee = bool(_FEE.search(_SALE_FEES.sub("", query)))
    if not (redemption or sale_fees or tax or nature or unspecified_fee):
        return None
    if len(matched) > 1 or _UNVERIFIED_FUNDS.search(query):
        return UnavailablePlanResponse(
            status="PRODUCT_QA_UNAVAILABLE",
            ai_explanation=(
                f"Mình chỉ có nguồn đã kiểm chứng cho {label} trong các quỹ/sản phẩm bạn nêu. "
                f"Bạn muốn hỏi riêng thông tin nào của {label}?"
            ),
        )
    missing_fee = (
        f"Mình chưa xác minh được khoản phí {label} này. "
        "Dữ liệu hiện có về phí áp dụng khi bán chứng chỉ quỹ."
    )
    if not (redemption or sale_fees or tax or nature):
        return UnavailablePlanResponse(
            status="PRODUCT_QA_UNAVAILABLE", ai_explanation=missing_fee,
        )

    path = Path(__file__).resolve().parents[3] / "data/knowledge" / filename
    if not path.exists():
        return UnavailablePlanResponse(
            status="PRODUCT_QA_UNAVAILABLE",
            ai_explanation=f"Mình chưa có tài liệu {label} đã kiểm chứng cho câu hỏi này.",
        )
    data = json.loads(path.read_text(encoding="utf-8"))
    fields = []
    notes = []
    if redemption:
        fields.append((f"{issuer} — Thanh toán {label}", "redemption"))
        notes.append(data["redemption_note"])
    if sale_fees or tax or nature:
        fields.append((f"{issuer} — Phí, điều kiện & thuế {label}", "fees"))
        if sale_fees or nature:
            notes.append(data["fees_note"])
        if tax:
            notes.append(data["sale_tax_note"])
        elif not is_ttt and sale_fees:
            notes.append(data["sale_tax_note"])
    if unspecified_fee:
        notes.append(missing_fee)
    notes.append(data["limitation"])
    unique_fields = list(dict.fromkeys(fields))
    return ProductQAResponse(
        status="PRODUCT_QA",
        ai_explanation=" ".join(notes),
        sources=[
            AnswerSource(
                title=title,
                location=data[f"{key}_source"],
                checked_on=data["checked_on"],
                effective_on=data["effective_on"],
            )
            for title, key in unique_fields
        ],
    )


def risk_answer(cashflow, goals, selected, solver, risk_level) -> ProductQAResponse:
    simulation, contributions = solver.solve_with_details(cashflow, goals, risk_level)
    scenario = solver.solve(
        cashflow, [selected], risk_level, skip_ef=True,
        budget_override_vnd=contributions[selected.goal_id],
    )
    point = scenario.projection_series[min(12, len(scenario.projection_series) - 1)]
    loss = point.expected_vnd - point.pessimistic_vnd
    return ProductQAResponse(
        status="PRODUCT_QA",
        ai_explanation=(
            f"Với mục tiêu {selected.title}, kịch bản policy tại tháng {point.month} "
            f"có giá trị kỳ vọng {format_vnd(point.expected_vnd)}, "
            f"giá trị kịch bản xấu {format_vnd(point.pessimistic_vnd)}, "
            f"chênh lệch {format_vnd(loss)}. "
            "Đây là mô phỏng theo mức giảm trong policy, chưa áp dụng giao dịch. "
            "Mức lỗ tối đa trong tương lai không được bảo đảm bởi dữ liệu lịch sử."
        ),
        sources=[AnswerSource(
            title=f"Policy mô phỏng {solver.policy.version}",
            location="data/policy_config.yaml",
            checked_on=date.today(),
        )],
    )


def projection_answer(simulation, goal_id, month, request):
    from decimal import Decimal, localcontext
    from app.services.core_chat_service import pending_response
    from app.services.portfolio_solver import future_value

    goals = simulation.goal_projections if simulation else []
    named = [g for g in goals if g.title.casefold() in request.raw_text.casefold()]
    selected = named if len(named) == 1 else [g for g in goals if g.goal_id == goal_id] if goal_id else goals
    if len(selected) != 1:
        return pending_response(request, "Bạn muốn xem dự phóng của mục tiêu nào?", [g.title for g in goals])
    goal = selected[0]
    month = goal.horizon_months if month is None else month
    if month > goal.horizon_months:
        text = f"Kỳ hạn của «{goal.title}» là {goal.horizon_months} tháng. Bản này chỉ mô phỏng đến mốc đó."
    else:
        if goal.initial_vnd is not None:
            with localcontext() as context:
                context.prec = 64
                value = future_value(goal.initial_vnd, goal.monthly_vnd, goal.annual_rate, month)
                reduction = -goal.drawdown * Decimal(min(month, 12)) / 12
                expected = int(value)
                adverse = int(value * (1 - reduction))
        elif len(goals) == 1 and len(simulation.goal_allocations) == 1:
            point = next((p for p in simulation.projection_series if p.month == month), None)
            if point is None:
                return pending_response(request, "Bản cũ thiếu dữ liệu ở mốc này. Bạn muốn tính lại dự phóng?", [])
            expected, adverse = point.expected_vnd, point.pessimistic_vnd
        else:
            return pending_response(request, "Bản cũ chỉ lưu dự phóng gộp. Bạn muốn tính lại cho từng mục tiêu?", [])
        delta = adverse - goal.target_amount_vnd
        outcome = f"thiếu {format_vnd(-delta)}" if delta < 0 else f"dư {format_vnd(delta)}" if delta else "vừa đủ"
        text = (f"«{goal.title}», tháng {month}: dự kiến {format_vnd(expected)}, kịch bản bất lợi {format_vnd(adverse)}. "
                f"So với mục tiêu {format_vnd(goal.target_amount_vnd)}, {outcome} trong kịch bản bất lợi. Đây là mô phỏng.")
        if goal.initial_vnd is not None:
            annual_percent = format(goal.annual_rate * 100, ".4f").rstrip("0").rstrip(".").replace(".", ",")
            loss_percent = format(reduction * 100, ".4f").rstrip("0").rstrip(".").replace(".", ",")
            from app.services.policy_loader import load_policy
            policy = load_policy()
            allocation = next((a for a in getattr(simulation, "goal_allocations", [])
                if a.goal_id == goal.goal_id), None)
            breakdown = ""
            if allocation and getattr(simulation, "trace", None) and simulation.trace.policy_version == policy.version:
                total = sum(b.monthly_vnd for b in allocation.buckets)
                if total:
                    terms = []
                    weighted = Decimal(0)
                    for bucket in allocation.buckets:
                        weight = Decimal(bucket.monthly_vnd) / total
                        loss = -Decimal(str(policy.products[bucket.product_id].max_drawdown_12m))
                        weighted += weight * loss
                        weight_text = format(weight * 100, ".2f").rstrip("0").rstrip(".").replace(".", ",")
                        loss_text = format(loss * 100, ".2f").rstrip("0").rstrip(".").replace(".", ",")
                        terms.append(f"{weight_text}% × {loss_text}% ({bucket.product_name})")
                    if abs(weighted + goal.drawdown) < Decimal("0.000000000001"):
                        breakdown = "\nMức giảm 12 tháng được tính bằng " + " + ".join(terms) + "."
            text += (
                f"\n\nGiả định cơ sở dùng vốn ban đầu {format_vnd(goal.initial_vnd)}, "
                f"góp cuối mỗi tháng {format_vnd(goal.monthly_vnd)}, "
                f"lợi suất danh mục {annual_percent}%/năm, tính lãi kép theo tháng "
                f"với lãi suất tháng bằng lợi suất năm chia 12."
                f"\nMức giảm giả định 12 tháng của danh mục được lưu cùng bản kế hoạch, "
                f"tính bình quân gia quyền theo phân bổ sản phẩm. Tại tháng {month}, "
                f"mức giảm áp dụng là {loss_percent}%. Các mốc dưới 12 tháng dùng "
                f"mức giảm 12 tháng nhân số tháng/12; từ tháng 12 áp dụng toàn bộ mức giảm này."
                f"{breakdown}"
                f"\nGiá trị bất lợi = giá trị dự kiến × (1 − {loss_percent}%), "
                f"tính trên giá trị và tỷ lệ chưa làm tròn, sau đó làm tròn xuống đến đồng, ra {format_vnd(adverse)}. "
                f"Các tỷ lệ hiển thị được làm tròn. "
                f"Giá trị giảm {format_vnd(expected-adverse)} so với kịch bản cơ sở. "
                f"Đây là phép thử giảm giá trị tại mốc đang xét, với mức giảm cấu hình cố định, "
                f"chưa mô phỏng đường đi thị trường hoặc xác suất xảy ra."
            )
        else:
            text += "\nBản cũ chỉ lưu kết quả tổng hợp tại mốc này. Cần tính lại để giải thích đầy đủ giả định của danh mục."
        if delta < 0:
            text += (
                f"\n\nĐể giữ mục tiêu {format_vnd(goal.target_amount_vnd)}, "
                f"cần có thêm {format_vnd(-delta)} tại mốc tháng {month} trong kịch bản này. "
                f"Bạn có thể thử tăng mức góp hoặc kéo dài thời hạn để xem bản kế hoạch mới. "
                f"Nếu giữ mức góp và thời hạn, mức tiền mục tiêu tương ứng kịch bản bất lợi "
                f"là {format_vnd(adverse)}. Mức góp bù từ hiện tại cần tính theo số kỳ còn lại "
                f"và vốn thực tế đã góp. Các thay đổi cần được xem và xác nhận trước khi áp dụng."
            )
        else:
            text += "\n\nỞ mốc này, kịch bản bất lợi vẫn dự kiến đủ mục tiêu nên chưa cần bù thiếu theo mô phỏng."
        text += "\nLợi suất và mức giảm là giả định mô phỏng, kết quả thực tế có thể khác."
    return ProductQAResponse(status="PRODUCT_QA", ai_explanation=text,
        sources=[AnswerSource(title="Dự phóng của kế hoạch", location="data/policy_config.yaml", checked_on=date.today())])
