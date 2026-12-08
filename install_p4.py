"""Run from the repository root after copying the P4 files. Idempotent import fixes."""
from pathlib import Path
root = Path.cwd()
if not (root/'src/schemas.py').is_file():
    raise SystemExit('Run from repository root')
for folder in ('src/ingestion','src/rag'):
    for path in (root/folder).glob('*.py'):
        old = path.read_text(encoding='utf-8')
        new = old.replace('from schemas import ', 'from src.schemas import ').replace('from ingestion.', 'from src.ingestion.').replace('from rag.', 'from src.rag.')
        if old != new:
            path.write_text(new, encoding='utf-8')
            print('Fixed',path)
for name, additions in [('requirements.txt',['sentence-transformers']),('.gitignore',['data/students/'])]:
    path=root/name
    old=path.read_text(encoding='utf-8') if path.exists() else ''
    missing=[x for x in additions if x not in old.splitlines()]
    if missing: path.write_text(old.rstrip()+'\n'+'\n'.join(missing)+'\n',encoding='utf-8')
