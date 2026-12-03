"""Evidence validation and exact conversion of a user's recurring contribution."""
import re
import unicodedata
from fractions import Fraction

from app.schemas.planner import RecurringContribution
from app.services.policy_loader import PlannerPolicy, load_policy
from app.services.vi_financial_itn import normalize_vi_financial_text, bind_normalized_quote


def bind_contribution_evidence(value: RecurringContribution, raw_text: str,
                               inherited: RecurringContribution | None = None) -> RecurringContribution:
    """Accept current-turn evidence or the exact previously validated slot."""
    if inherited and (value.amount_vnd, value.period) == (inherited.amount_vnd, inherited.period):
        return inherited
    quote = bind_normalized_quote(value.evidence_quote, raw_text)
    if quote is None:
        raise ValueError("Mức góp định kỳ cần trích dẫn nguyên văn từ câu người dùng.")
    normalized = normalize_vi_financial_text(quote)
    if not re.search(rf"(?<!\d){value.amount_vnd} VND\b", normalized):
        raise ValueError("Số tiền trong mức góp định kỳ chưa khớp trích dẫn.")
    plain = "".join(c for c in unicodedata.normalize("NFD", normalized.casefold())
                    if unicodedata.category(c) != "Mn").replace("đ", "d")
    unit = {"DAY": "ngay", "WEEK": "tuan", "MONTH": "thang", "YEAR": "nam"}[value.period]
    # Verify a numeric period relationship, not independent token presence:
    # a target followed by "sau 6 tháng" cannot prove a monthly contribution.
    amount = rf"(?<!\d){value.amount_vnd} vnd\b"
    period = rf"(?:(?:moi|hang|tren)\s+|/\s*){unit}\b"
    if not (re.search(amount + rf"\s*(?:(?:la |cho )?(?:ngan sach|muc gop|khoan gop)\s+)?{period}", plain)
            or re.search(period + r"[^\d.!?;]{0,100}" + amount, plain)):
        raise ValueError("Chu kỳ góp chưa khớp trích dẫn.")
    return value.model_copy(update={"source_text": raw_text, "evidence_quote": quote})


def monthly_contribution_vnd(value: RecurringContribution,
                             policy: PlannerPolicy | None = None) -> int:
    """Average annual frequency, floored to policy: a budget is an upper bound."""
    policy = policy or load_policy()
    annual_frequency = {"DAY": 365, "WEEK": 52, "MONTH": 12, "YEAR": 1}[value.period]
    monthly = Fraction(value.amount_vnd * annual_frequency, 12)
    unit = policy.cashflow.rounding_unit_vnd
    return (monthly // unit) * unit
