"""Read legacy one-off labels without overriding a later explicit user choice."""


def one_off_flags(config: dict) -> dict[str, bool]:
    legacy = config.get("one_off_transaction_ids", [])
    flags = {tx_id: True for tx_id in legacy if isinstance(tx_id, str) and tx_id} if isinstance(legacy, list) else {}
    current = config.get("cashflow_one_off", {})
    if isinstance(current, dict):
        flags.update({tx_id: value for tx_id, value in current.items() if isinstance(tx_id, str) and type(value) is bool})
    return flags
