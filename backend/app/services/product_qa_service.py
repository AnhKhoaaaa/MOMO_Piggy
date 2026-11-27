"""Extractive answers from checked product sources and typed policy scenarios."""

import json
import re
from datetime import date
from pathlib import Path

from app.schemas.planner import AnswerSource, ProductQAResponse, UnavailablePlanResponse
from app.services.grounding_validator import format_vnd


_REDEMPTION = re.compile(r"\b(?:rút(?!\s+(?:ngắn|kinh nghiệm))|thanh khoản|thanh toán|tiền về|nhận tiền)\b")
_SALE_FEES = re.compile(r"\bphí (?:bán|mua lại|rút)\b")
_TAX = re.compile(r"\bthuế\b")
_FEE = re.compile(r"\bphí\b")


def prospectus_answer(query: str) -> ProductQAResponse | UnavailablePlanResponse | None:
    query = query.casefold()
    if not re.search(r"\btcbf\b", query):
        return None
    redemption = bool(_REDEMPTION.search(query))
    sale_fees = bool(_SALE_FEES.search(query))
    tax = bool(_TAX.search(query))
    unspecified_fee = bool(_FEE.search(_SALE_FEES.sub("", query)))
    if not (redemption or sale_fees or tax or unspecified_fee):
        return None
    if re.search(r"\b(?:dcip|dcbf|vff|vibf|vesaf|dcds|tcff|tcef)\b", query):
        return UnavailablePlanResponse(
            status="PRODUCT_QA_UNAVAILABLE",
            ai_explanation="Mình chỉ có nguồn đã kiểm chứng cho TCBF trong các quỹ bạn nêu. Bạn muốn hỏi riêng thông tin nào của TCBF?",
        )
    missing_fee = (
        "Mình chưa xác minh được khoản phí TCBF này. "
        "Dữ liệu hiện có về phí áp dụng khi bán chứng chỉ quỹ."
    )
    if not (redemption or sale_fees or tax):
        return UnavailablePlanResponse(
            status="PRODUCT_QA_UNAVAILABLE", ai_explanation=missing_fee,
        )

    path = Path(__file__).resolve().parents[3] / "data/knowledge/tcbf.json"
    if not path.exists():
        return UnavailablePlanResponse(
            status="PRODUCT_QA_UNAVAILABLE",
            ai_explanation="Mình chưa có tài liệu TCBF đã kiểm chứng cho câu hỏi này.",
        )
    data = json.loads(path.read_text(encoding="utf-8"))
    fields = []
    notes = []
    if redemption:
        fields.append(("TCBS — Thanh toán TCBF", "redemption"))
        notes.append(data["redemption_note"])
    if sale_fees or tax:
        fields.append(("TCBS — Phí và thuế khi bán TCBF", "fees"))
        if sale_fees:
            notes.append(data["fees_note"])
        notes.append(data["sale_tax_note"])
    if unspecified_fee:
        notes.append(missing_fee)
    notes.append(data["limitation"])
    return ProductQAResponse(
        status="PRODUCT_QA",
        ai_explanation=" ".join(notes),
        sources=[
            AnswerSource(title=title, location=data[f"{key}_source"], checked_on=data["checked_on"],
                         effective_on=data["effective_on"])
            for title, key in fields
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
