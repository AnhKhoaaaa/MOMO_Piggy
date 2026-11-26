"""Extractive answers from checked product sources and typed policy scenarios."""

import json
from datetime import date
from pathlib import Path

from app.schemas.planner import AnswerSource, ProductQAResponse
from app.services.grounding_validator import format_vnd


def prospectus_answer(query: str) -> ProductQAResponse | None:
    if "tcbf" not in query.casefold():
        return None
    path = Path(__file__).resolve().parents[3] / "data/knowledge/tcbf.json"
    if not path.exists():
        return None
    data = json.loads(path.read_text())
    return ProductQAResponse(
        status="PRODUCT_QA",
        ai_explanation=" ".join([data["redemption_note"], data["fees_note"], data["limitation"]]),
        sources=[
            AnswerSource(title=title, location=data[field], checked_on=data["checked_on"],
                         effective_on=data["effective_on"])
            for title, field in [
                ("TCBS — Thanh toán TCBF", "redemption_source"),
                ("TCBS — Phí và thuế TCBF", "fees_source"),
            ]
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
