"""Core automated tests for Piggy FastAPI health and policy configuration."""
from pathlib import Path

import yaml
from fastapi.testclient import TestClient

from app.main import app
from app.schemas.planner import ProductId

REPO_ROOT = Path(__file__).resolve().parents[2]
POLICY_CONFIG_PATH = REPO_ROOT / "data" / "policy_config.yaml"


def test_health_endpoint() -> None:
    """Verify FastAPI service starts and responds on /health."""
    client = TestClient(app)
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "service": "piggy-backend"}


def test_policy_config_integrity() -> None:
    """Verify policy_config.yaml contains required products, minimums, and matrix."""
    assert POLICY_CONFIG_PATH.exists(), f"Missing {POLICY_CONFIG_PATH}"
    policy = yaml.safe_load(POLICY_CONFIG_PATH.read_text(encoding="utf-8"))

    expected_products = {item.value for item in ProductId}
    products = policy.get("products", {})
    assert expected_products == products.keys()

    for product_id, cfg in products.items():
        assert cfg["min_order_vnd"] > 0, f"{product_id} must define positive min_order_vnd"
        assert "annual_return" in cfg
        assert "max_drawdown_12m" in cfg

    matrix = policy.get("allocation_matrix", {})
    assert {"lt_12m", "m12_to_35m", "m36_to_60m", "gt_60m"}.issubset(matrix.keys())
    for risk_groups in matrix.values():
        for weights in risk_groups.values():
            assert weights.keys() <= expected_products
    # Short-term goals (< 3 years) must never allocate to equity funds.
    assert "QUY_CO_PHIEU" not in matrix["lt_12m"]["default"]
    assert "QUY_CO_PHIEU" not in matrix["m12_to_35m"]["default"]
