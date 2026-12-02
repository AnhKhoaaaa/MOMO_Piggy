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
    "triệu": 1_000_000, "tr": 1_000_000, "củ": 1_000_000, "cu": 1_000_000, "chai": 1_000_000,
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
    rf"{_BOUNDARY}(?P<number>{_NUMBER})[ \t]*(?P<unit>{'|'.join(_MULTIPLIERS)})(?![^\W\d])"
    r"(?:[ \t]+(?P<half>rưỡi)\b|[ \t]*(?P<fraction>[0-9]+)(?![\w.,])"
    rf"(?![ \t]*(?:tháng|thang|năm|ngày|tuần|giờ|phút|người|{'|'.join(_MULTIPLIERS)})(?!\w)))?",
    re.IGNORECASE,
)
_LITERAL_ITEMS = {
    "củ": {"cải", "khoai", "hành", "tỏi", "gừng", "sắn"},
    "cu": {"cai", "khoai", "hanh", "toi", "gung", "san"},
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
    if unit == "chai" and re.match(r"[ \t]*\d+(?:[.,]\d+)?[ \t]+(?:lít|ml)\b", match.string[match.end():], re.IGNORECASE):
        return match[0]
    if unit == "chục" and next_word and next_word[1].casefold() not in {"đồng", "tiền", "vnd", "vnđ"}:
        return match[0]
    if next_word and next_word[1].casefold() in _LITERAL_ITEMS.get(unit, set()):
        return match[0]
    if not match["fraction"] and not match["half"]:
        tail = match.string[match.end():]
        numeric = re.match(r"[ \t]*[0-9]+(?P<rest>.*)", tail)
        known_unit = rf"[ \t]+(?:tháng|thang|năm|ngày|tuần|giờ|phút|người|{'|'.join(_MULTIPLIERS)})(?!\w)"
        if numeric and not re.match(known_unit, numeric["rest"], re.IGNORECASE):
            return match[0]
        calendar_year = re.match(r"[ \t]+năm[ \t]+(?:nay|sau|tới|[12][0-9]{3})(?!\w)", tail, re.IGNORECASE)
        if next_word and next_word[1].casefold() in _DIGITS and not calendar_year:
            return match[0]  # An unparsed word tail must not become a smaller amount.

    number = _parse_number(match["number"])
    if match["half"]:
        number += Decimal("0.5")
    if match["fraction"]:
        # Consume the complete shorthand span. Never normalize only the leading
        # '3 củ' in '3 củ 5', or silently truncate an unsupported numeric tail.
        if len(match["fraction"]) > 3 or _MULTIPLIERS[unit] < 1_000 or number != int(number):
            return match[0]
        number += Decimal("0." + match["fraction"])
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
    text = re.sub(r"(?<=\d)\s+thang\b", " tháng", text, flags=re.IGNORECASE)
    text = _HALF_YEAR.sub("6 tháng", _YEARS.sub(_months, text))
    return _MONEY.sub(_money_amount, text)


def has_unparsed_money_expression(normalized_text: str) -> bool:
    """A fast extractor must not use one parsed fragment of a larger amount."""
    canonical_units = {"vnd", "vnđ", "đồng", "đ", "₫"}
    return any(match["unit"].casefold() not in canonical_units for match in _MONEY.finditer(normalized_text))


def bind_normalized_quote(quote: str, raw_text: str) -> str | None:
    """Recover a real source span after our exact unit normalization, never fuzzy text.

    Every replacement character carries its original span. Matching only the tail
    of 12 triệu cannot produce proof for 2 triệu: the recovered whole numeric
    span must normalize back to the complete requested quote.
    """
    if not quote or unicodedata.normalize("NFC", raw_text) != raw_text:
        return None
    text = raw_text
    spans = [(i, i + 1) for i in range(len(text))]

    def apply(pattern, replacement):
        nonlocal text, spans
        parts, mapped, cursor = [], [], 0
        for match in pattern.finditer(text):
            parts.append(text[cursor:match.start()])
            mapped.extend(spans[cursor:match.start()])
            value = replacement(match) if callable(replacement) else replacement
            parts.append(value)
            if value == match.group():
                mapped.extend(spans[match.start():match.end()])
            else:
                covered = spans[match.start():match.end()]
                mapped.extend([(covered[0][0], covered[-1][1])] * len(value))
            cursor = match.end()
        parts.append(text[cursor:])
        mapped.extend(spans[cursor:])
        text, spans = "".join(parts), mapped

    apply(re.compile(r"(?<=\d)\s+thang\b", re.IGNORECASE), " tháng")
    apply(_YEARS, _months)
    apply(_HALF_YEAR, "6 tháng")
    apply(_MONEY, _money_amount)
    normalized = normalize_vi_financial_text(quote).strip()
    if len(normalized) >= 2 and (normalized[0], normalized[-1]) in (("“", "”"), ('"', '"'), ("'", "'")):
        normalized = normalized[1:-1]
    # Lowercasing Vietnamese/ASCII is length-preserving. Other case expansions
    # are not accepted because their offsets would require another source map.
    if not normalized or len(text.lower()) != len(text):
        return None
    cursor = 0
    while (start := text.lower().find(normalized.lower(), cursor)) >= 0:
        end = start + len(normalized)
        cursor = start + 1
        if normalized[0].isdigit() and start and text[start - 1] in "0123456789.,+-":
            continue
        if normalized[-1].isdigit() and end < len(text) and text[end] in "0123456789.,":
            continue
        candidate = raw_text[spans[start][0]:spans[end - 1][1]]
        if normalize_vi_financial_text(candidate).lower() == normalized.lower():
            return candidate
    return None
