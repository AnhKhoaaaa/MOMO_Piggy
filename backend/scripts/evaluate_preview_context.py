"""Paired graph-off/graph-on replay. Isolated DB; actual configured model.

Run from backend: PYTHONPATH=. uv run ... python scripts/evaluate_preview_context.py
  FRESH_OUTPUT_DIR off|on [case_id ...]
"""
import json
import sys
import hashlib
import importlib.metadata
from pathlib import Path

from app.services.llm_gateway import LLMSettings
from scripts.audit_mvp_life import ROOT, execute


def main():
    output, mode, *ids = sys.argv[1:]
    if mode not in ("on", "off"):
        raise ValueError("mode must be on or off")
    import os
    os.environ["LLM_PREVIEW_TASK_GRAPH_ENABLED"] = str(mode == "on").lower()
    folder = Path(output)
    folder.mkdir(parents=True, exist_ok=False)
    cases = json.loads((ROOT / "backend/tests/fixtures/mvp_life_audit_v1.json").read_text())
    cases += json.loads((ROOT / "backend/tests/fixtures/preview_context_regression.json").read_text())
    ids = ids or ["clarify-term", "clarify-amount", "preview-sequence", "long-context", "window-pressure"]
    selected = [case for case in cases if case["id"] in ids]
    if set(ids) != {case["id"] for case in selected}:
        raise ValueError("Unknown case ID")
    for case in selected:
        case["setup"] = {"base": "tuan", "saved": "multi"}.get(case["setup"], case["setup"])
        for step in case["turns"]:
            step.setdefault("follow_pending", False)
            step.setdefault("save", False)
            if step.get("goals"):
                step["expected_goals"] = step["goals"]
    dataset = folder / "dataset.json"
    dataset.write_text(json.dumps(selected, ensure_ascii=False, indent=2))
    settings = LLMSettings()
    source_files = ["app/services/agent_orchestrator.py", "app/services/preview_task_graph.py",
                    "app/services/semantic_router.py", "app/services/planning_options.py",
                    "app/services/goal_nlp_service.py", "scripts/evaluate_preview_context.py"]
    manifest = {"graph_enabled": settings.llm_preview_task_graph_enabled, "message_window": 10,
        "langgraph_version": importlib.metadata.version("langgraph"),
        "source_sha256": {name: hashlib.sha256((ROOT / "backend" / name).read_bytes()).hexdigest() for name in source_files},
        "scope": "Actual model + isolated DB; context assertions do not prove complete MVP semantics"}
    (folder / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")
    report = execute(folder, dataset, settings)
    report["preview_task_graph_enabled"] = settings.llm_preview_task_graph_enabled
    report["message_window"] = 10
    (folder / "conversations.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")


if __name__ == "__main__":
    main()
