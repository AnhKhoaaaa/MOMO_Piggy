"""Actual configured model + real HTTP/Core, isolated synthetic SQL only."""
import hashlib
import json
import os
import sys
from pathlib import Path

from app.services.llm_gateway import LLMSettings
from scripts.audit_mvp_life import ROOT,execute


def main():
    destination,partition=sys.argv[1:]
    shard,total=map(int,partition.split('/'))
    if not 0<=shard<total:raise ValueError('Invalid shard')
    folder=Path(destination);folder.mkdir(parents=True,exist_ok=False)
    for name in ('LLM_PREVIEW_TASK_GRAPH_ENABLED','LLM_MULTI_TASK_GRAPH_ENABLED','LLM_COMMITMENT_PLANNING_ENABLED'):os.environ[name]='true'
    fixture=ROOT/'backend/tests/fixtures/commitment_planning_v1.json'
    cases=[c for i,c in enumerate(json.loads(fixture.read_text()))if i%total==shard]
    for case in cases:
        for step in case['turns']:
            step.setdefault('save',False);step.setdefault('follow_pending',False)
    dataset=folder/'dataset.json';dataset.write_text(json.dumps(cases,ensure_ascii=False,indent=2)+'\n')
    settings=LLMSettings()
    files=[*sorted((ROOT/'backend/app').rglob('*.py')),*sorted((ROOT/'data').rglob('*.yaml')),
        ROOT/'backend/pyproject.toml',fixture,Path(__file__).resolve(),ROOT/'backend/scripts/audit_mvp_life.py']
    manifest={'model':settings.model_name,'graph_enabled':True,'multi_task_enabled':True,'commitment_planning_enabled':True,
        'source_sha256':{str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest()for p in files},
        'scope':'Active commitments plus new goal; exact Core inputs, shared budget, nonmutation and confirmed result. Not whole-MVP accuracy.'}
    (folder/'manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n')
    execute(folder,dataset,settings)


if __name__=='__main__':main()
