"""Observe real orchestrator results and structured calls in synthetic audit sessions."""

import json
from time import monotonic

from app.services.agent_orchestrator import AgentOrchestrator
from app.services.llm_gateway import LLMGateway


class AuditAgent(AgentOrchestrator):
    def __init__(self, **kwargs):
        kwargs.setdefault("semantic_routing", kwargs["gateway"].settings.llm_semantic_routing_enabled)
        kwargs.setdefault("semantic_narration", kwargs["gateway"].settings.llm_semantic_narration_enabled)
        super().__init__(**kwargs)

    async def generate(self, *args, **kwargs):
        result = await super().generate(*args, **kwargs)
        self.gateway.events.append({"tools_used": result.tools_used})
        return result


class AuditGateway(LLMGateway):
    def __init__(self, settings, events):
        super().__init__(settings)
        self.events = events

    async def search_budget_range(self, query, domains):
        start = monotonic()
        estimate = await super().search_budget_range(query, domains)
        self.events.append({
            "schema": "BudgetRange", "tool": "web_search", "input": query,
            "domains": list(domains), "seconds": round(monotonic() - start, 3),
            "output": estimate.model_dump(mode="json") if estimate else None,
        })
        return estimate

    async def generate_structured(self, **kwargs):
        prompt = kwargs["prompt"]
        payload = json.loads(prompt)
        context = payload.get("context") or {}
        trace = {
            "schema": kwargs["response_model"].__name__,
            "prompt_bytes": len(prompt.encode()),
            "input": payload.get("user_message", payload.get("request")),
            "recent_messages": len(context.get("messages", [])),
            "active_goal_count": len(context.get("active_goals", [])),
            "has_summary": bool(context.get("conversation_summary")),
            "has_pending": bool(context.get("pending_clarification")),
        }
        start = monotonic()
        try:
            result = await super().generate_structured(**kwargs)
            trace["output"] = result.model_dump(mode="json")
            return result
        except Exception as exc:
            trace["error"] = type(exc).__name__
            raise
        finally:
            trace["seconds"] = round(monotonic() - start, 3)
            self.events.append(trace)
