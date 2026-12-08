"""Initialize the shared Course Planning Tutor repository without overwriting files."""
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if not (ROOT / '.git').exists():
    raise SystemExit('Place this script at the root of the cloned Git repository.')

files = {
    'app.py': 'import streamlit as st\n\nst.title("Course Planning Tutor")\nst.info("Project skeleton — integration pending")\n',
    'requirements.txt': '\n'.join(['langchain', 'langchain-core', 'langchain-ollama', 'langchain-chroma', 'langchain-text-splitters', 'langgraph', 'chromadb', 'pydantic', 'pypdf', 'pandas', 'openpyxl', 'icalendar', 'recurring-ical-events', 'streamlit', 'python-dotenv', 'pytest']) + '\n',
    '.env.example': 'OLLAMA_BASE_URL=http://localhost:11434\nOLLAMA_MODEL=mistral:latest\nEMBEDDING_MODEL=nomic-embed-text\n',
    'src/config.py': 'import os\nfrom dotenv import load_dotenv\n\nload_dotenv()\nOLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "mistral:latest")\nOLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")\nEMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL", "nomic-embed-text")\n',
    'src/schemas.py': '"""Shared Pydantic contracts — to agree on as a team."""\n',
    'src/__init__.py': '',
    'src/personas/profiles.json': '[]\n',
    'scripts/__init__.py': '',
    'scripts/build_knowledge_base.py': '"""Offline ingestion entry point — P1, implementation pending."""\n',
    'evaluation/scenarios.json': '[]\n',
    'docs/ai_usage.md': '# AI usage declaration\n\nTo complete by the team.\n',
}

# P1: offline pipeline and RAG. P4: single online agent and graph.
packages = {
    'ingestion': ['document_parser', 'academic_extraction', 'validation', 'pipeline'],
    'rag': ['ingestion', 'retriever'],
    'agents': ['planning_agent'],
    'graphs': ['planning_graph', 'state'],
    'personas': ['matching'],
    'planning': ['task_decomposition', 'tree_of_thoughts', 'constraints', 'scoring'],
    'tools': ['document_tools', 'academic_tools', 'preference_tools', 'calendar_tools', 'scheduling_tools', 'export_tools'],
    'memory': ['student_memory'],
    'ui': ['preferences_form', 'feedback_form', 'schedule_view'],
    'utils': ['logging'],
}
for package, modules in packages.items():
    files[f'src/{package}/__init__.py'] = ''
    for module in modules:
        files[f'src/{package}/{module}.py'] = f'"""{module.replace("_", " ").capitalize()} — implementation pending."""\n'

for name in ['ingestion', 'rag', 'preferences', 'personas', 'calendar', 'planning', 'scoring', 'workflow', 'export']:
    files[f'tests/test_{name}.py'] = '"""Tests to implement."""\n'
for folder in ['data/raw/syllabi', 'data/academic', 'data/examples', 'docs', 'evaluation']:
    files[f'{folder}/.gitkeep'] = ''

for name, content in files.items():
    path = ROOT / name
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        print('KEEP', name)
    else:
        path.write_text(content, encoding='utf-8')
        print('CREATE', name)

ignore = ROOT / '.gitignore'
existing = ignore.read_text(encoding='utf-8') if ignore.exists() else ''
patterns = ['.venv/', '__pycache__/', '.env', '.pytest_cache/', 'data/students/', 'data/academic/chromadb/', 'logs/']
missing = [p for p in patterns if p not in existing.splitlines()]
if missing:
    with ignore.open('a', encoding='utf-8') as f:
        f.write('\n# Course Planning Tutor\n' + '\n'.join(missing) + '\n')

# Never delete existing work, including obsolete files from the previous skeleton.
for name in ['src/agents/academic_agent.py', 'src/graphs/academic_graph.py', 'tests/test_academic_agent.py']:
    if (ROOT / name).exists():
        print('REVIEW legacy file (not deleted):', name)
print('Skeleton ready. Review git status before committing.')
