"""BR-15 Authentication Policy Engine aligned with NHNN TT 50/2024 & TT 77/2025."""

from typing import Literal

from pydantic import Field, StrictBool

from app.schemas.planner import PlannerModel, PositiveVnd, Vnd

SINGLE_BIOMETRIC_THRESHOLD_VND = 10_000_000
DAILY_BIOMETRIC_THRESHOLD_VND = 20_000_000


class AuthPolicyRequest(PlannerModel):
    amount_vnd: PositiveVnd
    daily_cumulative_vnd: Vnd = 0
    destination_type: Literal["INTERNAL_OWN", "FUND_PURCHASE", "EXTERNAL_TRANSFER"] = (
        "FUND_PURCHASE"
    )
    is_new_device: StrictBool = False
    session_id: str | None = Field(default=None, min_length=1, max_length=36)


class AuthPolicyResponse(PlannerModel):
    tier: Literal[1, 2, 3]
    tier_label: str
    methods: list[str]
    reason: str
    otp_ttl_seconds: int = 90
    max_retry: int = 5
    requires_liveness_iso_30107: bool
    requires_device_integrity: bool = True
    requires_idempotency_key: bool = True


def evaluate_auth_policy(payload: AuthPolicyRequest) -> AuthPolicyResponse:
    """Determine required NHNN strong customer authentication tier for a transaction."""
    projected_daily = payload.daily_cumulative_vnd + payload.amount_vnd
    if (
        payload.amount_vnd > SINGLE_BIOMETRIC_THRESHOLD_VND
        or projected_daily > DAILY_BIOMETRIC_THRESHOLD_VND
        or payload.is_new_device
    ):
        reasons = []
        if payload.amount_vnd > SINGLE_BIOMETRIC_THRESHOLD_VND:
            reasons.append("giao dịch vượt 10.000.000 đ/lần")
        if projected_daily > DAILY_BIOMETRIC_THRESHOLD_VND:
            reasons.append("tổng giao dịch ngày vượt 20.000.000 đ")
        if payload.is_new_device:
            reasons.append("thiết bị mới hoặc thay đổi bảo mật")
        return AuthPolicyResponse(
            tier=3,
            tier_label="Cấp 3 · Xác thực mạnh (TT 50/2024)",
            methods=["BIOMETRIC_CCCD_VNEID", "SMART_OTP"],
            reason="Bắt buộc Sinh trắc học CCCD/VNeID + Smart OTP do " + ", ".join(reasons) + ".",
            requires_liveness_iso_30107=True,
        )

    if payload.destination_type != "INTERNAL_OWN":
        return AuthPolicyResponse(
            tier=2,
            tier_label="Cấp 2 · PIN + Smart OTP",
            methods=["PIN", "SMART_OTP"],
            reason="Giao dịch mua chứng chỉ quỹ / chuyển ngoài ví dưới ngưỡng 10tr/lần & 20tr/ngày.",
            requires_liveness_iso_30107=False,
        )

    return AuthPolicyResponse(
        tier=1,
        tier_label="Cấp 1 · PIN / Sinh trắc thiết bị",
        methods=["PIN_OR_DEVICE_BIOMETRIC"],
        reason="Chuyển nội bộ cùng chủ sở hữu trong hạn mức ≤ 10tr/lần và ≤ 20tr/ngày.",
        requires_liveness_iso_30107=False,
    )
