"""Rules for one-time expenses and reconciling a chat mention with recorded spending."""

import re
from datetime import date, timedelta

from app.services.cashflow_schedule import normalize
from app.services.sandbox_adapter import ObservedTransaction, month_start


def is_one_off_memo(memo: str) -> bool:
    return bool(re.search(
        r"\b(?:chi mot lan|chi dot xuat|chi bat thuong|one off|sua xe|sua chua dot xuat|"
        r"ve concert|mua ve|dam cuoi|mung cuoi|vien phi|kham benh|cap cuu|phat sinh)\b",
        normalize(memo),
    ))


def chat_expense_adjustment(
    amount: int, text: str, today: date, rows: list[ObservedTransaction],
) -> tuple[int, str]:
    if not amount or not text:
        return amount, ""
    normalized = normalize(text)
    today_month = month_start(today)
    explicit = re.search(r"\b(\d{1,2})/(\d{1,2})(?:/(\d{4}))?\b", text)
    named_month = re.search(r"\bthang (0?[1-9]|1[0-2])(?: nam (\d{4}))?\b", normalized)
    specified_day = None
    if explicit:
        try:
            specified_day = date(int(explicit[3] or today.year), int(explicit[2]), int(explicit[1]))
        except ValueError:
            return 0, "Hãy xác nhận ngày phát sinh khoản chi để Piggy tính đúng kỳ."
    elif re.search(r"\bhom qua\b", normalized):
        specified_day = today - timedelta(days=1)
    elif re.search(r"\bhom kia\b", normalized):
        specified_day = today - timedelta(days=2)
    if (
        re.search(r"\bthang (?:truoc|sau|toi)\b", normalized)
        or (specified_day and month_start(specified_day) != today_month)
        or (
            named_month
            and (int(named_month[2] or today.year), int(named_month[1])) != (today.year, today.month)
        )
    ):
        return 0, "Khoản chi thuộc kỳ khác nên chưa được trừ vào ngân sách tháng này."
    if specified_day and specified_day > today:
        return 0, "Ngày này chưa đến. Piggy chưa tính khoản đó là chi đã phát sinh."

    candidates = [
        row for row in rows
        if row.direction == "OUTFLOW" and not row.internal and row.amount_vnd == amount
        and month_start(row.date) == today_month
        and (specified_day is None or row.date == specified_day)
    ]
    if not candidates:
        return amount, "Khoản chưa thấy trong giao dịch được tính thử cho kỳ này."
    matched = []
    for row in candidates:
        memo = re.sub(r"^(?:ck|tt|chuyen khoan|thanh toan)\s+", "", normalize(row.memo))
        if len(memo.split()) >= 2 and f" {memo} " in f" {normalized} ":
            matched.append(row)
    if len(matched) == 1:
        return 0, "Piggy tìm thấy khoản chi này trong dữ liệu giao dịch và chỉ tính một lần."
    return 0, (
        "Piggy thấy giao dịch cùng số tiền trong kỳ. Hãy cho biết ngày và nội dung để đối chiếu "
        "trước khi tính thêm khoản chi."
    )
