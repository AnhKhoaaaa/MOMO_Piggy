"""Actual-model task switching regression; same public API, isolated SQL.

PYTHONPATH=. python scripts/audit_multi_task.py FRESH_DIR 0/3 [--baseline]
"""
import hashlib
import json
import os
import sys
from pathlib import Path

from app.services.llm_gateway import LLMSettings
from scripts.audit_mvp_life import ROOT, execute


def main():
    output, partition, *options = sys.argv[1:]
    shard, total = map(int, partition.split("/"))
    folder=Path(output);folder.mkdir(parents=True,exist_ok=False)
    os.environ["LLM_PREVIEW_TASK_GRAPH_ENABLED"]="true"
    os.environ["LLM_MULTI_TASK_GRAPH_ENABLED"]="true"
    names=["multi_task_acceptance_v1.json"]
    if "--baseline" in options:
        names=["mvp_life_audit_v1.json","preview_context_regression.json","ai_release_regressions_v1.json"]
    cases=[case for name in names for case in json.loads((ROOT/"backend/tests/fixtures"/name).read_text())]
    if not 0 <= shard < total:raise ValueError("Invalid shard")
    selected=[c for i,c in enumerate(cases) if i%total==shard]
    for c in selected:
        c["setup"]={"base":"tuan","saved":"multi"}.get(c["setup"],c["setup"])
        for step in c["turns"]:
            step.setdefault("save",False);step.setdefault("follow_pending",False)
            if step.get("goals"):step["expected_goals"]=step["goals"]
            if c["id"]=="no-consent":step["expected_http"]=409
        if c["id"] in ("preview-sequence","saved-sequence"):
            for index in (0,2):c["turns"][index]["expected_goals"]=[[50_000_000,4],[400_000_000,60]]
        if c["id"] in ("long-context","window-pressure"):
            c["turns"][-1]["expected_goals"]=[[45_000_000,12]]
            for step in c["turns"][1:-1]:
                step["expected_status"]=["PRODUCT_QA"];step["requires_sources"]=True
    dataset=folder/"dataset.json";dataset.write_text(json.dumps(selected,ensure_ascii=False,indent=2))
    settings=LLMSettings()
    files=[*sorted((ROOT/"backend/app").rglob("*.py")),*sorted((ROOT/"data").rglob("*.yaml")),
        *(ROOT/"backend/tests/fixtures"/name for name in names),ROOT/"backend/pyproject.toml",
        Path(__file__).resolve(),ROOT/"backend/scripts/audit_mvp_life.py"]
    manifest={"model":settings.model_name,"graph_enabled":True,"multi_task_enabled":True,
        "commitment_planning_enabled":settings.llm_commitment_planning_enabled,
        "source_sha256":{str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in files},
        "scope":"Task-specific inputs/state, financial nonmutation and owned references. Not whole-MVP or human-comprehension accuracy."}
    (folder/"manifest.json").write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+"\n")
    execute(folder,dataset,settings)


if __name__=="__main__":main()
