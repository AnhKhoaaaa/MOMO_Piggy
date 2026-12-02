"""Counterfactual calendars and evidence checks independent of provider availability."""
from datetime import date
from itertools import product
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.schemas.planner import CashflowSchedule, CashflowScheduleItem
from app.services.expense_decision import ExpenseTerms, expense_funding
from app.services.expense_language import LanguageEvidence, suggest_expense
from app.services.llm_gateway import LLMGatewayError


TODAY = date(2026, 12, 2)
UNIT = 100_000


@pytest.mark.parametrize("payday,billday,allow,floor,wallet",
                         list(product((3, 4, 6), (3, 5), (False, True), (0, 1), (2, 4))))
def test_minimum_draw_by_replaying_each_candidate(payday, billday, allow, floor, wallet):
    # Independently try every funding split and replay every daily debit and credit.
    feasible = []
    for draw in range(3 if allow else 1):
        balance = wallet
        for day in range(2, 7):
            if day == billday:
                balance -= 1
            if day == 4:
                balance -= 3 - draw
            if balance < floor:
                break
            if day == payday:
                balance += 1
        else:
            feasible.append(draw)

    items = [CashflowScheduleItem(id=kind, name=kind, kind=kind, amount_vnd=UNIT,
                                  settled=False, due_date=TODAY.replace(day=day))
             for kind, day in (("PAYDAY", payday), ("BILL", billday))]
    terms = ExpenseTerms(amount_vnd=3*UNIT, due_date=TODAY.replace(day=4),
                         wallet_floor_vnd=floor*UNIT, allow_reserve=allow, calendar_reviewed=True)
    result = expense_funding(terms, TODAY, wallet*UNIT, 2*UNIT,
                             CashflowSchedule(month=TODAY.replace(day=1), items=items))
    if feasible:
        assert result.status == "FEASIBLE"
        assert result.from_reserve_vnd == min(feasible)*UNIT
    else:
        assert result.status == "SHORTFALL"


@pytest.mark.asyncio
@pytest.mark.parametrize("text,quote,amount", [
    ("Mai cần ba triệu rưỡi để đón người nhà.", "ba triệu rưỡi", 3_500_000),
    ("Mai cần 3 triệu rưỡi để thay cửa.", "3 triệu", None),
    ("Mai cần 12 triệu sửa máy.", "2 triệu", None),
    ("Mai phải dời chỗ ở.", "1 triệu", None),
])
async def test_amount_grounding(text, quote, amount):
    evidence = LanguageEvidence(amount_quote=quote, date_quote="Mai", protected_quote="học phí",
                                event="PROPOSED", event_quote="tôi sẽ chi")
    gateway = SimpleNamespace(settings=SimpleNamespace(llm_semantic_routing_enabled=True),
                              generate_structured=AsyncMock(return_value=evidence))
    r = await suggest_expense(text, TODAY, gateway)
    assert r.used_model and r.amount_vnd == amount and r.due_date == TODAY.replace(day=3)
    assert r.protected_quote is None and r.event == "UNCLEAR"


@pytest.mark.asyncio
@pytest.mark.parametrize("text,amount,event", [
    ("Đã trả 2 triệu hôm nay.", 2_000_000, "PAID"),
    ("Cần 2 triệu, còn 1 triệu, ngày 31/11.", None, "UNCLEAR"),
])
async def test_gateway_offline(text, amount, event):
    gateway = SimpleNamespace(settings=SimpleNamespace(llm_semantic_routing_enabled=True),
                              generate_structured=AsyncMock(side_effect=LLMGatewayError("offline")))
    r = await suggest_expense(text, TODAY, gateway)
    assert not r.used_model and r.amount_vnd == amount and r.event == event
    if "31/11" in text:
        assert r.due_date is None


@pytest.mark.asyncio
async def test_identifier_skips_provider():
    gateway = SimpleNamespace(settings=SimpleNamespace(llm_semantic_routing_enabled=True),
                              generate_structured=AsyncMock())
    result = await suggest_expense("Số tài khoản 123456789, cần 3 triệu.", TODAY, gateway)
    gateway.generate_structured.assert_not_awaited()
    assert result.amount_vnd is None


@pytest.mark.asyncio
async def test_context_bill_matching_disambiguation_and_reserve_intent():
    bills = [("b-tuition", "Tiền học"), ("b-rent", "Tiền nhà")]
    goals = [("g-trip", "Đi Nhật"), ("g-house", "Mua nhà")]
    evidence = LanguageEvidence(
        amount_quote="3 triệu",
        date_quote="ngày mốt",
        protected_quote="tiền học",
        event="PROPOSED",
        event_quote="cần 3 triệu",
        reserve_preference="ALLOW",
        reserve_quote="cho dùng quỹ dự phòng",
        matched_bill_ids=["b-tuition", "foreign-bill"],
        flexible_goal_id="g-trip",
        flexible_goal_quote="tạm giảm đi Nhật",
    )
    gateway = SimpleNamespace(
        settings=SimpleNamespace(llm_semantic_routing_enabled=True),
        generate_structured=AsyncMock(return_value=evidence),
    )
    text = "Ngày mốt cần 3 triệu sửa máy, giữ tiền học, cho dùng quỹ dự phòng và tạm giảm đi Nhật."
    r = await suggest_expense(text, TODAY, gateway, bills=bills, goals=goals)
    assert r.amount_vnd == 3_000_000
    assert r.due_date == TODAY.replace(day=4)
    assert r.allow_reserve is True
    assert r.matched_bill_ids == ["b-tuition"]
    assert r.ambiguous_bill_ids == []
    assert r.matched_flexible_goal_id == "g-trip"


@pytest.mark.asyncio
async def test_ambiguous_bills_and_unquoted_reserve_or_foreign_goal_rejected():
    bills = [("b-uni", "Học phí đại học"), ("b-eng", "Học phí tiếng Anh")]
    goals = [("g-trip", "Đi Nhật")]
    evidence = LanguageEvidence(
        amount_quote="2 triệu",
        date_quote="sau 3 ngày",
        protected_quote="học phí",
        event="PROPOSED",
        event_quote="cần 2 triệu",
        reserve_preference="FORBID",
        reserve_quote="câu bịa không có trong lời kể",
        matched_bill_ids=["b-uni"],
        flexible_goal_id="foreign-goal",
        flexible_goal_quote="giảm đi Nhật",
    )
    gateway = SimpleNamespace(
        settings=SimpleNamespace(llm_semantic_routing_enabled=True),
        generate_structured=AsyncMock(return_value=evidence),
    )
    text = "Sau 3 ngày cần 2 triệu sửa xe, đừng ảnh hưởng học phí, có thể giảm đi Nhật."
    r = await suggest_expense(text, TODAY, gateway, bills=bills, goals=goals)
    assert r.amount_vnd == 2_000_000
    assert r.due_date == TODAY.replace(day=5)
    assert r.allow_reserve is None
    assert r.matched_bill_ids == []
    assert set(r.ambiguous_bill_ids) == {"b-uni", "b-eng"}
    assert r.matched_flexible_goal_id is None
