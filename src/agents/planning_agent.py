import json
import logging
from functools import lru_cache

@lru_cache(maxsize=1)
def get_retriever():
    from src.rag.retriever import AcademicRetriever
    return AcademicRetriever()

from langchain_core.tools import tool
from langchain_core.messages import SystemMessage, HumanMessage, ToolMessage
from langchain_ollama import ChatOllama
from src.config import OLLAMA_MODEL, OLLAMA_BASE_URL
from src.tools.scheduling_tools import run_planning_pipeline
from src.progress import report_progress, scaled


def plan(profile, academic):
    contexts = {}
    result = None
    trace = []

    @tool
    def retrieve_academic_context() -> str:
        """Retrieve the selected subjects' syllabus information before planning."""
        nonlocal contexts
        for sid in profile.preferences.selected_subjects:
            subject = academic.subjects[sid]
            contexts[sid] = '\n'.join(filter(None, [subject.name, subject.summary, subject.prerequisites, subject.evaluation]))
        try:
            retriever = get_retriever()
            for index, sid in enumerate(contexts):
                report_progress(scaled(0.08, 0.28, index, len(contexts)),
                                f"Recherche dans les syllabus (ChromaDB) : {academic.subjects[sid].name}")
                hits = retriever.search("Objectifs pédagogiques, programme et notions à réviser", subject_id=sid, top_k=5)
                if hits:
                    contexts[sid] += "\n" + "\n".join(hit["text"] for hit in hits)
                    trace.append(f"RAG:{sid}:{len(hits)} passages")
                else:
                    trace.append(f"JSON fallback:{sid}: aucun passage")
        except Exception as exc:
            logging.getLogger(__name__).exception("RAG unavailable")
            trace.append(f"JSON fallback: {exc}")
        return json.dumps(contexts, ensure_ascii=False)

    @tool
    def generate_study_schedule() -> str:
        """Generate and validate a revision schedule using the planning engine."""
        nonlocal result
        if not contexts:
            return 'Retrieve academic context first.'
        if result is not None:
            return "Schedule already generated."
        result = run_planning_pipeline(profile, academic, contexts, use_llm=True)
        s = result['schedule']
        return json.dumps({'valid': s.validation.is_valid, 'sessions': len(s.sessions), 'score': s.score, 'unscheduled': len(s.unscheduled_tasks)})

    tools = {t.name: t for t in (retrieve_academic_context, generate_study_schedule)}
    report_progress(0.05, "L'agent prépare la planification…")
    llm = ChatOllama(model=OLLAMA_MODEL, base_url=OLLAMA_BASE_URL, temperature=0).bind_tools(list(tools.values()))
    messages = [SystemMessage(content='You are a study planning agent. Call retrieve_academic_context first, then generate_study_schedule. Never invent data or save anything. Use tools, not prose.'), HumanMessage(content='Generate my revision schedule for the selected subjects.')]
    for _ in range(6):
        response = llm.invoke(messages)
        messages.append(response)
        if not response.tool_calls:
            messages.append(HumanMessage(content='Call the remaining required tool now.'))
            continue
        for call in response.tool_calls:
            name = call['name']
            output = tools[name].invoke(call['args']) if name in tools else 'Unknown tool'
            trace.append(name)
            messages.append(ToolMessage(content=str(output), tool_call_id=call['id']))
        if result is not None:
            return result['schedule'], trace
    raise RuntimeError('The model did not complete the required tool calls. Try a stronger tool-capable Ollama model.')
"""Planning agent — implementation pending."""
