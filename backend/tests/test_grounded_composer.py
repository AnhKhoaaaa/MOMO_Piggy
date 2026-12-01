from unittest.mock import AsyncMock, Mock
import pytest
from app.services.grounded_composer import GroundedOutline, compose_grounded_answer, section_catalog, render_outline


def test_outline_cannot_inject_wrong_money_role_or_drop_required_facts():
    reference = "Bạn chỉ góp 2.000.000 VND/tháng.\nDự kiến còn thiếu 20.209.111 VND.\nCó thể cân nhắc 22 tháng rồi tính lại."
    sections = section_catalog(reference, ["build_roadmap"])
    answer = render_outline(GroundedOutline(focus="decision", section_order=["f1"]), sections)
    assert "Bạn chỉ góp 2.000.000 VND/tháng." in answer
    assert "còn thiếu 20.209.111" in answer
    assert "Có thể cân nhắc 22 tháng" in answer
    assert "không bảo đảm lợi nhuận" in answer
    with pytest.raises(ValueError):
        render_outline(GroundedOutline(focus="decision", section_order=["Góp 10 triệu"]), sections)


@pytest.mark.asyncio
async def test_model_orders_benefit_before_optional_allocations():
    reference = "Cần góp 3.700.000 VND/tháng.\nQuỹ A: 2.000.000 VND/tháng.\nLợi ích dự kiến 172.870 VND.\nKịch bản bất lợi vẫn có thể thiếu mục tiêu."
    gateway = Mock(generate_structured=AsyncMock(return_value=GroundedOutline(focus="tradeoff", section_order=["f2","f3"])))
    answer = await compose_grounded_answer(gateway, "Tôi được lợi gì?", reference, [], tools=["optimize_portfolio"])
    assert answer.startswith("Lợi ích dự kiến")
    assert "Cần góp 3.700.000" in answer
    assert "Quỹ A" not in answer
    assert "Kịch bản bất lợi" in answer


@pytest.mark.asyncio
async def test_unknown_section_falls_back_to_verified_statements_only():
    gateway = Mock(generate_structured=AsyncMock(return_value=GroundedOutline(focus="decision", section_order=["invented"])))
    answer = await compose_grounded_answer(gateway, "Tính thử", "Ngân sách 2.000.000 VND/tháng.", [], tools=["build_roadmap"])
    assert "2.000.000" in answer and "invented" not in answer
