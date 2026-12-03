from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Account, LedgerEntry, Transaction
from app.services.errors import DomainValidationError
from app.services.sandbox_adapter import SandboxAdapter, planning_date, update_planning_config
from app.services.sandbox_service import SandboxService


M = 1_000_000
BASE = "/api/v1/planner/sessions/expense-hard"
URL = BASE + "/expense-cases"


@pytest.fixture
def wallet(api_client, db_engine):
    today = planning_date()
    api_client.post(BASE + "/cashflow/analyze", json={"manual_cashflow": {
        "income_stable_vnd":5*M,"expense_fixed_vnd":2*M,"expense_var_avg_vnd":2_500_000}}).raise_for_status()
    api_client.post(BASE + "/sandbox/transactions/simulate", json={"direction":"INFLOW","amount_vnd":4*M}).raise_for_status()
    with Session(db_engine) as db:
        adapter = SandboxAdapter(db)
        account = adapter.account("expense-hard","TUI_THAN_TAI")
        account.available_balance_vnd = 3*M
        update_planning_config(db,"expense-hard", non_ef_ttt_vnd=M)
        db.commit()
    api_client.put(BASE + "/cashflow/schedule", json={
        "month": today.replace(day=1).isoformat(),"new_item_id":"manual-"+uuid4().hex,
        "entry":{"kind":"BILL","name":"Tiền học","amount_vnd":2*M,"settled":False,
                 "due_date":today.isoformat()}}).raise_for_status()
    return {"due_date":today.isoformat(),"amount_vnd":3*M,"calendar_reviewed":True,"allow_reserve":True}


def create(client, fields):
    res = client.post(URL,json=fields)
    assert res.status_code == 200, res.text
    return res.json()


def confirm(client, view, **kwargs):
    payload = {"confirm":True,"expected_revision":view["revision"]} | kwargs
    return client.post(URL+"/"+view["case_id"]+"/confirm", json=payload)


def balances(engine):
    with Session(engine) as db:
        accounts = db.scalars(select(Account).where(Account.demo_session_id=="expense-hard")).all()
        return {a.account_type:a.available_balance_vnd for a in accounts}, db.scalar(select(func.count(Transaction.id))), db.scalar(select(func.count(LedgerEntry.id)))


def test_expense_restore_revision_refusal_and_isolation(wallet, api_client, db_engine):
    before = balances(db_engine)
    v = create(api_client,wallet)
    path = URL + "/" + v["case_id"]
    assert api_client.get(path).json() == v
    assert api_client.get(path.replace("expense-hard","another")).status_code == 404
    updated = api_client.put(path,json={"terms":wallet|{"allow_reserve":False},"expected_revision":1})
    assert updated.json()["review"]["funding"]["missing_vnd"] == M
    assert updated.json()["revision"] == 2
    assert confirm(api_client,v).status_code == 409
    assert confirm(api_client,updated.json()).status_code == 409
    assert confirm(api_client,updated.json(),confirm=1).status_code == 422
    assert balances(db_engine) == before


def test_expense_group_receipt_retry_and_one_off(wallet, api_client, db_engine):
    _, tx, entries = balances(db_engine)
    context = api_client.get(URL + "/context").json()
    assert context["wallet_vnd"] == 4 * M
    assert context["available_today_vnd"] == 2 * M
    v = create(api_client,wallet)
    assert v["review"]["funding"]["available_after_payment_vnd"] == 0
    assert v["review"]["funding"]["wallet_after_payment_vnd"] == 2 * M
    r = confirm(api_client,v)
    assert r.status_code == 200, r.text
    receipt = r.json()["receipt"]
    assert receipt["reserve_used_vnd"] == M and receipt["wallet_after_vnd"] == 2*M
    assert receipt["available_after_vnd"] == 0
    context = api_client.get(URL + "/context").json()
    assert context["wallet_vnd"] == 2 * M
    assert context["available_today_vnd"] == 0
    assert receipt["reserve_after_vnd"] == M and receipt["reserve_tx_id"] != receipt["expense_tx_id"]
    assert confirm(api_client,v).json() == r.json()
    after, tx2, entries2 = balances(db_engine)
    assert (after["TUI_THAN_TAI"],after["EWALLET"],tx2-tx,entries2-entries)==(2*M,2*M,2,4)
    cf = api_client.post(BASE+"/cashflow/refresh").json()
    assert cf["one_off_expense_vnd"] == 3*M and cf["emergency_fund"]["current_vnd"] == M
    assert api_client.get(URL+"/"+v["case_id"]).json()["receipt"] == receipt


def test_expense_atomic_rollback_after_first_leg(wallet,api_client,db_engine,monkeypatch):
    v = create(api_client,wallet)
    before = balances(db_engine)
    def fail(*args, **kwargs):
        raise DomainValidationError("Lỗi thử nghiệm sau chuyển nội bộ")
    monkeypatch.setattr(SandboxService,"simulate_transaction",fail)
    assert confirm(api_client,v).status_code == 422
    assert balances(db_engine) == before
    assert api_client.get(URL+"/"+v["case_id"]).json()["receipt"] is None


def test_expense_stale_balance_and_false_confirm(wallet,api_client,db_engine):
    from app.services.expense_chat import active_expense_summary

    v = create(api_client,wallet)
    with Session(db_engine) as db:
        update_planning_config(db, "expense-hard", active_expense_case_id=v["case_id"])
        db.commit()
    assert confirm(api_client,v,confirm=False).status_code == 422
    api_client.post(BASE+"/sandbox/transactions/simulate",json={"amount_vnd":100000,"direction":"OUTFLOW"}).raise_for_status()
    before = balances(db_engine)
    path = URL + "/" + v["case_id"]
    restored = api_client.get(path).raise_for_status().json()
    assert restored["requires_refresh"] is True
    assert restored["revision"] == v["revision"]
    assert restored["receipt"] is None
    with Session(db_engine) as db:
        summary = active_expense_summary(db, "expense-hard")
    assert summary["status"] == "STALE"
    assert summary["missing_vnd"] is None
    assert confirm(api_client,v).status_code == 409
    assert balances(db_engine) == before
    refreshed = api_client.put(path, json={"terms": wallet, "expected_revision": restored["revision"]}).raise_for_status().json()
    assert refreshed["requires_refresh"] is False
    assert refreshed["review"]["funding"]["wallet_capacity_vnd"] == 1_900_000
    assert api_client.get(path).json() == refreshed
    assert balances(db_engine) == before


def test_schedule_transactions_reconcile_once_and_keep_the_unpaid_amount_out_of_spendable_wallet(wallet, api_client, db_engine):
    original = create(api_client, {"amount_vnd": 3*M, "due_date": wallet["due_date"], "allow_reserve": True})
    assert original["review"]["funding"]["status"] == "FEASIBLE"
    bill_id = original["review"]["funding"]["bills"][0]["id"]
    today = planning_date()
    month = today.replace(day=1).isoformat()
    updated = api_client.put(BASE + "/cashflow/schedule", json={
        "month": month, "item_id": bill_id,
        "entry": {"kind": "BILL", "name": "Tiền học", "amount_vnd": 2*M, "due_date": today.isoformat(),
                  "settled": True},
    }).raise_for_status().json()
    assert next(item for item in updated["schedule"]["items"] if item["id"] == bill_id)["settled"] is False
    assert api_client.get(URL + "/context").json()["available_today_vnd"] == 2*M

    before = balances(db_engine)
    first = api_client.post(BASE + "/cashflow/schedule/record", json={"month": month, "item_id": bill_id}).raise_for_status().json()
    second = api_client.post(BASE + "/cashflow/schedule/record", json={"month": month, "item_id": bill_id}).raise_for_status().json()
    assert first["schedule"] == second["schedule"]
    assert next(item for item in first["schedule"]["items"] if item["id"] == bill_id)["settled_on"] == today.isoformat()
    after = balances(db_engine)
    assert after[0]["EWALLET"] == 2*M
    assert after[1] == before[1] + 1
    context = api_client.get(URL + "/context").json()
    assert context["available_today_vnd"] == 2*M
    assert next(event for event in context["schedule_events"] if event["id"] == bill_id)["status"] == "POSTED"
    assert api_client.get(URL + "/" + original["case_id"]).json()["requires_refresh"] is True

    payroll_id = "manual-" + uuid4().hex
    api_client.put(BASE + "/cashflow/schedule", json={
        "month": month, "new_item_id": payroll_id,
        "entry": {"kind": "PAYDAY", "name": "Lương", "amount_vnd": 8*M, "due_date": today.isoformat()},
    }).raise_for_status()
    assert api_client.get(URL + "/context").json()["wallet_vnd"] == 2*M
    api_client.post(BASE + "/cashflow/schedule/record", json={"month": month, "item_id": payroll_id}).raise_for_status()
    context = api_client.get(URL + "/context").json()
    assert context["wallet_vnd"] == 10*M
    assert next(event for event in context["schedule_events"] if event["id"] == payroll_id)["status"] == "POSTED"


def test_opening_next_period_preserves_unpaid_bills_without_posting_income_or_expenses(wallet, api_client, db_engine):
    plan = api_client.post(BASE + "/plan/solve", json={"skip_emergency_fund": True, "goals": [{
        "goal_id": "goal", "title": "Mục tiêu", "target_amount_vnd": 3*M, "horizon_months": 6,
    }]}).raise_for_status().json()
    route = BASE + "/plan/" + plan["plan_id"]
    draft = api_client.post(route + "/execution-draft").raise_for_status().json()
    api_client.post(route + "/execute", json={"draft_id": draft["draft_id"], "confirm": True}).raise_for_status()
    before = balances(db_engine)
    opening = api_client.post(BASE + "/sandbox/advance-period?settle_regular=false").raise_for_status().json()
    assert opening["credited_vnd"] == 0 and opening["movements"] == []
    assert opening["new_wallet_balance_vnd"] == before[0]["EWALLET"]
    assert balances(db_engine) == before
    context = api_client.get(URL + "/context").raise_for_status().json()
    assert context["today"] == opening["simulated_month"]
    assert [(event["kind"], event["amount_vnd"], event["status"]) for event in context["schedule_events"]] == [
        ("BILL", 2*M, "OVERDUE"),
    ]


@pytest.mark.parametrize("bill", [0, 6_500_000])
def test_24m_expense_uses_spendable_wallet_after_bills(api_client, db_engine, bill):
    today = planning_date()
    api_client.post(BASE + "/cashflow/analyze", json={"manual_cashflow": {
        "income_stable_vnd": 26*M, "expense_fixed_vnd": 9*M, "expense_var_avg_vnd": 6*M,
    }}).raise_for_status()
    with Session(db_engine) as db:
        adapter = SandboxAdapter(db)
        adapter.account("expense-hard", "EWALLET").available_balance_vnd = 20*M
        adapter.account("expense-hard", "TUI_THAN_TAI").available_balance_vnd = 8*M
        db.commit()
    if bill:
        api_client.put(BASE + "/cashflow/schedule", json={
            "month": today.replace(day=1).isoformat(), "new_item_id": "manual-" + uuid4().hex,
            "entry": {"kind": "BILL", "name": "Tiền nhà", "amount_vnd": bill, "settled": False,
                      "due_date": today.isoformat()},
        }).raise_for_status()
    api_client.post(BASE + "/plan/solve", json={"skip_emergency_fund": True, "goals": [{
        "goal_id": "goal", "title": "Mục tiêu", "target_amount_vnd": 45*M, "horizon_months": 10,
    }]}).raise_for_status()
    terms = {"amount_vnd": 24*M, "due_date": today.isoformat(), "calendar_reviewed": True, "allow_reserve": True}
    case = create(api_client, terms)
    funding = case["review"]["funding"]
    assert case["review"]["current_commitment_gap_vnd"] == 4_500_000
    assert funding["from_wallet_vnd"] == 20*M - bill
    if bill:
        assert funding["status"] == "SHORTFALL"
        assert funding["from_reserve_vnd"] == 8*M and funding["missing_vnd"] == 2_500_000
        before = balances(db_engine)
        assert confirm(api_client, case).status_code == 409
        assert balances(db_engine) == before
    else:
        assert funding["status"] == "FEASIBLE" and funding["from_reserve_vnd"] == 4*M
        protected = create(api_client, terms | {"keep_current_contributions": True})
        assert protected["review"]["funding"]["status"] == "NEEDS_INPUT"
        receipt = confirm(api_client, case).raise_for_status().json()["receipt"]
        assert receipt["wallet_after_vnd"] == 0 and receipt["reserve_after_vnd"] == 4*M


@pytest.mark.parametrize("rent_day", [5, 15])
def test_24m_opening_balance_with_payday_and_dated_bills(api_client, db_engine, rent_day):
    api_client.post(BASE + "/cashflow/analyze", json={"manual_cashflow": {
        "income_stable_vnd": 12*M, "expense_fixed_vnd": 7*M, "expense_var_avg_vnd": 0,
    }}).raise_for_status()
    with Session(db_engine) as db:
        adapter = SandboxAdapter(db)
        adapter.account("expense-hard", "EWALLET").available_balance_vnd = 20*M
        adapter.account("expense-hard", "TUI_THAN_TAI").available_balance_vnd = 8*M
        update_planning_config(db, "expense-hard", simulated_period=2, simulated_month_offset=1, cashflow_simulated_day=1)
        db.commit()
    date_prefix = api_client.get(URL + "/context").json()["today"][:8]
    month = date_prefix + "01"
    schedule_ids = {}
    for name, day, kind, amount in (
        ("Lương", 10, "PAYDAY", 12*M),
        ("Tiền nhà", rent_day, "BILL", 6_500_000),
        ("Tiền điện", 20, "BILL", 450_000),
    ):
        item_id = "manual-" + uuid4().hex
        schedule_ids[name] = item_id
        api_client.put(BASE + "/cashflow/schedule", json={
            "month": month, "new_item_id": item_id,
            "entry": {"kind": kind, "name": name, "amount_vnd": amount, "due_date": f"{date_prefix}{day:02d}"},
        }).raise_for_status()

    original = balances(db_engine)
    case = create(api_client, {"amount_vnd": 24*M, "due_date": month, "allow_reserve": True})
    funding = case["review"]["funding"]
    assert {event["status"] for event in funding["schedule_events"]} == {"EXPECTED"}
    assert balances(db_engine) == original
    response = confirm(api_client, case)
    if rent_day == 5:
        assert (funding["from_wallet_vnd"], funding["from_reserve_vnd"], funding["missing_vnd"]) == (
            13_500_000, 8*M, 2_500_000,
        )
        assert response.status_code == 409
        assert balances(db_engine) == original
        return

    assert funding["depends_on_expected_income"] is True
    assert (funding["from_wallet_vnd"], funding["from_reserve_vnd"], funding["missing_vnd"]) == (20*M, 4*M, 0)
    receipt = response.raise_for_status().json()["receipt"]
    assert (receipt["wallet_after_vnd"], receipt["reserve_after_vnd"]) == (0, 4*M)
    for name in ("Lương", "Tiền nhà", "Tiền điện"):
        api_client.post(BASE + "/cashflow/schedule/record", json={
            "month": month, "item_id": schedule_ids[name],
        }).raise_for_status()
    after = api_client.get(URL + "/context").raise_for_status().json()
    assert after["today"] == date_prefix + "20"
    assert after["wallet_vnd"] == 5_050_000
    assert after["available_today_vnd"] == 5_050_000
    assert {event["status"] for event in after["schedule_events"]} == {"POSTED"}


def test_expense_concurrent_double_submit(wallet,api_client,db_engine):
    v = create(api_client,wallet)
    _,tx,_ = balances(db_engine)
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(lambda _:confirm(api_client,v), range(2)))
    assert all(r.status_code == 200 for r in responses)
    assert responses[0].json()["receipt"] == responses[1].json()["receipt"]
    assert balances(db_engine)[1] == tx+2


def test_expense_real_plan_shared_budget(wallet,api_client,db_engine):
    plan = api_client.post(BASE+"/plan/solve",json={"skip_emergency_fund":True,"risk_level":2,"goals":[{
        "goal_id":"trip","title":"Du lịch","target_amount_vnd":3*M,"horizon_months":6}]})
    assert plan.status_code == 200,plan.text
    v = create(api_client,wallet|{"flexible_goal_id":"trip"})
    r = v["review"]
    assert r["reserve_vnd"] == 2*M
    assert r["recovery"]["budget_vnd"] == 500000
    a,b = r["recovery"]["keep"],r["recovery"]["refill_first"]
    assert a["goals"][0]["contributed_vnd"] > b["goals"][0]["contributed_vnd"]
    assert a["outstanding_vnd"] > b["outstanding_vnd"]
    assert a["goals"][0]["completion_period"] < b["goals"][0]["completion_period"]
    assert r["current_commitment_gap_vnd"] == plan.json()["planned_monthly_vnd"]
    assert r["current_committed_vnd"] > 0
    blocked = create(api_client,wallet|{"keep_current_contributions":True})
    assert blocked["review"]["funding"]["status"] == "NEEDS_INPUT"
    assert confirm(api_client,blocked).status_code == 409
    assert api_client.post(URL,json=wallet|{"flexible_goal_id":"foreign"}).status_code == 422


def test_expense_does_not_require_calendar_checkbox_and_rejects_invalid_inputs(wallet,api_client):
    v = create(api_client,wallet|{"calendar_reviewed":False})
    assert v["review"]["funding"]["status"] == "FEASIBLE"
    future = create(api_client,wallet|{"due_date":"2099-01-01"})
    assert future["review"]["funding"]["status"] == "NEEDS_INPUT"
    for val in (True,0, -1, "3000", 2**53):
        assert api_client.post(URL,json=wallet|{"amount_vnd":val}).status_code == 422


def test_live_refill_only_counts_committed_reserve_principal_once(wallet,api_client):
    v = create(api_client,wallet)
    confirm(api_client,v).raise_for_status()
    api_client.post(BASE+"/cashflow/analyze",json={"manual_cashflow":{
        "income_stable_vnd":20*M, "expense_fixed_vnd":4*M, "expense_var_avg_vnd":2*M}}).raise_for_status()
    api_client.post(BASE+"/sandbox/transactions/simulate",json={"direction":"INFLOW","amount_vnd":20*M}).raise_for_status()
    plan = api_client.post(BASE+"/plan/solve",json={"risk_level":2, "goals":[{
        "goal_id":"trip","title":"Du lịch","target_amount_vnd":6*M,"horizon_months":12}]}).json()
    allocated = next(g["planned_monthly_vnd"] for g in plan["goal_allocations"] if g["goal_id"]=="__emergency_fund__")
    assert allocated > 0
    path = URL+"/"+v["case_id"]
    before = api_client.get(path+"/recovery")
    before.raise_for_status()
    assert api_client.get(path).json()["actually_refilled_vnd"] == 0
    plan_path = BASE+"/plan/"+plan["plan_id"]
    draft = api_client.post(plan_path+"/execution-draft")
    draft.raise_for_status()
    payload = {"draft_id":draft.json()["draft_id"],"confirm":True}
    response = api_client.post(plan_path+"/execute",json=payload)
    response.raise_for_status()
    api_client.post(plan_path+"/execute",json=payload).raise_for_status()
    assert api_client.get(path).json()["actually_refilled_vnd"] == min(M,allocated)
    forecast = api_client.get(path+"/recovery").json()["keep"]
    assert forecast["refill_vnd"] + forecast["outstanding_vnd"] == M-min(M,allocated)


def test_two_incidents_share_one_recovery_budget(wallet,api_client):
    first = create(api_client,wallet)
    confirm(api_client,first).raise_for_status()
    second = create(api_client,wallet|{"amount_vnd":500000})
    r = second["review"]
    assert r["earlier_refill_vnd"] == M
    assert r["funding"]["from_reserve_vnd"] == 500000
    assert r["recovery"]["keep"]["refill_vnd"] == M
    assert r["recovery"]["keep"]["outstanding_vnd"] == 500000


def test_deleted_protected_bill_requires_review(wallet,api_client):
    v = create(api_client,wallet)
    bill = v["review"]["funding"]["bills"][0]["id"]
    protected = create(api_client,wallet|{"protected_bill_ids":[bill]})
    api_client.put(BASE+"/cashflow/schedule",json={
        "month":planning_date().replace(day=1).isoformat(),"item_id":bill,"entry":None}).raise_for_status()
    assert confirm(api_client,protected).status_code == 409
    rebuilt = create(api_client,wallet|{"protected_bill_ids":[bill]})
    assert rebuilt["review"]["funding"]["status"]=="NEEDS_INPUT"

def test_revoke_blocks_statement_preview_even_after_switch_to_manual(api_client):
    api_client.post(BASE + "/cashflow/analyze", json={"consent_granted": True}).raise_for_status()
    saved = create(api_client, {"amount_vnd": M, "due_date": planning_date().isoformat()})
    path = URL + "/" + saved["case_id"]
    api_client.delete(BASE + "/cashflow/consent").raise_for_status()
    assert api_client.get(path).status_code == 409
    api_client.post(BASE + "/cashflow/analyze", json={"manual_cashflow": {
        "income_stable_vnd": 5*M, "expense_fixed_vnd": M, "expense_var_avg_vnd": M}}).raise_for_status()
    assert api_client.get(path).status_code == 409
    manual = create(api_client, {"amount_vnd": M, "due_date": planning_date().isoformat()})
    assert api_client.get(URL + "/" + manual["case_id"]).status_code == 200


def test_expense_context_alternatives_and_risk_lock_warning(wallet, api_client, db_engine):
    # Ensure EF target is met initially (6M target, 6M reserve) so a risky fund plan can be saved,
    # then a reserve draw below EF target must trigger risk_lock_warning.
    with Session(db_engine) as db:
        adapter = SandboxAdapter(db)
        account = adapter.account("expense-hard", "TUI_THAN_TAI")
        account.available_balance_vnd = 7 * M  # 6M reserve + 1M non_ef_ttt
        db.commit()
    api_client.post(BASE + "/cashflow/analyze", json={"manual_cashflow": {
        "income_stable_vnd": 20 * M, "expense_fixed_vnd": 2 * M, "expense_var_avg_vnd": 4 * M,
    }}).raise_for_status()
    plan = api_client.post(BASE + "/plan/solve", json={
        "risk_level": 4,
        "goals": [{"goal_id": "house", "title": "Mua nhà", "target_amount_vnd": 400 * M, "horizon_months": 60}],
    })
    assert plan.status_code == 200, plan.text
    assert plan.json()["effective_risk_level"] >= 3

    ctx = api_client.get(URL + "/context")
    assert ctx.status_code == 200, ctx.text
    ctx_body = ctx.json()
    assert ctx_body["wallet_vnd"] == 4 * M
    assert ctx_body["reserve_vnd"] == 6 * M
    assert ctx_body["ef_target_vnd"] == 6 * M
    assert len(ctx_body["bills"]) == 1 and ctx_body["bills"][0]["name"] == "Tiền học"
    assert len(ctx_body["goals"]) == 1 and ctx_body["goals"][0]["goal_id"] == "house"

    view = create(api_client, wallet)
    review = view["review"]
    assert review["triggers_risk_lock"] is True
    assert review["risk_lock_warning"] and "khóa" in review["risk_lock_warning"].casefold()
    assert review["grounded_summary"] and "3.000.000 VND" in review["grounded_summary"]
    alts = review["alternatives"]
    assert alts["keep_reserve"]["missing_vnd"] == M and alts["keep_reserve"]["triggers_risk_lock"] is False
    assert alts["use_reserve"]["missing_vnd"] == 0 and alts["use_reserve"]["from_reserve_vnd"] == M
    assert alts["use_reserve"]["triggers_risk_lock"] is True


def test_unreviewed_expense_does_not_report_certainty(wallet, api_client):
    view = create(api_client, wallet | {"amount_vnd": M, "protected_bill_ids": ["missing-bill"]})
    funding = view["review"]["funding"]
    assert funding["status"] == "NEEDS_INPUT"
    assert funding["available_after_payment_vnd"] is None
    assert "cần thêm dữ liệu" in view["review"]["grounded_summary"]
    assert confirm(api_client, view).status_code == 409
