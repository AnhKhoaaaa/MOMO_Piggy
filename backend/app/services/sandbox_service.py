"""Record a real Sandbox transaction and return fresh cashflow in the same DB unit."""

import hashlib
import json

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AuditEvent, ConsentRecord
from app.schemas.planner import SimulatedTxResult, SimulateTransactionRequest
from app.services.cashflow_service import CashflowService
from app.services.errors import DomainValidationError
from app.services.ledger_service import lock_session
from app.services.sandbox_adapter import SandboxAdapter, month_start


class SandboxService:
    def __init__(self, db: Session):
        self.db = db

    def simulate_transaction(
        self, session_id: str, request: SimulateTransactionRequest
    ) -> SimulatedTxResult:
        lock_session(self.db, session_id)
        cashflow = CashflowService(self.db)
        cashflow.analyze(
            session_id
        )  # reject unconfigured/revoked sources before writing
        adapter = SandboxAdapter(self.db)
        consent = self.db.scalar(
            select(ConsentRecord).where(
                ConsentRecord.demo_session_id == session_id,
                ConsentRecord.purpose == "PLANNING",
            )
        )
        config = dict(consent.configuration_json or {})
        fingerprint = hashlib.sha256(json.dumps(request.model_dump(mode="json", exclude={"request_id"}), sort_keys=True).encode()).hexdigest()
        requests = dict(config.get("simulation_requests", {}))
        if request.request_id and request.request_id in requests:
            if requests[request.request_id]["fingerprint"] != fingerprint:
                raise DomainValidationError("Request ID reused with different transaction details")
            return SimulatedTxResult(transaction_id=requests[request.request_id]["transaction_id"],
                new_wallet_balance_vnd=adapter.wallet_balance(session_id), updated_cashflow=cashflow.analyze(session_id))
        tx = adapter.record_transaction(session_id, request, key=("expense:" + request.request_id) if request.request_id else None)
        if request.one_off:
            config["one_off_transaction_ids"] = sorted(set(config.get("one_off_transaction_ids", [])) | {tx.id})
        if request.request_id:
            requests[request.request_id] = {"fingerprint": fingerprint, "transaction_id": tx.id}
            config["simulation_requests"] = requests
        if config.get("manual") is not None:
            month = month_start(cashflow.today).isoformat()
            previous = (
                config.get("manual_shock_vnd", 0)
                if config.get("manual_adjustment_month") == month
                else 0
            )
            config["manual_adjustment_month"] = month
            config["manual_shock_vnd"] = previous + (
                request.amount_vnd if request.direction == "OUTFLOW" else 0
            )
        consent.configuration_json = config
        self.db.flush()
        updated = cashflow.analyze(session_id)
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
