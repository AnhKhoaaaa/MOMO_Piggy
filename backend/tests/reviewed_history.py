"""Complete the real classification step for tests that start at planning."""
from app.schemas.planner import CashflowCategoryReviewUpdate


def reviewed_history(client, path, **kwargs):
    configured = client.post(path, **kwargs)
    configured.raise_for_status()
    base = path.removesuffix("/cashflow/analyze")
    data = configured.json()
    while data.get("uncategorized_review_items"):
        for item in data["uncategorized_review_items"]:
            response = client.put(base + "/cashflow/review", json={
                "transaction_id": item["tx_id"], "category": "EXPENSE_OTHER",
            })
            data = response.raise_for_status().json()
    return configured


def review_service_history(service, sid, configured):
    while configured.uncategorized_review_items:
        for item in configured.uncategorized_review_items:
            configured = service.resolve_review_item(sid, CashflowCategoryReviewUpdate(
                transaction_id=item.tx_id, category="EXPENSE_OTHER"))
    return configured
