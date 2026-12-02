"""Request-local optimistic unit of work; no writer lock across model I/O.

The ledger remains the authority for money. This coordinator only defers planning
metadata, then validates the read basis under the existing session writer lock.
"""
from contextvars import ContextVar
from copy import deepcopy
from hashlib import sha256
import json

from sqlalchemy import select, event
from sqlalchemy.orm import Session

from app.database.base import Base
from app.models import DemoSession
from app.services.planner_contracts import PlanVersionConflictError
from app.services.policy_loader import load_policy

CURRENT_TRANSACTION: ContextVar['TurnTransaction | None'] = ContextVar('planning_transaction', default=None)


def state_fingerprint(db: Session, sid: str, *, include_session: bool = True) -> str:
    """Hash persisted session facts, including task/chat revisions and policy.

    Rows, not ORM identity-map objects, are read so another committed request is
    visible after releasing the read transaction. Payloads never leave backend.
    """
    packet = {}
    for table in sorted(Base.metadata.sorted_tables, key=lambda t: t.name):
        if 'demo_session_id' in table.c:
            condition = table.c.demo_session_id == sid
        elif table.name == DemoSession.__tablename__ and include_session:
            condition = table.c.id == sid
        else:
            continue
        rows = db.execute(select(table).where(condition).order_by(*table.primary_key.columns)).mappings()
        packet[table.name] = [dict(row) for row in rows]
    packet['policy'] = load_policy().model_dump(mode='json')
    return sha256(json.dumps(packet, sort_keys=True, default=str, ensure_ascii=False).encode()).hexdigest()


def active_transaction(db: Session, sid: str) -> 'TurnTransaction | None':
    tx = CURRENT_TRANSACTION.get()
    return tx if tx is not None and tx.db is db and tx.sid == sid else None


def begin_turn_write(db: Session, sid: str) -> None:
    tx = active_transaction(db, sid)
    if tx is not None:
        tx.begin_write()


class TurnTransaction:
    def __init__(self, db: Session, sid: str):
        self.db, self.sid = db, sid
        driver = db.connection().connection.driver_connection
        if db.new or db.dirty or db.deleted or (db.get_bind().dialect.name == 'sqlite' and driver.in_transaction):
            raise PlanVersionConflictError('Nguồn dữ liệu cần được lưu xong trước khi bắt đầu lượt AI.')
        self.writing = False
        self.read_dirty = False
        self._locking = False
        self.updates: dict = {}
        self.include_session = db.get(DemoSession, sid) is not None
        self.basis = state_fingerprint(db, sid, include_session=self.include_session)
        event.listen(db, 'do_orm_execute', self._record_sql)
        event.listen(db, 'before_flush', self._record_flush)

    def _record_sql(self, state):
        if not self.writing and not self._locking and (state.is_insert or state.is_update or state.is_delete):
            self.read_dirty = True

    def _record_flush(self, db, context, instances):
        if not self.writing and not self._locking and (db.new or db.dirty or db.deleted):
            self.read_dirty = True

    def close(self):
        event.remove(self.db, 'do_orm_execute', self._record_sql)
        event.remove(self.db, 'before_flush', self._record_flush)

    def overlay(self, config: dict) -> dict:
        return deepcopy(config | self.updates) if not self.writing else config

    def stage(self, updates: dict, persisted: dict) -> dict:
        self.updates.update(deepcopy(updates))
        return self.overlay(persisted)

    def release_read(self) -> None:
        if self.writing:
            raise RuntimeError('Model I/O after planning write phase is forbidden')
        if self.read_dirty:
            raise PlanVersionConflictError("Dữ liệu bị thay đổi trong giai đoạn tính thử. Hãy tính lại.")
        if self.db.new or self.db.dirty or self.db.deleted:
            raise RuntimeError('Unstaged writes before model I/O')
        self.db.rollback()

    def begin_write(self) -> None:
        if self.writing:
            return
        # Drop a read snapshot before acquiring the writer, especially on PG.
        self.release_read()
        from app.services.ledger_service import lock_session
        from app.services.sandbox_adapter import SandboxAdapter, update_planning_config
        self._locking = True
        if not self.include_session:
            # Newly created empty sessions have no business facts to inherit.
            # Upsert serializes competing bootstrap attempts before validation.
            SandboxAdapter(self.db).ensure_session(self.sid)
        lock_session(self.db, self.sid)
        self._locking = False
        from app.services.command_receipts import CURRENT_COMMAND, ReplayedCommand
        command = CURRENT_COMMAND.get()
        if command is not None and command.session_id == self.sid:
            if response := command.replay(self.db):
                raise ReplayedCommand(response)
        fresh = state_fingerprint(self.db, self.sid, include_session=self.include_session)
        if fresh != self.basis:
            raise PlanVersionConflictError(
                'Dữ liệu hoặc nhiệm vụ đã thay đổi trong lúc xử lý. Hãy tải lại và tính lại trước khi tiếp tục.'
            )
        self.writing = True
        if self.updates:
            update_planning_config(self.db, self.sid, **self.updates)
            self.updates.clear()
