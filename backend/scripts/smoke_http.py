"""Run the seeded sandbox flow through a running HTTP API with its configured model."""

import argparse
import json
from time import monotonic
from uuid import uuid4

import httpx


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:8765")
    args = parser.parse_args()
    prefix = "/api/v1/planner/sessions/" + str(uuid4())
    print("Session " + prefix.rsplit("/", 1)[-1], flush=True)
    with httpx.Client(base_url=args.base_url, timeout=120) as client:
        def call(method, path, payload=None):
            start = monotonic()
            response = client.request(method, prefix + path, json=payload)
            print(json.dumps({
                "path": path, "http_status": response.status_code,
                "seconds": round(monotonic() - start, 2),
            }), flush=True)
            response.raise_for_status()
            return response.json()

        call("POST", "/cashflow/analyze", {"persona_id": "tuan_kiet", "consent_granted": True})
        for text, query, expected_status, version in [
            ("Tôi muốn mua xe 45 củ trong 12 tháng", "", "READY", 1),
            ("Kéo dài mục tiêu mua xe thành 24 tháng", "", "PREVIEW", 1),
            ("Kéo dài mục tiêu mua xe thành 24 tháng", "?apply_changes=true", "READY", 2),
        ]:
            result = call("POST", "/plan/generate" + query, {"raw_text": text})
            assert result["status"] == expected_status, result
            assert sum(p["monthly_vnd"] for p in result["allocations_by_product"]) == result["planned_monthly_vnd"]
            assert result["planned_monthly_vnd"] <= result["budget_vnd"] <= result["safe_surplus_vnd"]
            state = call("GET", "/state")
            assert state["active_plan"]["version"] == version
            print(json.dumps({
                "status": result["status"], "version": version,
                "monthly_vnd": result["planned_monthly_vnd"],
                "explanation": result["ai_explanation"],
            }, ensure_ascii=False), flush=True)
        plan_id = result["plan_id"]
        draft = call("POST", f"/plan/{plan_id}/execution-draft")
        before = state["wallet_balance_vnd"]
        receipt = call("POST", f"/plan/{plan_id}/execute", {
            "draft_id": draft["draft_id"], "confirm": True,
        })
        retry = call("POST", f"/plan/{plan_id}/execute", {
            "draft_id": draft["draft_id"], "confirm": True,
        })
        assert receipt == retry
        state = call("GET", "/state")
        assert before - state["wallet_balance_vnd"] == draft["total_vnd"]
        assert state["active_plan"]["version"] == 2
        print(json.dumps({
            "result": "PASS", "execution": receipt["status"],
            "wallet_debit_vnd": before - state["wallet_balance_vnd"],
            "idempotent_retry": True,
        }), flush=True)


if __name__ == "__main__":
    main()
