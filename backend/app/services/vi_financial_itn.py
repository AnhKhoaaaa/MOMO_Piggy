"""Normalize money and time expressions in Vietnamese chat.

Money slang conventions are adapted from the team's ITN in
Fintech-Sandbox-API/voice_copilot/app/vi_financial_itn.py (0c281da).
This normalizer preserves names, casing, and digits outside money expressions.
"""

import re
import unicodedata
from decimal import Decimal

_DIGITS = {
    "không": 0, "một": 1, "mốt": 1, "hai": 2, "ba": 3, "bốn": 4, "tư": 4,
    "năm": 5, "lăm": 5, "nhăm": 5, "sáu": 6, "bảy": 7, "bẩy": 7, "tám": 8, "chín": 9,
}
_MULTIPLIERS = {
    "tỷ": 1_000_000_000, "tỉ": 1_000_000_000,
    "triệu": 1_000_000, "tr": 1_000_000, "củ": 1_000_000, "chai": 1_000_000,
    "lít": 100_000, "lốp": 100_000, "chục": 10_000,
    "nghìn": 1_000, "ngàn": 1_000, "k": 1_000, "cành": 1_000, "ca": 1_000,
    "đồng": 1, "vnd": 1, "vnđ": 1, "đ": 1, "₫": 1,
}
_DIGIT = rf"(?:{'|'.join(_DIGITS)})"
_TENS = rf"(?:{_DIGIT}[ \t]+(?:mươi|chục)(?:[ \t]+{_DIGIT})?|mười(?:[ \t]+{_DIGIT})?)"
_WORD_NUMBER = (
    rf"(?:{_DIGIT}[ \t]+trăm(?:[ \t]+(?:{_TENS}|(?:linh|lẻ)[ \t]+{_DIGIT}))?"
    rf"|{_TENS}|{_DIGIT})"
)
_NUMBER = rf"(?:[0-9]+(?:\.[0-9]{{3}})+(?:,[0-9]+)?|[0-9]+(?:[.,][0-9]+)?|{_WORD_NUMBER})"
_BOUNDARY = r"(?<![\w.,-])"

_MONEY = re.compile(
    rf"{_BOUNDARY}(?P<number>{_NUMBER})[ \t]*(?P<unit>{'|'.join(_MULTIPLIERS)})(?!\w)"
    r"(?:[ \t]+(?P<half>rưỡi)\b)?",
    re.IGNORECASE,
)
_LITERAL_ITEMS = {
    "củ": {"cải", "khoai", "hành", "tỏi", "gừng", "sắn"},
    "chai": {"nước", "bia", "rượu", "sữa"},
    "lít": {"nước", "xăng", "dầu", "sữa", "bia"},
    "lốp": {"xe", "ô"},
    "cành": {"hoa", "cây"},
    "ca": {"sáng", "trưa", "chiều", "tối", "đêm", "làm", "trực", "hát"},
}
_YEARS = re.compile(
    rf"{_BOUNDARY}(?P<years>{_NUMBER})[ \t]+năm\b"
    rf"(?:[ \t]+(?:(?P<half>rưỡi)\b|(?P<months>{_NUMBER})[ \t]+tháng\b))?",
    re.IGNORECASE,
)
_HALF_YEAR = re.compile(r"\bnửa[ \t]+năm\b", re.IGNORECASE)


def _parse_number(phrase: str) -> Decimal:
    if phrase[0].isdigit():
        integer, comma, fraction = phrase.partition(",")
        if comma:
            return Decimal(integer.replace(".", "") + "." + fraction)
        if re.fullmatch(r"[0-9]{1,3}(?:\.[0-9]{3})+", integer):
            return Decimal(integer.replace(".", ""))
        return Decimal(integer)

    words = phrase.casefold().split()
    hundreds = 0
    if "trăm" in words:
        hundreds = _DIGITS[words[0]] * 100
        words = words[2:]
    if not words:
        return Decimal(hundreds)
    if words[0] == "mười":
        return Decimal(hundreds + 10 + (_DIGITS[words[1]] if len(words) == 2 else 0))
    if words[0] in {"linh", "lẻ"}:
        return Decimal(hundreds + _DIGITS[words[1]])
    if len(words) >= 2 and words[1] in {"mươi", "chục"}:
        ones = _DIGITS[words[2]] if len(words) == 3 else 0
        return Decimal(hundreds + _DIGITS[words[0]] * 10 + ones)
    return Decimal(hundreds + _DIGITS[words[0]])


def _money_amount(match: re.Match[str]) -> str:
    unit = match["unit"].casefold()
    next_word = re.match(r"[ \t]+(\w+)", match.string[match.end():])
    if unit == "chục" and next_word and next_word[1].casefold() not in {"đồng", "tiền", "vnd", "vnđ"}:
        return match[0]
    if next_word and next_word[1].casefold() in _LITERAL_ITEMS.get(unit, set()):
        return match[0]

    number = _parse_number(match["number"])
    if match["half"]:
        number += Decimal("0.5")
    amount = number * _MULTIPLIERS[unit]
    return f"{int(amount)} VND" if amount == int(amount) else match[0]


def _months(match: re.Match[str]) -> str:
    if re.search(r"\btháng\s+$", match.string[:match.start()], re.IGNORECASE):
        return match[0]
    years = _parse_number(match["years"])
    if years >= 100:
        return match[0]
    months = years * 12
    if match["half"]:
        months += 6
    if match["months"]:
        months += _parse_number(match["months"])
    return f"{int(months)} tháng" if months == int(months) else match[0]


def normalize_vi_financial_text(text: str) -> str:
    """Rewrite explicit amounts and year durations, leaving ambiguous amounts as written."""
    text = unicodedata.normalize("NFC", text)
    text = _HALF_YEAR.sub("6 tháng", _YEARS.sub(_months, text))
    return _MONEY.sub(_money_amount, text)
