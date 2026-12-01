"""BR-05 & BR-06 CFP Emergency Fund multiplier (3.0-12.0m), risk tier, and idle-wallet transfer."""

from fractions import Fraction
from typing import Literal

from pydantic import Field, StrictInt
from sqlalchemy.orm import Session

from app.schemas.planner import PlannerModel, PositiveVnd, Vnd
from app.services.sandbox_adapter import update_planning_config

IncomeStructure = Literal["dual", "single", "variable"]
JobSearchBuffer = Literal[0, 1, 2, 3]
ObligationsLevel = Literal["low", "medium", "high"]
RiskTierKey = Literal["LOW", "STANDARD", "HIGH", "VERY_HIGH"]

BASE_FLOOR_MONTHS = 3.0
_INCOME_WEIGHTS: dict[str, float] = {"dual": 0.0, "single": 1.5, "variable": 3.0}
_JOB_WEIGHTS: dict[int, float] = {0: 0.0, 1: 1.0, 2: 2.0, 3: 3.0}
_OBLIGATION_WEIGHTS: dict[str, float] = {"low": 0.0, "medium": 0.5, "high": 3.0}

_RISK_TIERS: tuple[tuple[float, RiskTierKey, str, str], ...] = (
    (4.5, "LOW", "Thấp", "Dòng tiền linh hoạt, có thể sớm phân bổ vốn sang đầu tư."),
    (7.5, "STANDARD", "Tiêu chuẩn", "Mức an toàn cân bằng giữa phòng thủ và tăng trưởng."),
    (10.0, "HIGH", "Cao", "Ưu tiên chia 2 tầng thanh khoản để giảm chi phí cơ hội."),
    (12.0, "VERY_HIGH", "Rất cao", "Mức phòng thủ tối đa; không nên giữ vượt quá 12 tháng tiền mặt."),
)


class StackedBarSegment(PlannerModel):
    key: Literal["base_floor", "income_structure", "job_search_buffer", "obligations"]
    label: str
    months: float


class EmergencyFundAssessRequest(PlannerModel):
    essential_monthly_vnd: PositiveVnd
    current_liquid_vnd: Vnd = 0
    wallet_idle_vnd: Vnd = 0
    income_structure: IncomeStructure | list[IncomeStructure] | None = None
    job_search_buffer: JobSearchBuffer | list[JobSearchBuffer] | None = None
    obligations: ObligationsLevel | list[ObligationsLevel] | None = None
    session_id: str | None = Field(default=None, min_length=1, max_length=36)


class EmergencyFundAssessResponse(PlannerModel):
    base_floor_months: float = BASE_FLOOR_MONTHS
    target_multiplier: float = Field(ge=3.0, le=12.0)
    risk_tier_key: RiskTierKey
    risk_tier_label: str
    kpi_message: str
    target_vnd: StrictInt = Field(ge=0)
    current_liquid_vnd: Vnd
    gap_vnd: Vnd
    suggested_wallet_transfer_vnd: Vnd
    cash_drag_warning: bool
    cash_drag_message: str | None = None
    segments: list[StackedBarSegment]


def _pick_max_weight(raw_value, weights: dict, default_key) -> float:
    """Apply Edge Case 1 (None/empty fallback to Standard) and Edge Case 2 (max on multi-select)."""
    if raw_value is None:
        return weights[default_key]
    if isinstance(raw_value, list):
        if not raw_value:
            return weights[default_key]
        return max(weights[item] for item in raw_value)
    return weights[raw_value]


def _map_tier(multiplier: float) -> tuple[RiskTierKey, str, str]:
    for upper, key, label, msg in _RISK_TIERS:
        if multiplier <= upper:
            return key, label, msg
    return _RISK_TIERS[-1][1:]


def save_session_ef_assessment(
    db: Session, session_id: str, assessment: EmergencyFundAssessResponse
) -> None:
    """Persist the assessed target and the multiplier that produced it."""
    update_planning_config(
        db, session_id, ef_target_months=assessment.target_multiplier,
        ef_assessed_target_vnd=assessment.target_vnd,
    )


def assess_emergency_fund(
    payload: EmergencyFundAssessRequest,
) -> EmergencyFundAssessResponse:
    """Compute CFP emergency fund target multiplier, liquidity gap, and wallet idle sweep."""
    w_income = _pick_max_weight(payload.income_structure, _INCOME_WEIGHTS, "single")
    w_job = _pick_max_weight(payload.job_search_buffer, _JOB_WEIGHTS, 1)
    w_oblig = _pick_max_weight(payload.obligations, _OBLIGATION_WEIGHTS, "medium")

    raw_score = BASE_FLOOR_MONTHS + w_income + w_job + w_oblig
    multiplier = round(min(12.0, max(3.0, raw_score)), 1)
    tier_key, tier_label, kpi_msg = _map_tier(multiplier)

    target_vnd = round(payload.essential_monthly_vnd * Fraction(str(multiplier)))
    gap_vnd = max(0, target_vnd - payload.current_liquid_vnd)
    suggested_transfer = min(payload.wallet_idle_vnd, gap_vnd)

    cash_drag = (
        multiplier >= 12.0
        or payload.current_liquid_vnd > 12 * payload.essential_monthly_vnd
    )
    cash_drag_msg = (
        "Lượng tiền mặt dự phòng đang chạm/vượt trần 12 tháng chi tiêu thiết yếu; "
        "nên cân nhắc chuyển phần vượt ngưỡng sang kênh đầu tư phù hợp để hạn chế hiệu ứng kéo lùi do lạm phát."
        if cash_drag
        else None
    )

    segments = [
        StackedBarSegment(
            key="base_floor",
            label="Mức sàn cơ bản (CFP®)",
            months=BASE_FLOOR_MONTHS,
        )
    ]
    if w_income > 0:
        segments.append(
            StackedBarSegment(key="income_structure", label="Rủi ro nguồn thu", months=w_income)
        )
    if w_job > 0:
        segments.append(
            StackedBarSegment(key="job_search_buffer", label="Rủi ro tìm việc", months=w_job)
        )
    if w_oblig > 0:
        segments.append(
            StackedBarSegment(key="obligations", label="Nghĩa vụ cố định", months=w_oblig)
        )

    return EmergencyFundAssessResponse(
        target_multiplier=multiplier,
        risk_tier_key=tier_key,
        risk_tier_label=tier_label,
        kpi_message=kpi_msg,
        target_vnd=target_vnd,
        current_liquid_vnd=payload.current_liquid_vnd,
        gap_vnd=gap_vnd,
        suggested_wallet_transfer_vnd=suggested_transfer,
        cash_drag_warning=cash_drag,
        cash_drag_message=cash_drag_msg,
        segments=segments,
    )
