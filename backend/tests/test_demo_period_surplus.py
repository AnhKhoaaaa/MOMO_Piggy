import pytest
from app.services.period_surplus import split_evenly

BASE = "/api/v1/planner/sessions/surplus-test"
GOALS = [
    {"goal_id": "jp", "title": "Đi Nhật", "target_amount_vnd": 24_000_000, "horizon_months": 12, "priority": "HIGH"},
    {"goal_id": "house", "title": "Mua nhà", "target_amount_vnd": 400_000_000, "horizon_months": 60},
]


def setup(client):
    return client.post(BASE + "/cashflow/analyze", json={"persona_id": "tuan_kiet",
        "consent_granted": True}).raise_for_status().json()


def review(client, rows):
    for item in rows:
        result = client.put(BASE + "/cashflow/review", json={"transaction_id": item["tx_id"],
            "category": "EXPENSE_OTHER"}).raise_for_status().json()
    return result


def test_both_entry_points_require_every_review(api_client):
    items = setup(api_client)["uncategorized_review_items"]
    assert len(items) == 2
    for item in items:
        assert api_client.post(BASE + "/plan/solve", json={"goals": GOALS, "risk_level": 3}).status_code == 409
        assert api_client.post(BASE + "/plan/generate", json={"raw_text": "Lập kế hoạch"}).status_code == 409
        for feature in ["roadmap", "optimize"]:
            assert api_client.post(BASE + "/plan/" + feature, json={"goal": GOALS[0], "risk_level": 3}).status_code == 409
        review(api_client, [item])
    api_client.post(BASE + "/plan/solve", json={"goals": GOALS, "risk_level": 3}).raise_for_status()


@pytest.mark.parametrize("mode", ["reserve", "accelerate"])
def test_surplus_draft_is_exactly_once_and_period_scoped(api_client, mode):
    cash = review(api_client, setup(api_client)["uncategorized_review_items"])
    plan = api_client.post(BASE + "/plan/solve", json={"goals": GOALS, "risk_level": 3}).raise_for_status().json()
    plan_path = BASE + "/plan/" + plan["plan_id"]
    extra = cash["period_budget_vnd"] - plan["planned_monthly_vnd"]
    assert extra > 0
    params = {} if mode == "reserve" else {"surplus_mode": mode}
    draft = api_client.post(plan_path + "/execution-draft", params=params).raise_for_status().json()
    extras = {e["goal_id"]: e["amount_vnd"] for e in draft["extra_allocations"]}
    expected = {"__emergency_fund__": extra} if mode == "reserve" else {"house": (extra + 1)//2, "jp": extra//2}
    assert extras == expected
    confirm = {"draft_id": draft["draft_id"], "confirm": True}
    receipt = api_client.post(plan_path + "/execute", json=confirm).raise_for_status().json()
    assert api_client.post(plan_path + "/execute", json=confirm).json() == receipt
    assert receipt["debited_wallet_vnd"] == cash["period_budget_vnd"]
    state = api_client.get(BASE + "/state").json()
    base_amounts = {a["goal_id"]: a["planned_monthly_vnd"] for a in plan["goal_allocations"]}
    for g in state["goal_progress"]:
        assert g["contributed_vnd"] == base_amounts[g["goal_id"]] + extras.get(g["goal_id"], 0)
        assert g["contributed_vnd"] == sum(b["balance_vnd"] for b in g["buckets"])
    advance = api_client.post(BASE + "/sandbox/advance-period").raise_for_status().json()
    flow = advance["movements"]
    assert [m["direction"] for m in flow] == ["INFLOW", "OUTFLOW", "OUTFLOW"]
    assert advance["new_wallet_balance_vnd"] == receipt["new_wallet_balance_vnd"] + flow[0]["amount_vnd"] - sum(x["amount_vnd"] for x in flow[1:])
    assert api_client.post(BASE + "/sandbox/advance-period").status_code == 409
    shock = api_client.post(BASE + "/sandbox/transactions/simulate", json={
        "direction": "OUTFLOW", "amount_vnd": 5_000_000, "one_off": True, "memo": "Sửa xe"}).raise_for_status().json()
    proposal = shock["installment_proposal"]
    second_path = BASE + "/plan/" + advance["new_plan_id"]
    second = api_client.post(second_path + "/execution-draft", params={"proposal_id": proposal["proposal_id"]}).raise_for_status().json()
    assert second["extra_allocations"] == []
    assert second["total_vnd"] == cash["period_budget_vnd"] - 5_000_000
    api_client.post(second_path + "/execute", json={"draft_id": second["draft_id"], "confirm": True}).raise_for_status()
    assert api_client.get(BASE + "/state").json()["executed_periods"] == 2


def test_odd_dong_and_near_completion():
    assert split_evenly(11, {"a": 1, "b": 10, "c": 10}) == {"a": 1, "b": 5, "c": 5}
    assert split_evenly(5, {"b": 10, "a": 10}) == {"a": 3, "b": 2}


def test_new_goal_recalculates_remainder_before_money_moves(api_client, db):
    cash = review(api_client, setup(api_client)["uncategorized_review_items"])
    from app.services.sandbox_adapter import SandboxAdapter
    SandboxAdapter(db).account("surplus-test", "TUI_THAN_TAI").available_balance_vnd = 45_000_000
    db.commit()
    solve = BASE + "/plan/solve"
    original = api_client.post(solve, json={"goals": GOALS, "risk_level": 3}).raise_for_status().json()
    wallet = api_client.get(BASE + "/state").json()["wallet_balance_vnd"]
    tuition = {"goal_id": "tuition", "title": "Học phí", "target_amount_vnd": 12_000_000, "horizon_months": 12}
    update = {"goals": [*GOALS, tuition], "risk_level": 3, "expected_active_plan_id": original["plan_id"]}
    preview = api_client.post(solve, json={**update, "preview": True}).raise_for_status().json()
    assert api_client.get(BASE + "/state").json()["active_plan"]["plan_id"] == original["plan_id"]
    saved = api_client.post(solve, json=update).raise_for_status().json()
    assert saved["planned_monthly_vnd"] == preview["planned_monthly_vnd"] == 8_250_000
    assert api_client.post(BASE + "/plan/" + original["plan_id"] + "/execution-draft").status_code == 409
    path = BASE + "/plan/" + saved["plan_id"]
    draft = api_client.post(path + "/execution-draft").raise_for_status().json()
    assert draft["extra_allocations"] == [{
        "goal_id": "__emergency_fund__", "title": "Quỹ khẩn cấp",
        "amount_vnd": cash["period_budget_vnd"] - saved["planned_monthly_vnd"],
    }]
    assert api_client.get(BASE + "/state").json()["wallet_balance_vnd"] == wallet
    api_client.post(path + "/execute", json={"confirm": True, "draft_id": draft["draft_id"]}).raise_for_status()
    state = api_client.get(BASE + "/state").json()
    assert state["wallet_balance_vnd"] == wallet - draft["total_vnd"]
    assert {g["goal_id"]: g["contributed_vnd"] for g in state["goal_progress"]} == {
        "jp": 1_950_000, "house": 5_300_000, "tuition": 1_000_000,
    }


def test_user_opt_out_leaves_excess_in_wallet(api_client):
    review(api_client, setup(api_client)["uncategorized_review_items"])
    plan = api_client.post(BASE + "/plan/solve", json={
        "goals": GOALS, "risk_level": 3, "skip_emergency_fund": True,
    }).raise_for_status().json()
    draft = api_client.post(BASE + "/plan/" + plan["plan_id"] + "/execution-draft").raise_for_status().json()
    assert draft["extra_allocations"] == []
    assert draft["total_vnd"] == plan["planned_monthly_vnd"]
