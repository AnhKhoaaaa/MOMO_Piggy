"""Compact, reviewable evidence from immutable live runs; no model-based grading."""
import hashlib
import json
import statistics
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def financial_snapshot(snapshot):
    state = snapshot["state"]
    result = {"wallet_balance_vnd": state["wallet_balance_vnd"], "posted": snapshot["posted"],
        "active_plan_id": (state.get("active_plan") or {}).get("plan_id")}
    registry = snapshot.get("planning_config", {}).get("preview_task_graph_v2")
    if registry:
        result["preview_tasks"] = {"active_task_id": registry["active_task_id"],
            "revision": registry["revision"], "tasks": [{
                key: task.get(key) for key in ("task_id", "ordinal", "status", "base_plan_id",
                    "goals", "risk_level", "requested_budget_vnd", "original_goals", "saved_plan_id",
                    "plan_scope", "commitment_base_plan_id", "commitment_stage")
            } | {"pending": task.get("pending"), "semantic_pending": task.get("semantic_pending"),
                 "reviewed_preview_id": (task.get("review") or {}).get("preview_id")}
            for task in registry["tasks"].values()]}
    return result


def summarize(folder):
    cases, manifests = [], []
    for path in sorted(folder.glob("shard_*/conversations.json")):
        shard_cases = json.loads(path.read_text())["cases"]
        expected = json.loads((path.parent / "dataset.json").read_text())
        if ({c["id"]: len(c["turns"]) for c in shard_cases}
                != {c["id"]: len(c["turns"]) for c in expected}):
            raise ValueError("Run still incomplete")
        cases.extend(shard_cases)
        manifests.append(json.loads((path.parent / "manifest.json").read_text()))
    if len(manifests) != 3 or len(cases) != len({case["id"] for case in cases}):
        raise ValueError("Missing shards or duplicated cases")
    evidence, turns = [], []
    for case in cases:
        compact = {"id": case["id"], "user_need": case["user_need"], "turns": []}
        for row in case["turns"]:
            turns.append(row)
            core = [{"tool": e["core"], "goals": e.get("goals"), "arguments": e.get("arguments")}
                    for e in row.get("traces", []) if e.get("core") == "solver"]
            compact["turns"].append({
                "input": row["input"], "http": row.get("http"), "status": row.get("response", {}).get("status"),
                "answer": row.get("answer"), "sources": row.get("response", {}).get("sources", []),
                "quick_options": row.get("response", {}).get("quick_options", []),
                "solver_calls": core, "tools": row.get("tools"), "checks": row.get("checks"),
                "outcome": row["outcome"], "seconds": row.get("seconds"),
                "decisions": [e["output"] for e in row.get("traces", []) if e.get("schema") == "SemanticDecision" and e.get("output")],
                "task_decisions": [{"schema": e["schema"], "output": e["output"]} for e in row.get("traces", [])
                    if e.get("schema") in ("TaskRoutingDecision", "TaskRoutingReview", "CommitmentIntent", "CommitmentIntentReview") and e.get("output")],
                "commitment_impact": row.get("response", {}).get("commitment_impact"),
                "financial_evidence": {phase: financial_snapshot(row[phase])
                    for phase in ("before", "after") if phase in row},
            })
        evidence.append(compact)
    times = [row["seconds"] for row in turns if "seconds" in row]
    hashes = [{k: v for k, v in m["source_sha256"].items() if k.startswith(("backend/app/", "data/"))} for m in manifests]
    same_code = all(h == hashes[0] for h in hashes)
    current = same_code and all(hashlib.sha256((ROOT / name).read_bytes()).hexdigest() == sha for name, sha in hashes[0].items())
    summary = {"cases": len(cases), "turns": len(turns), "outcomes": dict(Counter(t["outcome"] for t in turns)),
        "http_outcomes": dict(Counter(t.get("http") for t in turns)), "all_shards_same_application_sources": same_code,
        "matches_current_application_sources": current,
        "checks_total": sum(len(t.get("checks", {})) for t in turns),
        "checks_failed": [{"case": c["id"], "turn_index": i, "failed": [k for k, v in t.get("checks", {}).items() if not v]}
            for c in cases for i, t in enumerate(c["turns"]) if not all(t.get("checks", {}).values())],
        "latency_median_seconds": round(statistics.median(times), 3), "latency_max_seconds": max(times),
        "wallet_or_ledger_write_violations": sum(not t.get("checks", {}).get("no_wallet_or_ledger_write", True) for t in turns),
        "preview_plan_write_violations": sum(not t.get("checks", {}).get("preview_plan_unchanged", True) for t in turns),
        "model": manifests[0]["model"], "graph_enabled": manifests[0]["graph_enabled"],
        "multi_task_enabled": manifests[0].get("multi_task_enabled", False),
        "commitment_planning_enabled": manifests[0].get("commitment_planning_enabled"),
        "scope": "Asserted context, checked knowledge, consent and financial nonmutation. Not a whole-MVP accuracy or human-comprehension score."}
    return summary, evidence, manifests


def main():
    folder, destination = map(Path, sys.argv[1:])
    summary, evidence, manifests = summarize(folder)
    destination.mkdir(parents=True, exist_ok=False)
    for name, data in (("summary.json", summary), ("evidence.json", evidence), ("manifests.json", manifests)):
        (destination / name).write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps(summary, ensure_ascii=False))


if __name__ == "__main__":
    main()
