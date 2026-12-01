from unittest.mock import AsyncMock, Mock
import pytest
from app.services.evidence_narrator import EvidenceNarrative, NarrativeVerification, narrate_from_evidence
from app.services.llm_gateway import LLMGatewayError


def verdict(**changes):
    values = dict(all_claims_supported=True, financial_roles_preserved=True,
        essential_information_preserved=True, uncertainty_and_permissions_preserved=True,
        answers_user_clearly=True, issues=[])
    return NarrativeVerification(**(values | changes))


@pytest.mark.asyncio
async def test_new_money_rejected_before_critic():
    gateway = Mock(generate_structured=AsyncMock(return_value=EvidenceNarrative(answer="Bạn cần 10 triệu mỗi tháng.")))
    original = "Bạn chỉ góp 2 triệu mỗi tháng."
    assert await narrate_from_evidence(gateway, "Tính thử", original, []) == original
    gateway.generate_structured.assert_awaited_once()


@pytest.mark.asyncio
async def test_right_number_wrong_role_rejected_by_verifier():
    original = "Bạn muốn góp 2 triệu, mục tiêu 45 triệu."
    gateway = Mock(generate_structured=AsyncMock(side_effect=[
        EvidenceNarrative(answer="Bạn cần góp 45 triệu, mục tiêu 2 triệu."),
        verdict(financial_roles_preserved=False, issues=["Đảo tiền mục tiêu và mức góp"])]))
    assert await narrate_from_evidence(gateway, "Giải thích", original, []) == original


@pytest.mark.asyncio
async def test_valid_plain_language_and_provider_failure():
    original = "Theo dự phóng, bạn cần 2 triệu mỗi tháng; không bảo đảm lợi nhuận."
    answer = "Bạn có thể dành 2 triệu mỗi tháng theo mô phỏng. Lợi nhuận không được bảo đảm; hãy kiểm tra lại ngân sách trước khi lưu."
    gateway = Mock(generate_structured=AsyncMock(side_effect=[EvidenceNarrative(answer=answer), verdict()]))
    assert await narrate_from_evidence(gateway, "Tôi nên làm gì?", original, []) == answer
    gateway.generate_structured.side_effect = LLMGatewayError("unavailable")
    assert await narrate_from_evidence(gateway, "Giải thích", original, []) == original


@pytest.mark.asyncio
async def test_disclosure_is_preserved_even_if_writer_omits_it():
    original = "Bạn góp 2 triệu mỗi tháng. Đây là mô phỏng, không bảo đảm lợi nhuận. Chưa lưu kế hoạch hay thực hiện giao dịch."
    gateway = Mock(generate_structured=AsyncMock(side_effect=[EvidenceNarrative(answer="Bạn cần dành **2 triệu** mỗi tháng."), verdict()]))
    answer = await narrate_from_evidence(gateway, "Giải thích", original, [], tools=["build_roadmap"])
    assert "**" not in answer
    assert "không bảo đảm lợi nhuận" in answer
    assert "chưa thay đổi kế hoạch" in answer
