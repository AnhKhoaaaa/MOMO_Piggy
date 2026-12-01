"""BR-12 Suitability assessment: 3 behavioral questions + Hard Veto + horizon Capacity cap."""

from datetime import date, datetime, timedelta, timezone
from typing import Literal

from pydantic import Field
from sqlalchemy.orm import Session

from app.schemas.planner import PlannerModel, PositiveMonths, RiskLevel
from app.services.sandbox_adapter import get_planning_config, update_planning_config

VIETNAM_TZ = timezone(timedelta(hours=7))
DEFAULT_UNASSESSED_RISK_CAP = 5

RISK_LABELS: dict[int, tuple[str, str]] = {
    1: ("Rất an toàn", "Bảo toàn vốn (0% giảm gốc)"),
    2: ("Thận trọng", "Dao động nhẹ (tối đa khoảng -5%/năm)"),
    3: ("Cân bằng", "Dao động vừa (có thể âm -10% đến -15%)"),
    4: ("Tăng trưởng", "Dao động khá mạnh (có thể âm -20%)"),
    5: ("Mạo hiểm", "Biến động cao (có thể âm -25% đến -30%)"),
}


class SuitabilityRequest(PlannerModel):
    q1_loss_reaction: Literal[1, 2, 3, 4]
    q2_return_volatility: Literal[1, 2, 3, 4]
    q3_experience: Literal[1, 2, 3, 4]
    horizon_months: PositiveMonths | None = None
    session_id: str | None = Field(default=None, min_length=1, max_length=36)


class SuitabilityResponse(PlannerModel):
    score: int = Field(ge=3, le=12)
    willingness_level: RiskLevel
    capacity_cap: RiskLevel | None = None
    final_risk_level: RiskLevel
    label: str
    drawdown_band_hint: str
    veto_reasons: list[str] = Field(default_factory=list)
    allowed_manual_levels: list[RiskLevel]
    assessed_on: date
    review_cycle_months: int = 12


def _score_to_level(score: int) -> RiskLevel:
    if score <= 4:
        return 1
    if score <= 6:
        return 2
    if score <= 8:
        return 3
    if score <= 10:
        return 4
    return 5


def capacity_cap_for_horizon(horizon_months: int) -> RiskLevel:
    """BR-12 horizon capacity cap: <12m -> 1, 12-35m -> 3, >=36m -> 5."""
    if horizon_months < 12:
        return 1
    if horizon_months < 36:
        return 3
    return 5


def save_session_suitability_cap(
    db: Session, session_id: str, willingness_level: int,
    *, assessment: SuitabilityResponse | None = None,
) -> None:
    """Persist behavioral/hard-veto risk cap on the session so planners enforce it."""
    update_planning_config(
        db, session_id, suitability_risk_cap=willingness_level,
        suitability_assessment=assessment.model_dump(mode="json") if assessment else None,
    )


def get_session_suitability_assessment(
    db: Session, session_id: str,
) -> SuitabilityResponse | None:
    data = get_planning_config(db, session_id).get("suitability_assessment")
    return SuitabilityResponse.model_validate(data) if data is not None else None


def get_session_suitability_cap(db: Session, session_id: str) -> int:
    """Use the stored BR-12 cap, or the cautious default before assessment."""
    cap = get_planning_config(db, session_id).get("suitability_risk_cap")
    return int(cap) if cap is not None else DEFAULT_UNASSESSED_RISK_CAP


def assess_suitability(
    payload: SuitabilityRequest, *, today: date | None = None
) -> SuitabilityResponse:
    """Assess behavioral willingness + compliance hard vetoes + horizon capacity cap."""
    score = (
        payload.q1_loss_reaction
        + payload.q2_return_volatility
        + payload.q3_experience
    )
    willingness = _score_to_level(score)
    veto_reasons: list[str] = []

    if payload.q1_loss_reaction == 1 or payload.q2_return_volatility == 1:
        willingness = min(willingness, 1)
        veto_reasons.append("ABSOLUTE_LOSS_AVERSION")
    if payload.q3_experience == 1:
        willingness = min(willingness, 3)
        veto_reasons.append("FIRST_TIME_INVESTOR_CAP")

    cap = (
        capacity_cap_for_horizon(payload.horizon_months)
        if payload.horizon_months is not None
        else None
    )
    final_level = min(willingness, cap) if cap is not None else willingness
    label, band_hint = RISK_LABELS[final_level]
    assessed_on = today or datetime.now(VIETNAM_TZ).date()
    return SuitabilityResponse(
        score=score,
        willingness_level=willingness,
        capacity_cap=cap,
        final_risk_level=final_level,
        label=label,
        drawdown_band_hint=band_hint,
        veto_reasons=veto_reasons,
        allowed_manual_levels=list(range(1, final_level + 1)),
        assessed_on=assessed_on,
    )
