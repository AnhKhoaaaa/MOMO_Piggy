"""Core automated tests for Piggy FastAPI health and policy configuration."""
from typing import get_args

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.main import app
from app.schemas.planner import ProductId
from app.services.policy_loader import PlannerPolicy, load_policy


def test_health_endpoint() -> None:
    """Verify FastAPI service starts and responds on /health."""
    client = TestClient(app)
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "service": "piggy-backend"}


def test_policy_config_integrity() -> None:
    """Verify policy_config.yaml contains required products, minimums, and matrix."""
    policy = load_policy()
    assert set(policy.products) == set(get_args(ProductId))
    assert all(product.min_order_vnd > 0 for product in policy.products.values())
    assert policy.allocation_matrix.lt_12m.default.get("QUY_CO_PHIEU", 0) == 0
    assert policy.allocation_matrix.m12_to_35m.default.get("QUY_CO_PHIEU", 0) == 0


@pytest.mark.parametrize(
    ("weights", "message"),
    [
        ({"TUI_THAN_TAI": 0.5}, "Allocation weights must sum to 1"),
        ({"QUY_CO_PHIEU": 1.0}, "Goals under 36 months"),
        ({"UNKNOWN_PRODUCT": 1.0}, "UNKNOWN_PRODUCT"),
    ],
)
def test_policy_rejects_invalid_allocation(weights, message):
    config = load_policy().model_dump()
    config["allocation_matrix"]["lt_12m"]["default"] = weights
    with pytest.raises(ValidationError, match=message):
        PlannerPolicy.model_validate(config)
