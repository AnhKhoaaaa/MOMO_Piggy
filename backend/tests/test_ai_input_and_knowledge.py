"""Regression oracles for partial-money consumption and empty/unsourced answers."""
from pathlib import Path
from typing import get_args

import pytest

from app.services.planning_knowledge import ConceptId, concept_answer
from app.services.vi_financial_itn import bind_normalized_quote, normalize_vi_financial_text, has_unparsed_money_expression


@pytest.mark.parametrize("raw,normalized", [
    ("3 củ 5", "3500000 VND"), ("3tr5", "3500000 VND"),
    ("3 triệu 500", "3500000 VND"), ("3k5", "3500 VND"),
    ("3 củ 5 tháng", "3000000 VND 5 tháng"),
    ("3 củ 5000", "3 củ 5000"), ("3tr5abc", "3tr5abc"),
    ("ba củ năm", "ba củ năm"), ("ba chai nước", "ba chai nước"),
    ("3 chai 5 lít nước", "3 chai 5 lít nước"),
    ("3 triệu năm nay", "3000000 VND năm nay"),
])
def test_money_shorthand_consumes_whole_span_or_keeps_it(raw, normalized):
    assert normalize_vi_financial_text(raw) == normalized


def test_shorthand_evidence_cannot_support_the_truncated_amount():
    raw = "Mình dành 3 củ 5 mua điện thoại."
    assert bind_normalized_quote("3500000 VND", raw) == "3 củ 5"
    assert bind_normalized_quote("3000000 VND", raw) is None


def test_leftover_composite_money_cannot_enter_the_numeric_fast_path():
    assert has_unparsed_money_expression(normalize_vi_financial_text("một triệu hai trăm nghìn"))
    assert not has_unparsed_money_expression(normalize_vi_financial_text("3 củ 5"))


@pytest.mark.parametrize("concept", get_args(ConceptId))
def test_each_supported_concept_has_explanation_and_direct_sources(concept):
    answer = concept_answer([concept])
    assert answer is not None and answer.status == "PRODUCT_QA"
    assert len(answer.ai_explanation) > 70
    assert answer.sources
    root = Path(__file__).resolve().parents[2]
    for source in answer.sources:
        if not source.location.startswith("https://"):
            assert (root / source.location).is_file()


def test_unknown_concept_cannot_generate_a_fake_success_or_fake_source():
    assert concept_answer([]) is None
    assert concept_answer(["made-up-concept"]) is None


def test_simulation_source_is_not_marketed_as_guaranteed_interest():
    answer = concept_answer(["simulation_returns"])
    assert "không phải báo giá lãi suất hiện hành" in answer.ai_explanation
    assert "không phải cam kết" in answer.ai_explanation
    assert [s.location for s in answer.sources] == ["data/policy_config.yaml"]


def test_knowledge_sources_are_relevant_and_deduplicated():
    answer = concept_answer(["inflation", "investment_risk", "inflation"])
    assert len(answer.sources) == 1
    assert "what-risk" in answer.sources[0].location
    assert "portfolio_solver" not in answer.sources[0].location
