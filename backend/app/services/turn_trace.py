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


CURRENT_TRACE: ContextVar[TurnTrace | None] = ContextVar('piggy_turn_trace', default=None)
LAST_USAGE: ContextVar[dict | None] = ContextVar('piggy_model_usage', default=None)


def traced_model_call(fn):
    @wraps(fn)
    async def invoke(self, *, system, prompt, response_model, **kwargs):
        started = monotonic()
        token = LAST_USAGE.set(None)
        record = {'event': 'structured_call', 'schema': response_model.__name__,
            'provider': self.settings.llm_provider, 'model': self.settings.model_name}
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
            if trace:
                trace.calls.append(record)
            logger.info(json.dumps(record, ensure_ascii=False))
    return invoke
