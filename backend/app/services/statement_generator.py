"""Deterministic data-driven bank statement generator from external YAML behavioral profiles."""

import calendar
import random
from datetime import date, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field

from app.schemas.planner import CashflowTransactionOverride, Direction, PositiveInt, PositiveVnd, Vnd
from app.services.sandbox_adapter import month_start


class RecurringStreamSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    stream_id: str = Field(min_length=1)
    direction: Direction
    amount_base_vnd: PositiveVnd
    amount_variance_pct: float = Field(default=0.0, ge=0.0, le=0.5)
    seasonal_multipliers: list[float] | None = None
    day_anchor: int = Field(ge=1, le=28)
    day_jitter: int = Field(default=0, ge=0, le=4)
    shift_weekend: bool = False
    skip_if_after_today_in_current_month: bool = False
    active_offsets: list[int] | None = None
    counterparty_ref: str | None = None
    memo_templates: list[str] = Field(min_length=1)


class VariablePoolSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    pool_id: str = Field(min_length=1)
    direction: Direction = "OUTFLOW"
    freq_range: tuple[PositiveInt, PositiveInt]
    amount_min_vnd: PositiveVnd
    amount_max_vnd: PositiveVnd
    weekday_bias: Literal["weekday", "weekend", "any"] = "any"
    memo_templates: list[str] = Field(min_length=1)


class LifeEventSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    month_offset: int = Field(le=0)
    day: int = Field(ge=1, le=28)
    direction: Direction
    amount_vnd: PositiveVnd
    memo: str
    counterparty_ref: str | None = None


class PersonaStatementProfile(BaseModel):
    model_config = ConfigDict(extra="forbid")

    persona_id: str = Field(min_length=1)
    display_name: str = Field(min_length=1)
    months: PositiveInt = 6
    seed: int = 20261101
    initial_wallet_vnd: Vnd = 20_000_000
    initial_bank_vnd: Vnd = 5_000_000
    initial_emergency_fund_vnd: Vnd = 0
    recurring_streams: list[RecurringStreamSpec] = Field(default_factory=list)
    variable_pools: list[VariablePoolSpec] = Field(default_factory=list)
    life_events: list[LifeEventSpec] = Field(default_factory=list)


def _personas_dir() -> Path:
    return Path(__file__).resolve().parents[3] / "data" / "personas"


@lru_cache(maxsize=8)
def load_persona_profile(persona_id: str) -> PersonaStatementProfile | None:
    path = _personas_dir() / f"{persona_id}.yaml"
    if not path.is_file():
        return None
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    return PersonaStatementProfile.model_validate(raw)


def _round_natural_vnd(amount: float) -> int:
    if amount >= 100_000:
        rounded = int(round(amount / 5_000) * 5_000)
    else:
        rounded = int(round(amount / 1_000) * 1_000)
    return max(50_000, rounded)


def _format_memo(template: str, tx_date: date, rng: random.Random) -> str:
    yy = f"{tx_date.year % 100:02d}"
    doy = f"{tx_date.timetuple().tm_yday:03d}"
    ref = f"{yy}{doy}{rng.randint(10000, 99999)}"
    ref4 = str(rng.randint(1000, 9999))
    ref5 = str(rng.randint(10000, 99999))
    return template.format(
        ref=ref,
        ref4=ref4,
        ref5=ref5,
        mm=f"{tx_date.month:02d}",
        m=str(tx_date.month),
    )


def _shift_for_weekend(day: date) -> date:
    if day.weekday() == 5:  # Saturday -> Friday
        return day - timedelta(days=1)
    if day.weekday() == 6:  # Sunday -> Monday
        return day + timedelta(days=1)
    return day


def _pick_month_day(
    rng: random.Random,
    month_first: date,
    max_day: int,
    bias: Literal["weekday", "weekend", "any"],
) -> date:
    candidates = [
        month_first + timedelta(days=d - 1)
        for d in range(1, max_day + 1)
    ]
    if bias == "weekday":
        filtered = [d for d in candidates if d.weekday() < 5]
    elif bias == "weekend":
        filtered = [d for d in candidates if d.weekday() >= 5]
    else:
        filtered = candidates
    return rng.choice(filtered or candidates)


def generate_statement_rows(
    profile: PersonaStatementProfile, today: date
) -> list[CashflowTransactionOverride]:
    """Generate realistic, reproducible multi-month Vietnamese bank statement rows."""
    rng = random.Random(profile.seed)
    rows: list[CashflowTransactionOverride] = []
    offsets = list(range(-(profile.months - 1), 1))

    for month_idx, offset in enumerate(offsets):
        month_first = month_start(today, offset)
        last_day = calendar.monthrange(month_first.year, month_first.month)[1]
        max_day = min(today.day, last_day) if offset == 0 else last_day

        # 1. Recurring streams (salary, rent, family support, seasonal utilities, subscriptions)
        for stream in profile.recurring_streams:
            if stream.active_offsets is not None and offset not in stream.active_offsets:
                continue
            jitter = rng.randint(-stream.day_jitter, stream.day_jitter) if stream.day_jitter else 0
            day_num = max(1, min(last_day, stream.day_anchor + jitter))
            tx_date = month_first.replace(day=day_num)
            if stream.shift_weekend:
                shifted = _shift_for_weekend(tx_date)
                if month_start(shifted) == month_first:
                    tx_date = shifted
            if offset == 0 and tx_date > today:
                if stream.skip_if_after_today_in_current_month:
                    continue
                tx_date = today

            multiplier = 1.0
            if stream.seasonal_multipliers:
                multiplier = stream.seasonal_multipliers[month_idx % len(stream.seasonal_multipliers)]
            variance = (
                rng.uniform(-stream.amount_variance_pct, stream.amount_variance_pct)
                if stream.amount_variance_pct > 0
                else 0.0
            )
            if multiplier == 1.0 and variance == 0.0:
                amount = stream.amount_base_vnd
            else:
                amount = _round_natural_vnd(stream.amount_base_vnd * multiplier * (1.0 + variance))

            template = rng.choice(stream.memo_templates)
            rows.append(
                CashflowTransactionOverride(
                    date=tx_date,
                    direction=stream.direction,
                    amount_vnd=amount,
                    memo=_format_memo(template, tx_date, rng),
                    counterparty_ref=stream.counterparty_ref,
                )
            )

        # 2. Variable spending pools (scale down proportionally only when current month is early)
        elapsed_ratio = max_day / last_day if offset == 0 else 1.0
        for pool in profile.variable_pools:
            lo, hi = pool.freq_range
            full_count = rng.randint(lo, hi)
            count = (
                max(1, round(full_count * elapsed_ratio))
                if offset == 0 and elapsed_ratio < 0.8
                else full_count
            )
            for _ in range(count):
                tx_date = _pick_month_day(rng, month_first, max_day, pool.weekday_bias)
                raw_amount = rng.uniform(pool.amount_min_vnd, pool.amount_max_vnd)
                amount = _round_natural_vnd(raw_amount)
                template = rng.choice(pool.memo_templates)
                rows.append(
                    CashflowTransactionOverride(
                        date=tx_date,
                        direction=pool.direction,
                        amount_vnd=amount,
                        memo=_format_memo(template, tx_date, rng),
                    )
                )

    # 3. Discrete life events (bonuses, one-off shocks, M0 review triggers)
    for event in profile.life_events:
        if event.month_offset not in offsets:
            continue
        month_first = month_start(today, event.month_offset)
        last_day = calendar.monthrange(month_first.year, month_first.month)[1]
        tx_date = month_first.replace(day=min(event.day, last_day))
        if event.month_offset == 0:
            tx_date = min(tx_date, today)
        rows.append(
            CashflowTransactionOverride(
                date=tx_date,
                direction=event.direction,
                amount_vnd=event.amount_vnd,
                memo=event.memo,
                counterparty_ref=event.counterparty_ref,
            )
        )

    rows.sort(key=lambda r: (r.date, r.direction, r.amount_vnd, r.memo))
    return rows
