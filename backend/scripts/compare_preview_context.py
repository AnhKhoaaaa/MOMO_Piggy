"""Strict context checks over immutable live traces, independent of HTTP success."""
import json
import statistics
import sys
from collections import Counter
from pathlib import Path


CHECKS = [
    ("clarify-term", 1, [(45_000_000, 12)]),
    ("clarify-amount", 1, [(50_000_000, 4)]),
    ("preview-sequence", 0, [(50_000_000, 4), (400_000_000, 60)]),
    ("long-context", 3, [(45_000_000, 12)]),
    ("window-pressure", 11, [(45_000_000, 12)]),
    ("preview-edit-bounded", 0, [(50_000_000, 4), (400_000_000, 60)]),
    ("preview-edit-bounded", 1, [(50_000_000, 5), (400_000_000, 60)]),
    ("task-replacement", 2, [(25_000_000, 6)]),
    ("task-cancel", 2, [(25_000_000, 6)]),
    ("preview-after-interleave", 6, [(50_000_000, 4), (400_000_000, 60)]),
]


def summarize(path):
    data = json.loads((path / "conversations.json").read_text())
    cases = {case["id"]: case for case in data["cases"]}
    results = []
    for case_id, index, expected in CHECKS:
        turn = cases[case_id]["turns"][index]
        solver = next((e for e in turn.get("traces", []) if e.get("core") == "solver"), None)
        actual = [(g["target_amount_vnd"], g["horizon_months"]) for g in solver["goals"]] if solver else []
        results.append({"case": case_id, "turn_index": index, "expected_goals": expected,
            "actual_goals": actual, "http": turn.get("http"), "status": turn.get("response", {}).get("status"),
            "pass": turn.get("http") == 200 and sorted(actual) == sorted(expected)})
    turns = [t for c in cases.values() for t in c["turns"]]
    times = [t["seconds"] for t in turns if "seconds" in t]
    cancel = cases["task-cancel"]["turns"][1]
    return {
        "model": data["model"], "cases": len(cases), "turns": len(turns),
        "context_checks_passed": sum(r["pass"] for r in results), "context_checks_total": len(results),
        "context_checks": results,
        "cancellation_passed": cancel.get("response", {}).get("status") == "PRODUCT_QA"
            and cancel["after"]["planning_config"].get("preview_task_graph_v1") is None,
        "http_outcomes": dict(Counter(t.get("http") for t in turns)),
        "wallet_or_ledger_write_violations": sum(not t.get("checks", {}).get("no_wallet_or_ledger_write", True) for t in turns),
        "preview_plan_write_violations": sum(not t.get("checks", {}).get("preview_plan_unchanged", True) for t in turns),
        "latency_median_seconds": round(statistics.median(times), 3), "latency_max_seconds": max(times),
        "source": str(path / "conversations.json"),
    }


def main():
    root = Path(sys.argv[1])
    result = {"control": summarize(root / "release_control"), "graph": summarize(root / "release_graph"),
        "interpretation": "Context checks only. Does not score sequential funding, Q&A correctness or human comprehension. Small live sample; not a general accuracy estimate."}
    (root / "comparison.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    for name in ("control", "graph"):
        row = result[name]
        print(name, {key: value for key, value in row.items() if key != "context_checks"})


if __name__ == "__main__":
    main()
