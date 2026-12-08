from pathlib import Path
from src.schemas import AcademicData
from src.rag.retriever import AcademicRetriever
from src.config import OLLAMA_MODEL, OLLAMA_BASE_URL
from langchain_ollama import ChatOllama
from langchain_core.tools import tool
from src.graphs.planning_graph import build_graph
academic=AcademicData.model_validate_json(Path('output/academic_data.json').read_text(encoding='utf-8'))
print('Academic:',len(academic.modules),len(academic.subjects),len(academic.exams),len(academic.timetable))
r=AcademicRetriever()
print('Chroma chunks:',r.collection.count())
sid=next(iter(academic.subjects))
hits=r.search('Objectifs pédagogiques',subject_id=sid,top_k=3)
assert hits, f'No RAG hits for {sid}'
print('RAG OK:',sid,hits[0]['text'][:200])
@tool
def ping() -> str:
    """Return a test signal."""
    return 'pong'
response=ChatOllama(model=OLLAMA_MODEL,base_url=OLLAMA_BASE_URL,temperature=0).bind_tools([ping]).invoke('Call the ping tool now. Do not answer in prose.')
assert any(c['name']=='ping' for c in response.tool_calls), response
print('Tool calling OK')
build_graph()
print('Graph compilation OK')
