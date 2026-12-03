from decimal import Decimal
import pytest

from app.services.portfolio_solver import future_value
from reviewed_history import reviewed_history


@pytest.mark.parametrize("zero_rate", [False, True])
@pytest.mark.parametrize("target,months,shock", [(12_000_000,12,9_900_000),(12_000_000,1,9_900_000)])
def test_shortfall_catchup_and_last_installment(api_client, db, target, months, shock, zero_rate):
    base = "/api/v1/planner/sessions/impact"
    reviewed_history(api_client, base + "/cashflow/analyze",
        json={"persona_id": "tuan_kiet", "consent_granted": True})
    plan = api_client.post(base + "/plan/solve", json={"goals": [{
        "goal_id": "tuition", "title": "Học phí", "target_amount_vnd": target,
        "horizon_months": months}], "risk_level": 1, "skip_emergency_fund": True}).raise_for_status().json()
    if zero_rate:
        from app.models import FinancialPlan
        record = db.get(FinancialPlan, plan["plan_id"])
        value = dict(record.simulation_json)
        value["goal_projections"] = [{**g, "annual_rate": "0"} for g in value["goal_projections"]]
        record.simulation_json = value
        db.commit()
        plan["goal_projections"] = value["goal_projections"]
    response = api_client.post(base + "/sandbox/transactions/simulate", json={
        "direction": "OUTFLOW", "amount_vnd": shock, "one_off": True, "memo": "Sửa xe"})
    assert response.status_code == 200, response.text
    tx = response.json()
    proposal = tx["installment_proposal"]
    impact = proposal["long_term_impacts"][0]
    assert impact["status"] == "SHORTFALL"
    assert impact["shortfall_vnd"] > 0
    projection = plan["goal_projections"][0]
    rate = Decimal(projection["annual_rate"])
    current = next(c["proposed_vnd"] for c in proposal["changes"] if c["goal_id"] == "tuition")
    if months > 1:
        required = impact["catch_up_monthly_vnd"]
        assert required > projection["monthly_vnd"]
        final = future_value(current, required, rate, months-1)
        assert final >= target
        assert future_value(current, required-100_000, rate, months-1) < target
    else:
        assert impact["catch_up_monthly_vnd"] is None
    before = api_client.get(base + "/state").json()
    answer = api_client.post(base + "/plan/generate", json={"raw_text":
        "Vì sao giảm góp tháng này mà kế hoạch vẫn giữ nguyên, có ảnh hưởng đến dài hạn không?"}).raise_for_status().json()
    assert answer["trace"]["tools_used"] == ["assess_installment_impact"]
    assert "thiếu" in answer["ai_explanation"]
    assert api_client.get(base + "/state").json() == before


def test_slack_absorbs_reduction_and_posted_period_not_counted_twice(api_client):
    base = "/api/v1/planner/sessions/impact-slack"
    cash = reviewed_history(api_client, base + "/cashflow/analyze",
        json={"persona_id": "tuan_kiet", "consent_granted": True}).json()
    plan = api_client.post(base + "/plan/solve", json={"goals": [
        {"goal_id":"jp","title":"Đi Nhật","target_amount_vnd":24_000_000,"horizon_months":12,"priority":"HIGH"},
        {"goal_id":"house","title":"Mua nhà","target_amount_vnd":400_000_000,"horizon_months":60}], "risk_level":3, "skip_emergency_fund":True}).json()
    path = base + "/plan/" + plan["plan_id"]
    draft = api_client.post(path + "/execution-draft").json()
    api_client.post(path + "/execute", json={"draft_id": draft["draft_id"], "confirm":True}).raise_for_status()
    shift = api_client.post(base + "/sandbox/advance-period").raise_for_status().json()
    tx = api_client.post(base + "/sandbox/transactions/simulate", json={
        "direction":"OUTFLOW","amount_vnd":5_000_000,"one_off":True,"memo":"Sửa xe"}).raise_for_status().json()
    proposal = tx["installment_proposal"]
    house = next(i for i in proposal["long_term_impacts"] if i["goal_id"]=="house")
    assert house["expected_after_vnd"] < house["expected_before_vnd"]
    assert house["status"] == "ON_TRACK"
    assert house["catch_up_monthly_vnd"] is None
    path = base + "/plan/" + shift["new_plan_id"]
    draft = api_client.post(path + "/execution-draft", params={"proposal_id":proposal["proposal_id"]}).raise_for_status().json()
    api_client.post(path + "/execute", json={"draft_id":draft["draft_id"],"confirm":True}).raise_for_status()
    answer = api_client.post(base + "/plan/generate", json={"raw_text":"Giảm góp kỳ này ảnh hưởng dài hạn thế nào?"}).raise_for_status().json()
    assert f'{house["expected_after_vnd"]:,}'.replace(",",".") in answer["ai_explanation"]

    api_client.post(base + "/sandbox/advance-period").raise_for_status()
    continued = api_client.post(base + "/plan/generate", json={
        "raw_text": "Việc giảm góp tháng trước ảnh hưởng dài hạn ra sao, có cần góp bù không?"}).raise_for_status().json()
    assert continued["trace"]["tools_used"] == ["assess_installment_impact"]
    assert "dự kiến đến hạn" in continued["ai_explanation"]
