"""Record a real Sandbox transaction and return fresh cashflow in the same DB unit."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AuditEvent, ConsentRecord
from app.schemas.planner import SimulatedTxResult, SimulateTransactionRequest
from app.services.cashflow_service import BatchCategorizer, CashflowService
from app.services.errors import DomainValidationError
from app.services.execution_service import ExecutionService
from app.services.ledger_service import lock_session
from app.services.one_off_expense import is_one_off_memo
from app.services.sandbox_adapter import SandboxAdapter, month_start


class SandboxService:
    def __init__(self, db: Session, *, categorizer: BatchCategorizer | None = None):
        self.db, self.categorizer = db, categorizer

    def simulate_transaction(
        self, session_id: str, request: SimulateTransactionRequest
    ) -> SimulatedTxResult:
        if request.direction != "OUTFLOW" and request.one_off is not None:
            raise DomainValidationError("Chỉ khoản chi mới có thể được đánh dấu chi một lần.")
        lock_session(self.db, session_id)
        cashflow = CashflowService(self.db)
        cashflow.analyze(
            session_id
        )  # reject unconfigured/revoked sources before writing
        adapter = SandboxAdapter(self.db)
        tx = adapter.record_transaction(session_id, request)
        consent = self.db.scalar(
            select(ConsentRecord).where(
                ConsentRecord.demo_session_id == session_id,
                ConsentRecord.purpose == "PLANNING",
            )
        )
        config = dict(consent.configuration_json)
        manual = config.get("manual") is not None
        month_offset = int(config.get("simulated_month_offset", 0))
        simulated_period = int(config.get("simulated_period", 1))
        if request.direction == "OUTFLOW" and ExecutionService(self.db).contributed_in_period(session_id, simulated_period):
            spending = config.get("post_contribution_spending") or {}
            previous = spending.get("total_vnd", 0) if spending.get("period") == simulated_period else 0
            config["post_contribution_spending"] = {"period": simulated_period, "total_vnd": previous + request.amount_vnd}
        auto_one_off = request.one_off is None and is_one_off_memo(request.memo)
        if month_offset > 0:
            tx.cashflow_source = f"SANDBOX_PERIOD_{simulated_period}"
            if request.direction == "OUTFLOW":
                active_month = month_start(cashflow.today, month_offset).isoformat()
                is_one_off = (
                    request.one_off
                    if request.one_off is not None
                    else (True if (manual or auto_one_off) else False)
                )
                entry = {
                    "tx_id": tx.id,
                    "date": active_month,
                    "amount_vnd": request.amount_vnd,
                    "memo": request.memo,
                }
                bucket_key = "period_one_offs" if is_one_off else "period_other_spending"
                period_map = dict(config.get(bucket_key, {}))
                period_list = list(period_map.get(active_month, []))
                period_list.append(entry)
                period_map[active_month] = period_list
                config[bucket_key] = period_map
        else:
            if request.direction == "OUTFLOW" and (manual or request.one_off is not None or auto_one_off):
                one_off = request.one_off if request.one_off is not None else (True if auto_one_off else manual)
                flags = dict(config.get("cashflow_one_off", {}))
                flags[tx.id] = one_off
                config["cashflow_one_off"] = flags
            if manual and request.direction == "OUTFLOW":
                month = month_start(cashflow.today).isoformat()
                same_month = config.get("manual_adjustment_month") == month
                one_off_total = config.get("manual_shock_vnd", 0) if same_month else 0
                other_spending = config.get("manual_period_spending_vnd", 0) if same_month else 0
                items = dict(config.get("manual_shock_items", {})) if same_month else {}
                items[tx.id] = {
                    "date": cashflow.today.isoformat(), "amount_vnd": request.amount_vnd, "memo": request.memo,
                }
                config["manual_adjustment_month"] = month
                config["manual_shock_vnd"] = one_off_total + (request.amount_vnd if request.one_off is not False else 0)
                config["manual_period_spending_vnd"] = other_spending + (request.amount_vnd if request.one_off is False else 0)
                config["manual_shock_items"] = items
        if config != consent.configuration_json:
            consent.configuration_json = config
            self.db.flush()
        updated = CashflowService(
            self.db, today=cashflow.today, categorizer=self.categorizer,
        ).analyze(session_id)
        self.db.add(
            AuditEvent(
                demo_session_id=session_id,
                actor_type="USER",
                actor_id=session_id,
                event_type="TRANSACTION_SIMULATED",
                entity_type="TRANSACTION",
                entity_id=tx.id,
                metadata_json={
                    "direction": request.direction,
                    "amount_vnd": request.amount_vnd,
                },
            )
        )
        self.db.flush()
        return SimulatedTxResult(
            transaction_id=tx.id,
            new_wallet_balance_vnd=adapter.wallet_balance(session_id),
            updated_cashflow=updated,
        )
