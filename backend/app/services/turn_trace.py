"""Minimal turn traces: references/field presence, never prompt or user text."""
from contextvars import ContextVar
from dataclasses import dataclass, field
from functools import wraps
import json
import logging
from time import monotonic
from uuid import uuid4

logger = logging.getLogger(__name__)


@dataclass
class TurnTrace:
    turn_id: str = field(default_factory=lambda: uuid4().hex)
    calls: list = field(default_factory=list)
    reference: dict = field(default_factory=dict)


CURRENT_TRACE: ContextVar[TurnTrace | None] = ContextVar('piggy_turn_trace', default=None)
CURRENT_MODEL_CALL: ContextVar[dict | None] = ContextVar('piggy_model_call', default=None)


LAST_USAGE: ContextVar[dict | None] = ContextVar('piggy_model_usage', default=None)


def traced_model_call(fn):
    @wraps(fn)
    async def invoke(self, *, system, prompt, response_model, **kwargs):
        started = monotonic()
        token = LAST_USAGE.set(None)
        record = {'event': 'structured_call', 'schema': response_model.__name__,
            'configured_provider': self.settings.llm_provider, 'configured_model': self.settings.model_name,
            'provider': None, 'model': None, 'attempts': []}
        call_token = CURRENT_MODEL_CALL.set(record)
        trace = CURRENT_TRACE.get()
        if trace:
            record['turn_id'] = trace.turn_id
        try:
            try:
                packet = json.loads(prompt)
            except (ValueError, TypeError):
                packet = {}
            context = packet.get('context', {}) if isinstance(packet, dict) else {}
            if isinstance(context, dict):
                record['context_fields'] = sorted(context)
            result = await fn(self, system=system, prompt=prompt, response_model=response_model, **kwargs)
            record['status'] = 'ok'
            # Decision labels are safe enums; no quotes, amounts or narratives.
            for key in ('action', 'intent', 'still_needed'):
                value = getattr(result, key, None)
                if isinstance(value, (str, bool)):
                    record[key] = value
            return result
        except Exception as error:
            record['status'] = 'failed'
            record['error_type'] = type(error).__name__
            raise
        finally:
            record['elapsed_ms'] = round((monotonic()-started)*1000)
            record['usage'] = LAST_USAGE.get()
            LAST_USAGE.reset(token)
            CURRENT_MODEL_CALL.reset(call_token)
            if trace:
                trace.calls.append(record)
            logger.info(json.dumps(record, ensure_ascii=False))
    return invoke


def record_turn_reference(**fields):
    """Only stable IDs/enums/versions; never user text or financial narratives."""
    trace = CURRENT_TRACE.get()
    if trace is not None:
        trace.reference.update({k: v for k, v in fields.items() if v is not None})
