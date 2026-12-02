"""Distribute the spendable remainder of one installment in whole VND."""
from collections import defaultdict

from app.schemas.planner import DraftTransfer, ProductId
from app.services.portfolio_solver import EMERGENCY_GOAL_ID


def split_evenly(amount: int, room: dict[str, int]) -> dict[str, int]:
    result = dict.fromkeys(room, 0)
    eligible = sorted(key for key, limit in room.items() if limit > 0)
    while amount and eligible:
        share, odd = divmod(amount, len(eligible))
        limited = [key for key in eligible if room[key] <= share]
        if limited:
            for key in limited:
                result[key] = room[key]
                amount -= room[key]
            eligible = [key for key in eligible if key not in limited]
            continue
        for index, key in enumerate(eligible):
            result[key] = share + int(index < odd)
        break
    return {key: value for key, value in result.items() if value}


def distribute_extra(amount, mode, simulation, goals, posted, reserve_min):
    """Goal room includes this installment. Preserve the goal's base portfolio mix."""
    mapping = {row.goal_id: {b.product_id: b.monthly_vnd for b in row.buckets if b.monthly_vnd}
               for row in simulation.goal_allocations if row.planned_monthly_vnd}
    extras = {}
    if mode == "accelerate":
        room = {
            g["goal_id"]: max(0, g["target_amount_vnd"] - g.get("existing_savings_vnd", 0)
                              - posted.get(g["goal_id"], 0) - sum(mapping[g["goal_id"]].values()))
            for g in goals if g["goal_id"] in mapping and g.get("goal_type") != "EMERGENCY"
        }
        extras = split_evenly(amount, room)
        for gid, extra in extras.items():
            buckets = mapping[gid]
            base = sum(buckets.values())
            increments = {p: value * extra // base for p, value in buckets.items()}
            order = sorted(buckets, key=lambda p: (-(buckets[p] * extra % base), p))
            for p in order[:extra - sum(increments.values())]:
                increments[p] += 1
            for p, value in increments.items():
                buckets[p] += value
    remaining = amount - sum(extras.values())
    reserve = ProductId.TUI_THAN_TAI
    existing_order = sum(row.get(reserve, 0) for row in mapping.values())
    if remaining and existing_order + remaining >= reserve_min and not simulation.skip_emergency_fund:
        extras[EMERGENCY_GOAL_ID] = remaining
        fund = mapping.setdefault(EMERGENCY_GOAL_ID, {})
        fund[reserve] = fund.get(reserve, 0) + remaining
    totals = defaultdict(int)
    for buckets in mapping.values():
        for product, value in buckets.items():
            totals[product] += value
    transfers = [DraftTransfer(product_id=p, amount_vnd=v) for p, v in sorted(totals.items())]
    return extras, mapping, transfers
