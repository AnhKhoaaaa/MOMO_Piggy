"""Tests for inline urgent-expense handling inside the main Piggy chat (/plan/generate)."""
import json
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import pytest
from fastapi import Depends
from sqlalchemy.orm import Session

from app.api.routes.planner import get_agent
from app.database.session import get_db
from app.main import app
from app.services.agent_orchestrator import AgentOrchestrator
from app.services.cashflow_service import CashflowService
from app.services.execution_service import ExecutionService
from app.services.expense_chat import active_expense_summary
from app.services.expense_language import LanguageEvidence
from app.services.memory_store import PlannerMemoryStore
from app.services.portfolio_solver import PortfolioSolver
from app.services.sandbox_adapter import SandboxAdapter, planning_date, update_planning_config
from app.services.semantic_router import SemanticDecision

M = 1_000_000
SESSION = "expense-chat-test"
BASE = f"/api/v1/planner/sessions/{SESSION}"


@pytest.fixture
def chat_gateway():
    gateway = Mock()
    gateway.generate_structured = AsyncMock()
    gateway.generate_text = AsyncMock(return_value="should-not-be-called")

    def override(db=Depends(get_db)):
        return AgentOrchestrator(
            cashflow=CashflowService(db),
            solver=PortfolioSolver(),
            memory=PlannerMemoryStore(db),
            execution=ExecutionService(db),
            gateway=gateway,
            semantic_routing=True,
            semantic_contract_checks=False,
        )

    app.dependency_overrides[get_agent] = override
    yield gateway
    app.dependency_overrides.pop(get_agent, None)


@pytest.fixture
def configured_session(api_client, db_engine):
    today = planning_date()
    api_client.post(
        BASE + "/cashflow/analyze",
        json={
            "manual_cashflow": {
                "income_stable_vnd": 5 * M,
                "expense_fixed_vnd": 2 * M,
                "expense_var_avg_vnd": 2_500_000,
            }
        },
    ).raise_for_status()
    api_client.post(
        BASE + "/sandbox/transactions/simulate",
        json={"direction": "INFLOW", "amount_vnd": 4 * M},
    ).raise_for_status()
    with Session(db_engine) as db:
        adapter = SandboxAdapter(db)
        account = adapter.account(SESSION, "TUI_THAN_TAI")
        account.available_balance_vnd = 3 * M
        update_planning_config(db, SESSION, non_ef_ttt_vnd=M)
        db.commit()
    bill_id = "manual-" + uuid4().hex
    api_client.put(
        BASE + "/cashflow/schedule",
        json={
            "month": today.replace(day=1).isoformat(),
            "new_item_id": bill_id,
            "entry": {
                "kind": "BILL",
                "name": "Tiền học",
                "amount_vnd": 2 * M,
                "settled": False,
                "due_date": today.isoformat(),
            },
        },
    ).raise_for_status()
    plan = api_client.post(
        BASE + "/plan/solve",
        json={
            "skip_emergency_fund": True,
            "risk_level": 2,
            "goals": [
                {
                    "goal_id": "trip",
                    "title": "Du lịch",
                    "target_amount_vnd": 3 * M,
                    "horizon_months": 6,
                }
            ],
        },
    )
    assert plan.status_code == 200, plan.text
    return {"bill_id": bill_id, "plan_id": plan.json()["plan_id"], "today": today}


def _evidence(
    *,
    event: str = "PROPOSED",
    event_quote: str | None = None,
    amount_quote: str | None = None,
    date_quote: str | None = None,
    protected_quote: str | None = None,
    reserve_preference: str = "UNSPECIFIED",
    reserve_quote: str | None = None,
    matched_bill_ids: list[str] | None = None,
) -> LanguageEvidence:
    return LanguageEvidence(
        amount_quote=amount_quote,
        date_quote=date_quote,
        protected_quote=protected_quote,
        event=event,
        event_quote=event_quote,
        reserve_preference=reserve_preference,
        reserve_quote=reserve_quote,
        matched_bill_ids=matched_bill_ids or [],
    )


def send_chat(client, text: str, base: str = BASE):
    response = client.post(
        base + "/plan/generate",
        params={"apply_changes": False},
        json={"raw_text": text, "preview": True},
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_urgent_expense_chat_creates_case_and_preserves_plan(
    configured_session, api_client, chat_gateway
):
    chat_gateway.generate_structured.side_effect = [
        SemanticDecision(action="review_urgent_expense"),
        _evidence(
            event="PROPOSED",
            event_quote="cần 3 triệu",
            amount_quote="3 triệu",
            date_quote="Hôm nay",
            protected_quote="tiền học",
            matched_bill_ids=[configured_session["bill_id"]],
        ),
    ]

    result = send_chat(api_client, "Hôm nay mình cần 3 triệu sửa laptop, nhớ giữ tiền học nhé.")
    assert result["status"] == "PRODUCT_QA"
    assert result["trace"]["tools_used"] == ["review_urgent_expense"]
    case = result["expense_case"]
    assert case is not None
    assert case["revision"] == 1
    assert case["terms"]["amount_vnd"] == 3 * M
    assert case["terms"]["allow_reserve"] is False
    assert case["terms"]["calendar_reviewed"] is False
    assert case["terms"]["protected_bill_ids"] == [configured_session["bill_id"]]
    assert case["review"]["funding"]["status"] == "SHORTFALL"
    assert case["review"]["funding"]["from_wallet_vnd"] == 2 * M
    assert case["review"]["funding"]["schedule_events"][0]["status"] == "EXPECTED"
    assert case["review"]["alternatives"]["keep_reserve"]["missing_vnd"] == M
    assert case["review"]["alternatives"]["use_reserve"]["missing_vnd"] == 0
    assert "Tiền học" in result["ai_explanation"]
    chat_gateway.generate_text.assert_not_awaited()

    # Saved plan & balances are untouched; chat history retains expense_case for page reload.
    state = api_client.get(BASE + "/state").json()
    assert state["active_plan"]["plan_id"] == configured_session["plan_id"]
    assert state["wallet_balance_vnd"] == 4 * M
    chat = api_client.get(BASE + "/chat").json()
    last_assistant = next(m for m in reversed(chat["messages"]) if m["role"].upper() == "ASSISTANT")
    parsed = json.loads(last_assistant["content"])
    assert parsed["expense_case"]["case_id"] == case["case_id"]
    assert parsed["expense_case"]["revision"] == 1


def test_urgent_expense_chat_multi_turn_revision_and_confirm_clears_active_case(
    configured_session, api_client, chat_gateway, db_engine
):
    # Turn 1: create case (keep reserve by default)
    chat_gateway.generate_structured.side_effect = [
        SemanticDecision(action="review_urgent_expense"),
        _evidence(
            event="PROPOSED",
            event_quote="cần 3 triệu",
            amount_quote="3 triệu",
            date_quote="Hôm nay",
            protected_quote="tiền học",
            matched_bill_ids=[configured_session["bill_id"]],
        ),
        # Turn 2: allow reserve via chat
        SemanticDecision(action="review_urgent_expense"),
        _evidence(
            event="PROPOSED",
            event_quote="dùng quỹ dự phòng",
            reserve_preference="ALLOW",
            reserve_quote="dùng quỹ dự phòng cũng được",
        ),
        # Turn 3: change mind back to keep reserve
        SemanticDecision(action="review_urgent_expense"),
        _evidence(
            event="PROPOSED",
            event_quote="giữ nguyên quỹ",
            reserve_preference="FORBID",
            reserve_quote="giữ nguyên quỹ",
        ),
    ]

    first = send_chat(api_client, "Hôm nay cần 3 triệu sửa laptop, giữ tiền học.")
    case_id = first["expense_case"]["case_id"]
    assert first["expense_case"]["revision"] == 1
    assert first["expense_case"]["terms"]["allow_reserve"] is False

    second = send_chat(api_client, "Chỉ lần này dùng quỹ dự phòng cũng được.")
    assert second["expense_case"]["case_id"] == case_id
    assert second["expense_case"]["revision"] == 2
    assert second["expense_case"]["terms"]["allow_reserve"] is True
    assert second["expense_case"]["terms"]["amount_vnd"] == 3 * M
    assert second["expense_case"]["terms"]["protected_bill_ids"] == [configured_session["bill_id"]]

    # Verify Turn 2's SemanticRouter received compact active_expense_case without heavy nested payloads.
    turn2_router_call = chat_gateway.generate_structured.call_args_list[2]
    assert turn2_router_call.kwargs["response_model"] is SemanticDecision
    router_payload = json.loads(turn2_router_call.kwargs["prompt"])
    ctx = router_payload["context"]
    assert ctx["active_expense_case"]["case_id"] == case_id
    assert ctx["active_expense_case"]["allow_reserve"] is False
    assert all(
        "expense_case" not in (m.get("content") or "")
        for m in ctx["messages"]
    )

    third = send_chat(api_client, "Thôi giữ nguyên quỹ nhé.")
    assert third["expense_case"]["case_id"] == case_id
    assert third["expense_case"]["revision"] == 3
    assert third["expense_case"]["terms"]["allow_reserve"] is False

    # Review calendar & allow reserve on card, then confirm -> active_expense_case clears.
    updated = api_client.put(
        f"{BASE}/expense-cases/{case_id}",
        json={
            "expected_revision": 3,
            "terms": {
                **third["expense_case"]["terms"],
                "allow_reserve": True,
                "calendar_reviewed": True,
            },
        },
    )
    assert updated.status_code == 200, updated.text
    confirmed = api_client.post(
        f"{BASE}/expense-cases/{case_id}/confirm",
        json={"confirm": True, "expected_revision": 4},
    )
    assert confirmed.status_code == 200, confirmed.text
    with Session(db_engine) as db:
        assert active_expense_summary(db, SESSION) is None


def test_urgent_expense_chat_paid_story_does_not_open_case(
    configured_session, api_client, chat_gateway, db_engine
):
    chat_gateway.generate_structured.side_effect = [
        SemanticDecision(action="review_urgent_expense"),
        _evidence(
            event="PAID",
            event_quote="đã trả 3 triệu",
            amount_quote="3 triệu",
            date_quote="Hôm qua",
        ),
    ]
    result = send_chat(api_client, "Hôm qua mình đã trả 3 triệu sửa laptop rồi.")
    assert result["status"] == "PRODUCT_QA"
    assert result["expense_case"] is None
    assert "đã thanh toán" in result["ai_explanation"].casefold()
    with Session(db_engine) as db:
        assert active_expense_summary(db, SESSION) is None


def test_urgent_expense_chat_without_cashflow_requests_setup(api_client, chat_gateway):
    fresh_base = "/api/v1/planner/sessions/expense-chat-no-cf"
    chat_gateway.generate_structured.return_value = SemanticDecision(action="review_urgent_expense")
    result = send_chat(api_client, "Mai mình cần 3 triệu sửa laptop", base=fresh_base)
    assert result["status"] == "NEEDS_CLARIFICATION"
    assert "thu chi" in result["clarification_question"].casefold()


def test_urgent_expense_chat_missing_amount_asks_clarification(
    configured_session, api_client, chat_gateway
):
    chat_gateway.generate_structured.side_effect = [
        SemanticDecision(action="review_urgent_expense"),
        _evidence(event="PROPOSED", event_quote="cần sửa gấp", date_quote="Mai"),
    ]
    result = send_chat(api_client, "Mai mình cần sửa gấp laptop.")
    assert result["status"] == "NEEDS_CLARIFICATION"
    assert "bao nhiêu tiền" in result["clarification_question"].casefold()


def test_cancel_clears_active_expense_case(configured_session, api_client, chat_gateway, db_engine):
    chat_gateway.generate_structured.side_effect = [
        SemanticDecision(action="review_urgent_expense"),
        _evidence(event="PROPOSED", event_quote="cần 3 triệu", amount_quote="3 triệu", date_quote="Hôm nay"),
        SemanticDecision(action="cancel"),
    ]
    first = send_chat(api_client, "Hôm nay cần 3 triệu sửa laptop.")
    assert first["expense_case"] is not None
    with Session(db_engine) as db:
        assert active_expense_summary(db, SESSION) is not None

    cancelled = send_chat(api_client, "Thôi dừng nhé.")
    assert cancelled["status"] == "PRODUCT_QA"
    with Session(db_engine) as db:
        assert active_expense_summary(db, SESSION) is None


def test_urgent_expense_chat_stays_in_sync_with_ui_edits(
    configured_session, api_client, chat_gateway
):
    chat_gateway.generate_structured.side_effect = [
        SemanticDecision(action="review_urgent_expense"),
        _evidence(
            event="PROPOSED",
            event_quote="cần 3 triệu",
            amount_quote="3 triệu",
            date_quote="Hôm nay",
        ),
        SemanticDecision(action="review_urgent_expense"),
        _evidence(
            event="PROPOSED",
            event_quote="dùng quỹ",
            reserve_preference="ALLOW",
            reserve_quote="dùng quỹ",
        ),
    ]
    first = send_chat(api_client, "Hôm nay cần 3 triệu sửa laptop.")
    case_id = first["expense_case"]["case_id"]
    assert first["expense_case"]["revision"] == 1

    # User checks calendar on inline card (PUT -> revision 2)
    ui_put = api_client.put(
        f"{BASE}/expense-cases/{case_id}",
        json={
            "expected_revision": 1,
            "terms": {
                **first["expense_case"]["terms"],
                "calendar_reviewed": True,
                "protected_bill_ids": [configured_session["bill_id"]],
            },
        },
    )
    assert ui_put.status_code == 200, ui_put.text
    assert ui_put.json()["revision"] == 2

    # Next chat turn reads latest DB revision (2) and preserves UI choices while applying reserve toggle
    second = send_chat(api_client, "Dùng quỹ lần này cũng được.")
    assert second["expense_case"]["case_id"] == case_id
    assert second["expense_case"]["revision"] == 3
    assert second["expense_case"]["terms"]["allow_reserve"] is True
    assert second["expense_case"]["terms"]["calendar_reviewed"] is True
    assert second["expense_case"]["terms"]["protected_bill_ids"] == [configured_session["bill_id"]]
    assert second["expense_case"]["review"]["funding"]["status"] == "FEASIBLE"


def test_parenthetical_explicit_date_quote_parses_accurately():
    from datetime import date
    from app.services.expense_language import _quoted_day

    today = date(2026, 12, 2)
    assert _quoted_day("Ngày mai (03/12)", today) == date(2026, 12, 3)
    assert _quoted_day("hôm nay (02/12/2026)", today) == date(2026, 12, 2)
