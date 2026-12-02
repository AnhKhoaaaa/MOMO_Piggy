"""Stable command identity. Never deduplicate legitimate expenses by amount/text."""
from contextvars import ContextVar
from dataclasses import dataclass
from hashlib import sha256
import json
import re
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.models.command_receipt import CommandReceipt
from app.services.errors import DomainValidationError
from app.services.planner_contracts import PlanVersionConflictError


class ReplayedCommand(Exception):
    def __init__(self, response):
        self.response = response


@dataclass(frozen=True)
class Command:
    session_id: str
    operation: str
    key: str
    payload_hash: str

    @classmethod
    def create(cls, sid: str, operation: str, key: str | None, payload: dict):
        if key is None:
            return None
        if not re.fullmatch(r'[A-Za-z0-9_.:-]{1,128}', key):
            raise DomainValidationError('Idempotency-Key không hợp lệ.')
        digest = sha256(json.dumps(payload, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
        return cls(sid, operation, key, digest)

    def replay(self, db: Session):
        receipt = db.scalar(select(CommandReceipt).where(CommandReceipt.demo_session_id == self.session_id,
            CommandReceipt.operation == self.operation, CommandReceipt.command_key == self.key))
        if receipt is None:
            return None
        if receipt.payload_hash != self.payload_hash:
            raise PlanVersionConflictError('Mã thao tác đã dùng cho nội dung khác. Hãy tạo thao tác mới.')
        return receipt.response_json

    def save(self, db: Session, response: dict):
        db.add(CommandReceipt(demo_session_id=self.session_id, operation=self.operation,
            command_key=self.key, payload_hash=self.payload_hash, response_json=response))
        db.flush()


CURRENT_COMMAND: ContextVar[Command | None] = ContextVar('planning_command', default=None)
