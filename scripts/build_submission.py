"""Package committed source for the contest, never the working directory."""
import argparse
import hashlib
import io
import json
from pathlib import Path, PurePosixPath
import subprocess
import zipfile

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--output', required=True, type=Path)
args = parser.parse_args()
root = Path(__file__).resolve().parents[1]

def git(*parts):
    return subprocess.check_output(['git', '-C', str(root), *parts])

if git('status', '--porcelain', '--untracked-files=no').strip():
    raise SystemExit('Commit tracked changes before packaging.')
commit = git('rev-parse', 'HEAD').decode().strip()
archive = git('archive', '--format=zip', 'HEAD')
with zipfile.ZipFile(io.BytesIO(archive)) as source:
    files = [i for i in source.infolist() if not i.is_dir() and not i.filename.endswith('.log')]
    omitted = [i.filename for i in source.infolist() if i.filename.endswith('.log')]
    for item in files:
        path = PurePosixPath(item.filename)
        forbidden = {'.git', '.venv', 'node_modules', '.next', '__pycache__', '.pytest_cache'}
        env_real = path.name.startswith('.env') and not path.name.endswith('.example')
        if forbidden.intersection(path.parts) or env_real or path.suffix in {'.pem', '.key', '.db', '.sqlite', '.sqlite3', '.log'}:
            raise SystemExit(f'Refusing sensitive/runtime file: {path}')
    required = {'README.md', 'LICENSE', 'THIRD_PARTY_NOTICES.md', 'docs/SUBMISSION_HANDOFF.md',
                'docker-compose.production.yml', '.env.production.example', 'frontend/package-lock.json', 'backend/uv.lock'}
    missing = required - {i.filename for i in files}
    if missing:
        raise SystemExit(f'Missing handoff files: {sorted(missing)}')
    manifest = {'commit': commit, 'omitted_logs': omitted, 'files': {i.filename: hashlib.sha256(source.read(i)).hexdigest() for i in files}}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(args.output, 'w', zipfile.ZIP_DEFLATED) as target:
        for item in files:
            target.writestr(item, source.read(item))
        target.writestr('SUBMISSION_MANIFEST.json', json.dumps(manifest, ensure_ascii=False, indent=2)+'\n')
print(json.dumps({'zip': str(args.output.resolve()), 'commit': commit, 'files': len(files),
                  'sha256': hashlib.sha256(args.output.read_bytes()).hexdigest()}, ensure_ascii=False))
