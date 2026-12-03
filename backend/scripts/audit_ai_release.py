"""Live release regression: original cases + preview and language holdouts.

Run from backend: PYTHONPATH=. python scripts/audit_ai_release.py FRESH_DIR 0/3
No user/deployed data. HTTP success is only one of the acceptance checks.
"""
import hashlib
import importlib.metadata
import json
import os
import sys
from pathlib import Path

from app.services.llm_gateway import LLMSettings
from scripts.audit_mvp_life import ROOT, execute


def main():
    output, shard_arg = sys.argv[1:]
    shard, total = map(int, shard_arg.split("/"))
    if not 0 <= shard < total:
        raise ValueError("Invalid shard")
    folder = Path(output)
    folder.mkdir(parents=True, exist_ok=False)
    os.environ["LLM_PREVIEW_TASK_GRAPH_ENABLED"] = "true"
    fixtures = ROOT / "backend/tests/fixtures"
    cases = [c for name in ("mvp_life_audit_v1.json", "preview_context_regression.json", "ai_release_regressions_v1.json")
             for c in json.loads((fixtures / name).read_text())]
    assert len(cases) == len({c["id"] for c in cases})
    selected = [case for index, case in enumerate(cases) if index % total == shard]
    for case in selected:
        case["setup"] = {"base": "tuan", "saved": "multi"}.get(case["setup"], case["setup"])
        for step in case["turns"]:
            step.setdefault("follow_pending", False)
            step.setdefault("save", False)
            if step.get("goals"):
                step["expected_goals"] = step["goals"]
            if case["id"] == "no-consent":
                step["expected_http"] = 409
        if case["id"] in ("preview-sequence", "saved-sequence"):
            for index in (0, 2):
                case["turns"][index]["expected_goals"] = [[50_000_000, 4], [400_000_000, 60]]
        if case["id"] in ("long-context", "window-pressure"):
            case["turns"][-1]["expected_goals"] = [[45_000_000, 12]]
            for step in case["turns"][1:-1]:
                step["expected_status"] = ["PRODUCT_QA"]
                step["requires_sources"] = True
    settings = LLMSettings()
    dataset = folder / "dataset.json"
    dataset.write_text(json.dumps(selected, ensure_ascii=False, indent=2))
    files = [*sorted((ROOT / "backend/app").rglob("*.py")), ROOT / "backend/pyproject.toml",
             *sorted((ROOT / "data").rglob("*.yaml")), Path(__file__).resolve(), ROOT / "backend/scripts/audit_mvp_life.py", dataset]
    manifest = {"base_commit": __import__("subprocess").check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
        "graph_enabled": settings.llm_preview_task_graph_enabled, "message_window": 10,
        "multi_task_enabled": settings.llm_multi_task_graph_enabled,
        "commitment_planning_enabled": settings.llm_commitment_planning_enabled,
        "langgraph_version": importlib.metadata.version("langgraph"), "model": settings.model_name,
        "semantic_routing": True, "semantic_narration": True,
        "source_sha256": {str(p.relative_to(ROOT)) if p.is_relative_to(ROOT) else str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in files},
        "limits": "Context/knowledge/safety assertions; does not prove sequential funding, migrations or human comprehension."}
    (folder / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")
    report = execute(folder, dataset, settings)
    from scripts.release_gate import require_passed
    require_passed(row for case in report['cases'] for row in case['turns'])


if __name__ == "__main__":
    main()
