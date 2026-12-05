"""Load and validate the planner policy shared by the Solver and Agent."""

from math import isclose
from os import environ
from pathlib import Path
from typing import Self

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.schemas.planner import (
    AnnualReturn,
    Drawdown,
    PositiveMonths,
    PositiveVnd,
    ProductId,
    Ratio,
    RiskLevel,
)


class PolicySection(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CashflowPolicy(PolicySection):
    window_months: PositiveMonths
    volatility_threshold: Ratio
    emergency_fund_months: PositiveMonths
    fixed_expense_warn_ratio: Ratio
    var_expense_warn_ratio: Ratio
    single_leak_warn_ratio: Ratio
    rounding_unit_vnd: PositiveVnd


class EmergencyFundPolicy(PolicySection):
    insufficient_risk_cap: RiskLevel
    minimum_reserve_for_funds_vnd: PositiveVnd | None = None
    multi_goal_reserve_ratio: Ratio

    def reserve_floor_for_funds(self, target_vnd: int) -> int:
        floor = self.minimum_reserve_for_funds_vnd
        return min(target_vnd, floor) if floor is not None else target_vnd


class ProductPolicy(PolicySection):
    name: str
    group: str
    annual_return: AnnualReturn
    max_drawdown_12m: Drawdown
    min_order_vnd: PositiveVnd
    liquidity_days: int = Field(ge=0)


AllocationWeights = dict[ProductId, Ratio]


class ShortHorizonAllocation(PolicySection):
    default: AllocationWeights


class RiskAllocation(PolicySection):
    risk_1: AllocationWeights
    risk_2: AllocationWeights
    risk_3: AllocationWeights
    risk_4_5: AllocationWeights


class AllocationMatrix(PolicySection):
    lt_12m: ShortHorizonAllocation
    m12_to_35m: RiskAllocation
    m36_to_60m: RiskAllocation
    gt_60m: RiskAllocation


class GlidePathPolicy(PolicySection):
    rebalance_when_months_left_lte: PositiveMonths
    target_safe_split: AllocationWeights


class PlannerPolicy(PolicySection):
    version: str = Field(min_length=1)
    cashflow: CashflowPolicy
    emergency_fund: EmergencyFundPolicy
    products: dict[ProductId, ProductPolicy]
    allocation_matrix: AllocationMatrix
    glide_path: GlidePathPolicy

    @model_validator(mode="after")
    def validate_allocations(self) -> Self:
        missing_products = set(ProductId) - self.products.keys()
        if missing_products:
            raise ValueError(f"Missing policy products: {', '.join(sorted(missing_products))}")

        matrix = self.allocation_matrix
        for band_name, band in matrix.model_dump().items():
            for risk_name, weights in band.items():
                if not isclose(sum(weights.values()), 1.0, rel_tol=0, abs_tol=1e-9):
                    raise ValueError(f"Allocation weights must sum to 1 for {band_name}.{risk_name}")
        for weights in (
            matrix.lt_12m.default,
            matrix.m12_to_35m.risk_1,
            matrix.m12_to_35m.risk_2,
            matrix.m12_to_35m.risk_3,
            matrix.m12_to_35m.risk_4_5,
        ):
            if weights.get(ProductId.QUY_CO_PHIEU, 0) > 0:
                raise ValueError("Goals under 36 months cannot allocate to QUY_CO_PHIEU")
        if not isclose(sum(self.glide_path.target_safe_split.values()), 1.0, rel_tol=0, abs_tol=1e-9):
            raise ValueError("Glide-path weights must sum to 1")
        return self


def load_policy(path: str | Path | None = None) -> PlannerPolicy:
    if path is None:
        default_path = Path(__file__).resolve().parents[3] / "data" / "policy_config.yaml"
        path = environ.get("POLICY_CONFIG_PATH") or default_path
    raw_policy = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    return PlannerPolicy.model_validate(raw_policy)
